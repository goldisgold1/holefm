// Settings → Prompts (owner 2026-10-13: "expose the writer prompt, and all of the engine prompt in settings", view and edit, admin
// only). Each fixed prompt can be edited and reset; the full prompt of the last reply shows what the Brain and the writer really
// got, with the parts built per reply (her facts, the fan, the Director's plan, her lines), read-only.
import {useEffect,useState} from 'react';
import {api} from './api.ts';

interface Prompt {id:string;label:string;group:string;about:string;vars?:string[];default:string;text:string;edited:boolean;updatedAt?:number;experiment?:{text:string;share:number;startedAt:number}}
interface Last {at?:number;conversationId?:string;fan?:string;writer?:string;brain?:string}
const GROUPS=['Brain','Writer','Checks','Media'];

function Item({p,onSaved}:{p:Prompt;onSaved:(p:Prompt)=>void}){
  const [open,setOpen]=useState(false),[text,setText]=useState(p.text),[busy,setBusy]=useState(''),[note,setNote]=useState<{ok:boolean;text:string}>(),[showDefault,setShowDefault]=useState(false);
  useEffect(()=>{setText(p.text);},[p.text]);
  const run=async(what:string,fn:()=>Promise<void>)=>{setBusy(what);setNote(undefined);try{await fn();}catch(e){setNote({ok:false,text:(e as Error).message});}finally{setBusy('');}};
  const save=()=>run('save',async()=>{const r=await api<Prompt>(`/api/prompts/${encodeURIComponent(p.id)}`,'PUT',{text});onSaved(r);setNote({ok:true,text:'Saved. The next reply uses it.'});});
  const reset=()=>run('reset',async()=>{const r=await api<Prompt>(`/api/prompts/${encodeURIComponent(p.id)}`,'DELETE');onSaved(r);setText(r.text);setNote({ok:true,text:'Back to the default.'});});
  const dirty=text!==p.text;
  const tryIt=()=>run('try',async()=>{const r=await api<Prompt>(`/api/prompts/${encodeURIComponent(p.id)}/experiment`,'POST',{text,share:0.2});onSaved(r);setText(r.text);setNote({ok:true,text:'On trial for 20% of fans. Compare it in Engine activity → Learning, then adopt or stop it.'});});
  const endTrial=(adopt:boolean)=>run(adopt?'adopt':'stop',async()=>{const r=await api<Prompt>(`/api/prompts/${encodeURIComponent(p.id)}/experiment${adopt?'/adopt':''}`,adopt?'POST':'DELETE');onSaved(r);setText(r.text);setNote({ok:true,text:adopt?'Adopted: every fan gets it now.':'Trial stopped: every fan keeps the current version.'});});
  return <div className="px-item">
    <button className="px-head" aria-expanded={open} onClick={()=>setOpen(o=>!o)}>
      <span><b>{p.label}</b><small>{p.about}</small></span>{p.edited&&<span className="px-badge">Edited</span>}<i aria-hidden="true">{open?'▾':'▸'}</i></button>
    {open&&<div className="px-body">
      {p.vars?.length?<small className="px-hint">Keep {p.vars.map(v=>`{{${v}}}`).join(', ')}: the app fills it in.</small>:null}
      <textarea className="px-text" spellCheck={false} value={text} rows={Math.min(28,Math.max(6,text.split('\n').length+2,Math.ceil(text.length/110)))} onChange={e=>setText(e.target.value)}/>
      <div className="px-actions">
        <button className="px-primary" disabled={!dirty||!!busy} onClick={()=>void save()}>{busy==='save'?'Saving…':'Save'}</button>
        {dirty&&<button disabled={!!busy} onClick={()=>setText(p.text)}>Undo changes</button>}
        {p.edited&&<button disabled={!!busy} onClick={()=>{if(confirm(`Reset "${p.label}" to the default?`))void reset();}}>{busy==='reset'?'Resetting…':'Reset to default'}</button>}
        {p.edited&&<button onClick={()=>setShowDefault(s=>!s)}>{showDefault?'Hide default':'Show default'}</button>}
        {!p.experiment&&dirty&&<button disabled={!!busy} onClick={()=>void tryIt()}>{busy==='try'?'Starting…':'Try on 20% of fans'}</button>}
      </div>
      {p.experiment&&<div className="px-actions"><small className="px-hint">On trial for {Math.round(p.experiment.share*100)}% of fans since {new Date(p.experiment.startedAt).toLocaleDateString()}.</small><button disabled={!!busy} onClick={()=>void endTrial(true)}>Adopt for everyone</button><button disabled={!!busy} onClick={()=>void endTrial(false)}>Stop trial</button></div>}
      {note&&<small className={`px-note ${note.ok?'ok':'bad'}`}>{note.text}</small>}
      {showDefault&&<pre className="px-pre">{p.default}</pre>}
    </div>}
  </div>;
}

