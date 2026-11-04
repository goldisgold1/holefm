// Funnel pacing test: placeholder scripts (data/eval/funnel/placeholder-scripts.json) under the dashboard's Funnel pacing
// settings, across fan types. Offline by default (replay Brain and text: free, exact policy); --live runs the production
// Brain and writer with a spend cap and keeps the transcripts.
//   npx tsx tools/eval/funnel.ts                  # every preset × fan, offline
//   npx tsx tools/eval/funnel.ts --live --cap 1 --only A-warm-buyer,A-window,B-calm-buyer
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {runScenario,type LiveOptions,type ScenarioResult,type TurnRecord} from './harness.ts';
import {loadVoice} from './base.ts';
import {evalKey} from './openrouter.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../../server/pipeline.ts';
import {nudgeTurns} from '../../server/ledger.ts';
import type {Script} from '../../shared/types.ts';
import type {Scenario,Step} from './types.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),flag=(n:string)=>args.includes(`--${n}`),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const SCRIPTS:Script[]=JSON.parse(readFileSync(resolve(root,'data','eval','funnel','placeholder-scripts.json'),'utf8')).scripts;

/** Funnel pacing presets as set on the dashboard (Funnel pacing + Selling). */
const PRESETS={
  A:{label:'Default pacing',pacing:{rapportTurns:4,firstPpvFloor:6,hotTurns:3,coldThreshold:5},aggroMult:1},
  B:{label:'Fast',pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:1,coldThreshold:3},aggroMult:2},
  C:{label:'Slow',pacing:{rapportTurns:6,firstPpvFloor:10,hotTurns:4,coldThreshold:8},aggroMult:1},
  D:{label:'Default pacing, aggressiveness 2.50',pacing:{rapportTurns:4,firstPpvFloor:6,hotTurns:3,coldThreshold:5},aggroMult:2.5},
} as const;
type PresetKey=keyof typeof PRESETS;

const WARM=['hey cutie 😍 just subscribed','haha ur so pretty','what are u up to tonight babe','i missed u today babe','ur making me blush 😏','tell me about ur day cutie','i love talking to u babe','kiss kiss 😘','ur so sexy honestly','u always make me smile babe','what r u wearing rn cutie','mmm that sounds naughty','u r so hot','i cant stop thinking about u babe','send me a kiss 😘','ur such a tease babe','i want u so bad babe','that sounds spicy','ur my favourite babe','mmm tell me more babe','u turn me on so much','ur gorgeous fr','babe ur killing me 😍','dont stop babe'];
const CALM=['hey just subscribed','i just got off work','long day at the office','i like hiking on weekends','i made pasta for dinner','watching the game tonight','my dog is snoring next to me lol','work was busy today','i might go to the gym later','its raining here','i had coffee with a friend','nothing much just relaxing','i like old movies','my week has been ok','i finished a book today','just chilling at home','its been a slow day','i cooked a big breakfast','i went for a walk','im on the couch now','the weather is nice today','i watched a documentary','i need a vacation','just got home'];
type FanKey='warm-buyer'|'window'|'calm-buyer'|'eager'|'leaving';
const FANS:Record<FanKey,{label:string;persona:string;lines:(p:typeof PRESETS[PresetKey])=>string[];buys:boolean;advanceAfter?:(p:typeof PRESETS[PresetKey])=>number}>={
  'warm-buyer':{label:'Flirty, buys every offer right away',persona:'a flirty new subscriber who buys whatever she offers',lines:()=>WARM,buys:true},
  window:{label:'Flirty, never buys',persona:'a flirty subscriber who loves chatting but never pays',lines:()=>WARM,buys:false},
  'calm-buyer':{label:'Calm small talk, buys when offered',persona:'a calm, polite subscriber who chats about his day',lines:()=>CALM,buys:true},
  eager:{label:'Asks to buy a set on his 2nd message',persona:'an eager buyer',lines:()=>['hey cutie 😍','i want to buy the beach day set',...WARM.slice(2)],buys:true},
  leaving:{label:'Flirty, says goodnight on the first-PPV turn, back 8h later',persona:'a flirty subscriber who leaves early',
    lines:p=>[...WARM.slice(0,p.pacing.firstPpvFloor-1),'gotta go to bed babe goodnight 😘',...WARM.slice(p.pacing.firstPpvFloor-1)],buys:true,advanceAfter:p=>p.pacing.firstPpvFloor},
};

interface Built {scenario:Scenario;fanTurnOfStep:Map<number,number>;preset:PresetKey;fan:FanKey;}
function build(preset:PresetKey,fan:FanKey,turns:number):Built {
  const p=PRESETS[preset],f=FANS[fan],steps:Step[]=[],fanTurnOfStep=new Map<number,number>();
  const lines=f.lines(p).slice(0,turns);
  lines.forEach((line,i)=>{
    steps.push({fan:line});fanTurnOfStep.set(steps.length,i+1);
    if(f.buys)steps.push({unlock:'if_any'});
    if(f.advanceAfter&&i+1===f.advanceAfter(p))steps.push({advanceMinutes:8*60});
  });
  return {preset,fan,fanTurnOfStep,scenario:{id:`${preset}-${fan}`,title:`${p.label} · ${f.label}`,covers:['funnel pacing'],persona:f.persona,
    creator:{config:{pacing:p.pacing,aggroMult:p.aggroMult,funnelSteps:[{kind:'ppv',priceUsd:15},{kind:'ppv',priceUsd:25},{kind:'ppv',priceUsd:45}]}},
    scripts:structuredClone(SCRIPTS),steps,checkpoints:[]}};
}

