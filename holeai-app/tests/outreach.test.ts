// Outreach (dev list #6, 2026-10-13): fans gone quiet (real fans only, big spenders first, dormant at 30 days) and mass message
// drafts in her voice through the API.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {quietFans,usualHour} from '../server/outreach.ts';
import {INITIAL_CONFIG,type Creator} from '../shared/types.ts';

const DAY=86_400_000;
const conv=(id:string,o:{lastFanAt:number;spentUsd?:number;real?:boolean})=>({id,creatorId:'c1',fan:{name:id,nickname:'',spentUsd:o.spentUsd},mode:'auto',
  state:{lastFanAt:o.lastFanAt,offers:[]},...(o.real===false?{playground:{placeholders:false}}:{platform:{kind:'stacked',linkedAt:0}})});

test('quiet fans: 3+ days without a message or purchase, big spenders first, dormant at 30 days, test chats left out',()=>{
  const store=new Store(':memory:');try{
    const now=Date.now();
    store.put('conversation','active',conv('active',{lastFanAt:now-DAY}),'c1');
    store.put('conversation','small',conv('small',{lastFanAt:now-5*DAY,spentUsd:10}),'c1');
    store.put('conversation','whale',conv('whale',{lastFanAt:now-8*DAY,spentUsd:400}),'c1');
    store.put('conversation','gone',conv('gone',{lastFanAt:now-40*DAY}),'c1');
    store.put('conversation','test',conv('test',{lastFanAt:now-9*DAY,real:false}),'c1');
    const r=quietFans(store,{now});
    assert.deepEqual(r.map(f=>f.conversationId),['whale','small','gone']);
    assert.equal(r[0].days,8);assert.equal(r[2].dormant,true);assert.equal(r[0].dormant,false);
    assert.deepEqual(r.map(f=>f.next),['personal','tease','mass'],'a big spender gets a person, a non-buyer a tease, dormant only mass');
    assert.equal(usualHour([Date.UTC(2026,0,1,21),Date.UTC(2026,0,2,21,30),Date.UTC(2026,0,3,9)]),21);assert.equal(usualHour([1]),undefined);
  }finally{store.close();}
});

test('mass drafts: three drafts in her voice from the writer model; a person picks one',async()=>{
  const seen:any[]=[];
  const transport=(async(_url:any,options:any)=>{const body=JSON.parse(options.body);seen.push(body);
    return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify({drafts:['heyy u 🙈','missed u today','  thinking about u  ','extra'] })}}],usage:{cost:0.0002}});}) as typeof fetch;
  const store=new Store(':memory:'),{app}=await createApplication(store,{transport});await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const req=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
    const her:Creator={id:'c1',name:'Scarlett',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG,voiceExamples:['omg hiii','u r so sweet']}};
    store.put('creator',her.id,her,her.id);
    const off=await req('POST','/api/outreach/draft',{creatorId:'c1',kind:'checkin'});assert.equal(off.statusCode,400,'no AI connected yet');
    await req('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5});
    const r=await req('POST','/api/outreach/draft',{creatorId:'c1',kind:'ppv',about:'new lingerie set',price:15});
    assert.equal(r.statusCode,200,r.body);assert.deepEqual(r.json().drafts,['heyy u 🙈','missed u today','thinking about u']);
    const sent=seen.at(-1);assert.equal(sent.response_format.json_schema.name,'mass_drafts');
    assert.match(sent.messages[0].content,/caption of a paid/);assert.match(sent.messages[1].content,/new lingerie set/);assert.match(sent.messages[1].content,/\$15/);
    const quiet=await req('GET','/api/outreach/quiet');assert.equal(quiet.statusCode,200);assert.deepEqual(quiet.json().fans,[]);
  }finally{await app.close();store.close();}
});
