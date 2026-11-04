// Generate mode: shared pieces (types, data, media tiles, the lightbox, the Select Image / Select Video window, pickers).
import {useCallback,useEffect,useLayoutEffect,useRef,useState,type ReactNode} from 'react';
import {createPortal} from 'react-dom';
import {Check,ChevronDown,Download,Film,FolderOpen,Image as ImageIcon,Play,Rss,Sparkles,Upload,Users,X,ZoomIn,ChevronLeft,ChevronRight} from 'lucide-react';
import {api,csrfToken} from '../api.ts';

export type Kind='image'|'video'|'audio';
export interface Asset {id:string;kind:Kind;source:'generated'|'uploaded'|'scraped'|'edited';name:string;mime:string;ext:string;size:number;width?:number;height?:number;createdAt:number;
  jobId?:string;modelId?:string;modelLabel?:string;prompt?:string;characterIds:string[];collectionIds:string[];thumb?:boolean}
export interface Collection {id:string;name:string;createdAt:number;count:number}
export interface Character {id:string;name:string;avatarId?:string;referenceIds:string[];notes?:string;createdAt:number}
export interface Job {id:string;kind:'playground'|'clone_video'|'face_swap'|'single_image'|'prompt_library';modelId:string;label:string;input:Record<string,unknown>;inputAssetIds:string[];
  characterIds:string[];prompt?:string;status:string;outputs?:string[];assetIds:string[];error?:string;price:number;createdAt:number;updatedAt:number;batch?:string}
export interface Prompt {id:string;name:string;mode:'sfw'|'nsfw';aspect?:string;image?:string;prompt:string;custom?:boolean}

export const mediaUrl=(id:string)=>`/api/generate/media/${encodeURIComponent(id)}`;
export const thumbUrl=(a:Pick<Asset,'id'|'kind'|'thumb'>)=>a.kind==='image'&&a.thumb?`${mediaUrl(a.id)}/thumb`:mediaUrl(a.id);
export const downloadUrl=(id:string)=>`${mediaUrl(id)}?download=1`;
export const money=(n:number)=>`$${n<1?n.toFixed(3).replace(/0$/,''):n.toFixed(2)}`;
export const done=(s:string)=>s==='completed';
export const failed=(s:string)=>s==='failed';

/** Loads a JSON route and reloads on demand. */
export function useData<T>(path:string|null,deps:unknown[]=[]){
  const [data,setData]=useState<T>();const [error,setError]=useState('');const [loading,setLoading]=useState(false);
  const load=useCallback(async()=>{if(!path)return;setLoading(true);try{setData(await api<T>(path));setError('');}catch(e){setError((e as Error).message);}finally{setLoading(false);}},[path]);
  useEffect(()=>{void load();},[load,...deps]);
  return {data,error,loading,reload:load,setData};
}

