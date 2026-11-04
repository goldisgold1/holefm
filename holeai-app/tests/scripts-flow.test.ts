// Script flow with real fans (owner rules 2026-10-11): nothing he let go is ever re-sent; a script stalls (and ends for him) only
// when he disappears for 8+ hours, and the next script rotates in; a running script finishes, even into quiet hours or past its
// time window; one script at a time; between two script steps the vault ladder drops at most one extra item; a step whose media he
// already has is skipped as done.
// Offline only: replay fixture evaluator, fictional non-explicit text.
import test from 'node:test';
import assert from 'node:assert/strict';
import {decide,eligibleCatalogPreview,ingestEngagement} from '../server/rules.ts';
import {replayBrain} from '../server/brain.ts';
import {SCRIPT_STALL_MS,SESSION_GAP_MS,normalizeState,nudgeTurns,onDelivered,onFanMessage,onMassPpv,onPurchase,onSignal,scriptCursor,scriptRemaining} from '../server/ledger.ts';
import {INITIAL_CONFIG,INITIAL_STATE,type Conversation,type Creator,type Decision,type Media,type Message,type Script} from '../shared/types.ts';

const owner:Creator={id:'flow-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',nudgeEnabled:false,pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:2,coldThreshold:3}}};
const item=(id:string,name:string):Media=>({id,name,type:'photo',approved:true,heat:1,description:`${name}, styled shoot.`});
const catalog:Media[]=[item('s1','Script set one'),item('s2','Script set two'),item('s3','Script set three'),item('v1','Garden portraits'),item('v2','Beach day'),item('v3','Cafe morning')];
const media=(id:string)=>catalog.find(m=>m.id===id)!;
const rules={timeWindow:{enabled:false,presets:[] as string[]},customDelays:{enabled:false,seconds:0},fanLists:[] as string[]};
const step=(id:string,price:number,mediaId:string):Script['templates'][number]=>({id,name:id,aiMode:true,message:'',price,media:[media(mediaId)],followUps:[],creatorTags:[]});
const script=(extra:Partial<Script>={}):Script=>({id:'funnel',accountId:owner.id,name:'Seduction funnel',description:'',active:true,aiMode:true,manualMode:false,templates:[step('t1',12,'s1'),step('t2',18,'s2'),step('t3',25,'s3')],rules,...extra});
const fan=()=>({name:'Casey',nickname:'',lists:[] as string[],timezone:'UTC',ageStatus:'verified_adult' as const,consent:'granted' as const,newSubscriber:true});
const conv=(state:Partial<Conversation['state']>={}):Conversation=>({id:'c',creatorId:owner.id,fan:fan(),state:normalizeState({...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'neutral',...state}),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:1});
const msg=(content:string):Message=>({id:'m',conversationId:'c',role:'fan',content,at:1,status:'received'});
/** One fan message read by the replay Brain, with the dashboard's nudge window (1.00x: 3 heated messages). */
const signal=(c:Conversation,text:string,now:number)=>{const out=replayBrain([msg(text)]);c.state.turns++;onSignal(c.state,out,{hotTurns:2,nudgeTurns:nudgeTurns(owner.config.aggroMult),applyEngagement:true,now});c.state.brain=out;c.state.brainMessageId='m';};
const warm=(c:Conversation,now:number)=>{signal(c,'You are so cute',now);signal(c,'Thinking about you, cutie 😏',now);};
// Warm earlier, calm right now: the only case where a script's delay still holds its next step (owner 2026-10-12: a warm signal
// never waits on it).
const warmCalm=(c:Conversation,now:number)=>{warm(c,now);signal(c,'haha ok i had a long day at work',now);};
const sent=(id:string,d:Decision,now:number):Message=>({id,conversationId:'c',role:'ai',content:'',at:now,status:'local_accepted',offer:d.offer});
const T=Date.UTC(2026,9,11,10,0,0),MIN=60_000;

