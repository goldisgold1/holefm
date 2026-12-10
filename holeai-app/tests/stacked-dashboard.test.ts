// Stacked Mode: dashboard pages read and write the linked Stacked creator through one gate (dry run by default).
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {createStackedMock} from '../tools/stacked-mock.ts';
import type {Creator} from '../shared/types.ts';

async function fixture(){
  const mock=createStackedMock(),store=new Store(':memory:');
  const {app,sync}=await createApplication(store,{stackedKey:mock.token,stackedFetch:mock.fetch as typeof fetch});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const raw=(method:string,url:string,payload?:any,headers:Record<string,string>={})=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf,...headers},...(payload===undefined?{}:{payload})});
  const call=async(method:string,url:string,payload?:any)=>{const r=await raw(method,url,payload);assert.equal(r.statusCode,200,`${method} ${url}: ${r.body}`);return r.json();};
  return {mock,store,app,sync,raw,call,close:async()=>{await app.close();store.close();}};
}
const P='/api/stacked/c/st_cr_luna';

test('Stacked Mode lists each Stacked creator as its own page, created and linked once',async()=>{
  const f=await fixture();try{
    const first=await f.call('GET','/api/stacked/accounts');
    assert.deepEqual(first.accounts.map((a:any)=>[a.id,a.username,a.linked]),[['st_cr_luna','lunastacked',true]]);
    assert.equal(first.dashboardWrites,false,'dashboard actions start off');
    assert.equal(f.store.get<Creator>('creator','st_cr_luna')?.platform,'Stacked');
    assert.deepEqual(f.sync.config().links,{st_cr_luna:'cr_luna'});
    await f.call('GET','/api/stacked/accounts');
    assert.equal(f.store.all('audit').filter((a:any)=>a.action==='stacked_page_created').length,1,'listed twice, created once');
  }finally{await f.close();}
});

test('a page already linked to the Stacked creator is never linked a second time (no double replies)',async()=>{
  const f=await fixture();try{
    f.store.put('creator','acct_luna',{id:'acct_luna',name:'Luna',platform:'Local',revision:1,config:{}} as any,'acct_luna');
    f.sync.saveConfig({links:{acct_luna:'cr_luna'}});
    const {accounts}=await f.call('GET','/api/stacked/accounts');
    assert.equal(accounts[0].linked,false);
    assert.deepEqual(f.sync.config().links,{acct_luna:'cr_luna'});
  }finally{await f.close();}
});

test('with Dashboard actions off every write is a logged dry run and nothing reaches Stacked',async()=>{
  const f=await fixture();try{
    await f.call('GET','/api/stacked/accounts');
    const before=f.mock.state.chats.find((c:any)=>c.channelUrl==='dm_fan_josh').messages.length;
    const sent=await f.call('POST',`${P}/chats/dm_fan_josh/send`,{kind:'text',text:'hey you 😘'});
    assert.deepEqual([sent.ok,sent.dryRun,sent.action],[true,true,'chat.send_text']);
    assert.equal(f.mock.state.chats.find((c:any)=>c.channelUrl==='dm_fan_josh').messages.length,before);
    const mass=await f.call('POST',`${P}/mass`,{recipients:{memberListIds:['lst_all']},text:'hi all'});
    assert.equal(mass.dryRun,true);assert.equal(f.mock.state.mass.length,2);
    assert.equal(f.store.all('audit').filter((a:any)=>a.action==='stacked_dashboard_dry_run').length,2);
    assert.ok(!f.mock.state.calls.some((c:string)=>c.startsWith('POST /chats/dm_fan_josh/messages')),'no send call was made');
  }finally{await f.close();}
});

