// Chat loop attribution (plan Task 2). Pure: plain arrays in, no Store. The rules Vincent set on Nov 22:
//  - an offer is the AI's when the message that carried it was written by the AI (role 'ai' with a job), else a person's;
//  - the flow is: the AI chats and sells the first PPV, then a human chatter takes over; the AI keeps its first sale's credit;
//  - a takeover is the first message a person typed after the AI had written (never the conv.takeover flag alone: safety, whale,
//    refund and consent hand-offs set it too, and a PATCH can reset it). Once taken over, a chat never flips back to 'ai'.
import type {Conversation,Message,OfferRecord} from '../../shared/types.ts';
import type {Path,Seller} from './types.ts';
import {paidFan} from '../rules.ts';

const byAt=(a:Message,b:Message)=>a.at-b.at||a.id.localeCompare(b.id);
const isAi=(m:Message|undefined)=>!!m&&m.role==='ai'&&!!m.jobId;

export function sellerOf(offer:Pick<OfferRecord,'messageId'>,msgs:Message[]):Seller {
  return isAi(msgs.find(m=>m.id===offer.messageId))?'ai':'human';
}

/** When a person took the chat over from the AI: the first human message after the AI's first message (and after the platform link,
 *  so imported history and welcome messages never count). Undefined when no person wrote after the AI. */
export function takeoverAt(conv:Pick<Conversation,'platform'>,msgs:Message[]):number|undefined {
  const linked=conv.platform?.linkedAt??0,sorted=[...msgs].sort(byAt);
  const firstAi=sorted.find(m=>isAi(m)&&m.at>=linked);if(!firstAi)return undefined;
  return sorted.find(m=>m.role==='human'&&m.at>firstAi.at&&m.at>=linked)?.at;
}

export function pathAt(conv:Pick<Conversation,'platform'>,msgs:Message[],at:number):Path {
  const linked=conv.platform?.linkedAt??0,upTo=msgs.filter(m=>m.at<=at&&m.at>=linked);
  const tk=takeoverAt(conv,msgs);if(tk!==undefined&&at>=tk)return 'handoff';
  if(upTo.some(isAi))return 'ai';
  return upTo.some(m=>m.role==='human')?'human':'ai';
}

export interface Sale {offerId:string;at:number;usd:number;seller:Seller;
  /** FIX1201: false when Stacked's after-fee amount is not on record for this sale, so its pre-fee amount was counted. */
  afterFee?:boolean}
// FIX1201 (audit Dec 1: tips were 61% of November's NET and invisible to her). Her money is counted after the fee, from Stacked's
// own figure: Transaction.netCreatorUnitAmount, "creator take-home after platform, agency, and affiliate fees" (Stacked OpenAPI),
// which stacked-sync.ts keeps on the transaction's stacked_tx row. Never a guessed fee: without it the pre-fee amount is counted
// and the sale says so (afterFee false).
/** The money facts stacked-sync keeps on a Stacked transaction row (cents, as Stacked sends them). */
export interface TxMoney {buyerUserId?:string;paidUnitAmount?:number;netCreatorUnitAmount?:number;currency?:string;occurredAt?:string;type?:string}
/** Reads a transaction row's money facts by transaction id (scoreboard.ts passes the store's stacked_tx rows). */
export type TxOf=(transactionId:string|undefined)=>TxMoney|undefined;
/** Stacked's after-fee amount in USD, or undefined when the row does not carry it. */
export const afterFeeUsd=(t:TxMoney|undefined):number|undefined=>{
  if(t?.netCreatorUnitAmount===undefined||t.netCreatorUnitAmount===null)return undefined;const n=Number(t.netCreatorUnitAmount);return Number.isFinite(n)?n/100:undefined;};
/** A real tip from the fan (owner 2026-10-11: a tip counts as buying). Money only: never a PPV, never in a PPV rate. */
export interface Tip {at:number;usd:number;afterFee:boolean}
/** CHATLEARN PKG 1129 (Vincent Nov 29: chat numbers "only apply to stacked plz the telegram are low cvr and some of them were test
 *  fans"; "No follower we didnt enable that on stacked"): the chats every rate is judged on. Stacked, never Playground; a non-subscriber
 *  flag is a test fan, an expired member or a wrong flag (unknown counts as a subscriber). Telegram and flagged chats are kept apart. */
