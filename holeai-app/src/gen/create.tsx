// Create (aio.fm's studio): Generate (Clone Video, Face Swap, Prompt Library, Single Image), Playground (any WaveSpeed model
// with its live fields) and Results (every run). Media comes from the Vault; results land there.
import {useEffect,useMemo,useRef,useState,type ReactNode} from 'react';
import {Sparkles,Plus,Upload,Bolt,Server,Maximize2,BookOpen,Info,Search,ChevronsUpDown,Copy,Download,RotateCcw,Trash2,ImagePlus,Film,Loader2,ChevronDown,Pencil,X} from 'lucide-react';
import {api} from '../api.ts';
import {useData,uploadFiles,toast,fail,Tile,Lightbox,PillPick,Popover,Stepper,SelectMedia,MediaThumb,mediaUrl,downloadUrl,money,useAssets,type Asset,type Character,type Job,type Prompt} from './lib.tsx';

type Tab='generate'|'playground'|'results';
const tabLink=(t:Tab)=>`#/create/${t}`;
function Tabs({tab}:{tab:Tab}){return <nav className="c-tabs">{(['generate','playground','results'] as Tab[]).map(t=><a key={t} href={tabLink(t)} className={tab===t?'on':''}>{t[0].toUpperCase()+t.slice(1)}</a>)}</nav>;}

export function Create({tab}:{tab:Tab}){
  if(tab==='results')return <Results/>;
  return tab==='playground'?<Playground/>:<GenerateTab/>;
}

// ── Models (characters) as avatars ──
const store=(k:string,v?:unknown)=>{try{if(v===undefined)return JSON.parse(localStorage.getItem(`holeai.gen.${k}`)??'null');localStorage.setItem(`holeai.gen.${k}`,JSON.stringify(v));}catch{}return null;};
function ModelAvatars({characters,selected,onChange,multi=true}:{characters:Character[];selected:string[];onChange:(ids:string[])=>void;multi?:boolean}){
  const avatars=useAssets(characters.map(c=>c.avatarId??c.referenceIds[0]).filter(Boolean) as string[]);
  return <div className="avatars">
    {characters.map(c=>{const on=selected.includes(c.id),img=avatars[c.avatarId??c.referenceIds[0]??''];
      return <button key={c.id} className={`avatar${on?' on':''}`} aria-pressed={on} title={c.name} onClick={()=>onChange(on?selected.filter(x=>x!==c.id):multi?[...selected,c.id]:[c.id])}>
        <span className="ring">{img?<img src={`${mediaUrl(img.id)}/thumb`} alt=""/>:<span className="ph"/>}</span><span>{c.name}</span></button>;})}
    <a className="avatar" href="#/models" title="Add a model" style={{textDecoration:'none'}}><span className="add"><Plus size={16}/></span><span>Add</span></a>
  </div>;
}
function useCharacters(){
  const chars=useData<Character[]>('/api/generate/characters');
  const [selected,setSelected]=useState<string[]>(()=>store('characters')??[]);
  useEffect(()=>{if(chars.data){const valid=selected.filter(id=>chars.data!.some(c=>c.id===id));if(!valid.length&&chars.data[0])setSelected([chars.data[0].id]);else if(valid.length!==selected.length)setSelected(valid);}},[chars.data]);
  useEffect(()=>{store('characters',selected);},[selected]);
  return {characters:chars.data??[],selected,setSelected};
}

// ── Media browser (right side of Generate): Feed · Generated · Uploaded · Edited ──
const SOURCES:[string,string][]=[['scraped','Feed'],['generated','Generated'],['uploaded','Uploaded'],['edited','Edited']];
function MediaBrowser({kind,setKind,lockKind,selected,onToggle,multi}:{kind:'image'|'video';setKind:(k:'image'|'video')=>void;lockKind?:boolean;selected:string[];onToggle:(a:Asset)=>void;multi:boolean}){
  const [source,setSource]=useState<string>(()=>store('source')??'uploaded');const [over,setOver]=useState(false);const [busy,setBusy]=useState('');const [view,setView]=useState<number>();
  const input=useRef<HTMLInputElement>(null);
  useEffect(()=>{store('source',source);},[source]);
  const list=useData<{total:number;items:Asset[]}>(`/api/generate/assets?source=${source}&kind=${kind}&limit=400`,[source,kind]);
  const items=list.data?.items??[];
  async function add(files:FileList|File[]){setBusy('Uploading…');try{await uploadFiles(files,source==='scraped'?'scraped':'uploaded',(d,t)=>setBusy(`Uploading ${d} of ${t}…`));if(!['scraped','uploaded'].includes(source))setSource('uploaded');await list.reload();toast('Added to your Vault');}catch(e){fail(e);}finally{setBusy('');}}
  return <section className="c-main" style={{position:'relative'}} onDragOver={e=>{e.preventDefault();setOver(true);}} onDragLeave={e=>{if(e.currentTarget===e.target)setOver(false);}} onDrop={e=>{e.preventDefault();setOver(false);void add(e.dataTransfer.files);}}>
    <header className="r-head">
      <div className="seg">{SOURCES.map(([k,l])=><button key={k} className={source===k?'on':''} onClick={()=>setSource(k)}>{l}</button>)}</div>
      <span className="sp"/>
      <button className="btn ghost" onClick={()=>input.current?.click()} title="Upload"><Upload size={14}/>{busy||'Upload'}</button>
      <input ref={input} type="file" hidden multiple accept="image/*,video/*" onChange={e=>{if(e.target.files?.length)void add(e.target.files);e.target.value='';}}/>
      <div className="seg">{(['image','video'] as const).map(k=><button key={k} disabled={lockKind&&k!==kind} className={kind===k?'on':''} onClick={()=>setKind(k)}>{k==='image'?'Images':'Videos'}</button>)}</div>
    </header>
    <div className="r-scroll">
      {items.length?<div className="grid" style={{['--cols' as any]:5}}>{items.map((a,i)=><Tile key={a.id} asset={a} on={selected.includes(a.id)} onPick={()=>onToggle(a)} onPreview={()=>setView(i)}/>)}</div>
      :<div className="empty">{list.loading?'Loading…':<><b>{source==='scraped'?'Your Feed is empty':'Nothing here yet'}</b><span>{source==='scraped'?'Drop inspiration here (photos or reels you want to recreate).':`Drop ${kind==='image'?'photos':'videos'} here or press Upload.`}</span></>}</div>}
    </div>
    {over&&<div className="drop"><span><Upload size={18}/> Drop to add to your Vault</span></div>}
    {view!==undefined&&<Lightbox items={items} index={view} onClose={()=>setView(undefined)}/>}
    {multi&&selected.length>0&&<p className="c-hint" style={{textAlign:'center',margin:'6px 0 0'}}>{selected.length} selected</p>}
  </section>;
}

