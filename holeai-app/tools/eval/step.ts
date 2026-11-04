// The stage ladder (plan Phase 3b): one funnel rung at a time, from the ground up. A rung runs only its own material:
//   - the human test cut at that rung's steps (her real replies there vs the bot's, AI judge);
//   - sim fans of the fan types that reach that rung, run just far enough, judging only her replies at that rung, in place;
//   - her own numbers at that rung (bubbles, questions) against the bot's.
// It passes when the human rates reach 75%, the shape is within her numbers and no pacing rule broke; then the next rung starts.
//   npx tsx tools/eval/step.ts --step rapport --chats <folder>,<folder> [--cap 1.5] [--seed 1]
// Rungs: rapport, tease, drop, nudge, payoff, heated, haggle, reengage. Results: output/evals/ladder.json.
import {execFileSync} from 'node:child_process';
import {existsSync,readdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {measureSteps,playOf,type FunnelStep} from '../../server/playbook.ts';
import {loadChats} from './human-test.ts';
import type {FanTypeId} from './fans.ts';
import {fixtureHeat} from '../../server/brain.ts';

export const RUNGS:Record<string,{steps:FunnelStep[];types:FanTypeId[];turns:number;note:string}>={
  rapport:{steps:['opener','rapport'],types:['calm','gfe','horny','buyer'],turns:8,note:'her first messages and getting to know him: real, warm, no interview, no selling'},
  tease:{steps:['tease'],types:['horny','buyer','gfe','whale','haggler','calm'],turns:14,note:'flirting toward the first PPV, heat read right, on pacing'},
  drop:{steps:['drop'],types:['whale','buyer','horny','gfe','haggler','calm'],turns:24,note:'the drop on a warm moment, her caption style, only the real item'},
  nudge:{steps:['nudge'],types:['calm','timewaster','broke','buyer'],turns:20,note:'her nudges on a waiting PPV, then letting it go'},
  payoff:{steps:['payoff'],types:['whale','buyer','gfe'],turns:16,note:'her thank-you and reaction after he bought'},
  heated:{steps:['heated','chat'],types:['whale','buyer','horny'],turns:30,note:'keeping it hot between drops, the ladder climbing'},
  haggle:{steps:['haggle','objection'],types:['haggler','broke'],turns:20,note:'deals, a firm no, a cheaper version; broke or no means no selling'},
  reengage:{steps:['reengage','aftercare'],types:['gfe','buyer','calm','whale'],turns:20,note:'bringing him back after silence ("u there?" after 2–3 min, checking back after a wait, a check-in hours later), winding down'},
};

/** The bot's move shares next to hers, biggest first. */
const moveMix=(bot:Record<string,number>,her:Record<string,number>)=>{
  const bn=Object.values(bot).reduce((a,b)=>a+b,0)||1,hn=Object.values(her).reduce((a,b)=>a+b,0)||1;
  return [...new Set([...Object.keys(bot),...Object.keys(her)])].map(k=>({k,b:(bot[k]??0)/bn,h:(her[k]??0)/hn}))
    .sort((a,b)=>Math.max(b.b,b.h)-Math.max(a.b,a.h)).slice(0,8).map(x=>`${x.k} ${Math.round(x.b*100)}/${Math.round(x.h*100)}`).join(' · ');
};
const root=resolve(import.meta.dirname??'.','..','..'),evals=resolve(root,'output','evals');
const latest=(suffix:string)=>readdirSync(evals).filter(d=>d.endsWith(suffix)).sort().at(-1);
const run=(script:string,params:string[])=>{
  try{execFileSync(process.execPath,['--import','tsx',resolve(root,'tools','eval',script),...params],{cwd:root,stdio:['ignore','ignore','inherit'],timeout:60*60_000});return true;}
  catch(error){process.stdout.write(`${script} failed: ${(error as Error).message.slice(0,160)}\n`);return false;}
};

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const name=opt('step')??'',rung=RUNGS[name],chats=(opt('chats')??'').split(',').filter(Boolean),cap=Number(opt('cap')??1.5),seed=Number(opt('seed')??1);
  if(!rung)throw new Error(`Pass --step ${Object.keys(RUNGS).join('|')}`);
  if(!chats.length)throw new Error('Pass --chats <export folder>[,<another>]');
  // Her own numbers at this rung: bubbles a reply and how often she asks, from every turn she wrote at these steps.
  const loaded=chats.flatMap(d=>loadChats(d)),shapes=measureSteps(loaded);
  // Her own move mix at these steps (the Director's moves are compared with it).
  const herPlays=loaded.flatMap(c=>playOf(c)).filter(e=>rung.steps.includes(e.step));
  const herMoves=herPlays.reduce((m,e)=>{const k=e.move??'(no move)';m[k]=(m[k]??0)+1;return m;},{} as Record<string,number>);
  // How hot her own replies are at these steps (the heated rung: as explicit as she gets, owner rule).
  const herHeat=herPlays.length?Number((herPlays.reduce((a,e)=>a+fixtureHeat(e.her.join(' ').toLowerCase()),0)/herPlays.length).toFixed(2)):0;
  const hers=rung.steps.map(s=>shapes[s]).filter(Boolean),n=hers.reduce((a,s)=>a+s!.n,0);
  const her={n,bubbles:n?Number((hers.reduce((a,s)=>a+s!.n*s!.mix.reduce((m,x,k)=>m+x*(k+1),0),0)/n).toFixed(2)):0,ask:n?Number((hers.reduce((a,s)=>a+s!.n*s!.ask,0)/n).toFixed(2)):0};
  const out:Record<string,any>={at:new Date().toISOString(),step:name,steps:rung.steps,seed,her};
  // 1. Her real replies at this rung vs the bot's (drops have no cuts: the test has no vault; the sims cover them).
  if(name!=='drop'){
    run('human-test.ts',['--chat',chats.join(','),'--cuts','40','--steps',rung.steps.join(','),'--cap',(cap*0.25).toFixed(2),'--seed',String(seed)]);
    const folder=latest('-human-test');
    if(folder&&run('human-judge.ts',[resolve(evals,folder),'--cap',(cap*0.05).toFixed(2)])){
      const j=JSON.parse(readFileSync(resolve(evals,folder,'judge-score.json'),'utf8'));
      const key=JSON.parse(readFileSync(resolve(evals,folder,'key.json'),'utf8')) as Record<string,{her:number;bot_bubbles:number}>;
      const cards=Object.values(key);
      out.human={cards:j.cards,humanRate:j.humanRate,tells:(j.rows??[]).filter((r:any)=>r.why).map((r:any)=>`[${r.step}] ${r.why}`),
        herBubbles:cards.length?Number((cards.reduce((a,c)=>a+c.her,0)/cards.length).toFixed(2)):0,botBubbles:cards.length?Number((cards.reduce((a,c)=>a+c.bot_bubbles,0)/cards.length).toFixed(2)):0,folder};
    }
  }
  // 2. Sim fans just far enough to reach this rung, her replies there judged in place.
  if(rung.types.length&&run('sim.ts',['--chats',chats.join(','),'--types',rung.types.join(','),'--turns',String(rung.turns),'--focus',rung.steps.join(','),...(name==='reengage'?['--silences']:[]),'--cap',(cap*0.7).toFixed(2),'--seed',String(seed)])){
    const folder=latest('-sim'),j=JSON.parse(readFileSync(resolve(evals,folder!,'sim.json'),'utf8'));
    out.sim={...j.summary.focus,pacingBreaks:j.summary.pacingBreaks,brainFailed:j.summary.brainFailed,offered:j.summary.offered,bought:j.summary.bought,folder};
  }
  // 3. The gate: 75% human where measured, her shape (bubbles ±0.3, questions ±10 points), no pacing break.
  const h=out.human,s=out.sim;
  const bubbles=s?.n?s.bubbles:h?.botBubbles;
  out.gates={
    ...(h?{'her real moments: human ≥ 75%':h.cards>=20&&h.humanRate>=0.75}:{}),
    ...(s?{'sims: replies here read real ≥ 75%':s.n>=6&&s.humanRate>=0.75,'sims: no pacing break':s.pacingBreaks===0}:{}),
    ...(bubbles!==undefined&&her.n?{[`bubbles near hers (${her.bubbles})`]:Math.abs(bubbles-her.bubbles)<=0.3}:{}),
    ...(s?.n&&her.n?{[`questions near hers (${Math.round(her.ask*100)}%)`]:Math.abs(s.ask-her.ask)<=0.1}:{}),
    // The heated rung: as explicit as her own lines at this step (owner: "use my lines as inspos"), within half a level.
    ...(name==='heated'&&s?.n&&herPlays.length?{[`as hot as hers (${herHeat})`]:Math.abs((s.heat??0)-herHeat)<=0.5}:{}),
  };
  out.pass=Object.values(out.gates).every(Boolean)&&Object.keys(out.gates).length>0;
  const path=resolve(evals,'ladder.json'),ladder=existsSync(path)?JSON.parse(readFileSync(path,'utf8')):[];ladder.push(out);writeFileSync(path,JSON.stringify(ladder,null,2));
  process.stdout.write([`Rung ${name} (${rung.note}): ${out.pass?'PASS':'not yet'}`,
    `Her numbers here: ${her.bubbles} bubbles, asks ${Math.round(her.ask*100)}% (${her.n} of her turns)`,
    h?`Her real moments: ${Math.round(h.humanRate*100)}% human on ${h.cards} cards · bubbles her ${h.herBubbles} / bot ${h.botBubbles}`:'Her real moments: —',
    s?`Sims: ${s.n} replies at this rung, ${Math.round(s.humanRate*100)}% read real · bubbles ${s.bubbles} · asks ${Math.round(s.ask*100)}% · pacing breaks ${s.pacingBreaks} · PPVs ${s.bought}/${s.offered}`:'Sims: —',
    s?.moves?`Moves, bot % / her %: ${moveMix(s.moves,herMoves)}${s.heat!==undefined?` · heat bot ${s.heat} / her ${herHeat}`:''}`:'',
    `Gates: ${Object.entries(out.gates).map(([k,v])=>`${v?'✅':'❌'} ${k}`).join(' · ')}`,
    ...[...(h?.tells??[]),...(s?.tells??[])].map((t:string)=>`- ${t}`)].join('\n')+'\n');
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
