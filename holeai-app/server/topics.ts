// The Director's topic plan (owner, 2026-10-11): she reacts to what he said, then either digs into it or starts a new topic,
// the way a real girl texts ("soooo what r u up to rn?", "what did u eat today, i just had steak it was so good"). The
// benchmark bot only ever digs into his last message; a person also changes the subject, shares first and asks something
// random. The Director decides which (talk.ts): it digs while he gives real answers, for two or three turns on one thread,
// and switches when the thread is used up or he goes short. The new topic comes from this bank: the basics she wants to know,
// what is going on right now (by her local time), fun random ones, something he told her before, and in the build stage
// the bridge topics that lead toward flirting. Every topic is used once (the "right now" ones once a session).

export type TopicKind='basic'|'now'|'fun'|'him'|'bridge';
export interface Topic {
  id:string; kind:TopicKind;
  /** What she asks him. */
  ask:string;
  /** What she shares first (her side of it); none for the basics, where she shares about her day. */
  share?:string;
  /** Her local hours it fits (start, end; wraps past midnight). */
  hours?:[number,number];
  /** The question-tracking topic it covers (writer QUESTION_TOPICS): skipped once she asked it or knows it. */
  covers?:string;
  /** Bridge topics that need him to have flirted at least once (or her flirt test) this session. */
  warm?:boolean;
  /** Fits a GFE fan (sweet, connection) when the Director picks a bridge topic for him. */
  sweet?:boolean;
}

export const TOPICS:Topic[]=[
  // The basics: what she would want to know about a guy she just started texting.
  {id:'name',kind:'basic',ask:'his name (you do not know it yet)',covers:'his name'},
  {id:'from',kind:'basic',ask:'where he is from',covers:'where he is from'},
  {id:'work',kind:'basic',ask:'what he does for work',share:'what you have been busy with today (your studies or work, as in Her facts)',covers:'his work'},
  {id:'day',kind:'basic',ask:'how his day is going',covers:'his day'},
  // Right now: everyday, random, by her local time.
  {id:'rn',kind:'now',ask:'what he is up to right now',share:'what you are doing right now, one specific thing (lying in bed scrolling, just got out of the shower, making food)',covers:'what he is doing'},
  {id:'food',kind:'now',ask:'what he ate today',share:'what you ate today, something specific and real (like "just had some steak and it was so good")'},
  {id:'coffee',kind:'now',ask:'if he is a coffee person and how he takes it',share:'your coffee order, or that you just woke up',hours:[5,12]},
  {id:'tonight',kind:'now',ask:'what he is doing tonight',share:'your plans tonight (staying in, a show, a bath)',hours:[16,23],covers:'what he is doing'},
  {id:'late',kind:'now',ask:'why he is still up so late',share:'that you cannot sleep, or just got in bed',hours:[23,4]},
  {id:'gym',kind:'now',ask:'if he works out',share:'whether you went to the gym today or skipped it (honest and funny)'},
  {id:'music',kind:'now',ask:'what he has been listening to lately',share:'a song or artist you have on repeat (from Her facts if set)'},
  {id:'show',kind:'now',ask:'if he is watching anything good lately',share:'what you are watching right now (from Her facts if set)'},
  {id:'pets',kind:'now',ask:'if he has any pets, or if he is a dog or a cat person',share:'your pet (from Her facts), or the one you want'},
  {id:'weekend',kind:'now',ask:'what he is doing this weekend',share:'your weekend plans',covers:'his weekend'},
  // Fun and random: easy to answer, they give the chat energy.
  {id:'wyr',kind:'fun',ask:'a fun would-you-rather (beach or mountains, pizza or tacos, a night in or a night out)'},
  {id:'teleport',kind:'fun',ask:'where he would go if he could teleport anywhere right now',share:'where you would go'},
  {id:'order',kind:'fun',ask:'his go-to fast food order',share:'yours'},
  {id:'guilty',kind:'fun',ask:'his guilty pleasure (a show, a food, a song)',share:'yours, a little embarrassing'},
  {id:'kid',kind:'fun',ask:'what he wanted to be when he was a kid',share:'what you wanted to be'},
  {id:'talent',kind:'fun',ask:'if he has any random talents',share:'a silly talent of yours'},
  {id:'spontaneous',kind:'fun',ask:'the most spontaneous thing he has ever done',share:'yours, in a few words'},
  // Bridges toward flirting (build stage, after rapport): about him and her, attraction, dating.
  {id:'type',kind:'bridge',ask:'what his type is',share:'a playful hint that you might be it'},
  {id:'date',kind:'bridge',ask:'his idea of a perfect date',share:'yours, cute and specific',sweet:true},
  {id:'notice',kind:'bridge',ask:'the first thing he notices in a girl',share:'what you notice first in a guy'},
  {id:'cuddle',kind:'bridge',ask:'if he is a cuddler',share:'that you are a big cuddler',sweet:true},
  {id:'sweet',kind:'bridge',ask:'if he is always this sweet or just with you',sweet:true},
  {id:'kisser',kind:'bridge',ask:'if he is a good kisser (teasing him)',warm:true},
  {id:'thinking',kind:'bridge',ask:'what he would do if you were there with him right now (playful, not sexual yet)',warm:true},
];
/** Topics about right now: used once a session, so tomorrow she can ask what he ate again. */
export const SESSION_TOPICS=new Set(TOPICS.filter(t=>t.kind==='now').map(t=>t.id));

