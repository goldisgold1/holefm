// Owner QA on her AI replies, in the Playground and the real-fan inbox (owner 2026-10-12: "add the flag buttons & like button so
// I could easily flag stuff"; "when I hover over a message it shows me what stage it meant to be at"). Hover (or tap, on a phone)
// one of her replies to see his turn, the funnel stage and the Director's move; 👍 / 🚩 under it saves feedback with a snapshot
// of what was behind the reply (server/qa-feedback.ts).
import React,{useEffect,useState} from 'react';
import {Flag,ThumbsUp} from 'lucide-react';
import {api} from './api.ts';
import {QA_FLAG_TAGS,type QaFeedback,type ReplyInfo} from '../shared/types.ts';

/** One of her AI bubbles with its hover card (tap to show it on a phone). */
export function WithInfo({info,children}:{info?:ReplyInfo;children:React.ReactNode}){
  if(!info)return <>{children}</>;
  return <span className="ri" tabIndex={0} aria-label={`Turn ${info.turn}, ${info.step??info.stage}`}>
    {children}
    <span className="ri-card" role="tooltip">
      <b>Turn {info.turn} · {info.step??info.stage}</b>
      {info.step&&info.step!==info.stage&&<span>Stage: {info.stage}{info.beat?` (${info.beat})`:''}</span>}
      {!info.step&&info.beat&&<span>Beat: {info.beat}</span>}
      {info.move&&<span>Move: {info.move}</span>}
      {info.offer&&<span>Sent: {info.offer}</span>}
      {info.read&&<span>Read: {info.read}</span>}
      {info.why&&<small>{info.why}</small>}
    </span>
  </span>;
}

/**
 * 👍 / 🚩 under one of her replies. A like is one tap; a flag asks what is wrong (one tap per reason), with an optional note and
 * what you would have sent. Each is saved with what was behind the reply, so the fix lands where the problem is.
 */
export function Feedback({conversationId,jobId,saved,onError}:{conversationId:string;jobId:string;saved?:QaFeedback;onError:(s:string)=>void}){
  const [open,setOpen]=useState(false),[busy,setBusy]=useState(false),[local,setLocal]=useState<QaFeedback|null>();
  const current=local===undefined?saved:local??undefined,liked=current?.kind==='like',flagged=current?.kind==='flag';
  const [tags,setTags]=useState<string[]>([]),[note,setNote]=useState(''),[better,setBetter]=useState('');
  useEffect(()=>{setLocal(undefined);},[saved?.kind,saved?.at]);
  const edit=()=>{setTags(flagged?current!.tags:[]);setNote(flagged?current!.note??'':'');setBetter(flagged?current!.better??'':'');setOpen(o=>!o);};
  async function post(body:{kind:'like'|'flag';tags:string[];note?:string;better?:string}){
    setBusy(true);try{setLocal(await api<QaFeedback>(`/api/conversations/${encodeURIComponent(conversationId)}/feedback`,'POST',{jobId,...body}));setOpen(false);onError('');}
    catch(e){onError((e as Error).message);}finally{setBusy(false);}
  }
  async function clear(){
    setBusy(true);try{await api(`/api/conversations/${encodeURIComponent(conversationId)}/feedback/${encodeURIComponent(jobId)}`,'DELETE');setLocal(null);setOpen(false);}
    catch(e){onError((e as Error).message);}finally{setBusy(false);}
  }
  return <div className="fb">
    <div className="fb-row">
      <button type="button" className={`fb-btn${liked?' on like':''}`} disabled={busy} aria-pressed={liked} aria-label="Like this reply"
        title={liked?'Liked: tap to undo':'Like: this reply is how she would say it'} onClick={()=>void(liked?clear():post({kind:'like',tags:[]}))}><ThumbsUp size={13}/></button>
      <button type="button" className={`fb-btn${flagged?' on flag':''}`} disabled={busy} aria-pressed={flagged} aria-label="Flag this reply"
        title={flagged?'Flagged: tap to edit':'Flag: something is off with this reply'} onClick={edit}><Flag size={13}/></button>
      {flagged&&!open&&<small className="fb-tags">{current!.tags.join(' · ')||'Flagged'}{current!.better?' · your line saved':''}</small>}
    </div>
    {open&&<div className="fb-form">
      <p>What's off?</p>
      <div className="fb-chips">{QA_FLAG_TAGS.map(t=><button key={t} type="button" className={tags.includes(t)?'on':''} aria-pressed={tags.includes(t)} onClick={()=>setTags(x=>x.includes(t)?x.filter(y=>y!==t):[...x,t])}>{t}</button>)}</div>
      <textarea rows={2} aria-label="Note" placeholder="Note (optional)" value={note} onChange={e=>setNote(e.target.value)}/>
      <textarea rows={2} aria-label="What you would send" placeholder="What you'd send instead: just the message, one bubble per line (optional)" value={better} onChange={e=>setBetter(e.target.value)}/>
      <div className="fb-actions">
        {flagged&&<button type="button" disabled={busy} onClick={()=>void clear()}>Remove flag</button>}
        <span className="spacer"/>
        <button type="button" onClick={()=>setOpen(false)}>Cancel</button>
        <button type="button" className="primary" disabled={busy||(!tags.length&&!note.trim()&&!better.trim())} onClick={()=>void post({kind:'flag',tags,note,better})}>Save flag</button>
      </div>
    </div>}
  </div>;
}

