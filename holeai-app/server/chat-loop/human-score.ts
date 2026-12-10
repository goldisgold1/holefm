// Chat loop human score (plan Task 10; Vincent's 2nd KPI "it sounds exactly like a girl, based on our chats and its own chats").
//  - Blind pairs: her (or a person's) real reply and the bot's reply to the same moment, sides shuffled; Vincent picks the human.
//    Human enough = he picks right 60% of the time or less over 80 pairs (50% is a coin flip). Pairs come free from drafts a person
//    replaced (bot vs human, same moment) and from tools/eval/loop-pairs.ts (held-out moments of her imported chats; a paid run).
//  - The judge: a free style judge picks too; it is trusted only once it agrees with Vincent on 80%+ of 50 held-out answers.
//  - Style: five marks of the bot's sent bubbles against hers, within ±15% (GUESS); "are you a bot" per 1,000 of his messages.
// Pair text lives only in kind 'chat_pair' and is served only by the owner-only route; the summary holds counts.
import {existsSync,mkdirSync,readdirSync,readFileSync,renameSync} from 'node:fs';
import {join} from 'node:path';
import {randomInt} from 'node:crypto';
import type {Store} from '../store.ts';
import type {Conversation,Message} from '../../shared/types.ts';
import {judgedChat} from './attribution.ts';
import {styleScore} from './gate.ts';
import {humanExamples} from './human-bank.ts';
import {MARK,N,stat,type Stat} from './types.ts';

export interface Pair {id:string;creatorId:string;momentId:string;source:'draft'|'test';a:string[];b:string[];human:'a'|'b';madeAt:number;
  owner?:{pick:'a'|'b';at:number};judge?:{pick:'a'|'b';at:number}}
const KIND='chat_pair',MIN_BUBBLES=300,MIN_FAN_MSGS=1000;
export const INBOX='/opt/holeai/app/output/evals/loop-pairs-inbox';

function makePair(store:Store,creatorId:string,momentId:string,source:Pair['source'],human:string[],bot:string[],now:number):Pair|undefined {
  const id=`${creatorId}:${momentId}`;if(store.get(KIND,id)||!human.length||!bot.length)return undefined;
  const humanFirst=randomInt(2)===0,p:Pair={id,creatorId,momentId,source,a:humanFirst?human:bot,b:humanFirst?bot:human,human:humanFirst?'a':'b',madeAt:now};
  store.put(KIND,id,p,creatorId);return p;
}
/** A draft the bot wrote and a person replaced within 10 minutes (takeover-learn.ts draftPairs): the same moment, both sides real. */
export function pairsFromDrafts(store:Store,creatorId:string,now:number):number {
  let n=0;for(const d of store.all<{id:string;bot:string[];human:string[]}>('chat_pair_draft',creatorId))if(makePair(store,creatorId,`draft:${d.id}`,'draft',d.human,d.bot,now))n++;
  return n;
}
/** Pairs tools/eval/loop-pairs.ts wrote (one JSON file per run); each file is taken once and moved to done/. */
export function importInbox(store:Store,now:number,dir=INBOX):number {
  if(!existsSync(dir))return 0;let n=0;mkdirSync(join(dir,'done'),{recursive:true});
  for(const f of readdirSync(dir).filter(f=>f.endsWith('.json'))){
    try{const run=JSON.parse(readFileSync(join(dir,f),'utf8')) as {creatorId:string;pairs:{momentId:string;human:string[];bot:string[]}[]};
      for(const p of run.pairs??[])if(makePair(store,run.creatorId,`test:${p.momentId}`,'test',p.human,p.bot,now))n++;}
    finally{renameSync(join(dir,f),join(dir,'done',f));}
  }
  return n;
}

