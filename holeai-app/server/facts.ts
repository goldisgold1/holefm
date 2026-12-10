// The facts engine (owner, 2026-10-11): every fact about her has an id, in three layers: her facts (Persona → Her facts and
// "More facts"), her life (storylines, today), and facts for one fan only (added by the team in his chat, or something she
// told him herself that no fact covered). Per fan, the told log (server/life.ts) records which facts she told him and when:
// the Director's planned item, a reply that clearly talks about one, or a cheap model reading of what she said about
// herself. The team sees a tickbox list in each fan's chat (and can tick, untick, switch a fact off for him or add one);
// the Persona card shows how many fans each fact was told to, by fan type.
import {randomUUID} from 'node:crypto';
import {modelExtras} from './model-stack.ts';// V4 models: reasoning off (2026-11-29)
import type {Engine} from './engine.ts';
import type {AIConfig,Conversation,Creator} from '../shared/types.ts';
import {dayOf,herClock,lifeOf,toldOf} from './life.ts';
import {readFan} from './director.ts';

export type FactLayer='her'|'life'|'fan';
export interface Fact {id:string;text:string;layer:FactLayer;source:string}
export interface FanFact {id:string;text:string;source:'team'|'said';at:number;messageId?:string}
export interface FanFacts {facts:FanFact[];off:string[]}
export interface ToldItem {id:string;at:number;by?:'ai'|'team';messageId?:string}

const LABELS:Record<string,string>={age:'Age',studies:'Studies or work',hobbies:'Hobbies',music:'Music',games:'Games',shows:'Shows and films',food:'Food',pets:'Pets',personality:'Personality',birthday:'Birthday',family:'Family',ambitions:'Ambitions'};
/** Her persona facts: the Her facts fields ("never" is a rule, not a fact) and the free "More facts" list. */
export function herFactItems(config:Pick<AIConfig,'creatorInfo'|'moreFacts'>):Fact[] {
  const fields=Object.entries(config.creatorInfo??{}).filter(([k,v])=>LABELS[k]&&String(v??'').trim()).map(([k,v])=>({id:`fact:${k}`,text:String(v).trim().slice(0,300),layer:'her' as const,source:`Her facts · ${LABELS[k]}`}));
  const more=(config.moreFacts??[]).filter(f=>f.text?.trim()).map(f=>({id:`fact:${f.id}`,text:f.text.trim().slice(0,300),layer:'her' as const,source:'Her facts · more'}));
  return [...fields,...more];
}
/** Her life today: today's moments and storyline beats (ids match the told log of server/life.ts). */
export function lifeItems(engine:Engine,creator:Creator,now:number):Fact[] {
  const date=herClock(creator.config,now).date,day=dayOf(engine,creator.id,date),life=lifeOf(engine,creator.id);
  const thread=(id:string)=>life.storylines.find(s=>s.id===id)?.title??'storyline';
  return [...(day?.moments??[]).map(m=>({id:m.id,text:m.text,layer:'life' as const,source:'Today'})),...(day?.beats??[]).map(b=>({id:b.id,text:b.text,layer:'life' as const,source:`Storyline · ${thread(b.storylineId)}`}))];
}
export const fanFactsOf=(engine:Engine,conversationId:string):FanFacts=>engine.store.get<FanFacts>('fan_facts',conversationId)??{facts:[],off:[]};
const saveFanFacts=(engine:Engine,conv:Pick<Conversation,'id'|'creatorId'>,value:FanFacts)=>engine.store.put('fan_facts',conv.id,{facts:value.facts.slice(-60),off:[...new Set(value.off)].slice(-100)},conv.creatorId);

/** Every fact for one fan's chat, with whether (and when) she told him, and whether it is switched off for him. */
export function factsFor(engine:Engine,creator:Creator,conv:Pick<Conversation,'id'>,now:number){
  const told=new Map(toldOf(engine,conv.id).map(t=>[t.id,t as ToldItem])),fan=fanFactsOf(engine,conv.id),off=new Set(fan.off);
  const facts:Fact[]=[...herFactItems(creator.config),...lifeItems(engine,creator,now),
    ...fan.facts.map(f=>({id:f.id,text:f.text,layer:'fan' as const,source:f.source==='said'?'She told him (not in her facts)':'For him only'}))];
  // Earlier days' beats he heard stay listed as told (so the list shows the whole thread with him).
  const known=new Set(facts.map(f=>f.id)),life=lifeOf(engine,creator.id);
  for(const t of told.values())if(!known.has(t.id)&&t.id.startsWith('beat:')){
    const [,sid,date]=t.id.split(':'),s=life.storylines.find(x=>x.id===sid),beat=s?.beats.find(b=>b.date===date);
    if(beat)facts.push({id:t.id,text:beat.text,layer:'life',source:`Storyline · ${s!.title} (${date})`});
  }
  return facts.map(f=>({...f,told:told.get(f.id)??null,off:off.has(f.id)}));
}