test('a script step he lets go while he stays is passed, never re-sent: the script carries on with its next step',()=>{
  const s=script(),c=conv({turns:2,heatedSinceResolve:2});
  signal(c,'You are cute.',T);
  const first=decide(owner,c,[s],catalog,T);
  assert.equal(first.template?.id,'t1');assert.equal(first.offer?.scriptId,'funnel');assert.deepEqual(first.offer?.media.map(m=>m.id),['s1']);
  onDelivered(c.state,first,'step-1',T,[s]);
  // He chats on and never opens it: after the nudge window (3 heated messages at 1.00x) it goes unpurchased.
  for(const text of ['You are so cute','Miss you already 😘','Ur gorgeous babe'])signal(c,text,T+MIN);
  assert.equal(c.state.offers!.find(o=>o.messageId==='step-1')?.status,'unpurchased');
  assert.equal(c.state.progress.funnel.endedAt,undefined,'he is still here: not a stall');
  assert.deepEqual(c.state.progress.funnel.done,['t1'],'the step is behind him');
  assert.equal(scriptCursor(s,c.state.progress.funnel).pending,false,'no longer awaiting an unlock that will not come');
  assert.ok(!eligibleCatalogPreview(c,owner.config,[s],catalog,T+2*MIN).some(m=>m.id==='s1'),'the item he let go is never shown again');
  // Next session, 6 h later (under 8 active hours): the script picks up at its next step; everything sells, s1 never again.
  const later=T+SESSION_GAP_MS+10*MIN;c.state.lastFanAt=T+2*MIN;onFanMessage(c.state,later);
  assert.equal(c.state.sessionId,'s2');
  const offered:string[]=[];
  for(let i=0;i<4;i++){
    warm(c,later+i*MIN);
    const d=decide(owner,c,[s],catalog,later+i*MIN);
    if(!d.offer)break;
    offered.push(...d.offer.media.map(m=>m.id));
    onDelivered(c.state,d,`drop-${i}`,later+i*MIN,[s]);onPurchase(c.state,sent(`drop-${i}`,d,later+i*MIN),later+i*MIN,[s]);
  }
  assert.deepEqual(offered.slice(0,2),['s2','s3'],'the script carries on in order');
  assert.ok(!offered.includes('s1'),'the step he let go is never offered again');
  assert.equal(scriptCursor(s,c.state.progress.funnel).finished,true);
});

test('gone 8+ hours mid-script: the script stalls and ends for him, the next script rotates in, nothing is re-sent',()=>{
  const s=script(),next=script({id:'second',name:'Shower story',templates:[step('n1',14,'v1'),step('n2',20,'v2')]}),c=conv({turns:2,heatedSinceResolve:2});
  signal(c,'You are cute.',T);
  const first=decide(owner,c,[s,next],catalog,T);assert.equal(first.template?.id,'t1');
  onDelivered(c.state,first,'step-1',T,[s,next]);onPurchase(c.state,sent('step-1',first,T),T+MIN,[s,next]);
  c.state.lastFanAt=T+2*MIN;
  // He disappears for 8 h 10 min.
  const back=T+2*MIN+SCRIPT_STALL_MS+10*MIN;onFanMessage(c.state,back);
  assert.ok(c.state.progress.funnel.endedAt,'the script stalled and ended for him');
  assert.equal(scriptRemaining(s,c.state.progress.funnel).length,0);
  warm(c,back+MIN);
  const d=decide(owner,c,[s,next],catalog,back+MIN);
  assert.ok(d.reasons.some(r=>r.includes('Seduction funnel: stalled')),d.reasons.join(' | '));
  assert.equal(d.offer?.scriptId,'second','the next script rotates in');assert.equal(d.template?.id,'n1');
  assert.ok(eligibleCatalogPreview(c,owner.config,[s,next],catalog,back+MIN).some(m=>m.id==='s2'),'its unsent media are vault items again');
});

test('a stall is 8 hours gone on the clock; back sooner, even the next morning, the script carries on',()=>{
  const ten=Date.UTC(2026,9,11,22,0,0);
  const started=()=>conv({turns:5,firstOfferSent:true,purchases:1,seenMediaIds:['s1'],lastFanAt:ten,progress:{funnel:{index:1,lastSentAt:ten,pendingPaid:false,done:['t1'],templateId:'t1'}}});
  assert.equal(ingestEngagement(started(),'auto',ten+7*3600_000).state.progress.funnel.endedAt,undefined,'back after 7 h (5 am): the script carries on');
  assert.ok(ingestEngagement(started(),'auto',ten+SCRIPT_STALL_MS+MIN).state.progress.funnel.endedAt,'gone over 8 h: stalled, it disappears');
});

