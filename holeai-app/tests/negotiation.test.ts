// Selling → Negotiation (owner flow 2026-10-12): he names a price or asks for a deal and she negotiates at once; he only
// complains and she holds the price playfully first (her nudges count), then gives in halfway to her lowest; one final price
// after that, never lower. Everyone negotiates unless Deals for buyers is off; money trouble is an objection, never haggling.
import test from 'node:test';
import assert from 'node:assert/strict';
import {PRICE_OBJECTION,dealPrice,decide,haggleOf,haggleSignal,holdsFor,lowestPrice,namedPrice,negotiationOf,validateReply,withVulnerability,withoutDealPrices,declineSignal} from '../server/rules.ts';
import {negotiationLine,styleProfile,writerGuards} from '../server/writer.ts';
import {momentsFor} from '../server/voice.ts';
import {replayBrain} from '../server/brain.ts';
import {normalizeState,onDelivered,onSignal} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Media,type Message,type OfferRecord} from '../shared/types.ts';

const creator=(aggroMult=1.5,negotiation?:Creator['config']['negotiation']):Creator=>({id:'neg-owner',name:'Alex',platform:'Local',revision:1,
  config:{...INITIAL_CONFIG,aggroMult,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:2,coldThreshold:5},negotiation}});
const catalog:Media[]=[
  {id:'warm',name:'Evening set',type:'photo',approved:true,heat:2,description:'A styled evening shoot.'},
  {id:'soft',name:'Garden portraits',type:'photo',approved:true,heat:1,description:'Daylight portraits outdoors.'},
  {id:'hot',name:'Shower clip',type:'video',approved:true,heat:3,description:'A steamy shower video.'},
];
const msg=(content:string,role:Message['role']='fan',id=String(Math.random())):Message=>({id,conversationId:'c',role,content,at:1,status:'received'});
const sent=(extra:Partial<OfferRecord>={}):OfferRecord=>({id:'o1',messageId:'m1',source:'ladder',ladderIndex:0,mediaIds:['warm'],price:20,status:'sent',sessionId:'s1',sentAt:1,heatedTurns:0,...extra});
const conv=(state:Partial<Conversation['state']>={}):Conversation=>({id:'c',creatorId:'neg-owner',fan:{name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
  state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'neutral',turns:6,firstOfferSent:true,lastOfferTurn:5,sessionHeat:2,...state}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1});
const waiting=(offer:Partial<OfferRecord>={},state:Partial<Conversation['state']>={})=>conv({pendingOfferId:'m1',seenMediaIds:['warm'],offers:[sent(offer)],...state});
const say=(c:Conversation,text:string,owner=creator())=>{c.state.brain=replayBrain([msg(text)]);c.state.brainMessageId='m';c.state.lastEngagement='warm';return decide(owner,c,[],catalog,Date.now(),undefined,text);};

test('her lowest price: the biggest discount off the list price (40% by default), never under the lowest price setting',()=>{
  const n=negotiationOf(INITIAL_CONFIG);
  assert.deepEqual(n,{enabled:true,maxDiscountPct:40,floorUsd:8,downsell:true,forBuyers:true});
  assert.equal(lowestPrice(50,n),30,'owner example: $50 goes down to $30 at most');assert.equal(lowestPrice(20,n),12);assert.equal(lowestPrice(10,n),8);assert.equal(lowestPrice(6,n),6,'never above the list price');
  assert.equal(negotiationOf({...INITIAL_CONFIG,negotiation:{floorUsd:2}}).floorUsd,5,'never under the $5 engine floor');
  assert.equal(dealPrice(40,30,50),40);assert.equal(dealPrice(37.5,30,50),40,'clean $5 steps from $20');assert.equal(dealPrice(10,8,12),10,'whole dollars under $20');
  assert.equal(dealPrice(19.6,8,20),19,'always under the price he is waiting on');assert.equal(dealPrice(5,12,20),12,'never under her lowest');
});

