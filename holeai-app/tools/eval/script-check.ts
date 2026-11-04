// Script check ($0, no model calls): the mechanics half of QA step 3b (owner 2026-10-12: "which part need a human and which
// part need u"). The owner judges the feel; this checks the rules, for each of her active AI-mode scripts:
//   - the saved steps: mode, price (her own, Free, or Auto and what Auto comes to for a new fan and a big spender), media, and
//     items the AI knows nothing about (no description) or may not sell;
//   - policy walks (server/rules.ts decide + the ledger, through tools/eval/policy-walk.ts): a fan it is meant for at each time
//     of day (its window gates the start), a fan not on its list, a warm fan (delays skipped) and a calm one (delays kept), a fan
//     who lets every other step go (nothing re-sent), a fan gone 9 hours mid-script (it ends, the next one rotates in), and
//     every script together on one fan (one at a time, never interleaved).
// With --chat <conversation id>: one QA chat against her scripts (order, prices, fixed text sent as written, nothing re-sent,
// one script at a time). Script lines and chat text are never printed, only names, prices and pass/fail.
//   npx tsx tools/eval/script-check.ts --from output/qa-voice-20261011/workspace.sqlite --creator <id> [--script <name>] [--chat <id>]
import {resolve} from 'node:path';
import {Store} from '../../server/store.ts';
import {interpolate,pricedScripts,WINDOWS} from '../../server/rules.ts';
import {INITIAL_STATE,freeStep,type Conversation,type Creator,type Media,type Message,type OfferRecord,type Script} from '../../shared/types.ts';
import {walk,type WalkFan,type WalkResult} from './policy-walk.ts';

const MIN=60_000,HOUR=60*MIN;
const WARM=['You are so hot babe','mmm i bet u look so good rn 😍','show me something baby','Ur gorgeous babe','i want u so bad'];
const CALM=['hey','how was ur day','work was long lol','i had pasta for dinner','what music do u like','haha nice'];
/** Fan local hours to start from, one per window (the walk fan is on UTC, so the hour is his local time). */
const HOURS:Record<string,number>={mornings:8,afternoons:14,evenings:19,nights:1};

export interface Problem {script:string;what:string}
const fanConv=(creatorId:string,lists:string[],spentUsd=0):Conversation=>({id:'check',creatorId,fan:{name:'Sam',nickname:'',lists,timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true,spentUsd},
  state:{...INITIAL_STATE(),signalMode:'two_layer'},revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:0} as Conversation);
const described=(m?:Media)=>!!m&&(m.description??'').trim().length>=20;

/** The saved steps, as the policy will price and sell them. */
export function savedSteps(creator:Creator,sc:Script,catalog:Media[]){
  const fresh=pricedScripts([sc],fanConv(creator.id,sc.rules.fanLists.slice(0,1)),creator.config)[0],big=pricedScripts([sc],fanConv(creator.id,sc.rules.fanLists.slice(0,1),400),creator.config)[0];
  const problems:string[]=[];
  if(!sc.templates.some(t=>t.media.length))problems.push('no step has items: the AI never starts it (add vault items to its steps)');
  // A free first step is her teaser, whatever it is called; a later free step named PPV is likely a price left out.
  const pricedAsFree=sc.templates.filter((t,i)=>i>0&&freeStep(t)&&t.free===undefined&&/\bppv\b/i.test(t.name)).length;
  if(pricedAsFree)problems.push(`${pricedAsFree} step${pricedAsFree===1?' is':'s are'} named PPV but free (no price): turn Free off to let your Funnel steps price ${pricedAsFree===1?'it':'them'}`);
  const steps=sc.templates.map((t,i)=>{
    const items=t.media.map(m=>catalog.find(x=>x.id===m.id));
    const kind=t.price>0?`$${t.price}`:freeStep(t)?'Free':`Auto ($${fresh.templates[i].price}; big spender $${big.templates[i].price})`;
    const unknown=items.filter(m=>!described(m)).length,off=items.filter(m=>m?.approved===false).length,missing=items.filter(m=>!m).length;
    if(!t.aiMode&&!t.message.trim())problems.push(`step ${i+1} is fixed but has no message`);
    if(!freeStep(t)&&!t.media.length&&!t.creatorTags.length)problems.push(`step ${i+1} is paid but has no media (it can never go out)`);
    if(missing)problems.push(`step ${i+1}: ${missing} item${missing===1?' is':'s are'} no longer in her vault`);
    if(off)problems.push(`step ${i+1}: ${off} item${off===1?' is':'s are'} switched off for AI selling`);
    if(unknown)problems.push(`step ${i+1}: ${unknown} item${unknown===1?' has':'s have'} no description (tap the i, Auto describe)`);
    return {n:i+1,name:t.name,mode:t.aiMode?'AI':'fixed',price:kind,media:t.media.length};
  });
  return {steps,problems};
}

