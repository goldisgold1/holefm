// The training loop (plan Phase 3): one round runs every measure of "sounds like her, sells like her, follows her pacing" and
// writes a scoreboard entry, so each change is judged against the last round on the same yardstick:
//   1. the human test across her funnel steps (cuts from all her chats) and the AI judge (human rate overall and per step);
//   2. the live pacing audit (the dashboard's Funnel pacing, aggressiveness, negotiation);
//   3. sim fans of each of her real fan types (sales against her real buy rates, pacing breaks, whole-chat judge).
// Then the gates of the plan are checked and the tells listed. Spend: --cap for the round (default $6), split across the parts.
//   npx tsx tools/eval/train.ts --chats <folder>,<folder> [--cap 6] [--seed 1] [--skip human,audit,sim]
import {execFileSync} from 'node:child_process';
import {existsSync,readdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';

const root=resolve(import.meta.dirname??'.','..','..'),evals=resolve(root,'output','evals');
const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const chats=(opt('chats')??'').split(',').filter(Boolean),cap=Number(opt('cap')??6),seed=Number(opt('seed')??1),skip=new Set((opt('skip')??'').split(','));
if(!chats.length)throw new Error('Pass --chats <export folder>[,<another>]');
const latest=(suffix:string)=>readdirSync(evals).filter(d=>d.endsWith(suffix)).sort().at(-1);
const run=(script:string,params:string[])=>{
  const t=Date.now();
  try{execFileSync(process.execPath,['--import','tsx',resolve(root,'tools','eval',script),...params],{cwd:root,stdio:['ignore','ignore','inherit'],timeout:45*60_000});}
  catch(error){process.stdout.write(`${script} failed: ${(error as Error).message.slice(0,160)}\n`);}
  process.stdout.write(`${script} done in ${Math.round((Date.now()-t)/60000)} min\n`);
};

export interface Round {at:string;seed:number;
  human?:{rate:number;cards:number;steps:Record<string,{cards:number;humanRate:number}>;tells:string[];folder:string};
  audit?:{pass:number;total:number;failures:string[];brain:string;folder:string};
  sim?:{conversion:number;revenue:number;real:number;human:number;rapport:number;tease:number;selling:number;humor:number;pacingBreaks:number;belowReal:string[];tells:string[];folder:string};
  gates:Record<string,boolean>;cost:number}

async function main(){
  const spend=()=>{const p=resolve(evals,'spend.json');return existsSync(p)?JSON.parse(readFileSync(p,'utf8')).total as number:0;},before=spend();
  const round:Round={at:new Date().toISOString(),seed,gates:{},cost:0};
  if(!skip.has('human')){
    run('human-test.ts',['--chat',chats.join(','),'--cuts','48','--cap',(cap*0.1).toFixed(2),'--seed',String(seed)]);
    const folder=latest('-human-test');
    if(folder){run('human-judge.ts',[resolve(evals,folder),'--cap',(cap*0.04).toFixed(2)]);
      const p=resolve(evals,folder,'judge-score.json');
      if(existsSync(p)){const j=JSON.parse(readFileSync(p,'utf8'));round.human={rate:j.humanRate,cards:j.cards,steps:j.steps??{},tells:(j.rows??[]).filter((r:any)=>r.why).map((r:any)=>`[${r.step??'?'}] ${r.why}`),folder};}}
  }
  if(!skip.has('audit')){
    run('audit.ts',['--cap',(cap*0.3).toFixed(2),'--only','funnel,aggro,burst,undescribed,negotiate']);
    const folder=latest('-audit');
    if(folder){const md=readFileSync(resolve(evals,folder,'REPORT.md'),'utf8');
      const sums=[...md.matchAll(/\*\*(\d+)\/(\d+) checks pass\.\*\*/g)];
      round.audit={pass:sums.reduce((n,m)=>n+Number(m[1]),0),total:sums.reduce((n,m)=>n+Number(m[2]),0),failures:[...md.matchAll(/^\| ([^|]+) \| ❌ \|/gm)].map(m=>m[1].trim()),brain:md.match(/^Brain: (.*)$/m)?.[1]??'',folder};}
  }
  if(!skip.has('sim')){
    run('sim.ts',['--chats',chats.join(','),'--turns','36','--cap',(cap*0.55).toFixed(2),'--seed',String(seed)]);
    const folder=latest('-sim');
    if(folder){const j=JSON.parse(readFileSync(resolve(evals,folder,'sim.json'),'utf8')),s=j.summary;
      round.sim={conversion:s.conversion,revenue:s.revenue,real:s.real,human:s.human,rapport:s.rapport,tease:s.tease,selling:s.selling,humor:s.humor,pacingBreaks:s.pacingBreaks,
        // A fan type that bought less than his real rate (with at least two PPVs offered) is a selling miss to look at.
        belowReal:j.rows.filter((r:any)=>r.offered>=2&&r.realBuyRate>0&&r.bought/r.offered<r.realBuyRate).map((r:any)=>`${r.type}: ${r.bought}/${r.offered} vs her ${Math.round(r.realBuyRate*100)}%`),
        tells:j.rows.flatMap((r:any)=>(r.score?.tells??[]).map((t:string)=>`[${r.type}] ${t}`)),folder};}
  }
  round.cost=Number((spend()-before).toFixed(4));
  // The plan's gates ("done when"): the owner tests on QA once these hold.
  const h=round.human,a=round.audit,s=round.sim;
  round.gates={
    'human rate ≥ 75%':!!h&&h.rate>=0.75,
    'every step ≥ 65%':!!h&&Object.values(h.steps).filter(x=>x.cards>=3).every(x=>x.humanRate>=0.65),
    'pacing audit all green':!!a&&a.total>0&&a.pass===a.total,
    'sims: no pacing breaks':!!s&&s.pacingBreaks===0,
    'sims: judged real ≥ 70%':!!s&&s.real>=0.7,
    'sims: no fan type under her real buy rate':!!s&&s.belowReal.length===0,
  };
  const path=resolve(evals,'scoreboard.json'),board:Round[]=existsSync(path)?JSON.parse(readFileSync(path,'utf8')):[];board.push(round);writeFileSync(path,JSON.stringify(board,null,2));
  const prev=board.at(-2),delta=(now?:number,was?:number)=>now===undefined?'—':`${Math.round(now*100)}%${was!==undefined?` (${now>=was?'+':''}${Math.round((now-was)*100)})`:''}`;
  const lines=[`Round ${board.length} · $${round.cost}`,
    h?`Human test: ${delta(h.rate,prev?.human?.rate)} human · by step: ${Object.entries(h.steps).map(([k,v])=>`${k} ${Math.round(v.humanRate*100)}% (${v.cards})`).join(' · ')}`:'Human test: skipped',
    a?`Pacing audit: ${a.pass}/${a.total}${a.failures.length?` · failing: ${a.failures.join('; ')}`:''} · ${a.brain}`:'Pacing audit: skipped',
    s?`Sims: ${Math.round(s.conversion*100)}% of PPVs bought, $${s.revenue} · judged real ${Math.round(s.real*100)}% · human ${s.human} rapport ${s.rapport} tease ${s.tease} selling ${s.selling} humor ${s.humor} · pacing breaks ${s.pacingBreaks}${s.belowReal.length?` · under her real rate: ${s.belowReal.join('; ')}`:''}`:'Sims: skipped',
    `Gates: ${Object.entries(round.gates).map(([k,v])=>`${v?'✅':'❌'} ${k}`).join(' · ')}`,
    ...(h?.tells.length||s?.tells.length?['Tells:',...[...(h?.tells??[]),...(s?.tells??[])].map(t=>`- ${t}`)]:[])];
  process.stdout.write(lines.join('\n')+'\n');
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
