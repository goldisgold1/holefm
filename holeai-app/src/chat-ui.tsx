// hole.fm's own chats (Stacked inbox, Playground) in the dashboard's chat design, the one its Custom AI chat preview and
// Persona phone use: the fan on the left in the card colour, her on the right in the Chat section indigo, faint day
// labels, bubbles grouped by sender, a pill compose bar. Photos open full size and videos play in the viewer.
import React,{useEffect,useRef,useState} from 'react';
import {ChevronLeft,ChevronRight,Lock,Play,X} from 'lucide-react';

export type ChatMedia={kind:'image'|'video'|'audio'|'file';url?:string;thumb?:string;locked?:boolean;duration?:number;name?:string;assetId?:string};

const at=(v:number|string)=>typeof v==='number'?v:new Date(v).getTime();
export const clock=(v:number|string)=>new Date(at(v)).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});
/** "Today", "Yesterday", "Monday" within a week, then "Sep 24". */
export function dayLabel(v:number|string){
  const d=new Date(at(v)),today=new Date();today.setHours(0,0,0,0);
  const day=new Date(d);day.setHours(0,0,0,0);const diff=Math.round((today.getTime()-day.getTime())/86400_000);
  return diff===0?'Today':diff===1?'Yesterday':diff<7?d.toLocaleDateString([],{weekday:'long'}):d.toLocaleDateString([],{month:'short',day:'numeric',...(d.getFullYear()!==today.getFullYear()?{year:'numeric'}:{})});
}
/** Same sender within two minutes is one group: tight spacing, the time under its last bubble only. */
export function groupOf<T>(list:T[],i:number,side:(m:T)=>string,time:(m:T)=>number|string){
  const m=list[i],prev=list[i-1],next=list[i+1],t=at(time(m));
  const day=!prev||new Date(at(time(prev))).toDateString()!==new Date(t).toDateString();
  return {day,grouped:!!prev&&!day&&side(prev)===side(m)&&t-at(time(prev))<120_000,last:!next||side(next)!==side(m)||at(time(next))-t>=120_000,gap:prev?t-at(time(prev)):0};
}
const duration=(s?:number)=>s?`${Math.floor(s/60)}:${String(Math.round(s%60)).padStart(2,'0')}`:'';

export function Avatar({name,online,size=34}:{name:string;online?:boolean;size?:number}){
  return <span className="hc-av" style={{width:size,height:size,fontSize:Math.round(size*.38)}} aria-hidden>{(name.trim().charAt(0)||'?').toUpperCase()}{online&&<i/>}</span>;
}
export function Typing({label}:{label:string}){return <div className="hc-row her"><div className="hc-typing" aria-label={label}><i/><i/><i/></div></div>;}

/** Photos and videos in a message: tap one to open it. Locked items stay blurred. */
export function MediaTiles({items,onOpen}:{items:ChatMedia[];onOpen?:(index:number)=>void}){
  const visual=items.filter(m=>m.kind==='image'||m.kind==='video');
  if(!visual.length)return null;
  return <div className={`hc-media n${Math.min(visual.length,4)}`}>{visual.slice(0,4).map((m,i)=><button type="button" key={i} className={`hc-tile${m.locked?' locked':''}`} aria-label={`${m.locked?'Locked ':''}${m.kind==='video'?'video':'photo'}${m.name?` ${m.name}`:''}`} onClick={()=>onOpen?.(items.indexOf(m))} disabled={!onOpen}>
    {m.thumb?<img src={m.thumb} alt="" loading="lazy"/>:m.kind==='video'&&m.url?<video src={m.url} preload="metadata" muted playsInline/>:<span className="hc-tile-art"/>}
    {m.locked?<span className="hc-tile-lock"><Lock size={18}/></span>:m.kind==='video'&&<span className="hc-play"><Play size={16} fill="currentColor"/></span>}
    {m.kind==='video'&&m.duration?<span className="hc-dur">{duration(m.duration)}</span>:null}
    {i===3&&visual.length>4&&<span className="hc-more">+{visual.length-4}</span>}
  </button>)}</div>;
}
export function Voice({item}:{item:ChatMedia}){return item.url?<audio className="hc-audio" controls preload="none" src={item.url}/>:null;}

/**
 * Full-screen viewer: the photo at full size, or the video playing with controls. Items known only by their vault id
 * (a paid message the AI sent) are fetched through `resolve`.
 */