const scriptOffers=(r:WalkResult,id:string)=>r.offers.filter(o=>o.source===id);
const fan=(id:string,lists:string[],lines:string[],buys:(k:number)=>boolean=()=>true,goneAt?:number):WalkFan=>({id,lists,lines,buys,goneAt});

/** Policy walks of one script (alone, so its own mechanics show) and of all her scripts together. */
export function walkScript(creator:Creator,sc:Script,all:Script[],catalog:Media[],messages=60,gap=2){
  const problems:string[]=[],notes:string[]=[],lists=sc.rules.fanLists.slice(0,1),day=Date.UTC(2026,9,12),only=[sc];
  const expected=pricedScripts([sc],fanConv(creator.id,lists),creator.config)[0].templates.map((t,i)=>({i,price:t.price})).filter(x=>x.price>0);
  const fail=(r:WalkResult,label:string)=>{for(const f of r.failures)problems.push(`${label}: ${f.kind} at message ${f.turn} (${f.detail})`);};
  // A fan it is meant for, at each time of day: the window gates the start only.
  const windows=sc.rules.timeWindow.enabled?Object.keys(HOURS):['evenings'];
  for(const w of windows){
    const r=walk(creator,only,catalog,fan('always',lists,WARM),day+HOURS[w]*HOUR,messages,gap),mine=scriptOffers(r,sc.id),open=!sc.rules.timeWindow.enabled||sc.rules.timeWindow.presets.includes(w)||sc.rules.timeWindow.presets.some(p=>{const [a,b]=WINDOWS[p]??[0,0];const h=HOURS[w];return a<b?h>=a&&h<b:h>=a||h<b;});
    fail(r,`buys everything, ${w}`);
    if(open&&!mine.length)problems.push(`${w}: inside its window but it never started (last reasons: ${r.lastReasons.slice(-2).join(' | ').slice(0,200)})`);
    if(!open&&mine.length)problems.push(`${w}: outside its window but it started`);
    if(open&&mine.length){
      const got=mine.map(o=>({i:o.step??-1,price:o.price}));
      const inOrder=got.every((g,k)=>k===0||g.i>got[k-1].i),prices=got.every(g=>expected.find(e=>e.i===g.i)?.price===g.price);
      if(!inOrder)problems.push(`${w}: steps out of order (${got.map(g=>g.i+1).join(' → ')})`);
      if(!prices)problems.push(`${w}: a price differs from the saved one (${got.map(g=>`step ${g.i+1} $${g.price}`).join(', ')})`);
      notes.push(`${w}: steps ${got.map(g=>`${g.i+1} $${g.price}`).join(' → ')}${got.length<expected.length?` (${expected.length-got.length} not reached in ${messages} messages)`:''}`);
    }else notes.push(`${w}: ${open?'did not start':'waits (outside its window)'}`);
  }
  // A fan not on its list never gets it.
  if(lists.length){const outsider={...fan('not on list',[],WARM),...(lists.every(l=>l==='system:all-members')?{subscriber:false}:lists.every(l=>l==='system:following-only')?{subscriber:true}:{})};const r=walk(creator,only,catalog,outsider,day+19*HOUR,messages,gap);if(scriptOffers(r,sc.id).length)problems.push('a fan not on its list got it');else notes.push('not on its list: never started ✓');}
  // Delays: a calm fan waits them out; a warm fan skips them.
  const start=day+(sc.rules.timeWindow.enabled?HOURS[sc.rules.timeWindow.presets[0]]??19:19)*HOUR;
  if(sc.rules.customDelays.enabled&&sc.rules.customDelays.seconds>0){
    const gaps=(r:WalkResult)=>{const m=scriptOffers(r,sc.id);return m.slice(1).map((o,k)=>(o.at-m[k].at)/MIN);};
    const need=sc.rules.customDelays.seconds/60,calm=gaps(walk(creator,only,catalog,fan('calm',lists,CALM),start,messages,gap)),warm=gaps(walk(creator,only,catalog,fan('warm',lists,WARM),start,messages,gap));
    if(calm.some(g=>g<need))problems.push(`calm fan: a step came ${Math.min(...calm).toFixed(0)} min after the last, before its ${need}-min delay`);
    notes.push(`delay ${need} min: calm fan ${calm.length?calm.map(g=>`${g.toFixed(0)} min`).join(', '):'(no second step reached)'}; warm fan ${warm.length?warm.map(g=>`${g.toFixed(0)} min`).join(', '):'(no second step reached)'}${warm.some(g=>g<need)?' (skipped for him ✓)':''}`);
  }
  // He lets every other one go: nothing is re-sent. He is gone 9 hours mid-script: it ends, nothing from it is re-sent.
  fail(walk(creator,only,catalog,fan('picky',lists,WARM,k=>k%2===0),start,messages,gap),'lets every other one go');
  fail(walk(creator,only,catalog,fan('gone',lists,WARM,()=>true,Math.round(messages/4)),start,messages,gap),'gone 9 h mid-script');
  return {problems,notes};
}

