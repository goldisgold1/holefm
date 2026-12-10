// The Director's read of a fan (docs/CHATTING-FRAMEWORK.md, owner definitions 2026-10-11). Two separate dimensions:
//  - spend tier: new (no PPV offered yet), time waster (was sent PPVs and bought none), regular (has bought; under $200),
//    whale (over $200);
//  - chat style: GFE (talks a lot, asks about her a lot, flirts a lot, takes it slow), transactional (short messages, asks for
//    content), neutral.
// A GFE fan can be a whale. On each dimension a fan list the team put him in wins, then what his behaviour shows, then the
// default. Behaviour only (what he writes, buys, opens and asks for), never who he seems to be.
import {notedLabel} from './notes.ts';// ROUND2 1129: his noted facts say what they are in a callback
import type {AIConfig,BrainOutput,ChatStyle,Decision,FanProfile,FunnelState,SpendTier} from '../shared/types.ts';
import type {DirectorRead} from './talk.ts';
import {secondTry} from './ledger.ts';
import {SESSION_TOPICS} from './topics.ts';

export const TIER_LABELS:Record<SpendTier,string>={new:'New',timewaster:'Time waster',regular:'Regular',whale:'Whale'};
export const STYLE_LABELS:Record<ChatStyle,string>={neutral:'Neutral',gfe:'GFE',transactional:'Transactional'};
/** The Stacked list each detected value is written to (owner choice: auto-add). */
export const AUTO_LIST:Partial<Record<SpendTier|ChatStyle,string>>={whale:'Whales',regular:'Regulars',timewaster:'Time wasters',gfe:'GFE',transactional:'Transactional'};
export const emptyProfile=():FanProfile=>({msgs:0,words:0,contentAsks:0,freebieAsks:0,shares:0,romantic:0,asksHer:0,flirts:0,sessionFlirts:0,probes:0,callbacks:[],haggles:0});
/** Messages of evidence before a chat style is called (owner: "you need to clearly define this"). */
export const STYLE_EVIDENCE=6;

