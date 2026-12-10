// Sales watch (WATCH 1129, owner Vincent): an alarm so she can never again stop selling in silence. The week of Nov 23 the funnel
// reached "ready to offer" on dozens of reply turns and she sent 0 offers, and her Brain read "uncertain" on most readings (nearly
// all on one AI host); nothing told the owner. Three rules, per creator, real chats only (never Playground):
//   1. Brain blind   - of her last 20 Brain readings within 24 h, half or more are uncertain (an uncertain reading may not sell).
//   2. Stuck funnel  - 10+ reply turns at stage offer_ready within 24 h and 0 offers sent in that time.
//   3. Gone quiet    - fans wrote on open chats (not paused, not in takeover), the AI is on, and the AI sent 0 replies.
// An alarm raises the existing owner notification (a 'notification' record, the Team notifications card, and the phones through
// Engine.onNotify); no page of its own. Each alarm at most once per creator, rule and calendar day, kept in the store (kind
// 'sales_watch') so a restart never repeats it. Missing or broken data means no alarm and no crash, one log line at most.
// It runs on a timer outside the reply path (maybeRunSalesWatch, throttled), never inside a reply.
// Alarm text: counts, the stage name, the AI host name and a reason label (the text before the first colon). Nothing from a chat.
import type {Store} from './store.ts';

const MIN=60_000,H=60*MIN;
// ---- Numbers (TARGET: chosen by the owner's brief Nov 29, not measured) ----
export const WINDOW_MS=24*H;                // every rule looks at the last 24 hours
export const BRAIN_LAST_N=20;               // rule 1: the last 20 Brain readings in the window
export const BRAIN_UNCERTAIN_SHARE=0.5;     // rule 1: 50% or more uncertain raises it
export const BRAIN_MIN_READINGS=5;          // rule 1: fewer readings than this say nothing (TARGET added here: 1 of 1 is not a pattern)
export const STUCK_MIN_TURNS=10;            // rule 2: 10+ reply turns at offer_ready
export const STUCK_MAX_OFFERS=0;            // rule 2: ... and at most this many offers sent
export const STUCK_STAGE='offer_ready';
export const QUIET_MIN_FAN_MESSAGES=1;      // rule 3: at least this many fan messages
export const QUIET_GRACE_MS=30*MIN;         // rule 3: a fan message younger than this may still be waiting for her reply (TARGET added here)
export const MAX_JOBS_PER_CREATOR=500;      // reads at most the newest 500 jobs per creator
export const MAX_MESSAGES_PER_CHAT=500;     // and the newest 500 messages per open chat
export const WATCH_EVERY_MS=15*MIN;         // the timer hook runs the watch at most every 15 minutes
export const FIRST_RUN_DELAY_MS=2*MIN;      // and not in the first 2 minutes after a start
export const WATCH_TZ='Europe/Berlin';      // "calendar day" = the owner's day (CET/CEST)
export const WATCH_KIND='sales_watch';
export const NOTICE_TYPE='sales_watch';
// ---- Heartbeat (ROUND2 1129): a pass that finds nothing used to write nothing, so a quiet alarm looked like a dead one. ----
/** One record, overwritten by every pass (never a growing table): when it ran, pages checked, alarms raised (counts only). */
export const HEARTBEAT_KIND='meta',HEARTBEAT_ID='sales_watch_heartbeat';
/** TARGET: the watch runs every 15 min; a heartbeat older than 2 h (8 missed passes) means it was not running. */
export const HEARTBEAT_STALE_MS=2*H;
export interface Heartbeat {id:string;at:number;pages:number;raised:number;found:number;failed:number}
/** Reasons every turn carries that do not block an offer (the Director's opening, the fan/Brain summary, the funnel line). */
export const INFO_LABELS=new Set(['Opening (the Director)','Fan','Brain','New script','Continue conversation without a new offer']);
const INFO_PATTERN=/^Turn \d+;/;
const DEAD_TURN=new Set(['cancelled','superseded','interrupted','rejected']);// replaced or never finished: not a turn
const NOT_SENT=new Set(['failed','cancelled']);

export type Rule='brain_blind'|'stuck_funnel'|'gone_quiet'|'watch_silent';
export interface Alarm {rule:Rule;creatorId:string;day:string;key:string;title:string;text:string;counts:Record<string,number|string>}
export interface WatchInput {now:number;creatorId:string;aiPaused:boolean;conversations:unknown[];jobs:unknown[];messages:unknown[]}
/** What the watch reads; Store has all of it. The dry-run tool passes a read-only reader with the same calls. */
export interface WatchReader {
  get<T>(kind:string,id:string):T|undefined;
  all<T>(kind:string,creatorId?:string):T[];
  createdSince<T>(kinds:string[],from:number):T[];
  byConversation<T>(kind:string,conversationId:string):T[];
}
type Notify=(n:{type:string;fan:string;conversationId:string})=>void;
export interface WatchOptions {now?:number;notify?:Notify;log?:(line:string)=>void;send?:boolean}

