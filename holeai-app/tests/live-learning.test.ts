// Learning from live sales (server/live-learning.ts, owner 2026-10-11): when the bot's PPV to a real fan resolves, the drop,
// her nudges, her answers to a haggle or a no and her thank-you become live examples in her playbook, scored by what happened;
// a live line joins her playbook only once it worked, just under her own line with the same score; Playground, local and sim chats never teach anything.
// Offline only: hand-built chats, fictional non-explicit text.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {LIVE_CAP,LIVE_KIND,learnLive,liveCounts,liveExamples,type LiveExample} from '../server/live-learning.ts';
import {pickPlay,playbookOf} from '../server/playbook.ts';
import type {ChatTurn,ImportedChat} from '../server/chats.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Decision,type Job,type Message,type OfferRecord} from '../shared/types.ts';

const H=3_600_000,MIN=60_000;
const owner:Creator={id:'live-owner',name:'Scarlett',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,replySpeed:'instant'}};
const link=(fan:string)=>({kind:'stacked' as const,creatorUserId:'creator-user',channelUrl:`channel-${fan}`,fanUserId:fan,linkedAt:Date.now()});
const drop=(price:number):Decision=>({stage:'offer',reasons:[],beat:'drop',offer:{price,media:[{id:'v1',name:'Garden set',type:'photo'}]}});
const nudge:Decision={stage:'awaiting_unlock',reasons:[],beat:'tease_unlock'};
const objection:Decision={stage:'chat',reasons:[],beat:'objection'};
const payoff:Decision={stage:'chat',reasons:[],beat:'payoff'};
const chatty:Decision={stage:'rapport',reasons:[],beat:'warm_up'};

/** A chat on a store: his messages, her replies (one job each, bubble by bubble, sent unless said), and the offer ledger. */
function chatOn(store:Store,extra:Partial<Conversation>={},start=Date.now()-6*H){
  const conv:Conversation={id:randomUUID(),creatorId:owner.id,fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:false},
    state:{...INITIAL_STATE(),offers:[]},revision:1,controlEpoch:1,mode:'auto',paused:false,takeover:false,updatedAt:start,platform:link('fan-1'),...extra};
  let seq=0,at=start;
  const put=(m:Message)=>{store.put('message',m.id,m,owner.id);return m;};
  const him=(content:string,after=MIN)=>put({id:randomUUID(),conversationId:conv.id,role:'fan',content,at:at+=after,status:'received',sequence:++seq});
  const her=(bubbles:string[],decision:Decision,o:{after?:number;status?:Message['platformStatus']}={})=>{
    const job={id:randomUUID(),conversationId:conv.id,status:'sent',kind:'reply',source:'model',replySource:'model',content:bubbles.join('\n'),decision,conversationRevision:1,creatorRevision:1,controlEpoch:1,globalEpoch:0,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:at} as Job;
    store.put('job',job.id,job,owner.id);
    const sent=bubbles.map((content,k)=>put({id:randomUUID(),conversationId:conv.id,role:'ai',content,at:at+=k?5_000:o.after??MIN,status:'local_accepted',jobId:job.id,offer:k===bubbles.length-1?decision.offer:undefined,sequence:++seq,platformStatus:o.status??'sent'}));
    return sent.at(-1)!;
  };
  const offer=(m:Message,status:OfferRecord['status']='sent',resolvedAt?:number)=>{const o:OfferRecord={id:randomUUID(),messageId:m.id,source:'ladder',mediaIds:['v1'],price:m.offer!.price,status,sessionId:'s1',sentAt:m.at,heatedTurns:0,...(resolvedAt?{resolvedAt}:{})};conv.state.offers!.push(o);return o;};
  /** A purchase as the app records it: a Stacked payment (simulated false) or the local simulator. */
  const bought=(m:Message,when:number,simulated=false)=>{const o=conv.state.offers!.find(x=>x.messageId===m.id)!;o.status='unlocked';o.resolvedAt=when;store.put('purchase',m.id,{messageId:m.id,conversationId:conv.id,price:o.price,at:when,simulated},owner.id);};
  const save=()=>{store.put('conversation',conv.id,conv,owner.id);return conv;};
  return {conv,him,her,offer,bought,save,clock:()=>at,setClock:(t:number)=>{at=t;}};
}
const byStep=(xs:LiveExample[],step:string)=>xs.filter(e=>e.step===step);

