// Vault → item details (owner 2026-10-12: "click over and it pops up, auto describe or adjust the context to be accurate").
// Her drop captions, nudges and payoffs are written from an item's description, details and hooks (server/writer.ts), script
// steps included, so the team can read them here, have the vision model read the item again, or correct them by hand.
// Opened from Vault → AI selling, the vault picker and Script Center's media (through the bridge, public/holeai-bridge.js).
import React,{useEffect,useRef,useState} from 'react';
import {Sparkles,X} from 'lucide-react';
import {api} from './api.ts';
import type {Media} from '../shared/types.ts';

const FACTS=[['outfit','Outfit','e.g. red lace lingerie, or nothing'],['setting','Setting','e.g. bedroom mirror at night'],['action','What she does','e.g. slow turn, takes the top off'],['mood','Mood','e.g. sultry, playful, cozy']] as const;
const HEAT=[[1,'Soft'],[2,'Spicy'],[3,'Explicit']] as const;
type Form={name:string;heat:number;description:string;facts:Record<string,string>;hooks:string[]};
const formOf=(m:Media):Form=>({name:m.name??'',heat:m.heat||1,description:m.description??'',facts:Object.fromEntries(FACTS.map(([k])=>[k,m.facts?.[k]??''])),hooks:[0,1,2].map(i=>m.hooks?.[i]??'')});
const describable=(m:Media)=>m.platform==='stacked'&&!!(m.thumb||m.type==='video');

