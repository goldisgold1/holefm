// FUNNEL 2026-11-29: "Nothing left to sell this fan" on 129 of 130 Stacked reply turns. Her only script is aimed at All Members,
// which matches on conversation.fan.subscriber. That flag came from Stacked's member status read once, at import, against the
// list-filter words ('active', 'expiring'), while GET /members/{id} returns the raw subscription status (Stacked's own API doc:
// `trialing`, `active`, `past_due`, `unpaid`, `canceled`). So a member on a trial or in a payment retry read as "not a subscriber",
// and the flag was never read again. Mocked API only: no network, fictional data.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {onList,sellableLeft} from '../server/rules.ts';
import {INITIAL_CONFIG,type Conversation,type Creator,type Media,type Script} from '../shared/types.ts';

const CREATOR='u_creator_f',FAN='u_fan_f',CHANNEL='dm_funnel_1';
const owner:Creator={id:'funnel-creator',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:false,replySpeed:'instant',nudgeEnabled:false}};
const item:Media={id:'asset_set1',name:'Set one',type:'photo',approved:true,heat:1,description:'Styled shoot.'};
const allMembers:Script={id:'s1',accountId:owner.id,name:'Main funnel',description:'',active:true,aiMode:true,manualMode:false,
  templates:[{id:'t1',name:'t1',aiMode:true,message:'',price:10,media:[item],followUps:[],creatorTags:[]}],
  rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:['system:all-members']}};

async function fixture(initial:string){
  const member={status:initial};
  const json=(data:any,status=200)=>new Response(JSON.stringify(data),{status,headers:{'content-type':'application/json'}});
  const messages=[{messageId:101,type:'MESG',customType:'',userId:FAN,createdAt:Date.now()-60_000,text:'hey there'}];
  const fetchImpl=(async(url:string,init:RequestInit)=>{
    const u=new URL(url),path=u.pathname.replace('/external-service/v1',''),method=init.method??'GET';
    if(path==='/library/assets')return json({assets:[]});
    if(path==='/member-lists')return json({memberLists:[{listId:'system:all-members',name:'All Members',memberCount:4,isSystem:true}]});
    if(path==='/chats')return json({chats:[{channelUrl:CHANNEL,name:'dm',customType:'dm',unreadMessageCount:0,messageCount:messages.length,memberUserIds:[CREATOR,FAN],lastMessage:messages.at(-1),members:[{userId:FAN,nickname:'Casey',isOnline:true,lastSeenAt:0,isBlockedByCreator:false,isBlockingCreator:false}]}]});
    if(path===`/members/${FAN}`)return json({userId:FAN,subscriptionId:'sub_1',status:member.status,tier:{stripeProductId:'prod',name:'Fans'},joinedAt:new Date().toISOString(),cancelAtPeriodEnd:false,totalSpend:{unitAmount:0,currency:'usd'},displayName:'Casey',timezone:'UTC'});
    if(path===`/chats/${CHANNEL}/messages`&&method==='GET'){const after=Number(u.searchParams.get('afterMessageId')??0);return json({messages:messages.filter(m=>m.messageId>after).reverse()});}
    if(path==='/transactions')return json({transactions:[]});
    if(path==='/mass-messages')return json({massMessages:[]});
    return json({error:`unexpected ${method} ${path}`},404);
  }) as typeof fetch;
  const store=new Store(':memory:');
  const {app,engine,sync}=await createApplication(store,{stackedKey:'stk_live_fixture_not_real',stackedFetch:fetchImpl});await app.ready();
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[allMembers],owner.id);store.put('catalog',owner.id,[item],owner.id);
  sync.saveConfig({links:{[owner.id]:CREATOR},pilotFanUserIds:[FAN]});
  await sync.sync(owner.id);
  const conv=()=>store.all<Conversation>('conversation',owner.id).find(c=>c.platform?.channelUrl===CHANNEL)!;
  // A day later: the daily member read (the same one that refreshes his spend) is due.
  const dayLater=async(status:string)=>{member.status=status;const c=conv();c.fan.spentCheckedAt=Date.now()-2*86400_000;store.put('conversation',c.id,c,owner.id);await sync.poll();};
  const sellable=()=>sellableLeft(conv(),engine.creator(owner.id).config,[allMembers],[item]);
  return {store,conv,dayLater,sellable,close:async()=>{await app.close();store.close();}};
}

for(const status of ['trialing','past_due','active']){
  test(`a member whose raw Stacked status is ${status} is a subscriber: All Members matches and her script has something to sell`,async()=>{
    const f=await fixture(status);try{
      assert.equal(f.conv().fan.subscriber,true,`raw status ${status} still has access`);
      assert.equal(onList(f.conv().fan,'system:all-members'),true);
      assert.equal(f.sellable(),true,'not "Nothing left to sell this fan"');
    }finally{await f.close();}
  });
}

for(const status of ['canceled','unpaid']){
  test(`a member whose raw Stacked status is ${status} is not a subscriber (healthy case: the fix does not open selling to everyone)`,async()=>{
    const f=await fixture(status);try{
      assert.equal(f.conv().fan.subscriber,false);
      assert.equal(f.sellable(),false);
    }finally{await f.close();}
  });
}

test('the subscriber flag follows Stacked on the daily member read, both ways, and each change is audited',async()=>{
  const f=await fixture('canceled');try{
    assert.equal(f.conv().fan.subscriber,false);
    await f.dayLater('active');
    assert.equal(f.conv().fan.subscriber,true,'he subscribed again after the chat was imported');
    assert.equal(f.sellable(),true);
    await f.dayLater('canceled');
    assert.equal(f.conv().fan.subscriber,false,'his membership ended');
    assert.equal(f.sellable(),false);
    const changes=f.store.all<any>('audit').filter(a=>a.action==='stacked_subscriber_changed');
    assert.deepEqual(changes.map(a=>[a.from,a.to,a.status]),[[false,true,'active'],[true,false,'canceled']]);
  }finally{await f.close();}
});
