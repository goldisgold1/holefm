// Chat loop doctor (plan Task 9; Imperium step 4.6 "a written troubleshooting doctor"): every lost chat is tagged with where it died
// and which layer of the bot that points at. Lost = he has been silent 7 days after the last message (GUESS). Counts and ids only.
// Code-change trigger (Vincent Nov 22 "when do we actually change the code"): when one layer is the top loss 3 weekly reviews in a
// row with 5+ lost chats, it becomes ONE code proposal on the weekly page. The loop never changes code; an approved proposal is a
// build task (it must pass the test set, then go to 10% of fans first).
import type {Store} from '../store.ts';
import type {Conversation,Message} from '../../shared/types.ts';
import {isRealFan} from '../live-learning.ts';
import {judgedChat,pathAt,salesOf} from './attribution.ts';
import {isWhale,load} from './scoreboard.ts';
import {readFan} from '../director.ts';
import {normalizeState} from '../ledger.ts';
import {openProposals,propose,type Proposal} from './proposals.ts';
import {DAY,N,stat,type BrainLight,type BrainWeek,type Layer,type LostTag,type Path} from './types.ts';
import {weekOf} from './summary.ts';
import {BRAIN_UNCERTAIN_SHARE} from '../sales-watch.ts';

export interface Lost {conversationId:string;creatorId:string;tag:LostTag;layer:Layer;diedAt:number;path:Path;lostUsd:number;fanMsgs:number}
export const LAYER_OF:Record<LostTag,Layer>={no_reply:'Delivery',quiet_after_buying:'Director',haggle_lost:'Director',offer_ignored:'Funnel',rapport_stall:'Writer'};
const KIND='chat_lost',SILENT=7*DAY,NO_REPLY=6*3_600_000,WEEKS=3,MIN_LOST=5;

export function lostChats(store:Store,creatorId:string,now:number):Lost[] {
  const out:Lost[]=[];
  for(const conv of store.all<Conversation>('conversation',creatorId).filter(isRealFan)){
    // FIX1202 C-CB04 (Vincent Nov 29: chat numbers "only apply to stacked"): lost chats are judged Stacked chats only; a derived row
    // left from an earlier run on a Telegram or flagged chat is cleared (it is a count the next run rebuilds, not chat data).
    if(!judgedChat(conv)){store.remove(KIND,conv.id);continue;}
    const msgs=store.byConversation<Message>('message',conv.id).sort((a,b)=>a.at-b.at);const last=msgs.at(-1);
    if(!last||!msgs.some(m=>m.role==='fan')||now-last.at<SILENT){store.remove(KIND,conv.id);continue;}
    const lastFan=[...msgs].reverse().find(m=>m.role==='fan')!,offers=(conv.state?.offers??[]).filter(o=>o.price>0).sort((a,b)=>a.sentAt-b.sentAt),lastOffer=offers.at(-1);
    const sales=salesOf(conv,msgs,store.byConversation<{messageId:string;at:number;price:number;simulated:boolean}>('purchase',conv.id)),lastSale=sales.at(-1);
    let tag:LostTag;
    if(last.role==='fan'&&!msgs.some(m=>m.role!=='fan'&&m.at>last.at&&m.at-last.at<=NO_REPLY))tag='no_reply';
    else if(lastSale&&lastSale.at<lastFan.at&&!offers.some(o=>o.sentAt>lastSale.at))tag='quiet_after_buying';
    else if(lastOffer&&((lastOffer as {haggled?:boolean}).haggled||lastOffer.status==='declined'))tag='haggle_lost';
    else if(lastOffer&&lastOffer.status!=='unlocked')tag='offer_ignored';
    else if(!offers.length)tag='rapport_stall';
    else tag='quiet_after_buying';
    const row:Lost={conversationId:conv.id,creatorId,tag,layer:LAYER_OF[tag],diedAt:last.at,path:pathAt(conv,msgs,last.at),
      lostUsd:lastOffer&&lastOffer.status!=='unlocked'?Number(lastOffer.price)||0:0,fanMsgs:msgs.filter(m=>m.role==='fan').length};
    store.put(KIND,conv.id,row,creatorId);out.push(row);
  }
  const wk=weekOf(now),counts:Partial<Record<LostTag,number>>={};
  for(const l of out.filter(l=>l.diedAt>=wk-SILENT))counts[l.tag]=(counts[l.tag]??0)+1;
  store.put('meta',`chat_loop_lost_week:${creatorId}:${wk}`,{week:wk,counts},creatorId);
  return out;
}
export function worst(store:Store,creatorId:string,from:number,n=5):Lost[] {
  return store.all<Lost>(KIND,creatorId).filter(l=>l.diedAt>=from).sort((a,b)=>b.lostUsd-a.lostUsd||b.fanMsgs-a.fanMsgs).slice(0,n);
}

