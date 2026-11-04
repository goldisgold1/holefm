// Live audit 2026-10-11 follow-ups: Aggressiveness sets how hard she sells within the Funnel pacing (never the pacing
// numbers), the first nudge lands even at 1.00×, undescribed vault items stay a mystery, a burst is answered together,
// and the thank-you after a purchase knows what he opened.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide} from '../server/rules.ts';
import {asksSomething,ignoredThisSession,lockedWordsOf,mediaName,questionTopics,publicMedia,softProblem,softRepair,softRules,styleProfile,undescribedInPlay,writerSystem} from '../server/writer.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState,onSignal,patience,secondTry} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type BrainOutput,type Conversation,type Creator,type Decision,type Media,type Message} from '../shared/types.ts';

const creator=(aggroMult:number):Creator=>({id:'agg-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,aggroMult,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:2,coldThreshold:5}}});
const catalog:Media[]=[
  {id:'soft',name:'Garden portraits',type:'photo',approved:true,heat:1,description:'Daylight portraits outdoors.'},
  {id:'soft2',name:'Coffee morning',type:'photo',approved:true,heat:1,description:'Coffee in a big sweater.'},
  {id:'warm',name:'Evening set',type:'photo',approved:true,heat:2,description:'A styled evening shoot.'},
];
const msg=(content:string,role:Message['role']='fan',id=String(Math.random())):Message=>({id,conversationId:'c',role,content,at:1,status:'received'});
const conv=(state:Partial<Conversation['state']>={}):Conversation=>({id:'c',creatorId:'agg-owner',fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
  state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'neutral',...state}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1});
const signal=(c:Conversation,text:string)=>{const out:BrainOutput=replayBrain([msg(text)]);c.state.turns++;onSignal(c.state,out,{hotTurns:2,applyEngagement:true,now:1});c.state.brain=out;c.state.brainMessageId='m';return out;};

test('aggressiveness moves the own point of a calm fan: by twice the setting at 1.00×, no later than the setting at 2.50×',()=>{
  assert.equal(patience(1),2);assert.equal(patience(2.5),1);assert.ok(patience(1.75)>1&&patience(1.75)<2);
  const firstOffer=(aggro:number)=>{const c=conv();for(let t=1;t<=8;t++){signal(c,'i made pasta for dinner');const d=decide(creator(aggro),c,[],catalog,Date.now(),undefined,'i made pasta for dinner');if(d.offer?.price)return t;}return undefined;};
  // A calm fan gets it at his own moment (the Director, owner 2026-10-11): from the setting, by twice the setting at 1.00×.
  const calm=firstOffer(1)!;assert.ok(calm>=3&&calm<=6,`1.00×: between "Messages before first PPV" (3) and twice it, got ${calm}`);
  assert.ok((firstOffer(2.5)??99)<=3,'2.50×: no later than the setting (owner 2026-10-12: aggressiveness moves the own point of a calm fan too)');
  // A hot fan is offered from the rapport turns at every level (owner 2026-10-11: good signals bring it earlier).
  for(const aggro of [1,2.5]){const c=conv();let at:number|undefined;for(let t=1;t<=5&&!at;t++){signal(c,'ur so hot babe 😍');if(decide(creator(aggro),c,[],catalog,Date.now(),undefined,'ur so hot babe 😍').offer?.price)at=t;}assert.equal(at,2,`a hot fan (he got sexual) at ${aggro}×: from the rapport turns (2), before the floor (owner 2026-10-11)`);}
});

test('a buyer who lets PPVs go gets more tries (the first a cheaper, milder item; then other items) up to his cap; one more from 2.00× (owner rule 2026-10-11)',()=>{
  assert.equal(secondTry(1.95),false);assert.equal(secondTry(2),true);
  // He bought in an earlier session (a regular, never a time waster), then let `gone` PPVs go this session.
  const ignored=(gone:number)=>{
    const ids=['soft','soft2','warm'].slice(0,gone);
    return conv({turns:12,firstOfferSent:true,lastOfferTurn:4,ladderIndex:0,purchases:1,sessionHeat:1,heatedSinceResolve:2,seenMediaIds:ids,
      offers:ids.map((id,k)=>({id:`o${k}`,messageId:`m${k}`,source:'ladder' as const,ladderIndex:0,mediaIds:[id],price:12,status:'unpurchased' as const,sessionId:'s1',sentAt:k+1,heatedTurns:2,resolvedTurn:10,...(k===1?{deal:'downsell' as const}:{})}))});
  };
  const extra:Media[]=[{id:'more',name:'Beach day',type:'photo',approved:true,heat:1,description:'A day at the beach.'},{id:'more2',name:'Bath set',type:'photo',approved:true,heat:1,description:'A bubble bath.'}];
  const at=(aggro:number,gone:number)=>{const c=ignored(gone);c.state.brain=replayBrain([msg('ur so hot babe 😍')]);c.state.brainMessageId='m';c.state.lastEngagement='warm';
    const owner=creator(aggro);owner.config.negotiation={enabled:false};return decide(owner,c,[],[...catalog,...extra],Date.now(),undefined,'ur so hot babe 😍');};
  // Her chats (data audit 2026-10-11): a past buyer's follow-up was cheaper 89% of the time and sold 63%.
  const first=at(1,1);
  assert.equal(first.negotiation?.kind,'downsell',first.reasons.join(' | '));assert.ok((first.offer?.price??99)<12,'cheaper');assert.notEqual(first.offer?.media[0].id,'soft','a different item');
  const second=at(1,2);
  assert.ok(second.offer,'a second try');assert.equal(second.negotiation,undefined,'the cheaper version once a session; then other items');

  const capped=at(1,3);
  assert.equal(capped.offer,undefined,'past his cap at 1.00×');assert.equal(capped.notBuying?.stopped,true);
  assert.ok(capped.reasons.some(r=>/not buying right now/.test(r)),capped.reasons.join(' | '));
  assert.ok(at(2.5,3).offer,'2.50×: one more try');
});

test('the first nudge lands even at 1.00×: the second message after the drop (the drop itself just brought it up)',()=>{
  const c=conv({turns:4,firstOfferSent:true,lastOfferTurn:4,pendingOfferId:'drop',offers:[{id:'o1',messageId:'drop',source:'ladder',ladderIndex:0,mediaIds:['soft'],price:12,status:'sent',sessionId:'s1',sentAt:1,heatedTurns:0}]});
  signal(c,'ur so sweet');const first=decide(creator(1),c,[],catalog,Date.now(),undefined,'ur so sweet');
  signal(c,'what are u up to');const second=decide(creator(1),c,[],catalog,Date.now(),undefined,'what are u up to');
  assert.equal(first.beat,'tease_unlock');assert.equal(first.push,false,'right after the drop: no nudge');
  assert.equal(second.beat,'tease_unlock');assert.equal(second.push,true,'the next message nudges');
  // "Never two in a row" looks at her last reply only: the drop two replies back does not block this nudge.
  const chat=[msg('hey'),msg('just sent u my garden portraits 😘','ai','a1'),msg('ur so sweet'),msg('hehe thank u 🥰','ai','a2'),msg('what are u up to')];
  assert.equal(softRules(chat,second,{lockedWords:['garden','portraits']}).noNag,false);
  const twice=[...chat.slice(0,3),msg('did u open the garden pics yet 😏','ai','a2'),msg('what are u up to')];
  assert.equal(softRules(twice,second,{lockedWords:['garden','portraits']}).noNag,true,'right after a nudge: none');
});

test('after the nudge window an ignored PPV is not brought up again this session, unless he does (live audit: "that clip is still waiting")',()=>{
  const ignored=conv({turns:10,firstOfferSent:true,lastOfferTurn:6,unpurchasedSession:'s1',offers:[{id:'o1',messageId:'m1',source:'ladder',ladderIndex:0,mediaIds:['soft'],price:12,status:'unpurchased',sessionId:'s1',sentAt:1,heatedTurns:3}]});
  assert.equal(ignoredThisSession(ignored),true);assert.deepEqual(lockedWordsOf(ignored,catalog).slice(0,2),['garden','portraits']);
  const build:Decision={stage:'heated',beat:'build',reasons:[],push:true};
  assert.equal(softRules([msg('damn babe 🔥')],build,{ignored:true,lockedWords:['garden']}).noNag,true,'even on a push message');
  assert.equal(softRules([msg('did u send something earlier?')],build,{ignored:true,lockedWords:['garden']}).noNag,false,'he asks about it: she may answer');
  assert.equal(softRules([msg('ur so hot')],{...build,stage:'offer',beat:'drop',offer:{price:12,media:[catalog[1]]}},{ignored:true}).noNag,false,'the second try is a new item, sent as an offer');
  assert.equal(ignoredThisSession(conv({...ignored.state,sessionId:'s2'})),false,'a new session starts fresh');
});

test('an undescribed vault item: no file names reach her, and nothing she says can read as what it shows',()=>{
  assert.equal(mediaName({id:'x',name:'IMG_4821.MOV'}),undefined);assert.equal(mediaName({id:'ast_9f2c1e77ab',name:'ast_9f2c1e77ab'}),undefined);
  assert.equal(mediaName({id:'p',name:'PXL_20260912_201455.jpg'}),undefined);assert.equal(mediaName({id:'b',name:'Beach day set'}),'Beach day set');
  assert.deepEqual(publicMedia({id:'x',name:'IMG_4821.MOV',type:'video'}),{name:undefined,description:undefined,type:'video',details:'unknown'});
  assert.deepEqual(publicMedia({id:'b',name:'Beach day set',type:'photo',description:'Sunny beach pics'}),{name:'Beach day set',description:'Sunny beach pics',type:'photo'});
  const raw:Media={id:'raw',name:'IMG_4821.MOV',type:'video',approved:true,heat:1};
  const drop:Decision={stage:'offer',beat:'drop',reasons:[],offer:{price:18,media:[raw]}};
  assert.equal(undescribedInPlay(conv(),[raw],drop),true);assert.equal(undescribedInPlay(conv(),catalog,{...drop,offer:{price:12,media:[catalog[0]]}}),false);
  const system=writerSystem({creatorName:'Alex',config:INITIAL_CONFIG,decision:drop,brain:replayBrain([msg('show me')]),fanAddress:'babe',facts:[],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[]});
  assert.match(system,/"details":"unknown" has not been described/);assert.match(system,/You are sending: a video of her/);assert.doesNotMatch(system,/IMG_4821/);
  const soft=softRules([msg('show me')],drop,{undescribed:true});
  const draft='just finished editing that video 😘\n\nits a little something from the beach, all for u\n\nlet me know what u think';
  assert.equal(softProblem(draft,soft),'Invents what an undescribed item shows');
  assert.equal(softRepair(draft,soft),'just finished editing that video 😘\n\nlet me know what u think');
  assert.equal(softProblem('made u a little something 😏\n\ntell me what u think',soft),undefined,'a mystery is fine');
});

test('the opening is about him: she greets him back, is curious about him and turns her answers back to him (owner feedback: "she only talked about games")',()=>{
  const system=writerSystem({creatorName:'Alex',config:INITIAL_CONFIG,decision:{stage:'rapport',beat:'warm_up',reasons:[]},brain:replayBrain([msg('Hey')]),fanAddress:'babe',facts:[],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[],fanText:'Hey'});
  assert.match(system,/make it about him/);assert.match(system,/answer in a few words/);
  assert.match(system,/be curious about him/);assert.doesNotMatch(system,/most replies end by turning it back to him/,'no question forced into every reply (her chats: a few)');
  assert.match(system,/He is the center of the chat/);
  assert.ok(softRules([msg('Hey')],{stage:'rapport',beat:'warm_up',reasons:[]}).talk,'the Director plans his first "Hey" too');
});

test('she never asks the same question twice, even in other words and without a "?" (owner feedback: "how\'s your day goin" then "what\'s your day lookin like?")',()=>{
  assert.deepEqual(questionTopics("hey dan 😊 how's your day goin"),['his day']);assert.deepEqual(questionTopics("aw thanks 🥰 what's your day lookin like?"),['his day']);
  assert.deepEqual(questionTopics('wyd tonight'),['what he is doing']);assert.deepEqual(questionTopics('how cute is that lol'),[]);
  assert.equal(asksSomething("hey dan 😊 how's your day goin"),true,'a question texted without a "?"');assert.equal(asksSomething('haha ur sweet'),false);
  const chat=[msg('hey'),msg("hey dan 😊 how's your day goin",'ai','a1'),msg('ur cute , found ur stacked on instagram')];
  const soft=softRules(chat,{stage:'rapport',beat:'warm_up',reasons:[]});
  // The plan decides (flag 57): in rapport she asks again even after her own question; never the same topic twice (below).
  assert.equal(soft.noQuestion,!soft.talk?.ask,'her last message asked him something');assert.deepEqual(soft.askedTopics,['his day']);
  assert.equal(softProblem("aw thanks 🥰 what's your day lookin like?",soft),'Asks the same question again');
  assert.equal(softRepair("omg u found me on insta?? 🙈\n\nhow's your day been so far",soft),'omg u found me on insta?? 🙈','the repeated question goes, the reaction stays');
  // In rapport a reply with nothing for him to answer goes back once (flag 57); with a question it is fine.
  assert.equal(softProblem('omg u found me on insta 🙈 that makes me so happy',soft),soft.mustAsk?'Leaves him nothing to answer':undefined);
  assert.equal(softProblem('omg u found me on insta 🙈 that makes me so happy\n\nwhat were u looking for on there?',soft),undefined);
  const system=writerSystem({creatorName:'Alex',config:INITIAL_CONFIG,decision:{stage:'rapport',beat:'warm_up',reasons:[]},brain:replayBrain([chat[2]]),fanAddress:'babe',facts:[],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[],soft});
  assert.match(system,/You already asked him about his day: never ask that again in any words/);assert.match(system,/react to that part too/);
});

test('every chatting reply gives him something to answer, and a compliment is never just "thanks" (owner feedback)',()=>{
  const chat=[msg('Hey'),msg('found u on insta'),msg('oh hey there 🥰 so u stalked me from insta huh 😏','ai','a1'),msg("you're hottt"),msg('ur not so bad urself 😏','ai','a2'),msg('what are u up to?')];
  const build:Decision={stage:'tease',beat:'build',reasons:[]},soft=softRules(chat,build);
  // The Director owns this now (server/talk.ts): one intent a turn, and no formula check forcing a question or a hook.
  assert.ok(soft.talk?.move);
  assert.equal(softProblem('just finished some guitar practice\n\nthinking about what game to play later',soft),undefined,'sharing without asking is human');
  assert.equal(softProblem('just lying in bed bored… u gonna entertain me? 😏',soft),soft.talk?.ask===false?'Asks a question again':undefined);
  assert.equal(softProblem('hehe thanks\n\nwhat are u doing tonight',soft),'Only thanks him');
  assert.equal(softProblem('so what made u wanna say hi?',softRules([msg('hi')],{stage:'rapport',beat:'warm_up',reasons:[]})),'Asks like an interviewer');
  {const t=softRules(chat,{stage:'offer',beat:'drop',reasons:[],offer:{price:12,media:[catalog[0]]}}).talk;assert.equal(t?.move,undefined,'a drop keeps its own instruction (the item)');assert.match(t?.line??'',/How she sells right now/,'plus her selling tactic');}
});

test('a burst is answered together, and the thank-you after a purchase knows what he opened',()=>{
  const base={creatorName:'Alex',config:INITIAL_CONFIG,brain:replayBrain([msg('hey')]),fanAddress:'babe',facts:[],profile:styleProfile([]),examples:[],playbook:{},catalogPreview:[]};
  assert.match(writerSystem({...base,decision:{stage:'tease',beat:'build',reasons:[]},burst:3}),/He sent 3 messages in a row since your last reply: answer them together/);
  assert.doesNotMatch(writerSystem({...base,decision:{stage:'tease',beat:'build',reasons:[]},burst:1}),/messages in a row/);
  const payoff=writerSystem({...base,decision:{stage:'heated',beat:'payoff',reasons:[]},justUnlocked:[publicMedia(catalog[0])]});
  assert.match(payoff,/He just unlocked: \[\{"name":"Garden portraits","description":"Daylight portraits outdoors.","type":"photo"\}\]/);assert.match(payoff,/one detail, in her own words/);
});
