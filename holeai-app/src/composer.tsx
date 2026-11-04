// Her message box in the Stacked and Telegram inboxes (owner 2026-10-13: "even the button to pick media and set prices ... need to
// be seamless", with Fanvue's flow as the model). What goes out follows what is in the box: text, free media, a PPV (media and a
// price) or a tip request. The tray shows the picked media with a "+" tile; the bar under the message has the Vault, the price tag
// (a small "Set message price" box with her usual prices), the tip request and "Generate message with AI"; the send button says
// what it sends ("Send PPV · $20") and a PPV asks once, inline, before it goes. The Vault opens in a window: All content /
// Photos / Videos, Select all, search, what he has not been sent before first, and one "Add media" button.
import React,{useEffect,useRef,useState} from 'react';
import {Check,CircleDollarSign,Eye,ImagePlus,Lock,Plus,RefreshCw,Search,Send,Sparkles,Tag,X} from 'lucide-react';

export type Attachment={id:string;kind:'image'|'video'|'audio';thumb?:string;name?:string;note?:string;duration?:number;badge?:string;off?:boolean};
export type PriceRule={min:number;max:number;presets:number[];whole?:boolean;hint?:string};
export type SendMode='text'|'media'|'ppv'|'tip';
const money=(n:number)=>`$${n%1?n.toFixed(2):n}`;