/**
 * All her scripts together on a fan every list includes (a whale who is also a new sub): one at a time, never interleaved. A
 * script step under the most he already paid is a question for the owner (saved prices are hers), not a failure.
 */
export function walkAll(creator:Creator,scripts:Script[],catalog:Media[],messages=120,gap=2){
  const problems:string[]=[],questions:string[]=[],every=[...new Set(scripts.filter(s=>s.active&&s.aiMode).flatMap(s=>s.rules.fanLists))];
  const r=walk(creator,scripts,catalog,fan('all scripts',every,WARM),Date.UTC(2026,9,12)+19*HOUR,messages,gap);
  for(const f of r.failures)problems.push(`${f.kind} at message ${f.turn} (${f.detail})`);
  const name=(id:string)=>scripts.find(s=>s.id===id)?.name??id;
  let top=0;const sequence:string[]=[];
  for(const o of r.offers){
    sequence.push(`$${o.price} ${o.source==='vault'||o.source==='deal'?o.source:name(o.source)}`);
    if(o.source!=='vault'&&o.source!=='deal'&&o.price<top)questions.push(`${name(o.source)} step ${(o.step??0)+1} at $${o.price} after he already paid $${top}`);
    if(o.bought)top=Math.max(top,o.price);
  }
  return {problems,questions,sequence};
}

