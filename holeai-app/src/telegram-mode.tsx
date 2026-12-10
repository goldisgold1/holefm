// Telegram Mode (owner 2026-10-13: "include telegram as a dashboard, a mode as well"): her Telegram account's pages in the
// dashboard's Management group, like a Stacked page's: Messages, Vault (her DropFans items and which the AI may sell), Mass
// Messages and Telegram Settings.
import React,{useCallback,useEffect,useState} from 'react';
import {Send,Images,Megaphone,Settings2,RefreshCw,Sparkles} from 'lucide-react';
import {api,setTgPage,dropTgPage} from './api.ts';
import {TelegramWorkspace,MassComposer} from './telegram-workspace.tsx';
import {TelegramConnection} from './telegram-connection.tsx';
import {ManageStyles} from './manage-ui.tsx';
import {StackedStyles} from './stacked-workspace.tsx';
import {ComposerStyles} from './composer.tsx';
import {InboxStyles} from './inbox-ui.tsx';

export type TelegramView='messages'|'vault'|'mass'|'settings';
const TITLES:Record<TelegramView,[string,string]>={
  messages:['Messages','Her Telegram chats. The AI answers them; PPVs go out as Stacked links or DropFans drops with a blurred preview.'],
  vault:['Vault','Her DropFans items. The AI sells the ones switched on, at her ladder prices.'],
  mass:['Mass Messages','One message, media or PPV to all her Telegram chats.'],
  settings:['Telegram Settings','Her account, the bot, live sending and selling.'],
};
const ICON:Record<TelegramView,React.ReactNode>={messages:<Send size={20}/>,vault:<Images size={20}/>,mass:<Megaphone size={20}/>,settings:<Settings2 size={20}/>};

export function TelegramMode({view,fanId,creatorId,onError}:{view:TelegramView;fanId?:string;creatorId?:string;onError:(s:string)=>void}){
  // tg-accounts-1111: every Telegram request of this screen is for THIS model's page (set before the children load).
  setTgPage(creatorId);useEffect(()=>()=>dropTgPage(creatorId),[creatorId]);
  const [title,sub]=TITLES[view];
  return <div className="stk hc tgm mg">
    <StackedStyles/><InboxStyles/><ManageStyles/><ComposerStyles/><style>{CSS}</style>
    <header className="stk-head"><span className="stk-head-ic tgm-ic" aria-hidden="true">{ICON[view]}</span><div className="stk-head-text"><h1>{title}</h1><p className="muted">{sub}</p></div></header>
    {view==='messages'?<TelegramWorkspace onError={onError} fanId={fanId}/>:view==='vault'?<Vault onError={onError}/>:view==='mass'?<Mass onError={onError}/>:<div className="stk-main stk-pad"><TelegramConnection/></div>}
  </div>;
}