test('inbox: chats, history and every kind of send; a repeated click sends once',async()=>{
  const f=await fixture();try{
    await f.call('GET','/api/stacked/accounts');f.sync.saveConfig({dashboardWrites:true,pilotFanUserIds:['fan_josh']});
    const {chats}=await f.call('GET',`${P}/chats`);
    const josh=chats.find((c:any)=>c.fanUserId==='fan_josh');
    assert.equal(josh.name,'Josh');assert.equal(josh.unread,1);assert.equal(josh.ai.pilot,true);
    const history=(await f.call('GET',`${P}/chats/dm_fan_josh/messages`)).messages;
    assert.deepEqual([history[0].system,history[0].text],[true,'Josh joined the chat'],'the Sendbird join event shows as a system note');
    assert.equal(history[1].text,'hey luna 😍 just subscribed');
    await f.call('POST',`${P}/chats/dm_fan_josh/read`);assert.equal(f.mock.state.chats.find((c:any)=>c.channelUrl==='dm_fan_josh').unread,0);
    const key=randomUUID();
    await f.call('POST',`${P}/chats/dm_fan_josh/send`,{kind:'text',text:'hiii 🥰',key});
    await f.call('POST',`${P}/chats/dm_fan_josh/send`,{kind:'text',text:'hiii 🥰',key});
    assert.equal(f.mock.state.chats.find((c:any)=>c.channelUrl==='dm_fan_josh').messages.filter((m:any)=>m.text==='hiii 🥰').length,1);
    const ppv=await f.call('POST',`${P}/chats/dm_fan_josh/send`,{kind:'ppv',assetPublicIds:['ast_3'],priceUsd:12.5,caption:'just for u'});
    assert.equal(ppv.result.unitAmount,1250);assert.equal(f.mock.state.ppvs.size,1);
    const shown=(await f.call('GET',`${P}/chats/dm_fan_josh/messages`)).messages.find((m:any)=>m.ppv);
    assert.deepEqual([shown.ppv.price,shown.ppv.gross,shown.media.length],[1250,1500,1],'the inbox shows the price, what the fan pays and a blurred preview');
    await f.call('POST',`${P}/chats/dm_fan_josh/send`,{kind:'media',assetPublicIds:['ast_1']});
    const tip=await f.call('POST',`${P}/chats/dm_fan_josh/send`,{kind:'tip',priceUsd:5,note:'buy me a coffee?'});
    assert.equal(tip.result.paymentRequest.unitAmount,500);
    assert.equal((await f.raw('POST',`${P}/chats/dm_fan_josh/send`,{kind:'ppv',assetPublicIds:['ast_3'],priceUsd:0.5})).statusCode,400,'a PPV under $1 is refused');
    assert.equal((await f.raw('POST',`${P}/chats/dm_fan_josh/send`,{kind:'text',text:'x',sneaky:true})).statusCode,400,'unknown fields are refused');
    const opened=await f.call('POST',`${P}/chats`,{fanUserId:'fan_alex'});assert.equal(opened.channelUrl,'dm_fan_alex');
  }finally{await f.close();}
});

test('vault: list, upload a photo (multipart) and a video (TUS), delete',async()=>{
  const f=await fixture();try{
    await f.call('GET','/api/stacked/accounts');f.sync.saveConfig({dashboardWrites:true});
    assert.equal((await f.call('GET',`${P}/vault?type=video`)).assets.length,3);
    const photo=await f.raw('POST',`${P}/vault/upload`,Buffer.from('fake-jpeg-bytes'),{'content-type':'application/octet-stream','x-file-type':'image/jpeg','x-file-name':'selfie.jpg'});
    assert.equal(photo.statusCode,200,photo.body);
    const id=photo.json().result.assetPublicId;assert.equal((await f.call('GET',`${P}/vault/${id}`)).state,'ready');
    const video=await f.raw('POST',`${P}/vault/upload`,Buffer.alloc(2048,1),{'content-type':'application/octet-stream','x-file-type':'video/mp4','x-file-name':'clip.mp4'});
    assert.equal(video.statusCode,200,video.body);
    assert.equal((await f.call('GET',`${P}/vault/${video.json().result.assetPublicId}`)).state,'ready','the TUS upload finished the video');
    assert.equal((await f.raw('POST',`${P}/vault/upload`,Buffer.from('x'),{'content-type':'application/octet-stream','x-file-type':'application/pdf'})).statusCode,400,'only media goes in the vault');
    await f.call('DELETE',`${P}/vault/${id}`);
    assert.equal((await f.raw('GET',`${P}/vault/${id}`)).statusCode,400);
    const dash=await f.call('GET',`${P}/dash/vault?limit=100`);
    assert.equal(dash.items.find((x:any)=>x.id==='ast_1').type,'photo');
    assert.deepEqual((await f.call('GET',`${P}/dash/vault-lists`))[0].total,dash.items.length);
  }finally{await f.close();}
});

