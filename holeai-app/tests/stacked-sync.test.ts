// Stacked integration against a mocked API (no network, fictional data). Live sending is exercised only with a fake fetch.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {INITIAL_CONFIG,type Conversation,type Creator,type Job,type Message} from '../shared/types.ts';
import {kpis} from '../server/chat-loop/scoreboard.ts';

const CREATOR='u_creator',FAN='u_fan',CHANNEL='dm_channel_1';
const owner:Creator={id:'local-creator',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',nudgeEnabled:false,pacing:{rapportTurns:1,firstPpvFloor:2,hotTurns:2,coldThreshold:5}}};

function fakeStacked(){
  const calls:{method:string;path:string;body?:any}[]=[];let nextId=500;
  const messages:any[]=[
    {messageId:101,type:'MESG',customType:'',userId:FAN,createdAt:Date.now()-60_000,text:'hey there'},
    {messageId:102,type:'MESG',customType:'',userId:CREATOR,createdAt:Date.now()-50_000,text:'hi! welcome in'}
  ];
  const transactions:any[]=[],mass:any[]=[];
  const json=(data:any,status=200)=>new Response(JSON.stringify(data),{status,headers:{'content-type':'application/json'}});
  const fetchImpl=(async(url:string,init:RequestInit)=>{
    const u=new URL(url),path=u.pathname.replace('/external-service/v1',''),method=init.method??'GET',body=init.body?JSON.parse(String(init.body)):undefined;
    calls.push({method,path,body});
    if(path==='/me')return json({account:{type:'creator',id:'acc'},apiKeyId:1,createdByUserId:CREATOR,name:'Test key',keyPrefix:'stk_live_abc',scopes:['chat:read','chat:write','ppv:send'],createdAt:new Date().toISOString()});
    if(path==='/creators')return json({creators:[{userId:CREATOR,username:'luna',accessTypes:['owner']}]});
    if(path==='/library/assets')return json({assets:[{assetPublicId:'asset_beach',mediaType:'image',mimeType:'image/jpeg',createdAt:new Date().toISOString(),title:'Beach collection',description:'Outdoor photographs by the shore.'}]});
    if(path==='/member-lists')return json({memberLists:[{listId:'list_whales',name:'Whales',memberCount:3,isSystem:false}]});
    if(path==='/chats')return json({chats:[{channelUrl:CHANNEL,name:'dm',customType:'dm',unreadMessageCount:0,messageCount:messages.length,memberUserIds:[CREATOR,FAN],lastMessage:messages.at(-1),members:[{userId:FAN,nickname:'Casey',isOnline:true,lastSeenAt:0,isBlockedByCreator:false,isBlockingCreator:false}]}]});
    if(path===`/members/${FAN}`)return json({userId:FAN,subscriptionId:'sub_1',status:'active',tier:{stripeProductId:'prod',name:'Fans'},joinedAt:new Date().toISOString(),cancelAtPeriodEnd:false,totalSpend:{unitAmount:0,currency:'usd'},displayName:'Casey',timezone:'Asia/Bangkok'});
    if(path===`/chats/${CHANNEL}/messages`&&method==='GET'){const after=Number(u.searchParams.get('afterMessageId')??0);return json({messages:messages.filter(m=>m.messageId>after).reverse()});}
    if(path===`/chats/${CHANNEL}/messages`&&method==='POST'){const m={messageId:nextId++,type:'MESG',customType:'',userId:CREATOR,createdAt:Date.now(),text:body.text,data:body.data};messages.push(m);return json(m);}
    if(path===`/chats/${CHANNEL}/messages/ppv`){const id=nextId++;messages.push({messageId:id,type:'MESG',customType:'',userId:CREATOR,createdAt:Date.now(),text:body.caption});return json({ppvMessagePublicId:`ppv_${id}`,messageId:id,unitAmount:body.unitAmount,unitAmountGross:body.unitAmount+150,currency:'usd',provider:'stripe'});}
    if(path===`/chats/${CHANNEL}/messages/media`){const created=body.assetPublicIds.map(()=>{const m={messageId:nextId++,type:'FILE',customType:'IMAGE',userId:CREATOR,createdAt:Date.now()};messages.push(m);return m;});return json({messages:created});}
    if(path==='/transactions')return json({transactions});
    if(path==='/mass-messages'&&method==='GET')return json({massMessages:mass});
    return json({error:`unexpected ${method} ${path}`},404);
  }) as typeof fetch;
  // One of her mass messages reaching this fan (a paid one carries the PPV details Stacked keeps in the message data).
  const massArrives=(text:string,ppv?:{unitAmount:number;gross:number;assets:string[]})=>{const at=Date.now(),id=nextId++;
    mass.push({massMessageId:`mm_${id}`,state:'completed',text:ppv?undefined:text,assetPublicIds:[],...(ppv?{ppv:{assetPublicIds:ppv.assets,unitAmount:ppv.unitAmount,caption:text}}:{}),createdAt:new Date(at-1000).toISOString(),updatedAt:new Date(at).toISOString(),startedAt:new Date(at-1000).toISOString(),completedAt:new Date(at).toISOString()});
    messages.push({messageId:id,type:'MESG',customType:ppv?'PPV_IMAGE':'',userId:CREATOR,createdAt:at,text,...(ppv?{data:JSON.stringify({type:'ppv',ppvMessagePublicId:`ppv_mass_${id}`,price:{currency:'usd',unitAmount:ppv.unitAmount,unitAmountGross:ppv.gross,display:`$${(ppv.gross/100).toFixed(2)}`},mediaItems:ppv.assets.map(()=>({mediaType:'image'}))})}:{})});return `ppv_mass_${id}`;};
  return {calls,messages,transactions,mass,massArrives,fetchImpl,fanSays:(text:string)=>messages.push({messageId:nextId++,type:'MESG',customType:'',userId:FAN,createdAt:Date.now(),text}),creatorTypes:(text:string)=>messages.push({messageId:nextId++,type:'MESG',customType:'',userId:CREATOR,createdAt:Date.now(),text})};
}
async function fixture(wrap?:(f:typeof fetch)=>typeof fetch){
  const fake=fakeStacked(),store=new Store(':memory:');
  const {app,engine,sync}=await createApplication(store,{stackedKey:'stk_live_fixture_not_real',stackedFetch:wrap?wrap(fake.fetchImpl):fake.fetchImpl});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const conv=()=>store.all<Conversation>('conversation',owner.id).find(c=>c.platform?.channelUrl===CHANNEL)!;
  return {fake,store,engine,sync,request,conv,close:async()=>{await app.close();store.close();}};
}

test('status is read-only and never returns the key; sync links the library (needs approval), lists and chats with history',async()=>{
  const f=await fixture();try{
    const status=(await f.request('GET','/api/stacked/status')).json();
    assert.equal(status.configured,true);assert.equal(status.liveSend,false);assert.equal(status.creators[0].userId,CREATOR);
    assert.equal(JSON.stringify(status).includes('stk_live_fixture_not_real'),false);
    assert.equal((await f.request('PUT','/api/stacked/config',{links:{[owner.id]:CREATOR},pilotFanUserIds:[FAN]})).statusCode,200);
    const counts=(await f.request('POST','/api/stacked/sync',{creatorId:owner.id})).json();
    assert.deepEqual(counts,{assets:1,lists:1,chats:1});
    const item=f.engine.catalog(owner.id).find(m=>m.id==='asset_beach')!;assert.equal(item.platform,'stacked');assert.equal(item.approved,undefined,'new library items need explicit approval (D6)');
    const c=f.conv();assert.equal(c.fan.name,'Casey');assert.equal(c.fan.timezone,'Asia/Bangkok');assert.equal(c.fan.newSubscriber,true);assert.equal(c.takeover,false,'imported creator history is not a takeover');
    assert.deepEqual(f.engine.messages(c.id).map(m=>m.role),['fan','human']);assert.equal(c.platform?.lastMessageId,102);
    assert.equal(f.fake.calls.some(x=>x.method==='POST'),false,'nothing was sent');
  }finally{await f.close();}
});

test('polling ingests new fan messages once, takes over on an unmarked creator message, and never queues replay text',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:CREATOR},pilotFanUserIds:[FAN]});await f.request('POST','/api/stacked/sync',{creatorId:owner.id});
    f.fake.fanSays('how is your day going?');
    assert.deepEqual((await f.request('POST','/api/stacked/poll')).json(),{messages:1,payments:0});
    assert.deepEqual((await f.request('POST','/api/stacked/poll')).json(),{messages:0,payments:0},'no duplicates');
    assert.equal(f.store.all<Job>('job').length,0,'no model configured: no draft, never a replay fixture');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='stacked_reply_skipped'));
    f.fake.creatorTypes('typed by the creator in the Stacked app');
    await f.request('POST','/api/stacked/poll');
    assert.equal(f.conv().takeover,true,'a person replied on the platform: the AI steps back');
  }finally{await f.close();}
});

