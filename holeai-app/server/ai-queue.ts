// AI call queue (owner, 2026-10-11, before the pilot widens beyond a few fans): every OpenRouter call passes one gate, so
// calls never stack up as fans grow. At most N in flight (default 6); a fan waiting on a reply goes first, whales and big
// spenders first among them; background work (check-ins, pings, "what she said" notes, her day) only when there is room,
// and never more than half the slots, so a fan who writes always finds one. Background work also runs only while today's
// background spend is under its share of the daily limit (default 30%), and never for a dormant fan.
import {readFan,spentOf} from './director.ts';
import type {AIConfig,Conversation,Job} from '../shared/types.ts';

export type Lane='reply'|'background';
export interface Ticket {lane:Lane;weight?:number}
export type Release=()=>void;
export interface AiLimits {maxInFlight:number;backgroundShare:number}
export const AI_LIMITS:AiLimits={maxInFlight:6,backgroundShare:0.3};

/** The limits in use: meta 'aiLimits' in the store, else HOLEAI_AI_MAX_IN_FLIGHT / HOLEAI_AI_BACKGROUND_SHARE, else 6 and 30%. */
export function aiLimits(saved?:Partial<AiLimits>|null,env:Record<string,string|undefined>=process.env):AiLimits {
  const pick=(...xs:unknown[])=>xs.map(x=>typeof x==='string'&&x.trim()?Number(x):x).find((x):x is number=>typeof x==='number'&&Number.isFinite(x));
  const n=pick(saved?.maxInFlight,env.HOLEAI_AI_MAX_IN_FLIGHT),share=pick(saved?.backgroundShare,env.HOLEAI_AI_BACKGROUND_SHARE);
  return {maxInFlight:n===undefined?AI_LIMITS.maxInFlight:Math.min(64,Math.max(1,Math.round(n))),backgroundShare:share===undefined?AI_LIMITS.backgroundShare:Math.min(1,Math.max(0,share))};
}
/** Background work never holds more than half the slots (at least one), so replies always have room. */
export const backgroundCap=(limit:number)=>Math.max(1,Math.floor(limit/2));
/** Check-ins and pings are background; everything else answers a fan who is waiting. */
export const jobLane=(job:Pick<Job,'kind'>):Lane=>job.kind==='checkin'||job.kind==='ping'?'background':'reply';
/** Among replies: whales first (the Director's tier, so a likely whale counts too), then by what he has spent. */
export function fanWeight(conv:Pick<Conversation,'state'|'fan'>,config:Pick<AIConfig,'listTypes'|'negotiation'|'aggroMult'|'whales'>={}):number {
  return (readFan(conv.state,conv.fan,config).tier==='whale'?1e6:0)+spentOf(conv.state,conv.fan);
}
/** Replies before background; then the bigger weight; then first come, first served. */
export const byPriority=(a:{lane:Lane;weight?:number;seq?:number},b:{lane:Lane;weight?:number;seq?:number})=>
  (a.lane===b.lane?0:a.lane==='reply'?-1:1)||(b.weight??0)-(a.weight??0)||(a.seq??0)-(b.seq??0);

/** Spend that counts as background: check-in and ping jobs, the "what she said" notes (facts) and her day (life). */
const BACKGROUND_ROLES=new Set(['facts','life']);
export const isBackgroundCost=(row:{kind?:string;role?:string})=>row.kind==='checkin'||row.kind==='ping'||BACKGROUND_ROLES.has(row.role??'');

/**
 * Dormant fans (owner, 2026-10-11): no message from him and no purchase in 30+ days. He gets no background AI (no check-in,
 * no ping); nothing is deleted or blocked, and his next message gets a normal reply (he is active again from then).
 * With nothing known about him, a linked platform chat counts from when it was linked; a local chat is never dormant.
 */
export const DORMANT_DAYS=30;
export function lastActive(conv:Pick<Conversation,'state'|'platform'>):number|undefined {
  const s=conv.state,times=[s.lastFanAt,s.lastUnlockAt,...(s.offers??[]).filter(o=>o.status==='unlocked').map(o=>o.resolvedAt)].filter((t):t is number=>typeof t==='number'&&Number.isFinite(t));
  return times.length?Math.max(...times):conv.platform?.linkedAt;
}
export function isDormant(conv:Pick<Conversation,'state'|'platform'>,now:number):boolean {
  const last=lastActive(conv);return last!==undefined&&now-last>=DORMANT_DAYS*86_400_000;
}

interface Waiter {lane:Lane;weight:number;seq:number;start:()=>void;fail:(error:Error)=>void}
const CHANGED='Context changed before the model request';
export class AiQueue {
  private running={reply:0,background:0};private waiting:Waiter[]=[];private seq=0;private closed=false;
  constructor(private limit:()=>number=()=>AI_LIMITS.maxInFlight){}
  /** Calls in flight now (all, and background ones), calls waiting for a slot, and the limit. */
  stats(){return {inFlight:this.running.reply+this.running.background,background:this.running.background,waiting:this.waiting.length,limit:this.max()};}
  private max(){const n=this.limit();return Number.isFinite(n)&&n>=1?Math.floor(n):1;}
  private room(lane:Lane){const max=this.max();return !this.closed&&this.running.reply+this.running.background<max&&(lane==='reply'||this.running.background<backgroundCap(max));}
  private grant(lane:Lane):Release {this.running[lane]++;let done=false;return ()=>{if(done)return;done=true;this.running[lane]--;this.pump();};}
  private pump(){
    this.waiting.sort(byPriority);
    for(let i=0;i<this.waiting.length;){const w=this.waiting[i];if(this.room(w.lane)){this.waiting.splice(i,1);w.start();}else i++;}
  }
  /** A slot right now when there is room (no await, so the request starts in the same turn); undefined when it must wait. */
  take(t:Ticket):Release|undefined {this.pump();return this.room(t.lane)?this.grant(t.lane):undefined;}
  /** Waits for a slot by priority; a stop (the signal) while waiting gives up the place in line and no request is made. */
  acquire(t:Ticket&{signal?:AbortSignal}):Promise<Release> {
    if(this.closed)return Promise.reject(new Error('Server is shutting down'));
    if(t.signal?.aborted)return Promise.reject(new Error(CHANGED));
    const now=this.take(t);if(now)return Promise.resolve(now);
    return new Promise<Release>((resolve,reject)=>{
      const abort=()=>{const i=this.waiting.indexOf(w);if(i>=0){this.waiting.splice(i,1);reject(new Error(CHANGED));}};
      const w:Waiter={lane:t.lane,weight:t.weight??0,seq:this.seq++,start:()=>{t.signal?.removeEventListener('abort',abort);resolve(this.grant(t.lane));},fail:error=>{t.signal?.removeEventListener('abort',abort);reject(error);}};
      t.signal?.addEventListener('abort',abort,{once:true});this.waiting.push(w);
    });
  }
  /** Runs fn inside a slot; the slot is released when it settles. */
  async run<T>(t:Ticket&{signal?:AbortSignal},fn:()=>Promise<T>):Promise<T> {
    const release=this.take(t)??await this.acquire(t);
    try{return await fn();}finally{release();}
  }
  /** Server shutdown: everyone waiting gives up, and no new call starts. */
  close(){this.closed=true;for(const w of this.waiting.splice(0))w.fail(new Error('Server is shutting down'));}
}
