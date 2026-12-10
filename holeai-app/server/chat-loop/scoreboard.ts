// Chat loop scoreboard (plan Task 4; Imperium step 4.1 "a daily data log ... with the version of each variable noted on the row").
// One row per real fan per day he was active or bought, and the PPV KPIs Vincent set on Nov 22 (PPV is the money, subscribers
// are not a KPI): first PPV buyers of the fans who chatted (12%, R-FUNNEL), repeat PPV within 14 days in three stats by path
// (all / human chatter / AI alone, 30%), whales over $200 (R-WHALE), PPV revenue per fan. Counts only: no message text.
import type {Store} from '../store.ts';
import type {Conversation,Message} from '../../shared/types.ts';
import {isRealFan} from '../live-learning.ts';
import {afterFeeUsd,appSales,appTips,judgedChat,pathAt,salesOf,sellerOf,takeoverAt,tipsOf,type AppTx,type Sale,type Tip,type TxMoney,type TxOf} from './attribution.ts';
import {liveVersions,shortHash} from './changelog.ts';
import {DAY,MARK,N,stat,type Path,type Seller,type Stat} from './types.ts';

export type Step='joined'|'chatted'|'rapport'|'offered'|'first_ppv'|'repeat'|'whale';
export interface FanDay {id:string;creatorId:string;conversationId:string;day:string;
  platform:'stacked'|'telegram';path:Path;step:Step;fanMsgs:number;aiReplies:number;humanMsgs:number;
  offersAi:number;offersHuman:number;firstPpv?:Seller;repeat?:Seller;whale:boolean;usdAi:number;usdHuman:number;
  /** FIX1201: his tips that day, after the fee. */
  usdTip:number;versions:Record<string,string>}
export interface Kpis {fans:{chatted:number;ai:number;handoff:number;human:number};
  /** CHATLEARN PKG 1129: kept apart, never in a rate. */
  other:{telegram:{chatted:number;buyers:number;ppvUsd:number};flaggedStacked:number};
  /** Stacked payments from fans with no chat here: PPVs (sales, usd) and, FIX1201, tips. Never in a rate. */
  noChat:{sales:number;usd:number;tips:number;tipUsd:number};
  firstPpv:Stat&{byAi:number;byHuman:number};repeat:{all:Stat;human:Stat;aiAlone:Stat};
  /** FIX1201: money is after the fee and counts tips (ppvUsd + tipUsd); usdAi/usdHuman split the PPV money by seller. feeMissing:
   *  sales and tips counted at their pre-fee amount because the after-fee figure is not on record. */
  whales:number;ppvUsd:number;tipUsd:number;perFanUsd:number|null;usdAi:number;usdHuman:number;feeMissing:number}

const KIND='chat_day',RAPPORT_FAN_MSGS=5;   // GUESS: a chat with 5+ of his messages is past the opener
export const dayOf=(t:number)=>new Date(t).toISOString().slice(0,10);
const dayStart=(day:string)=>Date.parse(`${day}T00:00:00Z`);

export interface Loaded {conv:Conversation;msgs:Message[];sales:Sale[];
  /** FIX1201: his real tips (money only, never a PPV). */
  tips:Tip[];tk?:number}
