import {replyFan} from './prompts.ts';
import {fanSeed} from './director.ts';
import {parrots,echoes} from './writer.ts';
/** Never waived after a rewrite: she does not send him his own words back. */
const NEVER_WAIVE=['Repeats his message back','Echoes his words back as a question'];
import {randomUUID} from 'node:crypto';
import type {Engine} from './engine.ts';
// hole.fm connector drafts (requestId "mcp-...") are review-only: they are never auto-sent, even when the chat
// is switched to auto mode while one is being written. A person can still approve and send them.
const reviewOnly=(job:object)=>(job as {requestOrigin?:string}).requestOrigin==='mcp';
import {BRAIN_FORMAT,brainPrompt,BRAIN_MAX_TOKENS,BrainError,readBrain,replayBrain,validateBrain,WRITER_FORMAT} from './brain.ts';
import {MAX_COMPLETION_TOKENS,ModelReplyError,readModelReply} from './model-response.ts';
import {effectiveConfig,haggleSignal,interpolate,isHaggle,pacing,replyDelay,validateReply,withoutDealPrices,withVulnerability,declineSignal} from './rules.ts';
import {normalizeState,nudgeTurns,onSignal} from './ledger.ts';
import {SESSION_GAP_MS} from './ledger.ts';
import {holdForFanCap} from './fan-cap.ts';
import {bookRetry} from './reply-retry.ts';
import {ownsPrompts} from './prompts.ts';
import {questionSentences,applyStyle,asksSomething,splitBubbles,stripFileNames,CONFIRMABLE,GUARD_CHECK_FORMAT,guardCheckMessages,readGuardCheck,NEEDS_PERSON,SAFE_REWRITE,salvageDraft,readVoiceCheck,voiceCheckMessages,VOICE_CHECK_FORMAT,VOICE_CHECK_MIN_LINES,BUBBLE_PROBLEMS,FAN_GREETS,lockedWordsOf,itemWords,undescribedInPlay,ignoredThisSession,repairDraft,REPEAT_PROBLEMS,rewordHint,SOFT_PROBLEMS,softProblem,softRepair,softRules,styleProfile,writerGuards,type StyleProfile} from './writer.ts';
import {selectExamples} from './playbooks.ts';
import {knownTopics} from './talk.ts';
import {directorRead,updateProfile} from './director.ts';
import {lifeFor,lifeOf} from './life.ts';
import {resolveWhen} from './dates.ts';
import {JOKING} from './talk.ts';
import {dropEcho,herStyleLines,humanize,keepShape,textingProfile} from './texting.ts';
import {herClock,slotAt,dayOf} from './life.ts';
import {readFan} from './director.ts';
import {autoRemember,careFact} from './memory.ts';
import {jobLane} from './ai-queue.ts';
import type {BrainConfig,BrainEvaluation,BrainOutput,FallbackWriterConfig,Job,MemoryFact,Message,ModelCall,ProviderConfig,VoiceCategory} from '../shared/types.ts';
import {herStyle} from './base.ts';
import {FLASH_BRAIN_PRICE,FLASH_BRAIN_ROUTE,FLASH_MODEL,FLASH_WRITER_PRICE,FLASH_WRITER_ROUTE,modelExtras} from './model-stack.ts';

// Bake-off 2026-10-10: DeepSeek V3.2 read intent 92% / heat 100% vs Qwen3-30B 71% / 75%, for about $0.0003 a call.
// Bake-off 2026-11-29 (server/model-stack.ts, /opt/holeai/backups/model-1129-REPORT.txt): V4.1 Flash replaces V3.2 as Brain and writer.
// Friendli and AtlasCloud no longer serve V3.2 (HTTP 404), so V3.2 ran on SiliconFlow alone, whose Brain returns no evidence quotes.
// The Brain read in 10–15 s on AtlasCloud and 24–30 s on DeepInfra, right at its 30 s limit (2026-10-11, 20 calls 3 at a time;
// full-PPV runs lost 5% of turns to timeouts): every model call asks OpenRouter for the fastest allowed host (sort by
// throughput), whatever order a saved route has; the other host stays as the fallback.
/** The old hosts for DeepSeek V3.2 (2026-10-13); kept for the one-time route move in app.ts. The defaults below use model-stack.ts. */
export const AI_ROUTE=['friendli','atlas-cloud','siliconflow'];
/** The Brain: V4.1 Flash on the hosts that return its evidence quotes (model-stack.ts). */
export const DEFAULT_BRAIN:BrainConfig={enabled:false,model:FLASH_MODEL,providerOnly:[...FLASH_BRAIN_ROUTE],...FLASH_BRAIN_PRICE};
/** The writer (Replier) route: V4.1 Flash on three hosts, so one host going down does not stop replies. */
export const DEFAULT_WRITER={model:FLASH_MODEL,providerOnly:[...FLASH_WRITER_ROUTE],...FLASH_WRITER_PRICE};
/** Backup writer from a different vendor, used only when the main writer stays unavailable after its retries. */
export const DEFAULT_FALLBACK:FallbackWriterConfig={enabled:true,model:'x-ai/grok-4.3',providerOnly:['xai'],inputPrice:1.25,outputPrice:2.5};
type RoleConfig=Pick<ProviderConfig,'model'|'inputPrice'|'outputPrice'|'providerOnly'>;
/** Writer outputs that are worth one regeneration; a refusal or a token-limit cut-off is never retried. */
const MALFORMED=['invalid_json','invalid_shape','missing_reply','empty'];
/** Problems only a drop's caption can have: after the retries she sends a normal reply and the drop waits one message. */
const DROP_PROBLEMS=['Describes a different item than the one being sent','Does not say what she is sending','Claims something the item does not show','Copies the caption idea word for word'];
const reserve=(messages:unknown,cfg:RoleConfig,max:number)=>(Buffer.byteLength(JSON.stringify(messages))+1024)*cfg.inputPrice/1e6+max*cfg.outputPrice/1e6;
function save(engine:Engine,job:Job){const saved=engine.store.get<Job>('job',job.id);if(saved&&['cancelled','rejected','interrupted'].includes(saved.status)){job.status=saved.status;job.error=saved.error??job.error;}job.cost=(job.calls??[]).reduce((sum,c)=>sum+c.cost,0);job.inputTokens=(job.calls??[]).reduce((sum,c)=>sum+c.inputTokens,0);job.outputTokens=(job.calls??[]).reduce((sum,c)=>sum+c.outputTokens,0);engine.store.put('job',job.id,job,engine.conversation(job.conversationId).creatorId);}

/** Money, links, sensitive words, repetition and safety: every outgoing text, including fixed script steps. */
const VOICE_MISS='Does not sound like her';
function sharedProblem(engine:Engine,job:Job){
  // Negotiation: she may name the price the policy gave her (and, on a deal, the list price it comes down from); nothing else.
  return validateReply(withoutDealPrices(job.content,job.decision),engine.messages(job.conversationId),(engine.store.get<any[]>('meta','sensitiveWords')??[]).map(w=>typeof w==='string'?w:w.word??w.text??''));
}
/** Catalog wording of approved items not attached this turn, and her persona text, for the soft realism checks. */
/** A second thought's locked shape (owner flags 2026-10-12): its first bubble only, no question in it, no echo-reaction opener
 *  ("i feel u", "same"); undefined when nothing that reads as a thought is left. */
export function lockThought(content:string):string|undefined {return splitBubbles(content).map(b=>b.split(/(?<=[.!?])\s+/).filter(x=>!asksSomething(x)).join(' ').trim().replace(/^(?:i feel (?:u|you)|(?:lol |omg |haha )?same(?: tho| here)?|so true|true|fr|ikr|me too|right)\b[\s,.!~]*/i,'')).find(b=>b.split(/\s+/).filter(Boolean).length>=2);}
/** FIX1202 C-CB02: the free rule a second thought must pass (no question, something real to add): the locked text, or undefined when
 *  it would be dropped. Checked when her reply is written, so a second thought that would be dropped is never scheduled as a job. */