test('accepted replies are a dry run until Live sending is on; then text and PPV are sent with idempotency keys and the payment unlocks the offer',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:CREATOR},pilotFanUserIds:[FAN]});await f.request('POST','/api/stacked/sync',{creatorId:owner.id});
    const cat=f.engine.catalog(owner.id).map(m=>({...m,approved:true}));f.store.put('catalog',owner.id,cat,owner.id);
    const c=f.conv();c.state={...c.state,lastEngagement:'warm'};f.store.put('conversation',c.id,c,owner.id);
    // A hand-built fixed reply with a paid offer, so no model is needed: the engine path is the same as for an AI draft.
    const deliverWith=(content:string,offer?:any)=>{const conv=f.conv(),job:Job={id:randomUUID(),conversationId:conv.id,status:'queued',kind:'reply',source:'fixed',replySource:'fixed',content,decision:{stage:offer?'offer':'rapport',reasons:[],offer},conversationRevision:conv.revision,creatorRevision:f.engine.creator(owner.id).revision,controlEpoch:conv.controlEpoch,globalEpoch:f.engine.global().epoch,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()};f.store.put('job',job.id,job,owner.id);f.engine.deliver(job);return job;};
    deliverWith('thanks for the chat');await f.sync.flush();
    assert.equal(f.store.all<any>('outbox')[0].status,'dry_run');assert.equal(f.fake.calls.some(x=>x.method==='POST'),false);
    await f.request('PUT','/api/stacked/config',{liveSend:true});
    const job=deliverWith('made this one for you\n\nopen it when you are ready',{price:12,media:[{id:'asset_beach',name:'Beach collection'}],ladderIndex:0});await f.sync.flush();
    const sent=f.store.all<any>('outbox').find(o=>o.jobId===job.id);assert.equal(sent.status,'sent',sent.error);
    const text=f.fake.calls.find(x=>x.path.endsWith('/messages')&&x.method==='POST')!;assert.equal(text.body.sendIdempotencyKey,`holeai:${job.id}:t0`);assert.ok(JSON.parse(text.body.data).holeai.jobId);
    const ppv=f.fake.calls.find(x=>x.path.endsWith('/ppv'))!;assert.equal(ppv.body.unitAmount,1200);assert.equal(ppv.body.caption,'open it when you are ready');
    const offer=f.conv().state.offers!.find(o=>o.price===12)!;assert.ok(offer.externalId?.startsWith('ppv_'));assert.equal(offer.unitAmountGross,1350);
    await f.request('POST','/api/stacked/poll');assert.equal(f.conv().takeover,false,'our own sends are recognised, not mistaken for a human reply');
    f.fake.transactions.push({transactionId:'tx_1',creatorUserId:CREATOR,type:'ppv_message',status:'succeeded',currency:'usd',paidUnitAmount:1350,saleUnitAmount:1200,refundedUnitAmount:0,netCreatorUnitAmount:1000,platformFeeUnitAmount:0,agencyFeeUnitAmount:0,affiliateFeeUnitAmount:0,occurredAt:new Date(Date.now()+1000).toISOString(),buyerUserId:FAN});
    assert.equal((await f.request('POST','/api/stacked/poll')).json().payments,1);
    assert.equal((await f.request('POST','/api/stacked/poll')).json().payments,0,'a transaction applies once');
    const s=f.conv().state;assert.equal(s.purchases,1);assert.equal(s.ladderIndex,1);assert.equal(s.offers!.find(o=>o.price===12)?.status,'unlocked');
  }finally{await f.close();}
});