/** One QA chat against her scripts: order, prices, fixed text sent as written, nothing re-sent, one script at a time. */
export function checkChat(conv:Conversation,messages:Message[],scripts:Script[]){
  const problems:string[]=[],notes:string[]=[];
  const offers=(conv.state.offers??[]) as OfferRecord[],seen=new Map<string,number>();
  const sent=messages.filter(m=>m.role==='ai'&&m.offer?.scriptId).sort((a,b)=>a.at-b.at);
  let current:string|undefined;const at=new Map<string,number>();
  for(const m of sent){
    const sc=scripts.find(s=>s.id===m.offer!.scriptId),t=sc?.templates.find(x=>x.id===m.offer!.templateId);
    if(!sc||!t){problems.push('a script message whose script or step was deleted since');continue;}
    const idx=sc.templates.indexOf(t),prev=at.get(sc.id);
    if(prev!==undefined&&idx<=prev&&m.offer!.origin!=='negotiation')problems.push(`${sc.name}: step ${idx+1} after step ${prev+1}`);
    at.set(sc.id,Math.max(prev??-1,idx));
    if(current&&current!==sc.id){const was=scripts.find(s=>s.id===current);const left=was&&offers.some(o=>o.scriptId===current&&o.status==='sent');if(left)problems.push(`${sc.name} started while ${was!.name} was waiting on a step`);}
    current=sc.id;
    if(t.price>0&&m.offer!.price!==t.price&&m.offer!.origin!=='negotiation')problems.push(`${sc.name} step ${idx+1}: sent at $${m.offer!.price}, saved $${t.price}`);
    if(!t.aiMode){
      // A fixed step's words, as she saved them (with his name): every bubble of that reply together, spacing ignored.
      const reply=messages.filter(x=>x.role==='ai'&&(m.jobId?x.jobId===m.jobId:x.id===m.id)).map(x=>x.content).join(' ');
      const norm=(s:string)=>s.toLowerCase().replace(/\s+/g,'');
      notes.push(`${sc.name} step ${idx+1} (fixed): ${norm(reply)===norm(interpolate(t.message,conv.fan))?'sent as written ✓':'differs from the saved message'}`);
      if(norm(reply)!==norm(interpolate(t.message,conv.fan)))problems.push(`${sc.name} step ${idx+1}: the fixed message was not sent as written`);
    }
    for(const media of m.offer!.media.map(x=>x.id)){const n=(seen.get(media)??0)+1;seen.set(media,n);if(n>1&&!m.offer!.replaces&&m.offer!.origin!=='negotiation')problems.push(`${sc.name} step ${idx+1}: an item he was already sent went out again`);}
    notes.push(`${sc.name} step ${idx+1} "${t.name}" at $${m.offer!.price}${offers.find(o=>o.messageId===m.id)?.status==='unlocked'?' (bought)':''}`);
  }
  if(!sent.length)notes.push('no script step was sent in this chat');
  return {problems,notes};
}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const store=new Store(resolve(opt('from')??'output/qa-voice-20261011/workspace.sqlite'));
  const chatId=opt('chat'),chat=chatId?store.get<Conversation>('conversation',chatId):undefined;
  const id=opt('creator')??chat?.creatorId;if(!id)throw new Error('Pass --creator <id> or --chat <conversation id>');
  const c=store.get<Creator>('creator',id);if(!c)throw new Error(`No creator ${id}`);
  const creator={...c,config:{...c.config,replySpeed:'instant' as const,humanChatters:false}},catalog=store.get<Media[]>('catalog',id)??[],scripts=store.get<Script[]>('scripts',id)??[];
  if(chat){
    const messages=store.all<Message>('message').filter(m=>m.conversationId===chat.id);store.close();
    const r=checkChat(chat,messages,scripts);
    console.log(`Chat ${chat.id.slice(0,8)} (${creator.name}): ${r.problems.length?`${r.problems.length} problem${r.problems.length===1?'':'s'}`:'clean'}`);
    for(const n of r.notes)console.log(`  · ${n}`);for(const p of r.problems)console.log(`  ❌ ${p}`);
    return;
  }
  store.close();
  const want=opt('script')?.toLowerCase(),active=scripts.filter(s=>s.active&&s.aiMode&&(!want||s.name.toLowerCase().includes(want)));
  console.log(`Script check: ${creator.name}, ${active.length} active AI script${active.length===1?'':'s'} (of ${scripts.length}).`);
  let bad=0;
  for(const sc of active){
    const saved=savedSteps(creator,sc,catalog),walked=walkScript(creator,sc,scripts,catalog);
    const rules=[sc.rules.fanLists.length?`lists ${sc.rules.fanLists.length}`:'every fan',sc.rules.timeWindow.enabled?sc.rules.timeWindow.presets.join('+'):'any time',sc.rules.customDelays.enabled?`delay ${Math.round(sc.rules.customDelays.seconds/60)} min`:'no delay'].join(' · ');
    console.log(`\n■ ${sc.name} (${rules})`);
    for(const s of saved.steps)console.log(`  ${s.n}. ${s.name} · ${s.mode} · ${s.price} · ${s.media} item${s.media===1?'':'s'}`);
    for(const n of walked.notes)console.log(`  · ${n}`);
    const problems=[...saved.problems,...walked.problems];if(problems.length)bad++;
    for(const p of problems)console.log(`  ❌ ${p}`);
    if(!problems.length)console.log('  ✓ clean');
  }
  if(scripts.filter(s=>s.active&&s.aiMode).length>1){
    const together=walkAll(creator,scripts,catalog);
    console.log(`\n■ All her scripts on one fan (on every list, buys everything)\n  · ${together.sequence.join(' → ')||'nothing sold'}`);
    for(const p of together.problems)console.log(`  ❌ ${p}`);
    for(const q of together.questions)console.log(`  ⚠ question: ${q}`);
    if(together.problems.length)bad++;else console.log('  ✓ one script at a time');
  }
  console.log(`\n${active.length-bad} of ${active.length} scripts clean.`);
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
