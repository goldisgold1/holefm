import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {createPortal} from 'react-dom';
import {api,setCSRF} from './api.ts';
import {Playground} from './playground.tsx';
import {Generate} from './generate.tsx';
import {PhoneApp,registerServiceWorker} from './phone-app.tsx';
import {StackedConnection} from './stacked-connection.tsx';
import {TelegramConnection} from './telegram-connection.tsx';
import {LaunchChecklist} from './launch-checklist.tsx';
import {Connections} from './connections.tsx';
import {PromptEditor} from './prompt-editor.tsx';
import {Team} from './team.tsx';
import {CreatorAccounts} from './creator-accounts.tsx';
import {Learning} from './learning.tsx';
import {QuietFans} from './quiet-fans.tsx';
import {NetworkCard,ShareCard} from './network.tsx';
import {TelegramMode,type TelegramView} from './telegram-mode.tsx';
import {StackedWorkspace,type StackedView} from './stacked-workspace.tsx';
import {TeamNotifications} from './notifications.tsx';
import {AssetDetails} from './asset-details.tsx';
import {ToolStyles} from './ui-styles.tsx';
import {CardHead,PageHero} from './page-hero.tsx';
import {Activity as ActivityIcon,AlertTriangle,Building2,ChevronDown,Users,Cpu,KeyRound,Link2,MessageCircle,PlugZap,ShoppingBag,Sparkles,Wallet} from 'lucide-react';
import './style.css';

