// Stacked Mode pages: the dashboard sidebar's Stacked Management items open here. Everything reads the linked Stacked
// creator; every change goes through the server's Dashboard actions gate (off = preview, nothing reaches Stacked).
import React,{useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {api,csrfToken} from './api.ts';
import {StackedConnection} from './stacked-connection.tsx';
import {FACTS_CSS,FactsPanel} from './facts-panel.tsx';
import {FreebiePairs} from './freebie-pairs.tsx';
import {AssetDetails} from './asset-details.tsx';
import type {Media,QaFeedback} from '../shared/types.ts';
import {Sparkles,Bot,Check,CircleDollarSign,Eye,Hand,ImagePlus,PanelRight,Pause,Pencil,Play,Send,X,ChevronLeft,MessageCircle,Users,ListChecks,Images,LayoutGrid,Megaphone,Link2,Crown,Settings2,BarChart3,Copy,Plus,Trash2} from 'lucide-react';
import {Avatar,ChatStyles,clock,dayLabel,groupOf,MediaTiles,MediaViewer,Voice,type ChatMedia} from './chat-ui.tsx';
import {Feedback,ReplyToolsStyles} from './reply-tools.tsx';
import {AiNote,AiNotesSwitch,FunnelBar,FunnelDetails,FunnelStyles,useFunnel,useToggle,type FunnelInfo} from './funnel.tsx';
import {Composer,ComposerStyles,VaultModal,type Attachment,type SendMode} from './composer.tsx';
import {AiCard,AiToggle,ChatRow,InboxStyles,ListHead,NicknameCard,NotesCard,Row,Section,SummaryCard,Tile,ToolsPanel,type ChatSort} from './inbox-ui.tsx';
import {ManageStyles} from './manage-ui.tsx';
import {LineChart} from './line-chart.tsx';
import {TelegramWorkspace} from './telegram-workspace.tsx';

export type StackedView='messages'|'fans'|'lists'|'vault'|'posts'|'mass'|'earnings'|'links'|'tracking'|'memberships'|'settings';
type Ctx={base:string;accountId:string;username?:string;writes:boolean;go:(view:StackedView,fanId?:string)=>void;onError:(s:string)=>void;notice:(s:string)=>void};
type WriteResult<T=any>={ok:boolean;dryRun:boolean;action:string;result?:T};

const usd=(cents?:number)=>`$${((cents??0)/100).toFixed((cents??0)%100?2:0)}`;
const money=(dollars?:number)=>`$${(dollars??0).toLocaleString(undefined,{minimumFractionDigits:0,maximumFractionDigits:2})}`;
const when=(value?:string|number|null)=>{if(!value)return '—';const d=new Date(value);return isNaN(d.getTime())?'—':d.toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});};
const ago=(value?:string|number|null)=>{if(!value)return '';const s=(Date.now()-new Date(value).getTime())/1000;return s<60?'now':s<3600?`${Math.floor(s/60)}m`:s<86400?`${Math.floor(s/3600)}h`:`${Math.floor(s/86400)}d`;};
const key=()=>crypto.randomUUID();

function useLoad<T>(fn:()=>Promise<T>,deps:unknown[]){
  const [data,setData]=useState<T>(),[loading,setLoading]=useState(true),[error,setError]=useState(''),version=useRef(0);
  const reload=useCallback(async()=>{const v=++version.current;setLoading(true);setError('');try{const value=await fn();if(v===version.current)setData(value);}catch(e){if(v===version.current)setError((e as Error).message);}finally{if(v===version.current)setLoading(false);}},deps);// eslint-disable-line react-hooks/exhaustive-deps
  useEffect(()=>{void reload();},[reload]);
  return {data,loading,error,reload,setData};
}
/** Runs a change and reports a preview (dry run) plainly. */
async function act<T>(ctx:Ctx,fn:()=>Promise<WriteResult<T>>,done:string):Promise<WriteResult<T>|undefined>{
  try{const r=await fn();ctx.notice(r.dryRun?'Preview only: nothing changed on Stacked. Turn on Dashboard actions in Stacked Settings to do this for real.':done);return r;}
  catch(e){ctx.onError((e as Error).message);return undefined;}
}
function Confirm({title,body,confirm,danger,onCancel,onConfirm}:{title:string;body:React.ReactNode;confirm:string;danger?:boolean;onCancel:()=>void;onConfirm:()=>void}){
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const node=ref.current;node?.showModal();return()=>node?.close();},[]);
  return <dialog ref={ref} className="v3-dialog" aria-labelledby="stk-confirm-title" onCancel={e=>{e.preventDefault();onCancel();}}>
    <h2 id="stk-confirm-title">{title}</h2><div className="muted">{body}</div>
    <div className="v3-actions"><button autoFocus onClick={onCancel}>Cancel</button><button className={danger?'stk-danger':'primary'} onClick={onConfirm}>{confirm}</button></div>
  </dialog>;
}
function Empty({title,children}:{title:string;children?:React.ReactNode}){return <div className="stk-empty"><b>{title}</b>{children&&<span>{children}</span>}</div>;}
function Thumb({asset,size=64,onOpen}:{asset:any;size?:number;onOpen?:()=>void}){
  const src=asset?.thumbnailUrl??asset?.thumb??(asset?.mediaType==='image'?asset?.url:undefined);
  const body=<>{src?<img src={src} alt="" loading="lazy"/>:<span>{asset?.mediaType==='audio'?'♪':asset?.mediaType==='video'?'▶':'—'}</span>}{asset?.mediaType==='video'&&<i>▶</i>}</>;
  return onOpen?<button type="button" className="stk-thumb stk-thumb-open" style={{width:size,height:size}} aria-label={`Open ${asset?.mediaType==='video'?'video':'photo'}`} onClick={onOpen}>{body}</button>
    :<span className="stk-thumb" style={{width:size,height:size}}>{body}</span>;
}
/** A vault asset as chat media, for the viewer. */
const assetMedia=(a:any):ChatMedia=>({kind:a?.mediaType==='video'?'video':a?.mediaType==='audio'?'audio':'image',url:a?.url,thumb:a?.thumbnailUrl??a?.thumb,duration:a?.durationSec,name:a?.title});
/** Full file for a vault item (a paid message the AI sent is known by its vault id). */
const resolver=(ctx:Ctx)=>async(id:string)=>assetMedia((await api<{asset:any}>(`${ctx.base}/vault/${encodeURIComponent(id)}`)).asset);

/** The vault in a window: filter, tap to pick (numbered in send order), the eye opens the photo or plays the video. */
function VaultPicker({ctx,selected,max=20,onClose,onDone}:{ctx:Ctx;selected:any[];max?:number;onClose:()=>void;onDone:(assets:any[])=>void}){
  const ref=useRef<HTMLDialogElement>(null),[type,setType]=useState(''),[picked,setPicked]=useState<any[]>(selected),[view,setView]=useState<number>(),[details,setDetails]=useState<any>();
  const {data,loading}=useLoad(()=>api(`${ctx.base}/vault?limit=100${type?`&type=${type}`:''}`),[ctx.base,type]);
  const assets:any[]=(data?.assets??[]).filter((a:any)=>a.mediaType!=='audio');
  useEffect(()=>{const node=ref.current;node?.showModal();return()=>node?.close();},[]);
  const toggle=(a:any)=>setPicked(p=>p.some(x=>x.assetPublicId===a.assetPublicId)?p.filter(x=>x.assetPublicId!==a.assetPublicId):p.length<max?[...p,a]:p);
  return <dialog ref={ref} className="stk-vault-dialog hc" aria-labelledby="stk-vault-title" onCancel={e=>{e.preventDefault();onClose();}}>
    <header><h2 id="stk-vault-title">Add from the vault</h2><div className="stk-tabs">{[['','All'],['image','Photos'],['video','Videos']].map(([k,l])=><button key={k} className={type===k?'active':''} onClick={()=>setType(k)}>{l}</button>)}</div><span className="spacer"/><button className="hc-icon" aria-label="Close" onClick={onClose}><X size={16}/></button></header>
    {loading&&!assets.length?<p className="muted stk-vault-wait">Loading the vault…</p>:assets.length?<div className="stk-vault-grid">{assets.map((a,i)=>{const n=picked.findIndex(x=>x.assetPublicId===a.assetPublicId);return <div key={a.assetPublicId} className={`stk-vault-item${n>=0?' on':''}`}>
      <button type="button" className="stk-vault-pick" aria-pressed={n>=0} aria-label={`${n>=0?'Remove':'Add'} ${a.mediaType==='video'?'video':'photo'}${a.title?` ${a.title}`:''}`} onClick={()=>toggle(a)}>
        {a.thumbnailUrl?<img src={a.thumbnailUrl} alt="" loading="lazy"/>:<span className="hc-tile-art"/>}
        {a.mediaType==='video'&&<span className="hc-dur">{a.durationSec?`${Math.floor(a.durationSec/60)}:${String(Math.round(a.durationSec%60)).padStart(2,'0')}`:'video'}</span>}
        <span className="stk-vault-check">{n>=0?n+1:<Check size={13}/>}</span>
      </button>
      <button type="button" className="stk-vault-eye" aria-label="Preview" onClick={()=>setView(i)}><Eye size={14}/></button>
      <button type="button" className="stk-vault-eye stk-vault-info" aria-label="What the AI knows about it" title="What the AI knows about it: Auto describe or correct it" onClick={()=>setDetails(a)}><Pencil size={13}/></button>
    </div>;})}</div>:<Empty title="Nothing here yet">Upload media on the Vault page first.</Empty>}
    <footer><span className="muted">{picked.length?`${picked.length} picked${picked.length>=max?` (the most one message holds)`:''}`:'Tap items to add them, in the order they should appear.'}</span><span className="spacer"/><button onClick={onClose}>Cancel</button><button className="primary" onClick={()=>onDone(picked)}>{picked.length?`Add ${picked.length}`:'Done'}</button></footer>
    {view!==undefined&&<MediaViewer items={assets.map(assetMedia)} index={view} onClose={()=>setView(undefined)}/>}
    {details&&<AssetDetails accountId={ctx.accountId} mediaId={details.assetPublicId} preview={{thumb:details.thumbnailUrl,url:details.url,video:details.mediaType==='video'}} onClose={()=>setDetails(undefined)} onError={ctx.onError}/>}
  </dialog>;
}
/** Vault picker shared by posts and paid links: the picked items as a tray with a "+" tile, the Vault window to pick them. */
function AssetPicker({ctx,selected,onChange,max=20}:{ctx:Ctx;selected:string[];onChange:(ids:string[])=>void;max?:number}){
  const [open,setOpen]=useState(false),[known,setKnown]=useState<Record<string,Attachment>>({}),[items,setItems]=useState<Attachment[]>(),[loading,setLoading]=useState(false);
  async function show(){setOpen(true);if(items)return;setLoading(true);try{const r:any=await api(`${ctx.base}/vault?limit=100`);const list=(r.assets??[]).map(toAttachment);setItems(list);setKnown(k=>({...k,...Object.fromEntries(list.map((x:Attachment)=>[x.id,x]))}));}catch(e){ctx.onError((e as Error).message);}finally{setLoading(false);}}
  return <div className="mg-tray">
    <button type="button" className="cx-add" aria-label="Add media from the vault" onClick={()=>void show()}><ImagePlus size={20}/></button>
    {selected.map(id=><span key={id} className="cx-thumb">{known[id]?.thumb?<img src={known[id].thumb} alt=""/>:<span className="cx-thumb-art">▣</span>}{known[id]?.kind==='video'&&<i>▶</i>}<button type="button" aria-label="Remove" onClick={()=>onChange(selected.filter(x=>x!==id))}><X size={10}/></button></span>)}
    {!selected.length&&<small>Add photos or videos from her vault</small>}
    {open&&<VaultModal items={items} loading={loading} selected={selected.map(id=>known[id]??{id,kind:'image'})} max={max} fanName="them" onClose={()=>setOpen(false)}
      onDone={a=>{setKnown(k=>({...k,...Object.fromEntries(a.map(x=>[x.id,x]))}));onChange(a.map(x=>x.id));setOpen(false);}} empty="Her Stacked vault is empty: upload media on the Vault page first."/>}
  </div>;
}

