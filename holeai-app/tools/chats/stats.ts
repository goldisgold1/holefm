// Her texting fingerprint from an imported Telegram export: counts and rates only, never message text.
//   npx tsx tools/chats/stats.ts <folder with result.json> [--me <her sender id or name>]
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {chatStats,herSender,parseTelegram,type TelegramExport} from '../../server/chats.ts';

const args=process.argv.slice(2),dir=args[0],me=args.includes('--me')?args[args.indexOf('--me')+1]:undefined;
if(!dir)throw new Error('Pass the export folder');
const json=JSON.parse(readFileSync(resolve(dir,'result.json'),'utf8')) as TelegramExport;
const t0=Date.now(),her=herSender(json,me,'Scarlett');
if(!her)throw new Error('Could not tell which sender is her: pass --me <sender id>');
const chat=parseTelegram(json,her),t1=Date.now();
const hers=chat.turns.filter(t=>t.who==='her'),his=chat.turns.filter(t=>t.who==='him');
const text=hers.flatMap(t=>t.bubbles).filter(b=>!b.startsWith('['));
const pct=(n:number,d:number)=>`${Math.round(n/Math.max(1,d)*100)}%`;
const words=text.map(b=>b.split(/\s+/).filter(Boolean).length);
const gaps=hers.map(t=>t.gap??0).filter(g=>g>0&&g<6*3_600_000).sort((a,b)=>a-b);
const contractions=/\b(?:dont|im|cant|wont|didnt|thats|ive|youre|isnt|doesnt|don't|i'm|can't|won't|didn't|that's|i've|you're|isn't|doesn't)\b/i;
console.log({parseMs:t1-t0,...chatStats(chat)});
console.log({
  herBubblesPerTurn:(hers.reduce((n,t)=>n+t.bubbles.length,0)/hers.length).toFixed(2),
  hisBubblesPerTurn:(his.reduce((n,t)=>n+t.bubbles.length,0)/his.length).toFixed(2),
  wordsPerBubble:(words.reduce((a,c)=>a+c,0)/words.length).toFixed(1),
  oneBubbleTurns:pct(hers.filter(t=>t.bubbles.length===1).length,hers.length),
  turnsWithQuestion:pct(hers.filter(t=>t.bubbles.some(b=>b.includes('?'))).length,hers.length),
  bubblesWithEmoji:pct(text.filter(b=>/\p{Extended_Pictographic}/u.test(b)).length,text.length),
  allLowercase:pct(text.filter(b=>b===b.toLowerCase()).length,text.length),
  stretched:pct(text.filter(b=>/([a-z])\1{2,}/i.test(b)).length,text.length),
  apostropheDropped:pct(text.filter(b=>/\b(?:dont|im|cant|wont|didnt|thats|ive|youre|isnt|doesnt)\b/i.test(b)).length,text.filter(b=>contractions.test(b)).length),
  endsWithPeriod:pct(text.filter(b=>/[^.]\.$/.test(b.trim())).length,text.length),
  quoteReplies:pct(hers.filter(t=>t.replyTo).length,hers.length),
  herMedia:hers.flatMap(t=>t.media??[]).reduce<Record<string,number>>((m,x)=>(m[x]=(m[x]??0)+1,m),{}),
  medianReplyMinutes:gaps.length?Math.round(gaps[Math.floor(gaps.length/2)]/60_000):undefined,
});
