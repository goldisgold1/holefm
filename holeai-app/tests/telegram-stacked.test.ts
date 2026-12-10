// Telegram sells with Stacked paid links (owner 2026-10-23) against mocked Telegram and Stacked APIs: no network, fictional data.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import sharp from 'sharp';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {INITIAL_CONFIG,type Conversation,type Creator} from '../shared/types.ts';

const HER=111,FAN=222,CONN='bc_1',TOKEN='123:telegram_fixture_not_real',SKEY='stk_fixture_not_real',UID='user_fixture';
const owner:Creator={id:'tg-creator',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',nudgeEnabled:false,pacing:{rapportTurns:1,firstPpvFloor:2,hotTurns:2,coldThreshold:5}}};

async function fixture(){
  const tg:{method:string;body:any}[]=[],st:{method:string;path:string;body:any}[]=[],txs:any[]=[];let nextMsg=500;const updates:any[]=[];const down={album:false,upload:false};
  const thumb=await sharp({create:{width:64,height:64,channels:3,background:'#e07'}}).png().toBuffer();
  const json=(data:any,status=200)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
  const telegramFetch=async(url:string,init:RequestInit)=>{
    const method=url.split('/').pop()!;let body:any=init.body;
    if(body instanceof FormData){const o:any={};for(const [k,v] of body.entries())o[k]=typeof v==='string'?v:'<file>';body=o;}else if(typeof body==='string')body=JSON.parse(body);
    tg.push({method,body});
    if(method==='getUpdates')return json({ok:true,result:updates.filter(u=>body.offset===undefined||u.update_id>=body.offset)});
    if(down.upload&&(method==='sendMediaGroup'||body.photo==='<file>'))return json({ok:false,description:'Bad Gateway'},502);
    if(method==='sendMediaGroup'&&down.album)return json({ok:false,description:'Bad Gateway'},502);
    if(method==='sendMediaGroup')return json({ok:true,result:JSON.parse(body.media).map(()=>({message_id:nextMsg++,date:1,chat:{id:FAN,type:'private'}}))});
    if(method==='getMe')return json({ok:true,result:{id:999,is_bot:true,first_name:'helper',username:'helper_bot'}});
    return json({ok:true,result:method==='sendChatAction'?true:{message_id:nextMsg++,date:1,chat:{id:FAN,type:'private'}}});
  };
  const stackedFetch=async(url:string,init:RequestInit)=>{
    const u=new URL(url),path=u.pathname.replace('/external-service/v1',''),body=typeof init.body==='string'?JSON.parse(init.body):undefined;
    st.push({method:init.method??'GET',path,body});
    assert.equal(u.searchParams.get('creatorUserId'),UID);
    if(path==='/paid-links'&&init.method==='POST')return json({paidLinkId:`pl_${st.filter(x=>x.path==='/paid-links').length}`,name:body.name,url:'https://stacked.com/p/abc',isActive:true,assetPublicIds:body.assetPublicIds,unitAmount:body.unitAmount,unitAmountGross:body.unitAmount,currency:'usd',createdAt:'',updatedAt:''});
    if(path.startsWith('/library/assets/')){const id=path.split('/').pop()!;return json({state:'ready',asset:{assetPublicId:id,mediaType:id==='sv1'?'video':'image',mimeType:'x',createdAt:'',thumbnailUrl:`https://cdn.example/${id}.png`,url:`https://cdn.example/${id}-full.png`}});}
    if(path==='/transactions')return json({transactions:txs});
    return json({error:'not found'},404);
  };
  const mediaFetch=async()=>new Response(new Uint8Array(thumb),{status:200,headers:{'Content-Type':'image/png'}});
  const store=new Store(':memory:');
  const {app,engine,telegram}=await createApplication(store,{telegramToken:TOKEN,telegramFetch:telegramFetch as any,stackedKey:SKEY,stackedFetch:stackedFetch as any,stackedBaseUrl:'https://stacked.example',mediaFetch:mediaFetch as any});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);
  store.put('catalog',owner.id,[{id:'sp1',name:'red set',type:'photo',platform:'stacked',approved:true,thumb:'https://cdn.example/old.png'},{id:'sv1',name:'shower',type:'video',platform:'stacked',approved:true},{id:'d1',name:'df set',type:'photo',platform:'dropfans',approved:true}],owner.id);
  updates.push({update_id:1,business_connection:{id:CONN,user:{id:HER,first_name:'Luna'},user_chat_id:HER,date:1,is_enabled:true,rights:{can_reply:true}}});
  updates.push({update_id:7,business_message:{message_id:7,date:1_700_000_000,business_connection_id:CONN,chat:{id:FAN,type:'private',first_name:'Ryan'},from:{id:FAN,first_name:'Ryan'},text:'hey'}});
  const conv=()=>store.all<Conversation>('conversation',owner.id).find(c=>c.platform?.kind==='telegram')!;
  return {down,tg,st,txs,store,engine,telegram,request,conv,close:async()=>{await app.close();store.close();}};
}
async function sendAndFlush(f:Awaited<ReturnType<typeof fixture>>,payload:any){
  const r=await f.request('POST',`/api/telegram/chats/${f.conv().id}/send`,payload);
  for(let k=0;k<100&&['pending','sending'].includes(f.store.all<any>('telegram_outbox').filter((x:any)=>x.manual).at(-1)?.status);k++){await new Promise(r=>setTimeout(r,20));await f.telegram.flush();}
  return r;
}

