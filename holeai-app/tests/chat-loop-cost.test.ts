// Chat loop (plan Task 11): AI spend against the PPV money the AI made; never Infinity, never a guessed split between models.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {costOf} from '../server/chat-loop/cost.ts';

function model(s:Store,id:string,sales:number[]){
  s.put('creator',id,{id,name:id,platform:'stacked',config:{},revision:1},id);
  s.put('conversation',`${id}c`,{id:`${id}c`,creatorId:id,fan:{name:'x'},state:{offers:[]},platform:{kind:'stacked',linkedAt:0}},id);
  s.put('message',`${id}f`,{id:`${id}f`,conversationId:`${id}c`,role:'fan',content:'x',at:1,status:'received'},id);
  sales.forEach((usd,i)=>{s.put('message',`${id}a${i}`,{id:`${id}a${i}`,conversationId:`${id}c`,role:'ai',content:'x',at:10+i,status:'sent',jobId:`j${id}${i}`},id);
    s.put('purchase',`${id}p${i}`,{messageId:`${id}a${i}`,conversationId:`${id}c`,price:usd,at:20+i,simulated:false},id);});
}
const usage=(s:Store,id:string,cost:number,creator='')=>s.put('usage',id,{id,cost,createdAt:15},creator);

test('spend 6.00 and two AI sales of 15 + 25 -> 3 per sale, 0.15 per revenue dollar',()=>{const s=new Store(':memory:');try{
  model(s,'m',[15,25]);usage(s,'u1',4);usage(s,'u2',2);const c=costOf(s,'m',0,100);
  assert.equal(c.aiSpendUsd,6);assert.equal(c.perSaleUsd,3);assert.equal(c.perRevenueUsd,0.15);}finally{s.close();}});
test('no AI sale -> both null, never Infinity',()=>{const s=new Store(':memory:');try{
  model(s,'m',[]);usage(s,'u1',4);const c=costOf(s,'m',0,100);assert.equal(c.perSaleUsd,null);assert.equal(c.perRevenueUsd,null);}finally{s.close();}});
test('usage of another creator is not counted',()=>{const s=new Store(':memory:');try{
  model(s,'m',[10]);model(s,'v',[]);usage(s,'u1',2,'m');usage(s,'u2',9,'v');assert.equal(costOf(s,'m',0,100).aiSpendUsd,2);}finally{s.close();}});
test('untagged usage with two active models -> not on record (null)',()=>{const s=new Store(':memory:');try{
  model(s,'m',[10]);model(s,'v',[5]);usage(s,'u1',4);assert.equal(costOf(s,'m',0,100).aiSpendUsd,null);}finally{s.close();}});
