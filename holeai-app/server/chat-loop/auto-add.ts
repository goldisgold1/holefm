// Chat loop auto-add + freshness (plan Tasks 7 and 5-of-the-8-gaps). Replaces the approval queue (53 lines waited, 2 approved since
// October): the bot's best replies of the week join its examples by themselves when the batch passes the gate, each with a Remove
// on Vincent's weekly page. Her own lines must stay the majority of the bank, so the bot never drifts toward copying itself
// (playbook.ts also keeps her lines at 70%+ of what the writer is shown; that guard is untouched).
import type {Store} from '../store.ts';
import type {Conversation} from '../../shared/types.ts';
import {learnsFrom} from './attribution.ts';
import {LIVE_CAP,LIVE_KIND,liveExamples,type LiveExample} from '../live-learning.ts';
import {nearDuplicate,scoreReplies,weekStart} from '../learn-cycle.ts';
import {recordChange} from './changelog.ts';
import {dropFlagged,lineGate,type GateResult} from './gate.ts';
import {MARK} from './types.ts';

type Gate=(store:Store,creatorId:string,current:string[][],batch:string[][])=>Promise<GateResult>;
const PER_STEP=3,MIN_SCORE=0.6;

/** Bank level: the bot's learned examples against hers (her playbook from her imported chats, plus lines people typed live). */
export function botShare(store:Store,creatorId:string):{bot:number;hers:number;share:number} {
  const bot=liveExamples(store,creatorId).length;
  const hers=(store.get<{examples?:unknown[]}>('playbook',creatorId)?.examples?.length??0)+(store.get<{examples?:unknown[]}>('human_examples',creatorId)?.examples?.length??0);
  return {bot,hers,share:bot+hers?bot/(bot+hers):0};
}

/** Keys the owner already removed are never added again. */
function removedKeys(store:Store,creatorId:string):Set<string> {
  const out=new Set<string>();
  for(const c of store.all<{undo?:{ref:string};undoneAt?:number}>('chat_change',creatorId))if(c.undoneAt&&c.undo?.ref)for(const k of c.undo.ref.split(':').slice(1).join(':').split('|'))out.add(k);
  return out;
}

export async function autoAdd(store:Store,creatorId:string,now:number,gate:Gate=lineGate):Promise<{added:number;blocked:number}> {
  const bank=liveExamples(store,creatorId),bankText=bank.map(e=>e.her.join(' ')),gone=removedKeys(store,creatorId),perStep=new Map<string,number>();
  const picked:ReturnType<typeof scoreReplies>=[];
  // FIX1201 (owner rule: Telegram is low conversion with test fans, never mixed into learning): judged Stacked chats only; FIX1201b:
  // plus a Telegram chat the owner ticked (attribution.learnsFrom).
  const learns=new Set(store.all<Conversation>('conversation',creatorId).filter(learnsFrom).map(c=>c.id));
  for(const s of scoreReplies(store,creatorId,weekStart(now),now+1).filter(s=>learns.has(s.conversationId)&&s.score>=MIN_SCORE).sort((a,b)=>b.score-a.score)){
    const key=`loop:${s.jobId}`,text=s.her.join(' ');if(gone.has(key)||bank.some(e=>e.key===key))continue;
    if((perStep.get(s.step)??0)>=PER_STEP)continue;
    if(bankText.some(b=>nearDuplicate(b,text))||picked.some(p=>nearDuplicate(p.her.join(' '),text)))continue;
    picked.push(s);perStep.set(s.step,(perStep.get(s.step)??0)+1);
  }
  const flaggedOut=dropFlagged(store,creatorId,picked);picked.splice(0,picked.length,...flaggedOut.keep);
  if(!picked.length)return {added:0,blocked:flaggedOut.dropped};
  const {bot,hers}=botShare(store,creatorId),room=Math.max(0,Math.floor((MARK.BOT_SHARE_MAX*(bot+hers)-bot)/(1-MARK.BOT_SHARE_MAX)));
  const batch=picked.slice(0,room),blocked=picked.length-batch.length;
  if(!batch.length){store.audit('chat_loop_auto_add',{added:0,blocked},creatorId);return {added:0,blocked};}
  const result=await gate(store,creatorId,bank.map(e=>e.her),batch.map(s=>s.her));
  if(!result.passed){store.audit('chat_loop_auto_add',{added:0,blocked:picked.length,gate:'failed'},creatorId);return {added:0,blocked:picked.length};}
  const fresh:LiveExample[]=batch.map(s=>({live:true,key:`loop:${s.jobId}`,at:s.at,step:s.step,heat:s.heat,fan:s.fan,her:s.her,worked:Math.max(MIN_SCORE,s.score),chat:`loop:${s.conversationId}`} as LiveExample));
  store.put(LIVE_KIND,creatorId,{examples:[...liveExamples(store,creatorId),...fresh].sort((a,b)=>b.at-a.at).slice(0,LIVE_CAP)},creatorId);
  for(const e of fresh)recordChange(store,{at:now,creatorId,kind:'line_added',variable:`bank:${e.step}`,by:'loop',reason:`Scored ${e.worked.toFixed(2)} on what followed; batch passed the test set`,
    gate:{passed:true,score:Math.round(result.score*1000)/1000,baseline:Math.round(result.baseline*1000)/1000},undo:{type:'remove_line',ref:`${LIVE_KIND}:${e.key}`}});
  store.audit('chat_loop_auto_add',{added:fresh.length,blocked},creatorId);
  return {added:fresh.length,blocked};
}

/** Which bot lines the writer was shown how often is not recorded today (jobs record her voice lines and a count of her moves only),
 *  and recording it would mean editing the pinned engine. So nothing is called overused until it is on record. */
export function overused(_store:Store,_creatorId:string,_now:number):{key:string;uses:number}[]{return [];}
export function retire(store:Store,creatorId:string,now:number):number {
  const over=new Set(overused(store,creatorId,now).map(o=>o.key));if(!over.size)return 0;
  const bank=liveExamples(store,creatorId),keep=bank.filter(e=>!over.has(e.key));
  store.put(LIVE_KIND,creatorId,{examples:keep},creatorId);
  for(const e of bank.filter(e=>over.has(e.key)))recordChange(store,{at:now,creatorId,kind:'line_retired',variable:`bank:${e.step}`,by:'loop',reason:'Used too often (freshness)'});
  return bank.length-keep.length;
}
