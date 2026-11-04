// Rule scan before launch (owner 2026-10-12: "scan for conflicting rules ... actually think"): rules added at different times that
// met in the scripts-only setup and worked against the owner's own rules. Each one was proven with a policy probe first.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide,haggleSignal} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState} from '../server/ledger.ts';
import {walk} from '../tools/eval/policy-walk.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Media,type Message,type Script} from '../shared/types.ts';

const cfg={...INITIAL_CONFIG,aggroMult:1.4,humanChatters:false,vaultAutoSelect:false,replySpeed:'instant' as const,pacing:{rapportTurns:6,firstPpvFloor:10,hotTurns:4,coldThreshold:5},
  funnelSteps:[20,20,35,45,70].map(priceUsd=>({kind:'ppv' as const,priceUsd})),negotiation:{enabled:true,maxDiscountPct:40,floorUsd:8,downsell:true,forBuyers:true}};
const creator={id:'p',name:'A',platform:'Local',revision:1,config:cfg} as Creator;
const item=(id:string,heat=1,type:'photo'|'video'='photo'):Media=>({id,name:id,type,approved:true,heat,description:`A set called ${id}, styled and lit.`});
const cat=[item('t1',1),item('v1',3,'video'),item('v2',3,'video'),item('t2',1),item('v3',3,'video'),item('v4',3,'video')];
const step=(id:string,price:number,media:Media[])=>({id,name:id,aiMode:true,message:'',price,media,followUps:[],creatorTags:[]});
const sc=(id:string,steps:ReturnType<typeof step>[]):Script=>({id,accountId:'p',name:id,description:'',active:true,aiMode:true,manualMode:false,templates:steps,rules:{timeWindow:{enabled:false,presets:[]},customDelays:{enabled:false,seconds:0},fanLists:[]}});
const main=sc('main',[step('free1',0,[cat[0]]),step('p20',20,[cat[1]]),step('p40',40,[cat[2]]),step('p60',60,[cat[4]]),step('p80',80,[cat[5]])]),second=sc('second',[step('free2',0,[cat[3]]),step('p60b',60,[cat[4]])]);
const msg=(content:string):Message=>({id:String(Math.random()),conversationId:'c',role:'fan',content,at:1,status:'received'});
const conv=(state:any={}):Conversation=>({id:'c',creatorId:'p',fan:{name:'Sam',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
  state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'warm',turns:14,sessionHeat:1,...state}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1});
const say=(c:Conversation,t:string,brain:any={})=>{c.state.brain={...haggleSignal({...replayBrain([msg(t)]),...brain},t,c.state,cfg)};c.state.brainMessageId='m';return decide(creator,c,[main,second],cat,Date.now(),undefined,t);};
const waiting=()=>conv({pendingOfferId:'m1',firstOfferSent:true,lastOfferTurn:13,seenMediaIds:['t1','v1'],sessionId:'s1',progress:{main:{templateId:'p20',pendingTemplateId:'p20',pendingPaid:true,lastSentAt:1,done:['free1']}},
  offers:[{id:'o1',messageId:'m1',source:'script',scriptId:'main',templateId:'p20',mediaIds:['v1'],price:20,status:'sent',sessionId:'s1',sentAt:1,heatedTurns:0}]});

test('a push on the price of the PPV he is waiting on is haggling, never a complaint with a team alert',()=>{
  for(const [t,brain] of [['nah thats not worth it',{}],['so expensive',{intent:'complaint',humanReview:'complaint'}],['this is a ripoff lol',{}]] as const){
    const d=say(waiting(),t,brain);
    assert.equal(d.negotiation?.kind,'hold',`${t}: ${d.reasons.slice(-1)}`);assert.equal(d.notify,undefined,`${t}: no team alert`);
  }
  assert.equal(say(conv(),'im so frustrated with my boss').notify,undefined,'no PPV waiting, not about her: no complaint either');
  assert.equal(say(conv(),'this app is so annoying, nothing loads').notify?.type,'complaint','a real complaint still is one');
});

