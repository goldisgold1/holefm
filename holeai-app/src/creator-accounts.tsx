// Settings → Agency accounts (the main owner only; renamed from "creator accounts" 2026-10-14: one agency manages many creators).
// Each agency account is its own private HoleAI workspace (its own
// pages, fans, Stacked, AI key and team), signed in to from the same page with its username. He is admin of his own only.
import {useEffect,useState} from 'react';
import {api} from './api.ts';

interface Tenant {id:string;username:string;name:string;createdAt:number;disabled?:boolean}

export function CreatorAccounts(){
  const [list,setList]=useState<Tenant[]>(),[hidden,setHidden]=useState(false),[note,setNote]=useState<{ok:boolean;text:string}>(),[busy,setBusy]=useState(false);
  const [form,setForm]=useState({username:'',name:'',password:''});
  const load=async()=>{try{setList(await api<Tenant[]>('/api/tenants'));}catch{setHidden(true);}};
  useEffect(()=>{void load();},[]);
  if(hidden)return <section className="tm-card"><header><h2>Agency accounts</h2></header><p className="tm-sub">Agency accounts are made by the hole.fm owner. Each one is its own private hole.fm for all of that agency's creators.</p></section>;
  const run=async(fn:()=>Promise<unknown>,ok:string)=>{setBusy(true);try{await fn();setNote({ok:true,text:ok});await load();}catch(e){setNote({ok:false,text:(e as Error).message});}finally{setBusy(false);}};
  const create=()=>run(async()=>{await api('/api/tenants','POST',form);setForm({username:'',name:'',password:''});},`Agency account "${form.username}" is ready. They sign in on this same page with that username and password; their Marketing is ready within a minute.`);
  return <section className="tm-card">
    <header><h2>Agency accounts</h2><span className="tm-badge">Admin only</span></header>
    <p className="tm-sub">For another agency: its own private HoleAI for all of its creators — chatting, Generate and Marketing, with its own fans, Stacked, keys and team. Its owner is admin of that agency only and never sees yours; you never see theirs.</p>
    {(list??[]).map(t=><div className="tm-row" key={t.id}>
      <div className="tm-main"><b>{t.name}</b><small>@{t.username}{t.disabled?' · switched off':''}</small></div>
      <div className="tm-actions"><button disabled={busy} onClick={()=>void run(()=>api(`/api/tenants/${t.id}`,'PATCH',{disabled:!t.disabled}),t.disabled?`${t.name} is back on.`:`${t.name} is switched off (its data is kept).`)}>{t.disabled?'Switch on':'Switch off'}</button></div>
    </div>)}
    {list&&!list.length&&<p className="tm-sub">No agency accounts yet.</p>}
    <div className="tm-new">
      <h3>New agency account</h3>
      <input placeholder="Username" autoComplete="off" value={form.username} onChange={e=>setForm({...form,username:e.target.value})}/>
      <input placeholder="Agency name" autoComplete="off" value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/>
      <input placeholder="Password (12+ characters)" type="password" autoComplete="new-password" value={form.password} onChange={e=>setForm({...form,password:e.target.value})}/>
      {form.password.length>0&&form.password.length<12&&<small className="tm-note bad">Password needs at least 12 characters ({form.password.length} now)</small>}
      <button className="tm-primary" disabled={busy||!form.username.trim()||form.password.length<12} onClick={()=>void create()}>{busy?'Creating…':'Create agency account'}</button>
    </div>
    {note&&<p className={`tm-note ${note.ok?'ok':'bad'}`}>{note.text}</p>}
  </section>;
}