export function ReplyToolsStyles(){
  return <style>{`
    #holeai-extension-host .ri{position:relative;display:inline-flex;flex-direction:column;max-width:100%;outline:none;cursor:help}
    #holeai-extension-host .ri-card{display:none;position:absolute;left:0;top:calc(100% + 4px);z-index:30;flex-direction:column;gap:3px;width:max-content;max-width:min(320px,80vw);
      padding:9px 11px;border:1px solid var(--border);border-radius:10px;background:var(--surface,var(--bg,#fff));color:var(--text);box-shadow:0 6px 24px rgb(var(--muted-rgb)/.6);font-size:12px;line-height:1.35;white-space:normal}
    #holeai-extension-host .ri-card b{font-size:12.5px}
    #holeai-extension-host .ri-card small{color:var(--muted);font-size:11.5px}
    #holeai-extension-host .ri:hover .ri-card,#holeai-extension-host .ri:focus .ri-card,#holeai-extension-host .ri:focus-within .ri-card{display:flex}
    #holeai-extension-host .fb{display:flex;flex-direction:column;gap:6px;margin-top:2px;max-width:min(420px,100%)}
    #holeai-extension-host .fb-row{display:flex;align-items:center;gap:6px}
    #holeai-extension-host .fb-btn{flex:none;padding:5px;line-height:0;border:1px solid var(--border);border-radius:8px;background:transparent;color:var(--muted);opacity:.55}
    #holeai-extension-host .hc-row.her:hover .fb-btn,#holeai-extension-host .fb-btn:focus-visible,#holeai-extension-host .fb-btn.on{opacity:1}
    #holeai-extension-host .fb-btn.on.like{color:var(--good);border-color:var(--good)}
    #holeai-extension-host .fb-btn.on.flag{color:#d9534f;border-color:#d9534f}
    #holeai-extension-host .fb-tags{color:var(--muted);font-size:12px}
    #holeai-extension-host .fb-form{display:flex;flex-direction:column;gap:8px;padding:10px;border:1px solid var(--border);border-radius:12px}
    #holeai-extension-host .fb-form p{margin:0;font-size:12px;font-weight:600}
    #holeai-extension-host .fb-chips{display:flex;flex-wrap:wrap;gap:6px}
    #holeai-extension-host .fb-chips button{padding:4px 9px;border:1px solid var(--border);border-radius:999px;background:transparent;font-size:12px}
    #holeai-extension-host .fb-chips button.on{border-color:#d9534f;color:#d9534f;font-weight:600}
    #holeai-extension-host .fb-form textarea{width:100%;box-sizing:border-box;font:inherit;font-size:13px;padding:6px 8px;border:1px solid var(--border);border-radius:8px;resize:vertical}
    #holeai-extension-host .fb-actions{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
    @media(hover:none){#holeai-extension-host .fb-btn{opacity:.8}}
  `}</style>;
}
