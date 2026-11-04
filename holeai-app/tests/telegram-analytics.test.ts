// Telegram analytics count real sales only (owner 2026-10-15: "telegram analytics for DropFans is wrong, it randomly gets revenue
// out of nowhere"): DropFans sales and real tips in her Telegram chats; never a simulated press, another platform's chat or sample data.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {telegramAnalyticsDetail} from '../server/telegram-analytics.ts';

test('Telegram analytics: real DropFans sales and tips only',()=>{
  const store=new Store(':memory:'),creator='c1',now=Date.parse('2026-10-15T12:00:00Z'),day=86_400_000;
  store.put('conversation','tg1',{id:'tg1',creatorId:creator,platform:{kind:'telegram'}},creator);
  store.put('conversation','tg2',{id:'tg2',creatorId:creator,platform:{kind:'telegram'}},creator);
  store.put('conversation','st1',{id:'st1',creatorId:creator,platform:{kind:'stacked'}},creator);
  store.put('purchase','m1',{messageId:'m1',conversationId:'tg1',price:25,at:now-2*day,simulated:false,transactionId:'dropfans:p1'},creator);
  store.put('purchase','m2',{messageId:'m2',conversationId:'tg1',price:40,at:now-day,simulated:true},creator); // pressed by hand: not money
  store.put('purchase','m3',{messageId:'m3',conversationId:'st1',price:99,at:now-day,simulated:false,transactionId:'st:1'},creator); // Stacked, not Telegram
  store.put('purchase','m4',{messageId:'m4',conversationId:'tg2',price:10,at:now-40*day,simulated:false,transactionId:'dropfans:p4'},creator); // before this month
  store.put('tip','t1',{conversationId:'tg2',amountUsd:15,at:now-3*day,simulated:false,transactionId:'dropfans-tip'},creator);
  store.put('tip','t2',{conversationId:'tg2',amountUsd:500,at:now-3*day,simulated:true},creator); // simulated tip: not money

  const month=telegramAnalyticsDetail(store,creator,'month',now);
  assert.equal(month.gross,40,'25 DropFans sale + 15 real tip');
  assert.equal(month.count,2);
  assert.equal(month.payingFans,2);
  assert.deepEqual(Object.fromEntries(month.byType.map(t=>[t.key,t.amount])),{messages:25,tips:15,subscriptions:0,posts:0});
  assert.equal(month.prevGross,10,'last month: the earlier real sale');
  assert.equal(month.revenueTrend.reduce((n,d)=>n+d.value,0),40);
  const empty=telegramAnalyticsDetail(new Store(':memory:'),creator,'week',now);
  assert.equal(empty.gross,0);assert.equal(empty.count,0);
});