test('what counts as pushing back on the price, and what counts as his number',()=>{
  for(const t of ['thats too much 😩','too much','kinda pricey babe','can u do it cheaper','any discount?','can u do $10?','how about 12','do 15?'])assert.ok(PRICE_OBJECTION.test(t),t);
  for(const t of ['ur too much 😂','i love it so much','i had too much coffee','what time is it'])assert.ok(!PRICE_OBJECTION.test(t),t);
  assert.equal(namedPrice('can u do $10?'),10);assert.equal(namedPrice('10 bucks?'),10);assert.equal(namedPrice('how about 12'),12);assert.equal(namedPrice("i'd pay 15"),15);assert.equal(namedPrice('do 20?'),20);
  for(const t of ['how about 5 mins','im 25 lol','do 2 more pics','i had 3 drinks'])assert.equal(namedPrice(t),undefined,t);
});

test('haggle signals: his number, a direct ask for a deal, or only a complaint; money trouble and "its a deal" are none',()=>{
  const sig=(t:string,price=20,brain?:Parameters<typeof haggleOf>[1])=>haggleOf(t,brain,price);
  for(const t of ['can u do $10?','how about 12','do 15?',"i'd pay 15",'could we do $30?'])assert.equal(sig(t,50),'names_price',t);
  for(const t of ['can u do it cheaper','any discount?','any deal for me?','can u lower it','do it for less'])assert.equal(sig(t),'asks_deal',t);
  for(const t of ['so expensive.','thats too much 😩','kinda pricey babe','$50 for that?','why is it so much','damn thats steep'])assert.equal(sig(t,50),'complaint',t);
  for(const t of ["thats too much, i'm broke this month",'ok i can pay 20','i spent $10 on lunch today lol',"it's a deal",'ur so hot'])assert.equal(sig(t),'none',t);
  assert.equal(sig('ugh idk about that one',20,'complaint'),'complaint','the Brain backs the keywords up');
  assert.equal(sig('make me an offer i cant refuse lol',20,'names_price'),'asks_deal','a price the Brain heard but no number here');
  assert.equal(holdsFor(1),1);assert.equal(holdsFor(1.5),2);assert.equal(holdsFor(2),3);assert.equal(holdsFor(2.5),3);
});

test('he only complains: she holds the price playfully (Balanced: twice), then gives in "just for u", halfway to her lowest',()=>{
  const c=waiting();
  const h1=say(c,'so expensive.');
  assert.equal(h1.beat,'negotiate',h1.reasons.join(' | '));assert.equal(h1.negotiation?.kind,'hold');assert.equal(h1.offer,undefined,'no price drop yet');
  assert.deepEqual([h1.negotiation?.holds,h1.negotiation?.of],[1,2]);
  onDelivered(c.state,h1,'r1',2,[]);assert.equal(c.state.offers![0].holds,1);assert.equal(c.state.offers![0].haggled,true);
  const h2=say(c,'thats too much 😩');assert.equal(h2.negotiation?.kind,'hold');onDelivered(c.state,h2,'r2',3,[]);
  const gives=say(c,'haha ur funny');
  assert.equal(gives.negotiation?.kind,'deal',gives.reasons.join(' | '));assert.equal(gives.offer?.price,16,'halfway from $20 to her lowest $12');
  assert.equal(gives.offer?.media[0].id,'warm','the same item');assert.equal(gives.offer?.replaces,'m1');assert.equal(gives.negotiation?.offered,undefined,'he never had to name a price');
  assert.equal(say(waiting(),'so expensive.',creator(1)).negotiation?.of,1,'Relaxed: one hold');
  assert.equal(say(waiting(),'so expensive.',creator(2.5)).negotiation?.of,3,'Max: three holds');
});

test('her nudges on a PPV he complained about count as holds, worded as one with no new price',()=>{
  const c=waiting({haggled:true,holds:1},{turns:7,lastOfferTurn:5});
  const nudge=say(c,'haha ur funny');
  assert.equal(nudge.negotiation?.kind,'hold',nudge.reasons.join(' | '));assert.deepEqual([nudge.negotiation?.holds,nudge.negotiation?.of],[2,2]);assert.equal(nudge.offer,undefined);
  assert.ok(nudge.reasons.some(r=>/her nudge holds the price/.test(r)));
});

