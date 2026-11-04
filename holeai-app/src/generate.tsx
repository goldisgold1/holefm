// Generate mode (owner 2026-10-12: aio.fm's studio, in the hole.fm chatting theme): pick a model, fill its controls (built from
// WaveSpeed's live schema), generate, and see the results. Runs cost WaveSpeed credits, so the price shows before Generate.
import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ChevronDown,Copy,Download,RotateCcw,Search,Sparkles,X} from 'lucide-react';
import {api} from './api.ts';

interface Param {type?:string;description?:string;default?:unknown;enum?:unknown[];minimum?:number;maximum?:number;items?:any;format?:string}
interface Model {modelId:string;label:string;group:string;type:string;basePrice:number;params:Record<string,Param>;required:string[]}
interface Job {id:string;modelId:string;label:string;input:Record<string,unknown>;status:string;outputs?:string[];error?:string;price:number;createdAt:number}
// Plumbing WaveSpeed fields the creator never sets by hand.
const HIDDEN=new Set(['enable_sync_mode','enable_base64_output','enable_safety_checker','webhook','webhook_url','output_format_base64']);
const MEDIA=/(image|video|audio|mask|reference|source|url)s?$/i;
const isVideo=(u:string)=>/\.(mp4|webm|mov)(\?|$)/i.test(u);
const usd=(n:number)=>`$${n<0.1?n.toFixed(3):n.toFixed(2)}`;
const ago=(t:number)=>{const m=Math.round((Date.now()-t)/60000);return m<1?'just now':m<60?`${m} min ago`:m<1440?`${Math.round(m/60)} h ago`:`${Math.round(m/1440)} d ago`;};

