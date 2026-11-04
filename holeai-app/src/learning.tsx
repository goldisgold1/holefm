// Engine activity → Learning (dev list #1, 2026-10-13): how she does with real fans, and prompt versions on trial vs the rest.
import {useEffect,useState} from 'react';
import {api} from './api.ts';

interface Stats {replies:number;answered:number;offers:number;sold:number;revenue:number;answerRate?:number;saleRate?:number}
interface Report extends Stats {days:number;fans:number;medianReplySeconds?:number;feedback:{flags:number;likes:number};learnedExamples:number;
  experiments:{id:string;share:number;startedAt:number;tried:Stats;rest:Stats}[]}
const pct=(v?:number)=>v===undefined?'–':`${v}%`;
interface Cycle {week:{weekOf:string;chats:number;scored:number;waiting:number;approved:number;flags:{tag:string;count:number}[];versions:number;lastRun?:number;
  queue:{id:string;step:string;fan:string[];her:string[];score:number;liked:boolean;at:number}[]};
  versions:{id:string;at:number;label:string;action:string;reason:string}[];
  trend:{week:string;replies:number;answerRate?:number;saleRate?:number;revenuePerFan:number;flagsPer100:number}[]}
const STEP:Record<string,string>={opener:'Opener',rapport:'Rapport',chat:'Chatting',tease:'Tease',drop:'PPV drop',nudge:'Nudge',payoff:'After he buys',heated:'Heated',haggle:'Haggle',objection:'Objection',tip:'Tip',reengage:'Coming back',aftercare:'Aftercare'};

export function Learning(){
  const [r,setR]=useState<Report>(),[days,setDays]=useState(30),[error,setError]=useState('');
  useEffect(()=>{api<Report>(`/api/learning?days=${days}`).then(setR).catch(e=>setError((e as Error).message));},[days]);
  const tile=(label:string,value:string,sub?:string)=><div className="ln-tile"><small>{label}</small><b>{value}</b>{sub&&<span>{sub}</span>}</div>;
  return <section className="ln-card">
    <style>{CSS}</style>
    <header><h2>Learning</h2><span className="sp"/>{[7,30,90].map(d=><button key={d} className={days===d?'on':''} onClick={()=>setDays(d)}>{d} days</button>)}</header>
    <p className="ln-sub">Real fans only. What sells and what he answers feeds her playbook automatically; prompt versions on trial are compared here.</p>
    {error&&<p className="ln-sub">{error}</p>}
    {r&&<>
      <div className="ln-tiles">
        {tile('Fans',String(r.fans))}{tile('Her replies',String(r.replies),`${pct(r.answerRate)} answered`)}
        {tile('PPVs',`${r.sold}/${r.offers}`,`${pct(r.saleRate)} sold`)}{tile('Revenue',`$${r.revenue.toFixed(0)}`)}
        {tile('Reply time',r.medianReplySeconds===undefined?'–':`${r.medianReplySeconds} s`,'median')}{tile('Your ratings',`${r.feedback.likes} 👍 · ${r.feedback.flags} 🚩`)}
        {tile('Learned',String(r.learnedExamples),'examples from real sales')}
      </div>
      <h3>Prompt trials</h3>
      {r.experiments.length?<table className="ln-table"><thead><tr><th>Prompt</th><th>Group</th><th>Replies</th><th>Answered</th><th>PPVs sold</th><th>Revenue</th></tr></thead><tbody>
        {r.experiments.flatMap(e=>[['tried',e.tried,`On trial (${Math.round(e.share*100)}%)`],['rest',e.rest,'Everyone else']].map(([k,s,l]:any)=><tr key={e.id+k}><td>{k==='tried'?e.id:''}</td><td>{l}</td><td>{s.replies}</td><td>{pct(s.answerRate)}</td><td>{s.sold}/{s.offers} ({pct(s.saleRate)})</td><td>${s.revenue.toFixed(0)}</td></tr>))}
      </tbody></table>:<p className="ln-sub">No trials running. In Settings → AI connection → Prompts, edit a prompt and tap "Try on 20% of fans".</p>}
    </>}
    <WeeklyCycle onError={setError}/>
  </section>;
}

