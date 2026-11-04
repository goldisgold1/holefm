// The live-check tool is read-only by construction: verified against a fake Stacked API (no network).
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {readOnlyFetch,runLiveCheck} from '../tools/stacked-live-check.ts';

const json=(data:any)=>new Response(JSON.stringify(data),{status:200,headers:{'content-type':'application/json'}});
const fake=(async(url:string,init:RequestInit={})=>{
  const path=new URL(url).pathname.replace('/external-service/v1','');
  if((init.method??'GET')!=='GET')throw new Error('fake received a write');
  if(path==='/me')return json({account:{type:'creator',id:'acc'},apiKeyId:1,createdByUserId:'u_c',name:'Key',keyPrefix:'stk_live_x',scopes:['chat:read'],createdAt:new Date().toISOString()});
  if(path==='/creators')return json({creators:[{userId:'u_c',username:'luna',accessTypes:['owner']}]});
  if(path==='/library/assets')return json({assets:[]});
  if(path==='/member-lists')return json({memberLists:[]});
  if(path==='/chats')return json({chats:[{channelUrl:'ch1',name:'dm',customType:'dm',unreadMessageCount:0,messageCount:1,memberUserIds:['u_c','u_f'],lastMessage:{messageId:1,type:'MESG',customType:'',userId:'u_f',createdAt:Date.now(),text:'hi'}}]});
  if(path==='/members/u_f')return json({userId:'u_f',subscriptionId:'s',status:'active',tier:{stripeProductId:'p',name:'Fans'},joinedAt:new Date().toISOString(),cancelAtPeriodEnd:false,totalSpend:{unitAmount:0,currency:'usd'}});
  if(path==='/chats/ch1/messages')return json({messages:[{messageId:1,type:'MESG',customType:'',userId:'u_f',createdAt:Date.now(),text:'hi'}]});
  if(path==='/transactions')return json({transactions:[]});
  return new Response(JSON.stringify({error:'unexpected'}),{status:404});
}) as typeof fetch;

test('the read-only fetch refuses every write before it leaves the machine',async()=>{
  const log:any[]=[];const guarded=readOnlyFetch(fake,log);
  await assert.rejects(()=>guarded('https://api.stacked.com/external-service/v1/chats/ch1/messages',{method:'POST',body:'{}'}),/refused POST/);
  assert.equal(log.length,0);
});

test('the live check links, syncs and polls with GET requests only and queues nothing',async()=>{
  const dir=mkdtempSync(join(tmpdir(),'holeai-live-check-'));
  try{
    const none=await runLiveCheck({key:'stk_live_fixture_not_real',dataDir:join(dir,'data'),pilotFanUserIds:['someone_else'],fetchImpl:fake});
    assert.equal(none.error,undefined);assert.deepEqual(none.synced,{assets:0,lists:0,chats:1});assert.equal(none.conversations,0,'a fan not on the list is not imported');
    const r=await runLiveCheck({key:'stk_live_fixture_not_real',dataDir:join(dir,'data'),pilotFanUserIds:['u_f'],fetchImpl:fake});
    assert.equal(r.error,undefined);assert.equal(r.linkedCreatorUserId,'u_c');assert.deepEqual(r.synced,{assets:0,lists:0,chats:1});assert.equal(r.conversations,1);
    assert.ok(r.requests.length>0);assert.ok(r.requests.every(x=>x.method==='GET'));
    assert.equal(JSON.stringify(r).includes('stk_live_fixture_not_real'),false);
  }finally{rmSync(dir,{recursive:true,force:true});}
});