export function Generate({onError}:{onError:(e:string)=>void}){
  const [tab,setTab]=useState<'playground'|'results'>('playground'),[data,setData]=useState<{configured:boolean;frequentlyUsed:string[];models:Model[];all?:{modelId:string;label:string;type:string;basePrice:number}[]}>();
  const [model,setModel]=useState<Model>(),[values,setValues]=useState<Record<string,unknown>>({}),[jobs,setJobs]=useState<Job[]>([]),[busy,setBusy]=useState(false),[picker,setPicker]=useState(false),[showAll,setShowAll]=useState(false),[view,setView]=useState<'grid'|'list'>('grid'),[failedOnly,setFailedOnly]=useState(false);
  useEffect(()=>{api(`/api/generate/models${showAll?'?all=1':''}`).then(setData).catch(e=>onError(e.message));},[showAll]);// eslint-disable-line react-hooks/exhaustive-deps
  const loadJobs=()=>api<Job[]>('/api/generate/jobs').then(setJobs).catch(e=>onError(e.message));
  useEffect(()=>{void loadJobs();},[]);// eslint-disable-line react-hooks/exhaustive-deps
  // While a run is going, results are checked every 4 seconds.
  const running=jobs.some(j=>!['completed','failed'].includes(j.status));
  useEffect(()=>{if(!running)return;const t=setInterval(()=>void loadJobs(),4000);return()=>clearInterval(t);},[running]);// eslint-disable-line react-hooks/exhaustive-deps
  async function choose(m:{modelId:string;label?:string;group?:string}){
    setPicker(false);
    const full=data?.models.find(x=>x.modelId===m.modelId)??await api<Model>(`/api/generate/model?id=${encodeURIComponent(m.modelId)}`).then(x=>({...x,label:m.label??x.label,group:m.group??x.group})).catch(e=>{onError(e.message);return undefined;});
    if(!full)return;setModel(full);setValues(Object.fromEntries(Object.entries(full.params).filter(([k,p])=>!HIDDEN.has(k)&&p.default!==undefined).map(([k,p])=>[k,p.default])));
  }
  async function generate(){
    if(!model)return;setBusy(true);
    try{const input=Object.fromEntries(Object.entries(values).filter(([,v])=>v!==''&&v!==undefined));const job=await api<Job>('/api/generate/run','POST',{modelId:model.modelId,label:model.label,input});setJobs(j=>[job,...j]);onError('');}
    catch(e){onError((e as Error).message);}finally{setBusy(false);}
  }
  const missing=model?model.required.filter(k=>values[k]===undefined||values[k]===''):[];
  const shown=jobs.filter(j=>!failedOnly||j.status==='failed'),failed=jobs.filter(j=>j.status==='failed').length;
  if(data&&!data.configured)return <main className="gen"><GenStyles/><div className="gen-empty"><Sparkles size={28}/><h2>Generate</h2><p className="muted">Add your WaveSpeed API key in Settings → Connections to use Generate.</p></div></main>;
  return <main className="gen">
    <GenStyles/>
    <aside className="gen-side">
      <div className="gen-tabs" role="tablist">{(['playground','results'] as const).map(t=><button key={t} role="tab" aria-selected={tab===t} className={tab===t?'on':''} onClick={()=>setTab(t)}>{t==='playground'?'Playground':'Results'}</button>)}</div>
      {tab==='playground'?<div className="gen-form">
        <label className="gen-label">Model</label>
        <button className="gen-model" onClick={()=>setPicker(p=>!p)}><span>{model?.label??'Select model'}</span><ChevronDown size={14}/></button>
        {model&&<p className="gen-hint">{model.type.replace(/-/g,' ')} · {usd(model.basePrice)} a run</p>}
        {model&&Object.entries(model.params).filter(([k])=>!HIDDEN.has(k)).map(([k,p])=><Field key={k} name={k} p={p} required={model.required.includes(k)} value={values[k]} onChange={v=>setValues(x=>({...x,[k]:v}))}/>)}
        <div className="gen-spacer"/>
        {model&&<p className="gen-cost">Estimated {usd(model.basePrice)} for this run</p>}
        <button className="primary gen-go" disabled={!model||busy||missing.length>0} title={missing.length?`Fill in ${missing.join(', ')}`:''} onClick={()=>void generate()}><Sparkles size={15}/>{busy?'Starting…':'Generate'}</button>
      </div>:<p className="gen-hint gen-pad">Every run you started, newest first. Open one to see its settings, copy its prompt or run it again.</p>}
    </aside>
    <section className="gen-main">
      <div className="gen-bar">
        {failed>0&&<button className={`gen-chip${failedOnly?' on':''}`} onClick={()=>setFailedOnly(f=>!f)}>Failed · {failed}</button>}
        <span className="gen-flex"/>
        <div className="gen-seg">{(['list','grid'] as const).map(v=><button key={v} className={view===v?'on':''} onClick={()=>setView(v)}>{v==='list'?'List':'Grid'}</button>)}</div>
      </div>
      {!shown.length?<div className="gen-empty"><Sparkles size={26}/><p className="muted">{jobs.length?'No failed runs.':'Pick a model, write your prompt and press Generate. Results land here.'}</p></div>
        :tab==='results'||view==='list'?<div className="gen-list">{shown.map(j=><Row key={j.id} j={j} onReuse={()=>{void choose({modelId:j.modelId,label:j.label}).then(()=>setValues(j.input));setTab('playground');}}/>)}</div>
        :<div className="gen-grid">{shown.flatMap(j=>j.outputs?.length?j.outputs.map((u,k)=><Tile key={`${j.id}:${k}`} url={u} j={j}/>):[<Tile key={j.id} j={j}/>])}</div>}
    </section>
    {picker&&data&&<Picker data={data} showAll={showAll} setShowAll={setShowAll} onPick={m=>void choose(m)} onClose={()=>setPicker(false)}/>}
  </main>;
}

function Picker({data,showAll,setShowAll,onPick,onClose}:{data:any;showAll:boolean;setShowAll:(v:boolean)=>void;onPick:(m:{modelId:string;label?:string;group?:string})=>void;onClose:()=>void}){
  const [q,setQ]=useState(''),ref=useRef<HTMLInputElement>(null);
  useEffect(()=>{ref.current?.focus();},[]);
  const match=(s:string)=>!q||s.toLowerCase().includes(q.toLowerCase());
  const groups=useMemo(()=>{
    const list:{modelId:string;label:string;group:string;basePrice:number}[]=showAll&&data.all?data.all.map((m:any)=>({...m,group:m.type.replace(/-/g,' ')})):data.models;
    const by=new Map<string,typeof list>();for(const m of list.filter(m=>match(m.label)||match(m.modelId)))by.set(m.group,[...(by.get(m.group)??[]),m]);
    return [...by.entries()];
  },[data,showAll,q]);// eslint-disable-line react-hooks/exhaustive-deps
  const frequent=(data.models as Model[]).filter(m=>data.frequentlyUsed.includes(m.label)&&match(m.label));
  return <div className="gen-pop" role="dialog" aria-label="Select model">
    <div className="gen-pop-head"><Search size={14}/><input ref={ref} placeholder="Search models…" value={q} onChange={e=>setQ(e.target.value)}/>
      <label className="gen-switch"><input type="checkbox" checked={showAll} onChange={e=>setShowAll(e.target.checked)}/>Show all WaveSpeed models</label><button className="gen-x" aria-label="Close" onClick={onClose}><X size={14}/></button></div>
    {frequent.length>0&&!showAll&&<><p className="gen-group">Frequently used</p><div className="gen-pills">{frequent.map(m=><button key={m.modelId} onClick={()=>onPick(m)}>{m.label}</button>)}</div></>}
    <div className="gen-cols">{groups.map(([g,ms])=><div key={g}><p className="gen-group">{g}</p>{ms.slice(0,showAll?60:40).map(m=><button key={m.modelId} className="gen-item" onClick={()=>onPick(m)}><span>{m.label}</span><small>{usd(m.basePrice)}</small></button>)}</div>)}</div>
  </div>;
}

