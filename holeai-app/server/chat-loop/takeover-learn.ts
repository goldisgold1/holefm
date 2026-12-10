// Chat loop: learn from people (plan Task 8). Vincent Nov 22: "automatically feed from my chats from sales shift"; the flow is the AI
// sells the first PPV, then a chatter takes over, so what people type after that is the best repeat-PPV playbook there is.
// Rules: only messages a person typed (role 'human'; the bot's own bubbles never), never a mass send, never a held-out chat (those
// are the test set), never lines with money, links or contact details (learn.ts UNUSABLE), names taken out. Local store only:
// no Stacked or Telegram call. Owner-typed Telegram Business messages are stored as role 'human' only for pilot-allowed chats
// (telegram-sync.ts), so `readable` says how many chats per platform were actually read.
import type {Store} from '../store.ts';
import type {Conversation,Message} from '../../shared/types.ts';
import type {FunnelStep} from '../playbook.ts';
import {isRealFan} from '../live-learning.ts';
import {UNUSABLE} from '../learn.ts';
import {anonymize} from '../chats.ts';
import {judgedChat,learnsFrom,salesOf,tipsOf} from './attribution.ts';
import {txOf} from './scoreboard.ts';
import {dropFlagged,heldOut,runGate} from './gate.ts';
import {nearDuplicate} from '../learn-cycle.ts';
import {HUMAN_KIND,humanExamples,type HumanExample} from './human-bank.ts';
import {recordChange} from './changelog.ts';
import {DAY} from './types.ts';

const MIN=60_000,HOUR=60*MIN,FAN_BEFORE=30*MIN,ANSWER=6*HOUR,SOLD_WITHIN=24*HOUR,DRAFT_WINDOW=10*MIN,SHIFT_IDLE=30*MIN,CAP=1200;

export interface HumanLine {key:string;creatorId:string;conversationId:string;platform:'stacked'|'telegram';step:FunnelStep;
  fan:string[];her:string[];worked:number;at:number;afterAiSale:boolean}

const sortMsgs=(xs:Message[])=>[...xs].sort((a,b)=>a.at-b.at||a.id.localeCompare(b.id));
function purchasesOf(store:Store,id:string){return store.byConversation<{messageId:string;at:number;price:number;simulated:boolean;conversationId:string}>('purchase',id);}

export function humanLines(store:Store,conv:Conversation,now:number,from=0,to=Infinity):HumanLine[] {
  // FIX1201 (owner rule: Telegram is low conversion with test fans, never mixed into learning): judged Stacked chats only; FIX1201b:
  // plus a Telegram chat the owner ticked (attribution.learnsFrom).
  if(!isRealFan(conv)||!learnsFrom(conv)||heldOut(conv.id))return [];
  const fan=conv.fan as unknown as {ageStatus?:string;consent?:string;name?:string;nickname?:string};
  if(fan?.ageStatus==='underage'||fan?.consent==='withdrawn')return [];
  const msgs=sortMsgs(store.byConversation<Message>('message',conv.id)),sales=salesOf(conv,msgs,purchasesOf(store,conv.id));
  // FIX1201 (owner 2026-10-11: a tip counts as buying): his real tips, dated when Stacked says he paid, as the chat loop's money is.
  const tippedAt=tipsOf(conv,store.byConversation<{conversationId:string;amountUsd:number;at:number;simulated?:boolean;transactionId?:string}>('tip',conv.id),txOf(store)).map(t=>t.at);
  const firstAiSale=sales.find(s=>s.seller==='ai')?.at,names={fan:[fan?.name,fan?.nickname].filter((x):x is string=>!!x&&x.length>=3),her:[]};
  const out:HumanLine[]=[];
  msgs.forEach((m,i)=>{
    if(m.role!=='human'||m.at<from||m.at>to||m.at>now||!m.content?.trim())return;
    const prev=msgs.slice(0,i).reverse(),lastFan=prev.find(x=>x.role==='fan');
    if(!lastFan||m.at-lastFan.at>FAN_BEFORE)return;                       // a reply to him, not a broadcast
    if(m.offer?.origin==='mass')return;
    if(UNUSABLE.test(m.content))return;
    const fanRun:string[]=[];for(const x of prev){if(x.role!=='fan')break;fanRun.unshift(x.content);}
    const after=msgs.slice(i+1),his=after.filter(x=>x.role==='fan'&&x.at-m.at<=ANSWER);
    const sold=sales.some(s=>s.at>m.at&&s.at-m.at<=SOLD_WITHIN&&s.seller==='human')||tippedAt.some(t=>t>m.at&&t-m.at<=SOLD_WITHIN);
    const words=his.map(x=>x.content).join(' ').split(/\s+/).filter(Boolean).length;
    const worked=sold?1:his.length?Math.min(0.95,0.5+words/20):0;
    const afterAiSale=firstAiSale!==undefined&&m.at>firstAiSale;
    out.push({key:`human:${m.id}`,creatorId:conv.creatorId,conversationId:conv.id,platform:conv.platform!.kind,
      step:m.offer?'drop':afterAiSale||sales.some(s=>s.at<m.at)?'aftercare':'chat',
      fan:fanRun.slice(-2).map(t=>anonymize(t,names).slice(0,300)),her:[anonymize(m.content,names)],worked,at:m.at,afterAiSale});
  });
  return out;
}

