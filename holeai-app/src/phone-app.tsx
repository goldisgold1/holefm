// Settings → Phone app (owner 2026-10-12: "a mobile version I can add as an app with Safari, with notifications on"): how to put
// hole.fm on the home screen, and notifications for this phone (Web Push: a whale waiting, a hand-off, a custom request).
import {useEffect,useState} from 'react';
import {Smartphone,Bell,BellOff,Send,Share,PlusSquare} from 'lucide-react';
import {api} from './api.ts';
import {CardHead,PageHero} from './page-hero.tsx';

interface Prefs {types:{alerts:boolean;ppv_sold:boolean;reply_failed:boolean;fan_wrote:boolean;marketing:boolean};quiet?:{start:number;end:number;tz:string}}
const KINDS:[keyof Prefs['types'],string,string][]=[['alerts','Team alerts','A whale waiting, a fan who needs you, a custom request, a reply to approve'],['ppv_sold','A PPV sells','With the price, real fans only'],['reply_failed','A reply failed','So a fan is never left waiting'],['fan_wrote','A fan writes','Every message from a real fan (busy)'],['marketing','Marketing reminders','A test Reel’s stats to fill from Insights (owners)']];
const hour=(h:number)=>`${h%12||12} ${h<12?'AM':'PM'}`;
const standalone=()=>window.matchMedia?.('(display-mode: standalone)').matches||(navigator as any).standalone===true;
const iOS=()=>/iPhone|iPad|iPod/.test(navigator.userAgent);
const toKey=(b64:string)=>{const s=b64.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-b64.length%4)%4);return Uint8Array.from(atob(s),c=>c.charCodeAt(0));};

/** Registers the app's service worker (public/sw.js) once the dashboard loads. */
export function registerServiceWorker(){if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});}

