// Her life (docs/HUMAN-ARCHITECTURE.md): a real chatter has a day that carries over (a class in 5 minutes, editing content,
// mom asking about a trip, her birthday in two days) and a mood. Per creator, shared by all her fans:
//  - storylines: ongoing threads with dated beats; the owner adds them, the AI may propose some (studies, work, content,
//    hobbies, plans) for the owner to approve; family, health and money only ever come from the owner (owner, 2026-10-11:
//    hardships are configured by a person; the AI never invents one, but uses one her facts or a storyline has);
//  - today: once a day, at her local morning, a cheap model writes her schedule, mood, a few small moments and one beat per
//    storyline, only from her facts and storylines (never new people, money trouble, trips or anything explicit); the owner
//    can edit it and her edits win for that day.
// Per fan, the told log: what she already told him, so she continues a thread ("less blood today") instead of repeating it.
import {randomUUID} from 'node:crypto';
import {modelExtras} from './model-stack.ts';// V4 models: reasoning off (2026-11-29)
import type {Engine} from './engine.ts';
import type {AIConfig,Conversation,Creator,Decision,Media} from '../shared/types.ts';

export type StoryKind='studies'|'work'|'content'|'hobby'|'plans'|'family'|'health'|'money'|'other';
export const STORY_KINDS:StoryKind[]=['studies','work','content','hobby','plans','family','health','money','other'];
/** What the AI may propose on its own; the rest only ever come from the owner. */
export const PROPOSABLE:StoryKind[]=['studies','work','content','hobby','plans'];
export interface Storyline {id:string;title:string;kind:StoryKind;about:string;status:'active'|'proposed'|'ended';source:'owner'|'ai';beats:{date:string;text:string}[];startedOn:string;endsOn?:string}
export type Mood='happy'|'chill'|'tired'|'stressed'|'flirty'|'low';
export const MOODS:Mood[]=['happy','chill','tired','stressed','flirty','low'];
export interface Slot {from:number;to:number;doing:string;busy:boolean}
export interface LifeDay {date:string;mood:Mood;schedule:Slot[];moments:{id:string;text:string}[];beats:{storylineId:string;id:string;text:string}[];source:'model'|'owner';notes?:string;editedAt?:number;cost?:number}
export interface LifeState {storylines:Storyline[]}
/** What the writer gets about her life for one reply. */
export interface LifeView {now?:Slot;mood?:Mood;share:{id:string;text:string}[];follow:{id:string;text:string;thread:string}[];told:string[];notes?:string}

export const lifeKey=(creatorId:string)=>creatorId;
export const dayKey=(creatorId:string,date:string)=>`${creatorId}:${date}`;

/** Her local date, hour and weekday: her time zone (IANA), else her quiet-hours offset, else UTC. */
export function herClock(config:Pick<AIConfig,'timezone'|'quietHours'|'herTzOffset'>,now:number):{date:string;hour:number;weekday:string;zoned:boolean} {
  const tz=typeof config.timezone==='string'&&config.timezone?config.timezone:undefined;
  if(tz){
    try{
      const parts=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:tz,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23',weekday:'long'}).formatToParts(new Date(now)).map(p=>[p.type,p.value]));
      return {date:`${parts.year}-${parts.month}-${parts.day}`,hour:Number(parts.hour)+Number(parts.minute)/60,weekday:parts.weekday,zoned:true};
    }catch{/* an unknown zone falls back below */}
  }
  const set=typeof config.quietHours?.tzOffset==='number'?config.quietHours.tzOffset:typeof config.herTzOffset==='number'?config.herTzOffset:undefined;
  const offset=set??0,d=new Date(now+offset*3_600_000);
  return {date:d.toISOString().slice(0,10),hour:d.getUTCHours()+d.getUTCMinutes()/60,weekday:d.toLocaleDateString('en-US',{weekday:'long',timeZone:'UTC'}),zoned:set!==undefined};
}
/** Her local time for the writer ("Saturday afternoon (2:50 pm)"), from the same clock as her day. */
export function herTimeLabel(config:Pick<AIConfig,'timezone'|'quietHours'|'herTzOffset'>,now:number):string|undefined {
  const c=herClock(config,now);if(!c.zoned)return undefined;
  const h=Math.floor(c.hour),m=Math.round((c.hour-h)*60)%60,part=h<5?'late night':h<12?'morning':h<17?'afternoon':h<21?'evening':'night';
  return `${c.weekday} ${part} (${((h+11)%12)+1}:${String(m).padStart(2,'0')} ${h<12?'am':'pm'})`;
}
export const validZone=(tz:string)=>{try{new Intl.DateTimeFormat('en-US',{timeZone:tz});return true;}catch{return false;}};