/** Uploads files into the Vault (one request each, as they are), returning the new assets. */
export async function uploadFiles(files:File[]|FileList,source:'uploaded'|'scraped'|'edited'='uploaded',onProgress?:(done:number,total:number)=>void){
  const list=[...files].filter(f=>/^(image|video|audio)\//.test(f.type)||/\.(jpe?g|png|webp|gif|avif|heic|mp4|mov|webm|m4v|mp3|wav|m4a)$/i.test(f.name));
  const out:Asset[]=[];
  for(const [i,f] of list.entries()){
    const res=await fetch(`/api/generate/assets/upload?source=${source}`,{method:'POST',credentials:'same-origin',body:f,
      headers:{'Content-Type':'application/octet-stream','X-HoleAI-CSRF':csrfToken(),'X-File-Name':encodeURIComponent(f.name||'upload'),'X-File-Type':f.type||''}});
    const j=await res.json().catch(()=>({}));if(!res.ok)throw new Error(j.error||`Upload failed (${res.status})`);
    out.push(j);onProgress?.(i+1,list.length);
  }
  return out;
}

// ── Toast ──
let pushToast:(text:string,bad?:boolean)=>void=()=>{};
export const toast=(text:string,bad=false)=>pushToast(text,bad);
export function Toasts(){
  const [t,setT]=useState<{text:string;bad:boolean}>();const timer=useRef<number|undefined>(undefined);
  pushToast=(text,bad=false)=>{setT({text,bad});window.clearTimeout(timer.current);timer.current=window.setTimeout(()=>setT(undefined),bad?7000:3500);};
  return t?<div className={`toast${t.bad?' bad':''}`} role="status">{t.text}</div>:null;
}
export const fail=(e:unknown)=>toast((e as Error).message||'Something went wrong',true);

// ── Media tile ──
export function MediaThumb({asset}:{asset:Pick<Asset,'id'|'kind'|'thumb'|'name'>}){
  return asset.kind==='video'?<video src={`${mediaUrl(asset.id)}#t=0.1`} muted playsInline preload="metadata"/>:asset.kind==='audio'?<div style={{display:'grid',placeItems:'center',height:'100%'}}>♪</div>:<img src={thumbUrl(asset)} alt="" loading="lazy"/>;
}
export function Tile({asset,on,onPick,onPreview,actions,square,caption}:{asset:Asset;on?:boolean;onPick?:()=>void;onPreview?:()=>void;actions?:ReactNode;square?:boolean;caption?:string}){
  return <div className={`media${square?' square':''}${on?' on':''}`}>
    <MediaThumb asset={asset}/>
    {onPick&&<button className="pick" aria-pressed={!!on} aria-label={`${on?'Deselect':'Select'} ${asset.name}`} onClick={onPick}/>}
    {onPick&&<span className="check">{on&&<Check size={13}/>}</span>}
    <div className="tools">{onPreview&&<button aria-label="Preview" title="Preview" onClick={onPreview}><ZoomIn size={14}/></button>}{actions}</div>
    {asset.kind==='video'&&<span className="dur"><Play size={9}/>video</span>}
    {caption&&<span className="cap">{caption}</span>}
  </div>;
}

// ── Lightbox ──
export function Lightbox({items,index,onClose}:{items:Asset[];index:number;onClose:()=>void}){
  const [i,setI]=useState(index);const a=items[i];
  useEffect(()=>{const key=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose();if(e.key==='ArrowRight')setI(x=>Math.min(items.length-1,x+1));if(e.key==='ArrowLeft')setI(x=>Math.max(0,x-1));};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);},[items.length,onClose]);
  if(!a)return null;
  return <div className="light" role="dialog" aria-label={a.name} onClick={onClose}>
    <div onClick={e=>e.stopPropagation()}>{a.kind==='video'?<video src={mediaUrl(a.id)} controls autoPlay playsInline/>:<img src={mediaUrl(a.id)} alt={a.name}/>}</div>
    <div className="bar" onClick={e=>e.stopPropagation()}><a href={downloadUrl(a.id)} aria-label="Download" title="Download"><Download size={17}/></a><button aria-label="Close" onClick={onClose}><X size={17}/></button></div>
    {i>0&&<button className="nav" style={{left:16}} aria-label="Previous" onClick={e=>{e.stopPropagation();setI(i-1);}}><ChevronLeft/></button>}
    {i<items.length-1&&<button className="nav" style={{right:16}} aria-label="Next" onClick={e=>{e.stopPropagation();setI(i+1);}}><ChevronRight/></button>}
  </div>;
}

// ── Pill picker (aio.fm's params) ──
/** A menu opened from a button, drawn above the page (never cut off by a scrolling panel): below the button, or above when
 *  there is no room; closes on a click outside, Escape, scroll or resize. */
export function Popover({anchor,open,onClose,width,children,className='pop'}:{anchor:HTMLElement|null;open:boolean;onClose:()=>void;width?:number;children:ReactNode;className?:string}){
  const ref=useRef<HTMLDivElement>(null);const [pos,setPos]=useState<{left:number;top?:number;bottom?:number;maxHeight:number}>();
  useLayoutEffect(()=>{
    if(!open||!anchor)return;
    const place=()=>{const r=anchor.getBoundingClientRect(),w=Math.min(width??Math.max(r.width,180),innerWidth-16),below=innerHeight-r.bottom-12,above=r.top-12;
      const left=Math.max(8,Math.min(r.left,innerWidth-w-8));
      setPos(below>=Math.min(320,above)?{left,top:r.bottom+6,maxHeight:Math.max(160,below)}:{left,bottom:innerHeight-r.top+6,maxHeight:Math.max(160,above)});};
    place();
    const off=(e:Event)=>{if(e.type==='mousedown'&&(ref.current?.contains(e.target as Node)||anchor.contains(e.target as Node)))return;if(e.type==='scroll'&&ref.current?.contains(e.target as Node))return;onClose();};
    const key=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose();};
    document.addEventListener('mousedown',off);window.addEventListener('scroll',off,true);window.addEventListener('resize',place);document.addEventListener('keydown',key);
    return()=>{document.removeEventListener('mousedown',off);window.removeEventListener('scroll',off,true);window.removeEventListener('resize',place);document.removeEventListener('keydown',key);};
  },[open,anchor,width]);
  if(!open||!pos)return null;
  return createPortal(<div ref={ref} className={className} role="menu" style={{position:'fixed',left:pos.left,top:pos.top,bottom:pos.bottom,maxHeight:pos.maxHeight,width:width?Math.min(width,innerWidth-16):undefined,minWidth:anchor?Math.max(anchor.getBoundingClientRect().width,180):undefined}}>{children}</div>,document.body);
}