test('the bot sells with Stacked when set: the AI sees her Stacked items; a person sells a Stacked paid link "For cutie" in the chat and his purchase unlocks it',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:UID},dashboardWrites:true});
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}],liveSend:true});
    await f.telegram.poll();
    assert.deepEqual(f.engine.catalogFor(f.conv()).map(m=>m.id),['d1'],'unset = DropFans, as before');
    assert.equal((await f.request('PUT','/api/telegram/seller',{seller:'stacked'})).statusCode,200);
    const status=(await f.request('GET','/api/telegram/status')).json();assert.equal(status.seller,'stacked');assert.equal(status.stacked,true);
    assert.deepEqual(f.engine.catalogFor(f.conv()).map(m=>m.id).sort(),['sp1','sv1'],'the AI sells her Stacked items on Telegram');
    assert.deepEqual((await f.request('GET','/api/telegram/chats/items?via=stacked')).json().map((m:any)=>m.id).sort(),['sp1','sv1']);
    assert.deepEqual((await f.request('GET','/api/telegram/chats/items?via=dropfans')).json().map((m:any)=>m.id),['d1']);
    assert.equal((await f.request('POST',`/api/telegram/chats/${f.conv().id}/send`,{priceUsd:15,vaultItemIds:['sp1','d1']})).statusCode,400,'one vault per send');
    assert.equal((await f.request('POST',`/api/telegram/chats/${f.conv().id}/send`,{priceUsd:600,vaultItemIds:['sp1']})).statusCode,400,'Stacked paid links are $1 to $500');
    const r=await sendAndFlush(f,{text:'made u something 😈',vaultItemIds:['sp1'],priceUsd:12.5});assert.equal(r.statusCode,200,r.body);
    const item=f.store.all<any>('telegram_outbox').find((x:any)=>x.manual);assert.equal(item.status,'sent',item.error);
    assert.deepEqual(f.st.find(x=>x.path==='/paid-links')!.body,{name:'For cutie',assetPublicIds:['sp1'],unitAmount:1250});
    const photo=f.tg.filter(x=>x.method==='sendPhoto').at(-1)!;assert.equal(photo.body.photo,'<file>','her blurred preview');assert.equal(photo.body.caption,'made u something 😈');
    const button=JSON.parse(photo.body.reply_markup).inline_keyboard[0][0];assert.equal(button.text,'Unlock $12.50');assert.equal(button.url,'https://stacked.com/p/abc');
    f.txs.push({transactionId:'tx_1',creatorUserId:UID,type:'paid_link',status:'succeeded',currency:'usd',paidUnitAmount:1250,saleUnitAmount:1250,refundedUnitAmount:0,netCreatorUnitAmount:1000,platformFeeUnitAmount:0,agencyFeeUnitAmount:0,affiliateFeeUnitAmount:0,occurredAt:new Date().toISOString(),paidLinkId:'pl_1'});
    assert.equal(await f.telegram.reconcile(),1);assert.equal(await f.telegram.reconcile(),0,'once');
    // Bought: the PPV message in his chat becomes her photo itself, caption kept, Unlock button gone (owner 2026-10-23).
    const edit=f.tg.find(x=>x.method==='editMessageMedia')!;assert.ok(edit,'the PPV message is edited');
    const offerMsg=f.store.all<any>('message').find((m:any)=>m.offer?.price===12.5);assert.equal(edit.body.message_id,offerMsg.platformMessageId,'the message he got');
    assert.deepEqual(JSON.parse(edit.body.media),{type:'photo',media:'attach://file',caption:'made u something 😈'});assert.equal(edit.body.file,'<file>');
    assert.deepEqual(JSON.parse(edit.body.reply_markup),{inline_keyboard:[]});
    const thread=(await f.request('GET',`/api/telegram/chats/${f.conv().id}/messages`)).json();assert.equal(thread.messages.find((m:any)=>m.offer).offer.bought,true);
    assert.equal((await f.request('POST',`/api/telegram/chats/${f.conv().id}/send`,{vaultItemIds:['sv1']})).statusCode,400,'a free Stacked video cannot go into Telegram');
  }finally{await f.close();}
});