export function Composer({name,text,setText,attachments,setAttachments,onAddMedia,price,setPrice,rule,tip,suggest,busy,onSend,note,maxText=5000,disabled,confirmAll}:{
  name:string;text:string;setText:(s:string)=>void;attachments:Attachment[];setAttachments:(a:Attachment[])=>void;onAddMedia:()=>void;
  price:string;setPrice:(s:string)=>void;rule:PriceRule;tip?:{on:boolean;set:(on:boolean)=>void;presets:number[]};
  suggest?:{lines:string[];busy:boolean;run:()=>void;clear:()=>void};busy:boolean;onSend:(mode:SendMode,amount:number)=>void|Promise<void>;note?:React.ReactNode;maxText?:number;disabled?:boolean;
  /** Ask before every send, not only a PPV (a mass message). */confirmAll?:boolean}){
  const [confirm,setConfirm]=useState(false),[pricing,setPricing]=useState(false),area=useRef<HTMLTextAreaElement>(null);
  const amount=Number(price)||0,mode:SendMode=tip?.on?'tip':attachments.length?(amount>0?'ppv':'media'):'text';
  const tooLow=mode==='ppv'&&amount<rule.min,tooHigh=(mode==='ppv'||mode==='tip')&&amount>rule.max;
  const valid=!disabled&&(mode==='text'?!!text.trim():mode==='media'?true:mode==='ppv'?!tooLow&&!tooHigh:amount>0&&!tooHigh);
  // The box grows with the message (up to a few lines).
  useEffect(()=>{const el=area.current;if(!el)return;el.style.height='auto';el.style.height=`${Math.min(el.scrollHeight,140)}px`;},[text]);
  useEffect(()=>{setConfirm(false);},[mode,amount,attachments.length]);
  const go=()=>{if(!valid||busy)return;if((mode==='ppv'||confirmAll)&&!confirm){setConfirm(true);return;}setConfirm(false);setPricing(false);void onSend(mode,amount);};
  // On a phone the send button keeps the amount and drops the words.
  const words=mode==='ppv'?'Send PPV ·':mode==='tip'?'Request':mode==='media'?'Send free':'',amt=(mode==='ppv'||mode==='tip')&&amount>0?money(amount):'';
  return <div className="cx">
    {suggest&&<div className="cx-ai-row">
      <button type="button" className="cx-ai" disabled={suggest.busy||disabled} onClick={suggest.run}><Sparkles size={13}/>{suggest.busy?'Writing…':suggest.lines.length?'Generate new ones':'Generate message with AI'}</button>
      {suggest.lines.length>0&&<button type="button" className="cx-ai-x" aria-label="Hide the suggestions" onClick={suggest.clear}><X size={12}/></button>}
    </div>}
    {suggest&&suggest.lines.length>0&&<div className="cx-suggest">{suggest.lines.map((x,i)=><button key={i} type="button" className="cx-line" title="Put this in the message box" onClick={()=>{setText(x);suggest.clear();area.current?.focus();}}>{x}</button>)}</div>}
    {confirm&&<div className="cx-confirm" role="alertdialog" aria-label="Send this PPV?">
      {mode==='ppv'?<><Lock size={16}/><p><b>Send {name} a {money(amount)} PPV?</b><span>{attachments.length} item{attachments.length===1?'':'s'} behind a blurred preview and an Unlock button.{rule.hint?` ${rule.hint}`:''}</span></p></>
        :<><Send size={16}/><p><b>Send this to {name}?</b><span>{mode==='media'?`${attachments.length} free item${attachments.length===1?'':'s'}`:mode==='tip'?`A ${money(amount)} tip request`:'Your message'}, as it is now.</span></p></>}
      <button type="button" onClick={()=>setConfirm(false)}>Cancel</button><button type="button" className={`cx-go${mode==='ppv'?' ppv':''}`} disabled={busy} onClick={go}>{busy?'Sending…':mode==='ppv'?`Send ${money(amount)} PPV`:'Send'}</button>
    </div>}
    <div className={`cx-box${disabled?' off':''}`}>
      {(attachments.length>0||mode==='tip')&&<div className="cx-tray">
        {mode==='tip'?<span className="cx-tag tip"><CircleDollarSign size={14}/>Tip request{amount>0?` · ${money(amount)}`:''}<button type="button" aria-label="Cancel the tip request" onClick={()=>{tip!.set(false);setPrice('');}}><X size={11}/></button></span>
          :<><button type="button" className="cx-add" aria-label="Add more media" onClick={onAddMedia}><Plus size={20}/></button>
            {attachments.map(a=><span key={a.id} className="cx-thumb" title={a.name}>{a.thumb?<img src={a.thumb} alt=""/>:<span className="cx-thumb-art">{a.kind==='video'?'▶':'▣'}</span>}{a.kind==='video'&&<i>▶</i>}
              <button type="button" aria-label="Remove" onClick={()=>setAttachments(attachments.filter(x=>x.id!==a.id))}><X size={10}/></button></span>)}
            <button type="button" className={`cx-pricetag${amount>0?' on':''}`} onClick={()=>setPricing(true)}>{amount>0?<><Lock size={13}/>{money(amount)}<small>Edit</small></>:<><Tag size={13}/>Free<small>Set a price</small></>}</button></>}
      </div>}
      <textarea ref={area} rows={1} maxLength={maxText} disabled={disabled} aria-label={mode==='text'?'Message':mode==='tip'?'Note with the tip request':'Caption'}
        placeholder={mode==='tip'?'Note with the request (optional)':mode==='ppv'?'Caption under the blurred preview':mode==='media'?'Caption (optional)':`Message ${name}…`}
        value={text} onChange={e=>setText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();go();}if(e.key==='Escape'){setConfirm(false);setPricing(false);}}}/>
      <div className="cx-bar">
        <button type="button" className={`cx-tool${attachments.length?' on':''}`} title="Vault: add photos or videos" aria-label="Add photos or videos from the vault" disabled={tip?.on||disabled} onClick={onAddMedia}><ImagePlus size={18}/></button>
        <button type="button" className={`cx-tool${amount>0&&mode!=='tip'?' on price':''}`} title={attachments.length?'Set the price (a PPV)':'Add media first, then set its price'} aria-label="Set the price" disabled={!attachments.length||tip?.on||disabled} onClick={()=>setPricing(p=>!p)}><Tag size={18}/></button>
        {tip&&<button type="button" className={`cx-tool${tip.on?' on tip':''}`} title="Tip request" aria-label="Tip request" aria-pressed={tip.on} disabled={disabled} onClick={()=>{const on=!tip.on;tip.set(on);setPrice('');if(on)setPricing(true);}}><CircleDollarSign size={18}/></button>}
        <span className="cx-sp"/>
        {(tooLow||tooHigh)&&<span className="cx-warn">{tooLow?`PPVs start at ${money(rule.min)}`:`At most ${money(rule.max)}`}</span>}
        <button type="button" className={`cx-send ${mode}`} disabled={!valid||busy} onClick={go} aria-label={[words,amt].filter(Boolean).join(' ')||'Send'}>{mode==='ppv'?<Lock size={15}/>:mode==='tip'?<CircleDollarSign size={15}/>:<Send size={15}/>}{words&&<span>{words}</span>}{amt&&<b>{amt}</b>}</button>
      </div>
      {pricing&&<PriceBox tip={mode==='tip'} name={name} value={price} rule={rule} presets={mode==='tip'?tip!.presets:rule.presets} onClose={()=>setPricing(false)} onSet={v=>{setPrice(v);setPricing(false);area.current?.focus();}}/>}
    </div>
    {note&&<p className="cx-note">{note}</p>}
  </div>;
}