interface Item {id:string;name:string;type:'photo'|'video';thumb?:string;videoUrl?:string;heat?:number;description?:string;approved?:boolean}
const HEAT=['','Soft','Spicy','Explicit'];
function Vault({onError}:{onError:(s:string)=>void}){
  const [items,setItems]=useState<Item[]>(),[filter,setFilter]=useState<'all'|'on'|'off'|'undescribed'>('all'),[busy,setBusy]=useState(''),[preview,setPreview]=useState<Item|null>(null);
  const load=useCallback(async()=>{try{setItems(await api<Item[]>('/api/telegram/chats/vault-full'));}catch(e){onError((e as Error).message);}},[onError]);
  useEffect(()=>{if(!preview)return;const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')setPreview(null);};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey);},[preview]);
  useEffect(()=>{void load();},[load]);
  const act=async(key:string,fn:()=>Promise<unknown>)=>{setBusy(key);try{await fn();await load();}catch(e){onError((e as Error).message);}finally{setBusy('');}};
  const shown=(items??[]).filter(i=>filter==='all'||(filter==='on'?i.approved:filter==='off'?!i.approved:!i.description));
  const on=(items??[]).filter(i=>i.approved).length;
  return <div className="stk-main stk-pad">
    <div className="stk-toolbar">
      <div className="stk-tabs">{([['all','All'],['on','AI can sell'],['off','Off'],['undescribed','Not described']] as const).map(([k,l])=><button key={k} className={filter===k?'active':''} onClick={()=>setFilter(k)}>{l}</button>)}</div>
      <span className="tgm-sp"/><span className="muted">{on} of {items?.length??0} on for the AI</span>
      <button disabled={!!busy} onClick={()=>void act('sync',()=>api('/api/telegram/vault-sync','POST',{}))}><RefreshCw size={14}/>{busy==='sync'?'Syncing…':'Sync from DropFans'}</button>
      <button className="primary" disabled={!!busy||!items?.length} onClick={()=>void act('all',()=>api('/api/telegram/vault/approve','POST',{ids:(items??[]).filter(i=>i.description).map(i=>i.id),approved:true}))}><Sparkles size={14}/>Let the AI sell every described item</button>
    </div>
    {!items?<p className="muted">Loading…</p>:shown.length?<div className="tgm-grid">{shown.map(i=><div key={i.id} className={`tgm-item${i.approved?' on':''}`}>
      <div className="tgm-thumb" role="button" tabIndex={0} title={i.type==='video'?'Click to play video':'Click to preview photo'} onClick={()=>setPreview(i)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' ')setPreview(i);}}>{i.thumb?<img src={i.thumb} alt="" loading="lazy"/>:<span>{i.type}</span>}{i.type==='video'&&<em>Video</em>}{i.type==='video'&&i.videoUrl&&<span className="tgm-play" aria-hidden="true">▶</span>}{i.heat?<i className={`h${i.heat}`}>{HEAT[i.heat]}</i>:null}</div>
      <p title={i.description}>{i.description||<span className="muted">Not described yet: the AI cannot caption it</span>}</p>
      <label className="tgm-switch"><input type="checkbox" checked={!!i.approved} disabled={!!busy||!i.description} onChange={e=>void act(i.id,()=>api('/api/telegram/vault/approve','POST',{ids:[i.id],approved:e.target.checked}))}/><span>AI can sell it</span></label>
    </div>)}</div>:<div className="stk-empty"><b>Nothing here</b><span>{filter==='all'?'Sync her DropFans vault to bring her items in.':'No items match this filter.'}</span></div>}
    {preview&&<div className="tgm-lightbox" role="dialog" aria-modal="true" onMouseDown={e=>{if(e.target===e.currentTarget)setPreview(null);}}>
      <div className="tgm-lightbox-box">
        <header><b>{preview.name||(preview.type==='video'?'Video preview':'Photo preview')}</b><button type="button" onClick={()=>setPreview(null)} aria-label="Close">×</button></header>
        <div className="tgm-lightbox-body">
          {preview.type==='video'&&preview.videoUrl
            ?<video src={preview.videoUrl} poster={preview.thumb} controls autoPlay playsInline/>
            :preview.thumb?<img src={preview.thumb} alt=""/>:<p className="muted">No preview available</p>}
          {preview.description&&<p className="tgm-lightbox-desc">{preview.description}</p>}
        </div>
      </div>
    </div>}
  </div>;
}

function Mass({onError}:{onError:(s:string)=>void}){
  const [chats,setChats]=useState<number>(),[live,setLive]=useState<boolean>(),[sent,setSent]=useState('');
  useEffect(()=>{void Promise.all([api<unknown[]>('/api/telegram/chats'),api<{liveSend:boolean}>('/api/telegram/status')]).then(([c,s])=>{setChats(c.length);setLive(s.liveSend);}).catch(e=>onError((e as Error).message));},[onError]);
  return <div className="stk-main stk-pad">
    {sent&&<p className="stk-notice" role="status">{sent}</p>}
    {chats===undefined?<p className="muted">Loading…</p>:<div className="tgm-mass-card"><MassComposer count={chats} live={live} onSent={()=>setSent(`Sent to ${chats} chat${chats===1?'':'s'}${live?'':' (Live sending is off: logged only)'}.`)} onError={onError}/></div>}
  </div>;
}

