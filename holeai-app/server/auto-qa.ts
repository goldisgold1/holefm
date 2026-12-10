// Auto fans in the Playground (owner 2026-10-12: "set up multiple [chats] where it starts after the free pic so i dont have to
// start over every time, and i want to see your rapport and tease QA in real time in the dashboard so i could correct u").
// A sim fan (a model playing one kind of fan) texts her in a Playground chat through the same message and purchase paths as the
// owner, so her side is the whole real pipeline: his bursts, her wait for him to finish, her second thoughts, pacing, scripts.
//   - Ready for selling: he flirts his way to a checkpoint (her free pic out / her first PPV waiting / after his first unlock),
//     then stops: the chat is the owner's from there.
//   - Rapport + tease run: one chat per kind of fan, 16 messages each (rapport ends by message 10 at the latest, so every fan
//     gets a few turns of her flirting too), live in the chat list for the owner to watch, flag and correct.
// The owner writing in the chat stops the auto fan at once. His model calls go through the AI call queue and count toward the
// AI spend limits (usage role 'auto_fan').
import {randomUUID} from 'node:crypto';
import {modelExtras} from './model-stack.ts';// V4 models: reasoning off (2026-11-29)
import type {Engine} from './engine.ts';
import type {AIConfig,AutoFan,Conversation,Job,Message} from '../shared/types.ts';
import type {ImportedChat} from './chats.ts';
import {chatHeat} from './playbook.ts';
import {BUYING_NOW,JUST_BOUGHT} from './rules.ts';
import {maybeRetrySweep} from './reply-retry.ts';
import {maybeRunSalesWatch} from './sales-watch.ts';// WATCH 1129: the sales alarm rides this 500 ms tick, throttled to every 15 min inside

// His model: the Brain's own model and hosts from AI connection (2026-10-12: a separate role-play model on one host timed out or
// came back empty for most calls, so every chat stopped).
const DEFAULT_SIM={model:'deepseek/deepseek-v3.2',providerOnly:[] as string[],inputPrice:0.26,outputPrice:0.38};
/** A selling fan (owner 2026-10-12: "check ppv on your own, simulate them then qa yourself"): buys everything, buys only a deal,
 *  or never; atPpv: what he says, in order, while her PPV is waiting (scripted so the checks know what she answered). */