function Field({name,p,required,value,onChange}:{name:string;p:Param;required:boolean;value:unknown;onChange:(v:unknown)=>void}){
  const label=<span className="gen-label">{name.replace(/_/g,' ')}{required&&<b> *</b>}</span>,tip=p.description?.slice(0,140);
  if(p.enum?.length)return <label className="gen-field" title={tip}>{label}<select value={String(value??'')} onChange={e=>onChange(e.target.value)}><option value="">—</option>{p.enum.map(o=><option key={String(o)} value={String(o)}>{String(o)}</option>)}</select></label>;
  if(p.type==='boolean')return <label className="gen-field gen-inline" title={tip}><input type="checkbox" checked={!!value} onChange={e=>onChange(e.target.checked)}/>{label}</label>;
  if(p.type==='integer'||p.type==='number')return <label className="gen-field" title={tip}>{label}<input type="number" min={p.minimum} max={p.maximum} step={p.type==='integer'?1:'any'} value={value===undefined?'':String(value)} onChange={e=>onChange(e.target.value===''?undefined:Number(e.target.value))}/>{p.minimum!==undefined&&p.maximum!==undefined&&<small>{p.minimum}–{p.maximum}</small>}</label>;
  if(p.type==='array')return <label className="gen-field" title={tip}>{label}<textarea rows={2} placeholder="One link per line" value={Array.isArray(value)?(value as string[]).join('\n'):''} onChange={e=>onChange(e.target.value.split('\n').map(s=>s.trim()).filter(Boolean))}/></label>;
  if(/prompt/i.test(name))return <label className="gen-field" title={tip}>{label}<textarea rows={name==='prompt'?5:2} placeholder={name==='prompt'?'Describe what you want…':''} value={String(value??'')} onChange={e=>onChange(e.target.value)}/></label>;
  return <label className="gen-field" title={tip}>{label}<input placeholder={MEDIA.test(name)?'Paste a link':''} value={String(value??'')} onChange={e=>onChange(e.target.value)}/></label>;
}

const STATUS:Record<string,string>={completed:'Completed',failed:'Failed',processing:'Running',created:'Queued'};
function Tile({j,url}:{j:Job;url?:string}){
  return <figure className={`gen-tile ${j.status}`}>
    {url?(isVideo(url)?<video src={url} controls muted loop playsInline/>:<a href={url} target="_blank" rel="noreferrer"><img src={url} alt={j.label} loading="lazy"/></a>)
      :<div className="gen-tile-wait">{j.status==='failed'?(j.error||'Failed'):'Generating…'}</div>}
    <figcaption><span className={`gen-badge ${j.status}`}>{STATUS[j.status]??j.status}</span><span>{j.label}</span></figcaption>
  </figure>;
}
function Row({j,onReuse}:{j:Job;onReuse:()=>void}){
  const [open,setOpen]=useState(false),prompt=String(j.input.prompt??'');
  return <div className="gen-row">
    <div className="gen-row-media">{j.outputs?.[0]?(isVideo(j.outputs[0])?<video src={j.outputs[0]} muted/>:<img src={j.outputs[0]} alt="" loading="lazy"/>):<span className="gen-thumb-empty"/>}</div>
    <div className="gen-row-main">
      <div className="gen-row-top"><span className={`gen-badge ${j.status}`}>{STATUS[j.status]??j.status}</span>
        <button title="Run again with these settings" onClick={onReuse}><RotateCcw size={13}/></button>
        {prompt&&<button title="Copy prompt" onClick={()=>void navigator.clipboard?.writeText(prompt)}><Copy size={13}/></button>}
        {j.outputs?.[0]&&<a title="Download" href={j.outputs[0]} target="_blank" rel="noreferrer"><Download size={13}/></a>}
        <span className="gen-flex"/><span className="gen-model-badge">{j.label}</span></div>
      <p className="gen-prompt">{prompt||'(no prompt)'}</p>
      {j.error&&<p className="gen-err">{j.error}</p>}
      <button className="gen-more" onClick={()=>setOpen(o=>!o)}>{open?'Hide details':'Show details'}</button>
      {open&&<pre className="gen-details">{JSON.stringify({model:j.modelId,price:usd(j.price),started:ago(j.createdAt),...j.input},null,1)}</pre>}
    </div>
  </div>;
}