test('a drop a real fan unlocked (a Stacked payment) is a live winner, with the nudge before it; her thank-you is scored by his answer; the dashboard gets counts only',async()=>{
  const store=new Store(':memory:'),{app,engine,sync}=await createApplication(store,{chatsDir:resolve(tmpdir(),`holeai-live-${randomUUID()}`)});await app.ready();
  try{
    store.put('creator',owner.id,structuredClone(owner),owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
    const c=chatOn(store);
    c.him('hey gorgeous');c.her(['heyy u','was just thinking about u'],chatty);
    c.him('show me something');
    const ppv=c.her(['ok but dont tell anyone','just took these for u 😏'],drop(20));c.offer(ppv);
    c.him('haha ur cute');c.her(['did u peek yet Casey? 👀'],nudge);
    c.him('maybe');c.her(['its waiting for u'],nudge,{status:'dry_run'});
    c.save();
    // He pays on Stacked; the team links the payment (a real sale, not the simulator).
    store.put('stacked_tx','tx-1',{status:'needs_review',transactionId:'tx-1'},owner.id);
    sync.linkPayment('tx-1',c.conv.id,ppv.id);
    let live=liveExamples(store,owner.id);
    const [d]=byStep(live,'drop');
    assert.ok(d,'the drop is a live example');
    assert.equal(d.worked,1);assert.equal(d.sold,true);assert.equal(d.price,20);
    assert.deepEqual(d.her,['ok but dont tell anyone','just took these for u 😏'],'her caption, bubble by bubble');
    assert.deepEqual(d.fan,['show me something'],'his message before it');
    const nudges=byStep(live,'nudge');
    assert.equal(nudges.length,1,'only the nudge that really went out (a dry run never reached him)');
    assert.equal(nudges[0].worked,1,'he bought it later');
    assert.deepEqual(nudges[0].her,['did u peek yet {name}? 👀'],'his name is taken out like an import');
    assert.ok(!JSON.stringify(live).includes('Casey'));
    // Her thank-you went out after the sale; he answers; her next reply is delivered (the engine hook) and scores it.
    c.setClock(Date.now()+MIN);
    c.her(['glad u liked it babe 🥰'],payoff);c.him('omg that was so hot, worth every penny lol');
    const conv=engine.conversation(c.conv.id);
    const job:Job={id:randomUUID(),conversationId:conv.id,status:'queued',kind:'reply',source:'model',replySource:'model',content:'mmm good',decision:{stage:'chat',reasons:[],beat:'build'},
      conversationRevision:conv.revision,creatorRevision:engine.creator(owner.id).revision,controlEpoch:conv.controlEpoch,globalEpoch:engine.global().epoch,dueAt:0,attempts:0,inputTokens:0,outputTokens:0,cost:0,createdAt:Date.now()};
    store.put('job',job.id,job,owner.id);engine.deliver(job);
    assert.equal(store.get<Job>('job',job.id)?.status,'sent');
    live=liveExamples(store,owner.id);
    const [p]=byStep(live,'payoff');
    assert.ok(p,'her thank-you is a live example');assert.ok(p.worked>=0.8,`he answered it (${p.worked})`);
    assert.deepEqual(p.fan,[]);
    // The playbook has them; the dashboard gets counts, never text.
    assert.ok(playbookOf(store,owner.id).some(e=>e.her.includes('just took these for u 😏')));
    assert.deepEqual(liveCounts(store,owner.id),{live:{drop:1,nudge:1,payoff:1},liveWorked:{drop:1,nudge:1,payoff:1}});
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0];
    const res=await app.inject({method:'GET',url:`/api/creators/${owner.id}/chats`,headers:{host:'127.0.0.1',cookie}});
    assert.equal(res.statusCode,200);
    assert.deepEqual(res.json().live,{drop:1,nudge:1,payoff:1});assert.deepEqual(res.json().liveWorked,{drop:1,nudge:1,payoff:1});
    assert.ok(!res.body.includes('just took these'),'counts only');
  }finally{await app.close();store.close();}
});

