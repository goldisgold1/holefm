// The chat's funnel at a glance (owner 2026-10-13: "on message i need to tell if the fan is in which stage, which funnel pace and
// the AI notes ... more beautiful, matching our themes"). One kit for the Stacked and Telegram inboxes and the Playground:
//  - FunnelBar: under the chat header, his step on the way to the sale, her Funnel pacing against this chat, the AI's note;
//  - FunnelDetails: the same in full for the fan's Tools panel (pacing numbers, PPV ladder, fan type, last read, reasons);
//  - AiNote: under each of her AI replies, what it was meant to do, always visible (tap for why), switchable off.
// Colours follow Creator AI Settings: each concept keeps its section colour (Pacing cyan, Ladder yellow, Selling green, Chat
// indigo, Lists fuchsia, Persona pink) on the dashboard's neutral surfaces.
import React,{useEffect,useState} from 'react';
import {ChevronDown,Flame,Gauge,Sparkles,Target,Users,Lock,Hand,Pause} from 'lucide-react';
import {api} from './api.ts';
import type {ReplyInfo,VoiceLevel} from '../shared/types.ts';

export type Tracker={turns:number;rapportTurns:number;firstPpvFloor:number;unwarmedAt:number;hotTurns:number;heated:number;nudgeWindow:number;aggro:number;level:VoiceLevel;
  firstOfferSent:boolean;pending:boolean;purchases:number;spent:number;ladder:{price:number;status:string}[];
  negotiation:{enabled:boolean;maxDiscountPct:number;floorUsd:number;downsell:boolean;forBuyers:boolean};stage:string;beat?:string;pageSpend?:number;anchor?:number;
  fan?:{tier:string;tierWhy:string;tierFrom:string;style:string;styleWhy:string;styleFrom:string};flirtsNeeded?:number;flirtsSoFar?:number;
  whales?:{spendUsd:number;fast:boolean;fastBuys:number;fastHours:number;fastMinutes:number;handoffUsd?:number;handoffFast:boolean;humanChatters:boolean;handedOffAt?:number}};
export type Progress={knows:number;stories:number;need:number;flirtOpened:boolean;warmTurns:number;warmNeed:number;freebieSent:boolean;firstPpvSent:boolean;purchases:number;turns:number};
/** GET /api/conversations/:id/funnel (the Playground builds the same from its chat detail). */
export type FunnelInfo={stage:string;label:string;offer?:{price:number};upcoming:string[];reasons:string[];handoff?:string;tracker?:Tracker;progress?:Progress;
  state:{turns:number;heat:number;sessionHeat:number;pending:boolean;purchases:number};read?:{intent?:string;heat?:number;engagement?:string;mood?:string};
  last?:{kind?:string;move?:string;line:string;at:number};later:string[];mode?:string;paused?:boolean;takeover?:boolean;sentMediaIds?:string[]};

export const LEVEL_LABEL:Record<VoiceLevel,string>={relaxed:'Relaxed',balanced:'Balanced',assertive:'Assertive',max:'Max'};
export const TIER_LABEL:Record<string,string>={new:'New',timewaster:'Time waster',regular:'Regular',whale:'Whale'};
export const STYLE_LABEL:Record<string,string>={neutral:'Neutral',gfe:'GFE',transactional:'Transactional'};
const HEAT=['Not flirty','Flirty','Hot','Explicit'];
const MOVE:Record<string,string>={dig:'asks about him',new_topic:'opens a new topic',her_life:'shares her day',care:'cares about him',clarify:'asks what he means',
  his_photo:'reacts to his photo',affection:'affection',context_flirt:'flirts back',callback:'brings back something he said',react:'reacts to him',short:'short reply',banter:'banter'};
const usd=(n:number)=>`$${n%1?n.toFixed(2):n}`;
const plural=(n:number,w:string)=>`${n} ${w}${n===1?'':'s'}`;

