// tg-accounts-1111: one bot, two Telegram accounts, each owned by ONE model. Mocked Telegram, no network, fictional data.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {INITIAL_CONFIG,type Conversation,type Creator} from '../shared/types.ts';

const HER=111,HER2=333,FAN=222,CONN='bc_1',CONN2='bc_2',TOKEN='123:telegram_fixture_not_real';
const mk=(id:string,name:string):Creator=>({id,name,platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'instant',nudgeEnabled:false}});
const first=mk('tg-first','Luna'),second=mk('tg-second','Vera');
const USERS:Record<string,number>={[CONN]:HER,[CONN2]:HER2};

async function fixture(){
  const tg:{method:string;body:any}[]=[];let updates:any[]=[],nextMsg=500;
  const json=(data:any)=>new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});
  const telegramFetch=async(url:string,init:RequestInit)=>{
    const method=url.split('/').pop()!;let body:any=init.body;
    if(body instanceof FormData){const o:any={};for(const [k,v] of body.entries())o[k]=typeof v==='string'?v:'<file>';body=o;}else if(typeof body==='string')body=JSON.parse(body);
    tg.push({method,body});
    if(method==='getMe')return json({ok:true,result:{id:999,is_bot:true,first_name:'helper',username:'helper_bot'}});
    if(method==='getBusinessConnection')return json({ok:true,result:{id:body.business_connection_id,user:{id:USERS[body.business_connection_id],first_name:'Her'},user_chat_id:USERS[body.business_connection_id],date:1,is_enabled:true,rights:{can_reply:true}}});
    if(method==='getUpdates')return json({ok:true,result:updates.filter(u=>body.offset===undefined||u.update_id>=body.offset)});
    return json({ok:true,result:method==='sendChatAction'?true:{message_id:nextMsg++,date:1,chat:{id:FAN,type:'private'}}});
  };
  const store=new Store(':memory:');
  const {app,telegram}=await createApplication(store,{telegramToken:TOKEN,telegramFetch:telegramFetch as any});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any,page?:string)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf,...(page?{'x-holeai-tg-page':page}:{})},...(payload===undefined?{}:{payload})});
  for(const c of [first,second]){store.put('creator',c.id,structuredClone(c),c.id);store.put('scripts',c.id,[],c.id);store.put('catalog',c.id,[],c.id);}
  const connect=(id:number,conn:string,user:number,name:string)=>updates.push({update_id:id,business_connection:{id:conn,user:{id:user,first_name:name},user_chat_id:user,date:1,is_enabled:true,rights:{can_reply:true}}});
  const fan=(id:number,conn:string,text:string)=>updates.push({update_id:id,business_message:{message_id:id,date:1_700_000_000,business_connection_id:conn,chat:{id:FAN,type:'private',first_name:'Ryan'},from:{id:FAN,first_name:'Ryan'},text}});
  const chats=(creatorId:string)=>store.all<Conversation>('conversation',creatorId).filter(c=>c.platform?.kind==='telegram');
  // The first model's account, as it is live today: connected, picked, 18+ channel confirmed.
  connect(1,CONN,HER,'Luna');
  assert.equal((await request('PUT','/api/telegram/config',{creatorId:first.id,ageGatedFunnel:true})).statusCode,200);
  fan(2,CONN,'hi luna');await telegram.poll();
  return {tg,store,telegram,request,connect,fan,chats,close:async()=>{await app.close();store.close();}};
}
const sentTo=(f:any,conn:string)=>f.tg.filter((x:any)=>x.method==='sendMessage'&&x.body.business_connection_id===conn).length;

