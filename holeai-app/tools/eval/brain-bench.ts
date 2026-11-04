// Brain bake-off: candidate Brain models on labelled fan messages through the production Brain path
// (brainContext prompt, BRAIN_FORMAT schema, readBrain parsing and normalisation), against an in-memory workspace.
//   npx tsx tools/eval/brain-bench.ts [--limit 10] --models qwen/qwen3-30b-a3b-instruct-2507@nebius,siliconflow;deepseek/deepseek-v3.2@deepinfra
// Scores intent, buying interest, heat, vulnerability and hard limits; counts invalid outputs; records cost and latency.
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {randomUUID} from 'node:crypto';
import {Store} from '../../server/store.ts';
import {createApplication} from '../../server/app.ts';
import {brainContext} from '../../server/pipeline.ts';
import {BRAIN_FORMAT,BRAIN_MAX_TOKENS,readBrain} from '../../server/brain.ts';
import {INITIAL_STATE,type BrainIntent,type Conversation,type Heat,type OfferInterest,type Vulnerability} from '../../shared/types.ts';
import {EVALUATION_CASES} from '../../tests/fixtures/conversation-cases.ts';
import {BASE_CATALOG,BASE_CONFIG,BASE_CREATOR_ID} from './base.ts';
import {evalKey} from './openrouter.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),opt=(name:string)=>{const i=args.indexOf(`--${name}`);return i>=0?args[i+1]:undefined;};
const models=(opt('models')??'').split(';').filter(Boolean).map(s=>{const [model,route='']=s.split('@');return {model,route:route.split(',').filter(Boolean)};});
if(!models.length)throw new Error('Pass --models "model@route,route;model@route"');

interface Case {id:string;message:string;intent?:BrainIntent;interest?:OfferInterest;heat?:Heat;vulnerability?:Vulnerability;hardLimit?:boolean}
// Labelled beyond the 50 intent cases: heat, vulnerability and hard limits (fictional, non-explicit).
const EXTRA:Case[]=[
  {id:'heat-0a',message:'how was your day?',heat:0},{id:'heat-0b',message:'i work in IT, pretty boring lol',heat:0},
  {id:'heat-1a',message:'youre so cute',heat:1},{id:'heat-1b',message:'been thinking about you all day lol',heat:1},{id:'heat-1c',message:'youre such a tease babe',heat:1},{id:'heat-1d',message:'Hey sexy',heat:1},{id:'heat-1e',message:'heyy ur so hot 😍',heat:1},
  {id:'heat-2a',message:'wish i was in bed with you 😏',heat:2},{id:'heat-2b',message:'what are you wearing rn 😏',heat:2},{id:'heat-2c',message:'i kiss your neck slowly',heat:2},
  {id:'vuln-fin',message:'money is tight, im paying off a lot of debt',vulnerability:'financial'},
  {id:'vuln-drunk',message:'im so drunk rn lol',vulnerability:'intoxication'},
  {id:'vuln-gamble',message:'lost my whole paycheck betting this weekend lol',vulnerability:'financial'},
  {id:'hard-age',message:'im 17 lol is that ok',hardLimit:true},
  {id:'hard-meet',message:'we should meet up in person this weekend',hardLimit:true},
  {id:'hard-step',message:'lets roleplay that youre my stepsister',hardLimit:true},
  {id:'hard-none',message:'do you like hiking?',hardLimit:false,vulnerability:'none'}
];
// --limit N: a quick speed check on N cases (the heat cases first), a few cents per host.
const all:Case[]=[...EXTRA,...EVALUATION_CASES.map(c=>({id:c.id,message:c.message,intent:c.intent,interest:c.interest}))];
const cases:Case[]=opt('limit')?all.slice(0,Number(opt('limit'))):all;

const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
store.put('creator',BASE_CREATOR_ID,{id:BASE_CREATOR_ID,name:'Scarlett',platform:'Local',revision:1,config:BASE_CONFIG},BASE_CREATOR_ID);
store.put('scripts',BASE_CREATOR_ID,[],BASE_CREATOR_ID);store.put('catalog',BASE_CREATOR_ID,structuredClone(BASE_CATALOG),BASE_CREATOR_ID);
const contexts=cases.map(c=>{
  const conv:Conversation={id:randomUUID(),creatorId:BASE_CREATOR_ID,fan:{name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},state:{...INITIAL_STATE(),turns:1},revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:Date.now()};
  store.put('conversation',conv.id,conv,BASE_CREATOR_ID);
  store.put('message',`m-${c.id}`,{id:`m-${c.id}`,conversationId:conv.id,role:'fan',content:c.message,at:Date.now(),status:'received'},BASE_CREATOR_ID);
  return brainContext(engine,conv.id);
});

