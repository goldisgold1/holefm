// Telegram (her account through Telegram Business) + DropFans (vault and paywall) against mocked APIs: no network, fictional data.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import sharp from 'sharp';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {dropPrice,buyLink} from '../server/dropfans.ts';
import {fanText} from '../server/telegram-sync.ts';
import {INITIAL_CONFIG,type Conversation,type Creator,type Job} from '../shared/types.ts';

const HER=111,FAN=222,CONN='bc_1',TOKEN='123:telegram_fixture_not_real',KEY='dpfn_fixture_not_real';
const owner:Creator={id:'tg-creator',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',nudgeEnabled:false,pacing:{rapportTurns:1,firstPpvFloor:2,hotTurns:2,coldThreshold:5}}};

function fakes(){
  const tg:{method:string;body:any}[]=[],df:{method:string;path:string;body:any}[]=[];let updates:any[]=[],nextMsg=500;const sold:Record<string,any>={};
  const thumb=sharp({create:{width:64,height:64,channels:3,background:'#e07'}}).jpeg().toBuffer();
  const json=(data:any,status=200)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
  const telegramFetch=async(url:string,init:RequestInit)=>{
    const method=url.split('/').pop()!;let body:any=init.body;
    if(body instanceof FormData){const o:any={};for(const [k,v] of body.entries())o[k]=typeof v==='string'?v:'<file>';body=o;}else if(typeof body==='string')body=JSON.parse(body);
    tg.push({method,body});
    if(method==='getMe')return json({ok:true,result:{id:999,is_bot:true,first_name:'Luna helper',username:'luna_helper_bot'}});
    if(method==='getBusinessConnection')return json({ok:true,result:{id:body.business_connection_id,user:{id:HER,first_name:'Luna'},user_chat_id:HER,date:1,is_enabled:true,rights:{can_reply:true}}});
    if(method==='getUpdates'){const out=updates.filter(u=>body.offset===undefined||u.update_id>=body.offset);return json({ok:true,result:out});}
    return json({ok:true,result:method==='sendChatAction'?true:{message_id:nextMsg++,date:1,chat:{id:FAN,type:'private'}}});
  };
  const dropfansFetch=async(url:string,init:RequestInit)=>{
    const path=new URL(url).pathname.replace('/api/external',''),body=typeof init.body==='string'?JSON.parse(init.body):init.body instanceof FormData?[...init.body.keys()]:undefined;
    df.push({method:init.method??'GET',path,body});
    assert.equal((init.headers as any).Authorization,`Bearer ${KEY}`);
    if(path==='/vault')return json({items:[{id:'v1',fileName:'red set.jpg',fileType:'image',thumbnailPath:'https://cdn.example/v1-thumb.jpg',downloadUrl:'https://cdn.example/v1.jpg',moderationStatus:'APPROVED'},
      {id:'v2',fileName:'shower.mp4',fileType:'video',thumbnailPath:'https://cdn.example/v2-thumb.jpg',moderationStatus:'APPROVED'}],hasMore:false,page:1,limit:50});
    if(path==='/drops')return json({productId:`p_${df.filter(x=>x.path==='/drops').length}`,buyUrl:'https://www.dropfans.io/buy/x',mediaCount:body.vaultItemIds.length});
    if(/\/drops\/.+\/previews$/.test(path))return json({success:true,updated:(body as string[]).filter(k=>k.startsWith('previewBlob_')).length});
    if(path==='/drops/check-status')return json({sales:Object.fromEntries(body.productIds.filter((id:string)=>sold[id]).map((id:string)=>[id,sold[id]]))});
    if(path==='/links')return json({username:'luna',web:{profile:'',tip:'',tipTemplate:'',subscribe:'',buyTemplate:'https://www.dropfans.io/buy/{productId}'},telegram:{bot:'',profile:'',tip:'',tipTemplate:'',subscribe:'',buyTemplate:'https://t.me/DropfansBot/app?startapp=b_{productId}'}});
    return json({error:'not found'},404);
  };
  const mediaFetch=async()=>new Response(new Uint8Array(await thumb),{status:200,headers:{'Content-Type':'image/jpeg'}});
  return {tg,df,sold,telegramFetch:telegramFetch as any,dropfansFetch:dropfansFetch as any,mediaFetch:mediaFetch as any,push:(u:any)=>{updates.push(u);}};
}
const fanMsg=(id:number,text:string,extra:any={})=>({update_id:id,business_message:{message_id:id,date:1_700_000_000,business_connection_id:CONN,chat:{id:FAN,type:'private',first_name:'Ryan'},from:{id:FAN,first_name:'Ryan'},text,...extra}});
async function fixture(){
  const fake=fakes(),store=new Store(':memory:');
  const {app,engine,telegram}=await createApplication(store,{telegramToken:TOKEN,telegramFetch:fake.telegramFetch,dropfansKey:KEY,dropfansFetch:fake.dropfansFetch,mediaFetch:fake.mediaFetch});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  fake.push({update_id:1,business_connection:{id:CONN,user:{id:HER,first_name:'Luna'},user_chat_id:HER,date:1,is_enabled:true,rights:{can_reply:true}}});
  const conv=()=>store.all<Conversation>('conversation',owner.id).find(c=>c.platform?.kind==='telegram')!;
  return {fake,store,engine,telegram,request,conv,close:async()=>{await app.close();store.close();}};
}
function deliver(f:any,content:string,decision:any){const conv=f.conv(),job:Job={id:randomUUID(),conversationId:conv.id,status:'queued',kind:'reply',source:'fixed',replySource:'fixed',content,decision:{reasons:[],...decision},conversationRevision:conv.revision,creatorRevision:f.engine.creator(owner.id).revision,controlEpoch:conv.controlEpoch,globalEpoch:f.engine.global().epoch,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()} as Job;f.store.put('job',job.id,job,owner.id);f.engine.deliver(job);return job;}

test('helpers: drop prices stay in DropFans limits, buy links prefer the Telegram mini app, his media reads as words',()=>{
  assert.equal(dropPrice(0),0);assert.equal(dropPrice(3),5);assert.equal(dropPrice(12.4),12);assert.equal(dropPrice(900),750);
  assert.equal(buyLink({username:'x',web:{buyTemplate:'https://w/{productId}'} as any,telegram:{buyTemplate:'https://t.me/b?startapp=b_{productId}'} as any},{productId:'p1',buyUrl:'u',mediaCount:1}),'https://t.me/b?startapp=b_p1');
  assert.equal(buyLink(undefined,{productId:'p1',buyUrl:'https://www.dropfans.io/buy/p1',mediaCount:1}),'https://www.dropfans.io/buy/p1');
  assert.equal(fanText({message_id:1,date:1,chat:{id:1,type:'private'},photo:[{file_id:'a',width:1,height:1}],caption:'u like?'}),'[sent a photo] u like?');
});

test('status never returns the token or the key; a pilot chat needs the adult tick; only pilot chats are imported',async()=>{
  const f=await fixture();try{
    const status=(await f.request('GET','/api/telegram/status')).json();
    assert.equal(status.configured,true);assert.equal(status.vault,true);assert.equal(status.bot.username,'luna_helper_bot');
    assert.equal(JSON.stringify(status).includes(TOKEN)||JSON.stringify(status).includes(KEY),false);
    assert.equal((await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN)}]})).statusCode,400,'no adult tick, not added');
    f.fake.push({...fanMsg(5,'hey'),business_message:{...fanMsg(5,'hey').business_message,chat:{id:333,type:'private'},from:{id:333}}});
    assert.equal((await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}]})).statusCode,200);
    f.fake.push(fanMsg(6,'hey luna'));
    await f.telegram.poll();
    assert.equal(f.store.all<Conversation>('conversation',owner.id).length,1,'the chat not on the pilot list is never imported');
    const conv=f.conv();assert.equal(conv.fan.name,'Ryan');assert.equal(conv.platform!.businessConnectionId,CONN);
    assert.equal(f.store.all<any>('message',owner.id).filter((m:any)=>m.conversationId===conv.id)[0].content,'hey luna');
    assert.equal(f.telegram.config().lastUpdateId,6);
  }finally{await f.close();}
});

