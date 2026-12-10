// Learning from live sales (owner 2026-10-11, "learn from live sales, automatically"): when one of the bot's PPVs to a real fan
// resolves (he unlocked it, let it go or said no), what the bot sent around it becomes a live example in her playbook, in the
// same shape as her imported turns (server/playbook.ts PlayExample): the drop (her caption, his message before it; worked 1 if
// he unlocked it), her nudges while it waited (1 if it was unlocked), her answers to a haggle or a no (1 if a sale followed
// within 24h) and her thank-you after a sale (how well he answered). What really sells with her fans now rises in her playbook.
// Real fans only: a chat linked to the platform (Stacked pilot fans; local chats are test or sim chats), never a Playground
// chat, and only bubbles that really went out (a dry run, a cancelled or refused send never reached him). A simulated purchase
// is not a sale. Names and contact details are taken out like an import's. Stored per creator (the 600 most recent); routes
// return counts only. The ledger stays pure: the engine calls this after a delivery, the app after a purchase.
import type {Store} from './store.ts';
import {anonymize} from './chats.ts';
import {fixtureHeat} from './brain.ts';
import {JOKING} from './talk.ts';
import {FUNNEL_STEPS,stepOf,type FunnelStep,type PlayExample} from './playbook.ts';
import type {Conversation,Creator,Job,Message,OfferRecord} from '../shared/types.ts';
// FIX1201 (owner rule: Telegram is low conversion with test fans, never mixed into learning): judged Stacked chats only.
import {learnsFrom} from './chat-loop/attribution.ts';

const HOUR=3_600_000;
/** Store kind: one row per creator, {examples}. */
export const LIVE_KIND='live_examples';
/** The most recent live examples kept per creator. */
export const LIVE_CAP=600;
/**
 * The bot's own lines, not hers: one joins her playbook only once it worked (a sale, a reply), and ranks just under her own line
 * with the same score, so her voice leads and the bot never drifts toward itself.
 */
export const LIVE_WORKED=0.5,LIVE_TIE=0.05;
/** One fan cannot fill a step (like buildPlaybook's third of 60). */
const PER_CHAT=20;
/** Offers resolved longer ago than this are settled for good (a sale within 24h, his answer to her thank-you). */
const HORIZON=3*24*HOUR,SALE_WINDOW=24*HOUR,ANSWER_WINDOW=6*HOUR;
export interface LiveExample extends PlayExample {live:true;
  /** conversation:job, so a later outcome (a late unlock, a sale after her objection) replaces the example. */
  key:string;
  /** When her (last) bubble went out: the cap keeps the most recent. */
  at:number}

/** A real fan: a chat linked to the platform (pilot fans), never a Playground chat; local chats are test or sim chats. */
export const isRealFan=(conv:Conversation)=>!!conv.platform&&!conv.playground;
const heatOf=(xs:string[])=>fixtureHeat(xs.join(' ').toLowerCase().replace(/\b(?:babe|baby|bby|bb|hun|honey)\b/g,''));
const NO_TEXT=/^\[(?:sent media|empty message)\]$/;
/** Did he answer her message (sent at `at`) within 6h, and how much he said: 0 (silence) to 1, as for her imported turns. */
function answered(his:Message[],at:number):number {
  if(!his.length||his[0].at-at>ANSWER_WINDOW)return 0;
  const text=his.map(m=>m.content).join(' ');
  return Math.min(1,0.5+text.split(/\s+/).filter(Boolean).length/20+(JOKING.test(text)?0.2:0));
}

/**
 * Record what the bot's resolved offers in this chat taught. Idempotent: each example is keyed by her reply, so a later outcome
 * replaces it. Offers resolved in the last 3 days are looked at again (a sale within 24h can still turn an objection into a
 * winner). Never throws: learning must not break a delivery or a purchase. Returns how many examples were added or changed.
 */
