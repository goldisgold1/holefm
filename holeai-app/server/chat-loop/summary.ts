// Chat loop summary (plan Task 4): one counts-only meta row per model, `chat_loop_summary:<creatorId>`. hole.fm reads it read-only
// from the sqlite file (the Board card, Bird's-eye). Never a message, a name or a key: numbers, states and "still collecting n/N".
import type {Store} from '../store.ts';
import {load,kpis,cohorts,itemStats,fanRows,dayOf,type Kpis,type Cohort,type ItemStat,type FanRow,type Loaded} from './scoreboard.ts';
import {judgedChat} from './attribution.ts';
import {changesSince} from './changelog.ts';
import {liveExamples} from '../live-learning.ts';
import {humanExamples} from './human-bank.ts';
import type {Conversation} from '../../shared/types.ts';
import {DAY,N,stat,type BrainLight,type LostTag,type Stat} from './types.ts';

export interface ChatLoopSummary {v:1;at:number;creatorId:string;fans:Kpis['fans'];
  /** CHATLEARN PKG 1129: every rate is Stacked only; these are kept apart. */
  other:Kpis['other'];noChat:Kpis['noChat'];firstPpv:Kpis['firstPpv'];repeat:Kpis['repeat'];
  /** FIX1201: after the fee, tips counted (perFanUsd = (ppvUsd + tipUsd) / fans); feeMissing = sales counted pre-fee (no figure). */
  whales:{n:number;usd:200};revenue:{ppvUsd:number;tipUsd:number;perFanUsd:number|null;aiUsd:number;humanUsd:number;feeMissing:number};
  human:{blind:Stat;judge:{calibrated:boolean;agree:Stat;score:number|null};style:{within:number;of:number}|null;botAsksPer1000:number|null;fanMsgs:number};
  cost:{aiSpendUsd:number|null;perSaleUsd:number|null;perRevenueUsd:number|null};
  loop:{changesThisWeek:number;trials:number;canary:number;lostThisWeek:number;proposals:number;reviewDue:boolean;lastCycleAt:number;reviewedAt?:number};
  lost:Record<LostTag,number>;readable:{stacked:number;telegram:number};
  /** FIX1201: the Brain light (uncertain readings this week and last, counts with their rate); null when it could not be read. */
  brain:BrainLight|null;
  /** By the week fans arrived (hole.fm maps weeks to position versions) and by PPV item (hash + price). */
  cohorts:Cohort[];items:ItemStat[];
  /** One counts-only row per fan (arrival day, PPV money in his first 7/14/30 days, whale): the money gate per position. */
  fanRows:FanRow[];
  /** FIX1202 C-CB02: what she sold alone today (a HUD row can read it). */
  aiToday:AiToday;
  /** FIX1202 H19: lines she learned this week by channel, and the stored Telegram lines the read filter leaves out (counts only). */
  learned:Learned}
/** FIX1202 H19 (proof of the Dec 1 Stacked-only learning on real chats without reading a chat): lines that joined her banks this week
 *  (the bot's lines and lines people typed) from Stacked chats and from Telegram chats the owner ticked, and how many stored lines come
 *  from unticked Telegram chats (left out when read, decision A25). */
export interface Learned {week:string;stacked:number;telegramTicked:number;telegramLeftOut:number}
export function learnedByChannel(store:Store,creatorId:string,now:number):Learned {
  const week=weekOf(now),seen=new Map<string,'stacked'|'telegramTicked'|'telegramLeftOut'|'other'>();
  const channel=(chat?:string)=>{const id=chat?chat.slice(chat.indexOf(':')+1):'';
    if(!seen.has(id)){const c=store.get<Conversation&{learn?:boolean}>('conversation',id),k=c?.platform?.kind;
      seen.set(id,!c||c.playground?'other':k==='stacked'?'stacked':k==='telegram'?(c.learn===true?'telegramTicked':'telegramLeftOut'):'other');}
    return seen.get(id)!;};
  const out:Learned={week:new Date(week).toISOString().slice(0,10),stacked:0,telegramTicked:0,telegramLeftOut:0};
  for(const e of [...liveExamples(store,creatorId),...humanExamples(store,creatorId)]){const c=channel(e.chat);
    if(c==='telegramLeftOut')out.telegramLeftOut++;else if(c!=='other'&&e.at>=week)out[c]++;}
  return out;
}
/** FIX1202 C-CB02 (Nov 29 leftover: "a HUD number 'dollars she sold alone today' with a zero alarm"): PPVs her own message carried
 *  (seller 'ai'), on judged Stacked chats, after the fee, on today's UTC day (the loop's day), with the 7 days before. alarm: 'ok' she sold
 *  today; 'zero' $0 today after a day with a sale in the 7 before (a drop worth a look); 'quiet' $0 today and the 7 before; 'never' she
 *  has never sold alone (the doctor's "never worked" covers it, so no daily alarm). */