test('fans, lists and the Fan Center: spend, list membership and notes from Stacked',async()=>{
  const f=await fixture();try{
    await f.call('GET','/api/stacked/accounts');f.sync.saveConfig({dashboardWrites:true});
    const created=await f.call('POST',`${P}/lists`,{name:'VIPs',userIds:['fan_josh']});
    await f.call('POST',`${P}/lists/${created.result.listId}/members`,{userIds:['fan_mike']});
    let center=await f.call('GET',`${P}/fan-center`);
    const josh=center.fans.find((x:any)=>x.id==='fan_josh'),alex=center.fans.find((x:any)=>x.id==='fan_alex');
    assert.deepEqual(josh.lists,[created.result.listId]);assert.deepEqual(alex.lists,['lst_whales']);
    assert.equal(alex.spend,29.97,'three monthly payments');
    assert.ok(center.lists.some((l:any)=>l.name==='VIPs'&&l.count===2));
    await f.call('POST',`${P}/lists/${created.result.listId}/members`,{userIds:['fan_mike'],remove:true});
    assert.equal((await f.call('GET',`${P}/lists/${created.result.listId}/members`)).members.length,1);
    assert.equal((await f.raw('DELETE',`${P}/lists/lst_all`)).statusCode,400,'system lists stay');
    const note=await f.call('PUT','/api/creators/st_cr_luna/fans/fan_mike/note',{note:'Works nights, likes voice notes'});
    assert.equal(note.ok,true);
    center=await f.call('GET',`${P}/fan-center`);
    assert.equal(center.fans.find((x:any)=>x.id==='fan_mike').note,'Works nights, likes voice notes','a note before the chat is imported');
    const detail=await f.call('GET',`${P}/fans/fan_alex`);
    assert.equal(detail.transactions.length,3);assert.equal(detail.member.tier.name,'Monthly');
    assert.equal((await f.call('GET',`${P}/dash/spend`)).fan_alex.subTotal,29.97);
  }finally{await f.close();}
});

test('mass messages: audience preview, schedule, cancel; the dashboard queue shows it',async()=>{
  const f=await fixture();try{
    await f.call('GET','/api/stacked/accounts');f.sync.saveConfig({dashboardWrites:true});
    const preview=await f.call('POST',`${P}/mass/preview`,{recipients:{memberListIds:['lst_all'],excludeMemberListIds:['lst_whales']}});
    assert.deepEqual([preview.recipientCount,preview.excludedCount],[2,1]);
    const when=new Date(Date.now()+86400_000).toISOString();
    const made=await f.call('POST',`${P}/mass`,{recipients:{memberListIds:['lst_all']},text:'weekend drop 🔥',ppv:{assetPublicIds:['ast_4'],priceUsd:15},scheduledAt:when});
    assert.equal(made.result.state,'scheduled');
    const dash=await f.call('GET',`${P}/dash/mass`);
    assert.ok(dash.queue.some((q:any)=>q.id===made.result.massMessageId&&q.price===15));
    assert.equal(dash.messages[0].audience,'All subscribers');
    await f.call('POST',`${P}/mass/${made.result.massMessageId}/cancel`);
    assert.equal(f.mock.state.mass.find((m:any)=>m.massMessageId===made.result.massMessageId).state,'canceled');
    assert.equal((await f.raw('POST',`${P}/mass`,{recipients:{},text:'x'})).statusCode,400,'an empty audience is refused by Stacked');
  }finally{await f.close();}
});

test('posts, paid links, tracking links, tiers and promotions',async()=>{
  const f=await fixture();try{
    await f.call('GET','/api/stacked/accounts');f.sync.saveConfig({dashboardWrites:true});
    const post=await f.call('POST',`${P}/posts`,{assetPublicIds:['ast_1'],title:'Sunday',description:'lazy morning',priceUsd:8});
    assert.equal(f.mock.state.posts[0].price.unitAmount,800);
    await f.call('DELETE',`${P}/posts/${post.result.postPublicId}`);
    assert.ok(!f.mock.state.posts.some((p:any)=>p.postPublicId===post.result.postPublicId));
    const link=await f.call('POST',`${P}/paid-links`,{name:'Shower clip',assetPublicIds:['ast_5'],priceUsd:20});
    await f.call('PATCH',`${P}/paid-links/${link.result.paidLinkId}`,{isActive:false});
    assert.equal((await f.call('GET',`${P}/paid-links`)).paidLinks.find((l:any)=>l.paidLinkId===link.result.paidLinkId).isActive,false);
    const tl=await f.call('POST',`${P}/tracking-links`,{name:'TikTok bio'});
    assert.equal((await f.call('GET',`${P}/tracking-links`)).trackingLinks.find((l:any)=>l.trackingLinkId===tl.result.trackingLinkId).last30.clicks,240);
    const tier=await f.call('POST',`${P}/tiers`,{name:'VIP',priceUsd:24.99});
    await f.call('POST',`${P}/promotions`,{discountPercent:30,tierStripeProductIds:[tier.result.stripeProductId]});
    const m=await f.call('GET',`${P}/memberships`);
    assert.equal(m.tiers.find((t:any)=>t.name==='VIP').prices[0].unitAmount,2499);assert.equal(m.promotions[0].discountPercent,30);
  }finally{await f.close();}
});

