// Chat loop Task 15, closed as decided Nov 22: Vincent answered "Ask Fable"; Fable: "not yet". Selling settings stay his. The loop
// never trials them by itself; it only watches the three conditions and, when all hold, raises ONE proposal on the weekly page
// ("start pacing-only trials?"). Conditions:
//  1. the money gate has been read: 50+ fans past their first 30 days (hole.fm judges it per position; here: this model's fans);
//  2. the AI alone sent 100+ PPV offers a week, two full weeks running (Fable's guess at a workable minimum);
//  3. no prompt trial is running (one variable at a time).
// Even then: pacing knobs only; prices, discounts and tries-after-no stay his; a winner is kept only if 30-day $ per fan and repeat
// are not worse.
import type {Store} from '../store.ts';
import {experimentsNow} from '../prompts.ts';
import {load} from './scoreboard.ts';
import {sellerOf} from './attribution.ts';
import {openProposals,proposalsOf,propose} from './proposals.ts';
import {weekOf} from './summary.ts';
import {DAY} from './types.ts';

export const READY={FANS:50,FAN_DAYS:30,AI_OFFERS_WEEK:100,WEEKS:2} as const;

export function settingsReady(store:Store,creatorId:string,now:number){
  const loaded=load(store,creatorId);
  const matured=loaded.filter(l=>l.msgs.find(m=>m.role==='fan')!.at<=now-READY.FAN_DAYS*DAY).length;
  const wk=weekOf(now),weeks=Array.from({length:READY.WEEKS},(_,i)=>{const from=wk-(i+1)*7*DAY,to=from+7*DAY;
    return loaded.reduce((n,l)=>n+(l.conv.state?.offers??[]).filter(o=>o.price>0&&o.sentAt>=from&&o.sentAt<to&&sellerOf(o,l.msgs)==='ai').length,0);});
  const trials=Object.keys(experimentsNow()).length;
  const ready=matured>=READY.FANS&&weeks.every(w=>w>=READY.AI_OFFERS_WEEK)&&trials===0;
  return {ready,matured,aiOffersByWeek:weeks,trials,
    text:`money gate ${Math.min(matured,READY.FANS)}/${READY.FANS} fans past ${READY.FAN_DAYS} d · AI offers last ${READY.WEEKS} weeks ${weeks.join(', ')} (need ${READY.AI_OFFERS_WEEK}+ each) · prompt trials running ${trials}`};
}

/** The cycle step: one proposal once ready; never a second while one is open or after he declined one in the last 30 days. */
export function settingsStep(store:Store,creatorId:string,now:number){
  const r=settingsReady(store,creatorId,now);store.put('meta',`chat_loop_settings_ready:${creatorId}`,{at:now,...r},creatorId);
  if(!r.ready)return r;
  if(openProposals(store,creatorId).some(p=>p.kind==='setting'))return r;
  if(proposalsOf(store,creatorId).some(p=>p.kind==='setting'&&p.status==='declined'&&(p.decidedAt??0)>now-30*DAY))return r;
  propose(store,{creatorId,kind:'setting',at:now,title:'Selling-settings trials can start: pacing knobs only, one at a time, 10% of fans, 60 offers a side?',
    why:'All three conditions hold. Prices, discounts and tries-after-no stay yours; a winner is kept only if 30-day $ per fan and repeat are not worse.',evidence:r.text});
  return r;
}