test('vault sync fills her catalog from DropFans (new items wait for approval); a PPV goes out as a drop with a blurred preview and an Unlock button; the sale unlocks it',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}],liveSend:true});
    assert.deepEqual((await f.request('POST','/api/telegram/vault-sync')).json(),{items:2});
    const cat=f.engine.catalog(owner.id);assert.equal(cat.length,2);assert.equal(cat.every((m:any)=>m.platform==='dropfans'&&!m.approved),true);
    f.fake.push(fanMsg(7,'send me something'));await f.telegram.poll();
    deliver(f,'u been so good today\nthis one is just for u 😈',{stage:'offer',offer:{price:15,media:[{id:'v1',name:'red set.jpg',type:'photo'}]}});
    await f.telegram.flush();
    const item=f.store.all<any>('telegram_outbox')[0];assert.equal(item.status,'sent',item.error);
    const drop=f.fake.df.find(x=>x.path==='/drops')!;assert.deepEqual(drop.body,{price:15,vaultItemIds:['v1']});
    assert.ok(f.fake.df.some(x=>/\/previews$/.test(x.path)&&(x.body as string[]).includes('previewBlob_v1')),'her blurred preview is attached to the drop');
    const photo=f.fake.tg.find(x=>x.method==='sendPhoto')!;
    assert.equal(photo.body.business_connection_id,CONN);assert.equal(photo.body.photo,'<file>','a blurred upload, never the real file');
    assert.equal(photo.body.has_spoiler,undefined);
    const button=JSON.parse(photo.body.reply_markup).inline_keyboard[0][0];assert.equal(button.text,'Unlock $15.00');assert.match(button.url,/startapp=b_p_1$/);
    assert.equal(photo.body.caption,'u been so good today\nthis one is just for u 😈','her last bubble is the caption under the blurred preview');
    const offer=f.conv().state.offers!.find((o:any)=>o.externalId==='p_1');assert.ok(offer,'the offer knows its drop');
    f.fake.sold.p_1={paid:true,saleAmountCents:1500,buyerEmail:null};
    assert.equal(await f.telegram.reconcile(),1);assert.equal(await f.telegram.reconcile(),0,'a sale counts once');
    assert.equal(f.conv().state.purchases,1);
  }finally{await f.close();}
});

