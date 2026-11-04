// Settings → Connections (owner 2026-10-13): paste each integration key once; the server keeps it encrypted and only ever shows
// "set ✓ ··· last 4". The owner (admin) sees every workspace key and which members set their own; a member sees only her own
// Stacked and WaveSpeed keys, plus the platforms still being built.
import {useEffect,useState} from 'react';
import {api} from './api.ts';

interface KeyStatus {name:string;label:string;group:string;secret:boolean;source:'app'|'env'|'none';last4?:string;setAt?:number}
interface Data {admin:boolean;keys:KeyStatus[];soon:string[];members?:{id:string;name:string;keys:{name:string;label:string;set:boolean}[]}[]}
const TESTABLE=new Set(['stacked','wavespeed','telegram']);

function Row({k,onSaved}:{k:KeyStatus;onSaved:()=>Promise<void>}){
  const [editing,setEditing]=useState(false),[value,setValue]=useState(''),[busy,setBusy]=useState(''),[note,setNote]=useState<{ok:boolean;text:string}>();
  const run=async(what:string,fn:()=>Promise<void>)=>{setBusy(what);setNote(undefined);try{await fn();}catch(e){setNote({ok:false,text:(e as Error).message});}finally{setBusy('');}};
  const save=()=>run('save',async()=>{await api(`/api/keys/${k.name}`,'PUT',{value});setValue('');setEditing(false);await onSaved();setNote({ok:true,text:'Saved. It works right away.'});});
  const remove=()=>run('remove',async()=>{await api(`/api/keys/${k.name}`,'DELETE');await onSaved();setNote({ok:true,text:'Removed.'});});
  const test=()=>run('test',async()=>{const r=await api<{ok:boolean;detail:string}>(`/api/keys/${k.name}/test`,'POST');setNote({ok:r.ok,text:r.detail});});
  const set=k.source!=='none';
  return <div className="kx-row">
    <div className="kx-main"><b>{k.label}</b>
      <span className={`kx-state${set?' on':''}`}>{set?<>Set ✓ <code>··· {k.last4}</code>{k.source==='env'&&<em> from the server .env</em>}</>:'Not set'}</span></div>
    {editing?<div className="kx-edit">
      <input type={k.secret?'password':'text'} autoComplete="off" spellCheck={false} value={value} placeholder={`Paste the ${k.label}`} onChange={e=>setValue(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&value.trim())void save();}}/>
      <button className="kx-primary" disabled={!value.trim()||!!busy} onClick={()=>void save()}>{busy==='save'?'Saving…':'Save'}</button>
      <button disabled={!!busy} onClick={()=>{setEditing(false);setValue('');}}>Cancel</button>
    </div>:<div className="kx-actions">
      <button onClick={()=>setEditing(true)}>{set?'Replace':'Add'}</button>
      {k.source==='app'&&<button disabled={!!busy} onClick={()=>{if(confirm(`Remove the ${k.label}?`))void remove();}}>{busy==='remove'?'Removing…':'Remove'}</button>}
      {set&&TESTABLE.has(k.name)&&<button disabled={!!busy} onClick={()=>void test()}>{busy==='test'?'Testing…':'Test'}</button>}
    </div>}
    {note&&<small className={`kx-note ${note.ok?'ok':'bad'}`}>{note.text}</small>}
  </div>;
}

/** groups: show only these groups (Generate's settings show WaveSpeed alone to the owner). */
export function Connections({groups}:{groups?:string[]}){
  const [data,setData]=useState<Data>(),[error,setError]=useState('');
  const load=async()=>{try{setData(await api<Data>('/api/keys'));setError('');}catch(e){setError((e as Error).message);}};
  useEffect(()=>{void load();},[]);
  const keys=(data?.keys??[]).filter(k=>!data?.admin||!groups||groups.includes(k.group));
  const byGroup=[...new Set(keys.map(k=>k.group))].map(g=>[g,keys.filter(k=>k.group===g)] as const);
  return <section className="kx-card">
    <style>{CSS}</style>
    <header><h2>{data&&!data.admin?'Your connections':'Connections'}</h2>{data?.admin&&<span className="kx-badge">Admin only</span>}</header>
    <p className="kx-sub">{data&&!data.admin?'Your own keys. Only your account uses them, and nobody else sees them.':'Paste each key once. It is encrypted on the server and never shown again: only its last 4 characters. A new key works right away, no restart.'}</p>
    {error&&<p className="kx-note bad">{error}</p>}
    {!data&&!error&&<p className="kx-sub">Loading…</p>}
    {byGroup.map(([g,ks])=><div className="kx-group" key={g}><h3>{g}</h3>{ks.map(k=><Row key={k.name} k={k} onSaved={load}/>)}</div>)}
    {data&&!data.admin&&data.soon.length>0&&<div className="kx-group"><h3>Coming soon</h3><div className="kx-soon">{data.soon.map(s=><span key={s}>{s}</span>)}</div></div>}
    {data?.admin&&!groups&&!!data.members?.length&&<div className="kx-group"><h3>Members' own keys</h3>
      {data.members.map(m=><div className="kx-row" key={m.id}><div className="kx-main"><b>{m.name}</b><span className="kx-state">{m.keys.map(k=>`${k.label.replace(/ API key$/,'')} ${k.set?'✓':'—'}`).join(' · ')}</span></div></div>)}
      <small className="kx-sub">You see whether each member set her own key, never the key.</small></div>}
  </section>;
}

const CSS=`
.kx-card{border:1px solid var(--border);border-radius:14px;padding:18px 20px;margin:16px 0;background:var(--card);color:var(--text)}
.kx-card header{display:flex;align-items:center;gap:10px}.kx-card h2{margin:0;font-size:17px}
.kx-badge{font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid var(--border);color:var(--muted)}
.kx-sub{color:var(--muted);font-size:13px;margin:6px 0 4px}
.kx-group{margin-top:14px}.kx-group h3{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:0 0 6px}
.kx-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;padding:10px 0;border-top:1px solid var(--border)}
.kx-main{display:flex;flex-direction:column;gap:2px;flex:1 1 220px;min-width:0}.kx-main b{font-size:14px}
.kx-state{font-size:12.5px;color:var(--muted)}.kx-state.on{color:var(--good)}.kx-state code{font-size:12px}.kx-state em{color:var(--muted);font-style:normal}
.kx-actions,.kx-edit{display:flex;gap:6px;flex-wrap:wrap;align-items:center}.kx-edit{flex:1 1 100%}
.kx-edit input{flex:1 1 220px;min-width:0;padding:8px 10px;border-radius:8px;border:1px solid var(--border);background:transparent;color:inherit;font:inherit}
.kx-card button{padding:6px 12px;border-radius:8px;border:1px solid var(--border);background:transparent;color:inherit;font:inherit;font-size:13px;cursor:pointer}
.kx-card button:disabled{opacity:.5;cursor:default}.kx-card .kx-primary{background:var(--accent);border-color:var(--accent);color:var(--accent-ink)}
.kx-note{flex:1 1 100%;font-size:12.5px}.kx-note.ok{color:var(--good)}.kx-note.bad{color:var(--danger)}
.kx-soon{display:flex;gap:8px;flex-wrap:wrap}.kx-soon span{font-size:13px;padding:6px 12px;border-radius:999px;border:1px dashed var(--border);color:var(--muted)}
`;