/** The weekly cycle (server/learn-cycle.ts): this week, your to-do (lines to approve, flags grouped), versions with undo, the trend. */
function WeeklyCycle({onError}:{onError:(s:string)=>void}){
  const [c,setC]=useState<Cycle>(),[busy,setBusy]=useState('');
  const load=()=>api<Cycle>('/api/learning/cycle').then(setC).catch(e=>onError((e as Error).message));
  useEffect(()=>{void load();},[]);// eslint-disable-line react-hooks/exhaustive-deps
  const act=async(key:string,fn:()=>Promise<unknown>)=>{setBusy(key);try{await fn();await load();}catch(e){onError((e as Error).message);}finally{setBusy('');}};
  if(!c)return null;const w=c.week;
  return <>
    <h3>This week <small className="ln-sub">since {w.weekOf}{w.lastRun?` · checked ${new Date(w.lastRun).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'})}`:''}</small></h3>
    <div className="ln-tiles">
      <div className="ln-tile"><small>Chats collected</small><b>{w.chats}</b></div><div className="ln-tile"><small>Replies scored</small><b>{w.scored}</b></div>
      <div className="ln-tile"><small>Lines waiting for you</small><b>{w.waiting}</b><span>{w.approved} approved this week</span></div>
      <div className="ln-tile"><small>Your flags</small><b>{w.flags.reduce((a,f)=>a+f.count,0)}</b><span>{w.flags.length} problems</span></div>
      <div className="ln-tile"><small>Changes made</small><b>{w.versions}</b><span>trials kept or rolled back</span></div>
    </div>
    <div className="ln-actions"><button disabled={!!busy} onClick={()=>void act('run',()=>api('/api/learning/cycle/run','POST',{}))}>{busy==='run'?'Checking…':'Check now'}</button></div>
    <h3>Your to-do <small className="ln-sub">about 15 minutes a week</small></h3>
    {w.queue.length?<div className="ln-queue">{w.queue.map(q=><div key={q.id} className="ln-line">
      <small>{STEP[q.step]??q.step} · scored {Math.round(q.score*100)}{q.liked?' · 👍':''}</small>
      {q.fan.length>0&&<p className="ln-him">him: {q.fan.join(' / ')}</p>}<p className="ln-her">her: {q.her.join(' / ')}</p>
      <div className="ln-actions"><button className="primary" disabled={!!busy} onClick={()=>void act(q.id,()=>api(`/api/learning/queue/${encodeURIComponent(q.id)}`,'POST',{approve:true}))}>Add to her examples</button>
        <button disabled={!!busy} onClick={()=>void act(q.id,()=>api(`/api/learning/queue/${encodeURIComponent(q.id)}`,'POST',{approve:false}))}>Skip</button></div>
    </div>)}</div>:<p className="ln-sub">No lines waiting. Her best replies this week (he answered, he bought) show up here for you to approve.</p>}
    {w.flags.length>0&&<><p className="ln-sub">Your flags this week, by problem:</p><ul className="ln-flags">{w.flags.map(f=><li key={f.tag}><b>{f.count}</b> {f.tag}</li>)}</ul></>}
    <h3>Versions</h3>
    {c.versions.length?<table className="ln-table"><thead><tr><th>When</th><th>Prompt</th><th>What happened</th><th/></tr></thead><tbody>{c.versions.map(v=><tr key={v.id}>
      <td>{new Date(v.at).toLocaleDateString()}</td><td>{v.label}</td><td>{v.action==='adopted'?'Kept':v.action==='rolled_back'?'Rolled back':'Undone'}: {v.reason}</td>
      <td>{v.action==='adopted'&&<button disabled={!!busy} onClick={()=>void act(v.id,()=>api(`/api/learning/versions/${encodeURIComponent(v.id)}/undo`,'POST',{}))}>Undo</button>}</td></tr>)}</tbody></table>
      :<p className="ln-sub">No changes yet. A prompt on trial is kept or rolled back on its own after 7 days with 30+ replies in each group.</p>}
    <h3>Trend</h3>
    <table className="ln-table"><thead><tr><th>Week of</th><th>Replies</th><th>Answered</th><th>PPVs sold</th><th>Revenue per fan</th><th>Flags per 100</th></tr></thead><tbody>
      {c.trend.map(t=><tr key={t.week}><td>{t.week}</td><td>{t.replies}</td><td>{pct(t.answerRate)}</td><td>{pct(t.saleRate)}</td><td>${t.revenuePerFan.toFixed(2)}</td><td>{t.flagsPer100}</td></tr>)}</tbody></table>
  </>;
}

const CSS=`
.ln-card{border:1px solid var(--border);border-radius:14px;padding:18px 20px;margin:16px 0;background:var(--card);color:var(--text)}
.ln-card header{display:flex;align-items:center;gap:6px}.ln-card h2{margin:0;font-size:17px}.ln-card h3{font-size:13px;margin:16px 0 6px}.ln-card .sp{flex:1}
.ln-card header button{padding:4px 10px;border-radius:999px;border:1px solid var(--border);background:transparent;color:inherit;font-size:12px;cursor:pointer}
.ln-card header button.on{background:var(--accent);border-color:var(--accent);color:var(--accent-ink)}
.ln-sub{color:var(--muted);font-size:13px;margin:6px 0}
.ln-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin-top:8px}
.ln-tile{border:1px solid var(--border);border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:2px}
.ln-tile small,.ln-tile span{color:var(--muted);font-size:12px}.ln-tile b{font-size:18px}
.ln-card h3 small{font-weight:400;margin-left:6px}
.ln-actions{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
.ln-queue{display:flex;flex-direction:column;gap:8px}
.ln-line{border:1px solid var(--border);border-radius:12px;padding:10px 12px}.ln-line small{color:var(--muted);font-size:12px}
.ln-line p{margin:4px 0;font-size:13.5px;line-height:1.4}.ln-him{color:var(--muted)}
.ln-flags{margin:4px 0 8px;padding-left:18px;font-size:13px}
.ln-table{width:100%;border-collapse:collapse;font-size:13px}.ln-table th,.ln-table td{text-align:left;padding:6px 4px;border-top:1px solid var(--border)}
`;
