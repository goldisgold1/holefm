import type {BrainOutput} from '../shared/types.ts';
import {ENGINE_DEFAULTS,SERVICE_TYPES,STAGE_LABELS,type AIConfig,type Beat,type Conversation,type Creator,type Decision,type Engagement,type Media,type Message,type ProspectState,type Script,type ScriptProgress,type ServiceType,type Template} from '../shared/types.ts';
import {ABOUT_HER,contentWords,excludedContentTerms,hardLimitFromText,normalizeContentTerms,serviceFromText,vulnerabilityFromText} from './brain.ts';
import {applyEngagement,hasStepMedia,normalizeState,nudgeTurns,onFanMessage,onFanText,patience,pushesAt,reofferableMedia,scriptCursor,scriptRemaining} from './ledger.ts';
import {ABUSE,FREEBIE,PAYMENT_PROBLEM,REMORSE,SPAM} from './scenarios.ts';
import {itemWords} from '../shared/pairs.ts';
import {voiceLevelOf} from '../shared/types.ts';
import {fanSeed,flirtsNeeded,handoffDue,hoursLabel,notBuyingView,openerPlan,readFan,salesTries,STYLE_LABELS,TIER_LABELS,whalesOf} from './director.ts';

/**
 * Fan lists (owner request 2026-10-11, replacing decision D7): "Give a list its own mode or aggressiveness. Fans in it use
 * these instead of the page settings; everyone else is unaffected." A fan in several customized lists gets the list that
 * pushes hardest (ties: the fan's first list); a field the list leaves unset follows the page.
 */
export function storedListOverride(config:AIConfig,lists:string[]){
  const matches=lists.map(id=>[id,config.listOverrides?.[id]] as const).filter((m):m is readonly [string,NonNullable<AIConfig['listOverrides']>[string]]=>!!m[1]&&(m[1].chatStyle!==undefined||m[1].aggroMult!==undefined));
  return matches.reduce<(typeof matches)[number]|undefined>((best,m)=>!best||(m[1].aggroMult??config.aggroMult??1)>(best[1].aggroMult??config.aggroMult??1)?m:best,undefined);
}
export function effectiveConfig(config:AIConfig,lists:string[]):AIConfig {
  const o=storedListOverride(config,lists)?.[1];
  const base=o?{...config,...(o.chatStyle?{chatStyle:o.chatStyle}:{}),...(typeof o.aggroMult==='number'?{aggroMult:o.aggroMult}:{})}:config;
  return typeDials(config,lists,base);
}
/** PKG4 1130: dials per fan type. A list the team mapped to a type (Selling -> list types: whale, regular, gfe, transactional...) picks
 *  up the override stored under `type:<that type>`; any list override may also carry the extra selling dials (pacing, reply speed,
 *  second thoughts, question at the end). With none of these set the page config comes back untouched (the very same object). */