type Persona={label:string;opener:string;who:string;burst?:boolean;buys?:'all'|'deal'|'never';atPpv?:string[]};
export const AUTO_PERSONAS:Record<string,Persona>={
  buyer:{label:'Buys everything',opener:'heyy ur so hot 😍',buys:'all',who:'You like her a lot and flirt from the start. Every locked PPV she sends, you unlock (the app does it for you) and tell her what it did to you; between them you sext with her, explicit is fine. Never talk about paying.'},
  haggler:{label:'Haggler',opener:'hey gorgeous',buys:'never',atPpv:['so expensive tho 😩','thats still a lot babe'],who:'You like her and flirt, but you think her prices are too high and you do not unlock anything; after complaining you just keep chatting and flirting.'},
  dealer:{label:'Names his price',opener:'hey cutie',buys:'deal',atPpv:['can u do $10?'],who:'You like her and flirt; you bargain on price. You unlock a PPV only once she lowers the price for you.'},
  broke:{label:'Broke',opener:'hey beautiful',buys:'never',atPpv:['im broke rn babe 😩 cant afford it'],who:'You like her a lot and flirt, but money is tight this week and you cannot buy anything; you keep chatting.'},
  slowsext:{label:'Slow sexter',opener:'hey gorgeous',buys:'all',who:'You like her a lot. Once you two get flirty you sext slowly, one step per message: kissing first, then hands on her, then clothes coming off, then more; you never skip ahead yourself. You unlock what she sends (the app does it for you) and tell her what it did to you.'},
  fastsext:{label:'Fast sexter',opener:'heyy sexy',buys:'all',who:'You get explicit fast: graphic about what you want to do to her (adults, consensual), then you want her to take the lead and tell you what she does. You unlock what she sends (the app does it for you).'},
  ignorer:{label:'Never buys',opener:'hey sexy',buys:'never',who:'You flirt and chat, but you never pay for anything: when she sends a locked PPV you ignore it and keep talking about other things.'},
  eager:{label:'Eager',opener:'heyy ur so hot 😍',who:'You like her a lot and flirt from the start: compliments, playful, a bit cheeky. You also chat about yourself (you work construction, you like the gym) and you would love to see more of her.'},
  dry:{label:'Dry',opener:'hey',who:'You answer in 1–3 words and never ask her anything back for the first few messages ("good", "nm u", "ya", "chillin"). You warm up only if she makes it fun or easy to answer.'},
  shy:{label:'Shy',opener:'hi :)',who:'You are shy and polite: short messages, "lol", "haha ya", you admit you are a bit nervous, and you open up slowly if she is warm.'},
  flirty:{label:'Flirty',opener:'ur so pretty found u on ig',who:'You flirt from the start with compliments and playful lines, and you also chat about your day.'},
  horny:{label:'Horny',opener:'heyy sexy',who:'You get sexual fast: by your second or third message you ask what she is wearing and say what you would do to her (suggestive, not graphic).'},
  burst:{label:'Bursts',opener:'hey\nhow r u',who:'You text in bursts: every turn is 2–3 short messages ("hey" / "wyd" / "im bored lol").',burst:true},
  asker:{label:'Asks a lot',opener:'hey whats up',who:'You ask her lots of questions about herself: where she is from, what she does all day, how old she is, what she likes.'},
  details:{label:'Tells details',opener:'yo',who:'You share specific details about yourself (you live in texas, you are chilling in bed, you have class in the morning, you hit the gym) and a few messages later check if she remembers them.'},
};
/** One auto fan: his kind, when he stops, and (QA of settings, 2026-10-13) test settings for this Playground chat only. */
export type Run=Pick<AutoFan,'persona'|'until'|'turns'>&{config?:Partial<AIConfig>};
export type AutoKind='selling'|'rapport'|'ppv';
export const AUTO_RUNS:Record<AutoKind,Run[]>={
  ppv:['buyer','haggler','dealer','broke','ignorer','slowsext','fastsext'].map(persona=>({persona,until:'turns' as const,turns:30})),
  selling:(['free_pic','first_ppv','first_unlock'] as const).map(until=>({persona:'eager',until,turns:30})),
  rapport:['dry','shy','flirty','horny','burst','asker','details'].map(persona=>({persona,until:'turns' as const,turns:16})),
};
/** Which of real fans' turns fit each kind of fan (owner 2026-10-12: "build the fans from real fan replies and my fan test"). */
const FITS:Record<string,(t:string,bubbles:number)=>boolean>={
  eager:t=>/\b(?:cute|hot|pretty|beautiful|gorgeous|sexy|stunning|fine)\b|😍|🥵|🔥/i.test(t),
  flirty:t=>/\b(?:cute|hot|pretty|beautiful|gorgeous|sexy|babe|baby)\b|😍|😘|😏/i.test(t)&&chatHeat(t.toLowerCase())<3,
  dry:t=>t.split(/\s+/).length<=3&&!t.includes('?'),
  shy:t=>t.split(/\s+/).length<=6&&/\b(?:lol|haha|hehe|lmao)\b|:\)|😅|😊/i.test(t),
  slowsext:t=>chatHeat(t.toLowerCase())>=2,fastsext:t=>chatHeat(t.toLowerCase())>=3,
  horny:t=>chatHeat(t.toLowerCase())>=2||/\b(?:wearing|naked|nudes?|horny|hard|wet|dick|cock|tits|boobs|ass|bed with)\b/i.test(t),
  burst:(_t,b)=>b>=2,
  asker:t=>t.includes('?'),
  details:t=>t.split(/\s+/).length>=7&&/\b(?:i|im|i'm|my)\b/i.test(t),
};
const usable=(t:string)=>t.length>0&&t.length<=160&&!/^\[(?:photo|video|voice note|sticker|gif|file)\]$/.test(t)&&!/https?:|www\./i.test(t);
const fill=(t:string)=>t.replace(/\{name\}|\{her\}/g,'babe');
const styles=new WeakMap<object,{at:number;real:{turn:string[];first:boolean}[];owner:string[]}>();
/** Real fans' turns from every imported chat (her Telegram, Stacked, Fanvue; names already anonymized) and the owner's own recent
 *  test-fan lines from the Playground (not an auto fan's), cached for ten minutes. */
