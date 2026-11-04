// The inbox layout every channel shares (owner 2026-10-13: "replicate how Fanvue's UI looks, not their theme"): the chat list
// (search, sort, filters, a spend badge on each avatar, his stage), the open chat, and the Tools panel on the right as a stack
// of cards (Spending behavior, Subscription, Nickname, Notes, Chat summary; and the AI). Stacked and Telegram fill it with
// their own data; the look is the dashboard's.
import React,{useEffect,useState} from 'react';
import {Search,Sparkles,X} from 'lucide-react';
import {api} from './api.ts';
import {Avatar} from './chat-ui.tsx';

export type ChatSort='recent'|'spend'|'unread';
const ago=(at?:number|string)=>{if(!at)return '';const s=(Date.now()-new Date(at).getTime())/1000;return s<60?'now':s<3600?`${Math.floor(s/60)}m`:s<86400?`${Math.floor(s/3600)}h`:`${Math.floor(s/86400)}d`;};
export const short$=(n?:number)=>!n?'':n>=1000?`$${(n/1000).toFixed(n>=10000?0:1)}k`:`$${Math.round(n)}`;

/** One chat in the list: his avatar with what he spent on it, name and time, the last line, his stage and the AI's state. */
export function ChatRow({name,at,last,spent,stage,ai,unread,online,active,onClick}:{name:string;at?:number|string;last:string;spent?:number;stage?:string;
  ai?:'on'|'paused'|'takeover'|'off';unread?:number|boolean;online?:boolean;active:boolean;onClick:()=>void}){
  return <button type="button" className={`ix-row${active?' active':''}${unread?' unread':''}`} onClick={onClick}>
    <span className="ix-av"><Avatar name={name} online={online} size={40}/>{spent?<em>{short$(spent)}</em>:null}</span>
    <span className="ix-row-main">
      <span className="ix-row-top"><b>{name}</b><small>{ago(at)}</small></span>
      <span className="ix-row-last">{last||'No messages yet'}</span>
      <span className="ix-row-tags">{stage&&<i className="ix-stage">{stage}</i>}{ai&&ai!=='off'&&<i className={`ix-ai ${ai}`}>{ai==='on'?'AI':ai==='paused'?'AI paused':'You'}</i>}{typeof unread==='number'&&unread>0?<i className="ix-unread">{unread}</i>:unread===true?<i className="ix-dotnew" aria-label="Needs a reply"/>:null}</span>
    </span>
  </button>;
}

/** The chat list's head: search, then the filter tabs and sort. */
export function ListHead({search,setSearch,filters,filter,setFilter,sort,setSort,extra}:{search:string;setSearch:(s:string)=>void;filters:[string,string][];filter:string;setFilter:(f:string)=>void;
  sort:ChatSort;setSort:(s:ChatSort)=>void;extra?:React.ReactNode}){
  return <div className="ix-list-head">
    <div className="ix-search-row"><input type="search" aria-label="Search chats" placeholder="Search fans" value={search} onChange={e=>setSearch(e.target.value)}/>{extra}</div>
    <div className="ix-filter-row">
      <div className="ix-seg" role="tablist">{filters.map(([k,l])=><button key={k} role="tab" aria-selected={filter===k} className={filter===k?'on':''} onClick={()=>setFilter(k)}>{l}</button>)}</div>
      <select aria-label="Sort chats" value={sort} onChange={e=>setSort(e.target.value as ChatSort)}><option value="recent">Recent</option><option value="spend">Top spenders</option><option value="unread">Needs reply</option></select>
    </div>
  </div>;
}