test('several items: one blurred album plus the Unlock line; his purchase turns each tile into its photo or video (owner 2026-10-23)',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:UID},dashboardWrites:true});
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}],liveSend:true});
    await f.request('PUT','/api/telegram/seller',{seller:'stacked'});
    await f.telegram.poll();
    const r=await sendAndFlush(f,{text:'both for u',vaultItemIds:['sp1','sv1'],priceUsd:30});assert.equal(r.statusCode,200,r.body);
    const item=f.store.all<any>('telegram_outbox').find((x:any)=>x.manual);assert.equal(item.status,'sent',item.error);
    const album=f.tg.find(x=>x.method==='sendMediaGroup')!;assert.ok(album,'an album');
    assert.deepEqual(JSON.parse(album.body.media).map((m:any)=>[m.type,m.caption]),[['photo','both for u'],['photo',undefined]]);assert.equal(album.body.p1,'<file>');
    const line=f.tg.filter(x=>x.method==='sendMessage').at(-1)!;assert.equal(line.body.reply_markup.inline_keyboard[0][0].text,'Unlock $30.00');
    assert.equal(f.tg.filter(x=>x.method==='sendPhoto').length,0,'no single photo');
    f.txs.push({transactionId:'tx_9',creatorUserId:UID,type:'paid_link',status:'succeeded',currency:'usd',paidUnitAmount:3000,saleUnitAmount:3000,refundedUnitAmount:0,netCreatorUnitAmount:2400,platformFeeUnitAmount:0,agencyFeeUnitAmount:0,affiliateFeeUnitAmount:0,occurredAt:new Date().toISOString(),paidLinkId:'pl_1'});
    assert.equal(await f.telegram.reconcile(),1);
    const edits=f.tg.filter(x=>x.method==='editMessageMedia');assert.deepEqual(edits.map(e=>JSON.parse(e.body.media).type),['photo','video'],'each tile becomes its media');
    assert.equal(f.tg.filter(x=>['sendPhoto','sendVideo'].includes(x.method)).length,0,'nothing sent loose');
    const done=f.tg.find(x=>x.method==='editMessageText')!;assert.equal(done.body.text,'Unlocked 💋 enjoy');assert.deepEqual(done.body.reply_markup,{inline_keyboard:[]});
  }finally{await f.close();}
});