test('he asks for a deal or names his price: she negotiates at once (middle, or his number within $5)',()=>{
  const ask=say(waiting(),'can u do it cheaper');assert.equal(ask.negotiation?.kind,'deal');assert.equal(ask.offer?.price,16,'"fine… just for u", halfway to her lowest');
  const owner=say(waiting({price:50}),'could we do $30?');
  assert.equal(owner.negotiation?.kind,'deal');assert.equal(owner.offer?.price,40,'owner example: $50, he says $30, she meets him at $40');assert.equal(owner.offer?.hisPrice,30);
  const close=say(waiting(),'can u do $16?');assert.equal(close.negotiation?.kind,'accept');assert.equal(close.offer?.price,16);
  const low=say(waiting(),'would u do 5?');assert.equal(low.offer?.price,13,'halfway to his $5, clean dollars, never under her lowest $12');
  const full=say(waiting(),'ok i can pay 20');assert.notEqual(full.beat,'negotiate','his number is the price: no haggling');
  const lunch=say(waiting(),'i spent $10 on lunch today lol');assert.notEqual(lunch.beat,'negotiate','a number he is not offering');
});

test('one final price after her deal (he pushes again, or lets it sit through a nudge): his number or her lowest, never lower',()=>{
  const dealOut=(extra:Partial<OfferRecord>={})=>waiting({round:1,listPrice:50,price:40,deal:'negotiation',...extra});
  const his=say(dealOut({hisPrice:35}),'still too much');
  assert.equal(his.negotiation?.kind,'accept',his.reasons.join(' | '));assert.equal(his.offer?.price,35,'his number');assert.equal(his.negotiation?.final,true);
  const lowest=say(dealOut(),'still too much');assert.equal(lowest.offer?.price,30,'her lowest');assert.equal(lowest.negotiation?.final,true);
  const sat=say(dealOut({holds:1}),'haha ur funny');assert.equal(sat.offer?.price,30,sat.reasons.join(' | '));assert.equal(sat.negotiation?.ignored,true);
  assert.notEqual(say(dealOut(),'haha ur funny').offer?.price,30,'not before her nudge on the deal');
  const after=say(waiting({round:2,listPrice:50,price:35,deal:'negotiation'}),'still too much');
  assert.equal(after.negotiation?.kind,'firm');assert.equal(after.offer,undefined,'never lower');
});

test('everyone negotiates unless Deals for buyers is off; money talk is an objection (the PPV stays open)',()=>{
  // Owner flag 2026-10-12: a fan with one buy said "so expensive." to a $25 PPV and got a firm no.
  const buyer=say(waiting({},{purchases:1}),'so expensive.');assert.equal(buyer.negotiation?.kind,'hold','a buyer negotiates by default');
  const fullPrice=say(waiting({},{purchases:1}),'can u do it cheaper',creator(1.5,{forBuyers:false}));assert.equal(fullPrice.negotiation?.kind,'firm','Deals for buyers off: full price');
  const broke=say(waiting(),"thats too much, i'm broke this month");assert.equal(broke.beat,'objection');assert.equal(broke.offer,undefined);assert.equal(broke.stage,'awaiting_unlock','the waiting PPV stays open');
  const off=say(waiting(),'thats too much',creator(1.5,{enabled:false}));assert.notEqual(off.beat,'negotiate');
});

test('the deal replaces the PPV he was waiting on: that one closes, the deal remembers the list price and round',()=>{
  const c=waiting(),d=say(c,'how about 16');
  onDelivered(c.state,d,'m2',3,[]);
  const [was,now]=c.state.offers!;
  assert.equal(was.status,'unpurchased');assert.equal(c.state.pendingOfferId,'m2');
  assert.equal(now.price,16);assert.equal(now.listPrice,20);assert.equal(now.round,1);assert.equal(now.hisPrice,16);assert.equal(now.deal,'negotiation');assert.equal(now.status,'sent');
  assert.equal(c.state.unpurchasedSession,undefined,'not a let-go PPV: selling is not paused');
});