// ── Pill picker (aio.fm's params) ──
export function PillPick({icon,value,options,onChange,title}:{icon?:ReactNode;value:string;options:{value:string;label:string;note?:string;disabled?:boolean}[];onChange:(v:string)=>void;title?:string}){
  const [open,setOpen]=useState(false);const [btn,setBtn]=useState<HTMLButtonElement|null>(null);
  const cur=options.find(o=>o.value===value);
  return <>
    <button ref={setBtn} type="button" className="pill" title={title} onClick={()=>setOpen(o=>!o)} aria-expanded={open} aria-haspopup="menu">{icon}<span className="lbl">{cur?.label??value}</span><ChevronDown size={12} style={{opacity:.6}}/></button>
    <Popover anchor={btn} open={open} onClose={()=>setOpen(false)}>{options.map(o=><button key={o.value} type="button" role="menuitem" className={o.value===value?'on':''} disabled={o.disabled} onClick={()=>{onChange(o.value);setOpen(false);}}>
      <span style={{flex:1}}>{o.label}{o.note&&<small>{o.note}</small>}</span>{o.value===value&&<Check size={13}/>}</button>)}</Popover>
  </>;
}
export function Stepper({value,min=1,max=8,onChange}:{value:number;min?:number;max?:number;onChange:(n:number)=>void}){
  return <div className="stepper"><button type="button" aria-label="Fewer" onClick={()=>onChange(Math.max(min,value-1))}>−</button><span>{value}</span><button type="button" aria-label="More" onClick={()=>onChange(Math.min(max,value+1))}>+</button></div>;
}