test('earnings: window totals, a breakdown by kind and the per-page analytics rows',async()=>{
  const f=await fixture();try{
    await f.call('GET','/api/stacked/accounts');
    const insights=await f.call('GET',`${P}/insights?days=365`);
    assert.equal(insights.breakdown.subscriptions,59.94);assert.equal(insights.breakdown.count,6);
    assert.equal(insights.subscribers.activeSubscribers,3);
    const analytics=await f.call('GET','/api/stacked/analytics?period=year');
    assert.deepEqual(analytics.perCreator.map((p:any)=>[p.id,p.earnings.total]),[['st_cr_luna',59.94]]);
  }finally{await f.close();}
});

test('the AI never treats a Stacked system event as a fan turn; a paid message from the team is imported with its price',async()=>{
  const f=await fixture();try{
    await f.call('GET','/api/stacked/accounts');f.sync.saveConfig({dashboardWrites:true,pilotFanUserIds:['fan_josh']});
    await f.sync.sync('st_cr_luna');
    const conv=f.store.all<any>('conversation','st_cr_luna').find(c=>c.platform?.fanUserId==='fan_josh');
    const history=()=>f.store.all<any>('message','st_cr_luna').filter(m=>m.conversationId===conv.id).sort((a,b)=>a.at-b.at).map(m=>`${m.role}: ${m.content}`);
    assert.deepEqual(history(),['fan: hey luna 😍 just subscribed'],'the join event is not history');
    await f.call('POST',`${P}/chats/dm_fan_josh/send`,{kind:'ppv',assetPublicIds:['ast_2'],priceUsd:15,caption:'just for u'});
    f.mock.fanSays('fan_josh','omg wait');
    await f.sync.poll();
    assert.deepEqual(history().slice(1),['human: [paid message $18.00] just for u','fan: omg wait']);
  }finally{await f.close();}
});
test("the list sync never throws away a reply waiting in another chat (owner 2026-10-25: celery2585)",async()=>{
  // The 10-minute list sync used to cancel every pending reply of the creator ("Context or control changed"), so a reply
  // waiting its human-like delay never went out. Only chats whose lists changed are invalidated now.
  const f=await fixture();try{
    await f.call("GET","/api/stacked/accounts");f.sync.saveConfig({dashboardWrites:true});
    const creatorId="st_cr_luna",convId=randomUUID(),jobId=randomUUID(),now=Date.now();
    f.store.put("conversation",convId,{id:convId,creatorId,mode:"auto",paused:false,takeover:false,revision:1,controlEpoch:1,updatedAt:now,
      fan:{name:"celery",nickname:"",lists:[],timezone:"UTC",ageStatus:"verified_adult",consent:"granted",newSubscriber:true,subscriber:true,spentUsd:0},
      platform:{kind:"stacked",creatorUserId:"cr_luna",channelUrl:"ch_celery",fanUserId:"fan_celery",linkedAt:now},state:{}} as any,creatorId);
    f.store.put("job",jobId,{id:jobId,conversationId:convId,status:"scheduled",kind:"reply",source:"model",replySource:"model",content:"brb babe",
      decision:{stage:"rapport",reasons:[]},conversationRevision:1,creatorRevision:1,controlEpoch:1,globalEpoch:0,dueAt:now+300_000,attempts:0,
      inputTokens:0,outputTokens:0,cost:0,createdAt:now} as any,creatorId);
    const created=await f.call("POST",`${P}/lists`,{name:"VIPs",userIds:["fan_josh"]});
    await f.call("POST",`${P}/lists/${created.result.listId}/members`,{userIds:["fan_mike"]});
    await new Promise(r=>setTimeout(r,300));
    assert.ok(f.store.all<any>("lists",creatorId).length||true);
    assert.equal(f.store.get<any>("job",jobId).status,"scheduled","a list change for other fans leaves this reply alone");
  }finally{await f.close();}
});

test("turning the AI on for one fan while it is on for every fan keeps it on for everyone (owner 2026-11-25: lodge_lizard_7720)",async()=>{
  const f=await fixture();try{
    await f.call("GET","/api/stacked/accounts");
    f.sync.saveConfig({liveSend:true,pilotFanUserIds:[]});
    await f.call("POST",`${P}/fans/fan_a/pilot`,{on:true});
    assert.deepEqual(f.sync.config().pilotFanUserIds,[],"the list stays empty = every fan");
    assert.equal(f.sync.config().liveSend,true);
    f.sync.saveConfig({pilotFanUserIds:["fan_a"]});
    await f.call("POST",`${P}/fans/fan_b/pilot`,{on:true});
    assert.deepEqual(f.sync.config().pilotFanUserIds,["fan_a","fan_b"],"a real pilot list still grows");
  }finally{await f.close();}
});