/** The Tools panel beside a chat (Fanvue's right panel): "Tools", its tabs, and a stack of cards. */
export function ToolsPanel({name,tabs,tab,setTab,onClose,children}:{name:string;tabs:[string,string][];tab:string;setTab:(t:string)=>void;onClose:()=>void;children:React.ReactNode}){
  return <aside className="ix-tools" aria-label={`Tools for ${name}`}>
    <div className="ix-tools-head"><b>Tools</b><span className="ix-sp"/><button type="button" className="ix-icon" aria-label="Close the panel" onClick={onClose}><X size={15}/></button></div>
    <div className="ix-tabs" role="tablist">{tabs.map(([k,l])=><button key={k} role="tab" aria-selected={tab===k} className={tab===k?'on':''} onClick={()=>setTab(k)}>{l}</button>)}</div>
    <div className="ix-tools-body">{children}</div>
  </aside>;
}
/** One card in the Tools panel (Spending behavior, Subscription, Nickname, Notes, Chat summary). */
export function Section({title,aside,children,tone}:{title:string;aside?:React.ReactNode;children:React.ReactNode;tone?:string}){
  return <section className={`ix-card${tone?` ${tone}`:''}`}><div className="ix-card-head"><h4>{title}</h4>{aside}</div>{children}</section>;
}
export function Tile({label,value,sub,tone}:{label:string;value:React.ReactNode;sub?:React.ReactNode;tone?:string}){
  return <div className={`ix-tile${tone?` ${tone}`:''}`}><span>{label}</span><b>{value}</b>{sub&&<small>{sub}</small>}</div>;
}
/** A label and its value on one line (with a small line under the value, like "$12 avg"). */
export function Row({label,value,sub,badge}:{label:string;value:React.ReactNode;sub?:React.ReactNode;badge?:boolean}){
  return <div className="ix-line"><span>{label}</span><span className="ix-line-val">{badge?<i className="ix-badge">{value}</i>:<b>{value}</b>}{sub&&<small>{sub}</small>}</span></div>;
}
/** The AI for this fan as one switch in the chat header: on, or off (paused); a chat a person took over shows that, and switching
 *  it on hands it back to the AI. */
