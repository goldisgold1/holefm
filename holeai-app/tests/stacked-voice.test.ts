// Stacked AI voice notes: when the policy picks one, how it is planned, sent, and the text fallback without an AI voice.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {decide} from '../server/rules.ts';
import {planSends} from '../server/stacked/outbox.ts';
import {createStackedMock} from '../tools/stacked-mock.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type AIConfig,type Conversation,type Creator,type Job,type Message} from '../shared/types.ts';

const creator=(voiceNotes:AIConfig['voiceNotes']):Creator=>({id:'st_cr_luna',name:'Luna',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,voiceNotes}});
const conv=(patch:Partial<Conversation['state']>={},platform=true):Conversation=>({id:'c1',creatorId:'st_cr_luna',mode:'auto',paused:false,takeover:false,revision:1,controlEpoch:1,updatedAt:1,
  fan:{name:'Josh',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
  state:{...INITIAL_STATE(),turns:12,payoffDue:true,firstOfferSent:true,purchases:1,signalMode:'two_layer',...patch},
  ...(platform?{platform:{kind:'stacked',creatorUserId:'cr_luna',channelUrl:'dm_fan_josh',fanUserId:'fan_josh',linkedAt:1}}:{})} as Conversation);

test('a voice note is a thank-you right after a purchase, only on Stacked, only when switched on, never two close together',()=>{
  assert.equal(decide(creator('after_purchase'),conv(),[],[],Date.now()).voiceNote,true);
  assert.equal(decide(creator('off'),conv(),[],[],Date.now()).voiceNote,undefined,'off by default');
  assert.equal(decide(creator(undefined),conv(),[],[],Date.now()).voiceNote,undefined);
  assert.equal(decide(creator('after_purchase'),conv({},false),[],[],Date.now()).voiceNote,undefined,'only Stacked can send one');
  assert.equal(decide(creator('after_purchase'),conv({lastVoiceTurn:10}),[],[],Date.now()).voiceNote,undefined,'not within 5 messages of the last');
  assert.equal(decide(creator('after_purchase'),conv({payoffDue:false}),[],[],Date.now()).voiceNote,undefined,'after_purchase: only the thank-you');
});

test('the outbox plans one spoken voice note (emoji removed) with the text bubbles as its fallback; never with an offer',()=>{
  const plan=planSends({jobId:'j1',channelUrl:'dm',bubbles:['omg thank u so much 🥰','you made my night'],voice:true});
  assert.equal(plan.length,1);assert.equal(plan[0].operation,'sendVoice');
  const voice=plan[0] as Extract<typeof plan[number],{operation:'sendVoice'}>;
  assert.equal(voice.body.text,'omg thank u so much you made my night');assert.equal(voice.fallback.length,2);
  assert.deepEqual(planSends({jobId:'j2',channelUrl:'dm',bubbles:['for u'],offer:{priceUsd:12,assetPublicIds:['a']},voice:true}).map(p=>p.operation),['sendText','sendPpv']);
});

async function sendOne(voiceEnabled:boolean){
  const mock=createStackedMock(),store=new Store(':memory:');mock.state.voiceEnabled=voiceEnabled;
  const {app,engine,sync}=await createApplication(store,{stackedKey:mock.token,stackedFetch:mock.fetch as typeof fetch});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0];
  await app.inject({method:'GET',url:'/api/stacked/accounts',headers:{host:'127.0.0.1',cookie}});
  sync.saveConfig({pilotFanUserIds:['fan_josh'],liveSend:true});
  const c={...conv(),id:randomUUID()};store.put('conversation',c.id,c,c.creatorId);
  const message:Message={id:randomUUID(),conversationId:c.id,role:'ai',content:'omg thank u so much 🥰',at:Date.now(),status:'local_accepted',jobId:'job-1'};store.put('message',message.id,message,c.creatorId);
  const job={id:'job-1',conversationId:c.id,source:'model',replySource:'model',decision:{stage:'heated',beat:'payoff',reasons:[],voiceNote:true}} as unknown as Job;
  sync.enqueue(job,engine.conversation(c.id),[message]);await sync.flush();
  const sent=mock.state.chats.find((x:any)=>x.channelUrl==='dm_fan_josh').messages.filter((m:any)=>m.userId==='cr_luna');
  const result={sent,outbox:store.all<any>('outbox')[0],fallback:store.all<any>('audit').some(a=>a.action==='voice_note_fallback'),recorded:store.get<Message>('message',message.id)?.platformMessageId};
  await app.close();store.close();return result;
}
test('a planned voice note goes out through Stacked as audio and is recorded as hers',async()=>{
  const r=await sendOne(true);
  assert.equal(r.outbox.status,'sent');assert.equal(r.sent.length,1);assert.equal(r.sent[0].customType,'AUDIO');assert.equal(r.sent[0].text,'omg thank u so much');
  assert.equal(r.recorded,String(r.sent[0].messageId),'the poller will know this audio is ours');
  assert.equal(r.fallback,false);
});
test('without an AI voice on Stacked, the same words go out as text: the fan still gets the reply',async()=>{
  const r=await sendOne(false);
  assert.equal(r.outbox.status,'sent');assert.equal(r.fallback,true);
  assert.deepEqual(r.sent.map((m:any)=>[m.customType,m.text]),[['','omg thank u so much 🥰']]);
});