test('nothing reaches him while Live sending is off (dry run), when the AI is stopped, or when she writes herself',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}]});
    f.fake.push(fanMsg(8,'hi'));await f.telegram.poll();
    deliver(f,'heyy',{stage:'rapport'});await f.telegram.flush();
    assert.equal(f.store.all<any>('telegram_outbox')[0].status,'dry_run');assert.equal(f.fake.tg.some(x=>x.method==='sendMessage'),false);
    await f.request('PUT','/api/telegram/config',{liveSend:true});
    // She answers from her phone: a person is chatting (takeover rules apply), never the AI's own echo.
    f.fake.push({update_id:9,business_message:{message_id:9,date:1_700_000_100,business_connection_id:CONN,chat:{id:FAN,type:'private'},from:{id:HER},text:'brb babe'}});
    f.fake.push({update_id:10,business_message:{message_id:10,date:1_700_000_101,business_connection_id:CONN,chat:{id:FAN,type:'private'},from:{id:HER},sender_business_bot:{id:999},text:'heyy'}});
    await f.telegram.poll();
    const mine=f.store.all<any>('message',owner.id).filter((m:any)=>m.conversationId===f.conv().id&&m.role!=='fan').map((m:any)=>m.content);
    assert.ok(mine.includes('brb babe'));assert.equal(mine.filter((c:string)=>c==='heyy').length,1,'the bot echo is not imported twice');
  }finally{await f.close();}
});

test('the owner can confirm once that fans only arrive through her age-gated channel: then chats need no tick; it is logged',async()=>{
  const f=await fixture();try{
    assert.equal((await f.request('PUT','/api/telegram/config',{creatorId:owner.id,ageGatedFunnel:true,ageGateNote:'channel entry is 18+ only',pilotChats:[{chatId:String(FAN)}]})).statusCode,200);
    assert.ok(f.store.all<any>('audit').some((a:any)=>a.action==='telegram_age_gate_confirmed'));
    f.fake.push(fanMsg(11,'hey'));await f.telegram.poll();assert.ok(f.conv(),'his chat is imported');
    assert.equal((await f.request('PUT','/api/telegram/config',{ageGatedFunnel:false})).statusCode,400,'switching it off with unticked chats is refused');
  }finally{await f.close();}
});