// ── Messages ──
// Owner 2026-10-13 ("make the A.I notes more obvious", "the button to pick media and set prices need to be seamless", Fanvue's
// layout): the chat list with spend and stage, the chat with the funnel bar and an AI note under each AI reply, the message box
// (src/composer.tsx) and the Tools panel as cards (src/inbox-ui.tsx).
const lastLine=(m:any)=>!m?'':`${m.fromCreator?'You: ':''}${m.text||(m.ppv?`Paid message${m.ppv.price!==undefined?` ${usd(m.ppv.price)}`:''}`:m.tip?'Tip request':m.voice?'Voice note':m.media?.length?(m.media[0].kind==='video'?'Video':'Photo'):'')}`;
const toAttachment=(a:any):Attachment=>({id:a.assetPublicId,kind:a.mediaType==='video'?'video':a.mediaType==='audio'?'audio':'image',thumb:a.thumbnailUrl,name:a.title||undefined,duration:a.durationSec});
const viewerItems=(all:Attachment[]):ChatMedia[]=>all.map(x=>({kind:x.kind==='video'?'video':'image',thumb:x.thumb,assetId:x.id,name:x.name}));
function Messages({ctx,fanId}:{ctx:Ctx;fanId?:string}){
  const [search,setSearch]=useState(''),[filter,setFilter]=useState('all'),[sort,setSort]=useState<ChatSort>('recent'),[channel,setChannel]=useState<string>();
  const chats=useLoad(()=>api(`${ctx.base}/chats?${new URLSearchParams({...(search?{search}:{}),...(filter==='unread'?{unreadOnly:'true'}:{})})}`),[ctx.base,search,filter==='unread']);
  const all:any[]=chats.data?.chats??[];
  const list=useMemo(()=>{const l=filter==='ai'?all.filter(c=>c.ai.pilot):all;const at=(c:any)=>new Date(c.lastMessage?.at??0).getTime();
    return sort==='spend'?[...l].sort((a,b)=>(b.ai.spentUsd??0)-(a.ai.spentUsd??0)):sort==='unread'?[...l].sort((a,b)=>Number(b.unread>0)-Number(a.unread>0)||at(b)-at(a)):l;},[all,filter,sort]);
  useEffect(()=>{if(!fanId)return;void api(`${ctx.base}/chats`,'POST',{fanUserId:fanId}).then((c:any)=>{setChannel(c.channelUrl);void chats.reload();}).catch(e=>ctx.onError(e.message));},[fanId,ctx.base]);// eslint-disable-line react-hooks/exhaustive-deps
  useEffect(()=>{const t=setInterval(()=>void chats.reload(),20000);return()=>clearInterval(t);},[chats.reload]);
  const current=all.find(c=>c.channelUrl===channel);
  // Phones (owner 2026-10-12, mobile list): the chat list, or the open chat full screen with a back arrow.
  return <div className={`ix hc${current?' has-thread':''}`}>
    <ChatStyles/><ReplyToolsStyles/><InboxStyles/><FunnelStyles/><ComposerStyles/>
    <aside className="ix-list">
      <ListHead search={search} setSearch={setSearch} filters={[['all','All'],['unread','Unread'],['ai','AI chats']]} filter={filter} setFilter={setFilter} sort={sort} setSort={setSort}/>
      <div className="ix-list-body">{chats.loading&&!all.length?<p className="ix-empty">Loading chats…</p>:chats.error?<p className="warning ix-empty">{chats.error}</p>:list.length?list.map(c=>
        <ChatRow key={c.channelUrl} name={c.name} at={c.lastMessage?.at} last={lastLine(c.lastMessage)} spent={c.ai.spentUsd} stage={c.ai.pilot?c.ai.stageLabel:undefined} ai={aiState(c.ai)} unread={c.unread} online={c.isOnline} active={c.channelUrl===channel} onClick={()=>setChannel(c.channelUrl)}/>)
        :<div className="ix-empty"><b>No chats here</b><span>{search?'Nobody matches that search.':filter==='ai'?'No fans are in the AI pilot yet.':'Chats appear here once fans message.'}</span></div>}</div>
    </aside>
    {current?<Thread key={current.channelUrl} ctx={ctx} chat={current} onSent={()=>void chats.reload()} onBack={()=>setChannel(undefined)}/>:<div className="ix-thread empty"><Empty title="Pick a chat">Messages you send here go out from her Stacked account.</Empty></div>}
  </div>;
}
function Thread({ctx,chat,onSent,onBack}:{ctx:Ctx;chat:any;onSent:()=>void;onBack?:()=>void}){
  const msgs=useLoad(()=>api(`${ctx.base}/chats/${encodeURIComponent(chat.channelUrl)}/messages`),[ctx.base,chat.channelUrl]);
  const [text,setText]=useState(''),[assets,setAssets]=useState<Attachment[]>([]),[price,setPrice]=useState(''),[tip,setTip]=useState(false),[picker,setPicker]=useState(false),[busy,setBusy]=useState(false);
  const [view,setView]=useState<{items:ChatMedia[];index:number}>(),[suggestions,setSuggestions]=useState<string[]>([]),[suggesting,setSuggesting]=useState(false);
  const [panel,setPanel]=useToggle('holeai.inbox.tools',true),[notes,setNotes]=useToggle('holeai.chat.aiNotes',true);
  const [vault,setVault]=useState<Attachment[]>(),[vaultLoading,setVaultLoading]=useState(false);
  const pending=useRef(key()),scroller=useRef<HTMLDivElement>(null);
  const messages:any[]=msgs.data?.messages??[];
  const aiConv:string|undefined=msgs.data?.conversationId??chat.ai?.conversationId,feedbackOf=new Map(((msgs.data?.feedback??[]) as QaFeedback[]).map(f=>[f.jobId,f]));
  const funnel=useFunnel(aiConv,messages.length);
  useEffect(()=>{scroller.current?.scrollTo({top:scroller.current.scrollHeight});},[messages.length]);
  useEffect(()=>{const t=setInterval(()=>void msgs.reload(),10000);return()=>clearInterval(t);},[msgs.reload]);
  useEffect(()=>{if(ctx.writes&&chat.unread)void api(`${ctx.base}/chats/${encodeURIComponent(chat.channelUrl)}/read`,'POST',{}).catch(()=>{});},[chat.channelUrl]);// eslint-disable-line react-hooks/exhaustive-deps
  async function suggest(){if(!aiConv)return;setSuggesting(true);try{setSuggestions((await api<{suggestions:string[]}>(`/api/conversations/${encodeURIComponent(aiConv)}/suggest`,'POST',{})).suggestions);}catch(e){ctx.onError((e as Error).message);}finally{setSuggesting(false);}}
  async function openVault(){setPicker(true);if(vault)return;setVaultLoading(true);try{const r:any=await api(`${ctx.base}/vault?limit=100`);setVault((r.assets??[]).map(toAttachment));}catch(e){ctx.onError((e as Error).message);}finally{setVaultLoading(false);}}
  async function send(mode:SendMode,amount:number){
    setBusy(true);
    const ids=assets.map(a=>a.id);
    const body=mode==='text'?{kind:'text',text}:mode==='media'?{kind:'media',assetPublicIds:ids,caption:text}:mode==='ppv'?{kind:'ppv',assetPublicIds:ids,priceUsd:amount,caption:text}:{kind:'tip',priceUsd:amount,note:text};
    const r=await act(ctx,()=>api(`${ctx.base}/chats/${encodeURIComponent(chat.channelUrl)}/send`,'POST',{...body,key:pending.current}),'Sent');
    setBusy(false);
    if(r){pending.current=key();if(!r.dryRun){setText('');setAssets([]);setPrice('');setTip(false);setSuggestions([]);void msgs.reload();onSent();}}
  }
  const open=(items:ChatMedia[],index:number)=>setView({items,index});
  const body=(m:any)=>{
    if(m.removed)return <div className="hc-bubble removed">Message deleted</div>;
    const media:ChatMedia[]=m.media??[],caption=m.text?<div className="hc-bubble">{m.text}</div>:null;
    if(m.ppv)return <><div className="hc-card"><MediaTiles items={media} onOpen={i=>open(media,i)}/>
      <div className="hc-card-foot"><div><b>{m.ppv.price!==undefined?usd(m.ppv.price):'Paid message'}</b><small>{m.ppv.gross&&m.ppv.gross!==m.ppv.price?`Fan pays ${usd(m.ppv.gross)} · `:''}{m.ppv.items} item{m.ppv.items===1?'':'s'}{media.some(x=>x.locked)?' · blurred preview':''}</small></div>
        {m.ppv.bought===true?<span className="hc-state good">Bought</span>:m.ppv.bought===false?<span className="hc-state">Not bought yet</span>:null}</div></div>{caption}</>;
    if(m.tip)return <><div className="hc-card"><div className="hc-card-foot"><CircleDollarSign size={20}/><div><b>Tip request{m.tip.amount!==undefined?` ${usd(m.tip.amount)}`:''}</b><small>{m.tip.status?m.tip.status.replace(/_/g,' '):'Sent'}</small></div></div></div>{caption}</>;
    if(m.voice)return <>{media.filter(x=>x.kind==='audio').map((x,i)=><Voice key={i} item={x}/>)}{caption}</>;
    return <>{media.length>0&&<MediaTiles items={media} onOpen={i=>open(media,i)}/>}{caption}{!media.length&&!m.text&&<div className="hc-bubble removed">Empty message</div>}</>;
  };
  const state=aiState(chat.ai);
  return <><section className="ix-thread">
    <header className="ix-head">{onBack&&<button className="ix-icon ix-back" aria-label="Back to chats" onClick={onBack}><ChevronLeft size={18}/></button>}<Avatar name={chat.name} online={chat.isOnline} size={40}/>
      <div className="ix-who"><b>{chat.name}</b><small>{chat.username?`@${chat.username}`:'Fan'}{chat.isOnline?' · online':chat.lastSeenAt?` · seen ${ago(chat.lastSeenAt)} ago`:''}</small></div>
      <span className="ix-sp"/>
      <div className="ix-head-actions"><AiSwitch ctx={ctx} chat={chat} onChanged={onSent}/>
        {aiConv&&<AiNotesSwitch on={notes} set={setNotes}/>}
        <button className={panel?'on':''} aria-pressed={panel} title="Tools: his spend, notes and the AI" onClick={()=>setPanel(!panel)}><PanelRight size={14}/>Tools</button></div></header>
    {aiConv&&<FunnelBar info={funnel}/>}
    <div className="hc-thread" ref={scroller}>
      {msgs.loading&&!messages.length?<p className="hc-sys">Loading messages…</p>:messages.length?messages.map((m,i)=>{
        const g=groupOf(messages,i,(x:any)=>x.system?'sys':x.fromCreator?'her':'fan',(x:any)=>x.at),endOfJob=m.ours&&m.jobId&&(g.last||messages[i+1]?.jobId!==m.jobId);
        return <React.Fragment key={m.id}>{g.day&&<p className="hc-day">{dayLabel(m.at)}</p>}
          {m.system?<p className="hc-sys">{m.text}</p>:<div className={`hc-row ${m.fromCreator?'her':'fan'}${g.grouped?' grouped':''}`}>{body(m)}{g.last&&<span className="hc-time">{clock(m.at)}{m.ours&&<> · <b>AI</b></>}</span>}
            {endOfJob&&<div className="ix-ai-foot">{notes&&<AiNote info={m.info}/>}{aiConv&&<Feedback conversationId={aiConv} jobId={m.jobId} saved={feedbackOf.get(m.jobId)} onError={ctx.onError}/>}</div>}</div>}
        </React.Fragment>;
      }):<p className="hc-sys">No messages yet. Say hi first.</p>}
    </div>
    <Composer name={chat.name} text={text} setText={setText} attachments={assets} setAttachments={setAssets} onAddMedia={()=>void openVault()} price={price} setPrice={setPrice}
      rule={{min:1,max:500,presets:[10,15,20,30,50],hint:'Stacked shows him its own price with fees.'}} tip={{on:tip,set:setTip,presets:[5,10,20,50]}}
      suggest={aiConv?{lines:suggestions,busy:suggesting,run:()=>void suggest(),clear:()=>setSuggestions([])}:undefined} busy={busy} onSend={send}
      note={!ctx.writes?'Preview mode: sends are checked but nothing reaches Stacked until Dashboard actions are on in Stacked Settings.':undefined}/>
    {picker&&<VaultModal items={vault} loading={vaultLoading} selected={assets} max={20} fanName={chat.name} sentIds={new Set(funnel?.sentMediaIds??[])} onClose={()=>setPicker(false)}
      onDone={a=>{setAssets(a);setPicker(false);}} onPreview={(a,list)=>open(viewerItems(list),list.indexOf(a))} empty="Her Stacked vault is empty: upload media on the Vault page first."/>}
    {view&&<MediaViewer items={view.items} index={view.index} onClose={()=>setView(undefined)} resolve={resolver(ctx)}/>}
  </section>
  {panel&&<FanPanel ctx={ctx} chat={chat} funnel={funnel} onChanged={onSent} onClose={()=>setPanel(false)}/>}</>;
}

/** Where the AI stands with this fan, for the chat header and the side panel. */
const aiState=(ai:any):'on'|'paused'|'takeover'|'off'=>!ai?.pilot?'off':ai.takeover?'takeover':ai.paused?'paused':'on';
const AI_LABEL:Record<string,string>={on:'AI on',paused:'AI paused',takeover:'Taken over',off:'Team only'};
const BUY_LABEL=(type:string)=>/ppv|message/.test(type)?'Paid message':/payment_request/.test(type)?'Tip request':/tip/.test(type)?'Tip':/member|subscri/.test(type)?'Subscription':/paid_link/.test(type)?'Paid link':/post/.test(type)?'Paid post':type.replace(/_/g,' ');
const panelMedia=(items:any[]):ChatMedia[]=>items.map(i=>({kind:i.type==='video'?'video':'image',thumb:i.thumb,assetId:i.id,name:i.name}));
const monthYear=(v?:string|number|null)=>{if(!v)return '';const d=new Date(v);return isNaN(d.getTime())?'':d.toLocaleDateString(undefined,{month:'short',year:'numeric'});};
const keyLabel=(k:string)=>k.replace(/([A-Z])/g,' $1').replace(/^./,c=>c.toUpperCase());

/** The AI on/off switch for this fan (owner 2026-10-13): off pauses it; on resumes it, hands back a chat a person took over, or
 *  (after a confirm) lets the AI chat with a fan it does not talk to yet. */
function AiSwitch({ctx,chat,onChanged}:{ctx:Ctx;chat:any;onChanged:()=>void}){
  const [busy,setBusy]=useState(false),[confirm,setConfirm]=useState(false);
  const ai=chat.ai??{},state=aiState(ai),conv=ai.conversationId as string|undefined;
  const run=async(fn:()=>Promise<unknown>,done:string)=>{setBusy(true);try{await fn();ctx.notice(done);onChanged();}catch(e){ctx.onError((e as Error).message);}finally{setBusy(false);}};
  const patch=(body:object,done:string)=>run(()=>api(`/api/conversations/${encodeURIComponent(conv!)}`,'PATCH',body),done);
  const flip=(on:boolean)=>{
    if(state==='off'){if(on)setConfirm(true);return;}
    if(!conv){ctx.notice('The AI joins this chat after the next sync');return;}
    if(state==='takeover'){if(on)void patch({takeover:false},'Handed back to the AI');return;}
    void patch({paused:!on},on?`The AI is on for ${chat.name}`:`The AI is off for ${chat.name}: the team answers him`);
  };
  return <><AiToggle state={state} busy={busy} onChange={flip}/>
    {confirm&&<Confirm title={`Let the AI chat with ${chat.name}?`} body={<p>The AI answers his messages in her voice and sells by your settings.</p>} confirm="Let the AI chat"
      onCancel={()=>setConfirm(false)} onConfirm={()=>{setConfirm(false);void run(()=>api(`${ctx.base}/fans/${encodeURIComponent(chat.fanUserId)}/pilot`,'POST',{on:true}),`The AI now chats with ${chat.name}`);}}/>}</>;
}

/** Pause or resume the AI for this fan, take the chat over, or put him in (or take him out of) the AI pilot. */
function AiControls({ctx,chat,liveSend,compact,onChanged}:{ctx:Ctx;chat:any;liveSend?:boolean;compact?:boolean;onChanged:()=>void}){
  const [busy,setBusy]=useState(false),[confirm,setConfirm]=useState<'on'|'off'>();
  const ai=chat.ai??{},state=aiState(ai),conv=ai.conversationId as string|undefined;
  const run=async(fn:()=>Promise<unknown>,done:string)=>{setBusy(true);try{await fn();ctx.notice(done);onChanged();}catch(e){ctx.onError((e as Error).message);}finally{setBusy(false);}};
  const patch=(body:object,done:string)=>run(()=>api(`/api/conversations/${encodeURIComponent(conv!)}`,'PATCH',body),done);
  const pilot=(on:boolean)=>{setConfirm(undefined);void run(()=>api(`${ctx.base}/fans/${encodeURIComponent(chat.fanUserId)}/pilot`,'POST',{on}),on?`The AI now chats with ${chat.name}`:`The AI no longer chats with ${chat.name}`);};
  return <>
    {state==='off'?<button disabled={busy} onClick={()=>setConfirm('on')}><Bot size={14}/>Let the AI chat</button>
      :conv?<>{state!=='takeover'&&<button className={state==='paused'?'primary':''} disabled={busy} onClick={()=>void patch({paused:state!=='paused'},state==='paused'?'AI resumed for this fan':'AI paused for this fan')}>{state==='paused'?<><Play size={14}/>Resume AI</>:<><Pause size={14}/>Pause AI</>}</button>}
        {!compact&&<button disabled={busy} onClick={()=>void patch({takeover:state!=='takeover'},state==='takeover'?'Handed back to the AI':'You took over this chat')}>{state==='takeover'?<><Bot size={14}/>Hand back to AI</>:<><Hand size={14}/>Take over</>}</button>}</>
      :<span className="hc-state">AI joins after the next sync</span>}
    {!compact&&state!=='off'&&<button disabled={busy} onClick={()=>setConfirm('off')}>Remove from AI pilot</button>}
    {confirm&&<Confirm title={confirm==='on'?`Let the AI chat with ${chat.name}?`:`Take ${chat.name} out of the AI pilot?`}
      body={confirm==='on'?<p>The AI answers his messages in her voice and sells by your settings. {liveSend?'Live sending is on: replies go out on Stacked.':'Live sending is off in Stacked Settings: replies are drafted and checked, nothing reaches him until it is on.'}</p>:<p>The AI stops answering him. His chat stays here for the team.</p>}
      confirm={confirm==='on'?'Let the AI chat':'Remove'} danger={confirm==='off'} onCancel={()=>setConfirm(undefined)} onConfirm={()=>pilot(confirm==='on')}/>}
  </>;
}