test('stop controls cancel a queued send; replay text and non-Stacked media are never sent',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:CREATOR},pilotFanUserIds:[FAN],liveSend:true});await f.request('POST','/api/stacked/sync',{creatorId:owner.id});
    const mk=(source:Job['source'],replySource:Job['replySource'],offer?:any)=>{const conv=f.conv(),job:Job={id:randomUUID(),conversationId:conv.id,status:'queued',kind:'reply',source,replySource,content:'a reply',decision:{stage:'rapport',reasons:[],offer},conversationRevision:conv.revision,creatorRevision:f.engine.creator(owner.id).revision,controlEpoch:conv.controlEpoch,globalEpoch:f.engine.global().epoch,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()};f.store.put('job',job.id,job,owner.id);f.engine.deliver(job);return job;};
    mk('replay','replay');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='outbox_refused'&&/Replay/.test(a.reason)));
    mk('fixed','fixed',{price:12,media:[{id:'local-only-media'}],ladderIndex:0});
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='outbox_refused'&&/not a synced Stacked/.test(a.reason)));
    mk('fixed','fixed');
    await f.request('POST','/api/control',{stopped:true});await f.sync.flush();
    assert.equal(f.store.all<any>('outbox').at(-1).status,'cancelled');assert.equal(f.fake.calls.some(x=>x.method==='POST'),false,'nothing reached the fan');
  }finally{await f.close();}
});