/** The team ticks or unticks a fact in his chat ("she told him this on Telegram" / "she never said that"). */
export function setTold(engine:Engine,conv:Pick<Conversation,'id'|'creatorId'>,id:string,told:boolean,at:number){
  const items=toldOf(engine,conv.id).filter(t=>t.id!==id) as ToldItem[];
  engine.store.put('told',conv.id,{items:told?[...items,{id,at,by:'team'}].slice(-200):items},conv.creatorId);
}
export function setOff(engine:Engine,conv:Pick<Conversation,'id'|'creatorId'>,id:string,off:boolean){
  const value=fanFactsOf(engine,conv.id);value.off=off?[...value.off,id]:value.off.filter(x=>x!==id);saveFanFacts(engine,conv,value);
}
/** A fact for this fan only; `said` facts come from what she told him herself, and are told by definition. */
export function addFanFact(engine:Engine,conv:Pick<Conversation,'id'|'creatorId'>,text:string,source:FanFact['source'],at:number,messageId?:string):FanFact {
  const value=fanFactsOf(engine,conv.id),clean=text.replace(/\s+/g,' ').trim().slice(0,200);
  const same=value.facts.find(f=>f.text.toLowerCase()===clean.toLowerCase());if(same)return same;
  const fact:FanFact={id:`fan:${randomUUID().slice(0,8)}`,text:clean,source,at,...(messageId?{messageId}:{})};
  value.facts.push(fact);saveFanFacts(engine,conv,value);
  if(source==='said'){const items=toldOf(engine,conv.id) as ToldItem[];engine.store.put('told',conv.id,{items:[...items,{id:fact.id,at,by:'ai',messageId}].slice(-200)},conv.creatorId);}
  return fact;
}
export function removeFanFact(engine:Engine,conv:Pick<Conversation,'id'|'creatorId'>,id:string){
  const value=fanFactsOf(engine,conv.id);value.facts=value.facts.filter(f=>f.id!==id);saveFanFacts(engine,conv,value);
}

/** For the writer: her facts switched off for him, and the facts for him only (team-added, and what she told him herself). */
export function writerFacts(engine:Engine,creator:Creator,conv:Pick<Conversation,'id'>,now:number){
  const all=factsFor(engine,creator,conv,now);
  return {off:all.filter(f=>f.off&&f.layer==='her').map(f=>f.id.replace(/^fact:/,'')),
    forHim:all.filter(f=>f.layer==='fan'&&!f.off).map(f=>f.text).slice(0,12),
    toldHer:all.filter(f=>f.layer==='her'&&f.told&&!f.off).map(f=>f.text).slice(0,8)};
}

/** Persona → Her facts: how many fans each fact was told to, out of the fans she has written to, by the Director's fan types. */
export function factStats(engine:Engine,creator:Creator){
  const convs=engine.store.all<Conversation>('conversation',creator.id).filter(c=>!c.playground&&engine.store.all<{conversationId:string;role:string}>('message',creator.id).some(m=>m.conversationId===c.id&&m.role==='ai'));
  const types=new Map(convs.map(c=>{const r=readFan(c.state,c.fan,creator.config);return [c.id,[r.tier,r.style]];}));
  const byFact=new Map<string,{fans:number;types:Record<string,number>}>();
  for(const c of convs)for(const t of toldOf(engine,c.id)){
    const row=byFact.get(t.id)??{fans:0,types:{}};row.fans++;for(const k of types.get(c.id)??[])if(k!=='new'&&k!=='neutral')row.types[k]=(row.types[k]??0)+1;byFact.set(t.id,row);
  }
  return {fans:convs.length,facts:herFactItems(creator.config).map(f=>({...f,...(byFact.get(f.id)??{fans:0,types:{}})}))};
}

