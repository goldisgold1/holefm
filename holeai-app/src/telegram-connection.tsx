// Telegram + DropFans setup (Model connection): her own account answered by a bot through Telegram Business, DropFans as the vault
// and paywall. Same pattern as the Stacked card: keys are pasted in Settings → Connections, pilot chats only, live sending off until switched on.
import {useEffect,useRef,useState} from 'react';
import {api,endpointMissing} from './api.ts';
import {Send} from 'lucide-react';
import type {Creator} from '../shared/types.ts';

interface Pilot {chatId:string;adultConfirmed?:true;note?:string}
interface Seen {chatId:string;name:string;username?:string;at:number}
interface TelegramStatus {
  configured:boolean;vault:boolean;seller?:'dropfans'|'stacked';stacked?:boolean;creatorId?:string;ageGate?:{confirmedAt:number;note?:string};liveSend:boolean;pollSeconds:number;pilotChats:Pilot[];
  connections:{name:string;enabled:boolean;canReply:boolean}[];recentChats?:Seen[];chats:number;bot?:{username?:string;name?:string};lastPollAt?:number;lastError?:string;
}
const ago=(at:number)=>{const m=Math.max(1,Math.round((Date.now()-at)/60000));return m<60?`${m} min ago`:m<1440?`${Math.round(m/60)} h ago`:`${Math.round(m/1440)} d ago`;};