function deliverJob(f:any,content:string,decision:any){const conv=f.conv(),job:Job={id:randomUUID(),conversationId:conv.id,status:'queued',kind:'reply',source:'fixed',replySource:'fixed',content,decision:{reasons:[],...decision},conversationRevision:conv.revision,creatorRevision:f.engine.creator(owner.id).revision,controlEpoch:conv.controlEpoch,globalEpoch:f.engine.global().epoch,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()};f.store.put('job',job.id,job,owner.id);f.engine.deliver(job);return job;}
async function linked(f:any,live=true){await f.request('PUT','/api/stacked/config',{links:{[owner.id]:CREATOR},pilotFanUserIds:[FAN],liveSend:live});await f.request('POST','/api/stacked/sync',{creatorId:owner.id});f.store.put('catalog',owner.id,f.engine.catalog(owner.id).map((m:any)=>({...m,approved:true})),owner.id);}

test('a switched-on service acknowledgment is sent and the AI keeps the chat; the team gets a notification',async()=>{
  const f=await fixture();try{
    await linked(f);deliverJob(f,'yes, i do those. what did you have in mind?',{stage:'service',serviceRequest:{type:'videocalls',ratePerMin:5},notify:{type:'service',reason:'videocalls requested',serviceType:'videocalls',ratePerMin:5}});
    assert.equal(f.conv().takeover,false);assert.equal(f.store.all<any>('notification').length,1);await f.sync.flush();
    assert.equal(f.fake.calls.filter((x:any)=>x.method==='POST'&&x.path.endsWith('/messages')).length,1,'the acknowledgment reached the fan');
    assert.equal(f.store.all<any>('outbox')[0].status,'sent');
  }finally{await f.close();}
});

test('our own free-media send is never mistaken for a human reply',async()=>{
  const f=await fixture();try{
    await linked(f);deliverJob(f,'a little something',{stage:'rapport',offer:{price:0,media:[{id:'asset_beach'}]}});await f.sync.flush();
    assert.equal(f.store.all<any>('outbox')[0].status,'sent');
    await f.request('POST','/api/stacked/poll');
    assert.equal(f.conv().takeover,false);assert.equal(f.engine.messages(f.conv().id).filter((m:any)=>m.role==='human').length,1,'only the imported history message');
  }finally{await f.close();}
});

test('an unmatched PPV payment is retried, and a reviewed one can be linked by the operator',async()=>{
  const f=await fixture();try{
    await linked(f);const job=deliverJob(f,'for you',{stage:'offer',offer:{price:12,media:[{id:'asset_beach'}],ladderIndex:0}});await f.sync.flush();
    const offerMessage=f.engine.messages(f.conv().id).find((m:any)=>m.jobId===job.id&&m.offer)!;
    const tx=(id:string,amount:number)=>({transactionId:id,creatorUserId:CREATOR,type:'ppv_message',status:'succeeded',currency:'usd',paidUnitAmount:amount,saleUnitAmount:1200,refundedUnitAmount:0,netCreatorUnitAmount:1000,platformFeeUnitAmount:0,agencyFeeUnitAmount:0,affiliateFeeUnitAmount:0,occurredAt:new Date(Date.now()+1000).toISOString(),buyerUserId:FAN});
    // The gross amount was not recorded yet when the transaction first appears: unmatched, then retried.
    const c=f.conv(),offer=c.state.offers!.find((o:any)=>o.price===12)!;const gross=offer.unitAmountGross;offer.unitAmountGross=undefined;f.store.put('conversation',c.id,c,owner.id);
    f.fake.transactions.push(tx('tx_late',gross!));
    assert.equal((await f.request('POST','/api/stacked/poll')).json().payments,0);
    const c2=f.conv();c2.state.offers!.find((o:any)=>o.price===12)!.unitAmountGross=gross;f.store.put('conversation',c2.id,c2,owner.id);
    assert.equal((await f.request('POST','/api/stacked/poll')).json().payments,1,'retried within 24 hours');
    // A payment whose amount never matches is left for review and can be linked by hand.
    const second=deliverJob(f,'another one',{stage:'offer',offer:{price:18,media:[{id:'asset_beach'}],ladderIndex:1}});await f.sync.flush();
    f.fake.transactions.push(tx('tx_odd',1999));await f.request('POST','/api/stacked/poll');
    const queue=(await f.request('GET','/api/stacked/payments/review')).json();assert.ok(queue.some((q:any)=>q.transactionId==='tx_odd'));
    const msg=f.engine.messages(f.conv().id).find((m:any)=>m.jobId===second.id&&m.offer)!;
    assert.equal((await f.request('POST','/api/stacked/payments/tx_odd/link',{conversationId:f.conv().id,messageId:msg.id})).statusCode,200);
    assert.equal(f.conv().state.purchases,2);assert.ok(offerMessage);
  }finally{await f.close();}
});

