// The conversation ledger: every change to a conversation's funnel state goes through these functions.
// They mutate the state object they are given and never call models, the store or the network.
import {randomUUID} from 'node:crypto';
import type {BrainOutput,Decision,Engagement,FunnelState,Message,OfferRecord,Script,ScriptProgress} from '../shared/types.ts';
import {freeStep} from '../shared/types.ts';
import {ABUSE,PAYMENT_PROBLEM} from './scenarios.ts';
import {itemWords} from '../shared/pairs.ts';
/** His taste, latest first: what he asked to see and what he unlocked (at most 30 words). */
function addTaste(state:FunnelState,words:Iterable<string>){state.taste=[...new Set([...[...words].map(w=>w.toLowerCase()).filter(w=>w.length>2),...(state.taste??[])])].slice(0,30);}

/** A fan message after this much silence starts a new session (cooldown). Engine constant, not a dashboard setting. */
export const SESSION_GAP_MS = 6*3600_000;
/** Owner rule 2026-10-11: a script stalls when he disappears for more than 8 hours. It ends for him (nothing from it is re-sent)
 *  and the next script rotates in. While he stays, a running script finishes, even into quiet hours or past its time window. */
export const SCRIPT_STALL_MS = 8*3600_000;
/** Fan messages a locked offer is nudged for; after that she just chats and the offer stays open (benchmark s11). Engine constant. */
export const NUDGE_TURNS = 5;
const dialValue=(aggroMult=1)=>Math.min(2.5,Math.max(1,aggroMult));
/** Sales pressure stretches that window smoothly over the dashboard dial: 3 fan messages at 1.00×, 5 around 1.40×, 9 at 2.50×. */
export function nudgeTurns(aggroMult=1){return 3+Math.round(6*(dialValue(aggroMult)-1)/1.5);}
/** Share of her messages that push toward the sale: 20% at 1.00× rising evenly to every message at 2.50×; every 0.05 step counts. */
export function pushShare(aggroMult=1){return 0.2+0.8*(dialValue(aggroMult)-1)/1.5;}
/**
 * How long past the Funnel pacing numbers she waits for a fan who is not heated (no flirting, no buying interest) before
 * offering anyway: twice the number at 1.00×, the number itself at 2.50× (she stops waiting for the perfect moment).
 */
export function patience(aggroMult=1){return 2-(dialValue(aggroMult)-1)/1.5;}
/** From 2.00× a PPV he let go unpurchased gets one more try in the same session (a different item, same price). */
export function secondTry(aggroMult=1){return dialValue(aggroMult)>=2;}
/** Whether her k-th message (1-based) in the current stretch pushes: pushes are spread evenly, the first one comes at once. */
export function pushesAt(aggroMult:number|undefined,k:number){const s=pushShare(aggroMult);return k>0&&Math.ceil(k*s-1e-9)>Math.ceil((k-1)*s-1e-9);}

export function newSessionId(n:number){return `s${n}`;}

/** Fill V3 fields on rows written before them, so every reader sees one shape. */
export function normalizeState(state:FunnelState,findMessage?:(id:string)=>Message|undefined):FunnelState {
  state.offers ??= [];
  state.heat ??= 0;
  state.sessionHeat ??= 0;
  state.heatedSinceResolve ??= 0;
  state.unanswered ??= 0;
  state.aiMessages ??= 0;
  state.sessionNumber ??= 1;
  state.sessionId ??= newSessionId(state.sessionNumber);
  state.seenMediaIds ??= [];
  state.progress ??= {};
  if(state.pendingOfferId&&!state.offers.some(o=>o.messageId===state.pendingOfferId)){
    const offer=findMessage?.(state.pendingOfferId)?.offer;
    state.offers.push({
      id:randomUUID(),messageId:state.pendingOfferId,
      source:offer?.scriptId?'script':offer?.origin==='requested_content'?'requested':'ladder',
      scriptId:offer?.scriptId,templateId:offer?.templateId,ladderIndex:offer?.ladderIndex,
      mediaIds:offer?.media.map(m=>m.id)??[],price:offer?.price??0,status:'sent',sessionId:state.sessionId,sentAt:0,heatedTurns:0
    });
  }
  return state;
}

export function pendingOffer(state:FunnelState):OfferRecord|undefined {
  return state.pendingOfferId?state.offers?.find(o=>o.messageId===state.pendingOfferId&&o.status==='sent'):undefined;
}