/** One code proposal per layer that was the top loss 3 weekly snapshots in a row with 5+ lost chats in them. */
export function codeProposals(store:Store,creatorId:string,now:number):Proposal[] {
  const weeks=Array.from({length:WEEKS},(_,i)=>store.get<{counts:Partial<Record<LostTag,number>>}>('meta',`chat_loop_lost_week:${creatorId}:${weekOf(now)-i*7*DAY}`)?.counts);
  if(weeks.some(w=>!w))return [];
  const layerCounts=weeks.map(w=>{const by:Partial<Record<Layer,number>>={};for(const [t,n] of Object.entries(w!))by[LAYER_OF[t as LostTag]]=(by[LAYER_OF[t as LostTag]]??0)+(n??0);return by;});
  const top=layerCounts.map(by=>Object.entries(by).sort((a,b)=>(b[1]??0)-(a[1]??0))[0]?.[0] as Layer|undefined);
  const out:Proposal[]=[];
  for(const layer of new Set(top.filter((x):x is Layer=>!!x))){
    if(!top.every(t=>t===layer))continue;
    const total=layerCounts.reduce((a,by)=>a+(by[layer]??0),0);if(total<MIN_LOST)continue;
    if(openProposals(store,creatorId).some(p=>p.kind==='code'&&p.layer===layer))continue;
    const ids=store.all<Lost>(KIND,creatorId).filter(l=>l.layer===layer).map(l=>l.conversationId).slice(0,12);
    out.push(propose(store,{creatorId,kind:'code',layer,at:now,title:`${layer}: top reason chats were lost 3 weeks running (${total} chats)`,
      why:'Lines and settings did not fix it. A code fix must pass the test set, then go to 10% of fans first.',evidence:`lost chats: ${ids.join(', ')}`}));
  }
  return out;
}
export function lostStep(store:Store,creatorId:string,now:number){const l=lostChats(store,creatorId,now);codeProposals(store,creatorId,now);return l.length;}