test('a pause and resume between local acceptance and sending cancels the stale reply',async()=>{
  const f=await fixture();try{
    await linked(f);deliverJob(f,'hello again',{stage:'rapport'});
    await f.request('PATCH',`/api/conversations/${f.conv().id}`,{paused:true});await f.request('PATCH',`/api/conversations/${f.conv().id}`,{paused:false});
    await f.sync.flush();
    assert.equal(f.store.all<any>('outbox')[0].status,'cancelled');assert.equal(f.fake.calls.some((x:any)=>x.method==='POST'),false);
  }finally{await f.close();}
});

test('fan list: with a list, other fans are never imported, answered or sent to; no list means every fan (owner 2026-10-13)',async()=>{
  const f=await fixture();try{
    // A list first: only those fans (the old pilot flow); then no list: every fan.
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:CREATOR},pilotFanUserIds:['nobody_yet']});
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:CREATOR}});
    const synced=(await f.request('POST','/api/stacked/sync',{creatorId:owner.id})).json();
    assert.equal(synced.chats,1,'chats are listed (read only)');
    assert.equal(f.store.all<any>('conversation').length,0,'but a fan who is not on the allowlist is not imported');
    await f.sync.poll();assert.equal(f.store.all<any>('conversation').length,0,'poll skips them too');
    await f.request('PUT','/api/stacked/config',{pilotFanUserIds:[FAN]});await f.sync.poll();
    const conv=f.store.all<any>('conversation')[0];assert.equal(conv?.platform.fanUserId,FAN,'the pilot fan is imported');
    // Removing the fan later stops sending even for an outbox item that was already planned.
    await f.request('PUT','/api/stacked/config',{pilotFanUserIds:['someone_else'],liveSend:true});
    f.store.put('outbox','o1',{id:'o1',jobId:'j1',conversationId:conv.id,creatorId:owner.id,creatorUserId:CREATOR,channelUrl:CHANNEL,manual:false,handoffAfterSend:false,messageIds:[],plan:[{operation:'sendText',channelUrl:CHANNEL,body:{text:'hi'}}],status:'pending',results:[],createdAt:Date.now(),updatedAt:Date.now()},owner.id);
    await f.sync.flush();
    const item=f.store.get<any>('outbox','o1');assert.equal(item.status,'cancelled');assert.match(item.error,/pilot allowlist/);
    assert.equal(f.fake.calls.some((x:any)=>x.method==='POST'),false,'nothing was sent');
  }finally{await f.close();}
});

test('her mass messages are part of the chat, never a takeover; a mass PPV is a waiting PPV she nudges, and his payment gets her thank-you',async()=>{
  const f=await fixture();try{
    await f.request('PUT','/api/stacked/config',{links:{[owner.id]:CREATOR},pilotFanUserIds:[FAN]});await f.request('POST','/api/stacked/sync',{creatorId:owner.id});
    f.fake.massArrives('good morning babes ☀️ who is up');
    await f.request('POST','/api/stacked/poll');
    assert.equal(f.conv().takeover,false,'a mass message reaches every fan on the list: the AI keeps every chat');
    assert.equal(f.store.all<Job>('job').length,0,'no reply to her own mass message');
    const ppvId=f.fake.massArrives('a little sunday treat for my favourites 😘',{unitAmount:1500,gross:1688,assets:['asset_beach']});
    await f.request('POST','/api/stacked/poll');
    const s=f.conv().state,offer=s.offers!.find(o=>o.source==='mass')!;
    assert.equal(f.conv().takeover,false);assert.ok(offer,'the mass PPV is in the funnel');
    assert.equal(offer.price,15);assert.equal(offer.externalId,ppvId);assert.equal(offer.unitAmountGross,1688);assert.deepEqual(offer.mediaIds,['asset_beach']);
    assert.equal(s.pendingOfferId,offer.messageId,'she nudges it and sells nothing on top of it');assert.equal(s.firstOfferSent,true);
    const shown=f.engine.messages(f.conv().id).find(m=>m.id===offer.messageId)!;assert.equal(shown.role,'human');assert.equal(shown.offer?.price,15);assert.equal(shown.offer?.media[0].id,'asset_beach');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='mass_message_received'&&a.paid));
    f.fake.transactions.push({transactionId:'tx_mass',creatorUserId:CREATOR,type:'ppv_message',status:'succeeded',currency:'usd',paidUnitAmount:1688,saleUnitAmount:1500,refundedUnitAmount:0,netCreatorUnitAmount:1200,platformFeeUnitAmount:0,agencyFeeUnitAmount:0,affiliateFeeUnitAmount:0,occurredAt:new Date(Date.now()+1000).toISOString(),buyerUserId:FAN});
    assert.equal((await f.request('POST','/api/stacked/poll')).json().payments,1,'the payment matches the mass PPV');
    const after=f.conv().state;assert.equal(after.purchases,1);assert.equal(after.payoffDue,true,'her next reply thanks him for it');assert.equal(after.pendingOfferId,undefined);
    assert.equal(after.ladderIndex,0,'a mass PPV never moves her ladder');
    f.fake.creatorTypes('typed by the creator in the Stacked app');await f.request('POST','/api/stacked/poll');
    assert.equal(f.conv().takeover,true,'a message she types herself still means a person took over');
  }finally{await f.close();}
});

