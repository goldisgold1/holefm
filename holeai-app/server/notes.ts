// Her notes on him, taken on every message of his ($0, no model; owner 2026-10-12: "take notes of him every turn, show the facts she
// learns"). The plain facts a fan states about himself (his job, where he is from, his hobbies, his name, his age, his pets) go into
// her memory of him right away, so "she knows enough about him" (the Director's rapport goal) never waits on the Brain, which can miss
// them or fall back. The Brain's own suggestions still add the subtler ones (server/pipeline.ts).
import {randomUUID} from 'node:crypto';
import type {Store} from './store.ts';
import type {Conversation,MemoryFact} from '../shared/types.ts';
import {careFact} from './memory.ts';

/** ROUND2 1129: what else he says about himself, in his own words, under 'noted:' keys (the rapport count skips them, so when she
 *  opens the flirt and starts selling is unchanged). MEASURED Nov 29: the basic notes matched 0 of his 220 Stacked messages. */
export const NOTED_KEYS=['noted: workplace','noted: home','noted: likes','noted: purchase','noted: request','noted: asked to see'] as const;
export type NotedKey=typeof NOTED_KEYS[number];
/** Per fan (TARGET): one fact per noted key; a list key keeps his newest NOTED_ITEMS_MAX items, each at most NOTED_ITEM_CHARS. */
export const NOTED_ITEMS_MAX=5,NOTED_ITEM_CHARS=60;
const LIST_KEYS=new Set<string>(['noted: likes','noted: purchase','noted: request','noted: asked to see']);
/** What a noted fact is, for the Director's callback ("he bought a new truck"). */
const NOTED_LABEL:Record<NotedKey,string>={'noted: workplace':'he works at','noted: home':'he lives in','noted: likes':'he likes','noted: purchase':'he bought','noted: request':'he asked her to','noted: asked to see':'he asked to see'};
export const notedLabel=(key:string,value:string)=>key in NOTED_LABEL?`${NOTED_LABEL[key as NotedKey]} ${value}`:value;
export interface Note {key:'name'|'job'|'city'|'hobbies'|'age'|'pets'|NotedKey;value:string}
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
  return [...out,...notedFacts(lower,out)];
}

// ---- Noted facts (ROUND2 1129): only his own words (a substring of his message), never about her, never filler. ----
const END=String.raw`(?=\s*(?:[.,!?;:)]|$)|\s+(?:and|but|so|lol|lmao|haha|rn|too|tho|though|now|today|tonight|btw|honestly|a lot)\b)`;
const HER=/\b(?:u|you|ur|your|youre|yours|ya|her|she)\b/;
const HER_CONTENT=/\b(?:pics?|photos?|pictures?|vids?|videos?|nudes?|content|ppvs?|sub|subscription|selfies?|feet|body|boobs|ass|tits|naked|nude|see (?:u|you|ur|your|more))\b/;
const VAGUE=/^(?:it|that|this|them|those|these|one|some|something|anything|everything|nothing|stuff|things?|more|how|what|when|where|why|who|the way|being|to|talking|chatting|texting|my|here|there|home|work|bed|the bed|school|the gym|in|on|at|with|if|about|for|by|like)\b/;
/** A request she may bring up again (a callback): asking her to recommend, help, teach, sing, play, cook, guess or tell him about
 *  something. Asking her to send, show, make, wear, take or do something is about her content or sex: kept for the writer only. */
