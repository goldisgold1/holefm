// End to end on Stacked: a pilot fan chats with the AI through the Stacked API (the in-memory mock in tools/stacked-mock.ts),
// with the production Brain and writer. Covers poll → Brain → policy → writer → outbox → live send → PPV → purchase → payment
// match → next step. Nothing reaches a real fan. Spend is added to output/evals/spend.json.
//   npx tsx tools/eval/stacked-e2e.ts [--turns 14] [--no-buy]
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {randomUUID} from 'node:crypto';
import {Store} from '../../server/store.ts';
import {createApplication} from '../../server/app.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../../server/pipeline.ts';
import {createStackedMock} from '../stacked-mock.ts';
import {loadVoice} from './base.ts';
import {evalKey} from './openrouter.ts';
import type {Conversation,Job,Message,Script} from '../../shared/types.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const turns=Number(opt('turns')??14),buys=!args.includes('--no-buy');
const FAN=['omg hiii 😍 ur even prettier in dms','haha ur so cute','what are u up to tonight babe','i missed u today babe','ur making me blush 😏','tell me something naughty babe','kiss kiss 😘','ur so sexy honestly','mmm that sounds spicy','ur such a tease babe','i want u so bad babe','u turn me on so much','dont stop babe','ur gorgeous fr','babe ur killing me 😍','mmm tell me more babe'];
const sleep=(ms:number)=>new Promise(r=>setTimeout(r,ms));