export function AssetDetails({accountId,mediaId,preview,onClose,onSaved,onError}:{accountId:string;mediaId:string;preview?:{thumb?:string;url?:string;video?:boolean};onClose:()=>void;onSaved?:(item:Media)=>void;onError:(s:string)=>void}){
  const ref=useRef<HTMLDialogElement>(null),base=`/api/creators/${encodeURIComponent(accountId)}/catalog`;
  const [item,setItem]=useState<Media|null>(),[form,setForm]=useState<Form>(),[busy,setBusy]=useState<''|'saving'|'describing'>(''),[note,setNote]=useState('');
  useEffect(()=>{const node=ref.current;node?.showModal();return()=>node?.close();},[]);
  useEffect(()=>{let live=true;
    api<Media[]>(base).then(list=>{if(!live)return;const m=list.find(x=>x.id===mediaId)??null;setItem(m);if(m)setForm(formOf(m));}).catch(e=>{if(live){setItem(null);onError((e as Error).message);}});
    return()=>{live=false;};},[base,mediaId]);// eslint-disable-line react-hooks/exhaustive-deps
  const dirty=!!item&&!!form&&JSON.stringify(form)!==JSON.stringify(formOf(item));
  const set=(patch:Partial<Form>)=>setForm(f=>f&&{...f,...patch});
  // A rewritten description: the details were read for the old one.
  const stale=!!item&&!!form&&form.description.trim()!==(item.description??'').trim()&&(Object.values(form.facts).some(Boolean)||form.hooks.some(Boolean));
  async function describe(){
    if(dirty&&!window.confirm('Auto describe replaces what is written here. Continue?'))return;
    setBusy('describing');setNote('');
    try{const m=await api<Media>(`${base}/${encodeURIComponent(mediaId)}/describe`,'POST',{});setItem(m);setForm(formOf(m));setNote('Read again and saved. Fix anything that is wrong, then Save.');onSaved?.(m);}
    catch(e){onError((e as Error).message);}finally{setBusy('');}
  }
  async function save(){
    if(!form)return;setBusy('saving');
    try{
      const m=await api<Media>(`${base}/${encodeURIComponent(mediaId)}`,'PATCH',{name:form.name.trim(),heat:form.heat,description:form.description.trim(),
        facts:Object.fromEntries(Object.entries(form.facts).map(([k,v])=>[k,v.trim()]).filter(([,v])=>v)),hooks:form.hooks.map(h=>h.trim()).filter(Boolean)});
      onSaved?.(m);onClose();
    }catch(e){onError((e as Error).message);}finally{setBusy('');}
  }
  const thumb=preview?.thumb??item?.thumb,video=preview?.video??item?.type==='video';
  // Escape closes this window only, not the vault picker it may sit in (React passes cancel up its own tree).
  return <dialog ref={ref} className="had-dialog hc" aria-labelledby="had-title" onCancel={e=>{e.preventDefault();e.stopPropagation();onClose();}}>
    <AssetDetailsStyles/>
    <header><h2 id="had-title">What the AI knows about it</h2><span className="had-spacer"/><button type="button" className="had-x" aria-label="Close" onClick={onClose}><X size={16}/></button></header>
    {item===undefined?<p className="had-wait">Loading…</p>:item===null?<p className="had-wait">This item is not in hole.fm yet. Press Sync to hole.fm on the Vault page, then open it again.</p>:form&&<div className="had-body">
      <div className="had-preview">{video&&preview?.url?<video src={preview.url} poster={thumb} controls playsInline preload="none"/>:thumb?<img src={thumb} alt=""/>:<span>{video?'▶':'—'}</span>}</div>
      <div className="had-fields">
        <p className="had-help">Her captions, nudges and thank-yous are written from this. Write only what it really shows.</p>
        <div className="had-line"><label>Name<input maxLength={200} placeholder="e.g. Beach day set" value={form.name} onChange={e=>set({name:e.target.value})}/></label>
          <label className="had-heat">Heat<select value={String(form.heat)} onChange={e=>set({heat:Number(e.target.value)})}>{HEAT.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label></div>
        <label>What it is<textarea rows={3} maxLength={600} placeholder="e.g. red lace lingerie, mirror selfies at night, ends topless" value={form.description} onChange={e=>set({description:e.target.value})}/></label>
        {stale&&<p className="had-warn">You changed the description: check the details below still match it.</p>}
        <div className="had-grid">{FACTS.map(([k,l,ph])=><label key={k}>{l}<input maxLength={300} placeholder={ph} value={form.facts[k]??''} onChange={e=>set({facts:{...form.facts,[k]:e.target.value}})}/></label>)}</div>
        <fieldset><legend>Teasers she can end a caption with (hint, never reveal)</legend>
          {form.hooks.map((h,i)=><input key={i} aria-label={`Teaser ${i+1}`} maxLength={300} placeholder={i===0?'e.g. the lace doesnt stay on long':i===1?'e.g. wait till u see how it ends':'optional'} value={h} onChange={e=>set({hooks:form.hooks.map((x,j)=>j===i?e.target.value:x)})}/>)}</fieldset>
        <CaptionPreview accountId={accountId} form={form} onError={onError}/>
      </div></div>}
    <footer>
      {item&&<button type="button" className="had-auto" disabled={!!busy||!describable(item)} title={describable(item)?'The vision model reads it again and replaces these (about $0.0001)':'Auto describe reads items from her Stacked vault; write this one by hand'} onClick={()=>void describe()}><Sparkles size={14}/>{busy==='describing'?'Reading…':'Auto describe'}</button>}
      <span className="had-note" role="status">{note}</span><span className="had-spacer"/>
      <button type="button" onClick={onClose}>{dirty?'Cancel':'Close'}</button>
      {item&&<button type="button" className="primary" disabled={!dirty||!!busy} onClick={()=>void save()}>{busy==='saving'?'Saving…':'Save'}</button>}
    </footer>
  </dialog>;
}

/** Caption previews (dev list, Fan Center): how she might caption this item as a PPV, from what is written above (saved or not). */
function CaptionPreview({accountId,form,onError}:{accountId:string;form:Form;onError:(s:string)=>void}){
  const [price,setPrice]=useState('15'),[drafts,setDrafts]=useState<string[]>([]),[busy,setBusy]=useState(false);
  const about=[form.description.trim(),...FACTS.map(([k,l])=>form.facts[k]?.trim()?`${l}: ${form.facts[k].trim()}`:''),...form.hooks.filter(h=>h.trim()).map(h=>`Teaser: ${h.trim()}`)].filter(Boolean).join('. ').slice(0,1200);
  async function preview(){setBusy(true);try{setDrafts((await api<{drafts:string[]}>('/api/outreach/draft','POST',{creatorId:accountId,kind:'ppv',about,...(Number(price)>=1?{price:Number(price)}:{})})).drafts);}catch(e){onError((e as Error).message);}finally{setBusy(false);}}
  return <fieldset><legend>Caption preview (how she might sell it)</legend>
    <div className="had-cap-row"><label>Price $<input type="number" min="1" step="1" value={price} onChange={e=>setPrice(e.target.value)} aria-label="Price in dollars"/></label>
      <button type="button" disabled={busy||!about} title={about?'3 captions in her voice from what is written here (about $0.0003)':'Describe the item first'} onClick={()=>void preview()}><Sparkles size={13}/>{busy?'Writing…':drafts.length?'Write 3 more':'Preview captions'}</button></div>
    {drafts.map((d,i)=><p key={i} className="had-cap">{d}</p>)}
  </fieldset>;
}

/** Scoped to the dialog: it opens inside the dashboard pages and over Script Center (the notice host). */
function AssetDetailsStyles(){
  const s=':is(#holeai-extension-host,#holeai-notice-host) .had-dialog';
  return <style>{`
    ${s}{width:min(820px,94vw);max-height:90vh;padding:0;border:0;border-radius:14px;background:var(--card,var(--panel));color:var(--text);box-shadow:0 24px 60px rgb(0 0 0/.45);flex-direction:column;overflow:hidden;font:13px 'TikTok Sans',system-ui,sans-serif}
    ${s}[open]{display:flex}
    ${s}::backdrop{background:var(--overlay,rgb(0 0 0/.6))}
    ${s} :is(header,footer){display:flex;align-items:center;gap:10px;padding:12px 16px}
    ${s} header{border-bottom:1px solid var(--border)}
    ${s} footer{border-top:1px solid var(--border);flex-wrap:wrap}
    ${s} h2{margin:0;font-size:15px}
    ${s} .had-spacer{flex:1}
    ${s} .had-wait{padding:24px 16px;margin:0;color:var(--muted)}
    ${s} .had-cap-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
    ${s} .had-cap-row input{width:70px}
    ${s} .had-cap-row button{display:inline-flex;align-items:center;gap:5px}
    ${s} .had-cap{margin:6px 0 0;padding:7px 10px;border:1px solid var(--border);border-radius:9px;white-space:pre-wrap}
    ${s} .had-body{display:flex;gap:16px;padding:14px 16px;overflow:auto}
    ${s} .had-preview{flex:0 0 220px;align-self:flex-start;aspect-ratio:4/5;border-radius:12px;overflow:hidden;background:rgb(0 0 0/.25);display:grid;place-items:center;color:var(--muted)}
    ${s} .had-preview :is(img,video){width:100%;height:100%;object-fit:cover;display:block}
    ${s} .had-fields{flex:1;min-width:0;display:flex;flex-direction:column;gap:10px}
    ${s} label,${s} legend{display:flex;flex-direction:column;gap:4px;font-size:12px;font-weight:600;color:var(--muted)}
    ${s} fieldset{margin:0;padding:0;border:0;display:flex;flex-direction:column;gap:6px}
    ${s} legend{margin-bottom:2px;padding:0}
    ${s} :is(input,textarea,select){width:100%;box-sizing:border-box;padding:7px 10px;border:1px solid var(--border);border-radius:8px;background:var(--panel2,var(--panel));color:var(--text);font:inherit;font-weight:400}
    ${s} textarea{resize:vertical}
    ${s} .had-line{display:flex;gap:8px}${s} .had-line>label:first-child{flex:1}${s} .had-heat{width:120px;flex-shrink:0}
    ${s} .had-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
    ${s} .had-help{margin:0;color:var(--muted);font-size:12px}
    ${s} .had-warn{margin:-4px 0 0;color:var(--warn,#d97706);font-size:12px}
    ${s} .had-note{color:var(--muted);font-size:12px}
    ${s} button{display:inline-flex;align-items:center;gap:6px;padding:7px 12px;border:1px solid var(--border);border-radius:8px;background:var(--panel2,var(--panel));color:var(--text);font:inherit;cursor:pointer}
    ${s} button:disabled{opacity:.5;cursor:default}
    ${s} button.primary{background:var(--sec,#6366f1);border-color:transparent;color:#fff}
    ${s} .had-x{padding:5px;border-radius:50%}
    @media(max-width:640px){
      ${s}{width:100vw;max-width:100vw;max-height:100dvh;height:100dvh;border-radius:0}
      ${s} .had-body{flex-direction:column}
      ${s} .had-preview{flex:none;width:100%;max-height:240px;aspect-ratio:auto}
      ${s} .had-grid{grid-template-columns:1fr}
    }
  `}</style>;
}