// ---- small readers that never throw ----
const rec=(x:unknown):Record<string,any>=>x&&typeof x==='object'&&!Array.isArray(x)?x as Record<string,any>:{};
const num=(x:unknown)=>typeof x==='number'&&Number.isFinite(x)?x:NaN;
const str=(x:unknown)=>typeof x==='string'?x:'';
const inWindow=(t:number,now:number)=>t>now-WINDOW_MS&&t<=now;
const isReal=(c:Record<string,any>)=>!!c.platform&&typeof c.platform==='object'&&!c.playground;
/** The reason label: the text before the first colon, trimmed and capped (code text, never the chat part after it). */
export const labelOf=(reason:unknown)=>str(reason).split(':')[0].trim().slice(0,80);

/** The owner's calendar day for a moment, as YYYY-MM-DD. */
export function dayOf(now:number,tz=WATCH_TZ){
  const p=new Intl.DateTimeFormat('en-CA',{timeZone:tz,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(now);
  const v=(t:string)=>p.find(x=>x.type===t)?.value??'00';return `${v('year')}-${v('month')}-${v('day')}`;
}

/** The numbers behind the three rules (the dry run prints these too). Pure. */
export function measure(input:WatchInput){
  const now=input.now;
  const convs=new Map<string,Record<string,any>>();
  for(const c of input.conversations){const r=rec(c);if(str(r.id)&&isReal(r))convs.set(r.id,r);}
  const jobs=input.jobs.map(rec).filter(j=>convs.has(str(j.conversationId)));
  // Rule 1: unique Brain readings (one reading can be copied onto several jobs), newest first, last N.
  const seen=new Set<string>(),readings:{at:number;uncertain:boolean;host:string}[]=[];
  for(const j of jobs){
    const b=rec(j.brain),cert=str(rec(b.output).certainty);if(cert!=='clear'&&cert!=='uncertain')continue;
    const at=Number.isFinite(num(b.at))?num(b.at):num(j.createdAt);if(!inWindow(at,now))continue;
    const key=`${str(b.messageId)||str(j.id)}|${at}`;if(seen.has(key))continue;seen.add(key);
    readings.push({at,uncertain:cert==='uncertain',host:str(b.provider).slice(0,40)||'unknown host'});
  }
  readings.sort((a,b)=>b.at-a.at);const lastN=readings.slice(0,BRAIN_LAST_N);
  const hosts=new Map<string,{n:number;u:number}>();
  for(const r of lastN){const h=hosts.get(r.host)??{n:0,u:0};h.n++;if(r.uncertain)h.u++;hosts.set(r.host,h);}
  const worst=[...hosts.entries()].sort((a,b)=>b[1].u/b[1].n-a[1].u/a[1].n||b[1].u-a[1].u||a[0].localeCompare(b[0]))[0];
  // Rule 2: finished reply turns at offer_ready, offers she sent (paid, not a mass PPV), the top blocking label.
  const stuck=jobs.filter(j=>j.kind==='reply'&&str(rec(j.decision).stage)===STUCK_STAGE&&!DEAD_TURN.has(str(j.status))&&inWindow(num(j.createdAt),now));
  const paid=(o:Record<string,any>)=>num(o.price)>0&&o.origin!=='mass'&&o.source!=='mass';
  const offerIds=new Set<string>();
  for(const j of jobs){const o=rec(rec(j.decision).offer);if(j.status==='sent'&&paid(o)&&inWindow(num(j.createdAt),now))offerIds.add(`job:${str(j.id)}`);}
  for(const c of convs.values())for(const o of Array.isArray(rec(c.state).offers)?rec(c.state).offers:[]){const r=rec(o);if(paid(r)&&inWindow(num(r.sentAt),now))offerIds.add(`msg:${str(r.messageId)||str(r.id)}`);}
  const labels=new Map<string,number>();
  for(const j of stuck){const rs=rec(j.decision).reasons;for(const l of new Set((Array.isArray(rs)?rs:[]).map(labelOf)))if(l&&!INFO_LABELS.has(l)&&!INFO_PATTERN.test(l))labels.set(l,(labels.get(l)??0)+1);}
  const topLabel=[...labels.entries()].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]))[0];
  // Rule 3: open chats (not paused, not in takeover): fan messages old enough to have had an answer, and her replies.
  const open=new Set([...convs.values()].filter(c=>!c.paused&&!c.takeover).map(c=>str(c.id)));
  let fan=0,ai=0;const fanChats=new Set<string>();
  for(const m of input.messages.map(rec)){
    const cid=str(m.conversationId),at=num(m.at);if(!open.has(cid)||!inWindow(at,now))continue;
    if(m.role==='fan'&&at<=now-QUIET_GRACE_MS){fan++;fanChats.add(cid);}
    else if(m.role==='ai'&&!NOT_SENT.has(str(m.status)))ai++;
  }
  return {readings:lastN.length,uncertain:lastN.filter(r=>r.uncertain).length,worstHost:worst?.[0],worstU:worst?.[1].u??0,worstN:worst?.[1].n??0,
    stuckTurns:stuck.length,offers:offerIds.size,topLabel:topLabel?.[0],topLabelCount:topLabel?.[1]??0,
    openChats:open.size,fanMessages:fan,fanChats:fanChats.size,aiReplies:ai,aiPaused:input.aiPaused};
}

