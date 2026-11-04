// Why she said that (owner 2026-10-12): where she is on the way to the sale, what she knows about him, how she read his last turn and
// what comes next. Built like the dashboard's Fan insights panel (tiles, label/value rows, boxed notes, tabs). The Playground shows it
// beside a test chat; the Stacked messaging shows it in the fan panel next to his spend.
import React,{useEffect,useState} from 'react';
import {X} from 'lucide-react';
import {api} from './api.ts';
import {Catalog} from './catalog.tsx';
import {TodayCard} from './today-card.tsx';
import {STAGE_LABELS,VOICE_MOMENTS,type Job,type MemoryFact} from '../shared/types.ts';

const FACT_LABEL:Record<string,string>={name:'Name',job:'Job',work:'Job',city:'From',location:'From',hobbies:'Into',age:'Age',pets:'Pets',birthday:'Birthday'};
const MOVE_WORDS:Record<string,string>={dig:'asks about what he said',new_topic:'opens a new topic',her_life:'shares something about herself',care:'cares about him',clarify:'asks what he means',
  his_photo:'reacts to his photo',affection:'affection',context_flirt:'flirts with him',callback:'brings back something he said',react:'reacts to him',short:'short reply',banter:'banter'};
type Progress={knows:number;stories:number;need:number;flirtOpened:boolean;warmTurns:number;warmNeed:number;freebieSent:boolean;firstPpvSent:boolean;purchases:number;turns:number};