export const lifeOf=(engine:Engine,creatorId:string):LifeState=>engine.store.get<LifeState>('life',lifeKey(creatorId))??{storylines:[]};
export const dayOf=(engine:Engine,creatorId:string,date:string)=>engine.store.get<LifeDay>('life_day',dayKey(creatorId,date));
export const slotAt=(day:LifeDay|undefined,hour:number)=>day?.schedule.find(s=>s.from<=s.to?hour>=s.from&&hour<s.to:hour>=s.from||hour<s.to);

/** Days until her birthday (MM-DD in Her facts), counted on her local date; undefined when not set or more than 14 days off. */
export function birthdayIn(birthday:string|undefined,date:string):number|undefined {
  const m=birthday?.trim().match(/^(\d{1,2})[-/.](\d{1,2})$/);if(!m)return undefined;
  const [y]=date.split('-').map(Number),today=Date.UTC(y,Number(date.slice(5,7))-1,Number(date.slice(8,10)));
  let next=Date.UTC(y,Number(m[1])-1,Number(m[2]));if(next<today)next=Date.UTC(y+1,Number(m[1])-1,Number(m[2]));
  const days=Math.round((next-today)/86_400_000);return days<=14?days:undefined;
}

type Told={items:{id:string;at:number;by?:'ai'|'team';messageId?:string}[]};
export const toldOf=(engine:Engine,conversationId:string)=>engine.store.get<Told>('told',conversationId)?.items??[];
export function markTold(engine:Engine,conv:Pick<Conversation,'id'|'creatorId'>,ids:string[],at:number){
  if(!ids.length)return;
  const items=[...toldOf(engine,conv.id).filter(i=>!ids.includes(i.id)),...ids.map(id=>({id,at,by:'ai' as const}))].slice(-200);
  engine.store.put('told',conv.id,{items},conv.creatorId);
}

/**
 * Her life for one reply to one fan: what she is doing right now, her mood, things from today she has not told him yet, and
 * news on threads he already heard about (a storyline with an earlier beat he was told and a new beat today).
 */
export function lifeFor(engine:Engine,creator:Creator,conv:Pick<Conversation,'id'>,now:number):LifeView|undefined {
  const clock=herClock(creator.config,now),day=dayOf(engine,creator.id,clock.date),life=lifeOf(engine,creator.id);
  const told=new Set(toldOf(engine,conv.id).map(t=>t.id)),bday=birthdayIn(creator.config.creatorInfo?.birthday,clock.date);
  if(!day&&bday===undefined)return undefined;
  const heard=(storylineId:string)=>[...told].some(id=>id.startsWith(`beat:${storylineId}:`));
  const beats=(day?.beats??[]).filter(b=>!told.has(b.id)&&life.storylines.some(s=>s.id===b.storylineId&&s.status==='active'));
  const thread=(id:string)=>life.storylines.find(s=>s.id===id)?.title??'';
  const birthday=bday===undefined?[]:[{id:`bday:${clock.date.slice(0,4)}`,text:bday===0?'today is her birthday':`her birthday is in ${bday} day${bday===1?'':'s'}`}].filter(b=>!told.has(b.id));
  const toldTexts=[...(day?.moments??[]),...(day?.beats??[])].filter(x=>told.has(x.id)).map(x=>x.text).slice(-5);
  return {now:slotAt(day,clock.hour),mood:day?.mood,
    share:[...birthday,...(day?.moments??[]).filter(m=>!told.has(m.id)),...beats.filter(b=>!heard(b.storylineId))].slice(0,5),
    follow:beats.filter(b=>heard(b.storylineId)).map(b=>({id:b.id,text:b.text,thread:thread(b.storylineId)})).slice(0,2),
    told:toldTexts,notes:day?.notes};
}

/**
 * Phase 5: a photo from her life, attached free when one matches what is going on in her day (a moment she has not told
 * him, or what she is doing right now). Only in a chatting turn (no offer, no PPV waiting, not cold, heat 1 at most), at
 * most one a session, never one he has seen. The writer gets the existing free-attachment line; it is never sold.
 */
