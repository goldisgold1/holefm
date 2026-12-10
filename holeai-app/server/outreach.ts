// Outreach (dev list #6, 2026-10-13): who has gone quiet, and mass messages drafted in her voice. The team picks a draft and
// sends it from Stacked → Mass messages (sending stays a person's tap). Real fans only; nothing here writes to a fan.
import {randomUUID} from 'node:crypto';
import {modelExtras} from './model-stack.ts';// V4 models: reasoning off (2026-11-29)
import type {Engine} from './engine.ts';
import type {Store} from './store.ts';
import type {Conversation,Message} from '../shared/types.ts';
import {DORMANT_DAYS,lastActive} from './ai-queue.ts';
import {herStyleLines} from './texting.ts';
import {definePrompt} from './prompts.ts';

const DAY=86_400_000,QUIET_DAYS=3;
export type NextMove='personal'|'ppv'|'tease'|'mass';
export interface QuietFan {conversationId:string;name:string;lastActiveAt:number;days:number;spentUsd:number;bought:number;dormant:boolean;
  /** Who to message and how (the outreach helper): a big spender gets a person, a buyer a new PPV, the rest a tease; dormant only mass. */
  next:NextMove;
  /** The UTC hour he writes most often (his messages), so the team messages when he is around. */
  usualHourUtc?:number}
const BIG_SPENDER=200;
/** The hour (UTC) he writes most often, from his own messages; undefined with fewer than 3. */
export function usualHour(times:number[]):number|undefined{if(times.length<3)return undefined;const n=new Array(24).fill(0);for(const t of times)n[new Date(t).getUTCHours()]++;return n.indexOf(Math.max(...n));}

/** Real fans who have not written or bought in 3+ days (dormant at 30+), big spenders first. */
export function quietFans(store:Store,o:{creatorId?:string;now?:number}={}):QuietFan[]{
  const now=o.now??Date.now();
  return store.all<Conversation>('conversation').filter(c=>!!c.platform&&!c.playground&&(!o.creatorId||c.creatorId===o.creatorId)).flatMap(c=>{
    const at=lastActive(c);if(at===undefined||now-at<QUIET_DAYS*DAY)return [];
    const bought=(c.state.offers??[]).filter(x=>x.status==='unlocked'),spent=Math.max(c.fan.spentUsd??0,bought.reduce((n,x)=>n+(x.price||0),0));
    const dormant=now-at>=DORMANT_DAYS*DAY,next:NextMove=dormant?'mass':spent>=BIG_SPENDER?'personal':bought.length?'ppv':'tease';
    const hour=usualHour(store.byConversation<Message>('message',c.id).filter(m=>m.role==='fan').map(m=>m.at));
    return [{conversationId:c.id,name:c.fan.nickname||c.fan.name||'Fan',lastActiveAt:at,days:Math.floor((now-at)/DAY),spentUsd:Math.round(spent*100)/100,bought:bought.length,dormant,next,...(hour===undefined?{}:{usualHourUtc:hour})}];
  }).sort((a,b)=>b.spentUsd-a.spentUsd||a.days-b.days);
}

export const MASS_KINDS={
  checkin:'a casual check-in to fans she has not heard from in a while: she thought of them, asks how they are',
  tease:'a flirty tease that makes him want to open the chat, no price',
  ppv:'the caption of a paid photo or video set: a tease of what is inside without describing explicit detail, makes him want to unlock',
  promo:'a short promo for something on her page today, playful, no pressure',
} as const;
export type MassKind=keyof typeof MASS_KINDS;
const massPrompt=definePrompt({id:'outreach.mass',label:'Mass message drafts',group:'Writer',about:'How she writes a mass message (the team picks one of the drafts and sends it).',vars:['kind']},[
  'You write one mass message an adult content creator sends to many fans at once. It must read like her own texting: copy the length, casing, spelling, slang and emoji habits of her lines below.',
  'This message: {{kind}}.',
  'Rules: no name (many fans get it), nothing he said, no made-up plans, places or meetups, no prices unless given, no claims about media you were not told about. One to three short bubbles; English.',
  'Write 3 different drafts.',
].join('\n'));

/** Three drafts of a mass message in her voice (the writer model; one background call). */
export async function draftMass(engine:Engine,creatorId:string,o:{kind:MassKind;about?:string;price?:number}):Promise<string[]>{
  const creator=engine.creator(creatorId),provider=engine.provider();
  if(!provider.enabled||!provider.key||!provider.model)throw new Error('Connect the AI first (Settings → AI connection)');
  const spent=engine.budget();if(spent.daily+0.005>provider.dailyLimit||spent.total+0.005>provider.totalLimit)throw new Error('The AI spending limit is reached');
  const lines=herStyleLines(engine.store,creatorId,creator.config.voiceExamples);
  const sample=[...lines].sort(()=>Math.random()-0.5).slice(0,24);
  const system=massPrompt({kind:MASS_KINDS[o.kind]});
  const user=[`Her name: ${creator.config.creatorName||creator.name}`,creator.config.bio?`About her: ${creator.config.bio.slice(0,600)}`:'',
    o.about?.trim()?`The team says it is about: ${o.about.trim().slice(0,1200)}`:'',o.price?`Price: $${o.price}`:'',
    sample.length?`Her lines (style only, never copy):\n${sample.map(l=>`- ${l}`).join('\n')}`:''].filter(Boolean).join('\n\n');
  const result=await engine.ai.run({lane:'background'},async()=>{
    const r=await engine.transport('https://openrouter.ai/api/v1/chat/completions',{method:'POST',signal:AbortSignal.timeout(60_000),headers:{Authorization:`Bearer ${provider.key}`,'Content-Type':'application/json','X-OpenRouter-Title':'hole.fm'},
      body:JSON.stringify({...modelExtras(provider.model),model:provider.model,max_tokens:500,temperature:0.9,provider:{data_collection:'deny',require_parameters:true,...(provider.providerOnly?.length?{only:provider.providerOnly}:{})},
        response_format:{type:'json_schema',json_schema:{name:'mass_drafts',strict:true,schema:{type:'object',properties:{drafts:{type:'array',items:{type:'string'}}},required:['drafts'],additionalProperties:false}}},
        messages:[{role:'system',content:system},{role:'user',content:user}]})});
    return r.ok?await r.json():undefined;
  });
  if(!result)throw new Error('The AI did not answer: try again');
  const usage=result.usage??{},cost=Number(usage.cost??((usage.prompt_tokens??0)*(provider.inputPrice??0)+(usage.completion_tokens??0)*(provider.outputPrice??0))/1e6)||0;
  engine.store.put('usage',randomUUID(),{cost,createdAt:Date.now(),role:'outreach',model:provider.model},creatorId);
  let drafts:unknown=[];try{drafts=JSON.parse(String(result.choices?.[0]?.message?.content??'').replace(/^```(?:json)?\s*|\s*```$/g,'')).drafts;}catch{/* checked below */}
  const out=(Array.isArray(drafts)?drafts:[]).map(d=>String(d).replace(/\r\n/g,'\n').trim().slice(0,1000)).filter(Boolean).slice(0,3);
  if(!out.length)throw new Error('The AI did not answer: try again');
  return out;
}