/** The panel for one chat's detail (GET /api/conversations/:id). `embedded` drops the title bar for a panel that has its own. */
export function WhyPanel({detail,onClose,embedded}:{detail:any;onClose?:()=>void;embedded?:boolean}){
  const [tab,setTab]=useState<'now'|'him'|'details'>('now');
  const d=detail.decision,st=detail.conversation.state,b=st.brain,p:Progress|undefined=detail.progress,jobs:Job[]=detail.jobs??[];
  const memory:MemoryFact[]=(detail.memory??[]).filter((m:MemoryFact)=>m.accepted);
  const facts=memory.filter(m=>!m.kind),events=memory.filter(m=>m.kind==='event'),jokes=memory.filter(m=>m.kind==='joke');
  const spend=jobs.reduce((n:number,j:Job)=>n+(j.cost??0),0);
  const replies=jobs.filter(j=>j.kind==='reply'||j.kind==='addon').sort((x,y)=>y.createdAt-x.createdAt),lastPlan=replies.find(j=>j.talkLine),last=replies.find(j=>j.voiceMoment);
  const lastFan=[...(detail.messages??[])].reverse().find((m:any)=>m.role==='fan'&&m.brain);
  const readBy=lastFan?.brain?.source==='replay'?'quick keyword read (the AI reader failed)':lastFan?.brain?.model?.split('/')[1];
  const scheduled=jobs.filter(j=>j.status==='scheduled');
  const known=p?p.knows+p.stories:0,warm=(st.sessionHeat??0)>=1||!!p?.flirtOpened;
  const steps:[string,boolean,string][]=p?[
    ['Rapport',known>=p.need,`knows ${Math.min(known,p.need)}/${p.need} things`],
    ['Flirt',warm,p.flirtOpened?'she opened it':(st.sessionHeat??0)>=1?'he flirted':'not yet'],
    ['Warm enough',p.warmTurns>=p.warmNeed,`${Math.min(p.warmTurns,p.warmNeed)}/${p.warmNeed} warm turns`],
    ['Free pic',p.freebieSent,p.freebieSent?'sent':'not yet'],
    ['First PPV',p.firstPpvSent,p.firstPpvSent?`${p.purchases} bought`:'not yet']]:[];
  // A later step done means the earlier ones are behind her (a hot fan can skip ahead), so she is at the step after the last one done.
  const lastDone=steps.map(s=>s[1]).lastIndexOf(true);for(const [i,s] of steps.entries())if(i<lastDone&&!s[1]){s[1]=true;s[2]='passed';}
  const at=steps.findIndex(s=>!s[1]);
  const tr=detail.tracker,nextStep=tr?.ladder?.find((x:any)=>x.status==='next'),hot=tr&&nextStep&&tr.firstOfferSent?{heated:tr.heated,hotTurns:tr.hotTurns,next:nextStep.price}:undefined;
  const lined=d.upcoming?.media?.map((m:any)=>m.name).filter(Boolean).join(', ');
  const next=!p?'':st.pendingOfferId?'A PPV is waiting for him: she brings it up a couple of times, then lets it be'
    :at===0?`Getting to know him: ${known} of ${p.need} things; then she opens the flirt off something he shares`
    :at===1?'Rapport done: she opens the flirt off the next thing he shares'
    :at===2?`Flirting: ${p.warmTurns} of ${p.warmNeed} warm turns from him, then her free pic`
    :at===3?'Warm enough: her free pic is next'
    :at===4?'Free pic out: the first PPV after his reaction'
    :d.offer?`Sending a $${d.offer.price} PPV now`:hot?`Heated: ${Math.min(hot.heated,hot.hotTurns)} of ${hot.hotTurns} hot turns, then the next PPV ($${hot.next})`:d.upcoming?.media?.length?`Next PPV lined up: ${lined||'from her vault'}`:'Keeping it hot until the next PPV';
  const later=scheduled.map(j=>j.kind==='addon'?'a second thought in a few seconds':j.kind==='ping'?'"u there?" if he goes quiet':j.checkBack?'checking back when he said':j.promised?'checking back on the day he named':'a check-in if he stays quiet');
  const heatWord=['not flirty','flirty','hot','explicit'][b?.heat??0]??`heat ${b?.heat}`;
  const tier=detail.tracker?.fan?({new:'New',timewaster:'Time waster',regular:'Regular',whale:'Whale'} as Record<string,string>)[detail.tracker.fan.tier]??detail.tracker.fan.tier:undefined;
  const check=({passed:'sounded like her',rewrote:'rewritten once to sound like her',skipped:'first draft went out'} as Record<string,string>);
  const tile=(val:React.ReactNode,lbl:string)=><div className="fi-tile"><div className="fi-tile-val">{val}</div><div className="fi-tile-lbl">{lbl}</div></div>;
  const row=(lbl:string,val:React.ReactNode,cls='')=><div className="fi-txt" key={lbl}><span>{lbl}</span><span className={`fi-txt-val ${cls}`}>{val}</span></div>;
  const tabs=<div className="fi-tabs" role="tablist">{([['now','Now'],['him','Him'],['details','Details']] as const).map(([k,l])=><button key={k} role="tab" aria-selected={tab===k} className={`fi-tab${tab===k?' active':''}`} onClick={()=>setTab(k)}>{l}</button>)}</div>;
  const body=<div className="fi-wrap">
    {tab==='now'&&<>
      <div className="fi-grid">
        <div className="fi-grid-row">{tile(d.funnel?.label??STAGE_LABELS[d.stage]??d.stage,'Stage')}{tile(st.turns,'Turn')}</div>
        {p&&<div className="fi-grid-row">{tile(`${Math.min(known,p.need)}/${p.need}`,'Knows him')}{tile(`${Math.min(p.warmTurns,p.warmNeed)}/${p.warmNeed}`,'Warm turns')}</div>}
      </div>
      {steps.length>0&&<div className="fi-txts">{steps.map(([name,done,note],i)=>row(name,`${done?'✓ ':''}${note}`,done?'ok':i===at?'':'dim'))}</div>}
      {next&&<div className="fi-item-wrap"><div className="fi-item-title">Next</div><div className="fi-note">{next}{later.length>0&&<><br/>{later.join(' · ')}</>}</div></div>}
      <div className="fi-item-wrap"><div className="fi-item-title">Selling</div>
        <div className="fi-txts fi-tight">
          {row('Now',d.offer?`$${d.offer.price}${!d.offer.price?' (free)':''}`:st.pendingOfferId?'PPV waiting':'nothing',d.offer?'ok':'dim')}
          {row('Next up',d.upcoming?.media?.length?(lined||'from her vault'):'—','dim')}
          {tier&&row('He is',`${tier} · ${detail.tracker.fan.style}`)}
        </div></div>
    </>}
    {tab==='him'&&<>
      <div className="fi-item-title">What she knows about him {facts.length>0&&<span className="fi-count">{facts.length}</span>}</div>
      {facts.length?<div className="fi-txts fi-tight">{facts.map(m=>row(FACT_LABEL[m.key.toLowerCase()]??m.key,m.value))}</div>
        :<div className="fi-note">Nothing yet: she notes his job, where he is from, hobbies, age and pets as he says them.</div>}
      {(events.length>0||jokes.length>0)&&<div className="fi-txts fi-tight">{events.length>0&&row('Coming up',events.map(e=>e.value).join(' · '))}{jokes.length>0&&row('Inside jokes',jokes.length)}</div>}
      {b&&<div className="fi-item-wrap"><div className="fi-item-title">How she read his last turn</div>
        <div className="fi-item-box"><span className="fi-strong">{b.intent?.replace(/_/g,' ')} · {heatWord} · {b.engagement}{b.mood&&b.mood!=='neutral'?` · ${b.mood}`:''}</span>
          {b.offerInterest&&b.offerInterest!=='none'&&<span>interest: {b.offerInterest}</span>}
          {b.scene&&<span>{b.scene.topic||'small talk'} · he wants {b.scene.hisNeed}</span>}
          {readBy&&<span>read by {readBy}</span>}</div></div>}
    </>}
    {tab==='details'&&<>
      {/* AI cost per fan (dev list, Fan Center; for the pilot): what this chat has cost in AI so far. */}
      <p className="muted" style={{margin:'0 0 8px',fontSize:12}}>AI cost in this chat: <b>${spend.toFixed(3)}</b> over {replies.length} {replies.length===1?'reply':'replies'}</p>
      {lastPlan&&<div className="fi-item-wrap fi-first"><div className="fi-item-title">Her last reply: {lastPlan.kind==='addon'?'a second thought':MOVE_WORDS[lastPlan.talkMove??'']??lastPlan.talkMove?.replace(/_/g,' ')}</div>
        <div className="fi-note">{(lastPlan.talkLine??'').replace(/^This turn \(the Director's plan, in your own words\): /,'').slice(0,360)}{last?.voiceCheck&&<><br/>Voice check: {check[last.voiceCheck]}</>}{lastPlan.settle&&<><br/>Waited {Math.round(lastPlan.settle.ms/1000)} s for him to finish: {lastPlan.settle.why}</>}</div></div>}
      <details className="fi-more"><summary>Every reason the policy gave ({d.reasons.length})</summary><ol className="fi-reasons">{d.reasons.map((r:string,i:number)=><li key={i}>{r}</li>)}</ol></details>
      {last&&<details className="fi-more"><summary>Her moment and the lines she was shown ({last.voiceLines?.length??0})</summary><p className="fi-moment"><b>{VOICE_MOMENTS[last.voiceMoment!]?.label??last.voiceMoment}</b> <span className="muted">· {VOICE_MOMENTS[last.voiceMoment!]?.hint}</span></p>
        {last.voiceLines?.length?<ul className="fi-reasons fi-lines">{last.voiceLines.map((l,i)=><li key={i}>{l}</li>)}</ul>:<p className="muted fi-moment">No voice lines for this moment yet.</p>}</details>}
      <details className="fi-more"><summary>Today card (what she is up to today)</summary><TodayCard key={detail.conversation.creatorId} creatorId={detail.conversation.creatorId}/></details>
      <details className="fi-more"><summary>Her catalog (what the AI may sell)</summary><Catalog key={detail.conversation.creatorId} creatorId={detail.conversation.creatorId} onSaved={()=>{}} onError={()=>{}}/></details>
      <details className="fi-more"><summary>Full prompt · AI spend in this chat ${spend.toFixed(4)}</summary><pre>{detail.context?.system}</pre></details>
    </>}
  </div>;
  if(embedded)return <section className="fi-panel fi-embedded" aria-label="Why she said that">{tabs}{body}</section>;
  return <aside className="pg-why fi-panel" aria-label="Why she said that">
    <div className="fi-title"><span>Why</span>{onClose&&<button className="fi-x" aria-label="Close" onClick={onClose}><X size={14}/></button>}</div>
    {body}{tabs}
  </aside>;
}

/** The Why panel for a live chat, kept current while it is open (her replies land every few seconds). */
export function LiveWhy({conversationId}:{conversationId:string}){
  const [detail,setDetail]=useState<any>(),[error,setError]=useState('');
  useEffect(()=>{
    let live=true;
    const load=()=>api(`/api/conversations/${encodeURIComponent(conversationId)}`).then(r=>{if(live){setDetail(r);setError('');}}).catch(e=>{if(live)setError((e as Error).message);});
    void load();const t=setInterval(load,10000);return()=>{live=false;clearInterval(t);};
  },[conversationId]);
  if(!detail)return error?<p className="warning">{error}</p>:<p className="muted">Loading…</p>;
  return <WhyPanel detail={detail} embedded/>;
}

export function WhyStyles(){
  return <style>{`
    #holeai-extension-host .pg-why.fi-panel{display:flex;flex-direction:column;padding:0;overflow:hidden;background:var(--panel)}
    #holeai-extension-host .fi-panel .fi-title{height:56px;flex:0 0 56px;display:flex;align-items:center;justify-content:space-between;gap:8px;padding:0 14px;border-bottom:1px solid var(--glass-brd,var(--border));color:var(--text);font-size:15px;font-weight:600}
    #holeai-extension-host .fi-panel .fi-x{border:0;background:transparent;color:var(--muted);padding:4px;line-height:0;cursor:pointer}
    #holeai-extension-host .fi-panel .fi-wrap{flex:1;overflow-y:auto;padding:16px 12px}
    #holeai-extension-host .fi-panel .fi-grid{display:flex;flex-direction:column;gap:8px}
    #holeai-extension-host .fi-panel .fi-grid-row{display:flex;gap:8px}
    #holeai-extension-host .fi-panel .fi-tile{flex:1;min-width:0;background:var(--panel2,var(--card));padding:8px;border-radius:8px}
    #holeai-extension-host .fi-panel .fi-tile-val{font-size:16px;font-weight:600;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #holeai-extension-host .fi-panel .fi-tile-lbl{font-size:10px;color:var(--faint,var(--muted));margin-top:2px}
    #holeai-extension-host .fi-panel .fi-txts{margin-top:14px;display:flex;flex-direction:column}
    #holeai-extension-host .fi-panel .fi-txts.fi-tight{margin-top:4px}
    #holeai-extension-host .fi-panel .fi-txt{display:flex;align-items:center;justify-content:space-between;gap:10px;font-size:12px;line-height:24px;color:var(--faint,var(--muted))}
    #holeai-extension-host .fi-panel .fi-txt-val{color:var(--text);font-weight:500;text-align:right}
    #holeai-extension-host .fi-panel .fi-txt-val.ok{color:var(--good)}
    #holeai-extension-host .fi-panel .fi-txt-val.dim{color:var(--muted);font-weight:400}
    #holeai-extension-host .fi-panel .fi-item-wrap{margin-top:16px}
    #holeai-extension-host .fi-panel .fi-item-wrap.fi-first{margin-top:0}
    #holeai-extension-host .fi-panel .fi-item-title{color:var(--text);font-size:12px;font-weight:500;margin-bottom:8px;display:flex;align-items:center;gap:6px}
    #holeai-extension-host .fi-panel .fi-count{font-size:10.5px;padding:0 6px;border-radius:999px;background:var(--panel2,var(--card));color:var(--muted)}
    #holeai-extension-host .fi-panel .fi-item-box{background:var(--panel2,var(--card));padding:8px 10px;border-radius:8px;display:flex;flex-direction:column;gap:2px;font-size:12px;color:var(--muted)}
    #holeai-extension-host .fi-panel .fi-strong{color:var(--text);font-weight:500}
    #holeai-extension-host .fi-panel .fi-note{padding:10px;border-radius:8px;background:var(--panel2,var(--card));color:var(--muted);font-size:11.5px;line-height:1.5}
    #holeai-extension-host .fi-panel .fi-more{margin-top:12px;font-size:12px}
    #holeai-extension-host .fi-panel .fi-more summary{cursor:pointer;color:var(--muted)}
    #holeai-extension-host .fi-panel .fi-reasons{padding-left:18px;font-size:12px;line-height:1.5;color:var(--text)}
    #holeai-extension-host .fi-panel .fi-lines li{margin-bottom:4px}
    #holeai-extension-host .fi-panel .fi-moment{margin:4px 0 0;font-size:12px}
    #holeai-extension-host .fi-panel pre{max-height:260px;overflow:auto;white-space:pre-wrap;font-size:11px}
    #holeai-extension-host .fi-panel .fi-tabs{display:flex;border-top:1px solid var(--glass-brd,var(--border))}
    #holeai-extension-host .fi-panel .fi-tab{flex:1;padding:10px;background:transparent;border:none;border-radius:0;color:var(--muted);font-size:12px;font-weight:500;cursor:pointer}
    #holeai-extension-host .fi-panel .fi-tab.active{color:var(--accent);box-shadow:inset 0 -2px 0 var(--accent)}
    #holeai-extension-host .fi-panel.fi-embedded{background:transparent}
    #holeai-extension-host .fi-panel.fi-embedded .fi-tabs{border-top:0;border-bottom:1px solid var(--glass-brd,var(--border))}
    #holeai-extension-host .fi-panel.fi-embedded .fi-wrap{padding:12px 0;overflow:visible}
  `}</style>;
}