test('a later script\'s free step never goes out on his first message back',()=>{
  const back=conv({firstOfferSent:true,turns:30,sessionNumber:2,sessionTurn0:29,sessionId:'s2',seenMediaIds:['t1','v1'],progress:{main:{templateId:'p20',lastSentAt:1,done:['free1'],endedAt:2}},
    offers:[{id:'o1',messageId:'m1',source:'script',scriptId:'main',templateId:'p20',mediaIds:['v1'],price:20,status:'unpurchased',sessionId:'s1',sentAt:1,heatedTurns:0,resolvedAt:2}]});
  const d=say(back,'hey');
  assert.equal(d.offer,undefined,d.reasons.slice(-2).join(' | '));assert.ok(d.reasons.some(r=>/warmed him up again/.test(r)));
});

test('a calm fan who ignores a PPV: it is let go after the nudges, his tries per fan type come, then she wraps up',()=>{
  const calm=['hey','how was ur day','work was long lol','i had pasta for dinner','what music do u like','haha nice','my dog is sleeping','watching a movie rn'];
  const start=Date.UTC(2026,9,12)+19*3600_000;
  const buyer=walk(creator,[main],cat,{id:'calm buyer',lists:[],lines:calm,buys:k=>k===0},start,60,2);
  assert.deepEqual(buyer.offers.map(o=>o.price),[20,40,60,80],'bought the $20, let the $40 go, then his 2 tries');assert.ok(buyer.wrapAt,'then she wraps up');
  const fresh=walk(creator,[main],cat,{id:'calm new',lists:[],lines:calm,buys:()=>false},start,60,2);
  assert.deepEqual(fresh.offers.map(o=>o.price),[20,40],'a new fan: one try after the one he let go');assert.ok(fresh.wrapAt);
  assert.equal(buyer.failures.length+fresh.failures.length,0,'nothing re-sent, nothing out of order');
});

test('a late haggler keeps his deal: each playful hold restarts the let-go clock',async()=>{
  const {onDelivered,onSignal}=await import('../server/ledger.ts');
  const c=waiting();c.state.turns=17;
  const next=(t:string)=>{c.state.turns++;const out=replayBrain([msg(t)]);onSignal(c.state,out,{hotTurns:4,nudgeTurns:5,applyEngagement:true,now:Date.now()});return say(c,t);};
  let d=say(c,'so expensive');assert.equal(d.negotiation?.kind,'hold');onDelivered(c.state,d,'r1',Date.now(),[main,second]);
  d=next('thats still too much');assert.equal(d.negotiation?.kind,'hold',d.reasons.slice(-1).join(''));onDelivered(c.state,d,'r2',Date.now(),[main,second]);
  d=next('haha ok');assert.equal(d.negotiation?.kind,'deal',d.reasons.slice(-2).join(' | '));assert.equal(d.offer?.price,16,'"just for u", halfway to her lowest');
});

test('flag 56: her Stacked system lists match by meaning (All Members = every subscriber, a test fan too; Following Only = free followers)',async()=>{
  const {onList,sellableLeft}=await import('../server/rules.ts');
  assert.equal(onList({lists:[]},'system:all-members'),true,'a test fan (or a fan whose status is not known yet) is a subscriber');
  assert.equal(onList({lists:[],subscriber:false},'system:all-members'),false);
  assert.equal(onList({lists:[],subscriber:false},'system:following-only'),true);
  assert.equal(onList({lists:['l1']},'l1'),true,'her own lists by membership, as before');
  const members={...main,rules:{...main.rules,fanLists:['system:all-members']}};
  assert.equal(sellableLeft(conv(),cfg,[members],cat),true,'a script aimed at All Members sells to a member');
  const d=say(conv({turns:14,sessionHeat:2,heatedSinceResolve:3,interestTurns:2}),'show me something baby');
  assert.ok(!d.reasons.some(r=>/Nothing left to sell/.test(r)));
  const {softProblem,softRepair}=await import('../server/writer.ts');
  const soft={noQuestion:false,recentOpeners:[],recentTopics:[],maxBubbles:3,fanWords:2,noNag:false,catalog:[],persona:'',lockedWords:[]} as any;
  assert.equal(softProblem('alex huh nice to meet ya\n\nu from around here alex?',soft),'Talks as if he is nearby');
  assert.equal(softRepair('alex huh nice to meet ya\n\nu from around here alex?',soft),'alex huh nice to meet ya');
  assert.equal(softProblem('alex huh nice to meet ya\n\nwhere u from?',soft),undefined);
});

