// Policy walk ($0, no model calls): her real config, scripts and vault go through the selling policy (server/rules.ts decide and
// the ledger) for several fans and times of day, with the replay Brain reading flirty fan lines. It finds policy failures before
// any paid run:
//   stall (nothing offered for a long stretch while something is left and nothing explains the wait) · the same item twice ·
//   a script step out of order · two scripts interleaved · a ladder price under the last one he paid · a script left running
//   after he was gone 8+ hours.
// Fans: "always" (buys everything at once), one always-buyer per fan list her scripts use, "picky" (lets every other PPV go),
// "gone" (buys, then disappears 9 hours mid-script). Reasons are printed for failures only; script lines are never printed.
//   npx tsx tools/eval/policy-walk.ts [--from <qa workspace.sqlite> --creator <id>] [--messages 80] [--gap 2]
import {resolve} from 'node:path';
import {Store} from '../../server/store.ts';
import {decide,ingestEngagement} from '../../server/rules.ts';
import {replayBrain} from '../../server/brain.ts';
import {SCRIPT_STALL_MS,nudgeTurns,onDelivered,onPurchase,onSignal,scriptRemaining} from '../../server/ledger.ts';
import {INITIAL_STATE,type Conversation,type Creator,type Decision,type Media,type Message,type Script} from '../../shared/types.ts';
import {config as auditConfig,VAULT} from './vault.ts';

const MIN=60_000,HOUR=60*MIN;
const LINES=['You are so hot babe','Thinking about you, cutie 😏','mmm i bet u look so good rn 😍','Ur gorgeous babe','Miss you already 😘','You are so cute'];
/** Reasons that explain a wait: a script step not due yet (delay, or his script waits for its hours), sold out, a PPV waiting, pacing. */
const WAITS=/Opening|Not buying|warms him up|She wrapped up|wraps up warmly|not due yet|custom delay not elapsed|outside fan-local hours|Selling paused for this session|Nothing left to sell|awaiting|paid pacing gate|heated turns|locked|quiet|first-PPV floor|Pacing/i;

export interface WalkFan {id:string;lists:string[];buys:(k:number)=>boolean;goneAt?:number;
  /** Subscribed ("All members") or only following; unset counts as a member, like a fan the platform did not say. */
  subscriber?:boolean;
  /** What he writes (cycled); default: steady flirting. */
  lines?:string[]}
export interface WalkFailure {kind:'stall'|'repeat_item'|'script_order'|'interleave'|'price_order'|'not_rotated';turn:number;detail:string;reasons?:string[]}
export interface WalkResult {fan:string;start:string;offers:{turn:number;price:number;source:string;media:string[];bought:boolean;step?:number;at:number}[];failures:WalkFailure[];
  /** Media he was sent (free ones included) and the last reasons, to see why an item was never offered. */
  seen:string[];lastReasons:string[];
  /** Not buying (owner rule 2026-10-11): the message she wrapped up on, and how many of his messages then got no reply. */
  wrapAt?:number;unanswered:number;
  /** Her free teaser (the opening): the message it went out on. */
  freebieAt?:number}

