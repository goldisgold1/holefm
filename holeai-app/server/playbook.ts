// Her playbook (plan 2026-10-11, "train on all funnel steps"): every turn she wrote herself in her imported chats (Telegram,
// Stacked, Fanvue; turns sent by a bot such as Substy or a mass message are left out) is labeled with the funnel step it was at
// (opener, rapport, tease, drop, nudge, payoff, heated, haggle, objection, tip, re-engage, aftercare, chat), the Director's move
// and flirt/humor tactic, and whether it worked: he bought, he answered, he came back. The writer sees two or three of her real
// exchanges for the step it is at, the ones that worked first. WHEN a step happens stays with the dashboard's Funnel pacing;
// the playbook only teaches HOW she does it. Only the first 70% of each chat is used (the human test cuts from the rest).
// Stored per creator and rebuilt when her chats change; never returned by a route (counts only).
import type {Store} from './store.ts';
import {hers,type ChatTurn,type ImportedChat} from './chats.ts';
import {fixtureHeat} from './brain.ts';
import {pick} from './topics.ts';
import {JOKING,ROLE_TEXT,type BubbleRole,type FlirtTactic,type TalkMove} from './talk.ts';
export {ROLE_TEXT,type BubbleRole};
import {HAGGLE,MEDIA_ONLY,MONEY,TRAIN_SHARE,herTactic,isDrop,labelTurn} from './moves.ts';
import {liveExamplesOf} from './live-learning.ts';
// chat-loop-1122: lines people typed in real chats (shifts, chatters after the AI's first sale) count as hers.
import {humanExamplesOf} from './chat-loop/human-bank.ts';

export type FunnelStep='opener'|'rapport'|'chat'|'tease'|'drop'|'nudge'|'payoff'|'heated'|'haggle'|'objection'|'tip'|'reengage'|'aftercare';
export const FUNNEL_STEPS:FunnelStep[]=['opener','rapport','chat','tease','drop','nudge','payoff','heated','haggle','objection','tip','reengage','aftercare'];
/** Steps where she is just talking: examples are matched by the Director's move too. */
export const TALK_STEPS=new Set<FunnelStep>(['opener','rapport','chat','heated']);
export const STEP_LABEL:Record<FunnelStep,string>={opener:'her first messages to a new fan',rapport:'getting to know him before any selling',chat:'just chatting',
  tease:'the build-up before a drop',drop:'the drop itself',nudge:'nudging a PPV he has not opened',payoff:'right after he bought',heated:'keeping it hot between drops',
  haggle:'answering a haggle',objection:'when he says no, not now or he is broke',tip:'a tip',reengage:'bringing him back after he went quiet',aftercare:'winding down after a session'};
export interface PlayExample {step:FunnelStep;move?:TalkMove;tactic?:FlirtTactic;heat:number;fan:string[];her:string[];
  /** Her own line's heat (heat is the higher of hers and his): an explicit fan is shown her explicit lines, not her tame ones. */
  herHeat?:number;
  /** 0–1: how well it worked (he bought, he answered and how much, he came back). */
  worked:number;sold?:boolean;price?:number;
  /** The chat it came from (an id hash), so one chat cannot fill a step. */
  chat:string}

