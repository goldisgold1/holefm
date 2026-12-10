// Chat loop weekly review (plan Task 12; Vincent: "a loop that only needs a human once a week to review the results and the chat
// results and what changes"). One page, about 30 minutes, about 5 yes/no: results against their counts, the human score with a
// blind test, what the loop changed by itself (each with Remove), the 5 worst lost chats, up to 3 proposals.
import type {Store} from '../store.ts';
import type {Conversation,Creator} from '../../shared/types.ts';
import {isRealFan,LIVE_KIND,LIVE_CAP,liveExamples,type LiveExample} from '../live-learning.ts';
import {queueOf} from '../learn-cycle.ts';
import {kpis,load,cohorts,itemStats} from './scoreboard.ts';
import {changesSince,recordChange,type Change} from './changelog.ts';
import {brainLight,outsideFirst,worst,type Lost} from './doctor.ts';
import {judgedChat,learnsFrom} from './attribution.ts';
import {slowByType} from './slow.ts';
import {labelAuto,labelSample,labelTrust} from './labels.ts';
import {dialTrials,dialTrialsOn} from './dial-trials.ts';
import {decide as decideProposal,openProposals,proposalsOf,propose,type Proposal} from './proposals.ts';
import {nextPairs} from './human-score.ts';
import {costOf} from './cost.ts';
import {parts,weekOf,reviewedAt,learnedByChannel} from './summary.ts';
import {dropFlagged,lineGate} from './gate.ts';
import {botShare} from './auto-add.ts';
import {DAY,N,stat} from './types.ts';

export const creatorsWithFans=(store:Store)=>store.all<Creator>('creator').filter(c=>store.all<Conversation>('conversation',c.id).some(isRealFan));

/** The old approval queue (53 lines waited since October) becomes one proposal, once. */
function oldQueueProposal(store:Store,creatorId:string,now:number){
  const pending=queueOf(store,creatorId).filter(q=>q.status==='pending').length;
  if(!pending||proposalsOf(store,creatorId).some(p=>p.kind==='old_queue'))return;
  propose(store,{creatorId,kind:'old_queue',at:now,title:`Old queue: ${pending} lines waited for approval. Run them through the test set and add the ones that pass?`,
    why:'The approval queue is replaced by auto-add with your veto.',evidence:`${pending} pending since the first one`});
}

export function weekly(store:Store,creatorId:string,now:number){
  oldQueueProposal(store,creatorId,now);
  const week=weekOf(now),everyone=load(store,creatorId),loaded=everyone.filter(l=>judgedChat(l.conv));
  return {weekOf:new Date(week).toISOString().slice(0,10),creatorId,
    kpis:kpis(store,creatorId,now,everyone),
    doctor:(()=>{try{return outsideFirst(store,creatorId,now);}catch{return null;}})(),
    // FIX1201: the Brain light, this week and last (counts with their rate; judged Stacked chats only).
    brain:(()=>{try{return brainLight(store,creatorId,now);}catch{return null;}})(),
    // PKG4 1130: slow numbers per fan type, the label check, dial trials (all counts; Stacked judged chats only).
    slow:(()=>{try{return slowByType(store,creatorId,now,everyone);}catch{return null;}})(),
    labels:(()=>{try{return {sample:labelSample(store,creatorId,now),trust:labelTrust(store,creatorId),auto:labelAuto(store,creatorId,now)};}catch{return null;}})(),
    dialTrials:{on:dialTrialsOn(store),trials:dialTrials(store).filter(t=>t.creatorId===creatorId)},renewal:'on hole.fm' as const,
    human:parts.human?parts.human(store,creatorId,now):null,
    changes:changesSince(store,creatorId,week),
    lost:worst(store,creatorId,week-7*DAY,5),
    proposals:openProposals(store,creatorId).slice(0,3),
    pairsWaiting:nextPairs(store,creatorId,1000).length,
    // FIX1202 H19: what she learned this week by channel (counts only), so the Stacked-only rule is checked on her real chats.
    learned:(()=>{try{return learnedByChannel(store,creatorId,now);}catch{return null;}})(),
    cost:costOf(store,creatorId,now-30*DAY,now),
    cohorts:cohorts(loaded,now),items:itemStats(loaded,now,10),
    reviewedAt:reviewedAt(store,creatorId),reviewDue:(reviewedAt(store,creatorId)??0)<week,
    samples:{firstPpv:N.FIRST_READ,repeat:N.REPEAT_READ,blind:N.BLIND_PAIRS}};
}