test('her bubbles reach Stacked with their typing gaps: the next one waits for its time, and a pause in between stops the rest',async()=>{
  const f=await fixture();try{
    await linked(f);
    const c=f.store.get('creator',owner.id)as Creator;c.config={...c.config,replySpeed:'natural'};f.store.put('creator',owner.id,c,owner.id);
    deliverJob(f,'omg wait\n\nthat is so late\n\nhope u ate something',{stage:'rapport'});
    const posts=()=>f.fake.calls.filter((x:any)=>x.method==='POST'&&x.path.endsWith('/messages')).length;
    await f.sync.flush();assert.equal(posts(),1,'the first bubble goes at once');
    await f.sync.flush();assert.equal(posts(),1,'the second waits for its typing time');
    f.store.put('meta','clockOffset',20_000);await f.sync.flush();assert.equal(posts(),3,'then the rest');
    assert.equal(f.store.all<any>('outbox')[0].status,'sent');
    // A pause between bubbles: what has not gone yet never goes.
    f.store.put('meta','clockOffset',0);deliverJob(f,'one\n\ntwo\n\nthree',{stage:'rapport'});await f.sync.flush();const sent=posts();
    await f.request('PATCH',`/api/conversations/${f.conv().id}`,{paused:true});f.store.put('meta','clockOffset',60_000);await f.sync.flush();
    assert.equal(posts(),sent,'paused: nothing more');
  }finally{await f.close();}
});