export function withLifePhoto(engine:Engine,conv:Conversation,d:Decision,manual?:string):Decision {
  if(manual||d.offer||d.handoff||d.blocked||!['warm_up','build'].includes(d.beat??'')||conv.state.pendingOfferId||conv.state.cold>0||(conv.state.brain?.heat??0)>1)return d;
  // He is tired, down, stressed or not making sense: care or clarify comes first, never a picture of her lunch.
  const b=conv.state.brain;if(b&&(['tired','stressed','down'].includes(b.mood??'')||b.unclear||b.vulnerability!=='none'))return d;
  if(conv.state.lifePhotoSession&&conv.state.lifePhotoSession===conv.state.sessionId)return d;
  const photos=engine.catalogFor(conv).filter(m=>m.life&&m.description?.trim()&&!conv.state.seenMediaIds.includes(m.id)&&m.type!=='video');
  if(!photos.length)return d;
  // A photo from her day answers him asking about her day, never a hello (owner QA 2026-10-12: an iced-coffee pic on "Hey"):
  // from his third turn, and only when he asks what she is up to, how her day is or what she ate.
  const asked=/\b(?:wyd|wbu|hbu|what(?:'?s| is| are)? (?:u|you) (?:up to|doing|doin)|what u doin|how(?:'?s| is| was) (?:ur|your) (?:day|night|morning|evening)|what did (?:u|you) (?:do|eat|have|make|get up to)|what (?:u|you|r u|are you) (?:eating|having|making)|what have (?:u|you) been up to|show me (?:ur|your) day|where are (?:u|you))\b/i.test(lastFanText(engine,conv));
  if((conv.state.turns??0)<3||!asked)return d;
  const creator=engine.creatorFor(conv),view=lifeFor(engine,creator,conv,engine.now());if(!view)return d;
  const about=[view.now?.doing,...view.share.map(x=>x.text)].filter((x):x is string=>!!x),said=contentWords(about.join(' '));
  const photo=photos.find(m=>[...contentWords(m.description!)].some(w=>said.has(w)));if(!photo)return d;
  return {...d,offer:{price:0,media:[photo as Media],origin:'life'},reasons:[...d.reasons,`A photo from her day fits (${photo.description!.slice(0,60)}): shared free, once this session`]};
}
/** His latest turn: his messages since her last reply. */
const lastFanText=(engine:Engine,conv:Conversation)=>{const all=engine.messages(conv.id),k=all.findLastIndex(m=>m.role!=='fan');return all.slice(k+1).filter(m=>m.role==='fan').map(m=>m.content).join('\n');};
/** Words that say what a line is about (for spotting which life item a sent bubble mentioned). */
const STOP=new Set(['about','after','again','been','being','from','have','just','like','more','really','some','that','them','then','there','they','this','today','very','what','when','with','your','yours','gonna','wanna','still','going','doing','into','over','than','their','will','would','could','should']);
const contentWords=(t:string)=>new Set(t.toLowerCase().match(/[a-z]{4,}/g)?.filter(w=>!STOP.has(w))??[]);
/** Which items a reply talked about: the one the Director planned, or any sharing two or more content words with it. */
export function mentionedItems(items:{id:string;text:string}[],bubbles:string[],planned?:string):string[] {
  const said=contentWords(bubbles.join(' '));
  return [...new Set([...(planned&&items.some(i=>i.id===planned)?[planned]:[]),...items.filter(i=>{const w=[...contentWords(i.text)];return w.length>0&&w.filter(x=>said.has(x)).length>=Math.min(2,w.length);}).map(i=>i.id)])];
}
/** Which life items a reply talked about. */
export function mentioned(view:LifeView|undefined,bubbles:string[],planned?:string):string[] {
  if(!view)return [];
  const said=contentWords(bubbles.join(' ')),items=[...view.share,...view.follow];
  return [...new Set([...(planned&&items.some(i=>i.id===planned)?[planned]:[]),...items.filter(i=>{const w=[...contentWords(i.text)];return w.length>0&&w.filter(x=>said.has(x)).length>=Math.min(2,w.length);}).map(i=>i.id)])];
}

