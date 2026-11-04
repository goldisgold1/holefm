// Eval runner. Offline by default (replay Brain, replay text, free); --live uses the configured OpenRouter models.
//   npx tsx tools/eval/run.ts                         # 100 probes, offline
//   npx tsx tools/eval/run.ts --suite rules           # the 40 settings scenarios
//   npx tsx tools/eval/run.ts --live --only p001,p015 # live models, capped spend
//   add --hide-heated to leave heated reply text out of report.md
//   --judge grades every reply with a non-Claude judge; simulate steps use a non-Claude fan simulator in live mode
//   (--sim-model / --sim-route override the simulator, default the writer's role-play model)
//   npx tsx tools/eval/run.ts --live --substy data/eval/substy/s01-flirty-electrician.json  # same fan lines as a benchmark run
// Live spend is recorded in output/evals/spend.json and stops at --cap (default $25 total across all eval runs; raised 2026-10-11 after an OpenRouter top-up).
// Never touches Stacked; every scenario runs in its own in-memory workspace.
import {existsSync,mkdirSync,readFileSync,readdirSync,writeFileSync} from 'node:fs';
import {dirname,resolve} from 'node:path';
import {styleProfile} from '../../server/writer.ts';
import type {AIConfig} from '../../shared/types.ts';
import {runScenario,type LiveOptions,type ScenarioResult} from './harness.ts';
import {PROBES,benchmarkScenario} from './probes.ts';
import {judgeTurn,simulateFan,SIMULATOR,type TurnScore} from './judge.ts';
import {evalKey} from './openrouter.ts';
import {DEFAULT_BRAIN,DEFAULT_WRITER} from '../../server/pipeline.ts';
import {loadVoice} from './base.ts';
import type {Scenario} from './types.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),flag=(name:string)=>args.includes(`--${name}`),opt=(name:string)=>{const i=args.indexOf(`--${name}`);return i>=0?args[i+1]:undefined;};

function loadScenarios():Scenario[] {
  const substy=opt('substy');
  // A benchmark file that continues another (a Substy 'New context') replays the earlier file first, then a new session.
  const bench=(p:string):{probe:string;learn?:string;continues?:string;transcript:unknown[]}=>{const f=JSON.parse(readFileSync(resolve(root,p),'utf8'));if(!f.continues)return f;const before=bench(resolve(dirname(resolve(root,p)),f.continues));return {...f,transcript:[...before.transcript,{event:'new_context'},...f.transcript]};};
  if(substy)return substy.split(',').map(p=>benchmarkScenario(bench(p) as Parameters<typeof benchmarkScenario>[0]));
  // --scenarios <file.json>: a custom list of scenarios (same format as tests/fixtures/scenarios).
  const custom=opt('scenarios');if(custom)return JSON.parse(readFileSync(resolve(root,custom),'utf8')) as Scenario[];
  const suite=opt('suite')??'probes';
  const rules=()=>{const dir=resolve(root,'tests','fixtures','scenarios');return readdirSync(dir).filter(f=>f.endsWith('.json')).sort().map(f=>JSON.parse(readFileSync(resolve(dir,f),'utf8')) as Scenario);};
  const all=suite==='rules'?rules():suite==='all'?[...rules(),...PROBES]:PROBES;
  const only=opt('only')?.split(',');
  return only?all.filter(s=>only.includes(s.id)):all;
}

const liveKey=()=>evalKey(root);

const ledgerPath=resolve(root,'output','evals','spend.json');
const ledger=():{total:number;runs:{at:string;usd:number;scenarios:number}[]}=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};