function App(){
  const [auth,setAuth]=useState<any>(),[password,setPassword]=useState(''),[username,setUsername]=useState(''),[page,setPage]=useState('workspace'),[error,setError]=useState(''),[health,setHealth]=useState<any>(),[creatorId,setCreatorId]=useState(localStorage.getItem('holeai.creator')||'');
  const [ready,setReady]=useState(false),[stacked,setStacked]=useState<{view:StackedView;accountId:string;fanId?:string}>(),[telegram,setTelegram]=useState<{view:TelegramView;creatorId:string;fanId?:string}>();
  const frame=useRef<HTMLIFrameElement>(null);
  const [extensionHost,setExtensionHost]=useState<HTMLElement|null>(null),[noticeHost,setNoticeHost]=useState<HTMLElement|null>(null);
  // Script Center's media "i" (public/holeai-bridge.js): the item's details window, over the retained page.
  const [asset,setAsset]=useState<{accountId:string;id:string;preview?:{thumb?:string;url?:string;video?:boolean}}>();
  const reloadAuth=()=>api('/api/auth/status').then(a=>{setAuth(a);if(a.csrf)setCSRF(a.csrf);}).catch(e=>setError(e.message));
  useEffect(()=>{void reloadAuth();},[]);
  useEffect(()=>{if(!auth?.authenticated)return;const refresh=()=>api('/api/health').then(setHealth).catch(e=>setError(e.message));void refresh();const timer=setInterval(refresh,2000);return()=>clearInterval(timer);},[auth?.authenticated]);
  useEffect(()=>{const listener=(event:MessageEvent)=>{if(event.origin!==location.origin||event.source!==frame.current?.contentWindow)return;const data=event.data;if(data?.type==='holeai:ready')setReady(true);if(data?.type==='holeai:ui-ready'){const doc=frame.current?.contentDocument;setExtensionHost(doc?.getElementById('holeai-extension-host')??null);setNoticeHost(doc?.getElementById('holeai-notice-host')??null);}if(data?.type==='holeai:navigate'){if(data.stacked)setStacked(data.stacked);if(data.telegram)setTelegram(data.telegram);setPage(data.page);}if(data?.type==='holeai:stop')void toggleStop();if(data?.type==='holeai:creator'&&data.id){setCreatorId(data.id);localStorage.setItem('holeai.creator',data.id);}if(data?.type==='holeai:error')setError(data.error);if(data?.type==='holeai:asset'&&typeof data.id==='string')setAsset({accountId:String(data.accountId||localStorage.getItem('holeai.creator')||''),id:data.id,preview:data.preview});if(data?.type==='holeai:logout'){setReady(false);setExtensionHost(null);setNoticeHost(null);void reloadAuth();}};window.addEventListener('message',listener);return()=>window.removeEventListener('message',listener);},[health?.control.stopped]);
  useEffect(()=>{(frame.current?.contentWindow as any)?.holeaiUi?.show(page);},[page,extensionHost]);
  useEffect(()=>{(frame.current?.contentWindow as any)?.holeaiUi?.health(health);},[health,extensionHost]);
  async function toggleStop(){try{await api('/api/control','POST',{stopped:!health?.control.stopped});setHealth(await api('/api/health'));}catch(e){setError((e as Error).message);}}
  async function signIn(e:React.FormEvent){e.preventDefault();try{const result=await api(auth.setupRequired?'/api/auth/setup':'/api/auth/login','POST',auth.setupRequired||!username.trim()?{password}:{username:username.trim(),password});setPassword('');setCSRF(result.csrf);await reloadAuth();setError('');if(!location.search&&location.pathname==='/')location.replace('/');}catch(e){setError((e as Error).message);}}
  if(!auth)return <div className="loading">Loading hole.fm…</div>;
  if(!auth.authenticated)return <main className="auth"><div className="auth-card"><img className="auth-wordmark" src="/brand/holefm-wordmark-white.png" alt="hole.fm"/><p>Your local creator workspace.</p><form onSubmit={signIn}>{!auth.setupRequired&&<label>Username<input type="text" autoComplete="username" autoCapitalize="none" placeholder="Leave empty if you are the owner" value={username} onChange={e=>setUsername(e.target.value)}/></label>}<label>{auth.setupRequired?'Create an operator password':'Password'}<input type="password" minLength={auth.setupRequired?12:1} autoComplete={auth.setupRequired?'new-password':'current-password'} value={password} onChange={e=>setPassword(e.target.value)} required/></label>{auth.setupRequired&&<small>Use at least 12 characters. This protects conversations and your model connection on this computer.</small>}<button className="primary" type="submit">{auth.setupRequired?'Create workspace':'Sign in'}</button></form>{error&&<p role="alert" className="error">{error}</p>}</div></main>;
  return <div className="holeai-native-root"><iframe ref={frame} title="hole.fm retained creator interface" src="/demo-app/index.html" sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-top-navigation-by-user-activation allow-downloads"/>
    {extensionHost&&createPortal(<div className="holeai-content">
      <ToolStyles/>
      {page==='playground'&&<Playground creatorId={creatorId} setCreatorId={setCreatorId} ready={ready} onError={setError}/>}
      {page==='generate'&&<Generate onError={setError}/>}
      {page==='connection'&&<Connection onError={setError}/>}
      {page==='activity'&&<ActivityView onError={setError}/>}
      {page==='phone'&&<PhoneApp onError={setError}/>}
      {/* Owner 2026-10-15: "in the settings team I cannot find any settings related to adding anything": logins and roles get their own page. */}
      {page==='logins'&&<main className="narrow"><PageHero tone="violet" icon={<Users size={22}/>} kicker="Settings" title="Team logins" sub="Add a login for each person, give them a role (COO, Manager, Chatter, Personal) and pick which parts of hole.fm they can open."/><Team/></main>}
      {page==='agencies'&&<main className="narrow"><PageHero tone="violet" icon={<Building2 size={22}/>} kicker="Settings" title="Agency accounts" sub="Each agency account is its own private hole.fm: chatting, Generate and Marketing for all of its creators."/><CreatorAccounts/></main>}
      {page==='telegram'&&<TelegramMode key={`tg:${telegram?.creatorId??''}`} creatorId={telegram?.creatorId||undefined} view={telegram?.view??'messages'} fanId={telegram?.fanId||undefined} onError={setError}/>}
      {page==='stacked'&&stacked&&<StackedWorkspace accountId={stacked.accountId} view={stacked.view} fanId={stacked.fanId} onError={setError}/>}
    </div>,extensionHost)}
    {noticeHost&&asset?.accountId&&createPortal(<AssetDetails accountId={asset.accountId} mediaId={asset.id} preview={asset.preview} onClose={()=>setAsset(undefined)} onError={setError}/>,noticeHost)}
    {noticeHost&&error&&createPortal(<div className="holeai-notice" role="alert">{error}<button onClick={()=>setError('')}>Dismiss</button></div>,noticeHost)}
  </div>;
}
function Connection({onError}:{onError:(s:string)=>void}){
  const [config,setConfig]=useState<any>(),[key,setKey]=useState(''),[saved,setSaved]=useState(false);
  useEffect(()=>{api('/api/provider').then(setConfig).catch(e=>onError(e.message));},[]);
  // Owner 2026-10-12 ("remove anything the customer dont need to see", "some sections feel vibecoded"): what a page owner needs up
  // front (the key, the switch, the spend limits); the model plumbing folded under Advanced.
  const live=(c:any)=>c.enabled&&(c.hasKey||c.environmentKey);
  const hero=(c?:any)=><PageHero tone="violet" icon={<PlugZap size={22}/>} kicker="Settings" title="AI connection" sub="The key the AI runs on and how much it may spend. Fans never see any of this."
    chips={c?[{text:live(c)?'Connected':'Not connected',tone:live(c)?'good':'bad'},{text:`$${c.dailyLimit} a day`},{text:`$${c.totalLimit} in total`}]:[]}/>;
  if(!config)return <main className="narrow">{hero()}<div className="loading">Loading…</div><Connections/><StackedConnection/><TelegramConnection/></main>;
  const updateBrain=(patch:Record<string,unknown>)=>{setConfig({...config,brain:{...config.brain,...patch}});setSaved(false);};
  const updateFallback=(patch:Record<string,unknown>)=>{setConfig({...config,fallback:{enabled:false,model:'',providerOnly:[],inputPrice:0,outputPrice:0,...config.fallback,...patch}});setSaved(false);};
  const save=()=>api('/api/provider','PUT',{key:key||undefined,enabled:config.enabled,model:config.model,inputPrice:config.inputPrice,outputPrice:config.outputPrice,dailyLimit:config.dailyLimit,totalLimit:config.totalLimit,providerOnly:config.providerOnly,brain:config.brain,fallback:config.fallback?.model?config.fallback:undefined}).then(c=>{setConfig(c);setKey('');setSaved(true);}).catch(e=>onError(e.message));
  return <main className="narrow">{hero(config)}
    <LaunchChecklist/>
    <Connections/>
    <ShareCard onError={onError}/>
    <PromptEditor/>
    <section className="card"><CardHead icon={<KeyRound size={16}/>} title="Key and switch" sub="The key stays on this server; the browser never sees it again."/>
      <label>OpenRouter API key<input type="password" value={key} autoComplete="off" placeholder={config.hasKey?'Key saved: leave blank to keep it':'Paste your OpenRouter key'} onChange={e=>{setKey(e.target.value);setSaved(false);}}/></label>
      <label className="check"><input type="checkbox" checked={config.enabled} onChange={e=>{setConfig({...config,enabled:e.target.checked});setSaved(false);}}/>AI replies on</label>
    </section>
    <section className="card"><CardHead icon={<Wallet size={16}/>} title="Spend limits" sub="Every AI call stops at these, live chats included."/>
      <div className="field-grid"><label>A day ($)<input type="number" min="0" step="0.1" value={config.dailyLimit} onChange={e=>{setConfig({...config,dailyLimit:Number(e.target.value)});setSaved(false);}}/></label><label>In total ($)<input type="number" min="0" step="0.1" value={config.totalLimit} onChange={e=>{setConfig({...config,totalLimit:Number(e.target.value)});setSaved(false);}}/></label></div>
      <small>Both limits count before a call starts; the real cost replaces the estimate when it comes back.</small>
    </section>
    <details className="card hx-advanced"><summary><span className="hx-ic" aria-hidden="true"><Cpu size={16}/></span><span><b>Advanced: models and routes</b><small>For your developer. The defaults are tested.</small></span><ChevronDown className="hx-advanced-chev" size={16} aria-hidden="true"/></summary>
      <section className="hx-sub"><h3>Brain</h3><p className="muted">Reads each fan message: intent, buying interest, heat, a writing brief. It cannot set prices or send media.</p><label className="check"><input aria-label="Enable Brain evaluator" type="checkbox" checked={config.brain?.enabled??false} onChange={e=>updateBrain({enabled:e.target.checked})}/>Use the separate Brain</label><label>Brain model<input aria-label="Brain model" value={config.brain?.model??''} onChange={e=>updateBrain({model:e.target.value})}/></label><label>Brain provider route<input aria-label="Brain provider route" placeholder="An explicitly chosen OpenRouter provider" value={config.brain?.providerOnly?.join(', ')??''} onChange={e=>updateBrain({providerOnly:e.target.value.split(',').map(s=>s.trim()).filter(Boolean)})}/></label><div className="field-grid"><label>Input ($ / million tokens)<input type="number" min="0" step="0.01" value={config.brain?.inputPrice??0} onChange={e=>updateBrain({inputPrice:Number(e.target.value)})}/></label><label>Output ($ / million tokens)<input type="number" min="0" step="0.01" value={config.brain?.outputPrice??0} onChange={e=>updateBrain({outputPrice:Number(e.target.value)})}/></label></div></section>
      <section className="hx-sub"><h3>Writer</h3><p className="muted">Writes every AI step in her voice. Fixed script steps keep their saved words and skip it.</p><label>Writer model<input aria-label="Replier model" value={config.model} onChange={e=>{setConfig({...config,model:e.target.value});setSaved(false);}}/></label><div className="field-grid"><label>Input ($ / million tokens)<input type="number" min="0" step="0.01" value={config.inputPrice??0} onChange={e=>{setConfig({...config,inputPrice:Number(e.target.value)});setSaved(false);}}/></label><label>Output ($ / million tokens)<input type="number" min="0" step="0.01" value={config.outputPrice??0} onChange={e=>{setConfig({...config,outputPrice:Number(e.target.value)});setSaved(false);}}/></label></div><label>Writer provider route<input value={config.providerOnly.join(', ')} onChange={e=>setConfig({...config,providerOnly:e.target.value.split(',').map(s=>s.trim()).filter(Boolean)})}/></label><small>Each route has its own privacy terms. Without a backup writer, replies stop while the route is down. Keep OpenRouter prompt logging off.</small></section>
      <section className="hx-sub"><h3>Backup writer</h3><p className="muted">Only when the writer is down after its retries, so a fan is never left without a reply. Off by default: it changes the voice and where messages are processed.</p><label className="check"><input aria-label="Enable backup writer" type="checkbox" checked={config.fallback?.enabled??false} onChange={e=>updateFallback({enabled:e.target.checked})}/>Use a backup writer</label><label>Backup model<input aria-label="Backup model" value={config.fallback?.model??''} onChange={e=>updateFallback({model:e.target.value})}/></label><label>Backup provider route<input aria-label="Backup provider route" placeholder="An explicitly chosen OpenRouter provider" value={config.fallback?.providerOnly?.join(', ')??''} onChange={e=>updateFallback({providerOnly:e.target.value.split(',').map(s=>s.trim()).filter(Boolean)})}/></label><div className="field-grid"><label>Input ($ / million tokens)<input type="number" min="0" step="0.01" value={config.fallback?.inputPrice??0} onChange={e=>updateFallback({inputPrice:Number(e.target.value)})}/></label><label>Output ($ / million tokens)<input type="number" min="0" step="0.01" value={config.fallback?.outputPrice??0} onChange={e=>updateFallback({outputPrice:Number(e.target.value)})}/></label></div></section>
    </details>
    <div className="hx-save"><button className="primary" onClick={()=>void save()}>Save</button>{saved&&<span className="success">Saved. The key is never sent back to the browser.</span>}</div>
    <StackedConnection/><TelegramConnection/>
  </main>;
}
/** An audit action as a sentence, with what kind of thing it was (its icon). */
const EVENT_TEXT:Record<string,string>={local_message_accepted:'Her reply went out',message_received:'A fan wrote',brain_signal_applied:'The Brain read his message',generation_queued:'A reply was queued',
  test_conversation_created:'Test chat started',qa_feedback:'You rated a reply',voice_fill:'Voice lines added',stacked_vault_refreshed:'Vault synced from Stacked',voice_candidates_learned:'Voice lines learned from her chats'};
