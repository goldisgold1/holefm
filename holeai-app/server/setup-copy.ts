// PKG5 1130 (Vincent approved the new-model Settings mockups, Nov 30): adding the next model the way Scarlett was added, faster.
//  1 a new page in the main workspace starts from the owner's selling settings (base.ts baseFrom, the existing "base"),
//  2 "Copy from another page" on Selling, Funnel pacing and Scripts (scripts as structure only: switched off, no prices, no media),
//  4 the Voice checklist's three new items read their numbers here (counts only).
// Never copied anywhere: prices (discount and price-floor rules, step prices, rates), her voice lines, persona, facts, chats, fans.
import type {Store} from './store.ts';
import type {AIConfig,Creator,Script} from '../shared/types.ts';
import {BASE_KEYS,baseConfig,baseFrom} from './base.ts';

/** Prices are never copied: discounts and price floors (negotiation), PPV step prices (funnelSteps), custom rates. */
export const PRICE_KEYS=['negotiation','funnelSteps','rates','vipPage'] as const;
/** What each "Copy from another page" copies. Selling: how hard and how she sells; Funnel pacing: when. */
export const COPY_PARTS={
  selling:['aggroMult','engineMode','notBuying','whales','spendAnchor'],
  pacing:['pacing','relationshipPrepTurns','nudgeEnabled'],
} as const;
export type CopyPart=keyof typeof COPY_PARTS|'scripts';

/** The owner's selling settings for a new page in the main workspace: the existing base (base.ts) without prices. A workspace
 *  that already saved its own base (a creator account's workspace) keeps it, as today. */
export function startingSettings(store:Store):{config:Partial<AIConfig>;from?:string} {
  const saved=baseConfig(store);
  const raw=Object.keys(saved).length?saved:baseFrom(store as never);
  const config=Object.fromEntries(Object.entries(raw).filter(([k])=>!(PRICE_KEYS as readonly string[]).includes(k)&&(BASE_KEYS as readonly string[]).includes(k))) as Partial<AIConfig>;
  return {config,...(Object.keys(saved).length?{}:{from:mainCreatorId(store)})};
}
export function mainCreatorId(store:Store){const fans=new Map<string,number>();
  for(const c of store.all<{creatorId:string;platform?:unknown;playground?:unknown}>('conversation'))if(c.platform&&!c.playground)fans.set(c.creatorId,(fans.get(c.creatorId)??0)+1);
  return [...fans].sort((a,b)=>b[1]-a[1])[0]?.[0];}

const creatorOf=(store:Store,id:string)=>{const c=store.get<Creator>('creator',id);if(!c)throw new Error('No such page');return c;};
export function copySetup(store:Store,toId:string,fromId:string,part:CopyPart,now:number){
  if(toId===fromId)throw new Error('Pick another page');
  const to=creatorOf(store,toId),from=creatorOf(store,fromId);
  if(part==='scripts')return copyScripts(store,to,from,now);
  const keys=COPY_PARTS[part];if(!keys)throw new Error('Unknown part');
  const picked=Object.fromEntries(keys.filter(k=>(from.config as Record<string,unknown>)[k]!==undefined).map(k=>[k,structuredClone((from.config as Record<string,unknown>)[k])]));
  store.put('creator',to.id,{...to,config:{...to.config,...picked},revision:(to.revision??0)+1},to.id);
  store.put('meta',`setup_copied:${to.id}:${part}`,{from:from.id,at:now,fields:Object.keys(picked)},to.id);
  store.audit('setup_copied',{part,from:from.id,fields:Object.keys(picked).length},to.id);
  return {part,copied:Object.keys(picked)};
}
/** Her scripts as structure: names, steps, free or paid, lists and timing rules. Switched off, every price 0 (her Funnel prices a
 *  paid step until you set one), no media, no captions or follow-up text. Added beside any scripts she already has. */
function copyScripts(store:Store,to:Creator,from:Creator,now:number){
  const src=store.get<Script[]>('scripts',from.id)??[],mine=store.get<Script[]>('scripts',to.id)??[];
  const copies=src.map((s,i):Script=>({...structuredClone(s),id:`copy-${now}-${i}`,accountId:to.id,active:false,description:'',
    templates:s.templates.map((t,j)=>({...structuredClone(t),id:`copy-${now}-${i}-${j}`,message:'',price:0,free:!(t.price>0)&&t.free!==false,media:[],followUps:[],creatorTags:[]}))}));
  store.put('scripts',to.id,[...mine,...copies],to.id);
  store.put('meta',`setup_copied:${to.id}:scripts`,{from:from.id,at:now,scripts:copies.length},to.id);
  store.audit('setup_copied',{part:'scripts',from:from.id,scripts:copies.length},to.id);
  return {part:'scripts' as const,copied:copies.map(c=>`${c.templates.length} steps`)};
}
/** The checklist's three items (counts only). */
export function setupStatus(store:Store,id:string){
  const c=creatorOf(store,id),meta=(k:string)=>store.get<{from:string;at:number}>('meta',k);
  const fromName=(m?:{from:string})=>m?store.get<Creator>('creator',m.from)?.name:undefined;
  const sold=meta(`setup_copied:${id}:selling`)??meta(`setup_base:${id}`),scripts=store.get<Script[]>('scripts',id)??[];
  const human=store.get<{examples?:unknown[]}>('human_examples',id)?.examples?.length??0,live=store.get<{examples?:unknown[]}>('live_examples',id)?.examples?.length??0;
  const chats=store.all('chat_import',id).length;
  const sellingSet=c.config.aggroMult!==undefined&&c.config.aggroMult!==1||!!c.config.pacing&&Object.keys(c.config.pacing).length>0||!!sold;
  return {selling:{done:sellingSet,from:fromName(sold)},script:{done:scripts.some(s=>s.active),scripts:scripts.length,steps:scripts.reduce((a,s)=>a+s.templates.length,0),pricesToSet:scripts.some(s=>s.templates.some(t=>t.free===false&&!(t.price>0)))},
    chats:{done:human+live+chats>0,lines:human+live,imported:chats}};
}
