// Chat loop cycle (plan Task 4): runs inside the existing 6-hourly learningCycle (learn-cycle.ts), no timer of its own.
// Per model with a real fan: backfill the scoreboard once, rebuild today and yesterday, then the later steps, then the summary.
import type {Store} from '../store.ts';
import type {Conversation,Creator} from '../../shared/types.ts';
import {isRealFan} from '../live-learning.ts';
import {backfill,buildDay,dayOf,load} from './scoreboard.ts';
import {writeSummary} from './summary.ts';
import {DAY} from './types.ts';
import {autoAdd} from './auto-add.ts';
import {humanFeedStep} from './takeover-learn.ts';
import {brainLight,brainStep,lostStep,type Lost} from './doctor.ts';
import {openProposals} from './proposals.ts';
import {parts,weekOf} from './summary.ts';
import {experimentsNow} from '../prompts.ts';
import type {LostTag} from './types.ts';
import {blindStat,botAsks,judgeCalibration,pairsFromDrafts,styleStats} from './human-score.ts';
import {costOf} from './cost.ts';
import {settingsStep} from './settings-ready.ts';
import {oldQueueStep} from './weekly.ts';
import {dialTrialStep} from './dial-trials.ts';// PKG4 1130: does nothing unless its switch is on

/** Steps later tasks add (auto-add, takeover learning, lost chats, pairs). Each runs in its own try, so one failing never stops the rest. */
export const steps:{name:string;run:(s:Store,creatorId:string,now:number)=>unknown}[]=[
  {name:'auto_add',run:(s,c,now)=>autoAdd(s,c,now)},
  {name:'human_feed',run:(s,c,now)=>humanFeedStep(s,c,now)},
  {name:'lost',run:(s,c,now)=>lostStep(s,c,now)},
  // FIX1201: the Brain light's weekly counts (stored, counts only).
  {name:'brain',run:(s,c,now)=>brainStep(s,c,now)},
  // Paid pairs from tools/eval/loop-pairs.ts are taken from its inbox when Vincent opens the weekly page (routes.ts), never here,
  // so a test cycle can never touch the live inbox.
  {name:'pairs',run:(s,c,now)=>pairsFromDrafts(s,c,now)},
  // Task 15 (Vincent: "Ask Fable"; Fable: not yet): settings stay his; only a proposal once the three conditions hold.
  {name:'settings_ready',run:(s,c,now)=>settingsStep(s,c,now)},
  {name:'old_queue',run:(s,c,now)=>oldQueueStep(s,c,now)},
  {name:'dial_trials',run:(s,c,now)=>dialTrialStep(s,c,now)},
];
parts.human=(s,c,now)=>{const j=judgeCalibration(s,c),st=styleStats(s,c),b=botAsks(s,c,now);
  return {blind:blindStat(s,c),judge:{calibrated:j.calibrated,agree:j.agree,score:j.agree.rate??null},style:st?{within:st.within,of:st.of}:null,botAsksPer1000:b.per1000,fanMsgs:b.fanMsgs};};
parts.cost=(s,c,now)=>{const x=costOf(s,c,now-30*DAY,now);return {aiSpendUsd:x.aiSpendUsd,perSaleUsd:x.perSaleUsd,perRevenueUsd:x.perRevenueUsd};};
// The summary's later parts, wired here (the composition root) so summary.ts depends on nothing below it.
parts.lost=(s,c,now)=>{const rows=s.all<Lost>('chat_lost',c),counts:Record<LostTag,number>={no_reply:0,rapport_stall:0,offer_ignored:0,haggle_lost:0,quiet_after_buying:0};
  for(const l of rows)counts[l.tag]++;return {counts,thisWeek:rows.filter(l=>l.diedAt>=weekOf(now)-7*DAY).length};};
parts.proposals=(s,c)=>openProposals(s,c).length;
parts.brain=(s,c,now)=>brainLight(s,c,now);
parts.trials=()=>{const ex=Object.values(experimentsNow());return {trials:ex.length,canary:ex.filter(e=>e.share<=0.1).length};};
/** Async steps of the last cycle (the gate is async); tests and the run-now route can await them. */
export let pending:Promise<unknown>[]=[];
export const settle=async()=>{const p=pending;pending=[];await Promise.all(p);};

export function chatLoopCycle(store:Store,now=Date.now()):{creators:number;rows:number} {
  const creators=store.all<Creator>('creator').filter(c=>store.all<Conversation>('conversation',c.id).some(isRealFan));let rows=0;
  for(const c of creators){
    if(!store.get('meta',`chat_loop_backfilled:${c.id}`)){rows+=backfill(store,c.id,now);store.put('meta',`chat_loop_backfilled:${c.id}`,{at:now},c.id);}
    // FIX1201: once the Stacked ledger read has put the after-fee amounts on old payments (stacked-sync.ts), every day row is rebuilt
    // once, after the fee and with tips. Row ids are stable, so this replaces them.
    if(store.get<{doneAt?:number}>('meta',`stacked_money_backfill:${c.id}`)?.doneAt&&!store.get('meta',`chat_loop_backfilled_money:${c.id}`)){
      rows+=backfill(store,c.id,now);store.put('meta',`chat_loop_backfilled_money:${c.id}`,{at:now},c.id);}
    const loaded=load(store,c.id);for(const d of new Set([dayOf(now-DAY),dayOf(now)]))rows+=buildDay(store,c.id,d,loaded).length;
    const failed=(name:string)=>(e:unknown)=>{try{store.audit('chat_loop_step_failed',{step:name,reason:String((e as Error)?.message??e).slice(0,160)},c.id);}catch{/* store closed */}};
    const mine:Promise<unknown>[]=[];
    for(const st of steps){try{const r=st.run(store,c.id,now);if(r instanceof Promise)mine.push(r.catch(failed(st.name)));}catch(e){failed(st.name)(e);}}
    writeSummary(store,c.id,now);
    // The async steps (they go through the gate) land a moment later: the summary is written again once they have.
    if(mine.length)pending.push(Promise.allSettled(mine).then(()=>{try{writeSummary(store,c.id,now);}catch{/* store closed */}}));
  }
  store.put('meta','chat_loop_cycle',{at:now,creators:creators.length,rows});
  return {creators:creators.length,rows};
}
/** learn-cycle.ts calls through this, so a test can make it fail. */
export const cycleHooks={run:chatLoopCycle};