export function walk(creator:Creator,scripts:Script[],catalog:Media[],fan:WalkFan,start:number,messages:number,gapMin=2):WalkResult {
  let conv:Conversation={id:'walk',creatorId:creator.id,fan:{name:'Sam',nickname:'',lists:fan.lists,timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true,...(fan.subscriber!==undefined?{subscriber:fan.subscriber}:{})},
    state:{...INITIAL_STATE(),signalMode:'two_layer',lastEngagement:'neutral'},revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:start} as Conversation;
  const cfg=creator.config,hotTurns=cfg.pacing?.hotTurns??2,offers:WalkResult['offers']=[],failures:WalkFailure[]=[];
  let now=start,quietRun=0,paidK=0,lastPaid=0,lastReasons:string[]=[],wrapAt:number|undefined,unanswered=0,freebieAt:number|undefined;const seen=new Set<string>(),stepAt=new Map<string,number>();let current:string|undefined;
  for(let turn=1;turn<=messages;turn++){
    now+=gapMin*MIN;
    if(fan.goneAt===turn)now+=SCRIPT_STALL_MS+HOUR;
    const lines=fan.lines??LINES,text=lines[turn%lines.length];
    conv=ingestEngagement(conv,'auto',now);
    const out=replayBrain([{id:`m${turn}`,conversationId:conv.id,role:'fan',content:text,at:now,status:'received'} as Message]);
    onSignal(conv.state,out,{hotTurns,nudgeTurns:nudgeTurns(cfg.aggroMult),applyEngagement:true,now});conv.state.brain=out;conv.state.brainMessageId=`m${turn}`;
    if(fan.goneAt===turn&&current){
      const p=conv.state.progress[current];
      if(!p?.endedAt)failures.push({kind:'not_rotated',turn,detail:`${current} still running after he was gone 9 hours`});
      current=undefined;
    }
    const d:Decision=decide(creator,conv,scripts,catalog,now,undefined,text),id=`r${turn}`;lastReasons=d.reasons;
    if(d.windDown&&wrapAt===undefined)wrapAt=turn;
    if(d.freebie&&freebieAt===undefined)freebieAt=turn;
    if(d.blocked){unanswered++;continue;}
    onDelivered(conv.state,d,id,now,scripts);
    const price=d.offer?.price??0;
    if(d.offer&&price>0){
      quietRun=0;
      const media=d.offer.media.map(m=>m.id),source=d.offer.scriptId??(d.offer.origin==='negotiation'?'deal':'vault');
      for(const m of media)if(seen.has(m)&&!d.offer.replaces)failures.push({kind:'repeat_item',turn,detail:`${m} offered again`});
      media.forEach(m=>seen.add(m));
      if(d.offer.scriptId){
        const at=d.offer.stepIndex??0,prev=stepAt.get(d.offer.scriptId);
        if(prev!==undefined&&at<=prev)failures.push({kind:'script_order',turn,detail:`${d.offer.scriptId} step ${at+1} after step ${prev+1}`});
        stepAt.set(d.offer.scriptId,at);
        const running=scripts.find(x=>x.id===current);
        if(running&&current!==d.offer.scriptId&&scriptRemaining(running,conv.state.progress[running.id]).length&&d.offer.origin!=='requested_content')failures.push({kind:'interleave',turn,detail:`${d.offer.scriptId} while ${current} is running`});
        current=d.offer.scriptId;
      }else if(d.offer.ladderIndex!==undefined&&price<lastPaid&&d.offer.origin!=='negotiation')failures.push({kind:'price_order',turn,detail:`$${price} after he paid $${lastPaid}`});
      const bought=fan.buys(paidK++);
      offers.push({turn,price,source,media,bought,step:d.offer.stepIndex,at:now});
      if(bought){onPurchase(conv.state,{id,conversationId:conv.id,role:'ai',content:'',at:now,status:'local_accepted',offer:d.offer} as Message,now+MIN/2,scripts);lastPaid=price;}
    }else{
      quietRun++;
      const explained=d.reasons.some(r=>WAITS.test(r))||!!conv.state.pendingOfferId;
      if(explained)quietRun=0;
      if(quietRun===hotTurns+6)failures.push({kind:'stall',turn,detail:`no PPV for ${quietRun} messages and nothing explains the wait`,reasons:d.reasons.slice(-6)});
    }
  }
  return {fan:fan.id,start:new Date(start).toISOString().slice(11,16),offers,failures,seen:conv.state.seenMediaIds??[],lastReasons,wrapAt,unanswered,freebieAt};
}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const messages=Number(opt('messages')??80),gap=Number(opt('gap')??2);
  let creator:Creator={id:'walk-owner',name:'Test',platform:'Local',revision:1,config:{...auditConfig(1),replySpeed:'instant',humanChatters:false,vaultAutoSelect:true}} as Creator,catalog:Media[]=VAULT as unknown as Media[],scripts:Script[]=[],label='test vault, audit ladder';
  if(opt('from')){
    const qa=new Store(resolve(opt('from')!)),id=opt('creator')??'';const c=qa.get<Creator>('creator',id);if(!c)throw new Error(`No creator ${id}`);
    creator={...c,config:{...c.config,replySpeed:'instant',humanChatters:false}};catalog=qa.get<Media[]>('catalog',id)??[];scripts=qa.get<Script[]>('scripts',id)??[];qa.close();
    label=`${id}'s own config, ${scripts.filter(s=>s.active).length} active scripts, ${catalog.length} vault items`;
  }
  const lists=[...new Set(scripts.filter(s=>s.active&&s.aiMode).flatMap(s=>s.rules.fanLists))];
  const fans:WalkFan[]=[{id:'always',lists:[],buys:()=>true},...lists.map(l=>({id:`always@${l.slice(0,12)}`,lists:[l],buys:()=>true})),
    {id:'picky',lists:[],buys:k=>k%2===0},{id:'never',lists:[],buys:()=>false},
    {id:'hot',lists:[],buys:()=>true,lines:['hey','ur so fucking hot','show me what u got 😍','mmm i want u','send me something sexy']},
    {id:'chatty',lists:[],buys:()=>true,lines:['hey','how was ur day','i had pasta for dinner','work was long lol','what music do u like','i love hiking','haha nice','my dog is sleeping']},{id:'gone',lists:[],buys:()=>true,goneAt:Math.round(messages/4)}];
  const day=Date.UTC(2026,9,12);
  const results=fans.flatMap(f=>[10,20].map(h=>walk(creator,scripts,catalog,f,day+h*HOUR,messages,gap)));
  console.log(`Policy walk: ${label}; ${messages} messages, ${gap} min apart.`);
  for(const r of results){
    const sold=r.offers.filter(o=>o.bought);
    console.log(`\n${r.fan} from ${r.start}: ${r.offers.length} PPVs, ${sold.length} bought, $${sold.reduce((n,o)=>n+o.price,0)} · ${r.offers.map(o=>`#${o.turn} $${o.price} ${o.source}${o.bought?'':' (let go)'}`).join(', ')||'none'}`);
    if(r.freebieAt!==undefined)console.log(`  free teaser at #${r.freebieAt}, first PPV at #${r.offers[0]?.turn??'-'}`);
    if(r.wrapAt!==undefined)console.log(`  wrapped up at #${r.wrapAt}, then ${r.unanswered} of his messages got no reply`);
    const never=catalog.filter(m=>m.approved===true&&!m.life&&!r.seen.includes(m.id)).map(m=>m.id);
    if(never.length)console.log(`  never sent: ${never.join(', ')}${args.includes('--why')?`\n     ${r.lastReasons.slice(-6).map(x=>x.slice(0,150)).join('\n     ')}`:''}`);
    for(const f of r.failures)console.log(`  ❌ #${f.turn} ${f.kind}: ${f.detail}${f.reasons?`\n     ${f.reasons.map(x=>x.slice(0,150)).join('\n     ')}`:''}`);
  }
  const bad=results.filter(r=>r.failures.length);
  console.log(`\n${results.length-bad.length} of ${results.length} walks clean.`);
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
