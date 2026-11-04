import {useEffect,useRef,useState} from 'react';
import {api,endpointMissing} from './api.ts';

interface TodayRecord{text?:string;updatedAt?:number;}
function ageLabel(age:number){
  if(age<60_000)return 'just now';
  if(age<3_600_000){const n=Math.floor(age/60_000);return `${n} min ago`;}
  if(age<86_400_000){const n=Math.floor(age/3_600_000);return `${n} h ago`;}
  const n=Math.floor(age/86_400_000);return `${n} day${n===1?'':'s'} ago`;
}
export function TodayCard({creatorId}:{creatorId:string}){
  const [saved,setSaved]=useState<TodayRecord>(),[text,setText]=useState(''),[loading,setLoading]=useState(true),[saving,setSaving]=useState(false),[missing,setMissing]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[now,setNow]=useState(Date.now());
  const request=useRef(0);
  async function load(preserveText=false){
    const version=++request.current;setLoading(true);setError('');setNotice('');
    try{const value=await api<TodayRecord>(`/api/creators/${encodeURIComponent(creatorId)}/today`);if(version!==request.current)return;setSaved(value);if(!preserveText)setText(value.text??'');setMissing(false);}
    catch(e){if(version!==request.current)return;setMissing(endpointMissing(e));setError(endpointMissing(e)?'Today card is not available on this server yet':(e as Error).message);}
    finally{if(version===request.current)setLoading(false);}
  }
  useEffect(()=>{setSaved(undefined);setText('');void load();return()=>{request.current++;};},[creatorId]);
  useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),30_000);return()=>clearInterval(timer);},[]);
  async function save(){
    const version=++request.current;setSaving(true);setError('');setNotice('');
    try{const value=await api<TodayRecord>(`/api/creators/${encodeURIComponent(creatorId)}/today`,'PUT',{text});if(version!==request.current)return;setSaved(value);setText(value.text??'');setNow(Date.now());setNotice('Saved');setMissing(false);}
    catch(e){if(version!==request.current)return;setMissing(endpointMissing(e));setError(endpointMissing(e)?'Today card saving is not available on this server yet':(e as Error).message);}
    finally{if(version===request.current)setSaving(false);}
  }
  const timestamp=typeof saved?.updatedAt==='number'&&Number.isFinite(saved.updatedAt)?saved.updatedAt:undefined;
  const age=timestamp===undefined?undefined:Math.max(0,now-timestamp),expired=age!==undefined&&age>=86_400_000;
  return <section className="card inset today-card" aria-label="Today card">
    <div className="v3-heading"><h3>Today card</h3>{expired&&<span className="pill needs-approval">Expired</span>}</div>
    <small>Current-life facts the writer may use.</small>
    <label>What is happening today?<textarea aria-label="Today card text" maxLength={600} value={text} disabled={loading||saving||missing||!saved} onChange={e=>{setText(e.target.value);setNotice('');}} placeholder="Plans, activities or updates for today"/></label>
    <small className="v3-age" title={timestamp===undefined?undefined:new Date(timestamp).toLocaleString()}>{age===undefined?'No saved text':`Saved ${ageLabel(age)}`} · expires 24 h after saving</small>
    {expired&&<p className="muted">Save again to make this text current.</p>}
    {error&&<p className="warning" role="status">{error}</p>}
    <div className="v3-actions"><button className="primary" disabled={loading||saving||missing||!saved||text.length>600} onClick={()=>void save()}>{saving?'Saving…':'Save today card'}</button>{error&&<button disabled={loading||saving} onClick={()=>void load(saved!==undefined)}>Check again</button>}<small>{loading?'Loading…':notice||`${text.length}/600`}</small></div>
  </section>;
}
