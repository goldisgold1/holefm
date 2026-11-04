// Playground: chat with her as a fan, the way a real fan would. Replies are sent automatically, bubbles arrive one by one,
// paid messages show as locked cards you can unlock, and "New context" jumps ahead to a new session. Placeholder PPVs
// let a test chat sell before her vault is ready; they exist only here and are never sent to a platform.
import React,{useEffect,useMemo,useRef,useState} from 'react';
import {BookmarkPlus,Bot,Check,ChevronLeft,DollarSign,Lock,LockOpen,MessageSquarePlus,PanelRight,RotateCcw,Send,Sparkles,TimerReset} from 'lucide-react';
import {Feedback,ReplyToolsStyles} from './reply-tools.tsx';
import {AiNote,AiNotesSwitch,FunnelBar,FunnelStyles,LEVEL_LABEL,infoFromDetail,useToggle,type Tracker} from './funnel.tsx';
import {ComposerStyles} from './composer.tsx';
import {InboxStyles,ToolsPanel} from './inbox-ui.tsx';
import {api} from './api.ts';
import {FACTS_CSS,FactsPanel} from './facts-panel.tsx';
import {WhyPanel,WhyStyles} from './why-panel.tsx';
import {Avatar,ChatStyles,MediaTiles,MediaViewer,Typing,clock,dayLabel,groupOf,type ChatMedia} from './chat-ui.tsx';
import {STAGE_LABELS,VOICE_MOMENTS,voiceLevelOf,type AIConfig,type AutoFan,type Conversation,type Creator,type Fan,type Job,type Message,type QaFeedback,type ReplyInfo} from '../shared/types.ts';

const FAN_NAMES=['Josh','Mike','Ryan','Alex','Jake','Leo','Sam','Chris','Matt','Dan'];
// Auto fans (server/auto-qa.ts): a sim fan built from real fans' lines and the owner's own test lines plays a chat to a
// checkpoint for the owner to take over, or a rapport run to watch and flag live.
const PERSONA_LABEL:Record<string,string>={slowsext:'Slow sexter',fastsext:'Fast sexter',buyer:'Buys everything',haggler:'Haggler',dealer:'Names his price',broke:'Broke',ignorer:'Never buys',eager:'Eager',dry:'Dry',shy:'Shy',flirty:'Flirty',horny:'Horny',burst:'Bursts',asker:'Asks a lot',details:'Tells details'};
const UNTIL_LABEL:Record<AutoFan['until'],string>={free_pic:'to her free pic',first_ppv:'to her first PPV',first_unlock:'to his first unlock',turns:''};
const READY_LABEL:Record<AutoFan['until'],string>={free_pic:'free pic out',first_ppv:'PPV waiting',first_unlock:'after his unlock',turns:'done'};
const autoTag=(a:AutoFan)=>a.status==='playing'?`🤖 ${PERSONA_LABEL[a.persona]??a.persona} · playing ${a.sent}${a.until==='turns'?`/${a.turns}`:''}`:a.status==='ready'?`✅ Ready · ${READY_LABEL[a.until]}`:a.status==='done'?`🤖 ${PERSONA_LABEL[a.persona]??a.persona} · done`:`🤖 ${PERSONA_LABEL[a.persona]??a.persona} · ${a.status}`;
const testFan=(name:string):Fan=>({name,nickname:'',lists:[],timezone:'America/New_York',ageStatus:'verified_adult',consent:'granted',newSubscriber:true});
const selectionKey=(creatorId:string)=>`holeai.playground.chat.${creatorId}`;
const remember=(creatorId:string,id:string)=>{try{localStorage.setItem(selectionKey(creatorId),id);}catch{/* optional */}};
const recalled=(creatorId:string)=>{try{return localStorage.getItem(selectionKey(creatorId))??'';}catch{return '';}};
const ACTIVE=['pending','generating','ready','queued'];
/** An item she sent, as chat media: its vault thumbnail when there is one (placeholders have none). */
const itemMedia=(m:{name?:string;type?:string;thumb?:string},locked:boolean):ChatMedia=>({kind:m.type==='video'?'video':'image',thumb:m.thumb,name:m.name,locked});