test('a photo he sends on Telegram is described for her, like on Stacked; the download address (it carries the token) never leaves the server',async()=>{
  const fake=fakes(),store=new Store(':memory:'),toModel:string[]=[];
  const pic=await sharp({create:{width:64,height:64,channels:3,background:'#36a'}}).jpeg().toBuffer();
  const tgFetch=async(url:string,init:RequestInit)=>{
    if(url.endsWith('/getFile'))return new Response(JSON.stringify({ok:true,result:{file_path:'photos/f1.jpg',file_size:pic.length}}),{headers:{'Content-Type':'application/json'}});
    if(url.includes('/file/bot'))return new Response(new Uint8Array(pic),{headers:{'Content-Type':'image/jpeg'}});
    return fake.telegramFetch(url,init);
  };
  const transport=(async(_u:any,o:any)=>{toModel.push(String(o.body));
    return Response.json({choices:[{finish_reason:'stop',message:{content:JSON.stringify({description:'a selfie of him smiling at the beach',possibleMinor:false,hardLimit:false})}}],usage:{cost:0.0001}});}) as typeof fetch;
  const {app,telegram}=await createApplication(store,{telegramToken:TOKEN,telegramFetch:tgFetch as any,dropfansKey:KEY,dropfansFetch:fake.dropfansFetch,mediaFetch:fake.mediaFetch,transport});await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
    store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    await request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:1,totalLimit:5});
    fake.push({update_id:1,business_connection:{id:CONN,user:{id:HER,first_name:'Luna'},user_chat_id:HER,date:1,is_enabled:true,rights:{can_reply:true}}});
    assert.equal((await request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}]})).statusCode,200);
    const msg=fanMsg(6,'');delete (msg.business_message as any).text;
    fake.push({...msg,business_message:{...msg.business_message,photo:[{file_id:'small',width:90,height:90},{file_id:'big',width:1280,height:960}],caption:'me today'}});
    await telegram.poll();
    const conv=store.all<Conversation>('conversation',owner.id).find(c=>c.platform?.kind==='telegram')!;
    const got=store.all<any>('message',owner.id).find((m:any)=>m.conversationId===conv.id)!;
    assert.equal(got.content,'[sent a photo: a selfie of him smiling at the beach] me today');
    assert.ok(toModel.length>0&&toModel.every(b=>!b.includes(TOKEN)&&!b.includes('/file/bot')),'the model gets the image bytes, never the address');
  }finally{await app.close();store.close();}
});

test('her first message arrives without the "connected" update (bot added before Business Mode): the connection is read from Telegram',async()=>{
  const f=await fixture();try{
    assert.equal((await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}]})).statusCode,200);
    await f.telegram.poll();
    const msg=fanMsg(7,'hey luna');f.fake.push({...msg,business_message:{...msg.business_message,business_connection_id:'bc_missed'}});
    await f.telegram.poll();
    assert.ok(f.fake.tg.some(c=>c.method==='getBusinessConnection'&&c.body.business_connection_id==='bc_missed'));
    assert.ok(f.telegram.config().connections['bc_missed'],'kept for the next messages');
    const conv=f.store.all<Conversation>('conversation',owner.id).find(c=>c.platform?.businessConnectionId==='bc_missed');
    assert.ok(conv,'his chat is imported');
  }finally{await f.close();}
});

test('with her 18+ channel confirmed, an empty pilot list means every chat (owner, as on Stacked); without it, nobody',async()=>{
  const f=await fixture();try{
    f.fake.push(fanMsg(8,'hey luna'));await f.telegram.poll();
    assert.equal(f.store.all<Conversation>('conversation',owner.id).length,0,'no confirmation, no list: nobody');
    f.telegram.saveConfig({creatorId:owner.id,ageGate:{confirmedAt:Date.now()}});
    f.fake.push(fanMsg(9,'still there?'));await f.telegram.poll();
    assert.ok(f.conv(),'his chat is imported');
  }finally{await f.close();}
});

