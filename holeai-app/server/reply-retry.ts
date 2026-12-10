// FIX1201b (Vincent, Dec 1: "one automatic retry when a reply fails"). Inside a reply the writer already retries for seconds (429s,
// dropped connections, the next host) and then the backup writer on another vendor (pipeline.ts). When the reply still fails, it is
// written once more RETRY_AFTER_MS later instead of the phones hearing "A reply failed" at once:
//  - only while nobody answered him since (a person, or another reply of hers), he has not written again (his newer message gets its own
//    reply and its own retry) and he has not left (his Stacked membership ended since the failure, as far as the store knows: stacked-sync
//    refreshes it about once a day, Telegram has no such signal, so this check is best-effort);
//  - once per (chat, his message): this row's id `${conversationId}:${fanMessageId}`, and the engine's request key `retry:${fanMessageId}`
//    (engine.queue hands back the job already made for that key, never a second one);
//  - the phones hear "A reply failed" (engine.onEvent, the same push as before) only when the retry fails too, cannot start, or ends with
//    no reply while nobody answered him; once per row (close() ends an open row once; all of this runs synchronously in one process).
// A row in the store, not a timer: it survives a restart. A retry a restart cut off is re-queued by engine.resumeReplies and followed here.
// The sweep rides AutoQa.tick (index.ts and engine.ts are hash-pinned). Only fan replies are retried: a check-in, a second thought, a
// manual script step, a connector (mcp) draft or a Playground chat is told at once, as before.
import type {Engine} from './engine.ts';
import type {Conversation,Job,Message} from '../shared/types.ts';

/** 90 s. The quick retries and the backup writer have already failed, so what is left is a short outage or a per-minute rate limit:
 *  90 s clears a one-minute window with margin, and his wait stays near two minutes plus her usual reply delay. */
export const RETRY_AFTER_MS=90_000;
/** As engine.resumeReplies: his message older than 6 h (the server was down) is left to a person, and the phones are told. */
export const RETRY_MAX_AGE_MS=6*3_600_000;
/** A retry still unfinished an hour after it started (stuck in a queue) is told. */
export const RETRY_WATCH_MS=3_600_000;
/** How often the sweep runs (AutoQa.tick calls maybeRetrySweep every 500 ms). */
export const RETRY_SWEEP_MS=5_000;
export const RETRY_KIND='reply_retry';

export interface ReplyRetry {id:string;conversationId:string;creatorId:string;fanMessageId:string;failedJobId:string;failedAt:number;dueAt:number;
  pipeline?:'two_layer'|'legacy';
  /** His Stacked membership when the reply failed: leaving means it went from yes (or unknown) to no since. */
  subscriber?:boolean;
  /** The chat's control epoch when the reply failed: a person's message (or takeover, pause, hand-back) moves it; her mass message does not. */
  controlEpoch?:number;
  status:'waiting'|'running'|'done'|'skipped'|'told';jobId?:string;startedAt?:number;endedAt?:number;reason?:string}

const OPEN:ReplyRetry['status'][]=['waiting','running'];
const lastFan=(msgs:Message[])=>msgs.filter(m=>m.role==='fan').at(-1);
const activeReply=(engine:Engine,conversationId:string)=>engine.activeJobs().find(j=>j.conversationId===conversationId&&(j.kind??'reply')==='reply');
const isMcp=(job:object)=>(job as {requestOrigin?:string}).requestOrigin==='mcp';

/** Ends an open row; the ended row only for the call that ended it. */
function close(engine:Engine,id:string,status:ReplyRetry['status'],reason:string,now:number):ReplyRetry|undefined {
  const r=engine.store.get<ReplyRetry>(RETRY_KIND,id);if(!r||!OPEN.includes(r.status))return undefined;
  const next:ReplyRetry={...r,status,reason:reason.slice(0,200),endedAt:now};engine.store.put(RETRY_KIND,id,next,r.creatorId);
  engine.store.audit(`reply_retry_${status}`,{conversationId:r.conversationId,jobId:r.jobId,reason:next.reason},r.creatorId);
  return next;
}
/** The phones hear "A reply failed", once per row. */
function tell(engine:Engine,r:ReplyRetry,reason:string,now:number):boolean {
  if(!close(engine,r.id,'told',reason,now))return false;
  try{engine.onEvent?.({kind:'reply_failed',conversationId:r.conversationId});}catch{/* a push never blocks the chat */}
  return true;
}
/** Whether the retry is still wanted: undefined while it is; 'skipped' when it is not (someone answered him, he wrote again, he left);
 *  'told' when it is unclear whether he was answered, so there is no retry (it could answer him twice) and the phones are told. */
