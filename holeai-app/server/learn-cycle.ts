// The Learning Loop's weekly cycle (docs/TODO.md "Learning Loop", built 2026-10-13). Real fans only (never Playground or test chats),
// only bubbles that really reached him:
//  1. collect the week's chats and score every AI reply on what followed (he answered and how much, he bought within 48 h, your 👍);
//  2. her best replies per funnel step wait in a queue for you; approved ones join her examples (never a near-duplicate);
//  3. your 🚩 flags this week, grouped by problem;
//  4. a prompt on trial (server/prompts.ts) is kept or rolled back on its own once both groups have enough replies, and every change is
//     a version you can undo;
//  5. the trend, week by week.
// Rules (pacing, Aggressiveness, prices) never change here. Her own lines stay at least 70% of what the writer is shown (playbook.ts).
import {randomUUID} from 'node:crypto';
import type {Store} from './store.ts';
import type {Conversation,Creator,Job,Message,QaFeedback} from '../shared/types.ts';
import {stepOf,type FunnelStep} from './playbook.ts';
import {LIVE_CAP,LIVE_KIND,isRealFan,liveExamples,type LiveExample} from './live-learning.ts';
import {chatHeat} from './playbook.ts';
import {experimentsNow,listPrompts,resetPrompt,savePrompt,stopExperiment} from './prompts.ts';
import {learningReport} from './learning.ts';
// chat-loop-1122 (Vincent Nov 22, plan 2026-11-22-chat-loop): the chat loop runs inside this cycle (server/chat-loop/cycle.ts).
import {cycleHooks} from './chat-loop/cycle.ts';
import {recordChange,shortHash} from './chat-loop/changelog.ts';
import {N} from './chat-loop/types.ts';
import {judgedChat,learnsFrom,tipsOf} from './chat-loop/attribution.ts';
import {txOf} from './chat-loop/scoreboard.ts';