// CHATLEARN PKG 1129 (Imperium step 4.6: a written doctor in a fixed order). Outside events first; then never worked vs sudden drop
// (sudden: what changed); then upstream (fans arriving) before downstream (her converting); then each layer from the lost chats.
// Judged Stacked chats only (attribution.judgedChat). Counts and plain words, never message text.
export interface DoctorStep {name:string;status:'ok'|'warn'|'red';facts:string[]}
const H=3_600_000,med=(xs:number[])=>{if(!xs.length)return null;const s=[...xs].sort((a,b)=>a-b),m=s.length>>1;return s.length%2?s[m]:(s[m-1]+s[m])/2;};
export function outsideFirst(store:Store,creatorId:string,now:number):{steps:DoctorStep[];headline:string} {
  const steps:DoctorStep[]=[],step=(name:string)=>{const s:DoctorStep={name,status:'ok',facts:[]};steps.push(s);return s;};
  const red=(s:DoctorStep,f:string)=>{s.status='red';s.facts.push(f);},warn=(s:DoctorStep,f:string)=>{if(s.status==='ok')s.status='warn';s.facts.push(f);};
  const stacked=store.all<Conversation>('conversation',creatorId).filter(c=>c.platform?.kind==='stacked'&&!c.playground);
  const judged=stacked.filter(judgedChat),flagged=stacked.filter(c=>!judgedChat(c));
  const msgsOf=new Map(stacked.map(c=>[c.id,store.byConversation<Message>('message',c.id)]));
  const botAt=(cs:Conversation[])=>cs.flatMap(c=>msgsOf.get(c.id)!.filter(m=>m.role==='ai'&&!!m.jobId).map(m=>m.at));
  const firstFan=(c:Conversation)=>Math.min(...msgsOf.get(c.id)!.filter(m=>m.role==='fan').map(m=>m.at));
  const hl:string[]=[];
  // 1 Outside events
  const o=step('Outside events'),sk=store.get<{lastPollAt?:number;liveSend?:boolean}>('meta','stacked');
  if(!sk?.lastPollAt)red(o,'Stacked sync has never polled');
  else{const m=Math.round((now-sk.lastPollAt)/60_000);if(m>30){red(o,`Stacked sync last polled ${m} min ago`);hl.push(`Stacked sync is ${m} min old`);}else o.facts.push(`Stacked sync polled ${m} min ago`);
    if(sk.liveSend===false)warn(o,'Stacked live sending is off');}
  const hb=store.get<{at:number}>('meta','sales_watch_heartbeat');if(hb){const h=Math.round((now-hb.at)/H);if(h>2)warn(o,`the sales watch last ran ${h} h ago`);}
  const lastJ=Math.max(0,...botAt(judged)),recentJ=botAt(judged).filter(t=>t>=now-14*DAY).length,recentF=botAt(flagged).filter(t=>t>=now-14*DAY).length;
  if(!lastJ){red(o,'the bot has never replied on a usable Stacked chat');hl.push('The bot has never replied on a usable Stacked chat');}
  else{const d=Math.floor((now-lastJ)/DAY);if(d>=2){const f=`The bot's last reply on a usable Stacked chat was ${d} days ago`;red(o,f);hl.push(f);}else o.facts.push(`the bot replied on a usable Stacked chat ${d} day(s) ago`);}
  if(recentF){const f=`its ${recentF} replies in the last 14 days went to Stacked chats flagged non-subscriber (${recentJ} to usable ones), which no rate counts`;if(!recentJ)red(o,f);else warn(o,f);hl.push(f);}
  const arrived=(from:number,to:number)=>judged.filter(c=>{const t=firstFan(c);return t>=from&&t<to;}).length;
  const wk=arrived(now-7*DAY,now),avg=[1,2,3,4].reduce((a,i)=>a+arrived(now-(i+1)*7*DAY,now-i*7*DAY),0)/4;
  o.facts.push(`traffic: ${wk} new usable Stacked chat(s) this week, ${Math.round(avg*10)/10} a week before`);if(avg>=2&&(wk<avg/2||wk>avg*2))warn(o,'traffic changed by half or more');
  const prices=(from:number,to:number)=>judged.flatMap(c=>(c.state?.offers??[]).filter(x=>x.price>0&&x.sentAt>=from&&x.sentAt<to).map(x=>x.listPrice??x.price));
  const pN=med(prices(now-14*DAY,now)),pP=med(prices(now-28*DAY,now-14*DAY));
  if(pN!==null&&pP!==null&&Math.abs(pN-pP)/pP>0.2)warn(o,`prices: median list price ${pN} vs ${pP} two weeks before`);
  // 2 Never worked or sudden drop
  const n=step('Never worked or sudden drop'),loaded=load(store,creatorId).filter(l=>judgedChat(l.conv));
  const sales=loaded.flatMap(l=>l.sales.filter(s=>s.at<=now)),ai=sales.filter(s=>s.seller==='ai');
  if(!ai.length)red(n,`never worked: the bot has not sold on a usable Stacked chat yet (${loaded.length} chats, ${botAt(judged).length} bot messages); people sold ${sales.length}`);
  else{const rec=ai.filter(s=>s.at>=now-28*DAY).length,prev=ai.filter(s=>s.at>=now-56*DAY&&s.at<now-28*DAY).length;
    if(prev>0&&rec===0){const ch=store.all<{at:number;variable:string}>('chat_change',creatorId).filter(c=>c.at>=now-28*DAY),ms=store.get<{at:number}>('meta','model_stack_2026_11_29');
      red(n,`sudden drop: ${prev} bot sales the 4 weeks before, 0 the last 4 weeks. What changed: ${ch.length} chat changes (${[...new Set(ch.map(c=>c.variable.split(':')[0]))].join(', ')||'none'})${ms&&ms.at>=now-28*DAY?', writer and Brain model switched':''}`);}
    else n.facts.push(`the bot sold ${ai.length} time(s); last 4 weeks ${rec}, the 4 before ${prev}`);}
  // 3 Upstream before downstream
  const u=step('Upstream before downstream'),a=arrived(now-28*DAY,now),b=arrived(now-56*DAY,now-28*DAY);
  const aiOffers=(from:number)=>judged.flatMap(c=>(c.state?.offers??[]).filter(x=>x.price>0&&x.sentAt>=from&&msgsOf.get(c.id)!.some(m=>m.id===x.messageId&&m.role==='ai'&&!!m.jobId))).length;
  u.facts.push(`upstream: ${a} usable Stacked chats arrived the last 4 weeks, ${b} the 4 before`,`downstream: ${aiOffers(now-28*DAY)} bot PPV offers and ${ai.filter(s=>s.at>=now-28*DAY).length} bot sales the last 4 weeks`);
  if(b>=4&&a<b/2)warn(u,'fewer fans arriving: fix traffic before changing her');
  // 4 Each layer (the lost chats, judged only)
  const L=step('Each layer'),ids=new Set(judged.map(c=>c.id)),by:Record<string,number>={};
  for(const l of store.all<Lost>(KIND,creatorId))if(ids.has(l.conversationId))by[l.layer]=(by[l.layer]??0)+1;
  L.facts.push(Object.keys(by).length?Object.entries(by).sort((x,y)=>y[1]-x[1]).map(([k,v])=>`${k} ${v} lost`).join(', '):'no lost usable Stacked chats on record');
  // FIX1201: the Brain light (nothing is sold on an uncertain reading).
  let brain:BrainLight|undefined;try{brain=brainLight(store,creatorId,now);}catch{warn(L,'Brain readings could not be read (missing, not zero)');}
  if(brain){L.facts.push(brainFact(brain.thisWeek,'this week'));if(brain.judged==='lastWeek')L.facts.push(brainFact(brain.lastWeek,'last week'));
    if(brain.status==='red')L.status='red';}
  // FIX1202 C-CB03, Director layer (guru SOP Nov 30: whales are hand-written by a person, top priority; Vincent Nov 22: the AI sells
  // the first PPV, then a person takes over): every whale on a usable Stacked chat (R-WHALE: over $200 paid, or the team's Whales
  // list) is with a person: a person wrote after the AI, the chat was handed off or taken over. Counts and chat ids only. Inside "Each
  // layer", so the doctor keeps its four steps in their fixed order.
  const cfg=(store.get<{config?:Parameters<typeof readFan>[2]&{humanChatters?:boolean}}>('creator',creatorId)?.config)??{};
  const whaleOf=(l:typeof loaded[number])=>isWhale(l)||readFan(normalizeState(structuredClone(l.conv.state)),{...l.conv.fan,lists:l.conv.fan?.lists??[]},cfg).tier==='whale';
  const withPerson=(l:typeof loaded[number])=>!!l.conv.takeover||!!(l.conv.state as {handedOffAt?:number}|undefined)?.handedOffAt||pathAt(l.conv,l.msgs,now)!=='ai';
  let whales:typeof loaded=[],aiOnly:typeof loaded=[],checked=true;
  try{whales=loaded.filter(whaleOf);aiOnly=whales.filter(l=>!withPerson(l));}catch{checked=false;warn(L,'Director: the whale hand-off check could not run (missing, not zero)');}
  if(!checked){/* told above */}
  else if(!whales.length)L.facts.push('Director: no whale on a usable Stacked chat yet');
  else{const f=`Director: ${whales.length} whale${whales.length===1?'':'s'} on usable Stacked chats: ${whales.length-aiOnly.length} with a person, ${aiOnly.length} still with the AI alone${aiOnly.length?` (${aiOnly.slice(0,5).map(l=>l.conv.id).join(', ')})`:''}`;
    if(!aiOnly.length)L.facts.push(f);
    else if(cfg.humanChatters===false)warn(L,`${f}; Human chatters are off, so the AI keeps them`);
    else{red(L,f);hl.push(`${aiOnly.length} whale${aiOnly.length===1?' is':'s are'} still with the AI alone`);}}
  return {steps,headline:hl.length?hl.join('; ')+'.':'Nothing outside is wrong on record.'};
}