// Test round 2026-10-13: he said LA, she (Miami) said "not too far from me hehe". Distance words count; sexual "so close" does not.
test('she never claims to be near him; "so close" in sexting is not a place',async()=>{
  const {AROUND_HERE}=await import('../server/writer.ts');
  for(const t of ['not too far from me hehe','we live pretty close to each other','ur close by?','same city as me lol','we could be neighbors'])assert.ok(AROUND_HERE.test(t),t);
  for(const t of ["i'm so close babe dont stop",'ur so close to making me cum','not too bad tbh','miami born and raised','i got close to finishing that song'])assert.ok(!AROUND_HERE.test(t),t);
});

// Test round 2026-10-13: he said "kendall, you?", she (Miami) said "im in kendall too baby".
test('she never puts herself in the place he named; her own city is fine',async()=>{
  const {claimsHisPlace}=await import('../server/writer.ts');
  assert.equal(claimsHisPlace('just saw this\n\nim in kendall too baby','from miami born and raised kendall, you?','Miami'),'kendall');
  assert.equal(claimsHisPlace("i'm from cali too lol",'cali. u?'),'cali');
  assert.equal(claimsHisPlace('yeah born n raised in miami too','from miami, born and raised','Miami'),undefined,'her own city');
  assert.equal(claimsHisPlace('lying in bed too lol','just lying in bed'),undefined,'not a place');
  assert.equal(claimsHisPlace("cod's my go-to too hehe",'mostly COD. you?'),undefined,'not a place');
});

// Test round 2026-10-13: "what's your tag? i'll add you" → "i'll tell u mine if u tell me urs first"; earlier "its scarlettrosexoxo
// add me whenever". A gaming handle is off-platform contact; playing along with gaming together is fine (owner flag 61).
test('gamer tags and "add me" count as taking him off the platform; gaming talk does not',async()=>{
  const {writerGuards}=await import('../server/writer.ts');
  const opts={ownRecent:[],creatorRecent:[],ceiling:3,profile:{avgWords:8,lowercaseShare:1,emojiShare:0.1,emojis:[],lines:20} as any};
  for(const t of ['its scarlettrosexoxo add me whenever','my psn is scarlett_rose','my gamertag is scarlettrose'])
    assert.equal(writerGuards(t,opts),'Takes him off the platform',t);
  for(const t of ['i play cod mostly','i wanna play with u so bad','gaming is my thing lol','lol maybe we should play together sometime'])assert.notEqual(writerGuards(t,opts),'Takes him off the platform',t);
});

// Test round 2026-10-13: "money's tight this week" in rapport, nothing sent yet → "it's waiting for u whenever ur ready". Still an
// objection (owner rule), but with nothing waiting the guidance never mentions anything waiting.
test('money talk before anything was sent: no "it is waiting for him"',async()=>{
  const {turnGuide}=await import('../server/writer.ts');
  assert.match(turnGuide({stage:'rapport',beat:'objection',reasons:[]} as any,'objection'),/nothing of yours is waiting for him yet/);
  assert.match(turnGuide({stage:'awaiting_unlock',beat:'objection',reasons:[]} as any,'objection'),/it is there for him whenever he is ready/,'a PPV waiting: it stays open');
});

