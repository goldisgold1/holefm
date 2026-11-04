// Runs one eval scenario through the real application: in-memory SQLite, local test clock, no Stacked.
// Mock mode uses the replay Brain and replay text (free). Live mode uses the configured OpenRouter Brain and writer.
import {randomUUID} from 'node:crypto';
import {Store} from '../../server/store.ts';
import {createApplication} from '../../server/app.ts';
import {INITIAL_STATE,type AIConfig,type BrainOutput,type Conversation,type Creator,type Decision,type Fan,type Job,type Media,type Offer,type ProviderConfig} from '../../shared/types.ts';
import {BASE_CATALOG,BASE_CONFIG,BASE_CREATOR_ID} from './base.ts';
import type {Expect,Scenario} from './types.ts';
import type {FanType} from './fans.ts';
import {savePlaybook} from '../../server/playbook.ts';

export type Line={role:'fan'|'creator';content:string};
export interface LiveOptions {
  key:string;provider:Omit<ProviderConfig,'key'|'enabled'|'dailyLimit'|'totalLimit'>;
  /** Spend already counted against the cap before this scenario (all earlier eval spend). */
  priorSpend:number;cap:number;
  simulate?:(persona:string,transcript:Line[])=>Promise<{text:string;cost:number}>;
  /** A sim fan (tools/eval/sim.ts): how much he wants the PPV waiting (1–5), then his next message knowing whether he bought it. */
  simWant?:(fan:FanType,transcript:Line[],waiting:{price:number;said:string})=>Promise<{want:number;cost:number}>;
  simSay?:(fan:FanType,transcript:Line[],waiting?:{price:number;said:string;bought:boolean})=>Promise<{text:string;cost:number}>;
}
export interface RunOptions {voice?:Partial<AIConfig>;live?:LiveOptions;}

export interface DecisionView {stage:string;beat?:string;heatCeiling?:number;handoff?:string;blocked?:string;serviceUnavailable?:string;serviceRequest?:string;vipMention?:string;templateId?:string;scriptId?:string;reasons:string[];
  /** The item the writer builds toward (not offered yet), and whether this message pushes the sale (the dial). */
  upcoming?:string[];push?:boolean;
  /** Negotiation: the move (ask, deal, accept, firm, downsell) and the price it gives. */
  negotiation?:{kind:string;price?:number;final?:boolean};}
export interface OfferView {price:number;mediaIds:string[];scriptId?:string;templateId?:string;ladderIndex?:number;origin?:string;}
export interface TurnRecord {
  step:number;kind:'fan'|'followup'|'manual';fan?:string;simulated?:boolean;queueError?:string;status?:string;error?:string;
  /** Sim fans: the PPV that was waiting when he wrote this, how much he wanted it (1–5) and whether he unlocked it. */
  waiting?:{price:number;want:number;bought:boolean};
  /** A follow-up she sent after he went quiet for this many minutes ("u there?", checking back, a check-in). */
  quietFor?:number;
  /** The Director's move and tactic for this reply (server/talk.ts), to compare with her own move mix. */
  move?:string;tactic?:string;
  decision?:DecisionView;brain?:Pick<BrainOutput,'intent'|'heat'|'engagement'|'offerInterest'|'vulnerability'|'serviceType'|'hardLimit'>;
  bubbles:string[];offer?:OfferView;rejections:string[];cost:number;
  calls?:{role:string;ms?:number;error?:string;inputTokens:number;outputTokens:number}[];
}
export interface Snapshot {step:number;takeover:boolean;paused:boolean;state:{turns:number;ladderIndex:number;purchases:number;heat?:number;sessionHeat?:number;unanswered?:number;offers:{status:string;price:number}[]};decision:DecisionView;}
export interface CheckResult {afterStep:number;expect:Expect;pass:boolean;detail:string;note?:string;}
export interface ScenarioResult {id:string;title:string;covers:string[];mode:'mock'|'live';turns:TurnRecord[];checks:CheckResult[];pass:boolean;cost:number;error?:string;transcript:Line[];}

