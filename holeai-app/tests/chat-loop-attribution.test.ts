// Chat loop (plan 2026-11-22, Task 2): who sold an offer, when a chat was taken over, a fan's path. Made-up lines only.
import test from 'node:test';
import assert from 'node:assert/strict';
import {sellerOf,takeoverAt,pathAt,salesOf} from '../server/chat-loop/attribution.ts';

const conv=(o:Record<string,unknown>={})=>({id:'c',creatorId:'m',fan:{name:'x'},state:{offers:[]},takeover:false,platform:{kind:'stacked',linkedAt:100},...o}) as any;
const m=(id:string,role:'fan'|'ai'|'human',at:number,o:Record<string,unknown>={})=>({id,conversationId:'c',role,content:'made up',at,status:'sent',...(role==='ai'?{jobId:`j-${id}`}:{}),...o}) as any;
const offer=(id:string,messageId:string,price=10,origin?:string)=>({id,messageId,price,status:'sent',sentAt:0,mediaIds:[],source:'script',sessionId:'s',heatedTurns:0,...(origin?{origin}:{})}) as any;

test('offer with a jobId message is ai, without is human',()=>{
  const msgs=[m('a1','ai',200),m('h1','human',300)];
  assert.equal(sellerOf(offer('o1','a1'),msgs),'ai');assert.equal(sellerOf(offer('o2','h1'),msgs),'human');});
test('a human message with offer.origin mass is human, never ai',()=>{
  const msgs=[m('h1','human',300,{offer:{price:20,media:[],origin:'mass'}})];assert.equal(sellerOf(offer('o','h1',20,'mass'),msgs),'human');});
test('takeoverAt: first human message after the first ai message',()=>{
  const msgs=[m('f1','fan',150),m('a1','ai',200),m('f2','fan',250),m('h1','human',300),m('h2','human',400)];
  assert.equal(takeoverAt(conv(),msgs),300);});
test('a human message before linkedAt (history, welcome) is not a takeover',()=>{
  const msgs=[m('a0','ai',50),m('h0','human',60),m('f1','fan',150)];assert.equal(takeoverAt(conv(),msgs),undefined);});
test('conv.takeover=true with no human message is not a takeover',()=>{
  const c=conv({takeover:true}),msgs=[m('f1','fan',150),m('a1','ai',200)];
  assert.equal(takeoverAt(c,msgs),undefined);assert.equal(pathAt(c,msgs,500),'ai');});
test('interleaved: ai, ai-sale, human, ai, human-sale',()=>{
  const msgs=[m('f1','fan',150),m('a1','ai',200),m('a2','ai',210),m('h1','human',300),m('a3','ai',400),m('h2','human',500)];
  const c=conv({state:{offers:[offer('o1','a2',15),offer('o2','h2',40)]}});
  const sales=salesOf(c,msgs,[{messageId:'a2',at:220,price:15,simulated:false},{messageId:'h2',at:520,price:40,simulated:false}]);
  assert.equal(sales[0].seller,'ai');assert.equal(sales[1].seller,'human');assert.equal(sales[0].offerId,'o1');
  assert.equal(pathAt(c,msgs,250),'ai');assert.equal(pathAt(c,msgs,350),'handoff');assert.equal(pathAt(c,msgs,400),'handoff','never flips back');});
test('a chat with only human messages is path human',()=>{
  const msgs=[m('f1','fan',150),m('h1','human',200)];assert.equal(pathAt(conv(),msgs,300),'human');});
test('a simulated purchase is not a sale',()=>{
  const msgs=[m('a1','ai',200)];assert.equal(salesOf(conv(),msgs,[{messageId:'a1',at:210,price:10,simulated:true}]).length,0);});