/** Every real chat of one creator with at least one message from him, its messages (sorted) and its real sales. */
/** Stacked PPV payments HoleAI could not tie to its own offers (CHATLEARN PKG 1129). */
export const appTxs=(store:Store,creatorId:string)=>store.all<AppTx&{status?:string}>('stacked_tx',creatorId).filter(t=>t?.status==='unmatched'&&!!t.transaction?.buyerUserId);
/** FIX1201: Stacked tips that came in while the fan had no chat here (the row carries the money since FIX1201). */
export const appTipTxs=(store:Store,creatorId:string)=>store.all<{status?:string;kind?:string;transaction?:TxMoney}>('stacked_tx',creatorId).filter(t=>t?.kind==='tip'&&t.status==='unmatched_tip'&&!!t.transaction?.buyerUserId);
/** FIX1201: the money facts of a Stacked transaction, by id (its stacked_tx row). */
export const txOf=(store:Store):TxOf=>id=>id?store.get<{transaction?:TxMoney}>('stacked_tx',id)?.transaction:undefined;
export function load(store:Store,creatorId:string):Loaded[] {
  const out:Loaded[]=[],txs=appTxs(store,creatorId),tipTxs=appTipTxs(store,creatorId),look=txOf(store);
  for(const conv of store.all<Conversation>('conversation',creatorId).filter(isRealFan)){
    const msgs=store.byConversation<Message>('message',conv.id).sort((a,b)=>a.at-b.at||a.id.localeCompare(b.id));
    if(!msgs.some(m=>m.role==='fan'))continue;
    const purchases=store.byConversation<{messageId:string;at:number;price:number;simulated:boolean;conversationId:string;transactionId?:string}>('purchase',conv.id);
    const onPurchase=new Set(purchases.map(p=>p.transactionId).filter((x):x is string=>!!x));
    const sales=[...salesOf(conv,msgs,purchases,look),...appSales(conv,txs,onPurchase)].sort((a,b)=>a.at-b.at);
    const tips=[...tipsOf(conv,store.byConversation<{conversationId:string;amountUsd:number;at:number;simulated?:boolean;transactionId?:string}>('tip',conv.id),look),...appTips(conv,tipTxs)].sort((a,b)=>a.at-b.at);
    out.push({conv,msgs,sales,tips,tk:takeoverAt(conv,msgs)});
  }
  return out;
}

const repeatOf=(sales:Sale[])=>sales.length>1&&sales[1].at<=sales[0].at+MARK.REPEAT_DAYS*DAY?sales[1]:undefined;
const cents=(x:number)=>Math.round(x*100)/100;
/** FIX1201: what he paid her up to `upTo`, PPV and tips, after the fee (the one money reader: whale line, $ per fan, per-fan rows). */
export const paidUsd=(l:Pick<Loaded,'sales'|'tips'>,upTo=Infinity)=>l.sales.filter(s=>s.at<=upTo).reduce((a,s)=>a+s.usd,0)+(l.tips??[]).filter(t=>t.at<=upTo).reduce((a,t)=>a+t.usd,0);
export const isWhale=(l:Loaded,upTo=Infinity)=>paidUsd(l,upTo)>MARK.WHALE_USD||(upTo===Infinity&&(l.conv.fan?.spentUsd??0)>MARK.WHALE_USD);

function stepAt(l:Loaded,end:number):Step {
  if(isWhale(l,end))return 'whale';
  const sales=l.sales.filter(s=>s.at<=end);
  if(repeatOf(sales))return 'repeat';
  if(sales.length)return 'first_ppv';
  if((l.conv.state?.offers??[]).some(o=>o.price>0&&o.sentAt<=end))return 'offered';
  const fan=l.msgs.filter(m=>m.role==='fan'&&m.at<=end).length;
  return fan>=RAPPORT_FAN_MSGS?'rapport':fan?'chatted':'joined';
}

function rowOf(store:Store,creatorId:string,l:Loaded,day:string):FanDay|undefined {
  const from=dayStart(day),to=from+DAY,end=to-1,inDay=(t:number)=>t>=from&&t<to;
  const msgs=l.msgs.filter(m=>inDay(m.at)),sales=l.sales.filter(s=>inDay(s.at)),tips=(l.tips??[]).filter(t=>inDay(t.at));
  if(!msgs.length&&!sales.length&&!tips.length)return undefined;
  const offers=(l.conv.state?.offers??[]).filter(o=>o.price>0&&inDay(o.sentAt));
  const first=l.sales[0],rep=repeatOf(l.sales);
  return {id:`${l.conv.id}:${day}`,creatorId,conversationId:l.conv.id,day,platform:l.conv.platform!.kind,path:pathAt(l.conv,l.msgs,end),step:stepAt(l,end),
    fanMsgs:msgs.filter(m=>m.role==='fan').length,aiReplies:msgs.filter(m=>m.role==='ai'&&m.jobId).length,humanMsgs:msgs.filter(m=>m.role==='human').length,
    offersAi:offers.filter(o=>sellerOf(o,l.msgs)==='ai').length,offersHuman:offers.filter(o=>sellerOf(o,l.msgs)==='human').length,
    ...(first&&inDay(first.at)?{firstPpv:first.seller}:{}),...(rep&&inDay(rep.at)?{repeat:rep.seller}:{}),
    whale:isWhale(l,end),usdAi:sales.filter(s=>s.seller==='ai').reduce((a,s)=>a+s.usd,0),usdHuman:sales.filter(s=>s.seller==='human').reduce((a,s)=>a+s.usd,0),
    usdTip:cents(tips.reduce((a,t)=>a+t.usd,0)),versions:liveVersions(store,creatorId,end)};
}