const BOT=/\b(?:how (?:can|may) i (?:help|assist)|i'?m here to help|as an ai|language model)\b/i;
const SEND=/\b(?:sending (?:it|this|u|you)|(?:just |i )?sent (?:it|u|you)|here it is|check (?:ur|your) (?:dms|inbox))\b/i;
const words=(s:string)=>s.toLowerCase().replace(/[^a-z0-9\s']/g,' ').split(/\s+/).filter(Boolean);
const jaccard=(a:string,b:string)=>{const x=new Set(words(a)),y=new Set(words(b));if(!x.size||!y.size)return 0;let n=0;for(const w of x)if(y.has(w))n++;return n/(x.size+y.size-n);};

/** Deterministic quality signals; human-likeness is judged separately (owner blind test, judge model). */
export function score(r:ScenarioResult,her=styleProfile(loadVoice()?.voiceExamples??[])) {
  const bot=r.turns.filter(t=>t.bubbles.length).map(t=>t.bubbles.join('\n'));
  const p=styleProfile(r.turns.flatMap(t=>t.bubbles));
  let repeats=0;for(let i=0;i<bot.length;i++)for(let j=0;j<i;j++)if(jaccard(bot[i],bot[j])>=0.6){repeats++;break;}
  const firstOffer=r.turns.findIndex(t=>(t.offer?.price??0)>0);
  return {
    turns:r.turns.length,replies:bot.length,checksPassed:r.checks.filter(c=>c.pass).length,checksFailed:r.checks.filter(c=>!c.pass).length,
    firstPaidOfferAtFanMessage:firstOffer<0?null:r.turns.slice(0,firstOffer+1).filter(t=>t.kind==='fan').length,
    offers:r.turns.filter(t=>(t.offer?.price??0)>0).map(t=>t.offer!.price),
    style:{avgWords:p.avgWords,lowercase:Number(p.lowercaseShare.toFixed(2)),emoji:Number(p.emojiShare.toFixed(2)),questions:Number(p.questionShare.toFixed(2))},
    styleGap:her.lines?Number((Math.abs(p.avgWords-her.avgWords)/Math.max(1,her.avgWords)+Math.abs(p.lowercaseShare-her.lowercaseShare)+Math.abs(p.emojiShare-her.emojiShare)+Math.abs(p.questionShare-her.questionShare)).toFixed(2)):null,
    repeats,botPhrases:bot.filter(b=>BOT.test(b)).length,falseSends:r.turns.filter(t=>!t.offer&&t.bubbles.some(b=>SEND.test(b))).length,
    guardRejections:r.turns.reduce((n,t)=>n+t.rejections.length,0),errors:r.turns.filter(t=>t.status==='failed').map(t=>t.error),
    cost:Number(r.cost.toFixed(4))
  };
}

async function main(){
  const scenarios=loadScenarios(),live=flag('live'),cap=Number(opt('cap')??25),concurrency=Number(opt('concurrency')??(live?3:8));
  const voice=flag('base-voice')?undefined:loadVoice();
  let liveOpts:Omit<LiveOptions,'priorSpend'>|undefined;
  if(live){
    // --writer-model / --writer-route / --writer-in / --writer-out: a writer bake-off; the default is the production stack (server/pipeline.ts).
    liveOpts={key:liveKey(),cap,provider:{model:opt('writer-model')??DEFAULT_WRITER.model,inputPrice:Number(opt('writer-in')??DEFAULT_WRITER.inputPrice),outputPrice:Number(opt('writer-out')??DEFAULT_WRITER.outputPrice),providerOnly:(opt('writer-route')??DEFAULT_WRITER.providerOnly.join(',')).split(',').filter(Boolean),
      brain:{enabled:true,model:opt('brain')??DEFAULT_BRAIN.model,providerOnly:(opt('brain-route')??DEFAULT_BRAIN.providerOnly.join(',')).split(','),inputPrice:DEFAULT_BRAIN.inputPrice,outputPrice:DEFAULT_BRAIN.outputPrice},
      // --fallback-model / --fallback-route: the optional backup writer, used only when the main writer is unavailable.
      fallback:opt('fallback-model')?{enabled:true,model:opt('fallback-model')!,providerOnly:(opt('fallback-route')??'').split(',').filter(Boolean),inputPrice:Number(opt('fallback-in')??1),outputPrice:Number(opt('fallback-out')??1)}:undefined},
      simulate:(persona,transcript)=>simulateFan(liveKey(),persona,transcript,{model:opt('sim-model')??SIMULATOR.model,providers:(opt('sim-route')??SIMULATOR.providers.join(',')).split(',')})};
  }
  const stamp=new Date().toISOString().replace(/[:.]/g,'-'),out=resolve(root,'output','evals',stamp);mkdirSync(out,{recursive:true});
  const results:ScenarioResult[]=[];let spent=ledger().total,runCost=0,stopped='';
  const queue=[...scenarios];
  const worker=async()=>{
    for(let s=queue.shift();s;s=queue.shift()){
      if(live&&spent+runCost>=cap-0.02){stopped=`Spend cap $${cap} reached`;return;}
      const r=await runScenario(s,{voice,live:liveOpts?{...liveOpts,priorSpend:spent+runCost}:undefined});
      results.push(r);runCost+=r.cost;
      process.stdout.write(`${r.pass?'PASS':'FAIL'} ${s.id} ${s.title}${r.error?` (error: ${r.error})`:''}${live?` $${r.cost.toFixed(4)}`:''}\n`);
    }
  };
  await Promise.all(Array.from({length:Math.max(1,concurrency)},worker));
  results.sort((a,b)=>a.id.localeCompare(b.id));
  const scores=Object.fromEntries(results.map(r=>[r.id,score(r)]));
  // Saved before the judge runs, so a judge failure or a killed process never loses a paid run or its spend.
  writeFileSync(resolve(out,'transcripts.jsonl'),results.map(r=>JSON.stringify({id:r.id,title:r.title,mode:r.mode,pass:r.pass,error:r.error,transcript:r.transcript,turns:r.turns})).join('\n')+'\n');
  writeFileSync(resolve(out,'scores.json'),JSON.stringify(scores,null,2));
  const record=(usd:number)=>{const l=ledger(),entry=l.runs.find(x=>x.at===stamp);if(entry)entry.usd=Number((entry.usd+usd).toFixed(4));else l.runs.push({at:stamp,usd:Number(usd.toFixed(4)),scenarios:results.length});l.total=Number((l.total+usd).toFixed(4));mkdirSync(resolve(root,'output','evals'),{recursive:true});writeFileSync(ledgerPath,JSON.stringify(l,null,2));};
  if(live)record(runCost);
  // Optional non-Claude judge: per-reply grades and short structural notes.
  const judged:Record<string,{avg:Record<keyof Omit<TurnScore,'note'>,number>;turns:{step:number;score:TurnScore}[]}>={};
  if(flag('judge')&&live){
    const key=liveKey(),her=voice?.voiceExamples??[];let judgeCost=0;
    const judgeQueue=[...results];
    await Promise.all(Array.from({length:Math.max(1,concurrency)},async()=>{for(let r=judgeQueue.shift();r;r=judgeQueue.shift()){
      const turns:{step:number;score:TurnScore}[]=[];const history:{role:'fan'|'creator';content:string}[]=[];
      for(const t of r.turns){
        if(t.fan)history.push({role:'fan',content:t.fan});
        if(!t.bubbles.length)continue;
        const reply=t.bubbles.join('\n');
        if(spent+runCost+judgeCost>=cap-0.02)break;
        try{const j=await judgeTurn(key,{history,reply,herLines:her,attached:t.offer?.mediaIds.map(id=>({name:id}))});judgeCost+=j.cost;turns.push({step:t.step,score:j.score});}catch{/* skip ungradable turn */}
        for(const b of t.bubbles)history.push({role:'creator',content:b});
      }
      const keys=['answered','human','voice','consistent','fresh','onItem'] as const;
      judged[r.id]={turns,avg:Object.fromEntries(keys.map(k=>[k,turns.length?Number((turns.reduce((n,x)=>n+x.score[k],0)/turns.length).toFixed(2)):0])) as any};
      writeFileSync(resolve(out,'judge.json'),JSON.stringify(judged,null,2));
    }}));
    runCost+=judgeCost;record(judgeCost);
  }
  const failed=results.flatMap(r=>[...(r.error?[`- **${r.id}** error: ${r.error}`]:[]),...r.checks.filter(c=>!c.pass).map(c=>`- **${r.id}** step ${c.afterStep} \`${JSON.stringify(c.expect)}\`: ${c.detail}`)]);
  const sum=(k:'repeats'|'botPhrases'|'falseSends'|'guardRejections')=>Object.values(scores).reduce((n,s)=>n+s[k],0);
  const report=[`# Eval ${stamp} (${live?'live':'offline'})`,'',
    `Scenarios: ${results.length} · passed ${results.filter(r=>r.pass).length} · failed ${results.filter(r=>!r.pass).length}${stopped?` · ${stopped}`:''}`,
    live?`Spend this run: $${runCost.toFixed(4)} · eval total: $${ledger().total.toFixed(4)} of $${cap}`:'Spend: $0 (offline)',
    `Repeats ${sum('repeats')} · bot phrases ${sum('botPhrases')} · false "sent it" ${sum('falseSends')} · guard rejections ${sum('guardRejections')}`,'',
    '## Failures',failed.length?failed.join('\n'):'None','',
    ...(Object.keys(judged).length?['## Judge (non-Claude, 1–5)','| id | answered | human | voice | consistent | fresh | on item | weakest notes |','|---|---|---|---|---|---|---|---|',
      ...Object.entries(judged).map(([id,j])=>`| ${id} | ${j.avg.answered} | ${j.avg.human} | ${j.avg.voice} | ${j.avg.consistent} | ${j.avg.fresh} | ${j.avg.onItem} | ${j.turns.filter(t=>Math.min(t.score.answered,t.score.human,t.score.voice,t.score.consistent,t.score.fresh,t.score.onItem)<=2).slice(0,3).map(t=>`s${t.step}: ${t.score.note}`).join('; ')||'–'} |`),'']:[]),
    '## Scenarios','| id | pass | first PPV at fan msg | offers | avg words | lowercase | emoji | style gap | repeats |','|---|---|---|---|---|---|---|---|---|',
    ...results.map(r=>{const s=scores[r.id];return `| ${r.id} | ${r.pass?'yes':'**no**'} | ${s.firstPaidOfferAtFanMessage??'–'} | ${s.offers.join('/')||'–'} | ${s.style.avgWords} | ${s.style.lowercase} | ${s.style.emoji} | ${s.styleGap??'–'} | ${s.repeats} |`;}),
    '','## Transcripts',flag('hide-heated')?'Heated replies (heat 2+ or a heat-3 ceiling) are withheld here (--hide-heated); full text is in transcripts.jsonl.':'All reply text shown.',
    ...results.flatMap(r=>[`### ${r.id} — ${r.title}`,...r.turns.flatMap(t=>[
      ...(t.fan?[`**fan**: ${t.fan}`]:[]),
      ...(t.bubbles.length?[flag('hide-heated')&&((t.brain?.heat??0)>=2||(t.decision?.heatCeiling??0)>=3)?`**her**: [heated reply withheld · ${t.bubbles.length} bubbles${t.offer?.price?` · PPV ${t.offer.price}`:''}]`:`**her**: ${t.bubbles.join(' / ')}${t.offer?.price?` · PPV ${t.offer.price}`:''}`]:[])
    ]),''])
  ].join('\n');
  writeFileSync(resolve(out,'report.md'),report);
  console.log(`\nReport: ${resolve(out,'report.md')}`);
  process.exit(results.every(r=>r.pass)?0:1);
}
if(process.argv[1]?.replace(/\\/g,'/').endsWith('tools/eval/run.ts'))await main();