// ── Prompt Library browser (right side for Prompt Library) ──
function PromptBrowser({prompts,selected,onToggle,onAll,onEdit}:{prompts:Prompt[];selected:string[];onToggle:(id:string)=>void;onAll:(ids:string[])=>void;onEdit:(p:Prompt)=>void}){
  const [mode,setMode]=useState<'sfw'|'nsfw'>('sfw');const shown=prompts.filter(p=>p.mode===mode);
  return <section className="c-main">
    <header className="r-head" style={{alignItems:'flex-start'}}>
      <div><div style={{display:'flex',alignItems:'center',gap:8}}><h2 style={{margin:0,fontSize:15}}>Prompt Library</h2><span className="tag">{shown.length}</span></div><p className="c-hint" style={{margin:'4px 0 0'}}>Select every prompt you want in this batch.</p></div>
      <span className="sp"/>
      <div className="seg" role="group" aria-label="Prompt content mode">{(['sfw','nsfw'] as const).map(m=><button key={m} className={mode===m?'on':''} onClick={()=>setMode(m)}>{m.toUpperCase()}</button>)}</div>
      <button className="btn ghost" onClick={()=>onAll(shown.map(p=>p.id))}>Select all</button>
      <button className="btn ghost" onClick={()=>onEdit({id:'new',name:'',mode,prompt:'',custom:true})}><Plus size={13}/>New prompt</button>
    </header>
    <div className="r-scroll"><div className="grid" style={{['--cols' as any]:5}}>{shown.map(p=>{const on=selected.includes(p.id);
      return <div key={p.id} className={`media${on?' on':''}`} style={{aspectRatio:'4/5'}}>
        {p.image?<img src={p.image} alt="" loading="lazy" referrerPolicy="no-referrer"/>:<div style={{display:'grid',placeItems:'center',height:'100%',color:'var(--muted)'}}><BookOpen/></div>}
        <button className="pick" aria-pressed={on} aria-label={`Toggle ${p.name}`} onClick={()=>onToggle(p.id)}/>
        <span className="check">{on&&'✓'}</span>
        <div className="tools"><button aria-label={`Edit ${p.name}`} title={p.prompt?'Edit the prompt':'Add the prompt text'} onClick={()=>onEdit(p)}><Pencil size={13}/></button></div>
        <span className="cap">{p.name}{!p.prompt&&' · needs text'}<span style={{float:'right',opacity:.7}}>{p.aspect}</span></span>
      </div>;})}</div></div>
  </section>;
}
function PromptEditor({prompt,onClose,onSaved}:{prompt:Prompt;onClose:()=>void;onSaved:()=>void}){
  const [text,setText]=useState(prompt.prompt),[name,setName]=useState(prompt.name),[aspect,setAspect]=useState(prompt.aspect??'4:5'),[busy,setBusy]=useState(false);
  async function save(){setBusy(true);try{await api(`/api/generate/prompts/${encodeURIComponent(prompt.id)}`,'PUT',{prompt:text,...(prompt.custom?{name:name||'New prompt',mode:prompt.mode,aspect}:{})});onSaved();onClose();}catch(e){fail(e);}finally{setBusy(false);}}
  return <div className="dlg-back" onMouseDown={e=>{if(e.target===e.currentTarget)onClose();}}><div className="dlg small" role="dialog" aria-label="Prompt">
    <header><h2><BookOpen size={16}/>{prompt.custom?'Prompt':prompt.name}</h2><span className="sp"/><button className="icon-btn" aria-label="Close" onClick={onClose}><X size={16}/></button></header>
    <div className="body" style={{display:'flex',flexDirection:'column',gap:10}}>
      {prompt.custom&&<input className="field" placeholder="Name" value={name} onChange={e=>setName(e.target.value)}/>}
      <textarea className="field" rows={9} placeholder="The scene, outfit, pose, light and camera. The person comes from your model's references." value={text} onChange={e=>setText(e.target.value)}/>
      {prompt.custom&&<PillPick value={aspect} onChange={setAspect} options={['1:1','4:5','3:4','2:3','9:16','16:9'].map(v=>({value:v,label:v}))}/>}
    </div>
    <footer><span className="sp"/><button className="btn ghost" onClick={onClose}>Cancel</button><button className="btn" disabled={busy||!text.trim()} onClick={()=>void save()}>Save</button></footer>
  </div></div>;
}