/** "Set message price": her usual prices as chips, any amount in the box, the platform's range under it. */
function PriceBox({tip,name,value,rule,presets,onClose,onSet}:{tip:boolean;name:string;value:string;rule:PriceRule;presets:number[];onClose:()=>void;onSet:(v:string)=>void}){
  const [draft,setDraft]=useState(value),n=Number(draft)||0,ok=n>0&&n>=(tip?0.5:rule.min)&&n<=rule.max;
  const ref=useRef<HTMLDivElement>(null);
  useEffect(()=>{const away=(e:MouseEvent)=>{if(ref.current&&!ref.current.contains(e.target as Node))onClose();};const t=setTimeout(()=>document.addEventListener('mousedown',away));return()=>{clearTimeout(t);document.removeEventListener('mousedown',away);};},[onClose]);
  return <div className="cx-pricebox" ref={ref} role="dialog" aria-label={tip?'Tip request amount':'Set message price'}>
    <header><b>{tip?'Tip request amount':'Set message price'}</b><button type="button" className="cx-x" aria-label="Close" onClick={onClose}><X size={14}/></button></header>
    <label className="cx-amount"><span>$</span><input autoFocus type="number" inputMode={rule.whole?'numeric':'decimal'} min={rule.min} max={rule.max} step={rule.whole?1:0.5} value={draft} placeholder="0"
      onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&ok){e.preventDefault();onSet(String(n));}}}/></label>
    <small className={draft&&!ok?'bad':''}>{tip?`Up to ${money(rule.max)}`:`Price must be between ${money(rule.min)} and ${money(rule.max)}${rule.whole?' (whole dollars)':''}`}</small>
    <div className="cx-chips">{presets.map(p=><button key={p} type="button" className={n===p?'on':''} onClick={()=>setDraft(String(p))}>{money(p)}</button>)}</div>
    <div className="cx-pricebox-foot">{!tip&&value&&<button type="button" className="cx-quiet" onClick={()=>onSet('')}>Send it free</button>}<span className="cx-sp"/>
      <button type="button" className="cx-go" disabled={!ok} onClick={()=>onSet(String(n))}>{tip?'Set the amount':'Set the price'}</button></div>
    {!tip&&<p className="cx-pricebox-hint">{name} sees a blurred preview and an Unlock button.</p>}
  </div>;
}

/**
 * Her vault in a window (Fanvue's Vault): All content / Photos / Videos, Select all, search, what he has not been sent before
 * first, the eye to look closer, and one button to add what is picked (numbered in send order).
 */
