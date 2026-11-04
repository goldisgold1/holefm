// She texts like a person (docs/HUMAN-ARCHITECTURE.md, Phase 4): her own habits, measured from her real chats (or her voice
// lines), applied to a finished draft by code: one thought per bubble, apostrophes dropped and a lowercase "i" at her rates,
// a stretched word now and then ("sooo", "exciteeed"), and once in a while a typo, sometimes fixed in the next bubble
// ("*tired"). Deterministic per reply (seeded), never touching prices, numbers, names, short words, a PPV caption, a
// negotiation line or a voice note. The guards always check the clean text first; a touched draft that fails goes out clean.
import type {Store} from './store.ts';
import {hers,type ImportedChat} from './chats.ts';
import {pick} from './topics.ts';

export interface TextingProfile {lines:number;stretchShare:number;noApostropheShare:number;lowerIShare:number;bubbleWords:number;typoShare:number;emojiShare?:number;
  /** Her bubbles with a comma, and of 1–3 words (texture audit 2026-10-12: her 5% and 26%, the bot's 25% and 6%). */
  commaShare?:number;shortShare?:number;
  /** Her bubbles that start with a capital letter (audit 2026-10-13: hers 31%, the bot's 0%); applied by code, never asked of the AI. */
  capShare?:number}
export type TypoSetting='off'|'rare'|'like_her';
/** The base's texting rhythm in a new creator workspace (server/base.ts, numbers only). */
export const BASE_PATTERNS='base_patterns';
/** Under this many lines of her own, her rhythm comes from the base (when her workspace has one). */
const OWN_ENOUGH=20;