/** Template-id cursor. Legacy rows (index only) are read as "templates before index are done". */
export function scriptCursor(script:Script,progress?:ScriptProgress):{template?:(typeof script.templates)[number];index:number;pending:boolean;finished:boolean;done:Set<string>} {
  const templates=script.templates;
  const legacyDone=progress&&!progress.done?templates.slice(0,Math.min(progress.index,templates.length)).map(t=>t.id):[];
  const done=new Set(progress?.done??legacyDone);
  const pendingId=progress?.pendingTemplateId??(progress&&!progress.done&&progress.pendingPaid?templates[progress.index]?.id:undefined);
  if(pendingId){
    const index=templates.findIndex(t=>t.id===pendingId);
    if(index>=0)return {template:templates[index],index,pending:true,finished:false,done};
  }
  let last=-1;
  templates.forEach((t,i)=>{if(done.has(t.id))last=i;});
  for(let i=last+1;i<templates.length;i++)if(!done.has(templates[i].id))return {template:templates[i],index:i,pending:false,finished:false,done};
  return {index:templates.length,pending:false,finished:true,done};
}

/**
 * The steps a script can still send this fan: from its cursor on, none once it ended for him. A step before the cursor that
 * was never sent (inserted later, or passed by a requested step) is out of reach, so its media is no longer the script's.
 */
export function scriptRemaining(script:Script,progress?:ScriptProgress){
  if(progress?.endedAt)return [];
  const cursor=scriptCursor(script,progress);return script.templates.slice(cursor.index).filter(t=>!cursor.done.has(t.id));
}
/** A step whose media he already has (bought, or seen in a mass message or another drop): the policy skips it as done. */
export const hasStepMedia=(template:Script['templates'][number],seen:string[])=>template.media.length>0&&template.media.every(m=>seen.includes(m.id));
/** A stalled script ends for him (owner rule 2026-10-11): nothing more is sent from it ("the guy will know it's a refill"). */
function endScript(state:FunnelState,scriptId:string,now:number){
  const p=state.progress[scriptId]??={index:0,lastSentAt:0,pendingPaid:false};
  p.pendingTemplateId=undefined;p.pendingPaid=false;p.endedAt??=now;
}

function writeProgress(state:FunnelState,script:Script,done:Set<string>,patch:Partial<ScriptProgress>){
  const prior=state.progress[script.id]??{index:0,lastSentAt:0,pendingPaid:false};
  const next:ScriptProgress={...prior,...patch,done:[...done]};
  next.index=scriptCursor(script,next).index;
  state.progress[script.id]=next;
}

/** Engagement label (operator or model): warm builds heat, cold builds the quiet streak, neutral clears quiet. */
export function applyEngagement(state:FunnelState,label:Engagement|'auto'){
  if(label==='warm'){state.hot++;state.cold=0;}
  else if(label==='cold'){state.cold++;state.hot=0;}
  else if(label==='neutral'){state.cold=0;}
}

/** A distinct inbound fan event. Starts a new session after a long gap; any open offer from the old session goes unpurchased. */
export function onFanMessage(state:FunnelState,now:number){
  normalizeState(state);
  // A turn is his messages until she answers, like her chats (owner 2026-10-12: "make it count turns, not messages"; her data:
  // 1.56 messages a turn, 34% of turns are 2+ messages). Counting every message ran all pacing about 1.5× fast.
  const newTurn=!state.lastFanAt||now-state.lastFanAt>SESSION_GAP_MS||!!state.replied||(state.unanswered??0)>0;
  // Owner rule 2026-10-11: "the stalled rule is that dude disappears for more than 8 hours". A script he was in ends for him;
  // the next one rotates in. Within those 8 hours he picks it up where he left it.
  if(state.lastFanAt&&now-state.lastFanAt>SCRIPT_STALL_MS)
    for(const [id,p] of Object.entries(state.progress))if(!p.endedAt&&(p.lastSentAt||p.done?.length))endScript(state,id,now);
  if(state.lastFanAt&&now-state.lastFanAt>SESSION_GAP_MS){
    for(const offer of state.offers!)if(offer.status==='sent'){offer.status='unpurchased';offer.resolvedAt=now;offer.resolvedTurn=state.turns;passStep(state,offer);}
    // A session that ended with a PPV let go and nothing bought (owner rule 2026-10-11: the Director's cold whale and dead fan).
    const ended=state.offers!.filter(o=>o.sessionId===state.sessionId&&o.source!=='mass');
    if(ended.some(o=>o.status==='unlocked'))state.noBuySessions=0;else if(ended.length)state.noBuySessions=(state.noBuySessions??0)+1;
    state.sessionTurn0=state.turns;
    state.pendingOfferId=undefined;
    for(const p of Object.values(state.progress))if(p.pendingTemplateId||p.pendingPaid){p.pendingTemplateId=undefined;p.pendingPaid=false;}
    state.sessionNumber=(state.sessionNumber??1)+1;
    state.sessionId=newSessionId(state.sessionNumber);
    state.sessionHeat=0;
    state.heatedSinceResolve=0;
  }
  if(newTurn)state.turns++;
  state.unanswered=0;state.replied=false;
  state.lastFanAt=now;
  state.brain=undefined;state.brainMessageId=undefined;state.lastOfferInterest='unknown';
}