test('he lets one go: a milder, cheaper version once, after the heated-turn setting (Funnel pacing); at every level, buyers too',()=>{
  const ignored=(heated:number,extra:Partial<Conversation['state']>={})=>conv({turns:10,lastOfferTurn:5,heatedSinceResolve:heated,unpurchasedSession:'s1',seenMediaIds:['warm'],
    offers:[sent({status:'unpurchased',heatedTurns:3})],...extra});
  const d=say(ignored(2),'ur so hot babe 😍');
  assert.equal(d.negotiation?.kind,'downsell',d.reasons.join(' | '));assert.equal(d.offer?.price,12,'her lowest for that step');
  assert.equal(d.offer?.media[0].id,'soft','milder than the one he let go, never spicier');
  for(const aggro of [1.5,2.5])assert.equal(say(ignored(1),'ur so hot babe 😍',creator(aggro)).offer,undefined,`${aggro}×: waits the heated turns`);
  // Owner rule 2026-10-11: a new sub's follow-up try is the cheaper version, at Relaxed too; a buyer gets another item at full price.
  assert.equal(say(ignored(2),'ur so hot babe 😍',creator(1)).negotiation?.kind,'downsell','Relaxed: a new sub still gets the cheaper version');
  // Her chats (data audit 2026-10-11): a past buyer's follow-up is cheaper too (89% of the time, 63% sold).
  const buyer=say(ignored(2,{purchases:1}),'ur so hot babe 😍');
  assert.equal(buyer.negotiation?.kind,'downsell',buyer.reasons.join(' | '));
  const twice=ignored(2,{offers:[sent({status:'unpurchased'}),sent({id:'o2',messageId:'m2',mediaIds:['soft'],price:15,status:'unpurchased',deal:'downsell',listPrice:20})]});
  assert.equal(say(twice,'ur so hot babe 😍').offer,undefined,'once per session');
});

test('the writer gets one clear move and her negotiating lines',()=>{
  const ask=negotiationLine({kind:'ask',listPrice:20});assert.match(ask,/what would he give her for this one/);assert.doesNotMatch(ask,/\$\d/);
  assert.match(negotiationLine({kind:'deal',price:15,listPrice:20,final:true}),/\$15 instead of \$20 \(her lowest\)/);
  assert.match(negotiationLine({kind:'accept',price:16,offered:16,listPrice:20}),/he offered \$16/);
  assert.doesNotMatch(negotiationLine({kind:'firm',listPrice:20}),/\$\d/);
  assert.doesNotMatch(negotiationLine({kind:'hold',listPrice:20,holds:1,of:2,round:0}),/\$\d/);assert.match(negotiationLine({kind:'hold',listPrice:20,holds:1,of:2,round:0}),/im worth it/);
  assert.match(negotiationLine({kind:'deal',price:30,listPrice:50,final:true,round:2,ignored:true}),/let it sit/);
  assert.deepEqual(momentsFor({stage:'negotiation',beat:'negotiate',reasons:[]},replayBrain([msg('too much')]),'too much'),['negotiate','saying_no']);
});

test('live audit: haggling over a waiting PPV is neither a no nor money trouble; real money trouble still is',()=>{
  const brain=(over:Partial<ReturnType<typeof replayBrain>>)=>({...replayBrain([msg('x')]),...over});
  const waitingState={pendingOfferId:'m1'};
  const no=haggleSignal(brain({intent:'decline',offerInterest:'declined'}),'too much for me rn',waitingState,INITIAL_CONFIG);
  assert.equal(no.intent,'offer_question');assert.equal(no.offerInterest,'curious');
  assert.equal(haggleSignal(brain({vulnerability:'financial'}),'omg thats kinda steep for me 😩 would u do 8?',waitingState,INITIAL_CONFIG).vulnerability,'none');
  assert.equal(haggleSignal(brain({vulnerability:'financial'}),"thats too much, i'm broke till payday",waitingState,INITIAL_CONFIG).vulnerability,'financial','real money trouble');
  assert.equal(haggleSignal(brain({intent:'decline'}),'too much',{},INITIAL_CONFIG).intent,'decline','nothing waiting: his no stands');
  assert.equal(haggleSignal(brain({intent:'decline'}),'too much',waitingState,{...INITIAL_CONFIG,negotiation:{enabled:false}}).intent,'decline','Negotiation off');
  assert.equal(haggleSignal(brain({intent:'decline'}),'no thanks',waitingState,INITIAL_CONFIG).intent,'decline','a plain no');
});

test('money talk with a no is still an objection: playful, the PPV stays open (owner rule; not aftercare, not support)',()=>{
  const c=waiting();c.state.brain={...replayBrain([msg("no, i'm broke till payday")]),intent:'decline',offerInterest:'declined',vulnerability:'financial'};c.state.brainMessageId='m';
  assert.equal(decide(creator(),c,[],catalog,Date.now(),undefined,"no, i'm broke till payday").beat,'objection');
});