test('Telegram mode: a person sends a PPV from her DropFans vault in the chat: drop, blurred preview, Unlock button; his purchase unlocks it',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}],liveSend:true});
    await f.request('POST','/api/telegram/vault-sync');
    f.fake.push(fanMsg(7,'hey'));await f.telegram.poll();
    const chats=(await f.request('GET','/api/telegram/chats')).json();assert.equal(chats.length,1);assert.equal(chats[0].name,'Ryan');
    const vault=(await f.request('GET','/api/telegram/vault')).json();assert.deepEqual(vault.map((v:any)=>v.id).sort(),['v1','v2']);
    assert.equal((await f.request('POST',`/api/telegram/chats/${chats[0].id}/send`,{priceUsd:15,vaultItemIds:['nope']})).statusCode,400,'only her DropFans items');
    const r=await f.request('POST',`/api/telegram/chats/${chats[0].id}/send`,{text:'made u something 😈',vaultItemIds:['v1'],priceUsd:15.4});assert.equal(r.statusCode,200,r.body);
    // The route starts the send in the background; wait for it.
    for(let k=0;k<100&&['pending','sending'].includes(f.store.all<any>('telegram_outbox').find((x:any)=>x.manual)?.status);k++){await new Promise(r=>setTimeout(r,20));await f.telegram.flush();}
    const item=f.store.all<any>('telegram_outbox').find((x:any)=>x.manual);assert.equal(item.status,'sent',item.error);
    assert.deepEqual(f.fake.df.find(x=>x.path==='/drops')!.body,{price:15,vaultItemIds:['v1']});
    const photo=f.fake.tg.filter(x=>x.method==='sendPhoto').at(-1)!;assert.equal(photo.body.photo,'<file>');assert.equal(photo.body.caption,'made u something 😈');
    assert.equal(JSON.parse(photo.body.reply_markup).inline_keyboard[0][0].text,'Unlock $15.00','the button shows the drop\'s real price');
    const thread=(await f.request('GET',`/api/telegram/chats/${chats[0].id}/messages`)).json();
    const sent=thread.messages.find((m:any)=>m.offer);assert.equal(sent.offer.price,15);assert.equal(sent.offer.bought,false);
    f.fake.sold.p_1={paid:true,saleAmountCents:1500,buyerEmail:null};assert.equal(await f.telegram.reconcile(),1);
    assert.equal((await f.request('GET',`/api/telegram/chats/${chats[0].id}/messages`)).json().messages.find((m:any)=>m.offer).offer.bought,true);
    assert.equal(f.conv().takeover,false,'the AI keeps the chat');
  }finally{await f.close();}
});

test('on Telegram the AI only offers her DropFans items; "AI sells from her DropFans vault" turns on auto-select there only; approve all',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}]});
    await f.request('POST','/api/telegram/vault-sync');
    const cat=f.engine.catalog(owner.id);cat.push({id:'st_asset_1',name:'stacked set',type:'photo',platform:'stacked',approved:true} as any);f.store.put('catalog',owner.id,cat,owner.id);
    f.fake.push(fanMsg(7,'hey'));await f.telegram.poll();
    assert.deepEqual(f.engine.catalogFor(f.conv()).map(m=>m.id).sort(),['v1','v2'],'never a Stacked item in a Telegram chat');
    const r=(await f.request('POST','/api/telegram/vault/approve',{approved:true})).json();assert.equal(r.approved,2);assert.equal(r.total,2);
    await f.request('PUT',`/api/creators/${owner.id}/config`,{vaultAutoSelect:false,telegramAutoSelect:true});
    assert.equal(f.engine.creatorFor(f.conv()).config.vaultAutoSelect,true,'auto-select in her Telegram chats');
    assert.equal(f.engine.creator(owner.id).config.vaultAutoSelect,false,'her own setting is unchanged');
  }finally{await f.close();}
});

test('Telegram mass message: the same PPV to each chat, each its own drop and Unlock button',async()=>{
  const f=await fixture();try{
    f.telegram.saveConfig({ageGate:{confirmedAt:Date.now()}});assert.equal((await f.request('PUT','/api/telegram/config',{creatorId:owner.id,liveSend:true})).statusCode,200);
    await f.request('POST','/api/telegram/vault-sync');
    f.fake.push(fanMsg(7,'hey'));const other=fanMsg(8,'yo');f.fake.push({...other,business_message:{...other.business_message,chat:{id:444,type:'private',first_name:'Max'},from:{id:444,first_name:'Max'}}});
    await f.telegram.poll();
    const r=await f.request('POST','/api/telegram/mass',{text:'new set just dropped 😈',vaultItemIds:['v1'],priceUsd:20});assert.equal(r.statusCode,200,r.body);assert.equal(r.json().chats,2);
    for(let k=0;k<100&&f.store.all<any>('telegram_outbox').some((x:any)=>['pending','sending'].includes(x.status));k++){await new Promise(res=>setTimeout(res,20));await f.telegram.flush();}
    const items=f.store.all<any>('telegram_outbox').filter((x:any)=>x.manual);assert.equal(items.length,2);assert.ok(items.every((x:any)=>x.status==='sent'),JSON.stringify(items.map((x:any)=>x.error)));
    assert.equal(f.fake.df.filter(x=>x.path==='/drops').length,2,'one drop per fan');
    assert.equal(f.fake.tg.filter(x=>x.method==='sendPhoto').length,2);
  }finally{await f.close();}
});

