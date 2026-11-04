// Texture audit ($0, counts only; 2026-10-12): how her real bubbles look on the surface (lowercase, punctuation, "u/ur/rn",
// "im" without the apostrophe, stretched words, length, emoji) next to the bot's bubbles in the latest sim chats. The judges
// keep saying the bot reads "polished, smooth, rehearsed" and she reads "raw, messy, uneven": this measures where. Never prints
// a line of hers.
//   npx tsx tools/eval/texture-audit.ts [--from <workspace.sqlite>] [--sims 4]
import {readFileSync,readdirSync} from 'node:fs';
import {resolve} from 'node:path';
import {Store} from '../../server/store.ts';
import type {ImportedChat} from '../../server/chats.ts';

const root=resolve(import.meta.dirname??'.','..','..');
export interface Texture {[k:string]:number}
const FEATURES:[string,(b:string)=>boolean][]=[
  ['starts lowercase',b=>/^[a-z]/.test(b)],
  ['ends with a period',b=>/[^.]\.$/.test(b)],
  ['has an apostrophe (i\'m, don\'t)',b=>/[a-z]'[a-z]/i.test(b)],
  ['"im/dont/cant" without apostrophe',b=>/\b(?:im|dont|cant|wont|didnt|thats|ur|youre)\b/i.test(b)],
  ['"u" for you',b=>/\bu\b/i.test(b)],
  ['"rn/lol/lmao/omg/tbh/ngl"',b=>/\b(?:rn|lol|lmao|omg|tbh|ngl|idk|wbu|hbu)\b/i.test(b)],
  ['stretched word (sooo, heyyy)',b=>/([a-z])\1{2,}/i.test(b)],
  ['emoji',b=>/\p{Extended_Pictographic}/u.test(b)],
  ['question',b=>/\?/.test(b)],
  ['exclamation',b=>/!/.test(b)],
  ['"..." trailing off',b=>/\.\.\.|…/.test(b)],
  ['capital letter mid-sentence',b=>/\s[A-Z][a-z]/.test(b)],
  ['1–3 words',b=>b.split(/\s+/).filter(Boolean).length<=3],
  ['12+ words',b=>b.split(/\s+/).filter(Boolean).length>=12],
  ['comma',b=>/,/.test(b)],
];
export function textureOf(bubbles:string[]):Texture {
  const n=bubbles.length||1,out:Texture={bubbles:bubbles.length,'words per bubble':Number((bubbles.reduce((a,b)=>a+b.split(/\s+/).filter(Boolean).length,0)/n).toFixed(1))};
  for(const [name,test] of FEATURES)out[name]=Math.round(100*bubbles.filter(b=>test(b.trim())).length/n);
  return out;
}
/** Her bubbles from her imported chats (her own turns only; placeholders like {name} and [link] are left in). */
export function herBubbles(chats:ImportedChat[]):string[]{return chats.flatMap(c=>c.turns.filter(t=>t.who==='her'&&!t.bot).flatMap(t=>t.bubbles)).map(b=>b.replace(/^\[PPV \$[\d.]+\]\s*/,'').trim()).filter(b=>b&&!/^\[(?:sent|paid|tip)/.test(b));}
/** The bot's bubbles from sim reports (her side of the transcripts). */
export function botBubbles(reports:string[]):string[]{return reports.flatMap(r=>[...r.matchAll(/^> \*\*her\*\*[^:]*:\s*(.*?)\s*$/gm)].flatMap(m=>m[1].split(' / '))).map(b=>b.replace(/\s*_\(no reply.*$/,'').trim()).filter(Boolean);}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const st=new Store(resolve(opt('from')??'output/qa-voice-20261011/workspace.sqlite')),chats=st.all<ImportedChat>('chat_import');st.close();
  const evals=resolve(root,'output','evals'),sims=readdirSync(evals).filter(d=>d.endsWith('-sim')).sort().slice(-Number(opt('sims')??4));
  const her=textureOf(herBubbles(chats)),bot=textureOf(botBubbles(sims.map(d=>{try{return readFileSync(resolve(evals,d,'REPORT.md'),'utf8');}catch{return '';}})));
  console.log(`Texture: her ${her.bubbles} real bubbles vs the bot's ${bot.bubbles} bubbles in the last ${sims.length} sim runs (% of bubbles).\n`);
  for(const k of Object.keys(her)){if(k==='bubbles')continue;const h=her[k],b=bot[k],gap=Math.abs(h-b),big=k==='words per bubble'?gap>=2:gap>=10;console.log(`${big?'⚠️':'  '} ${k.padEnd(36)} her ${String(h).padStart(5)}   bot ${String(b).padStart(5)}`);}
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
