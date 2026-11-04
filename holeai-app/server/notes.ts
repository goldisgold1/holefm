// Her notes on him, taken on every message of his ($0, no model; owner 2026-10-12: "take notes of him every turn, show the facts she
// learns"). The plain facts a fan states about himself (his job, where he is from, his hobbies, his name, his age, his pets) go into
// her memory of him right away, so "she knows enough about him" (the Director's rapport goal) never waits on the Brain, which can miss
// them or fall back. The Brain's own suggestions still add the subtler ones (server/pipeline.ts).
import {randomUUID} from 'node:crypto';
import type {Store} from './store.ts';
import type {Conversation,MemoryFact} from '../shared/types.ts';

export interface Note {key:'name'|'job'|'city'|'hobbies'|'age'|'pets';value:string}
const JOBS='construction|plumbing|plumber|electrician|electrical|roofing|roofer|welding|welder|carpenter|carpentry|landscaping|mechanic|trucking|trucker|truck driver|driver|nurse|nursing|teacher|engineer|engineering|chef|cook|cop|police|firefighter|army|navy|marines?|military|sales|marketing|accountant|accounting|finance|banking|lawyer|doctor|it|tech|software|developer|programmer|manager|warehouse|retail|bartender|barber|contractor|farmer|farming|pilot|student|cashier|security|real estate|insurance|healthcare|medic|paramedic|mining|oil(?: and gas| field|field)?|logistics|delivery|plumbing|hvac|fitness|personal trainer|trainer|dentist|pharmacist|vet|artist|musician|photographer|designer|consultant|business|self employed|freelancer';
const PLACES='alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming|nyc|la|chicago|houston|dallas|austin|miami|atlanta|boston|seattle|denver|phoenix|vegas|las vegas|san diego|san francisco|canada|toronto|uk|england|london|scotland|ireland|australia|sydney|germany|france|spain|italy|netherlands|poland|sweden|norway|mexico|brazil|philippines|india|dubai|japan|korea|new zealand|south africa';
const NOT_HOBBY=new Set(['talking','chatting','texting','being','doing','going','getting','seeing','watching','looking','thinking','waiting','working','having','saying','trying','making','feeling','something','nothing','anything','everything','morning','evening','thing','sexting','teasing','flirting']);
const NOT_NAME=new Set(['Good','Fine','Ok','Okay','Tired','Here','Back','Home','Bored','Just','So','Not','Done','Free','Busy','Down','Up','Off','On','From','In','At','Hungry','Horny','Single','Married','New','Sorry','Glad','Happy','Sad','Alright','Great','Cool','Chilling','Working','Fr','Lol',
  // "call me daddy" is a pet name he wants, "call me later" a time (QA 6 re-run 2026-10-13: his name was saved as Daddy).
  'Daddy','Papi','Sir','Master','King','Baby','Babe','Bby','Honey','Love','Handsome','Stud','Boss','Zaddy','Yours','Later','Sometime','Tonight','Tomorrow','Now','Maybe','Whatever','Anything','Anytime','Soon']);
const ALIASES:Record<string,string[]>={hobbies:['hobbies','hobby','interests','likes'],job:['job','work','occupation'],city:['city','location','from','hometown','state'],name:['name'],age:['age'],pets:['pets','pet','dog','cat']};
const title=(s:string)=>s.replace(/\b\w/g,c=>c.toUpperCase());

/** The plain facts in one message of his. */
export function noteFacts(text:string):Note[] {
  const out:Note[]=[],lower=text.toLowerCase();
  const name=text.match(/\b(?:[Mm]y name(?:'?s| is)|[Tt]he name(?:'?s| is)|[Nn]ame'?s|[Cc]all me)\s+([A-Za-z][a-z]{1,15})\b/)??text.match(/\b(?:[Ii]'?m|[Ii]m|[Tt]his is)\s+([A-Z][a-z]{1,15})\b/);
  if(name&&!NOT_NAME.has(title(name[1])))out.push({key:'name',value:title(name[1])});
  const job=lower.match(new RegExp(`\\b(?:i work (?:in|at|as an?|as|for|with)|i do|i'?m an?|im an?|i'?m in|im in|my job is|work(?:ing)? (?:as an?|in))\\s+(${JOBS})s?\\b`));
  if(job)out.push({key:'job',value:job[1]});
  const place=lower.match(new RegExp(`\\b(?:i'?m from|im from|from|i live in|live in|i'?m in|im in|born in|based in)\\s+(${PLACES})\\b`));
  if(place&&!(job&&place[1]===job[1]))out.push({key:'city',value:title(place[1])});
  for(const m of lower.matchAll(/\bi (?:like|love|enjoy|do|go|play|am into|'m into|m into)\s+(?:to\s+)?([a-z]{4,}ing|golf|soccer|football|basketball|baseball|hockey|tennis|guitar|piano|music|movies|anime|video games|games|cars|motorcycles|bikes|the gym|gym|hiking|camping)\b/g))
    if(!NOT_HOBBY.has(m[1]))out.push({key:'hobbies',value:m[1].replace(/^the /,'')});
  const age=lower.match(/\b(?:i'?m|im|i am)\s+(\d{2})\b(?!\s*(?:min|mins|minutes|hours|hrs|days|weeks|months|miles|km|%|\$))|\b(\d{2})\s*(?:years old|yrs old|yo|y\/o)\b/);
  const n=Number(age?.[1]??age?.[2]);if(n>=18&&n<=99)out.push({key:'age',value:String(n)});
  const pet=lower.match(/\bmy (dog|cat|puppy|kitten|pup)\b(?:'?s name is| named| called| is called)?\s*([a-z]{2,12})?/);
  if(pet)out.push({key:'pets',value:pet[2]&&!['is','was','and','just','loves','likes'].includes(pet[2])?`${pet[1]} ${title(pet[2])}`:pet[1]});
  return out;
}

/** Saves his facts from one message into her memory of him (accepted; hobbies add up, other facts keep the newest value). */
export function takeNotes(store:Store,conv:Conversation,text:string,messageId:string,now:number):MemoryFact[] {
  const notes=noteFacts(text);if(!notes.length)return [];
  const mine=store.all<MemoryFact>('memory',conv.creatorId).filter(m=>m.conversationId===conv.id),saved:MemoryFact[]=[];
  for(const note of notes){
    // The same fact under a related key (the Brain or the team may say hobby, work, location) is one fact.
    const had=mine.find(m=>(ALIASES[note.key]??[note.key]).includes(m.key.toLowerCase()));
    if(had&&had.value.toLowerCase().includes(note.value.toLowerCase()))continue;
    if(note.key==='hobbies'&&had){const list=had.value.split(/\s*,\s*/).filter(Boolean);if(list.includes(note.value)||list.length>=5)continue;
      const next={...had,value:[...list,note.value].join(', '),sourceMessageIds:[...new Set([...had.sourceMessageIds,messageId])].slice(-8),accepted:true,updatedAt:now};store.put('memory',next.id,next,conv.creatorId);saved.push(next);continue;}
    if(had&&had.value.toLowerCase()===note.value.toLowerCase())continue;
    const fact:MemoryFact={...(had??{}),id:had?.id??randomUUID(),conversationId:conv.id,key:note.key,value:note.value,sourceMessageIds:[messageId],provenance:'auto_basic',accepted:true,updatedAt:now} as MemoryFact;
    store.put('memory',fact.id,fact,conv.creatorId);saved.push(fact);
  }
  if(saved.length)store.audit('memory_noted',{conversationId:conv.id,keys:saved.map(f=>f.key)},conv.creatorId);
  return saved;
}
