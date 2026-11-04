// Vault (aio.fm's /studio/collections): every file made or uploaded in Generate. Media (All, Generations, Uploaded, Scraped,
// Edited) and Collections on the side; items grouped by day; select to download, add to a collection, assign to a model or delete.
import {useEffect,useMemo,useRef,useState,type ReactNode} from 'react';
import {LayoutGrid,Sparkles,Upload,Globe,PenLine,Plus,FolderPlus,Download,Trash2,X,Check,UserPlus,User,Folder,Pencil,Send} from 'lucide-react';
import {api} from '../api.ts';
import {useData,uploadFiles,toast,fail,Tile,Lightbox,PillPick,Popover,downloadUrl,type Asset,type Collection,type Character} from './lib.tsx';

const MEDIA:[string,string,ReactNode][]=[['all','All',<LayoutGrid size={15}/>],['generations','Generations',<Sparkles size={15}/>],['uploaded','Uploaded',<Upload size={15}/>],['scraped','Scraped',<Globe size={15}/>],['edited','Edited',<PenLine size={15}/>]];

export function Vault({route}:{route:string}){
  // #/vault/<type> or #/vault/c/<collectionId>
  const parts=route.split('/');const collectionId=parts[1]==='c'?parts[2]:undefined;const type=collectionId?'all':(parts[1]||'all');
  const [kind,setKind]=useState<'all'|'image'|'video'>('all'),[character,setCharacter]=useState('all'),[cols,setCols]=useState<number>(()=>Number(localStorage.getItem('holeai.gen.cols'))||5);
  const [addBtn,setAddBtn]=useState<HTMLButtonElement|null>(null);
  const [sel,setSel]=useState<string[]>([]),[light,setLight]=useState<number>(),[over,setOver]=useState(false),[busy,setBusy]=useState(''),[confirmDel,setConfirmDel]=useState(false),[addTo,setAddTo]=useState(false);
  const input=useRef<HTMLInputElement>(null);
  const q=`/api/generate/assets?source=${type}&kind=${kind}${collectionId?`&collection=${collectionId}`:''}${character!=='all'?`&character=${character}`:''}&limit=500`;
  const list=useData<{total:number;items:Asset[]}>(q,[q]);const colls=useData<Collection[]>('/api/generate/collections');const chars=useData<Character[]>('/api/generate/characters');
  const dest=useData<{writes:boolean;stacked:{id:string;name:string}[]}>('/api/generate/destinations');
  useEffect(()=>{setSel([]);},[q]);
  useEffect(()=>{try{localStorage.setItem('holeai.gen.cols',String(cols));}catch{}},[cols]);
  const items=list.data?.items??[];
  const days=useMemo(()=>{const m=new Map<string,Asset[]>();for(const a of items){const d=new Date(a.createdAt).toLocaleDateString(undefined,{year:'numeric',month:'long',day:'numeric'});m.set(d,[...(m.get(d)??[]),a]);}return [...m.entries()];},[items]);
  const title=collectionId?colls.data?.find(c=>c.id===collectionId)?.name??'Collection':MEDIA.find(([k])=>k===type)?.[1]??'All';
  const toggle=(id:string)=>setSel(s=>s.includes(id)?s.filter(x=>x!==id):[...s,id]);
  async function add(files:FileList|File[]){setBusy('Uploading…');try{const made=await uploadFiles(files,type==='scraped'?'scraped':'uploaded',(d,t)=>setBusy(`Uploading ${d} of ${t}…`));
    if(collectionId)await api('/api/generate/assets/collect','POST',{ids:made.map(a=>a.id),collectionId});toast(`${made.length} added`);await list.reload();void colls.reload();}catch(e){fail(e);}finally{setBusy('');}}
  async function newCollection(){const name=prompt('Collection name');if(!name?.trim())return;try{const c=await api<Collection>('/api/generate/collections','POST',{name:name.trim()});await colls.reload();location.hash=`#/vault/c/${c.id}`;}catch(e){fail(e);}}
  async function renameCollection(){if(!collectionId)return;const c=colls.data?.find(x=>x.id===collectionId);const name=prompt('Rename collection',c?.name);if(!name?.trim())return;try{await api(`/api/generate/collections/${collectionId}`,'PATCH',{name:name.trim()});void colls.reload();}catch(e){fail(e);}}
  async function deleteCollection(){if(!collectionId||!confirm('Delete this collection? Its items stay in the Vault.'))return;try{await api(`/api/generate/collections/${collectionId}`,'DELETE');await colls.reload();location.hash='#/vault/all';}catch(e){fail(e);}}
  async function remove(){try{const r=await api<{deleted:number}>('/api/generate/assets/delete','POST',{ids:sel});toast(`${r.deleted} deleted`);setSel([]);setConfirmDel(false);await list.reload();void colls.reload();}catch(e){fail(e);}}
  async function collect(id:string){try{await api('/api/generate/assets/collect','POST',{ids:sel,collectionId:id});toast('Added to the collection');setAddTo(false);void colls.reload();}catch(e){fail(e);}}
  async function uncollect(){if(!collectionId)return;try{await api('/api/generate/assets/collect','POST',{ids:sel,collectionId,remove:true});setSel([]);await list.reload();void colls.reload();}catch(e){fail(e);}}
  async function assign(charId:string){const c=chars.data?.find(x=>x.id===charId);if(!c)return;const imgs=items.filter(a=>sel.includes(a.id)&&a.kind==='image').map(a=>a.id);
    if(!imgs.length){toast('Pick photos to add to a model',true);return;}
    try{await api(`/api/generate/characters/${c.id}`,'PATCH',{referenceIds:[...new Set([...c.referenceIds,...imgs])].slice(0,14),...(c.avatarId?{}:{avatarId:imgs[0]})});toast(`Added to ${c.name}'s references`);void chars.reload();}catch(e){fail(e);}}
  // Send to the Stacked vault the chatbot sells from (a dry run while dashboard writes are off).
  async function sendStacked(pageId:string){const page=dest.data?.stacked.find(p=>p.id===pageId);if(!page||!confirm(`Send ${sel.length} item${sel.length===1?'':'s'} to ${page.name}'s Stacked vault?`))return;
    try{const r=await api<{sent:number;dryRun:boolean;failed:string[]}>('/api/generate/assets/send-stacked','POST',{ids:sel,pageId});
      toast(r.dryRun?`Dry run: ${r.sent} would go to ${page.name} (dashboard writes are off in Stacked settings)`:`${r.sent} sent to ${page.name}'s vault${r.failed.length?`, ${r.failed.length} failed: ${r.failed[0]}`:''}. Switch them on in Vault → AI selling.`,r.failed.length>0);}catch(e){fail(e);}}
  const download=()=>{for(const id of sel){const a=document.createElement('a');a.href=downloadUrl(id);a.download='';document.body.append(a);a.click();a.remove();}};
  return <div className="v-wrap">
    <nav className="v-side" aria-label="Vault">
      <div className="h">Media</div>
      {MEDIA.map(([k,l,ic])=><a key={k} href={`#/vault/${k}`} className={!collectionId&&type===k?'on':''}>{ic}{l}</a>)}
      <div className="h" style={{marginTop:18}}>Collections<button className="icon-btn" style={{width:24,height:24}} aria-label="New Collection" title="New Collection" onClick={()=>void newCollection()}><Plus size={14}/></button></div>
      {(colls.data??[]).map(c=><a key={c.id} href={`#/vault/c/${c.id}`} className={collectionId===c.id?'on':''}><Folder size={15}/>{c.name}<small>{c.count}</small></a>)}
      {colls.data&&!colls.data.length&&<p className="c-hint" style={{padding:'0 8px'}}>No collections yet.</p>}
    </nav>
    {/* Phones: the side list as a row of chips. */}
    <nav className="v-chips" aria-label="Vault (phone)">{MEDIA.map(([k,l])=><a key={k} href={`#/vault/${k}`} className={!collectionId&&type===k?'on':''}>{l}</a>)}{(colls.data??[]).map(c=><a key={c.id} href={`#/vault/c/${c.id}`} className={collectionId===c.id?'on':''}>{c.name}</a>)}<button onClick={()=>void newCollection()}>+ Collection</button></nav>
    <section className="v-main" onDragOver={e=>{e.preventDefault();setOver(true);}} onDragLeave={e=>{if(e.currentTarget===e.target)setOver(false);}} onDrop={e=>{e.preventDefault();setOver(false);void add(e.dataTransfer.files);}}>
      <header className="v-head">
        <div><h1>{title}{collectionId&&<><button className="icon-btn" aria-label="Rename" onClick={()=>void renameCollection()}><Pencil size={13}/></button><button className="icon-btn" aria-label="Delete collection" onClick={()=>void deleteCollection()}><Trash2 size={13}/></button></>}</h1>
          <p>{list.data?.total??0} items{busy?` · ${busy}`:''}</p></div>
        <span className="sp"/>
        <PillPick icon={<User size={13}/>} value={character} onChange={setCharacter} options={[{value:'all',label:'All models'},...(chars.data??[]).map(c=>({value:c.id,label:c.name}))]}/>
        <div className="seg">{([['all','All'],['image','Photos'],['video','Videos']] as const).map(([k,l])=><button key={k} className={kind===k?'on':''} onClick={()=>setKind(k)}>{l}</button>)}</div>
        <button className="btn ghost" title="Upload" onClick={()=>input.current?.click()}><Upload size={14}/>Upload</button>
        <input ref={input} type="file" hidden multiple accept="image/*,video/*,audio/*" onChange={e=>{if(e.target.files?.length)void add(e.target.files);e.target.value='';}}/>
        <label style={{display:'flex',alignItems:'center',gap:6,color:'var(--muted)'}} title="Grid columns"><LayoutGrid size={14}/><input type="range" aria-label="Grid columns" min={2} max={8} value={cols} onChange={e=>setCols(Number(e.target.value))}/></label>
      </header>
      <div className="v-body">
        {days.length?days.map(([day,list])=>{const all=list.every(a=>sel.includes(a.id));
          return <section key={day} className="day"><h3><button className={`box${all?' on':''}`} role="checkbox" aria-checked={all} aria-label={`Select all from ${day}`} onClick={()=>setSel(s=>all?s.filter(id=>!list.some(a=>a.id===id)):[...new Set([...s,...list.map(a=>a.id)])])}>{all&&<Check size={12}/>}</button>{day}<small>{list.length} items</small></h3>
            <div className="grid" style={{['--cols' as any]:cols}}>{list.map(a=><Tile key={a.id} asset={a} square={cols>5} on={sel.includes(a.id)} onPick={()=>toggle(a.id)} onPreview={()=>setLight(items.indexOf(a))}
              actions={<a title="Download" aria-label="Download" href={downloadUrl(a.id)}><Download size={13}/></a>}/>)}</div></section>;})
        :<div className="empty" style={{marginTop:20}}>{list.loading?'Loading…':<><b>Nothing here yet</b><span>Drop photos or videos anywhere here, or press Upload. Everything you generate lands here too.</span></>}</div>}
        {sel.length>0&&<div className="selbar" role="region" aria-label="Bulk actions">
          <PillPick icon={<UserPlus size={13}/>} value="" onChange={id=>void assign(id)} options={[{value:'',label:'Add to a model',disabled:true},...(chars.data??[]).map(c=>({value:c.id,label:c.name,note:'as reference photos'}))]}/>
          {!!dest.data?.stacked.length&&<PillPick icon={<Send size={13}/>} value="" onChange={id=>void sendStacked(id)} options={[{value:'',label:'Send to Stacked vault',disabled:true},...dest.data.stacked.map(p=>({value:p.id,label:p.name,note:dest.data!.writes?'uploads to her vault':'dry run: dashboard writes are off'}))]}/>}
          <button className="btn" onClick={download}><Download size={14}/>Download</button>
          <div><button ref={setAddBtn} className="btn" onClick={()=>setAddTo(o=>!o)}><FolderPlus size={14}/>Add to</button>
            <Popover anchor={addBtn} open={addTo} onClose={()=>setAddTo(false)}>{(colls.data??[]).map(c=><button key={c.id} onClick={()=>void collect(c.id)}>{c.name}</button>)}
              <button onClick={()=>void (async()=>{const name=prompt('New collection');if(!name?.trim())return;try{const c=await api<Collection>('/api/generate/collections','POST',{name:name.trim()});await collect(c.id);void colls.reload();}catch(e){fail(e);}})()}><Plus size={13}/>New collection</button></Popover></div>
          {collectionId&&<button className="btn" onClick={()=>void uncollect()}>Remove from collection</button>}
          {confirmDel?<><button className="btn danger" onClick={()=>void remove()}>Confirm delete</button><button className="btn ghost" onClick={()=>setConfirmDel(false)}>Cancel</button></>
            :<button className="btn danger" aria-label={`Delete ${sel.length} selected`} onClick={()=>setConfirmDel(true)}><Trash2 size={14}/></button>}
          <button className="btn ghost" aria-label="Clear selection" onClick={()=>setSel([])}>{sel.length} selected<X size={13}/></button>
        </div>}
      </div>
      {over&&<div className="drop"><span><Upload size={18}/> Drop to add to your Vault</span></div>}
    </section>
    {light!==undefined&&<Lightbox items={items} index={light} onClose={()=>setLight(undefined)}/>}
  </div>;
}