/** What his words start for the session (owner 2026-10-11, server/scenarios.ts): a payment problem pauses selling; rudeness counts. */
export function onFanText(state:FunnelState,text:string){
  normalizeState(state);
  if(PAYMENT_PROBLEM.test(text))state.paymentIssueSession=state.sessionId;
  if(ABUSE.test(text))state.abuse={session:state.sessionId!,count:state.abuse?.session===state.sessionId?(state.abuse?.count??0)+1:1};
}

/** He tipped (owner 2026-10-11: a tip counts as buying): spend, and the not-buying count and quiet stretch start again. */
export function onTip(state:FunnelState,amountUsd:number,now:number){
  normalizeState(state);
  state.tipUsd=(state.tipUsd??0)+Math.max(0,amountUsd);state.lastTipAt=now;
  if(state.windDownSession===state.sessionId)state.windDownSession=undefined;
  state.noBuySessions=0;
}

/** Apply one Brain evaluation of the latest fan message (exactly once per message). */
/** nudgeTurns: the aggressiveness window; a locked offer stays open (and nudged) at least that long before it goes unpurchased. */
export function onSignal(state:FunnelState,output:BrainOutput,opts:{hotTurns:number;nudgeTurns?:number;applyEngagement:boolean;now:number}){
  normalizeState(state);
  // An operator label on this message stays authoritative; the Brain fills the engagement only when none was given.
  if(opts.applyEngagement){applyEngagement(state,output.engagement);state.lastEngagement=output.engagement;}
  state.lastOfferInterest=output.offerInterest;
  state.vulnerability=output.vulnerability;
  if(output.requestedContent?.terms?.length)addTaste(state,output.requestedContent.terms.flatMap(t=>t.split(/\s+/)));
  // Distress or intoxication pauses selling for the session; money talk is an objection (owner rule) and never does.
  if(output.vulnerability!=='none'&&output.vulnerability!=='financial')state.vulnerableSession=state.sessionId;
  state.heat=output.heat;
  state.sessionHeat=Math.max(state.sessionHeat??0,output.heat);
  const open=pendingOffer(state);
  if(output.certainty==='clear'&&['curious','ready'].includes(output.offerInterest)&&!open)state.interestTurns=(state.interestTurns??0)+1;
  const declined=output.offerInterest==='declined'||output.intent==='decline';
  if(declined){
    state.interestTurns=0;
    state.declinedSession=state.sessionId;
    if(open)resolveOffer(state,open,'declined',opts.now);
    return;
  }
  if(output.heat>=1){
    state.heatedSinceResolve=(state.heatedSinceResolve??0)+1;
    if(open)open.heatedTurns++;
  }
  // Ignored past the nudges is let go, for a calm fan too (owner rule 2026-10-11: "ignored past the nudges, or declined"; the
  // script then carries on with its next step). It used to need his flirty turns only, so a calm fan's PPV stayed locked for the
  // whole visit and blocked his script (rule scan 2026-10-12). It stays in the chat; he can still open it.
  if(open&&(open.heatedTurns>=Math.max(opts.hotTurns,opts.nudgeTurns??0)||state.turns-Math.max(state.lastOfferTurn??state.turns,open.heldTurn??0)>Math.max(opts.hotTurns,opts.nudgeTurns??0))){
    resolveOffer(state,open,'unpurchased',opts.now);
    state.unpurchasedSession=state.sessionId;
  }
}

function resolveOffer(state:FunnelState,offer:OfferRecord,status:'declined'|'unpurchased',now:number){
  offer.status=status;offer.resolvedAt=now;offer.resolvedTurn=state.turns;
  if(state.pendingOfferId===offer.messageId)state.pendingOfferId=undefined;
  passStep(state,offer);
  state.heatedSinceResolve=0;
}
/**
 * A script step he let go (unpurchased or declined) is behind him and never re-sent ("the guy will know it's a refill"); while he
 * stays, the script carries on with its next step. Only disappearing for 8+ hours ends a script (owner rule 2026-10-11).
 */