/** One row per real fan active (or buying) that day; the same ids every time, so a re-run replaces. */
export function buildDay(store:Store,creatorId:string,day:string,loaded=load(store,creatorId)):FanDay[] {
  const rows=loaded.map(l=>rowOf(store,creatorId,l,day)).filter((r):r is FanDay=>!!r);
  for(const r of rows)store.put(KIND,r.id,r,creatorId);
  return rows;
}
/** Every day from his first real message up to `now`, only the days something happened. */
export function backfill(store:Store,creatorId:string,now:number):number {
  const loaded=load(store,creatorId),days=new Set<string>();
  for(const l of loaded){for(const m of l.msgs)if(m.at<=now&&m.at>=(l.conv.platform?.linkedAt??0)-365*DAY)days.add(dayOf(m.at));for(const s of [...l.sales,...(l.tips??[])])if(s.at<=now)days.add(dayOf(s.at));}
  let n=0;for(const d of [...days].sort())n+=buildDay(store,creatorId,d,loaded).length;
  return n;
}

// Vincent Nov 22: "repeat ppv is base on our ppv as well not chat alone" and "first ppv and repeat ppv will be affected by the model
// pos (body, face, persona combo) so those signals should map back". So the money is also cut two more ways:
//  - by the week each fan arrived (his first message): hole.fm maps each week to the position version live then (POS-01, POS-02…),
//    which gives every position its own fans / first PPV / repeat / revenue, the money side of PMF;
//  - by the PPV item he was sold (vault item ids + price, a short hash, never a caption): which PPV makes him come back.
/** usd: PPV and tips after the fee (FIX1201); tipUsd: the tips in it; usdAi/usdHuman: the PPV money by seller. */
export interface Cohort {week:string;chatted:number;firstPpv:number;firstByAi:number;matured:number;repeat:number;repeatHuman:number;repeatAi:number;usd:number;tipUsd:number;usdAi:number;usdHuman:number}
export interface ItemStat {item:string;price:number;media:number;offers:number;sold:number;usd:number;firstBuys:number;repeatAfter:number;offersAi:number}
const monday=(t:number)=>{const d=new Date(t);d.setUTCHours(0,0,0,0);return d.getTime()-((d.getUTCDay()+6)%7)*DAY;};
export function cohorts(loaded:Loaded[],now:number,weeks=26):Cohort[] {
  const by=new Map<string,Cohort>(),from=monday(now)-(weeks-1)*7*DAY;
  for(const l of loaded){
    const first=l.msgs.find(m=>m.role==='fan')!.at;if(first<from)continue;
    const week=new Date(monday(first)).toISOString().slice(0,10);
    const c=by.get(week)??by.set(week,{week,chatted:0,firstPpv:0,firstByAi:0,matured:0,repeat:0,repeatHuman:0,repeatAi:0,usd:0,tipUsd:0,usdAi:0,usdHuman:0}).get(week)!;
    c.chatted++;const sales=l.sales.filter(s=>s.at<=now);
    for(const s of sales){c.usd+=s.usd;if(s.seller==='ai')c.usdAi+=s.usd;else c.usdHuman+=s.usd;}
    for(const t of (l.tips??[]).filter(t=>t.at<=now)){c.usd+=t.usd;c.tipUsd+=t.usd;}
    if(!sales.length)continue;c.firstPpv++;if(sales[0].seller==='ai')c.firstByAi++;
    if(sales[0].at+MARK.REPEAT_DAYS*DAY>now)continue;c.matured++;
    const rep=sales.slice(1).filter(s=>s.at<=sales[0].at+MARK.REPEAT_DAYS*DAY);
    if(rep.length)c.repeat++;if(rep.some(s=>s.seller==='human'))c.repeatHuman++;if(rep.some(s=>s.seller==='ai'))c.repeatAi++;
  }
  for(const c of by.values())for(const k of ['usd','tipUsd','usdAi','usdHuman'] as const)c[k]=cents(c[k]);
  return [...by.values()].sort((a,b)=>a.week.localeCompare(b.week));
}
export function itemStats(loaded:Loaded[],now:number,top=20):ItemStat[] {
  const by=new Map<string,ItemStat>();
  for(const l of loaded){
    const sales=l.sales.filter(s=>s.at<=now);
    for(const o of (l.conv.state?.offers??[]).filter(o=>o.price>0&&o.sentAt<=now)){
      const ids=[...(o.mediaIds??[])].sort(),item=ids.length?shortHash(ids.join(',')):'no-media',key=`${item}:${o.price}`;
      const x=by.get(key)??by.set(key,{item,price:o.price,media:ids.length,offers:0,sold:0,usd:0,firstBuys:0,repeatAfter:0,offersAi:0}).get(key)!;
      x.offers++;if(sellerOf(o,l.msgs)==='ai')x.offersAi++;
      const sale=sales.find(s=>s.offerId===o.id);if(!sale)continue;
      x.sold++;x.usd+=sale.usd;if(sales[0]===sale)x.firstBuys++;
      if(sales.some(s=>s.at>sale.at&&s.at<=sale.at+MARK.REPEAT_DAYS*DAY))x.repeatAfter++;
    }
  }
  return [...by.values()].sort((a,b)=>b.offers-a.offers||b.usd-a.usd).slice(0,top);
}