test('a late unlock after the script stalled counts as a sale, but the script stays done (owner: "it should stop")',()=>{
  const s=script(),c=conv({turns:2,heatedSinceResolve:2});
  signal(c,'You are cute.',T);
  const first=decide(owner,c,[s],catalog,T);onDelivered(c.state,first,'step-1',T,[s]);c.state.lastFanAt=T;
  onFanMessage(c.state,T+SCRIPT_STALL_MS+MIN);
  assert.equal(c.state.offers![0].status,'unpurchased');assert.ok(c.state.progress.funnel.endedAt);
  onPurchase(c.state,sent('step-1',first,T),T+SCRIPT_STALL_MS+2*MIN,[s]);
  assert.equal(c.state.purchases,1,'the sale counts');
  assert.ok(c.state.progress.funnel.endedAt,'still done');assert.equal(scriptRemaining(s,c.state.progress.funnel).length,0,'nothing more from this script');
});

test('a declined script step is passed, not a stall: the next try is a cheaper item, then the script carries on',()=>{
  const s=script(),c=conv({turns:2,heatedSinceResolve:2});
  signal(c,'You are cute.',T);
  const first=decide(owner,c,[s],catalog,T);onDelivered(c.state,first,'step-1',T,[s]);
  signal(c,'No thanks, not today.',T+MIN);
  assert.equal(c.state.offers![0].status,'declined');assert.equal(c.state.progress.funnel.endedAt,undefined);
  // He never bought: after the heated turns (he flirts again) the follow-up try is a cheaper item, never the pricier next step.
  warm(c,T+2*MIN);
  const next=decide(owner,c,[s],catalog,T+2*MIN);
  assert.equal(next.negotiation?.kind,'downsell',next.reasons.join(' | '));assert.ok((next.offer?.price??99)<12);assert.equal(next.offer?.scriptId,undefined);
  // A buyer who says no to a step: her first try is cheaper too (her chats), then the script carries on with its next step.
  const b=conv({turns:2,heatedSinceResolve:2,purchases:1});
  signal(b,'You are cute.',T);
  const step1=decide(owner,b,[s],catalog,T);onDelivered(b.state,step1,'b-1',T,[s]);
  signal(b,'No thanks, not today.',T+MIN);warm(b,T+2*MIN);
  const cheap=decide(owner,b,[s],catalog,T+2*MIN);
  assert.equal(cheap.negotiation?.kind,'downsell',cheap.reasons.join(' | '));
  onDelivered(b.state,cheap,'b-2',T+2*MIN,[s]);onPurchase(b.state,sent('b-2',cheap,T+2*MIN),T+3*MIN,[s]);warm(b,T+4*MIN);
  const d=decide(owner,b,[s],catalog,T+4*MIN);
  assert.equal(d.template?.id,'t2');assert.deepEqual(d.offer?.media.map(m=>m.id),['s2']);
});

test('a script step left open past the session end is passed and never re-offered; within 8 hours the script carries on',()=>{
  const s=script(),c=conv({turns:2,heatedSinceResolve:2});
  signal(c,'You are cute.',T);
  const first=decide(owner,c,[s],catalog,T);onDelivered(c.state,first,'step-1',T,[s]);
  c.state.lastFanAt=T;onFanMessage(c.state,T+SESSION_GAP_MS+MIN);
  assert.equal(c.state.offers![0].status,'unpurchased');assert.equal(c.state.progress.funnel.endedAt,undefined);
  warm(c,T+SESSION_GAP_MS+2*MIN);
  const d=decide(owner,c,[s],catalog,T+SESSION_GAP_MS+2*MIN);
  assert.deepEqual(d.offer?.media.map(m=>m.id),['s2']);assert.equal(d.offer?.scriptId,'funnel');assert.equal(d.template?.id,'t2');
});

test('one script at a time: while his script waits on its delay, the next script waits its turn',()=>{
  const s=script({templates:[step('t1',12,'s1'),step('t2',18,'s2')],rules:{...rules,customDelays:{enabled:true,seconds:3600}}});
  const next=script({id:'second',name:'Shower story',templates:[step('n1',14,'v2'),step('n2',20,'v3')]}),c=conv({turns:2,heatedSinceResolve:2});
  signal(c,'You are cute.',T);
  const first=decide(owner,c,[s,next],catalog,T);onDelivered(c.state,first,'step-1',T,[s,next]);onPurchase(c.state,sent('step-1',first,T),T+MIN,[s,next]);
  warmCalm(c,T+2*MIN);
  const d=decide(owner,c,[s,next],catalog,T+2*MIN);
  assert.ok(d.reasons.some(r=>r.includes('Shower story: waits its turn: he is in Seduction funnel')),d.reasons.join(' | '));
  assert.notEqual(d.offer?.scriptId,'second');
});

