// Fan types from her real chats (plan Phase 3): every imported chat's fan is sorted into a type by what he really did (how many
// of her PPVs he bought, what he spent, whether he haggled, said he was broke, how hot or how sweet he talked). Each type keeps
// its real buy rate and price, and a few of his real lines (names out) so a sim fan of that type talks like one.
import {fixtureHeat} from '../../server/brain.ts';
import {MEDIA_ONLY,HAGGLE} from '../../server/moves.ts';
import {OBJECTION} from '../../server/playbook.ts';
import type {ChatTurn,ImportedChat} from '../../server/chats.ts';

export type FanTypeId='whale'|'buyer'|'haggler'|'timewaster'|'broke'|'gfe'|'horny'|'calm';
export interface FanType {
  id:FanTypeId;title:string;
  /** How many of her chats were this type, and their PPVs: offered, bought, the share bought, what a bought one cost. */
  chats:number;offered:number;bought:number;buyRate:number;avgPrice:number;maxPrice:number;
  /** How he talks: words per message, heat (0–3) and a few of his real lines (style only, never explicit). */
  words:number;heat:number;lines:string[];
  /** His turns sent as 2+ messages before she answered (her fans: about a third). The sims text in bursts at this rate. */
  burst?:number;
}
export const FAN_TITLES:Record<FanTypeId,string>={whale:'Whale: buys most of what she sends, big spender, quick to unlock',buyer:'Buyer: buys now and then',
  haggler:'Haggler: likes her but pushes on the price',timewaster:'Time waster: chats and flirts, never buys',broke:'Broke: says money is tight',
  gfe:'GFE: wants a girlfriend experience, sweet and talkative',horny:'Horny: gets sexual fast',calm:'Calm: friendly small talk, slow to warm up'};
const BROKE=/\b(?:broke|payday|can'?t afford|cannot afford|no money|out of money|tight on (?:money|cash)|bills|rent)\b/i;
const SWEET=/\b(?:miss(?:ed)? (?:u|you)|love (?:u|you)|good ?morning|good ?night|how was ur day|how was your day|thinking (?:about|of) (?:u|you)|beautiful|gorgeous)\b/i;
const text=(t:ChatTurn)=>t.bubbles.filter(b=>!MEDIA_ONLY.test(b)&&!/^\[/.test(b)).join(' ');

/** What one chat's fan did. */
export function fanStats(chat:ImportedChat){
  const his=chat.turns.filter(t=>t.who==='him'),lines=his.map(text).filter(Boolean);
  const ppvs=chat.turns.filter(t=>t.who==='her').flatMap(t=>(t.sell??[]).flatMap(s=>s.ppv?[s.ppv]:[]));
  const sold=ppvs.filter(p=>p.sold);
  const heat=lines.length?lines.reduce((n,l)=>n+fixtureHeat(l.toLowerCase()),0)/lines.length:0;
  return {offered:ppvs.length,bought:sold.length,spend:sold.reduce((n,p)=>n+(p.paid??p.price),0),prices:sold.map(p=>p.paid??p.price),
    haggles:lines.filter(l=>HAGGLE.test(l)).length,broke:lines.filter(l=>BROKE.test(l)||OBJECTION.test(l)&&/money|afford|broke|payday/i.test(l)).length,
    sweet:lines.length?lines.filter(l=>SWEET.test(l)).length/lines.length:0,heat,words:lines.length?lines.reduce((n,l)=>n+l.split(/\s+/).length,0)/lines.length:0,lines,
    burst:his.length?his.filter(t=>t.bubbles.filter(b=>!MEDIA_ONLY.test(b)&&!/^\[/.test(b)).length>=2).length/his.length:0};
}
/** His type, from what he did (the first rule that fits). */
export function fanTypeOf(s:ReturnType<typeof fanStats>):FanTypeId {
  if(s.spend>=150||(s.bought>=5&&s.bought>=s.offered*0.5))return 'whale';
  if(s.haggles>=2)return 'haggler';
  if(s.broke>=1&&s.bought<=1)return 'broke';
  if(s.offered>=3&&s.bought===0)return 'timewaster';
  if(s.heat>=1.2)return 'horny';
  if(s.sweet>=0.12||(s.words>=12&&s.heat<0.6))return 'gfe';
  if(s.bought>=1)return 'buyer';
  return 'calm';
}
/** Seeded pick, so the same chats give the same lines. */
const rng=(seed:number)=>()=>{seed=(seed*1103515245+12345)%2147483648;return seed/2147483648;};

/** Her fans by type, with their real numbers and up to `lines` of their real lines each (heat 2 at most, names out). */
export function fanTypes(chats:ImportedChat[],opts:{lines?:number;seed?:number}={}):FanType[] {
  const by=new Map<FanTypeId,ReturnType<typeof fanStats>[]>();
  for(const chat of chats){const s=fanStats(chat);if(s.lines.length<5)continue;const id=fanTypeOf(s);by.set(id,[...(by.get(id)??[]),s]);}
  const random=rng(opts.seed??1);
  return [...by].map(([id,list])=>{
    const offered=list.reduce((n,s)=>n+s.offered,0),bought=list.reduce((n,s)=>n+s.bought,0),prices=list.flatMap(s=>s.prices);
    const pool=list.flatMap(s=>s.lines).map(l=>l.replace(/\{name\}|\{her\}/g,'babe').trim()).filter(l=>{const w=l.split(/\s+/).length;return w>=2&&w<=25&&fixtureHeat(l.toLowerCase())<=2;});
    const lines=[...pool].sort(()=>random()-0.5).slice(0,opts.lines??10);
    return {id,title:FAN_TITLES[id],chats:list.length,offered,bought,buyRate:offered?Number((bought/offered).toFixed(2)):0,
      avgPrice:prices.length?Math.round(prices.reduce((a,b)=>a+b,0)/prices.length):0,maxPrice:prices.length?Math.max(...prices):0,
      words:Number((list.reduce((n,s)=>n+s.words,0)/list.length).toFixed(1)),heat:Number((list.reduce((n,s)=>n+s.heat,0)/list.length).toFixed(2)),lines,
      burst:Number((list.reduce((n,s)=>n+s.burst,0)/list.length).toFixed(2))};
  });
}