// tg-album-fallback-1121 (Vincent Nov 21 "still failed"): Telegram answered Bad Gateway to every album, so a 2-item offer never left.
test('Telegram refuses the album (Bad Gateway): one more try, then the blurred pictures go one by one with the Unlock line',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:UID},dashboardWrites:true});
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}],liveSend:true});
    await f.request('PUT','/api/telegram/seller',{seller:'stacked'});
    await f.telegram.poll();f.down.album=true;
    const r=await sendAndFlush(f,{text:'both for u',vaultItemIds:['sp1','sv1'],priceUsd:30});assert.equal(r.statusCode,200,r.body);
    const item=f.store.all<any>('telegram_outbox').find((x:any)=>x.manual);assert.equal(item.status,'sent',item.error);
    assert.equal(f.tg.filter(x=>x.method==='sendMediaGroup').length,1,'the album is tried once');
    const photos=f.tg.filter(x=>x.method==='sendPhoto');assert.deepEqual(photos.map(p=>p.body.caption),['both for u',undefined],'each blurred picture, caption on the first');
    assert.ok(photos.every(p=>!p.body.reply_markup),'the button is not on a picture');
    const line=f.tg.filter(x=>x.method==='sendMessage').at(-1)!;assert.equal(line.body.reply_markup.inline_keyboard[0][0].text,'Unlock $30.00');
    assert.equal(f.st.filter(x=>x.method==='PATCH'||x.method==='PUT').filter(x=>/paid/.test(x.path)&&x.body?.isActive===false).length,0,'the paid link stays on');
  }finally{await f.close();}
});

// tg-preview-url-1121: Nov 21 every picture UPLOAD to the chat got Bad Gateway while a picture sent by link went through.
test('Telegram refuses every picture upload: the blurred pictures go by link from this server, with the Unlock button',async()=>{
  process.env.HOLEAI_PUBLIC_HOST='ai.example.test';
  const f=await fixture();try{
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:UID},dashboardWrites:true});
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}],liveSend:true});
    await f.request('PUT','/api/telegram/seller',{seller:'stacked'});
    await f.telegram.poll();f.down.upload=true;
    const r=await sendAndFlush(f,{text:'for u',vaultItemIds:['sp1'],priceUsd:30});assert.equal(r.statusCode,200,r.body);
    const item=f.store.all<any>('telegram_outbox').find((x:any)=>x.manual);assert.equal(item.status,'sent',item.error);
    const byLink=f.tg.filter(x=>x.method==='sendPhoto'&&/^https:\/\/ai\.example\.test\/tgp\/[\w-]+\.jpg$/.test(x.body.photo));assert.equal(byLink.length,1,'one picture by link');
    assert.equal(byLink[0].body.caption,'for u');assert.equal(JSON.parse(byLink[0].body.reply_markup).inline_keyboard[0][0].text,'Unlock $30.00');
    const pic=await f.request('GET',new URL(byLink[0].body.photo).pathname);assert.equal(pic.statusCode,200);assert.match(String(pic.headers['content-type']),/image\/jpeg/);
    assert.equal((await f.request('GET','/tgp/not-a-real-one.jpg')).statusCode,404);
  }finally{delete process.env.HOLEAI_PUBLIC_HOST;await f.close();}
});

test('a Stacked paid link needs Dashboard actions on; nothing is created while they are off',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:UID},dashboardWrites:false});
    await f.request('PUT','/api/telegram/config',{creatorId:owner.id,pilotChats:[{chatId:String(FAN),adultConfirmed:true}],liveSend:true});
    await f.telegram.poll();
    await sendAndFlush(f,{vaultItemIds:['sp1'],priceUsd:10});
    const item=f.store.all<any>('telegram_outbox').find((x:any)=>x.manual);assert.equal(item.status,'failed');assert.match(item.error,/Dashboard actions/);
    assert.equal(f.st.filter(x=>x.path==='/paid-links').length,0);
  }finally{await f.close();}
});
