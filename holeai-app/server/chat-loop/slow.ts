// PKG4 1130: the SLOW numbers per fan type (spend tier x chat style), Stacked judged chats only. The words loop keeps its fast
// reply score (learn-cycle.ts scoreReplies); the dial loop is judged only on these. A fast loop never reads a slow number and a
// slow loop never reads a fast one (tests/feedback-loop-1130.test.ts).
//  usd30      PPV + app + tips $ per fan in his first 30 days, after the fee (FIX1201), over fans whose first message is 30+ days old
//  staying14  share of fans (first message 14+ days old) who wrote again 14+ days after their first message
//  boughtAgain share of buyers with a second sale after the first
import type {Store} from '../store.ts';
import {normalizeState} from '../ledger.ts';
import {readFan} from '../director.ts';
import {judgedChat} from './attribution.ts';
import {load,paidUsd,type Loaded} from './scoreboard.ts';

const DAY=86_400_000;
// FIX1202 H20 (guru, Nov 30: "lifetime value over rinsing"): ltv = everything each fan paid her to date (PPV, app sales and tips, after
// the fee: scoreboard.paidUsd, the one money reader) over the fans; ltvBuyer the same over the fans who paid (as stacked-dashboard's ltv).
export interface Slow {fans:number;matured30:number;usd30:number|null;base14:number;staying14:number|null;buyers:number;boughtAgain:number|null;ltv:number|null;ltvBuyer:number|null}
export const firstFanAt=(l:Loaded)=>l.msgs.find(m=>m.role==='fan')!.at;
export function slowOf(ls:Loaded[],now:number):Slow {
  const m30=ls.filter(l=>now-firstFanAt(l)>=30*DAY),b14=ls.filter(l=>now-firstFanAt(l)>=14*DAY),buyers=ls.filter(l=>l.sales.some(s=>s.at<=now));
  const usd=m30.reduce((a,l)=>a+paidUsd(l,firstFanAt(l)+30*DAY),0);
  const stayed=b14.filter(l=>l.msgs.some(m=>m.role==='fan'&&m.at-firstFanAt(l)>=14*DAY)).length;
  const again=buyers.filter(l=>l.sales.filter(s=>s.at<=now).length>=2).length;
  const r=(n:number,d:number)=>d?Math.round(1000*n/d)/1000:null;
  const paid=ls.map(l=>paidUsd(l,now)),total=paid.reduce((a,x)=>a+x,0),payers=paid.filter(x=>x>0).length,c=(x:number)=>Math.round(100*x)/100;
  return {ltv:ls.length?c(total/ls.length):null,ltvBuyer:payers?c(total/payers):null,fans:ls.length,matured30:m30.length,usd30:m30.length?Math.round(100*usd/m30.length)/100:null,base14:b14.length,staying14:r(stayed,b14.length),buyers:buyers.length,boughtAgain:r(again,buyers.length)};
}
export function fanTypeOf(l:Pick<Loaded,'conv'>,config:Parameters<typeof readFan>[2]={}){const r=readFan(normalizeState(structuredClone(l.conv.state)),l.conv.fan,config);return {tier:r.tier,style:r.style,key:`${r.tier}×${r.style}`};}
export function slowByType(store:Store,creatorId:string,now:number,loaded=load(store,creatorId)){
  const config=store.get<{config:Parameters<typeof readFan>[2]}>('creator',creatorId)?.config??{};
  const judged=loaded.filter(l=>judgedChat(l.conv)),by=new Map<string,Loaded[]>();
  for(const l of judged){const k=fanTypeOf(l,config).key;(by.get(k)??by.set(k,[]).get(k)!).push(l);}
  return {all:slowOf(judged,now),byType:[...by].map(([type,ls])=>({type,...slowOf(ls,now)})).sort((a,b)=>b.fans-a.fans)};
}
