// ROUND2 1129 (FUNNEL): the daily member read ran only inside the chat poll and skipped fans quiet for 30+ days (and any chat
// outside Stacked's newest 50), so a wrong "not a member" flag on a quiet fan stayed until he wrote again (6 of 9 Stacked fans).
// Now the poll also re-reads, once a day each, the Stacked fans whose flag is false or unset, at most MEMBER_REFRESH_PER_POLL per
// poll and MEMBER_REFRESH_PER_DAY per day (one GET /members/{id} each: extra provider calls, capped). Mocked API only, fictional data.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import * as SS from '../server/stacked-sync.ts';
// The names the fix exports (fallbacks = the intended values, so the RED run on old code fails on behaviour, not on an import).
const X=SS as Record<string,any>,MEMBER_REFRESH_PER_DAY:number=X.MEMBER_REFRESH_PER_DAY??20,MEMBER_REFRESH_PER_POLL:number=X.MEMBER_REFRESH_PER_POLL??1,MEMBER_REFRESH_KEY:string=X.MEMBER_REFRESH_KEY??'stacked_member_refresh';
import {INITIAL_CONFIG,type Conversation,type Creator} from '../shared/types.ts';

const CREATOR='u_creator_d',ACTIVE='u_fan_active',CHANNEL='dm_active';
const owner:Creator={id:'dormant-creator',name:'Luna',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:false,replySpeed:'instant',nudgeEnabled:false}};
const DAY=86400_000;

async function fixture(){
  const status=new Map<string,string>([[ACTIVE,'active']]),reads:string[]=[],errors=new Set<string>();
  const json=(data:any,code=200)=>new Response(JSON.stringify(data),{status:code,headers:{'content-type':'application/json'}});
  const messages=[{messageId:101,type:'MESG',customType:'',userId:ACTIVE,createdAt:Date.now()-60_000,text:'hey there'}];
  const fetchImpl=(async(url:string,init:RequestInit)=>{
    const u=new URL(url),path=u.pathname.replace('/external-service/v1',''),method=init.method??'GET';
    if(path==='/library/assets')return json({assets:[]});
    if(path==='/member-lists')return json({memberLists:[]});
    if(path==='/chats')return json({chats:[{channelUrl:CHANNEL,name:'dm',customType:'dm',unreadMessageCount:0,messageCount:1,memberUserIds:[CREATOR,ACTIVE],lastMessage:messages.at(-1),members:[{userId:ACTIVE,nickname:'A',isOnline:true,lastSeenAt:0,isBlockedByCreator:false,isBlockingCreator:false}]}]});
    const m=path.match(/^\/members\/([^/]+)$/);
    if(m){reads.push(m[1]);if(errors.has(m[1]))return json({error:'not found'},404);return json({userId:m[1],subscriptionId:'sub',status:status.get(m[1])??'canceled',tier:{stripeProductId:'prod',name:'Fans'},joinedAt:new Date(Date.now()-90*DAY).toISOString(),cancelAtPeriodEnd:false,totalSpend:{unitAmount:1200,currency:'usd'},displayName:'F',timezone:'UTC'});}
    if(path===`/chats/${CHANNEL}/messages`&&method==='GET'){const after=Number(u.searchParams.get('afterMessageId')??0);return json({messages:messages.filter(x=>x.messageId>after).reverse()});}
    if(path==='/transactions')return json({transactions:[]});
    if(path==='/mass-messages')return json({massMessages:[]});
    return json({error:`unexpected ${method} ${path}`},404);
  }) as typeof fetch;
  const store=new Store(':memory:');
  const {app,sync}=await createApplication(store,{stackedKey:'stk_live_fixture_not_real',stackedFetch:fetchImpl});await app.ready();
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  sync.saveConfig({links:{[owner.id]:CREATOR},pilotFanUserIds:[]});
  await sync.sync(owner.id);
  const template=store.all<Conversation>('conversation',owner.id).find(c=>c.platform?.channelUrl===CHANNEL)!;
  /** A quiet fan (40 days, so dormant) whose chat is not among the chats Stacked lists first. */
  const dormant=(fanUserId:string,flag:boolean|undefined,checkedAgo?:number)=>{
    const c=structuredClone(template);c.id=randomUUID();
    c.platform={...c.platform!,fanUserId,channelUrl:`dm_${fanUserId}`,linkedAt:Date.now()-60*DAY,lastMessageId:5};
    c.state={...c.state,lastFanAt:Date.now()-40*DAY};
    c.fan={...c.fan,subscriber:flag,spentCheckedAt:checkedAgo===undefined?undefined:Date.now()-checkedAgo};
    if(flag===undefined)delete (c.fan as any).subscriber;
    store.put('conversation',c.id,c,owner.id);return c.id;
  };
  const conv=(id:string)=>store.get<Conversation>('conversation',id)!;
  const quietReads=()=>reads.filter(r=>r!==ACTIVE).length;
  return {store,sync,status,errors,reads,quietReads,dormant,conv,close:async()=>{await app.close();store.close();}};
}