export function MediaViewer({items,index,onClose,resolve}:{items:ChatMedia[];index:number;onClose:()=>void;resolve?:(assetId:string)=>Promise<ChatMedia|undefined>}){
  const ref=useRef<HTMLDialogElement>(null),[i,setI]=useState(index),[full,setFull]=useState<Record<number,ChatMedia>>({});
  const visual=items.map((m,k)=>({m:full[k]??m,k})).filter(x=>x.m.kind==='image'||x.m.kind==='video');
  const pos=Math.max(0,visual.findIndex(x=>x.k===i)),cur=visual[pos];
  useEffect(()=>{const node=ref.current;node?.showModal();return()=>node?.close();},[]);
  useEffect(()=>{const item=cur?.m;if(!item||item.url||!item.assetId||!resolve)return;let live=true;
    void resolve(item.assetId).then(r=>{if(live&&r)setFull(f=>({...f,[cur.k]:{...item,...r}}));}).catch(()=>{});return()=>{live=false;};},[cur?.k]);// eslint-disable-line react-hooks/exhaustive-deps
  const step=(d:number)=>{const next=visual[(pos+d+visual.length)%visual.length];if(next)setI(next.k);};
  if(!cur)return null;
  const m=cur.m,src=m.url??m.thumb;
  return <dialog ref={ref} className="hc-viewer" aria-label={m.kind==='video'?'Video':'Photo'} onCancel={e=>{e.preventDefault();onClose();}} onClick={e=>{if(e.target===e.currentTarget)onClose();}}
    onKeyDown={e=>{if(e.key==='ArrowRight')step(1);if(e.key==='ArrowLeft')step(-1);}}>
    <button className="hc-viewer-x" aria-label="Close" onClick={onClose}><X size={18}/></button>
    {visual.length>1&&<><button className="hc-viewer-nav prev" aria-label="Previous" onClick={()=>step(-1)}><ChevronLeft size={22}/></button><button className="hc-viewer-nav next" aria-label="Next" onClick={()=>step(1)}><ChevronRight size={22}/></button></>}
    <figure>
      {!src?<span className="hc-viewer-wait">Loading…</span>:m.kind==='video'&&m.url?<video key={m.url} src={m.url} poster={m.thumb} controls autoPlay playsInline/>:<img key={src} src={src} alt={m.name??''}/>}
      <figcaption>{m.locked?'Blurred preview: the fan sees this until he unlocks it. ':''}{m.kind==='video'&&!m.url?'Video preview frame. ':''}{visual.length>1?`${pos+1} of ${visual.length}`:''}</figcaption>
    </figure>
  </dialog>;
}

