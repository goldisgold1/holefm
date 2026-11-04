// Models (aio.fm's /studio/models): the creators you generate as. Each has a name, a cover photo and reference photos; Create
// sends the references with every run so the face, hair and body stay hers.
import {useState} from 'react';
import {Plus,X,Trash2,UserRound,ImagePlus,Star} from 'lucide-react';
import {api} from '../api.ts';
import {useData,useAssets,toast,fail,SelectMedia,MediaThumb,mediaUrl,type Character} from './lib.tsx';

export function Models(){
  const chars=useData<Character[]>('/api/generate/characters');const [edit,setEdit]=useState<Character|'new'>();
  const covers=useAssets((chars.data??[]).map(c=>c.avatarId??c.referenceIds[0]).filter(Boolean) as string[]);
  return <div className="mo-wrap">
    <header className="v-head" style={{padding:'0 0 16px'}}><div><h1>Models</h1><p>The creators you generate as. Their reference photos go with every run.</p></div><span className="sp"/>
      <button className="btn" onClick={()=>setEdit('new')}><Plus size={14}/>New model</button></header>
    <div className="mo-grid">
      {(chars.data??[]).map(c=>{const cover=covers[c.avatarId??c.referenceIds[0]??''];
        return <button key={c.id} className="mo-card" onClick={()=>setEdit(c)}><div className="img">{cover?<img src={`${mediaUrl(cover.id)}/thumb`} alt=""/>:<UserRound size={36}/>}</div>
          <div className="meta"><b>{c.name}</b><small>{c.referenceIds.length} reference photo{c.referenceIds.length===1?'':'s'}</small></div></button>;})}
      <button className="mo-card" onClick={()=>setEdit('new')}><div className="img"><Plus size={30}/></div><div className="meta"><b>Add a model</b><small>A name and a few photos of her</small></div></button>
    </div>
    {edit&&<Editor character={edit==='new'?undefined:edit} onClose={()=>setEdit(undefined)} onSaved={()=>void chars.reload()}/>}
  </div>;
}

function Editor({character,onClose,onSaved}:{character?:Character;onClose:()=>void;onSaved:()=>void}){
  const [name,setName]=useState(character?.name??''),[refs,setRefs]=useState<string[]>(character?.referenceIds??[]),[avatar,setAvatar]=useState<string|undefined>(character?.avatarId),[notes,setNotes]=useState(character?.notes??'');
  const [picking,setPicking]=useState(false),[busy,setBusy]=useState(false);const map=useAssets(refs);
  const cover=avatar&&refs.includes(avatar)?avatar:refs[0];
  async function save(){setBusy(true);try{const body={name:name.trim(),referenceIds:refs,...(cover?{avatarId:cover}:{}),...(notes.trim()?{notes:notes.trim()}:{})};
    if(character)await api(`/api/generate/characters/${character.id}`,'PATCH',body);else await api('/api/generate/characters','POST',body);toast('Saved');onSaved();onClose();}catch(e){fail(e);}finally{setBusy(false);}}
  async function remove(){if(!character||!confirm(`Delete ${character.name}? Her photos stay in the Vault.`))return;try{await api(`/api/generate/characters/${character.id}`,'DELETE');onSaved();onClose();}catch(e){fail(e);}}
  return <div className="dlg-back" onMouseDown={e=>{if(e.target===e.currentTarget)onClose();}}>
    <div className="dlg" style={{width:'min(760px,100%)'}} role="dialog" aria-label={character?character.name:'New model'}>
      <header><h2><UserRound size={16}/>{character?'Edit model':'New model'}</h2><span className="sp"/><button className="icon-btn" aria-label="Close" onClick={onClose}><X size={16}/></button></header>
      <div className="body" style={{display:'flex',flexDirection:'column',gap:14}}>
        <label><div className="c-label">Name</div><input className="field" maxLength={60} placeholder="e.g. Luna" value={name} onChange={e=>setName(e.target.value)}/></label>
        <div><div className="c-label">Reference photos<span className="sp"/><span style={{textTransform:'none',letterSpacing:0,fontWeight:400}}>{refs.length} of 14 · the star is her cover</span></div>
          <p className="c-hint">Clear photos of her face and body from a few angles. More references keep her consistent.</p>
          <div className="slots">{refs.map(id=>{const a=map[id];return <div key={id} className="slot" style={{width:104,height:130,borderStyle:'solid'}}>{a&&<MediaThumb asset={a}/>}
            <button className="x" aria-label="Remove" onClick={()=>setRefs(r=>r.filter(x=>x!==id))}><X size={11}/></button>
            <button className="x" style={{left:4,right:'auto',color:cover===id?'#fbbf24':'#fff'}} aria-label="Use as cover" title="Use as cover" onClick={()=>setAvatar(id)}><Star size={11} fill={cover===id?'#fbbf24':'none'}/></button></div>;})}
            {refs.length<14&&<button className="slot" style={{width:104,height:130}} onClick={()=>setPicking(true)}><ImagePlus size={20}/>Add photos</button>}</div></div>
        <label><div className="c-label">Notes</div><textarea className="field" rows={3} placeholder="Anything every generation should keep (tattoos, hair color, body type)…" value={notes} onChange={e=>setNotes(e.target.value)}/></label>
      </div>
      <footer>{character&&<button className="btn danger" onClick={()=>void remove()}><Trash2 size={14}/>Delete</button>}<span className="sp"/>
        <button className="btn ghost" onClick={onClose}>Cancel</button><button className="btn" style={{background:'var(--accent)',borderColor:'var(--accent)',color:'#fff'}} disabled={busy||!name.trim()} onClick={()=>void save()}>Save</button></footer>
    </div>
    {picking&&<SelectMedia kind="image" multiple max={14-refs.length} onClose={()=>setPicking(false)} onDone={list=>{setRefs(r=>[...new Set([...r,...list.map(a=>a.id)])].slice(0,14));setPicking(false);}}/>}
  </div>;
}