/** The first frame of a Vault video, saved to the Vault (Edited) as a still for Clone Video. */
async function firstFrame(id:string):Promise<string>{
  const video=document.createElement('video');video.muted=true;video.playsInline=true;video.preload='auto';video.src=mediaUrl(id);
  await new Promise<void>((ok,bad)=>{video.onloadeddata=()=>ok();video.onerror=()=>bad(new Error('Could not read that video'));});
  video.currentTime=Math.min(0.1,(video.duration||1)/10);await new Promise(ok=>{video.onseeked=ok;});
  const canvas=document.createElement('canvas');canvas.width=video.videoWidth;canvas.height=video.videoHeight;canvas.getContext('2d')!.drawImage(video,0,0);
  const blob=await new Promise<Blob>((ok,bad)=>canvas.toBlob(b=>b?ok(b):bad(new Error('Could not take the first frame')),'image/png'));
  const [frame]=await uploadFiles([new File([blob],'clip first frame.png',{type:'image/png'})],'edited');return frame.id;
}

// ── Create → Generate ──
type GenType='clone_video'|'face_swap'|'prompt_library'|'single_image';
const TYPES:{id:GenType;label:string;tag?:string;isNew?:boolean;sub:string}[]=[
  {id:'clone_video',label:'Clone Video',tag:'v2v',isNew:true,sub:'Rebuild a clip as your model: same motion, same sound'},
  {id:'face_swap',label:'Face Swap',tag:'i2i',sub:'Recreate an image with your model'},
  {id:'prompt_library',label:'Prompt Library',sub:'Generate from curated prompts'},
  {id:'single_image',label:'Single Image',tag:'i2i',sub:'Use inspiration as visual direction'}];
interface Recipes {backbones:{id:string;label:string;modelId:string;price:number}[];videoModels:{id:string;label:string;modelId:string;price:number}[]}

function GenerateTab(){
  const {characters,selected,setSelected}=useCharacters();
  const [type,setType]=useState<GenType>(()=>store('type')??'clone_video');
  const [notes,setNotes]=useState(''),[backbone,setBackbone]=useState<string>(()=>store('backbone')??'NB2.1'),[videoModel,setVideoModel]=useState('standard'),[count,setCount]=useState(1);
  const [sources,setSources]=useState<string[]>([]),[promptIds,setPromptIds]=useState<string[]>([]),[kind,setKind]=useState<'image'|'video'>('video'),[busy,setBusy]=useState(false),[editing,setEditing]=useState<Prompt>();
  const recipes=useData<Recipes>('/api/generate/recipes');const prompts=useData<Prompt[]>('/api/generate/prompts');
  useEffect(()=>{store('type',type);setSources([]);setKind(type==='clone_video'?'video':'image');},[type]);
  useEffect(()=>{store('backbone',backbone);},[backbone]);
  const bb=recipes.data?.backbones.find(b=>b.id===backbone),vm=recipes.data?.videoModels.find(v=>v.id===videoModel);
  const picked=(prompts.data??[]).filter(p=>promptIds.includes(p.id));
  const cost=type==='clone_video'?sources.length&&vm?`Estimated from ${money(vm.price*sources.length)} (Kling bills by clip length)`:'Select a source video to see cost'
    :type==='prompt_library'?`Estimated cost ${money((bb?.price??0)*picked.length*count)}`:sources.length&&bb?`Estimated cost ${money(bb.price*sources.length*count)}`:'Select an image to see cost';
  const multi=type!=='clone_video';
  const toggle=(a:Asset)=>setSources(s=>s.includes(a.id)?s.filter(x=>x!==a.id):multi?[...s,a.id].slice(-20):[a.id]);
  async function go(){
    setBusy(true);
    try{
      // Clone Video starts from the clip's first frame (her identity still is made from it): taken here, saved to the Vault as Edited.
      const frameIds=type==='clone_video'?await Promise.all(sources.map(id=>firstFrame(id))):undefined;
      const jobs=await api<Job[]>('/api/generate/compose','POST',{type,characterIds:selected,sourceIds:sources,frameIds,notes:notes||undefined,backbone,videoModel,count,promptIds});
      const bad=jobs.filter(j=>j.status==='failed');
      if(bad.length===jobs.length)fail(new Error(bad[0]?.error||'WaveSpeed refused the run'));
      else{toast(`${jobs.length-bad.length} started. They land in Results and the Vault.`);setSources([]);}
    }catch(e){fail(e);}finally{setBusy(false);}
  }
  const backboneOptions=[{value:'pose',label:'AIO Pose Swap',note:'Available when every selected model has a character LoRA',disabled:true},...(recipes.data?.backbones??[]).map(b=>({value:b.id,label:b.label,note:money(b.price)}))];
  return <div className="c-wrap">
    <aside className="c-aside">
      <Tabs tab="generate"/>
      <div className="c-form">
        <section><div className="c-label">Models</div><ModelAvatars characters={characters} selected={selected} onChange={setSelected}/>
          {!characters.length&&<p className="c-hint" style={{margin:'6px 0 0'}}>Add your model first: a name and a few photos of her.</p>}</section>
        <section><div className="c-label">Type</div><div className="tiles">{TYPES.map(t=><button key={t.id} className={`tile${type===t.id?' on':''}`} title={t.sub} onClick={()=>setType(t.id)}>
          <span className="row"><b>{t.label}</b><span style={{display:'flex',gap:4}}>{t.isNew&&<span className="tag new">NEW</span>}{t.tag&&<span className="tag">{t.tag}</span>}</span></span><small>{t.sub}</small></button>)}</div></section>
        {type==='clone_video'&&<section><div className="c-label">Video model</div><div className="pills">
          <PillPick icon={<Bolt size={13}/>} value={videoModel} onChange={setVideoModel} options={(recipes.data?.videoModels??[]).map(v=>({value:v.id,label:v.label,note:`Kling 3.0 motion control · from ${money(v.price)}`}))}/>
          <span className="pill" title="Runs bill your WaveSpeed account"><Server size={13}/>WaveSpeed</span></div></section>}
        {type==='prompt_library'?<section><div className="c-label">Prompts</div><p className="c-hint" style={{margin:0}}>{picked.filter(p=>p.mode==='sfw').length} SFW · {picked.filter(p=>p.mode==='nsfw').length} NSFW selected</p></section>
        :<section><div className="c-label">Notes</div><textarea className="field" rows={3} placeholder="Additional instructions (optional)..." value={notes} onChange={e=>setNotes(e.target.value)}/></section>}
        {(type==='face_swap'||type==='single_image'||type==='prompt_library')&&<section style={{display:'flex',alignItems:'center',gap:8,justifyContent:'space-between'}}>
          <PillPick icon={<Sparkles size={13}/>} value={backbone} onChange={setBackbone} options={backboneOptions}/>
          <span style={{display:'flex',alignItems:'center',gap:8}}>{type==='prompt_library'&&<span className="c-hint" style={{margin:0}}>Images per prompt</span>}<Stepper value={count} onChange={setCount}/></span></section>}
      </div>
      <div className="c-foot"><p className="c-cost">{cost}</p>
        <button className="primary-btn" disabled={busy||!selected.length||(type==='prompt_library'?!picked.length:!sources.length)} onClick={()=>void go()}>{busy?<Loader2 size={16} className="spin"/>:<Sparkles size={16}/>}{busy?'Generating':'Generate'}</button></div>
    </aside>
    {type==='prompt_library'
      ?<PromptBrowser prompts={prompts.data??[]} selected={promptIds} onToggle={id=>setPromptIds(s=>s.includes(id)?s.filter(x=>x!==id):[...s,id])} onAll={ids=>setPromptIds(s=>ids.every(id=>s.includes(id))?s.filter(x=>!ids.includes(x)):[...new Set([...s,...ids])])} onEdit={setEditing}/>
      :<MediaBrowser kind={kind} setKind={setKind} lockKind={type!=='clone_video'?false:true} selected={sources} onToggle={toggle} multi={multi}/>}
    {editing&&<PromptEditor prompt={editing} onClose={()=>setEditing(undefined)} onSaved={()=>void prompts.reload()}/>}
  </div>;
}