export interface DraftPair {id:string;creatorId:string;conversationId:string;jobId:string;bot:string[];human:string[];at:number}
/** The bot drafted, a person did not send it and typed their own within 10 minutes: "bot vs you" for the judge (Task 10). */
export function draftPairs(store:Store,conv:Conversation):DraftPair[] {
  const msgs=sortMsgs(store.byConversation<Message>('message',conv.id)),byJob=new Map<string,Message[]>();
  for(const m of msgs)if(m.role==='ai'&&m.jobId&&(m.platformStatus==='cancelled'||m.status==='cancelled'||m.status==='rejected'))(byJob.get(m.jobId)??byJob.set(m.jobId,[]).get(m.jobId)!).push(m);
  const out:DraftPair[]=[];
  for(const [jobId,bubbles] of byJob){const last=bubbles.at(-1)!.at,h=msgs.filter(m=>m.role==='human'&&m.at>=bubbles[0].at&&m.at-last<=DRAFT_WINDOW);
    if(h.length)out.push({id:`${conv.id}:${jobId}`,creatorId:conv.creatorId,conversationId:conv.id,jobId,bot:bubbles.map(b=>b.content),human:h.map(x=>x.content),at:h[0].at});}
  for(const p of out)store.put('chat_pair_draft',p.id,p,conv.creatorId);
  return out;
}

/** Team shifts (clock-in rows) idle for 30+ minutes that were not fed yet. */
export function shiftEnded(store:Store,now:number):{id:string;userId:string;from:number;to:number}[] {
  return store.all<{id:string;userId:string;clockIn:number;lastSeen:number}>('shift')
    .filter(s=>s.lastSeen&&now-s.lastSeen>=SHIFT_IDLE&&!store.get('meta',`chat_loop_shift_fed:${s.id}:${s.lastSeen}`))
    .map(s=>({id:s.id,userId:s.userId,from:s.clockIn,to:s.lastSeen}));
}
export function markShiftFed(store:Store,shift:{id:string;to:number},now:number){store.put('meta',`chat_loop_shift_fed:${shift.id}:${shift.to}`,{at:now});}

/** People's lines are the reference for "sounds like her", so they are checked only against Vincent's flags (never added when one
 *  is close to a reply he flagged), then join the bank as hers with a Remove on the weekly page. */
