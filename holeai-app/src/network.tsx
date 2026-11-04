// Layer 3 (server/network.ts): a creator account's choice to share anonymous numbers with HoleAI (its Settings), and the pooled
// numbers the main owner sees once 3+ accounts share (Engine activity). Numbers only: never text, fans, media or one sale.
import React,{useEffect,useState} from 'react';
import {Network,ShieldCheck} from 'lucide-react';
import {api} from './api.ts';
import {CardHead} from './page-hero.tsx';

type Row={label:string;sent?:number;bought?:number;letGo?:number;count?:number};
interface Patterns {accounts:number;fans:number;offers:number;prices:Row[];heatedBeforeBuy:Row[];timeToUnlock:Row[];deals:{sent:number;bought:number}}
const pct=(a:number,b:number)=>b?`${Math.round(100*a/b)}%`:'—';

/** The numbers as small tables: buy rate per price band, heated turns before a buy, time to unlock. */
function Numbers({p}:{p:Patterns}){
  return <div className="nw-grid">
    <div><h4>Buy rate by price</h4>{p.prices.map(r=><div key={r.label} className="nw-row"><span>{r.label}</span><b>{pct(r.bought!,r.sent!)}</b><small>{r.bought}/{r.sent}</small></div>)}</div>
    <div><h4>Heated turns before</h4>{p.heatedBeforeBuy.map(r=><div key={r.label} className="nw-row"><span>{r.label}</span><b>{pct(r.bought!,(r.bought!)+(r.letGo!))}</b><small>{r.bought} bought · {r.letGo} let go</small></div>)}</div>
    <div><h4>Time to unlock</h4>{p.timeToUnlock.map(r=><div key={r.label} className="nw-row"><span>{r.label}</span><b>{r.count}</b></div>)}<div className="nw-row"><span>Deals that sold</span><b>{pct(p.deals.bought,p.deals.sent)}</b><small>{p.deals.bought}/{p.deals.sent}</small></div></div>
  </div>;
}
const STYLE=`
  #holeai-extension-host .nw-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin-top:10px}
  #holeai-extension-host .nw-grid h4{margin:0 0 6px;font-size:11.5px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
  #holeai-extension-host .nw-row{display:grid;grid-template-columns:1fr auto auto;gap:8px;align-items:baseline;padding:4px 0;font-size:12.5px;border-bottom:1px solid rgb(var(--border-rgb)/.5)}
  #holeai-extension-host .nw-row b{font-variant-numeric:tabular-nums}#holeai-extension-host .nw-row small{color:var(--muted);font-size:11px}
  #holeai-extension-host .nw-note{margin:8px 0 0;font-size:12px;color:var(--muted);line-height:1.45}
`;

/** A creator account's Settings: share anonymous numbers with HoleAI, or not (off unless its owner switches it on). */
export function ShareCard({onError}:{onError:(s:string)=>void}){
  const [d,setD]=useState<{on:boolean;tenant:boolean;mine:Patterns|null;minimum:{fans:number;offers:number}}>(),[busy,setBusy]=useState(false);
  useEffect(()=>{void api<any>('/api/network/share').then(setD).catch(()=>setD(undefined));},[]);
  if(!d?.tenant)return null;
  const set=async(on:boolean)=>{setBusy(true);try{const r=await api<{on:boolean}>('/api/network/share','PUT',{on});setD({...d,on:r.on});}catch(e){onError((e as Error).message);}finally{setBusy(false);}};
  return <section className="card"><style>{STYLE}</style><CardHead icon={<ShieldCheck size={16}/>} title="Help improve HoleAI (optional)" sub="Share anonymous numbers from your chats so the HoleAI base learns what sells and when."/>
    <label className="check"><input type="checkbox" checked={d.on} disabled={busy} onChange={e=>void set(e.target.checked)}/>Share anonymous numbers with HoleAI</label>
    <p className="nw-note">Only counts leave your account: how often each price band sells, heated turns before a buy and time to unlock, added up with other accounts. Never messages, names, fans, media or a single sale, and nothing until you have {d.minimum.fans}+ real fans and {d.minimum.offers}+ PPVs. You can switch it off any time.</p>
    {d.mine?<details><summary>What would be shared right now</summary><Numbers p={d.mine}/></details>:<p className="nw-note">Not enough of your own chats yet: nothing would be shared.</p>}
  </section>;
}

/** The main owner: the pooled numbers of the creator accounts that share them, next to his own. */
export function NetworkCard(){
  const [d,setD]=useState<{accounts:number;sharing:number;ready:boolean;minimum:number;patterns:Patterns|null;own:Patterns|null}|null>();
  useEffect(()=>{void api<any>('/api/network/patterns').then(setD).catch(()=>setD(null));},[]);
  if(!d)return null;
  return <section className="card"><style>{STYLE}</style><CardHead icon={<Network size={16}/>} title="Agency accounts: what sells" sub="Anonymous numbers from agency accounts that chose to share them, pooled. Advice for your base settings; nothing changes by itself."/>
    {d.ready&&d.patterns?<><p className="nw-note">{d.patterns.accounts} accounts · {d.patterns.fans} fans · {d.patterns.offers} PPVs</p><Numbers p={d.patterns}/></>
      :<p className="nw-note">{d.sharing} of {d.accounts} agency account{d.accounts===1?'':'s'} share{d.sharing===1?'s':''} numbers; the pooled view opens at {d.minimum}, so no single account can be picked out.</p>}
    {d.own&&<details><summary>Your own numbers</summary><Numbers p={d.own}/></details>}
  </section>;
}