export function AiToggle({state,busy,onChange}:{state:'on'|'paused'|'takeover'|'off';busy?:boolean;onChange:(on:boolean)=>void}){
  const on=state==='on',label={on:'AI on',paused:'AI paused',takeover:'You took over',off:'AI off'}[state];
  return <button type="button" role="switch" aria-checked={on} disabled={busy} className={`ix-toggle ${state}`} title={on?'Turn the AI off for this fan':state==='takeover'?'Hand this chat back to the AI':'Turn the AI on for this fan'} onClick={()=>onChange(!on)}>
    <i aria-hidden="true"><b/></i><span>{label}</span></button>;
}
/** The AI's state with him and its controls, as one card. */
export function AiCard({state,line,children}:{state:'on'|'paused'|'takeover'|'off';line:string;children?:React.ReactNode}){
  const label={on:'AI is chatting',paused:'AI paused',takeover:'You took over',off:'AI is off for him'}[state];
  return <div className={`ix-aicard ${state}`}><div className="ix-aicard-line"><i/><b>{label}</b></div><p>{line}</p>{children&&<div className="ix-aicard-actions">{children}</div>}</div>;
}
/** Nickname: what the team calls him (the AI uses it too); Edit opens the field. */
export function NicknameCard({value,onSave}:{value?:string;onSave:(v:string)=>Promise<unknown>}){
  const [edit,setEdit]=useState(false),[draft,setDraft]=useState(value??''),[busy,setBusy]=useState(false);
  useEffect(()=>{setDraft(value??'');},[value]);
  const save=async()=>{setBusy(true);try{await onSave(draft.trim());setEdit(false);}catch{/* the caller reports it */}finally{setBusy(false);}};
  return <Section title="Nickname" aside={!edit&&<button type="button" className="ix-textbtn" onClick={()=>setEdit(true)}>Edit</button>}>
    {edit?<div className="ix-inline"><input autoFocus maxLength={60} value={draft} placeholder="e.g. Big Mike" onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter')void save();if(e.key==='Escape')setEdit(false);}}/><button type="button" className="primary" disabled={busy} onClick={()=>void save()}>Save</button></div>
      :<div className={`ix-field${value?'':' empty'}`}>{value||'No nickname'}</div>}
  </Section>;
}
export type AiNoteItem={label:string;value:string};
/** Notes: the team's note (the AI reads it; he never sees it) and what the AI noted about him, with a search. */
export function NotesCard({note,onSave,ai,aiSummary}:{note:string;onSave:(v:string)=>Promise<unknown>;ai:AiNoteItem[];aiSummary?:string}){
  const [tab,setTab]=useState<'all'|'manual'|'ai'>('all'),[q,setQ]=useState(''),[draft,setDraft]=useState(note),[state,setState]=useState<''|'saving'|'saved'>('');
  useEffect(()=>{setDraft(note);},[note]);
  const match=(t:string)=>!q||t.toLowerCase().includes(q.toLowerCase());
  const facts=ai.filter(f=>match(`${f.label} ${f.value}`));
  const save=async()=>{setState('saving');try{await onSave(draft);setState('saved');}catch{setState('');}};
  return <Section title="Notes">
    <div className="ix-chips">{([['all','All'],['manual','Team'],['ai','AI']] as const).map(([k,l])=><button key={k} type="button" className={tab===k?'on':''} onClick={()=>setTab(k)}>{l}{k==='ai'&&ai.length?<em>{ai.length}</em>:null}</button>)}</div>
    <label className="ix-search"><Search size={13}/><input type="search" placeholder="Search notes…" value={q} onChange={e=>setQ(e.target.value)}/></label>
    {tab!=='ai'&&<div className="ix-note"><textarea rows={3} maxLength={1000} placeholder="Type notes about this fan… (the AI reads them; he never sees them)" value={draft} onChange={e=>{setDraft(e.target.value);setState('');}}/>
      {draft!==note||state?<div className="ix-note-foot"><span>{state==='saved'?'Saved':state==='saving'?'Saving…':'Not saved yet'}</span><span className="ix-sp"/>{draft!==note&&<button type="button" className="primary" disabled={state==='saving'} onClick={()=>void save()}>Save note</button>}</div>:null}</div>}
    {tab!=='manual'&&<>{aiSummary&&match(aiSummary)&&<p className="ix-ai-sum"><Sparkles size={12}/>{aiSummary}</p>}
      {facts.length?<div className="ix-facts">{facts.map((f,i)=><div key={i} className="ix-fact"><span>{f.label}</span><b>{f.value}</b></div>)}</div>
        :tab==='ai'&&!aiSummary?<p className="ix-none">No AI notes yet: she notes his job, where he is from, plans and likes as he says them.</p>:null}</>}
  </Section>;
}
/** Chat summary (Fanvue's "Generate summary"): one AI call for the last day, week or the whole chat, kept on the chat. */
export function SummaryCard({conversationId,onError}:{conversationId?:string;onError:(s:string)=>void}){
  const [win,setWin]=useState<'24h'|'7d'|'all'>('24h'),[sum,setSum]=useState<{text:string;points:string[];window:string;at:number}|null>(),[busy,setBusy]=useState(false);
  useEffect(()=>{setSum(undefined);if(!conversationId)return;void api<{summary:any}>(`/api/conversations/${encodeURIComponent(conversationId)}/summary`).then(r=>setSum(r.summary)).catch(()=>setSum(null));},[conversationId]);
  const run=async()=>{if(!conversationId)return;setBusy(true);try{setSum((await api<{summary:any}>(`/api/conversations/${encodeURIComponent(conversationId)}/summary`,'POST',{window:win})).summary);}catch(e){onError((e as Error).message);}finally{setBusy(false);}};
  const label:Record<string,string>={'24h':'Last 24 hours','7d':'Last 7 days',all:'Whole chat'};
  return <Section title="Chat summary">
    <div className="ix-seg full">{(['24h','7d','all'] as const).map(k=><button key={k} type="button" className={win===k?'on':''} onClick={()=>setWin(k)}>{label[k]}</button>)}</div>
    <button type="button" className="ix-dark" disabled={busy||!conversationId} onClick={()=>void run()}><Sparkles size={13}/>{busy?'Summarizing…':'Generate summary'}</button>
    {sum?<div className="ix-summary"><p>{sum.text}</p>{sum.points.length>0&&<ul>{sum.points.map((p,i)=><li key={i}>{p}</li>)}</ul>}<small>{label[sum.window]} · {new Date(sum.at).toLocaleString([],{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})}</small></div>
      :<p className="ix-none">{conversationId?'Generate a summary of your chat history with this fan.':'The AI is not in this chat yet.'}</p>}
  </Section>;
}