const PLAIN_ASK=/^(?:recommend|suggest|help|teach|sing|play|cook|guess|pick|choose|explain|tell me (?:about|a|how|what|where|why|which))\b/;
const CONTENT_ASK=/^(?:send|show|make|wear|take|do|film|record|post|share|let me see|give me)\b/;
const WORKPLACE=new RegExp(String.raw`\bi (?:work|been working|am working|'?m working|m working) (?:at|for)\s+((?:the |a |an )?[a-z0-9][a-z0-9 &'-]{1,40}?)`+END);
const HOME=new RegExp(String.raw`\b(?:i live in|i'?m from|im from|i am from|i grew up in|i'?m based in|im based in)\s+([a-z][a-z0-9 .'-]{1,40}?)`+END);
const LIKES=new RegExp(String.raw`\bi (?:really |also |just |kinda |totally )?(?:like|love|enjoy|am into|'?m into|am a (?:big |huge )?fan of|'?m a (?:big |huge )?fan of)\s+([a-z0-9][a-z0-9 &'-]{2,40}?)`+END,'g');
const FAVOURITE=new RegExp(String.raw`\bmy ((?:fav(?:ou?rite)?|fave) [a-z]{3,15}(?: [a-z]{3,15})? is [a-z0-9][a-z0-9 &'-]{1,30}?)`+END);
const PURCHASE=new RegExp(String.raw`\bi (?:just |finally |recently )?(?:bought|got me|picked up|ordered)\s+((?:a |an |my |some |new |the |me a )[a-z0-9][a-z0-9 &'-]{1,40}?)`+END);
const REQUEST=new RegExp(String.raw`\b(?:can|could|would|will) (?:u|you) (?:please |pls )?([a-z][a-z0-9 &'-]{3,50}?)(?:\s*\?|`+END.slice(3,-1)+')');
const item=(v:string)=>v.trim().replace(/\s+/g,' ').slice(0,NOTED_ITEM_CHARS).trim();
/** The noted facts in one message (lowercased), next to the basic notes already found in it (those win on their subject). */
function notedFacts(lower:string,basic:Note[]):Note[] {
  const out:Note[]=[],has=(k:string)=>basic.some(n=>n.key===k);
  const plain=(v:string)=>!HER.test(v)&&!VAGUE.test(v)&&!careFact({key:'',value:v});
  const w=lower.match(WORKPLACE)?.[1];if(w&&plain(w)&&!has('job'))out.push({key:'noted: workplace',value:item(w)});
  const h=lower.match(HOME)?.[1];if(h&&plain(h)&&!has('city'))out.push({key:'noted: home',value:item(h)});
  const hobbies=basic.filter(n=>n.key==='hobbies').map(n=>n.value);
  for(const m of lower.matchAll(LIKES)){const v=m[1];if(plain(v)&&!HER_CONTENT.test(v)&&v.split(/\s+/).length<=5&&!hobbies.some(x=>v.startsWith(x)))out.push({key:'noted: likes',value:item(v)});}
  const f=lower.match(FAVOURITE)?.[1];if(f&&plain(f.replace(/^\S+ /,'')))out.push({key:'noted: likes',value:item(f)});
  const p=lower.match(PURCHASE)?.[1];if(p&&!HER.test(p)&&!HER_CONTENT.test(p)&&!careFact({key:'',value:p}))out.push({key:'noted: purchase',value:item(p)});
  // What he asked her for, four words or more ("can u tell me more" is not a request), by its verb: a plain ask (recommend, help,
  // tell me about…) can be called back; asking her to send, show, make, wear or do something is about her content or sex, kept
  // for the writer only with care: she never brings it up herself (selling stays with the funnel). Any other "can u…" (a question
  // about her) is not his fact. A pet name he wants ("call me daddy") is never a request.
  const r=lower.match(REQUEST)?.[1];
  if(r&&r.split(/\s+/).length>=4&&!/\bcall me\b/.test(r)){
    const sensitive=HER_CONTENT.test(r)||careFact({key:'',value:r})||/\b(?:cum|horny|hard|wet|naked|nude|kiss|touch|suck|lick|ride|moan)\w*/.test(r);
    if(PLAIN_ASK.test(r)&&!sensitive)out.push({key:'noted: request',value:item(r)});
    else if(CONTENT_ASK.test(r)||(PLAIN_ASK.test(r)&&sensitive))out.push({key:'noted: asked to see',value:item(r)});
  }
  return out;
}

/** Saves his facts from one message into her memory of him (accepted; hobbies add up, other facts keep the newest value). */
export function takeNotes(store:Store,conv:Conversation,text:string,messageId:string,now:number):MemoryFact[] {
  const notes=noteFacts(text);if(!notes.length)return [];
  const mine=store.all<MemoryFact>('memory',conv.creatorId).filter(m=>m.conversationId===conv.id),saved:MemoryFact[]=[];
  for(const note of notes){
    // A noted fact: one record per key per fan; a list key keeps his newest NOTED_ITEMS_MAX items (the cap per fan).
    if(note.key.startsWith('noted: ')){
      const had=mine.find(m=>m.key===note.key),list=had&&LIST_KEYS.has(note.key)?had.value.split(/\s*;\s*/).filter(Boolean):[];
      if(had&&(had.value===note.value||list.includes(note.value)))continue;
      const value=LIST_KEYS.has(note.key)?[...list,note.value].slice(-NOTED_ITEMS_MAX).join('; '):note.value;
      const fact:MemoryFact={...(had??{}),id:had?.id??randomUUID(),conversationId:conv.id,key:note.key,value,sourceMessageIds:[...new Set([...(had?.sourceMessageIds??[]),messageId])].slice(-8),
        provenance:'auto_basic',accepted:true,updatedAt:now,...(note.key==='noted: asked to see'?{care:true}:{})} as MemoryFact;
      store.put('memory',fact.id,fact,conv.creatorId);saved.push(fact);if(!had)mine.push(fact);else Object.assign(had,fact);continue;
    }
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