// Owner 2026-10-13: "cuddle up, or come, explicits, kissing or thingy are just flirting". Only real off-platform contact or a specific
// meetup is blocked; fantasy invitations never are.
test('flirty invitations pass every check; real off-platform asks and specific meetups do not',async()=>{
  const {writerGuards,AROUND_HERE,voiceCheckMessages}=await import('../server/writer.ts');
  const opts={ownRecent:[],creatorRecent:[],ceiling:3,profile:{avgWords:8,lowercaseShare:1,emojiShare:0.1,emojis:[],lines:20} as any};
  for(const t of ['maybe u should come cuddle up with me instead','come over here and kiss me','i wanna kiss u so bad rn','come get me baby'])
    {assert.ok(!['Agrees to meet him','Takes him off the platform','Talks as if he is nearby'].includes(writerGuards(t,opts)??''),t);assert.ok(!AROUND_HERE.test(t),t);}
  for(const t of ['whats ur discord','my psn is scarlett_rose','lets meet saturday at the mall'])assert.ok(['Agrees to meet him','Takes him off the platform'].includes(writerGuards(t,opts)??''),t);
  assert.match(JSON.stringify(voiceCheckMessages(['hi'],'hey','maybe u should come cuddle up with me')),/never inventions/,'the grounding check is told flirting is never made up');
});

// Test round 2026-10-13 (haggler): "$16 instead of $20, my final price" → "maybe after i get paid" → "$12… my final final price".
// "after i get paid" is money talk (no new price), and a first deal is never called final.
test('"after i get paid" is money talk; a first deal is never called her final price',async()=>{
  const {vulnerabilityFromText}=await import('../server/brain.ts');
  const {negotiationLine}=await import('../server/writer.ts');
  for(const t of ['still a lot but i like you... maybe after i get paid','broke till friday lol','low on cash rn'])assert.equal(vulnerabilityFromText(t.toLowerCase()),'financial',t);
  assert.notEqual(vulnerabilityFromText('i just got paid lets go'),'financial');
  const first=negotiationLine({kind:'deal',price:16,listPrice:20,ignored:true,round:1} as any);
  assert.doesNotMatch(first,/with her final price|\(her lowest\)/);assert.match(first,/Never call this her final/);
  assert.match(negotiationLine({kind:'deal',price:12,listPrice:20,ignored:true,final:true,round:2} as any),/her final price/);
});

// Question review 2026-10-13: after his flirt she asked "so where u from?"; "did u see what i sent yet?" right after "worth every penny".
test('after his flirt her hook is flirty; she never asks if he saw it after he reacted',async()=>{
  const {softProblem,softRepair,ASKS_IF_SEEN}=await import('../server/writer.ts');
  const soft={noQuestion:false,recentOpeners:[],recentTopics:[],maxBubbles:5,fanWords:4,noNag:false,catalog:[],persona:'',lockedWords:[],fanTurn:'worth every penny. send it 😈'} as any;
  assert.equal(softProblem('my boobs are all ready for u in there\n\ndid u see what i sent yet?',soft),'Asks if he saw it after he reacted');
  assert.equal(softRepair('my boobs are all ready for u in there\n\ndid u see what i sent yet?',soft),'my boobs are all ready for u in there');
  assert.ok(!ASKS_IF_SEEN.test('what did u like most about it'));
});

test('a whale who just paid $80 is not offered a cheaper fixed-price script step: steps under what he last paid are skipped',()=>{
  const cheap=sc('newsub',[step('n12',12,[cat[2]]),step('n25',25,[cat[4]]),step('n90',90,[cat[5]])]);
  const c=conv({firstOfferSent:true,lastOfferTurn:2,purchases:1,seenMediaIds:['v1'],sessionId:'s1',
    offers:[{id:'o1',messageId:'m1',source:'script',scriptId:'whale',templateId:'w80',mediaIds:['v1'],price:80,status:'unlocked',sessionId:'s1',sentAt:1,resolvedAt:2,heatedTurns:0}]});
  c.state.brain={...haggleSignal({...replayBrain([msg('send me more')])},'send me more',c.state,cfg)};c.state.brainMessageId='m';
  const d=decide(creator,c,[cheap],cat,Date.now(),undefined,'send me more');
  assert.ok(d.reasons.some(r=>/\$12 is under the \$80 he last paid/.test(r)),d.reasons.join(' | '));
  if(d.offer)assert.ok(d.offer.price>=80,`offered $${d.offer.price}`);
});