// FIX1201 (audit Dec 1): the Brain light. When the Brain model is slow or fails, a keyword reader stands in and marks the reading
// uncertain (pipeline.ts), and nothing is sold on an uncertain reading. The light is the weekly share of uncertain readings on judged
// Stacked chats, a count with its rate (no rate under N.BRAIN_READ readings), red at the sales watch's "Brain blind" line (50%).
// Kept per week in `chat_loop_brain_week:<creatorId>:<weekStartMs>` (counts only, never chat text).
type BrainJob={id:string;conversationId:string;source?:string;createdAt?:number;brain?:{output?:{certainty?:string};messageId?:string;source?:string;model?:string;at?:number}};
/** One calendar week (Monday 00:00 UTC, as the rest of the loop) up to `now`. One reading copied onto several jobs counts once. Reads
 *  only jobs created from a day before the week (the Brain reads at the start of its job), as the sales watch does. A replay job
 *  is a test, not a reading of a real fan. */
export function brainWeek(store:Store,creatorId:string,weekStartMs:number,now:number):BrainWeek {
  const end=Math.min(now,weekStartMs+7*DAY-1),seen=new Set<string>();let readings=0,uncertain=0,keyword=0;
  const judged=new Set(store.all<Conversation>('conversation',creatorId).filter(judgedChat).map(c=>c.id));
  for(const j of store.createdSince<BrainJob>(['job'],weekStartMs-DAY)){
    if(!judged.has(j.conversationId)||j.source==='replay')continue;
    const b=j.brain,certainty=b?.output?.certainty;if(!b||(certainty!=='clear'&&certainty!=='uncertain'))continue;
    const at=Number.isFinite(b.at)?Number(b.at):Number(j.createdAt);if(!(at>=weekStartMs&&at<=end))continue;
    const key=`${b.messageId||j.id}|${at}`;if(seen.has(key))continue;seen.add(key);
    readings++;if(certainty!=='uncertain')continue;uncertain++;
    if(b.source==='replay'||b.model==='fixture-evaluator')keyword++;
  }
  return {week:new Date(weekStartMs).toISOString().slice(0,10),readings,uncertain,keyword,stat:stat(uncertain,readings,N.BRAIN_READ)};
}
/** This week and last week; judged on this week once it has a rate, else last week (a quiet Monday is not a green light). */
export function brainLight(store:Store,creatorId:string,now:number):BrainLight {
  const wk=weekOf(now),thisWeek=brainWeek(store,creatorId,wk,now),lastWeek=brainWeek(store,creatorId,wk-7*DAY,now);
  const judged=thisWeek.stat.rate!==undefined?'thisWeek' as const:lastWeek.stat.rate!==undefined?'lastWeek' as const:undefined;
  const rate=judged?(judged==='thisWeek'?thisWeek:lastWeek).stat.rate!:undefined;
  return {thisWeek,lastWeek,...(judged?{judged}:{}),status:rate===undefined?'collecting':rate>=BRAIN_UNCERTAIN_SHARE?'red':'ok'};
}
const brainFact=(w:BrainWeek,when:string)=>`Brain: ${w.uncertain} of ${w.readings} readings uncertain ${when}${w.stat.rate!==undefined?` (${Math.round(w.stat.rate*1000)/10}%)`:` (still collecting ${w.readings}/${N.BRAIN_READ}, no rate yet)`}, ${w.keyword} by the keyword reader`;
/** Cycle step: stores this week's and last week's counts (last week's row is final once the week is over). */
export function brainStep(store:Store,creatorId:string,now:number):BrainLight {
  const l=brainLight(store,creatorId,now);
  for(const w of [l.thisWeek,l.lastWeek])store.put('meta',`chat_loop_brain_week:${creatorId}:${Date.parse(`${w.week}T00:00:00Z`)}`,
    {week:w.week,readings:w.readings,uncertain:w.uncertain,keyword:w.keyword,state:w.stat.state,...(w.stat.rate!==undefined?{rate:w.stat.rate}:{}),at:now},creatorId);
  return l;
}