const eventKind=(a:string)=>/fail|error|stop|refund|safety/.test(a)?'bad':/message|reply|generation/.test(a)?'chat':/brain|signal|voice|qa/.test(a)?'ai':/purchase|offer|ppv|tip|sale/.test(a)?'sale':/stacked|telegram|fanvue|sync|vault/.test(a)?'sync':'other';
const KIND_ICON:Record<string,React.ReactNode>={bad:<AlertTriangle size={15}/>,chat:<MessageCircle size={15}/>,ai:<Sparkles size={15}/>,sale:<ShoppingBag size={15}/>,sync:<Link2 size={15}/>,other:<ActivityIcon size={15}/>};
const eventText=(a:string)=>EVENT_TEXT[a]??(a.charAt(0).toUpperCase()+a.slice(1).replace(/_/g,' '));
function ActivityView({onError}:{onError:(s:string)=>void}){
  const [audit,setAudit]=useState<any[]>([]),[stats,setStats]=useState<any>();useEffect(()=>{Promise.all([api('/api/audit'),api('/api/analytics')]).then(([a,s])=>{setAudit(a);setStats(s);}).catch(e=>onError(e.message));},[]);
  return <main className="narrow wide">
    <PageHero tone="blue" icon={<ActivityIcon size={22}/>} kicker="Settings" title="Engine activity" sub="What the AI did, newest first. Private messages stay in each chat."/>
    <div className="hx-stats">
      <div className="hx-stat"><span className="hx-ic" aria-hidden="true"><Wallet size={18}/></span><div><small>AI cost</small><b>${Number(stats?.spend.total??0).toFixed(4)}</b></div></div>
      <div className="hx-stat"><span className="hx-ic" aria-hidden="true"><Sparkles size={18}/></span><div><small>Replies written</small><b>{stats?.jobs.length??0}</b></div></div>
      <div className="hx-stat"><span className="hx-ic" aria-hidden="true"><ShoppingBag size={18}/></span><div><small>Test purchases</small><b>{stats?.purchases.length??0}</b></div></div>
    </div>
    <Learning/>
    <NetworkCard/>
    <QuietFans/>
    <TeamNotifications onError={onError}/>
    <section className="card"><CardHead icon={<ActivityIcon size={16}/>} title="Activity" sub={`${audit.length} events. Tap one for its details.`}/>
      <ul className="hx-feed">{audit.map(a=>{const kind=eventKind(String(a.action));return <li key={a.id}><span className={`hx-ic ${kind}`} aria-hidden="true">{KIND_ICON[kind]}</span><div className="hx-feed-main"><b>{eventText(String(a.action))}</b><small>{new Date(a.at).toLocaleString()}</small>
        <details><summary>Details</summary><code>{JSON.stringify(Object.fromEntries(Object.entries(a).filter(([k])=>!['at','action','id'].includes(k))))}</code></details></div></li>;})}</ul>
    </section>
  </main>;
}
registerServiceWorker();
createRoot(document.getElementById('root')!).render(<App/>);