// ── Select Image / Select Video (aio.fm): References · Generations · Uploads · Feed · Collections ──
type Tab='references'|'generated'|'uploaded'|'scraped'|'collections';
export function SelectMedia({kind,multiple,max=14,onClose,onDone,characters=[]}:{kind:'image'|'video';multiple?:boolean;max?:number;onClose:()=>void;onDone:(a:Asset[])=>void;characters?:Character[]}){
  const [tab,setTab]=useState<Tab>(kind==='image'&&characters.length?'references':'generated');const [q,setQ]=useState('');const [picked,setPicked]=useState<Asset[]>([]);
  const [collection,setCollection]=useState<string>();const [over,setOver]=useState(false);const [busy,setBusy]=useState('');const input=useRef<HTMLInputElement>(null);
  const source=tab==='collections'||tab==='references'?'all':tab;
  const list=useData<{total:number;items:Asset[]}>(`/api/generate/assets?kind=${kind}&source=${source}${collection&&tab==='collections'?`&collection=${collection}`:''}&limit=400`,[tab,collection]);
  const cols=useData<Collection[]>(tab==='collections'?'/api/generate/collections':null,[tab]);
  const refIds=new Set(characters.flatMap(c=>[c.avatarId,...c.referenceIds].filter(Boolean) as string[]));
  const items=(list.data?.items??[]).filter(a=>(tab!=='references'||refIds.has(a.id))&&(!q||`${a.name} ${a.prompt??''}`.toLowerCase().includes(q.toLowerCase())));
  const toggle=(a:Asset)=>setPicked(p=>p.some(x=>x.id===a.id)?p.filter(x=>x.id!==a.id):multiple?p.length<max?[...p,a]:p:[a]);
  async function add(files:FileList|File[]){setBusy('Uploading…');try{const made=await uploadFiles(files);made.filter(a=>a.kind===kind).forEach(toggle);setTab('uploaded');await list.reload();}catch(e){fail(e);}finally{setBusy('');}}
  useEffect(()=>{const paste=(e:ClipboardEvent)=>{const f=[...(e.clipboardData?.files??[])];if(f.length)void add(f);};window.addEventListener('paste',paste);return()=>window.removeEventListener('paste',paste);});
  const tabs:[Tab,string,ReactNode][]=[...(kind==='image'?[['references','References',<ImageIcon size={14}/>] as [Tab,string,ReactNode]]:[]),['generated','Generations',<Sparkles size={14}/>],['uploaded','Uploads',<Upload size={14}/>],['scraped','Feed',<Rss size={14}/>],['collections','Collections',<FolderOpen size={14}/>]];
  return <div className="dlg-back" onMouseDown={e=>{if(e.target===e.currentTarget)onClose();}}>
    <div className="dlg" role="dialog" aria-label={kind==='image'?'Select Image':'Select Video'}>
      <header><h2>{kind==='image'?<ImageIcon size={16}/>:<Film size={16}/>}{kind==='image'?'Select Image':'Select Video'}</h2><span className="sp"/><button className="icon-btn" aria-label="Close" onClick={onClose}><X size={16}/></button></header>
      <p className="sub">Choose from {kind==='image'?'references, ':''}generations, uploads, feed, or collections.</p>
      <div className="tabs">{tabs.map(([k,l,ic])=><button key={k} className={tab===k?'on':''} onClick={()=>{setTab(k);setCollection(undefined);}}>{ic}{l}</button>)}</div>
      <div className="body">
        <div className={`dropzone${over?' over':''}`} onClick={()=>input.current?.click()} onDragOver={e=>{e.preventDefault();setOver(true);}} onDragLeave={()=>setOver(false)} onDrop={e=>{e.preventDefault();setOver(false);void add(e.dataTransfer.files);}}>
          <Upload size={15}/>{busy||`Drop ${kind==='image'?'an image':'a video'} here, browse files${kind==='image'?', or paste an image':''}`}
          <input ref={input} type="file" hidden multiple accept={kind==='image'?'image/*':'video/*'} onChange={e=>{if(e.target.files?.length)void add(e.target.files);e.target.value='';}}/>
        </div>
        {tab==='collections'&&!collection?<div className="grid" style={{['--cols' as any]:5}}>{(cols.data??[]).map(c=><button key={c.id} className="tile" onClick={()=>setCollection(c.id)}><b>{c.name}</b><small>{c.count} items</small></button>)}
          {cols.data&&!cols.data.length&&<div className="empty" style={{gridColumn:'1/-1'}}><b>No collections yet</b>Make one in the Vault.</div>}</div>
        :<><div style={{display:'flex',gap:8,alignItems:'center',marginBottom:10}}>
            <input className="field" style={{maxWidth:240}} placeholder="Search filename or prompt…" value={q} onChange={e=>setQ(e.target.value)}/>
            {collection&&<button className="btn ghost" onClick={()=>setCollection(undefined)}>All collections</button>}
          </div>
          <p className="c-hint" style={{margin:'0 0 10px'}}>Showing {items.length} of {list.data?.total??0} matching items</p>
          {items.length?<div className="grid" style={{['--cols' as any]:6}}>{items.map(a=><Tile key={a.id} asset={a} on={picked.some(x=>x.id===a.id)} onPick={()=>toggle(a)}/>)}</div>
          :<div className="empty">{list.loading?'Loading…':tab==='references'?<><b>No reference photos yet</b><span><Users size={13}/> Add them to a model in Models.</span></>:<><b>Nothing here yet</b>Drop or upload a file above.</>}</div>}</>}
      </div>
      <footer><span className="c-hint" style={{margin:0}}>{picked.length?`${picked.length} selected`:multiple?`Pick up to ${max}.`:'Pick one.'}</span><span className="sp"/>
        <button className="btn ghost" onClick={onClose}>Cancel</button><button className="btn" style={{background:'var(--accent)',borderColor:'var(--accent)',color:'#fff'}} disabled={!picked.length} onClick={()=>onDone(picked)}>{multiple?`Add ${picked.length||''}`:'Select'}</button></footer>
    </div>
  </div>;
}

/** Fetches a few assets by id (for slots and avatars). */
export function useAssets(ids:string[]){
  const [map,setMap]=useState<Record<string,Asset>>({});const key=ids.join(',');
  useEffect(()=>{if(!ids.length)return;let live=true;api<{items:Asset[]}>('/api/generate/assets?limit=500').then(r=>{if(live)setMap(Object.fromEntries(r.items.map(a=>[a.id,a])));}).catch(()=>{});return()=>{live=false;};},[key]);
  return map;
}