const CSS=`
#holeai-extension-host .tgm-ic{background:linear-gradient(135deg,#2aabee,#1c8adb);color:#fff}
#holeai-extension-host .tgm-sp{flex:1}
#holeai-extension-host .tgm-mass-card{max-width:680px;border-radius:16px;background:var(--card);box-shadow:inset 0 0 0 1px rgb(var(--border-rgb)/.9)}
#holeai-extension-host .tgm-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}
#holeai-extension-host .tgm-item{display:flex;flex-direction:column;gap:8px;padding:10px;border:1px solid rgb(var(--border-rgb) / .8);border-radius:14px;background:var(--card)}
#holeai-extension-host .tgm-item.on{border-color:color-mix(in srgb,var(--good) 55%,var(--border))}
#holeai-extension-host .tgm-thumb{position:relative;aspect-ratio:4/5;border-radius:10px;overflow:hidden;background:rgb(var(--muted-rgb));display:grid;place-items:center;color:var(--muted);font-size:12px;cursor:pointer}
#holeai-extension-host .tgm-play{position:absolute;inset:0;margin:auto;width:44px;height:44px;border-radius:50%;background:rgb(0 0 0 / .68);color:#fff;border:1.5px solid rgb(255 255 255 / .5);display:grid;place-items:center;font-size:16px;padding-left:3px;transition:transform .12s}
#holeai-extension-host .tgm-thumb:hover .tgm-play{transform:scale(1.08);background:rgb(0 0 0 / .85)}
#holeai-extension-host .tgm-lightbox{position:fixed;inset:0;z-index:9999;background:rgb(0 0 0 / .72);display:grid;place-items:center;padding:16px}
#holeai-extension-host .tgm-lightbox-box{width:min(460px,92vw);max-height:92vh;background:#111318;color:#f8fafc;border-radius:14px;overflow:hidden;box-shadow:0 24px 60px rgb(0 0 0 / .6);display:flex;flex-direction:column}
#holeai-extension-host .tgm-lightbox-box header{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 14px;border-bottom:1px solid rgb(255 255 255 / .12)}
#holeai-extension-host .tgm-lightbox-box header b{font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#holeai-extension-host .tgm-lightbox-box header button{width:28px;height:28px;border:0;border-radius:999px;background:rgb(255 255 255 / .14);color:#fff;font-size:16px;font-weight:700;cursor:pointer;display:grid;place-items:center;flex-shrink:0}
#holeai-extension-host .tgm-lightbox-body{padding:12px;display:flex;flex-direction:column;align-items:center;gap:8px;overflow:auto}
#holeai-extension-host .tgm-lightbox-body :is(video,img){width:100%;max-width:420px;max-height:68vh;border-radius:10px;background:#000;object-fit:contain;display:block}
#holeai-extension-host .tgm-lightbox-desc{margin:0;font-size:12px;line-height:1.45;color:rgb(248 250 252 / .8);max-width:420px}
#holeai-extension-host .tgm-thumb img{width:100%;height:100%;object-fit:cover}
#holeai-extension-host .tgm-thumb em,#holeai-extension-host .tgm-thumb i{position:absolute;top:8px;font-style:normal;font-size:11px;font-weight:600;padding:2px 8px;border-radius:999px;background:rgb(0 0 0 / .6);color:#fff}
#holeai-extension-host .tgm-thumb em{left:8px}#holeai-extension-host .tgm-thumb i{right:8px}
#holeai-extension-host .tgm-thumb i.h3{background:color-mix(in srgb,var(--danger) 80%,#000)}#holeai-extension-host .tgm-thumb i.h2{background:color-mix(in srgb,var(--warn) 80%,#000)}
#holeai-extension-host .tgm-item p{margin:0;font-size:12.5px;line-height:1.4;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;min-height:52px}
#holeai-extension-host .tgm-switch{display:flex;align-items:center;gap:8px;margin:0;font-size:12.5px;color:var(--text);cursor:pointer}
#holeai-extension-host .tgm-switch input{width:auto;margin:0;accent-color:var(--good)}
`;