export function VaultModal({items,loading,selected,max,fanName,sentIds,onClose,onDone,onSync,syncing,onPreview,empty}:{items?:Attachment[];loading?:boolean;selected:Attachment[];max:number;fanName:string;sentIds?:Set<string>;
  onClose:()=>void;onDone:(picked:Attachment[])=>void;onSync?:()=>void;syncing?:boolean;onPreview?:(item:Attachment,all:Attachment[])=>void;empty?:React.ReactNode}){
  const [picked,setPicked]=useState<Attachment[]>(selected),[type,setType]=useState<''|'image'|'video'>(''),[q,setQ]=useState('');
  useEffect(()=>{const esc=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose();};window.addEventListener('keydown',esc);return()=>window.removeEventListener('keydown',esc);},[onClose]);
  const shown=(items??[]).filter(a=>a.kind!=='audio'&&(!type||a.kind===type)&&(!q||`${a.name??''} ${a.note??''}`.toLowerCase().includes(q.toLowerCase())));
  const fresh=shown.filter(a=>!sentIds?.has(a.id)),sent=shown.filter(a=>sentIds?.has(a.id));
  const toggle=(a:Attachment)=>setPicked(p=>p.some(x=>x.id===a.id)?p.filter(x=>x.id!==a.id):p.length<max?[...p,a]:p);
  const all=shown.length>0&&shown.slice(0,max).every(a=>picked.some(x=>x.id===a.id));
  const tile=(a:Attachment)=>{const n=picked.findIndex(x=>x.id===a.id);return <div key={a.id} className={`cx-tile${n>=0?' on':''}${a.off?' off':''}`}>
    <button type="button" className="cx-pick" aria-pressed={n>=0} title={a.note||a.name} onClick={()=>toggle(a)}>
      {a.thumb?<img src={a.thumb} alt="" loading="lazy"/>:<span className="cx-thumb-art">{a.kind==='video'?'▶':'▣'}</span>}
      {a.kind==='video'&&<span className="cx-dur">{a.duration?`${Math.floor(a.duration/60)}:${String(Math.round(a.duration%60)).padStart(2,'0')}`:'Video'}</span>}
      {(a.badge||sentIds?.has(a.id))&&<span className="cx-badge">{sentIds?.has(a.id)?'Sent before':a.badge}</span>}
      <span className="cx-check">{n>=0?n+1:<Check size={12}/>}</span>
    </button>
    {onPreview&&<button type="button" className="cx-eye" aria-label="Look closer" onClick={()=>onPreview(a,shown)}><Eye size={13}/></button>}
    {(a.note||a.name)&&<small>{a.note||a.name}</small>}
  </div>;};
  return <div className="cx-modal-wrap" onMouseDown={e=>{if(e.target===e.currentTarget)onClose();}}>
    <div className="cx-modal" role="dialog" aria-label="Vault">
      <header><h3>Vault</h3><span className="cx-sp"/><button type="button" className="cx-x round" aria-label="Close" onClick={onClose}><X size={15}/></button></header>
      <div className="cx-modal-bar">
        <select aria-label="Content type" value={type} onChange={e=>setType(e.target.value as ''|'image'|'video')}><option value="">All content</option><option value="image">Photos</option><option value="video">Videos</option></select>
        <label className="cx-selall"><span>Select all</span><input type="checkbox" checked={all} disabled={!shown.length} onChange={e=>setPicked(e.target.checked?shown.slice(0,max):[])}/></label>
        <label className="cx-search"><Search size={14}/><input type="search" placeholder="Search…" value={q} onChange={e=>setQ(e.target.value)} aria-label="Search the vault"/></label>
        {onSync&&<button type="button" className="cx-go" disabled={syncing} onClick={onSync}><RefreshCw size={13}/>{syncing?'Syncing…':'Sync'}</button>}
      </div>
      <div className="cx-modal-body">{loading&&!items?.length?<div className="cx-grid">{Array.from({length:10},(_,i)=><span key={i} className="cx-tile skeleton"/>)}</div>
        :shown.length?<>
          {fresh.length>0&&<><p className="cx-group">{sentIds?`Not sent to ${fanName} before`:`${fresh.length} item${fresh.length===1?'':'s'}`}</p><div className="cx-grid">{fresh.map(tile)}</div></>}
          {sent.length>0&&<><p className="cx-group">Sent to {fanName} before</p><div className="cx-grid">{sent.map(tile)}</div></>}
        </>:<div className="cx-empty">{empty??'Nothing here yet.'}</div>}</div>
      <footer><button type="button" className="cx-addmedia" disabled={!picked.length} onClick={()=>onDone(picked)}>{picked.length?`Add ${picked.length} media`:'Add media'}</button>
        <small>{picked.length>=max?`${max} is the most one message holds`:'Tap to pick, in the order they should appear'}</small></footer>
    </div>
  </div>;
}