// ── What she said about herself (cheap model, after a reply) ─────────────────────────────────────────────────────────
/** A reply worth reading for facts about her: she talks about herself (I, my, me). */
export const SELF_TALK=/\b(?:i'?m|im|i am|i'?ve|ive|i was|i have|i had|i got|i just|i love|i hate|i like|i work|i study|i live|my|me)\b/i;
const SAID_RULES=[
  'These are chat bubbles a creator just sent to a fan. List what she says about HERSELF that is a fact about her life (what she does, likes, has, plans, family, where she is, her day), at most 3, each under 15 words, third person ("she has a cat named mochi").',
  'Skip flirting, feelings about him, questions and anything about him. For each, give the id of the known fact it matches, or "" when it is new.',
].join('\n');
/** Reads her reply for facts about her: known ones are ticked as told; new ones become facts for this fan (so she stays consistent). */
export async function readSaid(engine:Engine,creator:Creator,conv:Pick<Conversation,'id'|'creatorId'>,bubbles:string[],messageId:string|undefined,now:number):Promise<{told:string[];added:string[]}> {
  const text=bubbles.join('\n');if(!SELF_TALK.test(text))return {told:[],added:[]};
  const provider=engine.provider(),brain=provider.brain;if(!provider.enabled||!provider.key||!brain?.model)return {told:[],added:[]};
  const spent=engine.budget();if(spent.daily+0.001>provider.dailyLimit||spent.total+0.001>provider.totalLimit)return {told:[],added:[]};
  // Background AI (server/ai-queue.ts): skipped for a dormant fan or once today's background share is used.
  if(engine.backgroundBlocked(conv.id))return {told:[],added:[]};
  const known=factsFor(engine,creator,conv,now).map(f=>({id:f.id,text:f.text})).slice(0,40);
  try{
    // A background call in the AI call queue: after every waiting reply (60 s cap so a hung request frees its slot).
    const result=await engine.ai.run({lane:'background'},async()=>{
      const response=await engine.transport('https://openrouter.ai/api/v1/chat/completions',{method:'POST',signal:AbortSignal.timeout(60_000),headers:{Authorization:`Bearer ${provider.key}`,'Content-Type':'application/json','X-OpenRouter-Title':'hole.fm'},
        body:JSON.stringify({...modelExtras(brain.model),model:brain.model,max_tokens:220,temperature:0,provider:{data_collection:'deny',require_parameters:true,...(brain.providerOnly?.length?{only:brain.providerOnly}:{})},
          response_format:{type:'json_schema',json_schema:{name:'her_said',strict:true,schema:{type:'object',properties:{said:{type:'array',items:{type:'object',properties:{text:{type:'string'},factId:{type:'string'}},required:['text','factId'],additionalProperties:false}}},required:['said'],additionalProperties:false}}},
          messages:[{role:'system',content:SAID_RULES},{role:'user',content:JSON.stringify({known,bubbles})}]})});
      return response.ok?await response.json():undefined;
    });
    if(!result)return {told:[],added:[]};
    const usage=result?.usage??{};
    const cost=Number(usage.cost??((usage.prompt_tokens??0)*(brain.inputPrice??0)+(usage.completion_tokens??0)*(brain.outputPrice??0))/1e6)||0;
    engine.store.put('usage',randomUUID(),{cost,createdAt:Date.now(),role:'facts',model:brain.model},creator.id);
    const choice=result?.choices?.[0];if(choice?.finish_reason!=='stop')return {told:[],added:[]};
    const said=(JSON.parse(String(choice.message.content)) as {said:{text:string;factId:string}[]}).said.slice(0,3);
    const ids=new Set(known.map(k=>k.id)),told:string[]=[],added:string[]=[];
    for(const s of said){
      if(s.factId&&ids.has(s.factId)){told.push(s.factId);continue;}
      const text=String(s.text??'').trim();if(text.length>=6)added.push(addFanFact(engine,conv,text,'said',now,messageId).id);
    }
    if(told.length){const items=toldOf(engine,conv.id) as ToldItem[],have=new Set(items.map(i=>i.id));engine.store.put('told',conv.id,{items:[...items,...told.filter(id=>!have.has(id)).map(id=>({id,at:now,by:'ai' as const,messageId}))].slice(-200)},conv.creatorId);}
    return {told,added};
  }catch{return {told:[],added:[]};}
}
