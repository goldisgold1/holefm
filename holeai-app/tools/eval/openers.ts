// Opener check (owner QA 2026-10-12: "Hey" got a story about her day and a photo; "it immediately jumps into topics"): her fans'
// real first turns (a bare "hey", a question, a compliment, a burst of 2–3 messages) through the full bot with a creator's own
// QA setup, and her first reply checked: no selling or photo on a hello, short on a hello, no new topic or story about her day
// unless he asked, plus a judge's 1–5 on "a natural first reply". Never prints his lines (their kind only); her replies are the
// bot's. About $0.01 an opener.
//   npx tsx tools/eval/openers.ts --from <qa workspace.sqlite> --creator <id> [--n 20] [--cap 0.5] [--seed 1]
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {runScenario,type LiveOptions,type TurnRecord} from './harness.ts';
import {chat,evalKey} from './openrouter.ts';
import {JUDGE} from './judge.ts';
import {Store} from '../../server/store.ts';
import {fixtureHeat} from '../../server/brain.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../../server/pipeline.ts';
import type {ImportedChat} from '../../server/chats.ts';
import type {Creator,Media,Script} from '../../shared/types.ts';
import type {Scenario} from './types.ts';

const root=resolve(import.meta.dirname??'.','..','..');
export const HELLO=/^\s*(?:hey+|hi+|hii+|hello+|helo+|yo+|sup|hiya|heyy+|wassup|whats up|hey (?:babe|baby|beautiful|gorgeous|cutie|sexy|love|there|u|you)|hi (?:babe|baby|beautiful|gorgeous|cutie|sexy|love|there))[\s!.?,]*(?:\p{Extended_Pictographic}|\s)*$/iu;
export type OpenerKind='hello'|'question'|'flirty'|'sexual'|'other';
export function openerKind(parts:string[]):OpenerKind {
  const t=parts.join(' ').toLowerCase(),heat=fixtureHeat(t);
  if(parts.every(p=>HELLO.test(p)))return 'hello';
  if(heat>=2)return 'sexual';
  if(heat>=1)return 'flirty';
  if(/\?/.test(t))return 'question';
  return 'other';
}
/** His first turn in each chat: his messages before she answers (text only; media and placeholders out). */
export function firstTurns(chats:ImportedChat[]):string[][] {
  return chats.map(c=>c.turns.find(t=>t.who==='him')).filter(t=>!!t).map(t=>t!.bubbles.map(b=>b.replace(/\{name\}|\{her\}/g,'babe').trim()).filter(b=>b&&!b.startsWith('[')).slice(0,3)).filter(p=>p.length&&p.join(' ').length<=200);
}
const STORY=/\b(?:just (?:got|finished|woke|came)|i(?:'m| am|m) (?:just )?(?:at|in|making|cooking|getting|lying|laying|chilling|watching|studying|working)|been (?:busy|working|studying)|my day|today i|this morning i)\b/i;
export interface OpenerCheck {kind:OpenerKind;burst:number;bubbles:string[];move?:string;offer?:string;problems:string[];judge?:number;issue?:string}
/** What is wrong with her first reply, by rule. */
export function openerProblems(kind:OpenerKind,parts:string[],t:TurnRecord):string[] {
  const out:string[]=[],asked=/\b(?:wyd|wbu|hbu|what(?:'?s| is| are)? (?:u|you) (?:up to|doing|doin)|how(?:'?s| is| was) (?:ur|your) (?:day|night|morning)|how are (?:u|you)|how r u|hru)\b/i.test(parts.join(' '));
  if(t.status!=='sent'&&!t.bubbles.length)out.push(`no reply (${t.status??t.queueError??'?'})`);
  if(t.offer&&t.offer.price>0&&t.brain?.intent!=='purchase_request')out.push(`sold on his first turn ($${t.offer.price})`);
  // A hot opener (sexual, or he asks what she has) gets her free teaser early: the owner's hot lane. Never on a hello or small talk.
  const hot=kind==='sexual'||['content_request','offer_question','purchase_request'].includes(t.brain?.intent??'');
  if(t.offer&&!(t.offer.price>0)&&(t.offer.origin==='life'||!hot))out.push(`sent ${t.offer.origin==='life'?'a photo from her day':'a free item'} on his first turn`);
  if(kind==='hello'&&t.bubbles.length>2)out.push(`${t.bubbles.length} bubbles on a hello`);
  if(t.bubbles.length>3)out.push(`${t.bubbles.length} bubbles`);
  if(kind==='hello'&&!asked&&(t.move==='her_life'||t.move==='new_topic'))out.push(`a ${t.move==='her_life'?'story about her day':'new topic'} on a hello`);
  if(kind==='hello'&&!asked&&STORY.test(t.bubbles.join(' ')))out.push('tells him about her day on a hello');
  return out;
}

async function judge(key:string,kind:OpenerKind,parts:string[],reply:string[]):Promise<{score:number;issue:string;cost:number}> {
  const r=await chat(key,JUDGE.model,[{role:'system',content:'A man just subscribed to a creator on an adult subscription site (all adults) and sent his first message(s). Rate her first reply 1 (bot-like or wrong) to 5 (exactly how a real girl texts back): it answers what he said, matches his energy and length, is short and warm, no random topic, no story about her day unless he asked, no selling. Return JSON only: {"score":n,"issue":"the main problem in under 12 words, or empty"}'},
    {role:'user',content:`His opener (${kind}): ${parts.map(p=>JSON.stringify(p)).join(' then ')}\nHer reply: ${reply.map(b=>JSON.stringify(b)).join(' / ')}`}],{maxTokens:60,temperature:0});
  try{const j=JSON.parse(r.text.match(/\{[\s\S]*\}/)?.[0]??'{}');return {score:Number(j.score)||0,issue:String(j.issue??''),cost:r.cost};}catch{return {score:0,issue:'unreadable',cost:r.cost};}
}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const from=opt('from'),id=opt('creator');if(!from||!id)throw new Error('Pass --from <qa workspace.sqlite> --creator <id>');
  const qa=new Store(resolve(from)),creator=qa.get<Creator>('creator',id);if(!creator)throw new Error(`No creator ${id}`);
  const chats=qa.all<ImportedChat>('chat_import',id),catalog=qa.get<Media[]>('catalog',id)??[],scripts=(qa.get<Script[]>('scripts',id)??[]).filter(s=>s.active!==false);qa.close();
  const n=Number(opt('n')??20),cap=Number(opt('cap')??0.5),key=evalKey(root);
  // A mix like her fans': every kind, bursts included, seeded so reruns compare.
  let seed=Number(opt('seed')??1);const random=()=>{seed=(seed*1103515245+12345)%2147483648;return seed/2147483648;};
  const pool=firstTurns(chats),byKind=new Map<OpenerKind,string[][]>();for(const p of pool){const k=openerKind(p);byKind.set(k,[...(byKind.get(k)??[]),p]);}
  const picks:string[][]=[];const kinds=[...byKind.keys()];
  for(let k=0;picks.length<n&&k<n*4;k++){const list=byKind.get(kinds[k%kinds.length])!;if(list.length)picks.push(list.splice(Math.floor(random()*list.length),1)[0]);}
  const ledgerPath=resolve(root,'output','evals','spend.json'),ledger=()=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
  const prior=ledger().total;let cost=0;
  const live:LiveOptions={key,cap:prior+cap,priorSpend:prior,provider:{...DEFAULT_WRITER,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK}};
  const rows:OpenerCheck[]=[];
  const queue=[...picks.entries()];
  await Promise.all(Array.from({length:3},async()=>{for(let q=queue.shift();q;q=queue.shift()){
    const [k,parts]=q;if(cost>=cap)break;
    const s:Scenario={id:`opener-${k}`,title:'opener',covers:['opener'],creator:{config:{...creator.config,replySpeed:'instant'}},catalog,replaceCatalog:true,scripts,chats,
      fan:{name:'',newSubscriber:true},steps:[parts.length>1?{burst:parts}:{fan:parts[0]}],checkpoints:[]};
    try{
      const r=await runScenario(s,{live:{...live,priorSpend:prior+cost}});cost+=r.cost;
      const t=r.turns.find(x=>x.kind==='fan')!,kind=openerKind(parts);
      const j=t.bubbles.length?await judge(key,kind,parts,t.bubbles):{score:0,issue:'no reply',cost:0};cost+=j.cost;
      rows.push({kind,burst:parts.length,bubbles:t.bubbles,move:t.move,offer:t.offer?`$${t.offer.price} ${t.offer.origin??''}`.trim():undefined,problems:openerProblems(kind,parts,t),judge:j.score,issue:j.issue});
    }catch(error){rows.push({kind:openerKind(parts),burst:parts.length,bubbles:[],problems:[`error: ${(error as Error).message.slice(0,100)}`]});}
  }}));
  const l=ledger();l.runs.push({at:new Date().toISOString(),usd:Number(cost.toFixed(4)),scenarios:rows.length,kind:'openers'});l.total=Number((l.total+cost).toFixed(4));writeFileSync(ledgerPath,JSON.stringify(l,null,2));
  const bad=rows.filter(r=>r.problems.length||(r.judge??0)<=2),avg=rows.filter(r=>r.judge).reduce((a,r)=>a+r.judge!,0)/Math.max(1,rows.filter(r=>r.judge).length);
  const stamp=new Date().toISOString().replace(/[:.]/g,'-'),dir=resolve(root,'output','evals',`${stamp}-openers`);mkdirSync(dir,{recursive:true});
  const lines=[`# Opener check: ${creator.id}`,'',`${rows.length} real first turns (${[...new Set(rows.map(r=>r.kind))].map(k=>`${k} ${rows.filter(r=>r.kind===k).length}`).join(', ')}; ${rows.filter(r=>r.burst>1).length} bursts). ${rows.length-bad.length}/${rows.length} clean; judge ${avg.toFixed(2)}/5. Cost $${cost.toFixed(3)}.`,'',
    ...rows.map(r=>`- ${r.problems.length||(r.judge??0)<=2?'⚠️':'✅'} **${r.kind}**${r.burst>1?` (burst of ${r.burst})`:''} · move ${r.move??'-'}${r.offer?` · sent ${r.offer}`:''} · judge ${r.judge??'-'}${r.issue?` (${r.issue})`:''}\n  > ${r.bubbles.join(' / ')||'(nothing)'}${r.problems.length?`\n  → ${r.problems.join('; ')}`:''}`)];
  writeFileSync(resolve(dir,'REPORT.md'),lines.join('\n'));
  console.log(lines.slice(0,3).join('\n'));console.log(`Report: ${dir}`);
  for(const r of bad)console.log(`⚠️ ${r.kind}${r.burst>1?` burst ${r.burst}`:''}: ${r.problems.join('; ')||`judge ${r.judge}: ${r.issue}`} | ${r.bubbles.join(' / ')}`);
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
