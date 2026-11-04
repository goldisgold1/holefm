// "I'll buy it on payday / Friday" (owner 2026-10-11): she remembers the day he named and checks back that evening (her time) about
// the set still waiting in the chat; the check-back outlives the chat moving on, waits while he is mid-chat, and is dropped once he
// bought it. Never a re-send. Offline: no model call.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {buyLater} from '../server/followups.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job,type Message} from '../shared/types.ts';

test('his promise to buy later becomes a day: the one he named, payday is the coming Friday',()=>{
  const sunday='2026-10-11';
  assert.equal(buyLater("i'll buy it on friday babe",sunday)?.date,'2026-10-16');
  assert.equal(buyLater('broke till payday 😩',sunday)?.date,'2026-10-16');
  assert.equal(buyLater('when i get paid ill unlock it',sunday)?.date,'2026-10-16');
  assert.equal(buyLater('ill get it tomorrow promise',sunday)?.date,'2026-10-12');
  assert.equal(buyLater("money's tight till monday",sunday)?.date,'2026-10-12');
  assert.equal(buyLater('gonna open it tonight',sunday)?.date,sunday);
  assert.equal(buyLater("i'll buy it",sunday),undefined,'no day named');
  assert.equal(buyLater('i love fridays',sunday),undefined,'not a promise');
  assert.equal(buyLater('see u tomorrow',sunday),undefined,'not about buying');
});

test('she checks back on the day he named, through days of chat; not while he is mid-chat; never once he bought it',async()=>{
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  try{
    const owner:Creator={id:'promise-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'instant',quietHours:{start:2,end:9,tzOffset:0}}};
    store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      state:{...INITIAL_STATE(),signalMode:'two_layer',sessionId:'s1',pendingOfferId:'ppv-1',offers:[{id:'o1',messageId:'ppv-1',source:'ladder',ladderIndex:0,mediaIds:['v1'],price:20,status:'sent',sessionId:'s1',sentAt:1,heatedTurns:0}]},
      revision:1,controlEpoch:1,mode:'auto',paused:false,takeover:false,updatedAt:1};
    store.put('conversation',conv.id,conv,owner.id);
    const put=(m:Partial<Message>)=>{const msg={id:randomUUID(),conversationId:conv.id,status:'received',at:engine.now(),sequence:engine.nextSequence(conv.id),...m} as Message;store.put('message',msg.id,msg,owner.id);return msg;};
    put({role:'fan',content:"broke till friday but i'll get it then i promise"});
    const c=engine.conversation(conv.id);
    const reply:Job={id:randomUUID(),conversationId:conv.id,status:'queued',kind:'reply',source:'model',replySource:'model',content:'no stress babe its not going anywhere 😘',decision:{stage:'awaiting_unlock',beat:'objection',reasons:[]},
      conversationRevision:c.revision,creatorRevision:1,controlEpoch:1,globalEpoch:engine.global().epoch,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()};
    engine.deliver(reply);
    const promised=()=>store.all<Job>('job').filter(j=>j.conversationId===conv.id&&j.promised);
    const [back]=promised();
    assert.ok(back,'scheduled');assert.equal(back.status,'scheduled');assert.match(back.promised!,/broke till friday/);
    assert.equal(new Date(back.dueAt).getUTCDay(),5,'on Friday');assert.equal(new Date(back.dueAt).getUTCHours(),19,'in her evening');
    // Days of chat later (the chat moved on many times), the day comes while he is mid-chat: it waits an hour.
    const moved=engine.conversation(conv.id);moved.revision+=7;store.put('conversation',moved.id,moved,owner.id);
    back.dueAt=engine.now()-1;store.put('job',back.id,back,owner.id);put({role:'fan',content:'hey u'});
    await engine.tick();
    const waited=store.get<Job>('job',back.id)!;
    assert.equal(waited.status,'scheduled');assert.ok(waited.dueAt>engine.now()+50*60_000,'waits while he is chatting');
    // Not mid-chat: it goes ahead as a check-in (here without a model connection it stops at that step, not on "context changed").
    const quietNow=store.all<Message>('message').filter(m=>m.conversationId===conv.id);for(const m of quietNow){m.at-=3600_000;store.put('message',m.id,m,owner.id);}
    waited.dueAt=engine.now()-1;store.put('job',waited.id,waited,owner.id);
    await engine.tick();
    const went=store.get<Job>('job',back.id)!;
    assert.equal(went.status,'cancelled');assert.match(went.error??'',/model connection/);assert.doesNotMatch(went.error??'',/context changed/);
    // He bought it before the day: dropped.
    const other:Job={...back,id:randomUUID(),status:'scheduled',dueAt:engine.now()-1,createdAt:engine.now()-1000};store.put('job',other.id,other,owner.id);
    const paid=engine.conversation(conv.id);paid.state.offers![0].status='unlocked';paid.state.offers![0].resolvedAt=engine.now();store.put('conversation',paid.id,paid,owner.id);
    await engine.tick();
    assert.match(store.get<Job>('job',other.id)!.error??'',/bought it before the day he named/);
  }finally{await app.close();store.close();}
});