// ── Create → Playground ──
interface Param {type?:string;description?:string;default?:unknown;enum?:unknown[];minimum?:number;maximum?:number;items?:any;format?:string;maxItems?:number}
interface Model {modelId:string;label:string;group:string;type:string;basePrice:number;params:Record<string,Param>;required:string[]}
const HIDDEN=new Set(['enable_base64_output','enable_sync_mode','webhook','webhook_url','sync_mode']);
const isImageField=(k:string,p:Param)=>/(^|_)(images?|image_urls?|reference_images?|input_image|start_image|end_image|last_image|first_frame|last_frame|mask_image|face_image|source_image|target_image|ref_images?)$/.test(k)||(/image/.test(k)&&(p.type==='array'||p.format==='uri'));
const refFieldOf=(params:Record<string,Param>)=>{const lists=Object.entries(params).filter(([k,p])=>p?.type==='array'&&/(^|_)(images?|image_urls?|reference_images?|reference_image_urls?|ref_images?|input_images?)$/.test(k)).map(([k])=>k);return ['images','reference_images','image_urls','reference_image_urls'].find(k=>lists.includes(k))??lists[0];};
const isVideoField=(k:string,p:Param)=>/video/.test(k)&&(p.type==='string'||p.type==='array')&&!/duration|fps|length/.test(k);
const initials=(s:string)=>s.split(/[\s/.-]+/).filter(Boolean).slice(0,2).map(w=>w[0]).join('').toUpperCase();

function ModelPicker({value,onPick}:{value?:Model;onPick:(m:{modelId:string;label?:string})=>void}){
  const [open,setOpen]=useState(false),[q,setQ]=useState(''),[all,setAll]=useState(false);const [btn,setBtn]=useState<HTMLButtonElement|null>(null);
  const data=useData<{configured:boolean;frequentlyUsed:string[];models:Model[];all?:{modelId:string;label:string;type:string;basePrice:number}[]}>(open?`/api/generate/models${all?'?all=1':''}`:null,[open,all]);
  const match=(s:string)=>!q||s.toLowerCase().includes(q.toLowerCase());
  const groups=['Text to Image','Image to Image','Video'];
  const models=(data.data?.models??[]).filter(m=>match(m.label));
  const freq=(data.data?.frequentlyUsed??[]).map(l=>models.find(m=>m.label===l)).filter(Boolean) as Model[];
  const extra=all?(data.data?.all??[]).filter(m=>match(`${m.label} ${m.modelId}`)&&!models.some(x=>x.modelId===m.modelId)):[];
  return <div style={{display:'flex',alignItems:'center',gap:6,minWidth:0}}>
    <button ref={setBtn} type="button" className="pill model-pill" aria-haspopup="menu" onClick={()=>setOpen(o=>!o)} aria-expanded={open}><span className="tag" style={{background:'#0f5132',color:'#86efac'}}>{value?initials(value.label):'·'}</span><span className="lbl">{value?.label??'Select model'}</span><ChevronsUpDown size={13} style={{opacity:.6}}/></button>
    {value&&<a className="icon-btn" href={`https://wavespeed.ai/models/${value.modelId}`} target="_blank" rel="noopener" title="View WaveSpeed documentation" aria-label="View WaveSpeed documentation"><Info size={15}/></a>}
    <Popover anchor={btn} open={open} onClose={()=>setOpen(false)} width={780} className="pop model-pop">
      <div style={{display:'flex',gap:10,alignItems:'center',marginBottom:10}}><div style={{position:'relative',flex:1}}><Search size={13} style={{position:'absolute',left:10,top:10,color:'var(--muted)'}}/><input autoFocus className="field" style={{paddingLeft:28}} placeholder="Search models..." value={q} onChange={e=>setQ(e.target.value)}/></div>
        <label style={{display:'flex',gap:6,alignItems:'center',fontSize:12,color:'var(--muted)',whiteSpace:'nowrap'}}><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)}/>Show all WaveSpeed models</label></div>
      {!data.data?<p className="c-hint">{data.error||'Loading…'}</p>:!data.data.configured?<p className="c-hint">Add your WaveSpeed API key in <a href="#/settings">Settings</a> → Connections.</p>:<>
        {freq.length>0&&!q&&<><div className="c-label" style={{color:'#fbbf24'}}>● Frequently used</div><div className="model-cols tight" style={{marginBottom:10}}>{freq.map(m=><button key={m.modelId} className={value?.modelId===m.modelId?'on':''} onClick={()=>{onPick(m);setOpen(false);}}>{m.label}</button>)}</div></>}
        <div className="model-cols">{groups.map(g=><div key={g}><div className="c-label" style={{color:g==='Video'?'#34d058':g==='Text to Image'?'#60a5fa':'#c4b5fd'}}>● {g}</div>
          {models.filter(m=>m.group===g).map(m=><button key={m.modelId} className={value?.modelId===m.modelId?'on':''} title={m.modelId} onClick={()=>{onPick(m);setOpen(false);}}>{m.label}</button>)}</div>)}</div>
        {extra.length>0&&<><div className="c-label" style={{marginTop:10}}>All WaveSpeed models ({extra.length})</div><div className="model-cols tight">{extra.slice(0,300).map(m=><button key={m.modelId} title={`${m.type} · ${money(m.basePrice)}`} onClick={()=>{onPick({modelId:m.modelId,label:m.label});setOpen(false);}}>{m.label}<small>{m.type}</small></button>)}</div></>}
      </>}
    </Popover>
  </div>;
}