// Vincent Nov 22: "after it proves the positioning for views it needs to prove money as well: a sample size, how many fans buy in a
// period of time and how much per fan, and if there's a whale we need to think about that". One counts-only row per fan: the day he
// arrived and his PPV money in his first 7 / 14 / 30 days, so hole.fm can judge any position on the same per-fan window. No ids
// that point at him, no text.
export interface FanRow {arrived:string;u7:number;u14:number;u30:number;bought30:boolean;repeat14:boolean;whale:boolean;firstBy?:Seller}
export function fanRows(loaded:Loaded[],now:number,cap=500):FanRow[] {
  // FIX1201: his money in each window is PPV and tips after the fee (paidUsd); bought30 and repeat14 stay PPV.
  return loaded.map(l=>{const t0=l.msgs.find(m=>m.role==='fan')!.at,sales=l.sales.filter(s=>s.at<=now),w=(d:number)=>cents(paidUsd(l,Math.min(now,t0+d*DAY)));
    return {arrived:new Date(t0).toISOString().slice(0,10),u7:w(7),u14:w(14),u30:w(30),bought30:sales.some(s=>s.at-t0<=30*DAY),
      repeat14:!!repeatOf(sales),whale:isWhale(l,now),...(sales[0]?{firstBy:sales[0].seller}:{})};})
    .sort((a,b)=>b.arrived.localeCompare(a.arrived)).slice(0,cap);
}