export function PhoneApp({onError}:{onError:(s:string)=>void}){
  const [state,setState]=useState<'loading'|'unsupported'|'off'|'on'|'blocked'>('loading'),[busy,setBusy]=useState(false),[note,setNote]=useState('');
  const [devices,setDevices]=useState<{id:string;device?:string;createdAt:number;lastOkAt?:number}[]>([]);
  const loadDevices=()=>api<any[]>('/api/push/devices').then(setDevices).catch(()=>{});
  const [prefs,setPrefs]=useState<Prefs>();
  useEffect(()=>{api<Prefs>('/api/push/prefs').then(setPrefs).catch(()=>{});},[]);
  async function save(next:{types?:Prefs['types'];quiet?:Prefs['quiet']|null}){try{setPrefs(await api<Prefs>('/api/push/prefs','PUT',next));}catch(e){onError((e as Error).message);}}
  useEffect(()=>{void (async()=>{
    if(!('serviceWorker' in navigator)||!('PushManager' in window)||!('Notification' in window)){setState('unsupported');return;}
    if(Notification.permission==='denied'){setState('blocked');return;}
    const reg=await navigator.serviceWorker.ready;const sub=await reg.pushManager.getSubscription();setState(sub?'on':'off');
  })();void loadDevices();},[]);
  async function turnOn(){
    setBusy(true);setNote('');
    try{
      const permission=await Notification.requestPermission();if(permission!=='granted'){setState(permission==='denied'?'blocked':'off');return;}
      const reg=await navigator.serviceWorker.ready;const {publicKey}=await api<{publicKey:string}>('/api/push/key');
      const sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:toKey(publicKey)});
      await api('/api/push/subscribe','POST',{subscription:sub.toJSON(),device:iOS()?'iPhone':/Android/.test(navigator.userAgent)?'Android':'Computer'});
      setState('on');setNote('On. A test is on its way.');await api('/api/push/test','POST');void loadDevices();
    }catch(e){onError((e as Error).message);}finally{setBusy(false);}
  }
  async function turnOff(){
    setBusy(true);
    try{const reg=await navigator.serviceWorker.ready;const sub=await reg.pushManager.getSubscription();if(sub){await api('/api/push/unsubscribe','POST',{endpoint:sub.endpoint});await sub.unsubscribe();}setState('off');void loadDevices();}
    catch(e){onError((e as Error).message);}finally{setBusy(false);}
  }
  async function test(){setBusy(true);try{const r=await api<{sent:number}>('/api/push/test','POST');setNote(r.sent?`Sent to ${r.sent} phone${r.sent===1?'':'s'}.`:'No phone has notifications on yet.');}catch(e){onError((e as Error).message);}finally{setBusy(false);}}
  const needsHomeScreen=iOS()&&!standalone();
  // In the dashboard's style (owner 2026-10-12: "some sections feel vibecoded"): a hero, the steps as tiles, switch rows.
  return <main className="narrow">
    <PageHero tone="pink" icon={<Smartphone size={22}/>} kicker="Settings" title="Phone app" sub="hole.fm on your home screen, with an alert when a whale is waiting, a fan needs you or a custom request comes in. The lock screen never shows the chat."
      chips={[{text:state==='on'?'Notifications on':state==='blocked'?'Notifications blocked':'Notifications off',tone:state==='on'?'good':state==='blocked'?'bad':'warn'},...(devices.length?[{text:`${devices.length} phone${devices.length===1?'':'s'}`}]:[])]}/>
    <section className="card"><CardHead icon={<PlusSquare size={16}/>} title="Add it to your home screen" sub="Once per phone."/>
      <ol className="hx-steps">
        <li><b>1</b><span>On the phone, open <strong>{location.host}</strong> in Safari (iPhone) or Chrome and sign in.</span></li>
        <li><b>2</b><span>Tap <Share size={13} style={{verticalAlign:'-2px'}}/> <strong>Share</strong>, then <strong>Add to Home Screen</strong>.</span></li>
        <li><b>3</b><span>Open <strong>hole.fm</strong> from the home screen, come back here and turn notifications on.</span></li>
      </ol>
    </section>
    <section className="card"><CardHead icon={<Bell size={16}/>} title="Notifications on this phone" sub={state==='on'?'On: alerts arrive even when hole.fm is closed.':'Off on this device.'}/>
      {needsHomeScreen?<p className="warning">On iPhone, notifications work only in the home-screen app: add it first, then open it from the home screen.</p>
      :state==='unsupported'?<p className="warning">This browser cannot show notifications.</p>
      :state==='blocked'?<p className="warning">Notifications are blocked for hole.fm. Allow them in the phone's Settings → Notifications → hole.fm, then come back.</p>
      :<div className="hx-actions">
        {state==='on'?<button disabled={busy} onClick={()=>void turnOff()}><BellOff size={15}/>Turn off on this device</button>
          :<button className="primary" disabled={busy||state==='loading'} onClick={()=>void turnOn()}><Bell size={15}/>{busy?'Turning on…':'Turn on notifications'}</button>}
        <button disabled={busy} onClick={()=>void test()}><Send size={15}/>Send a test</button>
        {note&&<span className="muted">{note}</span>}
      </div>}
      {devices.length>0&&<p className="muted hx-devices">On for: {devices.map(d=>`${d.device??'a device'} (since ${new Date(d.createdAt).toLocaleDateString()})`).join(', ')}</p>}
    </section>
    {prefs&&<section className="card"><CardHead icon={<Smartphone size={16}/>} title="What reaches your phones" sub="For everyone signed in to this account."/>
      <div className="hx-switches">
        {KINDS.map(([k,label,sub])=><label key={k} className="hx-switch-row"><span><b>{label}</b><small>{sub}</small></span><input type="checkbox" checked={prefs.types[k]} onChange={e=>void save({types:{...prefs.types,[k]:e.target.checked}})}/></label>)}
        <label className="hx-switch-row"><span><b>Quiet hours</b><small>{prefs.quiet?`No alerts from ${hour(prefs.quiet.start)} to ${hour(prefs.quiet.end)} (${prefs.quiet.tz})`:'Alerts any time'}</small></span><input type="checkbox" checked={!!prefs.quiet} onChange={e=>void save({quiet:e.target.checked?{start:23,end:8,tz:Intl.DateTimeFormat().resolvedOptions().timeZone}:null})}/></label>
        {prefs.quiet&&<div className="hx-quiet">
          <select value={prefs.quiet.start} onChange={e=>void save({quiet:{...prefs.quiet!,start:Number(e.target.value)}})}>{Array.from({length:24},(_,h)=><option key={h} value={h}>{hour(h)}</option>)}</select>to
          <select value={prefs.quiet.end} onChange={e=>void save({quiet:{...prefs.quiet!,end:Number(e.target.value)}})}>{Array.from({length:24},(_,h)=><option key={h} value={h}>{hour(h)}</option>)}</select></div>}
      </div>
    </section>}
  </main>;
}