const FREEBIE=/\b(?:for free|free (?:pic|pics|nude|nudes|vid|video|one|stuff|content|preview|sample)|freebie|(?:send|show) (?:me )?(?:a |one |just one )?(?:pic|pics|nude|nudes)(?: first)?|one free|just one (?:pic|nude))\b/i;
const ROMANTIC=/\b(?:miss(?:ed)? (?:u|you)|love (?:u|you|talking to (?:u|you))|ur the (?:only|best)|you'?re the (?:only|best)|my (?:girl|baby|wife)|thinking (?:about|of) (?:u|you)|wish (?:u|you) were (?:here|mine)|be my|girlfriend|marry|special to me|only (?:one|person) i talk|cant stop thinking)\b/i;
const SHARES=/\b(?:i'?m (?:a|an|from|at|in|so|just|really|pretty)|im (?:a|an|from|at|in|so|just|really|pretty)|i (?:work|study|live|just|got|had|have|went|love|like|play|drive|own)|my (?:job|work|dog|cat|day|boss|kids?|son|daughter|ex|family|car|truck|shift|brother|sister|mom|dad|house))\b/i;
/** He asks her something about herself ("how was ur day?", "what do u like", "wbu"). */
const ASKS_HER=/\?|\b(?:wbu|hbu|and (?:u|you)\b|what about (?:u|you)|how (?:are|r|was|is) (?:u|you|ur|your)|what (?:do|are|r|did) (?:u|you)|where (?:are|r|do) (?:u|you)|do (?:u|you) (?:like|have|ever)|tell me about (?:u|you|urself|yourself))/i;

/** One fan message into the profile (with the Brain's reading of it); a new session resets the session counters. `haggle`: he pushed back on a price (server/rules.ts isHaggle). */
export function updateProfile(p:FanProfile|undefined,text:string,brain:{intent:string;heat:number;offerInterest:string},sessionId?:string,opts:{haggle?:boolean}={}):FanProfile {
  const next={...emptyProfile(),...p};
  if(next.sessionId!==sessionId){next.sessionId=sessionId;next.sessionFlirts=0;next.probes=0;next.lastProbeTurn=undefined;next.thread=undefined;next.topics=(next.topics??[]).filter(t=>!SESSION_TOPICS.has(t));}
  const lower=text.toLowerCase();
  next.msgs++;next.words+=text.split(/\s+/).filter(Boolean).length;
  const contentAsk=['content_request','purchase_request','offer_question'].includes(brain.intent)||['curious','ready'].includes(brain.offerInterest);
  if(contentAsk)next.contentAsks++;
  if(FREEBIE.test(lower))next.freebieAsks++;
  if(SHARES.test(lower))next.shares++;
  if(ROMANTIC.test(lower))next.romantic++;
  // "pics?" asks for content, not about her.
  if(ASKS_HER.test(lower)&&!contentAsk)next.asksHer++;
  if(brain.heat>=1){next.flirts++;next.sessionFlirts++;}
  if(opts.haggle)next.haggles=(next.haggles??0)+1;
  return next;
}

type Offers={status:string;price:number;deal?:string;listPrice?:number;askedPrice?:boolean;sentAt:number;resolvedAt?:number;replaced?:boolean}[];
/** What he has spent: his Stacked total, or what he bought here if more. */
export const spentOf=(s:Pick<FunnelState,'offers'|'tipUsd'>,fan:{spentUsd?:number})=>Math.max(fan.spentUsd??0,(s.offers??[]).filter(o=>o.status==='unlocked').reduce((n,o)=>n+o.price,0)+(s.tipUsd??0));

/** Selling → Whales and hand-off with its defaults (owner, 2026-10-11): whale over $200; fast spenders count; hand-off off. */
export function whalesOf(c:Pick<AIConfig,'whales'>){
  const w=c.whales??{},n=(v:unknown,lo:number,hi:number,d:number)=>typeof v==='number'&&Number.isFinite(v)?Math.min(hi,Math.max(lo,v)):d;
  const hours=w.chatterHours,validHours=hours&&typeof hours.start==='number'&&typeof hours.end==='number'&&hours.start!==hours.end?{start:hours.start,end:hours.end,tzOffset:hours.tzOffset??0}:undefined;
  return {spendUsd:n(w.spendUsd,20,100000,200),fast:w.fast??true,fastBuys:Math.round(n(w.fastBuys,2,10,2)),fastHours:n(w.fastHours,1,168,24),fastMinutes:n(w.fastMinutes,1,240,15),
    handoffUsd:typeof w.handoffUsd==='number'&&w.handoffUsd>0?w.handoffUsd:undefined,handoffFast:w.handoffFast??false,chatterHours:validHours};
}
export type Whales=ReturnType<typeof whalesOf>;

/**
 * A likely whale: he spends fast without thinking twice (owner, 2026-10-11). Within `fastHours` he bought `fastBuys` PPVs,
 * each at full price (no deal, no cheaper version, she never had to ask his price) and opened within `fastMinutes` of being
 * sent, and he has never pushed back on a price.
 */
export function fastSpender(offers:Offers,w:Whales,haggles=0):{fast:boolean;why:string} {
  if(!w.fast)return {fast:false,why:'fast spenders off'};
  if(haggles>0)return {fast:false,why:'he has haggled'};
  const quick=offers.filter(o=>o.status==='unlocked'&&o.resolvedAt!==undefined&&!o.deal&&!o.askedPrice&&(o.listPrice===undefined||o.price>=o.listPrice)&&o.resolvedAt-o.sentAt<=w.fastMinutes*60_000)
    .sort((a,b)=>a.resolvedAt!-b.resolvedAt!);
  for(let i=0;i+w.fastBuys-1<quick.length;i++){
    const run=quick.slice(i,i+w.fastBuys),span=run.at(-1)!.resolvedAt!-run[0].resolvedAt!;
    if(span>w.fastHours*3_600_000)continue;
    const mins=Math.max(1,Math.round(Math.max(...run.map(o=>o.resolvedAt!-o.sentAt))/60_000));
    return {fast:true,why:`likely whale: bought ${w.fastBuys} PPVs at full price within ${w.fastHours}h, each opened in ${mins} min or less, never haggled`};
  }
  return {fast:false,why:'not spending fast'};
}

/**
 * Spend tier from purchases and spend (owner definitions). Whale: spent more than the whale threshold, or a likely whale
 * (fastSpender). The cheaper version counts before a time waster is called when Negotiation sends one.
 */
export function fanTier(s:Pick<FunnelState,'offers'|'purchases'|'pendingOfferId'|'fanProfile'>,fan:{spentUsd?:number},config:Pick<AIConfig,'negotiation'|'whales'|'aggroMult'>={}):{tier:SpendTier;why:string;likely?:boolean} {
  const spent=spentOf(s,fan),offers=(s.offers??[]) as Offers,purchases=s.purchases??0,w=whalesOf(config);
  if(spent>w.spendUsd)return {tier:'whale',why:`spent $${Math.round(spent)} (whale over $${w.spendUsd})`};
  const fast=fastSpender(offers,w,s.fanProfile?.haggles??0);
  // G04 (R-WHALE: "Whale = a fan who has spent over $200, or is on the Whales list. One number everywhere (HoleAI chat code ...)";
  // Vincent Nov 7 "Yes, fix all"): a fast spender stays a LIKELY whale (the flag, his briefing, "hand off likely whales"), tiered
  // by what he bought, so the whale-only paths (second price step, 3 tries, cold-whale hand-off, auto Whales list) need $200+.
  if(fast.fast)return {tier:purchases>0||spent>=50?'regular':'new',why:`${fast.why}; $${Math.round(spent)} so far (a whale is over $${w.spendUsd} or on the Whales list)`,likely:true};
  if(purchases>0||spent>=50)return {tier:'regular',why:purchases>0?`bought ${purchases} PPV${purchases===1?'':'s'}`:`spent $${Math.round(spent)}`};
  const letGo=offers.filter(o=>o.status==='unpurchased'||o.status==='declined');
  // Bought nothing after the first PPV and the follow-up try (Negotiation's cheaper version, or another item: salesTries).
  if(letGo.length&&!s.pendingOfferId&&(letGo.some(o=>o.deal==='downsell')||letGo.filter(o=>!o.replaced).length>=2))return {tier:'timewaster',why:`let ${letGo.length} PPV${letGo.length===1?'':'s'} go without buying`};
  return {tier:'new',why:s.pendingOfferId?'his first PPV is still open':letGo.length?'let his first PPV go; one follow-up try comes next':offers.length?'his first PPV is still open':'no PPV yet'};
}

/**
 * Not buying right now (owner rule 2026-10-11: "if he won't buy… try again, but always have a cap of when to stop; the Director
 * or the Brain decides"). After he lets a PPV go (ignored past the nudges, or said no) she chats a bit (the heated turns) and
 * tries again with a different item. How many tries depends on who he is: a past buyer is only not buying right now, never a
 * time waster. Past the cap she chats a few more messages, wraps up warmly and goes quiet for the session: she does not talk for
 * free. An unlock, a clear ask to buy (the Brain) or his next session opens it again. One more try from 2.00× Aggressiveness.
 */
export const SALES_TRIES:Record<SpendTier,number>={whale:3,regular:2,new:1,timewaster:0};
/** Messages she still chats past the cap before she wraps up; a GFE fan gets about 20 whoever he is (owner 2026-10-11: bonding
 *  is how a GFE fan buys, never endless), a transactional one half. */
export const FREE_CHAT:Record<SpendTier,number>={whale:8,regular:5,new:3,timewaster:2},GFE_FREE_CHAT=20;
export interface NotBuying {letGo:number;cap:number;stopped:boolean;asking:boolean;freeLeft:number;windDown:boolean;quiet:boolean;why:string}
export function salesTries(s:FunnelState,read:Pick<FanRead,'tier'|'style'>,config:Pick<AIConfig,'aggroMult'|'notBuying'>,brain?:Pick<BrainOutput,'offerInterest'|'intent'|'certainty'>):NotBuying|undefined {
  const sid=s.sessionId,mine=(s.offers??[]).filter(o=>o.sessionId===sid&&o.source!=='mass');
  // A tip counts as buying (owner 2026-10-11): only PPVs he let go after his last buy or tip count.
  const lastBuy=Math.max(-1,s.lastTipAt??-1,...mine.filter(o=>o.status==='unlocked').map(o=>o.sentAt));
  const gone=mine.filter(o=>(o.status==='unpurchased'||o.status==='declined')&&!o.replaced&&o.sentAt>lastBuy);
  if(!gone.length)return undefined;
  // Her settings (Selling → Not buying) over the defaults.
  const set=config.notBuying,cap=(set?.tries?.[read.tier]??SALES_TRIES[read.tier])+(secondTry(config.aggroMult)?1:0),tries=gone.length-1;
  // He asks to see or buy something: the Brain's read reopens selling, cap or not.
  const asking=!!brain&&brain.certainty==='clear'&&(['curious','ready'].includes(brain.offerInterest)||['purchase_request','content_request'].includes(brain.intent));
  const stopped=tries>=cap&&!asking;
  const last=gone.reduce((a,o)=>(o.resolvedTurn??0)>(a.resolvedTurn??0)?o:a,gone[0]);
  const free=read.style==='gfe'?set?.gfeFreeChat??GFE_FREE_CHAT:Math.max(1,Math.ceil((set?.freeChat?.[read.tier]??FREE_CHAT[read.tier])*(read.style==='transactional'?0.5:1))),since=Math.max(0,(s.turns??0)-(last.resolvedTurn??s.turns??0));
  const quiet=stopped&&s.windDownSession===sid,windDown=stopped&&!quiet&&since>=free;
  const who=read.tier==='whale'?'a whale':read.tier==='regular'?'a buyer, just not buying right now':read.tier==='timewaster'?'a time waster':'new';
  const why=asking?`he let ${gone.length} go but asks to buy now: selling is open`
    :!stopped?`he let ${gone.length} PPV${gone.length===1?'':'s'} go (${who}): try ${tries+1} of ${cap}, a different item after the heated turns`
    :quiet?`not buying right now (${who}): she wrapped up, quiet until he unlocks something or comes back next session`
    :windDown?`not buying right now (${who}): ${cap} tr${cap===1?'y':'ies'} used and ${since} free messages: she wraps up warmly and goes quiet`
    :`not buying right now (${who}): ${cap} tr${cap===1?'y':'ies'} used; she chats ${free-since} more before she wraps up`;
  return {letGo:gone.length,cap,stopped,asking,freeLeft:Math.max(0,free-since),windDown,quiet,why};
}
export const notBuyingView=(n:NotBuying,read:Pick<FanRead,'tier'|'style'>):NonNullable<Decision['notBuying']>=>({letGo:n.letGo,cap:n.cap,stopped:n.stopped,why:n.why,tier:read.tier,style:read.style});

/**
 * How she opens the selling (owner 2026-10-11, her chats: a free one at about his 11th message, the first PPV 5–10 messages
 * later, 63% of her drops on a plain message): hot (he got sexual, asks to see something, or is transactional) gets the freebie
 * at once and the first PPV from the rapport turns; normal (he flirts) at her pace; just chatting (no heat yet) gets it at a
 * natural moment, never waiting for him to flirt.
 */
export type OpenerLane='hot'|'normal'|'chatting';
export function openerLane(s:Pick<FunnelState,'sessionHeat'>,b:Pick<BrainOutput,'offerInterest'|'intent'|'certainty'>|undefined,read:Pick<FanRead,'style'>):OpenerLane {
  const asks=!!b&&b.certainty==='clear'&&(['curious','ready'].includes(b.offerInterest)||['purchase_request','content_request'].includes(b.intent));
  if((s.sessionHeat??0)>=2||asks||read.style==='transactional')return 'hot';
  return (s.sessionHeat??0)>=1?'normal':'chatting';
}

/**
 * After each of her replies, at any stage (owner 2026-10-12: "it thinks if it should say something more; it doesn't have to if
 * we said enough, but if it should, it adds to the previous lines"): would she add a second thought before he answers? Her
 * chats (Telegram, per-message times, 1,057 replies): a bubble 10 s or more after the rest in 26% of her replies, about 15 s
 * later (12–20 s); 31% after a one-bubble reply, 22% after two, 15% after three or more; 32% when he is flirty or sexual; 12%
 * when her reply ended with a question (she waits for his answer). Never a second one in a row (0% in her chats).
 */
export function secondThought(o:{bubbles:number;asked:boolean;heat:number;seed:string;level?:number}):{ms:number;chance:number}|undefined {
  // Her rate is the baseline personality; the moment moves it (owner 2026-10-12: "match our rates or decide on its own?": both);
  // Persona → Texting can make a creator rarer or chattier; the writer may still find nothing to add and stay quiet.
  // Never after her question (owner flags 2026-10-12, three in a row on the auto fans: it answered her own question "what kinda
  // construction you do?" → "mostly building houses", or dragged the chat off it): her question is the hook, she waits for him.
  if(o.asked)return undefined;
  const base=o.bubbles<=1?0.31:o.bubbles===2?0.22:0.15;
  const chance=Math.min(0.75,base*(o.heat>=1?1.25:1)*(o.level??1));
  if(fanUnit(o.seed,'thought')>=chance)return undefined;
  return {ms:Math.round((11+10*fanUnit(o.seed,'thought-ms'))*1000),chance};
}
/** How many things she knows about him (each hobby counts, up to two; his name does not). */
// One subject counts once: "job" and "job detail" are one thing she knows (QA 2026-10-12), each hobby counts (up to two).
export const knowsHim=(facts:{key:string;value:string}[])=>{
  const subject=(k:string)=>k.toLowerCase().split(/[\s_:-]+/)[0].replace(/^(?:work|occupation)$/,'job').replace(/^(?:location|hometown|from|state)$/,'city').replace(/^(?:hobby|interests|likes)$/,'hobbies');
  const seen=new Map<string,number>();
  // 'noted:' facts (server/notes.ts, ROUND2 1129) are for her callbacks and the writer, never the rapport count.
  for(const f of facts){const s=subject(f.key);if(s==='name'||s==='noted')continue;seen.set(s,Math.max(seen.get(s)??0,s==='hobbies'?Math.min(2,f.value.split(/\s*,\s*/).filter(Boolean).length):1));}
  return [...seen.values()].reduce((a,b)=>a+b,0);
};
/** How many she needs before she opens the flirt: 3 at 1.00× Aggressiveness, 2 from 1.50×, 4 when relaxed. */
export const rapportNeed=(aggro=1)=>aggro>=1.5?2:aggro<=0.75?4:3;
/** A steady number in [0,1) for this fan and key: each fan has his own rhythm, and it never jumps around for one fan. */
export function fanUnit(fan:string,key:string){let h=2166136261;for(const c of `${fan}:${key}`){h^=c.charCodeAt(0);h=Math.imul(h,16777619);}return ((h>>>0)%10000)/10000;}
/** Who he is for that rhythm: his platform id, else (a local or test chat) his name on this page. */
export const fanSeed=(conv:{creatorId:string;fan:{name:string;nickname?:string};platform?:{fanUserId?:string}})=>conv.platform?.fanUserId??`${conv.creatorId}:${conv.fan.name}:${conv.fan.nickname??''}`;
export interface OpenerPlan {lane:OpenerLane;freebieAt:number;pairGap:number;dropAt:number;why:string;
  /** Rapport is done and he has been warm enough (his flirts or asks, by Aggressiveness): her free one and the first PPV go now. */
  warmEnough:boolean;
  /** Back for a new session: his turns before that session's first PPV (her chats: about 6, 2–9; sooner when he is hot). */
  rewarmAt:number}
/**
 * The opening, decided by the Director on every message (owner 2026-10-11: "the timing is dynamic based on the Director"; "each
 * fan has their own pace"). Her chats: a free one at about his 11th turn (range 7–16), the first PPV 5–10 turns after it.
 * - lane from his signals right now (openerLane);
 * - her freebie: at once when he is hot, else at his own point in her range, pulled earlier by every flirt of his;
 * - the first PPV after it: right after his reaction when he is hot or answers it flirty, a few messages when he answers plain;
 * - a fan who is just chatting: at his own point between the floor and its cap, never waiting for him to flirt.
 * Pacing settings stay the bounds: never before the rapport turns, the floor unless he is hot, the cap at the latest.
 */
export function openerPlan(s:Pick<FunnelState,'sessionHeat'|'heatedSinceResolve'|'sessionNumber'|'interestTurns'>,b:Pick<BrainOutput,'offerInterest'|'intent'|'certainty'|'heat'>|undefined,read:Pick<FanRead,'style'>,
  pace:{rapportTurns:number;firstPpvFloor:number;cap:number;aggro?:number},seed:string):OpenerPlan {
  const lane=openerLane(s,b,read),flirts=s.heatedSinceResolve??0,u=(k:string)=>fanUnit(seed,k);
  // Warm enough (owner QA 2026-10-12: "she builds rapport, then flirting, and knows when it's warm enough"; "don't delay on warm
  // signals"; "but not too long either"; "aggressiveness affects this"; a free pic on his first ask at turn 3 was "too early"):
  // past the Rapport turns, after enough warm turns of his (flirts or asks: 2 at 1.00× aggressiveness, 1 from 1.50×, 3–4 when
  // relaxed) with this turn warm too, her free one goes now and the first PPV right after his reaction. No fixed message number.
  const aggro=Math.max(0.5,pace.aggro??1),warmNeed=Math.min(4,Math.max(1,Math.round(2/aggro)));
  const asksNow=!!b&&b.certainty==='clear'&&(['curious','ready'].includes(b.offerInterest)||['purchase_request','content_request'].includes(b.intent));
  const warmTurns=Math.max(flirts,s.interestTurns??0),warmEnough=read.style==='transactional'||(warmTurns>=warmNeed&&((b?.heat??0)>=1||asksNow));
  // A fan who is not warming up: his own point in her range (her chats: a free one at about his 11th turn, 7–16), pulled in by his
  // flirts, never before about a third of the way to the floor.
  const earliest=Math.max(pace.rapportTurns,Math.round(pace.firstPpvFloor*0.35));
  // Aggressiveness moves his own point too (owner: "aggressiveness affects this"): pushier is sooner, relaxed later.
  const own=Math.max(earliest,Math.round(pace.firstPpvFloor*(0.4+0.5*u('freebie'))/aggro));
  // He asks to see her after more warm turns than he needed (owner flag 2026-10-12, turn 5, rapport turns 6: "its suppose to send
  // free pic now"): her free one goes on that ask, from his 4th turn (a free pic on a first ask at turn 3 stays too early).
  const askedWarm=warmEnough&&asksNow&&warmTurns>warmNeed;
  const freebieAt=read.style==='transactional'&&asksNow?Math.min(pace.rapportTurns,3):askedWarm?Math.min(pace.rapportTurns,4):warmEnough?pace.rapportTurns:Math.max(earliest,own-flirts);
  const flirtyNow=(b?.heat??0)>=1;
  // Build-up between her freebie and the PPV it leads to (owner: "it needs a build-up and chatting in between, like the
  // scripts"; her chats: about 9 of his turns, 5–10, a PPV within 3 only 8% of the time): shorter when he is hot or answers
  // it flirty, never straight after it.
  const pairGap=Math.max(1,Math.round((lane==='hot'?2+Math.round(2*u('pair')):flirtyNow?3+Math.round(2*u('pair')):5+Math.round(4*u('pair')))/aggro));
  const dropAt=Math.max(pace.rapportTurns,Math.round((pace.firstPpvFloor+(pace.cap-pace.firstPpvFloor)*u('drop'))/Math.sqrt(aggro)));
  const why=warmEnough?`warm enough (${warmTurns} warm turn${warmTurns===1?'':'s'} of his, ${warmNeed} needed at ${aggro.toFixed(2)}×): her free one${freebieAt>1?` from turn ${freebieAt}`:''}, the first PPV ${lane==='hot'?'right after his reaction':`${pairGap} turns after it`}`
    :lane==='hot'?`warming up (${warmTurns} of ${warmNeed} warm turns): she flirts back first; her free one once he is warm enough, at turn ${freebieAt} at the latest`
    :lane==='normal'?`flirting: her freebie at about turn ${freebieAt} (${flirts} flirt${flirts===1?'':'s'} pulled it in), the first PPV ${pairGap} after it${flirtyNow?' (he answers flirty)':''}`
    :`just chatting: her freebie at about turn ${freebieAt}, the first PPV at his own moment (about turn ${dropAt}), no waiting for a flirt`;
  // A returning session (her chats: 167 of them; the first PPV after about 6 of his turns, 2–9): a new point each session,
  // pulled in by his flirts, 2 when he is hot.
  const rewarmAt=lane==='hot'?2:Math.max(2,2+Math.round(7*u(`rewarm:${s.sessionNumber??1}`))-flirts);
  return {lane,freebieAt,pairGap,dropAt,why,rewarmAt,warmEnough};
}

/** Chat style from his messages, once there are enough of them. */
export function chatStyle(p:FanProfile|undefined):{style:ChatStyle;why:string} {
  const x=p??emptyProfile();
  if(x.msgs>=2&&x.contentAsks>=2&&x.words/x.msgs<=7&&x.asksHer===0&&x.romantic===0)return {style:'transactional',why:'came straight for content, short messages'};
  if(x.msgs<STYLE_EVIDENCE)return {style:'neutral',why:`${x.msgs} of ${STYLE_EVIDENCE} messages to tell`};
  const avg=x.words/x.msgs,asks=x.asksHer/x.msgs,flirts=x.flirts/x.msgs;
  if(avg>=8&&asks>=0.3&&flirts>=0.4&&x.contentAsks<=1)return {style:'gfe',why:'talks, asks and flirts a lot, takes it slow'};
  if(x.romantic>=2&&avg>=8&&x.contentAsks<=1)return {style:'gfe',why:'romantic, long messages'};
  if(avg<=5&&x.contentAsks>=2&&asks<0.15)return {style:'transactional',why:'short messages, asks for content'};
  return {style:'neutral',why:'a mix so far'};
}

/** What a team list says on each dimension (by AI settings `listTypes`, then by the list's name). */
const TIER_NAMES:[SpendTier,RegExp][]=[['whale',/\bwhales?\b|big spend|\bvip\b|high.?value|top spend/i],['timewaster',/time.?wast|freeloader|no.?buy|low.?intent/i],['regular',/\bregulars?\b|\bspenders?\b/i]];
const STYLE_NAMES:[ChatStyle,RegExp][]=[['gfe',/\bgfe\b|\blovers?\b|girlfriend|relationship|romantic|connection/i],['transactional',/transactional|\bbuyers?\b|content only/i]];
const TIERS:SpendTier[]=['new','timewaster','regular','whale'],STYLES:ChatStyle[]=['neutral','gfe','transactional'];
export function listDims(lists:string[],names:string[]=[],config:Pick<AIConfig,'listTypes'>={},exclude:string[]=[]):{tier?:SpendTier;style?:ChatStyle} {
  const all=[...lists,...names].filter(l=>!exclude.includes(l));
  const values=all.map(l=>config.listTypes?.[l]).filter(Boolean) as (SpendTier|ChatStyle)[];
  const tier=values.find((v):v is SpendTier=>TIERS.includes(v as SpendTier))??all.map(l=>TIER_NAMES.find(([,re])=>re.test(l))?.[0]).find(Boolean);
  const style=values.find((v):v is ChatStyle=>STYLES.includes(v as ChatStyle))??all.map(l=>STYLE_NAMES.find(([,re])=>re.test(l))?.[0]).find(Boolean);
  return {tier,style};
}

export interface FanRead {tier:SpendTier;tierWhy:string;tierFrom:'list'|'behaviour';likely?:boolean;style:ChatStyle;styleWhy:string;styleFrom:'list'|'behaviour'}
type DirectorConfig=Pick<AIConfig,'listTypes'|'negotiation'|'aggroMult'|'whales'>;
/** The Director's read of a fan: a team list wins on each dimension (the lists HoleAI itself added do not count as the team's). */
export function readFan(s:Pick<FunnelState,'offers'|'purchases'|'pendingOfferId'|'fanProfile'>,fan:{lists:string[];listNames?:string[];autoLists?:{tier?:string;style?:string};spentUsd?:number},config:DirectorConfig={}):FanRead {
  const ours=[fan.autoLists?.tier,fan.autoLists?.style].filter((x):x is string=>!!x);
  const team=listDims(fan.lists,fan.listNames,config,ours);
  const t=fanTier(s,fan,config),c=chatStyle(s.fanProfile);
  return {tier:team.tier??t.tier,tierWhy:team.tier?'in a team list':t.why,tierFrom:team.tier?'list':'behaviour',likely:team.tier?undefined:t.likely,style:team.style??c.style,styleWhy:team.style?'in a team list':c.why,styleFrom:team.style?'list':'behaviour'};
}

/** Whether the clock is inside chatter hours (her timezone offset; no hours set: chatters are always on). */
export function chatterOpen(hours:Whales['chatterHours'],now:number):boolean {
  if(!hours)return true;
  const h=((now/3_600_000+hours.tzOffset)%24+24)%24;
  return hours.start<hours.end?h>=hours.start&&h<hours.end:h>=hours.start||h<hours.end;
}
const hourLabel=(h:number)=>`${((Math.floor(h)+11)%12)+1}${h%1?`:${String(Math.round((h%1)*60)).padStart(2,'0')}`:''}${h%24<12?'am':'pm'}`;
export const hoursLabel=(hours:NonNullable<Whales['chatterHours']>)=>`${hourLabel(hours.start)}–${hourLabel(hours.end)}`;

/**
 * Selling → Whales: is he due to be handed to a chatter? Only with Human chatters on and a hand-off threshold set (or
 * "hand off likely whales"), and only once: a chatter who hands him back keeps him with the AI. Outside chatter hours the
 * AI keeps him and the hand-off waits (`open` false).
 */
export function handoffDue(s:Pick<FunnelState,'offers'|'purchases'|'pendingOfferId'|'fanProfile'|'handedOffAt'|'noBuySessions'>,fan:{spentUsd?:number},config:Pick<AIConfig,'whales'|'humanChatters'|'negotiation'|'aggroMult'>,now:number):{due:false}|{due:true;open:boolean;why:string} {
  const w=whalesOf(config);
  if(config.humanChatters===false||s.handedOffAt)return {due:false};
  // A whale who went 2 sessions in a row without buying goes to a chatter (owner rule 2026-10-11), whatever the hand-off amount.
  const cold=(s.noBuySessions??0)>=2&&fanTier(s,fan,config).tier==='whale';
  if(!cold&&!w.handoffUsd&&!w.handoffFast)return {due:false};
  const spent=spentOf(s,fan);
  const byMoney=w.handoffUsd!==undefined&&spent>=w.handoffUsd;
  const fast=!byMoney&&!cold&&w.handoffFast?fastSpender((s.offers??[]) as Offers,w,s.fanProfile?.haggles??0):undefined;
  if(!byMoney&&!fast?.fast&&!cold)return {due:false};
  return {due:true,open:chatterOpen(w.chatterHours,now),why:byMoney?`spent $${Math.round(spent)} (hand-off at $${w.handoffUsd})`:cold?`a whale, ${s.noBuySessions} sessions in a row without buying`:fast!.why};
}

/** What the chatter taking him over needs to know, from his read, his buys and what he told her (no voice lines, no secrets). */
export function whaleBriefing(conv:{state:FunnelState;fan:{nickname?:string;name?:string;lists:string[];listNames?:string[];autoLists?:{tier?:string;style?:string};spentUsd?:number}},config:DirectorConfig,facts:{key:string;value:string}[],why:string):string {
  const s=conv.state,r=readFan(s,conv.fan,config),bought=(s.offers??[]).filter(o=>o.status==='unlocked');
  const last=bought.at(-1),told=facts.filter(f=>f.value.trim()).slice(0,6).map(f=>`${f.key}: ${f.value.slice(0,60)}`).join('; ');
  return [`Hand-off: ${why}`,`${TIER_LABELS[r.tier]}${r.likely?(r.tier==='whale'?' (likely)':' (likely whale)'):''} · ${STYLE_LABELS[r.style]} (${r.styleWhy})`,
    `${bought.length} PPV${bought.length===1?'':'s'} bought here, $${Math.round(spentOf(s,conv.fan))} spent${last?`, last $${last.price}`:''}${s.pendingOfferId?'; a PPV is waiting for him':''}`,
    told?`He told her: ${told}`:'',`Stage: ${s.stage}`].filter(Boolean).join('. ').slice(0,900);
}

/** How many of his flirty messages this session she waits for before the first PPV: by Aggressiveness, then his chat style. */
export function flirtsNeeded(level:'relaxed'|'balanced'|'assertive'|'max',style:ChatStyle):number {
  if(style==='transactional')return 0;
  const base={relaxed:3,balanced:2,assertive:1,max:1}[level];
  return style==='gfe'?base+1:base;
}

/**
 * What the conversation planner gets from the Director for one turn (server/talk.ts DirectorRead): his tier and style, his
 * flirts and her flirt tests this session, whether they have talked enough for a flirt test, and now and then (every fifth
 * message) one thing he told her before to call back to (never his name: she uses that anyway).
 */
export function directorRead(conv:{id?:string;state:FunnelState;fan:{lists:string[];listNames?:string[];autoLists?:{tier?:string;style?:string};spentUsd?:number}},config:Pick<AIConfig,'listTypes'|'negotiation'|'aggroMult'|'whales'>,facts:{key:string;value:string;kind?:string;dueOn?:string}[],known:string[],
  extra:{today?:string;hour?:number;returning?:boolean;rapportTurns?:number;askRate?:number;bubbleMix?:number[];shapes?:DirectorRead['shapes'];recipes?:DirectorRead['recipes']}={}):DirectorRead {
  const s=conv.state,r=readFan(s,conv.fan,config),p=s.fanProfile,used=new Set(p?.callbacks??[]);
  const plain=facts.filter(f=>f.kind!=='event'&&f.kind!=='joke'&&f.key.toLowerCase()!=='name'&&f.value.trim());
  const jokes=facts.filter(f=>f.kind==='joke').map(f=>f.value.slice(0,120)).slice(-3);
  // His life events that have happened in the last 3 days and she has not asked about yet.
  const due=extra.today?facts.filter(f=>f.kind==='event'&&f.dueOn&&f.dueOn<=extra.today!&&f.dueOn>=shift(extra.today!,-3)&&!used.has(f.key)):[];
  return {tier:r.tier,style:r.style,sessionFlirts:p?p.sessionFlirts:(s.heatedSinceResolve??0),probes:p?.probes??0,sexting:(s.sessionHeat??0)>=3,
    // Rapport is done once she knows enough about him (owner 2026-10-12: "after it builds enough rapport, like 3–4 facts or stories,
    // it shifts to flirting"): 3 things she knows about him (his stories count, up to 2) at 1.00× Aggressiveness, 2 from 1.50×, 4 when
    // relaxed; never longer than 10 turns.
    turnsSinceProbe:p?.lastProbeTurn===undefined?99:s.turns-p.lastProbeTurn,
    // Everything she has noted about him counts (his job, where he is from, each hobby, his age, pets; never just his name).
    // Her Funnel pacing ("Turns before teasing") ends rapport at the latest; knowing him can end it sooner (rule scan 2026-10-12,
    // flag 54: at turn 6 of 6 the policy said tease and this said rapport, so she never opened the flirt).
    rapportDone:knowsHim(plain)+Math.min(2,p?.shares??0)>=rapportNeed(config.aggroMult)||s.turns>=(extra.rapportTurns??10),
    thread:p?.thread,topics:p?.topics??[],lastTopicKind:p?.lastTopicKind,moves:p?.moves??[],turns:s.turns,hour:extra.hour,seed:`${conv.id??''}:${s.turns}`,
    himFacts:plain.filter(f=>!used.has(f.key)&&!(p?.topics??[]).includes(`him:${f.key}`)).map(f=>({key:f.key,value:notedLabel(f.key,f.value).slice(0,120)})).slice(0,6),
    dueEvents:due.map(f=>({key:f.key,value:f.value.slice(0,120)})).slice(0,1),returning:extra.returning,askRate:extra.askRate,...(typeof (config as {askEnd?:unknown}).askEnd==='number'?{askEnd:(config as {askEnd:number}).askEnd}:{}),bubbleMix:extra.bubbleMix,shapes:extra.shapes,recipes:extra.recipes,jokes};
}
const shift=(date:string,days:number)=>{const d=new Date(`${date}T12:00:00Z`);d.setUTCDate(d.getUTCDate()+days);return d.toISOString().slice(0,10);};

/** The Director's memory after a reply goes out: her move, the thread (a new topic or her life starts one), topics used. */
export function afterMove(p:FanProfile|undefined,turn:number,plan:{move?:string;topic?:string;topicKind?:string;lifeItem?:string;callback?:string;tactic?:string}):FanProfile {
  const next={...emptyProfile(),...p};
  if(!plan.move)return next;
  next.moves=[...(next.moves??[]),plan.tactic?`${plan.move}:${plan.tactic}`:plan.move].slice(-6);
  if(plan.move==='context_flirt'){next.probes++;next.lastProbeTurn=turn;}
  if(plan.callback&&!next.callbacks.includes(plan.callback))next.callbacks=[...next.callbacks,plan.callback];
  if(plan.move==='new_topic'&&plan.topic){next.thread={id:plan.topic,depth:1};next.topics=[...new Set([...(next.topics??[]),plan.topic])].slice(-60);next.lastTopicKind=plan.topicKind;}
  else if(plan.move==='her_life'&&plan.lifeItem)next.thread={id:`life:${plan.lifeItem}`,depth:1};
  else next.thread={id:next.thread?.id??`him:${turn}`,depth:(next.thread?.depth??0)+1};
  return next;
}

export type EroticDynamic='dominant'|'submissive'|'romantic'|'playful';
const DOM_RE=/\b(?:good girl|show me|let me see|take (?:it|that) off|turn around|on (?:ur|your) knees|open (?:up|wide)|obey|for daddy|do as i say|bend over)\b/i;
const SUB_RE=/\b(?:goddess|queen|mommy|step on me|worship|on my knees|punish me|ruin me|let me (?:serve|please)|ur my everything|i'?m yours)\b/i;
export function detectEroticDynamic(recentFanTexts:string[],style:ChatStyle='neutral',romanticCount=0):EroticDynamic {
  let dom=0,sub=0;
  for(const t of recentFanTexts){if(DOM_RE.test(t))dom++;if(SUB_RE.test(t))sub++;}
  if(dom>sub)return 'dominant';
  if(sub>dom)return 'submissive';
  if(style==='gfe'||romanticCount>=2)return 'romantic';
  return 'playful';
}