const HOUR=3_600_000,DAY=24*HOUR,WEEK=7*DAY,ANSWER=6*HOUR,BOUGHT=48*HOUR;
/** Monday 00:00 UTC of the week `t` is in. */
export function weekStart(t:number){const d=new Date(t);d.setUTCHours(0,0,0,0);return d.getTime()-((d.getUTCDay()+6)%7)*DAY;}
const words=(t:string)=>new Set(t.toLowerCase().split(/[^\p{L}\p{N}']+/u).filter(w=>w.length>=2));
/** Near-duplicate: most of the shorter line's words are in the other one. */
export function nearDuplicate(a:string,b:string){const x=words(a),y=words(b);if(!x.size||!y.size)return a.trim().toLowerCase()===b.trim().toLowerCase();let n=0;for(const w of x)if(y.has(w))n++;return n/Math.min(x.size,y.size)>=0.75;}

export interface Scored {jobId:string;conversationId:string;creatorId:string;step:FunnelStep;fan:string[];her:string[];score:number;at:number;liked:boolean;heat:number;
  /** CHATLEARN PKG 1129: 'stacked' = a judged Stacked chat; Telegram and flagged Stacked chats are counted apart, never judged. */
  platform?:'stacked'|'telegram'|'flagged'}
/** Every AI reply that reached a real fan in [from,to), scored 0–1 on what followed; flagged replies are left out. */
export function scoreReplies(store:Store,creatorId:string,from:number,to:number):Scored[]{
  const fb=new Map(store.all<QaFeedback>('qa_feedback').filter(f=>f.creatorId===creatorId).map(f=>[f.jobId,f] as const));
  const out:Scored[]=[];
  for(const c of store.all<Conversation>('conversation',creatorId).filter(isRealFan)){
    const msgs=store.byConversation<Message>('message',c.id).sort((a,b)=>a.at-b.at);if(!msgs.some(m=>m.at>=from&&m.at<to))continue;
    const jobs=new Map(store.byConversation<Job>('job',c.id).map(j=>[j.id,j] as const)),byJob=new Map<string,Message[]>();
    // FIX1201 (owner 2026-10-11: a tip counts as buying): a real tip within 48 h counts like an unlock (a Playground tip never), dated
    // when Stacked says he paid, as the chat loop's money is (attribution.tipsOf).
    const tippedAt=tipsOf(c,store.byConversation<{amountUsd:number;at:number;simulated?:boolean;transactionId?:string}>('tip',c.id),
      txOf(store)).map(t=>t.at);
    for(const m of msgs)if(m.role==='ai'&&m.jobId&&m.at>=from&&m.at<to&&(m.platformStatus===undefined||m.platformStatus==='sent'))byJob.set(m.jobId,[...(byJob.get(m.jobId)??[]),m]);
    for(const [jobId,bubbles] of byJob){
      const job=jobs.get(jobId),f=fb.get(jobId);if(!job||(job.kind??'reply')!=='reply'||f?.kind==='flag')continue;
      const last=bubbles.at(-1)!.at,first=bubbles[0].at,his=msgs.filter(m=>m.role==='fan'&&m.at>last&&m.at-last<=ANSWER);
      const said=his.map(m=>m.content).join(' '),answered=his.length?Math.min(1,0.5+said.split(/\s+/).filter(Boolean).length/20):0;
      const bought=(c.state.offers??[]).some(o=>o.status==='unlocked'&&(o.resolvedAt??0)>first&&(o.resolvedAt??0)-first<=BOUGHT)||tippedAt.some(t=>t>first&&t-first<=BOUGHT);
      const score=Math.min(1,answered*0.75+(bought?0.35:0)+(f?.kind==='like'?0.2:0));
      const before=msgs.filter(m=>m.role==='fan'&&m.at<first).slice(-2).map(m=>m.content.slice(0,300));
      const her=bubbles.map(b=>b.content).filter(t=>t.trim());if(!her.length)continue;
      out.push({jobId,conversationId:c.id,creatorId,step:stepOf(job.decision,{turns:c.state.turns}),fan:before,her,score:Number(score.toFixed(2)),at:first,liked:f?.kind==='like',heat:chatHeat([...before,...her].join(' ').toLowerCase()),platform:judgedChat(c)?'stacked':c.platform?.kind==='telegram'?'telegram':'flagged'});
    }
  }
  return out;
}

export interface QueueItem extends Scored {id:string;week:number;status:'pending'|'approved'|'skipped';decidedAt?:number}
const QUEUE='learn_queue';
export const queueOf=(store:Store,creatorId:string)=>store.all<QueueItem>(QUEUE,creatorId).sort((a,b)=>b.score-a.score);
/** This week's best replies per step (up to 3, score 0.6+), not already in her examples or the queue. */
export function refreshQueue(store:Store,creatorId:string,now=Date.now()){
  const week=weekStart(now),seen=queueOf(store,creatorId),bank=liveExamples(store,creatorId).map(e=>e.her.join(' '));let added=0;
  // FIX1202 C-CB04 (decision A25): only chats she learns from (judged Stacked, or a Telegram chat the owner ticked).
  const learns=(id:string)=>{const c=store.get<Conversation>('conversation',id);return !!c&&learnsFrom(c);};
  const scored=scoreReplies(store,creatorId,week,now).filter(s=>s.score>=0.6&&learns(s.conversationId)).sort((a,b)=>b.score-a.score);
  const perStep=new Map<string,number>();
  for(const s of scored){
    const n=perStep.get(s.step)??0;if(n>=3)continue;
    if(seen.some(q=>q.jobId===s.jobId))continue;
    const text=s.her.join(' ');if(bank.some(b=>nearDuplicate(b,text))||seen.some(q=>nearDuplicate(q.her.join(' '),text)))continue;
    const item:QueueItem={...s,id:s.jobId,week,status:'pending'};store.put(QUEUE,item.id,item,creatorId);seen.push(item);perStep.set(s.step,n+1);added++;
  }
  return added;
}
/** Approve (it joins her examples) or skip a line in the queue. */
export function decideQueue(store:Store,id:string,approve:boolean){
  const q=store.get<QueueItem>(QUEUE,id);if(!q)throw new Error('Not in the queue');if(q.status!=='pending')return q;
  const next:QueueItem={...q,status:approve?'approved':'skipped',decidedAt:Date.now()};store.put(QUEUE,id,next,q.creatorId);
  if(approve){
    const kept=liveExamples(store,q.creatorId),example:LiveExample={live:true,key:`queue:${q.jobId}`,at:q.at,step:q.step,heat:q.heat,fan:q.fan,her:q.her,worked:Math.max(0.6,q.score),chat:`queue:${q.conversationId}`};
    store.put(LIVE_KIND,q.creatorId,{examples:[...kept.filter(e=>e.key!==example.key),example].sort((a,b)=>b.at-a.at).slice(0,LIVE_CAP)},q.creatorId);
  }
  store.audit(approve?'learning_line_approved':'learning_line_skipped',{step:q.step},q.creatorId);return next;
}

/** Your 🚩 this week on real fans' replies, grouped by problem (most first). */
// FIX1202 C-CB04: grouped for learning from the chats she learns from; 'judged' (a rate: flags per 100 replies) from Stacked only.
export function flagGroups(store:Store,creatorId:string|undefined,from:number,only:'learns'|'judged'='learns'){
  const real=new Set(store.all<Conversation>('conversation').filter(c=>isRealFan(c)&&(only==='judged'?judgedChat(c):learnsFrom(c))).map(c=>c.id)),n=new Map<string,number>();
  for(const f of store.all<QaFeedback>('qa_feedback'))if(f.kind==='flag'&&f.at>=from&&real.has(f.conversationId)&&(!creatorId||f.creatorId===creatorId))for(const t of f.tags.length?f.tags:['Other'])n.set(t,(n.get(t)??0)+1);
  return [...n].map(([tag,count])=>({tag,count})).sort((a,b)=>b.count-a.count);
}

/** Week by week: reply rate, PPV conversion, revenue per fan and flags per 100 replies (real fans only). */
export function trend(store:Store,weeks=8,now=Date.now()){
  const out=[];for(let k=weeks-1;k>=0;k--){
    const start=weekStart(now)-k*WEEK,end=Math.min(now,start+WEEK),r=learningReport(store,{days:(end-start)/DAY,now:end});
    const flags=flagGroups(store,undefined,start,'judged').reduce((a,g)=>a+g.count,0)-(k?flagGroups(store,undefined,end,'judged').reduce((a,g)=>a+g.count,0):0);
    out.push({week:new Date(start).toISOString().slice(0,10),replies:r.replies,answerRate:r.answerRate,saleRate:r.saleRate,revenue:r.revenue,revenuePerFan:r.activeFans?Math.round(100*r.revenue/r.activeFans)/100:0,flagsPer100:r.replies?Math.round(1000*flags/r.replies)/10:0});
  }
  return out;
}

export interface Version {id:string;at:number;promptId:string;label:string;action:'adopted'|'rolled_back'|'undone';reason:string;previous:string|null;tried?:unknown;rest?:unknown}
// chat-loop-1122 (Vincent Nov 22: samples are counts, never weeks, "once we do marketing the number is diff"): a trial is decided only
// when both groups have 300 replies (was 30, plus a 7-day minimum and a 21-day roll-back: calendar rules, removed). Sale rate counts
// only once both groups have 60 PPV offers; before that the answer rate alone decides and the reason says so.
const MIN_REPLIES=N.TRIAL_REPLIES,MIN_OFFERS=N.SETTINGS_OFFERS;
/** A prompt on trial with 300+ replies in each group: kept when it answers (and, at 60+ offers each, sells) at least as well,
 *  rolled back when not. Every change is a version, and a change in the chat loop's log for each model with real fans. */
export function autoRollout(store:Store,now=Date.now()){
  const exps=experimentsNow(),report=learningReport(store,{days:365,now}),changed:Version[]=[];
  for(const e of report.experiments){
    const ex=exps[e.id];if(!ex)continue;
    const enough=e.tried.replies>=MIN_REPLIES&&e.rest.replies>=MIN_REPLIES;if(!enough)continue;
    const p=listPrompts().find(x=>x.id===e.id),sales=e.tried.offers>=MIN_OFFERS&&e.rest.offers>=MIN_OFFERS;
    const better=(e.tried.answerRate??0)>=(e.rest.answerRate??0)&&(!sales||(e.tried.saleRate??0)>=(e.rest.saleRate??0));
    const previous=p?.edited?p.text:null;stopExperiment(store,e.id,better);
    const sold=sales?`sold ${e.tried.saleRate??0}% vs ${e.rest.saleRate??0}%`:`sale rate still collecting ${Math.min(e.tried.offers,e.rest.offers)}/${MIN_OFFERS}`;
    const v:Version={id:randomUUID(),at:now,promptId:e.id,label:p?.label??e.id,action:better?'adopted':'rolled_back',previous,tried:e.tried,rest:e.rest,
      reason:`${better?'':'Did worse: '}answered ${e.tried.answerRate??0}% vs ${e.rest.answerRate??0}%, ${sold}`};
    store.put('learning_version',v.id,v);changed.push(v);
    const creators=store.all<Creator>('creator').filter(c=>store.all<Conversation>('conversation',c.id).some(isRealFan));
    for(const c of creators)recordChange(store,{at:now,creatorId:c.id,kind:better?'prompt_adopted':'prompt_rolled_back',variable:`prompt:${e.id}`,
      from:shortHash(previous??'default'),to:shortHash(better?ex.text:(previous??'default')),by:'loop',reason:v.reason,
      ...(better?{undo:{type:'restore_prompt' as const,ref:e.id}}:{})},better?previous:undefined);
  }
  return changed;
}
/** Undo a version: an adopted prompt goes back to what it was before. */
export function undoVersion(store:Store,id:string){
  const v=store.get<Version>('learning_version',id);if(!v)throw new Error('Version not found');if(v.action!=='adopted')throw new Error('Only an adopted change can be undone');
  if(v.previous===null)resetPrompt(store,v.promptId);else savePrompt(store,v.promptId,v.previous);
  const u:Version={id:randomUUID(),at:Date.now(),promptId:v.promptId,label:v.label,action:'undone',reason:`Undid the change of ${new Date(v.at).toISOString().slice(0,10)}`,previous:null};
  store.put('learning_version',v.id,{...v,action:'undone'});store.put('learning_version',u.id,u);return u;
}
export const versions=(store:Store)=>store.all<Version>('learning_version').sort((a,b)=>b.at-a.at).slice(0,50);

/** The scheduled cycle (every 6 h; the queue is per week). */
export function learningCycle(store:Store,now=Date.now(),rollout=true){
  const creators=store.all<Creator>('creator').filter(c=>store.all<Conversation>('conversation',c.id).some(isRealFan));
  // chat-loop-1122: the approval queue is replaced by auto-add with Vincent's veto (server/chat-loop/auto-add.ts, run by the chat
  // loop below); refreshQueue stays for the old Learning page but the cycle no longer fills it.
  const queued=0,rolled=rollout?autoRollout(store,now):[];void creators;
  store.put('meta','learning_cycle',{at:now,queued,versions:rolled.length});
  try{cycleHooks.run(store,now);}catch(e){store.audit('chat_loop_cycle_failed',{reason:String((e as Error)?.message??e).slice(0,160)});}
  return {queued,versions:rolled.length};
}
/** This week, for the Learning page: what was collected and scored, what waits for you, flags grouped, changes made. */
export function thisWeek(store:Store,now=Date.now()){
  const start=weekStart(now),creators=store.all<Creator>('creator');
  const all=creators.flatMap(c=>scoreReplies(store,c.id,start,now)),scored=all.filter(s=>s.platform==='stacked'),scoredOther=all.length-scored.length,queue=creators.flatMap(c=>queueOf(store,c.id)).filter(q=>q.week===start||q.status==='pending');
  return {weekOf:new Date(start).toISOString().slice(0,10),chats:new Set(scored.map(s=>s.conversationId)).size,scored:scored.length,scoredOther,
    waiting:queue.filter(q=>q.status==='pending').length,approved:queue.filter(q=>q.status==='approved'&&q.week===start).length,
    flags:flagGroups(store,undefined,start),versions:versions(store).filter(v=>v.at>=start).length,lastRun:store.get<{at:number}>('meta','learning_cycle')?.at,
    queue:queue.filter(q=>q.status==='pending').sort((a,b)=>b.score-a.score).slice(0,30).map(q=>({id:q.id,step:q.step,fan:q.fan,her:q.her,score:q.score,liked:q.liked,at:q.at}))};
}