const HOUR=3_600_000;
/** He says no for now: broke, not today, can't afford it (an objection, not a haggle over the number). */
export const OBJECTION=/\b(?:broke|can'?t afford|cannot afford|no money|out of money|low on (?:money|cash)|tight on (?:money|cash)|payday|not (?:now|today|rn|tonight)|maybe (?:later|tomorrow|next time)|next time|too expensive|pricey|cant rn|can'?t right now|another time)\b/i;
const GOODNIGHT=/\b(?:good ?night|gn|nighty|sweet dreams|sleep well|talk (?:to (?:u|you) )?(?:tomorrow|tmrw|later)|ttyl|gotta go|bye+)\b/i;
const NUDGE=/\b(?:open|unlock|see it|waiting|did u|have u|check|look|peek|tap)\b/i;
const text=(t:ChatTurn)=>t.bubbles.filter(b=>!MEDIA_ONLY.test(b));
const words=(t:ChatTurn|undefined)=>t?text(t).join(' ').split(/\s+/).filter(Boolean).length:0;
// Her chats' heat (owner QA 2026-10-12: "the sext is ass, train the teasing and heated part on my chats"). The Brain's keyword
// fixture only calls "nude/naked/nsfw" explicit, so her sexting was filed as heat 0–2 (4 explicit examples among 268 heated) and an
// explicit fan was shown her tame lines. Sexting words make a line explicit; suggestive ones make it heat 2.
// Casual uses stay out ("work sucks", "i'm fucked lol"): sucking, stroking and fucking count only with a sexual object.
const EXPLICIT=/\b(?:cock|dick|pussy|cum+|cumming|creampie|wet for|so wet|soaking wet|horny|rock hard|hard for (?:u|you|me)|bricked|suck(?:ing)? (?:it|on|ur|your|my|u|you|him|that|dick|cock)|deepthroat|blowjob|bj|tits|titties|boobs|nipples?|naked|nudes?|moan(?:ing|s)?|squirt(?:ing)?|clit|strok(?:e|ing) (?:it|ur|your|my|him)|jerk(?:ing)? off|touch(?:ing)? (?:myself|yourself|urself)|play(?:ing)? with (?:myself|yourself|urself)|finger(?:ing)? (?:myself|me)|orgasm|ride (?:u|you|it|me|that|ur)|riding (?:u|you|it|ur)|fuck (?:me|u|you|her|it)|fucking (?:me|u|you)|fucked (?:me|u|you|her|hard)|explicit|nsfw|sext(?:ing)?|doggy|spread (?:my|ur|your) legs|bend (?:me )?over)\b/;
const SUGGESTIVE=/\b(?:lingerie|panties|thong|spank(?:ing)?|undress(?:ing)?|make ?out|on top of (?:u|you|me)|between (?:my|ur|your) legs|grind(?:ing)?|bite (?:u|you|me|ur|my)|tongue|lick(?:ing)?|taste (?:u|you|me|it)|kiss(?:ing)? (?:ur|your|my) neck|so thick|(?:ur|my|that) ass|booty)\b/;
/** Heat 0–3 of a line in her chats: the Brain fixture's read, raised by sexting (3) and suggestive (2) words. */
export function chatHeat(lower:string):number {return EXPLICIT.test(lower)?3:Math.max(fixtureHeat(lower),SUGGESTIVE.test(lower)?2:0);}
const heatOf=(xs:string[])=>chatHeat(xs.join(' ').toLowerCase().replace(/\b(?:babe|baby|bby|bb|hun|honey)\b/g,''));
/** Everyday words that say nothing about what he said (for matching his message to an example's). */
const STOP=new Set(['the','and','you','your','but','for','with','that','this','was','are','just','not','have','what','its','it\'s','lol','haha','babe','baby','yeah','yes','too','how','all','can','get','got','im','i\'m','u','ur','so','oh','omg','like','really','well','then','there','here','some','out','one','now']);
/** Bumped when how her examples are labelled changes, so stored playbooks are rebuilt once. */
const LABELS='heat-v2';

/** Did he answer her turn k (within `hours`), and how much he said: 0 (silence) to 1 (a real answer). */
function answered(turns:ChatTurn[],k:number,hours=6):number {
  const next=turns[k+1];if(!next||next.who!=='him'||next.at-turns[k].at>hours*HOUR)return 0;
  return Math.min(1,0.5+words(next)/20+(JOKING.test(next.bubbles.join(' '))?0.2:0));
}
/** Did a PPV he bought come within `turnsAhead` turns after k (a haggle or an objection that still ended in a sale). */
const saleAfter=(turns:ChatTurn[],k:number,turnsAhead=8)=>turns.slice(k+1,k+1+turnsAhead).some(t=>t.sell?.some(s=>s.ppv?.sold)||t.bubbles.some(b=>/^\[tip\]/.test(b)));

