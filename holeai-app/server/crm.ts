// Fan Center, AI dossier and Custom requests for the retained dashboard, built from HoleAI's own records.
// The writer reads the same records: the team note, "do not mention" and the fan's open custom requests.
import {randomUUID} from 'node:crypto';
import type {Engine} from './engine.ts';
import type {Conversation,Job,MemoryFact,ServiceType} from '../shared/types.ts';

export type CustomStatus='pending_payment'|'paid'|'in_progress'|'delivered'|'cancelled';
export interface CustomRequest {id:string;creatorId:string;fanId:string;fanName:string;conversationId?:string;type:string;priceUsd?:number;request:string;status:CustomStatus;createdAt:string;source:'team'|'ai';messageId?:string}
export const CUSTOM_STATUSES:CustomStatus[]=['pending_payment','paid','in_progress','delivered','cancelled'];
const OPEN:CustomStatus[]=['pending_payment','paid','in_progress'];

/** The dashboard's fan id: the Stacked fan user id when linked, else the local conversation id. */
export const fanKey=(conv:Conversation)=>conv.platform?.fanUserId??conv.id;
const iso=(ms?:number)=>ms?new Date(ms).toISOString():null;
const conversationsOf=(engine:Engine,creatorId:string)=>engine.store.all<Conversation>('conversation',creatorId);
export function conversationsForFan(engine:Engine,creatorId:string,fanId:string){return conversationsOf(engine,creatorId).filter(c=>fanKey(c)===fanId);}

/** Fan Center rows in the retained interface's shape, from conversations and the offer ledger. */
export function listFans(engine:Engine,creatorId:string,platform?:'telegram'|'stacked'){
  // AI cost per fan (scale safety, owner 2026-10-11): what his chat has cost in model calls, all time.
  const costByConv=new Map<string,number>();
  for(const j of engine.store.all<Job>('job',creatorId))if(j.cost)costByConv.set(j.conversationId,(costByConv.get(j.conversationId)??0)+j.cost);
  // One platform's fans (Telegram Mode's Fan Center), or all of them.
  const fans=conversationsOf(engine,creatorId).filter(c=>!platform||c.platform?.kind===platform).map(conv=>{
    const unlocked=(conv.state.offers??[]).filter(o=>o.status==='unlocked'),spend=unlocked.reduce((n,o)=>n+o.price,0);
    const ai=engine.messages(conv.id).filter(m=>m.role!=='fan').at(-1);
    return {id:fanKey(conv),name:conv.fan.nickname||conv.fan.name||'Fan',username:(conv.fan.name||conv.fan.nickname||'fan').toLowerCase().replace(/\s+/g,''),
      spend:spend+(conv.state.tipUsd??0),ppv:spend,ppvCount:unlocked.length,tips:conv.state.tipUsd??0,biggest:unlocked.reduce((n,o)=>Math.max(n,o.price),0),
      aiCostUsd:Number((costByConv.get(conv.id)??0).toFixed(4)),
      lastPurchaseAt:iso(unlocked.reduce((n,o)=>Math.max(n,o.resolvedAt??0),0)||undefined),status:'active',entryType:conv.fan.newSubscriber?'paid':'free',
      lastSeen:iso(conv.state.lastFanAt),lastReplyAt:iso(ai?.at),expiredAt:null,lists:conv.fan.lists,note:conv.fan.note||undefined,
      ...(platform?{username:conv.platform?.fanUsername??fanKey(conv),ai:{pilot:true,conversationId:conv.id},...(platform==='telegram'?{entryType:'free'}:{})}:{})};
  });
  const lists=(engine.store.get<{id:string;name:string;type?:string}[]>('lists',creatorId)??[]).map(l=>({id:l.id,name:l.name,type:l.type??'custom',count:fans.filter(f=>f.lists.includes(l.id)).length}));
  return {fans,lists};
}

export function setFanNote(engine:Engine,creatorId:string,fanId:string,note:string){
  const convs=conversationsForFan(engine,creatorId,fanId);
  for(const conv of convs){conv.fan={...conv.fan,note:note.trim()||undefined};conv.revision++;engine.store.put('conversation',conv.id,conv,creatorId);}
  // Stacked fans can be noted before their chat is imported; the import copies the note onto the conversation.
  const stacked=engine.creator(creatorId).platform==='Stacked';
  if(stacked)engine.store.put('fan_note',`${creatorId}:${fanId}`,{note:note.trim(),updatedAt:Date.now()},creatorId);
  engine.store.audit('fan_note_saved',{creatorId,fanId,conversations:convs.length},creatorId);
  return {ok:convs.length>0||stacked};
}

