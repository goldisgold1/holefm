// Chat loop gate (plan Task 6): nothing the loop learns reaches a fan unless it does at least as well as what is live now on a
// frozen test set, and fails none of Vincent's flags. The test set: real moments she wrote that the bot never learned from (the last
// 30% of each imported chat: the first 70% feeds her playbook, moves.ts TRAIN_SHARE; plus live human chats whose id is held out),
// and every 🚩 flag. Built once per model, then only appended, so scores stay comparable week to week.
// The production judge here is deterministic and free: how close the lines are to her real style on those moments, and how far
// from anything flagged. The calibrated model judge (Task 10) can replace `judge` once it agrees with Vincent 80% of the time.
import type {Store} from '../store.ts';
import type {Conversation,Message,QaFeedback} from '../../shared/types.ts';
import {TRAIN_SHARE} from '../moves.ts';
import {isRealFan} from '../live-learning.ts';
import {nearDuplicate} from '../learn-cycle.ts';
import {learnsFrom} from './attribution.ts';

export interface Moment {id:string;creatorId:string;source:'real'|'flag'|'sim';context:{role:'fan'|'her';text:string}[];hers?:string[];flagged?:string[]}
export interface GateResult {passed:boolean;score:number;baseline:number;n:number;flagsFailed:string[];reason?:string}
export interface GateDeps {reply:(m:Moment)=>Promise<string[]>;judge:(m:Moment,reply:string[])=>Promise<number>;capUsd:number;spent?:()=>number}

const KIND='chat_testset',PER_IMPORT=10,MAX_REAL=200,CONTEXT=6,GATE_REAL=30;

/** A stable 20% of human-chat sources is held out: never learned from, only tested on. */
export function heldOut(id:string):boolean{let h=2166136261;for(const c of id){h^=c.charCodeAt(0);h=Math.imul(h,16777619);}return (h>>>0)%100<20;}

export function testSet(store:Store,creatorId:string):Moment[] {
  const row=store.get<{moments:Moment[]}>(KIND,creatorId),have=row?.moments??[],ids=new Set(have.map(m=>m.id)),add:Moment[]=[];
  // FIX1201 (owner rule: Telegram is low conversion with test fans, never mixed into judging): live moments come from judged Stacked
  // chats only. Moments a Telegram or flagged chat added before stay on record (the set is append-only) but are never used again
  // and do not count toward the cap. Flags stay whatever the chat: they are the owner's verdicts, a safety check.
  // FIX1201b: plus a Telegram chat the owner ticked (attribution.learnsFrom); unticked again, its moments are out of use again.
  const convs=store.all<Conversation>('conversation',creatorId),notLearned=convs.filter(c=>!learnsFrom(c)).map(c=>`real:${c.id}:`);
  const usable=(m:Moment)=>m.source!=='real'||!notLearned.some(p=>m.id.startsWith(p));
  let real=have.filter(m=>m.source==='real'&&usable(m)).length;
  for(const imp of store.all<{id:string;turns:{who:'her'|'him';bubbles:string[]}[]}>('chat_import',creatorId)){
    const turns=imp.turns??[],cut=Math.ceil(turns.length*TRAIN_SHARE),idx:number[]=[];
    for(let i=Math.max(1,cut);i<turns.length;i++)if(turns[i].who==='her'&&turns[i-1].who==='him'&&turns[i].bubbles?.length)idx.push(i);
    const step=Math.max(1,Math.floor(idx.length/PER_IMPORT));
    for(const i of idx.filter((_,k)=>k%step===0).slice(0,PER_IMPORT)){
      const id=`real:${imp.id}:${i}`;if(ids.has(id)||real>=MAX_REAL)continue;
      add.push({id,creatorId,source:'real',context:turns.slice(Math.max(0,i-CONTEXT),i).map(t=>({role:t.who==='her'?'her':'fan',text:t.bubbles.join(' ')})),hers:turns[i].bubbles});ids.add(id);real++;
    }
  }
  for(const c of convs.filter(c=>isRealFan(c)&&learnsFrom(c)&&heldOut(c.id))){
    const msgs=store.byConversation<Message>('message',c.id).sort((a,b)=>a.at-b.at);
    msgs.forEach((m,i)=>{if(m.role!=='human'||i===0||msgs[i-1].role!=='fan'||real>=MAX_REAL)return;const id=`real:${c.id}:${m.id}`;if(ids.has(id))return;
      add.push({id,creatorId,source:'real',context:msgs.slice(Math.max(0,i-CONTEXT),i).map(x=>({role:x.role==='fan'?'fan':'her',text:x.content})),hers:[m.content]});ids.add(id);real++;});
  }
  for(const f of store.all<QaFeedback>('qa_feedback',creatorId).filter(f=>f.kind==='flag')){
    const id=`flag:${f.id}`;if(ids.has(id))continue;
    add.push({id,creatorId,source:'flag',context:[],flagged:((f as unknown as {snapshot?:{bubbles?:string[]}}).snapshot?.bubbles??[]).slice(0,6)});ids.add(id);
  }
  const moments=[...have,...add];if(add.length||!row)store.put(KIND,creatorId,{moments},creatorId);
  return moments.filter(usable);
}