export interface StepLabel {step:FunnelStep;worked:number;sold?:boolean;price?:number}
/** The funnel step of each of her turns in one chat (the first `share` of it), by turn index, and how well it worked. */
export function labelSteps(chat:ImportedChat,share=TRAIN_SHARE):Map<number,StepLabel> {
  const turns=chat.turns,end=Math.floor(turns.length*share);
  const label=new Map<number,StepLabel>();
  const set=(k:number,step:FunnelStep,worked:number,extra:{sold?:boolean;price?:number}={})=>{if(k>=0&&k<end&&!label.has(k))label.set(k,{step,worked,...extra});};
  // She texts again after he went quiet for half a day (more specific than the build-up it may lead into).
  const gap=(k:number)=>k>0&&turns[k]?turns[k].at-turns[k-1].at:0;
  const reengage=(k:number)=>turns[k]?.who==='her'&&turns[k-1]?.who==='her'&&gap(k)>=12*HOUR;
  // Selling anchors first: the drop, the build-up before it, nudges while it waited, the thank-you after.
  let firstDrop=-1;
  for(let k=0;k<end;k++){
    const t=turns[k];if(!isDrop(t,turns.slice(Math.max(0,k-3),k+4)))continue;
    if(firstDrop<0)firstDrop=k;
    const ppv=t.sell?.find(s=>s.ppv)?.ppv,result=ppv?(ppv.sold?1:0):0.5;
    set(k,'drop',result,ppv?{sold:ppv.sold,price:ppv.price}:{});
    for(let j=k-1;j>=Math.max(0,k-4)&&t.at-turns[j].at<6*HOUR;j--)if(turns[j].who==='her'&&!isDrop(turns[j],[])&&!reengage(j))set(j,'tease',result,ppv?{sold:ppv.sold}:{});
    let payoff=false;
    for(let j=k+1;j<end&&turns[j].at-t.at<2*24*HOUR&&!isDrop(turns[j],[]);j++){
      if(turns[j].who!=='her')continue;
      // He bought or paid: her first turn after he reacted is the thank-you.
      if(!payoff&&(ppv?.sold||turns.slice(k+1,j).some(a=>a.who==='him'&&MONEY.test(a.bubbles.join(' '))))&&j-k<=3){payoff=true;set(j,'payoff',Math.max(0.5,answered(turns,j)));continue;}
      if(NUDGE.test(turns[j].bubbles.join(' ')))set(j,'nudge',ppv?(ppv.sold?1:0):0.5);
    }
  }
  for(let k=0;k<end;k++){
    const t=turns[k],prev=turns[k-1],his=prev?.who==='him'?prev.bubbles.join(' '):'';
    if(t.who!=='her')continue;
    if(t.sell?.some(s=>s.tip)||/^\[tip\]/.test(prev?.bubbles[0]??''))set(k,'tip',answered(turns,k));
    else if(his&&HAGGLE.test(his))set(k,'haggle',saleAfter(turns,k)?1:answered(turns,k)*0.4);
    else if(his&&OBJECTION.test(his))set(k,'objection',saleAfter(turns,k)?1:answered(turns,k)*0.6);
    // She texts again after he went quiet for half a day: did he come back within a day?
    else if(reengage(k))set(k,'reengage',answered(turns,k,24)?1:0);
    else if(turns.slice(0,k).filter(x=>x.who==='her').length<2&&k<4)set(k,'opener',answered(turns,k));
    // The last turn of a session (3h+ of quiet after it), or her goodnight: did he come back within three days?
    else if(GOODNIGHT.test(t.bubbles.join(' '))||gap(k+1)>=3*HOUR&&turns.slice(Math.max(0,k-6),k).some(x=>isDrop(x,[])))
      set(k,'aftercare',turns.slice(k+1).some(x=>x.who==='him'&&x.at-t.at<72*HOUR)?1:0);
    else if(firstDrop>=0&&k>firstDrop&&Math.max(heatOf(text(t)),heatOf(prev?text(prev):[]))>=1)set(k,'heated',answered(turns,k));
    else set(k,firstDrop<0||k<firstDrop?'rapport':'chat',answered(turns,k));
  }
  return label;
}