function passStep(state:FunnelState,offer:OfferRecord){
  const p=offer.scriptId?state.progress[offer.scriptId]:undefined;
  if(!p||!offer.templateId)return;
  if(p.pendingTemplateId===offer.templateId){p.pendingTemplateId=undefined;p.pendingPaid=false;}
  if(!p.endedAt)p.done=[...new Set([...(p.done??[]),offer.templateId])];
}

/** A PPV he let go is never offered to him again, a script step or not (owner rule 2026-10-11: "the guy will know it's a refill";
 *  "it should stop"). Negotiation's cheaper version is a different item, so it is unaffected. */
export function reofferableMedia(_state:FunnelState):Set<string> {
  return new Set();
}

/** A reply (or fixed step) was accepted for delivery. */
export function onDelivered(state:FunnelState,decision:Decision,messageId:string,now:number,scripts:Script[]){
  normalizeState(state);
  state.aiMessages=(state.aiMessages??0)+1;
  state.unanswered=(state.unanswered??0)+1;state.replied=true;
  state.stage=decision.stage;
  if(decision.voiceNote)state.lastVoiceTurn=state.turns;
  if(decision.windDown)state.windDownSession=state.sessionId;
  // Only a free teaser that went out with its item (a drop deferred by the caption checks went out without it: launch QA 2026-10-12).
  if(decision.freebie&&decision.offer?.media.length)state.freebie={mediaId:decision.offer?.media[0]?.id,turn:state.turns,leadsTo:decision.freebie.leadsTo,...(decision.freebie.scriptId?{scriptId:decision.freebie.scriptId}:{})};
  if(decision.followup)return;
  state.payoffDue=false;
  if(decision.displacedScriptId&&decision.offer?.origin==='requested_content'){
    const script=scripts.find(s=>s.id===decision.displacedScriptId),progress=script?state.progress[script.id]:undefined;
    const opener=script?.templates[0];
    if(script&&opener&&freeStep(opener)&&(!progress||(!progress.lastSentAt&&!progress.pendingPaid&&!progress.pendingTemplateId&&!(progress.done?.length)))){
      writeProgress(state,script,new Set([opener.id]),{lastSentAt:0,pendingPaid:false});
    }
  }
  if(decision.script&&decision.template){
    const script=scripts.find(s=>s.id===decision.script!.id)??decision.script,cursor=scriptCursor(script,state.progress[script.id]);
    // Steps the policy skipped because he already had their media are done (owner rule 2026-10-11): the cursor moves on.
    const at=script.templates.findIndex(t=>t.id===decision.template!.id);
    if(!cursor.pending&&at>cursor.index)for(const t of script.templates.slice(cursor.index,at))if(hasStepMedia(t,state.seenMediaIds))cursor.done.add(t.id);
    if(decision.template.price>0)writeProgress(state,script,cursor.done,{templateId:decision.template.id,pendingTemplateId:decision.template.id,pendingPaid:true,lastSentAt:now});
    else{cursor.done.add(decision.template.id);writeProgress(state,script,cursor.done,{templateId:decision.template.id,pendingTemplateId:undefined,pendingPaid:false,lastSentAt:now});}
  }
  // Negotiation: asking his price is remembered on the waiting PPV; a firm no ends haggling on it.
  const waiting=state.offers!.find(o=>o.messageId===state.pendingOfferId&&o.status==='sent');
  if(waiting&&decision.negotiation?.kind==='ask')waiting.askedPrice=true;
  // Her playful holds on a PPV he haggles over (owner flow 2026-10-12): after enough of them she gives in (server/rules.ts).
  if(waiting&&decision.negotiation?.kind==='hold'){waiting.haggled=true;waiting.holds=(waiting.holds??0)+1;waiting.heldTurn=state.turns;waiting.heatedTurns=0;}
  const offer=decision.offer;
  if(offer){
    state.seenMediaIds=[...new Set([...state.seenMediaIds,...offer.media.map(m=>m.id)])];
    if(offer.price>0){
      // A deal replaces the PPV he was waiting on: that one is closed (it stays unlockable on the platform).
      const replaced=offer.replaces?state.offers!.find(o=>o.messageId===offer.replaces):undefined;
      if(replaced&&replaced.status==='sent'){replaced.status='unpurchased';replaced.resolvedAt=now;replaced.replaced=true;}
      state.offers!.push({
        id:randomUUID(),messageId,source:offer.scriptId?'script':offer.origin==='requested_content'?'requested':'ladder',
        scriptId:offer.scriptId,templateId:offer.templateId,ladderIndex:offer.ladderIndex,mediaIds:offer.media.map(m=>m.id),
        price:offer.price,status:'sent',sessionId:state.sessionId!,sentAt:now,heatedTurns:0,
        ...(offer.origin==='negotiation'||offer.origin==='downsell'?{deal:offer.origin,listPrice:offer.listPrice,round:(replaced?.deal==='negotiation'?(replaced.round??1):0)+1,askedPrice:replaced?.askedPrice,...(offer.hisPrice!==undefined?{hisPrice:offer.hisPrice}:{})}:{})
      });
      state.firstOfferSent=true;state.pendingOfferId=messageId;state.lastOfferTurn=state.turns;
      state.hot=0;state.interestTurns=0;state.heatedSinceResolve=0;
    }
  }
  if(decision.ladderChatIndex!==undefined)state.ladderIndex=decision.ladderChatIndex+1;
  if(decision.vipMention)state.vipMentionSession=state.sessionId;
}