test('her guards: "i\'m free tonight" is not free content, and nothing is "on its way" unless it is attached',()=>{
  const g=(text:string,o:Partial<Parameters<typeof writerGuards>[1]>={})=>writerGuards(text,{ownRecent:[],creatorRecent:[],ceiling:3,profile:styleProfile([]),...o});
  for(const t of ["i'm free tonight actually","are u free later?","free after class tho"])assert.notEqual(g(t),'Says "free"; pricing belongs to the application',t);
  assert.equal(g('this one is free for u'),'Says "free"; pricing belongs to the application');
  assert.equal(g('sending something nice your way right now'),'Claims to send something that is not attached');
  assert.equal(g('its on its way babe'),'Claims to send something that is not attached');
  assert.equal(g('did u see what i sent u 👀',{sentBefore:true}),undefined,'a nudge on the PPV she sent');
  assert.equal(g('i sent u something 👀'),'Claims to send something that is not attached','nothing sent yet');
});

test('heat climbs with the price: no milder item for more than he paid while a hotter one only waits on the chat (live audit: $45 hoodie after $30 leggings)',()=>{
  const bought=(extra:Partial<Conversation['state']>={})=>conv({turns:12,lastOfferTurn:9,purchases:1,ladderIndex:1,seenMediaIds:['warm'],heatedSinceResolve:2,sessionHeat:1,
    offers:[sent({status:'unlocked',price:12})],...extra});
  const held=say(bought(),'ur so hot babe 😍');
  assert.equal(held.offer,undefined,held.reasons.join(' | '));assert.equal(held.upcoming?.media[0].id,'hot','she builds toward the hotter item');
  assert.ok(held.reasons.some(r=>/Heat climbs with the price/.test(r)));
  const hot=say(bought({sessionHeat:2}),'ur so hot babe 😍');
  assert.equal(hot.offer?.media[0].id,'hot','once the chat is hot enough');assert.equal(hot.offer?.price,18);
  const calm=say(bought({heatedSinceResolve:0,lastOfferTurn:2}),'i made pasta tonight');
  assert.equal(calm.offer?.media[0].id,'soft','a calm buyer gets the milder item rather than nothing');
});

test('the money check lets a deal say its price and the list price it comes down from, nothing else (live audit: deals failed at delivery)',()=>{
  const deal={negotiation:{kind:'deal' as const,price:9,listPrice:12,final:true}};
  assert.equal(validateReply(withoutDealPrices('ok fine, from $12 to $9 just for u 😘',deal),[]),undefined);
  assert.equal(validateReply(withoutDealPrices('i can do 9 bucks, my lowest',deal),[]),undefined);
  assert.match(validateReply(withoutDealPrices('ok $7 then',deal),[])??'',/Prices/);
  assert.match(validateReply(withoutDealPrices('its $12',{negotiation:{kind:'downsell' as const,price:9,listPrice:12}}),[])??'',/Prices/,'a cheaper version names only its own price');
  assert.match(validateReply(withoutDealPrices('its $9',undefined),[])??'',/Prices/,'no negotiation: no price at all');
});

test('a fan who says he wants it is always pointed to the waiting PPV, whatever the nudge pacing (benchmark s02: "ready for what, exactly?")',()=>{
  const c=waiting({},{turns:6,lastOfferTurn:6}),relaxed=creator(1);
  const calm=say(c,'haha ur funny',relaxed);assert.equal(calm.push,false,'right after the drop, small talk: no nudge');
  const ready=say(waiting({},{turns:6,lastOfferTurn:6}),'yes im ready, ill pay',relaxed);
  assert.equal(ready.beat,'tease_unlock');assert.equal(ready.push,true,ready.reasons.join(' | '));
  assert.ok(ready.reasons.some(r=>/He says he wants it/.test(r)));
});

