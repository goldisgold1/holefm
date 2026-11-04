// The facts engine in one fan's chat (server/facts.ts): every fact about her, ticked when she told him (and when), with
// switches: tick or untick by hand, "not with him", facts for him only, and promoting something she told him to her persona.
import {useEffect,useState} from 'react';
import {api} from './api.ts';

interface FactRow {id:string;text:string;layer:'her'|'life'|'fan';source:string;told:{at:number;by?:'ai'|'team'}|null;off:boolean}
const LAYERS:[FactRow['layer'],string][]=[['her','Her facts'],['life','Her life'],['fan','For him only']];
const ago=(at:number)=>{const s=Math.max(0,Date.now()-at)/1000;return s<3600?`${Math.max(1,Math.round(s/60))} min ago`:s<86400?`${Math.round(s/3600)} h ago`:`${Math.round(s/86400)} d ago`;};

export function FactsPanel({conversationId,onError}:{conversationId:string;onError:(e:string)=>void}){
  const [facts,setFacts]=useState<FactRow[]>(),[text,setText]=useState(''),[busy,setBusy]=useState(false);
  const run=(p:Promise<{facts:FactRow[]}>)=>{setBusy(true);p.then(r=>setFacts(r.facts)).catch(e=>onError((e as Error).message)).finally(()=>setBusy(false));};
  useEffect(()=>{setFacts(undefined);run(api(`/api/conversations/${encodeURIComponent(conversationId)}/facts`));},[conversationId]);
  const url=(id:string,extra='')=>`/api/conversations/${encodeURIComponent(conversationId)}/facts/${encodeURIComponent(id)}${extra}`;
  if(!facts)return <p className="muted">Loading facts…</p>;
  const told=facts.filter(f=>f.told).length;
  return <div className="facts-panel">
    <p className="muted">{told} of {facts.length} told to him. Ticked = she told him (by her, or ticked by the team). The AI never re-introduces a ticked fact and never uses one switched off for him.</p>
    {LAYERS.map(([layer,label])=>{const rows=facts.filter(f=>f.layer===layer);return rows.length?<section key={layer}><h4>{label}</h4><ul>
      {rows.map(f=><li key={f.id} className={f.off?'off':''}>
        <label><input type="checkbox" checked={!!f.told} disabled={busy} onChange={e=>run(api(url(f.id),'PUT',{told:e.target.checked}))}/>
          <span><b>{f.text}</b><small>{f.source}{f.told?` · told ${ago(f.told.at)}${f.told.by==='team'?' (ticked by the team)':''}`:''}</small></span></label>
        <span className="facts-actions">
          {f.layer!=='fan'&&<button disabled={busy} onClick={()=>run(api(url(f.id),'PUT',{off:!f.off}))}>{f.off?'Use with him':'Not with him'}</button>}
          {f.layer==='fan'&&f.source.startsWith('She told')&&<button disabled={busy} title="Add it to her persona for every fan" onClick={()=>run(api(url(f.id,'/promote'),'POST',{}))}>Add to her facts</button>}
          {f.layer==='fan'&&<button disabled={busy} onClick={()=>run(api(url(f.id),'DELETE'))}>Remove</button>}
        </span>
      </li>)}</ul></section>:null;})}
    <form onSubmit={e=>{e.preventDefault();if(text.trim().length<2)return;run(api(`/api/conversations/${encodeURIComponent(conversationId)}/facts`,'POST',{text:text.trim()}));setText('');}}>
      <label>A fact for him only<input value={text} maxLength={200} placeholder='e.g. she told him she is from Ohio · she calls him "cowboy"' onChange={e=>setText(e.target.value)}/></label>
      <button className="primary" disabled={busy||text.trim().length<2}>Add</button>
    </form>
  </div>;
}

export const FACTS_CSS=`
#holeai-extension-host .facts-panel h4{margin:12px 0 4px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
#holeai-extension-host .facts-panel ul{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:6px}
#holeai-extension-host .facts-panel li{display:flex;justify-content:space-between;gap:8px;align-items:flex-start;font-size:12.5px}
#holeai-extension-host .facts-panel li.off{opacity:.55}
#holeai-extension-host .facts-panel label{display:flex;gap:8px;align-items:flex-start;cursor:pointer;min-width:0}
#holeai-extension-host .facts-panel label input[type=checkbox]{margin-top:2px;flex:none}
#holeai-extension-host .facts-panel label span{display:flex;flex-direction:column;gap:1px;min-width:0}
#holeai-extension-host .facts-panel small{color:var(--muted)}
#holeai-extension-host .facts-panel .facts-actions{display:flex;flex-direction:column;gap:4px;flex:none}
#holeai-extension-host .facts-panel .facts-actions button{font-size:11px;padding:2px 8px}
#holeai-extension-host .facts-panel form{display:flex;gap:8px;align-items:flex-end;margin-top:12px}
#holeai-extension-host .facts-panel form label{flex:1;flex-direction:column;gap:4px;font-size:12px;color:var(--muted)}
#holeai-extension-host .facts-panel form input{width:100%}
`;