export function ComposerStyles(){
  return <style>{`
    #holeai-extension-host .cx{--c-ladder:#eab308;--c-selling:#22c55e;--c-chat:var(--sec,#6366f1);display:flex;flex-direction:column;gap:8px;padding:8px 14px 14px;background:var(--card)}
    #holeai-extension-host .cx-ai-row{display:flex;align-items:center;gap:6px}
    #holeai-extension-host .cx-ai{display:inline-flex;align-items:center;gap:6px;min-height:0;height:28px;padding:0 12px;border:0;border-radius:999px;background:var(--text);color:var(--card);font-size:12px;font-weight:600}
    #holeai-extension-host .cx-ai:hover:not(:disabled){background:var(--c-chat);color:#fff}
    #holeai-extension-host .cx-ai-x{display:grid;place-items:center;width:24px;height:24px;min-height:0;padding:0;border:0;border-radius:50%;background:rgb(var(--muted-rgb));color:var(--muted)}
    #holeai-extension-host .cx-box{position:relative;display:flex;flex-direction:column;border-radius:16px;background:var(--card);box-shadow:inset 0 0 0 1px rgb(var(--border-rgb));transition:box-shadow .15s}
    #holeai-extension-host .cx-box:focus-within{box-shadow:inset 0 0 0 1.5px var(--c-chat),0 0 0 4px color-mix(in srgb,var(--c-chat) 12%,transparent)}
    #holeai-extension-host .cx-box.off{opacity:.6}
    #holeai-extension-host .cx-box textarea{width:100%;min-height:42px;max-height:140px;padding:11px 14px 4px;border:0;border-radius:16px;background:transparent;color:var(--text);font:inherit;font-size:13.5px;line-height:20px;resize:none;outline:none;box-shadow:none}
    #holeai-extension-host .cx-bar{display:flex;align-items:center;gap:2px;padding:4px 6px 6px 8px}
    #holeai-extension-host .cx-sp{flex:1}
    #holeai-extension-host .cx-tool{display:grid;place-items:center;width:34px;height:34px;min-height:0;padding:0;border:0;border-radius:10px;background:transparent;color:var(--muted)}
    #holeai-extension-host .cx-tool:hover:not(:disabled){background:rgb(var(--muted-rgb));color:var(--text)}
    #holeai-extension-host .cx-tool:disabled{opacity:.35}
    #holeai-extension-host .cx-tool.on{background:color-mix(in srgb,var(--c-chat) 14%,transparent);color:var(--c-chat)}
    #holeai-extension-host .cx-tool.on.price{background:color-mix(in srgb,var(--c-ladder) 20%,transparent);color:color-mix(in oklab,var(--c-ladder) 70%,#000)}
    #holeai-extension-host .cx-tool.on.tip{background:color-mix(in srgb,var(--c-selling) 16%,transparent);color:var(--c-selling)}
    #holeai-extension-host .cx-send{display:inline-flex;align-items:center;justify-content:center;gap:6px;flex:none;min-width:36px;height:36px;min-height:0;padding:0 13px;border:0;border-radius:18px;background:var(--text);color:var(--card);font-size:12.5px;font-weight:600;white-space:nowrap;transition:transform .15s,opacity .15s,background .2s}
    #holeai-extension-host .cx-send.text{width:36px;padding:0}
    #holeai-extension-host .cx-send.ppv{background:linear-gradient(135deg,#f59e0b,#eab308);color:#1f1300}
    #holeai-extension-host .cx-send.tip{background:var(--c-selling);color:#05210f}
    #holeai-extension-host .cx-send b{font-variant-numeric:tabular-nums}
    #holeai-extension-host .cx-send:hover:not(:disabled){transform:translateY(-1px)}
    #holeai-extension-host .cx-send:disabled{opacity:.3;transform:none}
    #holeai-extension-host .cx-tray{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:10px 10px 0;animation:hcPop .2s ease-out}
    #holeai-extension-host .cx-add{display:grid;place-items:center;width:64px;height:64px;min-height:0;padding:0;border:0;border-radius:12px;background:color-mix(in srgb,var(--c-chat) 12%,transparent);color:var(--c-chat)}
    #holeai-extension-host .cx-add:hover{background:color-mix(in srgb,var(--c-chat) 20%,transparent)}
    #holeai-extension-host .cx-thumb{position:relative;width:64px;height:64px;border-radius:12px;overflow:hidden;background:rgb(var(--muted-rgb));box-shadow:0 0 0 1px rgb(var(--border-rgb)/.7)}
    #holeai-extension-host .cx-thumb img{width:100%;height:100%;object-fit:cover;display:block}
    #holeai-extension-host .cx-thumb>i{position:absolute;left:5px;bottom:4px;font-style:normal;font-size:9px;color:#fff;text-shadow:0 1px 2px #000}
    #holeai-extension-host .cx-thumb button{position:absolute;top:4px;right:4px;display:grid;place-items:center;width:18px;height:18px;min-height:0;padding:0;border:0;border-radius:50%;background:rgb(0 0 0/.65);color:#fff}
    #holeai-extension-host .cx-thumb-art{display:grid;place-items:center;width:100%;height:100%;color:var(--muted);font-size:14px}
    #holeai-extension-host .cx-pricetag{display:inline-flex;flex-direction:column;align-items:flex-start;justify-content:center;gap:0;height:64px;min-height:0;padding:0 14px;border:1.5px dashed rgb(var(--border-rgb));border-radius:12px;background:transparent;color:var(--text);font-size:14px;font-weight:650}
    #holeai-extension-host .cx-pricetag svg{display:inline;vertical-align:-2px;margin-right:4px}
    #holeai-extension-host .cx-pricetag small{font-size:11px;font-weight:500;color:var(--muted)}
    #holeai-extension-host .cx-pricetag.on{border:0;background:color-mix(in srgb,var(--c-ladder) 18%,var(--card));box-shadow:inset 0 0 0 1.5px var(--c-ladder);font-variant-numeric:tabular-nums}
    #holeai-extension-host .cx-tag{display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 6px 0 11px;border-radius:999px;font-size:12.5px;font-weight:600}
    #holeai-extension-host .cx-tag.tip{background:color-mix(in srgb,var(--c-selling) 14%,transparent);color:color-mix(in oklab,var(--c-selling) 70%,var(--text))}
    #holeai-extension-host .cx-tag button{display:grid;place-items:center;width:20px;height:20px;min-height:0;padding:0;border:0;border-radius:50%;background:transparent;color:inherit}
    #holeai-extension-host .cx-pricebox{position:absolute;left:8px;bottom:calc(100% + 8px);z-index:20;width:min(320px,calc(100% - 16px));display:flex;flex-direction:column;gap:8px;padding:14px;border-radius:16px;background:var(--card);box-shadow:0 0 0 1px rgb(var(--border-rgb)),0 18px 40px -12px rgb(0 0 0/.35);animation:hcPop .18s ease-out}
    #holeai-extension-host .cx-pricebox header{display:flex;align-items:center;justify-content:space-between}
    #holeai-extension-host .cx-pricebox header b{font-size:15px}
    #holeai-extension-host .cx-amount{display:flex;align-items:center;gap:6px;height:44px;margin:0;padding:0 12px;border-radius:12px;background:rgb(var(--muted-rgb)/.7);font-size:16px;font-weight:600;color:var(--muted)}
    #holeai-extension-host .cx-amount:focus-within{background:var(--card);box-shadow:inset 0 0 0 1.5px var(--c-ladder)}
    #holeai-extension-host .cx-amount input{flex:1;width:auto!important;min-height:0;height:40px;padding:0;border:0;background:transparent;box-shadow:none;font:inherit;color:var(--text);font-variant-numeric:tabular-nums}
    #holeai-extension-host .cx-pricebox>small{font-size:11.5px;color:var(--muted)}#holeai-extension-host .cx-pricebox>small.bad{color:var(--danger)}
    #holeai-extension-host .cx-chips{display:flex;flex-wrap:wrap;gap:6px}
    #holeai-extension-host .cx-chips button{min-height:0;height:30px;padding:0 12px;border:0;border-radius:999px;background:rgb(var(--muted-rgb)/.8);color:var(--text);font-size:12.5px;font-weight:600;font-variant-numeric:tabular-nums}
    #holeai-extension-host .cx-chips button.on{background:color-mix(in srgb,var(--c-ladder) 22%,var(--card));box-shadow:inset 0 0 0 1.5px var(--c-ladder)}
    #holeai-extension-host .cx-pricebox-foot{display:flex;align-items:center;gap:8px;margin-top:2px}
    #holeai-extension-host .cx-pricebox-foot .cx-go{min-height:38px;padding:0 18px}
    #holeai-extension-host .cx-pricebox-hint{margin:0;font-size:11px;color:var(--faint)}
    #holeai-extension-host .cx-warn{margin-right:6px;font-size:11.5px;color:var(--danger)}
    #holeai-extension-host .cx-confirm{display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:14px;background:color-mix(in srgb,var(--c-ladder) 12%,var(--card));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c-ladder) 45%,transparent);animation:hcPop .2s ease-out}
    #holeai-extension-host .cx-confirm>svg{flex:none;color:color-mix(in oklab,var(--c-ladder) 75%,#000)}
    #holeai-extension-host .cx-confirm p{flex:1;margin:0;display:flex;flex-direction:column;font-size:12px;color:var(--muted)}#holeai-extension-host .cx-confirm p b{font-size:13px;color:var(--text)}
    #holeai-extension-host .cx-confirm button{min-height:32px;padding:0 12px;font-size:12.5px;border-radius:999px}
    #holeai-extension-host .cx-go{display:inline-flex;align-items:center;gap:6px;border:0;border-radius:999px;background:var(--text);color:var(--card);font-weight:600}
    #holeai-extension-host .cx-go:disabled{opacity:.35}
    #holeai-extension-host .cx-go.ppv{background:linear-gradient(135deg,#f59e0b,#eab308);color:#1f1300}
    #holeai-extension-host .cx-quiet{min-height:32px;padding:0 10px;font-size:12.5px;border:0;background:transparent;color:var(--muted)}
    #holeai-extension-host .cx-x{display:grid;place-items:center;width:30px;height:30px;min-height:0;padding:0;border:0;border-radius:8px;background:transparent;color:var(--muted)}
    #holeai-extension-host .cx-x.round{border-radius:50%;background:rgb(var(--muted-rgb))}
    #holeai-extension-host .cx-suggest{display:flex;flex-direction:column;gap:6px}
    #holeai-extension-host .cx-line{align-self:flex-start;max-width:100%;min-height:0;padding:7px 13px;border:0;border-radius:16px;background:color-mix(in srgb,var(--c-chat) 9%,var(--card));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c-chat) 25%,transparent);color:var(--text);font-size:13px;font-weight:400;line-height:1.4;text-align:left;white-space:normal;animation:hcPop .2s ease-out}
    #holeai-extension-host .cx-line:hover{background:color-mix(in srgb,var(--c-chat) 17%,var(--card))}
    #holeai-extension-host .cx-note{margin:0;padding:0 6px;font-size:11.5px;color:var(--muted)}
    #holeai-extension-host .cx-modal-wrap{position:fixed;inset:0;z-index:70;display:grid;place-items:center;padding:16px;background:rgb(0 0 0/.42);animation:cxFade .15s ease-out}
    @keyframes cxFade{from{opacity:0}}
    #holeai-extension-host .cx-modal{width:min(720px,100%);height:min(780px,calc(100vh - 32px));display:flex;flex-direction:column;border-radius:20px;background:var(--card);box-shadow:0 30px 80px -20px rgb(0 0 0/.5);overflow:hidden;animation:cxRise .22s cubic-bezier(.22,1,.36,1)}
    @keyframes cxRise{from{transform:translateY(10px) scale(.985);opacity:.5}}
    #holeai-extension-host .cx-modal header{display:flex;align-items:center;padding:18px 18px 10px 20px}
    #holeai-extension-host .cx-modal h3{margin:0;font-size:18px}
    #holeai-extension-host .cx-modal-bar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 18px;padding:8px;border-radius:14px;box-shadow:inset 0 0 0 1px rgb(var(--border-rgb))}
    #holeai-extension-host .cx-modal-bar select{width:auto!important;height:32px;min-height:0;padding:0 28px 0 10px;border:0;background-color:transparent;font-size:12.5px;font-weight:500}
    #holeai-extension-host .cx-selall{display:inline-flex;align-items:center;gap:8px;margin:0;padding:0 10px;border-left:1px solid rgb(var(--border-rgb));font-size:12.5px;color:var(--text);cursor:pointer;white-space:nowrap}
    #holeai-extension-host .cx-selall input{width:auto;margin:0;accent-color:var(--text)}
    #holeai-extension-host .cx-search{flex:1;min-width:140px;display:flex;align-items:center;gap:6px;height:34px;margin:0;padding:0 12px;border-radius:999px;box-shadow:inset 0 0 0 1px rgb(var(--border-rgb));color:var(--muted)}
    #holeai-extension-host .cx-search input{flex:1;width:auto!important;min-height:0;height:30px;padding:0;border:0;background:transparent;box-shadow:none;font-size:13px}
    #holeai-extension-host .cx-modal-bar .cx-go{height:34px;min-height:0;padding:0 14px;font-size:12.5px}
    #holeai-extension-host .cx-modal-body{flex:1;overflow-y:auto;padding:4px 18px 12px;scrollbar-width:thin}
    #holeai-extension-host .cx-group{margin:14px 2px 8px;font-size:12.5px;font-weight:600;color:var(--muted)}
    #holeai-extension-host .cx-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:8px}
    #holeai-extension-host .cx-tile{position:relative;display:flex;flex-direction:column;gap:4px;min-width:0}
    #holeai-extension-host .cx-tile.skeleton{aspect-ratio:1;border-radius:12px;background:rgb(var(--muted-rgb));animation:cxSkel 1.4s ease-in-out infinite}
    @keyframes cxSkel{50%{opacity:.5}}
    #holeai-extension-host .cx-pick{position:relative;display:block;aspect-ratio:1;width:100%;min-height:0;padding:0;border:0;border-radius:12px;overflow:hidden;background:rgb(var(--muted-rgb));transition:transform .15s,box-shadow .15s}
    #holeai-extension-host .cx-pick img{width:100%;height:100%;object-fit:cover;display:block}
    #holeai-extension-host .cx-tile.on .cx-pick{box-shadow:0 0 0 3px var(--c-chat);transform:scale(.95)}
    #holeai-extension-host .cx-tile.off .cx-pick img{opacity:.55}
    #holeai-extension-host .cx-check{position:absolute;top:7px;right:7px;display:grid;place-items:center;width:22px;height:22px;border-radius:50%;background:rgb(0 0 0/.3);color:transparent;box-shadow:inset 0 0 0 1.5px #fff;font-size:11.5px;font-weight:700}
    #holeai-extension-host .cx-tile.on .cx-check{background:var(--c-chat);color:#fff;box-shadow:none}
    #holeai-extension-host .cx-dur,#holeai-extension-host .cx-badge{position:absolute;bottom:6px;padding:1px 6px;border-radius:999px;background:rgb(0 0 0/.6);color:#fff;font-size:10.5px}
    #holeai-extension-host .cx-dur{right:6px}#holeai-extension-host .cx-badge{left:6px}
    #holeai-extension-host .cx-eye{position:absolute;top:7px;left:7px;display:grid;place-items:center;width:24px;height:24px;min-height:0;padding:0;border:0;border-radius:50%;background:rgb(0 0 0/.45);color:#fff;opacity:0;transition:opacity .15s}
    #holeai-extension-host .cx-tile:hover .cx-eye,#holeai-extension-host .cx-eye:focus-visible{opacity:1}
    #holeai-extension-host .cx-tile small{font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .cx-empty{padding:60px 10px;text-align:center;color:var(--muted);font-size:13px}
    #holeai-extension-host .cx-modal footer{display:flex;flex-direction:column;align-items:center;gap:6px;padding:12px 18px 16px;border-top:1px solid rgb(var(--border-rgb)/.6)}
    #holeai-extension-host .cx-addmedia{width:100%;height:44px;min-height:0;border:0;border-radius:999px;background:var(--text);color:var(--card);font-size:14px;font-weight:650}
    #holeai-extension-host .cx-addmedia:disabled{background:rgb(var(--muted-rgb));color:var(--faint)}
    #holeai-extension-host .cx-modal footer small{font-size:11.5px;color:var(--faint)}
    @media(hover:none){#holeai-extension-host .cx-eye{opacity:.9}}
    @media(max-width:760px){
      #holeai-extension-host .cx{padding:6px 8px calc(8px + env(safe-area-inset-bottom))}
      #holeai-extension-host .cx-box textarea,#holeai-extension-host .cx-amount input,#holeai-extension-host .cx-search input{font-size:16px}
      #holeai-extension-host .cx-send span{display:none}
      #holeai-extension-host .cx-confirm{flex-wrap:wrap}
      #holeai-extension-host .cx-modal-wrap{padding:0}
      #holeai-extension-host .cx-modal{width:100%;height:100%;border-radius:0}
      #holeai-extension-host .cx-grid{grid-template-columns:repeat(3,minmax(0,1fr))}
    }
  `}</style>;
}