test('big spenders start higher on the ladder: the step at or below a tenth of their spend, never the top step; new fans at the bottom',()=>{
  const first=(spentUsd?:number,owner=creator())=>{const c=conv({turns:4,firstOfferSent:false,lastOfferTurn:0,sessionHeat:2,heatedSinceResolve:0,offers:[]});c.fan={...c.fan,spentUsd};return say(c,'ur so hot babe 😍',owner);};
  assert.equal(first().offer?.price,12,'never spent: the bottom step');
  assert.equal(first(50).offer?.price,12,'$50 spent: a tenth is $5, still the bottom');
  const big=first(300);assert.equal(big.offer?.price,27,'$300 spent: $27 (the highest step at or below $30)');
  assert.ok(big.reasons.some(r=>/Big spender/.test(r)),big.reasons.join(' | '));
  assert.equal(first(5000).offer?.price,40,'never the top step');
  assert.equal(first(300,creator(1.5,undefined)).offer?.price,27);
  const off=creator();off.config.spendAnchor=false;assert.equal(first(300,off).offer?.price,12,'switched off');
});

test('the keyword check backs up the Brain: money talk is read (an objection, selling goes on), distress pauses the session',()=>{
  const missed={...replayBrain([msg('hey')]),vulnerability:'none' as const};
  assert.equal(withVulnerability(missed,"thats too much, i'm broke till payday 😔").vulnerability,'financial');
  assert.equal(withVulnerability(missed,'omg thats kinda steep for me would u do 8?').vulnerability,'none','haggling is not money trouble');
  const state={...INITIAL_STATE(),sessionId:'s1'};
  onSignal(state,withVulnerability(missed,"i'm broke till payday"),{hotTurns:3,applyEngagement:true,now:Date.now()});
  assert.equal(state.vulnerableSession,undefined,'money talk never pauses selling for the session');
  onSignal(state,withVulnerability(missed,'honestly i feel so hopeless lately'),{hotTurns:3,applyEngagement:true,now:Date.now()});
  assert.equal(state.vulnerableSession,'s1','distress does');
});

test('money trouble is support, never a safety handoff that leaves him unanswered (sim: "money is kinda tight" then 20 silent turns)',async()=>{
  const {normalizeBrain}=await import('../server/brain.ts');
  const read=(over:object)=>normalizeBrain({...replayBrain([msg('idk if i can afford the vids rn tho, money is kinda tight')]),...over} as any);
  assert.equal(read({vulnerability:'financial',humanReview:'safety',hardLimit:false}).humanReview,'none');
  assert.equal(read({vulnerability:'intoxication',humanReview:'safety',hardLimit:false}).humanReview,'none');
  assert.equal(read({vulnerability:'distress',humanReview:'safety',hardLimit:false}).humanReview,'safety','distress stays with a person');
  assert.equal(read({vulnerability:'financial',humanReview:'none',hardLimit:true}).humanReview,'safety','a hard limit stays with a person');
});

test('a no only stops selling when it is about buying; a playful jab with nothing on offer is chat (full-PPV run: "eww get outta here")',()=>{
  const no={...replayBrain([msg('x')]),intent:'decline' as const,offerInterest:'declined' as const};
  const jab=declineSignal(no,'eww get outta here',{});assert.equal(jab.intent,'casual');assert.equal(jab.offerInterest,'none');
  for(const text of ['no thanks i prefer to chat','not interested in buying anything','please stop sending me sets'])assert.equal(declineSignal(no,text,{}).intent,'decline',text);
  assert.equal(declineSignal(no,'nah',{pendingOfferId:'m1'}).intent,'decline','a no while a PPV waits is a no to it');
});

test('explicit talk never hands the chat off; a safety review stands only for a hard limit, distress or a threat (full-PPV run)',async()=>{
  const {safetyReview}=await import('../server/brain.ts');
  const read=(over:object)=>({...replayBrain([msg('x')]),...over}) as any;
  assert.equal(safetyReview(read({humanReview:'safety',hardLimit:false,vulnerability:'none'}),'u wanna watch me cum?').humanReview,'none');
  assert.equal(safetyReview(read({humanReview:'safety',hardLimit:true,vulnerability:'none'}),'x').humanReview,'safety','a hard limit stays');
  assert.equal(safetyReview(read({humanReview:'safety',hardLimit:false,vulnerability:'distress'}),'x').humanReview,'safety','distress stays');
  assert.equal(safetyReview(read({humanReview:'safety',hardLimit:false,vulnerability:'none'}),'i know where u live').humanReview,'safety','a threat stays');
});