export function learnLive(store:Store,conv:Conversation,now:number):number {
  try{
    if(!isRealFan(conv)||!learnsFrom(conv))return 0;// FIX1201b: judged Stacked chats, plus a Telegram chat the owner ticked
    const offers=conv.state.offers??[];
    const settled=offers.filter(o=>o.source!=='mass'&&o.status!=='sent'&&(o.resolvedAt??0)>=now-HORIZON);
    if(!settled.length)return 0;
    const rows=store.byConversation<Message>('message',conv.id).sort((a,b)=>a.at-b.at),legacy=new Map(rows.map((m,i)=>[m.id,i+1]));
    const msgs=rows.sort((a,b)=>(a.sequence??legacy.get(a.id)!)-(b.sequence??legacy.get(b.id)!)),idx=new Map(msgs.map((m,i)=>[m.id,i]));
    const creator=store.get<Creator>('creator',conv.creatorId);
    const names={fan:[conv.fan.name,conv.fan.nickname].filter(n=>n&&n!=='Fan'),her:[creator?.name??'',creator?.config.creatorName??''].filter(Boolean)};
    const clean=(xs:Message[])=>xs.map(m=>anonymize(m.content.trim(),names)).filter(b=>b&&!NO_TEXT.test(b));
    const jobs=new Map<string,Job|undefined>(),stepAt=(jobId:string)=>{if(!jobs.has(jobId))jobs.set(jobId,store.get<Job>('job',jobId));const job=jobs.get(jobId);return job?stepOf(job.decision,{intent:job.brain?.output.intent}):undefined;};
    const bubbles=(jobId:string)=>msgs.filter(m=>m.role==='ai'&&m.jobId===jobId);
    // Only a real sale counts (a Stacked payment, or one the team linked); the simulator's unlock does not.
    const saleAt=(o:OfferRecord)=>{const p=o.status==='unlocked'?store.get<{at:number;simulated?:boolean}>('purchase',o.messageId):undefined;return p&&p.simulated===false?p.at:undefined;};
    const sales=offers.map(saleAt).filter((t):t is number=>t!==undefined),saleWithin=(at:number)=>sales.some(t=>t>at&&t-at<=SALE_WINDOW);
    const example=(jobId:string,step:FunnelStep,worked:number,extra:{sold?:boolean;price?:number}={}):LiveExample|undefined=>{
      const mine=bubbles(jobId);if(!mine.length||!mine.every(m=>m.platformStatus==='sent'))return undefined;
      const her=clean(mine).slice(0,5).map(b=>b.slice(0,200));if(!her.length)return undefined;
      const his:Message[]=[];for(let k=idx.get(mine[0].id)!-1;k>=0&&msgs[k].role==='fan';k--)his.unshift(msgs[k]);
      const fan=clean(his).slice(-4).map(b=>b.slice(0,200));
      return {step,heat:Math.max(heatOf(her),heatOf(fan)),fan,her,worked:Number(Math.min(1,Math.max(0,worked)).toFixed(2)),...extra,chat:`live:${conv.id}`,live:true,key:`${conv.id}:${jobId}`,at:mine.at(-1)!.at};
    };
    const found=new Map<string,LiveExample>(),add=(e?:LiveExample)=>{if(e)found.set(e.key,e);};
    // Every PPV in the chat (hers or a mass one) ends the window of the one before it.
    const ppvAt=msgs.flatMap((m,i)=>m.offer&&m.offer.price>0?[i]:[]);
    for(const o of settled){
      const i=idx.get(o.messageId),m=i===undefined?undefined:msgs[i];if(i===undefined||!m||m.role!=='ai'||!m.jobId)continue;
      const soldAt=saleAt(o),sold=soldAt!==undefined;
      if(o.status==='unlocked'&&!sold)continue;
      // The drop itself; a deal or a cheaper version is her answer to his haggle (did a sale follow).
      const step=stepAt(m.jobId);
      if(step==='haggle'||step==='objection')add(example(m.jobId,step,sold||saleWithin(m.at)?1:0,{sold,price:o.price}));
      else add(example(m.jobId,'drop',sold?1:0,{sold,price:o.price}));
      // While it waited, and her answer to the message that closed it (a no is read before she answers it).
      const next=ppvAt.find(k=>k>i)??msgs.length,closedAt=o.resolvedAt??now;
      let end=next;for(let k=i+1;k<next;k++)if(msgs[k].role==='fan'&&msgs[k].at>closedAt){end=k;break;}
      for(const jobId of new Set(msgs.slice(i+1,end).filter(x=>x.role==='ai'&&x.jobId&&x.jobId!==m.jobId).map(x=>x.jobId!))){
        const s=stepAt(jobId);
        if(s==='nudge')add(example(jobId,'nudge',sold?1:0));
        else if(s==='haggle'||s==='objection')add(example(jobId,s,saleWithin(bubbles(jobId)[0].at)?1:0));
      }
      // Her thank-you after he bought it: did he answer it (her own ping in between does not count as his answer).
      if(soldAt===undefined)continue;
      const pay=msgs.slice(i+1,next).find(x=>x.role==='ai'&&x.jobId&&x.at>=soldAt&&stepAt(x.jobId)==='payoff');
      if(!pay?.jobId)continue;
      const last=bubbles(pay.jobId).at(-1)!,first=msgs.findIndex((x,k)=>k>idx.get(last.id)!&&x.role==='fan'),his:Message[]=[];
      for(let k=first;k>=0&&k<msgs.length&&msgs[k].role==='fan';k++)his.push(msgs[k]);
      add(example(pay.jobId,'payoff',answered(his,last.at)));
    }
    return found.size?saveLive(store,conv.creatorId,[...found.values()]):0;
  }catch{return 0;}
}