function GenStyles(){
  return <style>{`
    #holeai-extension-host .gen{height:100%;display:flex;gap:12px;padding:12px;min-height:0;position:relative}
    #holeai-extension-host .gen-side{width:300px;flex-shrink:0;display:flex;flex-direction:column;border:1px solid var(--border);border-radius:12px;background:var(--panel);min-height:0}
    #holeai-extension-host .gen-tabs{display:flex;gap:2px;padding:8px;border-bottom:1px solid var(--border)}
    #holeai-extension-host .gen-tabs button{flex:1;padding:7px;border:0;border-radius:8px;background:transparent;color:var(--muted);font-weight:500;font-size:13px}
    #holeai-extension-host .gen-tabs button.on{background:var(--panel2);color:var(--text)}
    #holeai-extension-host .gen-form{flex:1;display:flex;flex-direction:column;gap:10px;padding:12px;overflow:auto}
    #holeai-extension-host .gen-label{font-size:11px;color:var(--muted);text-transform:capitalize}
    #holeai-extension-host .gen-label b{color:var(--warn)}
    #holeai-extension-host .gen-model{display:flex;align-items:center;justify-content:space-between;width:100%;padding:9px 11px;border:1px solid var(--border);border-radius:10px;background:var(--panel2);color:var(--text);font-size:13px}
    #holeai-extension-host .gen-hint{margin:-4px 0 0;font-size:11px;color:var(--faint)}
    #holeai-extension-host .gen-pad{padding:12px;margin:0}
    #holeai-extension-host .gen-field{display:flex;flex-direction:column;gap:4px;margin:0}
    #holeai-extension-host .gen-field small{font-size:10.5px;color:var(--faint)}
    #holeai-extension-host .gen-field textarea,#holeai-extension-host .gen-field input,#holeai-extension-host .gen-field select{width:100%;padding:8px 10px;border:1px solid var(--border);border-radius:10px;background:var(--panel2);color:var(--text);font-size:13px}
    #holeai-extension-host .gen-inline{flex-direction:row;align-items:center;gap:8px}
    #holeai-extension-host .gen-inline input{width:auto}
    #holeai-extension-host .gen-spacer{flex:1}
    #holeai-extension-host .gen-cost{margin:0;font-size:11px;color:var(--muted);text-align:center}
    #holeai-extension-host .gen-go{display:flex;align-items:center;justify-content:center;gap:6px;width:100%;padding:10px;border-radius:10px}
    #holeai-extension-host .gen-main{flex:1;min-width:0;display:flex;flex-direction:column;gap:10px;min-height:0}
    #holeai-extension-host .gen-bar{display:flex;align-items:center;gap:8px}
    #holeai-extension-host .gen-flex{flex:1}
    #holeai-extension-host .gen-chip{padding:4px 10px;border-radius:999px;border:1px solid var(--border);background:var(--panel);color:var(--muted);font-size:12px}
    #holeai-extension-host .gen-chip.on{border-color:var(--of-blue,#00aff0);color:var(--text)}
    #holeai-extension-host .gen-seg{display:flex;padding:2px;border:1px solid var(--border);border-radius:9px;background:var(--panel)}
    #holeai-extension-host .gen-seg button{padding:4px 10px;border:0;border-radius:7px;background:transparent;color:var(--muted);font-size:12px}
    #holeai-extension-host .gen-seg button.on{background:var(--panel2);color:var(--text)}
    #holeai-extension-host .gen-grid{flex:1;overflow:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px;align-content:start}
    #holeai-extension-host .gen-tile{margin:0;border-radius:10px;overflow:hidden;background:var(--panel);border:1px solid var(--border)}
    #holeai-extension-host .gen-tile img,#holeai-extension-host .gen-tile video{display:block;width:100%;aspect-ratio:3/4;object-fit:cover;background:#000}
    #holeai-extension-host .gen-tile-wait{aspect-ratio:3/4;display:grid;place-items:center;padding:12px;text-align:center;font-size:12px;color:var(--muted)}
    #holeai-extension-host .gen-tile figcaption{display:flex;align-items:center;gap:6px;padding:6px 8px;font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden}
    #holeai-extension-host .gen-badge{padding:1px 7px;border-radius:999px;font-size:10px;font-weight:600;letter-spacing:.02em;background:var(--panel2);color:var(--muted)}
    #holeai-extension-host .gen-badge.completed{color:var(--good)}
    #holeai-extension-host .gen-badge.failed{color:var(--danger,#ea4a5a)}
    #holeai-extension-host .gen-list{flex:1;overflow:auto;display:flex;flex-direction:column;gap:8px}
    #holeai-extension-host .gen-row{display:flex;gap:12px;padding:10px;border:1px solid var(--border);border-radius:12px;background:var(--panel)}
    #holeai-extension-host .gen-row-media img,#holeai-extension-host .gen-row-media video,#holeai-extension-host .gen-thumb-empty{display:block;width:72px;height:96px;object-fit:cover;border-radius:8px;background:var(--panel2)}
    #holeai-extension-host .gen-row-main{flex:1;min-width:0}
    #holeai-extension-host .gen-row-top{display:flex;align-items:center;gap:6px}
    #holeai-extension-host .gen-row-top button,#holeai-extension-host .gen-row-top a{display:grid;place-items:center;width:26px;height:26px;border:0;border-radius:7px;background:transparent;color:var(--muted)}
    #holeai-extension-host .gen-model-badge{font-size:11px;padding:2px 8px;border-radius:999px;background:var(--panel2);color:var(--text)}
    #holeai-extension-host .gen-prompt{margin:6px 0 0;font-size:12.5px;line-height:1.45;color:var(--text);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
    #holeai-extension-host .gen-err{margin:4px 0 0;font-size:12px;color:var(--danger,#ea4a5a)}
    #holeai-extension-host .gen-more{margin-top:4px;padding:0;border:0;background:transparent;color:var(--muted);font-size:11px}
    #holeai-extension-host .gen-details{max-height:200px;overflow:auto;font-size:11px}
    #holeai-extension-host .gen-empty{flex:1;display:grid;place-items:center;align-content:center;gap:8px;text-align:center;color:var(--muted)}
    #holeai-extension-host .gen-pop{position:absolute;left:12px;top:96px;z-index:30;width:min(860px,calc(100% - 24px));max-height:70%;overflow:auto;padding:12px;border:1px solid var(--border);border-radius:12px;background:var(--panel);box-shadow:0 12px 32px -12px #000c}
    #holeai-extension-host .gen-pop-head{display:flex;align-items:center;gap:8px;margin-bottom:8px}
    #holeai-extension-host .gen-pop-head input{flex:1;padding:7px 10px;border:1px solid var(--border);border-radius:9px;background:var(--panel2);color:var(--text)}
    #holeai-extension-host .gen-switch{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted);white-space:nowrap;margin:0}
    #holeai-extension-host .gen-x{border:0;background:transparent;color:var(--muted);padding:4px}
    #holeai-extension-host .gen-group{margin:10px 0 4px;font-size:10.5px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--of-blue,#00aff0)}
    #holeai-extension-host .gen-pills{display:flex;flex-wrap:wrap;gap:6px}
    #holeai-extension-host .gen-pills button{padding:5px 10px;border:1px solid var(--border);border-radius:999px;background:var(--panel2);color:var(--text);font-size:12px}
    #holeai-extension-host .gen-cols{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:4px 16px}
    #holeai-extension-host .gen-item{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;padding:5px 8px;border:0;border-radius:7px;background:transparent;color:var(--text);font-size:12.5px;text-align:left}
    #holeai-extension-host .gen-item:hover{background:var(--panel2)}
    #holeai-extension-host .gen-item small{color:var(--faint)}
    @media(max-width:760px){#holeai-extension-host .gen{flex-direction:column;padding:0;gap:0}#holeai-extension-host .gen-side{width:auto;border-radius:0;border-width:0 0 1px}#holeai-extension-host .gen-main{padding:8px}#holeai-extension-host .gen-pop{top:56px;left:0;width:100%;max-height:85%}#holeai-extension-host .gen-field textarea,#holeai-extension-host .gen-field input{font-size:16px}}
  `}</style>;
}
