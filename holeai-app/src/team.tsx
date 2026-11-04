// Settings → Team (owner only, 2026-10-13: "create new accounts for my internal member"): each member signs in with a username and
// password and opens only the modes the owner gives them; the owner's admin settings stay the owner's.
import {useEffect,useState} from 'react';
import {api} from './api.ts';

interface Member {id:string;username:string;name:string;role:'owner'|'member';modes:string[];disabled?:boolean;title?:string}
/** Team roles (server/accounts.ts ROLES): a role sets the modes; Chatter and Personal never see earnings or payments. */
const ROLE_MODES:Record<string,string[]>={coo:['chatting','marketing','generate','self'],manager:['chatting','generate','self'],chatter:['chatting'],personal:['self']};
const ROLES:[string,string,string][]=[['coo','COO','every mode, earnings'],['manager','Manager','Chatting, Generate, Self, earnings'],['chatter','Chatter','Chatting, no earnings'],['personal','Personal','Self only']];
const MODES:[string,string][]=[['chatting','Chatting'],['generate','Generate'],['marketing','Marketing'],['self','Self Transcendence']];

export function Team(){
  const [list,setList]=useState<Member[]>(),[error,setError]=useState(''),[note,setNote]=useState('');
  const [form,setForm]=useState<{username:string;name:string;password:string;modes:string[];title?:string}>({username:'',name:'',password:'',modes:['chatting'],title:'chatter'});
  const load=async()=>{try{setList(await api<Member[]>('/api/users'));setError('');}catch(e){setError((e as Error).message);}};
  useEffect(()=>{void load();},[]);
  if(error&&!list)return null; // a member: this card is the owner's
  const run=async(fn:()=>Promise<unknown>,done:string)=>{try{await fn();setNote(done);setError('');await load();}catch(e){setError((e as Error).message);setNote('');}};
  const create=()=>run(()=>api('/api/users','POST',form),`Account "${form.username}" created. They sign in with that username and password.`).then(()=>setForm({username:'',name:'',password:'',modes:['chatting'],title:'chatter'}));
  const toggle=(m:Member)=>run(()=>api(`/api/users/${m.id}`,'PATCH',{disabled:!m.disabled}),m.disabled?`${m.name} can sign in again.`:`${m.name} is switched off.`);
  const setModes=(m:Member,mode:string)=>run(()=>api(`/api/users/${m.id}`,'PATCH',{modes:m.modes.includes(mode)?m.modes.filter(x=>x!==mode):[...m.modes,mode]}),'Saved.');
  const setRole=(m:Member,title:string)=>run(()=>api(`/api/users/${m.id}`,'PATCH',{title:title||null}),'Saved.');
  const reset=(m:Member)=>{const p=prompt(`New password for ${m.name} (12+ characters)`);if(p)void run(()=>api(`/api/users/${m.id}`,'PATCH',{password:p}),`${m.name}'s password changed.`);};
  return <section className="tm-card">
    <style>{CSS}</style>
    <header><h2>Team</h2><span className="tm-badge">Admin only</span></header>
    {list?.find(m=>m.role==='owner')&&<p className="tm-sub">You sign in as <b>@{list.find(m=>m.role==='owner')!.username}</b> with your password.</p>}
    <p className="tm-sub">Accounts for your team. Each one signs in with a username and password and sees only the modes you tick. Your AI key, spend limits, prompts, Live switches and this Team stay yours.</p>
    {(list??[]).filter(m=>m.role==='member').map(m=><div className="tm-row" key={m.id}>
      <div className="tm-main"><b>{m.name}</b><small>@{m.username}{m.disabled?' · switched off':''}</small></div>
      <select className="tm-role" aria-label="Role" value={m.title??''} onChange={e=>void setRole(m,e.target.value)}><option value="">Custom</option>{ROLES.map(([k,l,d])=><option key={k} value={k} title={d}>{l}</option>)}</select>
      <div className="tm-modes">{MODES.map(([k,l])=><button key={k} className={m.modes.includes(k)?'on':''} onClick={()=>void setModes(m,k)}>{l}</button>)}</div>
      <div className="tm-actions"><button onClick={()=>reset(m)}>New password</button><button onClick={()=>void toggle(m)}>{m.disabled?'Switch on':'Switch off'}</button></div>
    </div>)}
    {list&&!list.some(m=>m.role==='member')&&<p className="tm-sub">No team accounts yet.</p>}
    <div className="tm-new">
      <h3>New account</h3>
      <input placeholder="Username" autoComplete="off" value={form.username} onChange={e=>setForm({...form,username:e.target.value})}/>
      <input placeholder="Name" autoComplete="off" value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/>
      <input placeholder="Password (12+ characters)" type="password" autoComplete="new-password" value={form.password} onChange={e=>setForm({...form,password:e.target.value})}/>
      {form.password.length>0&&form.password.length<12&&<small className="tm-note bad">Password needs at least 12 characters ({form.password.length} now)</small>}
      <select className="tm-role" aria-label="Role" value={form.title??''} onChange={e=>setForm({...form,title:e.target.value||undefined,modes:e.target.value?[...ROLE_MODES[e.target.value]]:form.modes})}><option value="">Custom (tick the modes)</option>{ROLES.map(([k,l,d])=><option key={k} value={k}>{l}: {d}</option>)}</select>
      <div className="tm-modes">{MODES.map(([k,l])=><button key={k} className={form.modes.includes(k)?'on':''} onClick={()=>setForm({...form,modes:form.modes.includes(k)?form.modes.filter(x=>x!==k):[...form.modes,k]})}>{l}</button>)}</div>
      <button className="tm-primary" disabled={!form.username.trim()||form.password.length<12} onClick={()=>void create()}>Create account</button>
    </div>
    {note&&<p className="tm-note ok">{note}</p>}{error&&<p className="tm-note bad">{error}</p>}
  </section>;
}

const CSS=`
.tm-card{border:1px solid var(--border);border-radius:14px;padding:18px 20px;margin:16px 0;background:var(--card);color:var(--text)}
.tm-card header{display:flex;align-items:center;gap:10px}.tm-card h2{margin:0;font-size:17px}.tm-card h3{font-size:13px;margin:0 0 4px}
.tm-badge{font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid var(--border);color:var(--muted)}
.tm-sub{color:var(--muted);font-size:13px;margin:6px 0}
.tm-row{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;padding:10px 0;border-top:1px solid var(--border)}
.tm-main{display:flex;flex-direction:column;flex:1 1 160px;min-width:0}.tm-main small{color:var(--muted)}
.tm-modes,.tm-actions{display:flex;gap:6px;flex-wrap:wrap}
.tm-role{padding:5px 8px;border-radius:8px;border:1px solid var(--border);background:transparent;color:inherit;font:inherit;font-size:13px}
.tm-new{display:flex;flex-direction:column;gap:8px;margin-top:12px;padding-top:12px;border-top:1px solid var(--border)}
.tm-new input{padding:8px 10px;border-radius:8px;border:1px solid var(--border);background:transparent;color:inherit;font:inherit}
.tm-card button{padding:6px 12px;border-radius:8px;border:1px solid var(--border);background:transparent;color:inherit;font:inherit;font-size:13px;cursor:pointer}
.tm-card button:disabled{opacity:.5;cursor:default}.tm-card .tm-primary{background:var(--accent);border-color:var(--accent);color:var(--accent-ink);align-self:flex-start}
.tm-note{font-size:12.5px}.tm-note.ok{color:var(--good)}.tm-note.bad{color:var(--danger)}
`;