function settled(engine:Engine,r:ReplyRetry):{end:'skipped'|'told';why:string}|undefined {
  const conv=engine.store.get<Conversation>('conversation',r.conversationId);if(!conv)return {end:'skipped',why:'the chat is gone'};
  const msgs=engine.messages(conv.id),failedAt=engine.store.get<Job>('job',r.failedJobId)?.createdAt??0;
  // Her reply: a reply job made since the failed one. Her thank-you for a tip, a check-in or a late bubble of an older reply is not.
  const hers=(m:Message)=>{const j=m.role==='ai'&&m.jobId?engine.store.get<Job>('job',m.jobId):undefined;
    return !!j&&j.id!==r.failedJobId&&(j.kind??'reply')==='reply'&&j.createdAt>=failedAt&&!['cancelled','rejected'].includes(m.status)&&!['cancelled','failed'].includes(m.platformStatus??'');};
  if(msgs.some(m=>m.at>=r.failedAt&&hers(m)))return {end:'skipped',why:'her reply went out'};
  // Messages from her side. A person's own message takes the chat over (app.ts ingestMessage, Stacked and Telegram alike); her mass and
  // welcome messages on Stacked do not, and neither do sends from HoleAI's Telegram composer or Telegram mass sends (telegram-sync.ts
  // sendManual, which stores them alike).
  // A takeover set with no message of his (a team member's switch, or a code hand-off that notified the team) counts too: a person
  // holds the chat then. "Answered" is only as fresh as the last Stacked or Telegram poll: a reply typed in the app seconds before the
  // retry is due can be imported after it, the same race any reply of hers has.
  const side=msgs.some(m=>m.at>=r.failedAt&&m.role==='human');
  if(side&&conv.takeover)return {end:'skipped',why:'a person answered him'};
  if(lastFan(msgs)?.id!==r.fanMessageId)return {end:'skipped',why:'he wrote again: his newer message gets its own reply'};
  if(r.subscriber!==false&&conv.fan?.subscriber===false)return {end:'skipped',why:'he left: his membership ended'};
  // Unclear: a Telegram send without a takeover (a person's composer send, or a mass send), or on Stacked a mass message while the
  // chat's controls moved (a person may have answered and handed back). No retry, and never silence.
  if(side&&(conv.platform?.kind==='telegram'||conv.controlEpoch!==r.controlEpoch))return {end:'told',why:'a message from her side may or may not have answered him: no retry'};
  return undefined;
}

/** pipeline.ts, when a fan reply has failed: true when the phones must not be told now (a retry is booked, or this very job's failure
 *  was already told by the sweep), false when they are told now, as before. */
export function bookRetry(engine:Engine,job:Job,now=engine.now()):boolean {
  if((job.kind??'reply')!=='reply'||job.source!=='model'||job.manualScriptId||isMcp(job))return false;
  const conv=engine.store.get<Conversation>('conversation',job.conversationId);if(!conv?.platform||conv.playground)return false;
  const fan=lastFan(engine.messages(conv.id));if(!fan)return false;
  const id=`${conv.id}:${fan.id}`,had=engine.store.get<ReplyRetry>(RETRY_KIND,id);
  if(had){
    // The phones already heard about his message (the retry failed, could not run, or was stuck for an hour): one alert per message.
    if(had.status==='told')return true;
    // His message already had its retry: this failure (the retry itself, or another reply to the same message) is told now, and an
    // open row is ended so the sweep never tells it again.
    close(engine,id,'told',`failed again: ${job.error??''}`,now);return false;
  }
  const r:ReplyRetry={id,conversationId:conv.id,creatorId:conv.creatorId,fanMessageId:fan.id,failedJobId:job.id,failedAt:now,dueAt:now+RETRY_AFTER_MS,
    pipeline:job.pipeline,subscriber:conv.fan?.subscriber,controlEpoch:conv.controlEpoch,status:'waiting'};
  engine.store.put(RETRY_KIND,id,r,conv.creatorId);
  engine.store.audit('reply_retry_booked',{conversationId:conv.id,jobId:job.id,dueAt:r.dueAt,error:(job.error??'').slice(0,160)},conv.creatorId);
  return true;
}