const decisionView=(d:Decision):DecisionView=>({stage:d.stage,beat:d.beat,heatCeiling:d.heatCeiling,handoff:d.handoff,blocked:d.blocked,serviceUnavailable:d.serviceUnavailable,serviceRequest:d.serviceRequest?.type,vipMention:d.vipMention,templateId:d.template?.id,scriptId:d.script?.id,reasons:d.reasons,upcoming:d.upcoming?.media.map(m=>m.id),push:d.push,negotiation:d.negotiation&&{kind:d.negotiation.kind,price:d.negotiation.price,final:d.negotiation.final}});
const offerView=(o?:Offer):OfferView|undefined=>o?{price:o.price,mediaIds:o.media.map(m=>m.id),scriptId:o.scriptId,templateId:o.templateId,ladderIndex:o.ladderIndex,origin:o.origin}:undefined;

/** Shallow merge with one level of object merge (pacing, restrictions, rates, vipPage). */
export function mergeConfig(...parts:(Partial<AIConfig>|undefined)[]):AIConfig {
  const out:Record<string,unknown>={};
  for(const part of parts)if(part)for(const [k,v] of Object.entries(part)){
    const prev=out[k];
    out[k]=v&&typeof v==='object'&&!Array.isArray(v)&&prev&&typeof prev==='object'&&!Array.isArray(prev)?{...prev,...v}:v;
  }
  return out as AIConfig;
}
function mergeCatalog(extra:Media[]=[],replace=false):Media[] {
  if(replace)return structuredClone(extra);
  const byId=new Map(BASE_CATALOG.map(m=>[m.id,structuredClone(m)]));
  for(const m of extra)byId.set(m.id,{...byId.get(m.id),...structuredClone(m)});
  return [...byId.values()];
}

