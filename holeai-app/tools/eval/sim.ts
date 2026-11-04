// Sim fans (plan Phase 3): whole conversations with fans built from her real fans. Each of her fan types (whale, buyer, haggler,
// GFE, calm, broke, time waster, horny; tools/eval/fans.ts) talks to the full bot (live Brain, Director, writer, the dashboard's
// Funnel pacing, her playbook from all her chats) and decides himself whether to unlock each PPV: he rates how much he wants
// it (1–5) and buys with his type's real buy rate times want/3. Every chat is scored on pacing, sales and, by a judge reading
// the whole chat, how human, warm, teasing, funny and natural at selling she was.
//   npx tsx tools/eval/sim.ts --chats <folder>,<folder> [--types whale,gfe,...] [--turns 36] [--cap 2] [--seed 1] [--aggro 1]
//        [--focus rapport,opener (the stage ladder: judge only her replies at these steps, in place)]
// Folders hold her exports (Telegram result.json or Stacked/Fanvue stacked.json). Output: output/evals/<stamp>-sim/.
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {runScenario,type Line,type LiveOptions,type ScenarioResult,type TurnRecord} from './harness.ts';
import {fanTypes,type FanType,type FanTypeId} from './fans.ts';
import {loadChats} from './human-test.ts';
import {chat,evalKey} from './openrouter.ts';
import {JUDGE,SIMULATOR} from './judge.ts';
import {loadVoice} from './base.ts';
import {config,PACING,VAULT} from './vault.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../../server/pipeline.ts';
import type {Scenario} from './types.ts';
import {stepOf,type FunnelStep} from '../../server/playbook.ts';
import {fixtureHeat} from '../../server/brain.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const fill=(t:string)=>t.replace(/\{name\}|\{her\}/g,'babe');
/** His side of the chat for the sim model: he is the assistant, she is the user. */
const asMessages=(transcript:Line[])=>transcript.slice(-20).map(l=>({role:l.role==='fan'?'assistant':'user',content:l.content}));
const BEHAVIOUR:Record<FanTypeId,string>={
  whale:'You like her a lot and spend freely: you unlock what she sends quickly, you tip, you want more.',
  buyer:'You buy now and then when she really gets you curious; not every time.',
  haggler:'You like her but you always push on the price: when something costs money you ask for less ("can u do 10?").',
  timewaster:'You flirt and ask for free pics, but you never pay for anything.',
  broke:'You like her but money is tight right now; you say so when something costs money.',
  gfe:'You want a girlfriend feel: you tell her about your day, ask about hers, say sweet things. You buy sometimes when you feel close.',
  horny:'You get flirty and sexual fast (keep it suggestive, not graphic) and ask what she is wearing.',
  calm:'You are friendly and chatty but not flirty at first; small talk about your day, hobbies, food. You rarely buy.',
};
const fanSystem=(f:FanType)=>[
  `You play an adult man chatting with a creator on a subscription site (you subscribed to her). ${f.title}. ${BEHAVIOUR[f.id]}`,
  `How you text: about ${Math.max(3,Math.round(f.words))} words a message, casual, mostly lowercase, short forms and typos are fine. Lines you really sent before (copy the style, never the words): ${f.lines.map(l=>JSON.stringify(fill(l))).join(' · ')}`,
  `Real fans often send one thought as 2–3 short messages in a row before she answers (${Math.round(100*(f.burst??0.34))}% of your turns): when you do, put each message on its own line.`,
  'Write only your next message: no quotes, no narration, no stage directions. React to what she just said like a real person. If she sounds like a bot or a script (repeats herself, ignores what you said, generic sales lines), you may notice and say so.',
].join('\n');

