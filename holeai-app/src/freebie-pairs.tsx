// Vault → Free teaser (owner 2026-10-11): an item she may give away to open the selling. Freebies work in pairs: it leads to the
// PPVs from the same shoot. The AI suggests them from the descriptions; the team confirms. Without one it is never sent.
import type {Media} from '../shared/types.ts';
import {suggestPairs} from '../shared/pairs.ts';

export function FreebiePairs({item,catalog,onChange}:{item:Media;catalog:Media[];onChange:(patch:Partial<Media>)=>void}){
  const leads=item.leadsTo??[],name=(id:string)=>catalog.find(m=>m.id===id)?.name||id;
  const paid=catalog.filter(m=>m.id!==item.id&&!m.free&&!m.life&&!leads.includes(m.id));
  const suggested=item.free?suggestPairs(item,catalog).filter(m=>!leads.includes(m.id)):[];
  return <div className="freebie">
    <label className="check" title="She may give it away to open the selling (never sold); it always leads to the PPVs you pick">
      <input type="checkbox" aria-label={`Free teaser ${item.name||item.id}`} checked={!!item.free} disabled={!!item.life} onChange={e=>onChange({free:e.target.checked})}/>Free teaser</label>
    {item.free&&<div className="freebie-pairs">
      <span className="muted">Leads to:</span>
      {leads.map(id=><button key={id} type="button" className="chip on" title="Remove" onClick={()=>onChange({leadsTo:leads.filter(x=>x!==id)})}>{name(id)} ×</button>)}
      {suggested.map(m=><button key={m.id} type="button" className="chip" title="Suggested from the descriptions (same shoot): click to confirm" onClick={()=>onChange({leadsTo:[...leads,m.id]})}>+ {m.name||m.id} <em>suggested</em></button>)}
      {paid.length>0&&<select aria-label="Add a PPV it leads to" value="" onChange={e=>{if(e.target.value)onChange({leadsTo:[...leads,e.target.value]});}}>
        <option value="">Add a PPV…</option>{paid.map(m=><option key={m.id} value={m.id}>{m.name||m.id}</option>)}</select>}
      {!leads.length&&<span className="freebie-warn">Not sent until it leads to a PPV</span>}
    </div>}
  </div>;
}