test('an offer he let go teaches worked 0; a sale within 24h turns her objection answer into a winner, and a late unlock flips the drop',()=>{
  const store=new Store(':memory:');store.put('creator',owner.id,structuredClone(owner),owner.id);
  const c=chatOn(store);
  c.him('u up?');
  const first=c.her(['made something for u','its a lil spicy 😈'],drop(25));c.offer(first);
  c.him('lol ok');c.her(['go look 👀'],nudge);
  const no=c.him('nah not today, im broke');
  // The Brain reads his no before she answers it: the offer is closed first, then her answer goes out.
  c.conv.state.offers![0].status='declined';c.conv.state.offers![0].resolvedAt=no.at+1_000;
  c.her(['aw thats ok babe','we can just talk'],objection);
  c.him('ur sweet');c.save();
  assert.ok(learnLive(store,c.conv,c.clock())>0);
  let live=liveExamples(store,owner.id);
  assert.equal(byStep(live,'drop')[0].worked,0);assert.equal(byStep(live,'drop')[0].sold,false);
  assert.equal(byStep(live,'nudge')[0].worked,0,'never unlocked');
  assert.equal(byStep(live,'objection')[0].worked,0,'no sale (yet)');
  assert.equal(learnLive(store,c.conv,c.clock()),0,'nothing new: no rewrite');
  // Two hours later he buys the next one: her objection answer was followed by a sale within 24h.
  c.him('ok fine show me',2*H);
  const second=c.her(['knew u would come around'],drop(15));c.offer(second);
  c.bought(second,c.clock()+MIN);c.save();
  learnLive(store,c.conv,c.clock()+2*MIN);
  live=liveExamples(store,owner.id);
  assert.equal(byStep(live,'objection')[0].worked,1);
  assert.deepEqual(byStep(live,'drop').map(e=>[e.price,e.worked]).sort(),[[15,1],[25,0]]);
  // He unlocks the first one late after all: the same examples are replaced, not added.
  c.bought(first,c.clock()+3*MIN);c.save();
  learnLive(store,c.conv,c.clock()+4*MIN);
  live=liveExamples(store,owner.id);
  assert.equal(byStep(live,'drop').length,2);assert.ok(byStep(live,'drop').every(e=>e.worked===1&&e.sold));
  assert.equal(byStep(live,'nudge')[0].worked,1);
  store.close();
});

test('Playground, local test or sim chats, simulated unlocks and dry runs teach nothing',()=>{
  const store=new Store(':memory:');store.put('creator',owner.id,structuredClone(owner),owner.id);
  const run=(extra:Partial<Conversation>,o:{simulated?:boolean;status?:Message['platformStatus']}={})=>{
    const c=chatOn(store,extra);
    c.him('show me');const m=c.her(['for u 😘'],drop(20),{status:o.status});c.offer(m);
    c.him('hmm');c.her(['did u look?'],nudge,{status:o.status});
    c.bought(m,c.clock()+MIN,o.simulated);c.save();
    return learnLive(store,c.conv,c.clock()+2*MIN);
  };
  assert.equal(run({playground:{placeholders:true}}),0,'a Playground chat, even one linked to a platform');
  assert.equal(run({platform:undefined}),0,'a local test or sim chat (no platform link)');
  assert.equal(run({},{simulated:true}),0,'the purchase simulator is not a sale');
  assert.equal(run({},{status:'dry_run'}),0,'live sending off: nothing reached him');
  assert.equal(liveExamples(store,owner.id).length,0);
  assert.equal(store.get(LIVE_KIND,owner.id),undefined);
  store.close();
});

