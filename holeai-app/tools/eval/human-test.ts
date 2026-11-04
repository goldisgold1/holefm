// The human test (docs/HUMAN-ARCHITECTURE.md): her real chat, cut just before one of her replies; the bot writes its own
// reply to the same moment with the normal pipeline; the owner sees both, shuffled, and picks the human one.
//   npx tsx tools/eval/human-test.ts --chat <export folder with result.json> [--me <her sender id or name>] [--cuts 30]
//        [--cap 0.5] [--seed 1] [--context 24] [--heated] [--mock] [--steps rapport,opener (only cuts at these funnel steps)]
// Cuts come only from the last 30% of the chat (her move examples are learned from the first 70%), so the bot is never
// tested on lines it learned from. The page stays local (output/ is gitignored): it holds her real chat.
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {randomUUID} from 'node:crypto';
import {Store} from '../../server/store.ts';
import {createApplication} from '../../server/app.ts';
import {fixtureHeat,replayBrain} from '../../server/brain.ts';
import {normalizeState,onDelivered,onOutbound,onSignal} from '../../server/ledger.ts';
import {pacing} from '../../server/rules.ts';
import {splitBubbles} from '../../server/writer.ts';
import {DEFAULT_BRAIN,DEFAULT_WRITER} from '../../server/pipeline.ts';
import {herSender,hers,parseTelegram,type ChatTurn,type ImportedChat,type StackedExport,type TelegramExport} from '../../server/chats.ts';
import {labelSteps,savePlaybook,type FunnelStep} from '../../server/playbook.ts';
import {INITIAL_STATE,type Conversation,type Creator,type Job,type Message,type Offer} from '../../shared/types.ts';
import {BASE_CONFIG,loadVoice} from './base.ts';
import {evalKey} from './openrouter.ts';

export const HOLDOUT=0.7;
export interface Cut {index:number;context:ChatTurn[];fan:ChatTurn;her:ChatTurn;step?:FunnelStep;source?:string}
/** Seeded pick, so a run can be repeated. */
const rng=(seed:number)=>()=>{seed=(seed*1103515245+12345)%2147483648;return seed/2147483648;};
const textOnly=(t:ChatTurn)=>t.bubbles.filter(b=>!/^\[(?:photo|video|voice note|sticker|gif|file)\]$/.test(b));

/**
 * Cut points: one of her turns right after his, in the held-out tail, with at least 6 turns before it and words in it (she
 * sent more than a sticker or a photo). Explicit moments (heat 3) are left out unless `heated`. Spread across the tail.
 */
export function cutsOf(turns:ChatTurn[],opts:{count:number;context:number;seed:number;heated?:boolean}):Cut[] {
  const from=Math.max(6,Math.floor(turns.length*HOLDOUT)),heat=(t:ChatTurn)=>fixtureHeat(t.bubbles.join(' ').toLowerCase());
  const eligible:number[]=[];
  for(let i=from;i<turns.length;i++){
    const her=turns[i],fan=turns[i-1];
    if(!hers(her)||fan.who!=='him'||!textOnly(her).length||!textOnly(fan).length)continue;
    if(!opts.heated&&(heat(her)>=3||heat(fan)>=3))continue;
    eligible.push(i);
  }
  const random=rng(opts.seed),picked:number[]=[];
  // Evenly spread, with a little seeded jitter inside each slice.
  const slices=Math.min(opts.count,eligible.length);
  for(let k=0;k<slices;k++){const lo=Math.floor(k*eligible.length/slices),hi=Math.max(lo+1,Math.floor((k+1)*eligible.length/slices));picked.push(eligible[lo+Math.floor(random()*(hi-lo))]);}
  return picked.map(i=>({index:i,context:turns.slice(Math.max(0,i-1-opts.context),i-1),fan:turns[i-1],her:turns[i]}));
}

/** Her drops (a PPV or a paid photo) and replies with a photo in them are left out: the test has no vault, so the bot could only
 *  chat there (and a photo gives her away). Selling is judged by
 *  the sim fans (tools/eval/sim.ts). */