test('a quiet fan wrongly flagged "not a member" is re-read on the daily member read, and the flag follows Stacked (audited)',async()=>{
  const f=await fixture();try{
    const id=f.dormant('u_quiet_1',false,2*DAY);f.status.set('u_quiet_1','trialing');
    await f.sync.poll();
    assert.equal(f.conv(id).fan.subscriber,true,'a trial is a member: the flag is fixed without him writing');
    assert.ok(f.store.all<any>('audit').some(a=>a.action==='stacked_subscriber_changed'&&a.conversationId===id&&a.to===true));
    // Unset flag (never read): read too.
    const unset=f.dormant('u_quiet_2',undefined);f.status.set('u_quiet_2','active');
    await f.sync.poll();
    assert.equal(f.conv(unset).fan.subscriber,true);
  }finally{await f.close();}
});

test('bounded: one read per poll, at most the day cap per day, each fan at most once a day, members never re-read while quiet',async()=>{
  const f=await fixture();try{
    assert.equal(MEMBER_REFRESH_PER_POLL,1);assert.ok(MEMBER_REFRESH_PER_DAY>=1&&MEMBER_REFRESH_PER_DAY<=50,'a written cap');
    const n=MEMBER_REFRESH_PER_DAY+5;
    for(let k=0;k<n;k++)f.dormant(`u_many_${k}`,false,2*DAY);
    const member=f.dormant('u_member',true,2*DAY);
    await f.sync.poll();assert.equal(f.quietReads(),1,'one extra read per poll');
    for(let k=0;k<n+10;k++)await f.sync.poll();
    assert.equal(f.quietReads(),MEMBER_REFRESH_PER_DAY,'the day cap holds');
    assert.equal(new Set(f.reads.filter(r=>r!==ACTIVE)).size,f.quietReads(),'never the same fan twice in a day');
    assert.ok(!f.reads.includes('u_member'),'a quiet fan already flagged member is not re-read');
    assert.equal(f.conv(member).fan.subscriber,true);
    // The next day the counter starts again (one record, overwritten).
    const row=f.store.get<any>('meta',MEMBER_REFRESH_KEY);assert.equal(row.used,MEMBER_REFRESH_PER_DAY);
    f.store.put('meta',MEMBER_REFRESH_KEY,{...row,day:'2000-01-01'});
    await f.sync.poll();assert.equal(f.quietReads(),MEMBER_REFRESH_PER_DAY+1);
  }finally{await f.close();}
});

test('a fan read in the last 24 h is not read again, and an active fan still gets his normal daily read',async()=>{
  const f=await fixture();try{
    const recent=f.dormant('u_recent',false,2*3600_000);
    for(let k=0;k<3;k++)await f.sync.poll();
    assert.ok(!f.reads.includes('u_recent'));assert.equal(f.conv(recent).fan.subscriber,false);
    assert.ok(f.reads.includes(ACTIVE)||f.store.all<Conversation>('conversation').some(c=>c.platform?.fanUserId===ACTIVE&&c.fan.spentCheckedAt),'the active fan keeps his read');
  }finally{await f.close();}
});

test('a Stacked error on one quiet fan does not stop the poll or the others',async()=>{
  const f=await fixture();try{
    const bad=f.dormant('u_err',false,3*DAY),good=f.dormant('u_ok',false,2*DAY);f.status.set('u_ok','active');f.errors.add('u_err');
    for(let k=0;k<3;k++)await f.sync.poll();
    assert.equal(f.conv(good).fan.subscriber,true);assert.equal(f.conv(bad).fan.subscriber,false);
    assert.equal(f.reads.filter(r=>r==='u_err').length,1,'a failing fan is tried once a day, not on every poll');
  }finally{await f.close();}
});
