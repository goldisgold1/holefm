// PKG4 1130: dial trials, the prompt-trial machinery (prompts.ts bucketOf, a share of fans, keep or roll back) applied to ONE
// selling dial for ONE fan type. Behind its own switch (meta dial_trials_switch, default OFF). Prices and safety settings are not
// dials and cannot be trialled. A trial refuses to start below its minimum sample ("not enough data yet") and is judged only on
// the slow numbers (slow.ts): 30-day $ per fan and still writing at 14 days, with 60+ settled chats per arm. Every start, keep and
// roll-back is in the chat change log; a kept value has an undo.
import {randomUUID} from 'node:crypto';
import type {Store} from '../store.ts';
import type {AIConfig,Conversation,Creator} from '../../shared/types.ts';
import {bucketOf} from '../prompts.ts';
import {fanSeed} from '../director.ts';
import {setDialTrials,type DialTrial} from '../rules.ts';
import {judgedChat} from './attribution.ts';
import {load} from './scoreboard.ts';
import {fanTypeOf,firstFanAt,slowOf} from './slow.ts';
import {recordChange} from './changelog.ts';

/** The only dials a trial may move, with their fixed ranges (the dashboard's own ranges). Applied where her Funnel decides
 *  (rules.ts decide), so the trial arm really gets the value. */
// FIX1202 C-CB03: askEnd (how often she ends with a question; the list-override dial typeDials already carries) is a trial dial too.
// Range 0.10-0.60 (GUESS: her real rate is about 27% (talk.ts), the default 0.35); one dial at a time and the A26 sample gate as before.
export const TRIAL_DIALS:Record<string,[number,number]>={'pacing.firstPpvFloor':[2,20],'pacing.hotTurns':[1,10],'pacing.coldThreshold':[2,15],aggroMult:[1,2.5],askEnd:[0.1,0.6]};
export const ASK_END_DEFAULT=0.35;
/** FIX1202 H20 (guru: lifetime value over rinsing): a tried value is kept only when the 30-day $ per fan, the share still writing at 14
 *  days AND the lifetime $ per fan are not worse; with no lifetime number on either arm the other two decide. */
export function keepTrial(a:{usd30:number|null;staying14:number|null;ltv?:number|null},b:{usd30:number|null;staying14:number|null;ltv?:number|null}):{keep:boolean;why:string}{
  const ltvOk=a.ltv==null||b.ltv==null||a.ltv>=b.ltv;
  return {keep:(a.usd30??0)>=(b.usd30??0)&&(a.staying14??0)>=(b.staying14??0)&&ltvOk,
    why:`$/fan 30 d ${a.usd30} vs ${b.usd30}; still writing at 14 d ${a.staying14} vs ${b.staying14}; lifetime $/fan ${a.ltv??'n/a'} vs ${b.ltv??'n/a'}`};
}
export const NEVER_TRIAL=/price|negotiation|discount|floor ?usd|whale|handoff|restriction|nudity|consent|age|safety|rates|funnelSteps|vip/i;
export const MIN_ARM=60,SHARE=0.1,SETTLE_DAYS=30;
const KEY='dial_trials',SW='dial_trials_switch',DAY=86_400_000;
export const dialTrialsOn=(store:Store)=>store.get<{on?:boolean}>('meta',SW)?.on===true;
export const dialTrials=(store:Store)=>store.get<{trials:DialTrial[]}>('meta',KEY)?.trials??[];
const save=(store:Store,trials:DialTrial[])=>{store.put('meta',KEY,{trials});setDialTrials(trials.filter(t=>t.status==='running'));};
export function loadDialTrials(store:Store){setDialTrials(dialTrialsOn(store)?dialTrials(store).filter(t=>t.status==='running'):[]);}
/** "tier:whale" or "style:gfe": one dimension of the Director's read. */
export const typeMatches=(fanType:string,t:{tier:string;style:string})=>fanType===`tier:${t.tier}`||fanType===`style:${t.style}`;
export const inArm=(conv:Pick<Conversation,'creatorId'|'fan'|'platform'>,trialId:string,share=SHARE)=>bucketOf(fanSeed(conv as any),trialId)<share;

