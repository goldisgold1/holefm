// Telegram Messages (owner 2026-10-13: "the Telegram chat should show the fan details, spend and AI stuff like the Stacked chat",
// Fanvue's layout): the chat list with spend and stage, the chat with the funnel bar and an AI note under each AI reply, the
// message box (text, free media or a PPV from her Stacked or DropFans vault: a Stacked paid link or a drop, behind the blurred
// preview and an "Unlock $X" button; "Sell with" picks the vault, owner 2026-10-23) and
// the Tools panel as cards. The AI keeps the chat unless it is paused or taken over.
import React,{useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {ChevronLeft,Megaphone,PanelRight,Pause,Play,Hand,Bot,X} from 'lucide-react';
import {api} from './api.ts';
import {Avatar,ChatStyles,MediaTiles,MediaViewer,clock,dayLabel,groupOf,type ChatMedia} from './chat-ui.tsx';
import {Feedback,ReplyToolsStyles} from './reply-tools.tsx';
import {AiNote,AiNotesSwitch,FunnelBar,FunnelDetails,FunnelStyles,TIER_LABEL,STYLE_LABEL,useFunnel,useToggle,type FunnelInfo} from './funnel.tsx';
import {Composer,ComposerStyles,VaultModal,type Attachment,type SendMode} from './composer.tsx';
import {AiCard,AiToggle,ChatRow,InboxStyles,ListHead,NicknameCard,NotesCard,Row,Section,SummaryCard,Tile,ToolsPanel,type ChatSort} from './inbox-ui.tsx';
import type {QaFeedback,ReplyInfo} from '../shared/types.ts';

interface Chat {id:string;name:string;username?:string;lastAt:number;last:string;spentUsd:number;needsReply:boolean;paused:boolean;takeover:boolean;stage:string;stageLabel:string;heat:number;pending:boolean;purchases:number}
interface Item {id:string;name:string;type:'photo'|'video';thumb?:string;heat?:number;description?:string;approved?:boolean}
interface Msg {id:string;role:'fan'|'ai'|'human';content:string;at:number;status?:string;jobId?:string;info?:ReplyInfo;offer?:{price:number;items:Item[];bought:boolean}}
type Via='stacked'|'dropfans';
const RULES={dropfans:{min:5,max:750,whole:true,presets:[10,15,20,30,50],hint:'It goes out as a DropFans drop.'},
  stacked:{min:1,max:500,presets:[10,15,20,30,50],hint:'It goes out as a new Stacked paid link at this price.'}};
const VIA_LABEL={stacked:'Stacked link',dropfans:'DropFans drop'};
const money=(n:number)=>`$${n%1?n.toFixed(2):n}`;
const ago=(at?:number)=>{if(!at)return '';const s=(Date.now()-at)/1000;return s<60?'now':s<3600?`${Math.floor(s/60)}m`:s<86400?`${Math.floor(s/3600)}h`:`${Math.floor(s/86400)}d`;};
const date=(at?:number)=>at?new Date(at).toLocaleDateString([],{month:'short',day:'numeric',year:'numeric'}):'—';
const stateOf=(c:{paused:boolean;takeover:boolean})=>c.takeover?'takeover':c.paused?'paused':'on' as const;
const STATE_LABEL={on:'AI on',paused:'AI paused',takeover:'Taken over'};
const toAttachment=(i:Item):Attachment=>({id:i.id,kind:i.type==='video'?'video':'image',thumb:i.thumb,name:i.name,note:i.description});

/** Her Stacked or DropFans vault for the Vault window (loaded when it is first opened; again after switching vault). */
function useTgVault(onError:(s:string)=>void,via:Via,creatorId?:string){
  const [items,setItems]=useState<Attachment[]>(),[loading,setLoading]=useState(false),[syncing,setSyncing]=useState(false);
  useEffect(()=>setItems(undefined),[via]);
  const load=useCallback(async()=>{setLoading(true);try{setItems((await api<Item[]>(`/api/telegram/chats/items?via=${via}`)).map(toAttachment));}catch(e){onError((e as Error).message);}finally{setLoading(false);}},[onError,via]);
  const sync=async()=>{setSyncing(true);try{await (via==='stacked'?api('/api/stacked/sync','POST',{creatorId}):api('/api/telegram/vault-sync','POST',{}));await load();}catch(e){onError((e as Error).message);}finally{setSyncing(false);}};
  return {items,loading,syncing,load,sync};
}
/** Which vault this send sells from: starts on the bot's seller. */
function ViaSwitch({via,setVia}:{via:Via;setVia:(v:Via)=>void}){
  return <div className="tg-via" role="radiogroup" aria-label="Sell with"><span>Sell with</span>{(['stacked','dropfans'] as Via[]).map(v=>
    <button key={v} type="button" role="radio" aria-checked={via===v} className={via===v?'on':''} onClick={()=>setVia(v)}>{VIA_LABEL[v]}</button>)}</div>;
}

export function TelegramWorkspace({onError,fanId}:{onError:(s:string)=>void;fanId?:string}){
  const [chats,setChats]=useState<Chat[]>(),[open,setOpen]=useState<string>(),[live,setLive]=useState<boolean>(),[mass,setMass]=useState(false),[seller,setSeller]=useState<{via:Via;creatorId?:string}>({via:'stacked'});
  const [search,setSearch]=useState(''),[filter,setFilter]=useState('all'),[sort,setSort]=useState<ChatSort>('recent');
  const loadChats=useCallback(async()=>{try{const [c,s]=await Promise.all([api<Chat[]>('/api/telegram/chats'),api<{liveSend:boolean;seller?:Via;creatorId?:string}>('/api/telegram/status')]);setChats(c);setLive(s.liveSend);
    setSeller(o=>o.via===(s.seller??'dropfans')&&o.creatorId===s.creatorId?o:{via:s.seller??'dropfans',creatorId:s.creatorId});}catch(e){onError((e as Error).message);}},[onError]);
  useEffect(()=>{void loadChats();const t=setInterval(()=>void loadChats(),10000);return()=>clearInterval(t);},[loadChats]);
  // Opened from the Fan Center ("Open chat"): his chat, by his Telegram id or the chat id.
  useEffect(()=>{if(!fanId||!chats)return;const hit=chats.find(c=>c.id===fanId)??chats.find(c=>c.id.endsWith(fanId));if(hit)setOpen(hit.id);},[fanId,chats?.length]);// eslint-disable-line react-hooks/exhaustive-deps
  const list=useMemo(()=>{const q=search.trim().toLowerCase();let l=(chats??[]).filter(c=>!q||`${c.name} ${c.username??''}`.toLowerCase().includes(q));
    if(filter==='reply')l=l.filter(c=>c.needsReply);if(filter==='buyers')l=l.filter(c=>c.spentUsd>0);
    return sort==='spend'?[...l].sort((a,b)=>b.spentUsd-a.spentUsd):sort==='unread'?[...l].sort((a,b)=>Number(b.needsReply)-Number(a.needsReply)||b.lastAt-a.lastAt):l;},[chats,search,filter,sort]);
  const current=chats?.find(c=>c.id===open);
  return <div className={`ix hc${current?' has-thread':''}`}>
    <ChatStyles/><ReplyToolsStyles/><InboxStyles/><FunnelStyles/><ComposerStyles/><style>{CSS}</style>
    <aside className="ix-list">
      <ListHead search={search} setSearch={setSearch} filters={[['all','All'],['reply','Needs reply'],['buyers','Buyers']]} filter={filter} setFilter={setFilter} sort={sort} setSort={setSort}
        extra={!!chats?.length&&<button type="button" title="One message to all her Telegram chats" onClick={()=>setMass(true)}><Megaphone size={14}/>Mass</button>}/>
      {live===false&&<p className="tg-live-off">Live sending is off: sends are logged, nothing reaches Telegram.</p>}
      <div className="ix-list-body">{!chats?<p className="ix-empty">Loading chats…</p>:list.length?list.map(c=>
        <ChatRow key={c.id} name={c.name} at={c.lastAt} last={c.last} spent={c.spentUsd} stage={c.stageLabel} ai={stateOf(c)} unread={c.needsReply} active={c.id===open} onClick={()=>setOpen(c.id)}/>)
        :<div className="ix-empty"><b>No chats here</b><span>{chats.length?'Nobody matches.':'Fans who message her Telegram account show up here.'}</span></div>}</div>
    </aside>
    {current?<Thread key={current.id} chat={current} live={live} seller={seller} onBack={()=>setOpen(undefined)} onChanged={loadChats} onError={onError}/>:<div className="ix-thread empty"><div className="ix-empty"><b>Pick a chat</b><span>Messages you send here go out from her Telegram account.</span></div></div>}
    {mass&&<div className="tg-modal-wrap" onMouseDown={e=>{if(e.target===e.currentTarget)setMass(false);}}><div className="tg-modal" role="dialog" aria-label="Mass message on Telegram">
      <header><h3>Mass message</h3><span className="ix-sp"/><button type="button" className="ix-icon" aria-label="Close" onClick={()=>setMass(false)}><X size={15}/></button></header>
      <MassComposer count={chats?.length??0} live={live} seller={seller} onSent={()=>{setMass(false);void loadChats();}} onError={onError}/></div></div>}
  </div>;
}

function Thread({chat,live,seller,onBack,onChanged,onError}:{chat:Chat;live?:boolean;seller:{via:Via;creatorId?:string};onBack:()=>void;onChanged:()=>void;onError:(s:string)=>void}){
  const [data,setData]=useState<{chat:{name:string;username?:string};conversationId:string;feedback:QaFeedback[];messages:Msg[]}>();
  const [text,setText]=useState(''),[assets,setAssets]=useState<Attachment[]>([]),[price,setPrice]=useState(''),[picker,setPicker]=useState(false),[busy,setBusy]=useState(false);
  const [view,setView]=useState<{items:ChatMedia[];index:number}>(),[suggestions,setSuggestions]=useState<string[]>([]),[suggesting,setSuggesting]=useState(false);
  const [panel,setPanel]=useToggle('holeai.inbox.tools',true),[notes,setNotes]=useToggle('holeai.chat.aiNotes',true);
  const [via,setVia]=useState<Via>(seller.via);
  const vault=useTgVault(onError,via,seller.creatorId),scroller=useRef<HTMLDivElement>(null);
  const pickVia=(v:Via)=>{if(v===via)return;setVia(v);setAssets([]);};
  const load=useCallback(async()=>{try{setData(await api(`/api/telegram/chats/${encodeURIComponent(chat.id)}/messages`));}catch(e){onError((e as Error).message);}},[chat.id,onError]);
  useEffect(()=>{void load();const t=setInterval(()=>void load(),6000);return()=>clearInterval(t);},[load]);
  const messages=data?.messages??[],feedbackOf=new Map((data?.feedback??[]).map(f=>[f.jobId,f]));
  const funnel=useFunnel(chat.id,messages.length);
  useEffect(()=>{scroller.current?.scrollTo({top:scroller.current.scrollHeight});},[messages.length]);
  const state=stateOf(chat);
  async function patch(body:object){try{await api(`/api/conversations/${encodeURIComponent(chat.id)}`,'PATCH',body);onChanged();}catch(e){onError((e as Error).message);}}
  async function suggest(){setSuggesting(true);try{setSuggestions((await api<{suggestions:string[]}>(`/api/conversations/${encodeURIComponent(chat.id)}/suggest`,'POST',{})).suggestions);}catch(e){onError((e as Error).message);}finally{setSuggesting(false);}}
  async function send(mode:SendMode,amount:number){
    setBusy(true);
    try{await api(`/api/telegram/chats/${encodeURIComponent(chat.id)}/send`,'POST',{...(text.trim()?{text:text.trim()}:{}),...(assets.length?{vaultItemIds:assets.map(a=>a.id)}:{}),...(mode==='ppv'?{priceUsd:amount}:{})});
      setText('');setAssets([]);setPrice('');setSuggestions([]);void load();onChanged();}
    catch(e){onError((e as Error).message);}finally{setBusy(false);}
  }
  const openVault=()=>{setPicker(true);if(!vault.items)void vault.load();};
  return <><section className="ix-thread">
    <header className="ix-head"><button className="ix-icon ix-back" aria-label="Back to chats" onClick={onBack}><ChevronLeft size={18}/></button><Avatar name={chat.name} size={40}/>
      <div className="ix-who"><b>{chat.name}</b><small>{chat.username?`@${chat.username}`:'Telegram'} · {chat.purchases?`${chat.purchases} bought`:'no purchases yet'}</small></div>
      <span className="ix-sp"/>
      <div className="ix-head-actions"><AiToggle state={state} onChange={on=>void patch(state==='takeover'?{takeover:!on}:{paused:!on})}/>
        <AiNotesSwitch on={notes} set={setNotes}/>
        <button className={panel?'on':''} aria-pressed={panel} title="Tools: his spend, notes and the AI" onClick={()=>setPanel(!panel)}><PanelRight size={14}/>Tools</button></div></header>
    <FunnelBar info={funnel}/>
    <div className="hc-thread" ref={scroller}>
      {!data?<p className="hc-sys">Loading messages…</p>:messages.length?messages.map((m,i)=>{
        const g=groupOf(messages,i,x=>x.role==='fan'?'fan':'her',x=>x.at),endOfJob=m.role==='ai'&&m.jobId&&(g.last||messages[i+1]?.jobId!==m.jobId);
        const media:ChatMedia[]=(m.offer?.items??[]).map(it=>({kind:it.type==='video'?'video':'image',thumb:it.thumb,name:it.name,locked:m.offer!.price>0&&!m.offer!.bought}));
        return <React.Fragment key={m.id}>{g.day&&<p className="hc-day">{dayLabel(m.at)}</p>}
          <div className={`hc-row ${m.role==='fan'?'fan':'her'}${g.grouped?' grouped':''}`}>
            {m.offer&&m.offer.price>0?<div className="hc-card"><MediaTiles items={media} onOpen={k=>setView({items:media.map(x=>({...x,locked:false})),index:k})}/>
              <div className="hc-card-foot"><div><b>{money(m.offer.price)}</b><small>{m.offer.items.length} item{m.offer.items.length===1?'':'s'} · blurred preview + Unlock link</small></div>{m.offer.bought?<span className="hc-state good">Bought</span>:<span className="hc-state">Not bought yet</span>}</div></div>
              :media.length>0&&<MediaTiles items={media} onOpen={k=>setView({items:media,index:k})}/>}
            {m.content&&<div className="hc-bubble">{m.content}</div>}
            {g.last&&<span className="hc-time">{clock(m.at)}{m.role==='ai'?<> · <b>AI</b></>:m.role==='human'?' · You':''}{m.status&&m.status!=='sent'&&m.role!=='fan'?` · ${m.status.replace('_',' ')}`:''}</span>}
            {endOfJob&&<div className="ix-ai-foot">{notes&&<AiNote info={m.info}/>}<Feedback conversationId={chat.id} jobId={m.jobId!} saved={feedbackOf.get(m.jobId!)} onError={onError}/></div>}
          </div>
        </React.Fragment>;
      }):<p className="hc-sys">No messages yet.</p>}
    </div>
    <ViaSwitch via={via} setVia={pickVia}/>
    <Composer name={chat.name} text={text} setText={setText} attachments={assets} setAttachments={setAssets} onAddMedia={openVault} price={price} setPrice={setPrice} rule={RULES[via]}
      suggest={{lines:suggestions,busy:suggesting,run:()=>void suggest(),clear:()=>setSuggestions([])}} busy={busy} onSend={send} maxText={1000}
      note={live===false?'Live sending is off: sends are logged, nothing reaches him.':undefined}/>
    {picker&&<VaultModal items={vault.items} loading={vault.loading} selected={assets} max={10} fanName={chat.name} sentIds={new Set(funnel?.sentMediaIds??[])} onClose={()=>setPicker(false)}
      onDone={a=>{setAssets(a);setPicker(false);}} onSync={()=>void vault.sync()} syncing={vault.syncing} onPreview={(a,list)=>setView({items:list.map(x=>({kind:x.kind==='video'?'video':'image',thumb:x.thumb,name:x.name})),index:list.indexOf(a)})}
      empty={via==='stacked'?'Her Stacked vault is empty here: tap Sync to bring her items in.':'Her DropFans vault is empty here: tap Sync to bring her items in.'}/>}
    {view&&<MediaViewer items={view.items} index={view.index} onClose={()=>setView(undefined)}/>}
  </section>
  {panel&&<Tools chat={chat} funnel={funnel} onChanged={onChanged} onClose={()=>setPanel(false)} onError={onError}/>}</>;
}

interface Panel {fan:{name:string;nickname?:string;username?:string;note:string;firstAt?:number;lastFanAt?:number;messages:number};
  spend:{total:number;last:{amount:number;at?:number}|null;ppv:{count:number;sum:number;avg:number;sent:number};tips:{sum:number;at?:number}};
  ai:{paused:boolean;takeover:boolean;mode:string;stage:string;heat:number;turns:number;fanType?:{tier:string;style:string;tierWhy:string;styleWhy:string};waiting?:number};
  facts:{key:string;value:string;kind?:string}[]}
/** The Tools panel (Fanvue's): Fan insights as cards, and the AI. */
function Tools({chat,funnel,onChanged,onClose,onError}:{chat:Chat;funnel?:FunnelInfo;onChanged:()=>void;onClose:()=>void;onError:(s:string)=>void}){
  const [d,setD]=useState<Panel>(),[tab,setTab]=useState('insights');
  const load=useCallback(async()=>{try{setD(await api<Panel>(`/api/telegram/chats/${encodeURIComponent(chat.id)}/panel`));}catch(e){onError((e as Error).message);}},[chat.id,onError]);
  useEffect(()=>{void load();},[load,chat.paused,chat.takeover,chat.purchases]);
  const fan=(body:object)=>api(`/api/telegram/chats/${encodeURIComponent(chat.id)}/fan`,'PATCH',body).then(()=>{void load();onChanged();}).catch(e=>{onError((e as Error).message);throw e;});
  const patch=(body:object)=>api(`/api/conversations/${encodeURIComponent(chat.id)}`,'PATCH',body).then(()=>{void load();onChanged();}).catch(e=>onError((e as Error).message));
  const tabs:[string,string][]=[['insights','Fan insights'],['ai','AI']];
  if(!d)return <ToolsPanel name={chat.name} tabs={tabs} tab={tab} setTab={setTab} onClose={onClose}><p className="ix-none">Loading…</p></ToolsPanel>;
  const s=d.spend,state=stateOf(d.ai),type=d.ai.fanType;
  return <ToolsPanel name={chat.name} tabs={tabs} tab={tab} setTab={setTab} onClose={onClose}>
    {tab==='insights'&&<>
      <Section title="Spending behavior">
        <div className="ix-tiles"><Tile tone="selling" label="Total spent" value={money(s.total)} sub={d.fan.firstAt?`Since ${new Date(d.fan.firstAt).toLocaleDateString([],{month:'short',year:'numeric'})}`:undefined}/>
          <Tile label="Last spend" value={s.last?.amount?money(s.last.amount):'N/A'} sub={s.last?.at?`${ago(s.last.at)} ago`:undefined}/></div>
        <Row label="Total PPV" value={money(s.ppv.sum)} sub={`${money(s.ppv.avg)} avg · ${s.ppv.count} of ${s.ppv.sent} bought`}/>
        <Row label="Total tip" value={money(s.tips.sum)} sub={s.tips.at?`last ${ago(s.tips.at)} ago`:undefined}/>
        {s.ppv.sent>0&&<div className="ix-bar" title={`${s.ppv.count} of ${s.ppv.sent} PPVs bought`}><i style={{width:`${Math.round(100*s.ppv.count/Math.max(1,s.ppv.sent))}%`}}/></div>}
      </Section>
      <Section title="Fan">
        <Row label="Fan type" value={type?`${TIER_LABEL[type.tier]??type.tier} · ${STYLE_LABEL[type.style]??type.style}`:'New'} badge/>
        <Row label="First message" value={date(d.fan.firstAt)}/>
        <Row label="Last active" value={d.fan.lastFanAt?`${ago(d.fan.lastFanAt)} ago`:'—'}/>
        <Row label="Messages from him" value={d.fan.messages}/>
        {d.ai.waiting?<Row label="Waiting for him" value={`${money(d.ai.waiting)} PPV`}/>:null}
      </Section>
      <NicknameCard value={d.fan.nickname} onSave={v=>fan({nickname:v})}/>
      <NotesCard note={d.fan.note} onSave={v=>fan({note:v})} ai={d.facts.filter(f=>f.kind!=='joke').map(f=>({label:f.kind==='event'?'Coming up':f.key.replace(/^./,c=>c.toUpperCase()),value:f.value}))}/>
      <SummaryCard conversationId={chat.id} onError={onError}/>
    </>}
    {tab==='ai'&&<>
      <AiCard state={state} line={state==='on'?'She answers him on Telegram in her voice and sells by your settings.':state==='paused'?'The AI waits; the team answers him.':'A person is chatting; the AI stays out.'}>
        {state!=='takeover'&&<button className={state==='paused'?'primary':''} onClick={()=>void patch({paused:state!=='paused'})}>{state==='paused'?<><Play size={14}/>Resume AI</>:<><Pause size={14}/>Pause AI</>}</button>}
        <button onClick={()=>void patch({takeover:state!=='takeover'})}>{state==='takeover'?<><Bot size={14}/>Hand back to AI</>:<><Hand size={14}/>Take over</>}</button></AiCard>
      <FunnelDetails info={funnel}/>
    </>}
  </ToolsPanel>;
}

/** One message, media or PPV to all her Telegram chats (each PPV its own drop and Unlock button). */
export function MassComposer({count,live,seller,onSent,onError}:{count:number;live?:boolean;seller?:{via:Via;creatorId?:string};onSent:()=>void;onError:(s:string)=>void}){
  const [text,setText]=useState(''),[assets,setAssets]=useState<Attachment[]>([]),[price,setPrice]=useState(''),[picker,setPicker]=useState(false),[busy,setBusy]=useState(false);
  const [via,setVia]=useState<Via>(seller?.via??'stacked'),[creatorId,setCreatorId]=useState(seller?.creatorId);
  // Opened outside the inbox (Telegram → Mass): the bot's seller and her page from the status.
  useEffect(()=>{if(seller)return;void api<{seller?:Via;creatorId?:string}>('/api/telegram/status').then(s=>{setVia(s.seller??'dropfans');setCreatorId(s.creatorId);}).catch(()=>undefined);},[seller]);
  const vault=useTgVault(onError,via,creatorId);
  async function send(mode:SendMode,amount:number){
    setBusy(true);
    try{await api('/api/telegram/mass','POST',{...(text.trim()?{text:text.trim()}:{}),...(assets.length?{vaultItemIds:assets.map(a=>a.id)}:{}),...(mode==='ppv'?{priceUsd:amount}:{})});setText('');setAssets([]);setPrice('');onSent();}
    catch(e){onError((e as Error).message);}finally{setBusy(false);}
  }
  return <div className="tg-mass">
    <p className="tg-mass-to"><Megaphone size={15}/>To all {count} Telegram chat{count===1?'':'s'}{live===false?' · Live sending is off: it is only logged':''}</p>
    <ViaSwitch via={via} setVia={v=>{if(v!==via){setVia(v);setAssets([]);}}}/>
    <Composer name={`all ${count} chat${count===1?'':'s'}`} text={text} setText={setText} attachments={assets} setAttachments={setAssets} onAddMedia={()=>{setPicker(true);if(!vault.items)void vault.load();}}
      price={price} setPrice={setPrice} rule={RULES[via]} busy={busy} onSend={send} maxText={1000} confirmAll disabled={!count}/>
    {picker&&<VaultModal items={vault.items} loading={vault.loading} selected={assets} max={10} fanName="them" onClose={()=>setPicker(false)} onDone={a=>{setAssets(a);setPicker(false);}} onSync={()=>void vault.sync()} syncing={vault.syncing}/>}
  </div>;
}

const CSS=`
#holeai-extension-host .tg-live-off{margin:0;padding:8px 14px;font-size:11.5px;color:var(--warn);border-bottom:1px solid rgb(var(--border-rgb)/.6);background:color-mix(in srgb,var(--warn) 7%,transparent)}
#holeai-extension-host .tg-modal-wrap{position:fixed;inset:0;z-index:60;display:grid;place-items:center;padding:16px;background:rgb(0 0 0/.42)}
#holeai-extension-host .tg-modal{width:min(620px,100%);border-radius:20px;background:var(--card);box-shadow:0 30px 80px -20px rgb(0 0 0/.5);overflow:visible}
#holeai-extension-host .tg-modal header{display:flex;align-items:center;padding:16px 16px 4px 20px}#holeai-extension-host .tg-modal h3{margin:0;font-size:17px}
#holeai-extension-host .tg-mass{display:flex;flex-direction:column}
#holeai-extension-host .tg-mass-to{display:flex;align-items:center;gap:8px;margin:0;padding:8px 20px 0;font-size:12.5px;color:var(--muted)}
#holeai-extension-host .tg-mass .cx{padding:10px 16px 16px}
#holeai-extension-host .tg-mass .cx-box textarea{min-height:90px}
#holeai-extension-host .tg-via{display:flex;align-items:center;gap:6px;padding:8px 16px 0;font-size:12px;color:var(--muted)}
#holeai-extension-host .tg-via button{border:1px solid rgb(var(--border-rgb)/.8);background:transparent;color:inherit;border-radius:999px;padding:3px 10px;font:inherit;font-size:12px;cursor:pointer}
@media(max-width:760px){
  #holeai-extension-host .tg-via{padding:6px 10px 0;font-size:11.5px}#holeai-extension-host .tg-via button{padding:2px 9px;font-size:11.5px}
  #holeai-extension-host .ix-thread .cx{padding:6px 10px 10px}#holeai-extension-host .ix-thread .cx-ai-row{margin-bottom:6px}
  #holeai-extension-host .ix-thread .cx-ai{padding:4px 10px;font-size:12px}
  #holeai-extension-host .tg-live-off{padding:6px 10px}
}
#holeai-extension-host .tg-via button.on{border-color:var(--accent);color:var(--fg);background:color-mix(in srgb,var(--accent) 14%,transparent);font-weight:600}
`;