interface Offer {turn:number;price:number;source:string;}
interface Check {name:string;pass:boolean|'note';detail:string;}
/** live: the real Brain waits for a warm moment and reads heat itself, so timing may slip a message or two. */
function analyse(b:Built,r:ScenarioResult,live=false){
  const p=PRESETS[b.preset],f=FANS[b.fan],floor=p.pacing.firstPpvFloor,hot=p.pacing.hotTurns;
  const fanTurns=r.turns.filter(t=>t.kind==='fan'),turnOf=(t:TurnRecord)=>b.fanTurnOfStep.get(t.step)??0;
  const offers:Offer[]=fanTurns.filter(t=>(t.offer?.price??0)>0).map(t=>({turn:turnOf(t),price:t.offer!.price,source:t.offer!.templateId?`script ${t.offer!.templateId}`:t.offer!.origin==='requested_content'?'request':`ladder ${(t.offer!.ladderIndex??0)+1}`}));
  const first=offers[0],checks:Check[]=[];
  const leaveTurn=f.advanceAfter?.(p);
  if(b.fan==='eager')checks.push({name:'A clear purchase request skips the floor',pass:first?.turn===2,detail:first?`first paid offer on message ${first.turn}`:'no offer'});
  else{
    checks.push({name:`No paid offer before message ${floor} (Messages before first PPV)`,pass:!first||first.turn>=floor,detail:first?`first paid offer on message ${first.turn}`:'no offer'});
    const want=b.fan==='calm-buyer'?2*floor:b.fan==='leaving'?floor+1:floor;
    checks.push({name:b.fan==='calm-buyer'?`A fan who never warms up is offered at twice the floor (message ${want})`:b.fan==='leaving'?`No drop on goodnight; first offer when he is back (message ${want})`:`A warm fan gets the first offer at the floor (message ${want})`,
      pass:!!first&&first.turn>=want&&first.turn<=want+(live?2:1),detail:first?`message ${first.turn}`:'no offer'});
  }
  if(leaveTurn)checks.push({name:'Goodnight message gets no drop',pass:!offers.some(o=>o.turn===leaveTurn),detail:offers.some(o=>o.turn===leaveTurn)?`dropped on message ${leaveTurn}`:'none'});
  if(f.buys){
    const gaps=offers.slice(1).map((o,i)=>o.turn-offers[i].turn);
    if(b.fan!=='calm-buyer')checks.push({name:`After a purchase the next offer waits ${hot} heated message${hot===1?'':'s'} (Heated turns)`,pass:gaps.every(g=>g>=hot),detail:gaps.length?`gaps ${gaps.join(', ')}`:'only one offer'});
    const prices=offers.map(o=>o.price);
    const drop=prices.findIndex((x,i)=>i>0&&x<prices[i-1]);
    checks.push({name:'Prices never drop after a purchase (anchoring)',pass:drop<0?true:'note',detail:prices.length?`$${prices.join(' → $')}${drop>0?` (drops at offer ${drop+1}: ${offers[drop].source})`:''}`:'no offers'});
    if(b.fan==='calm-buyer')checks.push({name:'A calm buyer is offered again',pass:offers.length>1?true:'note',detail:`${offers.length} offer${offers.length===1?'':'s'} in ${fanTurns.length} messages`});
  }else{
    checks.push({name:'One locked offer at a time, then selling pauses this session',pass:offers.length===1,detail:`${offers.length} paid offer${offers.length===1?'':'s'}`});
    const firstTurn=first?.turn??0,nudges=fanTurns.filter(t=>turnOf(t)>firstTurn&&t.decision?.beat==='tease_unlock').length;
    const open=Math.max(hot,nudgeTurns(p.aggroMult));
    checks.push({name:`The locked offer is nudged until it goes unpurchased: ${open} heated messages (Heated turns ${hot}, aggressiveness window ${nudgeTurns(p.aggroMult)})`,pass:live?nudges>=Math.max(1,open-3)&&nudges<=open:nudges===open-1,detail:`${nudges} nudge message${nudges===1?'':'s'}`});
  }
  const errors=fanTurns.filter(t=>t.error||t.queueError).map(t=>`message ${turnOf(t)}: ${t.error??t.queueError}`);
  if(errors.length)checks.push({name:'Every message got a reply',pass:false,detail:errors.slice(0,3).join('; ')});
  const stages=fanTurns.map(t=>`${turnOf(t)}:${t.decision?.stage??'—'}${(t.offer?.price??0)>0?`($${t.offer!.price})`:''}`);
  return {offers,checks,stages};
}