export function Playground({creatorId,setCreatorId,ready,onError}:{creatorId:string;setCreatorId:(id:string)=>void;ready:boolean;onError:(s:string)=>void}){
  const [creators,setCreators]=useState<Creator[]>([]),[chats,setChats]=useState<Conversation[]>([]),[selected,setSelected]=useState(''),[detail,setDetail]=useState<any>();
  const [text,setText]=useState(''),[panel,setPanel]=useState<'why'|'settings'|'facts'>(),[model,setModel]=useState<boolean>(),[busy,setBusy]=useState(false),[view,setView]=useState<{items:ChatMedia[];index:number}>();
  const [saved,setSaved]=useState<Set<string>>(new Set()),[autoOpen,setAutoOpen]=useState(false),[tipping,setTipping]=useState(false);
  const [notes,setNotes]=useToggle('holeai.chat.aiNotes',true);
  const [shown,setShown]=useState<Set<string>>(new Set()),queueRef=useRef<string[]>([]),threadRef=useRef<HTMLDivElement>(null),creatorRef=useRef(creatorId);creatorRef.current=creatorId;
  const selectedRef=useRef('');selectedRef.current=selected;

  async function loadChats(pick?:string){
    const [c,all]=await Promise.all([api<Creator[]>('/api/creators'),api<Conversation[]>('/api/conversations')]);
    setCreators(c);const owner=creatorRef.current||c[0]?.id;if(!owner)return;if(!creatorRef.current)setCreatorId(owner);
    const mine=all.filter(x=>x.creatorId===owner&&x.playground).sort((a,b)=>b.updatedAt-a.updatedAt);setChats(mine);
    const want=pick??selectedRef.current??'';
    if(!mine.some(x=>x.id===want)){const next=mine.find(x=>x.id===recalled(owner))??mine[0];setSelected(next?.id??'');}else setSelected(want);
  }
  useEffect(()=>{setSelected('');setDetail(undefined);void loadChats().catch(e=>onError(e.message));},[ready,creatorId]);// eslint-disable-line react-hooks/exhaustive-deps
  useEffect(()=>{api<any>('/api/provider').then(p=>setModel(!!(p.enabled&&p.hasKey))).catch(()=>setModel(false));},[ready]);
  useEffect(()=>{
    if(!selected){setDetail(undefined);return;}
    remember(creatorId,selected);let live=true,first=true;
    const tick=()=>api(`/api/conversations/${selected}`).then(d=>{if(!live||d.conversation.id!==selectedRef.current)return;
      // The first load shows the history at once; later bubbles arrive one by one.
      if(first){first=false;setShown(new Set(d.messages.map((m:Message)=>m.id)));queueRef.current=[];}
      setDetail(d);}).catch(e=>onError(e.message));
    void tick();const t=setInterval(tick,800);
    // The chat list (stage, message count) follows along every few seconds.
    const list=setInterval(()=>{void loadChats().catch(()=>{});},4000);
    return()=>{live=false;clearInterval(t);clearInterval(list);};
  },[selected]);// eslint-disable-line react-hooks/exhaustive-deps

  const messages:Message[]=detail?.messages??[];
  // New bubbles from her are revealed one at a time, with typing in between (her texting rhythm, not a wall of text).
  useEffect(()=>{
    const fresh=messages.filter(m=>!shown.has(m.id)&&!queueRef.current.includes(m.id));
    if(!fresh.length)return;
    const fans=fresh.filter(m=>m.role!=='ai').map(m=>m.id);
    if(fans.length)setShown(s=>new Set([...s,...fans]));
    queueRef.current.push(...fresh.filter(m=>m.role==='ai').map(m=>m.id));
  },[messages.map(m=>m.id).join()]);// eslint-disable-line react-hooks/exhaustive-deps
  // Each bubble waits for its own typing gap, in real time (owner QA 2026-10-12: the 4× speed-up made 2–3 bubbles land at once).
  const nextAt=useRef(0);
  useEffect(()=>{const t=setInterval(()=>{
    const id=queueRef.current[0];if(!id||Date.now()<nextAt.current)return;
    queueRef.current.shift();setShown(s=>new Set([...s,id]));
    const all=(detail?.messages??[]) as Message[],k=all.findIndex(m=>m.id===id),after=all[k+1];
    const gap=after&&after.role==='ai'&&after.jobId===all[k]?.jobId?after.at-all[k].at:400;
    nextAt.current=Date.now()+Math.min(22_000,Math.max(400,gap));
  },150);return()=>clearInterval(t);},[detail?.messages]);
  useEffect(()=>{threadRef.current?.scrollTo({top:threadRef.current.scrollHeight,behavior:'smooth'});},[shown.size,detail?.jobs?.length]);

  const conv:Conversation|undefined=detail?.conversation?.id===selected?detail.conversation:undefined;
  const jobs:Job[]=detail?.jobs??[];
  // While she waits for him to finish (server/rules.ts settleDelay) she is not typing yet.
  const typing=jobs.some(j=>ACTIVE.includes(j.status)&&!(j.status==='pending'&&(j.startAt??0)>Date.now()))||queueRef.current.length>0;
  const failed=[...jobs].sort((a,b)=>b.createdAt-a.createdAt)[0];
  const lastFailed=failed&&['failed','needs_review','interrupted'].includes(failed.status)?failed:undefined;
  const visible=messages.filter(m=>shown.has(m.id));
  const creator=creators.find(c=>c.id===creatorId),herName=creator?.config.creatorName||creator?.name||'Her';

  async function run(fn:()=>Promise<unknown>){setBusy(true);try{await fn();onError('');}catch(e){onError((e as Error).message);}finally{setBusy(false);}}
  async function newChat(name?:string){
    if(!creatorId)return;
    const fan=name??FAN_NAMES[Math.floor(Math.random()*FAN_NAMES.length)];
    const c=await api<Conversation>('/api/conversations','POST',{creatorId,fan:testFan(fan),mode:'auto',playground:{placeholders:true}});
    setShown(new Set());queueRef.current=[];await loadChats(c.id);
  }
  const startAuto=(kind:'selling'|'rapport'|'ppv')=>run(async()=>{setAutoOpen(false);const made=await api<Conversation[]>(`/api/creators/${encodeURIComponent(creatorId)}/auto-qa`,'POST',{kind});setShown(new Set());queueRef.current=[];await loadChats(made[0]?.id);});
  async function send(e?:React.FormEvent){
    e?.preventDefault();const content=text.trim();if(!content||!conv)return;setText('');
    await api(`/api/conversations/${conv.id}/messages`,'POST',{content,eventId:crypto.randomUUID(),role:'fan',autoGenerate:true,source:model?'model':'replay',pipeline:'two_layer'});
  }
  const retry=()=>run(()=>api(`/api/conversations/${conv!.id}/draft`,'POST',{source:model?'model':'replay',requestId:crypto.randomUUID(),pipeline:'two_layer'}));
  const unlock=(m:Message)=>run(()=>api(`/api/conversations/${conv!.id}/purchase`,'POST',{messageId:m.id}));
  const purchased=new Set((conv?.state.offers??[]).filter(o=>o.status==='unlocked').map(o=>o.messageId));
  const tracker:Tracker|undefined=detail?.tracker,jobOf=new Map(jobs.map(j=>[j.id,j]));
  const replies:Record<string,ReplyInfo>=detail?.replies??{};
  const feedbackOf=new Map(((detail?.feedback??[]) as QaFeedback[]).map(f=>[f.jobId,f]));
  const flags=[...feedbackOf.values()].filter(f=>f.kind==='flag').length,likes=feedbackOf.size-flags;
  const saveFan=(fan:Fan)=>run(()=>api(`/api/conversations/${conv!.id}`,'PATCH',{fan}));
  const saveSettings=(config:Partial<AIConfig>)=>run(()=>api(`/api/conversations/${conv!.id}`,'PATCH',{playground:{placeholders:!!conv!.playground?.placeholders,config}}));
  // "Save as voice line": her reply goes into Persona → Voice lines under the moment it was written for (and this chat's
  // Aggressiveness level on a selling moment).
  const saveLine=(m:Message)=>{const moment=m.jobId?jobOf.get(m.jobId)?.voiceMoment:undefined;if(!moment)return;
    void run(async()=>{await api(`/api/creators/${encodeURIComponent(creatorId)}/voice-lines`,'POST',{text:m.content,moment,...(VOICE_MOMENTS[moment].pressure&&tracker?{level:tracker.level}:{})});setSaved(s=>new Set([...s,m.id]));});};

  // Opening the chat that is already open keeps its history on screen (clearing it emptied the thread until a reload).
  const openChat=(id:string)=>{if(id===selected)return;setShown(new Set());queueRef.current=[];setSelected(id);};
  const funnel=useMemo(()=>infoFromDetail(detail),[detail]);
  const tabs:[string,string][]=[['why','Why'],['settings','Test settings'],['facts','Facts']];
  return <main className="pg">
    <PlaygroundStyles/><WhyStyles/><ChatStyles/><ReplyToolsStyles/><InboxStyles/><FunnelStyles/><ComposerStyles/>
    <div className={`ix hc${conv?' has-thread':''}`}>
    <aside className="ix-list pg-side">
      <div className="pg-side-head"><div><h2>Playground</h2><p>Text her like a fan would. Her real settings; nothing reaches a platform.</p></div></div>
      <div className="pg-side-tools">
        <select aria-label="Playground creator" value={creatorId} onChange={e=>{setCreatorId(e.target.value);setSelected('');}}>{creators.map(c=><option key={c.id} value={c.id}>{c.config.creatorName||c.name} · {c.platform}{creators.filter(x=>(x.config.creatorName||x.name)===(c.config.creatorName||c.name)).length>1?` · ${c.id.replace(/^(?:acct_demo_|st_|fv_demo_)/,'')}`:''}</option>)}</select>
        <div className="pg-side-btns"><button className="primary" disabled={!creatorId||busy} onClick={()=>void run(()=>newChat())}><MessageSquarePlus size={15}/>New chat</button>
          <div className="pg-auto-wrap"><button title="A sim fan built from real fans texts her for you" disabled={!creatorId||busy||model===false} onClick={()=>setAutoOpen(o=>!o)}><Bot size={15}/>Auto fans</button>
            {autoOpen&&<div className="pg-auto-menu">
              <button onClick={()=>void startAuto('selling')}><b>Ready for selling</b><small>3 chats played up to her free pic, her first PPV and his first unlock, then they're yours to carry on. About $0.15.</small></button>
              <button onClick={()=>void startAuto('ppv')}><b>PPV selling run</b><small>7 fans: buys everything, haggles "so expensive", names his price, broke, never buys, a slow and a fast sexter. 30 messages each, about 30 min. About $1.20.</small></button>
              <button onClick={()=>void startAuto('rapport')}><b>Rapport + tease run</b><small>7 fans (dry, shy, flirty, horny, bursts, asks a lot, tells details), 16 messages each: rapport, then her flirting. Live: 🚩 / 👍 as they go. About $0.60.</small></button>
            </div>}</div></div>
      </div>
      {model===false&&<p className="pg-warn">No model connected: replies are placeholder text. Connect OpenRouter in Settings → AI connection.</p>}
      <div className="ix-list-body">{chats.length?chats.map(c=><button key={c.id} type="button" className={`ix-row${c.id===selected?' active':''}`} onClick={()=>openChat(c.id)}>
        <span className="ix-av"><Avatar name={c.fan.name} size={40}/>{c.state.purchases?<em>{c.state.purchases} bought</em>:null}</span>
        <span className="ix-row-main"><span className="ix-row-top"><b>{c.fan.name}</b><small>{c.state.turns} turns</small></span>
          <span className="ix-row-tags"><i className="ix-stage">{STAGE_LABELS[c.state.stage]??c.state.stage}</i>{c.playground?.auto&&<i className={`pg-auto-tag ${c.playground.auto.status}`}>{autoTag(c.playground.auto)}</i>}</span></span>
      </button>):<div className="ix-empty"><b>No test chats yet</b><span>Start one and text her like a fan.</span></div>}</div>
    </aside>
    {!conv?<section className="ix-thread empty pg-empty"><Sparkles size={30}/><h1>Talk to {herName}</h1><p className="muted">Start a chat and text her like a fan would. She answers on her own; paid messages show up as locked cards.</p><button className="primary" disabled={!creatorId||busy} onClick={()=>void run(()=>newChat())}>Start a chat</button></section>:<>
    <section className="ix-thread">
      <header className="ix-head">
        <button className="ix-icon ix-back" aria-label="Back to test chats" onClick={()=>setSelected('')}><ChevronLeft size={18}/></button>
        <Avatar name={herName} size={40}/>
        <div className="ix-who"><b>{herName}</b><small>{typing?'typing…':`with ${conv.fan.name} · test fan`}</small></div>
        <span className="ix-sp"/>
        <div className="ix-head-actions">
          {feedbackOf.size>0&&<span className="pg-fb-count" title="Your feedback in this chat">{flags?`🚩 ${flags}`:''}{flags&&likes?' · ':''}{likes?`👍 ${likes}`:''}</span>}
          <AiNotesSwitch on={notes} set={setNotes}/>
          <button title="New context: he comes back 8 hours later (a new session)" disabled={busy} onClick={()=>void run(()=>api(`/api/conversations/${conv.id}/new-context`,'POST',{hours:8}))}><TimerReset size={14}/>New context</button>
          <button title="Start over with the same fan" disabled={busy} onClick={()=>void run(()=>newChat(conv.fan.name))}><RotateCcw size={14}/>Restart</button>
          <button className={panel?'on':''} aria-pressed={!!panel} title="Why she said that, test settings and facts" onClick={()=>setPanel(panel?undefined:'why')}><PanelRight size={14}/>Tools</button>
        </div>
      </header>
      {conv.playground?.auto&&(a=>a&&<div className={`pg-auto-banner ${a.status}`}><Bot size={15}/>
        <span>{a.status==='playing'?<>Auto fan ({PERSONA_LABEL[a.persona]??a.persona}) is texting her {a.until==='turns'?`· ${a.sent}/${a.turns}`:`${UNTIL_LABEL[a.until]} · ${a.sent} messages`}. 🚩 / 👍 her replies as they come; typing here takes over.</>:a.note??a.status}</span>
        {a.status==='playing'&&<button disabled={busy} onClick={()=>void run(()=>api(`/api/conversations/${conv.id}/auto-qa/stop`,'POST',{}))}>Stop</button>}</div>)(conv.playground.auto)}
      <FunnelBar info={funnel}/>
      <div className="hc-thread" ref={threadRef}>
        {visible.length===0&&!typing&&<p className="pg-hint">Say hi to {herName} 👋</p>}
        {visible.map((m,i)=>{
          // Same sender within two minutes is one group (the time under its last bubble); a 6-hour gap is a new session.
          const g=groupOf(visible,i,x=>x.role==='fan'?'fan':'her',x=>x.at),gap=g.gap>=6*3600_000;
          const unlocked=purchased.has(m.id),media=m.offer?.media.map(x=>itemMedia(x,m.offer!.price>0&&!unlocked))??[];
          const endOfJob=m.role==='ai'&&m.jobId&&(g.last||visible[i+1]?.jobId!==m.jobId);
          return <React.Fragment key={m.id}>
            {(g.day||gap)&&<p className="hc-day">{gap&&!g.day?`${Math.round(g.gap/3600_000)} hours later`:dayLabel(m.at)}</p>}
            <div className={`hc-row ${m.role==='fan'?'fan':'her'}${g.grouped&&!gap?' grouped':''}`}>
              {m.role==='ai'&&m.jobId&&jobOf.get(m.jobId)?.voiceMoment?<div className="pg-say">
                <button type="button" className={`pg-save${saved.has(m.id)?' done':''}`} disabled={busy||saved.has(m.id)} aria-label="Save as voice line"
                  title={saved.has(m.id)?'Saved to Persona → Voice lines':`Save as voice line (${VOICE_MOMENTS[jobOf.get(m.jobId)!.voiceMoment!].label})`} onClick={()=>saveLine(m)}>{saved.has(m.id)?<Check size={13}/>:<BookmarkPlus size={13}/>}</button>
                <div className="hc-bubble">{m.content}</div></div>:<div className="hc-bubble">{m.content}</div>}
              {m.offer&&m.offer.price>0&&<PpvCard price={m.offer.price} media={media} placeholder={m.offer.media.some(x=>(x as any).placeholder)} names={m.offer.media.map(x=>x.name??'').filter(Boolean)} unlocked={unlocked} busy={busy} onUnlock={()=>void unlock(m)} onOpen={k=>setView({items:media.map(x=>({...x,locked:false})),index:k})}/>}
              {m.offer&&!(m.offer.price>0)&&media.length>0&&<MediaTiles items={media} onOpen={media.some(x=>x.thumb)?k=>setView({items:media,index:k}):undefined}/>}
              {g.last&&<span className="hc-time">{clock(m.at)}</span>}
              {endOfJob&&<div className="ix-ai-foot">{notes&&<AiNote info={replies[m.jobId!]}/>}<Feedback conversationId={conv.id} jobId={m.jobId!} saved={feedbackOf.get(m.jobId!)} onError={onError}/></div>}
            </div>
          </React.Fragment>;
        })}
        {typing&&<Typing label={`${herName} is typing`}/>}
        {lastFailed&&!typing&&<div className="pg-failed"><span>Her reply didn't go through{lastFailed.error?`: ${lastFailed.error}`:''}</span><button onClick={()=>void retry()} disabled={busy}>Retry</button></div>}
        {conv.takeover&&<p className="pg-gap">A person has taken over this chat{detail.decision.handoff?` (${detail.decision.handoff})`:''}.</p>}
      </div>
      <form className="cx" onSubmit={e=>void send(e)}>
        <div className="cx-box">
          <textarea rows={1} aria-label="Message as the fan" placeholder={`Message ${herName} as ${conv.fan.name}…`} value={text} onChange={e=>setText(e.target.value)} disabled={conv.takeover}
            onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();void send();}}}/>
          <div className="cx-bar">
            <button className="cx-tool" type="button" aria-label="Simulate a tip from the fan" title="Simulate a tip from the fan" onClick={()=>setTipping(t=>!t)} disabled={busy||conv.takeover}><DollarSign size={18}/></button>
            {tipping&&<span className="pg-tip">{[5,10,20,50].map(n=><button key={n} type="button" disabled={busy} onClick={()=>{setTipping(false);void run(()=>api(`/api/conversations/${conv.id}/tip`,'POST',{amountUsd:n}));}}>${n} tip</button>)}</span>}
            <span className="cx-sp"/><small className="pg-as">You are {conv.fan.name}</small>
            <button className="cx-send text" type="submit" aria-label="Send" disabled={!text.trim()||conv.takeover}><Send size={15}/></button>
          </div>
        </div>
      </form>
    </section>
    {panel&&<ToolsPanel name={herName} tabs={tabs} tab={panel} setTab={t=>setPanel(t as typeof panel)} onClose={()=>setPanel(undefined)}>
      {panel==='why'&&<WhyPanel detail={detail} embedded/>}
      {panel==='settings'&&tracker&&<SettingsPanel conv={conv} t={tracker} busy={busy} onSave={saveSettings} onFan={saveFan} onPlaceholders={on=>void run(()=>api(`/api/conversations/${conv.id}`,'PATCH',{playground:{placeholders:on}}))}/>}
      {panel==='facts'&&<FactsPanel conversationId={conv.id} onError={onError}/>}
    </ToolsPanel>}
    {view&&<MediaViewer items={view.items} index={view.index} onClose={()=>setView(undefined)}/>}
    </>}
    </div>
  </main>;
}