test('the first account works as before; a NEW account is nobody\'s until a person gives it a model',async()=>{
  const f=await fixture();
  try{
    assert.equal(f.chats(first.id).length,1,'the first model has her chat');
    f.connect(3,CONN2,HER2,'Vera');f.fan(4,CONN2,'hi vera');await f.telegram.poll();
    assert.equal(f.chats(first.id).length,1,'her fan did NOT become a chat of the first model');
    assert.equal(f.chats(second.id).length,0);
    assert.equal(f.store.byConversation<any>('message',f.chats(first.id)[0].id).some((m:any)=>/vera/.test(m.content)),false,'his words are not in the first model\'s chat');
    assert.equal(f.store.all<any>('telegram_seen').length,0,'nothing about him is kept');
    const p=(await f.request('GET','/api/telegram/pages')).json();
    assert.deepEqual(p.waiting.map((w:any)=>w.userId),[String(HER2)],'the dashboard shows the account waiting for a model');
    assert.deepEqual(p.pages.map((x:any)=>[x.creatorId,x.primary]),[[first.id,true]]);
  }finally{await f.close();}
});

test('assigning: only a waiting account, only a model without a Telegram account, and it starts switched off',async()=>{
  const f=await fixture();
  try{
    f.connect(3,CONN2,HER2,'Vera');await f.telegram.poll();
    assert.equal((await f.request('PUT',`/api/telegram/accounts/${HER}`,{creatorId:second.id})).statusCode>=400,true,'the first model\'s account cannot be given away');
    assert.equal((await f.request('PUT',`/api/telegram/accounts/${HER2}`,{creatorId:first.id})).statusCode>=400,true,'a model cannot hold two Telegram accounts');
    assert.equal((await f.request('PUT',`/api/telegram/accounts/${HER2}`,{creatorId:'nobody'})).statusCode>=400,true,'an unknown model is refused');
    assert.equal((await f.request('PUT','/api/telegram/accounts/777',{creatorId:second.id})).statusCode>=400,true,'an account that never connected is refused');
    const r=await f.request('PUT',`/api/telegram/accounts/${HER2}`,{creatorId:second.id});assert.equal(r.statusCode,200);
    const page=r.json().pages.find((x:any)=>x.creatorId===second.id);
    assert.equal(page.liveSend,false);assert.equal(page.ageGate,false);assert.equal(r.json().waiting.length,0);
    assert.equal((await f.request('PUT',`/api/telegram/accounts/${HER2}`,{creatorId:second.id})).statusCode>=400,true,'assigned once');
    // no 18+ confirmation for HER account yet: his message is not read, only who wrote is kept, under HER
    f.fan(5,CONN2,'hi vera');await f.telegram.poll();
    assert.equal(f.chats(second.id).length,0,'the first model\'s 18+ confirmation does not open the second account');
    assert.equal(f.store.all<any>('telegram_seen',second.id).length,1);assert.equal(f.store.all<any>('telegram_seen',first.id).length,0);
  }finally{await f.close();}
});