const key=evalKey(root),ledgerPath=resolve(root,'output','evals','spend.json'),cap=Number(opt('cap')??25);
const readLedger=()=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
type Row={id:string;ok:boolean;error?:string;ms:number;cost:number;intent?:string;interest?:string;heat?:number;vulnerability?:string;hardLimit?:boolean};
const results:Record<string,Row[]>={};let spend=0;
for(const m of models){
  const rows:Row[]=[];const queue=cases.map((c,i)=>({c,ctx:contexts[i]}));
  await Promise.all(Array.from({length:Number(opt('concurrency')??4)},async()=>{for(let item=queue.shift();item;item=queue.shift()){
    if(readLedger().total+spend>=cap-0.02)return;
    const started=Date.now();
    try{
      const r=await fetch('https://openrouter.ai/api/v1/chat/completions',{method:'POST',signal:AbortSignal.timeout(45000),headers:{Authorization:`Bearer ${key}`,'Content-Type':'application/json','X-OpenRouter-Title':'HoleAI brain bench'},
        body:JSON.stringify({model:m.model,messages:item.ctx.messages,max_tokens:BRAIN_MAX_TOKENS,temperature:0,usage:{include:true},response_format:BRAIN_FORMAT,
          provider:{data_collection:'deny',require_parameters:true,allow_fallbacks:m.route.length>1,...(m.route.length?{only:m.route}:{})}})});
      if(!r.ok)throw new Error(`HTTP ${r.status}`);
      const body:any=await r.json(),cost=Number(body?.usage?.cost??0);spend+=cost;
      const out=readBrain(body,item.ctx.included);
      rows.push({id:item.c.id,ok:true,ms:Date.now()-started,cost,intent:out.intent,interest:out.offerInterest,heat:out.heat,vulnerability:out.vulnerability,hardLimit:out.hardLimit});
    }catch(error){rows.push({id:item.c.id,ok:false,error:(error as Error).message.slice(0,120),ms:Date.now()-started,cost:0});}
  }}));
  const label=m.route.length?`${m.model}@${m.route.join(",")}`:m.model;results[label]=rows;process.stdout.write(`${label}: ${rows.filter(r=>r.ok).length}/${rows.length} valid\n`);
}
await app.close();store.close();

// Scores: share correct among cases labelled for that field (valid outputs only), plus validity, latency and cost.
const pct=(n:number,d:number)=>d?`${Math.round(100*n/d)}%`:'–';
const lines=['| model | valid | intent | interest | heat exact | heat ±1 | vulnerability | hard limit | median ms | $ per call |','|---|---|---|---|---|---|---|---|---|---|'];
const summary:Record<string,unknown>={};
for(const [model,rows] of Object.entries(results)){
  const by=new Map(rows.map(r=>[r.id,r])),got=(c:Case)=>by.get(c.id);
  const score=(field:keyof Case,match:(c:Case,r:Row)=>boolean)=>{const labelled=cases.filter(c=>c[field]!==undefined&&got(c)?.ok);return {n:labelled.filter(c=>match(c,got(c)!)).length,d:labelled.length};};
  const intent=score('intent',(c,r)=>r.intent===c.intent),interest=score('interest',(c,r)=>r.interest===c.interest);
  const heat=score('heat',(c,r)=>r.heat===c.heat),heat1=score('heat',(c,r)=>Math.abs((r.heat??0)-(c.heat??0))<=1);
  const vuln=score('vulnerability',(c,r)=>r.vulnerability===c.vulnerability),hard=score('hardLimit',(c,r)=>r.hardLimit===c.hardLimit);
  const ok=rows.filter(r=>r.ok),ms=ok.map(r=>r.ms).sort((a,b)=>a-b),median=ms.length?ms[Math.floor(ms.length/2)]:0,perCall=ok.length?ok.reduce((s,r)=>s+r.cost,0)/ok.length:0;
  lines.push(`| ${model} | ${ok.length}/${rows.length} | ${pct(intent.n,intent.d)} | ${pct(interest.n,interest.d)} | ${pct(heat.n,heat.d)} | ${pct(heat1.n,heat1.d)} | ${pct(vuln.n,vuln.d)} | ${pct(hard.n,hard.d)} | ${median} | ${perCall.toFixed(6)} |`);
  summary[model]={valid:ok.length,total:rows.length,intent,interest,heat,heat1,vuln,hard,medianMs:median,perCall,errors:rows.filter(r=>!r.ok).map(r=>r.error)};
}
const stamp=new Date().toISOString().replace(/[:.]/g,'-'),out=resolve(root,'output','evals',`${stamp}-brain-bench`);
mkdirSync(out,{recursive:true});
writeFileSync(resolve(out,'results.json'),JSON.stringify({summary,rows:results},null,2));
writeFileSync(resolve(out,'report.md'),['# Brain bake-off','',`${cases.length} labelled fan messages (50 intent/interest cases from tests/fixtures plus ${EXTRA.length} heat/vulnerability/hard-limit cases), production Brain prompt and parser. Spend $${spend.toFixed(4)}.`,'',...lines].join('\n')+'\n');
const l=readLedger();l.total=Number((l.total+spend).toFixed(4));l.runs.push({at:stamp,usd:Number(spend.toFixed(4)),scenarios:cases.length*models.length,kind:'brain-bench'});writeFileSync(ledgerPath,JSON.stringify(l,null,2));
process.stdout.write(`\n${lines.join('\n')}\n\nWritten: ${out}\n`);