/** Starts the retries that are due and follows the running ones to their end. */
export function retrySweep(engine:Engine,now=engine.now()):{started:number;ended:number;told:number} {
  const out={started:0,ended:0,told:0};
  for(const r of engine.store.byStatus<ReplyRetry>(RETRY_KIND,OPEN)){
    try{
      if(r.status==='waiting'){
        if(r.dueAt>now)continue;
        const v=settled(engine,r);
        if(v?.end==='told'){if(tell(engine,r,v.why,now))out.told++;continue;}
        if(v){if(close(engine,r.id,'skipped',v.why,now))out.ended++;continue;}
        const fan=engine.store.get<Message>('message',r.fanMessageId);
        if(!fan||now-fan.at>RETRY_MAX_AGE_MS){if(tell(engine,r,'too late to write it again',now))out.told++;continue;}
        // A reply to him already on its way (a person asked for a draft) is followed, never doubled.
        const other=activeReply(engine,r.conversationId);
        const job=other??engine.queue(r.conversationId,'model',undefined,`retry:${r.fanMessageId}`,r.pipeline,'reply');
        engine.store.put(RETRY_KIND,r.id,{...r,status:'running',jobId:job.id,startedAt:now},r.creatorId);
        engine.store.audit('reply_retry_started',{conversationId:r.conversationId,jobId:job.id,followed:!!other},r.creatorId);out.started++;continue;
      }
      const job=r.jobId?engine.store.get<Job>('job',r.jobId):undefined;
      if(job&&(job.status==='sent'||engine.messages(r.conversationId).some(m=>m.jobId===job.id))){if(close(engine,r.id,'done','the retry went out',now))out.ended++;continue;}
      const conv=engine.store.get<Conversation>('conversation',r.conversationId);
      // A draft waiting for a person (review mode, or the per-fan cap) is theirs now, as any reply is.
      if(job&&(job.status==='needs_review'||job.status==='ready'&&conv?.mode==='review')){if(close(engine,r.id,'done','the retry waits for a person',now))out.ended++;continue;}
      if(job&&['pending','generating','ready','queued','scheduled'].includes(job.status)){
        if(now-(r.startedAt??now)>RETRY_WATCH_MS&&tell(engine,r,'the retry did not finish within an hour',now))out.told++;continue;}
      // Ended without a reply. A reply re-queued meanwhile (engine.resumeReplies after a restart) is followed instead.
      const next=activeReply(engine,r.conversationId);
      if(next){engine.store.put(RETRY_KIND,r.id,{...r,jobId:next.id},r.creatorId);continue;}
      const v=job?.status==='rejected'?{end:'skipped' as const,why:'a person rejected the retry'}:settled(engine,r);
      if(v?.end==='skipped'){if(close(engine,r.id,'done',v.why,now))out.ended++;continue;}
      if(tell(engine,r,v?.why??`the retry ended ${job?.status??'missing'}${job?.error?`: ${job.error}`:''}`,now))out.told++;
    }catch(error){if(tell(engine,r,`the retry could not run: ${(error as Error).message}`,now))out.told++;}
  }
  return out;
}