/** A paid message as the fan sees it: blurred until he unlocks it, then the photos open and videos play (when the vault has them). */
function PpvCard({price,media,names,placeholder,unlocked,busy,onUnlock,onOpen}:{price:number;media:ChatMedia[];names:string[];placeholder:boolean;unlocked:boolean;busy:boolean;onUnlock:()=>void;onOpen:(index:number)=>void}){
  return <div className="hc-card">
    <MediaTiles items={media} onOpen={unlocked&&media.some(m=>m.thumb)?onOpen:undefined}/>
    <div className="hc-card-foot">{unlocked?<LockOpen size={18}/>:<Lock size={18}/>}<div><b>{`$${price.toFixed(price%1?2:0)}`}</b><small>{names.join(', ')||`${media.length} item${media.length===1?'':'s'}`}{placeholder?' · placeholder':''}</small></div>
      {unlocked?<span className="hc-state good">Unlocked</span>:<button disabled={busy} onClick={onUnlock}>Unlock</button>}</div>
  </div>;
}

const usd=(n:number)=>`$${n%1?n.toFixed(2):n}`;

/** A number setting that saves when you leave the field or press Enter (not on every keystroke). */
function NumberSetting({label,hint,value,min,max,onCommit}:{label:string;hint:string;value:number;min:number;max:number;onCommit:(n:number)=>void}){
  const [draft,setDraft]=useState(String(value));
  useEffect(()=>setDraft(String(value)),[value]);
  const commit=()=>{const n=Math.round(Number(draft));if(Number.isFinite(n)&&n>=min&&n<=max&&n!==value)onCommit(n);else setDraft(String(value));};
  return <label className="pg-set-row"><span><b>{label}</b><small>{hint}</small></span>
    <input type="number" min={min} max={max} value={draft} onChange={e=>setDraft(e.target.value)} onBlur={commit} onKeyDown={e=>{if(e.key==='Enter')(e.target as HTMLInputElement).blur();}}/></label>;
}