/** The Tools panel beside the chat (Fanvue's): Fan insights (spending, subscription, nickname, notes, chat summary) and the AI. */
function FanPanel({ctx,chat,funnel,onChanged,onClose}:{ctx:Ctx;chat:any;funnel?:FunnelInfo;onChanged:()=>void;onClose:()=>void}){
  const panel=useLoad(()=>api(`${ctx.base}/fans/${encodeURIComponent(chat.fanUserId)}/panel`),[ctx.base,chat.fanUserId,chat.ai?.paused,chat.ai?.takeover,chat.ai?.pilot]);
  const [tab,setTab]=useState('insights'),[view,setView]=useState<{items:ChatMedia[];index:number}>();
  const d=panel.data,tabs:[string,string][]=[['insights','Fan insights'],['ai','AI']];
  if(panel.loading&&!d)return <ToolsPanel name={chat.name} tabs={tabs} tab={tab} setTab={setTab} onClose={onClose}><p className="ix-none">Loading the fan…</p></ToolsPanel>;
  if(!d)return <ToolsPanel name={chat.name} tabs={tabs} tab={tab} setTab={setTab} onClose={onClose}><p className="warning">{panel.error||'Fan not found'}</p></ToolsPanel>;
  const m=d.member??{},t=d.totals,state=aiState(d.ai),purchases:any[]=d.purchases??[];
  const last=[...purchases].sort((a,b)=>new Date(b.at).getTime()-new Date(a.at).getTime())[0];
  const ppvs=purchases.filter(p=>/ppv|message|post|paid_link|collection/.test(p.type)),tipsList=purchases.filter(p=>/tip|payment_request/.test(p.type));
  const dossier=Object.entries(d.dossier??{}).filter(([k,v])=>!['empty','summary','updatedAt','turnsSinceBuild'].includes(k)&&v!==undefined&&v!==''&&!(Array.isArray(v)&&!v.length));
  const show=(v:unknown)=>Array.isArray(v)?v.map(x=>typeof x==='object'&&x?(x as any).topic??JSON.stringify(x):String(x)).join(', '):String(v);
  const items=(list:any[],label:string)=>list.length?<div className="ix-buy-items" aria-label={label}>{panelMedia(list).map((x,i,all)=><button type="button" key={i} className="ix-buy-thumb" aria-label={`Open ${x.kind==='video'?'video':'photo'}${x.name?` ${x.name}`:''}`} onClick={()=>setView({items:all,index:i})}>{x.thumb?<img src={x.thumb} alt="" loading="lazy"/>:<span className="hc-tile-art"/>}{x.kind==='video'&&<i>▶</i>}</button>)}</div>:null;
  const sub=m.status?`${m.status.replace('_',' ')}${m.cancelAtPeriodEnd?' · not renewing':''}`:'';
  return <ToolsPanel name={chat.name} tabs={tabs} tab={tab} setTab={setTab} onClose={onClose}>
    {tab==='insights'&&<>
      <Section title="Spending behavior">
        <div className="ix-tiles"><Tile tone="selling" label="Total spent" value={usd(t.spent)} sub={m.joinedAt?`Since ${monthYear(m.joinedAt)}`:undefined}/><Tile label="Last spend" value={last?usd(last.amount):'N/A'} sub={last?`${ago(last.at)} ago`:undefined}/></div>
        <Row label="Total PPV" value={usd(t.ppv)} sub={`${usd(ppvs.length?Math.round(t.ppv/ppvs.length):0)} avg · ${ppvs.length} bought`}/>
        <Row label="Total tip" value={usd(t.tips)} sub={`${usd(tipsList.length?Math.round(t.tips/tipsList.length):0)} avg`}/>
        <Row label="Biggest purchase" value={t.highest?usd(t.highest):'—'}/>
      </Section>
      <Section title="Subscription">
        <Row label="Fan type" value={d.director?`${({new:'New',timewaster:'Time waster',regular:'Regular',whale:'Whale'} as Record<string,string>)[d.director.tier]??d.director.tier} · ${({neutral:'Neutral',gfe:'GFE',transactional:'Transactional'} as Record<string,string>)[d.director.style]??d.director.style}`:(sub||'—')} badge/>
        <Row label="Status" value={sub||'—'}/>
        <Row label="Tier" value={m.tier?.name??'—'} sub={t.subscriptions?`${usd(t.subscriptions)} paid`:undefined}/>
        <Row label="Subscribed" value={when(m.joinedAt)}/>
        <Row label="Last active" value={chat.isOnline?'Online now':m.lastActiveAt?`${ago(m.lastActiveAt)} ago`:'—'}/>
      </Section>
      {d.conversationId&&<NicknameCard value={d.nickname} onSave={v=>api(`/api/conversations/${encodeURIComponent(d.conversationId)}/nickname`,'PATCH',{nickname:v}).then(()=>panel.reload()).catch(e=>{ctx.onError(e.message);throw e;})}/>}
      <NotesCard note={d.note??''} onSave={v=>api(`/api/creators/${encodeURIComponent(ctx.accountId)}/fans/${encodeURIComponent(chat.fanUserId)}/note`,'PUT',{note:v}).catch(e=>{ctx.onError(e.message);throw e;})}
        ai={dossier.map(([k,v])=>({label:keyLabel(k),value:show(v)}))} aiSummary={d.dossier?.summary}/>
      <SummaryCard conversationId={d.conversationId} onError={ctx.onError}/>
      <Section title="Purchases" aside={<small className="ix-sub">{purchases.length}</small>}>
        {purchases.length?purchases.map((p:any)=><div key={p.id} className="ix-buy"><div className="ix-buy-top"><b>{BUY_LABEL(p.type)}</b><b>{usd(p.amount)}</b></div><small>{when(p.at)}{p.byAi?' · sold by the AI':''}</small>{items(p.items,'What he bought')}</div>):<p className="ix-none">No purchases yet.</p>}
        {d.waiting.length>0&&<><p className="ix-sub">Sent, not opened</p>{d.waiting.map((o:any)=><div key={o.id} className="ix-buy waiting"><div className="ix-buy-top"><b>Paid message</b><b>{money(o.price)}</b></div><small>{when(o.at)} · {o.status==='sent'?'waiting for him':'he let it go'}</small>{items(o.items,'What is waiting')}</div>)}</>}
      </Section>
      <button className="ix-link" onClick={()=>ctx.go('fans',chat.fanUserId)}>Open his fan profile</button>
    </>}
    {tab==='ai'&&<>
      <AiCard state={state} line={state==='on'?(d.ai.liveSend?'She answers him on Stacked in her voice and sells by your settings.':'Drafts only: live sending is off in Stacked Settings.'):state==='paused'?'The AI waits; the team answers him.':state==='takeover'?'A person is chatting; the AI stays out.':'The AI does not answer him.'}>
        <AiControls ctx={ctx} chat={{...chat,ai:d.ai}} liveSend={d.ai.liveSend} onChanged={()=>{void panel.reload();onChanged();}}/></AiCard>
      {d.conversationId?<FunnelDetails info={funnel}/>:<p className="ix-none">Let the AI chat with him to see his funnel here.</p>}
      {d.conversationId&&<Section title="Facts she told him"><FactsPanel conversationId={d.conversationId} onError={ctx.onError}/></Section>}
    </>}
    {view&&<MediaViewer items={view.items} index={view.index} onClose={()=>setView(undefined)} resolve={resolver(ctx)}/>}
  </ToolsPanel>;
}

// ── Fans ──
function Fans({ctx,fanId}:{ctx:Ctx;fanId?:string}){
  const [tab,setTab]=useState<'members'|'followers'>('members'),[search,setSearch]=useState(''),[status,setStatus]=useState('all'),[sort,setSort]=useState('spend_desc'),[open,setOpen]=useState<string|undefined>(fanId);
  useEffect(()=>setOpen(fanId),[fanId]);
  const members=useLoad(()=>tab==='members'?api(`${ctx.base}/fans?${new URLSearchParams({status,sort,...(search?{search}:{})})}`):Promise.resolve(undefined),[ctx.base,tab,search,status,sort]);
  const followers=useLoad(()=>tab==='followers'?api(`${ctx.base}/followers${search?`?search=${encodeURIComponent(search)}`:''}`):Promise.resolve(undefined),[ctx.base,tab,search]);
  const rows:any[]=members.data?.members??[];
  return <div className="stk-split">
    <section className="stk-main">
      <div className="stk-toolbar"><div className="stk-tabs">{(['members','followers'] as const).map(t=><button key={t} className={tab===t?'active':''} onClick={()=>setTab(t)}>{t==='members'?'Subscribers':'Followers'}</button>)}</div>
        <input aria-label="Search fans" placeholder="Search by name or username" value={search} onChange={e=>setSearch(e.target.value)}/>
        {tab==='members'&&<><select aria-label="Status" value={status} onChange={e=>setStatus(e.target.value)}>{['all','active','expiring','past_due','canceled'].map(s=><option key={s} value={s}>{s==='all'?'Every status':s.replace('_',' ')}</option>)}</select>
        <select aria-label="Sort" value={sort} onChange={e=>setSort(e.target.value)}><option value="spend_desc">Top spenders</option><option value="joined_desc">Newest</option><option value="joined_asc">Oldest</option></select></>}</div>
      {tab==='members'?(members.loading&&!rows.length?<p className="muted">Loading fans…</p>:members.error?<p className="warning">{members.error}</p>:rows.length?<div className="card mg-table-card v3-table-scroll"><table className="stk-table"><thead><tr><th>Fan</th><th>Status</th><th>Tier</th><th>Spent</th><th>Joined</th><th>Last active</th></tr></thead><tbody>
        {rows.map(m=><tr key={m.userId} className={open===m.userId?'active':''} onClick={()=>setOpen(m.userId)} tabIndex={0} onKeyDown={e=>e.key==='Enter'&&setOpen(m.userId)}><td><span className="mg-fan"><Avatar name={m.displayName||m.username||'Fan'} size={32}/><span><b>{m.displayName||m.username||'Fan'}</b><small>{m.username?`@${m.username}`:m.userId}</small></span></span></td><td><span className={`pill stk-status-${m.status}`}>{m.status.replace('_',' ')}{m.cancelAtPeriodEnd?' · ending':''}</span></td><td>{m.tier?.name}</td><td className="mg-money">{usd(m.totalSpend?.unitAmount)}</td><td>{when(m.joinedAt)}</td><td>{ago(m.lastActiveAt)||'—'}</td></tr>)}
      </tbody></table></div>:<Empty title="No subscribers match"/>)
      :followers.loading?<p className="muted">Loading followers…</p>:(followers.data?.followers??[]).length?<div className="card mg-table-card"><table className="stk-table"><thead><tr><th>Follower</th><th>Source</th><th>Followed</th></tr></thead><tbody>{followers.data.followers.map((f:any)=><tr key={f.userId}><td><b>{f.displayName||f.username||'Fan'}</b><small>{f.username?`@${f.username}`:f.userId}</small></td><td>{f.source}</td><td>{when(f.followedAt)}</td></tr>)}</tbody></table></div>:<Empty title="No followers yet"/>}
    </section>
    {open&&<FanDetail key={open} ctx={ctx} fanId={open} onClose={()=>setOpen(undefined)}/>}
  </div>;
}
function FanDetail({ctx,fanId,onClose}:{ctx:Ctx;fanId:string;onClose:()=>void}){
  const {data,loading,error}=useLoad(()=>api(`${ctx.base}/fans/${encodeURIComponent(fanId)}`),[ctx.base,fanId]);
  const [note,setNote]=useState<string>(),[saved,setSaved]=useState(false);
  useEffect(()=>{if(data)setNote(data.note??'');},[data]);
  if(loading)return <aside className="stk-side"><p className="muted">Loading…</p></aside>;
  if(error||!data)return <aside className="stk-side"><p className="warning">{error||'Fan not found'}</p><button onClick={onClose}>Close</button></aside>;
  const m=data.member,paid=(data.transactions as any[]).filter(t=>t.status==='succeeded'),spent=paid.reduce((n,t)=>n+t.paidUnitAmount-(t.refundedUnitAmount??0),0),last=paid.at(0);
  const name=m.displayName||m.username||'Fan';
  return <aside className="stk-side" aria-label="Fan profile">
    <div className="v3-heading"><h2>{name}</h2><button aria-label="Close" onClick={onClose}><X size={14}/></button></div>
    <div className="mg-side-body">
      <Section title="Spending behavior"><div className="ix-tiles"><Tile tone="selling" label="Total spent" value={usd(spent||m.totalSpend?.unitAmount)} sub={m.joinedAt?`Since ${monthYear(m.joinedAt)}`:undefined}/><Tile label="Last spend" value={last?usd(last.paidUnitAmount):'N/A'} sub={last?`${ago(last.occurredAt)} ago`:undefined}/></div></Section>
      <Section title="Subscription">
        <Row label="Status" value={`${m.status.replace('_',' ')}${m.cancelAtPeriodEnd?' · not renewing':''}`} badge/>
        <Row label="Tier" value={m.tier?.name??'—'}/><Row label="Joined" value={when(m.joinedAt)}/><Row label="Renews" value={when(m.currentPeriodEnd)}/>
        {(m.city||m.countryCode)&&<Row label="Location" value={[m.city,m.countryCode].filter(Boolean).join(', ')}/>}{m.timezone&&<Row label="Time zone" value={m.timezone}/>}
        <Row label="AI" value={data.ai.pilot?'The AI chats with him':'Not in the AI pilot'}/>
      </Section>
      <button className="primary ix-link" onClick={()=>ctx.go('messages',fanId)}>Message {name}</button>
      <NotesCard note={data.note??''} onSave={v=>api(`/api/creators/${encodeURIComponent(ctx.accountId)}/fans/${encodeURIComponent(fanId)}/note`,'PUT',{note:v}).catch(e=>{ctx.onError(e.message);throw e;})} ai={[]}/>
      <Section title="Purchases" aside={<small className="ix-sub">{(data.transactions as any[]).length}</small>}>
        {(data.transactions as any[]).length?(data.transactions as any[]).map(t=><div key={t.transactionId} className="ix-buy"><div className="ix-buy-top"><b>{t.type.replace(/_/g,' ')}</b><b>{usd(t.paidUnitAmount)}</b></div><small>{when(t.occurredAt)} · {t.status}</small></div>):<p className="ix-none">Nothing bought yet.</p>}
      </Section>
    </div>
  </aside>;
}

// ── Lists ──
function Lists({ctx}:{ctx:Ctx}){
  const lists=useLoad(()=>api<any[]>(`${ctx.base}/lists`),[ctx.base]);
  const [name,setName]=useState(''),[open,setOpen]=useState<string>(),[confirm,setConfirm]=useState<any>();
  const rows=lists.data??[];
  async function create(){const r=await act(ctx,()=>api(`${ctx.base}/lists`,'POST',{name}),'List created');if(r&&!r.dryRun){setName('');void lists.reload();}}
  async function remove(list:any){setConfirm(undefined);const r=await act(ctx,()=>api(`${ctx.base}/lists/${encodeURIComponent(list.listId)}`,'DELETE'),'List deleted');if(r&&!r.dryRun){if(open===list.listId)setOpen(undefined);void lists.reload();}}
  return <div className="stk-split"><section className="stk-main">
    <div className="stk-toolbar"><input aria-label="New list name" placeholder="New list name, e.g. Big spenders" maxLength={127} value={name} onChange={e=>setName(e.target.value)} onKeyDown={e=>e.key==='Enter'&&name.trim()&&void create()}/><button className="primary" disabled={!name.trim()} onClick={()=>void create()}>Create list</button></div>
    <p className="muted">Lists made here are Stacked lists: mass messages can target them, and hole.fm's Fan lists settings (mode, aggressiveness) can use them once synced.</p>
    {lists.loading&&!rows.length?<p className="muted">Loading lists…</p>:<div className="card mg-table-card"><table className="stk-table"><thead><tr><th>List</th><th>Fans</th><th>Kind</th><th/></tr></thead><tbody>{rows.map(l=><tr key={l.listId} className={open===l.listId?'active':''} onClick={()=>setOpen(l.listId)}><td><b>{l.name}</b></td><td className="mg-money">{l.memberCount}</td><td><span className={`pill${l.isSystem?'':' mg-good'}`}>{l.isSystem?'Automatic':'Custom'}</span></td><td className="stk-row-actions">{!l.isSystem&&<button onClick={e=>{e.stopPropagation();setConfirm(l);}}>Delete</button>}</td></tr>)}</tbody></table></div>}
  </section>{open&&<ListMembers key={open} ctx={ctx} list={rows.find(l=>l.listId===open)} onChanged={()=>void lists.reload()} onClose={()=>setOpen(undefined)}/>}
  {confirm&&<Confirm danger title={`Delete “${confirm.name}”?`} body={<p>The list goes away on Stacked. Fans stay subscribed.</p>} confirm="Delete list" onCancel={()=>setConfirm(undefined)} onConfirm={()=>void remove(confirm)}/>}</div>;
}
function ListMembers({ctx,list,onChanged,onClose}:{ctx:Ctx;list:any;onChanged:()=>void;onClose:()=>void}){
  const members=useLoad(()=>api(`${ctx.base}/lists/${encodeURIComponent(list.listId)}/members`),[ctx.base,list.listId]);
  const everyone=useLoad(()=>list.isSystem?Promise.resolve(undefined):api(`${ctx.base}/fans?sort=spend_desc`),[ctx.base,list.listId]);
  const [pick,setPick]=useState('');
  const inList=new Set(((members.data?.members??[]) as any[]).map(m=>m.userId));
  async function change(userIds:string[],remove:boolean){const r=await act(ctx,()=>api(`${ctx.base}/lists/${encodeURIComponent(list.listId)}/members`,'POST',{userIds,remove}),remove?'Removed from the list':'Added to the list');if(r&&!r.dryRun){setPick('');void members.reload();onChanged();}}
  return <aside className="stk-side"><div className="v3-heading"><h2>{list.name}</h2><button aria-label="Close" onClick={onClose}><X size={14}/></button></div>
    {!list.isSystem&&<div className="stk-toolbar"><select aria-label="Add a fan" value={pick} onChange={e=>setPick(e.target.value)}><option value="">Add a fan…</option>{((everyone.data?.members??[]) as any[]).filter(m=>!inList.has(m.userId)).map(m=><option key={m.userId} value={m.userId}>{m.displayName||m.username||m.userId}</option>)}</select><button disabled={!pick} onClick={()=>void change([pick],false)}>Add</button></div>}
    {members.loading?<p className="muted">Loading…</p>:inList.size?<ul className="stk-people">{((members.data?.members??[]) as any[]).map(m=><li key={m.userId}><span>{m.displayName||m.username||m.userId}</span>{!list.isSystem&&<button onClick={()=>void change([m.userId],true)}>Remove</button>}</li>)}</ul>:<p className="muted">Nobody on this list yet.</p>}
  </aside>;
}