test('each model has her own chats, her own 18+ confirmation and her own Live switch',async()=>{
  const f=await fixture();
  try{
    f.connect(3,CONN2,HER2,'Vera');await f.telegram.poll();
    await f.request('PUT',`/api/telegram/accounts/${HER2}`,{creatorId:second.id});
    assert.equal((await f.request('PUT','/api/telegram/config',{ageGatedFunnel:true,ageGateNote:'her channel is 18+'},second.id)).statusCode,200);
    f.fan(6,CONN2,'hi vera');await f.telegram.poll();
    assert.equal(f.chats(second.id).length,1,'her fan is HER chat');assert.equal(f.chats(first.id).length,1,'the same man writing both models is two chats, one each');
    assert.notEqual(f.chats(second.id)[0].id,f.chats(first.id)[0].id);
    assert.equal(f.chats(second.id)[0].platform!.businessConnectionId,CONN2);
    // the dashboard: the old routes show the first model; the same routes with her page show only her
    const mine=(await f.request('GET','/api/telegram/chats')).json(),hers=(await f.request('GET','/api/telegram/chats',undefined,second.id)).json();
    assert.deepEqual(mine.map((c:any)=>c.id),[f.chats(first.id)[0].id]);assert.deepEqual(hers.map((c:any)=>c.id),[f.chats(second.id)[0].id]);
    assert.equal((await f.request('GET','/api/telegram/status')).json().creatorId,first.id);
    assert.equal((await f.request('GET','/api/telegram/status',undefined,second.id)).json().creatorId,second.id);
    assert.equal((await f.request('GET','/api/telegram/chats',undefined,'not-a-page')).json().length,1,'an unknown page name changes nothing: the first model\'s view');
    // Live: the first model on, the second still off
    assert.equal((await f.request('PUT','/api/telegram/config',{liveSend:true})).statusCode,200);
    assert.equal((await f.request('GET','/api/telegram/status',undefined,second.id)).json().liveSend,false,'turning the first model live did not turn HER live');
    assert.equal((await f.request('POST',`/api/telegram/chats/${f.chats(second.id)[0].id}/send`,{text:'hey you'})).statusCode,200);
    assert.equal((await f.request('POST',`/api/telegram/chats/${f.chats(first.id)[0].id}/send`,{text:'hey'})).statusCode,200);
    await f.telegram.flush();
    assert.equal(sentTo(f,CONN),1,'the first model\'s message went out through HER account');assert.equal(sentTo(f,CONN2),0,'the second model is a dry run');
    assert.equal(f.store.all<any>('telegram_outbox',second.id)[0].status,'dry_run');
    // her own switch, set on her page; the first model's settings are untouched by it
    assert.equal((await f.request('PUT','/api/telegram/config',{liveSend:true},second.id)).statusCode,200);
    const raw=f.store.get<any>('meta','telegram');
    assert.equal(raw.creatorId,first.id,'saving on her page never changes whose the first account is');assert.equal(raw.accounts[String(HER2)].liveSend,true);
    assert.equal((await f.request('PUT','/api/telegram/config',{liveSend:false})).statusCode,200);
    assert.equal(f.store.get<any>('meta','telegram').accounts[String(HER2)].liveSend,true,'and the first model\'s switch does not change hers');
    await f.request('POST',`/api/telegram/chats/${f.chats(second.id)[0].id}/send`,{text:'now live'});
    await f.request('POST',`/api/telegram/chats/${f.chats(first.id)[0].id}/send`,{text:'now off'});
    await f.telegram.flush();
    assert.equal(sentTo(f,CONN2),1,'her message went out through HER account');assert.equal(sentTo(f,CONN),1,'the first model, now off, sent nothing more');
  }finally{await f.close();}
});

test('a message is never sent through another model\'s account, and an unassigned model is never live',async()=>{
  const f=await fixture();
  try{
    f.connect(3,CONN2,HER2,'Vera');await f.telegram.poll();
    await f.request('PUT',`/api/telegram/accounts/${HER2}`,{creatorId:second.id});
    await f.request('PUT','/api/telegram/config',{ageGatedFunnel:true,liveSend:true},second.id);
    await f.request('PUT','/api/telegram/config',{liveSend:true});
    f.fan(6,CONN2,'hi vera');await f.telegram.poll();
    const hers=f.chats(second.id)[0];
    hers.platform!.businessConnectionId=CONN;f.store.put('conversation',hers.id,hers,second.id);   // the fault: her chat pointed at the first model's account
    await f.request('POST',`/api/telegram/chats/${hers.id}/send`,{text:'hello'});
    await f.telegram.flush();
    const item=f.store.all<any>('telegram_outbox',second.id)[0];assert.equal(item.connectionId,CONN);
    assert.equal(sentTo(f,CONN),0,'nothing of hers went out through the first model\'s account');
    assert.equal(f.store.get<any>('telegram_outbox',item.id).status,'failed');
    // taking her model off the account needs Live off first; afterwards her account is nobody's again
    assert.equal((await f.request('DELETE',`/api/telegram/accounts/${HER2}`)).statusCode>=400,true);
    await f.request('PUT','/api/telegram/config',{liveSend:false},second.id);
    assert.equal((await f.request('DELETE',`/api/telegram/accounts/${HER2}`)).statusCode,200);
    f.fan(7,CONN2,'still there?');await f.telegram.poll();
    assert.equal(f.store.byConversation<any>('message',hers.id).some((m:any)=>/still there/.test(m.content)),false,'an account without a model is not read');
    await f.request('POST',`/api/telegram/chats/${hers.id}/send`,{text:'late'});await f.telegram.flush();
    assert.equal(sentTo(f,CONN2),0,'and nothing is sent for a model without an account');
  }finally{await f.close();}
});
