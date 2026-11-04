import {useEffect,useRef,useState} from 'react';
import {api,endpointMissing} from './api.ts';
import {Link2} from 'lucide-react';
import type {Creator} from '../shared/types.ts';
import {PaymentsReview} from './payments-review.tsx';

interface StackedCreator{userId:string;username:string;displayName?:string;}
interface StackedStatus{
  configured:boolean;liveSend:boolean;pollSeconds:number;pilotFanUserIds?:string[];dashboardWrites?:boolean;
  me?:{account:{type:string;id:string};name:string;keyPrefix:string;scopes:string[]};
  creators?:StackedCreator[];links:Record<string,string>;lastPollAt?:number;lastError?:string;
}
function linkSignature(links:Record<string,string>){
  return JSON.stringify(Object.entries(links).filter(([,id])=>id.trim()).sort(([a],[b])=>a.localeCompare(b)));
}
const pilotList=(text:string)=>[...new Set(text.split(/[\s,]+/).map(x=>x.trim()).filter(Boolean))];
function LiveSendDialog({names,pilots,busy,onCancel,onConfirm}:{names:string[];pilots:string[];busy:boolean;onCancel:()=>void;onConfirm:()=>void}){
  const dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const node=dialog.current;node?.showModal();return()=>{node?.close();};},[]);
  return <dialog ref={dialog} className="v3-dialog" aria-labelledby="stacked-live-title" aria-describedby="stacked-live-description" onCancel={e=>{e.preventDefault();if(!busy)onCancel();}}>
    <h2 id="stacked-live-title">Turn on live sending?</h2>
    <p id="stacked-live-description">Replies and paid offers can reach fans of these linked creators:</p>
    <ul>{names.map(name=><li key={name}>{name}</li>)}</ul>
    {pilots.length?<><p>Only these fans can receive messages:</p>
    <ul>{pilots.map(id=><li key={id}><code>{id}</code></li>)}</ul></>:<p><b>All her fans</b> on the linked pages can receive messages.</p>}
    <p className="muted">Off keeps planned sends in the log.</p>
    <div className="v3-actions"><button autoFocus disabled={busy} onClick={onCancel}>Cancel</button><button className="primary" disabled={busy} onClick={onConfirm}>{busy?'Saving…':'Turn on live sending'}</button></div>
  </dialog>;
}
export function StackedConnection(){
  const [status,setStatus]=useState<StackedStatus>(),[creators,setCreators]=useState<Creator[]>([]),[links,setLinks]=useState<Record<string,string>>({}),[pollSeconds,setPollSeconds]=useState(''),[pilots,setPilots]=useState(''),[loading,setLoading]=useState(true),[busy,setBusy]=useState(''),[missing,setMissing]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [confirmation,setConfirmation]=useState<{names:string[];links:Record<string,string>}>();
  const [paymentRefresh,setPaymentRefresh]=useState(0);
  const mounted=useRef(false),request=useRef(0);
  function apply(value:StackedStatus){setStatus(value);setLinks({...value.links});setPollSeconds(String(value.pollSeconds));setPilots((value.pilotFanUserIds??[]).join('\n'));setMissing(false);}
  async function refresh(){
    const version=++request.current;setLoading(true);setError('');
    const results=await Promise.allSettled([api<StackedStatus>('/api/stacked/status'),api<Creator[]>('/api/creators')]);
    if(!mounted.current||version!==request.current)return false;
    const [connection,local]=results;
    if(local.status==='fulfilled')setCreators(local.value);
    if(connection.status==='fulfilled')apply(connection.value);
    else{setMissing(endpointMissing(connection.reason));if(endpointMissing(connection.reason))setStatus(undefined);setError(endpointMissing(connection.reason)?'Stacked connection is not available on this server yet':(connection.reason as Error).message);}
    if(connection.status==='fulfilled'&&local.status==='rejected')setError('Local creators could not be loaded. Refresh to try again.');
    setLoading(false);return connection.status==='fulfilled';
  }
  useEffect(()=>{mounted.current=true;void refresh();return()=>{mounted.current=false;request.current++;};},[]);
  async function run(name:string,fn:()=>Promise<void>){
    setBusy(name);setError('');setNotice('');
    try{await fn();}catch(e){if(mounted.current)setError(endpointMissing(e)?'This Stacked action is not available on this server yet':(e as Error).message);}
    finally{if(mounted.current)setBusy('');}
  }
  const linksChanged=status!==undefined&&linkSignature(links)!==linkSignature(status.links);
  const poll=Number(pollSeconds),validPoll=pollSeconds.trim()!==''&&Number.isSafeInteger(poll)&&poll>=0&&poll<=3600;
  const savedPilots=status?.pilotFanUserIds??[],pilotsChanged=status!==undefined&&JSON.stringify(pilotList(pilots))!==JSON.stringify(savedPilots);
  const dirty=status!==undefined&&(linksChanged||poll!==status.pollSeconds||pilotsChanged);
  const savedLinks=Object.entries(status?.links??{}).filter(([,id])=>id.trim());
  const disabled=loading||!!busy||missing||!status;
  function linkedNames(current:Record<string,string>){
    return Object.entries(current).filter(([,id])=>id.trim()).map(([localId,stackedId])=>{
      const local=creators.find(c=>c.id===localId),remote=status?.creators?.find(c=>c.userId===stackedId);
      return `${local?.config.creatorName||local?.name||localId} → ${remote?`@${remote.username}${remote.displayName?` (${remote.displayName})`:''}`:stackedId}`;
    });
  }
  async function save(){
    const nextLinks=Object.fromEntries(Object.entries(links).filter(([,id])=>id.trim()));
    const nextPilots=pilotList(pilots);
    await api('/api/stacked/config','PUT',{links:nextLinks,pollSeconds:poll,pilotFanUserIds:nextPilots,...((linksChanged||!nextPilots.length)&&status?.liveSend?{liveSend:false}:{})});
    if(!mounted.current)return;
    if(await refresh())setNotice(linksChanged&&status?.liveSend?'Saved. Live sending is off for the changed links.':'Stacked settings saved');
  }
  async function enableLive(){
    if(!confirmation)return;
    const fresh=await api<StackedStatus>('/api/stacked/status');
    if(!mounted.current)return;
    if(!fresh.configured||linkSignature(fresh.links)!==linkSignature(confirmation.links)){
      apply(fresh);setConfirmation(undefined);throw new Error('The connection or creator links changed. Review them before enabling live sending.');
    }
    await api('/api/stacked/config','PUT',{liveSend:true});
    if(!mounted.current)return;
    setConfirmation(undefined);if(await refresh())setNotice('Live sending is on');
  }
  async function disableLive(){
    await api('/api/stacked/config','PUT',{liveSend:false});if(mounted.current&&await refresh())setNotice('Live sending is off');
  }
  async function sync(creatorId:string){
    const result=await api<{assets:number;lists:number;chats:number}>('/api/stacked/sync','POST',{creatorId});
    if(mounted.current)setNotice(`Synced ${result.assets} asset${result.assets===1?'':'s'}, ${result.lists} list${result.lists===1?'':'s'} and ${result.chats} chat${result.chats===1?'':'s'}.`);
  }
  async function pollNow(){
    const result=await api<{messages:number;payments:number}>('/api/stacked/poll','POST',{});
    if(!mounted.current)return;
    setPaymentRefresh(value=>value+1);
    if(await refresh())setNotice(`Polled ${result.messages} message${result.messages===1?'':'s'} and ${result.payments} payment${result.payments===1?'':'s'}.`);
  }
  return <section className="card stacked-section" aria-label="Stacked connection">
    <div className="v3-heading"><span className="hx-ic hx-ic-stk" aria-hidden="true"><Link2 size={16}/></span><h2>Stacked</h2><span className="pill">{loading?'Loading…':!status?'Unavailable':status.configured?'Server key configured':'No server key configured'}</span></div>
    <p className="muted">Paste the Stacked key in Connections above; it stays encrypted on the server.</p>
    {status?.me&&<><dl className="v3-details"><div><dt>Account</dt><dd>{status.me.account.type} · <code>{status.me.account.id}</code></dd></div><div><dt>Key name</dt><dd>{status.me.name}</dd></div></dl><h3>Scopes</h3><div className="stacked-scope-list">{status.me.scopes.length?status.me.scopes.map(scope=><span className="pill" key={scope}>{scope}</span>):<small>No scopes returned.</small>}</div></>}
    {status&&<><h3>Creator links</h3>{creators.length?creators.map(creator=>{
      const value=links[creator.id]??'',options=status.creators??[];
      return <div className="stacked-link" key={creator.id}><label>{creator.config.creatorName||creator.name}<select aria-label={`Stacked creator for ${creator.config.creatorName||creator.name}`} value={value} disabled={disabled} onChange={e=>{setLinks({...links,[creator.id]:e.target.value});setNotice('');}}><option value="">Not linked</option>{value&&!options.some(c=>c.userId===value)&&<option value={value}>Linked creator unavailable · {value}</option>}{options.map(c=><option key={c.userId} value={c.userId}>@{c.username}{c.displayName?` · ${c.displayName}`:''}</option>)}</select></label><button disabled={disabled||dirty||!status.configured||!status.links[creator.id]} onClick={()=>void run(`sync:${creator.id}`,()=>sync(creator.id))}>{busy===`sync:${creator.id}`?'Syncing…':'Sync'}</button></div>;
    }):<p className="muted">No local creators available.</p>}
    <label>Poll interval (seconds)<input aria-label="Stacked poll interval" type="number" min="0" max="3600" step="1" value={pollSeconds} disabled={disabled} onChange={e=>{setPollSeconds(e.target.value);setNotice('');}}/></label>
    <small>{validPoll?'0 = manual polling.':'Enter a whole number from 0 to 3600.'}</small>
    <label>Only these fans (optional, Stacked user IDs one per line; empty = all fans)<textarea aria-label="Pilot fan user IDs" rows={3} value={pilots} disabled={disabled} onChange={e=>{setPilots(e.target.value);setNotice('');}}/></label>
    <small>Only these fans are imported, answered or sent to. Empty = nobody.</small>
    {dirty&&<p className="muted">Save changes before syncing or enabling live sending.{linksChanged&&status.liveSend?' Changing links turns live sending off.':''}</p>}
    <div className="v3-actions"><button className="primary" disabled={disabled||!dirty||!validPoll} onClick={()=>void run('save',save)}>{busy==='save'?'Saving…':'Save Stacked settings'}</button></div></>}
    <label className="check"><input aria-label="Live sending" role="switch" type="checkbox" checked={status?.liveSend===true} disabled={disabled||(!status?.liveSend&&(!status?.configured||!savedLinks.length||dirty))} onChange={e=>{if(e.target.checked&&status)setConfirmation({names:linkedNames(status.links),links:{...status.links}});else void run('live',disableLive);}}/>Live sending</label>
    <small>Off = dry run: planned sends are logged, nothing reaches fans</small>
    <label className="check"><input aria-label="Dashboard actions" role="switch" type="checkbox" checked={status?.dashboardWrites===true} disabled={disabled||!status?.configured} onChange={e=>{const on=e.target.checked;if(on&&!window.confirm('Turn on Dashboard actions? Messages, mass messages, posts, uploads and list changes made on the Stacked pages will really happen on Stacked.'))return;void run('writes',async()=>{await api('/api/stacked/config','PUT',{dashboardWrites:on});if(mounted.current&&await refresh())setNotice(on?'Dashboard actions are on':'Dashboard actions are off');});}}/>Dashboard actions</label>
    <small>What you do on the Stacked pages (messages, mass messages, posts, vault, lists, links, tiers). Off = preview: each action is logged and nothing changes on Stacked. Separate from Live sending, which is only the AI.</small>
    <div className="v3-actions"><button disabled={disabled||!status?.configured||!savedLinks.length||dirty} onClick={()=>void run('poll',pollNow)}>{busy==='poll'?'Polling…':'Poll now'}</button><button disabled={!!busy||loading} onClick={()=>{setNotice('');void refresh().then(()=>{if(mounted.current)setPaymentRefresh(value=>value+1);});}}>Refresh status</button></div>
    {status?.lastPollAt!==undefined&&<small className="v3-age">Last poll: {new Date(status.lastPollAt).toLocaleString()}</small>}
    {status?.lastError&&<p className="warning" role="status">Last poll error: {status.lastError}</p>}
    {error&&<p className="warning" role="status">{error}</p>}{notice&&<p className="success" role="status">{notice}</p>}
    <PaymentsReview creators={creators} refreshKey={paymentRefresh}/>
    {confirmation&&<LiveSendDialog names={confirmation.names} pilots={savedPilots} busy={!!busy} onCancel={()=>setConfirmation(undefined)} onConfirm={()=>void run('live',enableLive)}/>}
  </section>;
}