test('during a script delay: a warm moment gets the script step itself (a warm fan never waits on the delay, owner 2026-10-12); a calm moment waits; the step lands once due',()=>{
  const s=script({templates:[step('t1',12,'s1'),step('t2',18,'s2'),step('t3',25,'s3')],rules:{...rules,customDelays:{enabled:true,seconds:3600}}}),c=conv({turns:2,heatedSinceResolve:2});
  signal(c,'You are cute.',T);
  const first=decide(owner,c,[s],catalog,T);assert.equal(first.template?.id,'t1');
  onDelivered(c.state,first,'step-1',T,[s]);onPurchase(c.state,sent('step-1',first,T),T+MIN,[s]);
  // Calm right now: the delay holds the next step, and the ladder does not sell its media meanwhile.
  warmCalm(c,T+2*MIN);
  const calm=decide(owner,c,[s],catalog,T+2*MIN);
  assert.ok(calm.reasons.some(r=>r.includes('custom delay not elapsed')),calm.reasons.join(' | '));
  assert.ok(!calm.offer?.media.some(m=>m.id==='s2'),'never the script step media out of order');
  // Warm: the script step itself, without waiting out the hour.
  warm(c,T+4*MIN);
  const hot=decide(owner,c,[s],catalog,T+4*MIN);
  assert.equal(hot.template?.id,'t2',hot.reasons.join(' | '));assert.equal(hot.offer?.price,18);assert.deepEqual(hot.offer?.media.map(m=>m.id),['s2']);
  assert.ok(hot.reasons.some(r=>/does not wait on the 60-min delay/.test(r)));
});

test('a script time window only gates its start: the script he is in finishes outside it, a new one waits for its window',()=>{
  const s=script({templates:[step('t1',12,'s1'),step('t2',18,'s2')],rules:{...rules,timeWindow:{enabled:true,presets:['mornings']}}});
  const afternoon=Date.UTC(2026,9,11,15,0,0),bought={id:'o1',messageId:'step-1',source:'script' as const,scriptId:'funnel',templateId:'t1',mediaIds:['s1'],price:12,status:'unlocked' as const,sessionId:'s1',sentAt:afternoon-4*3600_000,heatedTurns:0};
  const running=conv({turns:8,firstOfferSent:true,purchases:1,lastOfferTurn:4,seenMediaIds:['s1'],offers:[bought],progress:{funnel:{index:1,lastSentAt:afternoon-4*3600_000,pendingPaid:false,done:['t1'],templateId:'t1'}}});
  warm(running,afternoon);
  const d=decide(owner,running,[s],catalog,afternoon);
  assert.equal(d.template?.id,'t2','the running script finishes outside its morning window');assert.equal(d.offer?.scriptId,'funnel');
  assert.ok(!d.reasons.some(r=>r.includes('outside fan-local hours')),d.reasons.join(' | '));
  const fresh=conv({turns:8,firstOfferSent:true,purchases:1,lastOfferTurn:4});warm(fresh,afternoon);
  const notYet=decide(owner,fresh,[s],catalog,afternoon);
  assert.ok(notYet.reasons.some(r=>r.includes('outside fan-local hours')),notYet.reasons.join(' | '));assert.notEqual(notYet.offer?.scriptId,'funnel');
  assert.equal(decide(owner,fresh,[s],catalog,Date.UTC(2026,9,12,9,0,0)).template?.id,'t1','in its window it starts');
});

test('a step whose media he already has (bought via a mass message, or seen) is skipped as done and the next step follows',()=>{
  const s=script(),c=conv({turns:2,heatedSinceResolve:2});
  signal(c,'You are cute.',T);
  const first=decide(owner,c,[s],catalog,T);onDelivered(c.state,first,'step-1',T,[s]);onPurchase(c.state,sent('step-1',first,T),T+MIN,[s]);
  // Her mass message carried the second step's set and he bought it.
  onMassPpv(c.state,'mass-1',{price:15,mediaIds:['s2']},T+2*MIN);
  onPurchase(c.state,{id:'mass-1',conversationId:'c',role:'human',content:'',at:T+2*MIN,status:'sent',offer:{price:15,media:[media('s2')],origin:'mass'}},T+3*MIN,[s]);
  warm(c,T+4*MIN);
  const d=decide(owner,c,[s],catalog,T+4*MIN);
  assert.ok(d.reasons.some(r=>r.includes('t2: he already has its media: skipped as done')),d.reasons.join(' | '));
  assert.ok(!d.reasons.some(r=>r.includes('media is disallowed or already sent')));
  assert.equal(d.template?.id,'t3');assert.equal(d.offer?.scriptId,'funnel');assert.equal(d.offer?.price,25);assert.equal(d.offer?.stepIndex,2);assert.deepEqual(d.offer?.media.map(m=>m.id),['s3']);
  onDelivered(c.state,d,'step-3',T+4*MIN,[s]);
  assert.deepEqual(c.state.progress.funnel.done,['t1','t2'],'the skipped step is stored as done');
  onPurchase(c.state,sent('step-3',d,T+4*MIN),T+5*MIN,[s]);
  assert.equal(scriptCursor(s,c.state.progress.funnel).finished,true);
  // Seen only (a mass message he never bought): the same, the step is not stuck.
  const seen=conv({turns:8,firstOfferSent:true,purchases:1,seenMediaIds:['s1','s2'],progress:{funnel:{index:1,lastSentAt:T,pendingPaid:false,done:['t1'],templateId:'t1'}}});
  warm(seen,T+10*MIN);
  assert.equal(decide(owner,seen,[s],catalog,T+10*MIN).template?.id,'t3');
});

