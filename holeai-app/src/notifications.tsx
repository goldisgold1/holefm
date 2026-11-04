import {useEffect,useState} from 'react';
import {api,endpointMissing} from './api.ts';

interface TeamNotice {id:string;conversationId:string;fan:string;type:'complaint'|'service'|'custom_request'|'refund'|'safety'|'reply_review'|'whale';reason:string;serviceType?:string;ratePerMin?:number;at:number;read:boolean;}
const LABEL:Record<TeamNotice['type'],string>={whale:'Whale hand-off',reply_review:'Reply needs you',complaint:'Unhappy fan',service:'Service request',custom_request:'Custom request',refund:'Refund or chargeback',safety:'Safety stop'};

/** Escalations notify the team; the AI keeps the chat. Refunds, chargebacks and safety stops are the ones a person takes over. */
export function TeamNotifications({onError}:{onError:(s:string)=>void}){
  const [items,setItems]=useState<TeamNotice[]>(),[missing,setMissing]=useState(false);
  const load=()=>api<TeamNotice[]>('/api/notifications').then(value=>{setItems(value);setMissing(false);}).catch(e=>{if(endpointMissing(e))setMissing(true);else onError((e as Error).message);});
  useEffect(()=>{void load();const timer=setInterval(load,10000);return()=>clearInterval(timer);},[]);
  async function markRead(id:string){try{await api(`/api/notifications/${encodeURIComponent(id)}/read`,'POST',{});await load();}catch(e){onError((e as Error).message);}}
  if(missing)return null;
  const unread=(items??[]).filter(n=>!n.read).length;
  return <section className="card" aria-label="Team notifications">
    <div className="v3-heading"><h2>Team notifications</h2><span className="pill">{items===undefined?'Loading…':unread?`${unread} unread`:'All read'}</span></div>
    <p className="muted">The AI keeps the conversation. Refunds, chargebacks and safety stops are handed to a person.</p>
    {items?.length?<ul className="notice-list">{items.slice(0,50).map(n=><li key={n.id} className={n.read?'muted':''}>
      <strong>{LABEL[n.type]??n.type}</strong> · {n.fan} · {n.reason}{n.serviceType?` · ${n.serviceType}${n.ratePerMin?` ($${n.ratePerMin}/min)`:''}`:''} · <small>{new Date(n.at).toLocaleString()}</small>
      {!n.read&&<button onClick={()=>void markRead(n.id)}>Mark read</button>}
    </li>)}</ul>:items&&<p className="muted">No notifications yet.</p>}
  </section>;
}
