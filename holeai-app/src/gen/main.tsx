// Generate mode (/generate): aio.fm's studio in the hole.fm chatting theme. Create · Vault · Models · Tools.
import {useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {createPortal} from 'react-dom';
import {ChevronDown,Settings as Gear} from 'lucide-react';
import {api,setCSRF} from '../api.ts';
import {Toasts,useData,money,type Job} from './lib.tsx';
import {Create} from './create.tsx';
import {Vault} from './vault.tsx';
import {Models} from './models.tsx';
import {GenSettings} from './settings.tsx';
import './gen.css';

const MODES:{key:string;label:string;sub:string;href?:string;external?:boolean}[]=[{key:'marketing',label:'Marketing',sub:'Reels, Tests, funnels and the Engine',href:'/api/auth/marketing'},
  {key:'chatting',label:'Chatting',sub:'AI chatting, Stacked, Telegram',href:'/?app=chatting'},{key:'generate',label:'Generate',sub:'Create, tools and models'},
  {key:'self',label:'Self Transcendence',sub:'Your private Transcendence OS workspace',href:'/api/auth/self'}];

function useRoute(){
  const read=()=>(location.hash.replace(/^#\/?/,'')||'create/generate');
  const [route,setRoute]=useState(read);
  useEffect(()=>{const on=()=>setRoute(read());window.addEventListener('hashchange',on);return()=>window.removeEventListener('hashchange',on);},[]);
  return route;
}

function ModeMenu(){
  const [open,setOpen]=useState(false);const ref=useRef<HTMLButtonElement>(null);
  useEffect(()=>{if(!open)return;const off=(e:MouseEvent)=>{if(!(e.target as HTMLElement).closest('.g-modes,.g-brand'))setOpen(false);};document.addEventListener('mousedown',off);return()=>document.removeEventListener('mousedown',off);},[open]);
  const r=ref.current?.getBoundingClientRect();
  return <>
    <button ref={ref} className="g-brand" aria-haspopup="menu" aria-expanded={open} onClick={()=>setOpen(o=>!o)}><img className="g-wordmark" src="/brand/holefm-wordmark-white.png" alt="hole.fm"/><small>Generate</small><ChevronDown size={14} style={{opacity:.6}}/></button>
    {/* Drawn on the page body: inside the blurred top bar a fixed menu sat under the page and clicks missed it. */}
    {open&&r&&createPortal(<div className="g-modes" role="menu" style={{left:r.left,top:r.bottom+6}}>{MODES.map(m=>{const here=m.key==='generate';
      return <a key={m.key} role="menuitem" className={`m${here?' here':''}`} href={m.href??'#/create/generate'} {...(m.external?{target:'_blank',rel:'noopener'}:{})} onClick={()=>setOpen(false)}>
          <span><b>{m.label}</b><small>{m.sub}</small></span><i>{here?'✓':m.external?'↗':'→'}</i></a>;})}</div>,document.body)}
  </>;
}

function Spend(){
  // Today's WaveSpeed runs (what they cost at the models' base prices).
  const jobs=useData<Job[]>('/api/generate/jobs');
  const today=new Date().toDateString(),spent=(jobs.data??[]).filter(j=>new Date(j.createdAt).toDateString()===today&&j.status!=='failed').reduce((s,j)=>s+j.price,0);
  return <span className="g-chip" title="WaveSpeed runs today, at the models' base prices">Today {money(spent)}</span>;
}

function App(){
  const [ready,setReady]=useState(false);const route=useRoute();
  useEffect(()=>{api<any>('/api/auth/status').then(s=>{if(!s.authenticated){location.href='/';return;}setCSRF(s.csrf??'');setReady(true);}).catch(()=>{location.href='/';});},[]);
  if(!ready)return <div style={{display:'grid',placeItems:'center',height:'100%',color:'var(--muted)'}}>Loading Generate…</div>;
  const top=route.split('/')[0];
  return <div className="g-shell">
    <header className="g-top">
      <ModeMenu/>
      <nav className="g-nav" aria-label="Generate">{[['create','Create'],['vault','Vault'],['models','Models'],['tools','Tools']].map(([k,l])=><a key={k} href={`#/${k==='create'?'create/generate':k}`} className={top===k?'on':''}>{l}</a>)}</nav>
      <div className="g-top-right"><Spend/><a className={`icon-btn${top==='settings'?' on':''}`} href="#/settings" title="Settings" aria-label="Settings"><Gear size={16}/></a></div>
    </header>
    <main className="g-stage">
      {top==='create'&&<Create tab={(route.split('/')[1]??'generate') as any}/>}
      {top==='vault'&&<Vault route={route}/>}
      {top==='models'&&<Models/>}
      {top==='settings'&&<GenSettings/>}
      {top==='tools'&&<iframe className="tools-frame" title="hole.fm Tools" src="/generate/tools/"/>}
    </main>
    <Toasts/>
  </div>;
}

if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
createRoot(document.getElementById('root')!).render(<App/>);