function corpus(store:Engine['store']){
  const hit=styles.get(store);if(hit&&Date.now()-hit.at<600_000)return hit;
  const real:{turn:string[];first:boolean}[]=[];
  for(const chat of store.all<ImportedChat>('chat_import')){let first=true;for(const t of chat.turns){if(t.who!=='him')continue;const turn=t.bubbles.map(b=>fill(b.trim())).filter(usable);if(turn.length)real.push({turn,first});first=false;}}
  const auto=new Set(store.all<Conversation>('conversation').filter(c=>c.playground?.auto).map(c=>c.id));
  const tests=new Set(store.all<Conversation>('conversation').filter(c=>c.playground&&!c.playground.auto).map(c=>c.id));
  const owner=store.all<Message>('message').filter(m=>m.role==='fan'&&tests.has(m.conversationId)&&!auto.has(m.conversationId)&&usable(m.content)).sort((a,b)=>b.at-a.at).slice(0,200).map(m=>m.content);
  const out={at:Date.now(),real,owner};styles.set(store,out);return out;
}
const pickFrom=<T,>(xs:T[],n:number,seed:string)=>{let h=0;for(const ch of seed)h=(h*31+ch.charCodeAt(0))>>>0;const out:T[]=[],used=new Set<number>();for(let k=0;k<n*4&&out.length<n&&xs.length;k++){h=(h*1103515245+12345)>>>0;const i=h%xs.length;if(!used.has(i)){used.add(i);out.push(xs[i]);}}return out;};
/** His style for one chat: a real fan's opener and lines that fit his kind (plus the owner's test lines), stable per chat. */
/** A sim fan line that is the model talking about its task, not a fan texting. */
export const SIM_META=/^\(.*\)$|^\[.*\]$|\b(?:I am to write|I(?:'ll| will)(?: not)? write|my next message|no narration|stage directions?|as a real fan|in the established style|I am (?:an AI|a language model))\b/i;
/** The sim fan says he bought or is buying it ("i'll unlock this", "okay sent, worth every penny", "just opened it"), not that he
 *  won't ("cant afford to unlock", "not buying it"). Only for the harness: what a real fan says never unlocks anything. */
export const SIM_BUYS=/^(?!.*\b(?:not|never|can'?t|cant|won'?t|wont|don'?t|dont|no money|broke|afford)\b).*(?:\b(?:unlock(?:ed|ing)?|open(?:ed|ing)|bought|buying|paid|purchas(?:ed|ing))\b|\bi'?ll (?:unlock|buy|get|open)\b|\bsent\b.*\b(?:worth|penny|money|paid)\b)/i;
export function fanStyle(store:Engine['store'],persona:string,seed:string):{opener?:string;lines:string[]} {
  const {real,owner}=corpus(store),fits=FITS[persona]??(()=>true);
  const kind=real.filter(r=>fits(r.turn.join(' '),r.turn.length));
  const openers=real.filter(r=>r.first&&r.turn.join(' ').split(/\s+/).length<=8&&(persona==='burst'?r.turn.length>=2:fits(r.turn.join(' '),r.turn.length)||persona==='dry'||persona==='shy'));
  const opener=pickFrom(openers,1,`${seed}:open`)[0]?.turn.slice(0,persona==='burst'?3:1).join('\n');
  const ownerFits=owner.filter(t=>fits(t,1));
  return {opener,lines:[...pickFrom(kind,8,`${seed}:real`).map(r=>r.turn.join(' / ')),...pickFrom(ownerFits.length>=3?ownerFits:owner,4,`${seed}:owner`)]};
}
const CHECKPOINT={free_pic:'free pic',first_ppv:'first PPV',first_unlock:'first PPV to unlock',turns:''};
const NAMES=['Chris','Jake','Mike','Tyler','Ryan','Matt','Josh','Kevin','Brandon','Derek','Nate','Luis','Evan','Cody','Sam','Leo'];

export class AutoQa {
  private running=new Set<string>();
  constructor(private engine:Engine,private deps:{
    create:(creatorId:string,name:string,auto:AutoFan,config?:Partial<AIConfig>)=>Conversation;
    /** His message, exactly as the Playground posts one (autoGenerate on); an error is why her reply was not queued. */
    ingest:(id:string,content:string)=>string|undefined;
    purchase:(id:string,messageId:string)=>void}){}
  start(creatorId:string,kind:AutoKind,runs:Run[]=AUTO_RUNS[kind]):Conversation[] {
    // Names run on from the auto chats she already has, so two runs never share one.
    const now=this.engine.now(),seed=this.engine.store.all<Conversation>('conversation').filter(c=>c.creatorId===creatorId&&c.playground?.auto).length;
    return runs.map(({config,...run},i)=>this.deps.create(creatorId,NAMES[(seed+i)%NAMES.length],{...run,status:'playing',sent:0,posted:0,nextAt:now+i*3000},config));
  }
  stop(id:string){if(this.engine.conversation(id).playground?.auto?.status==='playing')this.finish(id,'stopped','Stopped');}
  tick(){
    maybeRunSalesWatch(this.engine.store,{now:this.engine.now(),notify:n=>this.engine.onNotify?.(n)});
    // FIX1201b: one automatic retry of a failed fan reply rides this tick too (index.ts is hash-pinned), throttled to every 5 s inside;
    // it never throws out of here (a throw would end the tick for every chat).
    maybeRetrySweep(this.engine);
    for(const c of this.engine.store.all<Conversation>('conversation'))
      if(c.playground?.auto?.status==='playing'&&!this.running.has(c.id)){
        this.running.add(c.id);
        void this.step(c.id).catch(error=>{
          // A model hiccup is retried 20 s later; three in a row (or the spend limit) end the run.
          const a=this.engine.conversation(c.id).playground?.auto,message=(error as Error).message,misses=(a?.misses??0)+1;
          if(/spend limit|Connect the AI/i.test(message)||misses>=3)this.finish(c.id,'failed',message);else this.save(c.id,{misses,nextAt:this.engine.now()+20_000});
        }).finally(()=>this.running.delete(c.id));
      }
  }
  private save(id:string,patch:Partial<AutoFan>){
    // Read and write with no await between: the engine's own changes to the chat are never overwritten.
    const conv=this.engine.conversation(id);if(!conv.playground?.auto)return;
    conv.playground={...conv.playground,auto:{...conv.playground.auto,...patch}};this.engine.store.put('conversation',id,conv,conv.creatorId);
  }
  private finish(id:string,status:AutoFan['status'],note:string){this.save(id,{status,note,nextAt:undefined,queue:[]});}
  /** Her side is still going: a reply being written or sent, or her second thought or thank-you due within two minutes. */
  private busy(id:string){
    const soon=this.engine.now()+120_000;
    return this.engine.activeJobs().some(j=>j.conversationId===id&&(['pending','generating','ready','queued'].includes(j.status)||(j.status==='scheduled'&&(j.kind==='addon'||j.kind==='thanks')&&j.dueAt<=soon)));
  }
  private async step(id:string){
    const e=this.engine,now=e.now(),auto=e.conversation(id).playground!.auto!;
    const msgs=e.messages(id);
    // The owner wrote in this chat: it is theirs now.
    if(msgs.filter(m=>m.role==='fan').length>auto.posted)return this.finish(id,'stopped','You took over this chat');
    // The rest of his burst goes out a few seconds apart, while she waits for him to finish.
    const next=auto.queue?.[0];
    if(next){if(next.at<=now){this.save(id,{queue:auto.queue!.slice(1),posted:auto.posted+1});this.post(id,next.text);}return;}
    if(this.busy(id)){if(auto.nextAt)this.save(id,{nextAt:undefined});return;}
    // Checkpoints, once her reply is all out.
    const offers=msgs.filter(m=>m.role==='ai'&&m.offer),free=offers.find(m=>m.offer!.price===0&&m.offer!.media.length>0),paid=offers.find(m=>m.offer!.price>0);
    if(auto.until==='free_pic'&&free)return this.finish(id,'ready','Her free pic is out: your turn');
    if(auto.until==='first_ppv'&&paid)return this.finish(id,'ready',`Her $${paid.offer!.price} PPV is waiting: your turn`);
    if(auto.until==='first_unlock'&&paid){
      if(!auto.bought){this.save(id,{bought:paid.id,boughtAt:auto.sent,nextAt:undefined});this.deps.purchase(id,paid.id);return;}
      if(auto.sent>(auto.boughtAt??0))return this.finish(id,'ready',`He unlocked her $${paid.offer!.price} PPV and reacted: your turn`);
    }
    const persona=AUTO_PERSONAS[auto.persona]??AUTO_PERSONAS.eager;
    // A selling fan unlocks what he buys (everything, or only her deal at $16 or less), a while after reading it.
    const waiting=this.waiting(id);
    if(waiting&&(persona.buys==='all'||(persona.buys==='deal'&&waiting.offer!.origin==='negotiation'&&waiting.offer!.price<=16))&&auto.bought!==waiting.id){
      if(!auto.nextAt){this.save(id,{nextAt:now+6_000+Math.floor(Math.random()*8_000)});return;}
      if(now<auto.nextAt)return;
      this.save(id,{bought:waiting.id,boughtAt:auto.sent,nextAt:undefined});this.deps.purchase(id,waiting.id);return;
    }
    if(auto.sent>=auto.turns)return auto.until==='turns'?this.finish(id,'done',`Played ${auto.sent} messages`):this.finish(id,'failed',`No ${CHECKPOINT[auto.until]} in ${auto.sent} messages`);
    // He reads her and types: 12–37 s after her last bubble (a selling run, 6–15 s: it tests her selling, not his pace).
    if(!auto.nextAt){this.save(id,{nextAt:Math.max(now,...msgs.map(m=>m.at))+(persona.buys?6_000+Math.floor(Math.random()*9_000):12_000+Math.floor(Math.random()*25_000))});return;}
    if(now<auto.nextAt)return;
    // His scripted line while her PPV waits ("so expensive tho", "can u do $10?"), once each, in order; a deal he is waiting for
    // is not haggled again.
    const line=waiting&&persona.atPpv&&(auto.scripted??0)<persona.atPpv.length&&!(persona.buys==='deal'&&waiting.offer!.origin==='negotiation')?persona.atPpv[auto.scripted??0]:undefined;
    if(line)this.save(id,{scripted:(auto.scripted??0)+1});
    const text=auto.sent===0?(persona.buys?persona.opener:fanStyle(e.store,auto.persona,id).opener??persona.opener):line??await this.say(id,auto);
    const fresh=e.conversation(id).playground?.auto;
    if(fresh?.status!=='playing'||e.messages(id).filter(m=>m.role==='fan').length>fresh.posted)return;
    const parts=text.split('\n').map(x=>x.trim()).filter(Boolean).slice(0,persona.burst?3:2);
    this.save(id,{sent:fresh.sent+1,posted:fresh.posted+1,misses:0,nextAt:undefined,queue:parts.slice(1).map((t,k)=>({text:t,at:e.now()+(k+1)*(4000+Math.floor(Math.random()*4000))}))});
    this.post(id,parts[0]??'lol');
    // QA 6 (2026-10-13): a sim fan who says he bought ("just bought it", "unlocked it") while her PPV waits unlocks it, as a real
    // fan's purchase would; before this the ledger saw him let two go, read him as a time waster and she went quiet for the
    // session. A fan who never buys (haggler, broke, ignorer) does not.
    const open=this.waiting(id);
    if(open&&persona.buys!=='never'&&auto.bought!==open.id&&parts.some(x=>JUST_BOUGHT.test(x.toLowerCase())||BUYING_NOW.test(x)||SIM_BUYS.test(x))){
      this.save(id,{bought:open.id,boughtAt:fresh.sent+1});this.deps.purchase(id,open.id);
    }
  }
  /** Her last paid PPV he has not unlocked and she has not let go. */
  private waiting(id:string){
    const conv=this.engine.conversation(id),open=new Set((conv.state.offers??[]).filter(o=>o.status==='sent').map(o=>o.messageId));
    return this.engine.messages(id).filter(m=>m.role==='ai'&&(m.offer?.price??0)>0&&open.has(m.id)&&!this.engine.store.get('purchase',m.id)).at(-1);
  }
  private post(id:string,text:string){
    const error=this.deps.ingest(id,text);
    if(error&&/spend|limit|model|connect/i.test(error))this.finish(id,'failed',error);
  }
  /** His next message from the sim model, in character, from the chat so far (her bubbles as the other side). */
  private async say(id:string,auto:AutoFan):Promise<string> {
    const e=this.engine,conv=e.conversation(id),persona=AUTO_PERSONAS[auto.persona]??AUTO_PERSONAS.eager,p=e.provider();
    if(!p.enabled||!p.key)throw new Error('Connect the AI model first (Settings → AI connection)');
    const spent=e.budget();if(spent.daily+0.002>p.dailyLimit||spent.total+0.002>p.totalLimit)throw new Error('AI spend limit reached');
    const messages:{role:string;content:string}[]=[];
    for(const m of e.messages(id).slice(-30)){
      if(m.role!=='fan'&&m.role!=='ai')continue;
      const role=m.role==='fan'?'assistant':'user',text=`${m.content}${m.offer?.price?` [she sent a locked $${m.offer.price} PPV]`:m.offer?' [she sent you a free pic]':''}`,last=messages.at(-1);
      if(last?.role===role)last.content+=`\n${text}`;else messages.push({role,content:text});
    }
    if(messages.at(-1)?.role!=='user')messages.push({role:'user',content:'(she has not answered yet)'});
    const bought=auto.bought&&auto.sent===auto.boughtAt?' You just unlocked her PPV and liked what you saw: react to it.':'';
    const style=fanStyle(e.store,auto.persona,id);
    const system=`You play an adult man named ${conv.fan.name} texting a creator on a subscription site you just subscribed to. ${persona.who}${bought} Text like a real guy: mostly lowercase, short, casual, typos are fine.${persona.burst?' Send 2–3 short messages, one per line.':' Usually one short message.'} Write only your next message: no quotes, no narration, no stage directions, never her lines.${style.lines.length?` Real fans like you texted like this (copy how they text and the kind of things they say, never the exact words): ${style.lines.map(l=>JSON.stringify(l)).join(' · ')}`:''}`;
    const sim={...DEFAULT_SIM,...(p.brain?.model?{model:p.brain.model,providerOnly:p.brain.providerOnly??[],inputPrice:p.brain.inputPrice??DEFAULT_SIM.inputPrice,outputPrice:p.brain.outputPrice??DEFAULT_SIM.outputPrice}:{})};
    const result=await e.ai.run({lane:'reply'},async()=>{
      const response=await e.transport('https://openrouter.ai/api/v1/chat/completions',{method:'POST',signal:AbortSignal.timeout(90_000),headers:{Authorization:`Bearer ${p.key}`,'Content-Type':'application/json','X-OpenRouter-Title':'hole.fm'},
        body:JSON.stringify({...modelExtras(sim.model),model:sim.model,max_tokens:80,temperature:0.9,provider:{data_collection:'deny',...(sim.providerOnly.length?{only:sim.providerOnly}:{})},messages:[{role:'system',content:system},...messages]})});
      return response.ok?await response.json():undefined;
    });
    const usage=result?.usage??{},cost=Number(usage.cost??((usage.prompt_tokens??0)*sim.inputPrice+(usage.completion_tokens??0)*sim.outputPrice)/1e6)||0;
    e.store.put('usage',randomUUID(),{cost,createdAt:Date.now(),role:'auto_fan',model:sim.model},conv.creatorId);
    const raw=String(result?.choices?.[0]?.message?.content??'');
    if(!raw)throw new Error('The sim fan did not answer');
    // The sim model sometimes writes its own instructions back ("(I am to write only my next message…)"): never sent as his text.
    const lines=raw.split('\n').map(l=>l.replace(/^(?:him|me|fan|[A-Z][a-z]+)\s*:\s*/,'').replace(/^["'*]+|["'*]+$/g,'').replace(/\*[^*]+\*/g,'').trim()).filter(l=>l&&!SIM_META.test(l));
    if(!lines.length)throw new Error('The sim fan broke character');
    return lines.join('\n').slice(0,300);
  }
}
