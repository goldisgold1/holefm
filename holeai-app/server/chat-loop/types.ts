// The chat loop (plan docs/superpowers/plans/2026-11-22-chat-loop.md on the PC; Vincent Nov 22: "improve itself base on its chat and
// our chat ... loop itself until its so human and so lifely and sell like a real girl"). Its decided numbers live here, once.
// Samples are COUNTS, never calendar weeks ("once we do marketing the number is diff"): below a count a stat has no rate.

export const N={TRIAL_REPLIES:300,SETTINGS_OFFERS:60,FIRST_READ:50,FIRST_VERDICT:100,REPEAT_READ:30,RENEWAL_DUE:30,
  BLIND_PAIRS:80,JUDGE_LABELS:100,JUDGE_HELDOUT:50,
  /** FIX1201 TARGET: a week's Brain readings before the uncertain share has a rate (the sales watch reads the last 20 too). */
  BRAIN_READ:20} as const;
export const MARK={FIRST_PPV:0.12,REPEAT:0.30,BLIND_MAX_CORRECT:0.60,JUDGE_AGREE:0.80,STYLE_TOL:0.15,WHALE_USD:200,
  PRICE_MIN:10,PRICE_MAX:80,CANARY_SHARE:0.10,BOT_SHARE_MAX:0.5,REPEAT_DAYS:14} as const;
export const DAY=86_400_000;

export interface Stat {n:number;d:number;need:number;rate?:number;state:'collecting'|'read'|'verdict';text:string}
/** n of d, judged only once d reaches `need` (a read) or `verdictAt` (a verdict). Under `need`: counts only, no rate. */
export function stat(n:number,d:number,need:number,verdictAt?:number):Stat {
  if(d<need)return {n,d,need,state:'collecting',text:`still collecting ${d}/${need}`};
  const rate=Math.round(10000*n/d)/10000,state=verdictAt!==undefined&&d>=verdictAt?'verdict':'read';
  return {n,d,need,rate,state,text:`${n} of ${d} (${Math.round(rate*1000)/10}%)`};
}

/** Who sent the PPV a fan paid for: the AI (its message came from a job) or a person. */
export type Seller='ai'|'human';
/** A fan's chat: the AI alone, the AI then a person (the flow: the AI sells the first PPV, a chatter takes over), or people only. */
export type Path='ai'|'handoff'|'human';
export type LostTag='no_reply'|'rapport_stall'|'offer_ignored'|'haggle_lost'|'quiet_after_buying';
export type Layer='Funnel'|'Life'|'Brain'|'Director'|'Writer'|'Style'|'Delivery';
/** FIX1201: one week of Brain readings on judged Stacked chats (counts only): how many, how many uncertain, and how many of those
 *  the keyword reader gave because the model was slow or failed (pipeline.ts). `stat` has a rate from N.BRAIN_READ readings. */
export interface BrainWeek {week:string;readings:number;uncertain:number;keyword:number;stat:Stat}
export interface BrainLight {thisWeek:BrainWeek;lastWeek:BrainWeek;judged?:'thisWeek'|'lastWeek';status:'ok'|'red'|'collecting'}