/** Approving records the decision and applies nothing, except the old queue: its lines go through the test set and the ones that
 *  pass join the bank (each with a Remove). Declining it marks them skipped. */
export async function decide(store:Store,id:string,approve:boolean,now:number):Promise<Proposal> {
  const p=decideProposal(store,id,approve,now);
  if(p.kind!=='old_queue')return p;
  const pending=queueOf(store,p.creatorId).filter(q=>q.status==='pending');
  if(!approve){for(const q of pending)store.put('learn_queue',q.id,{...q,status:'skipped',decidedAt:now},q.creatorId);return p;}
  await applyOldQueue(store,p,pending,now);
  return p;
}

type QueueRow=ReturnType<typeof queueOf>[number];
/** "Add the ones that pass" (Vincent approved Nov 22): lines close to a reply he flagged are dropped one by one, the bot's lines stay
 *  under half the bank, the rest go through the test set as one batch. Each kept line joins the bank with a Remove. */
export async function applyOldQueue(store:Store,p:Proposal,items:QueueRow[],now:number){
  const mark=(status:'approved'|'skipped',qs:QueueRow[])=>{for(const q of qs)store.put('learn_queue',q.id,{...q,status,decidedAt:now},q.creatorId);};
  // FIX1201 (owner rule: Telegram is low conversion with test fans, never mixed into learning): only lines from judged Stacked chats,
  // checked on the chat itself (the queue was filled before any platform rule); the rest are skipped below with the lines that fail.
  // FIX1201b: plus a Telegram chat the owner ticked (attribution.learnsFrom).
  const learnedLine=(q:QueueRow)=>{const c=store.get<Conversation>('conversation',q.conversationId);return !!c&&learnsFrom(c);};
  const {keep,dropped}=dropFlagged(store,p.creatorId,items.filter(learnedLine));
  const {bot,hers}=botShare(store,p.creatorId),room=Math.max(0,hers-bot),batch=keep.slice(0,room);
  const bank=liveExamples(store,p.creatorId);
  const g=batch.length?await lineGate(store,p.creatorId,bank.map(e=>e.her),batch.map(q=>q.her)):null;
  const added=g?.passed?batch:[];
  if(added.length){
    const fresh=added.map(q=>({live:true,key:`queue:${q.jobId}`,at:q.at,step:q.step,heat:q.heat,fan:q.fan,her:q.her,worked:Math.max(0.6,q.score),chat:`queue:${q.conversationId}`}) as LiveExample);
    store.put(LIVE_KIND,p.creatorId,{examples:[...liveExamples(store,p.creatorId).filter(e=>!fresh.some(f=>f.key===e.key)),...fresh].sort((a,b)=>b.at-a.at).slice(0,LIVE_CAP)},p.creatorId);
    recordChange(store,{at:now,creatorId:p.creatorId,kind:'line_added',variable:'bank:old_queue',by:'owner',count:fresh.length,
      reason:`${fresh.length} old queue lines passed the test set (${dropped} dropped: close to a reply you flagged)`,undo:{type:'remove_line',ref:`${LIVE_KIND}:${fresh.map(f=>f.key).join('|')}`}});
  }
  mark('approved',added);mark('skipped',items.filter(q=>!added.includes(q)));
  store.put('meta',`chat_loop_old_queue_done:${p.id}`,{at:now,added:added.length,dropped},p.creatorId);
  store.audit('chat_loop_old_queue',{added:added.length,dropped,skipped:items.length-added.length},p.creatorId);
  return {added:added.length,dropped};
}

/** Cycle step: an approved old-queue proposal whose lines were all skipped by the first, all-or-nothing gate is run once more the
 *  way he asked ("add the ones that pass"). Runs once per proposal. */
export async function oldQueueStep(store:Store,creatorId:string,now:number){
  for(const p of proposalsOf(store,creatorId).filter(x=>x.kind==='old_queue'&&x.status==='approved')){
    if(store.get('meta',`chat_loop_old_queue_done:${p.id}`))continue;
    const items=queueOf(store,creatorId).filter(q=>q.status==='skipped'&&(q as QueueRow&{decidedAt?:number}).decidedAt===p.decidedAt);
    await applyOldQueue(store,p,items,now);
  }
}

export function markReviewed(store:Store,creatorId:string,now:number){store.put('meta',`chat_loop_reviewed:${creatorId}`,{at:now},creatorId);}

export type {Change,Lost,Proposal};
export {stat};