test('her playbook has the live lines that worked, her own line comes first at the same score, and one that did not sell stays out',()=>{
  const store=new Store(':memory:');store.put('creator',owner.id,structuredClone(owner),owner.id);
  // Live first, with no imported chats yet: the playbook already has it.
  const c=chatOn(store);
  c.him('show me');const m=c.her(['just for u 😏'],drop(20));c.offer(m);c.bought(m,c.clock()+MIN);c.save();
  learnLive(store,c.conv,c.clock()+2*MIN);
  assert.deepEqual(playbookOf(store,owner.id).map(e=>e.her[0]),['just for u 😏']);
  // An imported chat with a drop that sold (the same score).
  let at=Date.UTC(2026,9,1,10);
  const him=(text:string):ChatTurn=>({who:'him',at:at+=MIN,bubbles:[text]}),her=(text:string,extra:Partial<ChatTurn>={}):ChatTurn=>({who:'her',at:at+=MIN,bubbles:[text],...extra});
  const imported:ImportedChat={id:'imp',importedAt:1,source:'fanvue',turns:[him('hey'),her('heyy'),him('show me'),her('[PPV $20] took these earlier',{sell:[{ppv:{price:20,sold:true}}],media:['photo']}),him('wow'),her('glad u liked it'),him('more'),her('later babe'),him('ok'),her('nighty'),him('gn'),her('bye')]};
  store.put('chat_import',`${owner.id}:imp`,imported,owner.id);
  const bank=playbookOf(store,owner.id),drops=bank.filter(e=>e.step==='drop');
  assert.equal(drops.length,2,'imported and live together');
  const imp=drops.find(e=>e.chat==='imp')!,live=drops.find(e=>e.chat!=='imp')!;
  assert.equal(imp.worked,1);assert.ok(live.worked<imp.worked&&live.worked>0.9,'the live winner ranks just under her own');
  for(let s=0;s<20;s++)assert.deepEqual(pickPlay(bank,{step:'drop',ceiling:3,seed:`s${s}`,n:1}).map(e=>e.her[0]),['[PPV $20] took these earlier'],'her own line is picked first');
  // A live drop that did not sell never joins her playbook (the bot's own line, not hers).
  const c2=chatOn(store,{platform:link('fan-2')});
  c2.him('show me');const m2=c2.her(['peek? 👀'],drop(30));c2.offer(m2,'unpurchased',c2.clock()+MIN);c2.save();
  learnLive(store,c2.conv,c2.clock()+2*MIN);
  const sorted=playbookOf(store,owner.id).filter(e=>e.step==='drop').sort((a,b)=>b.worked-a.worked).map(e=>e.her[0]);
  assert.deepEqual(sorted,['[PPV $20] took these earlier','just for u 😏']);
  store.close();
});

test('the cap keeps the 600 most recent live examples, and a re-run changes nothing',()=>{
  const store=new Store(':memory:');store.put('creator',owner.id,structuredClone(owner),owner.id);
  const c=chatOn(store,{},Date.now()-2*24*H);
  // 320 drops he let go, each nudged once: 640 examples.
  for(let k=0;k<320;k++){
    c.him(`hi ${k}`);const m=c.her([`set ${k} for u`],drop(10));
    c.him(`lol ${k}`);c.her([`peek ${k}?`],nudge);
    c.offer(m,'unpurchased',c.clock()+1_000);
  }
  c.save();
  learnLive(store,c.conv,c.clock()+MIN);
  const live=liveExamples(store,owner.id);
  assert.equal(live.length,LIVE_CAP);
  assert.ok(!live.some(e=>e.her[0]==='set 0 for u'),'the oldest went');
  assert.ok(live.some(e=>e.her[0]==='peek 319?'),'the newest stayed');
  assert.ok(live.every((e,k)=>k===0||live[k-1].at>=e.at),'most recent first');
  assert.equal(learnLive(store,c.conv,c.clock()+MIN),0,'evicted examples are not added back');
  assert.equal(liveExamples(store,owner.id).length,LIVE_CAP);
  // Drops he let go never reach her playbook.
  assert.equal(playbookOf(store,owner.id).filter(e=>e.step==='drop').length,0);
  store.close();
});

test('one fan gives at most 20 lines per step to her playbook',()=>{
  const store=new Store(':memory:');store.put('creator',owner.id,structuredClone(owner),owner.id);
  const c=chatOn(store,{},Date.now()-2*24*H);
  for(let k=0;k<25;k++){c.him(`more ${k}`);const m=c.her([`set ${k} for u`],drop(10));c.offer(m);c.bought(m,c.clock()+1_000);}
  c.save();learnLive(store,c.conv,c.clock()+MIN);
  assert.equal(liveExamples(store,owner.id).filter(e=>e.step==='drop'&&e.worked>=0.5).length,25);
  assert.equal(playbookOf(store,owner.id).filter(e=>e.step==='drop').length,20);
  store.close();
});