const DROP=/^\[(?:PPV|tip request)\b/;
/**
 * Cuts spread across her funnel steps (her playbook's labels): the same number from each step that has some (opener, rapport,
 * tease, heated, nudge, payoff, re-engage…), from the held-out last 30% of every chat, seeded. Steps with fewer cuts than their
 * share give the rest to the others.
 */
export function stepCuts(chats:ImportedChat[],opts:{count:number;context:number;seed:number;heated?:boolean;steps?:FunnelStep[]}):Cut[] {
  const heat=(t:ChatTurn)=>fixtureHeat(t.bubbles.join(' ').toLowerCase()),by=new Map<FunnelStep,Cut[]>();
  for(const [k,chat] of chats.entries()){
    const turns=chat.turns,labels=labelSteps(chat,1),from=Math.max(6,Math.floor(turns.length*HOLDOUT));
    for(let i=from;i<turns.length;i++){
      const her=turns[i],fan=turns[i-1],step=labels.get(i)?.step;
      if(!step||step==='drop'||(opts.steps&&!opts.steps.includes(step))||!hers(her)||fan.who!=='him'||!textOnly(fan).length||textOnly(her).length!==her.bubbles.length||her.bubbles.some(b=>DROP.test(b)))continue;
      if(!opts.heated&&(heat(her)>=3||heat(fan)>=3))continue;
      by.set(step,[...(by.get(step)??[]),{index:k*100000+i,context:turns.slice(Math.max(0,i-1-opts.context),i-1),fan,her,step,source:chat.source}]);
    }
  }
  const random=rng(opts.seed),groups=[...by.values()].map(list=>[...list].sort(()=>random()-0.5)).sort((a,b)=>a.length-b.length),out:Cut[]=[];
  let left=opts.count;
  for(const [g,list] of groups.entries()){const share=Math.floor(left/(groups.length-g)),take=list.slice(0,share);out.push(...take);left-=take.length;}
  return out;
}
/** A chat export folder: Telegram (result.json, she is one of the two senders) or Stacked/Fanvue (stacked.json, many chats). */
export function loadChats(dir:string,me?:string):ImportedChat[] {
  if(existsSync(resolve(dir,'stacked.json')))return (JSON.parse(readFileSync(resolve(dir,'stacked.json'),'utf8')) as StackedExport).chats;
  const json=JSON.parse(readFileSync(resolve(dir,'result.json'),'utf8')) as TelegramExport,her=herSender(json,me,'Scarlett');
  if(!her)throw new Error('Could not tell which sender is her: pass --me <sender id>');
  return [parseTelegram(json,her)];
}

/** Placeholders from the import: his name is never known here, hers is the creator's. */
const fill=(text:string)=>text.replace(/\{name\}/g,'babe').replace(/\{her\}/g,'Scarlett');
const asFan=(text:string)=>fill(text).replace(/^\[photo\]/,'[sent a photo]').replace(/^\[video\]/,'[sent a video]');

/** One cut as a conversation in the app: her earlier turns as her own replies, his through the normal ingest path. */
export async function seedCut(app:Awaited<ReturnType<typeof createApplication>>,store:Store,creatorId:string,cut:Cut,now:number,request:(m:string,u:string,p?:unknown)=>Promise<any>):Promise<Conversation> {
  const engine=app.engine;
  const conv:Conversation={id:randomUUID(),creatorId,fan:{name:'',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
    state:{...INITIAL_STATE(),signalMode:'two_layer'},revision:1,controlEpoch:1,mode:'review',paused:false,takeover:false,updatedAt:now};
  store.put('conversation',conv.id,conv,creatorId);
  // Times keep their gaps; his last message lands a few seconds ago.
  const shift=now-5_000-cut.fan.at;
  const turns=[...cut.context,cut.fan];
  for(const [k,turn] of turns.entries()){
    const last=k===turns.length-1,at=turn.at+shift;
    if(turn.who==='him'){
      const ids:string[]=[];
      for(const [b,text] of turn.bubbles.entries()){
        const res=await request('POST',`/api/conversations/${conv.id}/messages`,{content:asFan(text),eventId:randomUUID(),pipeline:'two_layer',at:at-(turn.bubbles.length-1-b)*1000});
        ids.push(res.message.id);
      }
      // Earlier turns get an offline reading (heat, engagement), so the funnel stands where the real chat stood; the last
      // turn is read by the live Brain inside the pipeline.
      if(!last){
        const c=engine.conversation(conv.id),msgs=ids.map(id=>store.get<Message>('message',id)!);
        normalizeState(c.state);onSignal(c.state,replayBrain(msgs),{hotTurns:pacing(engine.creatorFor(c).config).hotTurns,applyEngagement:false,now:at});
        for(const m of msgs){m.signalApplied=true;store.put('message',m.id,m,creatorId);}
        store.put('conversation',c.id,c,creatorId);
      }
    }else{
      // Her PPVs become real locked offers in the bot's copy (and a purchase when he bought it), so a nudge, a payoff or the
      // heated turns after one run through the same funnel state she was in.
      const jobId=randomUUID();let ppv:{id:string;sold:boolean;offer:Offer}|undefined;
      for(const [b,text] of turn.bubbles.entries()){
        const paid=text.match(/^\[PPV \$([\d.]+)\]/),content=fill(text).replace(/^\[(?:PPV \$[\d.]+|tip request)\]\s*/,'');if(!content&&!paid)continue;
        const m:Message={id:randomUUID(),conversationId:conv.id,role:'ai',content,at:at-(turn.bubbles.length-1-b)*1000,status:'local_accepted',jobId};
        if(paid&&!ppv){m.offer={price:Number(paid[1]),media:[{id:`ppv-${cut.index}-${k}`,name:'Her PPV',type:'photo',approved:true,heat:2,description:content||'a locked set of her'}]};ppv={id:m.id,sold:!!turn.sell?.some(s=>s.ppv?.sold),offer:m.offer};}
        store.put('message',m.id,m,creatorId);
      }
      const c=engine.conversation(conv.id);normalizeState(c.state);
      if(ppv)onDelivered(c.state,{stage:'offer',reasons:[],offer:ppv.offer},ppv.id,at,[]);else{onOutbound(c.state);c.state.aiMessages=(c.state.aiMessages??0)+1;}
      // She already answered after any earlier purchase: the thank-you is not still due.
      c.state.payoffDue=false;store.put('conversation',c.id,c,creatorId);
      if(ppv?.sold)await request('POST',`/api/conversations/${conv.id}/purchase`,{messageId:ppv.id});
    }
  }
  // The real relationship before the window: his messages so far (the Director knows it is not a first chat).
  const done=engine.conversation(conv.id);done.state.turns=Math.max(done.state.turns,Math.floor((cut.index%100000)/2));store.put('conversation',done.id,done,creatorId);
  return engine.conversation(conv.id);
}

/** The local page: context, then the two replies in a seeded order; picks are kept in the browser and downloaded as JSON. */
export function page(cards:{id:string;context:{who:string;bubbles:string[]}[];a:string[];b:string[]}[],stamp:string):string {
  const esc=(s:string)=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  const bubble=(who:string,b:string[])=>`<div class="turn ${who}">${b.map(x=>`<span>${esc(x)}</span>`).join('')}</div>`;
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Human test</title>
<style>:root{color-scheme:light dark;--bg:#f6f6f8;--card:#fff;--him:#e9e9ef;--her:#d9f7cf;--text:#16161a;--muted:#6b6b76;--pick:#7c5cff}
@media (prefers-color-scheme:dark){:root{--bg:#121216;--card:#1c1c22;--him:#2a2a33;--her:#1f3a1a;--text:#ececf1;--muted:#9a9aa6}}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.4 system-ui,sans-serif}main{max-width:720px;margin:0 auto;padding:16px}
.card{background:var(--card);border-radius:14px;padding:14px;margin:0 0 18px}.turn{display:flex;flex-direction:column;gap:4px;margin:6px 0}
.turn span{max-width:80%;padding:7px 11px;border-radius:14px;white-space:pre-wrap}.him{align-items:flex-start}.him span{background:var(--him)}
.her{align-items:flex-end}.her span{background:var(--her)}.opts{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px;border-top:1px solid var(--him);padding-top:10px}
.opt h4{margin:0 0 4px;font-size:13px;color:var(--muted)}button{font:inherit;border:1px solid var(--muted);background:none;color:var(--text);border-radius:999px;padding:6px 12px;cursor:pointer;margin:4px 6px 0 0}
button.on{background:var(--pick);border-color:var(--pick);color:#fff}.bar{position:sticky;top:0;background:var(--bg);padding:10px 0;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
@media (max-width:560px){.opts{grid-template-columns:1fr}}</style></head><body><main>
<h1>Which reply is the real one?</h1><p>Each card is a real moment from your chat, cut just before your reply. One of A and B is what you wrote, the other is the bot. Pick the human one, or "can't tell".</p>
<div class="bar"><b id="count"></b><button id="dl">Download results</button></div>
${cards.map(c=>`<section class="card" data-id="${c.id}">${c.context.map(t=>bubble(t.who,t.bubbles)).join('')}
<div class="opts"><div class="opt"><h4>A</h4>${bubble('her',c.a)}</div><div class="opt"><h4>B</h4>${bubble('her',c.b)}</div></div>
<div>${['A','B','same'].map(v=>`<button data-v="${v}">${v==='same'?"can't tell":`${v} is human`}</button>`).join('')}</div></section>`).join('\n')}
</main><script>
const KEY='human-test-${stamp}';let picks={};try{picks=JSON.parse(localStorage.getItem(KEY)||'{}');}catch{}
const paint=()=>{document.querySelectorAll('.card').forEach(c=>c.querySelectorAll('button').forEach(b=>b.classList.toggle('on',picks[c.dataset.id]===b.dataset.v)));document.getElementById('count').textContent=Object.keys(picks).length+' of ${cards.length} picked';};
document.addEventListener('click',e=>{const b=e.target.closest('.card button');if(!b)return;picks[b.closest('.card').dataset.id]=b.dataset.v;try{localStorage.setItem(KEY,JSON.stringify(picks));}catch{}paint();});
document.getElementById('dl').onclick=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({stamp:'${stamp}',picks},null,2)],{type:'application/json'}));a.download='results.json';a.click();};
paint();</script></body></html>`;
}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;},flag=(n:string)=>args.includes(`--${n}`);
  const root=resolve(import.meta.dirname,'..','..'),dirs=(opt('chat')??'').split(',').filter(Boolean);
  if(!dirs.length||dirs.some(d=>!existsSync(resolve(d,'result.json'))&&!existsSync(resolve(d,'stacked.json'))))throw new Error('Pass --chat <export folder with result.json or stacked.json>[,<another>]');
  const chats=dirs.flatMap(dir=>loadChats(dir,opt('me')));
  const mock=flag('mock'),cap=Number(opt('cap')??0.5),seed=Number(opt('seed')??1),total=Number(opt('cuts')??30),allTurns=chats.reduce((n,c)=>n+c.turns.length,0);
  // Cuts spread across her funnel steps (--by-chat: over her chats in proportion to their length, the older way).
  const cuts=flag('by-chat')?chats.flatMap((c,k)=>cutsOf(c.turns,{count:Math.max(1,Math.round(total*c.turns.length/allTurns)),context:Number(opt('context')??24),seed:seed+k,heated:flag('heated')}).map(cut=>({...cut,index:cut.index+k*100000})))
    :stepCuts(chats,{count:total,context:Number(opt('context')??24),seed,heated:flag('heated'),steps:opt('steps')?.split(',') as FunnelStep[]|undefined});
  const store=new Store(':memory:'),built=await createApplication(store),{app,engine}=built;await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}});
  const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:unknown)=>{const r=await app.inject({method:method as 'GET',url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload:payload as object})});if(r.statusCode>=400)throw new Error(`${method} ${url}: ${r.json().error??r.statusCode}`);return r.json();};
  if(!mock)store.put('secret','provider',{...DEFAULT_WRITER,brain:{...DEFAULT_BRAIN,enabled:true},key:evalKey(root),enabled:true,dailyLimit:cap,totalLimit:cap});
  // The product as it is: her persona and voice lines from the eval base, no catalog and no scripts, so every cut is conversation.
  const creator:Creator={id:'human-test',name:'Scarlett',platform:'Local',revision:1,config:{...BASE_CONFIG,...loadVoice(),funnelSteps:[],vaultAutoSelect:false,replySpeed:'instant'}};
  store.put('creator',creator.id,creator,creator.id);store.put('scripts',creator.id,[],creator.id);store.put('catalog',creator.id,[],creator.id);
  // Her moves and her question rate come from the first 70% of the chat (server/moves.ts); the cuts are all in the rest.
  if(!flag('no-moves')){for(const chat of chats)store.put('chat_import',`${creator.id}:${chat.id}`,chat,creator.id);savePlaybook(store,creator.id);}
  const random=rng(seed+7),cards:Parameters<typeof page>[0]=[],key:Record<string,{bot:'A'|'B';status:string;her:number;bot_bubbles:number;step?:string;source?:string}>={};
  let cost=0,done=0;
  for(const cut of cuts){
    const conv=await seedCut(built,store,creator.id,cut,engine.now(),request);
    let bot:string[]=[],status='';
    try{
      const job=engine.queue(conv.id,mock?'replay':'model',undefined,undefined,'two_layer');await engine.generate(job);
      const after=store.get<Job>('job',job.id)!;status=after.status;cost+=after.cost;bot=after.content?splitBubbles(after.content):[];
    }catch(error){status=`error: ${(error as Error).message.slice(0,80)}`;}
    done++;process.stdout.write(`\r${done}/${cuts.length} cuts · $${cost.toFixed(4)}`);
    if(!bot.length)continue;
    const id=`c${cut.index}`,botFirst=random()<0.5,herReply=cut.her.bubbles.map(fill);
    cards.push({id,context:[...cut.context.slice(-8),cut.fan].map(t=>({who:t.who,bubbles:t.bubbles.map(fill)})),a:botFirst?bot:herReply,b:botFirst?herReply:bot});
    key[id]={bot:botFirst?'A':'B',status,her:herReply.length,bot_bubbles:bot.length,step:cut.step,source:cut.source};
    if(cost>=cap){process.stdout.write('\nCap reached; stopping.\n');break;}
  }
  await app.close();store.close();
  const stamp=new Date().toISOString().replace(/[:.]/g,'-'),out=resolve(root,'output','evals',`${stamp}-human-test`);mkdirSync(out,{recursive:true});
  writeFileSync(resolve(out,'index.html'),page(cards,stamp));writeFileSync(resolve(out,'key.json'),JSON.stringify(key,null,2));
  // Spend goes in the eval ledger like every other live run.
  if(!mock&&cost>0){const path=resolve(root,'output','evals','spend.json'),l=existsSync(path)?JSON.parse(readFileSync(path,'utf8')):{total:0,runs:[]};l.runs.push({at:stamp,usd:Number(cost.toFixed(4)),scenarios:cards.length,kind:'human-test'});l.total=Number((l.total+cost).toFixed(4));writeFileSync(path,JSON.stringify(l,null,2));}
  process.stdout.write(`\n${cards.length} cards · $${cost.toFixed(4)} · open ${resolve(out,'index.html')}\nThen: npx tsx tools/eval/human-score.ts <results.json> ${resolve(out,'key.json')}\n`);
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