/** The alarms this creator's data raises now. Pure: no store, no clock, no sends. */
export function checkSales(input:WatchInput):Alarm[]{
  const m=measure(input),day=dayOf(input.now),out:Alarm[]=[];
  const add=(rule:Rule,title:string,text:string,counts:Alarm['counts'])=>out.push({rule,creatorId:input.creatorId,day,key:`${input.creatorId}|${rule}|${day}`,title,text,counts});
  if(m.readings>=BRAIN_MIN_READINGS&&m.uncertain/m.readings>=BRAIN_UNCERTAIN_SHARE)
    add('brain_blind','Brain blind',`Brain blind: ${m.uncertain} of ${m.readings} latest Brain readings are uncertain (24 h). Worst AI host: ${m.worstHost}, ${m.worstU} of ${m.worstN} uncertain. An uncertain reading may not sell.`,
      {readings:m.readings,uncertain:m.uncertain,host:m.worstHost??'',hostUncertain:m.worstU,hostReadings:m.worstN});
  if(m.stuckTurns>=STUCK_MIN_TURNS&&m.offers<=STUCK_MAX_OFFERS)
    add('stuck_funnel','Stuck funnel',`Stuck funnel: ${m.stuckTurns} reply turns at stage ${STUCK_STAGE} and ${m.offers} offers sent (24 h). Top block: ${m.topLabel??'no reason given'}${m.topLabel?` (${m.topLabelCount})`:''}.`,
      {turns:m.stuckTurns,offers:m.offers,label:m.topLabel??'',labelCount:m.topLabelCount});
  if(!m.aiPaused&&m.fanMessages>=QUIET_MIN_FAN_MESSAGES&&m.aiReplies===0)
    add('gone_quiet','Gone quiet',`Gone quiet: ${m.fanMessages} fan messages on ${m.fanChats} open chats and 0 AI replies (24 h). The AI is on.`,
      {fanMessages:m.fanMessages,chats:m.fanChats,aiReplies:0});
  return out;
}

/** One creator's input: its real chats, its newest jobs (at most 500) and its open chats' newest messages. */
export function loadWatchInput(reader:WatchReader,creator:unknown,now:number,recentJobs?:unknown[]):WatchInput{
  const c=rec(creator),creatorId=str(c.id);
  // Live conversations, jobs and messages keep creator_id empty (measured Nov 29), so the creator is read from the data.
  const conversations=reader.all<unknown>('conversation').filter(x=>{const r=rec(x);return str(r.creatorId)===creatorId&&isReal(r);});
  const ids=new Set(conversations.map(x=>str(rec(x).id)));
  const jobs=(recentJobs??reader.createdSince<unknown>(['job'],now-WINDOW_MS)).filter(j=>{const r=rec(j);return ids.has(str(r.conversationId))&&num(r.createdAt)<=now;})
    .sort((a,b)=>(num(rec(b).createdAt)||0)-(num(rec(a).createdAt)||0)).slice(0,MAX_JOBS_PER_CREATOR);
  const messages=conversations.filter(x=>{const r=rec(x);return !r.paused&&!r.takeover;}).flatMap(x=>reader.byConversation<unknown>('message',str(rec(x).id)).slice(-MAX_MESSAGES_PER_CHAT));
  return {now,creatorId,aiPaused:rec(c.config).aiPaused===true,conversations,jobs,messages};
}