/** Playground → Test settings: Aggressiveness, Funnel pacing and Negotiation for this test chat only; her settings stay. */
// His time zone decides which script time windows are open (evenings 6 pm–midnight, nights 10 pm–3 am, his local time).
const ZONES=['America/Los_Angeles','America/New_York','Europe/London','Asia/Ho_Chi_Minh','Australia/Sydney'];
const localTime=(tz:string)=>{try{return new Date().toLocaleTimeString('en-US',{timeZone:tz,hour:'numeric',minute:'2-digit'});}catch{return '';}};
function SettingsPanel({conv,t,busy,onSave,onFan,onPlaceholders}:{conv:Conversation;t:Tracker;busy:boolean;onSave:(config:Partial<AIConfig>)=>void;onFan:(fan:Fan)=>void;onPlaceholders:(on:boolean)=>void}){
  const [lists,setLists]=useState<{id:string;name:string}[]>([]);
  useEffect(()=>{api<{id:string;name:string}[]>(`/api/creators/${encodeURIComponent(conv.creatorId)}/lists`).then(l=>setLists(Array.isArray(l)?l:[])).catch(()=>setLists([]));},[conv.creatorId]);
  const zones=ZONES.includes(conv.fan.timezone)?ZONES:[conv.fan.timezone,...ZONES];
  const toggle=(id:string,on:boolean)=>onFan({...conv.fan,lists:on?[...new Set([...conv.fan.lists,id])]:conv.fan.lists.filter(x=>x!==id)});
  const o:Partial<AIConfig>=conv.playground?.config??{},[aggro,setAggro]=useState(t.aggro);
  useEffect(()=>setAggro(t.aggro),[t.aggro]);
  const set=(patch:Partial<AIConfig>)=>onSave({...o,...patch,...(patch.pacing?{pacing:{...o.pacing,...patch.pacing}}:{}),...(patch.negotiation?{negotiation:{...o.negotiation,...patch.negotiation}}:{})});
  const saveAggro=()=>{if(Math.abs(aggro-t.aggro)>0.001)set({aggroMult:Number(aggro.toFixed(2))});};
  return <div className="pg-settings" aria-label="Test settings">
    <p className="muted pg-set-note">Only this test chat. Her real settings don't change.{Object.keys(o).length?' Changed here: '+Object.keys(o).map(k=>({aggroMult:'Aggressiveness',pacing:'Funnel pacing',negotiation:'Negotiation'} as Record<string,string>)[k]??k).join(', ')+'.':''}</p>
    <label className="pg-set-row is-col"><span><b>Aggressiveness</b><small>{aggro.toFixed(2)}× · {LEVEL_LABEL[voiceLevelOf(aggro)]}</small></span>
      <input type="range" min={1} max={2.5} step={0.05} value={aggro} aria-label="Aggressiveness" onChange={e=>setAggro(Number(e.target.value))} onPointerUp={saveAggro} onKeyUp={saveAggro} onBlur={saveAggro}/></label>
    <h4>Funnel pacing</h4>
    <NumberSetting label="Turns before teasing" hint="Rapport first" value={t.rapportTurns} min={1} max={12} onCommit={n=>set({pacing:{rapportTurns:n}})}/>
    <NumberSetting label="Turns before first PPV" hint="Latest point if he is not warming up" value={t.firstPpvFloor} min={2} max={20} onCommit={n=>set({pacing:{firstPpvFloor:n}})}/>
    <NumberSetting label="Heated turns between PPVs" hint="After each purchase" value={t.hotTurns} min={1} max={10} onCommit={n=>set({pacing:{hotTurns:n}})}/>
    <h4>Negotiation</h4>
    <label className="pg-set-row"><span><b>Negotiate prices</b><small>Holds, then "just for u", then one final price</small></span><input type="checkbox" checked={t.negotiation.enabled} onChange={e=>set({negotiation:{enabled:e.target.checked}})}/></label>
    {t.negotiation.enabled&&<NumberSetting label="Biggest discount (%)" hint={`Never under ${usd(t.negotiation.floorUsd)}`} value={t.negotiation.maxDiscountPct} min={0} max={60} onCommit={n=>set({negotiation:{maxDiscountPct:n}})}/>}
    <h4>Test chat</h4>
    <label className="pg-set-row"><span><b>Placeholder PPVs</b><small>Stand-in sets she can sell at your ladder and script prices, for a page without a vault. Off: she sells like live.</small></span><input type="checkbox" disabled={busy} checked={!!conv.playground?.placeholders} onChange={e=>onPlaceholders(e.target.checked)}/></label>
    <h4>Him</h4>
    <label className="pg-set-row"><span><b>His time zone</b><small>Script time windows use his local time</small></span><select aria-label="His time zone" value={conv.fan.timezone} disabled={busy} onChange={e=>onFan({...conv.fan,timezone:e.target.value})}>{zones.map(z=><option key={z} value={z}>{z.split('/').pop()!.replace(/_/g,' ')} · {localTime(z)}</option>)}</select></label>
    <NumberSetting label="Spent on her page ($)" hint="Big spenders start higher on the ladder and on Auto script prices" value={conv.fan.spentUsd??0} min={0} max={100000} onCommit={n=>onFan({...conv.fan,spentUsd:n})}/>
    {lists.map(l=><label key={l.id} className="pg-set-row"><span><b>On her {l.name} list</b><small>Scripts for {l.name} start for him</small></span><input type="checkbox" disabled={busy} checked={conv.fan.lists.includes(l.id)} onChange={e=>toggle(l.id,e.target.checked)}/></label>)}
    <button className="pg-set-reset" disabled={!Object.keys(o).length||busy} onClick={()=>onSave({})}>Use her settings</button>
  </div>;
}

