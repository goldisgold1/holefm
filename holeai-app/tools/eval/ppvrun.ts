// Full PPV runs (the owner, 2026-10-11: "run full PPV scripts, find where it fails and patch it until it reliably finishes many
// PPV scripts without failing"). A fan who buys everything (and whale, buyer, GFE sims) goes through every PPV the bot has: her
// scripts and the price ladder, on her vault. Many runs; every failure is logged with where it happened:
//   no reply · Brain fallback · stall (an always-buyer waits too long for the next PPV while steps remain) · pacing break ·
//   the same item twice · ladder prices not climbing · a script step out of order · a drop caption about another item.
// Reliability = runs with no failure that bought every PPV they reached. Script lines are shown as [script line] in reports
// (her real voice lines are never printed).
//   npx tsx tools/eval/ppvrun.ts --chats <folder>,... [--from <qa workspace.sqlite> --creator <id>] [--fans always,whale,buyer]
//        [--runs 3] [--turns 60] [--cap 3] [--seed 1]
// Without --from: the test vault (described items) and the audit ladder, so captions can be checked.
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {runScenario,type LiveOptions,type ScenarioResult,type TurnRecord} from './harness.ts';
import {fanTypes,FAN_TITLES,type FanType} from './fans.ts';
import {loadChats} from './human-test.ts';
import {evalKey} from './openrouter.ts';
import {loadVoice} from './base.ts';
import {config,PACING,VAULT} from './vault.ts';
import {pacingBreaks,simSay,simWant} from './sim.ts';
import {Store} from '../../server/store.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../../server/pipeline.ts';
import type {AIConfig,Creator,Media,Script} from '../../shared/types.ts';
import type {Scenario} from './types.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const norm=(t:string)=>t.toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();