export function thoughtWorthSending(text:string):string|undefined {
  const locked=lockThought(text);
  return questionSentences(text).length||!locked||locked.split(/\s+/).filter(Boolean).length<3?undefined:locked;
}
/** Why a second thought outside sexting is not sent: it is about her pics or videos (selling belongs to her replies). */
export function offSubjectThought(thought:string,_messages:Message[],heat:number):string|undefined {
  if(heat>=2)return undefined;
  if(/\b(?:pics?|pictures?|photos?|vids?|videos?|clips?|content|ppv|vault|unlock(?:ed)?|open it|sent u|sending u)\b/i.test(thought))return 'a second thought about her pics or videos';
  return undefined;
}
function softContext(engine:Engine,job:Job,creatorId:string){
  const cfg=engine.creatorFor(engine.conversation(job.conversationId)).config,attached=new Set(job.decision.offer?.media.map(m=>m.id)??[]);
  const chat=engine.conversation(job.conversationId),lockedWords=lockedWordsOf(chat,engine.catalogFor(chat));
  const catalog=engine.catalogFor(chat).filter(m=>m.approved===true&&!attached.has(m.id)).flatMap(m=>[m.name,m.description].filter((x):x is string=>!!x));
  const facts=engine.store.all<MemoryFact>('memory',creatorId).filter(m=>m.conversationId===chat.id&&m.accepted),known=knownTopics(facts,chat.fan.nickname);
  const all=engine.messages(chat.id),latest=all.filter(m=>m.role==='fan').at(-1),idx=latest?all.indexOf(latest):-1;
  const director=engine.directorFor(chat,engine.creatorFor(chat),facts,!!(latest&&idx>0&&latest.at-all[idx-1].at>=6*3_600_000));
  const life=lifeFor(engine,engine.creatorFor(chat),chat,engine.now()),brain=job.brain?.output??chat.state.brain;
  // The names she might call him (his platform name and nickname, and the name he told her) for the "not every reply" check.
  const fanNames=[chat.fan.nickname,chat.fan.name,...facts.filter(f=>/^(?:name|his name|nickname)$/i.test(f.key)).map(f=>f.value)].filter((x):x is string=>!!x).flatMap(n=>n.split(/\s+/));
  // Her customs are off (Persona → content limits): she never offers to make what he picks.
  // (restrictions[kind]===true means the service is switched on: server/rules.ts custom requests.)
  const noCustoms=cfg.restrictions?.customVideos!==true&&cfg.restrictions?.customPhotos!==true;
  // A tip the platform really recorded in the last 30 minutes (his claim alone is not a tip).
  const tipped=!!chat.state.lastTipAt&&engine.now()-chat.state.lastTipAt<30*60_000;
  // Her own city, only when her persona shares it (Persona → location).
  const herPlace=cfg.locationMode==='share'?cfg.location:undefined;
  const lastAi=all.filter(m=>m.role==='ai').at(-1);
  const afterPayoff=!!lastAi?.jobId&&engine.store.get<Job>('job',lastAi.jobId)?.decision.beat==='payoff';
  return {noCustoms,tipped,herPlace,fanNames,catalog,lockedWords,known,director,brain,afterPayoff,life:life?{share:life.share,follow:life.follow,told:life.told}:undefined,undescribed:undescribedInPlay(chat,engine.catalogFor(chat),job.decision),ignored:ignoredThisSession(chat),voice:cfg.voiceExamples,persona:[cfg.bio,cfg.systemPrompt,...Object.values(cfg.creatorInfo??{}),...(cfg.voiceExamples??[]),...lifeOf(engine,creatorId).storylines.filter(s=>s.status==='active').flatMap(s=>[s.title,s.about,...s.beats.slice(-3).map(b=>b.text)])].filter(Boolean).join(' ')};
}
/** Shared checks plus the writer-only guards (heat ceiling, hard limits, bot phrasing, near and cross-fan repeats, length). */
function draftProblem(engine:Engine,job:Job,conversationId:string,creatorId:string,profile:StyleProfile,{soft=true}:{soft?:boolean}={}){
  // Her newest lines in other chats (cross-fan repeats): only the newest rows are read, not her whole history.
  const creatorRecent=engine.store.latest<Message>('message',creatorId,800).filter(m=>m.role==='ai'&&m.conversationId!==conversationId).sort((a,b)=>b.at-a.at).slice(0,200).map(m=>m.content);
  // Replay fixture text is synthetic and formulaic: only exact repeats count for it; near-duplicate checks apply to real model text.
  const replay=job.replySource==='replay';
  const items={words:itemWords(engine.catalogFor(engine.conversation(conversationId))),allowed:job.decision.offer?.media.map(m=>m.id)??[]};
  // What the attached or upcoming item shows, in its own words: never pasted as a bubble.
  const mediaText=[...(job.decision.offer?.media??[]),...(job.decision.upcoming?.media??[])].flatMap(m=>[m.description,...Object.values((m as any).facts??{}).filter((v):v is string=>typeof v==='string')]).filter((x):x is string=>!!x&&x.split(/\s+/).length>=5);
  const all=engine.messages(conversationId),fanIndex=all.map(m=>m.role).lastIndexOf('fan'),fan=all[fanIndex];
  // A greeting back is natural when he greets, or when he comes back after a gap (a new session).
  const greetingOk=!!fan&&(FAN_GREETS.test(fan.content)||(fanIndex>0&&fan.at-all[fanIndex-1].at>=SESSION_GAP_MS));
  // Hard checks first: a soft miss must never hide a hard one (it would be waived and the hard failure lost the reply).
  return sharedProblem(engine,job)??writerGuards(job.content,{ownRecent:replay?[]:engine.messages(conversationId),creatorRecent:replay?[]:creatorRecent,ceiling:job.decision.heatCeiling??3,profile,cleared:job.clearedChecks,attached:!!job.decision.offer?.media.length,sentBefore:(engine.conversation(job.conversationId).state.offers??[]).some(o=>o.sessionId===engine.conversation(job.conversationId).state.sessionId),voice:engine.creator(creatorId).config.voiceExamples,items,greetingOk,meetupOk:engine.creatorFor(engine.conversation(conversationId)).config.meetupHandling!=='handoff',caption:replay||!job.decision.template?.aiMode?undefined:job.decision.template.message||undefined,mediaText})??(soft&&!replay&&job.replySource==='model'?softProblem(job.content,softRules(engine.messages(conversationId),job.decision,softContext(engine,job,creatorId))):undefined);
}

/** How long ago a message was, for the Brain (so "tuesday" and "tonight" can be placed). */
const agoLabel=(ms:number)=>ms<90_000?'just now':ms<3_600_000?`${Math.round(ms/60_000)} min ago`:ms<86_400_000?`${Math.round(ms/3_600_000)} h ago`:`${Math.round(ms/86_400_000)} d ago`;
/** His local weekday and date (his time zone when known). */
function fanToday(timezone:string|undefined,now:number){
  try{const p=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:timezone||'UTC',year:'numeric',month:'2-digit',day:'2-digit',weekday:'long'}).formatToParts(new Date(now)).map(x=>[x.type,x.value]));return {weekday:p.weekday,date:`${p.year}-${p.month}-${p.day}`};}
  catch{const d=new Date(now);return {weekday:d.toLocaleDateString('en-US',{weekday:'long',timeZone:'UTC'}),date:d.toISOString().slice(0,10)};}
}
/**
 * Persona → Texting → busy: when her schedule says she is busy (class, work, gym, filming), the first reply after he has
 * been quiet a while waits a few minutes (never past the owner's cap; never on a money moment, a whale, a check-in or in
 * the Playground). While he is texting back and forth she answers at normal speed.
 */
export function busyDelay(engine:Engine,creator:{id:string;config:import('../shared/types.ts').AIConfig},conv:import('../shared/types.ts').Conversation,job:Job):number {
  const cap=creator.config.texting?.busyMaxMinutes??10;if(!cap||conv.playground||job.decision.checkIn||job.decision.offer||job.decision.negotiation||job.decision.beat==='tease_unlock')return 0;
  if(readFan(conv.state,conv.fan,creator.config).tier==='whale')return 0;
  const clock=herClock(creator.config,engine.now()),slot=slotAt(dayOf(engine,creator.id,clock.date),clock.hour);if(!slot?.busy)return 0;
  const lastHer=engine.messages(conv.id).filter(m=>m.role==='ai').at(-1);if(lastHer&&engine.now()-lastHer.at<20*60_000)return 0;
  const lo=Math.min(3,cap),span=Math.max(0,cap-lo);return Math.round((lo+(Number.parseInt(job.id.replace(/[^0-9a-f]/gi,'').slice(0,6),16)%1000)/1000*span)*60_000);
}
export function brainContext(engine:Engine,id:string){
  const conv=engine.conversation(id),creator=engine.creatorFor(conv),cfg=effectiveConfig(creator.config,conv.fan.lists);
  const chosen:Message[]=[];let size=0;
  for(const message of [...engine.messages(id).slice(-12)].reverse()){
    if(size+message.content.length>16000&&chosen.length)break;
    chosen.unshift(message);size+=message.content.length;
  }
  const memory=engine.store.all<MemoryFact>('memory',creator.id).filter(m=>m.conversationId===id&&m.accepted).sort((a,b)=>b.updatedAt-a.updatedAt);
  const notes:MemoryFact[]=[];
  for(const fact of memory)if(!notes.some(f=>f.key.toLowerCase()===fact.key.toLowerCase())&&JSON.stringify([...notes,fact]).length<=4000)notes.push(fact);
  const catalog=engine.catalogFor(conv).filter(m=>m.approved===true).slice(0,20).map(m=>({id:m.id,name:m.name?.slice(0,100),type:m.type,tags:m.tags?.slice(0,6),description:m.description?.slice(0,200),offerType:m.offerType}));
  const context={settings:{mode:cfg.chatStyle,pacing:cfg.pacing,restrictions:cfg.restrictions,nudity:cfg.nudity,vaultAutoSelect:cfg.vaultAutoSelect},fan:conv.fan,state:{turns:conv.state.turns,interestTurns:conv.state.interestTurns??0,pendingOffer:!!conv.state.pendingOfferId,purchases:conv.state.purchases},notes:notes.map(n=>({key:n.key,value:n.value,sourceMessageIds:n.sourceMessageIds})),catalog,history:chosen.map(m=>({id:m.id,role:m.role,text:m.content,ago:agoLabel(engine.now()-m.at)})),now:fanToday(conv.fan.timezone,engine.now())};
  {const c=engine.conversation(id),prev=engine.lastPrompts.get(c.creatorId);engine.lastPrompts.set(c.creatorId,{...prev,at:prev?.at??engine.now(),conversationId:prev?.conversationId??id,brain:`${brainPrompt()}

## What the Brain reads (this chat)
${JSON.stringify(context,null,1)}`});}
  return {messages:[{role:'system',content:brainPrompt()},{role:'user',content:JSON.stringify(context)}],included:chosen,memoryIds:notes.map(n=>n.id)};
}