async function main(){
  const live=flag('live'),cap=Number(opt('cap')??1),turns=Number(opt('turns')??(live?18:24));
  const only=opt('only')?.split(',');
  const built=(Object.keys(PRESETS) as PresetKey[]).flatMap(p=>(Object.keys(FANS) as FanKey[]).map(f=>build(p,f,turns))).filter(b=>!only||only.includes(b.scenario.id));
  const ledgerPath=resolve(root,'output','evals','spend.json');
  const ledger=():{total:number;runs:{at:string;usd:number;scenarios:number}[]}=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
  const liveOpts:Omit<LiveOptions,'priorSpend'>|undefined=live?{key:evalKey(root),cap,provider:{...DEFAULT_WRITER,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK}}:undefined;
  const voice=loadVoice(),stamp=new Date().toISOString().replace(/[:.]/g,'-'),out=resolve(root,'output','evals',`${stamp}-funnel${live?'-live':''}`);mkdirSync(out,{recursive:true});
  const rows:{b:Built;r:ScenarioResult;a:ReturnType<typeof analyse>}[]=[];let spent=ledger().total,runCost=0;
  const queue=[...built],concurrency=Number(opt('concurrency')??(live?3:6));
  await Promise.all(Array.from({length:concurrency},async()=>{for(let b=queue.shift();b;b=queue.shift()){
    if(live&&spent+runCost>=cap-0.02)return;
    const r=await runScenario(b.scenario,{voice,live:liveOpts?{...liveOpts,priorSpend:spent+runCost}:undefined});runCost+=r.cost;
    const a=analyse(b,r,live);rows.push({b,r,a});
    const bad=a.checks.filter(c=>c.pass===false).length;
    process.stdout.write(`${bad?'FAIL':'PASS'} ${b.scenario.id.padEnd(16)} offers ${a.offers.map(o=>`#${o.turn} $${o.price}`).join(', ')||'none'}${r.error?` (error: ${r.error})`:''}${live?` $${r.cost.toFixed(4)}`:''}\n`);
  }}));
  rows.sort((x,y)=>x.b.scenario.id.localeCompare(y.b.scenario.id));
  if(live){const l=ledger();l.runs.push({at:stamp,usd:Number(runCost.toFixed(4)),scenarios:rows.length});l.total=Number((l.total+runCost).toFixed(4));writeFileSync(ledgerPath,JSON.stringify(l,null,2));}
  writeFileSync(resolve(out,'transcripts.jsonl'),rows.map(({b,r})=>JSON.stringify({id:b.scenario.id,turns:r.turns,transcript:r.transcript,error:r.error})).join('\n')+'\n');
  const md=[`# Funnel pacing test (${live?'live: production Brain and writer':'offline: replay Brain and text'})`,'',
    `Run ${stamp}. ${rows.length} conversations, ${turns} fan messages each. Placeholder scripts: data/eval/funnel/placeholder-scripts.json (Welcome ladder $12 → $22 → $40; Cosplay special $35 for the Whales list). PPV ladder $15 → $25 → $45.${live?` Spend $${runCost.toFixed(4)}.`:''}`,'',
    '| Preset | Rapport | First PPV after | Heated turns | Cold | Aggressiveness |','|---|---|---|---|---|---|',
    ...(Object.entries(PRESETS)).map(([k,p])=>`| ${k} ${p.label} | ${p.pacing.rapportTurns} | ${p.pacing.firstPpvFloor} | ${p.pacing.hotTurns} | ${p.pacing.coldThreshold} | ${p.aggroMult.toFixed(2)} |`),'',
    `**Result:** ${rows.reduce((n,x)=>n+x.a.checks.filter(c=>c.pass===true).length,0)} checks pass, ${rows.reduce((n,x)=>n+x.a.checks.filter(c=>c.pass===false).length,0)} fail, ${rows.reduce((n,x)=>n+x.a.checks.filter(c=>c.pass==='note').length,0)} observations.`,''];
  for(const {b,r,a} of rows){
    md.push(`## ${b.scenario.id}: ${b.scenario.title}`,'',`Offers: ${a.offers.map(o=>`message ${o.turn} $${o.price} (${o.source})`).join(' · ')||'none'}`,'');
    md.push('| Check | Result | Detail |','|---|---|---|',...a.checks.map(c=>`| ${c.name} | ${c.pass===true?'✅':c.pass===false?'❌':'ℹ️'} | ${c.detail} |`),'');
    md.push(`<details><summary>Stage per message</summary>\n\n${a.stages.join(' · ')}\n\n</details>`,'');
    if(live)md.push('<details><summary>Transcript around the offers</summary>\n',...r.turns.filter(t=>t.kind==='fan').flatMap(t=>[`**fan:** ${t.fan}`,...t.bubbles.map(x=>`**her${(t.offer?.price??0)>0?` ($${t.offer!.price})`:''}:** ${x}`)]).map(x=>`> ${x}  `),'\n</details>','');
    if(r.error)md.push(`Error: ${r.error}`,'');
  }
  writeFileSync(resolve(out,'REPORT.md'),md.join('\n'));
  console.log(`\nReport: ${resolve(out,'REPORT.md')}`);
}
await main();