function Field({k,p,value,onChange}:{k:string;p:Param;value:unknown;onChange:(v:unknown)=>void}){
  const label=k.replace(/_/g,' ').replace(/^\w/,c=>c.toUpperCase());
  if(p.enum?.length)return <PillPick title={label} value={String(value??p.default??p.enum[0])} onChange={v=>onChange(p.type==='integer'||p.type==='number'?Number(v):v)} options={p.enum.map(o=>({value:String(o),label:k==='aspect_ratio'||k==='resolution'||k==='size'?String(o):`${label}: ${o}`}))}/>;
  if(p.type==='boolean'){const on=Boolean(value??p.default);return <button type="button" className={`pill${on?' on':''}`} title={p.description} onClick={()=>onChange(!on)}><span className="lbl">{label}</span></button>;}
  if(p.type==='integer'||p.type==='number')return <label className="pill" title={p.description}><span className="lbl">{label}</span><input type="number" style={{width:64,border:0,background:'none',outline:'none'}} min={p.minimum} max={p.maximum} value={value===undefined||value===null?'':String(value)} placeholder={p.default!==undefined?String(p.default):''} onChange={e=>onChange(e.target.value===''?undefined:Number(e.target.value))}/></label>;
  return <label className="pill" title={p.description} style={{flex:'1 1 100%'}}><span className="lbl" style={{flexShrink:0}}>{label}</span><input style={{flex:1,minWidth:0,border:0,background:'none',outline:'none'}} value={String(value??'')} placeholder={p.default!==undefined?String(p.default):''} onChange={e=>onChange(e.target.value||undefined)}/></label>;
}