export interface AiToday {day:string;usd:number;sales:number;last7:{day:string;usd:number}[];alarm:'ok'|'zero'|'quiet'|'never'}
export function aiToday(loaded:Loaded[],now:number):AiToday {
  const sales=loaded.flatMap(l=>l.sales.filter(s=>s.seller==='ai'&&s.at<=now)),on=(d:string)=>sales.filter(s=>dayOf(s.at)===d);
  const usdOn=(d:string)=>Math.round(100*on(d).reduce((a,s)=>a+s.usd,0))/100,day=dayOf(now);
  const last7=Array.from({length:7},(_,i)=>dayOf(now-(i+1)*DAY)).map(d=>({day:d,usd:usdOn(d)})),today=on(day);
  return {day,usd:usdOn(day),sales:today.length,last7,alarm:today.length?'ok':!sales.length?'never':last7.some(x=>x.usd>0)?'zero':'quiet'};
}

/** Monday 00:00 UTC of the week `t` is in. */
export function weekOf(t:number){const d=new Date(t);d.setUTCHours(0,0,0,0);return d.getTime()-((d.getUTCDay()+6)%7)*DAY;}
export const reviewedAt=(store:Store,creatorId:string)=>store.get<{at:number}>('meta',`chat_loop_reviewed:${creatorId}`)?.at;

/** The parts later tasks fill (human score, cost, lost chats, trials, proposals). Each is optional and fails soft. */
export const parts:{
  human?:(s:Store,c:string,now:number)=>ChatLoopSummary['human'];
  cost?:(s:Store,c:string,now:number)=>ChatLoopSummary['cost'];
  lost?:(s:Store,c:string,now:number)=>{counts:Record<LostTag,number>;thisWeek:number};
  trials?:(s:Store,c:string,now:number)=>{trials:number;canary:number};
  proposals?:(s:Store,c:string)=>number;
  brain?:(s:Store,c:string,now:number)=>BrainLight;
}={};
const soft=<T>(f:(()=>T)|undefined,fallback:T):T=>{if(!f)return fallback;try{return f();}catch{return fallback;}};

export function writeSummary(store:Store,creatorId:string,now:number):ChatLoopSummary {
  const everyone=load(store,creatorId),loaded=everyone.filter(l=>judgedChat(l.conv)),k=kpis(store,creatorId,now,everyone),week=weekOf(now),seen=reviewedAt(store,creatorId);
  const noLost:Record<LostTag,number>={no_reply:0,rapport_stall:0,offer_ignored:0,haggle_lost:0,quiet_after_buying:0};
  const lost=soft(parts.lost&&(()=>parts.lost!(store,creatorId,now)),{counts:noLost,thisWeek:0});
  const trials=soft(parts.trials&&(()=>parts.trials!(store,creatorId,now)),{trials:0,canary:0});
  const sum:ChatLoopSummary={v:1,at:now,creatorId,fans:k.fans,other:k.other,noChat:k.noChat,firstPpv:k.firstPpv,repeat:k.repeat,
    whales:{n:k.whales,usd:200},revenue:{ppvUsd:k.ppvUsd,tipUsd:k.tipUsd,perFanUsd:k.perFanUsd,aiUsd:k.usdAi,humanUsd:k.usdHuman,feeMissing:k.feeMissing},
    human:soft(parts.human&&(()=>parts.human!(store,creatorId,now)),{blind:stat(0,0,N.BLIND_PAIRS),judge:{calibrated:false,agree:stat(0,0,N.JUDGE_HELDOUT),score:null},style:null,botAsksPer1000:null,
      fanMsgs:loaded.reduce((a,l)=>a+l.msgs.filter(m=>m.role==='fan').length,0)}),
    cost:soft(parts.cost&&(()=>parts.cost!(store,creatorId,now)),{aiSpendUsd:null,perSaleUsd:null,perRevenueUsd:null}),
    loop:{changesThisWeek:changesSince(store,creatorId,week).filter(c=>c.by==='loop').length,trials:trials.trials,canary:trials.canary,lostThisWeek:lost.thisWeek,
      proposals:soft(parts.proposals&&(()=>parts.proposals!(store,creatorId)),0),reviewDue:!seen||seen<week,lastCycleAt:now,...(seen?{reviewedAt:seen}:{})},
    lost:lost.counts,brain:soft(parts.brain&&(()=>parts.brain!(store,creatorId,now)),null),
    readable:{stacked:everyone.filter(l=>l.conv.platform?.kind==='stacked').length,telegram:everyone.filter(l=>l.conv.platform?.kind==='telegram').length},
    cohorts:cohorts(loaded,now),items:itemStats(loaded,now),fanRows:fanRows(loaded,now),aiToday:aiToday(loaded,now),learned:learnedByChannel(store,creatorId,now)};
  store.put('meta',`chat_loop_summary:${creatorId}`,sum,creatorId);
  return sum;
}