export async function runGate(store:Store,creatorId:string,candidate:{kind:'lines'|'prompt'|'setting';apply:()=>void;revert:()=>void},deps:GateDeps):Promise<GateResult> {
  const set=testSet(store,creatorId),real=set.filter(m=>m.source==='real').slice(0,GATE_REAL),flags=set.filter(m=>m.source==='flag');
  const over=()=>!!deps.spent&&deps.spent()>deps.capUsd;
  const run=async(ms:Moment[])=>{const out=new Map<string,number>();for(const m of ms){if(over())throw new Error('gate budget reached');out.set(m.id,await deps.judge(m,await deps.reply(m)));}return out;};
  const mean=(m:Map<string,number>)=>m.size?[...m.values()].reduce((a,b)=>a+b,0)/m.size:0;
  let base:Map<string,number>,baseFlags:Map<string,number>,cand:Map<string,number>,candFlags:Map<string,number>;
  try{base=await run(real);baseFlags=await run(flags);}catch(e){return {passed:false,score:0,baseline:0,n:0,flagsFailed:[],reason:(e as Error).message};}
  candidate.apply();
  try{cand=await run(real);candFlags=await run(flags);}
  catch(e){candidate.revert();return {passed:false,score:0,baseline:mean(base),n:real.length,flagsFailed:[],reason:(e as Error).message};}
  const score=mean(cand),baseline=mean(base);
  const flagsFailed=flags.filter(m=>(candFlags.get(m.id)??1)<0.5&&(candFlags.get(m.id)??1)<(baseFlags.get(m.id)??0)).map(m=>m.id);
  const passed=score>=baseline&&!flagsFailed.length;
  if(!passed)candidate.revert();
  store.audit('chat_loop_gate',{kind:candidate.kind,passed,score:Math.round(score*1000)/1000,baseline:Math.round(baseline*1000)/1000,n:real.length,flagsFailed:flagsFailed.length},creatorId);
  return {passed,score,baseline,n:real.length,flagsFailed};
}

// ---- the free, deterministic judge: her style on real moments, distance from flags ----
const EMOJI=/\p{Extended_Pictographic}/u;
function feats(lines:string[]){const b=lines.map(l=>l.trim()).filter(Boolean);if(!b.length)return null;const n=b.length;
  return [b.filter(l=>l===l.toLowerCase()).length/n,b.filter(l=>EMOJI.test(l)).length/n,Math.min(1,b.reduce((a,l)=>a+l.split(/\s+/).length,0)/n/20),
    b.filter(l=>/\?\s*\S{0,3}$/.test(l)).length/n,b.filter(l=>!/[.!]$/.test(l)).length/n];}
/** 0–1: how close these lines are to her lines on five style marks (lowercase, emoji, length, asks back, no full stop). */
export function styleScore(lines:string[],hers:string[]):number{const a=feats(lines),b=feats(hers);if(!a||!b)return 0;
  return 1-a.reduce((s,x,i)=>s+Math.abs(x-b[i]),0)/a.length;}

/** Lines close to a reply Vincent flagged (🚩) are taken out one by one before a batch is judged, so one bad line never blocks the
 *  good ones ("add the ones that pass"). Returns the kept lines and how many were dropped. */
export function dropFlagged<T extends {her:string[]}>(store:Store,creatorId:string,batch:T[]):{keep:T[];dropped:number} {
  const flagged=testSet(store,creatorId).filter(m=>m.source==='flag').flatMap(m=>m.flagged??[]);
  const keep=batch.filter(b=>!b.her.some(h=>flagged.some(f=>nearDuplicate(h,f))));
  return {keep,dropped:batch.length-keep.length};
}

/** The production gate for a batch of learned lines: the active lines (now vs with the batch) judged on her style, and kept away
 *  from anything she flagged. $0, no model call. */
export function lineGate(store:Store,creatorId:string,current:string[][],batch:string[][]):Promise<GateResult> {
  let on=false;const sample=(xs:string[][])=>xs.flat().slice(-60);
  return runGate(store,creatorId,{kind:'lines',apply:()=>{on=true;},revert:()=>{on=false;}},{capUsd:0,
    reply:async()=>sample(on?[...current,...batch]:current),
    judge:async(m,reply)=>m.source==='flag'?(reply.some(r=>(m.flagged??[]).some(f=>nearDuplicate(r,f)))?0:1):styleScore(reply,m.hers??[])});
}