export function PromptEditor(){
  const [list,setList]=useState<Prompt[]>(),[error,setError]=useState(''),[last,setLast]=useState<Last>(),[lastOpen,setLastOpen]=useState<'writer'|'brain'|''>('');
  useEffect(()=>{api<Prompt[]>('/api/prompts').then(setList).catch(e=>setError((e as Error).message));},[]);
  const loadLast=async(which:'writer'|'brain')=>{try{setLast(await api<Last>('/api/prompts/last'));setLastOpen(which);}catch(e){setError((e as Error).message);}};
  const onSaved=(p:Prompt)=>setList(l=>l?.map(x=>x.id===p.id?p:x));
  return <section className="px-card">
    <style>{CSS}</style>
    <header><h2>Prompts</h2><span className="px-badge">Admin only</span></header>
    <p className="px-sub">What the AI is told. Edit a part and save: the next reply uses it. Reset puts the default back. The parts built per reply (her facts, the fan, the plan for this turn, her lines) are in the full prompt of the last reply.</p>
    {error&&<p className="px-note bad">{error}</p>}
    {!list&&!error&&<p className="px-sub">Loading…</p>}
    {list&&GROUPS.map(g=>{const ps=list.filter(p=>p.group===g);return ps.length?<div className="px-group" key={g}><h3>{g}</h3>{ps.map(p=><Item key={p.id} p={p} onSaved={onSaved}/>)}</div>:null;})}
    <div className="px-group"><h3>Full prompt of the last reply</h3>
      <div className="px-actions"><button onClick={()=>void loadLast('writer')}>Writer prompt</button><button onClick={()=>void loadLast('brain')}>Brain prompt</button>{lastOpen&&<button onClick={()=>setLastOpen('')}>Hide</button>}</div>
      {lastOpen&&(last?.[lastOpen]
        ?<><small className="px-hint">{last.fan?`Chat with ${last.fan}, `:''}{last.at?new Date(last.at).toLocaleString():''}. Read-only: it is rebuilt for every reply.</small><pre className="px-pre">{last[lastOpen]}</pre></>
        :<small className="px-hint">No reply since the server started. Send a message in the Playground, then open this again.</small>)}
    </div>
  </section>;
}

const CSS=`
.px-card{border:1px solid var(--border);border-radius:14px;padding:18px 20px;margin:16px 0;background:var(--card);color:var(--text)}
.px-card header{display:flex;align-items:center;gap:10px}.px-card h2{margin:0;font-size:17px}
.px-badge{font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid var(--border);color:var(--muted);white-space:nowrap}
.px-sub{color:var(--muted);font-size:13px;margin:6px 0 4px}
.px-group{margin-top:14px}.px-group h3{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:0 0 6px}
.px-item{border-top:1px solid var(--border)}
#holeai-extension-host .px-card .px-head{display:flex;align-items:center;justify-content:flex-start;gap:10px;width:100%;min-height:0;text-align:left;background:transparent;border:0;border-radius:0;color:inherit;font:inherit;font-weight:400;padding:10px 0;cursor:pointer}
#holeai-extension-host .px-card .px-head:hover{background:transparent}
#holeai-extension-host .px-card .px-head:hover b{text-decoration:underline}
.px-head span:first-child{display:flex;flex-direction:column;gap:2px;flex:1;min-width:0}.px-head b{font-size:14px}.px-head small{font-size:12.5px;color:var(--muted)}
.px-head i{font-style:normal;color:var(--muted)}
.px-body{display:flex;flex-direction:column;gap:8px;padding:0 0 12px}
.px-text{width:100%;box-sizing:border-box;font:12.5px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;padding:10px;border-radius:8px;border:1px solid var(--border);background:rgb(var(--muted-rgb)/.6);color:inherit;resize:vertical}
.px-actions{display:flex;gap:6px;flex-wrap:wrap}
.px-card button:not(.px-head){padding:6px 12px;border-radius:8px;border:1px solid var(--border);background:transparent;color:inherit;font:inherit;font-size:13px;cursor:pointer}
.px-card button:disabled{opacity:.5;cursor:default}.px-card .px-primary{background:var(--accent);border-color:var(--accent);color:var(--accent-ink)}
.px-hint{font-size:12.5px;color:var(--muted)}.px-note{font-size:12.5px}.px-note.ok{color:var(--good)}.px-note.bad{color:var(--danger)}
.px-pre{white-space:pre-wrap;word-break:break-word;font:12px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;max-height:520px;overflow:auto;padding:10px;border-radius:8px;background:rgb(var(--muted-rgb)/.6);border:1px solid var(--border);margin:6px 0 0}
`;
