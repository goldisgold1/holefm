// Settings → AI connection → Launch checklist (launch 2026-10-13: the owner opens the live site on the phone and sees what is left
// before real fans get AI replies). Reads the same status the cards below edit; it changes nothing itself.
import React,{useEffect,useState} from 'react';
import {Rocket} from 'lucide-react';
import {api} from './api.ts';
import {CardHead} from './page-hero.tsx';

interface Item {done:boolean;title:string;todo:string}
export function LaunchChecklist(){
  const [items,setItems]=useState<Item[]>();
  useEffect(()=>{
    let live=true;
    const load=()=>Promise.all([
      api<any>('/api/stacked/status').catch(()=>({})),
      api<any>('/api/provider').catch(()=>({})),
      api<any[]>('/api/push/devices').catch(()=>[]),
    ]).then(([st,p,devices])=>{if(!live)return;setItems([
      {done:!!st.configured,title:'Stacked connected',todo:'Paste the Stacked API key in Connections below, then reload.'},
      {done:!!(p.enabled&&(p.hasKey||p.environmentKey)),title:'AI connected',todo:'Turn "AI replies on" in Key and switch below.'},
      // Owner 2026-10-13: an empty pilot list means all her fans ("disable the pilot fan thingy"); a list is optional.
      {done:true,title:st.pilotFanUserIds?.length?`Fans: ${st.pilotFanUserIds.length} pilot fan${st.pilotFanUserIds.length===1?'':'s'}`:'Fans: all her fans',todo:''},
      {done:(st.pollSeconds??0)>0,title:`Polling${st.pollSeconds?` every ${st.pollSeconds} s`:''}`,todo:'Set polling to 15 seconds in the Stacked card, or the AI never sees their messages.'},
      {done:(devices?.length??0)>0,title:'Phone alerts',todo:'On your phone: Settings → Phone app → turn notifications on.'},
      {done:!!st.liveSend,title:'Live sending',todo:'Last step: switch Live sending on in the Stacked card. Only pilot fans get AI replies.'},
    ]);});
    void load();const t=setInterval(()=>void load(),15_000);
    return()=>{live=false;clearInterval(t);};
  },[]);
  if(!items)return null;
  const done=items.filter(x=>x.done).length;
  return <section className="card launch-check">
    <LaunchStyles/>
    <CardHead icon={<Rocket size={16}/>} title="Launch checklist" sub={done===items.length?'All set: the pilot is live.':`${done} of ${items.length} done. Real fans get AI replies only when every step is green.`}/>
    <ul className="lc-list">{items.map(x=><li key={x.title} className={x.done?'done':''}><span className="lc-mark" aria-hidden="true">{x.done?'✓':''}</span>
      <span><b>{x.title}</b>{!x.done&&<small>{x.todo}</small>}</span></li>)}</ul>
  </section>;
}
function LaunchStyles(){
  return <style>{`
    #holeai-extension-host .lc-list{list-style:none;margin:0;padding:0;display:grid;gap:8px}
    #holeai-extension-host .lc-list li{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border:1px solid var(--border);border-radius:12px;font-size:13px;line-height:1.4}
    #holeai-extension-host .lc-list li small{display:block;color:var(--muted);font-size:12px;margin-top:2px}
    #holeai-extension-host .lc-mark{flex:none;width:22px;height:22px;border-radius:50%;display:grid;place-items:center;font-size:12px;border:1.5px solid var(--border);color:#fff}
    #holeai-extension-host .lc-list li.done .lc-mark{background:#22a06b;border-color:#22a06b}
    #holeai-extension-host .lc-list li.done b{color:var(--muted);font-weight:600}
  `}</style>;
}