export function kpis(store:Store,creatorId:string,now:number,everyone=load(store,creatorId)):Kpis {
  // CHATLEARN PKG 1129: every rate on judged Stacked chats only; Telegram, flagged chats and payments with no chat are shown apart.
  const loaded=everyone.filter(l=>judgedChat(l.conv)),tg=everyone.filter(l=>l.conv.platform?.kind==='telegram');
  // FIX1201: "no chat" = no loaded chat (none here, or one he never wrote in), so no applied or unmatched Stacked payment falls
  // between the two. A payment waiting for review (needs_review) is counted once the operator links it.
  const fansOf=new Set(everyone.filter(l=>l.conv.platform?.kind==='stacked').map(l=>l.conv.platform!.fanUserId)),loadedIds=new Set(everyone.map(l=>l.conv.id));
  const stray=appTxs(store,creatorId).filter(t=>!fansOf.has(t.transaction.buyerUserId));
  const other={telegram:{chatted:tg.length,buyers:tg.filter(l=>l.sales.some(s=>s.at<=now)).length,ppvUsd:tg.reduce((a,l)=>a+l.sales.filter(s=>s.at<=now).reduce((b,s)=>b+s.usd,0),0)},
    flaggedStacked:everyone.filter(l=>l.conv.platform?.kind==='stacked'&&!judgedChat(l.conv)).length};
  const usdOf=(t:TxMoney|undefined)=>afterFeeUsd(t)??(Number(t?.paidUnitAmount)||0)/100,look=txOf(store);
  const strayTips=appTipTxs(store,creatorId).filter(t=>!fansOf.has(t.transaction!.buyerUserId!)).map(t=>usdOf(t.transaction));
  for(const t of store.all<{conversationId:string;amountUsd:number;simulated?:boolean;transactionId?:string}>('tip',creatorId)){
    if(t.simulated||loadedIds.has(t.conversationId))continue;const c=store.get<Conversation>('conversation',t.conversationId);
    if(c?.platform?.kind==='stacked'&&!c.playground)strayTips.push(afterFeeUsd(look(t.transactionId))??(Number(t.amountUsd)||0));
  }
  // A PPV HoleAI matched on a Stacked chat where he never wrote (her mass PPV to a silent fan) is a "no chat" sale too.
  const strayPpv:number[]=[];
  for(const p of store.all<{conversationId:string;price:number;simulated?:boolean;transactionId?:string}>('purchase',creatorId)){
    if(p.simulated||loadedIds.has(p.conversationId))continue;const c=store.get<Conversation>('conversation',p.conversationId);
    if(c?.platform?.kind==='stacked'&&!c.playground)strayPpv.push(afterFeeUsd(look(p.transactionId))??(Number(p.price)||0));
  }
  const noChat={sales:stray.length+strayPpv.length,usd:cents(stray.reduce((a,t)=>a+usdOf(t.transaction),0)+strayPpv.reduce((a,x)=>a+x,0)),
    tips:strayTips.length,tipUsd:cents(strayTips.reduce((a,x)=>a+x,0))};
  const fans={chatted:loaded.length,ai:0,handoff:0,human:0};
  for(const l of loaded)fans[pathAt(l.conv,l.msgs,now)]++;
  const buyers=loaded.filter(l=>l.sales.length&&l.sales[0].at<=now);
  const byAi=buyers.filter(l=>l.sales[0].seller==='ai').length;
  const matured=buyers.filter(l=>l.sales[0].at+MARK.REPEAT_DAYS*DAY<=now);
  const windowEnd=(l:Loaded)=>l.sales[0].at+MARK.REPEAT_DAYS*DAY;
  const takenOver=(l:Loaded)=>l.tk!==undefined&&l.tk<=windowEnd(l);
  const humanBase=matured.filter(l=>takenOver(l)||l.sales[0].seller==='human');
  const aiBase=matured.filter(l=>l.sales[0].seller==='ai'&&!takenOver(l));
  const repeatsBy=(l:Loaded,who?:Seller)=>l.sales.slice(1).some(s=>s.at<=windowEnd(l)&&(!who||s.seller===who));
  const all=loaded.flatMap(l=>l.sales.filter(s=>s.at<=now)),ppvUsd=cents(all.reduce((a,s)=>a+s.usd,0));
  const tips=loaded.flatMap(l=>(l.tips??[]).filter(t=>t.at<=now)),tipUsd=cents(tips.reduce((a,t)=>a+t.usd,0));
  const feeMissing=all.filter(s=>s.afterFee===false).length+tips.filter(t=>!t.afterFee).length;
  return {fans,other,noChat,feeMissing,tipUsd,
    firstPpv:{...stat(buyers.length,fans.chatted,N.FIRST_READ,N.FIRST_VERDICT),byAi,byHuman:buyers.length-byAi},
    repeat:{all:stat(matured.filter(l=>repeatsBy(l)).length,matured.length,N.REPEAT_READ),
      human:stat(humanBase.filter(l=>repeatsBy(l,'human')).length,humanBase.length,N.REPEAT_READ),
      aiAlone:stat(aiBase.filter(l=>repeatsBy(l,'ai')).length,aiBase.length,N.REPEAT_READ)},
    whales:loaded.filter(l=>isWhale(l)).length,ppvUsd,perFanUsd:fans.chatted?Math.round(100*(ppvUsd+tipUsd)/fans.chatted)/100:null,
    usdAi:cents(all.filter(s=>s.seller==='ai').reduce((a,s)=>a+s.usd,0)),usdHuman:cents(all.filter(s=>s.seller==='human').reduce((a,s)=>a+s.usd,0))};
}