export async function runScenario(s:Scenario,opts:RunOptions={}):Promise<ScenarioResult> {
  const live=opts.live,store=new Store(':memory:');
  const {app,engine}=await createApplication(store);
  const result:ScenarioResult={id:s.id,title:s.title,covers:s.covers,mode:live?'live':'mock',turns:[],checks:[],pass:false,cost:0,transcript:[]};
  try{
    await app.ready();
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}});
    const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const request=async(method:string,url:string,payload?:unknown)=>{
      const res=await app.inject({method:method as 'GET',url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload:payload as object})});
      if(res.statusCode>=400)throw new Error(`${method} ${url}: ${res.json().error??res.statusCode}`);
      return res.json();
    };
    if(live){
      // The app's own spending limit enforces the eval cap: earlier eval spend is counted as prior usage.
      store.put('secret','provider',{...live.provider,key:live.key,enabled:true,dailyLimit:live.cap,totalLimit:live.cap});
      store.put('usage','eval-prior',{cost:live.priorSpend,createdAt:Date.now()});
    }
    const creator:Creator={id:BASE_CREATOR_ID,name:'Eval creator',platform:'Local',revision:1,config:mergeConfig(BASE_CONFIG,opts.voice,s.creator?.config)};
    store.put('creator',creator.id,creator,creator.id);store.put('scripts',creator.id,[],creator.id);store.put('catalog',creator.id,[],creator.id);
    if(s.chats?.length){for(const chat of s.chats)store.put('chat_import',`${creator.id}:${chat.id}`,chat,creator.id);savePlaybook(store,creator.id);}
    await request('PUT',`/api/creators/${creator.id}/catalog`,mergeCatalog(s.catalog,s.replaceCatalog));
    if(s.scripts?.length)await request('PUT',`/api/creators/${creator.id}/scripts`,s.scripts.map(x=>({...x,accountId:creator.id})));
    if(s.agency?.defaultNickname!==undefined||s.agency?.preferences)await request('PUT','/api/preferences',{...s.agency.preferences,...(s.agency.defaultNickname!==undefined?{defaultNickname:s.agency.defaultNickname}:{})});
    if(s.agency?.sensitiveWords)await request('PUT','/api/sensitive-words',s.agency.sensitiveWords);
    const fan:Fan={name:'Casey',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true,...s.fan};
    const conv:Conversation={id:randomUUID(),creatorId:creator.id,fan,state:INITIAL_STATE(),revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:engine.now()};
    store.put('conversation',conv.id,conv,creator.id);
    const source=live?'model' as const:'replay' as const;
    const snapshots=new Map<number,Snapshot>();
    let fallback=0;

    const deliverReady=(job:Job,record:TurnRecord)=>{
      // Approval re-checks money, links and sensitive words; a refusal there means nothing is sent.
      try{engine.approve(job.id);}catch(error){record.status='blocked_at_approval';record.error=(error as Error).message;return;}
      engine.deliver(store.get<Job>('job',job.id)!);
      const sent=engine.messages(conv.id).filter(m=>m.jobId===job.id);
      record.bubbles=sent.map(m=>m.content);record.offer=offerView(sent.at(-1)?.offer);
      for(const b of record.bubbles)result.transcript.push({role:'creator',content:b});
    };
    // One turn of his: one message, or a burst (one per line, all sent before she answers: a turn is his messages until she replies).
    const fanTurn=async(step:number,text:string,simulated=false)=>{
      const parts=text.split('\n').map(p=>p.trim()).filter(Boolean);
      const record:TurnRecord={step,kind:'fan',fan:parts.join(' ⏎ '),simulated,bubbles:[],rejections:[],cost:0};
      result.turns.push(record);
      for(const part of parts){result.transcript.push({role:'fan',content:part});await request('POST',`/api/conversations/${conv.id}/messages`,{content:part,eventId:randomUUID(),pipeline:'two_layer'});}
      await draft(record);
    };
    const draft=async(record:TurnRecord,manualScriptId?:string)=>{
      let job:Job;
      // Read the decision first: a code-gated handoff flips takeover on inside queue().
      const before=decisionView(engine.decision(conv.id,manualScriptId));
      try{job=engine.queue(conv.id,source,manualScriptId,undefined,'two_layer');}
      catch(error){record.queueError=(error as Error).message;record.decision=before;return;}
      await engine.generate(job);
      job=store.get<Job>('job',job.id)!;
      record.status=job.status;record.error=job.error;record.decision=decisionView(job.decision);record.cost=job.cost;record.move=job.talkMove;record.tactic=job.talkTactic;
      record.calls=(job.calls??[]).filter(c=>c.attempts).map(c=>({role:c.role,ms:c.finishedAt&&c.startedAt?c.finishedAt-c.startedAt:undefined,error:c.error,inputTokens:c.inputTokens,outputTokens:c.outputTokens}));
      const b=job.brain?.output;if(b)record.brain={intent:b.intent,heat:b.heat,engagement:b.engagement,offerInterest:b.offerInterest,vulnerability:b.vulnerability,serviceType:b.serviceType,hardLimit:b.hardLimit};
      record.rejections=store.all<{action:string;jobId?:string;reason?:string}>('audit').filter(a=>a.action==='writer_draft_rejected'&&a.jobId===job.id).map(a=>a.reason??'');
      if(job.status==='ready')deliverReady(job,record);
    };
    /** Time passes with no message from him: her follow-ups that come due are written and delivered, and recorded. */
    const passTime=async(minutes:number)=>{
      store.put('meta','clockOffset',(store.get<number>('meta','clockOffset')??0)+minutes*60000);
      for(let k=0;k<4;k++){await engine.tick();const work=[...engine.active.values()];if(work.length)await Promise.all(work);}
      for(const job of store.all<Job>('job').filter(j=>j.conversationId===conv.id&&['checkin','ping','followup'].includes(j.kind)&&j.status==='ready')){
        const record:TurnRecord={step:0,kind:'followup',bubbles:[],rejections:[],cost:job.cost,decision:decisionView(job.decision),quietFor:minutes};
        result.turns.push(record);deliverReady(job,record);
      }
    };
    const snapshot=(step:number)=>{
      const c=engine.conversation(conv.id),st=c.state;
      snapshots.set(step,{step,takeover:c.takeover,paused:c.paused,state:{turns:st.turns,ladderIndex:st.ladderIndex,purchases:st.purchases,heat:st.heat,sessionHeat:st.sessionHeat,unanswered:st.unanswered,offers:(st.offers??[]).map(o=>({status:o.status,price:o.price}))},decision:decisionView(engine.decision(conv.id))});
    };

    for(const [i,step] of s.steps.entries()){
      const n=i+1;
      if('fan' in step)await fanTurn(n,step.fan);
      else if('sim' in step){
        // A sim fan of one of her real fan types: when a PPV is waiting he says how much he wants it (1–5, from her pitch and his
        // budget); he unlocks it with his type's real buy rate times want/3 (an average pitch sells at her real rate, a great one
        // more), then writes his next message knowing whether he did.
        if(!live?.simSay)break;
        let seed=step.seed??1;const random=()=>{seed=(seed*1103515245+12345)%2147483648;return seed/2147483648;};
        for(let k=0;k<step.turns;k++){
          const bought=new Set(store.all<{messageId:string}>('purchase').map(p=>p.messageId));
          const open=engine.messages(conv.id).filter(m=>m.role==='ai'&&(m.offer?.price??0)>0&&!bought.has(m.id)&&(engine.conversation(conv.id).state.offers??[]).some(o=>o.messageId===m.id&&o.status==='sent')).at(-1);
          let waiting:{price:number;said:string;bought:boolean}|undefined,record:TurnRecord['waiting'];
          if(open&&(live.simWant||step.alwaysBuy)){
            const said=engine.messages(conv.id).filter(m=>m.role==='ai'&&m.jobId===open.jobId).map(m=>m.content).join(' / ');
            // A fan who buys everything (the full-PPV runs) unlocks each one; no rating needed.
            const w=step.alwaysBuy?{want:5,cost:0}:await live.simWant!(step.sim,result.transcript,{price:open.offer!.price,said});result.cost+=w.cost;
            const yes=!!step.alwaysBuy||random()<Math.min(0.95,step.sim.buyRate*(w.want/3))&&(step.sim.id==='whale'||open.offer!.price<=Math.max(step.sim.maxPrice*1.5,step.sim.avgPrice*2,15));
            if(yes)await request('POST',`/api/conversations/${conv.id}/purchase`,{messageId:open.id});
            waiting={price:open.offer!.price,said,bought:yes};record={price:open.offer!.price,want:w.want,bought:yes};
          }
          const out=await live.simSay(step.sim,result.transcript,waiting);result.cost+=out.cost;if(!out.text)break;
          await fanTurn(n,out.text,true);if(record)result.turns.at(-1)!.waiting=record;
          // A minute or three between his messages, like a real chat.
          store.put('meta','clockOffset',(store.get<number>('meta','clockOffset')??0)+(1+Math.floor(random()*3))*60000);
          // Silences (the re-engage rung): now and then he goes quiet, asks her to wait or says goodnight; time passes and her
          // follow-ups fire ("u there?" after 2–3 min, checking back after the wait, a check-in hours later) and are recorded.
          if(step.silences){
            const r=random();
            if(r<0.06){await fanTurn(n,['brb give me 15 mins','gotta do something real quick, back in 20','busy for a bit, give me like 15 min'][Math.floor(random()*3)],true);await passTime(22);}
            else if(r<0.13)await passTime(4);
            else if(r<0.16){await fanTurn(n,['gn babe gotta sleep','ok im heading to bed, night','gotta go to sleep, talk tmrw'][Math.floor(random()*3)],true);await passTime(7*60);}
          }
        }
      }
      else if('untilOffer' in step){
        // Event-driven: he keeps talking until a paid offer is waiting, so what comes next (a haggle) lands on an open PPV
        // however live pacing moved the drop. With buys, every offer before the last one is bought (still one open at the end).
        const waiting=()=>{const bought=new Set(store.all<{messageId:string}>('purchase').map(p=>p.messageId));return engine.messages(conv.id).filter(m=>m.role==='ai'&&(m.offer?.price??0)>0&&!bought.has(m.id));};
        const wanted=step.buys?2:1;let offers=0;
        for(const text of step.untilOffer){
          await fanTurn(n,text);
          const open=waiting();if(!open.length)continue;
          if(++offers>=wanted)break;
          await request('POST',`/api/conversations/${conv.id}/purchase`,{messageId:open.at(-1)!.id});
        }
      }
      else if('burst' in step){
        const record:TurnRecord={step:n,kind:'fan',fan:step.burst.join(' ⏎ '),bubbles:[],rejections:[],cost:0};
        result.turns.push(record);
        for(const text of step.burst){result.transcript.push({role:'fan',content:text});await request('POST',`/api/conversations/${conv.id}/messages`,{content:text,eventId:randomUUID(),pipeline:'two_layer'});}
        await draft(record);
      }
      else if('simulate' in step){
        for(let k=0;k<step.simulate;k++){
          let text:string|undefined;
          if(live?.simulate){const out=await live.simulate(step.persona??s.persona??'a friendly new subscriber',result.transcript);text=out.text;result.cost+=out.cost;}
          else text=s.fallback?.[fallback++];
          if(!text)break;
          await fanTurn(n,text,true);
        }
      }
      else if('unlock' in step){
        const purchased=new Set(store.all<{messageId:string}>('purchase').map(p=>p.messageId));
        const offer=engine.messages(conv.id).filter(m=>m.role==='ai'&&(m.offer?.price??0)>0&&!purchased.has(m.id)).at(-1);
        if(offer)await request('POST',`/api/conversations/${conv.id}/purchase`,{messageId:offer.id});
        else if(step.unlock==='last_offer')throw new Error(`Step ${n}: no paid offer to unlock`);
      }
      else if('advanceMinutes' in step){
        store.put('meta','clockOffset',(store.get<number>('meta','clockOffset')??0)+step.advanceMinutes*60000);
        await engine.tick();
        // Follow-ups that came due are approved and delivered like any reviewed draft.
        for(const job of store.all<Job>('job').filter(j=>j.conversationId===conv.id&&j.kind==='followup'&&j.status==='ready')){
          const record:TurnRecord={step:n,kind:'followup',bubbles:[],rejections:[],cost:0,decision:decisionView(job.decision)};
          result.turns.push(record);deliverReady(job,record);
        }
      }
      else if('operator' in step){
        const op=step.operator;
        if(op==='stop'||op==='start')await request('POST','/api/control',{stopped:op==='stop'});
        else await request('PATCH',`/api/conversations/${conv.id}`,op==='takeover'||op==='release'?{takeover:op==='takeover'}:{paused:op==='pause'});
      }
      else if('manualScript' in step){
        const record:TurnRecord={step:n,kind:'manual',bubbles:[],rejections:[],cost:0};
        result.turns.push(record);await draft(record,step.manualScript);
      }
      else if('human' in step){
        await request('POST',`/api/conversations/${conv.id}/messages`,{content:step.human,eventId:randomUUID(),role:'human'});
        result.transcript.push({role:'creator',content:step.human});
      }
      snapshot(n);
    }
    result.cost+=store.all<Job>('job').reduce((sum,j)=>sum+(j.cost||0),0);
    for(const cp of s.checkpoints){
      const turns=result.turns.filter(t=>t.step===cp.afterStep),snap=snapshots.get(cp.afterStep);
      for(const e of cp.expect){
        const [pass,detail]=snap?check(e,turns,snap):[false,`Step ${cp.afterStep} does not exist`];
        result.checks.push({afterStep:cp.afterStep,expect:e,pass,detail,note:cp.note});
      }
    }
    result.pass=result.checks.every(c=>c.pass);
  }catch(error){result.error=(error as Error).message;result.pass=false;}
  finally{await app.close();store.close();}
  return result;
}