/** Her own turns in one chat (the first `share` of it), each labeled with its funnel step, move, tactic and how well it worked. */
export function playOf(chat:ImportedChat,share=TRAIN_SHARE):PlayExample[] {
  const turns=chat.turns,label=labelSteps(chat,share);
  const out:PlayExample[]=[];
  for(const [k,l] of [...label].sort((a,b)=>a[0]-b[0])){
    const her=turns[k],fan=turns[k-1]?.who==='him'?turns[k-1]:undefined;
    if(!hers(her))continue;
    const herText=text(her);if(!herText.length)continue;
    const fanText=fan?fan.bubbles.filter(b=>!MEDIA_ONLY.test(b)||b==='[photo]'):[];
    const laughed=turns[k+1]?.who==='him'&&JOKING.test(turns[k+1].bubbles.join(' '));
    const labeled=fan&&fanText.length?labelTurn(fan,her):undefined;
    const move:TalkMove|undefined=labeled&&laughed&&!['care','clarify'].includes(labeled)?'banter':labeled;
    const tactic=fan&&(move==='react'||move==='context_flirt')?herTactic(fan.bubbles.join(' '),herText.join(' ')):undefined;
    out.push({step:l.step,...(move?{move}:{}),...(tactic?{tactic}:{}),heat:Math.max(heatOf(herText),heatOf(fanText)),herHeat:heatOf(herText),
      fan:fanText.slice(-4).map(b=>b.slice(0,200)),her:herText.slice(0,5).map(b=>b.slice(0,200)),worked:Number(l.worked.toFixed(2)),
      ...(l.sold!==undefined?{sold:l.sold}:{}),...(l.price!==undefined?{price:l.price}:{}),chat:chat.id});
  }
  return out;
}

/** Up to `cap` examples a group (a step, or a step and move for talking steps): what worked first, no chat more than a third. */
export function buildPlaybook(chats:ImportedChat[],cap=60):PlayExample[] {
  const groups=new Map<string,PlayExample[]>();
  for(const e of chats.flatMap(c=>playOf(c))){const key=TALK_STEPS.has(e.step)?`${e.step}:${e.move??'-'}`:e.step;groups.set(key,[...(groups.get(key)??[]),e]);}
  return [...groups.values()].flatMap(list=>{
    const per=Math.max(6,Math.ceil(cap/3)),taken=new Map<string,number>(),out:PlayExample[]=[];
    for(const e of [...list].sort((a,b)=>b.worked-a.worked)){if(out.length>=cap)break;const n=taken.get(e.chat)??0;if(n>=per)continue;taken.set(e.chat,n+1);out.push(e);}
    return out;
  });
}
/** How she texts at one step, from all her own turns there: bubble shares (1..5+), how often she asks, how often an emoji. */
export interface StepShape {n:number;mix:number[];ask:number;emoji:number;
  /** Her moves at this step (react, dig, new topic, her life, banter…), as shares: the Director draws its default move from them. */
  moves?:Record<string,number>;
  /** Her usual words per bubble at this step (the median): the Director keeps the writer near it. */
  words?:number}