// Saved fact keys (operator notes or accepted Brain suggestions) mapped onto the dossier fields, case and spacing ignored.
const FIELDS:[string,RegExp][]=[
  ['realName',/^(?:real )?name$/],['nicknames',/^nick ?names?$/],['age',/^age$/],['birthday',/^(?:birthday|birth ?date|bday)$/],['location',/^(?:location|city|lives in)$/],
  ['timezone',/^time ?zone$/],['job',/^(?:job|work|occupation)$/],['workSchedule',/^work ?schedule$/],['relationshipStatus',/^(?:relationship|relationship status)$/],
  ['family',/^(?:family|pets?|kids|siblings)$/],['personality',/^personality$/],['communicationStyle',/^(?:communication|comm\.?) ?style$/],['loveLanguage',/^love ?language$/],
  ['craves',/^craves?$/],['emotionalTriggers',/^(?:emotional )?triggers?$/],['buyingTriggers',/^buying ?triggers?$/],['objections',/^objections?$/],
  ['bestContactTimes',/^best ?contact ?times?$/],['doNotMention',/^(?:do ?not ?mention|don'?t ?mention|avoid|never mention)$/],['insideJokes',/^inside ?jokes?$/],['openThreads',/^open ?threads?$/]
];
const LISTS=new Set(['nicknames','family','craves','emotionalTriggers','buyingTriggers','objections','doNotMention','insideJokes']);
const norm=(k:string)=>k.toLowerCase().replace(/[_-]+/g,' ').replace(/\s+/g,' ').trim();
export const isDoNotMention=(key:string)=>/^(?:do ?not ?mention|don'?t ?mention|avoid|never mention)$/.test(norm(key));

/** The AI dossier in the retained interface's shape: accepted facts only, so it never shows a guess as a fact. */
export function fanDossier(engine:Engine,creatorId:string,fanId:string){
  const convs=conversationsForFan(engine,creatorId,fanId),ids=new Set(convs.map(c=>c.id));
  const facts=engine.store.all<MemoryFact>('memory',creatorId).filter(m=>ids.has(m.conversationId)&&m.accepted).sort((a,b)=>a.updatedAt-b.updatedAt);
  const out:Record<string,unknown>={};
  for(const f of facts){const field=FIELDS.find(([,re])=>re.test(norm(f.key)))?.[0];if(!field)continue;
    if(field==='openThreads')out.openThreads=[...(out.openThreads as unknown[]??[]),{topic:f.value,note:f.value}];
    else if(LISTS.has(field))out[field]=[...new Set([...(out[field] as string[]??[]),...f.value.split(/[;,]\s*/).filter(Boolean)])];
    else out[field]=field==='age'&&/^\d+$/.test(f.value)?Number(f.value):f.value;}
  const unlocked=convs.flatMap(c=>(c.state.offers??[]).filter(o=>o.status==='unlocked'));
  const note=convs.map(c=>c.fan.note).find(Boolean);
  const summary=[note,unlocked.length?`${unlocked.length} unlock${unlocked.length>1?'s':''}, $${unlocked.reduce((n,o)=>n+o.price,0)} so far.`:''].filter(Boolean).join(' ');
  return {empty:!facts.length&&!note&&!unlocked.length,summary:summary||undefined,...out,updatedAt:iso(Math.max(0,...facts.map(f=>f.updatedAt),...convs.map(c=>c.updatedAt))||undefined),turnsSinceBuild:0};
}

export function listCustoms(engine:Engine,creatorId:string){return engine.store.all<CustomRequest>('custom',creatorId).sort((a,b)=>b.createdAt.localeCompare(a.createdAt));}
export function createCustom(engine:Engine,creatorId:string,input:{fanId:string;fanName?:string;type:string;priceUsd?:number;request:string;source?:'team'|'ai';conversationId?:string;messageId?:string}){
  const conv=input.conversationId?engine.conversation(input.conversationId):conversationsForFan(engine,creatorId,input.fanId)[0];
  const item:CustomRequest={id:randomUUID(),creatorId,fanId:input.fanId,fanName:input.fanName||conv?.fan.nickname||conv?.fan.name||'Fan',conversationId:conv?.id,type:input.type,
    priceUsd:input.priceUsd,request:input.request.slice(0,1000),status:'pending_payment',createdAt:new Date(engine.now()).toISOString(),source:input.source??'team',messageId:input.messageId};
  engine.store.put('custom',item.id,item,creatorId);engine.store.audit('custom_request_logged',{creatorId,customId:item.id,type:item.type,source:item.source},creatorId);
  return item;
}
export function updateCustomStatus(engine:Engine,id:string,status:CustomStatus){
  const item=engine.store.all<CustomRequest>('custom').find(c=>c.id===id);if(!item)return {ok:false};
  item.status=status;engine.store.put('custom',item.id,item,item.creatorId);engine.store.audit('custom_request_status',{customId:id,status},item.creatorId);
  return {ok:true};
}
/** A fan's custom requests that are still open, for the writer (no prices, no dates). */
export function openCustoms(engine:Engine,conv:Conversation){return listCustoms(engine,conv.creatorId).filter(c=>c.fanId===fanKey(conv)&&OPEN.includes(c.status)).slice(0,3);}

const SERVICE_TYPE:Record<string,string>={customVideos:'video',customPhotos:'photoset',videocalls:'call',phonecalls:'call',unknown:'other'};
/** When the AI says yes to a service (or asks about an unclear custom), the request is logged for the team, once per fan message. */
export function logServiceRequest(engine:Engine,conv:Conversation,type:ServiceType|'unknown',ratePerMin?:number){
  const latest=engine.messages(conv.id).filter(m=>m.role==='fan').at(-1);
  if(!latest||listCustoms(engine,conv.creatorId).some(c=>c.messageId===latest.id))return undefined;
  return createCustom(engine,conv.creatorId,{fanId:fanKey(conv),type:SERVICE_TYPE[type]??'other',request:`${latest.content}${ratePerMin?` (rate on file: $${ratePerMin}/min)`:''}`,source:'ai',conversationId:conv.id,messageId:latest.id});
}