export interface Failure {kind:'no_reply'|'brain_fallback'|'stall'|'pacing'|'repeat_item'|'price_order'|'script_order'|'other_item'|'caption_missing';turn:number;detail:string}
/** Every failure in one run, in order. `maxPpvs`: how many PPVs the bot has to sell (ladder steps plus paid script steps). */
export function failuresOf(r:ScenarioResult,o:{alwaysBuy:boolean;maxPpvs:number;hotTurns:number;scripts:Script[];vault?:{id:string;keys:string[]}[]}):Failure[] {
  const turns=r.turns.filter(t=>t.kind==='fan'),out:Failure[]=[];
  turns.forEach((t,i)=>{
    // Her intended silence is not a failure (owner 2026-10-11: past his cap she goes quiet; rude twice; a dead fan gets mass only).
    const quietOnPurpose=/(?:Not buying right now|Rude again|Mass messages only)/.test(`${t.decision?.blocked??''} ${t.queueError??''} ${t.error??''}`);
    if(!t.bubbles.length&&!quietOnPurpose)out.push({kind:'no_reply',turn:i+1,detail:t.error??t.queueError??t.status??'no reply'});
    if((t.calls??[]).some(c=>c.role==='brain'&&c.error))out.push({kind:'brain_fallback',turn:i+1,detail:(t.calls!.find(c=>c.role==='brain'&&c.error)!.error??'').slice(0,60)});
  });
  for(const b of pacingBreaks(r.turns,{firstPpvFloor:PACING.firstPpvFloor}))out.push({kind:'pacing',turn:Number(b.match(/message (\d+)/)?.[1]??0),detail:b});
  const offers=turns.map((t,i)=>({t,i})).filter(x=>(x.t.offer?.price??0)>0);
  const seen=new Set<string>();
  for(const x of offers){for(const id of x.t.offer!.mediaIds){if(seen.has(id))out.push({kind:'repeat_item',turn:x.i+1,detail:`${id} offered again`});seen.add(id);}}
  const ladder=offers.filter(x=>!x.t.offer!.scriptId&&!['negotiation','downsell'].includes(x.t.offer!.origin??'')&&!x.t.decision?.negotiation);
  for(let k=1;k<ladder.length;k++)if(ladder[k].t.offer!.price<ladder[k-1].t.offer!.price)out.push({kind:'price_order',turn:ladder[k].i+1,detail:`$${ladder[k-1].t.offer!.price} then $${ladder[k].t.offer!.price}`});
  for(const s of o.scripts){
    const order=s.templates.map(t=>t.id),sent=offers.filter(x=>x.t.offer!.scriptId===s.id).map(x=>({i:x.i,at:order.indexOf(x.t.offer!.templateId??'')}));
    for(let k=1;k<sent.length;k++)if(sent[k].at<=sent[k-1].at)out.push({kind:'script_order',turn:sent[k].i+1,detail:`${s.id}: step ${sent[k-1].at+1} then ${sent[k].at+1}`});
  }
  // A drop must say what it is (only where items are described); a nod to an earlier item is fine when it does.
  if(o.vault)for(const x of offers){
    const said=` ${x.t.bubbles.join(' ').toLowerCase()} `,mine=new Set(x.t.offer!.mediaIds);
    const own=o.vault.filter(v=>mine.has(v.id)).some(v=>v.keys.some(k=>said.includes(k)));
    const other=o.vault.filter(v=>!mine.has(v.id)&&v.keys.some(k=>said.includes(k)));
    if(!own)out.push({kind:other.length?'other_item':'caption_missing',turn:x.i+1,detail:`drop of ${[...mine].join('+')} ${other.length?`talks about ${other.map(v=>v.id).join(', ')} instead`:'never says what it is'}`});
  }
  // Stall: a fan who buys everything waits more than the heated turns plus six for the next PPV while there are PPVs left.
  if(o.alwaysBuy){
    const bought=turns.map((t,i)=>({t,i})).filter(x=>x.t.waiting?.bought).map(x=>x.i);
    const sold=bought.length;
    if(sold<o.maxPpvs){
      const from=bought.length?bought.at(-1)!:0,next=offers.find(x=>x.i>from);
      // Sold out is not a stall: he bought everything he can get (another list's script, an inactive one, a used-up vault).
      const soldOut=turns.slice(from+1).some(t=>t.decision?.reasons.some(r=>r.startsWith('Nothing left to sell this fan')));
      if(!next&&!soldOut&&turns.length-from>o.hotTurns+6)out.push({kind:'stall',turn:from+1,detail:`${sold} of ${o.maxPpvs} PPVs bought, then no new PPV for ${turns.length-from} messages`});
    }
  }
  return out.sort((a,b)=>a.turn-b.turn);
}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const dirs=(opt('chats')??'').split(',').filter(Boolean);if(!dirs.length)throw new Error('Pass --chats <export folder>[,<another>]');
  const chats=dirs.flatMap(d=>loadChats(d)),key=evalKey(root),cap=Number(opt('cap')??3),turns=Number(opt('turns')??60),seed=Number(opt('seed')??1),runs=Number(opt('runs')??3);
  const fanIds=(opt('fans')??'always,whale,buyer').split(','),types=fanTypes(chats,{seed});
  // Her setup: a QA creator's config, scripts and vault (never printed), or the test vault and ladder (captions checkable).
  let cfg:Partial<AIConfig>={...loadVoice(),...config(1)},catalog:Media[]=VAULT,scripts:Script[]=[],vault:{id:string;keys:string[]}[]|undefined=VAULT,label='test vault, audit ladder';
  if(opt('from')){
    const qa=new Store(resolve(opt('from')!)),id=opt('creator')??'';const creator=qa.get<Creator>('creator',id);if(!creator)throw new Error(`No creator ${id} in ${opt('from')}`);
    cfg={...creator.config,replySpeed:'instant'};catalog=qa.get<Media[]>('catalog',id)??[];scripts=(qa.get<Script[]>('scripts',id)??[]).filter(s=>s.active!==false);qa.close();
    vault=undefined;label=`${id}'s own config, ${scripts.length} scripts and ${catalog.length} vault items`;
  }
  const scriptLines=scripts.flatMap(s=>s.templates.flatMap(t=>[t.message,...(t.followUps??[])])).map(norm).filter(l=>l.length>=8);
  const redact=(b:string)=>{const n=norm(b);return scriptLines.some(l=>n.includes(l)||(n.length>=8&&l.includes(n)))?'[script line]':b;};
  const ladderSteps=(cfg.funnelSteps??[]).length,scriptPaid=scripts.reduce((n,s)=>n+s.templates.filter(t=>t.price>0).length,0),maxPpvs=ladderSteps+scriptPaid;
  const hotTurns=cfg.pacing?.hotTurns??PACING.hotTurns;
  const ledgerPath=resolve(root,'output','evals','spend.json'),ledger=()=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
  const prior=ledger().total;let cost=0;
  const live:LiveOptions={key,cap:prior+cap,priorSpend:prior,provider:{...DEFAULT_WRITER,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK},
    simWant:(f,t,w)=>simWant(key,f,t,w),simSay:(f,t,w)=>simSay(key,f,t,w)};
  // "always": a buyer who unlocks everything she sends (her buyer type's style, buy rate 100%).
  const fanOf=(id:string):{fan:FanType;alwaysBuy:boolean}|undefined=>{
    if(id==='always'){const base=types.find(t=>t.id==='whale')??types.find(t=>t.id==='buyer')??types[0];return base?{fan:{...base,id:'whale',title:'A fan who buys everything she sends, right away',buyRate:1},alwaysBuy:true}:undefined;}
    const t=types.find(x=>x.id===id);return t?{fan:t,alwaysBuy:false}:undefined;
  };
  const jobs=fanIds.flatMap(id=>Array.from({length:runs},(_,k)=>({id,k,f:fanOf(id)}))).filter(j=>j.f);
  const rows:{fan:string;run:number;ppvs:number;bought:number;failures:Failure[];r?:ScenarioResult;error?:string}[]=[];
  const queue=[...jobs];
  // The report is written after every finished run (a long session that is cut off keeps what it found), and each run's spend
  // goes in the ledger as it finishes.
  const stamp=new Date().toISOString().replace(/[:.]/g,'-'),dir=resolve(root,'output','evals',`${stamp}-ppvrun`);mkdirSync(dir,{recursive:true});
  const charge=(usd:number)=>{if(usd<=0)return;const l=ledger();l.runs.push({at:new Date().toISOString(),usd:Number(usd.toFixed(4)),scenarios:1,kind:'ppvrun'});l.total=Number((l.total+usd).toFixed(4));writeFileSync(ledgerPath,JSON.stringify(l,null,2));};
  await Promise.all(Array.from({length:Math.min(3,queue.length)},async()=>{for(let j=queue.shift();j;j=queue.shift()){
    const s:Scenario={id:`ppv-${j.id}-${j.k}`,title:j.f!.fan.title,covers:['ppvrun'],creator:{config:cfg},catalog,replaceCatalog:true,scripts,chats,
      fan:{name:'',newSubscriber:true},steps:[{sim:j.f!.fan,turns,seed:seed*1000+j.k*10+fanIds.indexOf(j.id),alwaysBuy:j.f!.alwaysBuy}],checkpoints:[]};
    try{
      const r=await runScenario(s,{live:{...live,priorSpend:prior+cost}});cost+=r.cost;charge(r.cost);
      const fan=r.turns.filter(t=>t.kind==='fan');
      rows.push({fan:j.id,run:j.k+1,ppvs:fan.filter(t=>(t.offer?.price??0)>0).length,bought:fan.filter(t=>t.waiting?.bought).length,failures:failuresOf(r,{alwaysBuy:j.f!.alwaysBuy,maxPpvs,hotTurns,scripts,vault}),r,error:r.error});
    }catch(error){rows.push({fan:j.id,run:j.k+1,ppvs:0,bought:0,failures:[{kind:'no_reply',turn:0,detail:(error as Error).message.slice(0,100)}],error:(error as Error).message.slice(0,100)});}
    write();
  }}));
  write(true);

  function write(done=false){
  rows.sort((a,b)=>a.fan.localeCompare(b.fan)||a.run-b.run);
  const clean=rows.filter(r=>!r.failures.length),kinds=[...new Set(rows.flatMap(r=>r.failures.map(f=>f.kind)))];
  const summary={setup:label,runs:rows.length,clean:clean.length,reliability:rows.length?Number((clean.length/rows.length).toFixed(2)):0,maxPpvs,
    ppvs:rows.reduce((n,r)=>n+r.ppvs,0),bought:rows.reduce((n,r)=>n+r.bought,0),failures:Object.fromEntries(kinds.map(k=>[k,rows.reduce((n,r)=>n+r.failures.filter(f=>f.kind===k).length,0)])),cost:Number(cost.toFixed(4))};
  const md=[`# Full PPV runs (${stamp})${done?'':` (in progress: ${rows.length} of ${jobs.length})`}`,'',`${label}; ${rows.length} runs of ${turns} messages (fans: ${fanIds.join(', ')}). Up to ${maxPpvs} PPVs to sell. Spend $${summary.cost}.`,'',
    `**Reliability:** ${clean.length} of ${rows.length} runs without a failure (${Math.round(summary.reliability*100)}%). PPVs sent ${summary.ppvs}, bought ${summary.bought}. Failures: ${kinds.length?kinds.map(k=>`${k} ${summary.failures[k]}`).join(' · '):'none'}.`,'',
    '| Fan | Run | PPVs sent | Bought | Failures |','|---|---|---|---|---|',
    ...rows.map(r=>`| ${r.fan} | ${r.run} | ${r.ppvs} | ${r.bought} | ${r.failures.length?r.failures.map(f=>`#${f.turn} ${f.kind}: ${f.detail.replace(/\|/g,'/')}`).join('; '):'✅'} |`),
    '','## Failing runs','',...rows.filter(r=>r.failures.length&&r.r).flatMap(r=>[`### ${r.fan} run ${r.run}`,'','<details><summary>Transcript</summary>','',
      ...r.r!.turns.filter(x=>x.kind==='fan').flatMap((x,i)=>[`> **${i+1}. fan:** ${x.fan}${x.waiting?` _(PPV $${x.waiting.price} waiting: ${x.waiting.bought?'**bought**':'not bought'})_`:''}  `,
        `> **her** _(${x.decision?.stage??'?'} · ${x.decision?.beat??''}${x.offer?.price?` · **$${x.offer.price} ${x.offer.scriptId?`script ${x.offer.scriptId}`:x.offer.mediaIds.join('+')}**`:''})_: ${x.bubbles.map(redact).join(' / ')||`_(no reply${x.error?`: ${x.error}`:''})_`}  `]),'','</details>',''])];
  writeFileSync(resolve(dir,'REPORT.md'),md.join('\n'));writeFileSync(resolve(dir,'ppvrun.json'),JSON.stringify({summary,rows:rows.map(({r,...x})=>x)},null,2));
  if(done){console.log(md.slice(0,5).join('\n'));console.log(`Report: ${resolve(dir,'REPORT.md')}`);}
  }
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