export function nextPairs(store:Store,creatorId:string,n:number):Omit<Pair,'human'|'judge'>[] {
  return store.all<Pair>(KIND,creatorId).filter(p=>!p.owner).sort((a,b)=>a.madeAt-b.madeAt).slice(0,n).map(({human:_h,judge:_j,...p})=>p);
}
/** The free judge's pick: the side whose lines are closer to her bank's style. */
function judgePick(store:Store,p:Pair):'a'|'b' {
  const hers=[...(store.get<{examples?:{her:string[]}[]}>('playbook',p.creatorId)?.examples??[]),...humanExamples(store,p.creatorId)].flatMap(e=>e.her).slice(-400);
  return styleScore(p.a,hers)>=styleScore(p.b,hers)?'a':'b';
}
export function answerPair(store:Store,id:string,pick:'a'|'b',now:number):{correct:boolean} {
  const p=store.get<Pair>(KIND,id);if(!p)throw new Error('Pair not found');if(p.owner)throw new Error('Already answered');
  store.put(KIND,id,{...p,owner:{pick,at:now},judge:{pick:judgePick(store,p),at:now}},p.creatorId);
  return {correct:pick===p.human};
}
const answered=(store:Store,creatorId:string)=>store.all<Pair>(KIND,creatorId).filter(p=>p.owner).sort((a,b)=>a.owner!.at-b.owner!.at);
export function blindStat(store:Store,creatorId:string):Stat {
  const a=answered(store,creatorId);return stat(a.filter(p=>p.owner!.pick===p.human).length,a.length,N.BLIND_PAIRS);
}
/** First 50 of his answers tune, the next 50 are held out: the judge is trusted when it picks as he did on 80%+ of those. */
export function judgeCalibration(store:Store,creatorId:string):{calibrated:boolean;agree:Stat} {
  const held=answered(store,creatorId).slice(N.JUDGE_LABELS-N.JUDGE_HELDOUT,N.JUDGE_LABELS);
  const agree=stat(held.filter(p=>p.judge?.pick===p.owner!.pick).length,held.length,N.JUDGE_HELDOUT);
  return {calibrated:agree.state!=='collecting'&&(agree.rate??0)>=MARK.JUDGE_AGREE,agree};
}

const EMOJI=/\p{Extended_Pictographic}/u;
const MARKS:[string,(b:string)=>boolean|number][]=[['lowercase bubbles',b=>b===b.toLowerCase()],['emoji per bubble',b=>(b.match(new RegExp(EMOJI.source,'gu'))??[]).length],
  ['words per bubble',b=>b.split(/\s+/).filter(Boolean).length],['asks back',b=>/\?\s*\S{0,3}$/.test(b)],['no full stop',b=>!/[.!]$/.test(b)]];
const mean=(xs:string[],f:(b:string)=>boolean|number)=>xs.reduce((a,b)=>a+Number(f(b)),0)/xs.length;
/** Within ±15% of hers (relative; when hers is near 0, within 0.05 absolute). */
export const within=(hers:number,bot:number)=>Math.abs(bot-hers)<=Math.max(MARK.STYLE_TOL*Math.abs(hers),0.05)+1e-9;
export function styleStats(store:Store,creatorId:string):{within:number;of:number;rows:{name:string;hers:number;bot:number;ok:boolean}[]}|null {
  const hers=[...(store.get<{examples?:{her:string[]}[]}>('playbook',creatorId)?.examples??[]),...humanExamples(store,creatorId)].flatMap(e=>e.her).filter(Boolean);
  const bot:string[]=[];
  // FIX1202 C-CB04 (Vincent Nov 29: chat numbers "only apply to stacked"): her style is judged on judged Stacked chats only.
  for(const c of store.all<Conversation>('conversation',creatorId).filter(judgedChat))
    for(const m of store.byConversation<Message>('message',c.id))if(m.role==='ai'&&m.jobId&&(m.platformStatus===undefined||m.platformStatus==='sent')&&m.content)bot.push(m.content);
  if(hers.length<MIN_BUBBLES||bot.length<MIN_BUBBLES)return null;
  const rows=MARKS.map(([name,f])=>{const h=Math.round(1000*mean(hers,f))/1000,b=Math.round(1000*mean(bot,f))/1000;return {name,hers:h,bot:b,ok:within(h,b)};});
  return {within:rows.filter(r=>r.ok).length,of:rows.length,rows};
}

const BOT_ASK=/\b(?:are|r)\s*(?:you|u|ya)\s*(?:a\s*)?(?:bot|robot|ai|real|fake)\b|\b(?:chat\s*gpt|automated|auto.?reply|is this (?:a )?bot)\b/i;
export function botAsks(store:Store,creatorId:string,_now:number):{per1000:number|null;asks:number;fanMsgs:number} {
  let asks=0,fanMsgs=0;
  for(const c of store.all<Conversation>('conversation',creatorId).filter(judgedChat))
    for(const m of store.byConversation<Message>('message',c.id))if(m.role==='fan'){fanMsgs++;if(BOT_ASK.test(m.content??''))asks++;}
  return {per1000:fanMsgs<MIN_FAN_MSGS?null:Math.round(10000*asks/fanMsgs)/10,asks,fanMsgs};
}