/** Upsert by key, keep the most recent LIVE_CAP; writes only when a kept example changed. */
function saveLive(store:Store,creatorId:string,fresh:LiveExample[]):number {
  const before=liveExamples(store,creatorId),old=new Map(before.map(e=>[e.key,e])),by=new Map(old);
  for(const e of fresh)by.set(e.key,e);
  const examples=[...by.values()].sort((a,b)=>b.at-a.at).slice(0,LIVE_CAP),kept=new Set(examples.map(e=>e.key));
  const changed=fresh.filter(e=>kept.has(e.key)&&JSON.stringify(old.get(e.key))!==JSON.stringify(e)).length;
  if(changed||examples.length!==before.length)store.put(LIVE_KIND,creatorId,{examples,at:Date.now()},creatorId);
  return changed;
}
/** Her live examples as stored (most recent first). */
/** FIX1202 C-CB04 (decision A25, Vincent Dec 1: Telegram stays out of her learning; his per-chat tick brings a chat back): whether a
 *  stored line's chat (`live:<id>`, `queue:<id>`, `loop:<id>`) is one she learns from now (attribution.learnsFrom). Read-time filter:
 *  the stored bank is never changed, so ticking a chat brings its lines back. A chat no longer on record stays in (it cannot be told). */
export function chatLearns(store:Store):(chat?:string)=>boolean {
  const memo=new Map<string,boolean>();
  return chat=>{const id=chat?chat.slice(chat.indexOf(':')+1):'';if(!id)return true;
    if(!memo.has(id)){const c=store.get<Conversation>('conversation',id);memo.set(id,!c||learnsFrom(c));}
    return memo.get(id)!;};
}
export const liveExamples=(store:Store,creatorId:string):LiveExample[]=>store.get<{examples:LiveExample[]}>(LIVE_KIND,creatorId)?.examples??[];
/** Her live examples for the playbook (server/playbook.ts playbookOf): one that worked gets a small bonus so it outranks an
 *  imported one with the same score; one fan gives at most 20 a step (the most recent). No 70% split: the human test only
 *  cuts her imported chats. */
export function liveExamplesOf(store:Store,creatorId:string):PlayExample[] {
  const taken=new Map<string,number>(),out:PlayExample[]=[],learns=chatLearns(store);
  for(const e of liveExamples(store,creatorId)){
    if(e.worked<LIVE_WORKED)continue;
    if(!learns(e.chat))continue;// FIX1202 C-CB04: a line from a chat she no longer learns from is skipped when read, never deleted
    const k=`${e.step}:${e.chat}`,n=taken.get(k)??0;if(n>=PER_CHAT)continue;taken.set(k,n+1);
    out.push({...e,worked:Number((e.worked-LIVE_TIE).toFixed(2))});
  }
  return out;
}
/** Counts only, for the dashboard: live examples per step, and how many worked (a drop that sold, a nudge before a sale…). */
export function liveCounts(store:Store,creatorId:string):{live:Partial<Record<FunnelStep,number>>;liveWorked:Partial<Record<FunnelStep,number>>} {
  const all=liveExamples(store,creatorId),count=(f:(e:LiveExample)=>boolean)=>Object.fromEntries(FUNNEL_STEPS.map(s=>[s,all.filter(e=>e.step===s&&f(e)).length]).filter(([,n])=>n)) as Partial<Record<FunnelStep,number>>;
  return {live:count(()=>true),liveWorked:count(e=>e.worked>=0.5)};
}