/**
 * A PPV that reached him in one of her mass messages: the funnel knows it like one of her own (Stacked mass messages).
 * It is the waiting PPV when nothing else waits (she nudges it, sells nothing on top of it), its payment is matched like
 * hers, and his purchase gets her thank-you. It never moves the ladder; anchoring still reads its price.
 */
export function onMassPpv(state:FunnelState,messageId:string,ppv:{price:number;mediaIds:string[];externalId?:string;unitAmountGross?:number;currency?:string},now:number){
  normalizeState(state);
  if(state.offers!.some(o=>o.messageId===messageId))return;
  state.replied=true;
  state.offers!.push({id:randomUUID(),messageId,source:'mass',mediaIds:ppv.mediaIds,price:ppv.price,status:'sent',sessionId:state.sessionId!,sentAt:now,heatedTurns:0,
    externalId:ppv.externalId,unitAmountGross:ppv.unitAmountGross,currency:ppv.currency});
  state.seenMediaIds=[...new Set([...state.seenMediaIds,...ppv.mediaIds])];
  if(!state.pendingOfferId){state.pendingOfferId=messageId;state.firstOfferSent=true;state.lastOfferTurn=state.turns;state.heatedSinceResolve=0;}
}
/** Human or follow-up message sent to the fan: counts toward "turns of silence". */
export function onOutbound(state:FunnelState){
  normalizeState(state);
  state.unanswered=(state.unanswered??0)+1;state.replied=true;
}

/** A confirmed unlock from a payment event (or the local simulator). Idempotency is enforced by the caller. */
export function onPurchase(state:FunnelState,message:Message,now:number,scripts:Script[]){
  normalizeState(state);
  const record=state.offers!.find(o=>o.messageId===message.id);
  if(record){record.status='unlocked';record.resolvedAt=now;}
  state.purchases++;
  // What he bought tells what he is into (owner 2026-10-11, "fits him").
  for(const m of message.offer?.media??[])addTaste(state,itemWords(m));
  if(state.pendingOfferId===message.id)state.pendingOfferId=undefined;
  // Buying (even an offer that had gone unpurchased, or after a decline) shows renewed interest: selling may resume this session.
  if(state.unpurchasedSession===state.sessionId)state.unpurchasedSession=undefined;
  if(state.declinedSession===state.sessionId)state.declinedSession=undefined;
  if(state.windDownSession===state.sessionId)state.windDownSession=undefined;
  if(state.paymentIssueSession===state.sessionId)state.paymentIssueSession=undefined;
  state.noBuySessions=0;
  const offer=message.offer;
  if(offer?.scriptId){
    const script=scripts.find(s=>s.id===offer.scriptId);
    if(script){
      const cursor=scriptCursor(script,state.progress[script.id]);
      if(offer.templateId)cursor.done.add(offer.templateId);
      const p=state.progress[script.id];
      // A late unlock after the script stalled counts as a purchase, but the script stays ended (owner rule 2026-10-11:
      // "it should stop, that script is done"); fresh items carry on from here.
      writeProgress(state,script,cursor.done,{pendingTemplateId:p?.pendingTemplateId===offer.templateId?undefined:p?.pendingTemplateId,pendingPaid:false});
    }else if(state.progress[offer.scriptId]){
      const p=state.progress[offer.scriptId];p.pendingPaid=false;p.pendingTemplateId=undefined;p.index++;
    }
  }
  if(offer?.ladderIndex!==undefined)state.ladderIndex=Math.max(state.ladderIndex,offer.ladderIndex+1);
  state.heatedSinceResolve=0;
  state.lastUnlockAt=now;
  state.lastUnlockSession=state.sessionId;
  state.payoffDue=true;
}