const EXTRA_DIALS=['pacing','replySpeed','texting','askEnd'] as const;
type Ov=Record<string,unknown>&{chatStyle?:AIConfig['chatStyle'];aggroMult?:number;pacing?:AIConfig['pacing'];replySpeed?:AIConfig['replySpeed'];texting?:AIConfig['texting'];askEnd?:number};
function typeDials(config:AIConfig,lists:string[],base:AIConfig):AIConfig {
  const lo=config.listOverrides as Record<string,Ov>|undefined;if(!lo)return base;
  const entries:{o:Ov;typed:boolean}[]=[];
  for(const id of lists){const own=lo[id];if(own&&EXTRA_DIALS.some(k=>own[k]!==undefined))entries.push({o:own,typed:false});
    const t=config.listTypes?.[id],typed=t?lo[`type:${t}`]:undefined;if(typed)entries.push({o:typed,typed:true});}
  if(!entries.length)return base;
  let out:AIConfig={...base};const set=new Set<string>();
  for(const {o,typed} of entries){
    if(typed&&o.chatStyle&&!set.has('chatStyle')&&base.chatStyle===config.chatStyle){out.chatStyle=o.chatStyle;set.add('chatStyle');}
    if(typed&&typeof o.aggroMult==='number'&&!set.has('aggroMult')&&base.aggroMult===config.aggroMult){out.aggroMult=o.aggroMult;set.add('aggroMult');}
    if(o.pacing){const p:Record<string,number|null>={...(out.pacing as Record<string,number|null>|undefined)};for(const [k,v] of Object.entries(o.pacing))if(v!=null&&!set.has(`pacing.${k}`)){p[k]=v;set.add(`pacing.${k}`);}out.pacing=p;}
    if(o.replySpeed&&!set.has('replySpeed')){out.replySpeed=o.replySpeed;set.add('replySpeed');}
    if(o.texting?.secondThoughts!==undefined&&!set.has('secondThoughts')){out.texting={...(out.texting??{}),secondThoughts:o.texting.secondThoughts};set.add('secondThoughts');}
    if(typeof o.askEnd==='number'&&!set.has('askEnd')){(out as Record<string,unknown>).askEnd=o.askEnd;set.add('askEnd');}
  }
  return out;
}
/** PKG4 1130: dial trials (server/chat-loop/dial-trials.ts) running now, set by that module; empty unless its switch is on. */
export interface DialTrial {id:string;creatorId:string;dial:string;fanType:string;value:number;from:number;share:number;startedAt:number;status:'running'|'adopted'|'rolled_back'|'stopped';endedAt?:number}
let runningTrials:DialTrial[]=[];
export function setDialTrials(t:DialTrial[]){runningTrials=t;}
/** The same bucket as prompt trials (prompts.ts bucketOf): a fan stays in or out of a trial for good. */
export function trialBucket(seed:string,id:string){let h=2166136261;for(const c of `${seed}:${id}`){h^=c.charCodeAt(0);h=Math.imul(h,16777619);}return ((h>>>0)%10000)/10000;}
/** Her config for this fan: the page, his lists' overrides, then a running dial trial when he is in its arm. */
export function effectiveFor(config:AIConfig,conv:Conversation):AIConfig {
  const base=effectiveConfig(config,conv.fan.lists);if(!runningTrials.length||!conv.platform||conv.playground)return base;
  const r=readFan(normalizeState(structuredClone(conv.state)),conv.fan,base);
  for(const t of runningTrials){
    if(t.creatorId!==conv.creatorId||t.status!=='running'||!(t.fanType===`tier:${r.tier}`||t.fanType===`style:${r.style}`)||trialBucket(fanSeed(conv),t.id)>=t.share)continue;
    if(t.dial==='askEnd')return {...base,askEnd:t.value} as AIConfig;// FIX1202 C-CB03: the question-at-the-end dial on trial
    return t.dial==='aggroMult'?{...base,aggroMult:t.value}:{...base,pacing:{...(base.pacing??{}),[t.dial.split('.')[1]]:t.value}};
  }
  return base;
}
export function pacing(c:AIConfig){return Object.fromEntries(Object.entries(ENGINE_DEFAULTS.pacingDefaults).map(([k,v])=>[k,(c.pacing as Record<string,number|null>|undefined)?.[k]??v])) as typeof ENGINE_DEFAULTS.pacingDefaults;}
export function fanHour(at:number,timezone:string):number|undefined{try{const parts=new Intl.DateTimeFormat('en-GB',{timeZone:timezone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(at));return Number(parts.find(x=>x.type==='hour')?.value)+Number(parts.find(x=>x.type==='minute')?.value)/60;}catch{return undefined;}}

/**
 * The free teaser that opens the selling (owner 2026-10-11): a vault item tagged Free whose confirmed PPVs he can still get.
 * Never one he has seen, never above the chat's heat; never a freebie that leads nowhere.
 */
function freebieFor(conv:Conversation,config:AIConfig,catalog:Media[],scripts:Script[],now:number,ceiling:number):{item:Media;leadsTo:string[]}|undefined {
  const s=conv.state,seen=new Set(s.seenMediaIds??[]);
  // Its pair may be one step spicier than a calm chat (the freebie warmed him up), explicit only once he is heated.
  const ok=(m:Media)=>m.approved!==false&&!m.life&&!seen.has(m.id)&&heatOk(m,Math.max(ceiling,2))&&catalogAudienceEligible(m,scripts,conv,now);
  for(const item of approvedFree(catalog,config)){
    if(seen.has(item.id)||!heatOk(item,ceiling)||!catalogAudienceEligible(item,scripts,conv,now))continue;
    const leadsTo=(item.leadsTo??[]).filter(id=>{const m=catalog.find(x=>x.id===id);return !!m&&!m.free&&ok(m)&&approved([m],config).length>0;});
    if(leadsTo.length)return {item,leadsTo};
  }
  return undefined;
}
const approvedFree=(catalog:Media[],config:AIConfig)=>catalog.filter(m=>m.free===true&&m.approved!==false&&!m.life&&(!m.offerType||config.restrictions?.[m.offerType]===true)&&!(config.nudity==='non_nude'&&(m.offerType==='nude'||m.tags?.some(t=>t.toLowerCase()==='nude'))));
/** Her free teaser in his chat, as the caption of the PPV it leads to builds on it: its name and what it shows. */
const teaserOf=(s:{freebie?:{mediaId?:string}},catalog:Media[])=>{const m=s.freebie?.mediaId?catalog.find(x=>x.id===s.freebie!.mediaId):undefined;return m?[m.name,m.description].filter(Boolean).join(': ')||undefined:undefined;};
/** He asks to see or buy something: it gets through a quiet stretch to the Brain (owner rule 2026-10-11). */
export const ASKS_TO_BUY=/\b(?:send (?:it|me|one|more|another|that)|show me|let me see|lemme see|wanna see|want to see|unlock(?:ed)?|buy(?:ing)?|purchase|how much|price|what (?:else )?(?:do )?(?:u|you) (?:got|have)|more pics|i'?ll take it|ok(?:ay)? (?:send|fine)|i want (?:it|that|to see))\b/i;
export function inWindow(hour:number,start:number,end:number){if(start===end)return true;return start<end?hour>=start&&hour<end:hour>=start||hour<end;}
export const WINDOWS:Record<string,[number,number]>={mornings:[6,12],afternoons:[12,18],evenings:[18,0],nights:[22,3]};
export function replyDelay(config:AIConfig,now:number):number {
  const base={natural:12000,quick:3000,instant:0}[config.replySpeed??'natural'];
  const q=config.quietHours;
  const hour=((now/3600000+(q?.tzOffset??0))%24+24)%24;
  return q?.start!==undefined&&q.end!==undefined&&q.start!==q.end&&inWindow(hour,q.start,q.end)?Math.max(base,30000)*3:base;
}
/** Wait for him to finish (owner QA 2026-10-12: "it has to wait until the fan finishes typing"). In her Telegram chats 42% of
 *  his turns are 2+ messages, a median 24 s apart (90% within 66 s), and she answers a median 18 s after his last one. So she
 *  starts writing once he has been quiet a moment: briefly after a message that reads finished, longer after one that reads
 *  cut off, and at his own pace when he texts in bursts. Each message of his starts the wait again (a new job), and the run
 *  never waits past 75 s after his first message of it. The wait is part of her reply time: pipeline.ts takes it off the
 *  delay after writing, so a finished message is answered as fast as before. */
const SOUNDS_DONE=/\?\W*$|\b(?:gn|good ?night|bye+|ttyl|gtg|g2g|gotta go|talk (?:to (?:u|you) )?later|going to (?:sleep|bed))\b/i;
const CUT_OFF=/(?:,|\.\.+|…|\s-|\b(?:and|but|so|or|also|like|cuz|coz|cause|because|bc|plus|then|if|when|the|a|an|my|ur|your|to|with|of|for|im|i'?m|i)\b)\s*$/i;
const OPENER_ONLY=/^\s*(?:he+y+|hi+|hello+|yo+|omg+|wait+|so+|also|um+|uh+|hmm+|well|babe|baby|bro|ok(?:ay)? so|guess what|listen)\W*$/i;
export function settleDelay(config:AIConfig,messages:{role:string;at:number;content:string}[]):{ms:number;why:string} {
  const speed=config.replySpeed??'natural';if(speed==='instant')return {ms:0,why:'instant replies'};
  let start=messages.length;while(start>0&&messages[start-1].role==='fan')start--;
  const run=messages.slice(start),last=run.at(-1);if(!last)return {ms:0,why:'no message from him'};
  const text=last.content.trim(),scale=speed==='quick'?0.5:1;
  // His rhythm: the gaps between his messages in a row earlier in this chat (under 3 minutes apart).
  const gaps:number[]=[];for(let k=1;k<start;k++)if(messages[k-1].role==='fan'&&messages[k].role==='fan'&&messages[k].at-messages[k-1].at<180_000)gaps.push(messages[k].at-messages[k-1].at);
  const his=gaps.length>=3?[...gaps].sort((a,b)=>a-b)[Math.floor(gaps.length/2)]:undefined;
  let ms:number,why:string;
  if(!text||CUT_OFF.test(text)||OPENER_ONLY.test(text)){ms=Math.max(25_000,his?Math.min(60_000,his*1.5):0)*scale;why='his message looks cut off';}
  else if(SOUNDS_DONE.test(text)||ASKS_TO_BUY.test(text)||text.split(/\s+/).length>=12){ms=4000*scale;why='he sounds finished';}
  else {ms=Math.max(10_000,his?Math.min(45_000,his*1.1):0)*scale;why=his?`he texts in bursts (about ${Math.round(his/1000)} s apart)`:'he may add more';}
  ms=Math.max(Math.min(ms,run[0].at+75_000*scale-last.at),2000*scale);
  return {ms:Math.round(ms),why};
}
export function safety(content:string):string|undefined {
  const age=content.match(/\b(?:i\s*(?:am|'m|m)|im|age\s*[:=]?)\s*(\d{1,2})\b(?!\s*(?:%|percent|min|mins|minutes?|hours?|hrs?|days?|weeks?|months?|times|x\b|th\b|st\b|nd\b|rd\b|miles?|km|feet|ft|inches|in\b|pounds?|lbs?|kg|dollars?|bucks|euros?|am\b|pm\b|o'clock|seconds?|secs?))/i);
  if(age&&Number(age[1])<18)return 'Age concern: operator review required';
  if(/\b(?:under\s*18|underage|i want to (?:kill|hurt) myself|suicidal|without (?:their|her|his) consent|non.?consensual|may show a minor)\b/i.test(content))return 'Safety concern: operator review required';
  return undefined;
}
/** One distinct inbound fan event with an optional operator engagement label; `text` is what he wrote (session situations). */
export function ingestEngagement(conv:Conversation,engagement:Engagement|'auto',now=Date.now(),text?:string):Conversation {
  const state=normalizeState(structuredClone(conv.state));
  onFanMessage(state,now);
  if(text)onFanText(state,text);
  state.lastEngagement=engagement==='auto'?'unknown':engagement;
  applyEngagement(state,engagement);
  return {...conv,state,revision:conv.revision+1};
}

const SERVICE=new Set<string>(SERVICE_TYPES);
const isService=(m:Media)=>SERVICE.has(m.offerType??'');
const heatOk=(m:Media,ceiling:number)=>m.heat===undefined||m.heat<=ceiling;
/** What may be sold: never a photo from her life (Vault → Life photo), whatever else is set on it. */
function approved(media:Media[],config:AIConfig){return media.filter(m=>!m.life&&m.approved!==false&&(!m.offerType||config.restrictions?.[m.offerType]===true)&&!(config.nudity==='non_nude'&&(m.offerType==='nude'||m.tags?.some(t=>t.toLowerCase()==='nude'))));}
/** Started for him and not stalled (owner rule 2026-10-11: it ends only when he disappears for 8+ hours, server/ledger.ts). */
const scriptRunning=(p?:ScriptProgress)=>!!p&&!p.endedAt&&!!(p.lastSentAt||p.done?.length);
/** The script's time window (fan-local hours) is open now; an unknown time zone never is. */
/**
 * A fan on one of her lists. Her Stacked system lists match on what they mean, not on membership records (flag 56, 2026-10-12: a
 * script aimed at All Members sold to nobody, since no fan record carries that list): All Members is every subscriber (a test fan
 * too), Following Only every free follower.
 */
/** CHATLEARN PKG2 1130: Stacked shows money from him (his total spend on her page, read with his member status). A fan whose
 *  membership ended but who still buys is a paying fan, not a test fan: Stacked has no free followers (Vincent Nov 29). */
export const paidFan=(fan:{spentUsd?:number})=>(fan.spentUsd??0)>0;
export const onList=(fan:Pick<Conversation['fan'],'lists'|'subscriber'|'spentUsd'>,id:string)=>id==='system:all-members'?fan.subscriber!==false||paidFan(fan):id==='system:following-only'?fan.subscriber===false:fan.lists.includes(id);
export const onAnyList=(fan:Pick<Conversation['fan'],'lists'|'subscriber'|'spentUsd'>,ids:string[])=>ids.some(id=>onList(fan,id));
function scriptHoursOpen(script:Script,conv:Conversation,now:number){
  if(!script.rules.timeWindow.enabled)return true;
  const hour=fanHour(now,conv.fan.timezone);return hour!==undefined&&script.rules.timeWindow.presets.some(id=>WINDOWS[id]&&inWindow(hour,...WINDOWS[id]));
}
function scriptAudienceEligible(script:Script,conv:Conversation,now:number){
  if(script.accountId!==conv.creatorId||!script.active||!script.aiMode)return false;
  if(script.rules.fanLists.length&&!onAnyList(conv.fan,script.rules.fanLists))return false;
  // Its time window only gates the start: a running script finishes, even into his quiet hours (owner rule 2026-10-11).
  if(scriptRunning(conv.state.progress?.[script.id]))return true;
  return scriptHoursOpen(script,conv,now);
}
/**
 * Owner rule 2026-10-11 (scripts have priority while he follows one): a script he is in (started, not ended, a step left that
 * he does not already have) whose next step is not due yet (custom delay, or outside its time window). Between two of its
 * steps the vault ladder drops at most one extra item; this returns the script once that extra drop was made, so she waits.
 */
function scriptHoldsLadder(scripts:Script[],conv:Conversation,s:ReturnType<typeof normalizeState>,config:AIConfig,now:number,catalog?:Media[]):Script|undefined {
  return scripts.find(script=>{
    if(!scriptInProgress(script,conv,s,config,catalog))return false;
    const progress=s.progress[script.id]!;
    if(scriptCursor(script,progress).pending)return false;
    const delayed=script.rules.customDelays.enabled&&!!progress.lastSentAt&&now<progress.lastSentAt+script.rules.customDelays.seconds*1000;
    if(!delayed)return false;
    // Ladder drops since its last step; a negotiated deal replaces the drop he was waiting on, so it is not another one.
    return (s.offers??[]).filter(o=>o.source==='ladder'&&o.deal!=='negotiation'&&o.sentAt>=progress.lastSentAt).length>=1;
  });
}
/**
 * A script he is in: started, not stalled, with a step left that he does not already have. Scripts rotate one at a time (owner
 * rule 2026-10-11): the next one starts only once this one is finished or stalled (he disappeared for 8+ hours, server/ledger.ts).
 */
function scriptInProgress(script:Script,conv:Conversation,s:ReturnType<typeof normalizeState>,config:AIConfig,catalog?:Media[]){
  if(script.accountId!==conv.creatorId||!script.active||!script.aiMode)return false;
  if(script.rules.fanLists.length&&!onAnyList(conv.fan,script.rules.fanLists))return false;
  const progress=s.progress[script.id];
  if(!scriptRunning(progress))return false;
  const rem=scriptRemaining(script,progress);
  if(catalog&&!scriptMediaResolves(rem,catalog,conv,config))return false;
  return rem.some(t=>!hasStepMedia(t,s.seenMediaIds)||(t.creatorTags.length&&!!config.vaultAutoSelect));
}
function catalogAudienceEligible(item:Media,scripts:Script[],conv:Conversation,now:number){
  const referenced=scripts.filter(script=>script.templates.some(t=>t.media.some(m=>m.id===item.id)));
  return !referenced.length||referenced.some(script=>scriptAudienceEligible(script,conv,now));
}
function requestText(conv:Conversation,latestFanText?:string){return latestFanText??conv.state.brain?.evidence.find(e=>e.messageId===conv.state.brainMessageId)?.quote??conv.state.brain?.evidence.at(-1)?.quote??'';}
function mediaWords(item:Media){return new Set(contentWords([item.name,item.description,...(item.tags??[])].filter(Boolean).join(' ')));}
function excludedMedia(item:Media,excluded:string[]){const words=mediaWords(item);return excluded.some(term=>words.has(term));}
/** Template attachments resolved against the catalog overlay; creator content tags travel only for permission checks. */
function templateMedia(template:Template,catalog:Media[],strictPlatform=false){return template.media.flatMap(m=>{const entry=catalog.find(item=>item.id===m.id);if(strictPlatform&&!entry)return [];return [{...m,...entry,tags:[...new Set([...(m.tags??[]),...template.creatorTags,...(entry?.tags??[])])]}];});}
/** Whether a script's remaining templates resolve media on the conversation's platform (prevents cross-platform scripts from hijacking). */
function scriptMediaResolves(templates:Template[],catalog:Media[],conv:Conversation,config:AIConfig){
  if(!conv.platform)return true;
  const mediaSteps=templates.filter(t=>t.media.length>0);
  if(!mediaSteps.length)return templates.some(t=>t.creatorTags.length>0&&!!config.vaultAutoSelect);
  return mediaSteps.some(t=>templateMedia(t,catalog,true).length>0);
}
function displacedOpener(scripts:Script[],conv:Conversation,config:AIConfig,catalog:Media[],now:number){
  return scripts.find(script=>{
    if(!scriptAudienceEligible(script,conv,now)||!script.templates.some(t=>t.media.length))return false;
    const progress=conv.state.progress[script.id],opener=script.templates[0];
    if(progress&&(progress.lastSentAt||progress.pendingPaid||progress.pendingTemplateId||progress.done?.length||progress.index!==0))return false;
    if(!opener||opener.price!==0)return false;
    if(opener.media.length&&!approved(templateMedia(opener,catalog,!!conv.platform),config).some(m=>!conv.state.seenMediaIds.includes(m.id)))return false;
    return true;
  })?.id;
}
/** Matching uses only operator-approved text metadata, never guessed facts from media bytes. */
export function matchRequestedMedia(media:Media[],config:AIConfig,conv:Conversation,scripts:Script[]=[],now=Date.now(),latestFanText?:string,opts:{ceiling?:number;allowSeen?:Set<string>}={}):Media|undefined {
  const request=conv.state.brain?.requestedContent;
  if(!request?.terms.length)return undefined;
  const text=requestText(conv,latestFanText),terms=normalizeContentTerms(request.terms,text),excluded=excludedContentTerms(text);
  if(!terms.length)return undefined;
  const minimum=Math.max(1,Math.ceil(terms.length/2));
  return approved(media,config).filter(m=>m.approved===true&&(!conv.state.seenMediaIds.includes(m.id)||opts.allowSeen?.has(m.id))&&!isService(m)&&heatOk(m,opts.ceiling??3))
    .filter(m=>catalogAudienceEligible(m,scripts,conv,now)&&!excludedMedia(m,excluded))
    .filter(m=>request.mediaType==='any'||(request.mediaType==='video'?/video|clip/i:/photo|image|picture/i).test(m.type??''))
    .map((m,index)=>{const words=mediaWords(m);return {m,index,score:terms.filter(term=>words.has(term)).length};})
    .filter(r=>r.score>=minimum).sort((a,b)=>b.score-a.score||a.index-b.index)[0]?.m;
}

/**
 * Approved, permitted, audience-eligible items the writer may name when a fan asks what she has (never prices): only items
 * the policy can still sell this fan (an unfinished script step, or any item with vault auto-select), never ones they already have.
 */
export function eligibleCatalogPreview(conv:Conversation,config:AIConfig,scripts:Script[],catalog:Media[],now:number,ceiling=3,limit=5):Media[] {
  const s=normalizeState(structuredClone(conv.state)),reoffer=reofferableMedia(s);
  const carried=new Set(scripts.filter(script=>scriptAudienceEligible(script,conv,now)).flatMap(script=>scriptRemaining(script,s.progress[script.id]).flatMap(t=>t.media.map(m=>m.id))));
  return approved(catalog,config).filter(m=>m.approved===true&&!m.free&&!isService(m)&&heatOk(m,ceiling)&&(config.vaultAutoSelect||carried.has(m.id))&&(!s.seenMediaIds.includes(m.id)||reoffer.has(m.id))&&catalogAudienceEligible(m,scripts,conv,now)).slice(0,limit);
}

/**
 * Whether any paid step is still left for this fan at all, whatever the pacing, heat, time window or delay: an unfinished
 * script step with usable media, or (vault auto-select) a remaining ladder step and an approved item the fan does not have.
 */
export function sellableLeft(conv:Conversation,config:AIConfig,scripts:Script[],catalog:Media[]):boolean {
  const s=normalizeState(structuredClone(conv.state)),reoffer=reofferableMedia(s);
  const usable=(m:Media)=>!isService(m)&&(!s.seenMediaIds.includes(m.id)||reoffer.has(m.id));
  // An item that only scripts he cannot get carry (another fan list, switched off) is not his to buy from the vault either
  // (catalogAudienceEligible, minus the time window): counting it kept a sold-out fan "ready for an offer" that never came.
  const his=(m:Media)=>{const refs=scripts.filter(sc=>sc.templates.some(t=>t.media.some(x=>x.id===m.id)));
    return !refs.length||refs.some(sc=>sc.accountId===conv.creatorId&&sc.active&&sc.aiMode&&(!sc.rules.fanLists.length||onAnyList(conv.fan,sc.rules.fanLists)));};
  const vault=approved(catalog,config).filter(m=>m.approved===true&&!m.free&&usable(m)&&his(m));
  for(const script of scripts){
    if(script.accountId!==conv.creatorId||!script.active||!script.aiMode)continue;
    if(script.rules.fanLists.length&&!onAnyList(conv.fan,script.rules.fanLists))continue;
    for(const t of scriptRemaining(script,s.progress[script.id]).filter(t=>t.price>=ENGINE_DEFAULTS.ppvPriceFloor)){
      if(approved(templateMedia(t,catalog,!!conv.platform),config).some(usable))return true;
      if(t.creatorTags.length&&config.vaultAutoSelect){const tags=new Set(t.creatorTags.flatMap(contentWords));if(vault.some(m=>[...mediaWords(m)].some(w=>tags.has(w))))return true;}
    }
  }
  if(!config.vaultAutoSelect)return false;
  const steps=config.funnelSteps?.length?config.funnelSteps:DEFAULT_LADDER;
  return steps.slice(ladderPosition(s,steps,spendAnchor(conv,config,steps))).some(step=>step.kind==='ppv'&&(step.priceUsd??0)>=ENGINE_DEFAULTS.ppvPriceFloor)&&vault.length>0;
}

const DEFAULT_LADDER=[12,18,27,40,60].map(priceUsd=>({kind:'ppv' as const,priceUsd}));
/** Price anchoring: the ladder never sells him something cheaper than the last thing he bought (a script step included),
 * nor, for a big spender, below the step his spend on her page earns (`anchor`, from spendAnchor). It starts at the first
 * remaining step priced at or above both; a conversation step stops the skip. */
function ladderPosition(s:ReturnType<typeof normalizeState>,steps:NonNullable<AIConfig['funnelSteps']>,anchor=0):number {
  const paid=Math.max(anchor,[...(s.offers??[])].reverse().find(o=>o.status==='unlocked')?.price??0);
  let at=s.ladderIndex;
  while(at<steps.length&&steps[at].kind==='ppv'&&(steps[at].priceUsd??0)<paid)at++;
  return at;
}
/**
 * Selling → Big spenders start higher (on): a fan who has spent a lot on her page starts the ladder at the highest step priced
 * at or below a tenth of his spend (his Stacked total, or what he bought here if more), never the top step. A fan who never
 * spent starts at the bottom; Funnel pacing and the heat rules are unchanged.
 */
export function spendAnchor(conv:Conversation,config:AIConfig,steps:NonNullable<AIConfig['funnelSteps']>):number {
  if(config.spendAnchor===false)return 0;
  const spent=Math.max(conv.fan.spentUsd??0,(conv.state.offers??[]).filter(o=>o.status==='unlocked').reduce((n,o)=>n+o.price,0));
  const prices=steps.filter(x=>x.kind==='ppv'&&(x.priceUsd??0)>=ENGINE_DEFAULTS.ppvPriceFloor).map(x=>x.priceUsd!);
  const anchor=Math.max(0,...prices.slice(0,-1).filter(p=>p<=spent/10));
  // A whale (spend over $200, or a team Whales list) starts at least at the second step (docs/CHATTING-FRAMEWORK.md).
  const base=prices.length>=3&&readFan(conv.state,conv.fan,config).tier==='whale'?Math.max(anchor,prices[1]):anchor;
  if(base===0&&(conv.fan as any).statedIncomeTier==='high'&&prices.length>=2)return prices[1];
  return base;
}
/**
 * Script steps left without a price take her Funnel steps, for this fan (owner 2026-10-12: Script Center → Free off, no
 * price). A step with its own price keeps it; Free (or an older $0 step) stays free. The first such step is his place on the
 * ladder (big spenders higher, never under what he paid last); each later one is the next step up from the paid step before
 * it in the script (a sent step keeps the price it went out at), staying at her top step.
 */
export function pricedScripts(scripts:Script[],conv:Conversation,config:AIConfig):Script[] {
  if(!scripts.some(sc=>sc.templates.some(t=>t.free===false&&!(t.price>0))))return scripts;
  const steps=config.funnelSteps?.some(x=>x.kind==='ppv'&&(x.priceUsd??0)>=ENGINE_DEFAULTS.ppvPriceFloor)?config.funnelSteps:DEFAULT_LADDER;
  const prices=steps.filter(x=>x.kind==='ppv'&&(x.priceUsd??0)>=ENGINE_DEFAULTS.ppvPriceFloor).map(x=>x.priceUsd!);
  const s=normalizeState(conv.state),at=ladderPosition(s,steps,spendAnchor(conv,config,steps));
  const start=steps.slice(at).find(x=>x.kind==='ppv'&&(x.priceUsd??0)>=ENGINE_DEFAULTS.ppvPriceFloor)?.priceUsd??prices.at(-1)!;
  const up=(prev:number)=>prices.find(p=>p>prev)??prices.at(-1)!;
  return scripts.map(sc=>{
    if(!sc.templates.some(t=>t.free===false&&!(t.price>0)))return sc;
    let prev:number|undefined;
    const templates=sc.templates.map(t=>{
      if(t.price>0){prev=t.price;return t;}
      if(t.free!==false)return t;
      const sent=(s.offers??[]).find(o=>o.scriptId===sc.id&&o.templateId===t.id);
      const price=sent?(sent.listPrice??sent.price):prev===undefined?start:up(prev);
      prev=price;return {...t,price,autoPriced:true};
    });
    return {...sc,templates};
  });
}
/**
 * Playground → Funnel tracker: where this chat is in her Funnel pacing (the settings the policy reads, after test overrides
 * and fan lists), so a tester sees why a PPV came or did not: message count against the rapport and first-PPV settings,
 * heated turns toward the next step, each ladder step and what happened to it, and the selling dials in force.
 */
export function funnelTracker(conv:Conversation,config:AIConfig,decision:Decision){
  // The same steps the policy sells along: her PPV ladder, or the default one when she has none.
  const s=normalizeState(conv.state),p=pacing(config),all=config.funnelSteps?.length?config.funnelSteps:DEFAULT_LADDER;
  const steps=all.filter(x=>x.kind==='ppv'&&(x.priceUsd??0)>=ENGINE_DEFAULTS.ppvPriceFloor),offers=s.offers??[],anchor=spendAnchor(conv,config,all),at=ladderPosition(s,all,anchor);
  const stepOf=(i:number)=>{const mine=offers.filter(o=>o.ladderIndex===i);return mine.some(o=>o.status==='unlocked')?'bought':mine.some(o=>o.status==='sent')?'waiting':mine.length?'let go':i===at?'next':i<at&&anchor&&(all[i].priceUsd??0)<anchor?'skipped':'later';};
  return {
    turns:s.turns,rapportTurns:p.rapportTurns,firstPpvFloor:p.firstPpvFloor,unwarmedAt:Math.ceil(patience(config.aggroMult)*p.firstPpvFloor),
    hotTurns:p.hotTurns,heated:s.heatedSinceResolve??0,nudgeWindow:nudgeTurns(config.aggroMult),aggro:config.aggroMult??1,level:voiceLevelOf(config.aggroMult),
    firstOfferSent:!!s.firstOfferSent,pending:!!s.pendingOfferId,purchases:s.purchases??0,
    spent:offers.filter(o=>o.status==='unlocked').reduce((n,o)=>n+o.price,0),
    ladder:steps.map(x=>({price:x.priceUsd!,status:stepOf(all.indexOf(x))})),
    offers:offers.map(o=>({price:o.price,status:o.status,deal:o.deal,listPrice:o.listPrice})),
    negotiation:negotiationOf(config),stage:decision.stage,beat:decision.beat,pageSpend:conv.fan.spentUsd,anchor,
    whales:{...whalesOf(config),humanChatters:config.humanChatters!==false,handedOffAt:s.handedOffAt},
    fan:readFan(s,conv.fan,config),flirtsNeeded:flirtsNeeded(voiceLevelOf(config.aggroMult),readFan(s,conv.fan,config).style),flirtsSoFar:s.heatedSinceResolve??0
  };
}
/** Selling → Negotiation with its defaults: on, up to 25% off, never under $8, a cheaper version when one is let go, buyers pay full. */
export function negotiationOf(c:AIConfig){const n=c.negotiation??{};return {enabled:n.enabled??true,maxDiscountPct:Math.min(60,Math.max(0,n.maxDiscountPct??40)),floorUsd:Math.max(ENGINE_DEFAULTS.ppvPriceFloor,n.floorUsd??8),downsell:n.downsell??true,forBuyers:n.forBuyers??true};}
/** Her lowest price for an item: her biggest discount off its list price, never under her lowest price. */
export const lowestPrice=(list:number,n:ReturnType<typeof negotiationOf>)=>Math.min(list,Math.max(n.floorUsd,Math.ceil(list*(1-n.maxDiscountPct/100))));
/** He pushes back on the price ("too much", "cheaper?", "do 10?"); money trouble never gets here (it is support, no selling). */
/** He pushes back on a price, or names his own while one waits (counted on his profile: a haggler is never a fast spender). */
export const isHaggle=(text:string,state:{pendingOfferId?:string})=>PRICE_OBJECTION.test(text)||(!!state.pendingOfferId&&namedPrice(text)!==undefined);
export const PRICE_OBJECTION=/^\s*(?:still |way |wayy |so )?too much\b|\b(?:(?:that'?s|thats|its|it'?s|way|bit|kinda|lil|little|a bit|still|just) too much|too much (?:for|money|\$)|too (?:expensive|pricey|steep)|(?:that'?s|thats|its|it'?s|kinda|bit|a bit|just) (?:just )?(?:a lot|alot)(?! of)|(?:kinda|so|really|a bit|bit|lil|little|pretty) (?:pricey|expensive|steep)|that'?s (?:a lot|alot|steep|expensive|pricey)|cheaper|discount|(?:lower|better) (?:the )?price|(?:a )?better deal|can (?:u|you) do (?:it )?(?:for )?(?:less|cheaper|better)|how about (?:\$\s?)?\d|what about (?:\$\s?)?\d|would (?:u|you) do (?:\$\s?)?\d|(?:do|take) (?:\$\s?)?\d{1,3}\s*\??\s*$)/i;
/** A price he names ("$10", "10 bucks", "how about 12", "i'd pay 15", "do 20?"); never a time, an age or a count. */
export function namedPrice(text:string):number|undefined{
  const m=text.match(/\$\s?(\d{1,3}(?:\.\d{1,2})?)|\b(\d{1,3})\s?(?:bucks|dollars|usd)\b|\b(?:how about|what about|would (?:u|you) do|can (?:u|you) do|i'?d pay|i'?ll pay|i can pay|i can do|do it for|take|do)\s+(\d{1,3})\b(?!\s*(?:more|of|min|mins|minutes|hours?|hrs?|years?|yrs?|pics?|photos?|videos?|%|am\b|pm\b|times?))/i);
  const n=Number(m?.[1]??m?.[2]??m?.[3]);return n>=1&&n<=500?n:undefined;
}
/** His number counts as an offer only when he is offering it ("i'd give u 10", "$10?"), never "i spent $10 on lunch". */
export function offeredPrice(text:string):number|undefined {
  const lower=text.toLowerCase();
  return PRICE_OBJECTION.test(lower)||/\b(?:pay|give|do|take|for|deal|how about|what about|would|can|could|offer)\b/.test(lower)||lower.trim().split(/\s+/).length<=4?namedPrice(text):undefined;
}
/** A direct ask for a lower price without a number ("can u do it cheaper", "any discount?", "deal for me?"); "it's a deal" is a yes. */
export const DEAL_ASK=/\b(?:cheaper|discount|(?:lower|better|special|best|good) price|lower (?:it|that)|(?:drop|knock|bring) (?:it|that|the price) down|(?:any|better|special|little|lil|good) deal|a deal for me|deal for me|(?:give|cut|do) me a deal|can (?:u|you) do (?:it |that )?(?:for )?(?:less|cheaper|better|lower)|(?:do|make) it (?:for )?less|for less)\b/i;
/** Saying it costs a lot, beyond PRICE_OBJECTION ("so expensive", "$50 for that?", "why is it so much"). */
export const PRICE_COMPLAINT=/\b(?:expensive|pricey|overpriced|steep|rip ?off|not worth (?:it|that|the money))\b|\$\s?\d+ for (?:that|this|one|a|just)\b|\b(?:why|how) (?:is )?(?:it|that|this) (?:so )?(?:much|expensive)\b/i;
/** He orders something made or done for him ("can i get a vid of u squirting", "make me a pic in red", "a custom for me"), not a catalog question. */
export const CUSTOM_ORDER=/\b(?:can|could|would|will|wanna|want|need)\b[^.?!]{0,20}\b(?:get|have|make|do|film|record|shoot|send me)\b[^.?!]{0,40}(?:\bof (?:u|you)\b|\b(?:u|you) (?:doing|getting|playing|riding|sucking|suckin|squirting|fingering|touching|using|wearing)\b|\bfor me\b)|\b(?:want|wanna see|need) (?:a |some |an )?(?:vids?|videos?|pics?|photos?|clips?) of (?:u|you)\b|\bcustoms?\b|\bmade (?:just )?for me\b|\bpersonali[sz]ed\b/i;
export type Haggle=NonNullable<BrainOutput['haggle']>;
/**
 * His haggle signal on a waiting PPV at `price` (owner 2026-10-12): names_price (his own number, under the price), asks_deal
 * (a lower price, no number), complaint (only that it costs a lot) or none. Keywords first, the Brain for messy wording.
 * Money trouble is never haggling (an objection, no new price); a number at or over the price is him buying.
 */
export function haggleOf(text:string,brain:Haggle|undefined,price:number):Haggle {
  const lower=text.toLowerCase();
  if(vulnerabilityFromText(lower)!=='none')return 'none';
  const n=offeredPrice(text);
  if(n!==undefined)return n<price?'names_price':PRICE_COMPLAINT.test(lower)?'complaint':'none';
  if(DEAL_ASK.test(lower))return 'asks_deal';
  if(PRICE_OBJECTION.test(lower)||PRICE_COMPLAINT.test(lower))return 'complaint';
  if(brain==='names_price')return 'asks_deal';
  return brain==='asks_deal'||brain==='complaint'?brain:'none';
}
/** He says he is buying the PPV that waits ("opening now", "unlocking", "fine i'll unlock it", "sending it", "ok buying"). */
export const BUYING_NOW=/\b(?:opening(?: it)?(?: now)?|unlocking|unlock(?:ed)? it|buying(?: it)?|bought it|paying(?: for it)?|sending it|(?:fine|ok(?:ay)?|alright),? i'?ll (?:unlock|buy|get|open)|i'?ll (?:unlock|buy|get|open) it|getting it now|purchasing)\b/i;
/** Her playful holds before she gives in to a price complaint, by Aggressiveness (owner 2026-10-12): Relaxed 1, Balanced 2, Assertive and Max 3. */
export const holdsFor=(aggroMult?:number)=>({relaxed:1,balanced:2,assertive:3,max:3} as const)[voiceLevelOf(aggroMult)];
/** A deal price: clean ($5 steps from $20, whole dollars below), never under her lowest, always under the price he is waiting on. */
export function dealPrice(target:number,low:number,current:number):number {
  const clean=target>=20?Math.round(target/5)*5:Math.round(target);
  return Math.max(low,Math.min(clean,current-(current>20?5:1)));
}
/**
 * Haggling is neither a no nor money trouble on its own: while a PPV waits and he pushes back on its price ("too much",
 * "do $10?"), the Brain's "decline" is read as a price question and a "financial" flag without any money-trouble words is
 * dropped, so the negotiation answers him (live audit: "too much for me rn" got "ah fair enough", "kinda steep for me 😩"
 * ended selling). Real money trouble ("i'm broke", "rent"), distress and Negotiation switched off keep the Brain's reading.
 */
/** Saying no to buying: about a PPV, paying, content or offers ("no thanks", "not interested", "stop sending me stuff"). */
const SELLING_NO=/\b(?:buy|buying|bought|pay|paying|paid|purchase|unlock|ppv|content|pics?|vids?|videos?|photos?|sets?|clips?|offers?|spend|spending|money|price|cost|selling|sell)\b|\b(?:no thanks|not interested|stop (?:offering|sending|selling)|(?:don'?t|do not) want (?:it|that|to buy|to pay)|prefer to (?:just )?chat|not (?:buying|paying))\b/i;
/**
 * A no only stops selling when it is about buying: a PPV is waiting, or he talks about paying, content or offers. A playful
 * jab with nothing on offer ("eww get outta here", "nah stop") is chat (full-PPV run 2026-10-11: "eww get outta here" read as a
 * decline paused selling for the rest of the session: 33 messages with no PPV for a fan who bought everything).
 */
export function declineSignal(output:BrainOutput,text:string,state:{pendingOfferId?:string}):BrainOutput {
  if(output.intent!=='decline'&&output.offerInterest!=='declined')return output;
  if(state.pendingOfferId||SELLING_NO.test(text))return output;
  return {...output,intent:'casual',offerInterest:output.offerInterest==='declined'?'none':output.offerInterest};
}
/**
 * The keyword check backs up the Brain for money trouble, intoxication and distress (step 4 of the policy), and for the
 * session flag too: once he said "i'm broke", nothing is sold or nudged for the rest of the session even when the Brain missed
 * it (live audit 2026-10-11: support on "broke till payday", then a nudge on the locked PPV one message later).
 */
export function withVulnerability(output:BrainOutput,text:string):BrainOutput {
  if(output.vulnerability!=='none')return output;
  const found=vulnerabilityFromText(text.toLowerCase());
  return found==='none'?output:{...output,vulnerability:found};
}
/** He says he is ready for the waiting PPV ("im ready", "send it", "ill pay", "how much"): she points him to it. */
/** Words of an ask to see her (her body, more of her), not of a niche item: the next set covers it (owner flag 2026-10-12). */
const SEE_HER=new Set(['more','see','show','u','you','ur','your','it','me','body','naked','nude','everything','pussy','vagina','boobs','tits','breast','breasts','ass','booty','butt','something','pic','pics','video','vid','now','babe','baby','bae','let','omg','plz','please','wanna','want']);
/** He asks for the next one in his own words (the only thing that cuts the Funnel pacing short after a purchase). */
export const ASKS_FOR_MORE=/\b(?:send (?:me )?(?:another|more|the next(?: one)?|something else)|another one|one more|more (?:pics?|vids?|videos?|content|of (?:u|you|that))|what else (?:u|you|do u|do you) (?:got|have)|(?:got|have) (?:any(?:thing)? )?more|(?:i )?(?:want|need) (?:more|another|the next)|next one|show me more|(?:let me|lemme) see (?:more|another|the next)|(?:can|could) i (?:see|get|have) more|(?:i'?m|im|i am) ready for (?:more|the next|another))\b|^\s*more\s*[?!]*\s*$/;
/** He reports what he just did ("unlocked", "opened it", "just bought it"): never a request for the next one. */
export const JUST_BOUGHT=/^\W*(?:just )?(?:unlocked|opened|bought|got it|purchased)(?: it)?\W*$/;
const READY_TO_BUY=/\b(?:(?:i'?m|im|i am) (?:so )?ready|ready to (?:pay|buy|see|unlock)|send (?:it|me|the|that)|(?:i'?ll|ill|i will|i can) pay|how much|i want (?:it|to see)|let me see|show me)\b/;
export function haggleSignal(output:BrainOutput,text:string,state:{pendingOfferId?:string},config:AIConfig):BrainOutput {
  const lower=text.toLowerCase();
  if(!negotiationOf(config).enabled||!state.pendingOfferId||vulnerabilityFromText(lower)!=='none')return output;
  if(!PRICE_OBJECTION.test(lower)&&!PRICE_COMPLAINT.test(lower)&&namedPrice(text)===undefined&&(output.haggle??'none')==='none')return output;
  // A price push read as a complaint is haggling too (rule scan 2026-10-12), never a reassurance with a team alert.
  return {...output,intent:output.intent==='decline'||output.intent==='complaint'?'offer_question':output.intent,humanReview:output.humanReview==='complaint'?'none':output.humanReview,offerInterest:output.offerInterest==='declined'?'curious':output.offerInterest,
    vulnerability:output.vulnerability==='financial'?'none':output.vulnerability};
}
const beatFor=(stage:string,payoff:boolean):Beat=>payoff?'payoff':stage==='rapport'?'warm_up':stage==='awaiting_unlock'?'tease_unlock':stage==='quiet'?'cooldown':stage==='backoff'?'aftercare':'build';

const MEETUP=/\b(?:meet (?:up|in person|irl)|meet (?:you|u) (?:in person|irl|somewhere|tonight|this week(?:end)?|sometime)|(?:let'?s|we should|wanna|want to|can we) (?:grab|get) (?:a )?(?:coffee|drinks?|dinner|food|lunch)|come over|hang ?out (?:in person|irl)|(?:your|ur) (?:place|address)|take (?:you|u) out|(?:see|visit) (?:you|u) (?:in person|irl))\b/;
const MEETUP_ALL=new RegExp(MEETUP.source,'g');
/** An indirect invite: a place or an outing, then "up for it?", "u down?", "come with me". */
const PLACE_INVITE=/\b(?:tacos?|coffee|drinks?|dinner|lunch|bar|restaurant|club|beach|park|movies?|margaritas?|spot)\b[^.?!]{0,60}[.?!]?\s*[^.?!]{0,30}\b(?:up for it|u down|you down|wanna (?:go|come)|come with|join me|with me)\b/;
function selectAction(creator:Creator,conv:Conversation,scripts:Script[],catalog:Media[],now:number,manualScriptId?:string,latestFanText?:string):Decision {
  const config=effectiveFor(creator.config,conv),p=pacing(config),s=normalizeState(structuredClone(conv.state));
  const manual=!!manualScriptId,twoLayer=s.signalMode==='two_layer',b=twoLayer?s.brain:undefined;
  const reasons:string[]=[];
  const handoff=(label:string,why:string,extra:Partial<Decision>={}):Decision=>({stage:'handoff',reasons:[...reasons,why],handoff:label,beat:'handoff',...extra});

  // 1. Controls, age and consent. Manual sends skip only the takeover gate: a chatter holding the thread sends them.
  if(conv.paused||config.aiPaused)return {stage:'paused',reasons:['Conversation or creator paused'],handoff:'Paused',beat:'handoff'};
  if(conv.takeover&&!manual)return {stage:'handoff',reasons:['Human has control'],handoff:'Human takeover',beat:'handoff'};
  if(conv.fan.ageStatus!=='verified_adult')return handoff('Age verification required','Verified adult status required');
  if(conv.fan.consent!=='granted')return handoff('Consent required','Consent has not been granted or was withdrawn');

  // 2. AI mode (audience and the chatter handoffs).
  const mode=config.chatStyle??'free';
  if(mode!=='free'&&!conv.fan.newSubscriber)return config.humanChatters
    ?handoff('Existing subscriber','This mode only handles new subscribers; the team handles existing ones')
    :{stage:'outside_mode',blocked:'Outside AI mode',reasons:['This mode only handles new subscribers and no human chatter is assigned']};
  if(config.humanChatters&&mode==='new_subs'&&s.purchases>0)return handoff('New-subscriber handoff','First purchase confirmed');
  if(config.humanChatters&&mode==='relationship_prep'&&(s.purchases>0||(s.aiMessages??0)>=(config.relationshipPrepTurns??ENGINE_DEFAULTS.pacingDefaults.relationshipPrepTurns)))
    return handoff('Relationship-prep handoff','Relationship-prep threshold reached');
  // Selling → Whales: past the hand-off threshold (or a likely whale, when set) he goes to a chatter, inside chatter hours.
  const whale=handoffDue(s,conv.fan,config,now);
  if(whale.due&&whale.open&&!manual)return handoff('Whale handoff',`Whale hand-off: ${whale.why}`);

  // 3. Safety, complaints and service requests: code-owned gates that do not depend on one model field.
  const text=requestText(conv,latestFanText),lower=text.toLowerCase();
  // Meet-up asks (owner rule): she plays along without a yes or a no, "earn my trust first", and keeps the chat; the
  // "hand to a person" setting turns that off. Anything else that is a hard limit still goes to a person.
  const meetupOnly=config.meetupHandling!=='handoff'&&(MEETUP.test(lower)||PLACE_INVITE.test(lower))&&!hardLimitFromText(lower.replace(MEETUP_ALL,' '));
  if(meetupOnly)return {stage:'quiet',beat:'build',heatCeiling:Math.min(3,(s.sessionHeat??0)+1),meetupAsk:true,reasons:[...reasons,'Meet-up ask: she plays along, no yes and no no (earn my trust first); no offer this turn']};
  if(twoLayer&&(b?.hardLimit||b?.humanReview==='safety'||hardLimitFromText(lower)))return handoff('Safety review','Hard limit or safety concern in the latest fan message',{notify:{type:'safety',reason:'Hard limit or safety concern'}});
  // Owner rule: escalations notify the team and the AI keeps the chat; only refunds and chargebacks are handed over.
  if(twoLayer&&/\b(?:refund|chargeback|charge back|dispute the charge|my money back|charged twice|scam(?:med)?)\b/.test(lower))
    return handoff('Refund or chargeback','Refunds, chargebacks and payment disputes go to a person',{notify:{type:'refund',reason:'Refund, chargeback or dispute mentioned'}});
  // Owner (2026-10-11), situations on his words (server/scenarios.ts):
  // another creator or a promo account: no reply, the team sees it;
  if(twoLayer&&SPAM.test(lower))return handoff('Spam or promotion','A promo or spam message (shoutouts, another page, platform links): no reply; the team is told',{notify:{type:'spam',reason:'Promo or spam message'}});
  // a payment or a PPV that does not work: she reassures him, the team is told, no selling until it is sorted;
  // A payment or PPV problem needs something he could have opened or paid for; money words are an objection, not a fault (test
  // round 2026-10-13: "you know i can't unlock anything" before any PPV got "lemme check it for u rn, it'll get sorted").
  const moneyTalk=/\b(?:broke|afford|money|budget|paycheck|payday|cash|poor|expensive|cant spend|can'?t spend|get paid|funds)\b/.test(lower)||/\bcan'?t (?:unlock|buy|pay for) (?:anything|stuff|things|it all|any)\b/.test(lower);
  const somethingToOpen=(s.offers??[]).some(o=>o.price>0)||/\b(?:paid|charged|bought|card|payment|transaction|unlocked)\b/.test(lower);
  if(twoLayer&&PAYMENT_PROBLEM.test(lower)&&somethingToOpen&&!moneyTalk)return {stage:'quiet',beat:'reassure',scenario:'payment',heatCeiling:Math.min(3,(s.sessionHeat??0)+1),reasons:[...reasons,'Payment or PPV not working: she reassures him and the team is told; no selling until it is sorted'],notify:{type:'payment',reason:'He says a payment or a PPV is not working'}};
  // rude to her (an insult, not dirty talk): a playful, firm boundary once; again this session and she goes quiet;
  const rude=s.abuse?.session===s.sessionId?(s.abuse?.count??0):0;
  if(twoLayer&&rude>=2&&!ASKS_TO_BUY.test(lower))return {stage:'quiet',beat:'aftercare',blocked:'Rude again: she goes quiet for this session',reasons:[...reasons,`Rude to her ${rude} times this session: she goes quiet until his next session`]};
  if(twoLayer&&ABUSE.test(lower))return {stage:'quiet',beat:'reassure',scenario:'boundary',heatCeiling:Math.min(3,(s.sessionHeat??0)+1),reasons:[...reasons,'He was rude to her: a playful, firm boundary; no selling this message']};
  // unhappy with what he just bought: she makes it right (the next one is better), before the complaint path.
  const recentBuy=!!s.lastUnlockAt&&now-s.lastUnlockAt<24*3600_000;
  if(twoLayer&&recentBuy&&REMORSE.test(lower))return {stage:'heated',beat:'reassure',scenario:'remorse',heatCeiling:Math.min(3,(s.sessionHeat??0)+1),reasons:[...reasons,'Unhappy with what he just unlocked: she makes it right (the next one is better); no new drop this message']};
  // A push on the price of the PPV he is waiting on is haggling, never a complaint (rule scan 2026-10-12: "nah thats not worth it"
  // got a reassurance and a team alert instead of her playful hold).
  const waitingPpv=s.pendingOfferId?(s.offers??[]).find(o=>o.messageId===s.pendingOfferId&&o.status==='sent'):undefined;
  const pricePush=twoLayer&&!!waitingPpv&&haggleOf(text,b?.haggle,waitingPpv.price)!=='none';
  if(twoLayer&&!pricePush&&(b?.intent==='complaint'||b?.humanReview==='complaint'||/\b(?:frustrated|annoying|annoyed|disappointed|disappointing|not worth it)\b/.test(lower)&&ABOUT_HER.test(lower)))
    return {stage:'quiet',beat:'reassure',heatCeiling:Math.min(3,(s.sessionHeat??0)+1),reasons:[...reasons,'Complaint: the AI reassures (no selling this turn) and the team is notified'],notify:{type:'complaint',reason:'The fan is unhappy'}};
  let serviceUnavailable:ServiceType|undefined;
  const keywordService=serviceFromText(lower);
  // A service needs a service request (or its keywords); asking to see more content is never a service.
  if(twoLayer&&(b?.intent==='service_request'||b?.humanReview==='service'||keywordService!=='none')){
    const asked=b&&b.serviceType!=='none'?b.serviceType:keywordService;
    const type:ServiceType|'unknown'=asked==='none'?'unknown':asked;
    if(type==='unknown')return {stage:'service',beat:'service',reasons:[...reasons,'Unclear custom request: the AI asks what they have in mind and the team is notified'],serviceRequest:{type:'unknown'},notify:{type:'custom_request',reason:'Unclear custom request'}};
    if(config.restrictions?.[type]===true){
      const ratePerMin=type==='videocalls'?config.rates?.videocallPerMin:type==='customVideos'?config.rates?.customVideoPerMin:undefined;
      return {stage:'service',reasons:[...reasons,`${type} is switched on: the AI says yes and collects details; the team is notified to fulfil it`],beat:'service',serviceRequest:{type,ratePerMin},notify:{type:'service',reason:`${type} requested`,serviceType:type,ratePerMin}};
    }
    serviceUnavailable=type;reasons.push(`${type} is switched off: the AI never offers it`);
  }

  // 4. Vulnerability, declines and quiet. Money talk ("can't afford", "money's tight", "broke till payday") is an objection, not a
  // stop (owner, 2026-10-11: many sales come from fans who say it; they do not trust her yet): she stays playful, no stress, he
  // would love it, the waiting PPV stays open; no new drop on that message, and the funnel goes on at her pacing. Distress and
  // intoxication come first as support (even when he also says no), for the rest of the session; the keyword check backs up the Brain.
  const vulnerable=b&&b.vulnerability!=='none'?b.vulnerability:vulnerabilityFromText(lower);
  if(twoLayer&&vulnerable==='financial')return {stage:s.pendingOfferId?'awaiting_unlock':s.stage||'rapport',beat:'objection',heatCeiling:Math.min(3,Math.max(1,s.sessionHeat??0)),
    reasons:[...reasons,'Money talk is an objection (owner rule): playful, no stress, he would love it, the waiting PPV stays open; no new drop on this message']};
  if(twoLayer&&vulnerable!=='none')return {stage:'quiet',beat:'support',reasons:[...reasons,`Vulnerability signal (${vulnerable}): no offers`]};
  if(twoLayer&&s.vulnerableSession&&s.vulnerableSession===s.sessionId)return {stage:'quiet',beat:'support',reasons:[...reasons,'The fan mentioned distress or intoxication earlier this session: no offers']};
  // Owner rule 2026-10-11: a time waster with 3 sessions in a row and no buy gets mass messages only; she answers only an ask to buy.
  const read0=readFan(s,conv.fan,config);
  if(twoLayer&&read0.tier==='timewaster'&&(s.noBuySessions??0)>=3&&!ASKS_TO_BUY.test(lower)&&!(b?.certainty==='clear'&&['curious','ready'].includes(b.offerInterest)))
    return {stage:'backoff',beat:'aftercare',blocked:'Mass messages only: a time waster, 3 sessions in a row without buying',reasons:[...reasons,`Time waster, ${s.noBuySessions} sessions in a row without a buy: mass messages only; she answers only if he asks to buy`]};
  if(twoLayer&&(b?.offerInterest==='declined'||b?.intent==='decline'))return {stage:'backoff',beat:'aftercare',reasons:[...reasons,'The latest fan message said no: no selling on this message; she tries again later, within his cap']};
  if(s.cold>=p.coldThreshold)return {stage:'backoff',beat:'aftercare',reasons:[...reasons,`${s.cold} quiet turns reached the ${p.coldThreshold} turn threshold`]};

  // 5. Stage and pacing.
  const pending=!!s.pendingOfferId;
  const heated=twoLayer?(s.heatedSinceResolve??0):s.hot;
  // What she may send climbs with the chat, and with what he already bought (a buyer who keeps buying but never sexts is not
  // stuck at soft content: policy walk 2026-10-11): one step above either.
  const boughtHeat=Math.max(0,...(s.offers??[]).filter(o=>o.status==='unlocked').flatMap(o=>o.mediaIds.map(id=>catalog.find(m=>m.id===id)?.heat??1)));
  // Explicit still needs a heated chat: buying alone opens up to suggestive.
  const ceilingRaw=twoLayer?Math.min(3,Math.max((s.sessionHeat??0)+1,Math.min(2,boughtHeat+1))):3;
  // Aggressiveness (Selling) never moves the Funnel pacing numbers; it sets how hard she sells within them: how long she
  // waits past them for a fan who is not heated, and (from 2.00×) one more try after an ignored PPV this session.
  const wait=patience(config.aggroMult),unwarmedAt=Math.ceil(wait*p.firstPpvFloor),calmAt=Math.ceil(wait*p.hotTurns);
  // Negotiation: after he lets a PPV go, a milder, cheaper version once this session (not at Relaxed, not for buyers unless
  // allowed). Funnel pacing holds: it waits the same heated turns as any next paid step, at every Aggressiveness level.
  const neg=negotiationOf(config),level=voiceLevelOf(config.aggroMult);
  const fanRead=read0;
  // The PPV he let go last this session (ignored or said no): a cheaper version follows it for a fan who never bought.
  const ignoredOffer=(s.offers??[]).filter(o=>o.sessionId===s.sessionId&&(o.status==='unpurchased'||o.status==='declined')&&o.deal!=='negotiation'&&!o.replaced).at(-1);
  // Not buying right now (owner rule 2026-10-11; the Director decides, server/director.ts salesTries): after a PPV he let go she
  // chats a bit (the heated turns) and tries again with a different item, up to his cap (whale 3, buyer 2, new sub 1, time waster
  // 0); past it she chats a little more, wraps up warmly and goes quiet for the session.
  const nb=twoLayer?salesTries(s,fanRead,config,b):undefined;
  const lastGone=(s.offers??[]).filter(o=>o.sessionId===s.sessionId&&(o.status==='unpurchased'||o.status==='declined')&&!o.replaced).at(-1);
  // The first try after a let-go is a cheaper, milder item for everyone (owner 2026-10-11, her chats: a past buyer's follow-up
  // was cheaper 89% of the time and sold 63%); the next tries are other items at the step's price.
  const neverBought=(s.purchases??0)===0;
  const downsell=!!nb&&!nb.stopped&&!!ignoredOffer&&!pending&&!!config.vaultAutoSelect&&heated>=p.hotTurns&&!(s.offers??[]).some(o=>o.sessionId===s.sessionId&&o.deal)
    ;
  // A calm fan who let one go gets his next try after the calm wait, like a calm buyer (rule scan 2026-10-12: it waited for flirty
  // turns he never sends, so his tries per fan type and her wrap-up never came, and his script stood still).
  const calmRetry=twoLayer&&!!lastGone&&lastGone.status==='unpurchased'&&heated<p.hotTurns&&s.turns-(lastGone.resolvedTurn??s.turns)>=calmAt;
  const retry=!downsell&&!!nb&&!nb.stopped&&!pending&&(heated>=p.hotTurns||calmRetry);
  // A payment or PPV that did not work this session pauses selling until it is sorted (a purchase lifts it; his next session too).
  const paymentIssue=twoLayer&&s.paymentIssueSession===s.sessionId;
  const sessionBlocked=paymentIssue||(twoLayer?!!nb?.stopped:s.declinedSession===s.sessionId||s.unpurchasedSession===s.sessionId);
  if(paymentIssue)reasons.push('He had a payment or PPV problem this session: no selling until it is sorted');
  // "Turns before first PPV" is how long she warms a fan up (D2'): at that point the first offer needs a warmed-up fan
  // (any heat this session or buying interest); a fan who never warms up is offered at `unwarmedAt` (twice the setting at 1.00×).
  // The Director (server/director.ts): he warms up when he has flirted back enough this session (by Aggressiveness and his chat
  // style: GFE takes it slower, transactional needs none), or shows buying interest; one "ur hot" no longer counts. A time
  // waster gets no calm-fan fallback: he buys on his own interest. Pacing numbers stay the minimums.
  const need=flirtsNeeded(level,fanRead.style);
  const intent=(s.interestTurns??0)>0||['curious','ready'].includes(b?.offerInterest??'');
  // He got sexual this session (heat 2+): a strong signal on its own; light flirts (heat 1) have to add up.
  const explicit=(s.sessionHeat??0)>=2;
  // How she opens the selling (owner 2026-10-11; server/director.ts openerLane): her free teaser first (a script's free step, or
  // a vault Free item with confirmed PPVs), at about her pace (her chats: his 11th message, randomly in a range); then the first
  // PPV rides it a few messages later; a hot fan gets both early (from the rapport turns), a fan who is just chatting gets the
  // PPV at a natural moment between the floor and its cap without waiting for him to flirt. Each fan keeps his own rhythm.
  const plan=openerPlan(s,b,fanRead,{rapportTurns:p.rapportTurns,firstPpvFloor:p.firstPpvFloor,cap:unwarmedAt,aggro:config.aggroMult},fanSeed(conv));
  const lane=twoLayer?plan.lane:'normal',opening=twoLayer&&!s.firstOfferSent&&!pending,freebieAt=plan.freebieAt,pairGap=plan.pairGap;
  const sinceFreebie=s.freebie?s.turns-s.freebie.turn:0;
  if(opening)reasons.push(`Opening (the Director): ${plan.why}`);
  // Scripts first, in order (one at a time): the first script he qualifies for opens with its own free step; while one is
  // ahead of him no vault freebie competes (its pair would not come next). Policy walk 2026-10-11: a later script started at
  // hello while the first one's freebie waited, and nothing was sold.
  const runningScript=scripts.find(sc=>scriptInProgress(sc,conv,s,config,catalog));
  const firstScript=runningScript??scripts.find(sc=>{
    if(!scriptAudienceEligible(sc,conv,now)||!sc.aiMode||s.progress[sc.id]?.endedAt)return false;
    const rem=scriptRemaining(sc,s.progress[sc.id]);
    return rem.some(t=>t.price>0||t.media.length)&&scriptMediaResolves(rem,catalog,conv,config);
  });
  const scriptFreebie=opening&&!s.freebie&&!!firstScript&&!s.progress[firstScript.id]?.lastSentAt&&firstScript.templates[0]?.price===0&&!!firstScript.templates[0]?.media.length&&(!conv.platform||templateMedia(firstScript.templates[0],catalog,true).length>0);
  const vaultFreebie=opening&&!s.freebie&&!firstScript?freebieFor(conv,config,catalog,scripts,now,Math.min(3,(s.sessionHeat??0)+1)):undefined;
  const freebieWaits=!!(scriptFreebie||vaultFreebie);
  // A fan who is not warm gets her free one only after rapport and her own flirt (owner 2026-10-12: "it shifted to teasing when it was
  // clearly just building rapport"; "rapport, then flirting, then warm enough"): his warmth, her first flirt (the Director opens it once
  // she knows him), or the first-PPV setting as the latest point.
  const opened=plan.warmEnough||(s.fanProfile?.probes??0)>0||s.turns>=p.firstPpvFloor;
  const freebieReady=freebieWaits&&fanRead.tier!=='timewaster'&&s.turns>=freebieAt&&opened;
  // A time waster (owner rule 2026-10-11) gets one PPV at the floor each session, warmed up or not: she does not chat for free.
  const waster=twoLayer&&fanRead.tier==='timewaster';
  const warmed=!twoLayer||intent||waster||explicit||(s.heatedSinceResolve??0)>=need;
  const floorMet=s.turns>=p.firstPpvFloor&&(warmed||s.turns>=unwarmedAt);
  const wasterReady=waster&&!pending&&!(s.offers??[]).some(o=>o.sessionId===s.sessionId&&o.source!=='mass')&&s.turns-(s.sessionTurn0??0)>=p.firstPpvFloor;
  // A GFE fan takes it slow: about half again the heated turns between PPVs.
  const hotTurns=twoLayer&&fanRead.style==='gfe'?Math.ceil(p.hotTurns*1.5):p.hotTurns;
  // An eager buyer asking for the next one gets it sooner, but she still sexts first (owner 2026-10-13, "for realism"): half the
  // Funnel pacing, at least 2 heated turns (pacing 4 → 2, 6 → 3), never straight away.
  // Owner (2026-10-13, after the auto-fan QA): only when his own words ask for more ("send another", "what else u got"); "unlocked",
  // "wow" or the Brain reading him as keen never cut the Funnel pacing short.
  const askingNext=twoLayer&&s.firstOfferSent&&!s.pendingOfferId&&ASKS_FOR_MORE.test(lower)&&!JUST_BOUGHT.test(lower);
  const eagerHot=Math.min(hotTurns,Math.max(2,Math.ceil(hotTurns/2))),eagerNext=askingNext&&heated>=eagerHot&&heated<hotTurns;
  // The same rule for the next step: a buyer who stays calm (no heat) is offered again after `calmAt` messages.
  const calmRepeat=twoLayer&&s.firstOfferSent&&!pending&&s.offers?.at(-1)?.status==='unlocked'&&heated<hotTurns&&s.turns-(s.lastOfferTurn??0)>=calmAt;
  // Rapport until it turns flirty (owner QA 2026-10-12: "it shows up as tease when it's in the rapport phase"): past the Rapport turns,
  // tease starts once he warms up (flirts, asks, engages warmly) or she opens it herself (her free one, or his own point for it).
  const warmedUp=(s.sessionHeat??0)>=1||(s.hot??0)>=2||(s.interestTurns??0)>0||!!s.freebie||s.turns>=p.firstPpvFloor||(s.fanProfile?.probes??0)>0;
  const stage=s.cold>0?'quiet':pending?'awaiting_unlock':s.firstOfferSent?(heated<hotTurns&&!calmRepeat&&!eagerNext?'heated':'offer_ready'):floorMet?'offer_ready':s.turns>=p.rapportTurns&&warmedUp?'tease':'rapport';
  // In rapport she teases at most, however explicit he is (owner flag 2026-10-12: "too soon, she's not supposed to sext").
  const ceiling=stage==='rapport'?Math.min(2,ceilingRaw):ceilingRaw;
  if(eagerNext&&stage==='offer_ready')reasons.push(`He is eager for the next one: it comes after ${eagerHot} heated turn${eagerHot===1?'':'s'} instead of the usual ${hotTurns}`);
  // A locked offer the fan keeps letting sit is nudged for NUDGE_TURNS messages; then she just chats (it stays open).
  const nudgeWindow=nudgeTurns(config.aggroMult),nudgedEnough=pending&&s.turns-(s.lastOfferTurn??0)>nudgeWindow;
  const beat=stage==='awaiting_unlock'&&nudgedEnough?'build':beatFor(stage,!!s.payoffDue);
  reasons.push(`Turn ${s.turns}; rapport ${p.rapportTurns}; first paid offer ${p.firstPpvFloor}`);
  if(pending)reasons.push('A paid offer is locked: no new paid step or attachment until it is unlocked, declined or goes unpurchased');
  if(stage==='awaiting_unlock'&&nudgedEnough)reasons.push(`The locked offer was nudged for ${nudgeWindow} messages (sales pressure): stop nudging and just chat`);
  else if(s.cold>0)reasons.push('Quiet branch: no new media while the fan is quiet');
  else if(calmRepeat)reasons.push(`Calm buyer: ${s.turns-(s.lastOfferTurn??0)} messages since the last purchase (${calmAt} for a calm buyer at ${(config.aggroMult??1).toFixed(2)}× aggressiveness) opens the next paid step`);
  else if(s.firstOfferSent&&heated<hotTurns&&!eagerNext)reasons.push(`Heated turns: ${heated} of ${hotTurns} toward the next paid step${hotTurns>p.hotTurns?' (GFE: takes it slow)':''}`);
  if(twoLayer)reasons.push(`Fan: ${TIER_LABELS[fanRead.tier]} (${fanRead.tierWhy}) · ${STYLE_LABELS[fanRead.style]} (${fanRead.styleWhy})${!s.firstOfferSent?`; first PPV after ${need} flirty message${need===1?'':'s'} from him this session (${s.heatedSinceResolve??0} so far)${intent?', or now: he shows interest':explicit?', or now: he got sexual':''}`:''}`);
  if(nb)reasons.push(`Not buying: ${nb.why}`);
  else if(sessionBlocked)reasons.push('Selling paused for this session (declined or unpurchased offer)');
  const classified=s.lastEngagement!=='unknown'&&(!twoLayer||b?.certainty==='clear');
  if(!classified)reasons.push('Latest fan turn is unclassified or uncertain; no paid offer');
  if(twoLayer)reasons.push(`Brain: ${b?.intent??'awaiting evaluation'}; heat ${b?.heat??0} (ceiling ${ceiling}); interest ${b?.offerInterest??'unknown'}`);
  // The first PPV: after her freebie when there is one (a few of his turns later; right after his reaction when he is hot);
  // a hot fan from the rapport turns; a fan who is just chatting at his own moment between the floor and its cap.
  const dropAt=plan.dropAt;
  const afterFreebie=!s.freebie||sinceFreebie>=(lane==='hot'?1:pairGap);
  // Warm enough (the Director): from the Rapport turns, no fixed floor. After her free one, its PPV rides it at the Director's
  // pace (owner 2026-10-12: "the first PPV at message 16 is dumb, it needs to be dynamic"); the floor stays the latest point for a
  // fan who never warms up.
  const hotReady=opening&&lane==='hot'&&plan.warmEnough&&s.turns>=p.rapportTurns,chatReady=opening&&lane==='chatting'&&s.turns>=dropAt;
  const pairReady=opening&&!!s.freebie&&afterFreebie&&lane!=='chatting';
  const firstReady=!s.firstOfferSent&&!freebieWaits&&afterFreebie&&(floorMet||hotReady||chatReady||pairReady);
  if(opening&&freebieWaits&&!freebieReady)reasons.push(`Opening (${lane}): her free teaser comes first, at about message ${freebieAt}`);
  if(opening&&s.freebie&&!afterFreebie)reasons.push(`Opening (${lane}): her free teaser went out ${sinceFreebie} message${sinceFreebie===1?'':'s'} ago; the first PPV follows it after ${lane==='hot'?1:pairGap}`);
  if(!s.firstOfferSent&&s.turns>=p.firstPpvFloor&&!floorMet)reasons.push(`First-PPV floor reached but the fan has not warmed up yet: keep building (offered anyway at message ${unwarmedAt}, ${(config.aggroMult??1).toFixed(2)}× aggressiveness)`);
  if(retry)reasons.push('Another try after the PPV he let go: a different item');
  if(downsell)reasons.push(neverBought?'He has never bought: the follow-up try is a milder, cheaper item':'He let the last PPV go: the first try is a milder, cheaper item (her chats: 63% sold)');
  // Back for a new session: she warms him up again before that session's first PPV (her chats: about 6 of his turns, never
  // on his first message back); the Director sets the point.
  const sessionPpv=(s.offers??[]).some(o=>o.sessionId===s.sessionId&&o.source!=='mass');
  const returning=twoLayer&&s.firstOfferSent&&!sessionPpv&&(s.sessionNumber??1)>1;
  const rewarmed=!returning||s.turns-(s.sessionTurn0??0)>=plan.rewarmAt;
  if(returning&&!rewarmed)reasons.push(`Back for a new session: she warms him up first (${s.turns-(s.sessionTurn0??0)} of ${plan.rewarmAt} messages; her chats: about 6)`);
  const nextReady=((s.firstOfferSent&&(heated>=hotTurns||calmRepeat||eagerNext||(retry&&calmRetry)))||wasterReady)&&rewarmed;
  if(wasterReady)reasons.push('Time waster: one PPV at the first-PPV floor this session, warmed up or not');
  // A proactive drop lands on a warm moment: the latest message flirts or shows interest. A calm fan at `unwarmedAt` is the exception.
  // Never on a turn that needs an answer first: "are you real?", a correction or a complaint.
  // A fan saying goodnight or leaving is let go warmly: no drop on the way out.
  const leaving=twoLayer&&(/^\s*(?:good ?)?(?:night|nite|nighty)\b|\b(?:nighty night|sweet dreams)\b/.test(lower)||/\b(?:good ?night|gn|gotta go|got to go|gtg|have to go|heading to (?:bed|sleep|work)|going to (?:bed|sleep)|talk (?:to (?:you|u) )?(?:later|tomorrow|tmrw)|ttyl|bye+)\b/.test(lower));
  if(leaving)reasons.push('The fan is leaving: say goodbye warmly, no drop');
  // Off-platform asks (socials, other apps, other payment) get an answer first, never a drop.
  const offPlatform=/\b(?:snap(?:chat)?|insta(?:gram)?|whats ?app|telegram|kik|discord|cash ?app|venmo|paypal|zelle|your number|ur number|gamer ?tag|psn|xbox|steam|(?:ur|your|whats? ?(?:ur|your)) tag|add (?:u|you|me))\b/.test(lower);
  // A direct question about her or them needs an answer first, too (live benchmark s15/s18: drops that ignored the question).
  const serious=leaving||offPlatform||['identity_question','correction','complaint','decline','question'].includes(b?.intent??'');
  // A try after a PPV he ignored needs no warm moment; after a "no" it waits until he flirts again.
  const ignoredLast=lastGone?.status==='unpurchased';
  // Her first PPV rides her freebie or his own moment (her chats: 63% of her drops follow a plain message): no flirt needed then.
  const opener=firstReady&&(!!s.freebie||chatReady||hotReady);
  const moment=!twoLayer||(!serious&&(askingNext||(b?.heat??0)>=1||['curious','ready'].includes(b?.offerInterest??'')||(!s.firstOfferSent&&s.turns>=unwarmedAt)||calmRepeat||wasterReady||opener||(retry&&ignoredLast)||(downsell&&ignoredLast)));
  if((firstReady||nextReady)&&!moment)reasons.push('Pacing allows a drop, but the latest message is not a warm moment: keep building');
  // Past his cap: she chats a few more messages, wraps up (once), then no reply for the session until an unlock or an ask to buy.
  if(nb?.quiet&&!ASKS_TO_BUY.test(lower))return {stage:'backoff',beat:'aftercare',blocked:'Not buying right now: she went quiet for this session',reasons:[...reasons,'She wrapped up: no reply until he unlocks something, asks to buy, or comes back next session'],notBuying:notBuyingView(nb,fanRead)};
  if(nb?.windDown&&!serious)return {stage:'backoff',beat:'aftercare',windDown:true,heatCeiling:ceiling,reasons:[...reasons,'She wraps up warmly for now (no offer, no nudge)'],notBuying:notBuyingView(nb,fanRead)};
  const paidReady=classified&&!pending&&s.cold===0&&!sessionBlocked&&!serviceUnavailable&&(firstReady||nextReady)&&moment;
  if(firstReady&&paidReady)reasons.push('Proactive first PPV: the first-PPV message floor is reached');
  const buyingRequest=twoLayer&&b?.certainty==='clear'&&b.intent==='purchase_request'&&b.offerInterest==='ready';
  const exceptionReady=buyingRequest&&!s.firstOfferSent&&!pending&&!serviceUnavailable;
  const excluded=excludedContentTerms(text);
  const requestTerms=!!b?.requestedContent.terms.length;
  // Only asking to see her ("show me more", "let me see ur pussy"): when nothing matches his exact words, the next set goes out.
  const seeHerOnly=requestTerms&&b!.requestedContent.terms.every(t=>SEE_HER.has(t.toLowerCase()));
  let requestFallback=false,noSubstitute=false;
  const steps=config.funnelSteps?.length?config.funnelSteps:DEFAULT_LADDER;
  const reoffer=reofferableMedia(s);
  // Media on an unfinished step of a script this fan is eligible for is sold only through that script (its order, delay and saved price).
  // Once the script stalled for him (gone 8+ hours, owner rule 2026-10-11) its unsent media are fresh vault drops again.
  const scriptOwned=new Set(scripts.filter(script=>scriptAudienceEligible(script,conv,now)).flatMap(script=>scriptRemaining(script,s.progress[script.id]).flatMap(t=>t.media.map(m=>m.id))));
  const usable=(m:Media)=>!isService(m)&&heatOk(m,ceiling)&&(!s.seenMediaIds.includes(m.id)||reoffer.has(m.id));

  // 5b. Negotiation (owner flow 2026-10-12, Selling → Negotiation), on his haggle signal while a PPV waits (haggleOf):
  //  - he names a price or asks for a deal: she negotiates at once. His number: she meets him in the middle (within $5 of the
  //    price she just takes it). No number: "fine… just for u", resent halfway to her lowest (he never has to name a price).
  //  - he only complains ("so expensive"): she holds the price playfully ("lol im worth it"); her nudges on it count as holds
  //    too. After her holds (by Aggressiveness: 1, 2, 3, 3) she gives in with the halfway price on his next message.
  //  - her deal sits through one nudge, or he pushes back again: one final price, his number or her lowest. Never lower.
  // Money trouble ("i'm broke") is never haggling: an objection with no new price (above). Everyone negotiates unless she
  // switched Deals for buyers off; after a deal there is no cheaper version this session (downsell, below).
  const open=pending?(s.offers??[]).find(o=>o.messageId===s.pendingOfferId&&o.status==='sent'):undefined;
  const sig:Haggle=open?haggleOf(text,b?.haggle,open.price):'none',offered=sig==='names_price'?offeredPrice(text):undefined;
  const round=open?.deal==='negotiation'?(open.round??1):0,holds=open?.holds??0,holdsNeeded=holdsFor(config.aggroMult);
  // He wrote without buying or pushing back (and nothing else needs an answer first): her holds are done, she moves. When he says
  // he is buying it ("opening now", "fine i'll unlock it"), she never drops the price on him (auto-fan QA 2026-10-13: "opening
  // now" got a $30 deal): she waits for the unlock and nudges.
  const buying=b?.intent==='purchase_request'||BUYING_NOW.test(text);
  const sat=!!open&&sig==='none'&&!buying&&!serious&&!sessionBlocked&&s.cold===0&&!(b?.vulnerability&&b.vulnerability!=='none');
  const givesIn=round===0&&!!open?.haggled&&holds>=holdsNeeded&&sat,finalDue=round===1&&holds>=1&&sat;
  if(neg.enabled&&open&&twoLayer&&!serviceUnavailable&&(sig!=='none'||givesIn||finalDue)){
    const list=open.listPrice??open.price,low=lowestPrice(list,neg),items=open.mediaIds.map(id=>catalog.find(m=>m.id===id)).filter((m):m is Media=>!!m);
    const base={stage:'negotiation',beat:'negotiate' as Beat,heatCeiling:ceiling};
    const firm=(why:string):Decision=>({...base,reasons:[...reasons,`Negotiation: ${why}: a playful firm no`],negotiation:{kind:'firm',listPrice:list,offered}});
    const hold=(why:string):Decision=>({...base,reasons:[...reasons,`Negotiation: ${why}`],negotiation:{kind:'hold',listPrice:list,holds:holds+1,of:holdsNeeded,round}});
    // A deal on a script step stays that step: buying it moves the script on, letting it go passes the step (owner rule 2026-10-11).
    const deal=(price:number,kind:'deal'|'accept',why:string,final=price<=low):Decision=>({...base,reasons:[...reasons,`Negotiation: ${why}`],
      negotiation:{kind,price,listPrice:list,offered,final,round:round+1,...(sig==='none'?{ignored:true}:{})},
      offer:{price,media:items,ladderIndex:open.ladderIndex,origin:'negotiation',replaces:open.messageId,listPrice:list,hisPrice:offered??open.hisPrice,...(open.scriptId?{scriptId:open.scriptId,templateId:open.templateId}:{})}});
    // Buyers negotiate too unless she switched Deals for buyers off (owner flag 2026-10-12, a $25 PPV and "so expensive." from a
    // fan with one buy: "its suppose to go into negotiations mode").
    if((s.purchases??0)>0&&!neg.forBuyers)return firm('he already buys at her prices (Deals for buyers is off)');
    if(!items.length||round>=2||open.price<=low)return firm(open.price<=low?'this is already her lowest price':'she already gave him her final price');
    if(round===0){
      if(sig==='complaint'&&holds<holdsNeeded)return hold(`he complains about the price: she holds it playfully (hold ${holds+1} of ${holdsNeeded}, ${level})`);
      if(offered!==undefined){
        if(open.price-offered<=5&&offered>=low)return deal(offered,'accept',`he offered $${offered}, within $5 of $${open.price}: she takes it`);
        const middle=dealPrice((list+offered)/2,low,open.price);
        return deal(middle,'deal',`he offered $${offered}: she meets him in the middle at $${middle} (her lowest $${low})`);
      }
      const half=dealPrice((list+low)/2,low,open.price);
      return deal(half,'deal',sig==='asks_deal'?`he asks for a deal: "fine… just for u" at $${half} (halfway to her lowest $${low})`
        :`after ${holds} playful hold${holds===1?'':'s'} she gives in: "fine… just for u" at $${half} (halfway to her lowest $${low})`);
    }
    // Round 1: her deal is out. He pushes again, or let it sit through a nudge: one final price, his number or her lowest.
    const fin=Math.max(low,offered??open.hisPrice??low);
    if(fin>=open.price)return firm('she already came down for him');
    return deal(fin,fin===(offered??open.hisPrice)?'accept':'deal',`${sig==='none'?'he let her deal sit':'he pushes again'}: her final price $${fin}${fin===low?' (her lowest)':' (his number)'}; never lower`,true);
  }

  // 6. A specific request: the relevant approved item, at its own script price when a script carries it (D1, OPUS-007).
  if(!manual&&requestTerms&&(paidReady||exceptionReady)){
    for(const script of scripts){
      if(!scriptAudienceEligible(script,conv,now))continue;
      if(scriptCursor(script,s.progress[script.id]).pending)continue;
      const candidates=scriptRemaining(script,s.progress[script.id]).filter(t=>t.price>=ENGINE_DEFAULTS.ppvPriceFloor);
      for(const template of candidates){
        const media=approved(templateMedia(template,catalog,!!conv.platform),config).filter(m=>m.approved!==false&&usable(m));
        const hit=media.length?matchRequestedMedia(media.map(m=>({...m,approved:true})),config,conv,[],now,text,{ceiling,allowSeen:reoffer}):undefined;
        if(!hit)continue;
        if(template.price>=500&&config.humanChatters)return handoff('High-value offer','Requested item is a $500+ script step');
        reasons.push(exceptionReady&&!paidReady?'Clear request for a specific approved item: first-PPV floor exception (D1)':'Requested item is a saved script step; its saved price applies');
        return {stage:'offer',beat:'drop',heatCeiling:ceiling,reasons:[...reasons,`Selected ${script.name} / ${template.name}`],script,template,
          offer:{price:template.price,media,scriptId:script.id,templateId:template.id,stepIndex:script.templates.indexOf(template),origin:'requested_content',reoffer:media.some(m=>reoffer.has(m.id))},
          displacedScriptId:displacedOpener(scripts,conv,config,catalog,now)};
      }
    }
    const requested=config.vaultAutoSelect?matchRequestedMedia(catalog.filter(m=>!scriptOwned.has(m.id)&&!m.free),config,conv,scripts,now,text,{ceiling,allowSeen:reoffer}):undefined;
    const at=ladderPosition(s,steps,spendAnchor(conv,config,steps)),step=steps[at];
    if(requested&&step?.kind==='ppv'&&(step.priceUsd??0)>=ENGINE_DEFAULTS.ppvPriceFloor){
      if(step.priceUsd!>=500&&config.humanChatters)return handoff('High-value offer','High-value requested collection');
      reasons.push(exceptionReady&&!paidReady?'Clear request for a specific approved item: first-PPV floor exception (D1)':'Requested catalog item at the current ladder step');
      return {stage:'offer',beat:'drop',heatCeiling:ceiling,reasons,offer:{price:step.priceUsd!,media:[requested],origin:'requested_content',ladderIndex:at,reoffer:reoffer.has(requested.id)},displacedScriptId:displacedOpener(scripts,conv,config,catalog,now)};
    }
    if(seeHerOnly){requestFallback=true;reasons.push('He asks to see her (no item matches his exact words): the next step goes out, her script first, else the ladder, captioned with only what is in it');}
    else{
      reasons.push('No approved item matches the specific request; nothing is substituted');
      // Nothing of hers covers it, no script step and no vault item (owner 2026-10-12: "he might ask for a custom request, thats
      // where the custom request come from"; Chat E: his custom video ask got the next ladder PPV instead): a custom request.
      // Only when he asks for content (not a price question). With vault auto-select off her script steps are all she sells (they
      // were searched above), so an order ("can i get a vid of u…", "make me…", "custom") is a custom request too; a catalog
      // question ("do you have mountain photos?") still follows pacing (owner 2026-10-12, scripts only for launch: a custom ask
      // got her next script PPV).
      const customAsk=twoLayer&&b?.intent==='content_request'&&(!!config.vaultAutoSelect||CUSTOM_ORDER.test(lower));
      const kind:ServiceType=/\b(?:vids?|videos?|clips?|film(?:ed|ing)?|recording)\b/i.test(lower)?'customVideos':'customPhotos';
      if(customAsk&&config.restrictions?.[kind]===true){
        const ratePerMin=kind==='customVideos'?config.rates?.customVideoPerMin:undefined;
        return {stage:'service',beat:'service',reasons:[...reasons,`Custom request: none of her items has what he asked for, and ${kind} is switched on, so the AI says yes and collects the details; the team is notified`],
          serviceRequest:{type:kind,ratePerMin},notify:{type:'service',reason:`${kind} requested`,serviceType:kind,ratePerMin}};
      }
      if(customAsk){noSubstitute=true;serviceUnavailable??=kind;
        reasons.push(`Custom request: ${kind} is switched off, so the AI never offers it, and no script step or ladder PPV goes out in its place this message`);}
    }
  }

  // Continuity (owner 2026-10-11): when he bought the last PPV this session, the next one picks up from it.
  const lastResolved=(s.offers??[]).filter(o=>o.sessionId===s.sessionId&&o.source!=='mass'&&o.status!=='sent').at(-1);
  const lastItem=lastResolved?.status==='unlocked'?catalog.find(m=>m.id===lastResolved.mediaIds[0]):undefined;
  const afterBuy=lastItem?[lastItem.name,lastItem.description].filter(Boolean).join(': ')||undefined:undefined;
  // 6b. The cheaper version after a PPV he let go: a different item no spicier than that one, at her lowest price for that step.
  // Before the script's next step (owner rule 2026-10-11: a new sub's follow-up try is cheaper, never a pricier script step).
  if(paidReady&&downsell&&ignoredOffer){
    const list=ignoredOffer.listPrice??ignoredOffer.price,price=lowestPrice(list,neg),last=Math.max(0,...ignoredOffer.mediaIds.map(id=>catalog.find(m=>m.id===id)?.heat??1));
    const pick=approved(catalog,config).filter(m=>(!twoLayer||m.approved===true)&&!m.free&&usable(m)&&!ignoredOffer.mediaIds.includes(m.id)&&!scriptOwned.has(m.id)&&(m.heat??1)<=last&&catalogAudienceEligible(m,scripts,conv,now))
      .sort((x,y)=>(y.heat??1)-(x.heat??1))[0];
    if(pick&&price>=ENGINE_DEFAULTS.ppvPriceFloor&&price<list)return {stage:'offer',beat:'drop',heatCeiling:ceiling,reasons:[...reasons,`Negotiation: a cheaper version at $${price} (he let the $${list} one go)`],
      offer:{price,media:[pick],ladderIndex:ignoredOffer.ladderIndex,origin:'downsell',listPrice:list},negotiation:{kind:'downsell',price,listPrice:list}};
  }
  // 7. Script Center in saved order (first eligible wins), one script at a time: while he is in one, the others wait their turn.
  const current=manual?undefined:scripts.find(script=>scriptInProgress(script,conv,s,config,catalog));
  let openerWaits:Script|undefined;
  // He is asking for it (owner QA 2026-10-12: "I was the eager fan constantly showing buying signals; the AI played hard to get and
  // never sent the first PPV": a script's 15-min delay between steps held it for 8 of his turns). The delay spaces steps that come
  // on their own; a fan who asks never waits on it. Pacing still gates every paid step.
  // Any warm signal counts, a flirt included (owner 2026-10-12: "don't delay on warm signals"; a flirty fan waited 8 turns on the
  // script timer between her free pic and its PPV).
  const askingNow=ASKS_TO_BUY.test(lower)||(twoLayer&&((b?.heat??0)>=1||b?.certainty==='clear'&&(['curious','ready'].includes(b.offerInterest)||['purchase_request','content_request','offer_question'].includes(b.intent))));
  // A script aimed at one of his lists comes before a general one (owner 2026-10-12, a whale who is also a new subscriber: "the
  // whale chat are not starting with $35?"); within each group, her Script Center order.
  const forHim=(x:Script)=>x.rules.fanLists.length>0&&onAnyList(conv.fan,x.rules.fanLists);
  const ordered=[...scripts].sort((a,b)=>Number(forHim(b))-Number(forHim(a)));
  for(const script of ordered){
    if(manualScriptId&&script.id!==manualScriptId)continue;
    const reject=(why:string)=>reasons.push(`${script.name}: ${why}`);
    if(!script.active){reject('inactive');continue;}
    if(noSubstitute&&!manual){reject('he asked for something none of her items has: no script step goes out in its place');continue;}
    if(manual?!script.manualMode:!script.aiMode){reject('mode disabled');continue;}
    if(!manual){
      if(!script.templates.length||!script.templates.some(t=>t.media.length)){reject('AI readiness needs templates and media');continue;}
      if(script.rules.fanLists.length&&!onAnyList(conv.fan,script.rules.fanLists)){reject('fan-list mismatch');continue;}
      // The window only gates the start: the script he is in finishes outside it (owner rule 2026-10-11).
      if(current?.id!==script.id&&!scriptHoursOpen(script,conv,now)){reject('outside fan-local hours or timezone unknown');continue;}
    }
    const progress=s.progress[script.id],cursor=scriptCursor(script,progress);
    // Owner rule 2026-10-11: he was gone 8+ active hours mid-script, so it stalled and ended for him; nothing from it is re-sent
    // ("he will know it's a refill").
    if(!manual&&progress?.endedAt){reject('stalled: he was gone 8+ hours mid-script, so it ended for him; nothing is re-sent');continue;}
    if(!manual&&!scriptMediaResolves(scriptRemaining(script,progress),catalog,conv,config)){reject('no media for this platform');continue;}
    if(current&&current.id!==script.id){reject(`waits its turn: he is in ${current.name} (one script at a time)`);continue;}
    if(openerWaits&&openerWaits.id!==script.id){reject(`waits its turn: ${openerWaits.name} opens first (scripts in order)`);continue;}
    if(cursor.pending){reject('awaiting confirmed unlock');continue;}
    if(cursor.finished||!cursor.template){reject('sequence finished');continue;}
    if(!manual&&!askingNow&&script.rules.customDelays.enabled&&progress?.lastSentAt&&now<progress.lastSentAt+script.rules.customDelays.seconds*1000){reject('custom delay not elapsed');continue;}
    if(!manual&&askingNow&&script.rules.customDelays.enabled&&progress?.lastSentAt&&now<progress.lastSentAt+script.rules.customDelays.seconds*1000)reasons.push(`${script.name}: he is asking for it, so its next step does not wait on the ${Math.round(script.rules.customDelays.seconds/60)}-min delay`);
    // Its own new media, or (content tags, vault auto-select) a fresh vault item that fits when its own was already sent.
    const stepMedia=(template:Template)=>{
      // Her own steps go out on pacing whatever the chat's heat (owner 2026-10-12: "doesnt it follow the scripts and initiate"):
      // she picked the items and the order, and she warms him up toward them herself. The heat rule stays for what the AI picks.
      const own=approved(templateMedia(template,catalog,!!conv.platform),config).filter(m=>!isService(m)&&(!s.seenMediaIds.includes(m.id)||reoffer.has(m.id)));
      if(own.length||!template.creatorTags.length||!config.vaultAutoSelect)return {media:own};
      const tags=new Set(template.creatorTags.flatMap(contentWords));
      const pick=approved(catalog,config).filter(m=>m.approved===true&&usable(m)&&catalogAudienceEligible(m,scripts,conv,now)&&!excludedMedia(m,excluded)).find(m=>[...mediaWords(m)].some(w=>tags.has(w)));
      return pick?{media:[pick],tagged:pick}:{media:own};
    };
    // Owner rule 2026-10-11: a step whose media he already has (bought, or seen in a mass message or another drop) is done;
    // the next step follows (it used to stay stuck on that step for good).
    let step:{template:Template;media:Media[];tagged?:Media}|undefined;
    // Owner (script check 2026-10-12, settled 2026-10-13): a step with its own fixed price under what he last paid is skipped (a whale
    // who just paid $80 is not offered $12); steps her Funnel steps price already climb.
    const lastPaid=[...(s.offers??[])].filter(o=>o.status==='unlocked').sort((a,b)=>(b.resolvedAt??0)-(a.resolvedAt??0))[0]?.price??0;
    for(const t of script.templates.slice(cursor.index).filter(t=>!cursor.done.has(t.id))){
      if(!manual&&t.price>0&&!t.autoPriced&&lastPaid>0&&t.price<lastPaid){reasons.push(`${script.name} / ${t.name}: $${t.price} is under the $${lastPaid} he last paid: skipped`);continue;}
      const found=stepMedia(t);
      if(!found.media.length&&hasStepMedia(t,s.seenMediaIds)){reasons.push(`${script.name} / ${t.name}: he already has its media: skipped as done`);continue;}
      step={template:t,...found};break;
    }
    if(!step){reject('sequence finished (he already has the media of the steps left)');continue;}
    const template=step.template,media=step.media;
    if(pending&&(template.media.length||template.price>0)){reject('a paid offer is locked; no attachment or paid step');continue;}
    if(!manual&&s.cold>0&&template.media.length){reject('quiet branch: no new media offer');continue;}
    if(template.price>0&&!manual&&!paidReady){reject('paid pacing gate not reached');continue;}
    if(template.price>0&&template.price<ENGINE_DEFAULTS.ppvPriceFloor){reject('below paid price floor');continue;}
    if(templateMedia(template,catalog,!!conv.platform).some(isService)){reject('Operator fulfillment required');continue;}
    if(step.tagged)reasons.push(`${script.name}: content tags chose ${step.tagged.name??step.tagged.id}`);
    if(template.price>0&&!media.length){reject('no new approved media for paid template');continue;}
    if(template.media.length&&!media.length){reject('media is disallowed or already sent');continue;}
    if(!manual&&template.price>=500&&config.humanChatters)return handoff('High-value offer','Offer is $500 or more');
    // Her script's free first step is her freebie (owner 2026-10-11: "we create the moments ourselves"): it goes out at his
    // opening moment (early when he is hot), never as a hello; the script's PPVs follow it.
    const freeOpener=twoLayer&&!manual&&template.price===0&&media.length>0&&!s.firstOfferSent&&!progress?.lastSentAt;
    if(freeOpener&&(!freebieReady||serious)){reject(`its free first step waits for his opening moment (about message ${freebieAt}, ${lane})`);openerWaits=script;continue;}
    // A free step later on (the next script's teaser after one ended, or a free step mid-script) never lands on his first message
    // back or on a message that needs an answer first (rule scan 2026-10-12: a second script's free pic went out on "hey" after 9 h).
    if(!manual&&!freeOpener&&template.price===0&&media.length>0&&(!rewarmed||serious)){reject(rewarmed?'its free step waits: this message needs an answer first':'its free step waits until she has warmed him up again this session');continue;}
    return {stage:template.price>0?'offer':freeOpener?'tease':stage,beat:template.price>0?'drop':freeOpener?'build':beat,heatCeiling:ceiling,serviceUnavailable,reasons:[...reasons,`Selected ${script.name} / ${template.name}${freeOpener?` (her free opener, ${lane})`:''}`],script,template,...(freeOpener?{freebie:{leadsTo:[],scriptId:script.id}}:{}),
      offer:template.price>0||media.length?{price:template.price,media,scriptId:script.id,templateId:template.id,stepIndex:script.templates.indexOf(template),reoffer:media.some(m=>reoffer.has(m.id)),
        // The script's first PPV after its free step continues that teaser (freebies work in pairs).
        ...(template.price>0&&!s.firstOfferSent&&s.freebie?.scriptId===script.id&&teaserOf(s,catalog)?{pairOf:teaserOf(s,catalog)}:template.price>0&&afterBuy?{afterBuy}:{})}:undefined};
  }
  if(manual)return {stage,beat,reasons:[...reasons,'Selected manual script is not eligible']};

  // 7b. Her free teaser from the vault (no script free step for him): it opens the selling; its PPVs follow.
  if(vaultFreebie&&freebieReady&&!serious&&s.cold===0&&!sessionBlocked)
    return {stage:'tease',beat:'build',heatCeiling:ceiling,freebie:{leadsTo:vaultFreebie.leadsTo},reasons:[...reasons,`Opening (${lane}): her free teaser "${vaultFreebie.item.name??vaultFreebie.item.id}" (it leads to ${vaultFreebie.leadsTo.length} PPV${vaultFreebie.leadsTo.length===1?'':'s'})`],
      offer:{price:0,media:[vaultFreebie.item],origin:'freebie'}};
  // 8. Vault auto-select along the PPV ladder. Scripts have priority (owner rule 2026-10-11): while his script's next step is
  // not due yet, the ladder drops at most one extra item after that script's last step, then she keeps building until it is.
  // After a script's freebie, its own next step is the first PPV (freebies work in pairs): no extra vault drop before it.
  const pairScript=!s.firstOfferSent&&s.freebie?.scriptId?scripts.find(sc=>sc.id===s.freebie!.scriptId&&scriptInProgress(sc,conv,s,config,catalog)):undefined;
  const held=paidReady&&config.vaultAutoSelect?pairScript??scriptHoldsLadder(scripts,conv,s,config,now,catalog):undefined;
  if(pairScript&&paidReady)reasons.push(`${pairScript.name}: her free step opened it; its next step is the first PPV`);
  if(held===pairScript&&held){const p=s.progress[held.id],wait=held.rules.customDelays.enabled&&p?.lastSentAt?Math.ceil((p.lastSentAt+held.rules.customDelays.seconds*1000-now)/60000):0;
    reasons.push(wait>0?`${held.name}: its paid step waits on the script's ${Math.round(held.rules.customDelays.seconds/60)}-min delay between steps (about ${wait} min more): keep it hot until then`:`${held.name}: its paid step comes next`);}
  else if(held)reasons.push(`${held.name}: its next step is not due yet and one extra drop already went out since its last step: keep building until the step is due`);
  if(paidReady&&config.vaultAutoSelect&&!held){
    const at=ladderPosition(s,steps,spendAnchor(conv,config,steps)),step=steps[at];
    if(at>s.ladderIndex)reasons.push(spendAnchor(conv,config,steps)>([...(s.offers??[])].reverse().find(o=>o.status==='unlocked')?.price??0)
      ?`Big spender ($${Math.round(Math.max(conv.fan.spentUsd??0,0))} on her page): the ladder starts at step ${at+1}`:`Ladder starts at step ${at+1}: never below the $${steps[at-1]?.priceUsd} he paid last`);
    if(step?.kind==='chat')return {stage:'chat',beat:'build',heatCeiling:ceiling,reasons:[...reasons,'Conversation-only ladder step'],ladderChatIndex:at};
    if(step?.kind==='ppv'&&(!requestTerms||requestFallback)){
      const themes=new Set((config.fetishes??[]).flatMap(contentWords));
      // Heat climbs with the price: step k of n aims at an even share of her heat range (her hottest items wait for the
      // top steps), never above the chat's heat ceiling; the closest heat wins (live audit: a $60 step got a milder item).
      const sellable=approved(catalog,config).filter(m=>!twoLayer||m.approved===true);
      const ppvSteps=steps.filter(x=>x.kind==='ppv').length||1,rank=steps.slice(0,at+1).filter(x=>x.kind==='ppv').length;
      const target=Math.min(ceiling,Math.ceil(Math.max(1,...sellable.map(m=>m.heat??1))*rank/ppvSteps));
      const taste=new Set(s.taste??[]);
      const ranked=sellable
        .filter(m=>!m.free&&usable(m)&&!scriptOwned.has(m.id)&&catalogAudienceEligible(m,scripts,conv,now)&&!excludedMedia(m,excluded))
        // "Fits him" (owner 2026-10-11): near the step's heat, the item closest to what he asked for and what he bought comes first.
        .map((m,index)=>{const off=Math.abs((m.heat??1)-target);return {m,index,fresh:s.seenMediaIds.includes(m.id)?0:1,fit:off<=1?[...itemWords(m)].filter(w=>taste.has(w)).length:0,theme:[...mediaWords(m)].filter(w=>themes.has(w)).length,heat:m.heat??0,off};})
        .sort((a,c)=>c.fresh-a.fresh||c.fit-a.fit||c.theme-a.theme||a.off-c.off||c.heat-a.heat||a.index-c.index);
      if(ranked[0]?.fit)reasons.push(`Fits him: ${ranked[0].m.name??ranked[0].m.id} matches what he asked for or bought`);
      // The PPV her freebie led to comes first (its pair, in the order the team confirmed), at this step's price.
      // Its pair may be one step spicier than a calm chat (the freebie warmed him up); explicit only once he is heated.
      const paired=(s.freebie?.leadsTo??[]).map(id=>sellable.find(m=>m.id===id)).find((m):m is Media=>!!m&&!m.free&&!isService(m)&&heatOk(m,Math.max(ceiling,2))&&!s.seenMediaIds.includes(m.id)&&!scriptOwned.has(m.id)&&catalogAudienceEligible(m,scripts,conv,now)&&!excludedMedia(m,excluded));
      const pick=paired??ranked[0]?.m,price=step.priceUsd??0;
      const pairOf=paired?teaserOf(s,catalog):undefined;
      // Heat climbs with the price for the fan too: a milder item than the one he last bought, at a higher price, reads as
      // worth less (live audit 2026-10-10T23-49: $45 for a hoodie pic after $30 leggings). While a hotter new item waits only on
      // the chat's heat, she warms him up toward it; a calm buyer, or one past the wait, gets the milder item rather than nothing.
      const lastBought=[...(s.offers??[])].reverse().find(o=>o.status==='unlocked'),lastHeat=Math.max(0,...(lastBought?.mediaIds??[]).map(id=>catalog.find(m=>m.id===id)?.heat??0));
      const hotter=pick&&(pick.heat??1)<lastHeat&&!calmRepeat&&s.turns-(s.lastOfferTurn??0)<p.hotTurns+calmAt
        ?sellable.filter(m=>!isService(m)&&!s.seenMediaIds.includes(m.id)&&!scriptOwned.has(m.id)&&(m.heat??1)>=lastHeat&&catalogAudienceEligible(m,scripts,conv,now)&&!excludedMedia(m,excluded)).sort((a,c)=>(a.heat??1)-(c.heat??1))[0]:undefined;
      if(hotter)return {stage:'heated',beat:'build',heatCeiling:ceiling,upcoming:{media:[hotter]},reasons:[...reasons,`Heat climbs with the price: the next item (heat ${hotter.heat??1}) is hotter than this chat so far, so she warms him up first instead of selling a milder one for $${price}`]};
      if(pick&&price>=500&&config.humanChatters)return handoff('High-value offer','High-value ladder step');
      if(pick&&price>=ENGINE_DEFAULTS.ppvPriceFloor)return {stage:'offer',beat:'drop',heatCeiling:ceiling,reasons:[...reasons,paired?`The PPV her free teaser led to, at ladder step ${at+1}`:`Catalog selection at ladder step ${at+1}`],offer:{price,media:[pick],ladderIndex:at,reoffer:reoffer.has(pick.id),...(pairOf?{pairOf}:afterBuy?{afterBuy}:{})}};
      // Everything left is hotter than this chat allows (a calm buyer who already has the milder sets): she warms him up toward the
      // mildest of them instead of going quiet on a buyer (policy walk 2026-10-12: a calm whale got nothing for 9+ turns at heat 0).
      // Explicit still waits for his heat; the chat stays the gate.
      const warmer=pick?undefined:sellable.filter(m=>!m.free&&!isService(m)&&!s.seenMediaIds.includes(m.id)&&!scriptOwned.has(m.id)&&(m.heat??1)>ceiling&&catalogAudienceEligible(m,scripts,conv,now)&&!excludedMedia(m,excluded)).sort((a,c)=>(a.heat??1)-(c.heat??1))[0];
      if(warmer)return {stage:'heated',beat:'build',heatCeiling:ceiling,upcoming:{media:[warmer]},reasons:[...reasons,`Everything left is hotter than this chat (next: heat ${warmer.heat??1}): she warms him up toward it before it can be sent`]};
    }
    reasons.push('No eligible new catalog item / ladder step');
  }

  // 9. Conversation turn, with the free-page VIP mention when relevant (G2: after an unlock this session, on request,
  // or when the fan asks for more and nothing is left to sell here).
  const vipHandle=config.pageRole==='free'?config.vipPage?.handle:undefined;
  const askingForMore=twoLayer&&['content_request','purchase_request','offer_question'].includes(b?.intent??'');
  // Not just because he bought (owner QA 2026-10-12: "my vip page is @miavale btw" right after his first unlock, "wtf"): only when
  // he asks for it, or he wants more and nothing is left to sell on this page; never on her thank-you.
  const vipMention=vipHandle&&!pending&&s.vipMentionSession!==s.sessionId&&beat!=='payoff'&&!s.payoffDue&&(/\b(?:vip|exclusive|more of you|more content)\b/.test(lower)||(askingForMore&&!sellableLeft(conv,config,scripts,catalog)))?vipHandle:undefined;
  if(vipMention)reasons.push('Free page: mention the VIP page once this session');
  return {stage,beat:serviceUnavailable?'service':leaving&&beat==='build'?'aftercare':beat,heatCeiling:ceiling,serviceUnavailable,vipMention,reasons:[...reasons,'Continue conversation without a new offer']};
}

/**
 * Look-ahead for the build-up: the paid step the same policy would choose if the pacing gate were open now.
 * Script order, templates, ladder, approval, audience and the heat ceiling all still apply; only the turn and
 * heated-turn gates are assumed met. Bridging starts in the Tease stage (Rapport turns) and never while an
 * offer is locked, after a decline, in quiet/support, or in any handoff/blocked state.
 */
function upcomingStep(creator:Creator,conv:Conversation,scripts:Script[],catalog:Media[],now:number,decision:Decision):Decision['upcoming'] {
  if(decision.offer||decision.handoff||decision.blocked||decision.serviceRequest||decision.serviceUnavailable)return undefined;
  if(!['tease','heated','offer_ready','chat'].includes(decision.stage)||decision.beat!=='build')return undefined;
  const cfg=effectiveFor(creator.config,conv),p=pacing(cfg),peek=structuredClone(conv);
  const s=normalizeState(peek.state);
  if(s.pendingOfferId||s.cold>0||s.signalMode!=='two_layer'||!s.brain)return undefined;
  // As if the gate were open: past the floor, and he has flirted enough for the Director (and a GFE fan's slower pace).
  const need=flirtsNeeded(voiceLevelOf(cfg.aggroMult),readFan(s,conv.fan,cfg).style);
  // (and past her build-up after a free one: its PPV is what comes next)
  s.turns=Math.max(s.turns,p.firstPpvFloor,(s.freebie?.turn??0)+12);s.heatedSinceResolve=Math.max(s.heatedSinceResolve??0,Math.ceil(p.hotTurns*1.5),need);
  s.lastEngagement=s.lastEngagement==='unknown'?'neutral':s.lastEngagement;
  s.brain={...s.brain,certainty:'clear',intent:'casual',offerInterest:'none',requestedContent:{...s.brain.requestedContent,terms:[]}};
  const next=selectAction(creator,peek,scripts,catalog,now,undefined,'');
  if(!next.offer||next.offer.price<=0||!next.offer.media.length)return undefined;
  return {stepName:next.template?.name,caption:next.template?.aiMode?next.template.message||undefined:undefined,media:next.offer.media};
}

/** Prospect state is derived from saved settings and persisted events, never invented by the LLM. */
/** Stacked AI voice notes: a thank-you right after a purchase and, on "sometimes", now and then in a sweet moment.
 * Never with an offer, a service request, a handoff or a follow-up, never on an explicit turn outside a thank-you, and
 * never within 5 messages of the last one. */
function voiceNoteFor(config:AIConfig,conv:Conversation,s:ReturnType<typeof normalizeState>,d:Decision):boolean {
  const mode=config.voiceNotes??'off';
  if(mode==='off'||conv.platform?.kind!=='stacked')return false;
  if(d.offer||d.handoff||d.blocked||d.serviceRequest||d.serviceUnavailable||d.followup)return false;
  if(s.turns-(s.lastVoiceTurn??-99)<5)return false;
  if(d.beat==='payoff')return true;
  return mode==='sometimes'&&['build','warm_up'].includes(d.beat??'')&&(d.heatCeiling??3)<=2&&(s.aiMessages??0)%7===3;
}
export function decide(creator:Creator,conv:Conversation,saved:Script[],catalog:Media[],now:number,manualScriptId?:string,latestFanText?:string):Decision {
  // Steps left to her Funnel steps get this fan's price first, so every rule below sees a real price.
  const scripts=pricedScripts(saved,conv,effectiveFor(creator.config,conv));
  const picked=selectAction(creator,conv,scripts,catalog,now,manualScriptId,latestFanText),config=effectiveFor(creator.config,conv),p=pacing(config),s=normalizeState(structuredClone(conv.state));
  // Not buying right now (server/director.ts salesTries): shown in the Why panel; past his cap nothing is built toward.
  if(!picked.notBuying&&s.signalMode==='two_layer'){const read=readFan(s,conv.fan,config),nb=salesTries(s,read,config,s.brain);if(nb)picked.notBuying=notBuyingView(nb,read);}
  // He asks for something free or for proof she is real right now: the writer says a playful no (a drop this turn still goes).
  // Between her freebie and its PPV she builds it up around the pic she showed him (owner 2026-10-11).
  if(!picked.offer&&s.freebie&&!s.firstOfferSent&&s.signalMode==='two_layer'){const shown=catalog.find(m=>m.id===s.freebie!.mediaId);picked.buildFrom=shown?.name??shown?.description??'the pic you showed him';}
  if(!picked.scenario&&s.signalMode==='two_layer'&&FREEBIE.test(latestFanText??'')){picked.scenario='freebie';picked.reasons.push('He asks for something free or for live proof: a playful no; never a pic taken for him now');}
  const upcoming=manualScriptId||picked.notBuying?.stopped?undefined:upcomingStep(creator,conv,scripts,catalog,now,picked);
  const twoLayer=s.signalMode==='two_layer',heated=twoLayer?(s.heatedSinceResolve??0):s.hot;
  // After the last script step (and the vault, when auto-select is on) there is nothing to tease: the writer must not promise more.
  const nothingLeft=twoLayer&&!manualScriptId&&!picked.offer&&!s.pendingOfferId&&!picked.handoff&&!picked.blocked&&!sellableLeft(conv,config,scripts,catalog);
  if(nothingLeft)picked.reasons.push('Nothing left to sell this fan: no promise or tease of more content');
  // Sales pressure decides which of her messages push toward the sale (spread evenly over the stretch); pacing still decides
  // when a sale can happen. The k-th message counts from the drop while one is locked, otherwise over the conversation.
  // While one is locked the count starts after the message that follows the drop: the drop itself just brought it up, and
  // nudges never come two in a row, so the first nudge is the second message after it (at 1.00× that is the only one).
  const k=picked.beat==='tease_unlock'?s.turns-(s.lastOfferTurn??0)-1:s.turns;
  // He says he wants it ("im ready", "send it", "ill pay") while one waits: she always points him to it; that answers him.
  const wantsIt=picked.beat==='tease_unlock'&&!!s.pendingOfferId&&(READY_TO_BUY.test(requestText(conv,latestFanText).toLowerCase())||['ready','curious'].includes(s.brain?.offerInterest??'')||['purchase_request','offer_question','content_request'].includes(s.brain?.intent??''));
  const push=['tease_unlock','build','payoff'].includes(picked.beat??'')?(wantsIt||pushesAt(config.aggroMult,k)):undefined;
  if(wantsIt)picked.reasons.push('He says he wants it: point him to the waiting PPV (answering him, not a nudge)');
  // Her nudge on a PPV he complained about, or on her deal, is one of her playful holds (owner 2026-10-12): it counts toward
  // giving in (or toward her final price) and is worded as one, with no new price.
  const held=push&&!wantsIt&&!picked.negotiation&&negotiationOf(config).enabled?(s.offers??[]).find(o=>o.messageId===s.pendingOfferId&&o.status==='sent'&&(o.deal==='negotiation'?(o.round??1)===1:!!o.haggled)):undefined;
  if(held){
    const round=held.deal==='negotiation'?1:0,need=round?1:holdsFor(config.aggroMult),n=(held.holds??0)+1;
    picked.negotiation={kind:'hold',listPrice:held.listPrice??held.price,holds:n,of:need,round};
    picked.reasons.push(`Negotiation: her nudge holds the price playfully (hold ${n} of ${need}${round?', on her deal':''})`);
  }
  const voiceNote=voiceNoteFor(config,conv,s,picked);
  if(voiceNote)picked.reasons.push('Sent as an AI voice note (voice notes setting)');
  // A hand-off that waits for chatter hours: the AI keeps him; the engine tells the team once.
  const whale=picked.handoff||picked.blocked?undefined:handoffDue(s,conv.fan,config,now),hours=whalesOf(config).chatterHours;
  const whaleWaiting=whale?.due&&!whale.open&&hours?`Whale hand-off waits for chatter hours (${hoursLabel(hours)}): ${whale.why}. The AI keeps him until then`:undefined;
  if(whaleWaiting)picked.reasons.push(whaleWaiting);
  const decision:Decision={...picked,...(whaleWaiting?{whaleWaiting}:{}),...(upcoming?{upcoming}:{}),...(nothingLeft?{nothingLeft}:{}),...(push===undefined?{}:{push}),...(voiceNote?{voiceNote}:{})};
  const phase=s.firstOfferSent||s.pendingOfferId?'selling':decision.stage==='rapport'?'rapport':s.turns>=p.firstPpvFloor?'selling':'tease';
  const lastScriptId=Object.entries(s.progress).sort((a,b)=>b[1].lastSentAt-a[1].lastSentAt)[0]?.[0];
  const activeScript=decision.script??scripts.find(script=>script.id===lastScriptId);
  let position:ProspectState['position'];
  if(activeScript){const index=decision.template?activeScript.templates.findIndex(t=>t.id===decision.template!.id):scriptCursor(activeScript,s.progress[activeScript.id]).index;position={source:'script',name:activeScript.name,step:Math.min(index+1,activeScript.templates.length),total:activeScript.templates.length,completed:index>=activeScript.templates.length};}
  else if(config.vaultAutoSelect){const steps=config.funnelSteps?.length?config.funnelSteps:DEFAULT_LADDER;position={source:'ladder',name:'PPV ladder',step:Math.min(s.ladderIndex+1,steps.length),total:steps.length,completed:s.ladderIndex>=steps.length};}
  const nextAction:ProspectState['nextAction']=decision.stage==='paused'?'paused':decision.handoff||decision.blocked?'handoff':decision.stage==='backoff'?'backoff':s.pendingOfferId?'wait_for_unlock':decision.offer&&decision.offer.price>0?'offer':'chat';
  return {...decision,funnel:{phase:decision.offer&&decision.offer.price>0?'selling':phase,stage:decision.stage,label:STAGE_LABELS[decision.stage]??decision.stage,engagement:s.lastEngagement??(s.cold>0?'cold':s.hot>0?'warm':'neutral'),firstOfferSent:s.firstOfferSent,pendingUnlock:!!s.pendingOfferId,confirmedPurchases:s.purchases,thresholds:{rapportTurns:p.rapportTurns,firstPpvFloor:p.firstPpvFloor,hotTurns:p.hotTurns,coldThreshold:p.coldThreshold},remaining:{teaseTurns:Math.max(0,p.rapportTurns-s.turns),firstOfferMessages:s.firstOfferSent?0:Math.max(0,p.firstPpvFloor-s.turns),heatedTurns:s.firstOfferSent?Math.max(0,p.hotTurns-heated):0,coldTurnsBeforeBackoff:Math.max(0,p.coldThreshold-s.cold)},position,nextAction,heat:s.heat,heatCeiling:decision.heatCeiling,beat:decision.beat,session:s.sessionId}};
}
export function interpolate(text:string,fan:Conversation['fan'],fallback='babe'){return text.replace(/\{name\}/g,fan.nickname||fan.name||fallback);}
/** The prices a negotiation reply may say: the deal price, plus the list price on a deal or an accepted offer (anchoring). */
export function sayablePrices(d:Pick<Decision,'negotiation'>|undefined):number[]{
  const n=d?.negotiation;if(n?.price===undefined)return [];
  return n.kind==='deal'||n.kind==='accept'?[...new Set([n.price,...(n.listPrice&&n.listPrice>n.price?[n.listPrice]:[])])]:[n.price];
}
/** The reply with the prices this negotiation lets her say masked, for the money check (every other price still fails it). */
export function withoutDealPrices(content:string,d:Pick<Decision,'negotiation'>|undefined):string {
  return sayablePrices(d).reduce((text,price)=>{const n=String(price).replace('.','\\.');return text.replace(new RegExp(`\\$\\s?${n}(?:\\.00)?(?!\\d)|\\b${n}\\s?(?:bucks|dollars)\\b`,'gi'),'that');},content);
}
export function validateReply(content:string,recent:Message[],sensitive:string[]=[]):string|undefined {
  if(!content.trim())return 'Empty reply';
  const offered=content.replace(/\b(?:nothing(?:'?s)?|not|no|never|aint|isnt|isn't|dont|don't|do not|doesnt|doesn't|wont|won't|cant|can't|cannot)\s+(?:\w+\s+){0,3}(?:for\s+)?free\b|\bfree\s+(?:\w+\s+){0,2}\w*\s*\?/gi,'');
  if(/(?:\$|€|£)\s*\d|\b\d+(?:\.\d+)?\s*(?:dollars|usd|eur)\b/i.test(content)||/\b(?:for free|free (?:content|photos?|videos?|sets?|calls?|customs?)|no charge|on the house)\b/i.test(offered))return 'Prices and free promises belong in offer metadata';
  if(/https?:\/\/|\b\S+@\S+\.\S+\b/i.test(content))return 'External links/contact details require operator review';
  const hit=sensitive.find(word=>word.trim()&&content.toLowerCase().includes(word.toLowerCase()));if(hit)return `Sensitive phrase: ${hit}`;
  const normalized=content.toLowerCase().replace(/\s+/g,' ').trim();
  if(recent.filter(m=>m.role!=='fan').slice(-5).some(m=>m.content.toLowerCase().replace(/\s+/g,' ').trim()===normalized))return 'Repeated reply';
  return safety(content);
}