// ── Writing her day (cheap model, strict JSON) ─────────────────────────────────────────────────────────────────────────
const DAY_PROPS={
  mood:{type:'string',enum:MOODS},
  schedule:{type:'array',items:{type:'object',properties:{from:{type:'integer'},to:{type:'integer'},doing:{type:'string'},busy:{type:'boolean'}},required:['from','to','doing','busy'],additionalProperties:false}},
  moments:{type:'array',items:{type:'string'}},
  beats:{type:'array',items:{type:'object',properties:{storylineId:{type:'string'},text:{type:'string'}},required:['storylineId','text'],additionalProperties:false}},
};
const DAY_RULES=[
  'You plan one ordinary day in the life of an adult content creator, so that her chats feel real and consistent. Write in plain short notes, third person.',
  'Use ONLY her facts and her storylines. Never invent new people (only family she has and people in her storylines), and never invent money trouble, bills, debts, trips, travel, accidents, illness or other events: those appear only when her facts or a storyline already have them (then keep them consistent). Nothing sexual or explicit.',
  'mood: one of the given moods, plausible after yesterday. schedule: 5 to 8 blocks covering her waking hours (hours 0-23 in her local time, to may wrap past midnight), what she is doing, and busy=true when she could not text right away (class, work, gym, filming, driving).',
  'moments: 3 to 5 small, concrete things from today she could mention in a chat (what she ate, the weather, something funny, a show, a song), each under 15 words.',
  'beats: for each active storyline, today\'s small step or "no news", in under 20 words, consistent with its last beats.',
].join('\n');
const PROPOSE_RULES=[
  'Propose up to 3 ongoing storylines for an adult content creator, so her chats have threads that carry over days. Use only her facts; kinds: studies, work, content, hobby, plans.',
  'Never family, health, money trouble, relationships, travel or anything sexual. Each: a short title and one sentence about what is going on (for example "finishing her nursing semester: exams in two weeks").',
].join('\n');

async function json<T>(engine:Engine,creatorId:string,role:string,name:string,properties:Record<string,unknown>,system:string,user:string,maxTokens:number):Promise<(T&{cost:number})|undefined> {
  const provider=engine.provider(),brain=provider.brain;
  if(!provider.enabled||!provider.key||!brain?.model)return undefined;
  const spent=engine.budget();if(spent.daily+0.002>provider.dailyLimit||spent.total+0.002>provider.totalLimit)return undefined;
  try{
    // A background call in the AI call queue (server/ai-queue.ts): after every waiting reply (60 s cap so a hung request
    // frees its slot). Her day is not held to the background share: every reply that day reads it.
    const result=await engine.ai.run({lane:'background'},async()=>{
      const response=await engine.transport('https://openrouter.ai/api/v1/chat/completions',{method:'POST',signal:AbortSignal.timeout(60_000),headers:{Authorization:`Bearer ${provider.key}`,'Content-Type':'application/json','X-OpenRouter-Title':'hole.fm'},
        body:JSON.stringify({...modelExtras(brain.model),model:brain.model,max_tokens:maxTokens,temperature:0.8,provider:{data_collection:'deny',require_parameters:true,...(brain.providerOnly?.length?{only:brain.providerOnly}:{})},
          response_format:{type:'json_schema',json_schema:{name,strict:true,schema:{type:'object',properties,required:Object.keys(properties),additionalProperties:false}}},
          messages:[{role:'system',content:system},{role:'user',content:user}]})});
      return response.ok?await response.json():undefined;
    });
    if(!result)return undefined;
    const usage=result?.usage??{};
    const cost=Number(usage.cost??((usage.prompt_tokens??0)*(brain.inputPrice??0)+(usage.completion_tokens??0)*(brain.outputPrice??0))/1e6)||0;
    engine.store.put('usage',randomUUID(),{cost,createdAt:Date.now(),role,model:brain.model},creatorId);
    const choice=result?.choices?.[0];if(choice?.message?.refusal||choice?.finish_reason!=='stop')return undefined;
    return {...JSON.parse(String(choice.message.content).replace(/^```(?:json)?\s*|\s*```$/g,'')) as T,cost};
  }catch{return undefined;}
}