export function preparePipeline(engine:Engine,job:Job){
  const latest=engine.messages(job.conversationId).filter(m=>m.role==='fan').at(-1);
  if(!latest)throw new Error('The Brain requires a fan message first');
  job.phase='brain';job.calls=[];
  if(job.source==='replay')return;
  const cfg=engine.provider(),brain={...DEFAULT_BRAIN,...cfg.brain};
  if(!cfg.enabled||!cfg.key)throw new Error('Enable model requests and configure the server-side OpenRouter key');
  if(!brain.enabled)throw new Error('Enable the Brain in Model connection, or use Replay to test the two-layer pipeline');
  if(!brain.providerOnly.length)throw new Error('Choose an explicit Brain provider route in Model connection');
  if((latest.brain??latest.pendingBrain)?.source==='replay')throw new Error('Add a new fan message to switch from a replay evaluation to the live Brain');
  const brainMessages=brainContext(engine,job.conversationId).messages;
  const conv=engine.conversation(job.conversationId),creator=engine.creatorFor(conv);
  const writerMessages=engine.context(conv,creator,job.decision,latest.brain?.output??replayBrain([latest])).messages;
  if(!latest.brain&&!latest.pendingBrain)job.calls.push({role:'brain',model:brain.model,attempts:0,inputTokens:0,outputTokens:0,cost:reserve(brainMessages,brain,BRAIN_MAX_TOKENS),costStatus:'reserved',startedAt:0});
  // Reserve the writer even when the initial decision is fixed: evaluation may change the action.
  job.calls.push({role:'replier',model:cfg.model,attempts:0,inputTokens:0,outputTokens:0,cost:reserve(writerMessages,cfg,MAX_COMPLETION_TOKENS),costStatus:'reserved',startedAt:0});
  job.cost=job.calls.reduce((sum,c)=>sum+c.cost,0);
  const spent=engine.budget();
  if(spent.daily+job.cost>cfg.dailyLimit||spent.total+job.cost>cfg.totalLimit)throw new Error('Spending limit reached for Brain and Replier reservations');
}

