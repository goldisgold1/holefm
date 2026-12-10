// Chat loop (plan Task 9): where each lost chat died, which layer that points at, and the 3-weeks-running code trigger.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {lostChats,worst,codeProposals,LAYER_OF} from '../server/chat-loop/doctor.ts';
import {decide,openProposals} from '../server/chat-loop/proposals.ts';
import {weekOf} from '../server/chat-loop/summary.ts';

const D=86_400_000,NOW=Date.UTC(2026,10,20,12),T=NOW-20*D,TEXT='made up line';
function chat(s:Store,id:string,msgs:[('fan'|'ai'|'human'),number][],offers:Record<string,unknown>[]=[],sales:[string,number,number][]=[]){
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'x'},state:{offers},takeover:false,platform:{kind:'stacked',linkedAt:0}},'m');
  msgs.forEach(([role,dt],i)=>s.put('message',`${id}-${i}`,{id:`${id}-${i}`,conversationId:id,role,content:TEXT,at:T+dt,status:'sent',...(role==='ai'?{jobId:`j${i}`}:{})},'m'));
  for(const [mid,usd,dt] of sales)s.put('purchase',`p${id}${mid}`,{messageId:mid,conversationId:id,price:usd,at:T+dt,simulated:false},'m');
}
const tagOf=(s:Store,id:string)=>lostChats(s,'m',NOW).find(l=>l.conversationId===id);

test('one fixture per tag with its layer',()=>{const s=new Store(':memory:');try{
  chat(s,'nr',[['fan',0],['ai',1000],['fan',2000]]);
  chat(s,'rs',[['fan',0],['ai',1000],['fan',2000],['ai',3000]]);
  chat(s,'oi',[['fan',0],['ai',1000]],[{id:'o',messageId:'oi-1',price:20,status:'unpurchased',sentAt:T+1000}]);
  chat(s,'hl',[['fan',0],['ai',1000],['fan',2000],['ai',3000]],[{id:'o',messageId:'hl-1',price:30,status:'declined',haggled:true,sentAt:T+1000}]);
  chat(s,'qb',[['fan',0],['ai',1000],['fan',5000],['ai',6000]],[{id:'o',messageId:'qb-1',price:10,status:'unlocked',sentAt:T+1000}],[['qb-1',10,2000]]);
  const want:Record<string,string>={nr:'no_reply',rs:'rapport_stall',oi:'offer_ignored',hl:'haggle_lost',qb:'quiet_after_buying'};
  for(const [id,tag] of Object.entries(want)){const l=tagOf(s,id)!;assert.equal(l.tag,tag,id);assert.equal(l.layer,LAYER_OF[l.tag]);}
  assert.equal(LAYER_OF.no_reply,'Delivery');assert.equal(LAYER_OF.rapport_stall,'Writer');assert.equal(LAYER_OF.offer_ignored,'Funnel');}finally{s.close();}});

test('a chat with a message in the last 7 days is not lost; one that comes back is removed',()=>{const s=new Store(':memory:');try{
  chat(s,'a',[['fan',0],['ai',1000]]);assert.ok(tagOf(s,'a'));
  s.put('message','a-new',{id:'a-new',conversationId:'a',role:'fan',content:TEXT,at:NOW-D,status:'received'},'m');
  assert.equal(tagOf(s,'a'),undefined);assert.equal(s.all('chat_lost','m').length,0);}finally{s.close();}});

test('worst returns at most 5, by money lost',()=>{const s=new Store(':memory:');try{
  for(let i=0;i<7;i++)chat(s,`c${i}`,[['fan',0],['ai',1000]],[{id:'o',messageId:`c${i}-1`,price:10+i,status:'unpurchased',sentAt:T+1000}]);
  lostChats(s,'m',NOW);const w=worst(s,'m',0,5);assert.equal(w.length,5);assert.equal(w[0].lostUsd,16);}finally{s.close();}});

test('Lost rows hold no message text',()=>{const s=new Store(':memory:');try{
  chat(s,'a',[['fan',0],['ai',1000]]);lostChats(s,'m',NOW);assert.ok(!JSON.stringify(s.all('chat_lost','m')).includes(TEXT));}finally{s.close();}});

const week=(s:Store,i:number,counts:Record<string,number>)=>s.put('meta',`chat_loop_lost_week:m:${weekOf(NOW)-i*7*D}`,{week:0,counts},'m');
test('codeProposals needs 3 weeks running',()=>{const s=new Store(':memory:');try{
  week(s,0,{rapport_stall:3});week(s,1,{rapport_stall:2});assert.equal(codeProposals(s,'m',NOW).length,0);
  week(s,2,{rapport_stall:2,no_reply:1});const [p]=codeProposals(s,'m',NOW);assert.equal(p.kind,'code');assert.equal(p.layer,'Writer');}finally{s.close();}});
test('codeProposals needs 5 lost chats',()=>{const s=new Store(':memory:');try{
  week(s,0,{rapport_stall:1});week(s,1,{rapport_stall:1});week(s,2,{rapport_stall:2});assert.equal(codeProposals(s,'m',NOW).length,0);}finally{s.close();}});
test('codeProposals: one open per layer',()=>{const s=new Store(':memory:');try{
  for(const i of [0,1,2])week(s,i,{rapport_stall:3});codeProposals(s,'m',NOW);assert.equal(codeProposals(s,'m',NOW).length,0);
  assert.equal(openProposals(s,'m').length,1);}finally{s.close();}});
test('an approved code proposal changes nothing by itself',()=>{const s=new Store(':memory:');try{
  for(const i of [0,1,2])week(s,i,{rapport_stall:3});const [p]=codeProposals(s,'m',NOW);
  const before=s.all('live_examples').length+s.all('meta').filter((m:any)=>String(m.id??'').startsWith('prompt')).length;
  decide(s,p.id,true,NOW);assert.equal(s.all('live_examples').length+0,before);
  assert.ok(s.all<any>('chat_change','m').some(c=>c.kind==='human_approved'));}finally{s.close();}});