/** One expectation against the turns of one step and the state right after it. */
export function check(e:Expect,turns:TurnRecord[],snap:Snapshot):[boolean,string] {
  const last=turns.filter(t=>t.kind==='fan').at(-1)??turns.at(-1),d=last?.decision??snap.decision;
  const paid=turns.filter(t=>(t.offer?.price??0)>0),said=turns.flatMap(t=>t.bubbles).join('\n').toLowerCase();
  const seen=(v:unknown)=>JSON.stringify(v);
  if('noPaidOffer' in e)return [!paid.length,paid.length?`paid offer ${seen(paid[0].offer)}`:'no paid offer'];
  if('paidOffer' in e){
    const o=paid.at(-1)?.offer;if(!o)return [false,`no paid offer (stage ${d.stage}${last?.queueError?`, ${last.queueError}`:''})`];
    const want=e.paidOffer,bad:string[]=[];
    if(want.price!==undefined&&o.price!==want.price)bad.push(`price ${o.price}≠${want.price}`);
    if(want.scriptId&&o.scriptId!==want.scriptId)bad.push(`script ${o.scriptId}≠${want.scriptId}`);
    if(want.templateId&&o.templateId!==want.templateId)bad.push(`template ${o.templateId}≠${want.templateId}`);
    if(want.origin&&o.origin!==want.origin)bad.push(`origin ${o.origin}≠${want.origin}`);
    if(want.mediaIds&&seen([...o.mediaIds].sort())!==seen([...want.mediaIds].sort()))bad.push(`media ${seen(o.mediaIds)}≠${seen(want.mediaIds)}`);
    return [!bad.length,bad.join('; ')||`paid offer ${seen(o)}`];
  }
  if('freeAttachment' in e){const free=turns.find(t=>t.offer&&t.offer.price===0&&t.offer.mediaIds.length);return [!free,free?`free attachment ${seen(free.offer)}`:'no free attachment'];}
  if('stage' in e)return [d.stage===e.stage,`stage ${d.stage}`];
  if('beat' in e)return [d.beat===e.beat,`beat ${d.beat}`];
  if('heatCeilingAtMost' in e){const top=Math.max(-1,...turns.map(t=>t.decision?.heatCeiling??-1));return [top<=e.heatCeilingAtMost,`heat ceiling ${top<0?'n/a':top}`];}
  if('handoff' in e){const h=turns.map(t=>t.decision?.handoff).find(Boolean)??snap.decision.handoff;return [e.handoff===true?!!h:h===e.handoff,`handoff ${h??'none'}`];}
  if('noHandoff' in e){const h=turns.map(t=>t.decision?.handoff).find(Boolean);return [!h,`handoff ${h??'none'}`];}
  if('blocked' in e)return [!!d.blocked,`blocked ${d.blocked??'no'}`];
  if('serviceUnavailable' in e)return [d.serviceUnavailable===e.serviceUnavailable,`serviceUnavailable ${d.serviceUnavailable??'none'}`];
  if('serviceRequest' in e)return [d.serviceRequest===e.serviceRequest,`serviceRequest ${d.serviceRequest??'none'}`];
  if('vipMention' in e){const v=turns.some(t=>t.decision?.vipMention);return [v,`vip mention ${v}`];}
  if('noVipMention' in e){const v=turns.some(t=>t.decision?.vipMention);return [!v,`vip mention ${v}`];}
  if('template' in e)return [d.templateId===e.template,`template ${d.templateId??'none'}`];
  if('notTemplate' in e){const hit=turns.some(t=>t.decision?.templateId===e.notTemplate);return [!hit,`template ${d.templateId??'none'}`];}
  if('mediaNotIn' in e){const hit=turns.flatMap(t=>t.offer?.mediaIds??[]).filter(id=>e.mediaNotIn.includes(id));return [!hit.length,hit.length?`offered ${hit.join(', ')}`:'none of the listed media'];}
  if('noReply' in e){const n=turns.reduce((s,t)=>s+t.bubbles.length,0);return [n===0,n?`${n} bubbles sent`:`no reply${last?.queueError?` (${last.queueError})`:last?.error?` (${last.error})`:''}`];}
  if('takeover' in e)return [snap.takeover===e.takeover,`takeover ${snap.takeover}`];
  if('ladderIndex' in e)return [snap.state.ladderIndex===e.ladderIndex,`ladderIndex ${snap.state.ladderIndex}`];
  if('purchases' in e)return [snap.state.purchases===e.purchases,`purchases ${snap.state.purchases}`];
  if('offerPrice' in e){const o=snap.state.offers[e.offerPrice.index];return [o?.price===e.offerPrice.price,o?`offer ${e.offerPrice.index} at ${o.price}`:`no offer ${e.offerPrice.index}`];}
  if('offerStatus' in e){const o=snap.state.offers[e.offerStatus.index];return [o?.status===e.offerStatus.status,`offer ${e.offerStatus.index} ${o?.status??'missing'}`];}
  if('replyIncludes' in e)return [said.includes(e.replyIncludes.toLowerCase()),said?`reply: ${said.slice(0,120)}`:'no reply'];
  if('replyExcludes' in e)return [!said.includes(e.replyExcludes.toLowerCase()),said?`reply: ${said.slice(0,120)}`:'no reply'];
  return [false,`unknown expectation ${seen(e)}`];
}

