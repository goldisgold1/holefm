import {mkdtempSync,rmSync,realpathSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve,sep} from 'node:path';
import {Store} from '../_inspect/holeai/server/store.ts';
import {TOOLS} from './contract.mjs';
import {PinnedChatAccess} from './native.mjs';
import {ChatParityService} from './service.mjs';
export const BINDING='a'.repeat(64);
export function grant(){return {principal:{subject:'main.v',tenant:'main',role:'owner',creator_ids:['c1'],scopes:[...new Set(TOOLS.map(t=>t.scope))],allowed_tools:TOOLS.map(t=>t.name)},client_id:'fixture-client',grant_id:'fixture-grant',expires_at:Date.now()/1000+3600,session_binding:BINDING};}
export function fixture(){
  const temp=realpathSync(tmpdir()),dir=mkdtempSync(join(temp,'holeai-chat-parity-fixture-')),dbPath=join(dir,'workspace.sqlite');
  const store=new Store(dbPath),put=(k,id,data,c='')=>store.put(k,id,data,c);
  const owner={id:'v',username:'vincent',name:'Vincent',role:'owner',modes:['chatting','self'],hash:'NEVER-HASH',salt:'NEVER-SALT'};
  const member={id:'e',username:'eleanor',name:'Eleanor',role:'member',modes:['chatting'],permissions:['messages.view','messages.send','fans.view','fans.manage'],accountIds:['c1'],hash:'NEVER-MEMBER-HASH'};
  put('user','v',owner);put('user','e',member);put('session',BINDING,{userId:'v',key:BINDING,expires:Date.now()+3600000,csrf:'NEVER-CSRF'});
  const creator={id:'c1',name:'Creator One',platform:'Stacked',revision:5,config:{aiPaused:false,secret:'NEVER-CONFIG'}};
  put('creator','c1',creator,'c1');put('creator','c2',{...creator,id:'c2',name:'OUTSIDE-CREATOR'},'c2');
  const conv={id:'conv1',creatorId:'c1',fan:{name:'Fan',nickname:'Existing nickname',note:'Existing note',manualFlag:'keep',lists:['VIP'],spentUsd:42,ageStatus:'verified_adult',consent:'granted'},platform:{kind:'stacked',fanUserId:'fan1'},mode:'review',revision:7,controlEpoch:2,paused:false,takeover:false,updatedAt:1,state:{stage:'rapport',turns:3,offers:[]},manual:{source:'keep'},history:['existing']};
  put('conversation','conv1',conv,'c1');put('conversation','conv1b',{...conv,id:'conv1b',fan:{...conv.fan,nickname:'Second nickname'}},'c1');put('conversation','conv2',{...conv,id:'conv2',creatorId:'c2',fan:{name:'OUTSIDE-FAN'},platform:{kind:'stacked',fanUserId:'fan2'}},'c2');
  const job={id:'j1',conversationId:'conv1',status:'ready',kind:'reply',source:'model',content:'A saved draft',phase:'complete',createdAt:1,cost:0.01,conversationRevision:7,creatorRevision:5,controlEpoch:2,globalEpoch:1,inputTokens:50,outputTokens:10,manual:{keep:true},decision:{stage:'rapport',reasons:['keep']}};
  put('job','j1',job,'c1');put('job','j2',{...job,id:'j2',conversationId:'conv2',content:'OUTSIDE-DRAFT'},'c2');
  put('message','m1',{id:'m1',conversationId:'conv1',role:'fan',content:'Previous message',at:1},'c1');
  put('fan_note','c1:fan1',{note:'Saved note',updatedAt:1,manualFlag:'preserve'},'c1');
  put('meta','control',{stopped:false,epoch:1});put('secret','provider',{key:'NEVER-API-KEY'});
  put('audit','before',{id:'before',action:'existing_history',at:1},'c1');
  let current=grant(),calls=0,hook;
  return {dir,dbPath,store,put,
    current:()=>{calls++;return hook?hook(calls,current):structuredClone(current);},
    getGrant:()=>structuredClone(current),setGrant:value=>{current=structuredClone(value);},setHook:value=>{calls=0;hook=value;},
    rows:()=>store.db.prepare('SELECT kind,id,creator_id,data,updated_at FROM records ORDER BY kind,id').all(),
    count:kind=>store.db.prepare('SELECT count(*) AS n FROM records WHERE kind=?').get(kind).n,
    close:()=>{store.close();const absolute=realpathSync(dir);if(!absolute.startsWith(temp+sep)||!absolute.startsWith(join(temp,'holeai-chat-parity-fixture-')))throw new Error('Unsafe fixture cleanup path');rmSync(absolute,{recursive:true,force:true});}};
}
export async function service(f,opts={}){
  const access=await new PinnedChatAccess({chatApp:resolve('_inspect/holeai'),tenantDatabases:{main:realpathSync(f.dbPath)}}).load();
  return new ChatParityService({access,current:f.current,enabled:true,approvedTools:TOOLS.map(t=>t.name),...opts});
}