function PlaygroundStyles(){
  return <style>{FACTS_CSS+`
    #holeai-extension-host .pg{height:100%;display:flex;flex-direction:column;min-height:0}
    #holeai-extension-host .pg>.ix{margin:16px 24px 24px}
    #holeai-extension-host .pg-side-head{display:flex;align-items:flex-start;gap:10px;padding:16px 14px 8px}
    #holeai-extension-host .pg-side-head h2{margin:0;font-size:18px;font-weight:700}
    #holeai-extension-host .pg-side-head p{margin:2px 0 0;font-size:12px;color:var(--muted);line-height:1.4}
    #holeai-extension-host .pg-side-tools{display:flex;flex-direction:column;gap:8px;padding:4px 12px 12px;border-bottom:1px solid rgb(var(--border-rgb)/.6)}
    #holeai-extension-host .pg-side-tools select{width:100%;height:36px;min-height:0;border-radius:10px;font-size:12.5px}
    #holeai-extension-host .pg-side-btns{display:grid;grid-template-columns:1fr 1fr;gap:6px}
    #holeai-extension-host .pg-side-btns button{width:100%;justify-content:center;min-height:36px;border-radius:999px;font-size:12.5px}
    #holeai-extension-host .pg-auto-wrap{position:relative;display:flex}
    #holeai-extension-host .pg-auto-menu{position:absolute;z-index:30;top:calc(100% + 6px);right:0;width:min(320px,calc(100vw - 24px));display:flex;flex-direction:column;gap:6px;padding:8px;background:var(--card);border-radius:14px;box-shadow:0 0 0 1px rgb(var(--border-rgb)),0 18px 40px -12px rgb(0 0 0/.35)}
    #holeai-extension-host .pg-auto-menu button{display:flex;flex-direction:column;align-items:flex-start;gap:3px;text-align:left;padding:9px 11px;border-radius:10px;border:0;background:transparent;color:var(--text)}
    #holeai-extension-host .pg-auto-menu button:hover{background:rgb(var(--muted-rgb)/.7)}
    #holeai-extension-host .pg-auto-menu small{font-size:11px;line-height:1.35;color:var(--muted);font-weight:400;white-space:normal}
    #holeai-extension-host .pg-auto-tag{background:rgb(var(--muted-rgb));color:var(--muted);max-width:150px;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .pg-auto-tag.ready{background:color-mix(in srgb,var(--good) 15%,transparent);color:var(--good)}
    #holeai-extension-host .pg-warn{margin:0;padding:8px 14px;font-size:11.5px;color:var(--warn);background:color-mix(in srgb,var(--warn) 7%,transparent)}
    #holeai-extension-host .pg-auto-banner{display:flex;align-items:center;gap:8px;margin:8px 14px 0;padding:8px 12px;border-radius:12px;font-size:12px;line-height:1.35;color:var(--text);background:color-mix(in srgb,var(--sec,#6366f1) 10%,transparent)}
    #holeai-extension-host .pg-auto-banner.ready{background:color-mix(in srgb,var(--good) 14%,transparent)}
    #holeai-extension-host .pg-auto-banner.failed,#holeai-extension-host .pg-auto-banner.stopped{background:color-mix(in srgb,var(--warn) 12%,transparent)}
    #holeai-extension-host .pg-auto-banner span{flex:1;min-width:0}
    #holeai-extension-host .pg-auto-banner button{flex:none;min-height:28px;padding:0 12px;font-size:12px;border-radius:999px}
    #holeai-extension-host .pg-empty{gap:8px;padding:30px;text-align:center}
    #holeai-extension-host .pg-empty svg{color:var(--sec,#6366f1)}#holeai-extension-host .pg-empty h1{margin:4px 0 0;font-size:20px}
    #holeai-extension-host .pg-fb-count{font-size:12px;padding:0 10px;height:28px;display:inline-flex;align-items:center;border-radius:999px;background:rgb(var(--muted-rgb))}
    #holeai-extension-host .pg-hint{margin:auto;color:var(--muted)}
    #holeai-extension-host .pg-gap{align-self:center;font-size:11px;color:var(--muted);margin:8px 0;padding:3px 10px;border:1px solid var(--border);border-radius:999px}
    #holeai-extension-host .pg-failed{align-self:flex-start;display:flex;align-items:center;gap:10px;font-size:12px;color:var(--warn);padding:6px 10px;border:1px dashed var(--border);border-radius:10px}
    #holeai-extension-host .pg-failed button{padding:4px 10px;font-size:12px}
    #holeai-extension-host .pg-tip{display:inline-flex;gap:4px;margin-left:4px}
    #holeai-extension-host .pg-tip button{min-height:0;height:28px;padding:0 10px;border:0;border-radius:999px;background:color-mix(in srgb,#22c55e 15%,transparent);color:color-mix(in oklab,#22c55e 70%,var(--text));font-size:12px;font-weight:600}
    #holeai-extension-host .pg-as{margin-right:8px;font-size:11.5px;color:var(--faint)}
    #holeai-extension-host .pg-settings{display:flex;flex-direction:column}
    #holeai-extension-host .pg-set-row{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0;padding:9px 0;border-bottom:1px solid rgb(var(--border-rgb)/.6)}
    #holeai-extension-host .pg-set-row.is-col{flex-direction:column;align-items:stretch;gap:8px}
    #holeai-extension-host .pg-set-row span{display:flex;flex-direction:column;gap:1px;min-width:0}
    #holeai-extension-host .pg-set-row b{font-size:12.5px;font-weight:600}
    #holeai-extension-host .pg-set-row small{color:var(--muted);font-size:11px}
    #holeai-extension-host .pg-set-row input[type=number]{width:72px;flex:none}
    #holeai-extension-host .pg-set-row select{width:auto;max-width:170px;flex:none}
    #holeai-extension-host .pg-set-row input[type=checkbox]{width:auto;flex:none;margin:0;accent-color:var(--sec,#6366f1)}
    #holeai-extension-host .pg-set-row input[type=range]{width:100%;margin:0;accent-color:#06b6d4}
    #holeai-extension-host .pg-settings h4{margin:16px 0 2px;font-size:11.5px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
    #holeai-extension-host .pg-set-note{margin:0 0 4px;font-size:12px;line-height:1.45}
    #holeai-extension-host .pg-set-reset{margin-top:16px;border-radius:999px}
    #holeai-extension-host .pg-say{display:flex;align-items:center;gap:6px;max-width:100%}
    #holeai-extension-host .pg-save{flex:none;padding:4px;line-height:0;border:1px solid var(--border);border-radius:8px;background:transparent;color:var(--muted);opacity:0}
    #holeai-extension-host .hc-row.her:hover .pg-save,#holeai-extension-host .pg-save:focus-visible,#holeai-extension-host .pg-save.done{opacity:1}
    #holeai-extension-host .pg-save.done{border-color:transparent;color:var(--good)}
    #holeai-extension-host .ix-tools .fi-panel.fi-embedded .fi-wrap{padding:12px 0 0}
    @media(hover:none){#holeai-extension-host .pg-save{opacity:.7}}
    @media(max-width:760px){
      #holeai-extension-host .pg>.ix{margin:0}
      #holeai-extension-host .pg-side-head p{display:none}
      #holeai-extension-host .pg-side-tools select{font-size:16px}
    }
  `}</style>;
}