export async function feedShift(store:Store,creatorId:string,from:number,to:number,now:number):Promise<{chats:number;lines:number;pairs:number;readable:{stacked:number;telegram:number}}> {
  // FIX1201: judged Stacked chats only, so neither her bank nor the "bot vs you" pairs take a Telegram or test-fan chat; FIX1201b: plus
  // a Telegram chat the owner ticked (attribution.learnsFrom), counted in `readable.telegram`.
  const convs=store.all<Conversation>('conversation',creatorId).filter(c=>isRealFan(c)&&learnsFrom(c)),have=humanExamples(store,creatorId),keys=new Set(have.map(e=>e.key));
  const removed=new Set(store.all<{undo?:{ref:string};undoneAt?:number}>('chat_change',creatorId).filter(c=>c.undoneAt&&c.undo?.ref.startsWith(`${HUMAN_KIND}:`)).flatMap(c=>c.undo!.ref.slice(HUMAN_KIND.length+1).split('|')));
  const readable={stacked:0,telegram:0};let pairs=0;const fresh:HumanLine[]=[];
  for(const c of convs){
    const ls=humanLines(store,c,now,from,to);if(ls.length)readable[c.platform!.kind]++;
    // "Bot vs you" pairs feed the blind human-score KPI (human-score.ts): judging, so Stacked judged chats only, ticked or not.
    if(judgedChat(c))pairs+=draftPairs(store,c).filter(p=>p.at>=from&&p.at<=to).length;
    for(const l of ls)if(!keys.has(l.key)&&!removed.has(l.key)&&!have.some(h=>nearDuplicate(h.her.join(' '),l.her.join(' ')))&&!fresh.some(f=>nearDuplicate(f.her.join(' '),l.her.join(' '))))fresh.push(l);
  }
  // one line close to a reply Vincent flagged is dropped on its own; it never blocks the rest of the batch
  const out=dropFlagged(store,creatorId,fresh);fresh.splice(0,fresh.length,...out.keep);
  if(out.dropped)store.audit('chat_loop_human_flag_drop',{dropped:out.dropped},creatorId);
  if(fresh.length){
    let on=false;const flagged=(m:{flagged?:string[]})=>fresh.some(l=>l.her.some(h=>(m.flagged??[]).some(f=>nearDuplicate(h,f))));
    const g=await runGate(store,creatorId,{kind:'lines',apply:()=>{on=true;},revert:()=>{on=false;}},{capUsd:0,reply:async()=>[],judge:async m=>m.source==='flag'&&on&&flagged(m)?0:1});
    if(!g.passed){store.audit('chat_loop_human_feed',{lines:0,blocked:fresh.length,flagsFailed:g.flagsFailed.length},creatorId);return {chats:convs.length,lines:0,pairs,readable};}
    const add:HumanExample[]=fresh.map(l=>({key:l.key,at:l.at,step:l.step,heat:0,fan:l.fan,her:l.her,worked:l.worked,chat:`human:${l.conversationId}`,afterAiSale:l.afterAiSale,platform:l.platform}));
    store.put(HUMAN_KIND,creatorId,{examples:[...have,...add].sort((a,b)=>b.at-a.at).slice(0,CAP)},creatorId);
    recordChange(store,{at:now,creatorId,kind:'line_added',variable:'bank:human',by:'loop',count:add.length,
      reason:`${add.length} line${add.length===1?'':'s'} people typed (${add.filter(a=>a.afterAiSale).length} after the AI's first sale)`,undo:{type:'remove_line',ref:`${HUMAN_KIND}:${add.map(a=>a.key).join('|')}`}});
  }
  store.audit('chat_loop_human_feed',{lines:fresh.length,pairs,stacked:readable.stacked,telegram:readable.telegram},creatorId);
  return {chats:convs.length,lines:fresh.length,pairs,readable};
}

/** The cycle step: every ended shift, and as a fallback everything since the last feed (people chat outside clock-ins too). */
export async function humanFeedStep(store:Store,creatorId:string,now:number){
  for(const sh of shiftEnded(store,now)){await feedShift(store,creatorId,sh.from,sh.to,now);markShiftFed(store,sh,now);}
  const last=store.get<{at:number}>('meta',`chat_loop_human_fed:${creatorId}`)?.at??0;
  const r=await feedShift(store,creatorId,last?last-DAY:0,now,now);store.put('meta',`chat_loop_human_fed:${creatorId}`,{at:now},creatorId);
  return r;
}