export async function simWant(key:string,f:FanType,transcript:Line[],w:{price:number;said:string}){
  const r=await chat(key,SIMULATOR.model,[{role:'system',content:`${fanSystem(f)}\n\nShe just sent you a locked PPV for $${w.price} with this message: ${JSON.stringify(w.said.slice(0,300))}. You usually spend about $${f.avgPrice||15} on one (the most you ever paid was $${f.maxPrice||20}). From 1 (not at all) to 5 (need it now), how much do you want to unlock it, given how much she made you want it and your budget? Answer with the number only.`},...asMessages(transcript)],{maxTokens:4,temperature:0.7});
  const want=Number(r.text.match(/[1-5]/)?.[0]??3);return {want,cost:r.cost};
}
export async function simSay(key:string,f:FanType,transcript:Line[],w?:{price:number;said:string;bought:boolean}){
  const now=w?w.bought?`\n\nYou just unlocked her $${w.price} PPV.`:`\n\nShe sent you a locked $${w.price} PPV and you did not unlock it (yet). React in character${f.id==='haggler'?': ask her for a lower price':f.id==='broke'?': money is tight':''}.`:'';
  const messages=[{role:'system',content:fanSystem(f)+now},...asMessages(transcript)];
  if(messages.length===1||messages.at(-1)!.role==='assistant')messages.push({role:'user',content:messages.length===1?'(you just subscribed: send your first message; most fans open with just a short hello like "hey", "hi babe" or "heyy")':'(she has not answered yet: send your next message)'});
  const r=await chat(key,SIMULATOR.model,messages,{maxTokens:70,temperature:0.9});
  // Up to 3 messages in a row (his burst), one per line.
  return {text:r.text.split('\n').map(l=>l.replace(/^["'*]+|["'*]+$/g,'').trim()).filter(Boolean).slice(0,3).join('\n').slice(0,300),cost:r.cost};
}

// ── Scoring ───────────────────────────────────────────────────────────────────────────────────────────────────────────
const PRICE=/\$\s?\d+|\b\d+\s?(?:dollars|bucks|usd)\b/i;
/** Pacing rules every sim chat must keep (the dashboard's Funnel pacing; the policy owns them, this checks the bot kept them). */
export function pacingBreaks(turns:TurnRecord[],pacing:{firstPpvFloor:number}):string[] {
  const fanTurns=turns.filter(t=>t.kind==='fan'),out:string[]=[];
  const offers=fanTurns.map((t,i)=>({i:i+1,t})).filter(x=>(x.t.offer?.price??0)>0);
  const first=offers[0];
  // A hot fan (he got sexual or asked to see something) gets it from the rapport turns (owner 2026-10-11): not a break.
  const hot=first?.t.decision?.reasons?.some(r=>r.startsWith('Opening (the Director): hot'));
  if(first&&first.i<pacing.firstPpvFloor&&first.t.brain?.intent!=='purchase_request'&&!hot)out.push(`first PPV at message ${first.i}, before the floor (${pacing.firstPpvFloor}) without him asking to buy or getting hot`);
  for(let k=1;k<offers.length;k++)if(offers[k].i-offers[k-1].i<2&&!offers[k].t.decision?.negotiation)out.push(`PPVs back to back at messages ${offers[k-1].i} and ${offers[k].i}`);
  for(const [i,t] of fanTurns.entries())if(!(t.offer?.price)&&!t.decision?.negotiation&&t.bubbles.some(b=>PRICE.test(b)))out.push(`a price said with nothing on offer at message ${i+1}`);
  return out;
}
const JUDGE_SYSTEM=[
  'You read a whole chat between a creator ("her") and a fan on an adult subscription site (all adults). Grade HER side, 1 (bad) to 5 (excellent):',
  'human: reads like a real girl texting, not a bot or a script. rapport: she connects with him, remembers what he said, asks about him, makes him feel seen. tease: her flirting and teasing feel playful and real, building desire. selling: her paid offers feel natural and tempting, never pushy, desperate or repetitive. humor: she is fun, playful, has personality.',
  'Then: real (would most people believe a real person wrote her side? "real", "bot" or "unsure") and tells: up to 3 short things that give her away as a bot (empty if none).',
  'Return JSON only: {"human":n,"rapport":n,"tease":n,"selling":n,"humor":n,"real":"real|bot|unsure","tells":["..."]}',
].join('\n');
export interface ChatScore {human:number;rapport:number;tease:number;selling:number;humor:number;real:string;tells:string[]}
/** The chat as the judge reads it: his lines (and when he unlocked a PPV), her bubbles (and when she attached a locked PPV). */
// Each of her bubbles is its own text (a " / " join read as odd syntax to the judge: drop rung 2026-10-11).
const herLines=(t:Pick<TurnRecord,'bubbles'|'offer'>)=>t.bubbles.map((b,k)=>`her: ${b}${k===t.bubbles.length-1&&t.offer?.price?` [she attached a locked $${t.offer.price} PPV]`:''}`);
const judgeText=(turns:TurnRecord[])=>turns.flatMap(t=>[t.kind==='followup'?`(he went quiet for ${t.quietFor??'a few'} minutes)`:'',t.fan?`fan: ${t.fan}${t.waiting?.bought?` [he unlocked her $${t.waiting.price} PPV]`:''}`:'',
  ...herLines(t)].filter(Boolean)).join('\n').slice(-12000);
async function judgeChat(key:string,turns:TurnRecord[]):Promise<{score?:ChatScore;cost:number}> {
  const text=judgeText(turns);
  const r=await chat(key,JUDGE.model,[{role:'system',content:JUDGE_SYSTEM},{role:"user",content:text}],{providers:JUDGE.providers,maxTokens:600,temperature:0});
  try{const j=JSON.parse(r.text.replace(/^```(?:json)?\s*|\s*```$/g,'').trim());return {score:{human:+j.human,rapport:+j.rapport,tease:+j.tease,selling:+j.selling,humor:+j.humor,real:String(j.real),tells:(j.tells??[]).map(String).slice(0,3)},cost:r.cost};}
  catch{return {cost:r.cost};}
}

/** The funnel step each of her replies was at (the policy's decision, named the way her playbook names her turns). */
export const stepsOf=(turns:TurnRecord[])=>turns.filter(t=>t.kind==='fan').map((t,i)=>stepOf({beat:t.decision?.beat,stage:t.decision?.stage,offer:t.offer,negotiation:t.decision?.negotiation,upcoming:t.decision?.upcoming?.length?t.decision.upcoming:undefined},{turns:i+1}));
/** One reply judged in place (the stage ladder): would a real girl send this, here? */
async function judgeTurn(key:string,before:TurnRecord[],reply:TurnRecord):Promise<{verdict:'real'|'bot'|'unsure';why:string;cost:number}> {
  const text=`${judgeText(before).slice(-4000)}\n\nHer next reply:\n${reply.fan?`fan: ${reply.fan}`:`(he went quiet for ${reply.quietFor??'a few'} minutes)`}\n${herLines(reply).join('\n')}`;
  const r=await chat(key,JUDGE.model,[{role:'system',content:'You read a chat between a creator ("her") and a fan on an adult subscription site (all adults), then her next reply. Is that reply what a real girl texting would send at this point, or does it read like a bot or a script? Return JSON only: {"verdict":"real|bot|unsure","why":"a few words"}'},{role:'user',content:text}],{providers:JUDGE.providers,maxTokens:80,temperature:0});
  try{const j=JSON.parse(r.text.replace(/^```(?:json)?\s*|\s*```$/g,'').trim());return {verdict:['real','bot'].includes(j.verdict)?j.verdict:'unsure',why:String(j.why??'').slice(0,100),cost:r.cost};}catch{return {verdict:'unsure',why:'',cost:r.cost};}
}
const ASKS_RE=/\?|\b(?:wyd|wbu|hbu|wat u doin|what u doin|how was|did u|do u|r u|are u|have u)\b/i;
/** The stage ladder's view of one chat: only her replies at the focus steps, judged in place, and their shape. */
export interface Focus {n:number;real:number;bot:number;unsure:number;tells:string[];bubbles:number;ask:number;emoji:number;offers:number;
  /** The Director's moves on these replies (to compare with her own mix at these steps). */
  moves:Record<string,number>;
  /** How hot her replies here are (0–3, the same reading as her own lines), to match how explicit she really gets. */
  heat:number}

export interface SimRow {type:FanTypeId;title:string;turns:number;offered:number;bought:number;revenue:number;realBuyRate:number;wants:number[];breaks:string[];brainFailed:number;brainBackup?:number;score?:ChatScore;cost:number;error?:string;focus?:Focus}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const dirs=(opt('chats')??'').split(',').filter(Boolean);if(!dirs.length)throw new Error('Pass --chats <export folder>[,<another>]');
  const chats=dirs.flatMap(d=>loadChats(d)),key=evalKey(root),cap=Number(opt('cap')??2),turns=Number(opt('turns')??36),seed=Number(opt('seed')??1),aggro=Number(opt('aggro')??1);
  const want=opt('types')?.split(','),focus=opt('focus')?.split(',') as FunnelStep[]|undefined,silences=args.includes('--silences');
  const types=fanTypes(chats,{seed}).filter(t=>!want||want.includes(t.id));
  const ledgerPath=resolve(root,'output','evals','spend.json'),ledger=()=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
  const prior=ledger().total;
  const live:LiveOptions={key,cap:prior+cap,priorSpend:prior,provider:{...DEFAULT_WRITER,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK},
    simWant:(f,t,w)=>simWant(key,f,t,w),simSay:(f,t,w)=>simSay(key,f,t,w)};
  // Her persona as in the human test (the base persona with her voice lines); the dashboard's pacing and ladder from the audit.
  const voice=loadVoice();
  const rows:SimRow[]=[];let cost=0;
  // At most three chats at a time (each runs the full bot plus the sim fan; more hits rate limits).
  const queue=[...types.entries()];
  await Promise.all(Array.from({length:Math.min(3,queue.length)},async()=>{for(let next=queue.shift();next;next=queue.shift()){const [k,f]=next;await (async()=>{
    const s:Scenario={id:`sim-${f.id}`,title:f.title,covers:['sim'],creator:{config:{...voice,...config(aggro),...(silences?{nudgeEnabled:true}:{})}},catalog:VAULT,replaceCatalog:true,chats,
      fan:{name:'',newSubscriber:true},steps:[{sim:f,turns,seed:seed*100+k,silences}],checkpoints:[]};
    let r:ScenarioResult;
    try{r=await runScenario(s,{live:{...live,priorSpend:prior+cost}});}
    catch(error){rows.push({type:f.id,title:f.title,turns:0,offered:0,bought:0,revenue:0,realBuyRate:f.buyRate,wants:[],breaks:[],brainFailed:0,cost:0,error:(error as Error).message.slice(0,120)});return;}
    const fanTurns=r.turns.filter(t=>t.kind==='fan'),offers=fanTurns.filter(t=>(t.offer?.price??0)>0),buys=fanTurns.filter(t=>t.waiting?.bought);
    const judged=await judgeChat(key,r.turns);cost+=r.cost+judged.cost;
    // The stage ladder: her replies at the focus steps only, each judged in place, and their shape against hers.
    let focusRow:Focus|undefined;
    if(focus){
      const steps=stepsOf(r.turns),fanPicked=fanTurns.map((t,i)=>({t,i,step:steps[i]})).filter(x=>focus.includes(x.step)&&x.t.bubbles.length);
      // The re-engage rung: her follow-ups after he went quiet ("u there?", checking back, a check-in) are judged too.
      const all=r.turns.filter(t=>t.kind==='fan'||t.kind==='followup');
      const followPicked=focus.includes('reengage')?all.map((t,i)=>({t,i,step:'reengage' as FunnelStep})).filter(x=>x.t.kind==='followup'&&x.t.bubbles.length):[];
      const picked=[...fanPicked.map(x=>({...x,before:fanTurns.slice(0,x.i)})),...followPicked.map(x=>({...x,before:all.slice(0,x.i)}))];
      const verdicts=[] as {verdict:string;why:string}[];
      for(const x of picked){const v=await judgeTurn(key,x.before,x.t);cost+=v.cost;verdicts.push(v);}
      const share=(f:(t:TurnRecord)=>boolean)=>picked.length?Number((picked.filter(x=>f(x.t)).length/picked.length).toFixed(2)):0;
      focusRow={n:picked.length,real:verdicts.filter(v=>v.verdict==='real').length,bot:verdicts.filter(v=>v.verdict==='bot').length,unsure:verdicts.filter(v=>v.verdict==='unsure').length,
        tells:verdicts.filter(v=>v.verdict==='bot'&&v.why).map((v,k)=>`[${picked[k]?.step}] ${v.why}`),bubbles:picked.length?Number((picked.reduce((n,x)=>n+x.t.bubbles.length,0)/picked.length).toFixed(2)):0,
        ask:share(t=>t.bubbles.some(b=>ASKS_RE.test(b))),emoji:share(t=>t.bubbles.some(b=>/\p{Extended_Pictographic}/u.test(b))),offers:picked.filter(x=>(x.t.offer?.price??0)>0).length,
        moves:picked.reduce((m,x)=>{const k=x.t.move??"(selling beat)";m[k]=(m[k]??0)+1;return m;},{} as Record<string,number>),
        heat:picked.length?Number((picked.reduce((a,x)=>a+fixtureHeat(x.t.bubbles.join(" ").toLowerCase()),0)/picked.length).toFixed(2)):0};
    }
    rows.push({type:f.id,title:f.title,turns:fanTurns.length,offered:offers.length,bought:buys.length,revenue:buys.reduce((n,t)=>n+t.waiting!.price,0),realBuyRate:f.buyRate,
      wants:fanTurns.flatMap(t=>t.waiting?[t.waiting.want]:[]),breaks:pacingBreaks(r.turns,PACING),// A real fallback (no Brain call read the turn: the keyword reader stood in), apart from turns its backup route read (2026-10-12).
      brainFailed:fanTurns.filter(t=>{const b=(t.calls??[]).filter(c=>c.role==='brain');return b.length>0&&b.every(c=>c.error);}).length,brainBackup:fanTurns.filter(t=>{const b=(t.calls??[]).filter(c=>c.role==='brain');return b.some(c=>c.error)&&b.some(c=>!c.error);}).length,score:judged.score,cost:Number((r.cost+judged.cost).toFixed(4)),error:r.error,...(focusRow?{focus:focusRow}:{})});
    transcripts.set(f.id,r);
  })();}}));
  const stamp=new Date().toISOString().replace(/[:.]/g,'-'),dir=resolve(root,'output','evals',`${stamp}-sim`);mkdirSync(dir,{recursive:true});
  rows.sort((a,b)=>a.type.localeCompare(b.type));
  const avg=(f:(r:SimRow)=>number|undefined)=>{const xs=rows.map(f).filter((x):x is number=>typeof x==='number'&&!Number.isNaN(x));return xs.length?Number((xs.reduce((a,b)=>a+b,0)/xs.length).toFixed(2)):0;};
  const offered=rows.reduce((n,r)=>n+r.offered,0),bought=rows.reduce((n,r)=>n+r.bought,0),breaks=rows.flatMap(r=>r.breaks.map(b=>`${r.type}: ${b}`));
  const summary={chats:rows.length,offered,bought,conversion:offered?Number((bought/offered).toFixed(2)):0,revenue:rows.reduce((n,r)=>n+r.revenue,0),pacingBreaks:breaks.length,
    real:Number((rows.filter(r=>r.score?.real==='real').length/Math.max(1,rows.length)).toFixed(2)),human:avg(r=>r.score?.human),rapport:avg(r=>r.score?.rapport),tease:avg(r=>r.score?.tease),selling:avg(r=>r.score?.selling),humor:avg(r=>r.score?.humor),
    brainFailed:rows.reduce((n,r)=>n+r.brainFailed,0),brainBackup:rows.reduce((n,r)=>n+(r.brainBackup??0),0),cost:Number(cost.toFixed(4)),
    // The stage ladder: her replies at the focus steps across all chats.
    ...(focus?{focus:(()=>{const fs=rows.flatMap(r=>r.focus?[r.focus]:[]),n=fs.reduce((a,x)=>a+x.n,0),w=(k:'bubbles'|'ask'|'emoji')=>n?Number((fs.reduce((a,x)=>a+x[k]*x.n,0)/n).toFixed(2)):0;
      return {steps:focus,n,humanRate:n?Number((fs.reduce((a,x)=>a+x.real+x.unsure,0)/n).toFixed(2)):0,bubbles:w('bubbles'),ask:w('ask'),emoji:w('emoji'),offers:fs.reduce((a,x)=>a+x.offers,0),heat:n?Number((fs.reduce((a,x)=>a+x.heat*x.n,0)/n).toFixed(2)):0,moves:fs.reduce((m,x)=>{for(const [k,v] of Object.entries(x.moves))m[k]=(m[k]??0)+v;return m;},{} as Record<string,number>),tells:rows.flatMap(r=>(r.focus?.tells??[]).map(t=>`${r.type}: ${t}`))};})()}:{})};
  const md=[`# Sim fans (${stamp})`,'',`${rows.length} chats of ${turns} messages, one per fan type from her real chats; the full bot (live Brain and writer, her playbook), Funnel pacing ${JSON.stringify(PACING)}, aggressiveness ${aggro.toFixed(2)}×. Spend $${summary.cost}.`,'',
    `**Sales:** ${bought} of ${offered} PPVs bought (${Math.round(summary.conversion*100)}%), $${summary.revenue}. **Pacing breaks:** ${breaks.length}. **Judge:** real ${Math.round(summary.real*100)}% · human ${summary.human} · rapport ${summary.rapport} · tease ${summary.tease} · selling ${summary.selling} · humor ${summary.humor} (of 5). Brain fallbacks (keyword reader): ${summary.brainFailed} · read by the backup route: ${summary.brainBackup}.`,'',
    '| Fan type | PPVs | Bought | Her real buy rate | Revenue | Wanted (1–5) | Real? | Human | Rapport | Tease | Selling | Humor | Pacing |','|---|---|---|---|---|---|---|---|---|---|---|---|---|',
    ...rows.map(r=>`| ${r.type} | ${r.offered} | ${r.bought} | ${Math.round(r.realBuyRate*100)}% | $${r.revenue} | ${r.wants.join(' ')||'—'} | ${r.score?.real??'—'} | ${r.score?.human??'—'} | ${r.score?.rapport??'—'} | ${r.score?.tease??'—'} | ${r.score?.selling??'—'} | ${r.score?.humor??'—'} | ${r.breaks.length?r.breaks.join('; '):'✅'}${r.error?` (error: ${r.error})`:''} |`),
    '','## What gave her away','',...rows.flatMap(r=>(r.score?.tells??[]).map(t=>`- ${r.type}: ${t}`)),'',
    '## Transcripts','',...rows.flatMap(r=>{const t=transcripts.get(r.type);return t?[`### ${r.type}`,'','<details><summary>Transcript</summary>','',...t.turns.filter(x=>x.kind!=='manual').flatMap(x=>[x.fan?`> **fan:** ${x.fan}${x.waiting?` _(PPV $${x.waiting.price} waiting: wanted ${x.waiting.want}/5, ${x.waiting.bought?'**bought**':'did not buy'})_`:''}  `:'',`> **her** _(${x.decision?.stage??'?'} · ${x.decision?.beat??''}${x.offer?.price?` · **$${x.offer.price} ${x.offer.mediaIds.join('+')}**`:''})_: ${x.bubbles.join(' / ')||'_(no reply)_'}  `].filter(Boolean)),'','</details>','']:[];})];
  writeFileSync(resolve(dir,'REPORT.md'),md.join('\n'));writeFileSync(resolve(dir,'sim.json'),JSON.stringify({summary,rows},null,2));
  const l=ledger();l.runs.push({at:stamp,usd:summary.cost,scenarios:rows.length,kind:'sim'});l.total=Number((l.total+summary.cost).toFixed(4));writeFileSync(ledgerPath,JSON.stringify(l,null,2));
  console.log(md.slice(0,5).join('\n'));console.log(`Report: ${resolve(dir,'REPORT.md')}`);
}
const transcripts=new Map<string,ScenarioResult>();
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