/** Persona → Voice check: the draft against her own lines for this moment; returns what to change, or undefined to keep it. */
async function voiceCheck(engine:Engine,job:Job,fanText:string,controller:AbortController,voiceOn=true):Promise<string|undefined> {
  const cfg={...DEFAULT_BRAIN,...engine.provider().brain},creatorId=engine.conversation(job.conversationId).creatorId;
  const conv=engine.conversation(job.conversationId),chat=engine.messages(conv.id).slice(-10).map(m=>`${m.role==='fan'?'him':'her'}: ${m.content}`);
  const messages=voiceCheckMessages(job.voiceLines??[],fanText,job.content,{chat,plan:job.talkLine});
  const call:ModelCall={role:'voice_check',model:cfg.model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(call);
  try{
    const verdict=readVoiceCheck(await modelCall(engine,job,call,cfg,messages,VOICE_CHECK_FORMAT,200,controller));
    // Grounding first: a draft that invents what nobody said is rewritten without it (flag audit 2026-10-12).
    if(verdict?.invented){job.voiceCheck='rewrote';engine.store.audit('grounding_missed',{jobId:job.id,invented:verdict.invented},creatorId);return `Leave out "${verdict.invented}": only react to what he really said and to this turn's plan, nothing he never mentioned`;}
    job.voiceCheck=!verdict?'skipped':verdict.ok||!voiceOn?'passed':'rewrote';
    if(!verdict||verdict.ok||!voiceOn)return undefined;
    engine.store.audit('voice_check_missed',{jobId:job.id,moment:job.voiceMoment},creatorId);
    return verdict.off||'write it the way her own messages are written';
  }catch(error){
    // A slow or failed check never holds up his reply; only a stop or a context change ends the turn.
    if(controller.signal.aborted||!engine.current(job))throw error;
    job.voiceCheck='skipped';engine.store.audit('voice_check_skipped',{jobId:job.id,reason:(error as Error).message.slice(0,120)},creatorId);return undefined;
  }
}
/**
 * Word lists only raise a suspicion; meaning decides (architecture step 2). When a draft trips a meaning check ("free", "claims
 * she sent something"), one cheap model call reads what the draft says. If it does not break the rule, that check is cleared
 * for this draft (job.clearedChecks) and the other checks still run. Prices stay a hard, deterministic check.
 */
async function confirmGuard(engine:Engine,job:Job,problem:string,controller:AbortController):Promise<boolean|undefined> {
  const cfg={...DEFAULT_BRAIN,...engine.provider().brain},conv=engine.conversation(job.conversationId);
  const sentBefore=(conv.state.offers??[]).some(o=>o.sessionId===conv.state.sessionId),attached=!!job.decision.offer?.media.length;
  const call:ModelCall={role:'guard_check',model:cfg.model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(call);
  try{
    const verdict=readGuardCheck(await modelCall(engine,job,call,cfg,guardCheckMessages(problem,job.content,{attached,sentBefore}),GUARD_CHECK_FORMAT,120,controller));
    engine.store.audit(verdict===false?'guard_overruled':'guard_confirmed',{jobId:job.id,problem},conv.creatorId);
    return verdict;
  }catch(error){if(controller.signal.aborted||!engine.current(job))throw error;return undefined;}
}
/** The draft's first problem, after asking about meaning checks it tripped (each at most once per draft). */
async function judgedProblem(engine:Engine,job:Job,conversationId:string,creatorId:string,profile:StyleProfile,controller:AbortController,opts:{soft?:boolean}={}){
  let problem=draftProblem(engine,job,conversationId,creatorId,profile,opts);
  while(problem&&CONFIRMABLE.includes(problem)&&!(job.clearedChecks??[]).includes(problem)){
    if(await confirmGuard(engine,job,problem,controller)!==false)break;
    job.clearedChecks=[...(job.clearedChecks??[]),problem];
    problem=draftProblem(engine,job,conversationId,creatorId,profile,opts);
  }
  return problem;
}
/**
 * AI call queue (server/ai-queue.ts, owner 2026-10-11): every model call waits for a slot first (at most N in flight; a fan's
 * reply before background work, whales first among replies). With room it starts at once; a stop while it waits ends it
 * before any request. The spending check and the call's own timeout start once it has the slot; the slot is held through
 * its retries and released when it ends.
 */
async function modelCall(engine:Engine,job:Job,call:ModelCall,cfg:RoleConfig,messages:unknown,format:unknown,max:number,controller:AbortController){
  const ticket=engine.aiTicket(job),release=engine.ai.take(ticket)??await engine.ai.acquire({...ticket,signal:controller.signal});
  try{return await sendModelCall(engine,job,call,cfg,messages,format,max,controller);}finally{release();}
}
async function sendModelCall(engine:Engine,job:Job,call:ModelCall,cfg:RoleConfig,messages:unknown,format:unknown,max:number,controller:AbortController){
  const fresh=reserve(messages,cfg,max),delta=fresh-call.cost,budget=engine.budget(),globalCfg=engine.provider();
  if(budget.daily+delta>globalCfg.dailyLimit||budget.total+delta>globalCfg.totalLimit)throw new Error('Updated context or reported usage would exceed the spending limit');
  call.cost=fresh;save(engine,job);
  // Each call has its own timeout: a slow Brain ends only the Brain call (the fallback then writes the reply); stops still cancel everything.
  const callControl=new AbortController(),relay=()=>callControl.abort(controller.signal.reason);controller.signal.addEventListener('abort',relay,{once:true});
  // Brain 45 s: DeepSeek V3.2 reads in about 12 s, p90 30 s and up to 40 s under load (2026-10-11); a human-paced reply has that
  // time anyway, and a timed-out read cannot sell (the keyword reader stands in, uncertain).
  // The Brain gets 25 s, then its backup route reads the turn (QA 2026-10-12: 45 s waits left the fan unanswered for over a minute).
  // Back to 40 s for the Brain (2026-10-13, US evening = fan prime time: DeepSeek reads took 24–37 s, the 25 s limit cut off about
  // half of them, each then billed again on the backup route (about 5x the price, 22 s more): 47 s and more money per read).
  const limits=engine.callTimeouts,startedAt=Date.now(),timeout=setTimeout(()=>callControl.abort('timeout'),call.role==='brain'?limits.brain:call.role==='voice_check'||call.role==='guard_check'?limits.check:limits.writer);
  let retryReserve=0;
  try{
    for(;;){
      if(!engine.current(job)||controller.signal.aborted)throw new Error('Context changed before the model request');
      call.attempts++;job.attempts++;call.startedAt=call.startedAt||startedAt;save(engine,job);
      let response:Response;
      // The hosts are tried in the order the settings list them, falling back on an error (2026-10-13: sorting by throughput kept
      // routing to DeepInfra while it took 70 s a read; Venice took 17 s).
      try{response=await engine.transport('https://openrouter.ai/api/v1/chat/completions',{method:'POST',signal:callControl.signal,headers:{Authorization:`Bearer ${globalCfg.key}`,'Content-Type':'application/json','X-OpenRouter-Title':'hole.fm'},body:JSON.stringify({...modelExtras(cfg.model),model:cfg.model,messages,max_tokens:max,temperature:call.role==='brain'?0:0.8,response_format:format,provider:{data_collection:'deny',allow_fallbacks:cfg.providerOnly.length>1,require_parameters:true,...(cfg.providerOnly.length?{only:cfg.providerOnly,order:cfg.providerOnly}:{})}})});}
      catch{
        // One retry on a dropped connection (reserved like a 429 retry); a second failure surfaces.
        const spent=engine.budget();
        if(callControl.signal.reason==='timeout')throw new Error(`${call.role==='brain'?'Brain':'Replier'} request timed out; upstream usage may be charged`);
        if(call.attempts<2&&!controller.signal.aborted&&spent.daily+fresh<=globalCfg.dailyLimit&&spent.total+fresh<=globalCfg.totalLimit){(call.log??=[]).push({at:Date.now(),outcome:'connection dropped (may be billed)',cost:fresh});retryReserve+=fresh;call.cost+=fresh;save(engine,job);await new Promise(r=>setTimeout(r,800));continue;}
        throw new Error(`${call.role==='brain'?'Brain':'Replier'} request failed; upstream usage may be charged`);
      }
      // Rate limits and provider hiccups are retried up to three times with backoff (1 s, 2 s, 4 s unless the provider says when);
      // these attempts are not billed, so retrying costs nothing and spares the fan an unanswered message (live benchmark round 3).
      if([429,502,503].includes(response.status)&&call.attempts<4){
        const retryAfter=response.headers.get('retry-after'),seconds=retryAfter===null?2**(call.attempts-1):Number(retryAfter);
        const ms=Math.max(0,Number.isFinite(seconds)?seconds*1000:Date.parse(retryAfter!)-Date.now());
        if(!Number.isFinite(ms)||ms>10000)throw new Error('Provider requested a long retry interval; retry manually later');
        const spent=engine.budget();if(spent.daily+fresh>globalCfg.dailyLimit||spent.total+fresh>globalCfg.totalLimit)throw new Error('Retry would exceed spending limit');
        // The provider rejected this attempt before running it, so it is not billed: the current reservation covers the retry.
        (call.log??=[]).push({at:Date.now(),outcome:`HTTP ${response.status} (not billed)`,cost:0});save(engine,job);
        await new Promise<void>((resolve,reject)=>{if(controller.signal.aborted){reject(new Error('Model retry canceled'));return;}const timer=setTimeout(()=>{controller.signal.removeEventListener('abort',abort);resolve();},ms);const abort=()=>{clearTimeout(timer);reject(new Error('Model retry canceled'));};controller.signal.addEventListener('abort',abort,{once:true});});
        continue;
      }
      if(!response.ok)throw new Error(`Provider returned HTTP ${response.status} for ${call.role}`);
      // Read as text first: keep-alive padding (whitespace or ": OPENROUTER PROCESSING" lines) before the JSON is skipped, and an
      // unreadable body is recorded by its shape only (length, first character), never its content (QA 2026-10-12: 23 of 77 Brain calls
      // failed as "invalid envelope" with no clue why).
      const raw=await response.text().catch(()=>'');
      let result:any;try{result=JSON.parse(raw.replace(/^(?:\s*:[^\n]*\n)+/,'').trim());}catch{
        // A garbled envelope is retried once; it may have been billed, so its reservation is kept.
        const spent=engine.budget(),shape=`${raw.length} chars, starts ${JSON.stringify(raw.trim().slice(0,1))}`;
        if(call.attempts<4&&!call.log?.some(l=>l.outcome.startsWith('invalid envelope'))&&!controller.signal.aborted&&spent.daily+fresh<=globalCfg.dailyLimit&&spent.total+fresh<=globalCfg.totalLimit){(call.log??=[]).push({at:Date.now(),outcome:`invalid envelope (may be billed; ${shape})`,cost:fresh});retryReserve+=fresh;call.cost+=fresh;save(engine,job);await new Promise(r=>setTimeout(r,800));continue;}
        (call.log??=[]).push({at:Date.now(),outcome:`invalid envelope (${shape})`,cost:0});
        throw new Error('Provider returned an invalid response envelope');
      }
      const number=(value:unknown)=>typeof value==='number'&&Number.isFinite(value)&&value>=0?value:0;
      call.inputTokens=number(result?.usage?.prompt_tokens);call.outputTokens=number(result?.usage?.completion_tokens);
      if(typeof result?.usage?.cost==='number'&&Number.isFinite(result.usage.cost)&&result.usage.cost>=0){call.cost=retryReserve+result.usage.cost;call.costStatus='reported';}
      else if(call.inputTokens||call.outputTokens){call.cost=retryReserve+(call.inputTokens*cfg.inputPrice+call.outputTokens*cfg.outputPrice)/1e6;call.costStatus='estimated';}
      else call.costStatus='unknown';
      call.provider=typeof result?.provider==='string'?result.provider.slice(0,80):undefined;call.finishedAt=Date.now();(call.log??=[]).push({at:call.finishedAt,outcome:`ok (${call.costStatus})`,cost:call.cost-retryReserve});save(engine,job);
      engine.store.audit('model_call_finished',{jobId:job.id,role:call.role,model:call.model,provider:call.provider,inputTokens:call.inputTokens,outputTokens:call.outputTokens,cost:call.cost,costStatus:call.costStatus,elapsedMs:call.finishedAt-call.startedAt},engine.conversation(job.conversationId).creatorId);
      return result;
    }
  }catch(error){call.costStatus='unknown';call.finishedAt=Date.now();call.error=(error as Error).message;save(engine,job);throw error;}
  finally{clearTimeout(timeout);controller.signal.removeEventListener('abort',relay);}
}

/** Brain readings that arrived but cannot be used: another host or the backup model may read the same turn fine (refusals never retry). */
const UNUSABLE_READING=new Set(['empty','invalid_json','invalid_shape','truncated']);
/** Availability failures (after the call's own retries) that may switch to the backup writer; refusals, guards and parse problems never do. */
const UNAVAILABLE=/HTTP (?:429|502|503)|timed out|invalid response envelope|request failed|long retry interval/;
function isMoneyOrHotTurn(engine:Engine,job:Job):boolean {
  const heat=engine.conversation(job.conversationId).state.brain?.heat??0;
  return Boolean(job.decision.offer||job.decision.negotiation||['drop','negotiate','payoff','tease_unlock'].includes(job.decision.beat??'')||heat>=2);
}
async function writerCall(engine:Engine,job:Job,call:ModelCall,messages:unknown,controller:AbortController):Promise<{result:any;call:ModelCall}> {
  const main=engine.provider(),backup=main.fallback;
  const useGrok=isMoneyOrHotTurn(engine,job)&&!!backup?.enabled&&!!backup.providerOnly?.length&&/^x-ai\/grok/i.test(backup.model)&&main.model!==backup.model&&main.providerOnly.includes('fireworks');
  if(useGrok){
    call.model=backup!.model;
    try{return {result:await modelCall(engine,job,call,backup!,messages,WRITER_FORMAT,MAX_COMPLETION_TOKENS,controller),call};}
    catch(grokErr){
      if(controller.signal.aborted||!engine.current(job)||!UNAVAILABLE.test((grokErr as Error).message))throw grokErr;
      const next:ModelCall={role:'replier',model:main.model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(next);
      engine.store.audit('writer_money_fallback',{jobId:job.id,from:backup!.model,to:main.model,reason:(grokErr as Error).message},engine.conversation(job.conversationId).creatorId);
      return {result:await modelCall(engine,job,next,main,messages,WRITER_FORMAT,MAX_COMPLETION_TOKENS,controller),call:next};
    }
  }
  try{return {result:await modelCall(engine,job,call,main,messages,WRITER_FORMAT,MAX_COMPLETION_TOKENS,controller),call};}
  catch(first){
    let error=first;
    // A slow host: the writer alone tries the next host on the route once, keeping the Brain's read (QA 2026-10-13: 6 writer timeouts
    // each restarted the whole reply, Brain included, about 2 minutes more for the fan). The first host is the one that timed out.
    const main=engine.provider();
    if(/timed out/.test((first as Error).message)&&main.providerOnly.length>1&&!controller.signal.aborted&&engine.current(job)){
      const route=[...main.providerOnly.slice(1),main.providerOnly[0]];
      const next:ModelCall={role:'replier',model:main.model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(next);
      engine.store.audit('writer_next_host',{jobId:job.id,from:main.providerOnly[0],to:route[0]},engine.conversation(job.conversationId).creatorId);
      try{return {result:await modelCall(engine,job,next,{...main,providerOnly:route},messages,WRITER_FORMAT,MAX_COMPLETION_TOKENS,controller),call:next};}
      catch(second){error=second;}
    }
    const backup=engine.provider().fallback;
    if(!backup?.enabled||!backup.providerOnly.length||controller.signal.aborted||!engine.current(job)||!UNAVAILABLE.test((error as Error).message))throw error;
    const next:ModelCall={role:'replier',model:backup.model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(next);
    engine.store.audit('writer_fallback',{jobId:job.id,from:call.model,to:backup.model,reason:(error as Error).message},engine.conversation(job.conversationId).creatorId);
    return {result:await modelCall(engine,job,next,backup,messages,WRITER_FORMAT,MAX_COMPLETION_TOKENS,controller),call:next};
  }
}

/** Two event keys name the same thing when every word of the shorter is in the longer ("event:class", "event:class-in-the-morning"). */
export function sameEvent(a:string,b:string){
  const words=(k:string)=>k.replace(/^event:/,'').split('-').filter(w=>w.length>2&&!['the','and','for','with','his','her','this','that','next'].includes(w));
  const [x,y]=[words(a),words(b)].sort((p,q)=>p.length-q.length);return x.length>0&&x.every(w=>y.includes(w));
}
function applyEvaluation(engine:Engine,job:Job,evaluation:BrainEvaluation){
  if(!engine.current(job))throw new Error('Context changed after Brain evaluation');
  const conv=engine.conversation(job.conversationId),message=engine.store.get<Message>('message',evaluation.messageId)!;
  if(message.conversationId!==conv.id)throw new Error('Brain account mismatch');
  if(!message.brain){
    normalizeState(conv.state,id=>engine.store.get<Message>('message',id));
    const config=effectiveConfig(engine.creatorFor(conv).config,conv.fan.lists);
    // Haggling over a waiting PPV is neither a no nor money trouble on its own (Selling → Negotiation).
    const output=withVulnerability(declineSignal(haggleSignal(evaluation.output,message.content,conv.state,config),message.content,conv.state),message.content);evaluation={...evaluation,output};
    onSignal(conv.state,output,{hotTurns:pacing(config).hotTurns,nudgeTurns:nudgeTurns(config.aggroMult),applyEngagement:!message.signalApplied,now:engine.now()});
    conv.state.fanProfile=updateProfile(conv.state.fanProfile,message.content,output,conv.state.sessionId,{haggle:isHaggle(message.content,conv.state)});
    message.brain=evaluation;message.pendingBrain=undefined;message.signalApplied=true;message.signalSource=`brain_${evaluation.source}`;message.resolvedEngagement=output.engagement;
    conv.state.signalMode='two_layer';conv.state.brain=output;conv.state.brainMessageId=message.id;
    conv.revision++;job.conversationRevision=conv.revision;
    const today=fanToday(conv.fan.timezone,engine.now()).date,known=engine.store.all<MemoryFact>('memory',conv.creatorId).filter(m=>m.conversationId===conv.id&&m.kind==='event');
    // One event once (QA 6 re-run 2026-10-13: "class" and "class in the morning" were saved as two): a new one whose words are all
    // in a known one (or the other way round) on the same day is the same event.
    const events:MemoryFact[]=[];
    for(const e of output.lifeEvents??[]){
      const key=`event:${e.what.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,60)}`,dueOn=resolveWhen(e.when,today);
      if(key.length<=6||[...known,...events].some(k=>k.key===key||sameEvent(k.key,key)&&(!k.dueOn||!dueOn||k.dueOn===dueOn)))continue;
      events.push({id:randomUUID(),conversationId:conv.id,key,value:e.when?`${e.what} (${e.when})`:e.what,sourceMessageIds:[e.messageId],provenance:'model_suggestion',accepted:true,updatedAt:engine.now(),kind:'event',dueOn});
    }
    const known2=engine.store.all<MemoryFact>('memory',conv.creatorId).filter(f=>f.conversationId===conv.id),cfg2=engine.creatorFor(conv).config;
    const facts:MemoryFact[]=output.memorySuggestions.filter(sg=>!known2.some(f=>f.key===sg.key&&f.value===sg.value)).map(sg=>{const auto=autoRemember(cfg2,sg,known2);
      return {id:randomUUID(),conversationId:conv.id,...sg,provenance:auto?'auto_basic' as const:'model_suggestion' as const,accepted:auto,...(auto&&careFact(sg)?{care:true}:{}),updatedAt:engine.now()};});
    // He laughed at her last line: an inside joke worth bringing back (kept short, at most 12 of them).
    const herLast=engine.messages(conv.id).filter(m=>m.role==='ai'&&m.at<message.at).at(-1),jokes=known2.filter(f=>f.kind==='joke');
    if(herLast&&JOKING.test(message.content)&&message.content.split(/\s+/).length<=8&&herLast.content.length<=120&&!jokes.some(j=>j.value===herLast.content)&&jokes.length<12)
      facts.push({id:randomUUID(),conversationId:conv.id,key:`joke:${jokes.length+1}`,value:herLast.content,sourceMessageIds:[message.id],provenance:'auto_basic',accepted:true,updatedAt:engine.now(),kind:'joke'});
    // Zero-guess stated income tier from accepted stated age / job facts only (never invent/guess).
    const acceptedFacts=[...known2.filter(f=>f.accepted),...facts.filter(f=>f.accepted)];
    const ageFact=acceptedFacts.find(f=>/^(?:age|his age|noted: age)$/i.test(f.key));
    const parsedAge=ageFact?parseInt(ageFact.value.match(/\b(\d{2})\b/)?.[1]??'',10):NaN;
    const statedAge=Number.isFinite(parsedAge)&&parsedAge>=18&&parsedAge<=99?parsedAge:undefined;
    const statedJob=acceptedFacts.filter(f=>/^(?:job|work|occupation|profession|his work|noted: workplace)$/i.test(f.key)).map(f=>f.value).join(' ');
    const vuln=output.vulnerability??conv.state.vulnerability;
    const budgetJob=/\b(student|college|uni|university|part[- ]?time|cashier|retail|intern|fast food|barista)\b/i.test(statedJob);
    const excludeHigh=budgetJob||/\b(broke|unemployed)\b/i.test(statedJob);
    const highJob=/\b(owner|founder|ceo|director|doctor|surgeon|lawyer|attorney|contractor|company|business|investor|executive|president|partner|vp|vice president)\b/i.test(statedJob);
    if(((statedAge!==undefined&&statedAge>=38)||highJob)&&vuln!=='financial'&&!excludeHigh)(conv.fan as any).statedIncomeTier='high';
    else if((statedAge!==undefined&&statedAge>=18&&statedAge<=22)||budgetJob)(conv.fan as any).statedIncomeTier='budget';
    engine.store.transaction(()=>{for(const ev of events)engine.store.put('memory',ev.id,ev,conv.creatorId);for(const f of facts){engine.store.put('memory',f.id,f,conv.creatorId);if(f.accepted)engine.store.audit('memory_auto_remembered',{conversationId:conv.id,factId:f.id,key:f.key,care:!!f.care},conv.creatorId);}engine.store.put('message',message.id,message,conv.creatorId);engine.store.put('conversation',conv.id,conv,conv.creatorId);engine.store.audit('brain_signal_applied',{conversationId:conv.id,messageId:message.id,intent:output.intent,engagement:output.engagement,offerInterest:output.offerInterest,certainty:output.certainty,evidenceIds:output.evidence.map(e=>e.messageId),source:evaluation.source},conv.creatorId);});
    // His tier or style may have changed: the Stacked list follows (owner choice: auto-add; app.ts).
    engine.afterFanRead?.(conv.id);
  }else if(conv.state.brainMessageId!==message.id){throw new Error('Stored Brain signal no longer matches current conversation context');}
  job.brain=message.brain;job.decision=engine.decision(conv.id,job.manualScriptId);save(engine,job);
}

/** Writes the reply with this fan's prompt versions (a tried version reaches a stable share of fans) and records which ones. */
/** PKG5 1130: who the reply is for, while it is written: his bucket for prompt trials, and whether the workspace's prompt edits
 *  are this model's (prompts.ts ownsPrompts). */
export const replyContext=(engine:Engine,conv:{creatorId:string;fan:{name:string;nickname?:string};platform?:{fanUserId?:string}})=>({seed:fanSeed(conv as never),used:new Set<string>(),ownPrompts:ownsPrompts(engine.store,conv.creatorId)});
export async function generatePipeline(engine:Engine,job:Job){
  const conv=engine.conversation(job.conversationId),fan=replyContext(engine,conv);
  try{return await replyFan.run(fan,()=>generateReply(engine,job));}
  finally{if(fan.used.size){job.variants=[...fan.used];const saved=engine.store.get<Job>('job',job.id);if(saved){saved.variants=[...fan.used];engine.store.put('job',saved.id,saved,conv.creatorId);}}}
}
async function generateReply(engine:Engine,job:Job){
  if(engine.store.get<Job>('job',job.id)?.status!=='pending')return;
  if(holdForFanCap(engine,job))return;// PKG3 1130: per-fan safety cap (server/fan-cap.ts)
  const creatorId=engine.conversation(job.conversationId).creatorId,controller=new AbortController();
  // Her second thought as she wrote it with her reply: kept before the Brain reading refreshes the decision.
  const addonText=job.kind==='addon'?job.decision.addonText?.trim():undefined;
  if(!engine.current(job)){job.status='cancelled';for(const call of job.calls??[])if(!call.attempts)call.cost=0;save(engine,job);return;}
  // Background AI (check-ins, pings; owner 2026-10-11): never for a dormant fan, and only while today's background share lasts.
  const blocked=jobLane(job)==='background'?engine.backgroundBlocked(job.conversationId,job.cost):undefined;
  if(blocked){job.status='cancelled';job.error=`Check-in skipped: ${blocked}`;for(const call of job.calls??[])if(!call.attempts)call.cost=0;save(engine,job);engine.store.audit('background_ai_skipped',{jobId:job.id,kind:job.kind,reason:blocked},creatorId);return;}
  job.status='generating';engine.controllers.set(job.id,controller);save(engine,job);
  try{
    const ctx=brainContext(engine,job.conversationId),latest=ctx.included.filter(m=>m.role==='fan').at(-1)!;
    // A validated evaluation kept from a cancelled job (pendingBrain) is reused, never re-billed; it is applied exactly once below.
    let evaluation=latest.brain??latest.pendingBrain;
    if(evaluation)validateBrain(evaluation.output,ctx.included);
    else{
      const cfg={...DEFAULT_BRAIN,...engine.provider().brain};
      const call=job.calls?.find(c=>c.role==='brain');
      let output:BrainOutput,fallback=false;
      if(job.source==='replay')output=replayBrain(ctx.included);
      else try{
        try{output=readBrain(await modelCall(engine,job,call!,cfg,ctx.messages,BRAIN_FORMAT,BRAIN_MAX_TOKENS,controller),ctx.included);}
        catch(firstError){
          let first=firstError,read:BrainOutput|undefined;
          // One host answered but its reading is unusable (empty, cut off, not JSON, wrong shape): the same model on the next host
          // reads his turn once (ROUND2 1129: this went straight to the keyword reader, which never sells). Hosts are told apart by
          // the name the router reports; when it reports none, the route is rotated. At most one next-host call.
          if(first instanceof BrainError&&UNUSABLE_READING.has(first.problem)&&cfg.providerOnly.length>1&&engine.current(job)&&!controller.signal.aborted){
            call!.error=`unusable reading (${first.problem})`;save(engine,job);
            const slug=(x?:string)=>(x??'').toLowerCase().replace(/[^a-z0-9]/g,''),bad=slug(call!.provider),rest=cfg.providerOnly.filter(h=>slug(h)!==bad);
            const route=bad&&rest.length&&rest.length<cfg.providerOnly.length?rest:[...cfg.providerOnly.slice(1),cfg.providerOnly[0]];
            const again:ModelCall={role:'brain',model:cfg.model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(again);
            engine.store.audit('brain_next_host',{jobId:job.id,from:call!.provider??cfg.providerOnly[0],to:route[0],reason:first.problem},creatorId);
            try{read=readBrain(await modelCall(engine,job,again,{...cfg,providerOnly:route},ctx.messages,BRAIN_FORMAT,BRAIN_MAX_TOKENS,controller),ctx.included);}
            catch(second){first=second;if(second instanceof BrainError){again.error=`unusable reading (${second.problem})`;save(engine,job);}}
          }
          if(read)output=read;
          else{
          // The main route is down or slow: the backup route (another vendor, already set for the writer) reads his turn before the
          // keyword reader stands in (QA 2026-10-12: a fallback missed "send me something" and she answered an old compliment).
          // ROUND2 1129: also when every main host gave an unusable reading.
          const backup=engine.provider().fallback;
          const unusable=first instanceof BrainError&&UNUSABLE_READING.has(first.problem);
          if(!backup?.enabled||!backup.providerOnly.length||!engine.current(job)||(controller.signal.aborted&&controller.signal.reason!=='timeout')||!(UNAVAILABLE.test((first as Error).message)||unusable))throw first;
          const next:ModelCall={role:'brain',model:backup.model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(next);
          engine.store.audit('brain_backup',{jobId:job.id,from:cfg.model,to:backup.model,reason:(first as Error).message.slice(0,120)},creatorId);
          output=readBrain(await modelCall(engine,job,next,{...cfg,model:backup.model,providerOnly:backup.providerOnly,inputPrice:backup.inputPrice,outputPrice:backup.outputPrice},ctx.messages,BRAIN_FORMAT,BRAIN_MAX_TOKENS,controller),ctx.included);
          }
        }
      }
      catch(error){
        // A slow or failing Brain never costs the fan a reply: the keyword reader stands in, marked uncertain (nothing is sold on it).
        if(!engine.current(job)||(controller.signal.aborted&&controller.signal.reason!=='timeout'))throw error;
        const read=replayBrain(ctx.included);output={...read,certainty:'uncertain',offerInterest:read.offerInterest==='ready'?'unknown':read.offerInterest};fallback=true;
        engine.store.audit('brain_fallback',{jobId:job.id,error:(error as Error).message.slice(0,120)},creatorId);
      }
      evaluation={output,messageId:latest.id,source:job.source==='replay'||fallback?'replay':'model',model:job.source==='replay'||fallback?'fixture-evaluator':(job.calls??[]).filter(c=>c.role==='brain'&&!c.error).at(-1)?.model??cfg.model,provider:(job.calls??[]).filter(c=>c.role==='brain'&&!c.error).at(-1)?.provider??call?.provider,at:engine.now(),includedMessageIds:ctx.included.map(m=>m.id)};
    }
    if(controller.signal.aborted||!engine.current(job)){
      const stored=engine.store.get<Message>('message',latest.id);
      if(stored&&!stored.brain&&!stored.pendingBrain&&evaluation.source==='model'&&engine.messages(job.conversationId).filter(m=>m.role==='fan').at(-1)?.id===latest.id){stored.pendingBrain=evaluation;engine.store.put('message',stored.id,stored,creatorId);}
      throw new Error('Context changed after Brain evaluation');
    }
    applyEvaluation(engine,job,evaluation);
    if(job.kind==='thanks'){
      // Her thank-you right after an unlock or a tip (owner 2026-10-11): she reacts to it; no new offer in the same breath.
      const d=job.decision,thanks=d.thanks??{};
      if(d.handoff){job.status='cancelled';job.error='A thank-you does not fit right now';save(engine,job);return;}
      const {offer,script,template,displacedScriptId,upcoming,voiceNote,vipMention,blocked,windDown,...rest}=d;
      job.decision={...rest,beat:'payoff',thanks,reasons:[...d.reasons,thanks.tip?`He tipped $${thanks.tip}: she thanks him right away (no offer)`:'He just unlocked it: she thanks him right away, reacting to what he opened (no offer)']};
    }
    if(job.kind==='addon'){
      // A second thought (the Director, after her reply): one more bubble continuing what she just said; nothing new is offered.
      const d=job.decision;
      if(d.handoff||d.blocked||['backoff','paused','outside_mode'].includes(d.stage)){job.status='cancelled';job.error='A second thought does not fit right now';save(engine,job);return;}
      const {offer,script,template,displacedScriptId,upcoming,voiceNote,vipMention,thanks,windDown,...rest}=d;
      job.decision={...rest,addon:true,reasons:[...d.reasons,'A second thought: she adds to what she just said before he answers (her chats: about a quarter of her replies, ~15 s later)']};save(engine,job);
    }
    if(job.kind==='checkin'||job.kind==='ping'){
      const d=job.decision,ping=job.kind==='ping';
      if(d.handoff||d.blocked||['backoff','paused','outside_mode'].includes(d.stage)){job.status='cancelled';job.error='A check-in does not fit right now';save(engine,job);return;}
      // A time waster gets no "u there?" and no check-ins (owner rule 2026-10-11: she does not chat for free).
      const conv=engine.conversation(job.conversationId);
      if(readFan(normalizeState(structuredClone(conv.state)),conv.fan,effectiveConfig(engine.creatorFor(conv).config,conv.fan.lists)).tier==='timewaster'){job.status='cancelled';job.error='Time waster: no follow-ups';save(engine,job);return;}
      const {offer,script,template,displacedScriptId,upcoming,voiceNote,vipMention,...rest}=d;
      job.decision={...rest,beat:'checkin',checkIn:true,...(ping?{ping:true}:{}),...(job.checkBack?{checkBack:job.checkBack}:{}),...(job.promised?{promised:job.promised}:{}),heatCeiling:Math.min(d.heatCeiling??2,2),reasons:[...d.reasons,ping?'"u there?" a few minutes after her question: no selling':'Check-in after he went quiet: no selling, no attachment']};save(engine,job);
    }
    if(job.decision.blocked){job.status='cancelled';job.error=job.decision.blocked;engine.store.audit('generation_blocked',{jobId:job.id,reason:job.decision.blocked},creatorId);return;}
    if(job.decision.handoff){
      const conv=engine.conversation(job.conversationId);conv.takeover=true;conv.controlEpoch++;conv.revision++;engine.store.put('conversation',conv.id,conv,creatorId);
      if(job.decision.notify)engine.notify(conv,job.decision.notify,job.id);
      job.status='needs_review';job.error=job.decision.handoff;engine.store.audit('brain_handoff',{jobId:job.id,conversationId:conv.id,reason:evaluation.output.humanReview},creatorId);return;
    }
    job.phase='replier';save(engine,job);
    const conv=engine.conversation(job.conversationId),creator=engine.creatorFor(conv);
    if(job.decision.template&&!job.decision.template.aiMode){job.replySource='fixed';job.content=interpolate(job.decision.template.message,conv.fan,engine.store.get<{defaultNickname:string}>('meta','preferences')?.defaultNickname);}
    else if(job.source==='replay'){
      job.replySource='replay';const pool=selectExamples(job.decision,evaluation.output.intent),example=pool[conv.state.turns%Math.max(1,pool.length)];
      job.content=`Replay turn ${conv.state.turns}: ${job.decision.offer?'selected '+job.decision.offer.media.map(m=>m.name??m.id).join(', '):example?.reply??'Continue the current topic.'}`;
    }else{
      // One bounded regeneration when a draft fails a guard; the reason is fed back so the second draft differs.
      // A draft that only repeats itself gets one more try, so a repetitive stretch never leaves the fan without a reply.
      // Her emoji rate from her real chats when they are imported (the budget otherwise reads her voice lines).
      const habits=textingProfile(engine.store,creatorId,creator.config.voiceExamples),voiceProfile=herStyle(engine.store,creatorId,creator.config.voiceExamples);
      const ctx=engine.context(conv,creator,job.decision,evaluation.output),profile=habits.lines>=50&&habits.emojiShare!==undefined?{...voiceProfile,lines:Math.max(voiceProfile.lines,5),emojiShare:Math.min(voiceProfile.lines>=5?voiceProfile.emojiShare:1,habits.emojiShare)}:voiceProfile;
      const recentHer=engine.messages(conv.id).filter(m=>m.role==='ai').slice(-6).map(m=>m.content);
      if('moment' in ctx&&ctx.moment)job.voiceMoment=(ctx.moment as VoiceCategory[])[0];
      if('voiceLines' in ctx)job.voiceLines=(ctx.voiceLines as string[]|undefined)?.slice(0,12);
      if('lifeShown' in ctx)job.lifeShown=(ctx.lifeShown as string[]|undefined)?.slice(0,8);
      if('movesShown' in ctx)job.movesShown=ctx.movesShown as number|undefined;
      {const plan=softRules(engine.messages(conv.id),job.decision,softContext(engine,job,creatorId)).talk;job.talkMove=plan?.move;job.talkCallback=plan?.callback;job.talkTopic=plan?.topic;job.talkTopicKind=plan?.topicKind;job.lifeItem=plan?.lifeItem;job.talkLine=plan?.line;job.talkTactic=plan?.tactic;job.talkShape=plan?.move?{ask:plan.ask,bubbles:plan.bubbles,enforceAsk:!!plan.enforce?.ask,enforceBubbles:!!plan.enforce?.bubbles}:undefined;}
      let messages=ctx.messages as {role:string;content:string}[],problem:string|undefined,call=job.calls!.find(c=>c.role==='replier')!,voiceHint='',firstPass:{content:string;source:Job['replySource'];diagnostics:Job['responseDiagnostics'];afterthought?:string}|undefined;
      // The voice check's call also checks grounding (flag audit 2026-10-12): it runs with her voice lines.
      const voiceOn=creator.config.voiceCheck!==false&&(job.voiceLines?.length??0)>=VOICE_CHECK_MIN_LINES,checkVoice=voiceOn,fanText=engine.store.get<Message>('message',evaluation.messageId)?.content??'';
      // The plan says ask (rapport): every rewrite is reminded, and a draft that would go out flat gets a third try (QA 2026-10-13).
      const mustAsk=!!softRules(engine.messages(conv.id),job.decision,softContext(engine,job,creatorId)).mustAsk;let askAgain=false;
      // A second thought she wrote with her reply (owner 2026-10-13: the AI decides when, not a dice roll): it goes through every
      // check and the grounding check; any problem and she simply adds nothing (it is never rewritten).
      const prewritten=addonText;
      if(prewritten){
        // A question in it means the writer broke its rule: dropped whole (test round 2026-10-13: cutting the question out of "so wat
        // game u playing lately? i been on gta" left "i been on gta", a random topic). A filler of 1–2 words adds nothing ("sleep
        // well"). Then the echo opener goes and the checks run.
        const locked=thoughtWorthSending(prewritten);
        if(!locked){job.status='cancelled';job.error='Nothing to add: her second thought had a question or added nothing';save(engine,job);return;}
        job.content=locked;job.replySource='model';
        let issue=draftProblem(engine,job,conv.id,creatorId,profile);
        if(!issue&&voiceOn){const off=await voiceCheck(engine,job,fanText,controller,voiceOn);if(off)issue=`voice or grounding: ${off}`;}
        if(issue){job.status='cancelled';job.error=`Nothing to add: her second thought failed a check (${issue})`;engine.store.audit('second_thought_dropped',{jobId:job.id,reason:issue},creatorId);save(engine,job);return;}
      }
      for(let attempt=0;attempt<3&&!prewritten;attempt++){
        if(attempt===2&&!REPEAT_PROBLEMS.includes(problem??'')&&!askAgain)break;
        if(attempt>0){
          call={role:'replier',model:engine.provider().model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(call);
          const repeat=problem?rewordHint(problem):'';
          messages=[...messages,{role:'system',content:problem==='Malformed reply'
            ?'Your previous reply was not valid JSON. Return JSON {"bubbles":["..."]} only, following every rule above.'
            :`Your previous draft was rejected (${problem}): ${JSON.stringify(job.content.slice(0,400))}.${repeat}${problem===VOICE_MISS&&voiceHint?` To sound like her: ${voiceHint}.`:''}${mustAsk&&problem!=='Leaves him nothing to answer'?' Still end on one new, easy question about him that follows from what he said.':''} Write a different reply with new wording that follows every rule above.`}];
        }
        const written=await writerCall(engine,job,call,messages,controller);call=written.call;const result=written.result;
        let parsed:ReturnType<typeof readModelReply>;
        try{parsed=readModelReply(result);}
        catch(error){
          // A malformed first draft (not a refusal or a cut-off) is regenerated once, like a guard failure (live benchmark s15).
          if(!(error instanceof ModelReplyError)||!MALFORMED.includes(error.diagnostics.problem??'')||attempt>=2)throw error;
          job.responseDiagnostics=error.diagnostics;problem='Malformed reply';engine.store.audit('writer_draft_rejected',{jobId:job.id,attempt,reason:problem},creatorId);continue;
        }
        job.content=applyStyle(parsed.reply,profile,recentHer);job.replySource='model';job.responseDiagnostics=parsed.diagnostics;job.clearedChecks=undefined;job.afterthought=parsed.afterthought&&thoughtWorthSending(parsed.afterthought)?parsed.afterthought:undefined;// FIX1202 C-CB02
        if(!engine.current(job)||controller.signal.aborted)throw new Error('Context changed while writing the reply');
        problem=await judgedProblem(engine,job,conv.id,creatorId,profile,controller);
        // A repeated, copied or greeting bubble is dropped rather than costing the fan a reply.
        if(problem&&BUBBLE_PROBLEMS.includes(problem)){
          const fixed=repairDraft(job.content,{ownRecent:engine.messages(conv.id),creatorRecent:[],ceiling:job.decision.heatCeiling??3,profile,cleared:job.clearedChecks,attached:!!job.decision.offer?.media.length,sentBefore:(engine.conversation(job.conversationId).state.offers??[]).some(o=>o.sessionId===engine.conversation(job.conversationId).state.sessionId),voice:creator.config.voiceExamples});
          if(fixed){engine.store.audit('writer_draft_repaired',{jobId:job.id,reason:problem},creatorId);job.content=fixed;problem=draftProblem(engine,job,conv.id,creatorId,profile);}
        }
        // Soft style rules: trim first; a second miss is let through, never at the cost of a reply.
        if(problem&&SOFT_PROBLEMS.includes(problem)){
          const fixed=softRepair(job.content,softRules(engine.messages(conv.id),job.decision,softContext(engine,job,creatorId)));
          if(fixed!==job.content){job.content=fixed;engine.store.audit('writer_draft_trimmed',{jobId:job.id,reason:problem},creatorId);problem=draftProblem(engine,job,conv.id,creatorId,profile);}
          // Waived on this draft: recorded on it, so the last check before sending does not throw it back (test round 2026-10-13).
          // The plan says ask and the draft has no question, or its question is what breaks the rule: one more rewrite first.
          askAgain=!!problem&&mustAsk&&attempt===1&&(problem==='Leaves him nothing to answer'||splitBubbles(job.content).some(asksSomething));
          // Parroting his own message back is never waived (auto-fan QA 2026-10-13: a reply that was word for word his message went out).
          if(problem&&SOFT_PROBLEMS.includes(problem)&&attempt>=1&&!askAgain&&!NEVER_WAIVE.includes(problem)){engine.store.audit('writer_soft_rule_waived',{jobId:job.id,reason:problem},creatorId);job.clearedChecks=[...(job.clearedChecks??[]),problem];problem=undefined;}
        }
        // Voice check on the first draft that passes everything: a miss gets one rewrite (never checked again).
        if(!problem&&attempt===0&&checkVoice){const off=await voiceCheck(engine,job,fanText,controller,voiceOn);if(off){firstPass={afterthought:job.afterthought,content:job.content,source:job.replySource,diagnostics:job.responseDiagnostics};problem=VOICE_MISS;voiceHint=off;}}
        if(!problem)break;
        engine.store.audit('writer_draft_rejected',{jobId:job.id,attempt,reason:problem},creatorId);
      }
      // The voice check never costs him a reply: if its rewrite fails a guard, the first draft (which passed them all) goes out.
      if(problem&&firstPass){
        engine.store.audit('voice_check_kept_first',{jobId:job.id,reason:problem},creatorId);
        job.content=firstPass.content;job.afterthought=firstPass.afterthought;job.replySource=firstPass.source;job.responseDiagnostics=firstPass.diagnostics;job.voiceCheck='skipped';problem=undefined;
      }
      // Never leave the fan without a reply: when every caption for a drop fails the item checks, she answers normally and
      // the drop moves to his next message (the policy offers it again there; nothing is recorded as sent).
      if(problem&&job.decision.offer&&DROP_PROBLEMS.includes(problem)){
        engine.store.audit('drop_deferred',{jobId:job.id,reason:problem},creatorId);
        const {offer,script,template,displacedScriptId,freebie,...rest}=job.decision;
        // She builds toward it (flag 55, 2026-10-12): without it the writer heard "nothing is lined up" and turned him down ("thats a
        // reward for when u earn it… maybe later") on the very message the PPV was due.
        job.decision={...rest,stage:rest.stage==='offer'?'offer_ready':rest.stage,beat:'build',upcoming:{media:offer.media,...(template?.name?{stepName:template.name}:{})},reasons:[...rest.reasons,`Drop moved to the next message: every caption failed "${problem}"; she builds toward it`]};
        call={role:'replier',model:engine.provider().model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(call);
        const written=await writerCall(engine,job,call,engine.context(conv,creator,job.decision,evaluation.output).messages as {role:string;content:string}[],controller);call=written.call;
        const parsed=readModelReply(written.result);
        job.content=softRepair(applyStyle(parsed.reply,profile,recentHer),softRules(engine.messages(conv.id),job.decision,softContext(engine,job,creatorId)));job.replySource='model';job.responseDiagnostics=parsed.diagnostics;
        if(!engine.current(job)||controller.signal.aborted)throw new Error('Context changed while writing the reply');
        problem=draftProblem(engine,job,conv.id,creatorId,profile,{soft:false});
        if(problem&&BUBBLE_PROBLEMS.includes(problem)){
          const fixed=repairDraft(job.content,{ownRecent:engine.messages(conv.id),creatorRecent:[],ceiling:job.decision.heatCeiling??3,profile,attached:false,voice:creator.config.voiceExamples});
          if(fixed){job.content=fixed;problem=draftProblem(engine,job,conv.id,creatorId,profile,{soft:false});}
        }
      }
      // A reply always goes out (architecture: one path for every failed check). 1) Cut what failed and keep the rest. 2) One safe
      // rewrite: a short bubble that answers him. 3) Only then a person: the reply waits for review and the team is told; never a
      // silent miss. Safety concerns and her sensitive phrases always go to a person.
      if(problem&&!NEEDS_PERSON.test(problem)&&engine.current(job)&&!controller.signal.aborted){
        const parroting=(text:string)=>{const soft=softRules(engine.messages(conv.id),job.decision,softContext(engine,job,creatorId));return !!soft.fanTurn&&splitBubbles(text).some(b=>b.split(/(?<=[?!.])\s+/).some(x=>parrots(x,soft.fanTurn!)||echoes(x,soft.fanTurn!)));};
        const check=(text:string)=>{const was=job.content;job.content=text;const p=draftProblem(engine,job,conv.id,creatorId,profile,{soft:false});job.content=was;return p??(parroting(text)?'Repeats his message back':undefined);};
        const kept=salvageDraft(job.content,check);
        if(kept){engine.store.audit('reply_salvaged',{jobId:job.id,reason:problem},creatorId);job.afterthought=undefined;job.content=kept;problem=undefined;}
        else{
          call={role:'replier',model:engine.provider().model,attempts:0,inputTokens:0,outputTokens:0,cost:0,costStatus:'reserved',startedAt:0};job.calls!.push(call);
          try{
            const written=await writerCall(engine,job,call,[...(ctx.messages as {role:string;content:string}[]),{role:'system',content:SAFE_REWRITE(problem)}],controller);call=written.call;
            const parsed=readModelReply(written.result),safe=applyStyle(parsed.reply,profile,recentHer);
            job.clearedChecks=undefined;
            if(!check(safe)){engine.store.audit('reply_safe_rewrite',{jobId:job.id,reason:problem},creatorId);job.afterthought=undefined;job.content=safe;job.replySource='model';job.responseDiagnostics=parsed.diagnostics;problem=undefined;}
          }catch(error){if(controller.signal.aborted||!engine.current(job))throw error;}
        }
        if(problem){
          // A person writes this one: the draft waits for review and the team gets a notice (Engine activity and Notifications).
          job.status='needs_review';job.phase='complete';job.error=`Could not write a reply that passes every check (${problem}); please write or approve it`;
          engine.notify(conv,{type:'reply_review',reason:`No safe reply for his last message (${problem})`},job.id);
          engine.store.audit('reply_needs_person',{jobId:job.id,reason:problem},creatorId);
          engine.store.put('context',job.id,{includedMessageIds:ctx.includedMessageIds,memoryIds:ctx.memoryIds,exampleIds:[],brainMessageId:evaluation.messageId,model:call.model,provider:call.provider},creatorId);
          save(engine,job);return;
        }
      }
      engine.store.put('context',job.id,{includedMessageIds:ctx.includedMessageIds,memoryIds:ctx.memoryIds,exampleIds:selectExamples(job.decision,evaluation.output.intent).map(e=>e.id),brainMessageId:evaluation.messageId,model:call.model,provider:call.provider},creatorId);
      if(problem)throw new Error(problem);
    }
    if(!engine.current(job)||controller.signal.aborted)throw new Error('Context changed while writing the reply');
    // Her texting habits (server/texting.ts) on a model reply: never on a voice note or a negotiation line; the PPV caption
    // bubble stays as written. The guards then check the result; if it fails, the clean draft goes out.
    // A bubble that only repeats his last message word for word goes (full-PPV run: "magical id say yes" echoed back as her
    // first bubble); she keeps the rest of her reply.
    if(job.replySource==='model'){
      const fan=engine.messages(conv.id).filter(m=>m.role==='fan').at(-1)?.content??'',kept=dropEcho(splitBubbles(job.content),fan);
      if(kept.join('\n\n')!==job.content)job.content=kept.join('\n\n');
    }
    // The plan's shape, kept by code (no rewrite): no question when it said none, and not many more bubbles than she sends.
    if(job.replySource==='model'&&job.talkShape&&!job.decision.offer){
      const shaped=keepShape(splitBubbles(job.content),job.talkShape);
      if(shaped.join('\n\n')!==job.content){const clean=job.content;job.content=shaped.join('\n\n');if(draftProblem(engine,job,conv.id,creatorId,herStyle(engine.store,creatorId,creator.config.voiceExamples),{soft:false}))job.content=clean;}
    }
    if(job.replySource==='model'&&!job.decision.voiceNote&&!job.decision.negotiation){
      // A second thought she did not have (the writer found nothing natural to add): she stays quiet.
      if(job.kind==='addon'&&/^\W*nothing\W*$/i.test(job.content.trim())){job.status='cancelled';job.error='Nothing to add: she said it all';save(engine,job);return;}
      // A second thought keeps its locked shape in code (owner QA 2026-10-12: three bubbles, a second question while hers was open,
      // a new topic): its first bubble only, no question in it; nothing left that reads as a thought means she adds nothing.
      if(job.kind==='addon'){
        // Never a reply to herself (owner flag 60: "i feel u, i gave up after like 20 mins"): an echo-reaction opener goes.
        const thought=lockThought(job.content);
        if(!thought){job.status='cancelled';job.error='Nothing to add: her second thought was only a question';save(engine,job);return;}
        // Outside sexting it never brings up her pics or videos (owner flag: "dont mention the videos"); staying on the subject is the
        // writer's rule (a word-overlap check would also cut liked ones, "she just knocked over my water glass 😒" about her cat).
        const drift=offSubjectThought(thought,engine.messages(conv.id),conv.state.brain?.heat??0);
        if(drift){job.status='cancelled';job.error=`Nothing to add: ${drift}`;engine.store.audit('second_thought_dropped',{jobId:job.id,reason:drift},creatorId);save(engine,job);return;}
        job.content=thought;
      }
      const human=humanize(splitBubbles(job.content),textingProfile(engine.store,creatorId,creator.config.voiceExamples),{seed:job.id,typos:engine.messages(conv.id).filter(m=>m.role==='ai').length<3?'off':creator.config.texting?.typos??'off',protectLast:!!job.decision.offer,names:[conv.fan.nickname,conv.fan.name,creator.config.creatorName,creator.name].filter((x):x is string=>!!x),maxBubbles:job.decision.addon?1:job.decision.checkIn?2:job.decision.offer?.price?3:job.talkShape?.enforceBubbles?job.talkShape.bubbles:5});
      if(human.changed){const clean=job.content;job.content=human.bubbles.join('\n\n');if(draftProblem(engine,job,conv.id,creatorId,herStyle(engine.store,creatorId,creator.config.voiceExamples),{soft:false})){job.content=clean;}else job.cleanContent=clean;}
    }
    // A vault file name never reaches a fan, whatever path wrote the reply (test round 2026-10-13).
    if(job.replySource==='model'){const clean=stripFileNames(job.content,engine.catalogFor(conv).map(m=>m.name??''));if(clean&&clean!==job.content){engine.store.audit('file_name_stripped',{jobId:job.id},creatorId);job.content=clean;}}
    const invalid=job.replySource==='fixed'?sharedProblem(engine,job):draftProblem(engine,job,conv.id,creatorId,herStyle(engine.store,creatorId,creator.config.voiceExamples),{soft:false});
    if(invalid==='Same message already sent to another fan'){engine.store.audit('writer_soft_rule_waived',{jobId:job.id,reason:invalid,at:'final'},creatorId);}
    else if(invalid)throw new Error(invalid.startsWith('Sensitive phrase:')?'Configured sensitive phrase requires review':invalid);
    job.status='ready';job.phase='complete';job.dueAt=Math.max(job.dueAt,engine.now()+(conv.playground?0:Math.max(0,replyDelay(creator.config,engine.now())-(job.settle?.ms??0))+busyDelay(engine,creator,conv,job)));
    // His facts were saved when his message was read (applyEvaluation): nothing more to store here.
    save(engine,job);
    // Auto mode sends without review. approve() stores the queued job; this copy follows it so the final save keeps it queued.
    if(conv.mode==='auto'&&!reviewOnly(job)){try{Object.assign(job,engine.approve(job.id));}catch(error){engine.store.audit('auto_send_held',{jobId:job.id,reason:(error as Error).message},creatorId);}}
  }catch(error){
    if(error instanceof ModelReplyError)job.responseDiagnostics=error.diagnostics;
    const saved=engine.store.get<Job>('job',job.id);
    job.status=saved?.status==='rejected'?'rejected':engine.current(job)&&(!controller.signal.aborted||controller.signal.reason==='timeout')?'failed':'cancelled';
    job.error=controller.signal.reason==='timeout'?'Model request timed out; upstream usage may be charged':controller.signal.aborted?'Canceled; upstream usage may be charged':(error as Error).message;
    // FIX1201b: a failed fan reply is written once more 90 s later (server/reply-retry.ts); the phones hear of it only if that fails too.
    // A booking that throws tells them now, as before.
    if(job.status==='failed'){let later=false;try{later=bookRetry(engine,job);}catch{/* told below */}
      if(!later)try{engine.onEvent?.({kind:'reply_failed',conversationId:job.conversationId});}catch{/* never blocks */}}
    engine.store.audit('pipeline_failed',{jobId:job.id,phase:job.phase,error:job.error,problem:error instanceof BrainError?error.problem:job.responseDiagnostics?.problem},creatorId);
  }finally{
    for(const call of job.calls??[])if(!call.attempts){call.cost=0;call.costStatus='estimated';}
    save(engine,job);engine.controllers.delete(job.id);
  }
}
