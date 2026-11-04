// The opening (owner 2026-10-11): she creates the moment herself. Her free teaser first (a script's free step, else a vault item
// tagged Free with its confirmed PPVs), at a time the Director sets from his signals on every message (hot now, flirting pulls it
// earlier, just chatting at his own point); then the first PPV rides it, and it is the teaser's pair. Offline, replay Brain.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {fanUnit,openerPlan} from '../server/director.ts';
import {normalizeState,onDelivered,onSignal} from '../server/ledger.ts';
import {suggestPairs} from '../shared/pairs.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Decision,type Media,type Message,type Script} from '../shared/types.ts';

const owner:Creator={id:'op-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',pacing:{rapportTurns:2,firstPpvFloor:8,hotTurns:2,coldThreshold:5}}};
const item=(id:string,heat:number,description:string,extra:Partial<Media>={}):Media=>({id,name:id,type:'photo',approved:true,heat,description,...extra});
const catalog:Media[]=[
  item('red-tease',1,'Red satin dress by the front door, ready for a night out.',{free:true,leadsTo:['red-strip']}),
  item('red-strip',2,'A slow strip out of the red satin dress on the bed.'),
  item('gym',1,'Grey sports bra and leggings after the gym.'),
  item('lonely-free',1,'Coffee in a big sweater.',{free:true}),
];
const msg=(content:string):Message=>({id:'m',conversationId:'c',role:'fan',content,at:1,status:'received'});
const conv=(name='Sam'):Conversation=>({id:'c',creatorId:owner.id,fan:{name,nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
  state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'neutral'}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1} as Conversation);
/** His message, read and decided on; her reply delivered. */
const say=(c:Conversation,text:string,scripts:Script[]=[],cat=catalog):Decision=>{
  const out=replayBrain([msg(text)]);c.state.turns++;onSignal(c.state,out,{hotTurns:2,applyEngagement:true,now:1});c.state.brain=out;c.state.brainMessageId='m';
  const d=decide(owner,c,scripts,cat,Date.now(),undefined,text);onDelivered(c.state,d,`r${c.state.turns}`,1,scripts);return d;
};
const calm=['i had pasta','long day at work','watching a movie','my dog is sleeping','its raining here','work tomorrow','just chilling','what about u','haha','ok','cool','nice'];

test('the Director sets the opening from his signals: hot a bit sooner (never right away), flirts pull the freebie in, just chatting at his own point',()=>{
  const pace={rapportTurns:2,firstPpvFloor:18,cap:31};
  const hot=openerPlan({sessionHeat:2},undefined,{style:'neutral'},pace,'fan-a');
  assert.equal(hot.lane,'hot');assert.ok(hot.pairGap>=2&&hot.pairGap<=4,'hot: a short build-up, never straight after');
  assert.ok(openerPlan({sessionHeat:0},undefined,{style:'neutral'},pace,'fan-a').pairGap>=5,'a plain answer: her usual build-up (5–9)');
  const cold=openerPlan({sessionHeat:0,heatedSinceResolve:0},undefined,{style:'neutral'},pace,'fan-a');
  assert.equal(cold.lane,'chatting');assert.ok(cold.freebieAt>=7&&cold.freebieAt<=16,`her range 7–16 at a floor of 18 (got ${cold.freebieAt})`);
  assert.ok(cold.dropAt>=18&&cold.dropAt<=31,'his own point between the floor and the cap');
  // Hot (owner flag 2026-10-12: a free pic at his 3rd turn was too early): never before about a third of the floor, sooner than his own point.
  assert.ok(hot.freebieAt>=6&&hot.freebieAt<=cold.freebieAt,`hot: from turn 6 at a floor of 18, sooner than calm (${hot.freebieAt} vs ${cold.freebieAt})`);
  const flirty=openerPlan({sessionHeat:1,heatedSinceResolve:3},undefined,{style:'neutral'},pace,'fan-a');
  assert.equal(flirty.lane,'normal');assert.equal(flirty.freebieAt,Math.max(6,cold.freebieAt-3),'each flirt pulls it one turn earlier, never before the earliest');
  // Each fan has his own rhythm, steady for him.
  assert.notEqual(fanUnit('fan-a','freebie'),fanUnit('fan-b','freebie'));assert.equal(fanUnit('fan-a','freebie'),fanUnit('fan-a','freebie'));
  assert.equal(openerPlan({sessionHeat:0},undefined,{style:'transactional'},pace,'x').lane,'hot','transactional: straight to it');
});

test('pairs are suggested from the same shoot, never a freebie or a life photo, never milder than the freebie',()=>{
  const free=catalog[0];
  assert.deepEqual(suggestPairs(free,catalog).map(m=>m.id),['red-strip']);
  assert.deepEqual(suggestPairs(item('x',1,'Beach day in a white bikini.',{free:true}),[...catalog,item('beach',2,'White bikini at the beach, wet.'),item('beach-life',1,'White bikini at the beach.',{life:true})]).map(m=>m.id),['beach']);
});