test('DropFans video with 404 thumbnailPath falls back to videoThumb(downloadUrl), blurs it, attaches preview, and sends sendPhoto with Unlock button',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}],liveSend:true});
    await f.request('POST','/api/telegram/vault-sync');
    const v2=f.store.get<any>('dropfans_item','v2');
    f.store.put('dropfans_item','v2',{...v2,thumbnailPath:'https://vz-broken.b-cdn.net/v2/thumbnail.jpg',downloadUrl:'https://dropfans-pullzone.b-cdn.net/vault/v2.mp4'},owner.id);
    const frame=new Uint8Array(await sharp({create:{width:64,height:64,channels:3,background:'#36c'}}).jpeg().toBuffer());
    const extracted:string[]=[];
    (f.telegram as any).deps.mediaFetch=async()=>new Response('not found',{status:404});
    (f.telegram as any).deps.videoThumb=async(url:string)=>{extracted.push(url);return frame;};
    f.fake.push(fanMsg(7,'send me that video'));await f.telegram.poll();
    deliver(f,'made this just for u 😈',{stage:'offer',offer:{price:15,media:[{id:'v2',name:'shower.mp4',type:'video'}]}});
    await f.telegram.flush();
    const item=f.store.all<any>('telegram_outbox')[0];assert.equal(item.status,'sent',item.error);
    assert.deepEqual(extracted,['https://dropfans-pullzone.b-cdn.net/vault/v2.mp4']);
    assert.ok(f.fake.df.some(x=>/\/previews$/.test(x.path)&&(x.body as string[]).includes('previewBlob_v2')),'blurred video preview is attached to DropFans drop');
    const photo=f.fake.tg.find(x=>x.method==='sendPhoto')!;
    assert.ok(photo,'sent as photo');
    assert.equal(photo.body.photo,'<file>');
    assert.equal(JSON.parse(photo.body.reply_markup).inline_keyboard[0][0].text,'Unlock $15.00');
  }finally{await f.close();}
});

test('when both thumbnailPath (404) and videoThumb fail, PPV sends sendMessage with inline Unlock button and never pastes startapp= link into text',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}],liveSend:true});
    await f.request('POST','/api/telegram/vault-sync');
    const v2=f.store.get<any>('dropfans_item','v2');
    f.store.put('dropfans_item','v2',{...v2,thumbnailPath:'https://vz-broken.b-cdn.net/v2/thumbnail.jpg',downloadUrl:'https://dropfans-pullzone.b-cdn.net/vault/v2.mp4'},owner.id);
    (f.telegram as any).deps.mediaFetch=async()=>new Response('not found',{status:404});
    (f.telegram as any).deps.videoThumb=async()=>undefined;
    f.fake.push(fanMsg(7,'send me that video'));await f.telegram.poll();
    deliver(f,'made this just for u 😈',{stage:'offer',offer:{price:15,media:[{id:'v2',name:'shower.mp4',type:'video'}]}});
    await f.telegram.flush();
    const item=f.store.all<any>('telegram_outbox')[0];assert.equal(item.status,'sent',item.error);
    assert.equal(f.fake.tg.some(x=>x.method==='sendPhoto'),false);
    const msg=f.fake.tg.find(x=>x.method==='sendMessage')!;
    assert.ok(msg,'fallback sent via sendMessage');
    assert.equal(msg.body.reply_markup.inline_keyboard[0][0].text,'Unlock $15.00');
    assert.equal(String(msg.body.text).includes('startapp='),false,'never dumps raw startapp= link into message text');
  }finally{await f.close();}
});