export function ChatStyles(){
  return <style>{`
    #holeai-extension-host .hc{--sec:#6366f1;--sec-rgb:99 102 241;--sec-ink:color-mix(in oklab,var(--sec) 70%,#000);--her:linear-gradient(180deg,color-mix(in oklab,var(--sec) 78%,#fff),var(--sec))}
    :root[data-theme="dark"] #holeai-extension-host .hc{--sec-ink:color-mix(in oklab,var(--sec) 72%,#fff);--her:color-mix(in oklab,var(--sec) 86%,#000)}
    #holeai-extension-host .hc-av{position:relative;display:inline-grid;place-items:center;flex-shrink:0;border-radius:50%;background:rgb(var(--sec-rgb)/.18);color:var(--sec-ink);font-weight:700}
    #holeai-extension-host .hc-av i{position:absolute;right:-1px;bottom:-1px;width:10px;height:10px;border-radius:50%;background:#34c759;box-shadow:0 0 0 2px var(--card)}
    #holeai-extension-host .hc-thread{flex:1;min-height:0;overflow-y:auto;padding:14px 18px 18px;display:flex;flex-direction:column;gap:6px;background:rgb(var(--muted-rgb)/.22);scrollbar-width:thin}
    #holeai-extension-host .hc-day{align-self:center;margin:12px 0 4px;font-size:11px;line-height:15px;color:var(--faint)}
    #holeai-extension-host .hc-sys{align-self:center;margin:2px 0;max-width:80%;text-align:center;font-size:11px;line-height:15px;color:var(--faint)}
    #holeai-extension-host .hc-row{display:flex;flex-direction:column;gap:3px;max-width:min(72%,520px)}
    #holeai-extension-host .hc-row.fan{align-self:flex-start;align-items:flex-start}
    #holeai-extension-host .hc-row.her{align-self:flex-end;align-items:flex-end}
    #holeai-extension-host .hc-row.grouped{margin-top:-3px}
    #holeai-extension-host .hc-bubble{padding:8px 13px;border-radius:18px;font-size:13.5px;line-height:19px;white-space:pre-wrap;overflow-wrap:anywhere;animation:hcPop .24s cubic-bezier(.22,1,.36,1)}
    #holeai-extension-host .hc-row.fan .hc-bubble{background:var(--card);color:var(--text);box-shadow:0 0 0 1px rgb(var(--border-rgb)/.8);border-bottom-left-radius:6px}
    #holeai-extension-host .hc-row.her .hc-bubble{background:var(--her);color:#fff;border-bottom-right-radius:6px}
    #holeai-extension-host .hc-row.fan.grouped>.hc-bubble:first-child{border-top-left-radius:6px}
    #holeai-extension-host .hc-row.her.grouped>.hc-bubble:first-child{border-top-right-radius:6px}
    #holeai-extension-host .hc-bubble.removed{background:transparent!important;color:var(--faint)!important;box-shadow:inset 0 0 0 1px rgb(var(--border-rgb)/.8)!important;font-style:italic}
    #holeai-extension-host .hc-time{font-size:11px;line-height:15px;color:var(--faint);padding:0 4px;font-variant-numeric:tabular-nums}
    #holeai-extension-host .hc-time b{font-weight:600;color:var(--sec-ink)}
    #holeai-extension-host .hc-typing{display:inline-flex;align-items:center;gap:4px;height:34px;padding:0 13px;border-radius:18px 18px 6px 18px;background:rgb(var(--sec-rgb)/.16)}
    #holeai-extension-host .hc-typing i{width:6px;height:6px;border-radius:50%;background:var(--sec-ink);opacity:.45;animation:hcDot .9s ease-in-out infinite}
    #holeai-extension-host .hc-typing i:nth-child(2){animation-delay:.15s}#holeai-extension-host .hc-typing i:nth-child(3){animation-delay:.3s}
    @keyframes hcDot{0%,60%,100%{opacity:.3;transform:none}30%{opacity:.9;transform:translateY(-3px)}}
    @keyframes hcPop{from{opacity:0;transform:translateY(4px) scale(.98)}to{opacity:1;transform:none}}
    #holeai-extension-host .hc-media{display:grid;gap:3px;width:min(300px,62vw);border-radius:16px;overflow:hidden}
    #holeai-extension-host .hc-media.n1{width:min(240px,56vw)}#holeai-extension-host .hc-media.n2,#holeai-extension-host .hc-media.n3,#holeai-extension-host .hc-media.n4{grid-template-columns:1fr 1fr}
    #holeai-extension-host .hc-media.n3 .hc-tile:first-child{grid-row:span 2;aspect-ratio:auto}
    #holeai-extension-host .hc-tile{position:relative;display:block;aspect-ratio:4/5;padding:0;border:0;border-radius:0;overflow:hidden;background:rgb(var(--muted-rgb)/.7);cursor:zoom-in}
    #holeai-extension-host .hc-tile:disabled{cursor:default}
    #holeai-extension-host .hc-tile img,#holeai-extension-host .hc-tile video{width:100%;height:100%;object-fit:cover;display:block}
    #holeai-extension-host .hc-tile.locked img{filter:blur(12px) brightness(.85);transform:scale(1.12)}
    #holeai-extension-host .hc-tile-art{position:absolute;inset:0;background:linear-gradient(150deg,rgb(var(--sec-rgb)/.55),rgb(var(--sec-rgb)/.12) 70%)}
    #holeai-extension-host .hc-play,#holeai-extension-host .hc-tile-lock{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);display:grid;place-items:center;width:38px;height:38px;border-radius:50%;background:rgb(0 0 0/.45);color:#fff;backdrop-filter:blur(4px)}
    #holeai-extension-host .hc-dur{position:absolute;right:6px;bottom:6px;padding:1px 6px;border-radius:999px;background:rgb(0 0 0/.55);color:#fff;font-size:10.5px;font-variant-numeric:tabular-nums}
    #holeai-extension-host .hc-more{position:absolute;inset:0;display:grid;place-items:center;background:rgb(0 0 0/.5);color:#fff;font-size:18px;font-weight:600}
    #holeai-extension-host .hc-audio{height:36px;width:min(260px,60vw)}
    #holeai-extension-host .hc-card{width:min(300px,62vw);border-radius:16px;overflow:hidden;background:var(--card);box-shadow:0 0 0 1px rgb(var(--border-rgb)/.8)}
    #holeai-extension-host .hc-card .hc-media{width:100%;border-radius:0}
    #holeai-extension-host .hc-card-foot{display:flex;align-items:center;gap:8px;padding:9px 12px}
    #holeai-extension-host .hc-card-foot>div{flex:1;min-width:0;display:flex;flex-direction:column}
    #holeai-extension-host .hc-card-foot b{font-size:15px;font-variant-numeric:tabular-nums}
    #holeai-extension-host .hc-card-foot small{font-size:11.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .hc-card-foot button{padding:6px 14px;font-size:12px;border:0;border-radius:999px;background:var(--sec);color:#fff}
    #holeai-extension-host .hc-state{font-size:11px;padding:2px 8px;border-radius:999px;background:rgb(var(--muted-rgb)/.9);color:var(--muted);white-space:nowrap}
    #holeai-extension-host .hc-state.good{background:color-mix(in srgb,var(--good) 16%,transparent);color:var(--good)}
    #holeai-extension-host .hc-compose{display:flex;align-items:center;gap:8px;padding:10px 12px 12px;border-top:1px solid rgb(var(--border-rgb)/.7);background:var(--card)}
    #holeai-extension-host .hc-compose input[type=text],#holeai-extension-host .hc-compose textarea{flex:1;min-width:0;min-height:38px;max-height:120px;padding:9px 15px;border:1px solid rgb(var(--border-rgb)/.9);border-radius:19px;background:rgb(var(--muted-rgb)/.4);color:var(--text);font:inherit;font-size:13.5px;line-height:19px;resize:none;outline:none;transition:border-color .15s,background .15s}
    #holeai-extension-host .hc-compose :is(input[type=text],textarea):focus{border-color:var(--sec);background:var(--card)}
    #holeai-extension-host .hc-send{display:grid;place-items:center;width:38px;height:38px;flex-shrink:0;padding:0;border:0;border-radius:50%;background:var(--sec);color:#fff;cursor:pointer;transition:opacity .15s,transform .2s cubic-bezier(.22,1,.36,1)}
    #holeai-extension-host .hc-send:hover:not(:disabled){transform:scale(1.06)}
    #holeai-extension-host .hc-send:disabled{opacity:.35;cursor:default}
    #holeai-extension-host .hc-tip{background:transparent;color:var(--sec);border:1px solid var(--sec)}
    #holeai-extension-host .hc-icon{display:grid;place-items:center;width:34px;height:34px;flex-shrink:0;padding:0;border:0;border-radius:50%;background:transparent;color:var(--muted)}
    #holeai-extension-host .hc-icon:hover,#holeai-extension-host .hc-icon.on{background:rgb(var(--sec-rgb)/.14);color:var(--sec-ink)}
    #holeai-extension-host .hc-viewer{position:fixed;inset:0;width:100vw;height:100vh;max-width:none;max-height:none;margin:0;padding:0;border:0;background:rgb(0 0 0/.9);color:#fff;display:flex;align-items:center;justify-content:center}
    #holeai-extension-host .hc-viewer::backdrop{background:transparent}
    #holeai-extension-host .hc-viewer figure{margin:0;display:flex;flex-direction:column;align-items:center;gap:10px}
    #holeai-extension-host .hc-viewer :is(img,video){max-width:min(92vw,1100px);max-height:84vh;border-radius:10px;background:#000}
    #holeai-extension-host .hc-viewer figcaption{font-size:12px;color:rgb(255 255 255/.7);min-height:16px}
    #holeai-extension-host .hc-viewer-wait{color:rgb(255 255 255/.7)}
    #holeai-extension-host .hc-viewer-x,#holeai-extension-host .hc-viewer-nav{position:absolute;display:grid;place-items:center;width:42px;height:42px;padding:0;border:0;border-radius:50%;background:rgb(255 255 255/.12);color:#fff;cursor:pointer}
    #holeai-extension-host .hc-viewer-x{top:16px;right:16px}
    #holeai-extension-host .hc-viewer-nav{top:50%;transform:translateY(-50%)}#holeai-extension-host .hc-viewer-nav.prev{left:16px}#holeai-extension-host .hc-viewer-nav.next{right:16px}
    @media(prefers-reduced-motion:reduce){#holeai-extension-host .hc-bubble,#holeai-extension-host .hc-typing i{animation:none}}
  `}</style>;
}