/** Steps with fewer of her turns than this use her overall numbers instead. */
export const SHAPE_MIN=15;
const ASKS=/\?|\b(?:wyd|wbu|hbu|wat u doin|what u doin|how was|did u|do u|r u|are u|have u)\b/i;
/** Her shape per funnel step, from every turn she wrote herself (the first 70% of each chat, like the examples). */
export function measureSteps(chats:ImportedChat[]):Partial<Record<FunnelStep,StepShape>> {
  const by=new Map<FunnelStep,PlayExample[]>();
  for(const e of chats.flatMap(c=>playOf(c)))by.set(e.step,[...(by.get(e.step)??[]),e]);
  return Object.fromEntries([...by].map(([step,list])=>{
    const n=list.length,share=(f:(e:PlayExample)=>boolean)=>Number((list.filter(f).length/n).toFixed(3));
    return [step,{n,mix:[1,2,3,4,5].map(k=>share(e=>k===5?e.her.length>=5:e.her.length===k)),ask:share(e=>e.her.some(b=>ASKS.test(b))),emoji:share(e=>e.her.some(b=>/\p{Extended_Pictographic}/u.test(b))),
      moves:Object.fromEntries([...new Set(list.flatMap(e=>e.move?[e.move]:[]))].map(m=>[m,share(e=>e.move===m)])),
      words:(()=>{const w=list.flatMap(e=>e.her.map(b=>b.split(/\s+/).filter(Boolean).length)).sort((a,b)=>a-b);return w.length?w[Math.floor(w.length/2)]:undefined;})()}];
  }));
}
const keyOf=(chats:ImportedChat[])=>chats.map(c=>`${c.id}:${c.importedAt}:${c.turns.length}`).sort().join(',');
const ROLE_RULES:[BubbleRole,RegExp][]=[
  ['thanks',/\b(?:thank|thanks|thx|ty|tysm)\b/i],
  ['nudge',/\b(?:open|unlock|peek|check (?:it|ur|your)|tap|did u see|have u seen|waiting for u)\b/i],
  ['send',/^\[(?:PPV|photo|video)|\b(?:pics?|vids?|videos?|set|clip|selfies?|outfit|lingerie|bikini|lace|wearing|took|shot|filmed|made (?:this|these|it)|just for u|for u)\b/i],
  ['tease',/\b(?:maybe|if u|u gotta|earn|wait and see|guess|bet u|u wish|only if|be good|naughty|cant show|can't show|too much for u)\b|[😏😈]/iu],
  ['sweet',/\b(?:miss(?:ed)? u|love u|ur (?:so )?(?:sweet|cute|the best)|babe|baby|bby)\b|[🥰😘❤💕]/iu],
  ['ask',/\?|\b(?:wyd|wbu|hbu|do u|did u|r u|are u|have u|what do u)\b/i],
  ['her',/^(?:i|im|i'm|my|me|just|been|currently|today)\b/i],
];
export const bubbleRole=(b:string):BubbleRole=>ROLE_RULES.find(([,re])=>re.test(b))?.[0]??'react';
/** Selling steps that get her recipes. */
const RECIPE_STEPS=new Set<FunnelStep>(['tease','drop','nudge','payoff','haggle','objection','reengage','aftercare']);
export interface Recipe {roles:BubbleRole[];n:number}
/** Her most-used bubble sequences at each selling step, from the turns that worked (repeats merged, at most 4 bubbles). Only
 *  sequences of two or more with some structure (not just reactions): one-bubble turns are her shape's job. */
export function recipesOf(examples:PlayExample[]):Partial<Record<FunnelStep,Recipe[]>> {
  const by=new Map<FunnelStep,Map<string,number>>();
  for(const e of examples){
    if(!RECIPE_STEPS.has(e.step)||e.worked<0.7||!e.her.length)continue;
    const list=e.her.map(bubbleRole).filter((r,k,a)=>k===0||a[k-1]!==r).slice(0,4);if(list.length<2||list.every(r=>r==='react'))continue;
    const roles=list.join('>');
    const m=by.get(e.step)??new Map<string,number>();m.set(roles,(m.get(roles)??0)+1);by.set(e.step,m);
  }
  return Object.fromEntries([...by].map(([step,m])=>[step,[...m].filter(([,n])=>n>=2).sort((a,b)=>b[1]-a[1]).slice(0,4).map(([r,n])=>({roles:r.split('>') as BubbleRole[],n}))]).filter(([,list])=>(list as Recipe[]).length));
}
interface Saved {key:string;examples:PlayExample[];shapes:Partial<Record<FunnelStep,StepShape>>;recipes?:Partial<Record<FunnelStep,Recipe[]>>}
const cache=new Map<string,Saved>();
/** Her playbook (examples and per-step shape): stored per creator, rebuilt when her imported chats change (so older
 *  workspaces get one on first use). */
function load(store:Store,creatorId:string):Saved|undefined {
  const chats=store.all<ImportedChat>('chat_import',creatorId);if(!chats.length)return undefined;
  const key=`${LABELS}:${keyOf(chats)}`,hit=cache.get(creatorId);if(hit?.key===key)return hit;
  const saved=store.get<Saved>('playbook',creatorId);
  // A stored playbook from before her move shares were measured is rebuilt once.
  const fresh=saved?.key===key&&saved.shapes&&saved.recipes&&Object.values(saved.shapes).some(x=>x?.moves&&x.words);
  const examples=fresh?undefined:chats.flatMap(c=>playOf(c));
  const book:Saved=!examples?saved!:{key,examples:buildPlaybook(chats),shapes:measureSteps(chats),recipes:recipesOf(examples)};
  if(book!==saved)store.put('playbook',creatorId,{...book,at:Date.now()},creatorId);
  cache.set(creatorId,book);return book;
}
/** Her imported examples, then what the bot learned from her live sales (server/live-learning.ts, owner 2026-10-11): a live
 *  winner carries a small bonus, so it comes before an imported one with the same score. */
export const playbookOf=(store:Store,creatorId:string):PlayExample[]=>[...(load(store,creatorId)?.examples??[]),...humanExamplesOf(store,creatorId),...liveExamplesOf(store,creatorId)];
/** Her selling recipes per step (what each bubble does in the turns that worked). */
export const recipesFor=(store:Store,creatorId:string):Partial<Record<FunnelStep,Recipe[]>>=>load(store,creatorId)?.recipes??{};
/** Her shape per step (only steps with enough of her turns). */
export const stepShapesOf=(store:Store,creatorId:string):Partial<Record<FunnelStep,StepShape>>=>Object.fromEntries(Object.entries(load(store,creatorId)?.shapes??{}).filter(([,s])=>s.n>=SHAPE_MIN));
/** Rebuild after an import; returns how many examples each step has (counts only, for the dashboard). */
export function savePlaybook(store:Store,creatorId:string):Partial<Record<FunnelStep,number>> {
  cache.delete(creatorId);store.remove('playbook',creatorId);
  return playbookCounts(playbookOf(store,creatorId));
}
export const playbookCounts=(bank:PlayExample[])=>Object.fromEntries(FUNNEL_STEPS.map(s=>[s,bank.filter(e=>e.step===s).length]).filter(([,n])=>n)) as Partial<Record<FunnelStep,number>>;

/** The funnel step a decision is at (the policy decides it; this only names it for her examples). */
export function stepOf(d:{beat?:string;stage?:string;offer?:{price:number};upcoming?:unknown;negotiation?:unknown;ping?:boolean;checkIn?:boolean},o:{turns?:number;intent?:string}={}):FunnelStep {
  if(d.negotiation)return o.intent==='decline'?'objection':'haggle';
  if(d.beat==='objection'||d.beat==='support'||(o.intent==='decline'&&d.beat!=='aftercare'))return 'objection';
  if(d.beat==='drop'||d.offer?.price)return 'drop';
  if(d.beat==='tease_unlock')return 'nudge';
  if(d.beat==='payoff')return 'payoff';
  if(d.ping||d.checkIn||d.beat==='checkin')return 'reengage';
  if(d.beat==='aftercare'||d.beat==='cooldown')return 'aftercare';
  if(d.beat==='build'&&d.upcoming)return 'tease';
  if(d.stage==='heated')return 'heated';
  if(d.beat==='warm_up'||['rapport','tease'].includes(d.stage??''))return (o.turns??99)<=2?'opener':'rapport';
  return 'chat';
}

/**
 * Two or three of her exchanges for this step (and the Director's move and tactic on a talking step), within the heat limit:
 * the ones that worked best, rotated by the seed so they vary. A talking step with no example for the move borrows the move
 * from her other talking steps.
 */
export function pickPlay(bank:PlayExample[],o:{step:FunnelStep;move?:TalkMove;tactic?:string;ceiling:number;seed:string;n?:number;minHeat?:number;fanText?:string}):PlayExample[] {
  const n=o.n??3;
  // The owner's own lines from QA (server/qa-feedback.ts: "what I'd send", then liked replies) for this step and move come first,
  // but only when he says something like what the owner answered (opener check 2026-10-12: "scrolling till u found me huh?" went
  // to a fan who never said "scrolling"); otherwise they are one example among hers.
  const sameStep=(e:PlayExample)=>e.step===o.step||(TALK_STEPS.has(e.step)&&TALK_STEPS.has(o.step));
  const words=(t:string)=>new Set(t.toLowerCase().split(/[^\p{L}\p{N}']+/u).filter(w=>w.length>=3&&!STOP.has(w)));
  const his=words(o.fanText??''),like=(e:PlayExample)=>{if(!his.size)return false;const theirs=words(e.fan.join(' '));let n=0;for(const w of theirs)if(his.has(w))n++;return n>=2||(n>=1&&theirs.size<=3);};
  // The owner's lines are used only for a message like the one she answered (never copied onto another fan's words).
  const fit=bank.filter(e=>e.heat<=o.ceiling&&(!/^(?:owner|liked):/.test(e.chat)||like(e)));
  const mine=fit.filter(e=>/^(?:owner|liked):/.test(e.chat)&&sameStep(e)&&(!o.move||!e.move||e.move===o.move)&&like(e)).sort((a,b)=>b.worked-a.worked).slice(0,2);
  const others=pickImported(fit.filter(e=>!mine.includes(e)),o,n-mine.length);
  return [...mine,...others];
}
function pickImported(fit:PlayExample[],o:{step:FunnelStep;move?:TalkMove;tactic?:string;seed:string;minHeat?:number},n:number):PlayExample[] {
  if(n<=0)return [];
  let pool=fit.filter(e=>e.step===o.step);
  if(TALK_STEPS.has(o.step)&&o.move){
    const talk=fit.filter(e=>TALK_STEPS.has(e.step));
    const byTactic=o.tactic?pool.filter(e=>e.tactic===o.tactic):[],byTacticAny=o.tactic?talk.filter(e=>e.tactic===o.tactic):[];
    const byMove=pool.filter(e=>e.move===o.move),byMoveAny=talk.filter(e=>e.move===o.move);
    pool=byTactic.length>=2?byTactic:byTacticAny.length>=2?byTacticAny:byMove.length>=2?byMove:byMoveAny.length>=2?byMoveAny:pool;
  }
  if(!pool.length)return [];
  // When it is hot: her exchanges at his heat or above (within the limit) first, so she is as explicit as she really gets there
  // (owner: "use my lines as inspos"), not her tamer lines.
  // Her own line at his heat first (owner QA 2026-10-12: she deferred "maybe later" to an explicit fan; her tame replies to hot lines
  // taught that), then any exchange at his heat.
  if(o.minHeat){const mine=pool.filter(e=>(e.herHeat??e.heat)>=o.minHeat!),hot=pool.filter(e=>e.heat>=o.minHeat!);if(mine.length>=2)pool=mine;else if(hot.length>=2)pool=hot;}
  // The better half (at least n), rotated by the seed.
  const best=[...pool].sort((a,b)=>b.worked-a.worked).slice(0,Math.max(n,Math.ceil(pool.length/2)));
  const start=pick(o.seed,best.length),rotated=Array.from({length:best.length},(_,k)=>best[(start+k)%best.length]);
  // Guard (Learning Loop): her own lines stay at least 70% of what the writer is shown; the bot's learned lines (live) only fill in
  // when she has too few for this step.
  const isLive=(e:PlayExample)=>(e as {live?:boolean}).live===true,hers=[...pool].filter(e=>!isLive(e)).sort((a,b)=>b.worked-a.worked);
  const maxLive=Math.max(Math.floor(n*0.3),n-hers.length),picked:PlayExample[]=[];let live=0;
  for(const e of rotated){if(picked.length>=n)break;if(isLive(e)){if(live>=maxLive)continue;live++;}picked.push(e);}
  // When the better half was mostly the bot's, her own lines from the rest of the pool fill in.
  for(const e of hers){if(picked.length>=n)break;if(!picked.includes(e))picked.push(e);}
  return picked;
}
const OUTCOME:Partial<Record<FunnelStep,string>>={drop:'it sold',tease:'that one sold',nudge:'he bought it',haggle:'he still bought',objection:'he still bought',reengage:'he came back',aftercare:'he came back'};
/** One exchange for the prompt; names stay out (the import already replaced them). */
export const showPlay=(e:PlayExample)=>`${e.fan.length?`him: ${e.fan.map(b=>JSON.stringify(b.replace(/\{name\}|\{her\}/g,'babe'))).join(' / ')} → `:''}her: ${e.her.map(b=>JSON.stringify(b.replace(/\{name\}|\{her\}/g,'babe'))).join(' / ')}${e.worked>=0.8&&OUTCOME[e.step]?` (${OUTCOME[e.step]})`:''}`;

/** Her real pacing (dashboard → Selling, "Your real chats"): measured from her chats with PPVs. A suggestion next to her Funnel
 *  pacing settings, never a setting itself: the dashboard decides WHEN, her chats only show what she did. */
export interface RealPacing {chats:number;ppvs:number;
  /** His messages before her first PPV, and between one PPV and the next (medians). */
  firstAfter:number;between:number;
  /** Median price and the share bought, for her 1st, 2nd, 3rd… PPV in a chat (up to 5). */
  prices:number[];bought:number[];
  /** Her nudges on a PPV he had not opened (median, unsold ones). */
  nudges:number}
const median=(xs:number[])=>{if(!xs.length)return 0;const s=[...xs].sort((a,b)=>a-b);return s[Math.floor(s.length/2)];};
export function realPacing(chats:ImportedChat[]):RealPacing|undefined {
  const first:number[]=[],between:number[]=[],byOrder:{price:number;sold:boolean}[][]=[[],[],[],[],[]],nudges:number[]=[];let used=0,ppvs=0;
  for(const chat of chats){
    const t=chat.turns,at=t.map((x,i)=>x.who==='her'&&x.sell?.some(s=>s.ppv)?i:-1).filter(i=>i>=0);if(!at.length)continue;used++;
    const his=(a:number,b:number)=>t.slice(a,b).filter(x=>x.who==='him').length;
    first.push(his(0,at[0]));
    for(let k=1;k<at.length;k++)between.push(his(at[k-1]+1,at[k]));
    for(const [k,i] of at.entries()){
      const p=t[i].sell!.find(s=>s.ppv)!.ppv!;ppvs++;if(k<5)byOrder[k].push({price:p.price,sold:p.sold});
      if(!p.sold){const next=at[k+1]??t.length;nudges.push(t.slice(i+1,next).filter(x=>x.who==="her"&&NUDGE.test(x.bubbles.join(" "))).length);}
    }
  }
  if(!used)return undefined;
  const orders=byOrder.filter(o=>o.length>=2);
  return {chats:used,ppvs,firstAfter:median(first),between:median(between),prices:orders.map(o=>median(o.map(x=>x.price))),
    bought:orders.map(o=>Number((o.filter(x=>x.sold).length/o.length).toFixed(2))),nudges:median(nudges)};
}