test('a negotiated deal on a script step stays that step: bought, the script moves on; let go, the step is passed',()=>{
  const s=script(),haggler:Creator={...owner,config:{...owner.config,aggroMult:1.5}};
  const c=conv({turns:6,firstOfferSent:true,lastOfferTurn:5,sessionHeat:2,pendingOfferId:'step-1',seenMediaIds:['s1'],
    offers:[{id:'o1',messageId:'step-1',source:'script',scriptId:'funnel',templateId:'t1',mediaIds:['s1'],price:12,status:'sent',sessionId:'s1',sentAt:T,heatedTurns:0}],
    progress:{funnel:{index:0,lastSentAt:T,pendingPaid:true,pendingTemplateId:'t1',templateId:'t1',done:[]}}});
  c.state.brain=replayBrain([msg('can u do $10?')]);c.state.brainMessageId='m';c.state.lastEngagement='warm';
  const deal=decide(haggler,c,[s],catalog,T+MIN,undefined,'can u do $10?');
  assert.equal(deal.negotiation?.kind,'accept','$10 is at or above her lowest $9 for the $12 step');assert.equal(deal.offer?.price,10);
  assert.equal(deal.offer?.scriptId,'funnel');assert.equal(deal.offer?.templateId,'t1');
  onDelivered(c.state,deal,'deal-1',T+MIN,[s]);
  assert.equal(c.state.progress.funnel.endedAt,undefined,'the deal replacing the step is not a stall');
  const ignored=structuredClone(c);
  onPurchase(c.state,sent('deal-1',deal,T+MIN),T+2*MIN,[s]);
  assert.equal(scriptCursor(s,c.state.progress.funnel).template?.id,'t2');assert.equal(scriptCursor(s,c.state.progress.funnel).pending,false);
  for(const text of ['You are so cute','Miss you already 😘','Ur gorgeous babe'])signal(ignored,text,T+3*MIN);
  assert.equal(ignored.state.offers!.find(o=>o.messageId==='deal-1')?.status,'unpurchased');assert.equal(ignored.state.progress.funnel.endedAt,undefined);
  assert.equal(scriptCursor(s,ignored.state.progress.funnel).template?.id,'t2','the script carries on; the deal item is never re-sent');
});

test('sold out is sold out: items held by a script for another fan list do not keep him "ready for an offer"',()=>{
  const s=script(),vip=script({id:'vip',name:'Whale run',templates:[step('w1',35,'v1')],rules:{...rules,fanLists:['whales']}});
  const c=conv({turns:30,firstOfferSent:true,purchases:5,lastOfferTurn:20,ladderIndex:2,seenMediaIds:['s1','s2','s3','v2','v3'],
    progress:{funnel:{index:3,lastSentAt:T,pendingPaid:false,done:['t1','t2','t3'],templateId:'t3'}}});
  warm(c,T+MIN);
  const d=decide(owner,c,[s,vip],catalog,T+MIN);
  assert.equal(d.offer,undefined);
  assert.ok(d.reasons.some(r=>r.startsWith('Nothing left to sell this fan')),d.reasons.join(' | '));
  const whale=conv({...c.state,progress:c.state.progress});whale.fan.lists=['whales'];warm(whale,T+MIN);
  assert.ok(!decide(owner,whale,[s,vip],catalog,T+MIN).reasons.some(r=>r.startsWith('Nothing left to sell this fan')),'on the list, the item is still his');
});
