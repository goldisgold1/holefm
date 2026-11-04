// Persona → Voice lines → "Learn from her chats": her own best replies from real Stacked chats, sorted into moments, waiting
// for her approval. Only lines she typed herself count (never HoleAI's sends, mass messages, PPV captions or tips), and only
// the good ones: short, in her texting style, answering him, and he kept talking. Nothing is added until she approves it.
import {fixtureHeat,replayBrain} from './brain.ts';
import {massFor} from './stacked-sync.ts';
import {classifyLine,momentsFor} from './voice.ts';
import type {MassMessage,Message as StackedMessage} from './stacked/types.ts';
import type {Message,VoiceCategory} from '../shared/types.ts';

/** One message of a chat as the dashboard reads it (StackedDashboard.messageView). */
export interface ChatLine {id:number;fromCreator:boolean;text:string;at:number;type:string;system?:boolean;ppv?:unknown;tip?:unknown;ours?:boolean;removed?:boolean}
export interface VoiceCandidate {text:string;moment:VoiceCategory;score:number;fan:string;why:string[];at:number}

const MAX_LEN=160,MAX_WORDS=28,REPLY_WITHIN=30*60_000,KEPT_TALKING=6*3600_000,PER_MOMENT=6,MIN_SCORE=4;
/** Moments her own words name better than his message (a nudge, a thank-you, a goodnight, a no). */
const SAID_MOMENTS=new Set<VoiceCategory>(['goodnight','welcome_back','after_buy','nudge','saying_no','support','pout']);
/** Never a voice line: links, handles, contact details, prices, "free", or her own platform copy. */
export const UNUSABLE=/https?:\/\/|www\.|\.com\b|@\w{3,}|\b\d{3}[ .-]?\d{3}[ .-]?\d{4}\b|[$€£]\s?\d|\b\d+\s?(?:dollars|usd|bucks)\b|\bfree\b|\b(?:subscribe|subscription|tip menu|link in bio)\b/i;

/** The moment a reply of hers answers: what she says when it is specific, otherwise what he said to her. */
export function momentOf(her:string,fan:string,herBefore=3):VoiceCategory {
  const said=classifyLine(her);if(SAID_MOMENTS.has(said))return said;
  const brain={...replayBrain([{id:'f',conversationId:'c',role:'fan',content:fan,at:1,status:'received'} as Message]),heat:fixtureHeat(fan.toLowerCase())};
  return momentsFor({stage:'heated',beat:'build',reasons:[]},brain,fan,{herReplies:herBefore})[0];
}

/**
 * Her replies worth learning from in one chat: each run of his messages and the reply she typed right after (within 30
 * minutes), scored on her style and on whether he kept talking. `fanName` is never kept in a line.
 */
export function chatCandidates(lines:ChatLine[],opts:{fanName?:string;masses?:MassMessage[]}={}):VoiceCandidate[] {
  const out:VoiceCandidate[]=[],real=lines.filter(l=>!l.system&&!l.removed).sort((a,b)=>a.at-b.at||a.id-b.id);
  const name=opts.fanName?.trim().toLowerCase();
  for(let i=1;i<real.length;i++){
    const her=real[i],before=real[i-1];
    if(!her.fromCreator||before.fromCreator||her.ours||her.ppv||her.tip||!her.text.trim())continue;
    if(opts.masses&&massFor(opts.masses,{messageId:her.id,type:'MESG',customType:her.type,userId:'',createdAt:her.at,text:her.text} as StackedMessage))continue;
    const text=her.text.replace(/\s+/g,' ').trim(),words=text.split(' ').length;
    if(text.length<2||text.length>MAX_LEN||words>MAX_WORDS||UNUSABLE.test(text)||(name&&name.length>=3&&text.toLowerCase().includes(name)))continue;
    if(her.at-before.at>REPLY_WITHIN)continue;
    // His run of messages she answered, and what he did next.
    let k=i-1;const fan:string[]=[];while(k>=0&&!real[k].fromCreator){fan.unshift(real[k].text);k--;}
    const next=real.slice(i+1).find(l=>!l.fromCreator);
    const why:string[]=[];let score=0;
    if(next&&next.at-her.at<=KEPT_TALKING){score+=2;why.push('he kept talking');if(next.text.trim().split(/\s+/).length>=4){score+=1;why.push('he wrote back properly');}}
    if(text.length<=70){score+=1;why.push('short');}
    if(text===text.toLowerCase()||/^[a-z]/.test(text)){score+=1;why.push('her casual casing');}
    if(!/[.]$/.test(text)){score+=0.5;}
    if(/\p{Extended_Pictographic}/u.test(text)){score+=0.5;why.push('emoji');}
    if(/\?\s*\S{0,4}$/.test(text)){score+=1;why.push('asks him back');}
    if(/\b(?:dear|sir|kindly|regards|thank you for your)\b/i.test(text)){score-=3;}
    if(score>=MIN_SCORE)out.push({text,moment:momentOf(text,fan.join(' ').slice(0,400),real.slice(0,i).filter(l=>l.fromCreator).length),score,fan:fan.join(' / ').slice(0,200),why,at:her.at});
  }
  return out;
}

/** The best few per moment across chats: no duplicates, nothing she already has, highest score first, newest on a tie. */
export function bestCandidates(all:VoiceCandidate[],existing:string[]):VoiceCandidate[] {
  const have=new Set(existing.map(l=>l.trim().toLowerCase())),seen=new Set<string>(),out:VoiceCandidate[]=[];
  const counts=new Map<VoiceCategory,number>();
  for(const c of [...all].sort((a,b)=>b.score-a.score||b.at-a.at)){
    const key=c.text.toLowerCase();if(have.has(key)||seen.has(key))continue;
    const n=counts.get(c.moment)??0;if(n>=PER_MOMENT)continue;
    seen.add(key);counts.set(c.moment,n+1);out.push(c);
  }
  return out;
}