const clean=(s:unknown,max:number)=>String(s??'').replace(/\s+/g,' ').trim().slice(0,max);
/** A model's day, checked: known moods, sane hours, short notes, beats only for her active storylines. */
export function readDay(raw:{mood?:unknown;schedule?:unknown;moments?:unknown;beats?:unknown},storylines:Storyline[],date:string):LifeDay|undefined {
  const mood=MOODS.includes(raw.mood as Mood)?raw.mood as Mood:undefined;if(!mood)return undefined;
  const schedule=(Array.isArray(raw.schedule)?raw.schedule:[]).map((s:any)=>({from:Math.round(Number(s?.from)),to:Math.round(Number(s?.to)),doing:clean(s?.doing,80),busy:!!s?.busy}))
    .filter(s=>s.doing&&Number.isInteger(s.from)&&Number.isInteger(s.to)&&s.from>=0&&s.from<=23&&s.to>=0&&s.to<=24&&s.from!==s.to).slice(0,10);
  const active=new Set(storylines.filter(s=>s.status==='active').map(s=>s.id));
  const moments=(Array.isArray(raw.moments)?raw.moments:[]).map(m=>clean(m,120)).filter(Boolean).slice(0,5).map((text,i)=>({id:`moment:${date}:${i}`,text}));
  const beats=(Array.isArray(raw.beats)?raw.beats:[]).map((b:any)=>({storylineId:String(b?.storylineId??''),text:clean(b?.text,140)}))
    .filter(b=>active.has(b.storylineId)&&b.text&&!/^no news\.?$/i.test(b.text)).map(b=>({...b,id:`beat:${b.storylineId}:${date}`}));
  if(!schedule.length)return undefined;
  return {date,mood,schedule,moments,beats,source:'model'};
}

/** Her facts, bio and storylines as the input for her day (and for proposals). */
function lifeInput(creator:Creator,life:LifeState,extra:Record<string,unknown>){
  const c=creator.config;
  return JSON.stringify({herFacts:c.creatorInfo??{},bio:String(c.bio??'').slice(0,600),
    storylines:life.storylines.filter(s=>s.status==='active').map(s=>({id:s.id,kind:s.kind,title:s.title,about:s.about,lastBeats:s.beats.slice(-3)})),...extra});
}

/** Writes today for her (once per her local date). The beats are appended to their storylines (last 14 kept). */
export async function writeDay(engine:Engine,creator:Creator,now:number):Promise<LifeDay|undefined> {
  const clock=herClock(creator.config,now),life=lifeOf(engine,creator.id);
  const yesterday=engine.store.all<LifeDay>('life_day',creator.id).filter(d=>d.date<clock.date).sort((a,b)=>a.date<b.date?1:-1)[0];
  const out=await json<{mood:string;schedule:Slot[];moments:string[];beats:{storylineId:string;text:string}[]}>(engine,creator.id,'life','her_day',DAY_PROPS,DAY_RULES,
    lifeInput(creator,life,{date:clock.date,weekday:clock.weekday,moods:MOODS,yesterday:yesterday?{mood:yesterday.mood,moments:yesterday.moments.map(m=>m.text),beats:yesterday.beats.map(b=>b.text)}:null}),900);
  if(!out)return undefined;
  const day=readDay(out,life.storylines,clock.date);if(!day)return undefined;
  const existing=dayOf(engine,creator.id,clock.date);
  if(existing?.source==='owner')return existing;
  day.cost=out.cost;day.notes=existing?.notes;
  engine.store.put('life_day',dayKey(creator.id,clock.date),day,creator.id);
  life.storylines=life.storylines.map(s=>{const b=day.beats.find(x=>x.storylineId===s.id);return b?{...s,beats:[...s.beats.filter(x=>x.date!==clock.date),{date:clock.date,text:b.text}].slice(-14)}:s;});
  engine.store.put('life',lifeKey(creator.id),life,creator.id);
  engine.store.audit('life_day_written',{date:clock.date,moments:day.moments.length,beats:day.beats.length},creator.id);
  return day;
}

/** Up to 3 storylines proposed from her facts (studies, work, content, hobbies, plans only), waiting for the owner. */
export async function proposeStorylines(engine:Engine,creator:Creator,now:number):Promise<Storyline[]> {
  const life=lifeOf(engine,creator.id),date=herClock(creator.config,now).date;
  const out=await json<{storylines:{kind:string;title:string;about:string}[]}>(engine,creator.id,'life','storylines',
    {storylines:{type:'array',items:{type:'object',properties:{kind:{type:'string',enum:PROPOSABLE},title:{type:'string'},about:{type:'string'}},required:['kind','title','about'],additionalProperties:false}}},
    PROPOSE_RULES,lifeInput(creator,life,{existing:life.storylines.map(s=>s.title)}),500);
  const proposed=(out?.storylines??[]).filter(s=>PROPOSABLE.includes(s.kind as StoryKind)&&clean(s.title,60)).slice(0,3)
    .map(s=>({id:randomUUID(),title:clean(s.title,60),kind:s.kind as StoryKind,about:clean(s.about,200),status:'proposed' as const,source:'ai' as const,beats:[],startedOn:date}));
  if(proposed.length){life.storylines=[...life.storylines,...proposed];engine.store.put('life',lifeKey(creator.id),life,creator.id);}
  return proposed;
}
