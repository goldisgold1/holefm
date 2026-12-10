// PKG3 1130: a per-fan safety cap on her bubbles. Today there is no per-fan cap of any kind (only the provider's daily $ limit and
// the 5-bubble limit per reply). Over the cap, her next reply is HELD for a person (job needs_review, nothing generated, nothing
// sent) and the team gets ONE notice per fan per day. Live chats only (never Playground).
// Setting: creator config `fanCap` {enabled?:boolean;perHour?:number;perDay?:number;run?:number}; enabled unless false.
// Defaults are Claude's (GUESS), set above the busiest real Stacked day on record (Nov 25: 32 bubbles in one hour, 99 in a day, at
// most 5 in a row without his message, all replies to an active fan), so that day would pass and a runaway would not.
import type {AIConfig,Conversation,Job,Message,TeamNotice} from '../shared/types.ts';

export const FAN_CAP_DEFAULTS={perHour:40,perDay:150,run:8} as const;// GUESS (Claude, 2026-11-30)
const H=3_600_000;
export interface FanCap {perHour:number;perDay:number;run:number}
const num=(v:unknown,lo:number,hi:number,d:number)=>typeof v==='number'&&Number.isFinite(v)?Math.min(hi,Math.max(lo,Math.round(v))):d;
export function fanCapOf(config:AIConfig):FanCap|undefined {
  const c=(config as {fanCap?:{enabled?:boolean;perHour?:number;perDay?:number;run?:number}}).fanCap??{};
  if(c.enabled===false)return undefined;
  return {perHour:num(c.perHour,1,1000,FAN_CAP_DEFAULTS.perHour),perDay:num(c.perDay,1,5000,FAN_CAP_DEFAULTS.perDay),run:num(c.run,1,100,FAN_CAP_DEFAULTS.run)};
}
/** Why the cap holds her next reply, or undefined. Counts her bubbles that went (or are going) out, never his. */
export function fanCapHit(msgs:Message[],now:number,cap:FanCap):string|undefined {
  const hers=msgs.filter(m=>m.role==='ai'&&!!m.jobId&&m.platformStatus!=='failed'&&m.platformStatus!=='cancelled');
  const hour=hers.filter(m=>m.at>now-H).length,day=hers.filter(m=>m.at>now-24*H).length;
  const lastFan=Math.max(-Infinity,...msgs.filter(m=>m.role==='fan').map(m=>m.at)),run=hers.filter(m=>m.at>lastFan).length;
  if(run>=cap.run)return `${run} of her bubbles in a row without a message from him (cap ${cap.run})`;
  if(hour>=cap.perHour)return `${hour} of her bubbles in the last hour (cap ${cap.perHour})`;
  if(day>=cap.perDay)return `${day} of her bubbles in the last 24 h (cap ${cap.perDay})`;
  return undefined;
}
export interface CapEngine {now():number;conversation(id:string):Conversation;creatorFor(c:Conversation):{config:AIConfig};messages(id:string):Message[];
  notify(c:Conversation,n:TeamNotice,jobId?:string):void;store:{get<T>(k:string,id:string):T|undefined;put(k:string,id:string,d:unknown,c?:string):unknown;audit(a:string,d?:Record<string,unknown>,c?:string):void}}
/** Called first thing in generateReply: true = held (the job is saved as needs_review and nothing else runs). */
export function holdForFanCap(engine:CapEngine,job:Job):boolean {
  const conv=engine.conversation(job.conversationId);if(!conv.platform||conv.playground)return false;
  const cap=fanCapOf(engine.creatorFor(conv).config);if(!cap)return false;
  const now=engine.now(),why=fanCapHit(engine.messages(conv.id),now,cap);if(!why)return false;
  job.status='needs_review';job.error=`Per-fan safety cap: ${why}`;engine.store.put('job',job.id,job,conv.creatorId);
  const key=`fan_cap_notice:${conv.id}:${new Date(now).toISOString().slice(0,10)}`;
  if(!engine.store.get('meta',key)){engine.store.put('meta',key,{at:now},conv.creatorId);engine.notify(conv,{type:'reply_review',reason:`Per-fan safety cap: ${why}. Her next reply waits for you.`},job.id);}
  engine.store.audit('fan_cap_held',{jobId:job.id,conversationId:conv.id},conv.creatorId);
  return true;
}