// FIX1202 C-CB02 (Nov 29 leftover "replies lost on restarts"; MEASURED Nov 29, counts only: 5 real-chat replies "Server restarted with
// unfinished work"). After a restart engine.resumeReplies writes again a reply cut off before any of it went out while his message is
// the last one; everything else stayed silent: a reply partly sent, his message over 6 h old, or a resume the queue refused. For the
// first minutes after a start this sweep looks at each chat's latest reply a restart cut off. Still waiting for her, nobody answered, no
// reply on its way, not with a person: one retry row (the sweep above re-queues it once, or tells the phones). Partly sent, or too old:
// the phones hear "A reply failed" once. Once per (chat, his message), the same row id as a failed reply's retry.
export const RESTART_SETTLE_MS=30_000,RESTART_WINDOW_MS=10*60_000;
export function restartSweep(engine:Engine,now:number,bootAt:number):{booked:number;told:number} {
  const out={booked:0,told:0};
  if(now-bootAt<RESTART_SETTLE_MS||now-bootAt>RESTART_WINDOW_MS)return out;
  const latest=new Map<string,Job>();
  for(const j of engine.store.byStatus<Job>('job',['interrupted']))
    if((j.kind??'reply')==='reply'&&j.source==='model'&&(j.error??'').startsWith('Server restarted')&&j.createdAt>=now-RETRY_MAX_AGE_MS-RESTART_WINDOW_MS){
      const p=latest.get(j.conversationId);if(!p||p.createdAt<j.createdAt)latest.set(j.conversationId,j);}
  for(const [cid,job] of latest){
    try{
      const conv=engine.store.get<Conversation>('conversation',cid);if(!conv?.platform||conv.playground)continue;
      const msgs=engine.messages(cid),fan=lastFan(msgs);if(!fan||fan.at>job.createdAt)continue;
      const id=`${cid}:${fan.id}`;if(engine.store.get(RETRY_KIND,id))continue;
      if(conv.paused||conv.takeover||activeReply(engine,cid))continue;
      const partly=msgs.some(m=>m.jobId===job.id),answered=msgs.some(m=>m.at>fan.at&&m.role!=='fan'&&m.jobId!==job.id);
      if(answered)continue;
      const row:ReplyRetry={id,conversationId:cid,creatorId:conv.creatorId,fanMessageId:fan.id,failedJobId:job.id,failedAt:now,dueAt:now,
        pipeline:job.pipeline,subscriber:conv.fan?.subscriber,controlEpoch:conv.controlEpoch,status:'waiting'};
      if(partly||now-fan.at>RETRY_MAX_AGE_MS){
        const reason=partly?'a restart cut her reply off after part of it went out':'a restart left his message unanswered too long to write it again';
        engine.store.put(RETRY_KIND,id,{...row,status:'told',reason,endedAt:now},conv.creatorId);
        engine.store.audit('reply_retry_told',{conversationId:cid,jobId:job.id,reason},conv.creatorId);
        try{engine.onEvent?.({kind:'reply_failed',conversationId:cid});}catch{/* a push never blocks the chat */}
        out.told++;continue;}
      engine.store.put(RETRY_KIND,id,row,conv.creatorId);
      engine.store.audit('reply_retry_booked',{conversationId:cid,jobId:job.id,dueAt:now,error:'cut off by a restart and not resumed'},conv.creatorId);out.booked++;
    }catch{/* one chat never stops the others; the next sweep looks again */}
  }
  return out;
}

const lastSweep=new WeakMap<object,number>(),bootOf=new WeakMap<object,number>();
/** AutoQa.tick, every 500 ms: the sweep at most every RETRY_SWEEP_MS per workspace. Never throws (it would end the tick for every chat). */
export function maybeRetrySweep(engine:Engine,at?:number):void {
  try{
    const now=at??engine.now();
    if(now-(lastSweep.get(engine.store)??-Infinity)<RETRY_SWEEP_MS)return;
    lastSweep.set(engine.store,now);if(!bootOf.has(engine.store))bootOf.set(engine.store,now);
    restartSweep(engine,now,bootOf.get(engine.store)!);retrySweep(engine,now);
  }catch(error){try{engine.store.audit('reply_retry_sweep_failed',{reason:String((error as Error)?.message??error).slice(0,160)});}catch{/* the store itself is down: the next tick tries again */}}
}