const mock=createStackedMock(),store=new Store(':memory:');
const {app,engine,sync}=await createApplication(store,{envKey:evalKey(root),stackedKey:mock.token,stackedFetch:mock.fetch as typeof fetch});
await app.ready();
const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
const call=async(method:string,url:string,payload?:unknown)=>{const r=await app.inject({method:method as 'GET',url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload:payload as object})});if(r.statusCode>=400)throw new Error(`${method} ${url}: ${r.body}`);return r.json();};
try{
  await call('PUT','/api/provider',{enabled:true,...DEFAULT_WRITER,dailyLimit:1,totalLimit:1,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK});
  const {accounts}=await call('GET','/api/stacked/accounts'),id=accounts[0].id;
  // Her settings: default pacing, her voice, the placeholder Welcome ladder on the Stacked vault, two items for the ladder.
  await call('PUT',`/api/creators/${id}/config`,{...loadVoice(),creatorName:'Luna',replySpeed:'instant',humanChatters:false,vaultAutoSelect:true,aggroMult:1,
    pacing:{rapportTurns:4,firstPpvFloor:6,hotTurns:3,coldThreshold:5},funnelSteps:[{kind:'ppv',priceUsd:15},{kind:'ppv',priceUsd:25},{kind:'ppv',priceUsd:45}]});
  await sync.sync(id);
  const describe:Record<string,[string,number]>={ast_1:['morning selfies in bed, oversized tee',1],ast_2:['mirror set in a little black dress',1],ast_3:['beach tease clip in a bikini',2],ast_4:['lingerie try-on, black lace and a red set',2],ast_6:['bed pics, late at night',2]};
  const catalog=(await call('GET',`/api/creators/${id}/catalog`)).map((m:any)=>describe[m.id]?{...m,name:m.name,description:describe[m.id][0],heat:describe[m.id][1],approved:true}:m);
  await call('PUT',`/api/creators/${id}/catalog`,catalog);
  const placeholder:Script[]=JSON.parse(readFileSync(resolve(root,'data','eval','funnel','placeholder-scripts.json'),'utf8')).scripts;
  const welcome={...placeholder[0],accountId:id,templates:placeholder[0].templates.map(t=>({...t,media:t.media.map(m=>({id:{'beach-set':'ast_1','lingerie-set':'ast_4','late-night':'ast_6'}[m.id]??m.id}))}))};
  await call('PUT',`/api/creators/${id}/scripts`,[welcome]);
  await call('PUT','/api/stacked/config',{pilotFanUserIds:['fan_josh'],liveSend:true});
  await sync.sync(id);
  const conv=store.all<Conversation>('conversation',id).find(c=>c.platform?.fanUserId==='fan_josh')!;
  await call('PATCH',`/api/conversations/${conv.id}`,{mode:'auto'});
  const chat=()=>mock.state.chats.find((c:any)=>c.channelUrl==='dm_fan_josh');
  let seen=chat().messages.length;
  const log:{fan:string;her:{text:string;kind?:string}[];offer?:string;bought?:string}[]=[],problems:string[]=[];
  async function drain(){
    for(let i=0;i<240;i++){
      await engine.tick();await sync.flush();
      const busy=store.all<Job>('job').some(j=>j.conversationId===conv.id&&['pending','generating','queued'].includes(j.status));
      const outbox=store.all<any>('outbox').some(o=>['pending','sending'].includes(o.status));
      if(!busy&&!outbox&&i>1)return;
      await sleep(500);
    }
    problems.push('A reply did not finish within 2 minutes');
  }
  for(const line of FAN.slice(0,turns)){
    mock.fanSays('fan_josh',line);
    await sync.poll();await drain();
    const fresh=chat().messages.slice(seen);seen=chat().messages.length;
    const entry:typeof log[number]={fan:line,her:fresh.filter((m:any)=>m.userId==='cr_luna').map((m:any)=>({text:m.text,kind:m.customType||undefined}))};
    const ppv=fresh.find((m:any)=>m.customType==='PPV_IMAGE');
    if(ppv){const p=JSON.parse(ppv.data);entry.offer=`$${p.price.unitAmount/100} (fan pays ${p.price.display})`;
      if(buys){mock.purchase(p.ppvMessagePublicId);await sync.poll();entry.bought=store.all<any>('purchase').length?'matched to the offer':'not matched';}}
    if(!entry.her.length)problems.push(`No reply to "${line}"`);
    log.push(entry);process.stdout.write(`${entry.her.length?'✓':'✗'} ${line}${entry.offer?`  → PPV ${entry.offer}${entry.bought?`, bought (${entry.bought})`:''}`:''}\n`);
  }
  const jobs=store.all<Job>('job').filter(j=>j.conversationId===conv.id),cost=jobs.reduce((n,j)=>n+(j.cost??0),0);
  const state=store.get<Conversation>('conversation',conv.id)!.state,outbox=store.all<any>('outbox');
  const ledgerPath=resolve(root,'output','evals','spend.json'),ledger=existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
  const stamp=new Date().toISOString().replace(/[:.]/g,'-');ledger.runs.push({at:`${stamp}-stacked-e2e`,usd:Number(cost.toFixed(4)),scenarios:1});ledger.total=Number((ledger.total+cost).toFixed(4));writeFileSync(ledgerPath,JSON.stringify(ledger,null,2));
  const out=resolve(root,'output','evals',`${stamp}-stacked-e2e`);mkdirSync(out,{recursive:true});
  const calls=mock.state.calls.filter((c:string)=>!c.startsWith('GET'));
  const md=[`# Stacked end to end (production Brain and writer, Stacked mock)`,'',
    `${log.length} fan messages to a pilot fan. Default pacing (first PPV after 6, heated turns 3), placeholder Welcome ladder ($12 → $22 → $40) on Stacked vault items, ladder $15 → $25 → $45. Model spend $${cost.toFixed(4)}.`,'',
    `- Replies sent through Stacked: ${outbox.filter((o:any)=>o.status==='sent').length} (outbox: ${[...new Set(outbox.map((o:any)=>o.status))].join(', ')})`,
    `- Paid messages: ${log.filter(l=>l.offer).map(l=>l.offer).join(', ')||'none'}; purchases matched in HoleAI: ${state.purchases}`,
    `- Stacked write calls: ${calls.length} (${[...new Set(calls.map((c:string)=>c.replace(/dm_\w+/,'{chat}')))].join(', ')})`,
    `- Problems: ${problems.join('; ')||'none'}`,'','## What the fan saw','',
    ...log.flatMap(l=>[`> **fan:** ${l.fan}  `,...l.her.map(h=>`> **her${h.kind==='PPV_IMAGE'?` (PPV ${l.offer})`:''}:** ${h.text}  `),...(l.bought?[`> *(he buys: ${l.bought})*  `]:[]),'>']),''];
  writeFileSync(resolve(out,'REPORT.md'),md.join('\n'));
  writeFileSync(resolve(out,'run.json'),JSON.stringify({log,problems,state,outbox,calls,jobs:jobs.map(j=>({status:j.status,stage:j.decision?.stage,offer:j.decision?.offer?.price,cost:j.cost,error:j.error}))},null,2));
  console.log(`\n${problems.length?'Problems: '+problems.join('; '):'No problems'} · spend $${cost.toFixed(4)}\nReport: ${resolve(out,'REPORT.md')}`);
}finally{await app.close();store.close();}