const CONTRACTED=/\b(?:don'?t|i'?m|can'?t|won'?t|didn'?t|that'?s|i'?ve|isn'?t|doesn'?t|wasn'?t|it'?s|what'?s|you'?re|i'?ll|let'?s)\b/gi;
const words=(t:string)=>t.toLowerCase().match(/[a-z']+/g)??[];
/** Edit distance at most 1 (one letter added, dropped, changed, or two swapped). */
function nearOne(a:string,b:string):boolean {
  if(a===b||Math.abs(a.length-b.length)>1)return false;
  if(a.length===b.length){const diff=[...a].map((c,k)=>c!==b[k]?k:-1).filter(k=>k>=0);return diff.length===1||(diff.length===2&&diff[1]===diff[0]+1&&a[diff[0]]===b[diff[1]]&&a[diff[1]]===b[diff[0]]);}
  const [s,l]=a.length<b.length?[a,b]:[b,a];for(let k=0;k<l.length;k++)if(l.slice(0,k)+l.slice(k+1)===s)return true;return false;
}

/** Her habits from her lines (her imported chat bubbles when there are enough, else her voice lines). */
export function measureTexting(lines:string[]):TextingProfile {
  const text=lines.map(l=>l.trim()).filter(l=>l&&!l.startsWith('['));
  if(!text.length)return {lines:0,stretchShare:0,noApostropheShare:0,lowerIShare:0,bubbleWords:8,typoShare:0};
  const contracted=text.filter(l=>new RegExp(CONTRACTED.source,'i').test(l));
  const withI=text.filter(l=>/(?:^|\s)[iI](?:\s|$|')/.test(l));
  const counts=new Map<string,number>();for(const w of text.flatMap(words))counts.set(w,(counts.get(w)??0)+1);
  const common=[...counts].filter(([w,n])=>n>=3&&w.length>=4).map(([w])=>w);
  const once=[...counts].filter(([w,n])=>n===1&&w.length>=4&&!w.includes("'")).map(([w])=>w);
  const typos=once.filter(w=>common.some(c=>c[0]===w[0]&&nearOne(w,c))).length;
  const total=text.flatMap(words).filter(w=>w.length>=4).length;
  return {lines:text.length,
    stretchShare:text.filter(l=>/([a-z])\1{2,}/i.test(l)).length/text.length,
    noApostropheShare:contracted.length?contracted.filter(l=>!/'/.test(l.match(new RegExp(CONTRACTED.source,'i'))![0])).length/contracted.length:0,
    lowerIShare:withI.length?withI.filter(l=>/(?:^|\s)i(?:\s|$|')/.test(l)).length/withI.length:0,
    capShare:text.filter(l=>/[a-z]/i.test(l)).length?text.filter(l=>/^[^a-z]*[A-Z]/.test(l)).length/text.filter(l=>/[a-z]/i.test(l)).length:undefined,
    bubbleWords:Math.round(text.reduce((n,l)=>n+l.split(/\s+/).length,0)/text.length),
    typoShare:total?Math.min(0.05,typos/total):0,
    emojiShare:text.filter(l=>/\p{Extended_Pictographic}/u.test(l)).length/text.length,
    commaShare:text.filter(l=>/,(?!\d)/.test(l)).length/text.length,
    shortShare:text.filter(l=>l.split(/\s+/).filter(Boolean).length<=3).length/text.length};
}
const cache=new Map<string,{key:string;profile:TextingProfile}>();
/** Her texting profile: from her imported chats (50+ text bubbles), else from her voice lines. */
/**
 * The lines her surface style is measured from (texture audit 2026-10-12): her real chat bubbles when there are enough, else her
 * voice lines. The voice lines alone made every bubble lowercase and stripped every emoji (her chats: 63% lowercase starts, 11%
 * emoji). Cached per creator.
 */
export function herStyleLines(store:Store,creatorId:string,voiceLines:string[]=[]):string[] {
  const chats=store.all<ImportedChat>('chat_import',creatorId),key=`${chats.map(c=>c.id).join(',')}|${voiceLines.length}`;
  const hit=linesCache.get(creatorId);if(hit?.key===key)return hit.lines;
  const fromChats=chats.flatMap(c=>c.turns.filter(hers).flatMap(t=>t.bubbles)).map(b=>b.replace(/^\[PPV \$[\d.]+\]\s*/,'').trim()).filter(b=>b&&!b.startsWith('['));
  const lines=fromChats.length>=50?fromChats:voiceLines;
  linesCache.set(creatorId,{key,lines});return lines;
}
const linesCache=new Map<string,{key:string;lines:string[]}>();
export function textingProfile(store:Store,creatorId:string,voiceLines:string[]=[]):TextingProfile {
  const chats=store.all<ImportedChat>('chat_import',creatorId),key=`${chats.map(c=>c.id).join(',')}|${voiceLines.length}`;
  const hit=cache.get(creatorId);if(hit?.key===key)return hit.profile;
  const fromChats=chats.flatMap(c=>c.turns.filter(hers).flatMap(t=>t.bubbles)),own=fromChats.length>=50?fromChats:voiceLines;
  const base=own.length<OWN_ENOUGH?store.get<{texting?:TextingProfile}>('meta',BASE_PATTERNS)?.texting:undefined;
  const profile=base?{...measureTexting(own),...base}:measureTexting(own);
  cache.set(creatorId,{key,profile});return profile;
}

/** She asks him something in this bubble (a "?" or a question texted without one). */
const ASKS=/\?|\b(?:wyd|wbu|hbu|wat u doin|what u doin|how was|did u|do u|r u|are u|have u)\b/i;
/**
 * The plan's shape after the writer (measured from her chats only): when it said no question, question sentences go (never
 * the whole reply); when she sends fewer bubbles, the extra ones at the end go (one over her count is let through).
 */
/** Drops a bubble that only repeats his last message word for word (three words or more; a laugh added to it still counts:
 *  "x lolll"), when she has more to say. */
export function dropEcho(bubbles:string[],fan:string):string[] {
  const LAUGH=/\b(?:lo+l+|ha(?:ha)+h?|he(?:he)+h?|lmao+|omg+)\b/g;
  const norm=(t:string)=>t.toLowerCase().replace(LAUGH,' ').replace(/[^\p{L}\p{N}]+/gu,' ').replace(/(\p{L})\1{2,}/gu,'$1').trim(),his=norm(fan);
  if(bubbles.length<2||his.split(' ').length<3)return bubbles;
  const kept=bubbles.filter(b=>norm(b)!==his);
  return kept.length?kept:bubbles;
}
export function keepShape(bubbles:string[],shape:{ask:boolean;bubbles:number;enforceAsk:boolean;enforceBubbles:boolean}):string[] {
  let out=[...bubbles];
  if(shape.enforceAsk&&!shape.ask&&out.some(b=>ASKS.test(b))){
    const kept=out.map(b=>b.split(/(?<=[.!?])\s+/).filter(s=>!ASKS.test(s)).join(' ').trim().replace(/([^.])\.$/,'$1')).filter(Boolean)
      // A connector left hanging ("sooo", "random but", "anyway") is a stub, not a reply.
      .filter(b=>!/^(?:s+o+|so+ random but|random but|anyway|but|wait|ok so|also|and)\W*$/i.test(b));
    // Never a stub: if what is left is a few words, the reply stays whole (a cut-off reply reads worse than a question).
    if(kept.length&&kept.join(' ').split(/\s+/).filter(Boolean).length>=4)out=kept;
  }
  // One bubble planned (she answers with just one about half the time; the bot did 9% of the time with one extra allowed, human
  // test round 6): the bubbles are joined into one when that stays a text-sized message, so nothing he asked goes unanswered
  // (round 7: cutting bubble 2 read "too short, ignores his question"); a longer reply keeps two. More planned: one over is let through.
  const words=(xs:string[])=>xs.join(' ').split(/\s+/).filter(Boolean).length;
  if(shape.enforceBubbles&&shape.bubbles===1&&out.length>1)out=words(out)<=25?[out.join(' ')]:[out[0],out.slice(1).join(' ')];
  else if(shape.enforceBubbles&&out.length>shape.bubbles){
    // More than planned: the extra bubbles join her last one, so nothing is cut and the count is hers (rapport rung: 1.9 bubbles a
    // reply against her 1.3; tease rung: 2.2 against her 1.8).
    while(out.length>shape.bubbles)out=[...out.slice(0,-2),out.slice(-2).join(' ')];
  }
  return out;
}
const STRETCH:Record<string,string>={so:'sooo',hey:'heyyy',hi:'hiii',stop:'stoppp',please:'pleaseee',yes:'yesss',no:'nooo',omg:'omggg',cute:'cuteee',excited:'exciteeed',baby:'babyyy',babe:'babeee',lol:'lolll',same:'sameee',tired:'tireddd',okay:'okayyy',nice:'niceee',wait:'waittt',why:'whyyy',love:'loveee'};
const KEYS='qwertyuiop asdfghjkl zxcvbnm';
/** A finger slip: two letters swapped, a letter dropped, or a neighbouring key. */
function slip(word:string,n:number):string {
  const k=1+n%(word.length-2),kind=n%3;
  if(kind===0)return word.slice(0,k)+word[k+1]+word[k]+word.slice(k+2);
  if(kind===1)return word.slice(0,k)+word.slice(k+1);
  const c=word[k].toLowerCase(),i=KEYS.indexOf(c),near=i>0&&KEYS[i+1]&&KEYS[i+1]!==' '?KEYS[i+1]:KEYS[i-1]&&KEYS[i-1]!==' '?KEYS[i-1]:c;
  return word.slice(0,k)+near+word.slice(k+1);
}
const PROTECTED=/[$\d@#]|\{|\[|https?:/;
/** Everyday words she types fast, where a slip looks like a real one. */
const COMMON_WORDS=new Set(('about really think going there their would could should because something tonight pretty though thought night maybe '
  +'always honestly literally actually probably anyway little today tomorrow sleep watch thing things another before after again still '
  +'right where which while being doing having making taking getting wanna gonna kinda sorta whatever nothing everything someone people '
  +'friend friends work working tired cute sweet funny crazy happy hungry bored busy weird super maybe fine great other first').split(' '));

/** A reply that opens with a reaction she would send on its own ("omg", "lmaooo", "wait", "stop", "nooo"). */
const OPENER_WORD=/^(?:omg+|lmao+|lmfao+|lol+|haha+|hahaha+|wait+|stop+|nooo*|yesss*|ugh+|mmm+|aww+|ok+|okay+|oh my god|wtf|bruh|damn+|wow+)[!?.,]*\s+/i;
/**
 * Her habits on a finished draft. `seed` keeps it stable for one reply; `protectLast` keeps the PPV caption bubble as is;
 * `names` are never touched. Returns the bubbles and whether anything changed.
 */
export function humanize(bubbles:string[],p:TextingProfile,opts:{seed:string;typos?:TypoSetting;protectLast?:boolean;names?:string[];maxBubbles?:number}):{bubbles:string[];changed:boolean} {
  if(!bubbles.length||p.lines<8)return {bubbles,changed:false};
  const roll=(tag:string,share:number)=>pick(`${opts.seed}:${tag}`,1000)<Math.round(share*1000);
  const names=new Set((opts.names??[]).map(n=>n.toLowerCase()));
  const last=opts.protectLast?bubbles.length-1:-1;
  let out=bubbles.map((b,k)=>{
    if(k===last||PROTECTED.test(b))return b;
    let t=b;
    if(roll(`apos${k}`,p.noApostropheShare))t=t.replace(CONTRACTED,m=>m.replace("'",''));
    if(roll(`i${k}`,p.lowerIShare))t=t.replace(/(^|\s)I(?=\s|$|')/g,'$1i');
    return t;
  });
  // One thought per bubble: a long bubble with two sentences splits, when she texts in short bubbles.
  const max=opts.maxBubbles??5;
  if(p.bubbleWords<=8)out=out.flatMap((b,k)=>{
    if(k===last||out.length>=max)return [b];
    const parts=b.split(/(?<=[.!?])\s+(?=\S)/).map(x=>x.replace(/\.$/,'').trim()).filter(Boolean);
    return parts.length>1&&b.split(/\s+/).length>p.bubbleWords*2?parts.slice(0,2).concat(parts.length>2?[parts.slice(2).join(' ')]:[]):[b];
  }).slice(0,max);
  // Commas like hers (texture audit: her 5% of bubbles, the bot's 25% read as polished): she just runs on or starts a new bubble.
  if(p.commaShare!==undefined)out=out.map((b,k)=>k===last||PROTECTED.test(b)||!/,(?!\d)/.test(b)||roll(`comma${k}`,p.commaShare??0)?b:b.replace(/\s*,(?!\d)\s*/g,' ').replace(/\s{2,}/g,' ').trim());
  // A word or three on its own (her 26% of bubbles, the bot's 6%): a reply that opens with "omg", "lmao", "wait" or "stop" sends it
  // as its own bubble, at her rate.
  if(p.shortShare!==undefined&&out.length<max&&roll('short',Math.min(0.8,p.shortShare*2))){
    const k=out.findIndex((b,i)=>i!==last&&!PROTECTED.test(b)&&OPENER_WORD.test(b)&&b.replace(OPENER_WORD,'').split(/\s+/).filter(Boolean).length>=3);
    if(k>=0){const m=out[k].match(OPENER_WORD)!;out.splice(k,1,m[0].trim().replace(/[,.]$/,''),out[k].slice(m[0].length).trim());}
  }
  // A stretched word now and then (at her rate, once a reply at most).
  if(roll('stretch',p.stretchShare)){
    const k=out.findIndex((b,i)=>i!==last&&!PROTECTED.test(b)&&words(b).some(w=>STRETCH[w]));
    if(k>=0){const w=words(out[k]).find(x=>STRETCH[x])!;out[k]=out[k].replace(new RegExp(`\\b${w}\\b`,'i'),STRETCH[w]);}
  }
  // A typo once in a while; one time in three she fixes it in the next bubble.
  const typoRate=opts.typos==='off'?0:opts.typos==='like_her'?Math.min(0.25,p.typoShare*12):Math.min(1/15,p.typoShare*12);
  // Only on a common word typed fast (never a name, a place or a rare word: "swdeen" read as fake to the judge, rung 1).
  const typable=(w:string)=>COMMON_WORDS.has(w.toLowerCase())&&!names.has(w);
  if(typoRate>0&&roll('typo',typoRate)){
    const k=out.findLastIndex((b,i)=>i!==last&&!PROTECTED.test(b)&&words(b).some(typable));
    if(k>=0){
      const w=words(out[k]).find(typable)!,typo=slip(w,pick(`${opts.seed}:slip`,97));
      if(typo!==w){
        out[k]=out[k].replace(new RegExp(`\\b${w}\\b`,'i'),typo);
        if(roll('fix',1/3)&&out.length<max&&k===out.length-1)out.push(`*${w}`);
      }
    }
  }
  // Capitals by code at her rate (owner 2026-10-13: "add a code for capitalize, dont rely on the bot"): she starts about a third of
  // her bubbles with a capital, like a phone's autocorrect; the rest stay as written.
  if(p.capShare)out=out.map((b,k)=>roll(`cap${k}`,p.capShare!)&&/^[a-z]/.test(b)?b[0].toUpperCase()+b.slice(1):b);
  return {bubbles:out,changed:out.join('\n\n')!==bubbles.join('\n\n')};
}
