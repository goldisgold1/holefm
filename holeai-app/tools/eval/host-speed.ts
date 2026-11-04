// AI host speed for the writer (owner 2026-10-13: "Test + switch hosts"): her real writer prompt from the most recent heated test
// chats on QA (read from a copy), sent to each host alone. Measures time per reply, refusals and cost, so a faster host for the same
// model can go first on the route. The fan side is the QA auto fans (simulated adults); nothing reaches a real fan.
//   npx tsx tools/eval/host-speed.ts [--hosts venice,deepinfra,...] [--prompts 2] [--parallel 1] [--model deepseek/deepseek-v3.2]
import {copyFileSync,existsSync,mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {Store} from '../../server/store.ts';
import {createApplication} from '../../server/app.ts';
import {WRITER_FORMAT} from '../../server/brain.ts';
import type {Conversation,Job} from '../../shared/types.ts';
import {evalKey} from './openrouter.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const hosts=(opt('hosts')??'venice,deepinfra,atlas-cloud,siliconflow,friendli,phala').split(',').filter(Boolean);
const model=opt('model')??'deepseek/deepseek-v3.2',count=Number(opt('prompts')??2),parallel=Number(opt('parallel')??1);
const from=resolve(root,opt('from')??'output/qa-voice-20261011/workspace.sqlite');
const dir=mkdtempSync(join(tmpdir(),'host-speed-')),copy=join(dir,'workspace.sqlite');
copyFileSync(from,copy);for(const x of ['-wal','-shm'])if(existsSync(from+x))copyFileSync(from+x,copy+x);
const store=new Store(copy),{app,engine}=await createApplication(store);
const prompts:{role:string;content:string}[][]=[];
try{
  const auto=new Set(store.all<Conversation>('conversation').filter(c=>c.playground?.auto).map(c=>c.id));
  const heated=store.all<Job>('job').filter(j=>auto.has(j.conversationId)&&j.decision&&((j as any).brain?.output??(j as any).brain)?.heat>=2).sort((a,b)=>b.createdAt-a.createdAt).slice(0,count);
  for(const j of heated){const conv=engine.conversation(j.conversationId);prompts.push(engine.context(conv,engine.creatorFor(conv),j.decision,(j as any).brain?.output??(j as any).brain).messages as any);}
}finally{await app.close();store.close();}
if(!prompts.length)throw new Error('No heated test replies on QA yet');
const key=evalKey(root),REFUSAL=/\b(?:i can'?t|i cannot|i'?m sorry|as an ai|not able to|unable to)\b/i;
console.log(`Writer prompts: ${prompts.length} (about ${Math.round(prompts.reduce((n,p)=>n+JSON.stringify(p).length,0)/prompts.length/4)} tokens each), model ${model}`);
const rows:string[]=['| host | answered | refused | median s | slowest s | $ per reply |','|---|---|---|---|---|---|'];
await Promise.all(hosts.map(async host=>{
  const ms:number[]=[];let ok=0,refused=0,cost=0;const errors:string[]=[];
  // --parallel N: each prompt sent N times at once (how the host holds up with several fans at the same time).
  await Promise.all(prompts.flatMap(p=>Array.from({length:parallel},()=>p)).map(async messages=>{
    const started=Date.now();
    try{
      const r=await fetch('https://openrouter.ai/api/v1/chat/completions',{method:'POST',signal:AbortSignal.timeout(120_000),headers:{Authorization:`Bearer ${key}`,'Content-Type':'application/json','X-OpenRouter-Title':'HoleAI host speed'},
        body:JSON.stringify({model,messages,max_tokens:500,temperature:0.8,usage:{include:true},response_format:WRITER_FORMAT,provider:{data_collection:'deny',require_parameters:true,allow_fallbacks:false,only:[host]}})});
      const body:any=await r.json().catch(()=>({}));
      if(!r.ok)throw new Error(`HTTP ${r.status} ${String(body?.error?.message??'').slice(0,80)}`);
      cost+=Number(body?.usage?.cost??0);const text=String(body?.choices?.[0]?.message?.content??'');
      let bubbles:string[]=[];try{bubbles=JSON.parse(text).bubbles??[];}catch{/* not JSON */}
      if(!bubbles.length||REFUSAL.test(bubbles.join(' ')))refused++;else ok++;
      ms.push(Date.now()-started);
    }catch(e){errors.push((e as Error).message.slice(0,90));}
  }));
  const sorted=[...ms].sort((a,b)=>a-b),med=sorted.length?sorted[Math.floor((sorted.length-1)/2)]/1000:NaN;
  rows.push(`| ${host} | ${ok}/${prompts.length*parallel} | ${refused} | ${med.toFixed(1)} | ${sorted.length?(sorted.at(-1)!/1000).toFixed(1):'–'} | ${(cost/Math.max(1,ms.length)).toFixed(4)} |${errors.length?` ${errors[0]}`:''}`);
}));
console.log(rows.join('\n'));