/** The chat detail the Playground already polls, as the funnel bar's data (no second request). */
export function infoFromDetail(detail:any):FunnelInfo|undefined{
  if(!detail?.decision)return undefined;
  const d=detail.decision,s=detail.conversation.state,jobs:any[]=detail.jobs??[];
  const last=[...jobs].filter(j=>(j.kind==='reply'||j.kind==='addon')&&(j.talkLine||j.talkMove)).sort((a,b)=>b.createdAt-a.createdAt)[0];
  return {stage:d.stage,label:d.funnel?.label??d.stage,offer:d.offer?{price:d.offer.price}:undefined,upcoming:(d.upcoming?.media??[]).map((m:any)=>m.name).filter(Boolean),reasons:(d.reasons??[]).slice(-5),handoff:d.handoff,
    tracker:detail.tracker,progress:detail.progress,state:{turns:s.turns,heat:s.heat??0,sessionHeat:s.sessionHeat??0,pending:!!s.pendingOfferId,purchases:s.purchases??0},
    read:s.brain?{intent:s.brain.intent,heat:s.brain.heat,engagement:s.brain.engagement,mood:s.brain.mood}:undefined,
    last:last?{kind:last.kind,move:last.talkMove,line:String(last.talkLine??'').replace(/^This turn \(the Director's plan, in your own words\): /,'').slice(0,280),at:last.createdAt}:undefined,
    later:jobs.filter(j=>j.status==='scheduled').map(j=>j.kind==='addon'?'second thought':j.kind==='ping'?'"u there?" if he goes quiet':'check-in if he stays quiet'),
    mode:detail.conversation.mode,paused:detail.conversation.paused,takeover:detail.conversation.takeover};
}

/** A live chat's funnel, kept current while it is open. */
export function useFunnel(conversationId?:string,refresh?:unknown){
  const [info,setInfo]=useState<FunnelInfo>();
  useEffect(()=>{
    setInfo(undefined);if(!conversationId)return;let live=true;
    const load=()=>api<FunnelInfo>(`/api/conversations/${encodeURIComponent(conversationId)}/funnel`).then(r=>{if(live)setInfo(r);}).catch(()=>{});
    void load();const t=setInterval(load,8000);return()=>{live=false;clearInterval(t);};
  },[conversationId,refresh]);
  return info;
}

type Step={key:string;label:string;state:'done'|'now'|'later';note:string};
/** His steps to the sale (the same ones the Why panel shows), where he is, and what the AI does next. */
export function funnelModel(f:FunnelInfo){
  const p=f.progress,t=f.tracker,heat=f.state.sessionHeat;
  const known=p?p.knows+p.stories:0,next=t?.ladder.find(x=>x.status==='next');
  const done=[p?known>=p.need:f.state.turns>=(t?.rapportTurns??4),heat>=1||!!p?.flirtOpened,p?p.warmTurns>=p.warmNeed:heat>=2,!!p?.freebieSent,!!(p?.firstPpvSent??t?.firstOfferSent),false];
  // A later step done means the earlier ones are behind him (a hot fan can skip ahead).
  const own=[...done],lastDone=done.lastIndexOf(true);for(let i=0;i<lastDone;i++)done[i]=true;
  const at=done.indexOf(false);
  const notes=[p?`${Math.min(known,p.need)}/${p.need} things he shared`:`${f.state.turns} turns`,p?.flirtOpened?'she opened it':heat>=1?'he flirted':'not yet',
    p?`${Math.min(p.warmTurns,p.warmNeed)}/${p.warmNeed} warm turns`:'',p?.freebieSent?'sent':'',
    f.state.pending&&!f.state.purchases?'waiting for him':f.state.purchases?`${plural(f.state.purchases,'buy')}`:'',
    !t?'':next?`${Math.min(t.heated,t.hotTurns)}/${t.hotTurns} hot turns → ${usd(next.price)}`:t.ladder.length?'every step offered':''];
  const steps:Step[]=['Rapport','Flirt','Warm up','Free pic','First PPV','Selling'].map((label,i)=>({key:label,label,state:done[i]?'done':i===at?'now':'later',note:done[i]&&!own[i]?'passed':notes[i]}));
  // Her pace: the countdown to the next PPV under her Funnel pacing (after fan lists and test settings).
  const pace=t?`${LEVEL_LABEL[t.level]} pace`:'';
  const countdown=f.takeover?'A person has this chat':f.paused?'AI paused for him':f.state.pending?`PPV waiting · she brings it up for ${t?plural(t.nudgeWindow,'turn'):'a few turns'}`
    :f.offer&&f.offer.price>0?`Sending a ${usd(f.offer.price)} PPV now`
    :t?.firstOfferSent?(next?(t.hotTurns-t.heated>0?`Next PPV ${usd(next.price)} in ${plural(t.hotTurns-t.heated,'hot turn')}`:`Next PPV ${usd(next.price)} is due`):'Ladder done: keeping it hot')
    :at<=2?`First PPV once he's warm${t?` · by turn ~${t.firstPpvFloor}`:''}`:at===3?'Free pic is next':'First PPV after his reaction';
  const note=f.takeover?'A person is chatting with him: the AI stays out until you hand it back.'
    :f.paused?'The AI waits; the team answers him.'
    :f.state.pending?'A PPV is waiting for him: she brings it up a couple of times, then lets it be.'
    :at===0?`Getting to know him: ${p?`${known} of ${p.need}`:'a few'} things, then she opens the flirt off something he shares.`
    :at===1?'Rapport done: she opens the flirt off the next thing he shares.'
    :at===2?`Flirting: ${p?`${p.warmTurns} of ${p.warmNeed}`:'a few'} warm turns from him, then her free pic.`
    :at===3?'Warm enough: her free pic is next.'
    :at===4?'Free pic out: the first PPV comes after his reaction.'
    :f.offer&&f.offer.price>0?`Sending a ${usd(f.offer.price)} PPV now.`
    :next&&t?`Heated: ${Math.min(t.heated,t.hotTurns)} of ${t.hotTurns} hot turns, then the next PPV (${usd(next.price)}).${f.upcoming.length?` Lined up: ${f.upcoming.join(', ')}.`:''}`
    :'Keeping it hot until the next PPV.';
  return {steps,at,pace,countdown,note,next};
}

const stored=(key:string,fallback:boolean)=>{try{const v=localStorage.getItem(key);return v===null?fallback:v==='on';}catch{return fallback;}};
const store=(key:string,on:boolean)=>{try{localStorage.setItem(key,on?'on':'off');}catch{/* optional */}};
/** A remembered on/off (the funnel bar open, AI notes shown), the same on every chat page. */
export function useToggle(key:string,fallback=true):[boolean,(on:boolean)=>void]{
  const [on,setOn]=useState(()=>stored(key,fallback));
  return [on,(v:boolean)=>{setOn(v);store(key,v);}];
}

/** Under the chat header: his step, her pace and the next PPV, the fan type and heat, and the AI's note. */
export function FunnelBar({info,extra}:{info?:FunnelInfo;extra?:React.ReactNode}){
  const [open,setOpen]=useToggle('holeai.chat.funnel',true);
  if(!info)return <div className="fx-bar fx-wait" aria-hidden="true"><span className="fx-shimmer"/></div>;
  const m=funnelModel(info),t=info.tracker,now=m.steps[m.at];
  return <section className={`fx fx-bar${open?' open':''}`} aria-label="Where he is in her funnel">
    <div className="fx-top">
      <span className="fx-stage" title={`Policy stage: ${info.label}`}><Target size={13}/><b>{now?.label??info.label}</b><small>step {Math.min(m.at+1,6)} of 6</small></span>
      {t&&<span className="fx-chip pacing" title={`Funnel pacing: rapport ${t.rapportTurns}+ turns · first PPV by turn ~${t.firstPpvFloor} · ${t.hotTurns} hot turns between PPVs · Aggressiveness ${t.aggro.toFixed(2)}×`}><Gauge size={13}/>{m.pace}</span>}
      <span className={`fx-chip ladder${info.state.pending?' waiting':''}`}>{info.takeover?<Hand size={13}/>:info.paused?<Pause size={13}/>:<Lock size={13}/>}{m.countdown}</span>
      {t?.fan&&<span className="fx-chip lists" title={`${t.fan.tierWhy} · ${t.fan.styleWhy}`}><Users size={13}/>{TIER_LABEL[t.fan.tier]??t.fan.tier} · {STYLE_LABEL[t.fan.style]??t.fan.style}</span>}
      {info.state.sessionHeat>0&&<span className="fx-chip persona"><Flame size={13}/>{HEAT[Math.min(3,info.state.sessionHeat)]}</span>}
      {extra}
      <span className="fx-sp"/>
      <button type="button" className="fx-toggle" aria-expanded={open} aria-label={open?'Hide the funnel':'Show the funnel'} onClick={()=>setOpen(!open)}><ChevronDown size={15}/></button>
    </div>
    {open&&<>
      <ol className="fx-track">{m.steps.map((s,i)=><li key={s.key} className={s.state} aria-current={s.state==='now'?'step':undefined}>
        <span className="fx-dot">{s.state==='done'?'✓':i+1}</span><span className="fx-step"><b>{s.label}</b>{s.note&&<small>{s.note}</small>}</span></li>)}</ol>
      <div className="fx-note"><Sparkles size={14}/><p><b>AI</b> {m.note}{info.last?.move&&<span className="fx-last"> · last reply {info.last.kind==='addon'?'was a second thought':MOVE[info.last.move]??info.last.move.replace(/_/g,' ')}</span>}{info.later.length>0&&<span className="fx-last"> · then {info.later.join(', ')}</span>}</p></div>
    </>}
  </section>;
}

/** The funnel in full, for the fan's Tools panel. */
export function FunnelDetails({info}:{info?:FunnelInfo}){
  if(!info)return <p className="muted">Loading the funnel…</p>;
  const m=funnelModel(info),t=info.tracker,r=info.read,tag:Record<string,string>={bought:'bought',waiting:'waiting','let go':'let go',next:'next',skipped:'skipped'};
  return <div className="fx fx-details">
    <div className="fx-card">
      <div className="fx-card-head"><Target size={14}/><b>{m.steps[m.at]?.label??info.label}</b><span className="fx-sp"/><small>turn {info.state.turns}</small></div>
      <ol className="fx-vtrack">{m.steps.map(s=><li key={s.key} className={s.state}><span className="fx-dot">{s.state==='done'?'✓':''}</span><b>{s.label}</b><small>{s.note}</small></li>)}</ol>
      <p className="fx-card-note"><Sparkles size={13}/>{m.note}</p>
    </div>
    {t&&<div className="fx-card">
      <div className="fx-card-head pacing"><Gauge size={14}/><b>{m.pace}</b><span className="fx-sp"/><small>{t.aggro.toFixed(2)}×</small></div>
      <dl className="fx-kv"><dt>Rapport</dt><dd>{plural(t.rapportTurns,'turn')} or more</dd><dt>First PPV</dt><dd>when he's warm · by turn ~{t.firstPpvFloor}</dd><dt>Between PPVs</dt><dd>{plural(t.hotTurns,'hot turn')}</dd><dt>A PPV waits</dt><dd>she nudges {plural(t.nudgeWindow,'turn')}</dd>
        {!t.firstOfferSent&&t.flirtsNeeded!==undefined&&<><dt>Flirty messages</dt><dd>{t.flirtsSoFar??0} of {t.flirtsNeeded} before the first PPV</dd></>}
        <dt>Negotiation</dt><dd>{t.negotiation.enabled?`up to ${t.negotiation.maxDiscountPct}% off, never under ${usd(t.negotiation.floorUsd)}`:'off'}</dd></dl>
      <p className="fx-card-note dim">{m.countdown}</p>
    </div>}
    {t&&t.ladder.length>0&&<div className="fx-card">
      <div className="fx-card-head ladder"><Lock size={14}/><b>PPV ladder</b><span className="fx-sp"/><small>{t.spent?`${usd(t.spent)} spent`:'nothing bought yet'}</small></div>
      <div className="fx-ladder">{t.ladder.map((s,i)=><span key={i} className={`fx-rung is-${s.status.replace(' ','-')}`}><b>{usd(s.price)}</b>{tag[s.status]&&<small>{tag[s.status]}</small>}</span>)}</div>
      {t.anchor?<p className="fx-card-note dim">Big spender: the ladder starts at {usd(t.anchor)}.</p>:null}
    </div>}
    {(t?.fan||r)&&<div className="fx-card">
      <div className="fx-card-head lists"><Users size={14}/><b>{t?.fan?`${TIER_LABEL[t.fan.tier]??t.fan.tier} · ${STYLE_LABEL[t.fan.style]??t.fan.style}`:'His last turn'}</b></div>
      {t?.fan&&<p className="fx-card-note dim">{t.fan.tierWhy} · {t.fan.styleWhy}{t.fan.tierFrom==='list'||t.fan.styleFrom==='list'?' (team list)':''}</p>}
      {r&&<p className="fx-card-note"><Flame size={13}/>His last turn: {String(r.intent??'').replace(/_/g,' ')} · {HEAT[r.heat??0]?.toLowerCase()}{r.engagement?` · ${r.engagement}`:''}{r.mood&&r.mood!=='neutral'?` · ${r.mood}`:''}</p>}
    </div>}
    {info.last?.line&&<div className="fx-card"><div className="fx-card-head chat"><Sparkles size={14}/><b>Her last reply</b><span className="fx-sp"/><small>{info.last.move?MOVE[info.last.move]??info.last.move:''}</small></div><p className="fx-card-note dim">{info.last.line}</p></div>}
    {info.reasons.length>0&&<details className="fx-why"><summary>Why the AI is here ({info.reasons.length})</summary><ol>{info.reasons.map((x,i)=><li key={i}>{x}</li>)}</ol></details>}
  </div>;
}

/** Under one of her AI replies: what it was meant to do, in plain words (tap for the why). */
export function AiNote({info}:{info?:ReplyInfo}){
  const [open,setOpen]=useState(false);
  if(!info)return null;
  return <div className={`fx-ainote${open?' open':''}`}>
    <button type="button" className="fx-ainote-head" aria-expanded={open} onClick={()=>setOpen(!open)} title="What this reply was meant to do">
      <Sparkles size={11}/><b>{info.step??info.stage}</b>{info.move&&<span>· {info.move}</span>}{info.offer&&<em>{info.offer}</em>}
    </button>
    {open&&<div className="fx-ainote-body">
      <span>Turn {info.turn}{info.step&&info.step!==info.stage?` · stage ${info.stage}`:''}{info.beat?` · ${info.beat}`:''}</span>
      {info.read&&<span>Read: {info.read}</span>}
      {info.why&&<small>{info.why}</small>}
    </div>}
  </div>;
}

/** The header switch for AI notes under her replies. */
export function AiNotesSwitch({on,set}:{on:boolean;set:(on:boolean)=>void}){
  return <button type="button" className={`fx-switch${on?' on':''}`} aria-pressed={on} title={on?'Hide the AI notes under her replies':'Show what each AI reply was meant to do'} onClick={()=>set(!on)}><Sparkles size={13}/>AI notes</button>;
}

export function FunnelStyles(){
  return <style>{`
    #holeai-extension-host .fx,#holeai-extension-host .fx-ainote,#holeai-extension-host .fx-switch,#holeai-extension-host .fx-wait{--c-pacing:#06b6d4;--c-ladder:#eab308;--c-selling:#22c55e;--c-chat:#6366f1;--c-lists:#d946ef;--c-persona:#ec4899;--mix:#000;--ink:70%}
    :root[data-theme="dark"] #holeai-extension-host :is(.fx,.fx-ainote,.fx-switch,.fx-wait){--mix:#fff;--ink:72%}
    #holeai-extension-host .fx-bar{display:flex;flex-direction:column;gap:10px;padding:10px 16px;border-bottom:1px solid rgb(var(--border-rgb)/.7);background:linear-gradient(180deg,color-mix(in srgb,var(--c-pacing) 5%,var(--card)),var(--card))}
    #holeai-extension-host .fx-bar:not(.open){padding:8px 16px}
    #holeai-extension-host .fx-wait{height:44px;padding:0 16px;display:flex;align-items:center}
    #holeai-extension-host .fx-shimmer{display:block;width:60%;height:14px;border-radius:999px;background:linear-gradient(90deg,rgb(var(--muted-rgb)/.6),rgb(var(--muted-rgb)),rgb(var(--muted-rgb)/.6));background-size:200% 100%;animation:fxShim 1.2s linear infinite}
    @keyframes fxShim{to{background-position:-200% 0}}
    #holeai-extension-host .fx-top{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}
    #holeai-extension-host .fx-sp{flex:1}
    #holeai-extension-host .fx-stage{display:inline-flex;align-items:center;gap:6px;height:28px;padding:0 11px 0 9px;border-radius:999px;background:var(--c-pacing);color:#fff;font-size:12.5px;white-space:nowrap}
    #holeai-extension-host .fx-stage small{font-size:11px;opacity:.85}
    #holeai-extension-host .fx-chip{--c:var(--muted);display:inline-flex;align-items:center;gap:5px;height:26px;padding:0 10px;border-radius:999px;font-size:12px;font-weight:500;white-space:nowrap;
      color:color-mix(in oklab,var(--c) var(--ink),var(--mix));background:color-mix(in srgb,var(--c) 12%,transparent);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c) 22%,transparent)}
    #holeai-extension-host .fx-chip.pacing{--c:var(--c-pacing)}#holeai-extension-host .fx-chip.ladder{--c:var(--c-ladder)}#holeai-extension-host .fx-chip.lists{--c:var(--c-lists)}#holeai-extension-host .fx-chip.persona{--c:var(--c-persona)}#holeai-extension-host .fx-chip.selling{--c:var(--c-selling)}#holeai-extension-host .fx-chip.chat{--c:var(--c-chat)}
    #holeai-extension-host .fx-chip.ladder.waiting{animation:fxPulse 2.4s ease-in-out infinite}
    @keyframes fxPulse{50%{box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c) 60%,transparent)}}
    #holeai-extension-host .fx-toggle{display:grid;place-items:center;width:28px;height:28px;min-height:0;padding:0;border:0;border-radius:8px;background:transparent;color:var(--muted)}
    #holeai-extension-host .fx-toggle:hover{background:rgb(var(--muted-rgb)/.7);color:var(--text)}
    #holeai-extension-host .fx-toggle svg{transition:transform .2s}#holeai-extension-host .fx-bar.open .fx-toggle svg{transform:rotate(180deg)}
    #holeai-extension-host .fx-track{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));margin:0;padding:0;list-style:none;counter-reset:fx}
    #holeai-extension-host .fx-track li{position:relative;display:flex;flex-direction:column;align-items:flex-start;gap:5px;min-width:0;padding-right:8px}
    #holeai-extension-host .fx-track li::after{content:'';position:absolute;left:25px;right:5px;top:9px;height:2px;border-radius:2px;background:rgb(var(--border-rgb))}
    #holeai-extension-host .fx-track li:last-child::after{display:none}
    #holeai-extension-host .fx-track li.done::after{background:var(--c-pacing)}
    #holeai-extension-host .fx-dot{position:relative;z-index:1;flex:none;display:grid;place-items:center;width:20px;height:20px;border-radius:50%;font-size:10.5px;font-weight:700;background:var(--card);color:var(--faint);box-shadow:inset 0 0 0 1.5px rgb(var(--border-rgb))}
    #holeai-extension-host .fx-track li.done .fx-dot,#holeai-extension-host .fx-vtrack li.done .fx-dot{background:var(--c-pacing);color:#fff;box-shadow:none}
    #holeai-extension-host .fx-track li.now .fx-dot{background:var(--card);color:var(--c-pacing);box-shadow:inset 0 0 0 2px var(--c-pacing),0 0 0 4px color-mix(in srgb,var(--c-pacing) 18%,transparent)}
    #holeai-extension-host .fx-step{display:flex;flex-direction:column;min-width:0;max-width:100%}
    #holeai-extension-host .fx-step b{font-size:12px;font-weight:600;color:var(--muted);white-space:nowrap}
    #holeai-extension-host .fx-step small{font-size:11px;color:var(--faint);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .fx-track li.now .fx-step b{color:var(--text)}#holeai-extension-host .fx-track li.done .fx-step b{color:var(--text)}
    #holeai-extension-host .fx-track li.now .fx-step small{color:color-mix(in oklab,var(--c-pacing) var(--ink),var(--mix))}
    #holeai-extension-host .fx-note{display:flex;align-items:flex-start;gap:8px;padding:8px 11px;border-radius:10px;background:color-mix(in srgb,var(--c-chat) 8%,var(--card));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c-chat) 18%,transparent)}
    #holeai-extension-host .fx-note svg{flex:none;margin-top:2px;color:var(--c-chat)}
    #holeai-extension-host .fx-note p{margin:0;font-size:12.5px;line-height:1.45;color:var(--text)}
    #holeai-extension-host .fx-note p>b{display:inline-block;margin-right:4px;padding:0 6px;border-radius:5px;font-size:10.5px;letter-spacing:.04em;background:var(--c-chat);color:#fff;vertical-align:1px}
    #holeai-extension-host .fx-last{color:var(--muted)}
    #holeai-extension-host .fx-switch{display:inline-flex;align-items:center;gap:5px;min-height:30px;padding:4px 10px;border-radius:999px;font-size:12px;border:1px solid rgb(var(--border-rgb));background:transparent;color:var(--muted)}
    #holeai-extension-host .fx-switch.on{border-color:transparent;background:color-mix(in srgb,var(--c-chat) 14%,transparent);color:color-mix(in oklab,var(--c-chat) var(--ink),var(--mix))}
    #holeai-extension-host .fx-ainote{display:flex;flex-direction:column;align-items:flex-end;gap:4px;max-width:min(380px,100%)}
    #holeai-extension-host .fx-ainote-head{display:inline-flex;align-items:center;gap:5px;max-width:100%;min-height:0;padding:3px 9px;border:0;border-radius:999px;font-size:11px;font-weight:500;line-height:16px;cursor:pointer;
      background:color-mix(in srgb,var(--c-chat) 10%,transparent);color:color-mix(in oklab,var(--c-chat) var(--ink),var(--mix));white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .fx-ainote-head:hover,#holeai-extension-host .fx-ainote.open .fx-ainote-head{background:color-mix(in srgb,var(--c-chat) 18%,transparent)}
    #holeai-extension-host .fx-ainote-head b{font-weight:650}
    #holeai-extension-host .fx-ainote-head span{color:var(--muted);font-weight:400;overflow:hidden;text-overflow:ellipsis}
    #holeai-extension-host .fx-ainote-head em{font-style:normal;padding:0 6px;border-radius:999px;background:color-mix(in srgb,var(--c-ladder) 22%,transparent);color:color-mix(in oklab,var(--c-ladder) 62%,var(--mix))}
    #holeai-extension-host .fx-ainote-body{display:flex;flex-direction:column;gap:2px;padding:8px 10px;border-radius:10px;background:var(--card);box-shadow:0 0 0 1px rgb(var(--border-rgb)/.8),0 6px 18px rgb(0 0 0/.08);font-size:11.5px;line-height:1.4;color:var(--text);text-align:left;animation:hcPop .2s ease-out}
    #holeai-extension-host .fx-ainote-body small{color:var(--muted);font-size:11px}
    #holeai-extension-host .fx-details{display:flex;flex-direction:column;gap:10px}
    #holeai-extension-host .fx-card{display:flex;flex-direction:column;gap:8px;padding:11px 12px;border-radius:12px;background:var(--card);box-shadow:inset 0 0 0 1px rgb(var(--border-rgb)/.8)}
    #holeai-extension-host .fx-card-head{--c:var(--c-pacing);display:flex;align-items:center;gap:7px;font-size:13px}
    #holeai-extension-host .fx-card-head svg{color:var(--c)}#holeai-extension-host .fx-card-head small{color:var(--muted);font-size:11.5px}
    #holeai-extension-host .fx-card-head.ladder{--c:var(--c-ladder)}#holeai-extension-host .fx-card-head.lists{--c:var(--c-lists)}#holeai-extension-host .fx-card-head.chat{--c:var(--c-chat)}
    #holeai-extension-host .fx-card-note{display:flex;gap:6px;margin:0;font-size:12px;line-height:1.45;color:var(--text)}
    #holeai-extension-host .fx-card-note svg{flex:none;margin-top:2px;color:var(--c-chat)}
    #holeai-extension-host .fx-card-note.dim{color:var(--muted)}
    #holeai-extension-host .fx-vtrack{display:flex;flex-direction:column;margin:0;padding:0;list-style:none}
    #holeai-extension-host .fx-vtrack li{position:relative;display:grid;grid-template-columns:18px auto 1fr;align-items:center;gap:8px;min-height:26px;font-size:12px;color:var(--muted)}
    #holeai-extension-host .fx-vtrack li::before{content:'';position:absolute;left:8px;top:18px;bottom:-8px;width:2px;background:rgb(var(--border-rgb))}
    #holeai-extension-host .fx-vtrack li:last-child::before{display:none}#holeai-extension-host .fx-vtrack li.done::before{background:var(--c-pacing)}
    #holeai-extension-host .fx-vtrack .fx-dot{width:18px;height:18px;font-size:10px}
    #holeai-extension-host .fx-vtrack li.now .fx-dot{box-shadow:inset 0 0 0 2px var(--c-pacing),0 0 0 3px color-mix(in srgb,var(--c-pacing) 18%,transparent)}
    #holeai-extension-host .fx-vtrack li b{font-weight:600;color:var(--text)}#holeai-extension-host .fx-vtrack li.later b{color:var(--muted);font-weight:500}
    #holeai-extension-host .fx-vtrack li small{text-align:right;font-size:11.5px;color:var(--faint);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #holeai-extension-host .fx-vtrack li.now small{color:color-mix(in oklab,var(--c-pacing) var(--ink),var(--mix));font-weight:500}
    #holeai-extension-host .fx-kv{display:grid;grid-template-columns:auto 1fr;gap:5px 12px;margin:0;font-size:12px}
    #holeai-extension-host .fx-kv dt{color:var(--muted)}#holeai-extension-host .fx-kv dd{margin:0;text-align:right;color:var(--text)}
    #holeai-extension-host .fx-ladder{display:flex;flex-wrap:wrap;gap:6px}
    #holeai-extension-host .fx-rung{display:inline-flex;align-items:baseline;gap:5px;padding:3px 9px;border-radius:999px;font-size:12px;box-shadow:inset 0 0 0 1px rgb(var(--border-rgb))}
    #holeai-extension-host .fx-rung small{color:var(--muted);font-size:10.5px}
    #holeai-extension-host .fx-rung.is-bought{box-shadow:none;background:color-mix(in srgb,var(--c-selling) 18%,transparent)}
    #holeai-extension-host .fx-rung.is-next{box-shadow:inset 0 0 0 1.5px var(--c-ladder);background:color-mix(in srgb,var(--c-ladder) 12%,transparent)}
    #holeai-extension-host .fx-rung.is-waiting{box-shadow:inset 0 0 0 1.5px var(--c-ladder)}
    #holeai-extension-host .fx-rung.is-let-go{opacity:.55}#holeai-extension-host .fx-rung.is-skipped{opacity:.4;text-decoration:line-through}
    #holeai-extension-host .fx-why{font-size:12px}#holeai-extension-host .fx-why summary{cursor:pointer;color:var(--muted)}
    #holeai-extension-host .fx-why ol{margin:6px 0 0;padding-left:18px;line-height:1.5}
    @media(max-width:900px){
      #holeai-extension-host .fx-track{display:flex;overflow-x:auto;scrollbar-width:none;gap:2px}
      #holeai-extension-host .fx-track li{flex:0 0 auto}
      #holeai-extension-host .fx-track li:not(.now) .fx-step small{display:none}
    }
    @media(max-width:760px){
      #holeai-extension-host .fx-bar{padding:8px 10px;gap:8px}
      #holeai-extension-host .fx-top{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none}
      #holeai-extension-host .fx-stage small{display:none}
      /* Phone: one line of chips; the steps and the AI's note are in Tools (the funnel card). */
      #holeai-extension-host .fx-bar .fx-track,#holeai-extension-host .fx-bar .fx-note,#holeai-extension-host .fx-bar .fx-toggle{display:none}
      #holeai-extension-host .fx-bar{padding:6px 10px}
      #holeai-extension-host .fx-bar .fx-chip,#holeai-extension-host .fx-bar .fx-stage{flex:none;font-size:12px}
    }
    @media(prefers-reduced-motion:reduce){#holeai-extension-host .fx-chip.ladder.waiting,#holeai-extension-host .fx-shimmer{animation:none}}
  `}</style>;
}