function Playground(){
  const {characters,selected,setSelected}=useCharacters();
  const [model,setModel]=useState<Model>();const [values,setValues]=useState<Record<string,unknown>>({});const [media,setMedia]=useState<Record<string,string[]>>({});
  const [batch,setBatch]=useState(1),[busy,setBusy]=useState(false),[picker,setPicker]=useState<{field:string;kind:'image'|'video';multi:boolean;max:number}>(),[expanded,setExpanded]=useState(false),[library,setLibrary]=useState(false);
  const [failedOnly,setFailedOnly]=useState(false),[view,setView]=useState<'grid'|'list'>('grid'),[light,setLight]=useState<{items:Asset[];i:number}>();
  const jobs=useData<Job[]>('/api/generate/jobs');
  // Her model's reference photos (Models), added to every run that takes a list of images, like Face Swap (owner 2026-10-13).
  const refIds=[...new Set(characters.filter(c=>selected.includes(c.id)).flatMap(c=>[c.avatarId,...c.referenceIds].filter(Boolean) as string[]))].slice(0,8);
  const assetMap=useAssets([...Object.values(media).flat(),...refIds,...(jobs.data??[]).flatMap(j=>j.assetIds)]);
  const pending=(jobs.data??[]).some(j=>!['completed','failed'].includes(j.status)||(j.status==='completed'&&!j.assetIds.length&&(j.outputs?.length??0)>0));
  useEffect(()=>{if(!pending)return;const t=setInterval(()=>void jobs.reload(),4000);return()=>clearInterval(t);},[pending]);
  async function choose(m:{modelId:string;label?:string}){try{const full=await api<Model>(`/api/generate/model?id=${encodeURIComponent(m.modelId)}`);setModel({...full,label:m.label??full.label});setValues({});setMedia({});store('model',{modelId:m.modelId,label:m.label});}catch(e){fail(e);}}
  useEffect(()=>{const last=store('model');if(last?.modelId)void choose(last);},[]);
  // Use as reference (a Results card or ?ref=): into the model's image field.
  const imageField=model?Object.entries(model.params).find(([k,p])=>isImageField(k,p))?.[0]:undefined,videoField=model?Object.entries(model.params).find(([k,p])=>isVideoField(k,p))?.[0]:undefined;
  const useAsRef=(a:Asset)=>{const f=a.kind==='video'?videoField:imageField;if(!f){toast('This model takes no '+(a.kind==='video'?'video':'image'),true);return;}const multi=model!.params[f].type==='array';setMedia(m=>({...m,[f]:multi?[...new Set([...(m[f]??[]),a.id])]:[a.id]}));toast('Added as a reference');};
  const params=model?Object.entries(model.params).filter(([k])=>!HIDDEN.has(k)):[];
  const promptKey=params.find(([k])=>k==='prompt')?.[0];
  const mediaFields=params.filter(([k,p])=>isImageField(k,p)||isVideoField(k,p));
  const plain=params.filter(([k,p])=>k!==promptKey&&!isImageField(k,p)&&!isVideoField(k,p)&&k!=='negative_prompt');
  const negative=params.find(([k])=>k==='negative_prompt');
  // The field her photos go into: the model's list-of-images field, whatever WaveSpeed calls it (same rule as the server).
  const refKey=model?refFieldOf(model.params):undefined,takesImages=!!refKey,refCount=takesImages?refIds.length:0;
  const missing=model?model.required.filter(k=>{const p=model.params[k];if(isImageField(k,p)||isVideoField(k,p))return !(media[k]?.length)&&!(k===refKey&&refCount>0);const v=values[k]??p.default;return v===undefined||v==='';}):[];
  async function generate(){
    if(!model)return;setBusy(true);
    try{const assets=Object.fromEntries(Object.entries(media).filter(([,ids])=>ids.length).map(([k,ids])=>[k,model.params[k]?.type==='array'?ids:ids[0]]));
      const input=Object.fromEntries(Object.entries(values).filter(([,v])=>v!==undefined&&v!==''));
      const r=await api<Job|Job[]>('/api/generate/run','POST',{modelId:model.modelId,label:model.label,input,assets,characterIds:takesImages&&refCount?selected:[],batch});
      const list=Array.isArray(r)?r:[r];if(list.every(j=>j.status==='failed'))fail(new Error(list[0].error||'WaveSpeed refused the run'));else toast(`${list.length} started`);
      await jobs.reload();
    }catch(e){fail(e);}finally{setBusy(false);}
  }
  const runs=(jobs.data??[]).filter(j=>j.kind==='playground'&&(!failedOnly||j.status==='failed'));
  const failedCount=(jobs.data??[]).filter(j=>j.kind==='playground'&&j.status==='failed').length;
  const cards:ReactNode[]=[];const gallery:Asset[]=[];
  for(const j of runs){
    if(j.status==='failed'){cards.push(<div key={j.id} className="media failed"><b>FAILED</b><span>{/safety|nsfw|sensitive|moderation|policy/i.test(j.error??'')?'Blocked by content safety. Try a different prompt, source, or reference.':j.error||'The run failed.'}</span>
      <span style={{display:'flex',gap:6}}><button className="btn ghost" onClick={()=>void api(`/api/generate/jobs/${j.id}/retry`,'POST').then(()=>jobs.reload()).catch(fail)}><RotateCcw size={12}/>Retry</button><button className="btn ghost" onClick={()=>void api(`/api/generate/jobs/${j.id}`,'DELETE').then(()=>jobs.reload()).catch(fail)}><Trash2 size={12}/></button></span></div>);continue;}
    if(!j.assetIds.length){cards.push(<div key={j.id} className="media pending"><span><Loader2 className="spin"/><br/>{j.label}<br/>{j.status}</span></div>);continue;}
    for(const id of j.assetIds){const a=assetMap[id];if(!a)continue;const idx=gallery.push(a)-1;
      cards.push(<Tile key={id} asset={a} onPreview={()=>setLight({items:gallery,i:idx})} caption={view==='list'?j.label:undefined} actions={<>
        <button title={`Use as reference ${a.kind}`} aria-label="Use as reference" onClick={()=>useAsRef(a)}><ImagePlus size={13}/></button>
        <a title="Download" aria-label="Download" href={downloadUrl(id)}><Download size={13}/></a>
        <button title="Retry with same settings" aria-label="Retry" onClick={()=>void api(`/api/generate/jobs/${j.id}/retry`,'POST').then(()=>jobs.reload()).catch(fail)}><RotateCcw size={13}/></button>
        <button title="Delete" aria-label="Delete" onClick={()=>{if(confirm('Delete this result from the Vault?'))void api('/api/generate/assets/delete','POST',{ids:[id]}).then(()=>jobs.reload()).catch(fail);}}><Trash2 size={13}/></button></>}/>);}
  }
  return <div className="c-wrap">
    <aside className="c-aside">
      <Tabs tab="playground"/>
      <div className="c-form">
        <section><div className="c-label">Model</div><ModelPicker value={model} onPick={m=>void choose(m)}/>
          {model&&<div className="pills" style={{marginTop:8}}><span className="pill" title="Runs bill your WaveSpeed account"><Server size={13}/>WaveSpeed</span></div>}</section>
        {model&&takesImages&&<section><div className="c-label">Her model</div><ModelAvatars characters={characters} selected={selected} onChange={setSelected}/>
          <p className="c-hint">{refCount?`Her ${refCount} reference photo${refCount===1?'':'s'} go in automatically, first, like Face Swap.`:characters.length?'Pick her model to add her reference photos.':'Add her model in Models to use her reference photos.'}</p>
          {refCount>0&&<div className="slots">{refIds.map(id=>{const a=assetMap[id];return <div key={id} className="slot" title="From her model (automatic)">{a&&<MediaThumb asset={a}/>}</div>;})}</div>}</section>}
        {mediaFields.map(([k,p])=>{const video=isVideoField(k,p),multi=p.type==='array',ids=media[k]??[],max=Math.max(0,(p.maxItems??(multi?14:1))-(k===refKey?refCount:0));
          return <section key={k}><div className="c-label">{video?'Source video':k==='images'?'Image references':k.replace(/_/g,' ')}{model!.required.includes(k)&&<span style={{color:'#fbbf24'}}>*</span>}</div>
            <p className="c-hint">{p.description?.slice(0,120)||(video?'Source video to edit.':'Optional style, character, and composition references.')}</p>
            <div className="slots">{ids.map(id=>{const a=assetMap[id];return <div key={id} className={`slot${video?' tall':''}`}>{a&&<MediaThumb asset={a}/>}<button className="x" aria-label="Remove" onClick={()=>setMedia(m=>({...m,[k]:ids.filter(x=>x!==id)}))}><X size={11}/></button></div>;})}
              {ids.length<max&&<button className={`slot${video?' tall':''}`} onClick={()=>setPicker({field:k,kind:video?'video':'image',multi,max:max-ids.length})}>{video?<Film size={18}/>:<Plus size={18}/>}{video?'Select video':'Add character image'}</button>}</div></section>;})}
        {model&&promptKey&&<section><div className="c-label">Prompt{model.required.includes(promptKey)&&<span style={{color:'#fbbf24'}}>*</span>}<span className="sp"/>
          <button className="icon-btn" title="Prompt library" aria-label="Open prompt library" onClick={()=>setLibrary(true)}><BookOpen size={15}/></button>
          <button className="icon-btn" title="Expand prompt" aria-label="Open expanded prompt editor" onClick={()=>setExpanded(true)}><Maximize2 size={14}/></button></div>
          <textarea className="field" rows={4} placeholder="A woman walking through a sunlit garden, soft golden hour light..." value={String(values[promptKey]??'')} onChange={e=>setValues(v=>({...v,[promptKey]:e.target.value}))}/></section>}
        {negative&&<section><div className="c-label">Negative prompt</div><textarea className="field" rows={2} value={String(values.negative_prompt??'')} onChange={e=>setValues(v=>({...v,negative_prompt:e.target.value}))}/></section>}
        {plain.length>0&&<section><div className="c-label">Params</div><div className="pills">{plain.map(([k,p])=><Field key={k} k={k} p={p} value={values[k]} onChange={v=>setValues(s=>({...s,[k]:v}))}/>)}</div></section>}
        {model&&<section><div className="c-label">Batch count</div><PillPick icon={<ChevronDown size={0}/>} value={String(batch)} onChange={v=>setBatch(Number(v))} options={[1,2,3,4].map(n=>({value:String(n),label:String(n)}))}/></section>}
        {!model&&<div className="empty"><b>Pick a model</b>Every WaveSpeed model, with its own fields.</div>}
      </div>
      <div className="c-foot"><p className="c-cost">{model?`Estimated cost ${money(model.basePrice*batch)}, billed to your WaveSpeed account`:''}{missing.length>0&&model?` · needs ${missing.join(', ')}`:''}</p>
        <button className="primary-btn" disabled={!model||busy||missing.length>0} onClick={()=>void generate()}>{busy?<Loader2 size={16} className="spin"/>:<Sparkles size={16}/>}{busy?'Submitting…':'Generate'}</button></div>
    </aside>
    <section className="c-main">
      <header className="r-head"><button className={`pill${failedOnly?' on':''}`} role="switch" aria-checked={failedOnly} onClick={()=>setFailedOnly(f=>!f)}>Failed · {failedCount}</button><span className="sp"/>
        <div className="seg">{(['list','grid'] as const).map(v=><button key={v} className={view===v?'on':''} onClick={()=>setView(v)}>{v==='list'?'List':'Grid'}</button>)}</div></header>
      <div className="r-scroll">{cards.length?<div className="grid" style={{['--cols' as any]:view==='list'?3:5}}>{cards}</div>:<div className="empty"><b>No generations yet</b>Type a prompt and hit Generate.</div>}</div>
    </section>
    {picker&&<SelectMedia kind={picker.kind} multiple={picker.multi} max={picker.max} characters={characters} onClose={()=>setPicker(undefined)} onDone={list=>{setMedia(m=>({...m,[picker.field]:picker.multi?[...new Set([...(m[picker.field]??[]),...list.map(a=>a.id)])]:[list[0].id]}));setPicker(undefined);}}/>}
    {expanded&&promptKey&&<div className="dlg-back" onMouseDown={e=>{if(e.target===e.currentTarget)setExpanded(false);}}><div className="dlg small" role="dialog" aria-label="Prompt"><header><h2>Prompt</h2><span className="sp"/><button className="icon-btn" aria-label="Close" onClick={()=>setExpanded(false)}><X size={16}/></button></header>
      <div className="body"><textarea autoFocus className="field" rows={16} value={String(values[promptKey]??'')} onChange={e=>setValues(v=>({...v,[promptKey]:e.target.value}))}/></div><footer><span className="sp"/><button className="btn" onClick={()=>setExpanded(false)}>Done</button></footer></div></div>}
    {library&&promptKey&&<PromptPick onClose={()=>setLibrary(false)} onPick={p=>{setValues(v=>({...v,[promptKey]:p.prompt}));setLibrary(false);}}/>}
    {light&&<Lightbox items={light.items} index={light.i} onClose={()=>setLight(undefined)}/>}
  </div>;
}
function PromptPick({onClose,onPick}:{onClose:()=>void;onPick:(p:Prompt)=>void}){
  const prompts=useData<Prompt[]>('/api/generate/prompts');const [mode,setMode]=useState<'sfw'|'nsfw'>('sfw');const list=(prompts.data??[]).filter(p=>p.mode===mode&&p.prompt);
  return <div className="dlg-back" onMouseDown={e=>{if(e.target===e.currentTarget)onClose();}}><div className="dlg" role="dialog" aria-label="Prompt library">
    <header><h2><BookOpen size={16}/>Prompt library</h2><span className="sp"/><div className="seg">{(['sfw','nsfw'] as const).map(m=><button key={m} className={mode===m?'on':''} onClick={()=>setMode(m)}>{m.toUpperCase()}</button>)}</div><button className="icon-btn" aria-label="Close" onClick={onClose}><X size={16}/></button></header>
    <div className="body">{list.length?<div className="grid" style={{['--cols' as any]:5}}>{list.map(p=><button key={p.id} className="media" style={{aspectRatio:'4/5',border:0,padding:0}} onClick={()=>onPick(p)}>{p.image&&<img src={p.image} alt="" referrerPolicy="no-referrer"/>}<span className="cap">{p.name}</span></button>)}</div>
      :<div className="empty"><b>No prompts with text yet</b>Add the text to prompts in Create → Generate → Prompt Library.</div>}</div>
  </div></div>;
}

