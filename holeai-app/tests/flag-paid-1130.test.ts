// CHATLEARN PKG2 1130: a Stacked chat flagged non-subscriber (Stacked member status not active/trialing/past_due/expiring) is still
// judged, and still gets her All Members scripts, when Stacked shows money from that fan (his total spend on her page). Test fans and
// expired members who never paid stay out. Invented data only.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {onList,sellableLeft,paidFan} from '../server/rules.ts';
import {judgedChat} from '../server/chat-loop/attribution.ts';
import {kpis} from '../server/chat-loop/scoreboard.ts';
import {INITIAL_CONFIG,type Conversation,type Media,type Script} from '../shared/types.ts';

const item:Media={id:'m1',name:'Set',type:'photo',approved:true,heat:1,description:'x'};
const script:Script={id:'s1',accountId:'c',name:'Main',description:'',active:true,aiMode:true,manualMode:false,
  templates:[{id:'t1',name:'t1',aiMode:true,message:'',price:10,media:[item],followUps:[],creatorTags:[]}],
  rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:['system:all-members']}};
const conv=(fan:Record<string,unknown>,kind:'stacked'|'telegram'='stacked'):Conversation=>({id:'v',creatorId:'c',fan:{name:'f',nickname:'',lists:[],timezone:'',ageStatus:'verified_adult',consent:'granted',newSubscriber:false,...fan} as any,
  state:{turns:0,hot:0,cold:0,ladderIndex:0,firstOfferSent:false,lastOfferTurn:0,purchases:0,stage:'rapport',lastEngagement:'unknown',seenMediaIds:[],progress:{}} as any,
  revision:1,controlEpoch:1,mode:'auto',paused:false,takeover:false,updatedAt:0,platform:{kind,creatorUserId:'u',channelUrl:'ch',fanUserId:'f',linkedAt:0}});

test('paidFan: Stacked shows money from him (total spend on her page above $0)',()=>{
  assert.equal(paidFan({spentUsd:45}),true);assert.equal(paidFan({spentUsd:0}),false);assert.equal(paidFan({}),false);});

test('All Members: a flagged fan who paid is on it; a flagged fan who never paid is not; Following Only unchanged',()=>{
  assert.equal(onList({lists:[],subscriber:false,spentUsd:45},'system:all-members'),true);
  assert.equal(onList({lists:[],subscriber:false,spentUsd:0},'system:all-members'),false);
  assert.equal(onList({lists:[],subscriber:false},'system:all-members'),false);
  assert.equal(onList({lists:[]},'system:all-members'),true);
  assert.equal(onList({lists:[],subscriber:false,spentUsd:45},'system:following-only'),true);});

test('her All Members script is sellable to a flagged fan who paid, and not to a flagged fan who never paid',()=>{
  const cfg={...INITIAL_CONFIG,vaultAutoSelect:false};
  assert.equal(sellableLeft(conv({subscriber:false,spentUsd:45}),cfg,[script],[item]),true);
  assert.equal(sellableLeft(conv({subscriber:false,spentUsd:0}),cfg,[script],[item]),false);});

test('judged chats: a flagged Stacked chat with money is judged; flagged without money and Telegram are not',()=>{
  assert.equal(judgedChat(conv({subscriber:false,spentUsd:45})),true);assert.equal(judgedChat(conv({subscriber:false,spentUsd:0})),false);
  assert.equal(judgedChat(conv({subscriber:true,spentUsd:45},'telegram')),false);});

test('KPIs count the paid flagged chat and leave the unpaid one apart',()=>{const s=new Store(':memory:');try{
  s.put('creator','c',{id:'c',name:'M',config:{}},'c');
  for(const [id,spent] of [['p',45],['u',0]] as const){s.put('conversation',id,{...conv({subscriber:false,spentUsd:spent}),id},'c');
    s.put('message',`${id}1`,{id:`${id}1`,conversationId:id,role:'fan',content:'x',at:Date.UTC(2026,10,20),status:'received'},'c');}
  const k=kpis(s,'c',Date.UTC(2026,10,29));assert.equal(k.fans.chatted,1);assert.equal(k.other.flaggedStacked,1);}finally{s.close();}});