/** tg-accounts-1111: a Telegram account that connected the bot and has no model yet. Nothing of it is read until it gets one. */
function TgWaiting({creators,busy,onDone}:{creators:Creator[];busy:boolean;onDone:()=>void}){
  const [d,setD]=useState<{pages:{creatorId:string}[];waiting:{userId:string;name:string}[]}>(),[err,setErr]=useState('');
  const load=()=>api<any>('/api/telegram/pages').then(setD).catch(()=>setD(undefined));
  useEffect(()=>{void load();},[]);
  if(!d?.waiting?.length)return null;
  const taken=new Set(d.pages.map(p=>p.creatorId));
  return <div role="group" aria-label="New Telegram account">
    <h3>New Telegram account</h3>
    {d.waiting.map(w=><label key={w.userId}>{w.name} connected the bot. Whose account is it?
      <select aria-label={`Model for ${w.name}`} value="" disabled={busy} onChange={e=>{setErr('');void api(`/api/telegram/accounts/${w.userId}`,'PUT',{creatorId:e.target.value}).then(()=>{void load();onDone();}).catch(x=>setErr((x as Error).message));}}>
        <option value="" disabled>Pick her model</option>{creators.filter(c=>!taken.has(c.id)).map(c=><option key={c.id} value={c.id}>{c.config.creatorName||c.name}</option>)}</select></label>)}
    <p className="muted">Nothing from that account is read or answered until it has a model. Her page then starts with Live sending off.</p>
    {err&&<p className="muted" role="alert">{err}</p>}
  </div>;
}
export function TelegramConnection(){
  const [status,setStatus]=useState<TelegramStatus>(),[creators,setCreators]=useState<Creator[]>([]),[loading,setLoading]=useState(true),[busy,setBusy]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [add,setAdd]=useState<{chatId:string;note:string;adult:boolean}>({chatId:'',note:'',adult:false}),[pollSeconds,setPollSeconds]=useState(''),[vault,setVault]=useState<{approved:boolean}[]>([]),[stVault,setStVault]=useState<{approved:boolean}[]>([]);
  const mounted=useRef(false);
  async function refresh(){
    setLoading(true);
    const [s,c,v,sv]=await Promise.allSettled([api<TelegramStatus>('/api/telegram/status'),api<Creator[]>('/api/creators'),api<{approved:boolean}[]>('/api/telegram/vault'),api<{approved:boolean}[]>('/api/telegram/chats/items?via=stacked')]);
    if(!mounted.current)return;
    if(v.status==='fulfilled')setVault(v.value);
    if(sv.status==='fulfilled')setStVault(sv.value);
    if(c.status==='fulfilled')setCreators(c.value);
    if(s.status==='fulfilled'){setStatus(s.value);setPollSeconds(String(s.value.pollSeconds));setError('');}
    else setError(endpointMissing(s.reason)?'Telegram is not available on this server yet':(s.reason as Error).message);
    setLoading(false);
  }
  useEffect(()=>{mounted.current=true;void refresh();return()=>{mounted.current=false;};},[]);
  async function run(name:string,fn:()=>Promise<string|void>){
    setBusy(name);setError('');setNotice('');
    try{const msg=await fn();if(mounted.current){await refresh();if(msg)setNotice(msg);}}catch(e){if(mounted.current)setError((e as Error).message);}
    finally{if(mounted.current)setBusy('');}
  }
  const save=(patch:Record<string,unknown>,msg='Telegram settings saved')=>run('save',async()=>{await api('/api/telegram/config','PUT',patch);return msg;});
  const disabled=loading||!!busy||!status;
  const pilots=status?.pilotChats??[],gate=!!status?.ageGate,conn=status?.connections[0];
  const nameOf=(chatId:string)=>status?.recentChats?.find(c=>c.chatId===chatId)?.name;
  const poll=Number(pollSeconds),validPoll=pollSeconds.trim()!==''&&Number.isSafeInteger(poll)&&poll>=0&&poll<=3600;
  const addPilot=()=>{const chatId=add.chatId.trim();if(!/^-?\d{1,20}$/.test(chatId))return setError('Pick a chat or type its chat ID (numbers)');
    void save({pilotChats:[...pilots.filter(p=>p.chatId!==chatId),{chatId,...(add.adult?{adultConfirmed:true}:{}),...(add.note.trim()?{note:add.note.trim()}:{})}]},'Chat added to the pilot');setAdd({chatId:'',note:'',adult:false});};
  return <section className="card stacked-section" aria-label="Telegram connection">
    <div className="v3-heading"><span className="hx-ic hx-ic-tg" aria-hidden="true"><Send size={16}/></span><h2>Telegram</h2><span className="pill">{loading&&!status?'Loading…':!status?'Unavailable':status.configured?'Bot token set':'No bot token'}</span><span className="pill">{status?.vault?'DropFans key set':'No DropFans key'}</span>{status&&<span className="pill">Sells with {status.seller==='stacked'?'Stacked':'DropFans'}</span>}</div>
    <p className="muted">Her own Telegram account answers through a bot she connects in Telegram → Settings → Telegram Business → Chatbots. PPVs go out as Stacked paid links or DropFans drops (Sell with, below), each with a blurred preview and an Unlock button. TELEGRAM_BOT_TOKEN and DROPFANS_API_KEY stay in the server .env.</p>
    {status&&<>
      <dl className="v3-details">
        <div><dt>Bot</dt><dd>{status.bot?.username?`@${status.bot.username}`:status.configured?'—':'Paste the bot token in Connections above'}</dd></div>
        <div><dt>Her account</dt><dd>{conn?`${conn.name}${conn.enabled?'':' (switched off in Telegram)'}${conn.canReply?'':' · cannot reply: allow "Reply to messages" for the bot'}`:'Not connected yet: connect the bot in Telegram Business, then Poll now'}</dd></div>
        <div><dt>Chats linked</dt><dd>{status.chats}</dd></div>
      </dl>
      <TgWaiting creators={creators} busy={disabled} onDone={()=>void refresh()}/>
      <label>Which creator this account is<select aria-label="Creator for Telegram" value={status.creatorId??''} disabled={disabled} onChange={e=>void save({creatorId:e.target.value},'Creator saved')}>
        <option value="" disabled>Pick a creator</option>{creators.map(c=><option key={c.id} value={c.id}>{c.config.creatorName||c.name}</option>)}</select></label>
      <div className="v3-actions"><button disabled={disabled||!status.vault||!status.creatorId} onClick={()=>void run('vault',async()=>{const r=await api<{items:number}>('/api/telegram/vault-sync','POST',{});return `Synced ${r.items} vault item${r.items===1?'':'s'} from DropFans. New items wait for approval in her catalog.`;})}>{busy==='vault'?'Syncing…':'Sync DropFans vault'}</button></div>

      {/* AI selling on Telegram (owner 2026-10-13): the AI sells from the approved items of the vault it sells with. Sell with (owner
          2026-10-23): Stacked paid links or DropFans drops; a person in a chat can still send from either vault. */}
      {(()=>{const her=creators.find(c=>c.id===status.creatorId),on=!!her?.config.telegramAutoSelect,approved=vault.filter(v=>v.approved).length,stacked=status.seller==='stacked',stApproved=stVault.filter(v=>v.approved).length;return her?<>
        <h3>AI selling on Telegram</h3>
        <label>Sell with<select aria-label="The bot sells with" value={status.seller??'dropfans'} disabled={disabled} onChange={e=>void run('seller',async()=>{await api('/api/telegram/seller','PUT',{seller:e.target.value});
            return e.target.value==='stacked'?'The bot now sells with Stacked paid links from her Stacked vault':'The bot now sells with DropFans drops from her DropFans vault';})}>
          <option value="stacked">Stacked paid link (her Stacked vault)</option><option value="dropfans">DropFans drop (her DropFans vault)</option></select></label>
        <small>{stacked?`Each PPV is a new Stacked paid link at its price, behind her blurred photo and an Unlock button. ${status.stacked?'':'Link her page in the Stacked card first. '}Her Stacked items switched on in Stacked → AI selling: ${stApproved} of ${stVault.length}.`
          :'Each PPV is a DropFans drop behind her blurred photo and an Unlock button.'} In a chat you can send from either vault.</small>
        {!stacked&&<>
        <label className="check"><input type="checkbox" role="switch" aria-label="AI sells from her DropFans vault on Telegram" checked={on} disabled={disabled}
          onChange={e=>void run('sell',async()=>{await api(`/api/creators/${encodeURIComponent(her.id)}/config`,'PUT',{telegramAutoSelect:e.target.checked});return e.target.checked?'The AI sells from her approved DropFans items on Telegram':'The AI only sells her scripts on Telegram';})}/>
          AI sells PPVs from her DropFans vault</label>
        <small>{approved} of {vault.length} DropFans items approved for the AI. {on?'In her Telegram chats the AI picks from these, at her ladder prices.':'Off: on Telegram the AI only sells scripts that use DropFans items.'}</small>
        <div className="v3-actions"><button disabled={disabled||!vault.length||approved===vault.length} onClick={()=>void run('approve',async()=>{const r=await api<{approved:number;total:number}>('/api/telegram/vault/approve','POST',{approved:true});return `${r.approved} of ${r.total} items approved for the AI`;})}>Let the AI sell all {vault.length}</button>
          {approved>0&&<button disabled={disabled} onClick={()=>void run('approve',async()=>{await api('/api/telegram/vault/approve','POST',{approved:false});return 'No DropFans items approved for the AI';})}>Approve none</button>}</div>
        </>}
        {stacked&&<label className="check"><input type="checkbox" role="switch" aria-label="AI sells from her Stacked vault on Telegram" checked={on} disabled={disabled}
          onChange={e=>void run('sell',async()=>{await api(`/api/creators/${encodeURIComponent(her.id)}/config`,'PUT',{telegramAutoSelect:e.target.checked});return e.target.checked?'The AI sells from her switched-on Stacked items on Telegram':'The AI only sells her scripts on Telegram';})}/>
          AI picks PPVs from her Stacked vault (off: only her scripts)</label>}
      </>:null;})()}

      <h3>Age</h3>
      <label className="check"><input type="checkbox" role="switch" aria-label="Fans only reach this account through my 18+ channel" checked={gate} disabled={disabled}
        onChange={e=>{const on=e.target.checked;if(on&&!window.confirm('Confirm: fans only reach this Telegram account through your 18+ channel (under-18s cannot contact you). Then pilot chats need no tick. The AI still stops and hands off on any sign he is under 18.'))return;void save({ageGatedFunnel:on},on?'Saved: chats need no tick':'Saved: each chat needs its tick');}}/>Fans only reach this account through my 18+ channel</label>
      <small>{gate?`Confirmed ${new Date(status.ageGate!.confirmedAt).toLocaleDateString()}. DropFans also checks age at checkout.`:'Off: tick "He\'s an adult" for each chat you add.'}</small>

      <h3>Pilot chats</h3>
      <small>{gate?'Optional: only these chats. Empty = all her chats (you confirmed fans only arrive through her 18+ channel).':'Only these chats are imported, answered or sent to. Empty = nobody until you confirm her 18+ channel above.'}</small>
      {pilots.length?<ul className="tg-pilots">{pilots.map(p=><li key={p.chatId}><span><b>{nameOf(p.chatId)??'Chat'}</b> <code>{p.chatId}</code>{p.note?` · ${p.note}`:''}{!gate&&<span className="pill">{p.adultConfirmed?'Adult ✓':'No tick'}</span>}</span>
        <button aria-label={`Remove ${p.chatId}`} disabled={disabled} onClick={()=>void save({pilotChats:pilots.filter(x=>x.chatId!==p.chatId),...(pilots.length===1&&status.liveSend?{liveSend:false}:{})},'Chat removed')}>Remove</button></li>)}</ul>:<p className="muted">No pilot chats yet.</p>}
      <div className="tg-add">
        <select aria-label="Recent chats" value={status.recentChats?.some(c=>c.chatId===add.chatId)?add.chatId:''} disabled={disabled} onChange={e=>setAdd({...add,chatId:e.target.value})}>
          <option value="">{status.recentChats?.length?'Pick from chats that wrote to her…':'No chats seen yet (Poll now after a fan writes)'}</option>
          {status.recentChats?.filter(c=>!pilots.some(p=>p.chatId===c.chatId)).map(c=><option key={c.chatId} value={c.chatId}>{c.name}{c.username?` @${c.username}`:''} · {ago(c.at)}</option>)}</select>
        <input aria-label="Chat ID" placeholder="or chat ID" value={add.chatId} disabled={disabled} onChange={e=>setAdd({...add,chatId:e.target.value})}/>
        <input aria-label="Note" placeholder="Note (optional)" value={add.note} disabled={disabled} onChange={e=>setAdd({...add,note:e.target.value})}/>
        {!gate&&<label className="check"><input type="checkbox" checked={add.adult} disabled={disabled} onChange={e=>setAdd({...add,adult:e.target.checked})}/>He's an adult</label>}
        <button disabled={disabled||!add.chatId.trim()||(!gate&&!add.adult)} onClick={addPilot}>Add</button>
      </div>

      <label>Poll interval (seconds)<input aria-label="Telegram poll interval" type="number" min="0" max="3600" step="1" value={pollSeconds} disabled={disabled} onChange={e=>setPollSeconds(e.target.value)}/></label>
      <small>{validPoll?'0 = manual polling. 5–10 seconds feels live.':'Enter a whole number from 0 to 3600.'}</small>
      <div className="v3-actions"><button className="primary" disabled={disabled||!validPoll||poll===status.pollSeconds} onClick={()=>void save({pollSeconds:poll})}>Save poll interval</button></div>

      <label className="check"><input aria-label="Telegram live sending" role="switch" type="checkbox" checked={status.liveSend} disabled={disabled||(!status.liveSend&&(!status.configured||(!pilots.length&&!gate)||!status.creatorId))}
        onChange={e=>{const on=e.target.checked;if(on&&!window.confirm(`Turn on live sending? The AI will answer ${pilots.length?`${pilots.length} pilot chat${pilots.length===1?'':'s'}`:'all her chats'} from her Telegram account and send ${status.seller==='stacked'?'Stacked paid links':'DropFans PPVs'}.`))return;void save({liveSend:on},on?'Live sending is on':'Live sending is off');}}/>Live sending</label>
      <small>Off = dry run: planned sends are logged, nothing reaches fans.</small>
      <div className="v3-actions"><button disabled={disabled||!status.configured} onClick={()=>void run('poll',async()=>{const r=await api<{messages:number;sales:number}>('/api/telegram/poll','POST',{});return `Polled ${r.messages} message${r.messages===1?'':'s'} and ${r.sales} sale${r.sales===1?'':'s'}.`;})}>{busy==='poll'?'Polling…':'Poll now'}</button><button disabled={!!busy} onClick={()=>void refresh()}>Refresh status</button></div>
      {status.lastPollAt!==undefined&&<small className="v3-age">Last poll: {new Date(status.lastPollAt).toLocaleString()}</small>}
      {status.lastError&&<p className="warning" role="status">Last poll error: {status.lastError}</p>}
    </>}
    {error&&<p className="warning" role="status">{error}</p>}{notice&&<p className="success" role="status">{notice}</p>}
    <style>{`.tg-pilots{list-style:none;margin:6px 0;padding:0;display:flex;flex-direction:column;gap:6px}
      .tg-pilots li{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 10px;border:1px solid var(--border);border-radius:8px}
      .tg-pilots li span{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}
      .tg-add{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:6px 0 12px}.tg-add select{flex:1 1 220px}.tg-add input{flex:1 1 120px}.tg-add .check{margin:0}`}</style>
  </section>;
}