/** Raise one alarm: the key and the owner notification in one transaction (never one without the other), then the phones. */
function raise(store:Store,a:Alarm,who:string,now:number,notify?:Notify):boolean{
  const done=store.transaction(()=>{
    if(store.get(WATCH_KIND,a.key))return false;
    store.put(WATCH_KIND,a.key,{key:a.key,rule:a.rule,day:a.day,creatorId:a.creatorId,at:now,counts:a.counts},a.creatorId);
    const id=`sales-watch-${a.key}`;
    store.put('notification',id,{id,conversationId:'',fan:who,type:NOTICE_TYPE,rule:a.rule,reason:a.text,at:now,read:false},a.creatorId);
    store.audit('sales_watch_raised',{rule:a.rule,day:a.day},a.creatorId);
    return true;
  });
  if(done)try{notify?.({type:NOTICE_TYPE,fan:`Sales watch · ${who} · ${a.title}`,conversationId:''});}catch{/* a push never stops the watch */}
  return done;
}

/** The watch's own alarm: its previous heartbeat is older than HEARTBEAT_STALE_MS (it was not running). Pure. */
export function checkSilent(previous:unknown,now:number):Alarm|undefined{
  const at=num(rec(previous).at);if(!Number.isFinite(at)||now-at<=HEARTBEAT_STALE_MS)return undefined;// no heartbeat yet (first pass): nothing to compare
  const day=dayOf(now),hours=Math.round((now-at)/H);
  return {rule:'watch_silent',creatorId:'',day,key:`watch|watch_silent|${day}`,title:'Watch silent',
    text:`Sales watch silent: it had not run for ${hours} h (limit ${HEARTBEAT_STALE_MS/H} h). No sales alarm could raise in that time.`,counts:{hours,limitHours:HEARTBEAT_STALE_MS/H}};
}

/** One pass over every creator. With send:false it only reports (the dry run); otherwise it raises each new alarm once and
 *  overwrites the heartbeat (raising its own alarm first when the previous heartbeat is too old). */
export function runSalesWatch(store:Store|WatchReader,opts:WatchOptions={}){
  const now=opts.now??Date.now(),log=opts.log??((l:string)=>console.error(l)),send=opts.send??true;
  const result={raised:[] as Alarm[],found:[] as Alarm[],skipped:0,failed:0};let pages=0;
  try{
    if(send){const silent=checkSilent(store.get(HEARTBEAT_KIND,HEARTBEAT_ID),now);
      if(silent){result.found.push(silent);if(raise(store as Store,silent,'All pages',now,opts.notify))result.raised.push(silent);else result.skipped++;}}
    const creators=store.all<unknown>('creator').map(rec).filter(c=>str(c.id));pages=creators.length;
    const recent=store.createdSince<unknown>(['job'],now-WINDOW_MS);
    const errors:string[]=[];
    creators.forEach((c,i)=>{
      try{
        const alarms=checkSales(loadWatchInput(store,c,now,recent));result.found.push(...alarms);
        if(!send)return;
        for(const a of alarms){if(raise(store as Store,a,str(c.name).slice(0,40)||'Her page',now,opts.notify))result.raised.push(a);else result.skipped++;}
      }catch(e){result.failed++;errors.push(`#${i+1} ${(e as Error)?.name??'Error'}`);}
    });
    if(errors.length)log(`sales-watch: ${errors.length} creator(s) skipped, data unreadable (${errors.slice(0,5).join(', ')})`);
  }catch(e){result.failed++;log(`sales-watch: skipped, data unreadable (${(e as Error)?.name??'Error'})`);}
  if(send)try{(store as Store).put(HEARTBEAT_KIND,HEARTBEAT_ID,{id:HEARTBEAT_ID,at:now,pages,raised:result.raised.length,found:result.found.length,failed:result.failed} satisfies Heartbeat);}
  catch(e){if(!result.failed)log(`sales-watch: heartbeat not written (${(e as Error)?.name??'Error'})`);}// one log line at most; a missing heartbeat raises "Watch silent" on the next pass
  return result;
}

const lastRun=new WeakMap<object,number>();
/** The timer hook: at most every WATCH_EVERY_MS per store, not in the first minutes after a start, never throws. */
export function maybeRunSalesWatch(store:Store,opts:WatchOptions={}){
  const now=opts.now??Date.now();
  try{
    if(!store||typeof store!=='object')return undefined;
    const last=lastRun.get(store);
    if(last===undefined){lastRun.set(store,now-WATCH_EVERY_MS+FIRST_RUN_DELAY_MS);return undefined;}
    if(now-last<WATCH_EVERY_MS)return undefined;
    lastRun.set(store,now);
    return runSalesWatch(store,{...opts,now});
  }catch(e){try{(opts.log??console.error)(`sales-watch: hook failed (${(e as Error)?.name??'Error'})`);}catch{}return undefined;}
}
