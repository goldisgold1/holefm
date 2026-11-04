// Her instant thank-you (owner 2026-10-11): after he unlocks a PPV or tips she messages him first, about a minute later, even when
// he is not chatting; a message from him before then cancels it (his reply carries the thank-you). A tip counts as buying: his
// not-buying count and her quiet stretch start again. Offline: a fixture transport, no real model or platform call.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {salesTries} from '../server/director.ts';
import {normalizeState} from '../server/ledger.ts';
import {styleProfile,writerSystem} from '../server/writer.ts';
import {replayBrain} from '../server/brain.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Job,type Message,type OfferRecord} from '../shared/types.ts';

const owner:Creator={id:'thanks-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'instant'}};

async function fixture(){
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
    state:{...INITIAL_STATE(),signalMode:'two_layer'},revision:1,controlEpoch:1,mode:'auto',paused:false,takeover:false,updatedAt:1};
  store.put('conversation',conv.id,conv,owner.id);
  const put=(m:Partial<Message>)=>{const msg={id:randomUUID(),conversationId:conv.id,status:'local_accepted',at:engine.now(),sequence:engine.nextSequence(conv.id),...m} as Message;store.put('message',msg.id,msg,owner.id);return msg;};
  const jobs=()=>store.all<Job>('job').filter(j=>j.conversationId===conv.id);
  return {store,engine,app,request,conv,put,jobs,close:async()=>{await app.close();store.close();}};
}

test('he unlocks while away: a thank-you is scheduled about a minute later; a message from him first cancels it',async()=>{
  const f=await fixture();
  try{
    f.put({role:'fan',content:'show me',status:'received'});
    const ppv=f.put({role:'ai',content:'just for u 😏',offer:{price:20,media:[{id:'v1',name:'Garden set',type:'photo'}]}});
    const res=await f.request('POST',`/api/conversations/${f.conv.id}/purchase`,{messageId:ppv.id});assert.equal(res.statusCode,200,res.body);
    const [thanks]=f.jobs().filter(j=>j.kind==='thanks');
    assert.ok(thanks,'scheduled');assert.equal(thanks.status,'scheduled');assert.equal(thanks.decision.beat,'payoff');
    const wait=thanks.dueAt-f.engine.now();assert.ok(wait>=45_000&&wait<=90_000,`about a minute (${wait} ms)`);
    // He writes before it goes: the chat moved on, so it is cancelled when due (his reply thanks him).
    await f.request('POST',`/api/conversations/${f.conv.id}/messages`,{content:'omg ur so hot',eventId:randomUUID(),autoGenerate:false});
    const c=f.engine.conversation(f.conv.id);
    assert.notEqual(c.revision,thanks.conversationRevision);
    assert.equal(f.engine.current(thanks),false,'no longer current: tick cancels it');
  }finally{await f.close();}
});

test('mid-chat (his message waits for her reply) there is no separate thank-you: her reply carries it',async()=>{
  const f=await fixture();
  try{
    const ppv=f.put({role:'ai',content:'just for u 😏',offer:{price:20,media:[{id:'v1',name:'Garden set',type:'photo'}]}});
    f.put({role:'fan',content:'opening it now',status:'received'});
    await f.request('POST',`/api/conversations/${f.conv.id}/purchase`,{messageId:ppv.id});
    assert.equal(f.jobs().filter(j=>j.kind==='thanks').length,0);
  }finally{await f.close();}
});

test('a tip counts as buying: spend, the quiet stretch lifts, the not-buying count starts again, and she thanks him for it',async()=>{
  const f=await fixture();
  try{
    const c=f.engine.conversation(f.conv.id);c.state.windDownSession=c.state.sessionId;c.state.noBuySessions=2;f.store.put('conversation',c.id,c,owner.id);
    f.put({role:'ai',content:'gotta run babe 😘'});
    const res=await f.request('POST',`/api/conversations/${f.conv.id}/tip`,{amountUsd:15});assert.equal(res.statusCode,200,res.body);
    const after=f.engine.conversation(f.conv.id).state;
    assert.equal(after.tipUsd,15);assert.equal(after.windDownSession,undefined);assert.equal(after.noBuySessions,0);assert.ok(after.lastTipAt);
    const [thanks]=f.jobs().filter(j=>j.kind==='thanks');
    assert.equal(thanks?.decision.thanks?.tip,15);assert.match(thanks!.decision.reasons.join(' '),/tipped \$15/);
  }finally{await f.close();}
  // The PPVs he let go before the tip no longer count toward his cap.
  const gone=(k:number):OfferRecord=>({id:`o${k}`,messageId:`m${k}`,source:'ladder',ladderIndex:0,mediaIds:[`x${k}`],price:12,status:'unpurchased',sessionId:'s1',sentAt:k+1,heatedTurns:2,resolvedTurn:5});
  const s=normalizeState({...INITIAL_STATE(),sessionId:'s1',turns:8,offers:[gone(0),gone(1),gone(2)]});
  assert.equal(salesTries(s,{tier:'regular',style:'neutral'},{})!.stopped,true);
  assert.equal(salesTries({...s,lastTipAt:10},{tier:'regular',style:'neutral'},{}),undefined,'after a tip: nothing let go since');
});

test('the writer is told what happened: a tip out of the blue, or an unlock while he is away; never an offer',()=>{
  const brain=replayBrain([{id:'m',conversationId:'c',role:'fan',content:'heyy',at:1,status:'received'}]);
  const line=(thanks:{tip?:number})=>JSON.stringify(writerSystem({creatorName:'Alex',config:owner.config,decision:{stage:'heated',beat:'payoff',reasons:[],thanks},brain,fanAddress:'babe',facts:[],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[]}));
  assert.match(line({tip:15}),/\$15 tip, out of the blue/);assert.match(line({tip:15}),/no offer/i);assert.doesNotMatch(line({tip:15}),/just unlocked something/);
  assert.match(line({}),/like you saw the notification/);
});
