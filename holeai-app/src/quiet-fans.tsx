// Engine activity → Quiet fans (dev list #2 and #6, 2026-10-13): real fans who have not written or bought in 3+ days, big
// spenders first; dormant at 30+ days (no background AI for them). Win them back with a mass message (Stacked → Mass messages,
// "Write it with AI").
import {useEffect,useState} from 'react';
import {api} from './api.ts';

interface QuietFan {conversationId:string;name:string;lastActiveAt:number;days:number;spentUsd:number;bought:number;dormant:boolean;next:'personal'|'ppv'|'tease'|'mass';usualHourUtc?:number}
const NEXT={personal:'Message him yourself (big spender): open his chat, Suggest replies helps',ppv:'Send him a new PPV: he has bought before',tease:'A flirty tease to bring him back',mass:'Mass messages only'};
/** His usual hour in this device's time, e.g. "9 PM". */
const localHour=(utc?:number)=>{if(utc===undefined)return '–';const d=new Date();d.setUTCHours(utc,0,0,0);return d.toLocaleTimeString([],{hour:'numeric'});};

export function QuietFans(){
  const [fans,setFans]=useState<QuietFan[]>(),[error,setError]=useState(''),[show,setShow]=useState<'quiet'|'dormant'>('quiet');
  useEffect(()=>{api<{fans:QuietFan[]}>('/api/outreach/quiet').then(r=>setFans(r.fans)).catch(e=>setError((e as Error).message));},[]);
  const rows=(fans??[]).filter(f=>show==='dormant'?f.dormant:!f.dormant),quiet=(fans??[]).filter(f=>!f.dormant).length,dormant=(fans??[]).length-quiet;
  return <section className="qf-card">
    <style>{CSS}</style>
    <header><h2>Quiet fans</h2><span className="sp"/>
      <button className={show==='quiet'?'on':''} onClick={()=>setShow('quiet')}>Going quiet ({quiet})</button>
      <button className={show==='dormant'?'on':''} onClick={()=>setShow('dormant')}>Dormant ({dormant})</button></header>
    <p className="qf-sub">{show==='quiet'?'No message or purchase in 3 to 29 days. Big spenders first: win them back with a mass message (Stacked → Mass messages → Write it with AI).':'30+ days quiet: she sends them no check-ins (saves AI). His next message gets a normal reply.'}</p>
    {error&&<p className="qf-sub">{error}</p>}
    {!fans&&!error&&<p className="qf-sub">Loading…</p>}
    {fans&&(rows.length?<table className="qf-table"><thead><tr><th>Fan</th><th>Quiet for</th><th>Spent</th><th>PPVs bought</th><th>Next move</th><th>He usually writes</th></tr></thead><tbody>
      {rows.slice(0,50).map(f=><tr key={f.conversationId}><td>{f.name}</td><td>{f.days} days</td><td>${f.spentUsd.toFixed(0)}</td><td>{f.bought}</td><td>{NEXT[f.next]}</td><td>{localHour(f.usualHourUtc)}</td></tr>)}
    </tbody></table>:<p className="qf-sub">Nobody here.</p>)}
  </section>;
}

const CSS=`
.qf-card{border:1px solid var(--border);border-radius:14px;padding:18px 20px;margin:16px 0;background:var(--card);color:var(--text)}
.qf-card header{display:flex;align-items:center;gap:6px;flex-wrap:wrap}.qf-card h2{margin:0;font-size:17px}.qf-card .sp{flex:1}
.qf-card header button{padding:4px 10px;border-radius:999px;border:1px solid var(--border);background:transparent;color:inherit;font-size:12px;cursor:pointer}
.qf-card header button.on{background:var(--accent);border-color:var(--accent);color:var(--accent-ink)}
.qf-sub{color:var(--muted);font-size:13px;margin:6px 0}
.qf-table{width:100%;border-collapse:collapse;font-size:13px}.qf-table th,.qf-table td{text-align:left;padding:6px 4px;border-top:1px solid var(--border)}
`;
