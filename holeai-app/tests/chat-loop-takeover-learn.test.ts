// Chat loop (plan Task 8): the bot learns from what people typed (Vincent's shifts, a chatter after the AI's first sale), never from
// its own bubbles or mass sends, never from held-out chats (they are the test set), names taken out.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {humanLines,draftPairs,shiftEnded,feedShift,markShiftFed} from '../server/chat-loop/takeover-learn.ts';
import {humanExamples} from '../server/chat-loop/human-bank.ts';
import {heldOut} from '../server/chat-loop/gate.ts';
import {playbookOf} from '../server/playbook.ts';

const T=Date.UTC(2026,9,5,20),M=60_000;
let n=0;const freshId=()=>{for(;;){const id=`cv${n++}`;if(!heldOut(id))return id;}};
function chat(s:Store,o:{id?:string;kind?:'stacked'|'telegram';msgs:[('fan'|'ai'|'human'),number,string,Record<string,unknown>?][];sales?:[number,number,number][]}){
  const id=o.id??freshId();
  s.put('conversation',id,{id,creatorId:'m',fan:{name:'Ricky'},state:{offers:[]},takeover:false,platform:{kind:o.kind??'stacked',linkedAt:0}},'m');
  o.msgs.forEach(([role,dt,text,extra],i)=>s.put('message',`${id}-${i}`,{id:`${id}-${i}`,conversationId:id,role,content:text,at:T+dt,status:'sent',...(role==='ai'?{jobId:`j${id}-${i}`}:{}),...(extra??{})},'m'));
  for(const [i,usd,dt] of o.sales??[])s.put('purchase',`p${id}-${i}`,{messageId:`${id}-${i}`,conversationId:id,price:usd,at:T+dt,simulated:false},'m');
  return id;
}
const conv=(s:Store,id:string)=>s.get<any>('conversation',id);

test('only human lines; never an ai line; afterAiSale marks lines after the AI sold first',()=>{const s=new Store(':memory:');try{
  const id=chat(s,{msgs:[['fan',0,'hey'],['ai',M,'hii what u up to'],['ai',2*M,'wanna see?',{offer:{price:10,media:[]}}],['fan',3*M,'ok sure'],
    ['human',10*M,'glad u liked it babe what did u like most'],['fan',11*M,'all of it honestly'],['ai',12*M,'aww stoppp'],['fan',13*M,'haha'],['human',14*M,'ur so sweet omg']],
    sales:[[2,10,2*M+30_000]]});
  const lines=humanLines(s,conv(s,id),T+DAY_);
  assert.equal(lines.length,2);assert.ok(lines.every(l=>l.afterAiSale));
  for(const l of lines)for(const b of l.her)assert.ok(!['hii what u up to','wanna see?','aww stoppp'].includes(b),'never an ai bubble');}finally{s.close();}});
const DAY_=86_400_000;

test('mass is skipped',()=>{const s=new Store(':memory:');try{
  const id=chat(s,{msgs:[['fan',0,'hey'],['human',120*M,'new set just dropped for u',{offer:{price:20,media:[],origin:'mass'}}]]});
  assert.equal(humanLines(s,conv(s,id),T+DAY_).length,0);}finally{s.close();}});

test('a held-out conversation gives no lines',()=>{const s=new Store(':memory:');try{
  let id='h0';for(let i=0;!heldOut(id);i++)id=`h${i}`;
  chat(s,{id,msgs:[['fan',0,'hey'],['human',M,'heyy whats up cutie']]});assert.equal(humanLines(s,conv(s,id),T+DAY_).length,0);}finally{s.close();}});

test('worked is 1 when a real sale follows within 24 h, else his answer score',()=>{const s=new Store(':memory:');try{
  const id=chat(s,{msgs:[['fan',0,'hey'],['human',M,'i made something just for u',{offer:{price:15,media:[]}}],['fan',2*M,'omg yes'],['human',3*M,'hehe lmk what u think'],['fan',5*M,'its amazing i love it so much']],sales:[[1,15,90_000]]});
  const ls=humanLines(s,conv(s,id),T+DAY_);assert.equal(ls[0].worked,1);assert.ok(ls[1].worked<1&&ls[1].worked>0);}finally{s.close();}});

test('names are anonymized',()=>{const s=new Store(':memory:');try{
  const id=chat(s,{msgs:[['fan',0,'hey'],['human',M,'hey Ricky how was ur day']]});
  assert.ok(!JSON.stringify(humanLines(s,conv(s,id),T+DAY_)).includes('Ricky'));}finally{s.close();}});

test('draftPairs: a cancelled ai draft and a human send within 10 min make one pair',()=>{const s=new Store(':memory:');try{
  const id=chat(s,{msgs:[['fan',0,'hey'],['ai',M,'Hello, how are you today?',{platformStatus:'cancelled'}],['human',3*M,'heyy wyd']]});
  const [p]=draftPairs(s,conv(s,id));assert.deepEqual(p.bot,['Hello, how are you today?']);assert.deepEqual(p.human,['heyy wyd']);}finally{s.close();}});

// FIX1201 #1 (owner rule: Telegram never mixes into learning): the Telegram chat is read by nobody, so it counts 0 and adds no line.
test('shifts: an ended shift is fed once; per-platform counts (Stacked only); lines reach the writer as hers',async()=>{const s=new Store(':memory:');try{
  s.put('playbook','m',{key:'k',examples:[{step:'chat',heat:0,fan:['hi'],her:['heyy lol whats up'],worked:0.5}],shapes:{}},'m');
  chat(s,{kind:'stacked',msgs:[['fan',0,'hey'],['human',M,'heyy wyd lol']]});chat(s,{kind:'stacked',msgs:[['fan',0,'yo'],['human',M,'omg hii u again haha']]});
  chat(s,{kind:'telegram',msgs:[['fan',0,'hi'],['human',M,'hiii how was ur day?']]});
  s.put('shift','sh1',{id:'sh1',userId:'u1',clockIn:T-M,lastSeen:T+5*M},'');
  const ended=shiftEnded(s,T+60*M);assert.equal(ended.length,1);
  const r=await feedShift(s,'m',ended[0].from,ended[0].to,T+60*M);assert.deepEqual(r.readable,{stacked:2,telegram:0});assert.equal(r.lines,2);
  markShiftFed(s,ended[0],T+60*M);assert.equal(shiftEnded(s,T+60*M).length,0,'fed once');
  const again=await feedShift(s,'m',ended[0].from,ended[0].to,T+61*M);assert.equal(again.lines,0,'idempotent');
  assert.equal(humanExamples(s,'m').length,2);assert.ok(playbookOf(s,'m').some(e=>e.her.includes('omg hii u again haha')&&!(e as any).live));
  assert.ok(!playbookOf(s,'m').some(e=>e.her.includes('hiii how was ur day?')),'the Telegram line never reaches the writer');}finally{s.close();}});