export function InboxStyles(){
  return <style>{`
    #holeai-extension-host .ix{--c-selling:#22c55e;--c-pacing:#06b6d4;--c-chat:var(--sec,#6366f1);position:relative;flex:1;display:flex;min-height:0;margin:16px 24px 24px;border-radius:16px;overflow:hidden;background:var(--card);box-shadow:0 0 0 1px rgb(var(--border-rgb)/.9),0 18px 40px -28px rgb(0 0 0/.35)}
    #holeai-extension-host .ix-list{width:320px;flex-shrink:0;display:flex;flex-direction:column;border-right:1px solid rgb(var(--border-rgb)/.7);background:var(--card)}
    #holeai-extension-host .ix-list-head{display:flex;flex-direction:column;gap:8px;padding:12px 12px 10px;border-bottom:1px solid rgb(var(--border-rgb)/.6)}
    #holeai-extension-host .ix-search-row{display:flex;gap:6px;align-items:center}
    #holeai-extension-host .ix-search-row input{flex:1;width:auto!important;height:38px;min-height:0;padding:0 14px;border:0;border-radius:12px;background:rgb(var(--muted-rgb)/.75);box-shadow:none;font-size:13px}
    #holeai-extension-host .ix-search-row input:focus{background:var(--card);box-shadow:inset 0 0 0 1.5px var(--c-chat);outline:none}
    #holeai-extension-host .ix-search-row button{flex:none;height:38px;min-height:0;padding:0 12px;font-size:12px;border-radius:12px}
    #holeai-extension-host .ix-filter-row{display:flex;align-items:center;flex-wrap:wrap;gap:6px;min-width:0}
    #holeai-extension-host .ix-filter-row select{width:auto!important;max-width:128px;flex:none;margin-left:auto;height:30px;min-height:0;padding:0 26px 0 10px;border-radius:999px;font-size:12px}
    #holeai-extension-host .ix-seg{display:inline-flex;padding:3px;border-radius:999px;background:rgb(var(--muted-rgb)/.8)}
    #holeai-extension-host .ix-seg button{min-height:0;height:26px;padding:0 9px;border:0;border-radius:999px;background:transparent;color:var(--muted);font-size:12px;font-weight:500;white-space:nowrap}
    #holeai-extension-host .ix-seg button.on{background:var(--card);color:var(--text);box-shadow:0 1px 2px rgb(0 0 0/.12);font-weight:600}
    #holeai-extension-host .ix-seg.full{display:flex}#holeai-extension-host .ix-seg.full button{flex:1}
    #holeai-extension-host .ix-list-body{flex:1;overflow-y:auto;padding:6px;scrollbar-width:thin}
    #holeai-extension-host .ix-row{position:relative;width:100%;display:flex;align-items:center;gap:11px;min-height:0;padding:10px;border:0;border-radius:12px;background:transparent;text-align:left;justify-content:flex-start;font-weight:400;transition:background .15s}
    #holeai-extension-host .ix-row:hover{background:rgb(var(--muted-rgb)/.5)}
    #holeai-extension-host .ix-row.active{background:color-mix(in srgb,var(--c-chat) 10%,transparent)}
    #holeai-extension-host .ix-row.active::before{content:'';position:absolute;left:0;top:12px;bottom:12px;width:3px;border-radius:3px;background:var(--c-chat)}
    #holeai-extension-host .ix-av{position:relative;flex:none;display:inline-grid}
    #holeai-extension-host .ix-av em{position:absolute;left:50%;bottom:-6px;transform:translateX(-50%);padding:0 5px;border-radius:999px;background:var(--c-selling);color:#05210f;font-style:normal;font-size:9.5px;font-weight:700;line-height:15px;box-shadow:0 0 0 2px var(--card);white-space:nowrap;font-variant-numeric:tabular-nums}
    #holeai-extension-host .ix-row-main{flex:1;min-width:0;display:flex;flex-direction:column;gap:1px}
    #holeai-extension-host .ix-row-top{display:flex;align-items:center;justify-content:space-between;gap:6px}
    #holeai-extension-host .ix-row-top b{font-size:13.5px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .ix-row-top small{flex:none;font-size:11px;color:var(--faint)}
    #holeai-extension-host .ix-row-last{font-size:12.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .ix-row.unread .ix-row-last{color:var(--text);font-weight:500}
    #holeai-extension-host .ix-row-tags{display:flex;align-items:center;gap:4px;margin-top:3px;min-height:16px}
    #holeai-extension-host .ix-row-tags i{font-style:normal;font-size:10.5px;font-weight:600;line-height:16px;padding:0 6px;border-radius:999px;white-space:nowrap}
    #holeai-extension-host .ix-stage{background:color-mix(in srgb,var(--c-pacing) 13%,transparent);color:color-mix(in oklab,var(--c-pacing) 70%,var(--text))}
    #holeai-extension-host .ix-ai.on{background:color-mix(in srgb,var(--c-chat) 13%,transparent);color:color-mix(in oklab,var(--c-chat) 75%,var(--text))}
    #holeai-extension-host .ix-ai.paused,#holeai-extension-host .ix-ai.takeover{background:color-mix(in srgb,var(--warn) 15%,transparent);color:var(--warn)}
    #holeai-extension-host .ix-unread{margin-left:auto;background:var(--c-chat);color:#fff}
    #holeai-extension-host .ix-dotnew{margin-left:auto;width:8px;height:8px;padding:0!important;border-radius:50%;background:var(--c-chat)}
    #holeai-extension-host .ix-empty{display:flex;flex-direction:column;align-items:center;gap:6px;padding:40px 16px;text-align:center;color:var(--muted);font-size:12.5px}
    #holeai-extension-host .ix-empty b{color:var(--text);font-size:14px}
    #holeai-extension-host .ix-thread{position:relative;flex:1;min-width:0;display:flex;flex-direction:column;background:var(--card)}
    #holeai-extension-host .ix-thread.empty{align-items:center;justify-content:center;background:rgb(var(--muted-rgb)/.22)}
    #holeai-extension-host .ix-head{display:flex;align-items:center;gap:10px;min-height:62px;padding:8px 14px 8px 16px;border-bottom:1px solid rgb(var(--border-rgb)/.7)}
    #holeai-extension-host .ix-who{display:flex;flex-direction:column;min-width:0}
    #holeai-extension-host .ix-who b{font-size:14.5px;font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .ix-who small{font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .ix-sp{flex:1}
    #holeai-extension-host .ix-head-actions{display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end}
    #holeai-extension-host .ix-head-actions>button{min-height:30px;padding:4px 12px;font-size:12px;white-space:nowrap;border-radius:999px}
    #holeai-extension-host .ix-head-actions>button.on{background:var(--text);color:var(--card);border-color:transparent}
    #holeai-extension-host .ix-state{display:inline-flex;align-items:center;gap:6px;height:28px;padding:0 10px;border-radius:999px;font-size:12px;font-weight:600;background:rgb(var(--muted-rgb)/.9);color:var(--muted);white-space:nowrap}
    #holeai-extension-host .ix-state i{width:7px;height:7px;border-radius:50%;background:currentColor}
    #holeai-extension-host .ix-state.on{background:color-mix(in srgb,var(--good) 14%,transparent);color:var(--good)}
    #holeai-extension-host .ix-state.on i{box-shadow:0 0 0 3px color-mix(in srgb,var(--good) 25%,transparent);animation:ixLive 2s ease-in-out infinite}
    @keyframes ixLive{50%{box-shadow:0 0 0 5px color-mix(in srgb,var(--good) 0%,transparent)}}
    #holeai-extension-host .ix-state.paused,#holeai-extension-host .ix-state.takeover{background:color-mix(in srgb,var(--warn) 15%,transparent);color:var(--warn)}
    #holeai-extension-host .ix-toggle{display:inline-flex;align-items:center;gap:8px;height:32px;min-height:0;padding:0 12px 0 5px;border:0;border-radius:999px;background:rgb(var(--muted-rgb));color:var(--muted);font-size:12.5px;font-weight:650;white-space:nowrap;cursor:pointer}
    #holeai-extension-host .ix-toggle i{position:relative;flex:none;width:36px;height:22px;border-radius:999px;background:rgb(var(--border-rgb));transition:background .2s}
    #holeai-extension-host .ix-toggle b{position:absolute;top:3px;left:3px;width:16px;height:16px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgb(0 0 0/.3);transition:transform .2s cubic-bezier(.22,1,.36,1)}
    #holeai-extension-host .ix-toggle.on{background:color-mix(in srgb,var(--good) 14%,transparent);color:var(--good)}
    #holeai-extension-host .ix-toggle.on i{background:var(--good)}#holeai-extension-host .ix-toggle.on b{transform:translateX(14px)}
    #holeai-extension-host .ix-toggle:is(.paused,.takeover){background:color-mix(in srgb,var(--warn) 14%,transparent);color:var(--warn)}
    #holeai-extension-host .ix-toggle:disabled{opacity:.55;cursor:default}
    #holeai-extension-host .ix-back{display:none}
    #holeai-extension-host .ix-icon{display:grid;place-items:center;width:32px;height:32px;min-height:0;padding:0;border:0;border-radius:50%;background:transparent;color:var(--muted)}
    #holeai-extension-host .ix-icon:hover{background:rgb(var(--muted-rgb)/.9);color:var(--text)}
    #holeai-extension-host .ix-tools{width:340px;flex-shrink:0;display:flex;flex-direction:column;min-height:0;border-left:1px solid rgb(var(--border-rgb)/.7);background:color-mix(in srgb,rgb(var(--muted-rgb)) 30%,var(--card))}
    #holeai-extension-host .ix-tools-head{display:flex;align-items:center;gap:10px;padding:14px 14px 4px}
    #holeai-extension-host .ix-tools-head b{font-size:16px;font-weight:700}
    #holeai-extension-host .ix-tabs{display:flex;margin:0 14px;border-bottom:1px solid rgb(var(--border-rgb)/.8)}
    #holeai-extension-host .ix-tabs button{flex:1;min-height:0;height:38px;padding:0 8px;border:0;border-radius:0;background:transparent;color:var(--muted);font-size:13px;font-weight:500;box-shadow:none}
    #holeai-extension-host .ix-tabs button.on{color:var(--text);font-weight:650;box-shadow:inset 0 -2px 0 var(--text)}
    #holeai-extension-host .ix-tools-body{flex:1;overflow-y:auto;display:flex;flex-direction:column;gap:10px;padding:12px 12px 18px;scrollbar-width:thin}
    #holeai-extension-host .ix-card{display:flex;flex-direction:column;gap:10px;padding:13px 14px;border-radius:14px;background:var(--card);box-shadow:inset 0 0 0 1px rgb(var(--border-rgb)/.9)}
    #holeai-extension-host .ix-card-head{display:flex;align-items:center;justify-content:space-between;gap:8px}
    #holeai-extension-host .ix-card h4{margin:0;font-size:14.5px;font-weight:650;letter-spacing:-.005em;color:var(--text)}
    #holeai-extension-host .ix-textbtn{min-height:0;padding:0;border:0;background:none;color:var(--text);font-size:12.5px;font-weight:600;text-decoration:underline;text-underline-offset:3px}
    #holeai-extension-host .ix-tiles{display:grid;grid-template-columns:1fr 1fr;gap:8px}
    #holeai-extension-host .ix-tile{display:flex;flex-direction:column;gap:1px;padding:10px 12px;border-radius:12px;background:var(--card);box-shadow:inset 0 0 0 1px rgb(var(--border-rgb))}
    #holeai-extension-host .ix-tile span{font-size:11px;color:var(--muted)}
    #holeai-extension-host .ix-tile b{font-size:18px;font-weight:700;font-variant-numeric:tabular-nums;letter-spacing:-.01em}
    #holeai-extension-host .ix-tile small{font-size:11px;color:var(--faint)}
    #holeai-extension-host .ix-tile.selling{background:color-mix(in srgb,var(--c-selling) 8%,var(--card));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c-selling) 30%,transparent)}
    #holeai-extension-host .ix-tile.selling b{color:color-mix(in oklab,var(--c-selling) 70%,var(--text))}
    #holeai-extension-host .ix-line{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;font-size:12.5px}
    #holeai-extension-host .ix-line>span:first-child{color:var(--muted);padding-top:1px}
    #holeai-extension-host .ix-line-val{display:flex;flex-direction:column;align-items:flex-end;text-align:right;min-width:0}
    #holeai-extension-host .ix-line-val b{font-weight:600;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
    #holeai-extension-host .ix-line-val small{font-size:11px;color:var(--faint)}
    #holeai-extension-host .ix-badge{font-style:normal;font-size:11px;font-weight:600;padding:1px 8px;border-radius:999px;background:rgb(var(--muted-rgb));color:var(--text)}
    #holeai-extension-host .ix-field{padding:8px 12px;border-radius:10px;background:rgb(var(--muted-rgb)/.8);font-size:13px}
    #holeai-extension-host .ix-field.empty{color:var(--faint)}
    #holeai-extension-host .ix-chips{display:flex;gap:6px;flex-wrap:wrap}
    #holeai-extension-host .ix-chips button{display:inline-flex;align-items:center;gap:5px;min-height:0;height:28px;padding:0 12px;border:0;border-radius:999px;background:rgb(var(--muted-rgb));color:var(--text);font-size:12px;font-weight:600}
    #holeai-extension-host .ix-chips button.on{background:var(--text);color:var(--card)}
    #holeai-extension-host .ix-chips em{font-style:normal;font-size:10.5px;opacity:.7}
    #holeai-extension-host .ix-search{display:flex;align-items:center;gap:6px;height:32px;margin:0;padding:0 10px;border-radius:10px;box-shadow:inset 0 0 0 1px rgb(var(--border-rgb));color:var(--muted)}
    #holeai-extension-host .ix-search input{flex:1;width:auto;min-height:0;height:28px;padding:0;border:0;background:transparent;box-shadow:none;font-size:12.5px}
    #holeai-extension-host .ix-note textarea{width:100%;min-height:76px;padding:9px 11px;border:0;border-radius:10px;background:rgb(var(--muted-rgb)/.6);box-shadow:inset 0 0 0 1px rgb(var(--border-rgb)/.7);font-size:12.5px;line-height:1.45;resize:vertical}
    #holeai-extension-host .ix-note textarea:focus{background:var(--card);box-shadow:inset 0 0 0 1.5px var(--c-chat);outline:none}
    #holeai-extension-host .ix-note-foot{display:flex;align-items:center;gap:8px;margin-top:6px;font-size:12px;color:var(--muted)}
    #holeai-extension-host .ix-note-foot button{min-height:30px;padding:4px 14px;font-size:12px;border-radius:999px}
    #holeai-extension-host .ix-ai-sum{display:flex;gap:6px;margin:0;padding:9px 11px;border-radius:10px;background:color-mix(in srgb,var(--c-chat) 8%,var(--card));font-size:12.5px;line-height:1.45}
    #holeai-extension-host .ix-ai-sum svg{flex:none;margin-top:3px;color:var(--c-chat)}
    #holeai-extension-host .ix-facts{display:flex;flex-direction:column;gap:6px}
    #holeai-extension-host .ix-fact{display:flex;justify-content:space-between;gap:10px;padding:7px 10px;border-radius:9px;background:rgb(var(--muted-rgb)/.55);font-size:12.5px}
    #holeai-extension-host .ix-fact span{color:var(--muted)}#holeai-extension-host .ix-fact b{font-weight:600;text-align:right}
    #holeai-extension-host .ix-none{margin:0;padding:10px 4px;text-align:center;font-size:12px;color:var(--muted)}
    #holeai-extension-host .ix-dark{display:inline-flex;align-items:center;justify-content:center;gap:6px;width:100%;min-height:0;height:36px;border:0;border-radius:999px;background:var(--text);color:var(--card);font-size:13px;font-weight:650}
    #holeai-extension-host .ix-dark:disabled{opacity:.45}
    #holeai-extension-host .ix-summary{display:flex;flex-direction:column;gap:6px;padding:10px 12px;border-radius:10px;background:rgb(var(--muted-rgb)/.55);font-size:12.5px;line-height:1.5}
    #holeai-extension-host .ix-summary p{margin:0}#holeai-extension-host .ix-summary ul{margin:0;padding-left:18px}#holeai-extension-host .ix-summary small{color:var(--faint);font-size:11px}
    #holeai-extension-host .ix-kv{display:grid;grid-template-columns:auto 1fr;gap:7px 12px;margin:0;font-size:12.5px}
    #holeai-extension-host .ix-kv dt{color:var(--muted)}#holeai-extension-host .ix-kv dd{margin:0;text-align:right;overflow-wrap:anywhere}
    #holeai-extension-host .ix-bar{height:6px;border-radius:3px;background:rgb(var(--muted-rgb));overflow:hidden}
    #holeai-extension-host .ix-bar i{display:block;height:100%;border-radius:3px;background:var(--c-selling)}
    #holeai-extension-host .ix-aicard{display:flex;flex-direction:column;gap:6px;padding:13px 14px;border-radius:14px;background:var(--card);box-shadow:inset 0 0 0 1px rgb(var(--border-rgb)/.9)}
    #holeai-extension-host .ix-aicard-line{display:flex;align-items:center;gap:8px;font-size:13.5px}
    #holeai-extension-host .ix-aicard-line i{width:9px;height:9px;border-radius:50%;background:var(--muted)}
    #holeai-extension-host .ix-aicard.on .ix-aicard-line i{background:var(--good);box-shadow:0 0 0 3px color-mix(in srgb,var(--good) 22%,transparent)}
    #holeai-extension-host .ix-aicard.paused .ix-aicard-line i,#holeai-extension-host .ix-aicard.takeover .ix-aicard-line i{background:var(--warn)}
    #holeai-extension-host .ix-aicard p{margin:0;font-size:12px;color:var(--muted);line-height:1.45}
    #holeai-extension-host .ix-aicard-actions{display:flex;flex-wrap:wrap;gap:6px}
    #holeai-extension-host .ix-aicard-actions button{min-height:30px;padding:4px 12px;font-size:12px;border-radius:999px}
    #holeai-extension-host .ix-inline{display:flex;gap:6px}#holeai-extension-host .ix-inline input{flex:1;width:auto;height:34px;min-height:0;font-size:12.5px;border-radius:10px}#holeai-extension-host .ix-inline button{min-height:34px;padding:0 14px;font-size:12px;border-radius:999px}
    #holeai-extension-host .ix-buy{display:flex;flex-direction:column;gap:3px;padding:9px 11px;border-radius:10px;background:rgb(var(--muted-rgb)/.5)}
    #holeai-extension-host .ix-buy.waiting{box-shadow:inset 3px 0 0 #eab308}
    #holeai-extension-host .ix-buy-top{display:flex;justify-content:space-between;gap:8px;font-size:12.5px}
    #holeai-extension-host .ix-buy small{font-size:11px;color:var(--muted)}
    #holeai-extension-host .ix-buy-items{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}
    #holeai-extension-host .ix-buy-thumb{position:relative;width:52px;height:64px;min-height:0;padding:0;border:0;border-radius:8px;overflow:hidden;background:rgb(var(--muted-rgb)/.7);cursor:zoom-in}
    #holeai-extension-host .ix-buy-thumb img{width:100%;height:100%;object-fit:cover;display:block}
    #holeai-extension-host .ix-buy-thumb i{position:absolute;right:4px;bottom:3px;font-style:normal;font-size:9px;color:#fff;text-shadow:0 1px 2px #000}
    #holeai-extension-host .ix-link{align-self:stretch;min-height:34px;padding:4px 12px;font-size:12.5px;border-radius:999px}
    #holeai-extension-host .ix-ai-foot{display:flex;flex-direction:column;align-items:flex-end;gap:4px;margin-top:2px}
    #holeai-extension-host .ix-sub{margin:0;font-size:11.5px;color:var(--muted)}
    @media(max-width:1400px){#holeai-extension-host .ix-list{width:280px}#holeai-extension-host .ix-tools{width:310px}}
    @media(max-width:1180px){#holeai-extension-host .ix-tools{position:absolute;top:0;right:0;bottom:0;z-index:30;box-shadow:-16px 0 40px -20px rgb(0 0 0/.35)}}
    @media(max-width:760px){
      #holeai-extension-host .ix{margin:0;border-radius:0;box-shadow:none}
      #holeai-extension-host .ix-list{width:100%;border-right:0}
      #holeai-extension-host .ix.has-thread .ix-list{display:none}
      #holeai-extension-host .ix:not(.has-thread) .ix-thread{display:none}
      #holeai-extension-host .ix-back{display:inline-grid}
      /* Like Telegram on a phone: one slim header row; the AI switch without its words, Tools as an icon, AI notes off. */
      #holeai-extension-host .ix-head{flex-wrap:nowrap;min-height:52px;padding:6px 8px;gap:8px}
      #holeai-extension-host .ix-head-actions{flex:none;margin-left:auto;gap:4px;flex-wrap:nowrap}
      #holeai-extension-host .ix-head-actions .fx-switch{display:none}
      #holeai-extension-host .ix-head-actions>button:not(.ix-toggle){font-size:0;gap:0;padding:7px;min-height:32px}
      #holeai-extension-host .ix-head-actions .ix-toggle>span{display:none}
      #holeai-extension-host .ix-head-actions .ix-toggle{padding:6px 8px}
      #holeai-extension-host .ix-thread .fx-bar{display:none}
      #holeai-extension-host .ix-thread .ix-ai-foot .fx-ainote{display:none}
      /* The message box is one line: text, then the vault / price tools and send beside it. */
      #holeai-extension-host .ix-thread .cx-box{flex-direction:row;flex-wrap:wrap;align-items:flex-end;border-radius:22px}
      #holeai-extension-host .ix-thread .cx-tray{flex-basis:100%}
      #holeai-extension-host .ix-thread .cx-box textarea{flex:1 1 0;width:auto!important;min-width:0;min-height:40px;padding-top:10px;padding-bottom:10px}
      #holeai-extension-host .ix-thread .cx-bar{flex:none;border-top:0;padding:4px 6px 4px 0;gap:2px}
      #holeai-extension-host .ix-thread .cx-bar .cx-sp{display:none}
      #holeai-extension-host .ix-tools{position:fixed;inset:0;z-index:50;width:auto}
      #holeai-extension-host .ix-search-row input,#holeai-extension-host .ix-note textarea,#holeai-extension-host .ix-inline input,#holeai-extension-host .ix-search input{font-size:16px}
    }
  `}</style>;
}