// ── Vault ──
function Vault({ctx}:{ctx:Ctx}){
  const [type,setType]=useState(''),[uploads,setUploads]=useState<{name:string;state:string}[]>([]),[confirm,setConfirm]=useState<any>(),[syncing,setSyncing]=useState(false);
  const [view,setView]=useState<number>();
  const vault=useLoad(()=>api(`${ctx.base}/vault?limit=100${type?`&type=${type}`:''}`),[ctx.base,type]);
  const input=useRef<HTMLInputElement>(null);
  const assets:any[]=vault.data?.assets??[];
  async function upload(files:FileList){
    for(const file of [...files]){
      setUploads(u=>[...u,{name:file.name,state:'Uploading…'}]);
      try{
        const response=await fetch(`${ctx.base}/vault/upload`,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/octet-stream','X-HoleAI-CSRF':csrfToken(),'X-File-Type':file.type,'X-File-Name':encodeURIComponent(file.name)},body:file});
        const r=await response.json();if(!response.ok)throw new Error(r.error||'Upload failed');
        setUploads(u=>u.map(x=>x.name===file.name?{...x,state:r.dryRun?'Preview only (not uploaded)':'Uploaded, processing on Stacked'}:x));
      }catch(e){setUploads(u=>u.map(x=>x.name===file.name?{...x,state:`Failed: ${(e as Error).message}`}:x));}
    }
    void vault.reload();
  }
  async function remove(a:any){setConfirm(undefined);const r=await act(ctx,()=>api(`${ctx.base}/vault/${encodeURIComponent(a.assetPublicId)}`,'DELETE'),'Deleted from the vault');if(r&&!r.dryRun)void vault.reload();}
  const [mode,setMode]=useState<'library'|'ai'>('library');
  async function syncCatalog(){setSyncing(true);try{const r:any=await api(`${ctx.base}/vault/sync`,'POST',{});ctx.notice(`Synced ${r.assets} vault item${r.assets===1?'':'s'} into hole.fm. Switch on the ones the AI may sell in AI selling.`);}catch(e){ctx.onError((e as Error).message);}finally{setSyncing(false);}}
  return <section className="stk-main stk-pad">
    <div className="stk-toolbar"><div className="stk-tabs">{[['','All'],['image','Photos'],['video','Videos'],['audio','Audio']].map(([k,l])=><button key={k} className={type===k?'active':''} onClick={()=>setType(k)}>{l}</button>)}</div>
      <div className="stk-tabs">{([['library','Library'],['ai','AI selling']] as const).map(([k,l])=><button key={k} className={mode===k?'active':''} onClick={()=>setMode(k)}>{l}</button>)}</div><span className="spacer"/>
      <button onClick={()=>void syncCatalog()} disabled={syncing} title="Copies the vault into hole.fm so scripts and the AI can offer it">{syncing?'Syncing…':'Sync to hole.fm'}</button>
      <button className="primary" onClick={()=>input.current?.click()}>Upload</button><input ref={input} type="file" hidden multiple accept="image/*,video/*,audio/*" onChange={e=>{if(e.target.files?.length)void upload(e.target.files);e.target.value='';}}/></div>
    {uploads.length>0&&<ul className="stk-uploads">{uploads.map((u,i)=><li key={i}><b>{u.name}</b><small>{u.state}</small></li>)}</ul>}
    {mode==='ai'?<AiSelling ctx={ctx} assets={assets} onSync={()=>void syncCatalog()} syncing={syncing}/>
    :vault.loading&&!assets.length?<p className="muted">Loading the vault…</p>:vault.error?<p className="warning">{vault.error}</p>:assets.length?<div className="stk-grid">{assets.map(a=><figure key={a.assetPublicId} className="stk-asset"><Thumb asset={a} size={150} onOpen={a.mediaType==="audio"?undefined:()=>setView(assets.filter(x=>x.mediaType!=="audio").indexOf(a))}/><figcaption><b title={a.title}>{a.title||a.mediaType}</b><small>{a.mediaType}{a.durationSec?` · ${Math.round(a.durationSec)}s`:''} · {when(a.createdAt)}</small></figcaption><button className="stk-asset-x" aria-label={`Delete ${a.title||'item'}`} onClick={()=>setConfirm(a)}>✕</button></figure>)}</div>:<Empty title="Nothing here yet">Upload photos, videos or audio. They can be sent in chats, posts and mass messages.</Empty>}
    {vault.data?.nextOffset!==undefined&&<p className="muted">Showing the newest 100.</p>}
    {view!==undefined&&<MediaViewer items={assets.filter(x=>x.mediaType!=="audio").map(assetMedia)} index={view} onClose={()=>setView(undefined)}/>}
    {confirm&&<Confirm danger title="Delete from the vault?" body={<p>“{confirm.title||confirm.assetPublicId}” is removed from Stacked. Messages that already contain it are not changed.</p>} confirm="Delete" onCancel={()=>setConfirm(undefined)} onConfirm={()=>void remove(confirm)}/>}
  </section>;
}

/** What the AI may sell from the vault: on/off, how spicy, and a line about what it is (the AI teases from that line). */
function AiSelling({ctx,assets,onSync,syncing}:{ctx:Ctx;assets:any[];onSync:()=>void;syncing:boolean}){
  const catalog=useLoad(()=>api<any[]>(`/api/creators/${encodeURIComponent(ctx.accountId)}/catalog`),[ctx.accountId,syncing]);
  const [edits,setEdits]=useState<Record<string,any>>({}),[saving,setSaving]=useState(false),[describing,setDescribing]=useState(false),[details,setDetails]=useState<any>();
  // The details window saved this item: its name, heat and description come from the server again (the rest of her edits stay).
  const savedDetails=(id:string)=>{setEdits(e=>{if(!e[id])return e;const {name,heat,description,...rest}=e[id];const next={...e};if(Object.keys(rest).length)next[id]=rest;else delete next[id];return next;});void catalog.reload();};
  // "Describe new items automatically" is a page setting (on unless switched off).
  const settings=useLoad(()=>api<any>(`/api/creators/${encodeURIComponent(ctx.accountId)}/config`),[ctx.accountId]),auto=settings.data?.config?.vaultAutoDescribe!==false;
  async function setAuto(on:boolean){
    try{await api(`/api/creators/${encodeURIComponent(ctx.accountId)}/config`,'PUT',{vaultAutoDescribe:on});void settings.reload();ctx.notice(on?'New vault items will be described automatically after each sync.':'New vault items wait for Describe with AI.');}
    catch(e){ctx.onError((e as Error).message);}
  }
  // Every described item switched on at once; she checks the heat and saves.
  const describedOff=(catalog.data??[]).filter(m=>m.description&&({...m,...edits[m.id]}).approved!==true);
  const switchOnDescribed=()=>setEdits(e=>({...e,...Object.fromEntries(describedOff.map(m=>[m.id,{...e[m.id],approved:true}]))}));
  async function describe(){
    setDescribing(true);
    try{const r:any=await api(`${ctx.base}/vault/describe`,'POST',{});ctx.notice(`Described ${r.described} of ${r.tried} item${r.tried===1?'':'s'}. Check them, then switch on what she may sell.`);void catalog.reload();}
    catch(e){ctx.onError((e as Error).message);}finally{setDescribing(false);}
  }
  const byId=new Map((catalog.data??[]).map(m=>[m.id,m]));
  const item=(id:string)=>({...byId.get(id),...edits[id]});
  const edit=(id:string,patch:Record<string,unknown>)=>setEdits(e=>({...e,[id]:{...e[id],...patch}}));
  const dirty=Object.keys(edits).length>0,missing=assets.filter(a=>!byId.has(a.assetPublicId)).length,on=(catalog.data??[]).filter(m=>item(m.id).approved===true).length;
  async function save(){
    setSaving(true);
    try{await api(`/api/creators/${encodeURIComponent(ctx.accountId)}/catalog`,'PUT',(catalog.data??[]).map(m=>({...m,...edits[m.id]})));setEdits({});ctx.notice('Saved. The AI sells only the items switched on, at the heat it reads in the chat.');void catalog.reload();}
    catch(e){ctx.onError((e as Error).message);}finally{setSaving(false);}
  }
  if(catalog.loading&&!catalog.data)return <p className="muted">Loading what the AI may sell…</p>;
  return <div className="stk-ai-sell">
    <div className="card stk-ai-sell-head"><div><b>{on} of {(catalog.data??[]).length} vault items can be sold by the AI</b><small>Locked messages, the PPV ladder and AI script steps use only items switched on here. Spicier items wait until the chat is hot enough.</small></div>
      <span className="spacer"/>{missing>0&&<button onClick={onSync} disabled={syncing}>{syncing?'Syncing…':`Sync ${missing} new item${missing===1?'':'s'}`}</button>}
      <button disabled={describing||!(catalog.data??[]).some(m=>!m.description)} title="A vision model fills in what each item is and how spicy, for the items without a description (about $0.0001 each)" onClick={()=>void describe()}>{describing?'Describing…':'Describe with AI'}</button>
      <button disabled={!describedOff.length} title="Switch on every item that has a description; check the heat, then Save" onClick={switchOnDescribed}>Switch on described{describedOff.length?` (${describedOff.length})`:''}</button>
      <button className="primary" disabled={!dirty||saving} onClick={()=>void save()}>{saving?'Saving…':'Save'}</button>
      <label className="check stk-auto" title="After each sync the vision model describes new items (about $0.0001 a photo, within your spend limits). Selling still needs your switch."><input type="checkbox" checked={auto} disabled={settings.loading} onChange={e=>void setAuto(e.target.checked)}/>Describe new items automatically</label></div>
    {(catalog.data??[]).length?<div className="stk-ai-list">{assets.filter(a=>byId.has(a.assetPublicId)).map(a=>{const m=item(a.assetPublicId);return <div key={a.assetPublicId} className={`stk-ai-row${m.approved===true?' on':''}`}>
      <Thumb asset={a} size={64} onOpen={()=>setDetails(a)}/>
      <div className="stk-ai-fields">
        <label className="check"><input type="checkbox" aria-label={`AI can sell ${m.name||a.assetPublicId}`} checked={m.approved===true&&!m.life} disabled={!!m.life} onChange={e=>edit(a.assetPublicId,{approved:e.target.checked})}/>AI can sell this</label>
        <label className="check" title="An everyday photo (her lunch, the view from class) she shares free when it fits her day; never sold"><input type="checkbox" aria-label={`Life photo ${m.name||a.assetPublicId}`} checked={!!m.life} onChange={e=>edit(a.assetPublicId,{life:e.target.checked,...(e.target.checked?{approved:false}:{})})}/>Life photo (free, never sold)</label>
        <button type="button" className="stk-ai-details" title="What the AI knows about it: Auto describe it again or correct the details" onClick={()=>setDetails(a)}>Details{m.facts||m.hooks?'':' · no details yet'}</button>
        <FreebiePairs item={m as Media} catalog={(catalog.data??[]).map(x=>({...x,...edits[x.id]}) as Media)} onChange={p=>edit(a.assetPublicId,p)}/>
        <div className="stk-ai-line"><input aria-label="Name" placeholder="Name, e.g. Beach day set" maxLength={200} value={m.name??''} onChange={e=>edit(a.assetPublicId,{name:e.target.value})}/>
          <select aria-label="Heat" value={String(m.heat??1)} onChange={e=>edit(a.assetPublicId,{heat:Number(e.target.value)})}><option value="1">Soft</option><option value="2">Spicy</option><option value="3">Explicit</option></select></div>
        <input aria-label="What it is" placeholder="What it is, for the AI (e.g. red lingerie, mirror selfies at night)" maxLength={300} value={m.description??''} onChange={e=>edit(a.assetPublicId,{description:e.target.value})}/>
      </div></div>;})}</div>:<Empty title="Nothing synced yet">Press Sync to hole.fm to bring the vault in, then switch on what the AI may sell.</Empty>}
    {details&&<AssetDetails accountId={ctx.accountId} mediaId={details.assetPublicId} preview={{thumb:details.thumbnailUrl??details.thumb,url:details.url,video:details.mediaType==='video'}} onClose={()=>setDetails(undefined)} onSaved={m=>savedDetails(m.id)} onError={ctx.onError}/>}
  </div>;
}

// ── Posts ──
function Posts({ctx}:{ctx:Ctx}){
  const posts=useLoad(()=>api(`${ctx.base}/posts`),[ctx.base]),tiers=useLoad(()=>api(`${ctx.base}/memberships`),[ctx.base]);
  const [form,setForm]=useState({title:'',description:'',price:'',scheduledAt:'',tiers:[] as string[]}),[assets,setAssets]=useState<string[]>([]),[confirm,setConfirm]=useState<any>(),[busy,setBusy]=useState(false);
  const rows:any[]=posts.data?.posts??[];
  async function create(){
    setBusy(true);const r=await act(ctx,()=>api(`${ctx.base}/posts`,'POST',{assetPublicIds:assets,...(form.title?{title:form.title}:{}),...(form.description?{description:form.description}:{}),...(Number(form.price)>0?{priceUsd:Number(form.price)}:{}),...(form.tiers.length?{tierStripeProductIds:form.tiers}:{}),...(form.scheduledAt?{scheduledAt:new Date(form.scheduledAt).toISOString()}:{})}),form.scheduledAt?'Post scheduled':'Posted');
    setBusy(false);if(r&&!r.dryRun){setForm({title:'',description:'',price:'',scheduledAt:'',tiers:[]});setAssets([]);void posts.reload();}
  }
  async function remove(p:any){setConfirm(undefined);const r=await act(ctx,()=>api(`${ctx.base}/posts/${encodeURIComponent(p.postPublicId)}`,'DELETE'),'Post deleted');if(r&&!r.dryRun)void posts.reload();}
  return <section className="stk-main stk-pad stk-cols">
    <div className="card stk-form"><h2>New post</h2>
      <label>Title<input maxLength={255} value={form.title} onChange={e=>setForm({...form,title:e.target.value})}/></label>
      <label>Text<textarea rows={3} maxLength={20000} value={form.description} onChange={e=>setForm({...form,description:e.target.value})}/></label>
      <AssetPicker ctx={ctx} selected={assets} onChange={setAssets}/>
      <div className="field-grid"><label>Unlock price ($, empty = included)<input type="number" min="0" step="0.5" value={form.price} onChange={e=>setForm({...form,price:e.target.value})}/></label><label>Schedule (empty = now)<input type="datetime-local" value={form.scheduledAt} onChange={e=>setForm({...form,scheduledAt:e.target.value})}/></label></div>
      {((tiers.data?.tiers??[]) as any[]).filter(t=>t.isActive).length>0&&<fieldset className="stk-fieldset"><legend>Only for these tiers (none = every subscriber)</legend>{((tiers.data?.tiers??[]) as any[]).filter(t=>t.isActive).map(t=><label key={t.stripeProductId} className="check"><input type="checkbox" checked={form.tiers.includes(t.stripeProductId)} onChange={e=>setForm({...form,tiers:e.target.checked?[...form.tiers,t.stripeProductId]:form.tiers.filter(x=>x!==t.stripeProductId)})}/>{t.name}</label>)}</fieldset>}
      <button className="primary" disabled={busy||(!assets.length&&!form.description.trim())} onClick={()=>void create()}>{busy?'Posting…':form.scheduledAt?'Schedule post':'Post now'}</button>
    </div>
    <div className="stk-col-wide">{posts.loading&&!rows.length?<p className="muted">Loading posts…</p>:rows.length?<ul className="stk-posts">{rows.map(p=><li key={p.postPublicId}><Thumb asset={p.assets?.[0]} size={72}/><div><b>{p.title||'Untitled'}</b><small>{p.state}{p.scheduledAt&&p.state==='scheduled'?` for ${when(p.scheduledAt)}`:p.publishedAt?` ${when(p.publishedAt)}`:''}{p.price?` · ${usd(p.price.unitAmount)}`:''} · {p.likeCount??0} likes · {p.commentCount??0} comments · {p.viewCount??0} views</small>{p.description&&<p className="muted">{p.description.slice(0,160)}</p>}</div><button onClick={()=>setConfirm(p)}>Delete</button></li>)}</ul>:<Empty title="No posts yet"/>}</div>
    {confirm&&<Confirm danger title="Delete this post?" body={<p>“{confirm.title||'Untitled'}” is removed from the page.</p>} confirm="Delete post" onCancel={()=>setConfirm(undefined)} onConfirm={()=>void remove(confirm)}/>}
  </section>;
}

// ── Mass messages ──
// Outreach (dev list #6): three drafts in her voice; tap one to put it in the message box, edit, then send as usual.
function MassDrafts({ctx,paid,price,onPick}:{ctx:Ctx;paid:boolean;price?:number;onPick:(s:string)=>void}){
  const [kind,setKind]=useState('checkin'),[about,setAbout]=useState(''),[drafts,setDrafts]=useState<string[]>([]),[busy,setBusy]=useState(false);
  const k=paid?'ppv':kind;
  async function write(){setBusy(true);try{const r=await api<{drafts:string[]}>('/api/outreach/draft','POST',{creatorId:ctx.base.split('/').pop(),kind:k,...(about.trim()?{about:about.trim()}:{}),...(paid&&price?{price}:{})});setDrafts(r.drafts);}catch(e){ctx.onError((e as Error).message);}finally{setBusy(false);}}
  return <div className="mg-drafts">
    <div className="mg-drafts-head"><Sparkles size={14}/><b>Write it with AI</b><small>3 drafts in her voice; tap one to use it</small></div>
    <div className="mg-drafts-row">{!paid&&<select aria-label="Kind" value={kind} onChange={e=>setKind(e.target.value)}><option value="checkin">Check-in</option><option value="tease">Tease</option><option value="promo">Promo</option></select>}
      <input aria-label="About (optional)" value={about} maxLength={300} placeholder={paid?'What is in the set (optional)':'About, e.g. new pics today (optional)'} onChange={e=>setAbout(e.target.value)}/>
      <button type="button" disabled={busy} onClick={()=>void write()}>{busy?'Writing…':drafts.length?'3 more':'Write'}</button></div>
    {drafts.map((d,i)=><button key={i} type="button" className="stk-draft" title="Use this draft" onClick={()=>onPick(d)}>{d}</button>)}
  </div>;
}
function Mass({ctx}:{ctx:Ctx}){
  const mass=useLoad(()=>api(`${ctx.base}/mass`),[ctx.base]),lists=useLoad(()=>api<any[]>(`${ctx.base}/lists`),[ctx.base]);
  const [include,setInclude]=useState<string[]>([]),[exclude,setExclude]=useState<string[]>([]),[text,setText]=useState(''),[assets,setAssets]=useState<Attachment[]>([]),[price,setPrice]=useState(''),[scheduledAt,setScheduledAt]=useState('');
  const [preview,setPreview]=useState<any>(),[busy,setBusy]=useState(false),[recipients,setRecipients]=useState<any>();
  const [picker,setPicker]=useState(false),[vault,setVault]=useState<Attachment[]>(),[vaultLoading,setVaultLoading]=useState(false);
  const recipientsBody={memberListIds:include,...(exclude.length?{excludeMemberListIds:exclude}:{})};
  useEffect(()=>{setPreview(undefined);if(!include.length)return;const t=setTimeout(()=>void api(`${ctx.base}/mass/preview`,'POST',{recipients:recipientsBody}).then(setPreview).catch(e=>ctx.onError(e.message)),300);return()=>clearTimeout(t);},[include.join(),exclude.join()]);// eslint-disable-line react-hooks/exhaustive-deps
  async function openVault(){setPicker(true);if(vault)return;setVaultLoading(true);try{const r:any=await api(`${ctx.base}/vault?limit=100`);setVault((r.assets??[]).map(toAttachment));}catch(e){ctx.onError((e as Error).message);}finally{setVaultLoading(false);}}
  // The message box decides what goes out (text, free media or a paid message); the audience and the time sit above and below it.
  async function create(mode:SendMode,amount:number){
    setBusy(true);
    const ids=assets.map(a=>a.id),paid=mode==='ppv';
    const body={recipients:recipientsBody,...(text.trim()&&!paid?{text}:{}),...(!paid&&ids.length?{assetPublicIds:ids}:{}),...(paid?{text:text.trim()||undefined,ppv:{assetPublicIds:ids,priceUsd:amount,caption:text.trim()||undefined}}:{}),...(scheduledAt?{scheduledAt:new Date(scheduledAt).toISOString()}:{})};
    const r=await act(ctx,()=>api(`${ctx.base}/mass`,'POST',body),scheduledAt?'Mass message scheduled':'Mass message sent');
    setBusy(false);if(r&&!r.dryRun){setText('');setAssets([]);setPrice('');setScheduledAt('');void mass.reload();}
  }
  async function cancel(m:any){const r=await act(ctx,()=>api(`${ctx.base}/mass/${encodeURIComponent(m.massMessageId)}/cancel`,'POST',{}),'Cancelled');if(r&&!r.dryRun)void mass.reload();}
  const listName=(id:string)=>(lists.data??[]).find(l=>l.listId===id)?.name??'List';
  const rows:any[]=mass.data?.massMessages??[],reach=preview?.recipientCount as number|undefined;
  const toggle=(ids:string[],set:(v:string[])=>void,id:string)=>set(ids.includes(id)?ids.filter(x=>x!==id):[...ids,id]);
  return <section className="stk-main stk-pad stk-cols mg-mass">
    <div className="card stk-form"><h2>New mass message</h2><p className="muted">Pick who gets it, write it (or let the AI draft it), add media and a price if it is a paid message.</p>
      <h3>Send to</h3>
      <div className="mg-chips">{(lists.data??[]).map(l=><button key={l.listId} type="button" className={include.includes(l.listId)?'on':''} aria-pressed={include.includes(l.listId)} onClick={()=>{toggle(include,setInclude,l.listId);setExclude(exclude.filter(x=>x!==l.listId));}}>{l.name}<em>{l.memberCount}</em></button>)}</div>
      {include.length>0&&<><h3>Leave out</h3><div className="mg-chips">{(lists.data??[]).filter(l=>!include.includes(l.listId)).map(l=><button key={l.listId} type="button" className={exclude.includes(l.listId)?'on out':''} aria-pressed={exclude.includes(l.listId)} onClick={()=>toggle(exclude,setExclude,l.listId)}>{l.name}<em>{l.memberCount}</em></button>)}</div></>}
      <p className={`mg-reach${preview&&!preview.canSend?' bad':''}`}><Users size={14}/>{!include.length?'Pick at least one list':reach===undefined?'Counting…':`${reach} fan${reach===1?'':'s'} will get it${preview?.excludedCount?` · ${preview.excludedCount} left out`:''}`}</p>
      <MassDrafts ctx={ctx} paid={Number(price)>0&&assets.length>0} price={Number(price)||undefined} onPick={setText}/>
      <h3>When</h3>
      <div className="mg-when"><div className="stk-tabs">{([['','Now'],['later','Schedule']] as const).map(([k,l])=><button key={l} type="button" className={(k?!!scheduledAt:!scheduledAt)?'active':''} onClick={()=>setScheduledAt(k?new Date(Date.now()+3600_000-new Date().getTimezoneOffset()*60_000).toISOString().slice(0,16):'')}>{l}</button>)}</div>
        {scheduledAt&&<input type="datetime-local" aria-label="Send at" value={scheduledAt} onChange={e=>setScheduledAt(e.target.value)}/>}</div>
      <div className="mg-box"><Composer name={reach!==undefined?`${reach} fan${reach===1?'':'s'}`:'these fans'} text={text} setText={setText} attachments={assets} setAttachments={setAssets} onAddMedia={()=>void openVault()} price={price} setPrice={setPrice}
        rule={{min:1,max:500,presets:[10,15,20,30,50],hint:'Each fan sees Stacked\'s price with fees. A sent mass message cannot be unsent.'}} busy={busy} onSend={create} confirmAll disabled={!include.length||preview?.canSend===false}
        note={scheduledAt?`Goes out ${when(new Date(scheduledAt).getTime())}.`:!ctx.writes?'Preview mode: nothing reaches Stacked until Dashboard actions are on.':undefined}/></div>
    </div>
    <div className="stk-col-wide">{mass.loading&&!rows.length?<p className="muted">Loading mass messages…</p>:rows.length?<div className="card mg-table-card"><table className="stk-table"><thead><tr><th>Message</th><th>Audience</th><th>State</th><th>Sent</th><th>Bought</th><th/></tr></thead><tbody>{rows.map(m=><tr key={m.massMessageId}><td><b>{(m.text||m.ppv?.caption||'Media only').slice(0,80)}</b><small>{m.ppv?`Paid · ${usd(m.ppv.unitAmount)}`:'Free'} · {when(m.scheduledAt??m.createdAt)}</small></td><td>{(m.recipients?.memberListIds??[]).map(listName).join(', ')||`${m.recipients?.userIds?.length??0} fans`}</td><td><span className={`pill${m.state==='completed'?' mg-good':m.state==='scheduled'?' mg-warn':m.state==='canceled'?' mg-bad':''}`}>{m.state}</span></td><td>{m.sentCount??0}/{m.recipientCount??'—'}</td><td className="mg-money">{m.purchaseCount??0}</td><td className="stk-row-actions">{m.state==='scheduled'&&<button onClick={()=>void cancel(m)}>Cancel</button>}<button onClick={()=>api(`${ctx.base}/mass/${encodeURIComponent(m.massMessageId)}/recipients`).then(r=>setRecipients({m,r})).catch(e=>ctx.onError(e.message))}>Who</button></td></tr>)}</tbody></table></div>:<Empty title="No mass messages yet">Your sent and scheduled mass messages show here, with who bought.</Empty>}
      {recipients&&<div className="card"><div className="v3-heading"><h2>Recipients · {(recipients.m.text||'mass message').slice(0,40)}</h2><button onClick={()=>setRecipients(undefined)}>Close</button></div><table className="stk-table compact"><tbody>{(recipients.r.recipients as any[]).map(x=><tr key={x.userId}><td><code>{x.userId}</code></td><td>{x.status}</td><td>{when(x.sentAt)}</td></tr>)}</tbody></table></div>}
    </div>
    {picker&&<VaultModal items={vault} loading={vaultLoading} selected={assets} max={20} fanName="them" onClose={()=>setPicker(false)} onDone={a=>{setAssets(a);setPicker(false);}} empty="Her Stacked vault is empty: upload media on the Vault page first."/>}
  </section>;
}

// ── Earnings ──
function Earnings({ctx}:{ctx:Ctx}){
  const [days,setDays]=useState(30),{data,loading,error}=useLoad(()=>api(`${ctx.base}/insights?days=${days}`),[ctx.base,days]);
  const b=data?.breakdown;
  return <section className="stk-main stk-pad">
    <div className="stk-toolbar"><div className="stk-tabs">{[7,30,90,365].map(d=><button key={d} className={days===d?'active':''} onClick={()=>setDays(d)}>{d===365?'Year':`${d} days`}</button>)}</div></div>
    {loading&&!data?<p className="muted">Loading earnings…</p>:error?<p className="warning">{error}</p>:data&&<>
      <div className="stat-row stk-stats"><div className="card"><small>GROSS</small><strong>{usd(data.earnings?.grossUnitAmount)}</strong></div><div className="card"><small>NET TO CREATOR</small><strong>{usd(data.earnings?.netUnitAmount)}</strong></div><div className="card"><small>ACTIVE SUBSCRIBERS</small><strong>{data.subscribers?.activeSubscribers??0}</strong><small>+{data.subscribers?.newSubscribers??0} new · {data.subscribers?.canceledSubscribers??0} cancelled</small></div></div>
      <div className="card"><h3>Where it came from</h3><div className="stk-bars">{[['Subscriptions',b.subscriptions],['Paid messages',b.messages],['Tips',b.tips],['Posts',b.posts],['Referrals',b.referrals]].map(([label,value])=><div key={label as string} className="stk-bar"><span>{label}</span><i style={{width:`${b.total?Math.round(Number(value)/b.total*100):0}%`}}/><b>{money(Number(value))}</b></div>)}</div><small>{b.count} payments in this window.</small></div>
      <div className="card"><h3>Latest payments</h3>{(data.transactions as any[]).length?<table className="stk-table compact"><thead><tr><th>When</th><th>Kind</th><th>Fan</th><th>Paid</th><th>Net</th><th>Status</th></tr></thead><tbody>{(data.transactions as any[]).map(t=><tr key={t.transactionId}><td>{when(t.occurredAt)}</td><td>{t.type.replace(/_/g,' ')}</td><td><button className="stk-link" onClick={()=>t.buyerUserId&&ctx.go('fans',t.buyerUserId)}>{t.buyerUserId?.slice(0,14)??'—'}</button></td><td>{usd(t.paidUnitAmount)}</td><td>{usd(t.netCreatorUnitAmount)}</td><td>{t.status}{t.refundedUnitAmount?` · ${usd(t.refundedUnitAmount)} refunded`:''}</td></tr>)}</tbody></table>:<p className="muted">No payments in this window.</p>}</div>
    </>}
  </section>;
}

// ── Links ──
function Links({ctx}:{ctx:Ctx}){
  const paid=useLoad(()=>api(`${ctx.base}/paid-links`),[ctx.base]);
  const [pl,setPl]=useState({name:'',price:'',caption:''}),[assets,setAssets]=useState<string[]>([]);
  const copy=(url:string)=>navigator.clipboard?.writeText(url).then(()=>ctx.notice('Link copied')).catch(()=>{});
  async function makePaid(){const r=await act(ctx,()=>api(`${ctx.base}/paid-links`,'POST',{name:pl.name,assetPublicIds:assets,priceUsd:Number(pl.price),...(pl.caption?{caption:pl.caption}:{})}),'Paid link created');if(r&&!r.dryRun){setPl({name:'',price:'',caption:''});setAssets([]);void paid.reload();}}
  return <section className="stk-main stk-pad">
    <div className="card"><h2>New paid link</h2><p className="muted">Pick media, set a price, share the link. Fans pay to unlock it.</p>
      <div className="field-grid"><label>Name<input maxLength={255} value={pl.name} onChange={e=>setPl({...pl,name:e.target.value})}/></label><label>Price ($)<input type="number" min="1" step="0.5" value={pl.price} onChange={e=>setPl({...pl,price:e.target.value})}/></label></div>
      <label>Caption<input maxLength={1000} value={pl.caption} onChange={e=>setPl({...pl,caption:e.target.value})}/></label><AssetPicker ctx={ctx} selected={assets} onChange={setAssets}/>
      <button className="primary" disabled={!pl.name.trim()||!assets.length||!(Number(pl.price)>=1)} onClick={()=>void makePaid()}>Create paid link</button>
      {((paid.data?.paidLinks??[]) as any[]).length>0&&<table className="stk-table"><thead><tr><th>Link</th><th>Price</th><th>Fan pays</th><th>Status</th><th/></tr></thead><tbody>{(paid.data.paidLinks as any[]).map(l=><tr key={l.paidLinkId}><td><b>{l.name}</b><small>{l.assetPublicIds.length} item{l.assetPublicIds.length===1?'':'s'} · {when(l.createdAt)}</small></td><td>{usd(l.unitAmount)}</td><td>{usd(l.unitAmountGross)}</td><td>{l.isActive?'On':'Off'}</td><td className="stk-row-actions"><button onClick={()=>copy(l.url)}>Copy</button><button onClick={()=>void act(ctx,()=>api(`${ctx.base}/paid-links/${encodeURIComponent(l.paidLinkId)}`,'PATCH',{isActive:!l.isActive}),l.isActive?'Turned off':'Turned on').then(r=>{if(r&&!r.dryRun)void paid.reload();})}>{l.isActive?'Turn off':'Turn on'}</button></td></tr>)}</tbody></table>}
    </div>
  </section>;
}

// ── Tracking links ──
// Owner 2026-10-13 (Stacked's own Tracking Links page as the model): totals over the window, clicks per link per day, and each
// link's breakdown (clicks, uniques, customers, purchases, sales, conversion), from Stacked's tracking link analytics.
const RANGES:[number,string][]=[[7,'Last 7 days'],[30,'Last 30 days'],[90,'Last 90 days'],[365,'Last year']];
const METRICS={clicks:'Clicks',uniqueVisitors:'Uniques',subscriptions:'Customers',purchases:'Purchases',netUnitAmount:'Sales'} as const;
type Metric=keyof typeof METRICS;
const LINE_COLORS=['#6366f1','#06b6d4','#22c55e','#eab308','#ec4899','#f97316','#8b5cf6','#0ea5e9'];
const dayKey=(v:string|number)=>new Date(v).toISOString().slice(0,10);
function Tracking({ctx}:{ctx:Ctx}){
  const [days,setDays]=useState(30),[metric,setMetric]=useState<Metric>('clicks'),[hidden,setHidden]=useState<string[]>([]),[form,setForm]=useState<{name:string;dest:string}>(),[confirm,setConfirm]=useState<any>(),[busy,setBusy]=useState(false);
  const data=useLoad(()=>api(`${ctx.base}/tracking-links?days=${days}`),[ctx.base,days]);
  const all:any[]=data.data?.trackingLinks??[],links=all.filter(l=>l.isActive||(l.stats?.clicks??0)>0);
  const sum=(k:Metric)=>links.reduce((n,l)=>n+Number(l.stats?.[k]??0),0);
  // One point per day of the window, oldest first; days a link had nothing count as 0.
  const keys=useMemo(()=>{const out:string[]=[];const end=new Date();end.setUTCHours(0,0,0,0);for(let i=days-1;i>=0;i--)out.push(dayKey(end.getTime()-i*86400_000));return out;},[days]);
  const labels=keys.map(k=>new Date(`${k}T00:00:00Z`).toLocaleDateString(undefined,{month:'numeric',day:'numeric',timeZone:'UTC'}));
  const color=(id:string)=>LINE_COLORS[Math.max(0,links.findIndex(l=>l.trackingLinkId===id))%LINE_COLORS.length];
  const series=links.filter(l=>!hidden.includes(l.trackingLinkId)).map(l=>{const by=new Map<string,number>(((l.stats?.series??[]) as any[]).map(p=>[dayKey(p.bucketStart),Number(p[metric]??0)]));
    return {id:l.trackingLinkId,name:l.name,color:color(l.trackingLinkId),values:keys.map(k=>metric==='netUnitAmount'?(by.get(k)??0)/100:by.get(k)??0)};});
  const copy=(url:string)=>navigator.clipboard?.writeText(url).then(()=>ctx.notice('Link copied')).catch(()=>{});
  const path=(u:string)=>{try{const x=new URL(u);return x.pathname+x.search;}catch{return u;}};
  async function create(){if(!form?.name.trim())return;setBusy(true);const r=await act(ctx,()=>api(`${ctx.base}/tracking-links`,'POST',{name:form.name.trim(),...(form.dest.trim()?{destinationUrl:form.dest.trim()}:{})}),'Tracking link created');setBusy(false);if(r&&!r.dryRun){setForm(undefined);void data.reload();}}
  async function remove(l:any){setConfirm(undefined);const r=await act(ctx,()=>api(`${ctx.base}/tracking-links/${encodeURIComponent(l.trackingLinkId)}`,'DELETE'),'Tracking link deleted');if(r&&!r.dryRun)void data.reload();}
  return <section className="stk-main stk-pad mg-track">
    <div className="stk-toolbar"><select aria-label="Time range" value={days} onChange={e=>setDays(Number(e.target.value))}>{RANGES.map(([d,l])=><option key={d} value={d}>{l}</option>)}</select>
      <button type="button" onClick={()=>void data.reload()} disabled={data.loading}>{data.loading?'Refreshing…':'Refresh'}</button><span className="spacer"/>
      <button type="button" className="primary" onClick={()=>setForm(f=>f?undefined:{name:'',dest:''})}><Plus size={14}/>Create tracking link</button></div>
    {form&&<div className="card mg-track-form"><h2>New tracking link</h2>
      <div className="mg-track-fields"><label>Name<input autoFocus maxLength={255} placeholder="e.g. Instagram bio" value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/></label>
        <label>Lands on (optional)<input maxLength={2048} placeholder={`/@${ctx.username??'her'}/membership, or empty for her page`} value={form.dest} onChange={e=>setForm({...form,dest:e.target.value})}/></label>
        <button type="button" className="primary" disabled={busy||!form.name.trim()} onClick={()=>void create()}>{busy?'Creating…':'Create'}</button></div></div>}
    <div className="mg-kpis">{(['clicks','subscriptions','purchases','netUnitAmount'] as Metric[]).map(k=><div key={k} className={`mg-kpi${k==='netUnitAmount'?' sales':''}`}><span>{METRICS[k]}</span><b>{k==='netUnitAmount'?usd(sum(k)):sum(k).toLocaleString()}</b></div>)}</div>
    <div className="card mg-chart">
      <div className="mg-chart-head"><select aria-label="Chart metric" value={metric} onChange={e=>setMetric(e.target.value as Metric)}>{Object.entries(METRICS).map(([k,l])=><option key={k} value={k}>{l}</option>)}</select>
        <div className="mg-legend">{links.map(l=><button key={l.trackingLinkId} type="button" className={hidden.includes(l.trackingLinkId)?'off':''} onClick={()=>setHidden(h=>h.includes(l.trackingLinkId)?h.filter(x=>x!==l.trackingLinkId):[...h,l.trackingLinkId])}><i style={{background:color(l.trackingLinkId)}}/>{l.name}</button>)}</div></div>
      {data.loading&&!all.length?<p className="muted">Loading…</p>:links.length?<LineChart series={series} labels={labels} format={metric==='netUnitAmount'?(n=>`$${n}`):undefined}/>:<p className="muted">No tracking links yet.</p>}
    </div>
    <div className="card mg-table-card"><div className="mg-card-title"><h2>Link breakdown</h2></div>
      {data.error?<p className="warning">{data.error}</p>:all.length?<div className="v3-table-scroll"><table className="stk-table"><thead><tr><th>Link</th><th>Destination</th><th>Clicks</th><th>Uniques</th><th>Customers</th><th>Purchases</th><th>Sales</th><th>Conversion</th><th>Status</th><th/></tr></thead><tbody>
        {all.map(l=>{const st=l.stats??{},rate=st.uniqueVisitors?(100*(st.subscriptions??0))/st.uniqueVisitors:0;return <tr key={l.trackingLinkId}>
          <td><span className="mg-fan"><i className="mg-dot" style={{background:color(l.trackingLinkId)}}/><span><b>{l.name}</b><small>{l.isActive?path(l.url):'Deleted'}</small></span></span></td>
          <td><small>{path(l.destinationUrl)}</small></td><td className="mg-money">{(st.clicks??0).toLocaleString()}</td><td>{(st.uniqueVisitors??0).toLocaleString()}</td><td>{st.subscriptions??0}</td><td>{st.purchases??0}</td>
          <td className="mg-money">{usd(st.netUnitAmount??0)}</td><td>{rate.toFixed(1)}%</td><td><span className={`pill ${l.isActive?'mg-good':''}`}>{l.isActive?'Active':'Deleted'}</span></td>
          <td className="stk-row-actions">{l.isActive&&<><button title="Copy the link" aria-label="Copy the link" onClick={()=>copy(l.url)}><Copy size={13}/></button><button title="Delete" aria-label="Delete" onClick={()=>setConfirm(l)}><Trash2 size={13}/></button></>}</td></tr>;})}
      </tbody></table></div>:<Empty title="No tracking links yet">Create one for each place you share her page (Instagram bio, Telegram channel, Reddit) to see which brings fans.</Empty>}
    </div>
    {confirm&&<Confirm danger title={`Delete “${confirm.name}”?`} body={<p>The link stops tracking. Its past numbers stay on Stacked.</p>} confirm="Delete" onCancel={()=>setConfirm(undefined)} onConfirm={()=>void remove(confirm)}/>}
  </section>;
}

// ── Memberships ──
function Memberships({ctx}:{ctx:Ctx}){
  const {data,loading,reload}=useLoad(()=>api(`${ctx.base}/memberships`),[ctx.base]);
  const [tier,setTier]=useState({name:'',price:'',description:''}),[promo,setPromo]=useState({percent:'',tiers:[] as string[],endsAt:''}),[edit,setEdit]=useState<{id:string;price:string}>();
  const tiers:any[]=data?.tiers??[],promotions:any[]=data?.promotions??[];
  async function run(fn:()=>Promise<WriteResult>,done:string,after?:()=>void){const r=await act(ctx,fn,done);if(r&&!r.dryRun){after?.();void reload();}}
  return <section className="stk-main stk-pad stk-cols">
    <div className="card stk-form"><h2>Tiers</h2>
      {loading?<p className="muted">Loading…</p>:tiers.map(t=><div key={t.stripeProductId} className="stk-tier"><div><b>{t.name}</b>{!t.isActive&&<span className="pill">Off</span>}<small>{t.prices.filter((p:any)=>p.isActive).map((p:any)=>`${usd(p.unitAmount)}/${p.interval}`).join(' · ')}{t.description?` · ${t.description}`:''}</small></div>
        {t.isActive&&(edit&&edit.id===t.stripeProductId?<span className="stk-inline"><input aria-label="New monthly price" type="number" min="1" step="0.5" value={edit.price} onChange={e=>setEdit({...edit,price:e.target.value})}/><button disabled={!(Number(edit.price)>=1)} onClick={()=>void run(()=>api(`${ctx.base}/tiers/${encodeURIComponent(t.stripeProductId)}`,'PATCH',{priceUsd:Number(edit.price)}),'Price changed',()=>setEdit(undefined))}>Save</button></span>:<span className="stk-inline"><button onClick={()=>setEdit({id:t.stripeProductId,price:String((t.prices[0]?.unitAmount??0)/100)})}>Change price</button><button onClick={()=>void run(()=>api(`${ctx.base}/tiers/${encodeURIComponent(t.stripeProductId)}`,'DELETE'),'Tier turned off')}>Turn off</button></span>)}</div>)}
      <h3>Add a tier</h3><div className="field-grid"><label>Name<input value={tier.name} onChange={e=>setTier({...tier,name:e.target.value})}/></label><label>Monthly price ($)<input type="number" min="0" step="0.5" value={tier.price} onChange={e=>setTier({...tier,price:e.target.value})}/></label></div>
      <label>What they get<input maxLength={2000} value={tier.description} onChange={e=>setTier({...tier,description:e.target.value})}/></label>
      <button className="primary" disabled={!tier.name.trim()||tier.price===''} onClick={()=>void run(()=>api(`${ctx.base}/tiers`,'POST',{name:tier.name,priceUsd:Number(tier.price),...(tier.description?{description:tier.description}:{})}),'Tier created',()=>setTier({name:'',price:'',description:''}))}>Create tier</button>
    </div>
    <div className="card stk-col-wide"><h2>Promotions</h2>
      {promotions.length?<table className="stk-table"><thead><tr><th>Discount</th><th>Tiers</th><th>Status</th><th>Used</th><th>Ends</th><th/></tr></thead><tbody>{promotions.map(p=><tr key={p.promotionId}><td>{p.discountPercent}% off</td><td>{p.tiers.map((t:any)=>t.name).join(', ')}</td><td>{p.status}</td><td>{p.redeemedCount}{p.maxRedemptions?`/${p.maxRedemptions}`:''}</td><td>{when(p.endsAt)}</td><td>{['active','upcoming'].includes(p.status)&&<button onClick={()=>void run(()=>api(`${ctx.base}/promotions/${encodeURIComponent(p.promotionId)}`,'DELETE'),'Promotion stopped')}>Stop</button>}</td></tr>)}</tbody></table>:<p className="muted">No promotions.</p>}
      <h3>New promotion</h3><div className="field-grid"><label>Discount (%)<input type="number" min="1" max="100" value={promo.percent} onChange={e=>setPromo({...promo,percent:e.target.value})}/></label><label>Ends (optional)<input type="datetime-local" value={promo.endsAt} onChange={e=>setPromo({...promo,endsAt:e.target.value})}/></label></div>
      <fieldset className="stk-fieldset"><legend>For tiers</legend>{tiers.filter(t=>t.isActive).map(t=><label key={t.stripeProductId} className="check"><input type="checkbox" checked={promo.tiers.includes(t.stripeProductId)} onChange={e=>setPromo({...promo,tiers:e.target.checked?[...promo.tiers,t.stripeProductId]:promo.tiers.filter(x=>x!==t.stripeProductId)})}/>{t.name}</label>)}</fieldset>
      <button className="primary" disabled={!(Number(promo.percent)>=1)||!promo.tiers.length} onClick={()=>void run(()=>api(`${ctx.base}/promotions`,'POST',{discountPercent:Number(promo.percent),tierStripeProductIds:promo.tiers,...(promo.endsAt?{endsAt:new Date(promo.endsAt).toISOString()}:{})}),'Promotion started',()=>setPromo({percent:'',tiers:[],endsAt:''}))}>Start promotion</button>
    </div>
  </section>;
}

/** AI voice notes for this Stacked page: Stacked speaks the reply in her active AI voice (set up on Stacked). */
function VoiceNotes({ctx}:{ctx:Ctx}){
  const {data,reload}=useLoad(()=>api(`/api/creators/${encodeURIComponent(ctx.accountId)}/config`),[ctx.accountId]);
  const config=data?.config??{},value=config.voiceNotes??'off';
  const save=(patch:Record<string,unknown>,done:string)=>api(`/api/creators/${encodeURIComponent(ctx.accountId)}/config`,'PUT',patch).then(()=>{ctx.notice(done);void reload();}).catch(e=>ctx.onError(e.message));
  return <section className="card stacked-section" aria-label="AI on this page"><div className="v3-heading"><h2>AI on this page</h2></div>
    <h3>Voice notes</h3>
    <p className="muted">Some replies go out as a voice note in her AI voice on Stacked. Never with a paid message, never two within 5 messages, never explicit. If her account has no AI voice yet, the same words are sent as text.</p>
    <label>When<select aria-label="AI voice notes" value={value} onChange={e=>void save({voiceNotes:e.target.value},'Voice notes saved')}><option value="off">Off</option><option value="after_purchase">A thank-you right after he buys</option><option value="sometimes">After a purchase, and now and then in a sweet moment</option></select></label>
    <h3>Photos fans send</h3>
    <label className="check"><input type="checkbox" aria-label="Understand photos fans send" checked={config.understandFanMedia!==false} onChange={e=>void save({understandFanMedia:e.target.checked},e.target.checked?'She now sees what fans send':'Fan photos stay unread')}/>Understand photos fans send</label>
    <small>A vision model (Mistral Small 3.2, Qwen3 VL as backup; about $0.0001 a photo) describes what he sent, explicit included, so she can reply to it. The photo goes to the model provider with data collection denied. A photo that may show a minor, or shows non-consent, violence or animals, goes to a person and gets no reply.</small>
    <h3>Chat rules</h3>
    <label>Language<select aria-label="Reply language" value={config.replyLanguage??'english'} onChange={e=>void save({replyLanguage:e.target.value},'Language saved')}><option value="english">Always English (she only speaks English)</option><option value="match">Reply in the language he writes in</option></select></label>
    <label>Meet-up asks<select aria-label="Meet-up asks" value={config.meetupHandling??'tease'} onChange={e=>void save({meetupHandling:e.target.value},'Meet-up handling saved')}><option value="tease">Play along, no yes and no no ("earn my trust first")</option><option value="handoff">Hand the chat to a person and notify the team</option></select></label>
    <small>Either way she never agrees to meet, never names a place or a time and never says where she lives. Anything unsafe in the same message still goes to a person.</small>
    <h3>Memory</h3>
    <label className="check"><input type="checkbox" aria-label="Remember what he tells her" checked={config.autoRememberBasics!==false} onChange={e=>void save({autoRememberBasics:e.target.checked},e.target.checked?'She remembers what he tells her':'Nothing is remembered automatically')}/>Remember what he tells her</label>
    <small>Everything he tells her about himself is remembered at once, so she can bring it up later ("how was the new job?"). Health, money, family trouble and sexual details are remembered with care: she brings them up only if he does. A fact your team set always wins.</small>
  </section>;
}

const TITLES:Record<StackedView,[string,string]>={messages:['Messages','Chat with fans from her Stacked account. Pilot fans are answered by the AI.'],fans:['Fans','Subscribers and followers, with spend, renewals and team notes.'],lists:['Lists','Stacked fan lists for targeting mass messages and AI settings.'],vault:['Vault','Her Stacked media library.'],posts:['Posts','Her Stacked feed.'],mass:['Mass Messages','Message whole lists at once.'],earnings:['Earnings','What she made, from Stacked payments.'],links:['Paid Links','Sell vault media through a link you can post anywhere.'],tracking:['Tracking Links','Which bio link or promo brings her clicks, subscribers and sales.'],memberships:['Memberships','Subscription tiers and promotions.'],settings:['Stacked Settings','Key, creator links, pilot fans, live AI sending and Dashboard actions.']};

/** Each page's icon tile in its header, like the dashboard's own sections (owner 2026-10-12: "some sections feel vibecoded"). */
const PAGE_ICON:Record<StackedView,React.ReactNode>={messages:<MessageCircle size={20}/>,fans:<Users size={20}/>,lists:<ListChecks size={20}/>,vault:<Images size={20}/>,posts:<LayoutGrid size={20}/>,mass:<Megaphone size={20}/>,earnings:<CircleDollarSign size={20}/>,links:<Link2 size={20}/>,tracking:<BarChart3 size={20}/>,memberships:<Crown size={20}/>,settings:<Settings2 size={20}/>};

export function StackedWorkspace({accountId,view:initial,fanId:initialFan,onError}:{accountId:string;view:StackedView;fanId?:string;onError:(s:string)=>void}){
  const [view,setView]=useState<StackedView>(initial),[fanId,setFanId]=useState(initialFan),[notice,setNotice]=useState('');
  useEffect(()=>{setView(initial);setFanId(initialFan);},[initial,initialFan,accountId]);
  const status=useLoad(()=>api('/api/stacked/accounts'),[accountId,view==='settings']);
  // Messages: one inbox per channel (owner 2026-10-13: "a simple button for me to switch between channel to chat"); Telegram shows
  // when this creator is the one connected in the Telegram card.
  const tg=useLoad(()=>api<any>('/api/telegram/status').catch(()=>null),[accountId]);
  const hasTelegram=!!tg.data?.configured&&tg.data?.creatorId===accountId;
  const [channel,setChannelState]=useState<'stacked'|'telegram'>(()=>{try{return localStorage.getItem('holeai.messages.channel')==='telegram'?'telegram':'stacked';}catch{return 'stacked';}});
  const setChannel=(c:'stacked'|'telegram')=>{setChannelState(c);try{localStorage.setItem('holeai.messages.channel',c);}catch{/* optional */}};
  const onTelegram=view==='messages'&&hasTelegram&&channel==='telegram';
  const account=(status.data?.accounts??[]).find((a:any)=>a.id===accountId);
  useEffect(()=>{if(!notice)return;const t=setTimeout(()=>setNotice(''),6000);return()=>clearTimeout(t);},[notice]);
  const ctx:Ctx=useMemo(()=>({base:`/api/stacked/c/${encodeURIComponent(accountId)}`,accountId,username:account?.username,writes:!!status.data?.dashboardWrites,go:(v,f)=>{setView(v);setFanId(f);},onError,notice:setNotice}),[accountId,account?.username,status.data?.dashboardWrites,onError]);
  const [title,sub]=TITLES[view];
  const body=!status.data&&status.loading?<p className="muted stk-pad">Connecting to Stacked…</p>
    :view==='settings'?<div className="stk-main stk-pad">{account?.linked&&<VoiceNotes ctx={ctx}/>}<StackedConnection/></div>
    :!status.data?.configured?<div className="stk-pad"><Empty title="Stacked is not connected">Add STACKED_API_KEY to the server .env and restart hole.fm.</Empty></div>
    :!account?<div className="stk-pad"><Empty title="This page is not on the Stacked key">Pick a Stacked page from the creator menu.</Empty></div>
    :!account.linked?<div className="stk-pad"><Empty title="Linked to another hole.fm page">Another page already uses this Stacked creator, so hole.fm never answers a fan twice. Change it in Stacked Settings.</Empty></div>
    :view==='messages'?(onTelegram?<TelegramWorkspace onError={onError}/>:<Messages ctx={ctx} fanId={fanId}/>):view==='fans'?<Fans ctx={ctx} fanId={fanId}/>:view==='lists'?<Lists ctx={ctx}/>:view==='vault'?<Vault ctx={ctx}/>:view==='posts'?<Posts ctx={ctx}/>:view==='mass'?<Mass ctx={ctx}/>:view==='earnings'?<Earnings ctx={ctx}/>:view==='links'?<Links ctx={ctx}/>:view==='tracking'?<Tracking ctx={ctx}/>:<Memberships ctx={ctx}/>;
  return <div className="stk hc mg">
    <StackedStyles/><ChatStyles/><InboxStyles/><ManageStyles/><ComposerStyles/>
    <header className="stk-head"><span className={`stk-head-ic ${view}`} aria-hidden="true">{PAGE_ICON[view]}</span><div className="stk-head-text"><h1>{title}</h1><p className="muted">{account?`@${account.username} · `:''}{onTelegram?'Chat with fans on her Telegram account. The AI answers them; PPVs go out as Stacked links or DropFans drops.':sub}</p></div>
      {view==='messages'&&hasTelegram&&<div className="stk-channel" role="tablist" aria-label="Channel">{([['stacked','Stacked'],['telegram','Telegram']] as const).map(([k,l])=><button key={k} role="tab" aria-selected={channel===k} className={channel===k?'on':''} onClick={()=>setChannel(k)}>{l}</button>)}</div>}
      {status.data&&!status.data.dashboardWrites&&view!=='settings'&&<button className="stk-preview" onClick={()=>setView('settings')} title="Changes are previewed and logged, nothing reaches Stacked">Preview mode · turn on Dashboard actions</button>}</header>
    {notice&&<p className="stk-notice" role="status">{notice}</p>}
    {body}
  </div>;
}

export function StackedStyles(){
  return <style>{FACTS_CSS+`
    #holeai-extension-host .stk{height:100%;display:flex;flex-direction:column;min-height:0}
    #holeai-extension-host .stk-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;padding:20px 24px 0}
    #holeai-extension-host .stk-head-text{flex:1;min-width:0}
    /* Phone (owner 2026-10-23: "I can't see shit"): a chat gets the whole screen (its back arrow returns to the list); the list keeps a one-line header. */
    @media(max-width:760px){
      #holeai-extension-host .stk:has(.ix.has-thread) .stk-head{display:none}
      #holeai-extension-host .stk-head{align-items:center;gap:10px;padding:10px 12px 0}
      #holeai-extension-host .stk-head .stk-head-text p{display:none}
      #holeai-extension-host .stk-head h1{font-size:20px;margin:0}
      #holeai-extension-host .stk-head-ic{width:32px;height:32px;border-radius:10px}
    }
    #holeai-extension-host .stk-head-ic{flex:none;width:42px;height:42px;border-radius:13px;display:grid;place-items:center;color:#fff;background:linear-gradient(var(--ic-a),var(--ic-b));box-shadow:0 8px 18px -10px var(--ic-b)}
    #holeai-extension-host .stk-head-ic.messages,#holeai-extension-host .stk-head-ic.mass{--ic-a:#60a5fa;--ic-b:#2563eb}
    #holeai-extension-host .stk-head-ic.fans,#holeai-extension-host .stk-head-ic.lists{--ic-a:#c084fc;--ic-b:#7c3aed}
    #holeai-extension-host .stk-head-ic.vault,#holeai-extension-host .stk-head-ic.posts{--ic-a:#f472b6;--ic-b:#db2777}
    #holeai-extension-host .stk-head-ic.earnings,#holeai-extension-host .stk-head-ic.memberships{--ic-a:#4ade80;--ic-b:#16a34a}
    #holeai-extension-host .stk-head-ic.tracking{--ic-a:#22d3ee;--ic-b:#0891b2}
    #holeai-extension-host .stk-head-ic.links,#holeai-extension-host .stk-head-ic.settings{--ic-a:#fbbf24;--ic-b:#d97706}
    #holeai-extension-host .stk-head h1{margin:0 0 4px;font-size:22px}
    #holeai-extension-host .stk-head p{margin:0;font-size:12px}
    #holeai-extension-host .stk-preview{border-color:color-mix(in srgb,var(--warn) 55%,var(--border));background:color-mix(in srgb,var(--warn) 12%,var(--panel));color:var(--text);font-size:12px;white-space:nowrap}
    #holeai-extension-host .stk-notice{margin:12px 24px 0;padding:9px 12px;border:1px solid var(--border);border-radius:8px;background:var(--panel2);font-size:12px}
    #holeai-extension-host .stk-pad{padding:16px 24px 28px;overflow:auto}
    #holeai-extension-host .stk-main{flex:1;min-width:0;overflow:auto}
    #holeai-extension-host .stk-split{flex:1;display:flex;min-height:0;gap:0;padding:16px 24px 24px}
    #holeai-extension-host .stk-split>.stk-main{padding-right:16px}
    #holeai-extension-host .stk-side{width:340px;flex-shrink:0;overflow:auto;border:1px solid var(--border);border-radius:10px;background:var(--panel);padding:18px}
    #holeai-extension-host .stk-side h2{margin:0}
    #holeai-extension-host .stk-cols{display:grid;grid-template-columns:minmax(300px,380px) minmax(0,1fr);gap:16px;align-items:start}
    #holeai-extension-host .stk-cols>.card{margin-top:0}
    #holeai-extension-host .stk-col-wide{min-width:0}
    #holeai-extension-host .stk-toolbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px}
    #holeai-extension-host .stk-toolbar>input{flex:1;min-width:180px;width:auto}
    #holeai-extension-host .stk-toolbar>select{width:auto}
    #holeai-extension-host .spacer{flex:1}
    #holeai-extension-host .stk-tabs{display:inline-flex;gap:2px;padding:3px;border:1px solid var(--border);border-radius:9px;background:var(--panel)}
    #holeai-extension-host .stk-tabs button{border:0;background:transparent;padding:5px 10px;font-size:12px;border-radius:6px}
    #holeai-extension-host .stk-tabs button.active{background:var(--panel3);color:var(--text)}
    #holeai-extension-host .stk-table td small,#holeai-extension-host .stk-table td b{display:block}
    #holeai-extension-host .stk-table tbody tr{cursor:default}
    #holeai-extension-host .stk-table tbody tr[tabindex],#holeai-extension-host .stk-split .stk-table tbody tr{cursor:pointer}
    #holeai-extension-host .stk-table tbody tr:hover{background:color-mix(in srgb,var(--text) 4%,transparent)}
    #holeai-extension-host .stk-table tr.active{background:rgb(var(--sec-rgb)/.1)}
    #holeai-extension-host .stk-table.compact :is(td,th){padding:7px 6px}
    #holeai-extension-host .stk-row-actions{text-align:right;white-space:nowrap}
    #holeai-extension-host .stk-row-actions button{padding:4px 9px;font-size:11px;margin-left:4px}
    #holeai-extension-host .stk-link{border:0;background:none;padding:0;color:var(--text);text-decoration:underline;font-size:12px}
    #holeai-extension-host .stk-danger{background:var(--danger);border-color:var(--danger);color:#fff}
    #holeai-extension-host .stk-empty{display:flex;flex-direction:column;gap:5px;align-items:center;text-align:center;padding:42px 16px;color:var(--muted);font-size:12px}
    #holeai-extension-host .stk-empty b{color:var(--text);font-size:14px}
    #holeai-extension-host .stk-thumb{position:relative;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;border-radius:8px;overflow:hidden;background:var(--panel2);border:1px solid var(--border);color:var(--muted)}
    #holeai-extension-host .stk-thumb img{width:100%;height:100%;object-fit:cover}
    #holeai-extension-host .stk-thumb>i{position:absolute;right:5px;bottom:4px;font-style:normal;font-size:10px;color:#fff;text-shadow:0 1px 2px #000}
    #holeai-extension-host .stk-inbox{flex:1;display:flex;min-height:0;margin:16px 24px 24px;border-radius:var(--radius,10px);overflow:hidden;background:var(--card);box-shadow:0 0 0 1px rgb(var(--border-rgb)/.9)}
    #holeai-extension-host .stk-chatlist{width:300px;flex-shrink:0;display:flex;flex-direction:column;border-right:1px solid rgb(var(--border-rgb)/.7)}
    #holeai-extension-host .stk-chatlist-head{display:flex;flex-direction:column;gap:8px;padding:12px;border-bottom:1px solid rgb(var(--border-rgb)/.7)}
    #holeai-extension-host .stk-chatlist-head input[type=search]{height:34px;padding:0 13px;border:1px solid rgb(var(--border-rgb)/.9);border-radius:999px;background:rgb(var(--muted-rgb)/.4);font-size:13px}
    #holeai-extension-host .stk-chatlist-head input[type=search]:focus{border-color:var(--sec);background:var(--card);outline:none}
    #holeai-extension-host .stk-chatlist-head .stk-tabs{align-self:flex-start}
    #holeai-extension-host .stk-tabs button{white-space:nowrap}
    #holeai-extension-host .stk-chatlist-body{overflow:auto;flex:1;padding:6px}
    #holeai-extension-host .stk-chat{width:100%;display:flex;align-items:center;gap:10px;padding:9px 10px;border:0;border-radius:10px;background:transparent;text-align:left;justify-content:flex-start;transition:background .15s}
    #holeai-extension-host .stk-chat:hover{background:var(--buzz-hover-surface,rgb(var(--muted-rgb)/.4))}
    #holeai-extension-host .stk-chat.active{background:rgb(var(--sec-rgb)/.12)}
    #holeai-extension-host .stk-chat-main{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
    #holeai-extension-host :is(.stk-chat-top,.stk-chat-bottom){display:flex;align-items:center;justify-content:space-between;gap:6px}
    #holeai-extension-host .stk-chat-top b{font-size:13.5px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .stk-chat-top small{font-size:11px;color:var(--faint);flex-shrink:0}
    #holeai-extension-host .stk-chat-last{flex:1;min-width:0;color:var(--muted);font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .stk-chat.unread .stk-chat-last{color:var(--text);font-weight:500}
    #holeai-extension-host .stk-badge{min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:var(--sec);color:#fff;font-size:10.5px;font-weight:600;display:inline-grid;place-items:center}
    #holeai-extension-host .stk-ai-tag{flex-shrink:0;padding:1px 6px;border-radius:999px;background:rgb(var(--sec-rgb)/.14);color:var(--sec-ink);font-size:10px;font-weight:600}
    #holeai-extension-host .stk-ai-tag.big{padding:3px 9px;font-size:11px}
    #holeai-extension-host .stk-thread{flex:1;min-width:0;display:flex;flex-direction:column}
    #holeai-extension-host .stk-thread-empty{align-items:center;justify-content:center;background:rgb(var(--muted-rgb)/.22)}
    #holeai-extension-host .stk-thread-head{display:flex;align-items:center;gap:10px;padding:10px 14px;border-bottom:1px solid rgb(var(--border-rgb)/.7)}
    #holeai-extension-host .stk-who{display:flex;flex-direction:column;min-width:0}
    #holeai-extension-host .stk-who b{font-size:14px;font-weight:600}
    #holeai-extension-host .stk-who small{font-size:11.5px;color:var(--muted)}
    #holeai-extension-host .stk-thread-head button{padding:6px 11px;font-size:12px;white-space:nowrap}
    #holeai-extension-host .stk-composer{background:var(--card)}
    #holeai-extension-host .stk-tray-row{display:flex;align-items:center;gap:10px;padding:10px 12px 0;flex-wrap:wrap}
    #holeai-extension-host .stk-tray{display:flex;gap:6px;flex-wrap:wrap;flex:1;min-width:0}
    #holeai-extension-host .stk-tray-item{position:relative}
    #holeai-extension-host .stk-tray-item>button:last-child{position:absolute;top:-5px;right:-5px;display:grid;place-items:center;width:18px;height:18px;padding:0;border:0;border-radius:50%;background:var(--text);color:var(--card)}
    #holeai-extension-host .stk-tray-note{display:inline-flex;align-items:center;gap:6px;flex:1;font-size:12.5px;color:var(--sec-ink);font-weight:600}
    #holeai-extension-host .stk-tray-price{display:flex;align-items:center;gap:8px;margin:0;font-size:12px;color:var(--muted)}
    #holeai-extension-host .stk-money{display:inline-flex;align-items:center;gap:2px;height:32px;padding:0 10px;border:1px solid rgb(var(--border-rgb)/.9);border-radius:999px;background:rgb(var(--muted-rgb)/.4);color:var(--text)}
    #holeai-extension-host .stk-money input{width:64px;border:0;background:transparent;padding:0;font-variant-numeric:tabular-nums;outline:none}
    #holeai-extension-host .stk-preview-note{margin:0;padding:0 14px 10px;font-size:11px;color:var(--faint)}
    #holeai-extension-host .stk-thumb-open{padding:0;cursor:zoom-in}
    #holeai-extension-host .stk-picker{margin:8px 0}
    #holeai-extension-host .stk-picker-row{display:flex;align-items:center;gap:8px;font-size:12px;flex-wrap:wrap}
    #holeai-extension-host .stk-picker-row>span{flex:1}
    #holeai-extension-host .stk-picker-row button{padding:5px 10px;font-size:12px}
    #holeai-extension-host .stk-vault-dialog{width:min(860px,94vw);max-height:86vh;padding:0;border:0;border-radius:14px;background:var(--card);color:var(--text);box-shadow:0 24px 60px rgb(0 0 0/.45);flex-direction:column;overflow:hidden}
    #holeai-extension-host .stk-vault-dialog[open]{display:flex}
    #holeai-extension-host .stk-vault-dialog::backdrop{background:var(--overlay,rgb(0 0 0/.6))}
    #holeai-extension-host .stk-vault-dialog :is(header,footer){display:flex;align-items:center;gap:10px;padding:12px 16px}
    #holeai-extension-host .stk-vault-dialog header{border-bottom:1px solid rgb(var(--border-rgb)/.7)}
    #holeai-extension-host .stk-vault-dialog footer{border-top:1px solid rgb(var(--border-rgb)/.7);font-size:12px}
    #holeai-extension-host .stk-vault-dialog h2{margin:0;font-size:15px}
    #holeai-extension-host .stk-vault-wait{padding:24px}
    #holeai-extension-host .stk-vault-grid{flex:1;overflow:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:8px;padding:14px 16px}
    #holeai-extension-host .stk-vault-item{position:relative}
    #holeai-extension-host .stk-vault-pick{position:relative;display:block;width:100%;aspect-ratio:4/5;padding:0;border:0;border-radius:12px;overflow:hidden;background:rgb(var(--muted-rgb)/.7);transition:box-shadow .15s}
    #holeai-extension-host .stk-vault-pick img{width:100%;height:100%;object-fit:cover;display:block}
    #holeai-extension-host .stk-vault-item.on .stk-vault-pick{box-shadow:0 0 0 3px var(--sec)}
    #holeai-extension-host .stk-vault-check{position:absolute;top:7px;left:7px;display:grid;place-items:center;width:22px;height:22px;border-radius:50%;background:rgb(0 0 0/.4);color:#fff;font-size:11px;font-weight:700;box-shadow:inset 0 0 0 1.5px rgb(255 255 255/.85)}
    #holeai-extension-host .stk-vault-item.on .stk-vault-check{background:var(--sec);box-shadow:none}
    #holeai-extension-host .stk-vault-eye{position:absolute;top:7px;right:7px;display:grid;place-items:center;width:26px;height:26px;padding:0;border:0;border-radius:50%;background:rgb(0 0 0/.45);color:#fff;opacity:0;transition:opacity .15s}
    #holeai-extension-host .stk-vault-item:hover .stk-vault-eye,#holeai-extension-host .stk-vault-eye:focus-visible{opacity:1}
    #holeai-extension-host .stk-vault-info{top:38px}
    @media(hover:none){#holeai-extension-host .stk-vault-eye{opacity:1}}
    #holeai-extension-host .stk-ai-details{align-self:flex-start;padding:3px 9px;font-size:12px}
    #holeai-extension-host .stk-pad-s{padding:12px}
    #holeai-extension-host .stk-ai-state{display:inline-flex;align-items:center;gap:6px;padding:3px 9px;border-radius:999px;font-size:11.5px;font-weight:600;background:rgb(var(--muted-rgb)/.9);color:var(--muted);white-space:nowrap}
    #holeai-extension-host .stk-ai-state i{width:7px;height:7px;border-radius:50%;background:currentColor}
    #holeai-extension-host .stk-ai-state.on{background:color-mix(in srgb,var(--good) 15%,transparent);color:var(--good)}
    #holeai-extension-host .stk-ai-state.paused,#holeai-extension-host .stk-ai-state.takeover{background:color-mix(in srgb,var(--warn) 16%,transparent);color:var(--warn)}
    #holeai-extension-host .stk-thread-head button.active{background:rgb(var(--sec-rgb)/.14);color:var(--sec-ink);border-color:transparent}
    #holeai-extension-host .stk-fan{width:300px;flex-shrink:0;display:flex;flex-direction:column;gap:12px;padding:14px;border-left:1px solid rgb(var(--border-rgb)/.7);overflow-y:auto;scrollbar-width:thin}
    #holeai-extension-host .stk-fan-head{display:flex;align-items:center;gap:10px}
    #holeai-extension-host .stk-fan-head>div{display:flex;flex-direction:column;min-width:0}
    #holeai-extension-host .stk-fan-head b{font-size:15px;font-weight:600}
    #holeai-extension-host .stk-fan-head small{font-size:11.5px;color:var(--muted)}
    #holeai-extension-host .stk-fan-ai{display:flex;flex-direction:column;gap:9px;padding:10px 12px;border-radius:10px;background:rgb(var(--muted-rgb)/.45)}
    #holeai-extension-host .stk-fan-ai-line{display:grid;grid-template-columns:auto 1fr;align-items:center;gap:2px 8px;font-size:12px}
    #holeai-extension-host .stk-fan-ai-line i{width:8px;height:8px;border-radius:50%;background:var(--muted)}
    #holeai-extension-host .stk-fan-ai.on .stk-fan-ai-line i{background:var(--good)}
    #holeai-extension-host :is(.stk-fan-ai.paused,.stk-fan-ai.takeover) .stk-fan-ai-line i{background:var(--warn)}
    #holeai-extension-host .stk-fan-ai-line span{grid-column:2;color:var(--muted)}
    #holeai-extension-host .stk-fan-ai-actions{display:flex;flex-wrap:wrap;gap:6px}
    #holeai-extension-host .stk-fan-ai-actions button{padding:5px 10px;font-size:12px}
    #holeai-extension-host .stk-tiles{display:grid;grid-template-columns:1fr 1fr;gap:8px}
    #holeai-extension-host .stk-tile{padding:10px 12px;border-radius:10px;background:rgb(var(--muted-rgb)/.45)}
    #holeai-extension-host .stk-tile b{display:block;font-size:16px;font-variant-numeric:tabular-nums}
    #holeai-extension-host .stk-tile span{font-size:11px;color:var(--muted)}
    #holeai-extension-host .stk-fan-kv{display:grid;grid-template-columns:auto 1fr;gap:6px 12px;margin:0;font-size:12px}
    #holeai-extension-host .stk-fan-kv dt{color:var(--muted)}
    #holeai-extension-host .stk-fan-kv dd{margin:0;text-align:right;overflow-wrap:anywhere}
    #holeai-extension-host .stk-fan .stk-tabs{align-self:flex-start}
    #holeai-extension-host .stk-fan-list{display:flex;flex-direction:column;gap:8px}
    #holeai-extension-host .stk-fan-list h4{margin:6px 0 0;font-size:12px;color:var(--muted)}
    #holeai-extension-host .stk-fan-list label{margin:0;font-size:12px}
    #holeai-extension-host .stk-buy{display:flex;flex-direction:column;gap:2px;padding:9px 11px;border-radius:10px;box-shadow:0 0 0 1px rgb(var(--border-rgb)/.8)}
    #holeai-extension-host .stk-buy.waiting{box-shadow:0 0 0 1px rgb(var(--border-rgb)/.8),inset 3px 0 0 var(--warn)}
    #holeai-extension-host .stk-buy-top{display:flex;justify-content:space-between;gap:8px;font-size:12.5px}
    #holeai-extension-host .stk-buy small{font-size:11px;color:var(--muted)}
    #holeai-extension-host .stk-buy-items{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}
    #holeai-extension-host .stk-buy-thumb{position:relative;width:52px;height:64px;padding:0;border:0;border-radius:8px;overflow:hidden;background:rgb(var(--muted-rgb)/.7);cursor:zoom-in}
    #holeai-extension-host .stk-buy-thumb img{width:100%;height:100%;object-fit:cover;display:block}
    #holeai-extension-host .stk-buy-thumb i{position:absolute;right:4px;bottom:3px;font-style:normal;font-size:9px;color:#fff;text-shadow:0 1px 2px #000}
    @media(max-width:1350px){#holeai-extension-host .stk-chatlist{width:240px}#holeai-extension-host .stk-fan{width:270px}}
    #holeai-extension-host .stk-back{display:none}
    @media(max-width:760px){
      #holeai-extension-host .stk-inbox{margin:0;border-radius:0;border:0}
      #holeai-extension-host .stk-inbox .stk-chatlist{width:100%;border-right:0}
      #holeai-extension-host .stk-inbox.has-thread .stk-chatlist{display:none}
      #holeai-extension-host .stk-inbox:not(.has-thread) .stk-thread{display:none}
      #holeai-extension-host .stk-back{display:inline-flex;padding:6px;border:0;background:none;margin-left:-6px}
      #holeai-extension-host .stk-thread-head{flex-wrap:wrap;gap:8px;padding:8px 10px}
      #holeai-extension-host .stk-thread-head .stk-ai-state{display:none}
      #holeai-extension-host .stk-fan{position:fixed;inset:0;z-index:50;width:auto!important;max-width:none;overflow-y:auto;background:var(--card)}
      #holeai-extension-host .stk-composer textarea,#holeai-extension-host .stk-composer input{font-size:16px}
      /* Posts, Mass messages, Earnings, Fans, Lists, Links on a phone: one column, tables scroll sideways inside their card, 16px fields. */
      #holeai-extension-host .stk-pad{padding:12px 12px 24px}
      #holeai-extension-host .stk-cols{grid-template-columns:minmax(0,1fr)}
      #holeai-extension-host .stk-table{display:block;overflow-x:auto;-webkit-overflow-scrolling:touch;white-space:nowrap}
      #holeai-extension-host .stk-table td,#holeai-extension-host .stk-table th{white-space:nowrap}
      #holeai-extension-host .stk-stats{grid-template-columns:repeat(2,minmax(0,1fr))}
      #holeai-extension-host .stk-toolbar{flex-wrap:wrap;gap:8px}
      #holeai-extension-host .stk-tabs{overflow-x:auto;max-width:100%}
      #holeai-extension-host .field-grid{grid-template-columns:minmax(0,1fr)}
      #holeai-extension-host .stk-pad input,#holeai-extension-host .stk-pad select,#holeai-extension-host .stk-pad textarea{font-size:16px}
      #holeai-extension-host .stk-ai-list{grid-template-columns:minmax(0,1fr)}
    }
    #holeai-extension-host .stk-ai-sell-head{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:0 0 12px}
    #holeai-extension-host .stk-ai-sell-head .stk-auto{display:inline-flex;align-items:center;gap:6px;margin:0;color:var(--muted);font-size:12px;white-space:nowrap}
    #holeai-extension-host .stk-ai-sell-head>div{display:flex;flex-direction:column;gap:3px}
    #holeai-extension-host .stk-ai-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:10px}
    #holeai-extension-host .freebie{display:flex;flex-direction:column;gap:6px}
    #holeai-extension-host .freebie-pairs{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:12px}
    #holeai-extension-host .freebie-pairs .chip{border:1px dashed var(--border,#ccc);background:transparent;border-radius:999px;padding:2px 10px;font-size:12px;cursor:pointer}
    #holeai-extension-host .freebie-pairs .chip.on{border-style:solid;background:var(--sec-soft,rgba(120,80,200,.12))}
    #holeai-extension-host .freebie-pairs .chip em{opacity:.6;font-style:normal}
    #holeai-extension-host .freebie-pairs select{font-size:12px;max-width:180px}
    #holeai-extension-host .freebie-warn{color:var(--warn);font-size:12px}
    #holeai-extension-host .stk-ai-row{display:flex;gap:12px;padding:10px;border:1px solid var(--border);border-radius:10px;background:var(--panel)}
    #holeai-extension-host .stk-ai-row.on{border-color:color-mix(in srgb,var(--good) 50%,var(--border))}
    #holeai-extension-host .stk-ai-fields{flex:1;min-width:0;display:flex;flex-direction:column;gap:6px}
    #holeai-extension-host .stk-ai-fields .check{margin:0;font-size:12px}
    #holeai-extension-host .stk-ai-line{display:flex;gap:6px}
    #holeai-extension-host .stk-ai-line select{width:110px;flex-shrink:0}
    #holeai-extension-host .stk-ai-fields input{padding:6px 9px;font-size:12px}
    #holeai-extension-host .stk-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px}
    #holeai-extension-host .stk-asset{position:relative;margin:0;padding:6px;border:1px solid var(--border);border-radius:10px;background:var(--panel)}
    #holeai-extension-host .stk-asset .stk-thumb{width:100%!important;height:auto!important;aspect-ratio:4/5}
    #holeai-extension-host .stk-asset figcaption{padding:6px 2px 2px;display:flex;flex-direction:column;gap:2px;min-width:0}
    #holeai-extension-host .stk-asset figcaption b{font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .stk-asset-x{position:absolute;top:10px;right:10px;padding:2px 7px;font-size:11px;opacity:0;transition:opacity .15s}
    #holeai-extension-host .stk-asset:hover .stk-asset-x,#holeai-extension-host .stk-asset-x:focus-visible{opacity:1}
    #holeai-extension-host .stk-uploads{list-style:none;padding:0;margin:0 0 12px;display:flex;flex-direction:column;gap:4px;font-size:12px}
    #holeai-extension-host .stk-uploads li{display:flex;justify-content:space-between;gap:10px;padding:6px 10px;border:1px solid var(--border);border-radius:8px}
    #holeai-extension-host .stk-form h2{margin-bottom:6px}
    #holeai-extension-host .stk-fieldset{border:1px solid var(--border);border-radius:9px;padding:6px 12px;margin:10px 0}
    #holeai-extension-host .stk-channel{display:inline-flex;gap:2px;padding:3px;margin-left:auto;border-radius:10px;background:rgb(var(--muted-rgb) / .6);flex:none}
    @media(max-width:760px){#holeai-extension-host .stk-head{flex-wrap:wrap}#holeai-extension-host .stk-channel{order:3;margin-left:0}}
    #holeai-extension-host .stk-channel button{min-height:30px;padding:4px 14px;border:0;border-radius:8px;background:transparent;color:var(--muted);font-weight:500}
    #holeai-extension-host .stk-channel button.on{background:var(--card);color:var(--text);box-shadow:var(--shadow-sm,0 1px 2px rgb(0 0 0/.3));font-weight:600}
    #holeai-extension-host .stk .tgw{margin:16px 24px 24px;border:0;border-radius:var(--radius,10px);overflow:hidden;background:var(--card);box-shadow:0 0 0 1px rgb(var(--border-rgb)/.9)}
    @media(max-width:760px){#holeai-extension-host .stk .tgw{margin:0;border-radius:0;box-shadow:none}}
    #holeai-extension-host .stk-suggest{display:flex;flex-direction:column;align-items:stretch;gap:5px;margin:0 0 6px}
    #holeai-extension-host .stk-suggest-line{display:block;text-align:left;white-space:normal;padding:7px 11px;border:1px solid var(--border);border-radius:12px;background:transparent;color:inherit;font:inherit;font-size:13.5px;cursor:pointer}
    #holeai-extension-host .stk-suggest-line:hover{border-color:var(--sec,var(--accent))}
    #holeai-extension-host .stk-suggest-go{align-self:flex-start;display:inline-flex;align-items:center;gap:5px;padding:4px 10px;border:1px solid var(--border);border-radius:999px;background:transparent;color:inherit;font:inherit;font-size:12px;cursor:pointer}
    #holeai-extension-host .stk-suggest-go:disabled{opacity:.6;cursor:default}
    #holeai-extension-host .stk-draft{display:block;width:100%;text-align:left;white-space:pre-wrap;margin:6px 0;padding:8px 10px;border:1px solid var(--border);border-radius:9px;background:transparent;color:inherit;font:inherit;font-size:13px;cursor:pointer}
    #holeai-extension-host .stk-draft:hover{border-color:var(--sec,var(--accent))}
    #holeai-extension-host .stk-fieldset legend{font-size:12px;color:var(--muted);padding:0 4px}
    #holeai-extension-host .stk-fieldset .check{margin:6px 0}
    #holeai-extension-host .stk-posts{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:10px}
    #holeai-extension-host .stk-posts li{display:flex;gap:12px;align-items:flex-start;padding:12px;border:1px solid var(--border);border-radius:10px;background:var(--panel)}
    #holeai-extension-host .stk-posts li>div{flex:1;min-width:0;display:flex;flex-direction:column;gap:3px}
    #holeai-extension-host .stk-posts p{margin:4px 0 0;font-size:12px}
    #holeai-extension-host .stk-kv{display:grid;grid-template-columns:auto 1fr;gap:6px 14px;font-size:12px;margin:12px 0}
    #holeai-extension-host .stk-kv span{color:var(--muted)}
    #holeai-extension-host .stk-people{list-style:none;padding:0;margin:8px 0 0}
    #holeai-extension-host .stk-people li{display:flex;justify-content:space-between;align-items:center;padding:7px 0;border-bottom:1px solid var(--border);font-size:12px}
    #holeai-extension-host .stk-people button{padding:3px 8px;font-size:11px}
    #holeai-extension-host .stk-stats .card{margin-top:0}
    #holeai-extension-host .stk-bars{display:flex;flex-direction:column;gap:8px;margin-bottom:8px}
    #holeai-extension-host .stk-bar{display:grid;grid-template-columns:120px 1fr 80px;align-items:center;gap:10px;font-size:12px}
    #holeai-extension-host .stk-bar i{display:block;height:8px;border-radius:4px;background:linear-gradient(90deg,#f59e0b,#ec4899);min-width:2px}
    #holeai-extension-host .stk-bar b{text-align:right}
    #holeai-extension-host .stk-tier{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid var(--border)}
    #holeai-extension-host .stk-tier>div{display:flex;flex-direction:column;gap:2px}
    #holeai-extension-host .stk-inline{display:inline-flex;gap:6px;align-items:center}
    #holeai-extension-host .stk-inline input{width:90px}
    #holeai-extension-host .stk-inline button{padding:4px 9px;font-size:11px}
    #holeai-extension-host .stk-status-active{color:var(--good)}
    #holeai-extension-host .stk-status-canceled,#holeai-extension-host .stk-status-past_due{color:var(--danger)}
    @media(max-width:1100px){#holeai-extension-host .stk-cols{grid-template-columns:1fr}#holeai-extension-host .stk-side{width:290px}#holeai-extension-host .stk-chatlist{width:240px}}
  `}</style>;
}