test('a vault freebie opens the selling, then the first PPV is its pair, tied back to it; a freebie with no pair is never sent',()=>{
  const c=conv();let free:Decision|undefined,first:Decision|undefined;
  // A calm fan: rapport first, her free one at the latest at the first-PPV setting (owner 2026-10-12), then its build-up.
  for(const text of [...calm,...calm]){const d=say(c,text);if(d.freebie&&!free)free=d;else if(d.offer?.price&&!first){first=d;break;}}
  assert.ok(free,'her freebie went out');assert.equal(free!.offer?.price,0);assert.deepEqual(free!.offer?.media.map(m=>m.id),['red-tease']);
  assert.ok(first,'then a PPV');assert.deepEqual(first!.offer?.media.map(m=>m.id),['red-strip'],'its pair');assert.match(first!.offer?.pairOf??'',/^red-tease: Red satin dress/,'the teaser, with what it shows');
  assert.ok(c.state.freebie&&c.state.turns-c.state.freebie.turn>=1,'the PPV comes after his reaction');
  // Only an unpaired Free item: none goes out, she sells the usual way.
  const lonely=conv('Lee'),cat=catalog.filter(m=>m.id!=='red-tease');
  assert.ok(!calm.map(t=>say(lonely,t,[],cat)).some(d=>d.freebie),'no dead-end freebie');
});

test('a script free first step is her freebie: at his opening moment, never at hello; sooner when he is hot, but she flirts back first',()=>{
  const script:Script={id:'s',accountId:owner.id,name:'New sub',description:'',active:true,aiMode:true,manualMode:false,
    templates:[{id:'free',name:'Free one',aiMode:true,message:'',price:0,media:[catalog[2]],followUps:[],creatorTags:[]},{id:'paid',name:'Paid',aiMode:true,message:'',price:12,media:[catalog[1]],followUps:[],creatorTags:[]}],
    rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:[]}};
  const c=conv('Kai');const first=say(c,'hey',[script]);
  assert.equal(first.offer,undefined,'not at hello');assert.ok(first.reasons.some(r=>r.includes('free first step waits for his opening moment')),first.reasons.join(' | '));
  let freeAt=0;for(let k=0;k<calm.length&&!freeAt;k++){const d=say(c,calm[k],[script]);if(d.freebie)freeAt=c.state.turns;}
  assert.ok(freeAt>=2,'later, at his moment');
  const hot=conv('Rio');const d=say(hot,'ur so fucking hot, show me what u got 😍',[script]);
  assert.equal(d.freebie,undefined,'hot: she flirts back first (owner flag 2026-10-12)');
  let hotAt=0;for(let k=0;k<8&&!hotAt;k++){const x=say(hot,['mmm ur so sexy','i want to see more of u','damn ur body','show me babe','ur making me hard','send me something','i need u','come on babe'][k],[script]);if(x.freebie){hotAt=hot.state.turns;assert.equal(x.template?.id,'free');}}
  assert.ok(hotAt>=2&&hotAt<=3,`hot: once warm enough (two warm turns), from the Rapport turns (2), never on his first message (got ${hotAt})`);
});

test('a time waster gets no freebie; one PPV at the floor',()=>{
  const c=conv('Tim');c.state.firstOfferSent=true;c.state.offers=[{id:'o1',messageId:'x1',source:'ladder',mediaIds:['gym'],price:12,status:'unpurchased',sessionId:'s0',sentAt:0,heatedTurns:2},{id:'o2',messageId:'x2',source:'ladder',mediaIds:['lonely-free'],price:9,status:'unpurchased',sessionId:'s0',sentAt:1,heatedTurns:2}];
  assert.ok(!calm.slice(0,9).map(t=>say(c,t)).some(d=>d.freebie));
});

test('between her freebie and its PPV she builds it up around the pic, toward its pair (owner: "a build-up and chatting in between")',()=>{
  const c=conv('Ash');let built:Decision[]=[],freeTurn=0,firstTurn=0;
  for(const text of [...calm,...calm]){const d=say(c,text);if(d.freebie)freeTurn=c.state.turns;else if(freeTurn&&!d.offer?.price)built.push(d);else if(d.offer?.price){firstTurn=c.state.turns;break;}}
  assert.ok(freeTurn&&firstTurn,'teaser, then a PPV');
  assert.ok(firstTurn-freeTurn>=5,`her build-up for a plain chat: 5+ messages (got ${firstTurn-freeTurn})`);
  assert.ok(built.length>=4&&built.every(d=>d.buildFrom==='red-tease'),'every message in between builds around the teaser');
  assert.ok(built.some(d=>d.upcoming?.media.some(m=>m.id==='red-strip')),'and toward its pair');
});

test('a warm fan who asks to see her gets her free one on that ask from turn 4, not at the Rapport turns (owner flag 2026-10-12 11:16)',()=>{
  const pace={rapportTurns:6,firstPpvFloor:10,cap:14,aggro:1.8};
  const ask={offerInterest:'curious',intent:'content_request',certainty:'clear',heat:1} as any;
  const asked=openerPlan({sessionHeat:1,heatedSinceResolve:4,interestTurns:4},ask,{style:'neutral'},pace,'fan-c');
  assert.equal(asked.warmEnough,true);assert.equal(asked.freebieAt,4,asked.why);
  const flirting=openerPlan({sessionHeat:1,heatedSinceResolve:4,interestTurns:4},{...ask,offerInterest:'none',intent:'casual'},{style:'neutral'},pace,'fan-c');
  assert.equal(flirting.freebieAt,6,'no ask: the Rapport turns still hold');
  const firstAsk=openerPlan({sessionHeat:1,heatedSinceResolve:1,interestTurns:1},ask,{style:'neutral'},{...pace,aggro:1},'fan-c');
  assert.notEqual(firstAsk.freebieAt,4,'a first ask without enough warmth is not pulled in');
});