export const judgedChat=(c:Pick<Conversation,'platform'|'playground'|'fan'>)=>!!c.platform&&!c.playground&&c.platform.kind==='stacked'&&(c.fan?.subscriber!==false||paidFan(c.fan??{}));// PKG2 1130: a flagged fan with Stacked money is judged
/** FIX1201b (Vincent Dec 1: "keep it turn off [Telegram in learning] ... sometimes i sell to telegram tho for whales obviously, and i can
 *  tick which one get feed into training"): the owner's per-chat tick, kept on the chat with its other settings (paused, takeover,
 *  nickname) and set only on PUT /api/chat-loop/learn/:conversationId (chat-loop/routes.ts). */
export interface LearnTick {learn?:boolean}
/** The chats every learning part reads (her bank of the bot's lines, people's lines, the gate's test set, live learning, the old queue):
 *  a judged Stacked chat as before, or a Telegram chat the owner ticked. Judging (rates, KPIs, the doctor) stays judgedChat, so a tick
 *  never mixes Telegram into a rate. */
export const learnsFrom=(c:Pick<Conversation,'platform'|'playground'|'fan'>&LearnTick)=>
  judgedChat(c)||(!!c.platform&&!c.playground&&c.platform.kind==='telegram'&&c.learn===true);
export interface AppTx {transactionId:string;transaction:{buyerUserId:string;paidUnitAmount:number;occurredAt:string;netCreatorUnitAmount?:number}}
/** Stacked PPV payments HoleAI could not tie to one of its own offers (a person sent the PPV from the Stacked app): the unmatched
 *  stacked_tx rows of the fan who paid. A payment already on a purchase record counts once. */
export function appSales(conv:Pick<Conversation,'platform'>,txs:AppTx[],onPurchase:Set<string>):Sale[] {
  if(conv.platform?.kind!=='stacked')return [];
  return txs.filter(t=>t.transaction.buyerUserId===conv.platform!.fanUserId&&!onPurchase.has(t.transactionId))
    .map(t=>{const net=afterFeeUsd(t.transaction);
      return {offerId:`tx:${t.transactionId}`,at:Date.parse(t.transaction.occurredAt),usd:net??(Number(t.transaction.paidUnitAmount)||0)/100,seller:'human' as const,afterFee:net!==undefined};});
}
/** Real sales of one chat, oldest first: a recorded purchase that is not simulated. With `txOf`, a sale paid through Stacked is
 *  counted after the fee (FIX1201); without it, or when the row lacks the figure, at the offer's price. */
export function salesOf(conv:Pick<Conversation,'id'|'state'>,msgs:Message[],
  purchases:{messageId:string;at:number;price:number;simulated:boolean;conversationId?:string;transactionId?:string}[],txOf?:TxOf):Sale[] {
  const offers=conv.state?.offers??[];
  return purchases.filter(p=>!p.simulated&&(p.conversationId===undefined||p.conversationId===conv.id)).sort((a,b)=>a.at-b.at)
    .map(p=>{const net=txOf?afterFeeUsd(txOf(p.transactionId)):undefined;
      return {offerId:offers.find(o=>o.messageId===p.messageId)?.id??p.messageId,at:p.at,usd:net??(Number(p.price)||0),seller:sellerOf({messageId:p.messageId},msgs),afterFee:net!==undefined};});
}
/** FIX1201: real tips of one chat, oldest first (a Playground tip is simulated and never counts). Dated when Stacked says he paid
 *  when the row has it, else when HoleAI recorded it; counted after the fee when the row has it, else at what he paid. */
export function tipsOf(conv:Pick<Conversation,'id'>,tips:{conversationId?:string;amountUsd:number;at:number;simulated?:boolean;transactionId?:string}[],txOf?:TxOf):Tip[] {
  return tips.filter(t=>!t.simulated&&(t.conversationId===undefined||t.conversationId===conv.id)).map(t=>{
    const tx=txOf?.(t.transactionId),net=afterFeeUsd(tx),paidAt=Date.parse(tx?.occurredAt??'');
    return {at:Number.isFinite(paidAt)?paidAt:t.at,usd:net??(Number(t.amountUsd)||0),afterFee:net!==undefined};}).sort((a,b)=>a.at-b.at);
}
/** FIX1201: Stacked tips that came in before the fan had a chat here (stacked_tx kind 'tip', status 'unmatched_tip'), now his. */
export function appTips(conv:Pick<Conversation,'platform'>,rows:{transaction?:TxMoney}[]):Tip[] {
  if(conv.platform?.kind!=='stacked')return [];
  return rows.filter(r=>!!r.transaction?.buyerUserId&&r.transaction.buyerUserId===conv.platform!.fanUserId).map(r=>{const net=afterFeeUsd(r.transaction);
    return {at:Date.parse(r.transaction!.occurredAt??''),usd:net??(Number(r.transaction!.paidUnitAmount)||0)/100,afterFee:net!==undefined};}).filter(t=>Number.isFinite(t.at));
}