// ── Create → Results ──
const KIND_LABEL:Record<Job['kind'],string>={playground:'Playground',clone_video:'Clone Video',face_swap:'Face Swap',single_image:'Single Image',prompt_library:'Prompt Library'};
function Results(){
  const jobs=useData<Job[]>('/api/generate/jobs');const [filter,setFilter]=useState<'all'|'generate'|Job['kind']>('all'),[failedOnly,setFailedOnly]=useState(false),[open,setOpen]=useState<string>(),[light,setLight]=useState<{items:Asset[];i:number}>();
  const assetMap=useAssets((jobs.data??[]).flatMap(j=>[...j.assetIds,...j.inputAssetIds.slice(0,1)]));
  const pending=(jobs.data??[]).some(j=>!['completed','failed'].includes(j.status));
  useEffect(()=>{if(!pending)return;const t=setInterval(()=>void jobs.reload(),5000);return()=>clearInterval(t);},[pending]);
  const list=(jobs.data??[]).filter(j=>(filter==='all'||(filter==='generate'?j.kind!=='playground':j.kind===filter))&&(!failedOnly||j.status==='failed'));
  const failedCount=(jobs.data??[]).filter(j=>j.status==='failed').length;
  return <div className="res-wrap">
    <div className="res-top"><nav className="c-tabs" style={{height:36,padding:0,border:0}}>{(['generate','playground','results'] as Tab[]).map(t=><a key={t} href={tabLink(t)} className={t==='results'?'on':''}>{t[0].toUpperCase()+t.slice(1)}</a>)}</nav>
      <span style={{flex:1}}/>
      <div className="seg">{([['all','All'],['generate','Generate'],['playground','Playground'],['clone_video','Clone Video'],['face_swap','Face Swaps'],['single_image','Single Image'],['prompt_library','Prompt Library']] as [typeof filter,string][]).map(([k,l])=><button key={k} className={filter===k?'on':''} onClick={()=>setFilter(k)}>{l}</button>)}</div>
      <button className={`pill${failedOnly?' on':''}`} role="switch" aria-checked={failedOnly} onClick={()=>setFailedOnly(f=>!f)}>Failed · {failedCount}</button></div>
    <p className="c-label" style={{margin:'12px 0 0'}}>Recent generations</p>
    <div className="res-list">{list.length?list.map(j=>{const outs=j.assetIds.map(id=>assetMap[id]).filter(Boolean) as Asset[];const src=assetMap[j.inputAssetIds[0]??''];
      return <article key={j.id} className="res-row">
        <div className="res-thumbs">{outs.length?outs.slice(0,4).map((a,i)=><Tile key={a.id} asset={a} onPreview={()=>setLight({items:outs,i})}/>):src?<div className="media" style={{width:76,opacity:.5}}><MediaThumb asset={src}/></div>:<div className="media pending" style={{width:76}}>{j.status==='failed'?'—':<Loader2 className="spin" size={16}/>}</div>}</div>
        <div className="res-body">
          <div className="res-line"><span className={`badge ${j.status==='completed'?'ok':j.status==='failed'?'bad':'run'}`}>{j.status==='completed'?'COMPLETED':j.status==='failed'?'FAILED':'RUNNING'}</span>
            <button className="icon-btn" title="Retry with same settings" aria-label="Retry" onClick={()=>void api(`/api/generate/jobs/${j.id}/retry`,'POST').then(()=>{toast('Started again');void jobs.reload();}).catch(fail)}><RotateCcw size={14}/></button>
            {j.prompt&&<button className="icon-btn" title="Copy prompt" aria-label="Copy prompt" onClick={()=>{void navigator.clipboard?.writeText(j.prompt!);toast('Prompt copied');}}><Copy size={14}/></button>}
            {outs[0]&&<a className="icon-btn" title="Download" aria-label="Download" href={downloadUrl(outs[0].id)}><Download size={14}/></a>}
            <button className="icon-btn" title="Delete" aria-label="Delete" onClick={()=>{if(confirm('Delete this run and its results?'))void api(`/api/generate/jobs/${j.id}?withMedia=1`,'DELETE').then(()=>jobs.reload()).catch(fail);}}><Trash2 size={14}/></button>
            <span style={{flex:1}}/><span className="badge model">{j.label}</span></div>
          {j.status==='failed'&&<p className="res-prompt" style={{color:'#fca5a5'}}>{j.error}</p>}
          <p className={`res-prompt${open===j.id?' open':''}`}>{j.prompt||KIND_LABEL[j.kind]}</p>
          <button className="linkish" onClick={()=>setOpen(o=>o===j.id?undefined:j.id)}><ChevronDown size={12} style={{transform:open===j.id?'rotate(180deg)':''}}/>{open===j.id?'Hide details':'Show details'}</button>
          {open===j.id&&<pre className="params">{JSON.stringify({type:KIND_LABEL[j.kind],model:j.modelId,price:j.price,started:new Date(j.createdAt).toLocaleString(),input:Object.fromEntries(Object.entries(j.input).map(([k,v])=>[k,typeof v==='string'&&v.length>160?`${v.slice(0,160)}…`:v]))},null,2)}</pre>}
        </div>
      </article>;}):<div className="empty">{jobs.loading?'Loading…':<><b>No generations yet</b><span>Runs from Generate and Playground show up here.</span></>}</div>}</div>
    {light&&<Lightbox items={light.items} index={light.i} onClose={()=>setLight(undefined)}/>}
  </div>;
}