test('her vault syncs when it is opened (Vault page, the media button in a chat): new items come in as links, nothing downloaded, at most once a minute (owner 2026-10-12)',async()=>{
  const f=await fixture();try{
    assert.equal((await f.request('PUT','/api/stacked/config',{links:{[owner.id]:CREATOR}})).statusCode,200);
    const reads=()=>f.fake.calls.filter(x=>x.path==='/library/assets').length;
    await f.request('GET',`/api/stacked/c/${owner.id}/vault?limit=100`);
    for(let i=0;i<100&&!f.engine.catalog(owner.id).some(m=>m.id==='asset_beach');i++)await new Promise(r=>setTimeout(r,10));
    const item=f.engine.catalog(owner.id).find(m=>m.id==='asset_beach')!;assert.ok(item,'opening the vault brought the new item in');
    assert.equal(item.platform,'stacked');assert.ok(!item.thumb||/^https?:\/\//.test(item.thumb),'shown from Stacked by its link, never a copy');
    assert.equal(item.approved,undefined,'still needs her switch to be sold');
    const before=reads();await f.request('GET',`/api/stacked/c/${owner.id}/vault?limit=100`);
    assert.equal(reads(),before+1,'opened again within a minute: only the page itself reads Stacked');
    assert.equal(await f.sync.refreshVault(owner.id),0,'nothing new the second time');
    assert.equal(f.fake.calls.some(x=>x.method==='POST'),false,'reads only');
  }finally{await f.close();}
});
test("her welcome to a new sub never switches the AI off (owner 2026-10-25: celery2585)",async()=>{
  // Stacked sent her welcome 0.15 s after the fan joined; HoleAI linked the chat 14 s later and the history import did not
  // list it yet, so the next poll took it as a person taking over and the AI went silent on a new subscriber.
  const f=await fixture();try{
    f.fake.messages.length=0;
    const joined=Date.now()-20_000;
    f.fake.messages.push({messageId:97,type:"ADMM",customType:"SENDBIRD:AUTO_EVENT_MESSAGE",userId:"",createdAt:joined,text:"scarlettrose and celery2585 joined."});
    await f.request("PUT","/api/stacked/config",{links:{[owner.id]:CREATOR},pilotFanUserIds:[FAN]});await f.request("POST","/api/stacked/sync",{creatorId:owner.id});
    assert.equal(f.conv().takeover,false);
    // 1. listed late: sent before HoleAI linked the chat, it shows up only on the next poll
    f.fake.messages.push({messageId:98,type:"MESG",customType:"",userId:CREATOR,createdAt:f.conv().platform!.linkedAt-14_000,text:"Heyyyyy baeb saw u subs"});
    await f.request("POST","/api/stacked/poll");
    assert.equal(f.conv().takeover,false,"a message sent before HoleAI watched the chat is history, not a takeover");
    assert.ok(f.store.all<any>("audit").some(a=>a.action==="welcome_message_received"));
    f.fake.fanSays("Hello sweetheart, how is your day going");
    await f.request("POST","/api/stacked/poll");
    assert.equal(f.conv().takeover,false,"his first message still gets the AI");
    // 2. a real person later still takes over
    f.fake.creatorTypes("typed by her in the Stacked app");await f.request("POST","/api/stacked/poll");
    assert.equal(f.conv().takeover,true,"a message she types herself later still means a person took over");
  }finally{await f.close();}
});
test("her welcome right after the fan joins (before he writes) is not a takeover; a message long after is",async()=>{
  const f=await fixture();try{
    f.fake.messages.length=0;
    f.fake.messages.push({messageId:96,type:"ADMM",customType:"SENDBIRD:AUTO_EVENT_MESSAGE",userId:"",createdAt:Date.now()-60_000,text:"channel created."});
    await f.request("PUT","/api/stacked/config",{links:{[owner.id]:CREATOR},pilotFanUserIds:[FAN]});await f.request("POST","/api/stacked/sync",{creatorId:owner.id});
    const t=Date.now()+1000;
    f.fake.messages.push({messageId:97,type:"ADMM",customType:"SENDBIRD:AUTO_EVENT_MESSAGE",userId:"",createdAt:t,text:"scarlettrose and celery2585 joined."},
      {messageId:98,type:"MESG",customType:"",userId:CREATOR,createdAt:t+150,text:"Heyyyyy baeb saw u subs"});
    await f.request("POST","/api/stacked/poll");
    assert.equal(f.conv().takeover,false,"her welcome 0.15 s after he joined is part of the chat");
    f.fake.messages.push({messageId:99,type:"ADMM",customType:"SENDBIRD:AUTO_EVENT_MESSAGE",userId:"",createdAt:t+1000,text:"x joined."},
      {messageId:100,type:"MESG",customType:"",userId:CREATOR,createdAt:t+1000+180_000,text:"typed 3 minutes later"});
    await f.request("POST","/api/stacked/poll");
    assert.equal(f.conv().takeover,true,"3 minutes after the join it is a person, not a welcome");
  }finally{await f.close();}
});

// FIX1201 #2: every Stacked payment row keeps Stacked's own after-fee amount (netCreatorUnitAmount, "creator take-home after
// platform, agency and affiliate fees"), so her money is counted after the fee and tips count. Rows written before the fix get it
// from the ledger once: read-only, bounded, never a purchase or a tip of its own, and a failing read never stops the poll.
const ledgerTx=(id:string,type:string,paid:number,net:number,buyer=FAN)=>({transactionId:id,creatorUserId:CREATOR,type,status:'succeeded',currency:'usd',paidUnitAmount:paid,saleUnitAmount:paid,refundedUnitAmount:0,netCreatorUnitAmount:net,platformFeeUnitAmount:paid-net,agencyFeeUnitAmount:0,affiliateFeeUnitAmount:0,occurredAt:new Date(Date.now()+1000).toISOString(),buyerUserId:buyer});

test('fix1201: a tip from the linked fan keeps its after-fee amount and counts in her money; the tip record keeps what he paid',async()=>{
  const f=await fixture();try{
    await linked(f);f.fake.transactions.push(ledgerTx('tip_1','tip',2000,1600));
    assert.equal((await f.request('POST','/api/stacked/poll')).json().payments,1);
    const row=f.store.get<any>('stacked_tx','tip_1');assert.equal(row.kind,'tip');assert.equal(row.transaction.netCreatorUnitAmount,1600);assert.equal(row.transaction.buyerUserId,FAN);
    assert.equal(f.store.get<any>('tip','tip_1').amountUsd,20,'her thank-you still names what he paid');
    assert.equal(kpis(f.store,owner.id,Date.now()+60_000).tipUsd,16);
  }finally{await f.close();}
});

test('fix1201: a matched PPV payment keeps its after-fee amount, and her PPV money is counted after the fee',async()=>{
  const f=await fixture();try{
    await linked(f);deliverJob(f,'for you',{stage:'offer',offer:{price:12,media:[{id:'asset_beach'}],ladderIndex:0}});await f.sync.flush();
    const gross=f.conv().state.offers!.find((o:any)=>o.price===12)!.unitAmountGross!;
    f.fake.transactions.push(ledgerTx('tx_net','ppv_message',gross,1000));
    assert.equal((await f.request('POST','/api/stacked/poll')).json().payments,1);
    assert.equal(f.store.get<any>('stacked_tx','tx_net').transaction.netCreatorUnitAmount,1000);
    assert.equal(kpis(f.store,owner.id,Date.now()+60_000).ppvUsd,10,'$10 after the fee, not the $12 list price');
  }finally{await f.close();}
});

test('fix1201: rows written before the fix get their money from the ledger once; a failing read never stops the poll and waits 6 h',async()=>{
  let down=false;const ledgerReads:string[]=[];
  const f=await fixture(inner=>(async(url:any,init:any)=>{if(String(url).includes('startTime='))ledgerReads.push(String(url));
    return down&&String(url).includes('startTime=')?new Response('{"error":"down"}',{status:503,headers:{'content-type':'application/json'}}):inner(url,init);}) as typeof fetch);
  try{
    await linked(f);
    f.store.put('stacked_tx','old_ppv',{status:'applied',offerId:'o-old',confidence:'exact'},owner.id);   // the shape written before the fix
    f.store.put('stacked_tx','old_tip',{status:'unmatched_tip',kind:'tip'},owner.id);
    f.fake.transactions.push(ledgerTx('old_ppv','ppv_message',1350,1000),ledgerTx('old_tip','tip',500,400,'u_stranger'));
    down=true;assert.equal((await f.request('POST','/api/stacked/poll')).statusCode,200,'the poll carries on');
    assert.equal(f.store.get<any>('stacked_tx','old_ppv').transaction,undefined);
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='stacked_money_backfill_failed'));
    down=false;const reads=()=>f.fake.calls.filter(c=>c.path==='/transactions').length;let before=reads();
    await f.request('POST','/api/stacked/poll');assert.equal(reads()-before,2,'no new ledger read within 6 h of a failed one');
    f.store.put('meta',`stacked_money_backfill:${owner.id}`,{failedAt:Date.now()-7*3_600_000},owner.id);
    await f.request('POST','/api/stacked/poll');
    const ppvRow=f.store.get<any>('stacked_tx','old_ppv'),tipRow=f.store.get<any>('stacked_tx','old_tip');
    assert.equal(ppvRow.transaction.netCreatorUnitAmount,1000);assert.equal(ppvRow.status,'applied');assert.equal(ppvRow.offerId,'o-old');
    assert.equal(tipRow.transaction.netCreatorUnitAmount,400);assert.equal(tipRow.status,'unmatched_tip');
    assert.ok(ledgerReads.some(u=>u.includes('type=ppv_message'))&&ledgerReads.some(u=>u.includes('type=tip')),'reads only the two payment types it fills');
    assert.equal(f.store.all('tip').length,0,'no tip record made');assert.equal(f.store.all('purchase').length,0,'no purchase made');
    before=reads();await f.request('POST','/api/stacked/poll');assert.equal(reads()-before,2,'done once: only the two usual reads');
  }finally{await f.close();}
});

test('fix1201: the ledger read only adds what a row lacks; who paid, as the row already holds it, is never overwritten',async()=>{
  const f=await fixture();try{
    await linked(f);
    f.store.put('stacked_tx','old_unm',{status:'unmatched',transactionId:'old_unm',transaction:{buyerUserId:'u_stranger',paidUnitAmount:1000,currency:'usd',occurredAt:new Date(Date.now()-86_400_000).toISOString()}},owner.id);
    const t:any=ledgerTx('old_unm','ppv_message',1000,800);delete t.buyerUserId;f.fake.transactions.push(t);   // the ledger no longer names him
    await f.request('POST','/api/stacked/poll');
    const row=f.store.get<any>('stacked_tx','old_unm');
    assert.equal(row.transaction.netCreatorUnitAmount,800);assert.equal(row.transaction.buyerUserId,'u_stranger','who paid is kept');assert.equal(row.status,'unmatched');
    assert.equal(kpis(f.store,owner.id,Date.now()+60_000).noChat.usd,8,'still counted, after the fee');
  }finally{await f.close();}
});