/** A small stable hash: the same conversation and turn always pick the same topic (a rewrite keeps the plan). */
export function pick(seed:string,n:number):number{let h=2166136261;for(let k=0;k<seed.length;k++){h^=seed.charCodeAt(k);h=Math.imul(h,16777619);}return n>0?(h>>>0)%n:0;}
const inHours=(h:number,[a,b]:[number,number])=>a<b?h>=a&&h<b:h>=a||h<b;

export interface TopicContext {
  beat:'warm_up'|'build'; style:'neutral'|'gfe'|'transactional';
  /** Topics used, the kind of the last one, her local hour (undefined: her timezone is not set), the stable seed. */
  used:string[]; lastKind?:string; hour?:number; seed:string;
  /** His turn number (her first question on his first turns follows from what he said, never his name). */
  turn?:number;
  /** Question topics she already asked or knows (writer QUESTION_TOPICS names). */
  done:string[];
  rapportDone:boolean; warm:boolean;
  /** Early in their chat (his first messages): only then may she ask his name; never in an ongoing relationship. */
  early?:boolean;
  /** Things he told her that she has not brought up yet. */
  himFacts:{key:string;value:string}[];
}

/** Which kinds the Director reaches for, by stage and his chat style (weights). */
function weights(c:TopicContext):Partial<Record<TopicKind,number>>{
  // An ongoing relationship never gets the getting-to-know basics (where are u from, what do u do).
  if(c.early===false)return c.rapportDone&&c.beat==='build'?(c.style==='gfe'?{bridge:3,him:3,now:3,fun:1}:{bridge:2,him:2,now:3,fun:2}):{now:4,fun:2,him:2};
  if(c.beat==='warm_up')return {basic:3,now:4,fun:1};
  if(!c.rapportDone)return {basic:2,now:3,fun:2,him:1};
  return c.style==='gfe'?{bridge:3,him:3,now:2,fun:1}:{bridge:3,him:2,now:2,fun:2,basic:1};
}

/** The next topic: his name first when she does not know it, then a weighted pick that does not repeat the last kind. */
export function nextTopic(c:TopicContext):Topic|undefined{
  const used=new Set(c.used),done=new Set(c.done);
  const fits=(t:Topic)=>!(t.id==='name'&&c.early===false)&&!used.has(t.id)&&!(t.covers&&done.has(t.covers))&&(!t.hours||(c.hour!==undefined&&inHours(c.hour,t.hours)))
    &&(t.kind!=='bridge'||(c.beat==='build'&&c.rapportDone&&(!t.warm||c.warm)&&(c.style!=='gfe'||t.sweet||t.warm)));
  const name=TOPICS[0];
  // Not on his first two turns (opener check 2026-10-12: "what's ur name btw" as her first question read as an interrogation).
  if(c.early!==false&&fits(name)&&(c.turn??99)>=3)return name;
  const him=c.himFacts.filter(f=>!used.has(`him:${f.key}`)).map(f=>({id:`him:${f.key}`,kind:'him' as const,ask:`more about his ${f.key} (${f.value.slice(0,80)}), like you remembered it and are curious`}));
  const pool=[...TOPICS.filter(fits),...him];
  if(!pool.length)return undefined;
  const w=weights(c),kinds=(Object.keys(w) as TopicKind[]).filter(k=>pool.some(t=>t.kind===k));
  const fresh=kinds.filter(k=>k!==c.lastKind),choose=fresh.length?fresh:kinds;
  if(!choose.length)return pool[pick(c.seed,pool.length)];
  const total=choose.reduce((n,k)=>n+(w[k]??0),0);let r=pick(`${c.seed}:kind`,total);
  const kind=choose.find(k=>(r-=w[k]??0)<0)??choose[0],of=pool.filter(t=>t.kind===kind);
  return of[pick(`${c.seed}:${kind}`,of.length)];
}