export function startDialTrial(store:Store,o:{creatorId:string;dial:string;fanType:string;value:number},now:number):DialTrial {
  if(NEVER_TRIAL.test(o.dial))throw new Error(`${o.dial} is a price or safety setting: never trialled`);
  const range=TRIAL_DIALS[o.dial];if(!range)throw new Error(`${o.dial} is not a trial dial (${Object.keys(TRIAL_DIALS).join(', ')})`);
  if(!(o.value>=range[0]&&o.value<=range[1]))throw new Error(`value outside the fixed range ${range[0]}-${range[1]}`);
  if(!/^(tier|style):[a-z_]+$/.test(o.fanType))throw new Error('fan type is tier:<tier> or style:<style>');
  if(!dialTrialsOn(store))throw new Error('Dial trials are switched off');
  const all=dialTrials(store);if(all.some(t=>t.status==='running'&&t.creatorId===o.creatorId))throw new Error('One dial trial at a time');
  const creator=store.get<Creator>('creator',o.creatorId);if(!creator)throw new Error('No such model');
  const settled=load(store,o.creatorId).filter(l=>judgedChat(l.conv)&&now-firstFanAt(l)>=SETTLE_DAYS*DAY&&typeMatches(o.fanType,fanTypeOf(l,creator.config)));
  // Volume in advance: at 10% of chats, 60 in the trial arm needs about 600 of his type; refuse unless his type has had that many.
  const need=Math.ceil(MIN_ARM/SHARE);
  if(settled.length<need)throw new Error(`not enough data yet (${settled.length}/${need} settled Stacked chats of ${o.fanType})`);
  const from=currentValue(creator.config,o.dial);
  const t:DialTrial={id:randomUUID(),creatorId:o.creatorId,dial:o.dial,fanType:o.fanType,value:o.value,from,share:SHARE,startedAt:now,status:'running'};
  save(store,[...all,t]);
  recordChange(store,{at:now,creatorId:o.creatorId,kind:'setting_trial',variable:`dial:${o.dial}:${o.fanType}`,from:String(from),to:String(o.value),by:'owner',reason:`Trial: ${o.dial} ${from} -> ${o.value} for ${o.fanType} on ${SHARE*100}% of chats`});
  return t;
}
export function currentValue(config:AIConfig,dial:string):number{
  if(dial==='aggroMult')return config.aggroMult??1;
  if(dial==='askEnd'){const v=(config as {askEnd?:unknown}).askEnd;return typeof v==='number'?v:ASK_END_DEFAULT;}
  const k=dial.split('.')[1];
  const d:Record<string,number>={firstPpvFloor:6,hotTurns:3,coldThreshold:5};return (config.pacing as Record<string,number|null>|undefined)?.[k]??d[k];
}
/** Judged on the slow numbers only, per arm, once both arms have 60 settled chats. Kept (into the per-type override, with undo) when
 *  neither slow number is worse; rolled back otherwise. */
export function judgeDialTrial(store:Store,id:string,now:number){
  const all=dialTrials(store),t=all.find(x=>x.id===id);if(!t||t.status!=='running')return {state:'not running'};
  const creator=store.get<Creator>('creator',t.creatorId)!;
  const chats=load(store,t.creatorId).filter(l=>judgedChat(l.conv)&&firstFanAt(l)>=t.startedAt&&now-firstFanAt(l)>=SETTLE_DAYS*DAY&&typeMatches(t.fanType,fanTypeOf(l,creator.config)));
  const tried=chats.filter(l=>inArm(l.conv,t.id,t.share)),rest=chats.filter(l=>!inArm(l.conv,t.id,t.share));
  if(tried.length<MIN_ARM||rest.length<MIN_ARM)return {state:`not enough data yet (${tried.length}/${MIN_ARM} tried, ${rest.length}/${MIN_ARM} rest)`};
  const k=keepTrial(slowOf(tried,now),slowOf(rest,now)),keep=k.keep;
  const why=`${k.why} (${tried.length} vs ${rest.length} chats)`;
  t.status=keep?'adopted':'rolled_back';t.endedAt=now;save(store,all);
  if(keep){const key=`type:${t.fanType.split(':')[1]}`,cfg=creator.config,lo={...(cfg.listOverrides??{})} as Record<string,any>,prev=lo[key]??null;
    const next={...(prev??{})};if(t.dial==='aggroMult')next.aggroMult=t.value;else if(t.dial==='askEnd')next.askEnd=t.value;else next.pacing={...(next.pacing??{}),[t.dial.split('.')[1]]:t.value};
    lo[key]=next;store.put('creator',creator.id,{...creator,config:{...cfg,listOverrides:lo},revision:(creator.revision??0)+1},creator.id);
    recordChange(store,{at:now,creatorId:t.creatorId,kind:'setting_adopted',variable:`dial:${t.dial}:${t.fanType}`,from:String(t.from),to:String(t.value),by:'loop',reason:`Kept: ${why}`,
      undo:{type:'restore_setting',ref:`listOverrides:${key}`}},JSON.stringify(prev));}
  else recordChange(store,{at:now,creatorId:t.creatorId,kind:'setting_rolled_back',variable:`dial:${t.dial}:${t.fanType}`,from:String(t.value),to:String(t.from),by:'loop',reason:`Rolled back: ${why}`});
  return {state:t.status,why};
}
export function dialTrialStep(store:Store,creatorId:string,now:number){
  loadDialTrials(store);if(!dialTrialsOn(store))return 'off';
  for(const t of dialTrials(store).filter(x=>x.status==='running'&&x.creatorId===creatorId))judgeDialTrial(store,t.id,now);
  return 'ran';
}
