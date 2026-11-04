// Telegram analytics from real sales only (owner 2026-10-15: "telegram analytics for DropFans is wrong, it randomly gets revenue
// out of nowhere"). The dashboard had no Telegram numbers and fell back to the sample account's made-up earnings. These are her
// Telegram chats' recorded purchases (DropFans sales the reconcile confirmed) and tips, never a simulated Playground press, in the
// same shape as a Stacked page's analytics detail (server/stacked-dashboard.ts dashAnalyticsDetail).
import type {Store} from './store.ts';
import type {Conversation} from '../shared/types.ts';

const DAY=86_400_000;
const iso=(ms:number)=>new Date(ms).toISOString();
const round=(n:number)=>Math.round(n*100)/100;
interface Payment {at:number;usd:number;buyer:string;kind:'messages'|'tips'}

/** Real money from her Telegram chats: confirmed purchases and tips, by chat (one chat = one fan). */
export function telegramPayments(store:Store,creatorId:string):Payment[]{
  const chats=new Set(store.all<Conversation>('conversation',creatorId).filter(c=>c.platform?.kind==='telegram').map(c=>c.id));
  const real=(r:{simulated?:boolean})=>r.simulated===false;
  const purchases=store.all<{conversationId:string;price:number;at:number;simulated?:boolean}>('purchase',creatorId)
    .filter(p=>chats.has(p.conversationId)&&real(p)).map(p=>({at:p.at,usd:p.price,buyer:p.conversationId,kind:'messages' as const}));
  const tips=store.all<{conversationId:string;amountUsd:number;at:number;simulated?:boolean}>('tip',creatorId)
    .filter(t=>chats.has(t.conversationId)&&real(t)).map(t=>({at:t.at,usd:t.amountUsd,buyer:t.conversationId,kind:'tips' as const}));
  return [...purchases,...tips].filter(p=>p.usd>0&&Number.isFinite(p.at));
}

export function telegramAnalyticsDetail(store:Store,creatorId:string,period:string,now=Date.now()){
  const days=period==='day'?1:period==='week'?7:period==='year'?365:period==='all'?3650:30,end=now,start=end-days*DAY;
  const paid=telegramPayments(store,creatorId);
  const inRange=paid.filter(p=>p.at>=start&&p.at<=end),prev=paid.filter(p=>p.at>=start-days*DAY&&p.at<start);
  const sum=(xs:Payment[])=>round(xs.reduce((n,x)=>n+x.usd,0)),gross=sum(inRange),prevGross=sum(prev);
  const kinds=(xs:Payment[])=>({subscriptions:0,messages:sum(xs.filter(x=>x.kind==='messages')),tips:sum(xs.filter(x=>x.kind==='tips')),posts:0});
  const labels:Record<string,string>={messages:'Messages',subscriptions:'Subscriptions',tips:'Tips',posts:'Posts'};
  const pct=(x:number)=>gross?Math.round(x/gross*1000)/10:0;
  const buyers=new Map<string,number>();for(const p of inRange)buyers.set(p.buyer,(buyers.get(p.buyer)??0)+p.usd);
  const firstBuy=new Map<string,{at:number;usd:number}>();for(const p of [...paid].sort((a,b)=>a.at-b.at))if(!firstBuy.has(p.buyer))firstBuy.set(p.buyer,{at:p.at,usd:p.usd});
  const fresh=[...buyers.keys()].filter(id=>firstBuy.get(id)!.at>=start),freshRevenue=sum(inRange.filter(p=>fresh.includes(p.buyer)));
  const ranked=[...buyers.values()].sort((a,b)=>b-a),top=ranked.slice(0,Math.max(1,Math.ceil(ranked.length/10))).reduce((n,x)=>n+x,0);
  const lifetime=new Map<string,number>();for(const p of paid)lifetime.set(p.buyer,(lifetime.get(p.buyer)??0)+p.usd);
  const avg=(m:Map<string,number>)=>m.size?round([...m.values()].reduce((n,x)=>n+x,0)/m.size):0;
  const prevLifetime=new Map<string,number>();for(const p of paid.filter(x=>x.at<start))prevLifetime.set(p.buyer,(prevLifetime.get(p.buyer)??0)+p.usd);
  const bucketDays=Math.min(days,90),dayKey=(ms:number)=>new Date(ms).toISOString().slice(0,10);
  const trend=Array.from({length:bucketDays},(_,i)=>dayKey(end-(bucketDays-1-i)*DAY)),byDay=new Map<string,number>();for(const p of inRange)byDay.set(dayKey(p.at),(byDay.get(dayKey(p.at))??0)+p.usd);
  const brackets=[['$0–10',0,10],['$10–25',10,25],['$25–50',25,50],['$50+',50,Infinity]] as const;
  const k=kinds(inRange);
  return {window:period,rangeStart:iso(start),rangeEnd:iso(end),creatorCount:1,gross,prevGross,grossChangePct:prevGross?Math.round((gross-prevGross)/prevGross*1000)/10:0,count:inRange.length,
    avgPayment:inRange.length?round(gross/inRange.length):0,avgTx:inRange.length?round(gross/inRange.length):0,
    byType:Object.entries(k).map(([key,amount])=>({key,label:labels[key],amount,pct:pct(amount)})).sort((a,b)=>b.amount-a.amount),
    brackets:brackets.map(([label,lo,hi])=>{const xs=inRange.filter(p=>p.usd>=lo&&p.usd<hi);return {label,count:xs.length,amount:sum(xs)};}),
    payingFans:buyers.size,spendPerFan:buyers.size?round(gross/buyers.size):0,purchasesPerFan:buyers.size?Math.round(inRange.length/buyers.size*10)/10:0,
    topFansRevenue:round(top),topFansPct:pct(top),newFans:{revenue:freshRevenue,count:fresh.length,pct:pct(freshRevenue)},returningFans:{revenue:round(gross-freshRevenue),count:buyers.size-fresh.length},
    firstTimeSpend:fresh.length?round(fresh.reduce((n,id)=>n+firstBuy.get(id)!.usd,0)/fresh.length):0,ltv:avg(lifetime),newSubscribers:0,
    revenueTrend:trend.map(date=>({date,value:round(byDay.get(date)??0)})),subscriberTrend:trend.map(date=>({date,value:0})),
    prev:{byType:kinds(prev),ltv:avg(prevLifetime)}};
}
