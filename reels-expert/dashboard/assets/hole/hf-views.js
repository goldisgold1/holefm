/* hole.fm Marketing views (owner 2026-10-13: "keep track of my tests (Iterative OFM), work on drafting Reels, understand
   my business stage / tests / what I need to do" + "build it so Codex can use it easily").
   Today  = the Macro checklist as the dashboard: where the business is, the one bottleneck, the qualification clocks.
   Tests  = the Iterative OFM board: one lane per stage, each test's sample and gate in numbers, the stage's rules.
   Reels  = the drafting pipeline (draft → review → approved → produced → published) with the stage's source rules.
   Data comes from GET /api/operating-state (core/operating_state.py), the same record Codex reads with
   `python -m core.operating_state`. Every "Copy for Codex" button copies GET /api/operating-state?format=md[&test|&ec].
   The original panels stay reachable (Details / sub-tabs) and every action still calls the original functions. */
(function(){
  const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const J=u=>fetch(u,{credentials:'same-origin'}).then(r=>r.ok?r.json():{error:'HTTP '+r.status}).catch(e=>({error:String(e)}));
  const num=v=>v==null||v===''||Number.isNaN(+v)?null:+v;
  const fmt=v=>num(v)==null?'—':(+v).toLocaleString('en-US',{maximumFractionDigits:1});
  const words=s=>{const t=String(s||'').replaceAll('_',' ').trim().toLowerCase();return t?t[0].toUpperCase()+t.slice(1):'';};
  const dshort=d=>d?new Date(d).toLocaleDateString('en-US',{month:'short',day:'numeric'}):'—';

  // Status: text + shape + colour, never colour alone.
  const IC={wait:'<circle cx="8" cy="8" r="6"/><path d="M8 4.8V8l2.1 1.4"/>',pass:'<path d="M3.6 8.4l2.9 2.9 5.9-6.6"/>',below:'<path d="M4.6 4.6l6.8 6.8M11.4 4.6l-6.8 6.8"/>',
    unscored:'<circle cx="8" cy="8" r="6" stroke-dasharray="2.3 2.1"/>',maturing:'<path d="M5 2.6h6M5 13.4h6M5.6 2.6c0 3 4.8 3.4 4.8 5.4s-4.8 2.4-4.8 5.4M10.4 2.6c0 3-4.8 3.4-4.8 5.4s4.8 2.4 4.8 5.4"/>',
    setup:'<circle cx="8" cy="8" r="2.2"/><path d="M8 1.9v2.2M8 11.9v2.2M1.9 8h2.2M11.9 8h2.2"/>',alert:'<path d="M8 2.3l6 10.9H2z"/><path d="M8 6.7v3M8 11.4v.3"/>',
    copy:'<rect x="5.5" y="5.5" width="8" height="8" rx="1.8"/><path d="M10.5 5.5V3.8a1.3 1.3 0 0 0-1.3-1.3H3.8a1.3 1.3 0 0 0-1.3 1.3v5.4a1.3 1.3 0 0 0 1.3 1.3h1.7"/>'};
  const svg=(k,s=12)=>`<svg viewBox="0 0 16 16" width="${s}" height="${s}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${IC[k]||IC.setup}</svg>`;
  const TONE={WAIT:'wait',UNSCORED:'unscored',MATURING:'maturing','BELOW TARGET':'below',FAIL:'below',INVALID:'below',BLOCKED:'below',
    PASS:'pass',PRODUCING:'pass',QUALIFIED:'pass','CLUSTER PASS':'pass',SETUP:'setup',LEGACY:'unscored'};
  const tone=s=>TONE[String(s||'').toUpperCase().replaceAll('_',' ')]||'setup';
  const chip=(s,label)=>{const t=tone(s);return `<span class="hf-chip ${t}">${svg(t)}${esc(label||words(s)||'Setup')}</span>`;};
  // Bullet bar: value against a target marker (progress-to-target; the number and target are always printed beside it).
  const bullet=(v,target,max)=>{const n=num(v),m=max||Math.max(target*1.6,n||0)||1,w=n==null?0:Math.min(n,m)/m*100;
    return `<span class="hf-bullet ${n==null?'none':n>=target?'ok':'miss'}" aria-hidden="true"><i style="width:${w.toFixed(1)}%"></i><b style="left:${(target/m*100).toFixed(1)}%"></b></span>`;};
  const bar=(a,b)=>{const p=b?Math.min(100,(num(a)||0)/b*100):0;return `<span class="hf-bar" aria-hidden="true"><i style="width:${p.toFixed(1)}%"></i></span>`;};
  const pctv=v=>num(v)==null?'<i class="hf-na">Not read</i>':fmt(v)+'%';
  const nv=v=>num(v)==null?'<i class="hf-na">Not read</i>':fmt(v);

  /* Copy for Codex: the same Markdown brief `python -m core.operating_state` prints. */
  async function copyCodex(params,btn){
    const q=new URLSearchParams({format:'md',...params});
    let text='';try{const r=await fetch('/api/operating-state?'+q,{credentials:'same-origin'});text=r.ok?await r.text():'';}catch(e){}
    if(!text){say('Could not build the brief','err');return;}
    let ok=false;try{await navigator.clipboard.writeText(text);ok=true;}catch(e){const t=document.createElement('textarea');t.value=text;t.style.cssText='position:fixed;opacity:0';document.body.append(t);t.select();try{ok=document.execCommand('copy');}catch(_){}t.remove();}
    say(ok?'Copied. Paste it into Codex.':'Copy failed; select the text from /api/operating-state?format=md',ok?'ok':'err');
    if(btn&&ok){const o=btn.innerHTML;btn.innerHTML=svg('pass')+' Copied';setTimeout(()=>{btn.innerHTML=o;},1600);}
  }
  const say=(m,k)=>{if(typeof toast==='function')toast(m,k==='err'?'err':undefined);};
  const codexBtn=(params,label='Copy for Codex',cls='btn small ghost')=>`<button class="${cls} hf-codex" type="button" data-codex='${esc(JSON.stringify(params))}' title="Copy a brief with the exact IDs and rules for a Codex session">${svg('copy')} ${esc(label)}</button>`;
  document.addEventListener('click',e=>{const b=e.target.closest('.hf-codex');if(!b)return;e.preventDefault();e.stopPropagation();let p={};try{p=JSON.parse(b.dataset.codex||'{}');}catch(_){}copyCodex(p,b);},true);

  let S=null,loading=null;
  let LAST_S=null; // last good operating state: the Accounts cards keep their numbers while S reloads
  function load(){if(!loading)loading=J('/api/operating-state').then(s=>{S=s;if(s&&s.accounts)LAST_S=s;loading=null;return s;});return loading;}
  const testById=id=>(S&&S.tests||[]).find(t=>t.id===id);
  const TEST_FILTERS=[['open','Open tests'],['all','All tests'],['in_progress','In progress'],['planned','Preparing'],['ready','Ready for launch'],['passed','Passed'],['invalid','Invalid'],['failed','Failed']];
  const workflowLabel=t=>({planned:'Preparing',ready:'Ready for launch',in_progress:'In progress',failed:'Failed'}[t.phase]||'Preparing');
  let TF='in_progress';
  function matchesTestStatus(t){
    const passed=String(t.gate_status||'').toUpperCase()==='PASS'&&t.phase_source!=='manual',failed=t.phase==='failed',phase=t.phase||'in_progress';
    if(TF==='all')return true;
    if(TF==='failed')return failed;
    if(TF==='passed')return passed&&!failed;
    if(failed||passed)return false;
    if(TF==='invalid')return String(t.gate_status||'').toUpperCase()==='INVALID';
    return TF==='open'?['in_progress','planned','ready'].includes(phase):phase===TF;
  }

  /* Tasks: who does what next (core/operating_state.py::_tasks). Derived tasks clear themselves when the data is fixed. */
  function taskRow(t){
    // Owner label only when the account has a team (Settings → Team & roles); a creator working alone sees none.
    const ai=t.owner==='codex'||t.owner==='ai',who=t.owner_label?`<span class="hf-who ${ai?'codex':t.owner==='ceo'?'you':'mem'}">${esc(t.owner_label)}</span>`:'';
    let act='';
    if(t.kind==='account_setup')act=`<button class="btn small ghost" onclick="tab('accounts');openAccountSetup('${esc(t.target)}')">Open setup checklist</button>`;
    else if(t.kind==='account'&&/bio link page/i.test(t.title))act=`<button class="btn small ghost" onclick="hfViews.openBridge('${esc(t.target)}')">Open Bridge links</button>`;
    else if(t.kind==='account')act=`<button class="btn small ghost" onclick="hfViews.mapRoute('${esc(t.target)}')">Map route</button>`;
    else if(t.kind==='test'&&ai)act=codexBtn({test:t.target},'Copy for Codex','btn small ghost');
    else if(t.kind==='test'&&/^(audience|decide|fill):/.test(t.id))act=`<button class="btn small ghost" onclick="hfViews.openTest('${esc(t.target)}',true)">Enter readings</button>`;
    else if(t.kind==='test')act=`<button class="btn small ghost" onclick="hfViews.openTest('${esc(t.target)}')">Open test</button>`;
    else if(t.kind==='goal')act=`<button class="btn small ghost" onclick="tab('goals')">Open goals</button>`;
    else if(t.kind==='production')act=`<button class="btn small ghost" onclick="hfViews.openProduction('${esc(t.target)}')">Open Production</button>`;
    if(t.stored)act+=`<button class="btn small ghost" onclick="hfViews.doneTask('${esc(t.id)}',this)">Done</button>`;
    return `<li${who?'':' class="no-who"'}>${who}<div class="hf-task-text"><b>${esc(t.title)}</b><small>${esc(t.detail||'')}</small></div><span class="hf-task-act">${act}</span></li>`;
  }

  /* All open work (owner 2026-10-19): Weekly planner records, each with its day; rule tasks keep their own actions. */
  const DONE_STATES=new Set(['done','cancelled']);
  function dayChip(t,today){
    if(t.status==='waiting'||t.source_waiting)return '<span class="hf-day wait">Waiting</span>';
    const d=t.scheduled_date;if(!d)return '<span class="hf-day none">Unscheduled</span>';
    if(d<today)return `<span class="hf-day late">Overdue · ${esc(d.slice(5))}</span>`;
    if(d===today)return '<span class="hf-day today">Today</span>';
    return `<span class="hf-day">${esc(d.slice(5))}</span>`;
  }
  async function renderAllTasks(){
    const host=$('#hf-all-tasks');if(!host)return;
    let v;try{v=await J('/api/work-planning?include_all=1');}catch(e){v={error:String(e)};}
    if(!host.isConnected)return;
    if(!v||v.error||!Array.isArray(v.all_tasks))return;   // keep the rule list already shown
    const today=(S.work_plan&&S.work_plan.today&&S.work_plan.today.date)||new Date().toISOString().slice(0,10);
    const rules=new Map((S.tasks||[]).map(r=>[r.id,r]));
    const open=v.all_tasks.filter(t=>!DONE_STATES.has(t.status)&&(t.source_eligible!==false||String(t.source_key||'').startsWith('manual:')||t.scheduled_date));
    const rank=t=>t.status==='waiting'||t.source_waiting?4:!t.scheduled_date?2:t.scheduled_date<today?0:t.scheduled_date===today?1:3;
    open.sort((a,b)=>rank(a)-rank(b)||String(a.scheduled_date||'').localeCompare(String(b.scheduled_date||''))||String(a.title).localeCompare(String(b.title)));
    const seen=new Set();
    const rows=open.map(t=>{
      const key=String(t.source_key||''),rid=key.startsWith('rule:')?key.slice(5).replace(/:\d{4}-\d{2}-\d{2}$/,''):key,r=rules.get(rid);
      if(r)seen.add(r.id);
      const base=r||{id:t.id,kind:t.kind==='account_setup'?'account_setup':t.links&&t.links.test_id?'test':t.kind,
        target:(t.links&&(t.links.test_id||t.links.profile_id))||'',title:t.title,detail:t.details||'',owner:t.owner,owner_label:t.owner_label};
      return taskRow({...base,title:base.title,detail:base.detail}).replace('<div class="hf-task-text">','<div class="hf-task-text">'+dayChip(t,today));
    });
    const goalItems=open.some(t=>String(t.source_key||"").startsWith("rule:goal:"));   // a goal is shown through its weekly items
    (S.tasks||[]).filter(r=>!seen.has(r.id)&&!(r.kind==="goal"&&goalItems)).forEach(r=>rows.push(taskRow(r).replace('<div class="hf-task-text">','<div class="hf-task-text">'+dayChip({},today))));
    host.innerHTML=rows.join('')||'<li class="no-who"><div class="hf-task-text"><small>Nothing open.</small></div></li>';
  }

  /* ── TODAY ── */
  /* Polaris (owner 2026-10-14): subscribers, first buyers and NET per 1M views from the chatting stats (core/polaris.py),
     a projection from the current sample with MATURING until the read is mature; 14 days / 30 days / all time. */
  const POLH={};
  let POLW=(()=>{try{return localStorage.getItem('hf-polaris-window')||'30';}catch(_){return '30';}})();
  async function renderPolaris(){
    if(!$('#hf-polaris'))return;const w=POLW;
    const r=await J('/api/polaris?window='+encodeURIComponent(w));const host=$('#hf-polaris');if(POLW!==w||!host)return;
    if(r.error){host.innerHTML=`<p class="hf-empty">${esc(r.error)}</p>`;return;}
    const val=x=>x.value==null?'—':(x.unit==='$'?'$'+fmt(x.value):fmt(x.value));
    host.innerHTML=POLH[w]=`<ul class="hf-polaris">${(r.rows||[]).map(x=>`<li><span><b>${esc(x.label)}</b><small>Macro ${esc(x.macro)} · ${esc(x.basis)}</small></span>
        <em>${val(x)}${x.target?` / ${fmt(x.target)}`:''}${chip(x.status,x.status==='MATURING'?'Maturing':x.status==='SCORED'?'Scored':undefined)}${x.maturity?`<small class="hf-pol-mat">${esc(x.maturity)}</small>`:''}</em></li>`).join('')}</ul>
      <p class="hf-note">${esc(r.window.label)} (${esc(r.window.from)} – ${esc(r.window.to)}). Projected per 1M from the sample: count ÷ views × 1M; views = Reels published in the period. $20K = one full month of Platform NET.</p>`;
  }

  function renderToday(){
    const host=$('#hf-today');if(!host||!S)return;
    $('#hf-autopilot')?.remove();  // owner 2026-10-25: the Autopilot card moved to its own page (hf-autopilot.js)
    if(S.error){host.innerHTML=`<div class="hf-card hf-empty">Could not load the operating state (${esc(S.error)}). <button class="btn small" onclick="hfViews.refresh()">Retry</button></div>`;return;}
    const m=S.macro,b=S.bottleneck,st=S.strategy||{},links=S.links||{};
    const phases=(S.phases||[]).map((ph,pi)=>{const steps=S.journey.filter(s=>s.phase===pi),on=steps.some(s=>s.state==='current');
      return `<div class="hf-phase${on?' on':''}"><div class="hf-phase-name">${esc(ph)}</div><ol>${steps.map(s=>{const pg=s.progress,part=pg&&s.state!=='done'&&pg.done>0,pct=pg?Math.round(pg.done/pg.of*100):0,running=pg?.in_progress||0,preparing=pg?.preparing||0;
        return `<li class="${s.state}${running||preparing?' in-progress':''}" title="Macro ${s.n} · ${esc(s.name)}${pg?` · ${pg.done} of ${pg.of} accounts ${esc(pg.label||'reached')}${running?` · ${running} in progress`:''}${preparing?` · ${preparing} preparing`:''}${pg.needed?` · done at ${pg.needed} qualified`:''}`:''}"><span class="dot${part?' part':''}"${part?` style="--p:${pct}"`:''}>${s.state==='done'||part?svg('pass',11):s.state==='attention'?svg('alert',11):running||preparing?svg('wait',11):''}</span><span class="lbl"><b>M${esc(s.n)}</b>${esc(s.short)}${pg&&s.state!=='done'?`<small class="frac${pg.done?'':' zero'}">${pg.done}/${pg.of}${pg.label==='passed'?' passed':s.state==='reached'?' reached':''}</small>${pg.note?`<small class="hf-running">${esc(pg.note)}</small>`:''}${running?`<small class="hf-running">${running} in progress</small>`:''}${preparing?`<small class="hf-running">${preparing} preparing</small>`:''}`:''}</span></li>`;}).join('')}</ol></div>`;}).join('');
    const qual=S.tests.filter(t=>t.stage==='account_qualification'&&matchesTestStatus(t));
    const clocks=qual.map(t=>{const day=t.day||0,cells=[1,2,3,4,5].map(n=>`<i class="${n<=day?'on':''}${n===5?' decide':''}" title="Day ${n}${n<=2?' · posting':''}${n===5?' · about here: 48 h after the last Reel':''}"></i>`).join('');
      return `<div class="hf-clock"><button class="hf-clock-open" onclick="hfViews.openTest('${esc(t.id)}')" aria-label="Open test ${esc(t.id)} for ${esc(t.handle)}"></button>
        <span class="hf-clock-acct"><b>${esc(t.handle)}</b><small>${esc(words(t.role||'tester'))} · ${esc(t.id)}${t.phase==='planned'?' · Preparing':t.phase==='failed'?' · Failed':''}</small></span>
        <span class="hf-clock-days">${cells}<em>${day?`Day ${day} · decide ${t.decide_at?esc(String(t.decide_at).slice(5,16).replace('T',' ')):'after the last Reel + 48 h'}`:'Start date not set'}</em></span>
        <span class="hf-clock-m"><small>Reach</small><b>${nv(t.combined_reach)} / 3K</b>${bar(t.combined_reach,3000)}</span>
        <span class="hf-clock-m"><small>Organic US</small><b>${pctv(t.usr)} / ${t.usr_target}%</b>${bullet(t.usr,t.usr_target,100)}</span>
        <span class="hf-clock-s">${chip(t.gate_status)}${codexBtn({test:t.id},'Codex','hf-icon-btn')}</span></div>`;}).join('');
    const p=S.pipeline||{},ts=S.test_summary||{};
    const pipe=[['draft','Drafted'],['review','In review'],['approved','Approved'],['produced','Produced'],['published','Published']].map(([k,l])=>`<button class="hf-pipe-step" onclick="hfViews.openReels('${k}')"><b>${fmt(p[k]||0)}</b><small>${l}</small></button>`).join('<span class="hf-pipe-arrow" aria-hidden="true">›</span>');
    const ln=(S.parent_review||{}).lines||{};
    const lock=[['ICP',st.icp,ln.icp],['Position',st.position,ln.position],['Brand Core',st.brand_core,ln.brand_core]].map(([k,v,l])=>`<span class="hf-lock${v?' on':''}">${v?svg('pass',11):svg('unscored',11)}<small>${k}</small><b>${esc(v||'Open')}</b>${l?`<em class="hf-lock-line">${esc(l)}</em>`:''}</span>`).join('');
    setTimeout(()=>window.hfViews&&hfViews.nextSteps(),0);
    host.innerHTML=`
      <div class="hf-card hf-journey" aria-label="Business stage">
        <div class="hf-journey-top"><div><span class="hf-eyebrow">${esc(m.phase_name)} · you are here</span><h2>Macro ${esc(m.n)} · ${esc(m.name)}</h2><p><b>Exit when</b> ${esc(m.exit)}</p></div>
          <div class="hf-journey-act">${chip(m.status)}<a class="btn small ghost" href="${esc(m.sop)}" target="_blank" rel="noopener">Open the SOP ↗</a></div></div>
        <div class="hf-phases">${phases}</div>
        ${acctStrip()}
      </div>
      <div class="hf-card" aria-label="Next steps" id="hf-next-steps"><div class="hf-card-head"><div><h3>Next steps</h3><p>What to do next for every Test, from the testing flow (the same list Dot reads). ${esc(S.autopilot_line||'Runs automatically; you only get blockers, hands-on work, signing, spend over caps and locks.')}</p></div><button class="btn small ghost" onclick="hfViews.nextSteps(true)">Refresh</button></div><div class="hf-empty">Loading…</div></div>
      <div class="hf-stage-blocks">
      <div class="hf-conquer-test-filter"><strong>Tests</strong><label>Status <select aria-label="Conquer test status" onchange="hfViews.testStatus(this.value)">${TEST_FILTERS.map(([key,label])=>`<option value="${key}"${TF===key?' selected':''}>${label}</option>`).join('')}</select></label></div>
      <div class="hf-card" aria-label="Qualification clocks">
        <div class="hf-card-head"><div><h3>Qualification clocks</h3><p>Six unboosted Normal Reels per account (the Test design), posted over ~2 days. Read and decide 48 h after the last Reel.</p></div><button class="btn small ghost" onclick="tab('campaigns')">All tests</button></div>
        ${clocks?`<div class="hf-clocks">${clocks}</div>`:`<div class="hf-empty">No qualification tests match this status.</div>`}
      </div>
      ${stageBlocks()}
      </div>
      ${conquerBento()}
      <div class="hf-today-grid">
        <div class="hf-card hf-focus ${tone(b.status)}" aria-label="The one thing">
          <span class="hf-eyebrow">${svg(tone(b.status)==='below'?'alert':tone(b.status),13)} The one thing to fix${b.gate?' · '+esc(b.gate):''}</span>
          <h3>${esc(b.title)}</h3>${b.why?`<p>${esc(b.why)}</p>`:''}
          ${(b.steps||[]).length?`<ol class="hf-steps-list">${b.steps.map(x=>`<li>${esc(x)}</li>`).join('')}</ol>`:''}
          <div class="hf-focus-act">${codexBtn({},'Copy brief for Codex','btn primary')}<button class="btn ghost" onclick="tab('campaigns')">Open tests</button>${b.sop?`<a class="btn ghost" href="${esc(b.sop)}" target="_blank" rel="noopener">${esc(b.gate||'SOP')} ↗</a>`:''}</div>
        </div>
        <div class="hf-card hf-strategy" aria-label="Locked strategy">
          <div class="hf-card-head"><h3>What we're testing</h3><span class="hf-tp-btns"><button class="btn small ghost" onclick="tab('icppos')">ICP &amp; Position</button><button class="btn small ghost" onclick="tab('market')">Market</button></span></div>
          <div class="hf-locks">${lock}</div>
          ${(S.testing_map||[]).length?`<div class="hf-tmap">${S.testing_map.map(f=>`<div class="hf-tmap-fam"><small>${esc(f.title)}</small><ul>${f.items.map(i=>`<li><b>${esc(i.label)}</b><span>${esc([...new Set(i.accounts)].join(', '))}</span></li>`).join('')}</ul></div>`).join('')}</div>`:'<p class="hf-empty">No test is running.</p>'}
        </div>
      </div>
      ${parentSummary()}
      <div class="hf-card" aria-label="Scheduled work"><div class="hf-card-head"><div><h3>Daily work</h3><p>The same work records as the Weekly planner, with overdue work and waiting status.</p></div><button type="button" class="btn small ghost" onclick="tab('control');document.getElementById('hf-weekly-planner')?.scrollIntoView({behavior:'smooth'})">Open Weekly planner</button></div><div id="hf-work-today"></div></div>
      <div class="hf-card" aria-label="Tasks"><div class="hf-card-head"><div><h3>Tasks</h3><p>Everything that needs doing, the same records as the Weekly planner. Today shows only what is scheduled for today; give a task a day in the Weekly planner.</p></div><button type="button" class="btn small ghost" onclick="tab('control');document.getElementById('hf-weekly-planner')?.scrollIntoView({behavior:'smooth'})">Open Weekly planner</button></div><ul class="hf-tasks" id="hf-all-tasks">${(S.tasks||[]).map(taskRow).join('')||'<li class="no-who"><div class="hf-task-text"><small>Loading…</small></div></li>'}</ul></div>
      <div class="hf-today-grid three">
        <div class="hf-card" aria-label="Reel pipeline">
          <div class="hf-card-head"><h3>Reel pipeline</h3><button class="btn small ghost" onclick="tab('create')">Open Reels</button></div>
          <div class="hf-pipe">${pipe}</div>
          <dl class="hf-dl two"><div><dt>ECs waiting for approval</dt><dd>${fmt(p.review||0)}</dd></div><div><dt>Tests waiting / ready</dt><dd>${fmt(ts.waiting||0)} / ${fmt(ts.ready||0)}</dd></div></dl>
        </div>
        <div class="hf-card" aria-label="Reads and decisions">
          <div class="hf-card-head"><h3>Reads and decisions</h3></div>
          ${(S.reads||[]).length?`<ul class="hf-reads">${S.reads.slice(0,6).map(r=>`<li><time>${dshort(r.at)}</time><span><b>${esc(r.label)}</b><small>${esc(r.account)}</small></span></li>`).join('')}</ul>`:'<div class="hf-empty">No reads scheduled yet. Each account is read and decided 48 h after its last Reel publishes.</div>'}
        </div>
        <details class="hf-card hf-fp-legacy" aria-label="Historical acquisition results"><summary>Earlier acquisition history · includes qualification and tests</summary><p class="hf-note">These historical totals do not score Production. Current account KPIs are in the Production funnel above.</p>
          <div class="hf-card-head"><h3>Polaris</h3><a class="btn small ghost" href="${esc(links.metrics||'#')}" target="_blank" rel="noopener">Metrics ↗</a></div>
          <div class="hf-filter hf-pol-win" role="group" aria-label="Polaris period">${[['14','14 days'],['30','30 days'],['all','All time']].map(([k,l])=>`<button type="button" class="${POLW===k?'on':''}" aria-pressed="${POLW===k}" onclick="hfViews.polarisWindow('${k}')">${l}</button>`).join('')}</div>
          <div id="hf-polaris">${POLH[POLW]||'<p class="hf-empty">Reading subscribers, buyers and NET…</p>'}</div>
        </details>
      </div>
      <p class="hf-codex-note">${svg('copy')} Codex reads this same page: <code>python -m core.operating_state --live</code> or <code>GET /api/operating-state?format=md</code>.</p>`;
    drawFunnel();if(FPD.period!=='custom'&&(!FPD.data[fpKey()]||Date.now()-FPD.data[fpKey()].received>=60000))loadFunnel();
    renderAllTasks();
    const workHost=$('#hf-work-today'),work=S.work_plan;
    if(workHost && work?.ok && window.hfWeeklyPlanning)window.hfWeeklyPlanning.renderToday(workHost,work.today.tasks,{waiting:work.today.waiting,choices:work.choices,onChanged:refresh});
    else if(workHost)workHost.innerHTML='<p class="hf-empty" role="alert">'+esc(work?.error||'Work plan is unavailable. Refresh to try again.')+'</p>';

  }

  /* Stage blocks on Today (owner 2026-10-14: "if an account enters Stage A it also shows a Stage A block next to
     qualification, so I can track multiple stages; same for the other steps"). One block per stage family with
     in-progress tests: Reels read at 48 hours, batch organic US and PVR against their gates, the gate and next action. */
  const BLOCK_NOTE={a:'ECs × RVs per the Test design setting (now 3 × 2 = 6 Reels). Attention vs the frozen baseline, then USR ≥30%, then PVR ≥2.5%; 2 of 3 ECs must qualify; an EC is strong when 1 of its 2 RVs passes.',
    repair:'One repair per failed KPI, read at equal age (a 6-Reel repair under the Test design).',prod:'Fresh ECs on the passing pair; one challenger at a time.',
    funnel:'One variable at the first failed funnel step.'};
  function stageBlocks(){
    return (S.lanes||[]).filter(L=>L.id!=='qual').map(L=>{
      const items=L.tests.map(testById).filter(t=>t&&matchesTestStatus(t));if(!items.length)return '';
      const rows=items.map(t=>{const rd=t.read||{},usr=num(t.usr)!=null?t.usr:rd.usr,pvr=num(t.pvr)!=null?t.pvr:rd.pvr,ns=rd.row_needs||[],read72=ns.filter(x=>x.state==='due'||x.state==='complete').length,n=rd.rows||0,size=rd.sample_size||t.total||9;
        return `<div class="hf-clock hf-srow"><button class="hf-clock-open" onclick="hfViews.openTest('${esc(t.id)}')" aria-label="Open test ${esc(t.id)} for ${esc(t.handle)}"></button>
          <span class="hf-clock-acct"><b>${esc(t.handle)}</b><small>${esc(words(t.stage))} · ${esc(t.id)}${t.phase==='planned'?' · Preparing':t.phase==='failed'?' · Failed':''}</small></span>
          <span class="hf-clock-m"><small>Reels read at 48h</small><b>${fmt(read72)} / ${fmt(size)}</b>${bar(read72,size)}${n<size?`<em class="hf-srow-note">${fmt(n)} assigned</em>`:''}</span>
          <span class="hf-clock-m"><small>Organic US</small><b>${pctv(usr)} / 30%</b>${bullet(usr,30,100)}</span>
          <span class="hf-clock-m"><small>PVR</small><b>${pctv(pvr)} / 2.5%</b>${bullet(pvr,2.5,5)}</span>
          <span class="hf-clock-s">${chip(t.gate_status)}${t.gate_reason?`<small class="hf-srow-next">${esc(t.gate_reason)}</small>`:''}<small class="hf-srow-next">${esc(t.phase==='failed'?t.phase_reason||'Failed':t.next_action_label||'—')}</small>${codexBtn({test:t.id},'Codex','hf-icon-btn')}</span></div>`;}).join('');
      return `<div class="hf-card" aria-label="${esc(L.title)}"><div class="hf-card-head"><div><h3>${esc(L.title)}</h3><p>${esc(L.macro)} · ${items.length} ${items.length===1?'test':'tests'} shown. ${esc(BLOCK_NOTE[L.id]||'')}</p></div><button class="btn small ghost" onclick="tab('campaigns')">All tests</button></div>
        <div class="hf-clocks">${rows}</div></div>`;}).join('');
  }

  /* Production health (owner 2026-10-16): ongoing Production per account × Cluster × Format against the saved USR/PVR
     targets and the frozen views/reach baseline at the same declared age (core/production_health.py, read-only).
     Summary first; a row opens its Reels. Missing data stays missing; no verdict without an approved policy and baseline. */
  const PH_TONE={within:'PASS',below:'BELOW TARGET',waiting:'MATURING',unscored:'UNSCORED',not_configured:'SETUP'};
  const tstamp=d=>d?new Date(d).toLocaleString('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}):'—';
  const ratio=v=>num(v)==null?'<i class="hf-na">—</i>':'×'+(+v).toFixed(2);
  function phNow(g){const w=(g.windows||[]).slice(-1)[0];if(w){const k=w.kpis||{},a=k.attention||{};
      return {usr:k.usr?.value,pvr:k.pvr?.value,usrU:k.usr?.verdict==='unscored',pvrU:k.pvr?.verdict==='unscored',views:a.views_ratio,reach:a.reach_ratio,basis:`Window ${w.index}`};}
    const i=g.informational||{};return {usr:i.usr,pvr:i.pvr,views:i.views_ratio,reach:i.reach_ratio,basis:g.counts.mature?'All mature · no verdict':'No mature Reels'};}
  // Accumulated to date: only Reels with a number count; "(7 of 9 Reels)" when some are still missing, never a zero.
  const phTotals=g=>{const t=g.totals||{},part=(n,k)=>t[k]<t.published?` (${fmt(t[k])} of ${fmt(t.published)} Reels)`:'';
    if(!t.published)return 'No published Reels yet';
    return [t.views==null?'Views not read':`${fmt(t.views)} views${part(t.views,'views_reels')}`,
            t.profile_visits==null?'Profile visits not read':`${fmt(t.profile_visits)} profile visits${part(t.profile_visits,'profile_visits_reels')}`].join(' · ');};
  // Lift: the account's normal views per Reel (frozen baseline average) against Production's Reels at the same age, and the
  // extra views that adds up to. Shown for understanding; verdicts keep using medians (policy).
  const phLift=g=>{const l=g.lift||{};
    if(l.baseline_avg_views==null)return {main:'<i class="hf-na">No baseline</i>',note:(g.baseline?.problems||[])[0]||''};
    if(l.production_avg_views==null)return {main:`${fmt(l.baseline_avg_views)} → <i class="hf-na">not read at 72 h yet</i>`,note:l.baseline_basis||''};
    const up=l.extra_views>=0;return {main:`${fmt(l.baseline_avg_views)} → ${fmt(l.production_avg_views)}`,
      note:`<span class="hf-ph-lift ${up?'up':'down'}">${up?'+':'−'}${fmt(Math.abs(l.extra_views))} extra views</span> over ${fmt(l.reels)} Reel${l.reels===1?'':'s'} (${up?'+':''}${fmt(l.uplift_pct)}% per Reel)`};};
  // Multiplier bars (same as the Conquer HUD): value against its target tick on a 1.6 × target scale; green at/above,
  // red below, dashed amber when unscored, dashed grey when there is nothing to compare (no baseline).
  const phBar=(label,v,target,unscored,text)=>{const st=unscored?'unscored':v==null||target==null?'none':v>=target?'met':'miss',
      fill=st==='met'||st==='miss'?Math.max(0,Math.min(100,v/(target*1.6)*100)):0;
    return `<span class="hf-ph-kpi ${st}"><small>${label}</small><span class="hf-ph-bar" role="img" aria-label="${esc(label)} ${esc(text)}${st==='met'||st==='miss'?`, target ${label==='Attention'?'×'+target:target+'%'}`:''}"><i style="width:${fill.toFixed(1)}%"></i><b style="left:62.5%"></b></span><em>${esc(text)}</em></span>`;};
  const phAttention=(g,att)=>{if(!(g.baseline||{}).configured)return null;const n=phNow(g),k=(att||{}).kpi||'either';
    const v=[n.views,n.reach].filter(x=>num(x)!=null);return k==='views'?num(n.views):k==='reach'?num(n.reach):v.length?Math.max(...v):null;};
  const PH_ORDER=['below','unscored','not_configured','waiting','within'],PH_WORD={below:'below',unscored:'unscored',not_configured:'setup',waiting:'maturing',within:'on target'};
  const phStrip=gs=>{const seg=PH_ORDER.map(s=>[s,gs.filter(g=>g.status===s).length]).filter(([,n])=>n);if(!seg.length)return '';
    const sum=seg.map(([s,n])=>`${n} ${PH_WORD[s]}`).join(', ');
    return `<div class="hf-ph-strip" role="img" aria-label="Production: ${esc(sum)}">${seg.map(([s,n])=>`<i class="${s}" style="flex-grow:${n}"></i>`).join('')}</div>
      <p class="hf-ph-legend">${seg.map(([s,n])=>`<span class="${s}"><b></b>${n} ${PH_WORD[s]}</span>`).join('')}</p>`;};
  /* Production funnels: one per account; the default includes the stage of every active account. */
  const FPD={period:'7',account:'all',from:'',to:'',data:{},pending:{},errors:{}};
  const fpKey=()=>FPD.period==='custom'?`custom:${FPD.from}:${FPD.to}`:FPD.period;
  const fpDay=o=>new Date(Date.now()-o*864e5).toISOString().slice(0,10);
  const fpStatus=s=>({not_applicable:'Not applicable',pass:'Within target',below_target:'Below target',unscored:'Not read',
    wait:'Waiting for sample',waiting:'Waiting for sample',maturing:'Maturing',directional:'Directional',
    invalid:'Invalid tracking',locked:'Waiting for earlier gate',by_account:'Per account'}[s]||'Not read');
  const fpTarget=c=>c.target==null?(c.key==='attention'?'Approved policy floor':'Owner margin & cost limits'):'≥'+fmt(c.target)+(c.unit==='%'?'%':c.unit==='/1M'?' / 1M':c.unit==='×'?'× baseline':'');
  function fpValue(st){
    if(!st.applicable)return 'Not applicable';
    const c=st.coverage||{},cov=c.eligible?c.known+'/'+c.eligible+' '+c.unit+(c.unit==='accounts'?' complete':''):'';
    if(st.value==null)return 'Not read'+(cov?' · '+cov:'');
    return fmt(st.value)+(st.partial&&cov?' · '+cov:'');
  }
  function fpCheckValue(c){
    if(c.status==='not_applicable')return 'Not applicable';
    if(c.status==='by_account')return Object.entries(c.account_statuses||{}).map(([s,n])=>n+' '+fpStatus(s).toLowerCase()).join(' · ');
    return c.value==null?'—':(c.unit==='$'?'$':'')+fmt(c.value)+(c.unit==='%'?'%':c.unit==='/1M'?' / 1M':c.unit==='×'?'×':'');
  }
  const fpPhases=[[6,'Content quality'],[7,'Link path'],[8,'Subscriptions'],[9,'First & repeat buyers'],[10,'Mature economics']];
  function fpPhaseStatus(checks,applicable){
    if(!applicable)return 'not_applicable';
    if(!checks.length)return 'unscored';
    if(checks.some(c=>c.status==='by_account'))return 'by_account';
    for(const s of ['invalid','below_target','unscored','waiting','wait','maturing','locked','directional'])if(checks.some(c=>c.status===s))return s;
    return checks.some(c=>c.status==='pass')&&checks.every(c=>['pass','not_applicable'].includes(c.status))?'pass':'unscored';
  }
  function fpKpiBar(c){
    const known=Number.isFinite(c.value)&&c.value>=0&&Number.isFinite(c.target)&&c.target>0;
    const state=!known||!['pass','below_target','directional','waiting','wait','maturing'].includes(c.status)?'none':c.status==='pass'?'met':c.status==='below_target'?'miss':'pending';
    const fill=state==='none'?0:Math.max(0,Math.min(100,c.value/(c.target*1.6)*100));
    return '<span class="hf-fp-kpi-bar is-'+state+'" role="img" aria-label="'+esc(c.label+': '+fpCheckValue(c)+'; target '+fpTarget(c)+'; '+fpStatus(c.status))+'"><i style="width:'+fill.toFixed(1)+'%"></i><b style="left:62.5%"></b></span>';
  }
  function fpPath(b,individual){
    const phases=fpPhases.map(([macro,label])=>{const checks=(b.checks||[]).filter(c=>c.macro===macro);return {macro,label,checks,status:fpPhaseStatus(checks,b.applicable)};});
    const current=individual&&b.applicable?phases.find(p=>p.status!=='pass'):null;
    return '<aside class="hf-fp-path" aria-label="Production KPI path"><div class="hf-fp-path-head"><h4>KPI path</h4><span>Macros 6–10</span></div><p class="hf-note">'+
      (!b.applicable?'KPI verdicts start after this account enters Production.':!individual?'Select an account to see its own first unfinished KPI step.':'Each result uses its declared sample and read window. Open a KPI for its sample and evidence.')+'</p><ol class="hf-fp-phases">'+
      phases.map((p,i)=>'<li class="hf-fp-phase hf-fp-'+p.status+(p===current?' hf-fp-current':'')+'"><header><span class="hf-fp-phase-number" aria-hidden="true">'+(i+1)+'</span><div><h5>'+esc(p.label)+'</h5><small>Macro '+p.macro+(p===current?' · Current step':'')+'</small></div><span class="hf-fp-phase-status">'+esc(!b.applicable?'Starts in Production':fpStatus(p.status))+'</span></header><div class="hf-fp-phase-checks">'+
        p.checks.map(c=>'<details class="hf-fp-check hf-fp-'+esc(c.status)+'"><summary><span>'+esc(c.label)+'<small>Target '+esc(fpTarget(c))+'</small></span><b>'+esc(fpCheckValue(c))+'</b>'+fpKpiBar(c)+'<span class="hf-fp-status">'+esc(fpStatus(c.status))+'</span></summary><p>'+esc(c.reason)+(c.validation?' Yield confirmation: '+esc(fpStatus(c.validation.status.toLowerCase()))+'.':'')+'</p></details>').join('')+'</div></li>').join('')+
      '</ol><p class="hf-note">The tick marks the target. Neutral bars still need their sample or maturity checks. Repair the earliest failed step once the earlier evidence is complete.</p></aside>';
  }
  async function loadFunnel(){
    const k=fpKey(),d=FPD.data[k];
    if(d&&Date.now()-d.received<60000){drawFunnel();return;}
    if(FPD.pending[k])return;
    FPD.pending[k]=true;delete FPD.errors[k];drawFunnel();
    const q=FPD.period==='custom'?'period=custom&from='+encodeURIComponent(FPD.from)+'&to='+encodeURIComponent(FPD.to):'period='+FPD.period;
    try{
      const r=await J('/api/funnel-period?'+q);
      if(r.error)FPD.errors[k]=r.error;
      else if(r.schema_version!=='funnel-period.v2'||!r.summary||!Array.isArray(r.accounts)||!Array.isArray(r.total?.checks))FPD.errors[k]='Marketing needs the current Production funnel update.';
      else FPD.data[k]={...r,received:Date.now()};
    }catch(_){FPD.errors[k]='The funnel could not be read. Try again.';}
    delete FPD.pending[k];drawFunnel();
  }
  function fpBody(d){
    const acc=FPD.account==='all'?null:d.accounts.find(a=>a.profile_id===FPD.account),b=FPD.account==='all'?d.total:acc;
    const summary='<div class="hf-fp-summary"><b>'+d.summary.production+' of '+d.summary.accounts+' accounts in Production</b><span>'+d.summary.pre_production+' before Production · '+d.summary.counting+' counting in this period</span></div>';
    const rows=FPD.account==='all'?'<div class="hf-fp-accounts" aria-label="Accounts and funnel stages">'+d.accounts.map(a=>
      '<button type="button" data-fp-profile="'+esc(a.profile_id)+'" onclick="hfViews.funnelAccount(this.dataset.fpProfile)" aria-label="Open funnel for '+esc(a.handle)+'"><b>'+esc(a.handle)+'</b><span class="hf-fp-stage '+(a.production.eligible?'hf-fp-production':'')+'">'+esc(a.stage.label)+'</span><span>'+esc(a.applicable?a.current_step:a.production.state==='start_missing'?'Start needs evidence':a.production.state==='outside_period'?'Before Production in this period':'Downstream KPIs not applicable')+'</span></button>').join('')+'</div>':'';
    const scope=acc?(acc.production.state==='start_missing'?'Start date needs evidence':acc.production.state==='outside_period'?'Production starts after this period':acc.applicable?'Counting from '+acc.production.from+' · day-based activity from '+acc.production.activity_from:'Counting has not started'):'';
    const focused=acc?'<div class="hf-fp-focus"><b>'+esc(acc.handle)+' · '+esc(acc.stage.label)+'</b><span>'+esc(scope)+'</span><span>'+esc(acc.applicable?'Current check: '+acc.current_step:acc.stage.next)+'</span><button type="button" class="btn small ghost" onclick="hfViews.funnelAccount(\'all\')">All accounts</button></div>':'';
    if(!b)return summary+rows+'<p class="hf-empty" role="status">This account is no longer active. Select another account.</p>';
    let activity='';
    if(!b.applicable)activity='<p class="hf-fp-empty-note" role="status">'+esc(acc?acc.gaps[0]:'No account has entered Production in this period. Downstream KPIs are not applicable yet.')+'</p>';
    else{
      const steps=b.steps||[],nc=b.coverage?.net;
      activity='<p class="hf-note">'+esc(d.period.label)+(d.period.from?' · '+esc(d.period.from)+' – '+esc(d.period.to):' · through '+esc(d.period.to))+(b.posts!=null?' · '+fmt(b.posts)+' recorded Production Reels':'')+'</p><h4 class="hf-fp-title">Production activity <small>Period ratios are directional</small></h4>'+
        '<ol class="hf-fp-steps">'+steps.map(st=>{
          const from=steps.find(x=>x.key===st.rate_from);
          const valid=st.rate!=null&&!st.partial&&from&&!from.partial&&from.value>0;
          const rate=valid?'<span class="hf-fp-bar" aria-hidden="true"><i style="width:'+Math.max(0,Math.min(100,st.rate))+'%"></i></span>'+fmt(st.rate)+'% of '+esc(from.label.toLowerCase()):'';
          return '<li class="'+(st.value==null?'hf-fp-empty':st.partial?'hf-fp-partial':'')+'"><span>'+esc(st.label)+'<small>'+esc(st.source||'')+'</small></span><b>'+esc(fpValue(st))+'</b><em>'+rate+'</em></li>';
        }).join('')+'</ol><p class="hf-fp-net"><span>NET activity in the period <small>Not mature cohort NET</small></span><b>'+(b.net==null?'Not read':'$'+(+b.net).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}))+(nc&&nc.known<nc.eligible?' · '+nc.known+'/'+nc.eligible+' accounts complete':'')+'</b></p>';
    }
    const gaps=acc&&acc.gaps.length?'<details class="hf-fp-sources"><summary>Coverage & source notes</summary><ul>'+acc.gaps.map(g=>'<li>'+esc(g)+'</li>').join('')+'</ul></details>':'';
    const errors=Object.keys(d.errors||{}).length?'<p class="hf-note" role="alert">Some sources failed: '+esc(Object.values(d.errors).join(' · '))+'</p>':'';
    return summary+rows+focused+'<div class="hf-fp-layout"><div class="hf-fp-activity">'+activity+'</div>'+fpPath(b,!!acc)+'</div>'+gaps+errors+'<details class="hf-fp-sources"><summary>How counting works · updated '+esc(tstamp(d.generated_at))+'</summary><ul>'+(d.notes||[]).map(n=>'<li>'+esc(n)+'</li>').join('')+'</ul></details>';
  }
  function drawFunnel(){
    const k=fpKey(),d=FPD.data[k];
    document.querySelectorAll('[data-fp-widget]').forEach(widget=>{
      const host=widget.querySelector('[data-fp-body]'),sel=widget.querySelector('[data-fp-account]');
      if(d&&sel){sel.innerHTML='<option value="all">All accounts</option>'+d.accounts.map(a=>'<option value="'+esc(a.profile_id)+'">'+esc(a.handle)+' · '+esc(a.stage.label)+'</option>').join('');sel.value=FPD.account;sel.hidden=false;}
      if(!host)return;
      if(d){host.innerHTML=fpBody(d);if(FPD.errors[k])host.insertAdjacentHTML('afterbegin','<p role="alert" class="hf-note">'+esc(FPD.errors[k])+'</p>');}
      else host.innerHTML='<p class="hf-empty" '+(FPD.errors[k]?'role="alert"':'role="status"')+'>'+esc(FPD.errors[k]||(FPD.pending[k]?'Reading the funnel…':FPD.period==='custom'?'Choose dates and press Show.':'Loading the Production funnel…'))+'</p>';
    });
    drawConquer();
  }
  function funnelCard(scope='today'){
    if(!FPD.from){FPD.from=fpDay(13);FPD.to=fpDay(0);}
    return '<div class="hf-card" aria-label="Production funnel" data-fp-widget="'+scope+'"><div class="hf-card-head"><div><h3>Production funnel</h3><p>Each account starts counting at its first protected Production cluster.</p></div><span class="hf-tp-btns"><select data-fp-account aria-label="Funnel account" onchange="hfViews.funnelAccount(this.value)" hidden></select></span></div>'+
      '<div class="hf-filter hf-fp-win" role="group" aria-label="Funnel period">'+[['7','7 days'],['30','30 days'],['all','All time'],['custom','Custom']].map(([k,l])=>'<button type="button" class="'+(FPD.period===k?'on':'')+'" aria-pressed="'+(FPD.period===k)+'" onclick="hfViews.funnelPeriod(\''+k+'\')">'+l+'</button>').join('')+'</div>'+
      (FPD.period==='custom'?'<form class="hf-fp-range" onsubmit="event.preventDefault();hfViews.funnelCustom(this)"><label>From<input type="date" name="from" value="'+esc(FPD.from)+'" max="'+fpDay(0)+'" required></label><label>To<input type="date" name="to" value="'+esc(FPD.to)+'" max="'+fpDay(0)+'" required></label><button class="btn small" type="submit">Show</button><span class="hf-fp-err" role="alert"></span></form>':'')+'<div data-fp-body></div></div>';
  }
  function renderFunnelPage(){const host=$('#hf-production-funnel-page');if(host){host.innerHTML=funnelCard('page');drawFunnel();}}
  function mountFunnelPage(){
    const sec=$('#s-funnel');if(!sec||$('#hf-production-funnel-page'))return;
    const history=document.createElement('details');history.className='hf-fp-legacy';history.innerHTML='<summary>Earlier source snapshots · historical</summary><p class="hf-note">These earlier snapshots include tests and qualification. Use the Production funnel above for current counts and KPI applicability.</p>';
    Array.from(sec.children).filter(el=>!el.classList.contains('hf-head')).forEach(el=>history.append(el));
    const host=document.createElement('div');host.id='hf-production-funnel-page';sec.append(host,history);renderFunnelPage();
  }
  /* Conquer bento (owner 2026-10-16: "make it look like the chatting dashboard"). One hero (extra views over each cluster's own
     frozen baseline), period totals, views per Reel by publish day, funnel bars, KPI path, cluster slots and next actions.
     Same sources and rules as Production health and the Production funnel: missing stays dashed "Not read", never 0 or PASS. */
  const CQ_WORD={within:'On target',below:'Below target',waiting:'Maturing',unscored:'Not read',not_configured:'Setup'};
  const cqBkk=()=>new Date(Date.now()+7*36e5).toISOString().slice(0,10);
  const cqSvg={chart:'<path d="M3 3v18h18"/><path d="M7 15v3M12 10v8M17 6v12"/>',funnel:'<path d="M3 4h18l-7 8v7l-4 2v-9z"/>',
    target:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/>',grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>'};
  const cqIc=k=>'<span class="hf-cq-ic" aria-hidden="true"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'+cqSvg[k]+'</svg></span>';
  const cqGroups=()=>{const gs=((S&&S.production_health)||{}).groups||[];return FPD.account==='all'?gs:gs.filter(g=>g.profile_id===FPD.account);};
  function cqLift(gs){
    const L=gs.map(g=>g.lift||{}).filter(l=>l.extra_views!=null&&l.reels>0&&l.baseline_avg_views!=null&&l.production_avg_views!=null);
    if(!L.length)return null;
    const reels=L.reduce((a,l)=>a+l.reels,0),base=L.reduce((a,l)=>a+l.baseline_avg_views*l.reels,0),now=L.reduce((a,l)=>a+l.production_avg_views*l.reels,0);
    return {extra:L.reduce((a,l)=>a+l.extra_views,0),reels,base:base/reels,now:now/reels,pct:base?(now/base-1)*100:null};
  }
  function cqHero(gs){
    const l=cqLift(gs),sign=v=>(v>=0?'+':'−')+Math.abs(Math.round(v)).toLocaleString('en-US');
    const head='<div><h3>Extra views from Production</h3><p class="hf-cq-sub">Production Reels vs each cluster\'s own frozen baseline, at the same age. To date.</p></div>';
    if(!gs.length)return '<div class="hf-cq-card hf-cq-hero hf-cq-c5" aria-label="Extra views from Production">'+head+'<div><div class="hf-cq-big is-na">—</div><p class="hf-cq-sub">No eligible Production yet. It starts with a Stage A PASS and its protected Production record.</p></div></div>';
    if(!l)return '<div class="hf-cq-card hf-cq-hero hf-cq-c5" aria-label="Extra views from Production">'+head+'<div><div class="hf-cq-big is-na">Not read</div><p class="hf-cq-sub">No Production Reel has a reading at the baseline\'s age yet, or the baseline is missing.</p></div></div>';
    const scale=Math.max(l.base,l.now)*1.15,up=l.extra>=0;
    return '<div class="hf-cq-card hf-cq-hero hf-cq-c5" aria-label="Extra views from Production">'+head+
      '<div><div class="hf-cq-big">'+sign(l.extra)+'<small> views</small></div>'+
      '<div class="hf-cq-row">'+(l.pct==null?'':'<span class="hf-cq-chip '+(up?'good':'bad')+'">'+(up?'↑ +':'↓ ')+fmt(Math.round(l.pct*10)/10)+'%</span>')+' per Reel over baseline · '+fmt(l.reels)+' comparable Reel'+(l.reels===1?'':'s')+'</div>'+
      '<div class="hf-cq-vs" role="img" aria-label="Average views per Reel: baseline '+fmt(Math.round(l.base))+', Production '+fmt(Math.round(l.now))+'"><span>Base '+fmt(Math.round(l.base))+'</span><span class="hf-cq-track"><i style="width:'+(l.now/scale*100).toFixed(1)+'%"></i><u style="left:'+(l.base/scale*100).toFixed(1)+'%"></u></span><span><b>Now</b> '+fmt(Math.round(l.now))+' / Reel</span></div></div></div>';
  }
  function cqStep(b,key){return (b&&b.steps||[]).find(x=>x.key===key);}
  /* Owner 2026-10-16: unscored shows 0 (tagged "Unscored", so it never reads as a measured zero; the data stays empty), and
     pre-Production accounts show their activity greyed with a "not counted" disclosure. */
  const CQ_ZERO='0<small class="hf-cq-unsc">Unscored</small>';
  const CQ_PRE_NOTE='Pre-Production activity · not counted · KPIs not applicable';
  const cqView=a=>a&&!a.applicable&&a.preview?{...a.preview,handle:a.handle,profile_id:a.profile_id,applicable:false,isPreview:true}:a;
  function cqStats(d){
    const raw=d?(FPD.account==='all'?d.total:d.accounts.find(a=>a.profile_id===FPD.account)):null,b=cqView(raw),pre=!!(b&&b.isPreview);
    const cells=[['views','Production views'],['reach','Reach'],['profile_visits','Profile visits'],['link_taps','Bio link taps'],['subscribers','Subscribers'],['net','NET']];
    const body=cells.map(([k,label])=>{
      let v,sub='',na=false,html=false;
      if(!d){v='…';sub=FPD.pending[fpKey()]?'Reading…':'';}
      else if(!b){v='—';na=true;sub='Account not active';}
      else if(!b.applicable&&!pre){v=CQ_ZERO;html=true;na=true;sub='<span class="hf-cq-chip na">Not applicable</span>';}
      else if(k==='net'){const nc=b.coverage&&b.coverage.net;if(b.net==null){v=CQ_ZERO;html=true;na=true;}else v='$'+(+b.net).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
        sub=pre?'<span class="hf-cq-chip na">Not counted</span>':nc&&nc.known<nc.eligible?'<span class="hf-cq-chip na">'+nc.known+'/'+nc.eligible+' accounts</span>':'Activity, not mature NET';}
      else{const st=cqStep(b,k);if(!st){v=CQ_ZERO;html=true;na=true;}else{const from=(b.steps||[]).find(x=>x.key===st.rate_from),ok=st.rate!=null&&!st.partial&&from&&!from.partial&&from.value>0,c=st.coverage||{};
        if(st.value==null){v=CQ_ZERO;html=true;na=true;}else v=fmt(st.value);
        sub=pre&&st.value!=null&&!st.partial?(ok?fmt(st.rate)+'% of '+esc(from.label.toLowerCase())+' · ':'')+'<span class="hf-cq-chip na">Not counted</span>':
          st.partial||st.value==null?'<span class="hf-cq-chip na">'+(c.eligible?c.known+' of '+c.eligible+' '+esc(c.unit):'Partial')+(pre?' · not counted':'')+'</span>':ok?fmt(st.rate)+'% of '+esc(from.label.toLowerCase()):esc(st.source||'');}}
      return '<div class="hf-cq-stat'+(pre?' is-preview':'')+'"><div class="hf-cq-k">'+label+'</div><div class="hf-cq-v'+(na?' is-na':'')+'">'+(html?v:esc(v))+'</div><div class="hf-cq-s">'+sub+'</div></div>';}).join('');
    return '<div class="hf-cq-card hf-cq-stats hf-cq-c7'+(pre?' is-preview':'')+'" aria-label="Period totals">'+(pre?'<p class="hf-cq-disc">'+CQ_PRE_NOTE+'</p>':'')+body+'</div>';
  }
  function cqChart(gs,span=8){
    const single=gs.length===1,days={};
    gs.forEach(g=>{const b=(g.lift||{}).baseline_avg_views;(g.daily||[]).forEach(x=>{const d=days[x.date]||(days[x.date]={reels:0,read:0,waiting:0,unread:0,vs:0,vb:0,bs:0});
      d.reels+=x.reels;d.read+=x.read;d.waiting+=x.waiting;d.unread+=x.unread;if(x.views_sum!=null){d.vs+=x.views_sum;if(x.baseline_sum!=null){d.vb+=x.views_sum;d.bs+=x.baseline_sum;}}});});
    const keys=Object.keys(days).sort(),title=single?'Views per Reel, by publish day':'Views vs baseline, by publish day';
    const head='<h3>'+cqIc('chart')+title+'<span class="hf-cq-r">read at '+fmt((S.production_health||{}).read_age_hours||72)+' h</span></h3>';
    if(!keys.length)return '<div class="hf-cq-card hf-cq-c'+span+'" aria-label="'+title+'">'+head+'<p class="hf-cq-empty">No published Production Reels yet.</p></div>';
    const end=cqBkk(),out=[];let t=new Date(keys[0]+'T00:00:00Z');const stop=new Date(end+'T00:00:00Z');
    while(t<=stop){out.push(t.toISOString().slice(0,10));t=new Date(t.getTime()+864e5);}
    const shown=out.slice(-28),base=single?(gs[0].lift||{}).baseline_avg_views:1;
    const val=d=>!d||!d.read?null:single?d.vs/d.read:d.bs?d.vb/d.bs:null;
    const vals=shown.map(k=>val(days[k])).filter(v=>v!=null),max=Math.max(...vals,base||0,single?1:1.2)*1.15;
    const last=[...shown].reverse().find(k=>val(days[k])!=null);
    const lab=v=>single?fmt(Math.round(v)):(Math.round(v*100)/100)+'×';
    const bars=shown.map(k=>{const d=days[k],v=val(d),tip=k+': '+(d?d.reels+' Reel'+(d.reels===1?'':'s')+(v!=null?' · '+lab(v):'')+(d.waiting?' · '+d.waiting+' maturing':'')+(d.unread?' · '+d.unread+' not read at the declared age':''):'no Production Reel');
      return v!=null?'<i class="hf-cq-b'+(k===last?' hi':'')+'" style="height:'+(v/max*100).toFixed(1)+'%" title="'+esc(tip)+'"></i>':d?'<i class="hf-cq-b wait" style="height:30%" title="'+esc(tip)+'"></i>':'<i class="hf-cq-b none" title="'+esc(tip)+'"></i>';}).join('');
    const avg=vals.length?vals.reduce((a,b)=>a+b,0)/vals.length:null,best=vals.length?Math.max(...vals):null;
    const md=k=>new Date(k+'T00:00:00Z').toLocaleDateString('en-US',{month:'short',day:'numeric',timeZone:'UTC'});
    return '<div class="hf-cq-card hf-cq-c'+span+'" aria-label="'+title+'">'+head+
      '<div class="hf-cq-kv"><div>'+(single?'Production avg':'Production vs baseline')+'<b>'+(avg==null?'<span class="is-na">Not read</span>':lab(avg))+'</b></div><div>'+(single?'Baseline avg':'Baseline')+'<b class="warn">'+(base==null?'<span class="is-na">No baseline</span>':lab(base))+'</b></div><div>Best day<b>'+(best==null?'—':lab(best))+'</b></div></div>'+
      '<div class="hf-cq-chart"><div class="hf-cq-yax"><span>'+lab(max)+'</span><span>'+lab(max/2)+'</span><span>0</span></div><div class="hf-cq-bars" role="img" aria-label="'+esc(title+': '+vals.length+' days read'+(avg==null?'':', average '+lab(avg))+(base==null?'':', baseline '+lab(base)))+'">'+bars+
      (base==null?'':'<div class="hf-cq-base" style="bottom:'+(base/max*100).toFixed(1)+'%"><span>baseline '+lab(base)+'</span></div>')+'</div>'+
      '<div class="hf-cq-xax"><span>'+md(shown[0])+'</span><span>'+md(shown[Math.floor(shown.length/2)])+'</span><span>'+md(shown[shown.length-1])+'</span></div></div>'+
      '<div class="hf-cq-legend"><span><i class="read"></i>Read at the baseline age</span><span><i class="hi"></i>Latest read</span><span><i class="wait"></i>Maturing or not read</span>'+(base==null?'':'<span><i class="base"></i>Frozen baseline</span>')+'</div>'+
      (single?'':'<p class="hf-cq-sub">Several clusters: each day is its Reels\' views ÷ their own clusters\' baseline averages, so accounts are never pooled on raw views.</p>')+'</div>';
  }
  function cqFunnel(d){
    const b=d?(FPD.account==='all'?d.total:d.accounts.find(a=>a.profile_id===FPD.account)):null;
    const head='<h3>'+cqIc('funnel')+'Funnel<span class="hf-cq-r">'+esc(d?d.period.label:'')+'</span></h3>';
    if(!d)return '<div class="hf-cq-card hf-cq-c4" aria-label="Funnel">'+head+'<p class="hf-cq-empty" role="status">'+esc(FPD.errors[fpKey()]||(FPD.period==='custom'&&!FPD.pending[fpKey()]?'Choose dates and press Show.':'Reading the funnel…'))+'</p></div>';
    if(!b||!b.applicable)return '<div class="hf-cq-card hf-cq-c4" aria-label="Funnel">'+head+'<p class="hf-cq-empty">'+esc(b?(b.gaps||[])[0]||'Counting starts when this account enters Production.':'No account has entered Production in this period. Downstream steps are not applicable yet.')+'</p></div>';
    const steps=b.steps||[],top=Math.max(1,...steps.map(x=>x.value||0)),w=v=>v==null||v<=0?0:Math.max(3,Math.log10(v+1)/Math.log10(top+1)*100);
    return '<div class="hf-cq-card hf-cq-c4" aria-label="Funnel">'+head+steps.map(st=>{const from=steps.find(x=>x.key===st.rate_from),ok=st.rate!=null&&!st.partial&&from&&!from.partial&&from.value>0;
      return '<div class="hf-cq-frow" title="'+esc(st.label+' · source: '+(st.source||'—'))+'"><span>'+esc(st.label)+'</span><span class="hf-cq-t'+(st.value==null?' na':'')+'"><i style="width:'+w(st.value).toFixed(1)+'%"></i></span><b class="'+(st.value==null?'is-na':'')+'">'+esc(st.value==null?'Not read':fmt(st.value))+'</b><em>'+(ok?fmt(st.rate)+'%':'—')+'</em></div>';}).join('')+
      '<p class="hf-cq-sub">Bars are log-scaled. A rate shows only between two complete steps.</p></div>';
  }
  /* Funnel shapes (owner 2026-10-16): every account's funnel path in the All accounts view, narrowing step by step. Width = the
     step's own count on a log scale shared by every account; an unread step keeps the previous width, dashed, and shows 0. A
     percent shows only where Marketing gives a rate between two complete steps; the dot is the account's saved KPI check.
     Pre-Production accounts draw their activity greyed ("not counted"); their KPIs are never scored. */
  const CQ_CHECK_OF={profile_visits:'pvr',link_taps:'bio_link',bridge_clicks:'platform_card',stacked_visitors:'platform_arrival',subscribers:'subscriber_cvr',first_buyers:'first_buyer_cvr',repeat_buyers:'repeat_buyer_cvr'};
  const CQ_SHORT={views:'Views',reach:'Reach',profile_visits:'Profile visits',link_taps:'Bio link taps',bridge_visits:'Bridge visits',bridge_clicks:'Bridge clicks',stacked_visitors:'Platform visitors',subscribers:'Subscribers',first_buyers:'First buyers',repeat_buyers:'Repeat buyers'};
  const cqTone=s=>s==='pass'?'met':['below_target','invalid'].includes(s)?'miss':['waiting','wait','maturing','directional'].includes(s)?'pend':'none';
  const cqCompact=v=>v==null?'0':v>=1e4?Math.round(v/1e3)+'K':v>=1e3?(Math.round(v/100)/10)+'K':fmt(v);
  const cqRate=(st,steps)=>{const f=steps.find(x=>x.key===st.rate_from);return st.rate!=null&&!st.partial&&f&&!f.partial&&f.value>0?(st.rate>=10?Math.round(st.rate):Math.round(st.rate*10)/10)+'%':null;};
  function cqWidths(steps,top,max,min=max*.09){const out=[];let prev=max;steps.forEach(st=>{const na=st.value==null,w=na?prev:Math.max(min,Math.log10(st.value+1)/Math.log10(top+1)*max);out.push({w,na});prev=w;});return out;}
  // A check's value for display: unit-formatted, or 0 tagged Unscored when nothing is read.
  const cqCheckVal=c=>c.value==null?CQ_ZERO:esc(fpCheckValue({...c,status:'directional'}));
  function cqDot(a,st,cx,cy){const key=CQ_CHECK_OF[st.key],c=key&&(a.checks||[]).find(x=>x.key===key);if(!c)return '';const t=a.isPreview?'none':cqTone(c.status);
    return '<circle class="fx-dot is-'+t+'" cx="'+cx+'" cy="'+cy+'" r="4"><title>'+esc(c.label+(a.isPreview?' (not applicable before Production): ':' (saved KPI check): ')+(c.value==null?'0 · unscored':fpCheckValue({...c,status:'directional'}))+' · target '+fpTarget(c)+' · '+(a.isPreview?'Not applicable':fpStatus(c.status)))+'</title></circle>';}
  function cqFunnelV(a,top){
    const steps=a.steps||[],n=steps.length,W=360,bh=30,H=n*bh+2,L=104,R=64,max=W-L-R,cx=L+max/2,ws=cqWidths(steps,top,max);
    let o='<svg class="fx'+(a.isPreview?' is-preview':'')+'" viewBox="0 0 '+W+' '+H+'" width="100%" role="img" aria-label="'+esc((a.handle||'Funnel')+(a.isPreview?' (pre-Production, not counted)':'')+': '+steps.map(st=>st.label+' '+(st.value==null?'0, unscored':fmt(st.value))).join(', '))+'">';
    steps.forEach((st,i)=>{const y=i*bh,wt=ws[i].w,wb=i<n-1?ws[i+1].w:wt*.82,na=ws[i].na;
      o+='<path class="fx-band'+(na?' is-na':'')+'" style="--i:'+i+'" d="M'+(cx-wt/2)+','+(y+1)+' L'+(cx+wt/2)+','+(y+1)+' L'+(cx+wb/2)+','+(y+bh-1)+' L'+(cx-wb/2)+','+(y+bh-1)+' Z"/>';
      o+='<text class="fx-val'+(na?' is-na':'')+'" x="'+cx+'" y="'+(y+bh/2+4)+'" text-anchor="middle">'+esc(cqCompact(st.value))+'</text>';
      const cov=st.partial&&st.coverage&&st.coverage.eligible?st.coverage.known+'/'+st.coverage.eligible+' '+st.coverage.unit:na?'unscored':'';
      o+='<text class="fx-lbl" x="'+(L-8)+'" y="'+(y+bh/2+(cov?0:4))+'" text-anchor="end">'+esc(CQ_SHORT[st.key]||st.label)+'</text>'+(cov?'<text class="fx-sub" x="'+(L-8)+'" y="'+(y+bh/2+12)+'" text-anchor="end">'+esc(cov)+'</text>':'');
      if(i>0){const r=cqRate(st,steps);o+=cqDot(a,st,W-R+8,y+5)+'<text class="fx-rate'+(r?'':' is-na')+'" x="'+(W-R+16)+'" y="'+(y+9)+'">'+(r||'—')+'</text>';}});
    return o+'</svg>';}
  function cqFunnelH(a,top){
    const steps=a.steps||[],n=steps.length,W=900,H=56,cw=W/n,mid=H/2,ws=cqWidths(steps,top,H,18);
    let o='<svg class="fx'+(a.isPreview?' is-preview':'')+'" viewBox="0 0 '+W+' '+(H+20)+'" width="100%" role="img" aria-label="'+esc(a.handle+(a.isPreview?' (pre-Production, not counted)':'')+': '+steps.map(st=>st.label+' '+(st.value==null?'0, unscored':fmt(st.value))).join(', '))+'">';
    steps.forEach((st,i)=>{const x=i*cw,x2=x+cw-1,h1=ws[i].w,h2=i<n-1?ws[i+1].w:h1*.82,na=ws[i].na;
      o+='<path class="fx-band'+(na?' is-na':'')+'" style="--i:'+i+'" d="M'+x+','+(mid-h1/2)+' L'+x2+','+(mid-h2/2)+' L'+x2+','+(mid+h2/2)+' L'+x+','+(mid+h1/2)+' Z"/>';
      o+='<text class="fx-val'+(na?' is-na':'')+'" x="'+(x+cw/2)+'" y="'+(mid+4)+'" text-anchor="middle">'+esc(cqCompact(st.value))+'</text>';
      if(i>0){const r=cqRate(st,steps);o+=cqDot(a,st,x-12,H+11)+'<text class="fx-rate'+(r?'':' is-na')+'" x="'+(x-4)+'" y="'+(H+15)+'">'+(r||'—')+'</text>';}});
    return o+'</svg>';}
  function cqPhases(a){return fpPhases.map(([macro,label])=>{const checks=(a.checks||[]).filter(c=>c.macro===macro);return {macro,label,checks,status:fpPhaseStatus(checks,a.applicable)};});}
  const cqMacs=a=>{const ph=cqPhases(a),cur=a.applicable?ph.find(p=>p.status!=='pass'):null;
    return '<span class="hf-cq-macs'+(a.applicable?'':' is-preview')+'">'+ph.map(p=>'<span class="hf-cq-mac is-'+cqTone(p.status)+(p===cur?' is-cur':'')+'" title="'+esc('M'+p.macro+' '+p.label+': '+(a.applicable?fpStatus(p.status):'Not applicable until Production'))+'">M'+p.macro+'</span>').join('')+'</span>';};
  const cqViews=a=>{const b=cqView(a);return ((b.steps||[]).find(s=>s.key==='views')||{}).value||0;};
  const cqTop=d=>Math.max(1,...d.accounts.map(cqViews));
  const cqPre=a=>a.production.state==='start_missing'?'Production start needs evidence':a.production.state==='outside_period'?'Production starts after this period':'Not in Production yet · counting starts at its first protected Production cluster';
  const cqLegend='<p class="hf-cq-legend"><span><i class="within"></i>KPI within target</span><span><i class="below"></i>Below target</span><span><i class="waiting"></i>Sample pending</span><span><i class="unscored"></i>Not read · shown as 0</span><span><i class="pre"></i>Pre-Production · not counted</span><span>% = period rate between two complete steps</span></p>';
  function cqShape(a,top,kind){const v=cqView(a);if(!v.steps||!v.steps.length)return '<p class="hf-cq-preline">'+esc(cqPre(a))+'</p>';
    return (v.isPreview?'<p class="hf-cq-disc">'+esc(CQ_PRE_NOTE)+(v.from?' · since '+esc(v.from):'')+'</p>':'')+(kind==='h'?cqFunnelH(v,top):cqFunnelV(v,top));}
  function cqFunnelRows(d){
    const top=cqTop(d),steps=((d.accounts.find(a=>a.applicable)||cqView(d.accounts[0])||{}).steps||[]);
    const line=a=>{const v=cqView(a),g=k=>((v.steps||[]).find(s=>s.key===k)||{}).value;return a.applicable?cqCompact(g('views'))+' views → '+cqCompact(g('first_buyers'))+' buyers':a.stage.label+(v.isPreview?' · not counted':'');};
    const rows=d.accounts.map(a=>'<div class="hf-cq-frow2'+(a.applicable?'':' is-pre')+'"><button type="button" class="hf-cq-who" onclick="hfViews.funnelAccount(\''+esc(a.profile_id)+'\')" aria-label="Open the funnel for '+esc(a.handle)+'"><b>'+esc(a.handle)+'</b><span>'+esc(line(a))+'</span></button>'+
        '<div class="hf-cq-shape">'+cqShape(a,top,'h')+'</div>'+cqMacs(a)+'</div>').join('');
    const cards=d.accounts.map(a=>'<div class="hf-cq-fcard'+(a.applicable?'':' is-pre')+'"><button type="button" class="hf-cq-who" onclick="hfViews.funnelAccount(\''+esc(a.profile_id)+'\')"><b>'+esc(a.handle)+'</b><span>'+esc(a.stage.label)+(a.applicable?' · '+esc(a.current_step):'')+'</span></button>'+cqShape(a,top,'v')+cqMacs(a)+'</div>').join('');
    return '<div class="hf-cq-card hf-cq-c12" aria-label="Funnel by account"><h3>'+cqIc('funnel')+'Funnel by account<span class="hf-cq-r">'+esc(d.period.label)+' · log scale · select an account to open it</span></h3>'+
      (d.accounts.length?'<div class="hf-cq-rows"><div class="hf-cq-colhead" aria-hidden="true"><span>Account</span><span class="hf-cq-cols">'+steps.map(st=>'<span>'+esc(CQ_SHORT[st.key]||st.label)+'</span>').join('')+'</span><span>Macros 6–10</span></div>'+rows+'</div><div class="hf-cq-cards">'+cards+'</div>'+cqLegend:'<p class="hf-cq-empty">No active account.</p>')+'</div>';
  }
  function cqMatrix(d){
    const head='<h3>'+cqIc('target')+'KPI path by account<span class="hf-cq-r">Macros 6–10 · each account keeps its own verdicts</span></h3>';
    const preCell=(a,p)=>{const v=cqView(a),checks=(v.checks||[]).filter(c=>c.macro===p.macro);
      return '<td class="is-preview"><span class="hf-cq-pill is-none">N/A</span><small class="hf-cq-pv">'+(checks.length?checks.map(c=>c.value==null?'0':esc(fpCheckValue({...c,status:'directional'}))).join(' · '):'—')+'</small></td>';};
    return '<div class="hf-cq-card hf-cq-c12" aria-label="KPI path by account">'+head+'<div class="hf-cq-mxwrap"><table class="hf-cq-mx"><thead><tr><th scope="col">Account</th>'+fpPhases.map(([m,l])=>'<th scope="col">M'+m+' '+esc(l)+'</th>').join('')+'<th scope="col">Current step</th></tr></thead><tbody>'+
      d.accounts.map(a=>{const ph=cqPhases(a),cur=a.applicable?ph.find(p=>p.status!=='pass'):null;
        return '<tr'+(a.applicable?'':' class="is-preview"')+'><th scope="row"><button type="button" class="hf-cq-who" onclick="hfViews.funnelAccount(\''+esc(a.profile_id)+'\')"><b>'+esc(a.handle)+'</b><span>'+esc(a.stage.label)+'</span></button></th>'+
          (a.applicable?ph.map(p=>'<td'+(p===cur?' class="is-cur"':'')+'><span class="hf-cq-pill is-'+cqTone(p.status)+'"><i></i>'+esc(fpStatus(p.status))+'</span></td>').join('')+'<td>'+(cur?'M'+cur.macro+' '+esc(cur.label):'All passed')+'</td>'
            :ph.map(p=>preCell(a,p)).join('')+'<td>Not applicable · '+esc(a.stage.label)+'</td>')+'</tr>';}).join('')+
      '</tbody></table></div><p class="hf-cq-sub">The outlined cell is each account\'s first unfinished step. Greyed rows are pre-Production: their values are activity for context, marked N/A, never a verdict. 0 means not read.</p></div>';
  }
  function cqFunnelOne(d){
    const a=d&&FPD.account!=='all'?d.accounts.find(x=>x.profile_id===FPD.account):null;
    const head='<h3>'+cqIc('funnel')+'Funnel<span class="hf-cq-r">'+esc(d?d.period.label:'')+'</span></h3>';
    if(!d)return '<div class="hf-cq-card hf-cq-c5" aria-label="Funnel">'+head+'<p class="hf-cq-empty" role="status">'+esc(FPD.errors[fpKey()]||'Reading the funnel…')+'</p></div>';
    if(!a)return '<div class="hf-cq-card hf-cq-c5" aria-label="Funnel">'+head+'<p class="hf-cq-empty">This account is no longer active. Select another account.</p></div>';
    return '<div class="hf-cq-card hf-cq-c5" aria-label="Funnel">'+head+cqShape(a,cqTop(d),'v')+cqMacs(a)+cqLegend+'</div>';
  }
  function cqGreyBar(c){const ok=Number.isFinite(c.value)&&Number.isFinite(c.target)&&c.target>0,fill=ok?Math.max(0,Math.min(100,c.value/(c.target*1.6)*100)):0;
    return '<span class="hf-fp-kpi-bar is-preview" role="img" aria-label="'+esc(c.label+': '+(c.value==null?'0, unscored':fpCheckValue({...c,status:'directional'}))+'; not applicable before Production')+'"><i style="width:'+fill.toFixed(1)+'%"></i><b style="left:62.5%"></b></span>';}
  function cqKpis(d){
    const raw=d?(FPD.account==='all'?d.total:d.accounts.find(a=>a.profile_id===FPD.account)):null,b=cqView(raw),checks=(b&&b.checks)||[],pre=!!(b&&b.isPreview);
    const head='<h3>'+cqIc('target')+'KPI path<span class="hf-cq-r">Macros 6–10</span></h3>';
    if(!b||!checks.length)return '<div class="hf-cq-card hf-cq-c12" aria-label="KPI path">'+head+'<p class="hf-cq-empty">'+(d?'KPI verdicts start after an account enters Production.':'Reading…')+'</p></div>';
    return '<div class="hf-cq-card hf-cq-c12'+(pre?' is-preview':'')+'" aria-label="KPI path">'+head+(pre?'<p class="hf-cq-disc">Not applicable: this account is not in Production. Values are its activity for context only; nothing here is counted or scored.</p>':b.applicable?'':'<p class="hf-cq-sub">Not applicable until an account enters Production.</p>')+
      '<div class="hf-cq-kpis">'+checks.map(c=>'<div class="hf-cq-kpi hf-fp-'+esc(c.status)+'"><span class="hf-cq-av" aria-hidden="true">'+esc(String(c.macro))+'</span><span class="hf-cq-n">'+esc(c.label)+'<small>'+esc(fpTarget(c))+' · '+esc(pre?'Not applicable':fpStatus(c.status))+'</small></span>'+(pre?cqGreyBar(c):fpKpiBar(c))+'<b>'+(c.status==='by_account'?esc(fpCheckValue(c)):cqCheckVal(c))+'</b></div>').join('')+'</div>'+
      '<p class="hf-cq-sub">The tick marks the target. Teal = within, coral = below, blue = sample pending, dashed = not read (0) or not applicable, grey = pre-Production context.</p></div>';
  }
  function cqClusters(gs,span=6){
    const ph=(S&&S.production_health)||{},by=Object.fromEntries(gs.map(g=>[g.key,g])),accts=(ph.accounts||[]).filter(a=>a.groups.some(k=>by[k]));
    const n=s=>gs.filter(g=>g.status===s).length,seg=['within','below','waiting','unscored','not_configured'].map(s=>[s,n(s)]).filter(([,c])=>c);
    const head='<h3>'+cqIc('grid')+'Production clusters<span class="hf-cq-r">up to 3 per account</span></h3>';
    if(!accts.length)return '<div class="hf-cq-card hf-cq-c'+span+'" aria-label="Production clusters">'+head+'<p class="hf-cq-empty">No Production cluster yet.</p></div>';
    const kp=g=>{const x=phNow(g),att=phAttention(g,((ph.policy||{}).active||{}).attention);return [att==null?'× —':'×'+(+att).toFixed(2),x.usrU?'USR not read':num(x.usr)==null?'USR —':'USR '+fmt(x.usr)+'%',x.pvrU?'PVR not read':num(x.pvr)==null?'PVR —':'PVR '+fmt(x.pvr)+'%'].join(' · ');};
    return '<div class="hf-cq-card hf-cq-c'+span+'" aria-label="Production clusters">'+head+
      '<div class="hf-cq-strip" role="img" aria-label="'+esc(seg.map(([s,c])=>c+' '+CQ_WORD[s].toLowerCase()).join(', '))+'">'+seg.map(([s,c])=>'<i class="'+s+'" style="flex-grow:'+c+'"></i>').join('')+'</div>'+
      '<p class="hf-cq-legend">'+seg.map(([s,c])=>'<span><i class="'+s+'"></i>'+c+' '+CQ_WORD[s].toLowerCase()+'</span>').join('')+'</p>'+
      accts.map(a=>{const slots=a.groups.map(k=>by[k]).filter(Boolean).map(g=>'<button type="button" class="hf-cq-slot '+esc(g.status)+'" onclick="hfViews.openProduction(\''+esc(g.key)+'\')" aria-label="Open '+esc(g.cluster+' × '+g.format+', '+g.status_label)+'"><b>'+esc(g.cluster)+'</b><span>'+esc(g.format)+'</span><span>'+esc(CQ_WORD[g.status]||g.status_label)+'</span><span>'+esc(kp(g))+'</span></button>');
        (a.challenger_tests||[]).forEach(t=>slots.push('<button type="button" class="hf-cq-slot challenger" onclick="hfViews.openTest(\''+esc(t)+'\')"><b>Challenger</b><span>'+esc(t)+'</span><span>Tests board</span></button>'));
        while(slots.length<(a.slot_limit||3))slots.push('<span class="hf-cq-slot empty">Open slot</span>');
        return '<div class="hf-cq-acct"><div class="hf-cq-acct-top">'+esc(a.handle)+'<span>'+fmt(a.slots_used)+' of '+fmt(a.slot_limit)+' slots</span></div><div class="hf-cq-slots">'+slots.join('')+'</div></div>';}).join('')+'</div>';
  }
  function cqActions(gs,span=6){
    const rows=gs.filter(g=>g.next_action||g.status==='below'||g.status==='unscored').map(g=>['hf-cq-'+g.status,(g.review?'Review ':'')+g.handle+' · '+g.cluster,g.next_action||g.why||'',g.review?'task':CQ_WORD[g.status]||'']);
    const q=gs.reduce((a,g)=>[a[0]+((g.queue||{}).scheduled||0),a[1]+((g.queue||{}).produced_unpublished||0)],[0,0]);
    if(gs.length)rows.push(['hf-cq-within','Ready queue: '+fmt(q[0])+' scheduled · '+fmt(q[1])+' produced',gs.map(g=>g.cluster).join(' · '),'queue']);
    const mat=gs.map(g=>(g.next_window||{}).next_matures_at).filter(Boolean).sort()[0];
    if(mat)rows.push(['hf-cq-waiting','Next Reel matures '+tstamp(mat),'Its numbers join the next review window','read']);
    return '<div class="hf-cq-card hf-cq-c'+span+'" aria-label="Next actions"><h3>'+cqIc('list')+'Next actions<span class="hf-cq-r">read-only</span></h3>'+
      (rows.length?rows.map(([c,t,s2,w])=>'<div class="hf-cq-q"><span class="hf-cq-tag '+c+'" aria-hidden="true"></span><span>'+esc(t)+'<small>'+esc(s2)+'</small></span><span class="hf-cq-when">'+esc(w)+'</span></div>').join(''):'<p class="hf-cq-empty">Nothing waiting on you.</p>')+'</div>';
  }
  function cqHead(gs){
    const ph=(S&&S.production_health)||{},sm=ph.summary||{},d=FPD.data[fpKey()],accts=new Set(gs.map(g=>g.profile_id)).size;
    const chips=[sm.below?'<span class="hf-cq-chip bad">'+sm.below+' below target</span>':'',sm.unscored?'<span class="hf-cq-chip na">'+sm.unscored+' not read</span>':'',sm.waiting?'<span class="hf-cq-chip wait">'+sm.waiting+' maturing</span>':'',ph.tasks&&ph.tasks.length?'<span class="hf-cq-chip bad">'+ph.tasks.length+' to review</span>':''].join('');
    return '<header class="hf-cq-hd"><div><h2>Production <small>'+esc(d?d.period.label+(d.period.from?' · '+d.period.from+' – '+d.period.to:' · through '+d.period.to):'')+'</small></h2>'+
      '<div class="hf-cq-meta"><span class="hf-cq-dot'+(gs.length?'':' off')+'" aria-hidden="true"></span>'+fmt(accts)+' account'+(accts===1?'':'s')+' in Production · '+fmt(gs.length)+' cluster'+(gs.length===1?'':'s')+chips+'<span>· evidence '+esc(tstamp(ph.evidence&&ph.evidence.provider_last_observed_at))+'</span>'+((ph.policy||{}).configured?'<span>· policy '+esc(ph.policy.active.version)+'</span>':'<span class="hf-cq-chip na">Policy not configured</span>')+'</div></div>'+
      '<div class="hf-cq-ctrls"><div class="hf-cq-seg" role="group" aria-label="Period">'+[['7','7 days'],['30','30 days'],['all','All time'],['custom','Custom']].map(([k,l])=>'<button type="button" aria-pressed="'+(FPD.period===k)+'" onclick="hfViews.funnelPeriod(\''+k+'\')">'+l+'</button>').join('')+'</div>'+
      (d?'<select data-fp-account aria-label="Account" onchange="hfViews.funnelAccount(this.value)"><option value="all">All accounts</option>'+d.accounts.map(a=>'<option value="'+esc(a.profile_id)+'"'+(a.profile_id===FPD.account?' selected':'')+'>'+esc(a.handle)+' · '+esc(a.stage.label)+'</option>').join('')+'</select>':'')+'</div></header>'+
      (FPD.period==='custom'?'<form class="hf-fp-range hf-cq-range" onsubmit="event.preventDefault();hfViews.funnelCustom(this)"><label>From<input type="date" name="from" value="'+esc(FPD.from)+'" max="'+fpDay(0)+'" required></label><label>To<input type="date" name="to" value="'+esc(FPD.to)+'" max="'+fpDay(0)+'" required></label><button class="btn small" type="submit">Show</button><span class="hf-fp-err" role="alert"></span></form>':'');
  }
  function drawConquer(){
    const host=$('#hf-cq-body');if(!host||!S)return;
    const ph=S.production_health;
    if(ph&&ph.error){host.innerHTML='<p class="hf-cq-empty" role="alert">Production health is unavailable: '+esc(ph.error)+'</p>';return;}
    const gs=cqGroups(),d=FPD.data[fpKey()];
    const head=$('#hf-cq-head');if(head)head.innerHTML=cqHead(gs);
    host.innerHTML='<div class="hf-cq-grid">'+cqHero(gs)+cqStats(d)+(FPD.account==='all'
      ?cqChart(gs,8)+cqActions(gs,4)+(d?cqFunnelRows(d)+cqMatrix(d):cqFunnel(d))+cqClusters(gs,12)
      :cqChart(gs,7)+cqFunnelOne(d)+cqClusters(gs,6)+cqActions(gs,6)+cqKpis(d))+'</div>';
  }
  function conquerBento(){
    if(!FPD.from){FPD.from=fpDay(13);FPD.to=fpDay(0);}
    return '<div class="hf-cq" aria-label="Production and funnel" data-fp-widget="today"><div id="hf-cq-head"></div><div id="hf-cq-body"></div>'+
      '<details class="hf-cq-more"><summary>Full evidence · accounts, stages and every KPI check</summary><div data-fp-body></div></details></div>';
  }
  function productionHealth(){
    const ph=S.production_health;if(!ph)return '';
    if(ph.error)return `<div class="hf-card" aria-label="Production health"><div class="hf-card-head"><h3>Production health</h3></div><p class="hf-empty" role="alert">Unavailable: ${esc(ph.error)}</p></div>`;
    const pol=ph.policy||{},gs=ph.groups||[];
    const attP=((pol.active||{}).attention)||{},attT=attP.rule==='window_median_ratio'?num(attP.min_ratio):null;
    const row=g=>{const n=phNow(g),b=g.baseline||{},q=g.queue||{},c=g.counts||{},lf=phLift(g),att=phAttention(g,attP);
      return `<div class="hf-clock hf-srow hf-ph-row"><button class="hf-clock-open" onclick="hfViews.openProduction('${esc(g.key)}')" aria-label="Open Production Reels for ${esc(g.handle)}, ${esc(g.cluster)} × ${esc(g.format)}"></button>
        <span class="hf-clock-acct"><b>${esc(g.cluster)}</b><small>${esc(g.format)}</small></span>
        <span class="hf-clock-m"><small>Mature Reels</small><b>${fmt(c.mature)} in · ${fmt(c.awaiting_readings)} awaiting readings</b><em class="hf-srow-note">${esc(phTotals(g))}</em><em class="hf-srow-note">${fmt(c.waiting)} maturing${c.excluded?` · ${fmt(c.excluded)} kept separate`:''}</em></span>
        <span class="hf-clock-m"><small>Views per Reel: baseline → now</small><b>${lf.main}</b><em class="hf-srow-note">${lf.note}</em></span>
        <span class="hf-clock-m hf-ph-kpis">${phBar('Attention',att,attT,false,(g.baseline||{}).configured?(num(att)==null?'—':'×'+(+att).toFixed(2)):'No baseline')}${phBar('USR',n.usr,g.targets.usr,n.usrU,n.usrU?'Unscored':num(n.usr)==null?'—':fmt(n.usr)+'%')}${phBar('PVR',n.pvr,g.targets.pvr,n.pvrU,n.pvrU?'Unscored':num(n.pvr)==null?'—':fmt(n.pvr)+'%')}</span>
        <span class="hf-clock-m"><small>Ready in queue</small><b>${fmt(q.scheduled)} scheduled · ${fmt(q.produced_unpublished)} produced</b><em class="hf-srow-note">Evidence ${esc(tstamp(g.evidence.provider_last_observed_at))}</em></span>
        <span class="hf-clock-s">${chip(PH_TONE[g.status],g.status_label)}<small class="hf-srow-next">${esc(g.next_action||g.why||'')}</small></span></div>`;};
    // Grouped by account (up to 3 Production clusters each); every cluster keeps its own row, KPIs and verdict.
    const byKey=Object.fromEntries(gs.map(g=>[g.key,g]));
    const rows=(ph.accounts||[]).map(a=>`<div class="hf-ph-acct"><div class="hf-ph-acct-head"><b>${esc(a.handle)}</b><span>${fmt(a.production_clusters)} Production cluster${a.production_clusters===1?'':'s'} · ${fmt(a.slots_used)} of ${fmt(a.slot_limit)} cluster slots${a.challenger_tests&&a.challenger_tests.length?` (incl. ${a.challenger_tests.length} challenger test${a.challenger_tests.length===1?'':'s'})`:''}</span></div>
      ${a.groups.map(k=>byKey[k]).filter(Boolean).map(row).join('')}</div>`).join('');
    const open=(ph.open_decisions||[]);
    return `<div class="hf-card" aria-label="Production health"><div class="hf-card-head"><div><h3>Production health</h3><p>Ongoing Production per account × Cluster × Format, at the same declared age as its frozen baseline. Tests stay on the Tests board.</p></div>
        <span class="hf-tp-btns">${pol.configured?`<span class="hf-who codex" style="white-space:nowrap" title="Approved ${esc(String(pol.active.approved_at||'').slice(0,10))} by ${esc(pol.active.approved_by)}">Policy ${esc(pol.active.version)}</span>`:chip('SETUP','Policy not configured')}</span></div>
      <p class="hf-note">Provider evidence last observed ${esc(tstamp(ph.evidence?.provider_last_observed_at))} · page loaded ${esc(tstamp(S.generated_at))}. Organic US and profile visits are your Insights readings.</p>
      ${rows?`${phStrip(gs)}<div class="hf-clocks">${rows}</div>`:'<div class="hf-empty">No eligible Production yet. It starts with a Stage A PASS and its protected Production record.</div>'}
      ${open.length?`<details class="hf-ph-open"><summary>${open.length} policy decisions needed before any verdict or review</summary><ul>${open.map(d=>`<li><b>${esc(d.question)}</b><small>${esc(d.reference)}</small></li>`).join('')}</ul></details>`:''}</div>`;
  }
  function openProduction(key){
    const g=((S&&S.production_health||{}).groups||[]).find(x=>x.key===key);if(!g){say('That Production group is no longer in the record','err');return;}
    let d=$('#hf-prod');if(!d){d=document.createElement('dialog');d.id='hf-prod';d.className='hf-dlg wide';d.setAttribute('aria-labelledby','hf-prod-title');document.body.append(d);}
    const b=g.baseline||{},hrs=v=>num(v)==null?'<i class="hf-na">unknown</i>':fmt(v)+' h';
    const STATE={mature:'Mature',waiting:'Maturing',planned:'Scheduled',excluded:'Kept separate'};
    const reel=r=>`<tr class="${esc(r.state)}"><th scope="row">${r.reel_url?`<a href="${esc(r.reel_url)}" target="_blank" rel="noopener">#${esc(r.n)} ↗</a>`:`#${esc(r.n)}`}<small>${esc(r.test_id)}</small></th>
      <td>${esc(r.handle)}<small>${esc(r.profile_id)} · EC ${esc(r.ec_id||'—')} · RV ${esc(r.rv_id||'—')}</small></td>
      <td>${esc(tstamp(r.published_at))}</td><td>${esc(tstamp(r.observed_at))}<small>${hrs(r.observation_age_hours)}${r.observation_source?' · '+esc(r.observation_source):''}${r.provider_observed_at&&r.observation_source!=='Zernio lastUpdated'?' · Zernio '+esc(tstamp(r.provider_observed_at)):''}</small></td>
      <td>${nv(r.views)}<small>${ratio(r.views_vs_baseline)}</small></td><td>${nv(r.reach)}<small>${ratio(r.reach_vs_baseline)}</small></td>
      <td>${pctv(r.us_pct)}</td><td>${nv(r.profile_visits)}</td>
      <td>${esc(STATE[r.state]||r.state)}${r.excluded?`<small>${esc(r.excluded)}</small>`:''}${r.state==='waiting'?`<small>matures ${esc(tstamp(r.matures_at))}</small>`:''}${r.comparable_age===false?'<small>not at the declared age</small>':''}${(r.missing||[]).length?`<small class="hf-ph-miss">Missing: ${esc(r.missing.join(', '))}</small>`:''}</td></tr>`;
    const kv=(k,unit)=>{const x=k||{};return `<td>${x.value==null?`<i class="hf-na">${esc(x.verdict==='unscored'?'UNSCORED':'—')}</i>`:fmt(x.value)+unit}${x.denominator?`<small>${fmt(x.numerator)} ÷ ${fmt(x.denominator)}</small>`:''}${x.verdict?`<small>${esc(words(x.verdict))}</small>`:''}</td>`;};
    const wins=(g.windows||[]).map(w=>{const a=w.kpis.attention||{};return `<tr><th scope="row">Window ${w.index}<small>${esc(tstamp(w.from))} – ${esc(tstamp(w.to))}</small></th>${kv(w.kpis.usr,'%')}${kv(w.kpis.pvr,'%')}
      <td>${ratio(a.views_ratio)} · ${ratio(a.reach_ratio)}<small>${esc(words(a.verdict))}${a.why?' · '+esc(a.why):''}</small></td><td>${chip(PH_TONE[w.status],words(w.status))}</td></tr>`;}).join('');
    d.innerHTML=`<form method="dialog"><div class="hf-dlg-head"><div><h2 id="hf-prod-title">${esc(g.handle)} · ${esc(g.cluster)} × ${esc(g.format)}</h2><p>${esc(g.status_label)} — ${esc(g.why||'')}</p></div><button class="hf-dlg-x" value="cancel" aria-label="Close">×</button></div>
      <div class="hf-dlg-body">
        <dl class="hf-dl two"><div><dt>Baseline</dt><dd>${b.configured?`${esc(b.version)}<small>${esc(b.source||'')} · views median ${fmt(b.views_median)} · reach median ${fmt(b.reach_median)} · ${fmt(b.reels)} Reels at ${hrs(b.observation_age_hours)}${b.observation_times_recorded?'':' · per-Reel observation times not recorded in the frozen baseline'}</small>`:`<i class="hf-na">Not configured</i><small>${esc((b.problems||[]).join('; '))}</small>`}</dd></div>
          <div><dt>Targets · policy</dt><dd>USR ≥${fmt(g.targets.usr)}% · PVR ≥${fmt(g.targets.pvr)}%<small>${esc(g.targets.source)} · policy ${esc(g.policy_version||'not configured')}</small></dd></div>
          <div><dt>Lift</dt><dd>${phLift(g).main}<small>${phLift(g).note}${g.lift?.baseline_basis?` · baseline = ${esc(g.lift.baseline_basis)}`:''}</small></dd></div>
          <div><dt>To date</dt><dd>${esc(phTotals(g))}<small>${fmt((g.totals||{}).published)} published Production Reels · reach ${fmt((g.totals||{}).reach)}</small></dd></div>
          <div><dt>Production records</dt><dd>${esc(g.production_test_ids.join(', ')||'none')}<small>from ${esc(g.source_test_ids.join(', ')||'—')}</small></dd></div>
          <div><dt>Kept separate</dt><dd>${g.experimental_tests.length?esc(g.experimental_tests.join(', ')):'No experimental tests'}<small>Tests board · ${fmt(g.counts.excluded)} non-comparable or removed Reels</small></dd></div></dl>
        ${(g.problems||[]).map(x=>`<p class="hf-note" role="alert">${svg('alert')} ${esc(x)}</p>`).join('')}
        ${wins?`<div class="hf-ph-wrap"><table class="hf-ph-table" aria-label="Review windows"><thead><tr><th scope="col">Review window</th><th scope="col">USR</th><th scope="col">PVR</th><th scope="col">Views · Reach vs baseline</th><th scope="col">Status</th></tr></thead><tbody>${wins}</tbody></table></div>`:''}
        <div class="hf-ph-wrap"><table class="hf-ph-table" aria-label="Production Reels"><thead><tr><th scope="col">Reel</th><th scope="col">Account · EC · RV</th><th scope="col">Published</th><th scope="col">Observed</th><th scope="col">Views</th><th scope="col">Reach</th><th scope="col">Organic US</th><th scope="col">Profile visits</th><th scope="col">State</th></tr></thead>
          <tbody>${(g.reels||[]).map(reel).join('')||'<tr><td colspan="9" class="hf-empty">No Reels assigned to this Production record yet.</td></tr>'}</tbody></table></div>
      </div><div class="hf-dlg-foot"><span>Read-only. Nothing here publishes, spends, polls Zernio or changes an account.</span><span class="hf-tp-btns">${g.production_test_ids.length?codexBtn({test:g.production_test_ids.slice(-1)[0]},'Copy for Codex'):''}<button class="btn small ghost" value="cancel">Close</button></span></div></form>`;
    d.showModal();
  }

  /* Accounts by stage (owner 2026-10-14): each account moves on its own; the business Macro follows the qualified ones. */
  /* v231 (Vincent 2026-10-29 07:11 ICT "These other widget r not in sync"): stages from core/account_stage.py. The first number
     is all-time qualified = no role yet + Stage A + Production; replaced (archived) accounts leave every column. */
  const COLS=[['qualifying','Qualifying (test running)'],['ready','Ready, no test yet'],['qualified','Qualified, no role yet'],['stage_a','Stage A'],['production','Production'],['failed','Failed (not replaced yet)']];
  function acctStrip(){
    const rows=S.account_progress||[];if(!rows.length)return '';
    const A=S.account_stage||{},sm=A.summary||{},pt=(A.tiles||[]).find(t=>t.key==='production')||{};
    const columns=S.owner_workflow_corrections&&rows.some(r=>r.column==='review')?[...COLS,['review','Needs account decision']]:COLS;
    const head=sm.qualified_ever!=null?`Qualified (all-time) <b>${fmt(sm.qualified_ever)}</b> of ${fmt(sm.target||S.qualified_needed||3)} = ${fmt(sm.qualified_no_role||0)} no role yet + ${fmt(sm.stage_a||0)} Stage A + ${fmt(sm.production||0)} Production${pt.note?` · Production: ${esc(pt.note)}`:''}${A.as_of_ict?` · as of ${esc(A.as_of_ict)}`:''}`
      :`${fmt(S.qualified_count||0)} of ${fmt(S.qualified_needed||3)} qualified`;
    return `<div class="hf-acct-strip" role="region" aria-label="Accounts by stage"><div class="hf-acct-strip-head"><b>Accounts by stage</b><small>${head}</small></div>
      <div class="hf-acct-cols has-review" style="grid-template-columns:repeat(auto-fit,minmax(150px,1fr))">${columns.map(([k,l])=>{const items=rows.filter(r=>r.column===k);
        return `<div class="hf-acct-col ${k}"><small>${l} <b>${items.length}</b></small>${items.map(r=>`<button type="button" class="hf-acct-pill" ${r.test_id?`onclick="hfViews.openTest('${esc(r.test_id)}')"`:'disabled'} title="${esc(r.label)} · ${esc(r.next)}">${esc(r.handle)}${r.via==='owner_override'?' <small>(override)</small>':''}</button>`).join('')||'<span class="hf-na">—</span>'}</div>`;}).join('')}</div></div>`;
  }

  /* Bridge links: each account and its bio page (owner 2026-10-14: "assign accounts to which profiles; when we create a bio
     and publish it, it checks off the task"). Pages and their account are edited in the bridge editor below (hf-bridge.js);
     a published, enabled page clears the account's "Set up the bio link page" task (core/funnels.py account mappings). */
  function bridgeAccounts(){
    const sec=$('#s-bridge');if(!sec||!S||!S.accounts)return;
    let box=$('#hf-bridge-accts');if(!box){box=document.createElement('div');box.id='hf-bridge-accts';box.className='hf-card hf-bridge-accts';$('#hfBridge')?.before(box);}
    const rows=S.accounts.map(a=>{const pg=(a.bridge_pages||[])[0],live=pg&&pg.live;
      const st=pg?(live?`${chip('PASS','Live')}<small>${esc(pg.addresses.join(', '))}</small>`:`${chip('WAIT','Published')}<small>No public address yet: add a domain route</small>`):`${chip('UNSCORED','No page')}<small>${a.bio_link_required===false?'Bio setup is deferred until qualification PASS, Stage A and Tester role':'Its "Set up the bio link page" task stays open until one is published'}</small>`;
      return `<tr><th scope="row">${esc(a.handle)}</th><td>${pg?esc(pg.name):'<i class="hf-na">—</i>'}</td><td class="hf-ba-st">${st}</td>
        <td class="num"><button class="btn small${pg?' ghost':''}" type="button" onclick="hfViews.openBridge('${esc(a.id)}')">${pg?'Open page':'Create page'}</button></td></tr>`;}).join('');
    box.innerHTML=`<div class="hf-card-head"><div><h3>Accounts and their bio pages</h3><p>Each Instagram account links to one bridge page. Pick the account on the page (Profile → Marketing account); publishing it ticks off that account's task on Today.</p></div></div>
      <div class="hf-pr-table"><table><thead><tr><th scope="col">Account</th><th scope="col">Bridge page</th><th scope="col">Status</th><th scope="col"></th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  /* ── ICP × Position: when to change them (owner 2026-10-14: "when do we iterate ICP or POS? we need a section for
     that"). Rules from 20K - NEW (Macro 2 "When to iterate" + Operator Steps 7-8), state from core/operating_state.py
     parent_review; drafts/freeze via /api/business-state (core/business_state.py). Keep the pair unless a review's own
     evidence is complete; a new version is drafted, written on Positioning & ICP, then frozen by the owner. ── */
  const PV_LABEL={POS:'New Position',ICP:'New ICP',BOTH:'New Position and ICP'};
  const LAYER_CHIP={too_early:['UNSCORED','Too early'],working:['PASS','Working'],watch:['WAIT','Watch'],review:['SETUP','Change allowed']};
  const AGAINST={account:'Account',test:'Test (repair)',position:'Position',icp:'ICP',business:'Business only'};
  function parentCard(){
    const r=S.parent_review;if(!r)return '';
    const pr=r.pair||{},u=r.unlocked||{},draft=(r.drafts||[])[0],rules=r.rules||{};
    const nextId=(id,pre)=>{const m=String(id||'').match(/-(\d+)$/);return `${pre}-${String(m?+m[1]+1:2).padStart(2,'0')}`;};
    const to={POS:`${nextId(pr.position,'POS')} × ${pr.icp||'ICP-01'}`,ICP:`${pr.position||'POS-01'} × ${nextId(pr.icp,'ICP')}`,BOTH:`${nextId(pr.position,'POS')} × ${nextId(pr.icp,'ICP')}`};
    const layer=(name,id,L)=>{const [c,l]=LAYER_CHIP[(L||{}).status]||LAYER_CHIP.too_early;
      const line=((r.lines||{})[name==='Position'?'position':'icp'])||'';
      return `<div class="hf-pr-layer ${esc((L||{}).status||'')}"><div class="hf-pr-th"><span><small>${name}</small><b>${esc(id||'Not locked')}</b>${line?`<em class="hf-lock-line">${esc(line)}</em>`:''}</span>${chip(c,l)}</div><p>${esc((L||{}).note||'')}</p></div>`;};
    const reqs=(r.requirements||[]).map(q=>`<li class="hf-pr-req${q.ready?' ready':''}"><div class="hf-pr-th"><b>${esc(q.title)}</b><span class="hf-pr-count"><b>${fmt(q.progress)}</b> of ${fmt(q.needed)} ${esc(q.unit)}</span></div>
        ${bar(q.progress,q.needed)}<p>${esc(q.need)}</p>
        ${(q.ladder||[]).length?`<ul class="hf-pr-ladder">${q.ladder.map(c=>`<li><b>${esc(c.cluster)}</b><span>${esc(c.step)}</span><small>${esc(c.tests.join(', '))}</small></li>`).join('')}</ul>`:''}</li>`).join('');
    const sig=(r.signals||[]).map(x=>`<tr><th scope="row">${esc(x.label)}<small>${esc(x.note)}</small></th><td><span class="hf-pr-against ${esc(x.counts_against)}">${esc(AGAINST[x.counts_against]||x.counts_against)}</span></td>
        <td class="num">${fmt(x.passes)}</td><td class="num${x.fails?' bad':''}">${fmt(x.fails)}</td><td class="num">${x.latest==null?'<i class="hf-na">—</i>':fmt(x.latest)}</td></tr>`).join('');
    const act=draft?`<div class="hf-pr-draft" role="status"><div><span class="hf-eyebrow">Preparing a new version${draft.override?' · started as an exception':''}</span>
          <b>${esc(draft.to.position)} × ${esc(draft.to.icp)}</b><span>${esc(draft.reason)}</span>
          <small>Write the new ${draft.kind==='BOTH'?'Position and ICP cards':draft.kind==='POS'?'Position card':'ICP card'} on Market → Positioning &amp; ICP, then freeze it. Until then every test keeps ${esc(draft.from.position)} × ${esc(draft.from.icp)}.</small></div>
        <div class="hf-tp-btns"><button class="btn small" type="button" onclick="hfViews.freezeParent('${esc(draft.id)}')">Freeze and make active</button><button class="btn small ghost" type="button" onclick="tab('positioning')">Creator research</button><button class="btn small ghost" type="button" onclick="hfViews.cancelParent('${esc(draft.id)}')">Cancel</button></div></div>`
      :`<div class="hf-pr-act">${['POS','ICP','BOTH'].map(k=>`<button class="btn small${u[k]?'':' ghost'}" type="button"${u[k]?'':' disabled'} onclick="hfViews.startParent('${k}',false)" title="${u[k]?'':'Locked until its requirement is met · '}${esc(to[k])}">${PV_LABEL[k]} <small>${esc(to[k])}</small></button>`).join('')}
        <span class="hf-pr-links"><button class="hf-link subtle" type="button" onclick="hfViews.refineICP()">Log an ${esc(pr.icp||'ICP')} refinement</button><button class="hf-link subtle" type="button" onclick="hfViews.startParent(null,true)">Start a new version anyway</button></span></div>`;
    const hist=[...(r.history||[]).map(h=>`<li><time>${dshort(h.frozen_at)}</time><span><b>${esc(h.from.position)} × ${esc(h.from.icp)} → ${esc(h.to.position)} × ${esc(h.to.icp)}</b><small>${esc(h.reason)}</small></span></li>`),
      ...(r.refinements||[]).map(x=>`<li><time>${dshort(x.at)}</time><span><b>${esc(x.icp||'ICP')} refined</b><small>${esc(x.note)}</small></span></li>`)].join('');
    return `<div class="hf-card hf-parent" role="region" aria-label="ICP and Position: when to change them">
      <div class="hf-card-head"><div><h3>ICP × Position: when to change them</h3><p>${esc(r.headline)}. ${esc(r.why)}</p></div>${chip(r.verdict==='REVIEW'?'SETUP':'PASS',r.verdict==='REVIEW'?'Change allowed':'Keep the pair')}</div>
      <div class="hf-pr-layers">${layer('Position',pr.position,r.position)}${layer('ICP',pr.icp,r.icp)}<div class="hf-pr-layer"><div class="hf-pr-th"><span><small>Brand Core</small><b>${esc(pr.brand_core||'Not locked')}</b></span></div><p>Changes only with a linked new ICP/Position version, or for structural traits, voice or world.</p></div></div>
      <div class="hf-pr-cols">
        <div><h4>What it takes to change them</h4><ol class="hf-pr-list">${reqs}</ol></div>
        <div><h4>Signals so far</h4><div class="hf-pr-table"><table><thead><tr><th scope="col">KPI</th><th scope="col">Can count against</th><th scope="col" class="num">Passed</th><th scope="col" class="num">Failed</th><th scope="col" class="num">Latest</th></tr></thead><tbody>${sig}</tbody></table></div></div>
      </div>
      ${act}
      <details class="hf-rules hf-pr-rules"><summary>When to iterate (playbook)</summary><div><ol><li>${esc(rules.keep||'')}</li><li>${esc(rules.refine||'')}</li>${(rules.versions||[]).map(v=>`<li>${esc(v)}</li>`).join('')}</ol></div></details>
      ${hist?`<ul class="hf-reads hf-pr-hist">${hist}</ul>`:''}
    </div>`;
  }
  function parentSummary(){
    const r=S.parent_review;if(!r)return '';
    const pr=r.pair||{},draft=(r.drafts||[])[0],req=Object.fromEntries((r.requirements||[]).map(q=>[q.layer,q]));
    const ln=r.lines||{};
    const row=(name,id,L,q,line)=>{const [c,l]=LAYER_CHIP[(L||{}).status]||LAYER_CHIP.too_early;
      return `<div class="hf-pm-row"><span class="hf-pm-id"><small>${name}</small><b>${esc(id||'Not locked')}</b>${line?`<em>${esc(line)}</em>`:''}</span>${chip(c,l)}
        ${q?`<span class="hf-pm-prog"><small>${name} change needs ${fmt(q.needed)} ${esc(q.unit)}</small><b>${fmt(q.progress)} of ${fmt(q.needed)} so far</b>${bar(q.progress,q.needed)}</span>`:''}</div>`;};
    return `<div class="hf-card hf-parent-mini" role="region" aria-label="ICP and Position">
      <div class="hf-card-head"><div><h3>ICP × Position</h3><p>${esc(r.headline)}.</p></div><span class="hf-tp-btns">${chip(r.verdict==='REVIEW'?'SETUP':'PASS',r.verdict==='REVIEW'?'Change allowed':'Keep the pair')}<button class="btn small ghost" type="button" onclick="tab('icppos')">Open ICP &amp; Position</button></span></div>
      ${draft?`<p class="hf-pm-draft">${svg('setup',12)} Preparing <b>${esc(draft.to.position)} × ${esc(draft.to.icp)}</b>: freeze it on the ICP &amp; Position page.</p>`:''}
      <div class="hf-pm-rows">${row('Position',pr.position,r.position,req.position,ln.position)}${row('ICP',pr.icp,r.icp,req.icp,ln.icp)}</div>
      ${ln.brand_core?`<p class="hf-pm-bc"><small>Brand Core ${esc(pr.brand_core||'')}</small> ${esc(ln.brand_core)}${(ln.status||{}).brand_core&&(ln.status||{}).brand_core!=='locked'?' · <em>in progress</em>':''}</p>`:''}</div>`;
  }
  const ICP_ICON='<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/></svg>';
  function mountIcpPos(){
    if(!$('#s-icppos')){
      const sec=document.createElement('section');sec.className='icppos';sec.id='s-icppos';
      sec.innerHTML=`<div class="hf-head"><span class="hf-head-ic" style="--a:#c4b5fd;--b:#7c3aed">${ICP_ICON.replace('width="15" height="15"','width="20" height="20"')}</span><div class="hf-head-text"><h1>ICP &amp; Position</h1><p>The locked ICP and Position, when the playbook lets you change them, and their versions.</p></div><div class="hf-head-actions"><a class="btn small ghost" href="${esc(LINKS_SOP_M2)}" target="_blank" rel="noopener">Macro 2 SOP ↗</a></div></div><div id="hf-icppos"><div class="hf-card hf-empty">Loading…</div></div>`;
      const after=$('#s-market')||$$('section').pop();if(after)after.after(sec);
    }
    const nav=$('.hf-nav');if(!nav){setTimeout(mountIcpPos,300);return;}
    if(!$('.hf-nav .tab[data-tab="icppos"]')){
      const t=document.createElement('div');t.className='tab';t.dataset.tab='icppos';t.setAttribute('onclick',"tab('icppos')");
      t.innerHTML=`<span class="e">${ICP_ICON}</span>ICP &amp; Position`;
      const m=$('.hf-nav .tab[data-tab="market"]');if(m)m.after(t);else nav.append(t);
    }
  }
  const LINKS_SOP_M2='https://docs.google.com/document/d/1IGm4kj3z8eemHW3xLtJcmEHdnFenKp35eqhAgaTETCU/edit?tab=t.1lj4fitn2da6';
  /* ICP, Position and Brand Core cards (owner 2026-10-14: "put my ICP and Positioning V1 and the Brand Core in the
     dashboard; I can modify them, but add the framework first"). Framework = the playbook's Niche + Positioning SOP
     Step 16 (write and lock ICP-01 + POS-01), Step 17–18 (Brand Core + four lock checks), Steps 26–33 (new versions).
     Data and rules: core/parent_cards.py; actions via /api/business-state (card_save, pair_save, pair_lock, bc_checks, bc_lock). */
  const CARD_STATUS={locked:['PASS','Locked'],awaiting_lock:['WAIT','Awaiting your lock'],in_progress:['MATURING','In progress'],draft:['SETUP','Draft version']};
  const cardChip=c=>{const [k,l]=CARD_STATUS[(c||{}).status]||['UNSCORED','Not set'];return chip(k,l);};
  const empty=v=>v==null||v===''||(Array.isArray(v)&&!v.length);
  function fieldHtml(f,v){
    if(empty(v))return `<span class="hf-cd-todo">To fill</span>`;
    if(f.kind==='list')return `<ul class="hf-cd-list">${v.map(x=>`<li>${esc(x)}${/\(proposed/i.test(x)?' <em class="hf-cd-tag prop">proposed</em>':/\(observed/i.test(x)?' <em class="hf-cd-tag obs">observed</em>':''}</li>`).join('')}</ul>`;
    if(f.kind==='clusters')return `<div class="hf-pr-table"><table><thead><tr><th scope="col">ID</th><th scope="col">Cluster (Context × Core Tension)</th><th scope="col">Evidence</th><th scope="col">What repeats</th></tr></thead><tbody>${v.map(c=>`<tr><th scope="row">${esc(c.id)}</th><td><b>${esc(c.name)}</b><small>${esc(c.sources)}</small></td><td>${esc(c.evidence)}</td><td>${esc(c.repeats)}</td></tr>`).join('')}</tbody></table></div>`;
    return `<p>${esc(v)}</p>`;
  }
  function cardBlock(c,fields,opts){
    if(!c)return `<div class="hf-card hf-cd"><div class="hf-card-head"><h3>${esc(opts.label)}</h3></div><p class="hf-empty">Not in the dashboard yet.</p></div>`;
    const F=c.fields||{},rest=fields.filter(f=>f.key!=='sentence'),filled=rest.filter(f=>!empty(F[f.key])).length;
    const editBtn=c.status==='locked'?(c.kind==='ICP'?`<button class="btn small ghost" type="button" onclick="hfViews.editCard('${esc(c.id)}')">Refine</button>`
        :c.kind==='POS'?`<button class="btn small ghost" type="button" onclick="hfViews.startParent('POS',false)" title="A Position change is a new version">Start POS-02</button>`:'')
      :`<button class="btn small ghost" type="button" onclick="hfViews.editCard('${esc(c.id)}')">Edit</button>`;
    return `<div class="hf-card hf-cd ${esc(c.kind.toLowerCase())}" role="region" aria-label="${esc(c.id)}">
      <div class="hf-card-head"><div><span class="hf-eyebrow">${esc(opts.label)}</span><h3>${esc(c.id)} · ${esc(c.name||'')}</h3><p>${filled} of ${rest.length} sections filled${c.source?` · ${esc(c.source)}`:''}</p></div><span class="hf-tp-btns">${cardChip(c)}${editBtn}</span></div>
      ${F.sentence?`<blockquote class="hf-cd-sentence">${esc(F.sentence)}</blockquote>`:fields.some(f=>f.key==='sentence')?`<p class="hf-cd-todo">Sentence to write</p>`:''}
      ${opts.top||''}
      <dl class="hf-cd-fields">${rest.map(f=>`<div class="${f.kind==='clusters'||f.kind==='list'?'wide':''}"><dt title="${esc(f.hint)}">${esc(f.label)}${f.core&&c.status==='locked'&&c.kind==='ICP'?' <small>· ICP-02 to change</small>':''}</dt><dd>${fieldHtml(f,F[f.key])}</dd></div>`).join('')}</dl>
      ${opts.bottom||''}</div>`;
  }
  function cardsPage(){
    const r=S.parent_review||{},cd=r.cards;if(!cd)return '<div class="hf-card hf-empty">The ICP and Position cards could not be loaded.</div>';
    const fw=cd.framework||{},pair=cd.pair||{},icp=cd.icp,pos=cd.pos,bc=cd.bc;
    const pairLocked=pair.status==='locked'||(icp&&pos&&icp.status==='locked'&&pos.status==='locked');
    const head=`<div class="hf-card hf-cd-head"><div><span class="hf-eyebrow">Active pair</span><h2>${esc((icp||{}).id||'ICP')} × ${esc((pos||{}).id||'POS')} · ${esc((bc||{}).id||'Brand Core')}</h2>
        <p>${pairLocked?'ICP and Position are locked together.':'Your doc marks this pair “NOT LOCKED YET — awaiting your final approval”. Tests already use it.'} Competitor research justifies the test; owned USR, PVR, subscriptions, buyers and NET validate the pair.</p></div>
      <span class="hf-tp-btns">${pairLocked?chip('PASS','Pair locked'):`<button class="btn small" type="button" onclick="hfViews.lockPair('${esc((icp||{}).id)}','${esc((pos||{}).id)}')">Approve &amp; lock ${esc((icp||{}).id)} + ${esc((pos||{}).id)}</button>`}${cardChip(bc)}</span></div>`;
    const pairCard=`<div class="hf-card hf-cd pair" role="region" aria-label="Pair chain"><div class="hf-card-head"><div><span class="hf-eyebrow">Final pair check (Step 16)</span><h3>${esc((icp||{}).id)} → ${esc((pos||{}).id)} chain</h3></div><button class="btn small ghost" type="button" onclick="hfViews.editPair()">Edit</button></div>
      ${(pair.chain||[]).length?`<ol class="hf-cd-chain">${pair.chain.map(x=>`<li>${esc(x.replace(/^→\s*/,''))}</li>`).join('')}</ol>`:'<p class="hf-cd-todo">Chain to write</p>'}
      <dl class="hf-cd-fields"><div><dt>Relationship-role fit</dt><dd>${fieldHtml({},pair.role_fit)}</dd></div><div><dt>Weakest arrow</dt><dd>${fieldHtml({},pair.weakest_arrow)}</dd></div></dl>
      ${pair.challenger?`<details class="hf-rules"><summary>Runner-up (separate challenger)</summary><div><p>${esc(pair.challenger)}</p></div></details>`:''}</div>`;
    const checks=(fw.BC_CHECKS||[]).map(k=>`<label class="hf-check"><input type="checkbox"${((bc||{}).checks||{})[k.key]?' checked':''}${(bc||{}).status==='locked'?' disabled':''} onchange="hfViews.bcCheck('${esc(k.key)}',this)"><span><b>${esc(k.label)}</b> <small>${esc(k.hint)}</small></span></label>`).join('');
    const bcBottom=bc?`<div class="hf-cd-checks"><h4>Four lock checks (Step 18)</h4>${checks}
        ${bc.status==='locked'?'':`<div class="hf-tp-btns"><button class="btn small" type="button" onclick="hfViews.lockBC('${esc(bc.id)}')">Lock ${esc(bc.id)}</button><small class="hf-cd-note">Locks only with all ten sections filled and all four checks passed.</small></div>`}
        ${(bc.todo||[]).length?`<details class="hf-rules"><summary>BC-01 lock to-do (your doc)</summary><div><ol>${bc.todo.map(x=>`<li>${esc(x)}</li>`).join('')}</ol></div></details>`:''}</div>`:'';
    const drafts=(cd.drafts||[]).map(d=>cardBlock(d,fw[d.kind]||[],{label:`New version · from ${d.from||''}`})).join('');
    const log=(cd.log||[]).map(x=>`<li><time>${dshort(x.at)}</time><span><b>${esc(x.card)} · ${esc(words(x.status||''))}</b><small>${esc(x.note||(x.fields||[]).join(', '))}</small></span></li>`).join('');
    return `${head}${drafts}
      ${cardBlock(icp,fw.ICP||[],{label:'ICP (write first)'})}
      ${cardBlock(pos,fw.POS||[],{label:'Position (for this ICP)'})}
      ${pairCard}
      ${cardBlock(bc,fw.BC||[],{label:'Brand Core (how she behaves so viewers reach the Position)',bottom:bcBottom})}
      ${parentCard()}
      <details class="hf-card hf-rules hf-cd-fw"><summary>The framework these cards follow</summary><div><ol>${(fw.rules||[]).map(x=>`<li>${esc(x)}</li>`).join('')}</ol><a href="${esc(LINKS_SOP_M2)}" target="_blank" rel="noopener">Niche + Positioning SOP ↗</a></div></details>
      ${log?`<div class="hf-card"><div class="hf-card-head"><h3>Changes</h3></div><ul class="hf-reads">${log}</ul></div>`:''}`;
  }
  function cardDialog(c,fields,refine){
    return new Promise(done=>{
      let d=$('#hf-card-dlg');if(!d){d=document.createElement('dialog');d.id='hf-card-dlg';d.className='hf-dlg wide';d.setAttribute('aria-labelledby','hf-card-title');document.body.append(d);}
      const F=c.fields||{};
      const input=f=>{const v=F[f.key],off=refine&&f.core;
        if(f.kind==='clusters'){const rows=[...(v||[]),{}];return rows.map((x,i)=>`<div class="hf-cd-cl" data-i="${i}">${['id','name','evidence','sources','repeats'].map(k=>`<label>${k==='id'?'ID':words(k)}<input name="cl_${i}_${k}" value="${esc(x[k]||'')}"${off?' disabled':''}></label>`).join('')}</div>`).join('');}
        const val=f.kind==='list'?(v||[]).join('\n'):(v||'');
        return `<textarea name="${esc(f.key)}" rows="${f.kind==='list'?Math.max(3,(v||[]).length+1):f.key==='sentence'?4:2}"${off?' disabled':''}>${esc(val)}</textarea>`;};
      d.innerHTML=`<form method="dialog" class="hf-reason hf-cd-form" novalidate>
        <div class="hf-dlg-head"><div><h2 id="hf-card-title">${refine?'Refine':'Edit'} ${esc(c.id)}</h2><p>${refine?'Locked: you can sharpen language, context details, triggers or objections. A different Adult market, Core desire or role is ICP-02.':'Fields follow the framework. Lists: one item per line.'}</p></div><button class="hf-dlg-x" value="cancel" aria-label="Close">×</button></div>
        <div class="hf-dlg-body">
          <label class="hf-tp-note">Name<input name="__name" value="${esc(c.name||'')}" maxlength="120"${refine?' disabled':''}></label>
          ${fields.map(f=>`<div class="hf-cd-field"><label class="hf-tp-note"><span><b>${esc(f.label)}</b>${refine&&f.core?' <small>· needs ICP-02</small>':''}</span><small>${esc(f.hint)}</small></label>${input(f)}</div>`).join('')}
          ${refine?'<label class="hf-tp-note"><b>What owned evidence sharpened it?</b><textarea name="__note" rows="2" required></textarea></label>':''}
          <div class="hf-rf-err" role="alert" hidden></div></div>
        <div class="hf-dlg-foot"><span></span><span class="hf-tp-btns"><button class="btn small ghost" value="cancel">Cancel</button><button class="btn small" value="ok">Save</button></span></div></form>`;
      const f=$('form',d),err=$('.hf-rf-err',d);
      f.onsubmit=e=>{if((e.submitter||{}).value==='ok'&&refine&&!f.__note.value.trim()){e.preventDefault();err.textContent='Say what owned evidence sharpened it.';err.hidden=false;}};
      d.onclose=()=>{if(d.returnValue!=='ok')return done(null);
        const out={};for(const fl of fields){if(refine&&fl.core)continue;
          if(fl.kind==='clusters'){out[fl.key]=$$('.hf-cd-cl',f).map(row=>Object.fromEntries(['id','name','evidence','sources','repeats'].map(k=>[k,(row.querySelector(`[name="cl_${row.dataset.i}_${k}"]`)||{}).value||'']))).filter(x=>x.id||x.name);continue;}
          const el=f.elements[fl.key];if(!el)continue;out[fl.key]=fl.kind==='list'?el.value.split('\n').map(x=>x.trim()).filter(Boolean):el.value.trim();}
        done({fields:out,name:refine?null:f.__name.value.trim(),note:refine?f.__note.value.trim():''});};
      d.returnValue='';d.showModal();
    });
  }
  function renderIcpPos(){const host=$('#hf-icppos');if(!host||!S)return;host.innerHTML=S.parent_review?cardsPage():'<div class="hf-card hf-empty">Could not load.</div>';}

  function parentDialog(kind,override){
    return new Promise(done=>{
      let d=$('#hf-parent');if(!d){d=document.createElement('dialog');d.id='hf-parent';d.className='hf-dlg narrow';d.setAttribute('aria-labelledby','hf-parent-title');document.body.append(d);}
      const pr=(S.parent_review||{}).pair||{};
      d.innerHTML=`<form method="dialog" class="hf-reason" novalidate>
        <div class="hf-dlg-head"><div><h2 id="hf-parent-title">Start a new version</h2><p>${override?"The playbook's condition isn't met yet, so this is recorded as an exception. ":''}Nothing changes until you freeze it; every test keeps ${esc(pr.position||'POS-01')} × ${esc(pr.icp||'ICP-01')} meanwhile.</p></div><button class="hf-dlg-x" value="cancel" aria-label="Close">×</button></div>
        <div class="hf-dlg-body">
          <fieldset class="hf-pr-kind"><legend>What changes</legend>
            ${[['POS','The Position','The buyer stays; the remembered meaning changes.'],['ICP','The ICP','The meaning stays; repeated subscriber/buyer evidence shows a different buyer or desire.'],['BOTH','Both','Buyer and meaning change.']].map(([k,l,h])=>`<label class="hf-check"><input type="radio" name="kind" value="${k}"${(kind||'POS')===k?' checked':''}><span><b>${l}</b> <small>${h}</small></span></label>`).join('')}</fieldset>
          <label class="hf-tp-note">What changes and why<textarea name="reason" rows="3" maxlength="600" required></textarea></label>
          <label class="hf-tp-note">Evidence (test IDs, numbers)<textarea name="evidence" rows="2" maxlength="600"></textarea></label>
          <div class="hf-rf-err" role="alert" hidden></div></div>
        <div class="hf-dlg-foot"><span></span><span class="hf-tp-btns"><button class="btn small ghost" value="cancel">Cancel</button><button class="btn small" value="ok">Start the new version</button></span></div></form>`;
      const f=$('form',d),err=$('.hf-rf-err',d);
      f.onsubmit=e=>{if((e.submitter||{}).value==='ok'&&!f.reason.value.trim()){e.preventDefault();err.textContent='Say what changes and why.';err.hidden=false;f.reason.focus();}};
      d.onclose=()=>done(d.returnValue==='ok'?{kind:(f.querySelector('[name=kind]:checked')||{}).value,reason:f.reason.value.trim(),evidence:f.evidence.value.trim()}:null);
      d.returnValue='';d.showModal();f.reason.focus();
    });
  }
  async function parentAction(body,okMsg){
    const r=await post('/api/business-state',body);if(r.error){say(r.error,'err');return false;}
    say(okMsg);S=null;await load();renderToday();renderIcpPos();return true;
  }


  /* ── Carousel Tests (owner 2026-10-25, v152; guide section 5): 9 distinct posts, each read at 7 days, against the
     frozen median of the preceding 9 comparable carousels. Attention -> USR -> PVR; NF share, sends, saves and
     follows / visit are a diagnostic read (missing = N/A). Server: core/carousel_ofm.py via /api/carousel-tests. ── */
  let CT=null;
  const CT_FIELDS=[['ec_id','EC id','text'],['post_url','Post link','url'],['posted_at','Posted','datetime-local'],['read_at','Read at','datetime-local'],
    ['reach','Reach','number'],['views','Views','number'],['non_follower_reach','Non-follower reach','number'],['sends','Sends','number'],
    ['saves','Saves','number'],['us_pct','US % (post)','number'],['profile_visits','Profile visits','number'],['follows','Follows','number']];
  const KPI_LABEL={nf_share_pct:['NF share','≥60%'],sends_per_1k:['Sends / 1K','>5'],saves_per_1k:['Saves / 1K','>10'],follows_per_visit_pct:['Follows / visit','8–15%']};
  async function renderCarouselTests(){
    const host=$('#hf-carousel-tests');if(!host)return;
    CT=await J('/api/carousel-tests');
    if(CT.error){host.innerHTML=`<div class="hf-card hf-empty">Could not load carousel tests (${esc(CT.error)}).</div>`;return;}
    const tests=CT.tests||[];
    host.innerHTML=`<div class="hf-card"><div class="hf-card-head"><div><h3>Carousel tests</h3><p>9 distinct posts, each read at 7 days, against the frozen median of the 9 carousels before. Attention ≥1.5× → USR ≥30% → PVR ≥2.5%. Never a Reel or Production pass.</p></div></div>
      ${tests.length?tests.map(ctCard).join(''):'<p class="hf-empty">No carousel Test yet. Create one with New test → Carousel, or ask Dot (marketing_carousel_test_create).</p>'}</div>`;
  }
  function ctCard(t){
    const v=t.verdict||{},m=v.measurements||{},k=m.kpi_read||{},pk=v.next_package;
    const kpis=Object.entries(KPI_LABEL).map(([key,[l,tg]])=>{const x=k[key]||{};return `<span class="hf-test-m"><small>${l} (${tg})</small><b>${x.value==null?'<i class="hf-na">N/A</i>':fmt(x.value)}</b></span>`;}).join('');
    const rows=(t.posts||[]).map(r=>`<tr><td>${esc(r.ec_id||'')}</td><td>${r.post_url?`<a href="${esc(r.post_url)}" target="_blank" rel="noopener">post</a>`:esc(r.id)}</td><td>${nv(r.read_age_days)}</td><td>${nv(r.reach)}</td><td>${pctv(r.us_pct)}</td><td>${nv(r.profile_visits)}</td><td>${nv(r.saves)}</td><td>${nv(r.sends)}</td><td><button class="btn small ghost" type="button" onclick="hfViews.ctRemove('${esc(t.id)}','${esc(r.id)}')">Remove</button></td></tr>`).join('');
    const val=t.validation||{};
    return `<details class="hf-ct" ${(t.posts||[]).length<9?'open':''}><summary><b>${esc(t.account)}</b> · ${esc((t.cluster||{}).label||'')} · ${esc(words(t.stage))} · ${esc(t.version)} ${chip(v.gate_status)} <small>${esc(t.id)}</small></summary>
      <div class="hf-test-ms"><span class="hf-test-m"><small>Posts</small><b>${fmt(m.posts||0)} / 9</b>${bar(m.posts||0,9)}</span>
        <span class="hf-test-m"><small>Combined reach</small><b>${nv(m.combined_reach)} / 3K</b>${bar(m.combined_reach,3000)}</span>
        <span class="hf-test-m"><small>Attention (median ÷ baseline)</small><b>${m.attention_ratio==null?'<i class="hf-na">Not read</i>':fmt(m.attention_ratio)+'× / 1.5×'}</b></span>
        <span class="hf-test-m"><small>USR</small><b>${pctv(m.usr)} / 30%</b>${bullet(m.usr,30,100)}</span>
        <span class="hf-test-m"><small>PVR</small><b>${pctv(m.pvr)} / 2.5%</b>${bullet(m.pvr,2.5,5)}</span>${kpis}</div>
      <p><b>Next:</b> ${esc(words(v.next_action||''))} - ${esc(v.reason||'')}${pk?` <br><b>${esc(pk.version)}</b>: ${esc(pk.kind)}; change ${esc(pk.change.join(', '))}; keep ${esc(pk.keep.join(', '))}. <i>${esc(pk.example)}</i>`:''}${(v.missing||[]).length?`<br><small>Missing: ${esc(v.missing.join('; '))}</small>`:''}</p>
      <div class="hf-filter">${CHECKS.map(([key,l])=>`<label><input type="checkbox" ${val[key]?'checked':''} onchange="hfViews.ctCheck('${esc(t.id)}','${key}',this.checked)"> ${l}</label>`).join(' ')}</div>
      <p><small>Baseline (reach of the 9 comparable carousels before this Test, at 7 days): ${(t.baseline_posts||[]).length?esc(t.baseline_posts.join(', ')):'not set'}</small>
        <button class="btn small ghost" type="button" onclick="hfViews.ctBaseline('${esc(t.id)}')">Set baseline</button></p>
      ${rows?`<table class="hf-table"><thead><tr><th>EC</th><th>Post</th><th>Age (d)</th><th>Reach</th><th>US %</th><th>Visits</th><th>Saves</th><th>Sends</th><th></th></tr></thead><tbody>${rows}</tbody></table>`:''}
      <form class="hf-ct-form" onsubmit="event.preventDefault();hfViews.ctAdd('${esc(t.id)}',this)">${CT_FIELDS.map(([key,l,type])=>`<label><small>${l}</small><input name="${key}" type="${type}" ${type==='number'?'min="0" step="any"':''}></label>`).join('')}
        <button class="btn small primary" type="submit">Save post read</button></form></details>`;
  }
  async function ctSave(body,msg){const r=await post('/api/carousel-tests',body);if(r.error){say(r.error,'err');return;}say(msg+' · '+words((r.verdict||{}).gate_status||''));await renderCarouselTests();}


  /* ── Autopilot (owner 2026-10-25, core/autoloop.py): the hourly loop that decides Tests by the owner's signed rules. Preview
     (lists what it WOULD do) until the rules are signed here; numbered questions for anything outside the rules; stall alerts. ── */
  let AP=null;
  const MONEYK=['generation_month_usd','tools_month_usd','ppv_min_usd','ppv_max_usd','margin_min_pct','cost_per_net_max_cents','accounts_max'];
  const usd=v=>v==null?'<i class="hf-na">not known</i>':'$'+Number(v).toLocaleString(undefined,{maximumFractionDigits:2});
  function apMoney(){
    const m=AP.money||{},p=AP.paid_jobs_paused,g=m.generation_detail||{};
    const items=(m._items||[]);
    return `<h4>Money this month (${esc(m.month||'')})</h4>
      ${p?`<p>${chip('FAIL','Paid jobs paused')} ${esc(p.reason||'')}</p>`:''}
      <div class="hf-test-ms"><span class="hf-test-m"><small>NET</small><b>${usd(m.net)}</b></span>
        <span class="hf-test-m"><small>Generation</small><b>${usd(m.generation)}</b><small>jobs ${usd(g.factory_reports)} · WaveSpeed ${usd(g.wavespeed_ledger)}</small></span>
        <span class="hf-test-m"><small>Fixed costs</small><b>${usd(m.fixed_total)}</b><small>${m.fixed_items||0} item(s) on your list</small></span>
        <span class="hf-test-m"><small>Margin</small><b>${m.margin_pct==null?'<i class="hf-na">no NET yet</i>':esc(String(m.margin_pct))+'%'}</b></span>
        <span class="hf-test-m"><small>Cost per $1 NET</small><b>${m.cost_per_net==null?'<i class="hf-na">no NET yet</i>':usd(m.cost_per_net)}</b></span></div>
      <details><summary>Monthly costs the autopilot counts (tools, accounts, people)</summary>
        <div id="hf-ap-costs"><p><small>Loading…</small></p></div></details>`;
  }
  async function apCosts(){
    const box=$('#hf-ap-costs');if(!box)return;
    const c=await J('/api/autoloop/costs');const items=(c.items||[]);
    const row=(it,i)=>`<div class="hf-ap-cost" data-i="${i}"><input type="text" placeholder="Name (e.g. Zernio)" value="${esc(it.name||'')}" data-f="name">
      <input type="number" min="0" step="0.01" placeholder="USD a month" value="${it.usd_month??''}" data-f="usd_month">
      <select data-f="kind">${['tools','accounts','people','other'].map(k=>`<option ${it.kind===k?'selected':''}>${k}</option>`).join('')}</select>
      <button class="btn small ghost" type="button" onclick="this.closest('.hf-ap-cost').remove()">Remove</button></div>`;
    box.innerHTML=`${items.map(row).join('')}<div id="hf-ap-new"></div>
      <p><button class="btn small ghost" type="button" onclick="document.getElementById('hf-ap-new').insertAdjacentHTML('beforebegin',hfViews.apCostRow())">Add a cost</button>
      <button class="btn small primary" type="button" onclick="hfViews.apCostsSave()">Save costs</button>
      ${c.updated?`<small>Saved ${esc(String(c.updated).slice(0,16).replace('T',' '))}</small>`:''}</p>`;
    apCostRowTpl=row({kind:'tools'},-1);
  }
  let apCostRowTpl='';
  async function renderAutopilot(today){
    let box=$('#hf-autopilot');
    if(!box){box=document.createElement('div');box.id='hf-autopilot';today.parentNode.insertBefore(box,today);}
    AP=await J('/api/autoloop');
    if(AP.error){box.innerHTML=`<div class="hf-card hf-empty">Autopilot unavailable (${esc(AP.error)}).</div>`;return;}
    const pol=AP.policy||{},live=pol.live,rules=pol.rules||{},txt=pol.text||{};
    const rows=Object.keys(rules).map(k=>{const r=rules[k];const nums=Object.entries(r).filter(([kk])=>kk!=='on').map(([kk,v])=>`<label class="hf-ap-num">${esc(words(kk))} <input type="number" min="${MONEYK.includes(kk)?0:1}" max="${MONEYK.includes(kk)?1000000:1000}" data-rule="${k}" data-key="${kk}" value="${esc(String(v))}"></label>`).join(' ');
      return `<li><label><input type="checkbox" data-rule="${k}" data-key="on" ${r.on?'checked':''}> <b>${k}</b></label> ${esc(txt[k]||'')} ${nums}</li>`;}).join('');
    const would=(AP.would||[]).map(w=>`<li><b>${esc(w.rule)}</b> ${esc(w.test_id)} · ${esc(w.summary||w.code)}</li>`).join('');
    const did=(AP.actions||[]).slice(0,8).map(a=>`<li>${esc(String(a.at||'').slice(5,16).replace('T',' '))} <b>${esc(a.rule)}</b> ${esc(a.test_id)}: ${esc(a.result||('failed: '+(a.error||'')))}</li>`).join('');
    const qs=(AP.exceptions||[]).map(e=>`<li><b>Q${e.n}</b> ${esc(e.question||e.code)} <small>${esc(e.test_id||'')}${e.why?' · '+esc(e.why):''}</small>${e.recommendation?` <small><b>${esc(e.recommendation)}</b>${e.raised_by?' · from '+esc(e.raised_by):''}</small>`:''}
      ${e.status==='answered'?`<em>Answered: ${esc(e.answer||'')}</em>`:`<span class="hf-ap-ans"><input type="text" id="hf-ap-a-${e.n}" placeholder="${e.recommendation?'yes, or your answer':'Your answer'}"><button class="btn small" type="button" onclick="hfViews.apAnswer(${e.n})">Answer</button></span>`}</li>`).join('');
    const al=(AP.alerts||[]).map(a=>`<li>${chip(a.level==='critical'?'FAIL':'WAIT',a.level==='critical'?'Critical':'Warning')} ${esc(a.title)}${a.owner?` <small>· ${esc(a.owner)}</small>`:''}${a.detail?`<br><small>${esc(a.detail)}</small>`:''}</li>`).join('');
    box.innerHTML=`<div class="hf-card"><div class="hf-card-head"><div><h3>Autopilot ${chip(live?'PASS':'WAIT',live?'Live':'Preview')}</h3>
      <p>${live?`Deciding Tests by the rules signed ${esc(String((pol.signed||{}).at||'').slice(0,16).replace('T',' '))}.`:'Preview: it lists what it would do and changes nothing until you sign the rules.'} Last run ${esc(String(AP.last_run||'never').slice(5,16).replace('T',' '))}.</p></div>
      <button class="btn small ghost" type="button" onclick="hfViews.apRun()">Run now</button></div>
      ${apMode(live)}
      ${al?`<h4>Alerts</h4><ul class="hf-ap-list">${al}</ul>`:''}
      ${qs?`<h4>Questions for you</h4><ul class="hf-ap-list">${qs}</ul>`:''}
      ${apMoney()}
      ${apMore()}
      <h4>${live?'Recent actions':'Would do now'}</h4><ul class="hf-ap-list">${(live?did:would)||'<li><small>Nothing at a decision point right now.</small></li>'}</ul>
      <details ${live?'':'open'}><summary>Rules (${live?'signed':'not signed'})</summary><ul class="hf-ap-list">${rows}</ul>
        <p><input type="text" id="hf-ap-words" placeholder='Type "I sign"'> <button class="btn small primary" type="button" onclick="hfViews.apSign()">${live?'Re-sign rules':'Sign rules'}</button>
        ${live?'<button class="btn small ghost" type="button" onclick="hfViews.apUnsign()">Back to preview</button>':''}</p></details></div>
      <style>#hf-autopilot{margin-bottom:16px}.hf-ap-list{margin:6px 0 12px;padding-left:18px;display:grid;gap:6px}.hf-ap-num input{width:64px}.hf-ap-ans{display:inline-flex;gap:6px;margin-left:6px}.hf-ap-cost{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0}.hf-ap-cost input[type=text]{min-width:160px}.hf-ap-cost input[type=number]{width:120px}#hf-autopilot h4{margin:10px 0 0}.hf-ap-mode{border:1px solid var(--line,#ddd);border-radius:10px;padding:8px 12px;margin:10px 0}.hf-ap-mode ol{margin:6px 0;padding-left:18px}</style>`;
    apCosts();
  }
  /* Autopilot mode (owner 2026-10-25: "it only sends me [messages] through Slack for edge cases if needed") */
  function apMode(live){
    const m=AP.autopilot_mode||{},sl=m.slack||{};
    const last=(sl.last||[]).slice(0,3).map(x=>`<li><small>${esc(String(x.queued_at||'').slice(5,16).replace('T',' '))} ${x.sent_at?'sent':'waiting'}${x.error?' · '+esc(x.error):''}</small> ${esc(x.text||'')}</li>`).join('');
    return `<div class="hf-ap-mode"><h4>Autopilot mode ${chip(m.on?'PASS':'WAIT',m.on?'On':'Off')}</h4>
      <p>${m.on?`On since ${esc(String(m.on_at||'').slice(0,16).replace('T',' '))}. The business runs on the signed rules; you hear from it only in Slack, and only for edge cases (a question only you can answer, or a critical problem).`
        :(live?'Off. Turn it on to step away: the autopilot and the bots keep working and Slack you only for edge cases.':'Sign the rules first; Autopilot mode runs on them.')}</p>
      <p><label class="hf-ap-num">Daily spend limit $ <input type="number" min="0" id="hf-ap-day-usd" value="${esc(String(m.daily_spend_usd??50))}"></label>
        <label class="hf-ap-num">Reel jobs a day <input type="number" min="0" id="hf-ap-day-jobs" value="${esc(String(m.jobs_per_day??8))}"></label>
        <small>Past either, new paid jobs wait for the next day (0 = no limit).</small></p>
      <p>${m.on?'<button class="btn small ghost" type="button" onclick="hfViews.apMode(false)">Turn off</button>':`<button class="btn small primary" type="button" ${live?'':'disabled'} onclick="hfViews.apMode(true)">Turn on Autopilot mode</button>`}
        <button class="btn small ghost" type="button" onclick="hfViews.apMode(null)">Save limits</button></p>
      <p>Slack: ${sl.connected?chip('PASS','Connected'):chip('WAIT','Not connected')} ${sl.waiting?`<small>${sl.waiting} message(s) waiting</small>`:''}</p>
      <details ${sl.connected?'':'open'}><summary>${sl.connected?'Change Slack':'Connect Slack (2 minutes)'}</summary>
        <ol><li>Open <a href="https://api.slack.com/apps?new_app=1" target="_blank" rel="noopener">api.slack.com/apps</a> → Create New App → From scratch → name it "hole.fm autopilot", pick your workspace.</li>
          <li>Incoming Webhooks → turn it on → Add New Webhook → pick the channel or your own DM → Allow.</li>
          <li>Copy the webhook URL and paste it here.</li></ol>
        <p><input type="password" id="hf-ap-hook" placeholder="https://hooks.slack.com/services/…" style="min-width:320px"> <button class="btn small primary" type="button" onclick="hfViews.apSlack()">Save</button>
        ${sl.connected?'<button class="btn small ghost" type="button" onclick="hfViews.apSlackTest()">Send a test message</button>':''}</p></details>
      ${last?`<ul class="hf-ap-list">${last}</ul>`:''}</div>`;
  }
  /* Owner 2026-10-25: lessons to review (R9), funnel tests (R12), NET attribution, Insights US estimate */
  function apMore(){
    const L=AP.lessons_to_review||{},F=Array.isArray(AP.funnel_tests)?AP.funnel_tests:[],N=AP.net_attribution||{},I=AP.insights||{},cov=N.coverage||{};
    const ls=(L.lessons||[]).slice(-8).reverse().map(x=>`<li><b>${esc(x.test_id)}</b> ${esc(x.learned||'')} <small>${esc(String(x.at||'').slice(5,16).replace('T',' '))}</small></li>`).join('');
    const ft=F.slice(0,5).map(t=>`<li><b>${esc(t.id||'')}</b> ${esc(t.page_id||'')} · ${esc((t.change||[]).join(', '))} · ${esc(t.status||'')}${t.result&&t.result.why?' · '+esc(t.result.why):''}</li>`).join('');
    const us=Object.entries(I.accounts||{}).map(([k,v])=>`<li>${esc(k)}: ${v.us_pct_est==null?`<i class="hf-na">${esc(v.why||v.basis||'not known')}</i>`:esc(String(v.us_pct_est))+'% US (engaged audience, 7 days)'}</li>`).join('');
    return `<details><summary>Lessons to review (${L.count||0})</summary>${ls?`<ul class="hf-ap-list">${ls}</ul>`:'<p><small>None since your last review.</small></p>'}
        <p><button class="btn small ghost" type="button" onclick="hfViews.apLessonsReviewed()">Mark this week reviewed</button></p></details>
      <details><summary>Funnel tests (${F.filter(t=>t.status==='running').length} running)</summary>${ft?`<ul class="hf-ap-list">${ft}</ul>`:'<p><small>No funnel test yet.</small></p>'}</details>
      <details><summary>NET traced: ${usd(cov.net_attributed)} of ${usd(cov.net_total)}</summary><p><small>${esc(N.note||'Not computed yet.')}</small></p>
        ${N.by_test?`<ul class="hf-ap-list">${Object.entries(N.by_test).map(([k,v])=>`<li><b>${esc(k)}</b> ${usd(v.net)}${v.net_per_1m_views!=null?' · '+usd(v.net_per_1m_views)+' per 1M views':''}</li>`).join('')}</ul>`:''}</details>
      <details><summary>Organic US estimate</summary>${us?`<ul class="hf-ap-list">${us}</ul>`:'<p><small>Not read yet.</small></p>'}<p><small>${esc(I.note||'')}</small></p></details>`;
  }
  async function apPost(body,msg){const r=await post('/api/autoloop',body);if(r.error){say(r.error,'err');return;}say(msg);const t=$('#hf-today');if(t)await renderAutopilot(t);}

  /* ── TESTS: Iterative OFM board ── */
  function testCard(t){
    const q=t.stage==='account_qualification',sel=(typeof campSel!=='undefined'&&campSel===t.id)?' on':'';
    return `<article class="hf-test${sel}" data-test="${esc(t.id)}">
      <button class="hf-test-open" onclick="hfViews.openTest('${esc(t.id)}')" aria-label="Open test ${esc(t.id)}"></button>
      <span class="hf-test-top"><b>${esc(t.handle)}</b>${chip(t.gate_status)}</span>
      <span class="hf-test-name">${esc(t.cluster||words(t.stage))}</span><span class="hf-test-meta">${esc(workflowLabel(t))} · ${t.phase_source==='manual'?'Manual':'Automatic'}</span>
      <span class="hf-test-meta">${esc(t.format||'')}${t.format?' · ':''}${esc(t.id)} · ${fmt(t.total)} Reels · planned ${esc(t.planned_start||'Not set')}${t.first_published_at?` · first published ${dshort(t.first_published_at)}`:''}${t.design?' · custom design':''}</span>
      <span class="hf-test-m"><small>Reach</small><b>${nv(t.combined_reach)} / 3K</b>${bar(t.combined_reach,3000)}</span>
      <span class="hf-test-m"><small>Organic US</small><b>${pctv(t.usr)} / ${t.usr_target}%</b>${bullet(t.usr,t.usr_target,100)}</span>
      ${t.pvr_target?`<span class="hf-test-m"><small>PVR</small><b>${pctv(t.pvr)} / 2.5%</b>${bullet(t.pvr,2.5,5)}</span>`:''}
      ${num(t.profile_visits)!=null||num(t.link_clicks)!=null?`<span class="hf-test-m"><small>Profile visits · link clicks</small><b>${fmt(t.profile_visits)} · ${fmt(t.link_clicks)}</b></span>`:''}
      ${t.phase==='failed'?`<span class="hf-test-fail">${svg('below',11)} Failed${t.phase_reason?': '+esc(t.phase_reason):''}</span>`:''}
      <span class="hf-test-foot"><span class="hf-test-next">${t.phase==='failed'?'':svg('wait',11)+' '+esc(t.next_action_label||'—')}${t.phase==='planned'?' · planned':''}</span><span class="hf-test-btns">${(()=>{const rd=t.read||{},due=(rd.due_manual||[]).reduce((k,d)=>k+d.fields.length,0);return `<button class="hf-icon-btn${due?' due':''}" type="button" onclick="hfViews.openTest('${esc(t.id)}',${due?'true':'false'})" title="Open the test's Reels: videos, stats and what still needs you">Reels ${fmt(rd.rows||0)}/${fmt(rd.sample_size||t.total||9)}${due?` · ${due} to fill`:''}</button>`;})()}${codexBtn({test:t.id},'Codex','hf-icon-btn')}</span></span></article>`;
  }
  const PHASES=[['in_progress','In progress'],['planned','Preparing'],['ready','Ready for launch'],['failed','Failed'],['archived','Archived']];
  let BF=(()=>{try{return localStorage.getItem('hf-test-filter')||'in_progress';}catch(_){return 'in_progress';}})();
  function renderBoard(){
    const host=$('#hf-board');if(!host||!S)return;
    if(S.error){host.innerHTML=`<div class="hf-card hf-empty">Could not load tests (${esc(S.error)}).</div>`;return;}
    window.hfTestManagement?.cancelArchived();
    if(BF==='archived'){
      host.innerHTML=`<div class="hf-filter" role="group" aria-label="Show tests">${PHASES.map(([k,l])=>`<button type="button" class="${BF===k?'on':''}" aria-pressed="${BF===k}" onclick="hfViews.boardFilter('${k}')">${l}</button>`).join('')}</div><div id="hf-archived-tests"></div>`;
      window.hfTestManagement?.renderArchived($('#hf-archived-tests',host),id=>hfViews.openTest(id));return;
    }
    const ts=S.test_summary||{};
    // One row per stage, in playbook order: populated stages show their tests as cards; empty ones collapse to one line.
    const ph=(S.test_summary||{}).phases||{};
    const lanes=(S.lanes||[]).map(L=>{const items=L.tests.map(testById).filter(t=>t&&(t.phase||'in_progress')===BF);
      return `<div class="hf-lane${items.length?'':' empty'}" aria-label="${esc(L.title)}"><header><div><b>${esc(L.title)}</b><small>${esc(L.macro)} · ${items.length} ${items.length===1?'test':'tests'}</small>${items.length?'':`<span class="hf-lane-hint">${esc(L.empty)}</span>`}</div>
        <details class="hf-rules"><summary>Rules</summary><div><ol>${L.rules.map(r=>`<li>${esc(r)}</li>`).join('')}</ol><a href="${esc(L.sop)}" target="_blank" rel="noopener">Full SOP ↗</a></div></details></header>
        ${items.length?`<div class="hf-lane-body">${items.map(testCard).join('')}</div>`:''}</div>`;}).join('');
    const chips=`<div class="hf-filter" role="group" aria-label="Show tests">${PHASES.map(([k,l])=>`<button type="button" class="${BF===k?'on':''}" aria-pressed="${BF===k}" onclick="hfViews.boardFilter('${k}')">${l}${k==='archived'?'':` <b>${fmt(ph[k]||0)}</b>`}</button>`).join('')}</div>`;
    host.innerHTML=chips+`<div class="hf-board-head"><div class="hf-stats">${[['Declared',ts.declared],['Waiting for evidence',ts.waiting],['Decision ready',ts.ready],['Need setup',ts.setup]].map(([k,v])=>`<div><small>${k}</small><b>${fmt(v||0)}</b></div>`).join('')}</div>${codexBtn({},'Copy all tests for Codex')}</div><div class="hf-lanes">${lanes}</div>`;
  }

  /* ── Test panel (owner 2026-10-14): replaces the old "Declared test state" form for every Reel test (qualification,
     Stage A and later). Setup line, the stage's numbers (with a subtle "Edit numbers" for exceptions), the owner's call
     (overrides the KPIs), three checks (shown, not scored) and the Reels: each one plays its video and shows the stats its
     stage needs. Zernio fills views, reach and engagement until each Reel is 48 hours old (Production: 72 h), then freezes them (the
     equal-age read); the fields the owner reads from Instagram Insights are highlighted where they are due.
     Server: core/reel_schedule.py (read, needs, decisions, Zernio assign/poll) via /api/qualification-read*. ── */
  IC.play='<path d="M5 3.2v9.6l7.4-4.8z"/>';
  const FIELD={views:'Views',reach:'Reach',likes:'Likes',comments:'Comments',shares:'Shares',saves:'Saves',follows:'Follows',
    profile_visits:'Profile visits',link_clicks:'Link clicks',avg_watch_seconds:'Avg watch (s)',skip_pct:'Skip %',
    three_second_watch_pct:'3-second watch %',us_pct:'Organic US %',ec_id:'EC id',rv_id:'RV id'};
  const COUNTS=[['views','Views'],['reach','Reach'],['profile_visits','Profile visits'],['link_clicks','Link clicks'],['follows','Follows'],
    ['likes','Likes'],['comments','Comments'],['shares','Shares'],['saves','Saves']];
  const EXTRA=['likes','comments','shares','saves','follows','profile_visits','link_clicks','avg_watch_seconds','skip_pct'];
  const AGES=['13-17','18-24','25-34','35-44','45-54','55-64','65+'],GENDERS=['Men','Women'];
  // The desire a Reel tests (owner's ICP desire test): ICP-01's own, or one of the alternatives on the ICP-01 card.
  const DESIRES=[['icp','ICP-01 · she chooses him'],['fumble','Prank / fumble'],['joke','Dirty joke / provocative line'],['beauty','Passive beauty'],['choose_me','“Would you choose me?”'],['other','Other desire']];
  const DESIRE_LABEL=Object.fromEntries(DESIRES);
  const CHECKS=[['tracking_valid','Tracking working'],['account_healthy','Account healthy'],['fixed_conditions_valid','Conditions fixed']];
  const DECIDE={account_qualification:[['QUALIFY','Qualify'],['V2','One V2'],['REPLACE','Replace']],stage_a:[['PASS','Pass'],['A_PASS_PENDING_PVR','Pass · fix PVR'],['FAIL','Below target']],usr_repair:[['PASS','Pass'],['A_PASS_PENDING_PVR','Pass · fix PVR'],['FAIL','Below target']]},DECIDE_LATER=[['PASS','Pass'],['FAIL','Below target']];
  const DEC_LABEL={QUALIFY:'Qualify',V2:'One US-signal V2',REPLACE:'Replace',PASS:'Pass',A_PASS_PENDING_PVR:'Pass, PVR fixed in Stage B',FAIL:'Below target'};
  const post=(u,b)=>fetch(u,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})
    .then(async r=>{let j={};try{j=await r.json();}catch(_){}return r.ok&&!j.error?j:{error:j.error||('HTTP '+r.status)};}).catch(e=>({error:String(e)}));
  const byN=rows=>rows.slice().sort((a,b)=>(a.n||0)-(b.n||0));
  const igCode=u=>(String(u||'').match(/instagram\.com\/(?:reel|p)\/([A-Za-z0-9_-]+)/)||[])[1]||'';
  const isReelTest=c=>c&&(c.evidence_domain==null||c.evidence_domain==='reel')&&(c.ofm_version||c.qualification_schedule||c.ofm_stage==='account_qualification');
  const lbl=o=>o&&typeof o==='object'?(o.label||o.name||o.id||''):String(o||'');
  let P={id:null,camp:null,data:null,nums:false,setup:false,focusDue:false};

  let panelRequest=0;
  async function renderTestPanel(c){
    const request=++panelRequest;
    const host=$('#campdetail');if(!host)return;
    const keep=P.id===c.id?{nums:P.nums,setup:P.setup,focusDue:P.focusDue}:{nums:false,setup:false,focusDue:P.focusDue};
    P={id:c.id,camp:c,data:null,...keep};
    if(!$('[data-hf-panel]',host))host.innerHTML='<div class="hf-card hf-tp"><p class="hf-empty">Loading the test…</p></div>';
    if(!S)await load();
    const r=await J('/api/qualification-read?test_id='+encodeURIComponent(c.id));
    if(P.id!==c.id||request!==panelRequest)return;
    if(r.error){host.innerHTML=`<div class="hf-card hf-empty">Could not load this test (${esc(r.error)}).</div>`;return;}
    P.data=r;P.t=testById(c.id)||P.t;drawPanel();
  }
  async function refreshPanel(){
    if(!P.id)return;const id=P.id;S=null;await load();renderBoard();renderToday();
    const c=await J('/api/campaign?id='+encodeURIComponent(id));
    if(P.id===id&&!c.error){try{curCamp=c;}catch(_){}await renderTestPanel(c);}
  }
  function drawPanel(){
    const host=$('#campdetail');if(!host||!P.data)return;
    const c=P.camp,d=P.data,t=testById(c.id)||P.t||{},sm=d.summary||{},dec=d.decision||{},read=d.read||{},q=c.ofm_stage==='account_qualification';
    const rows=byN(read.rows||[]),needs=Object.fromEntries((sm.row_needs||[]).map(x=>[x.n,x])),ov=sm.override||{},tot=sm.totals||{};
    const F=sm.stage_fields||(q?{auto:['views','reach'],manual:['us_pct'],ids:[]}:{auto:['views','reach','skip_pct'],manual:['us_pct','profile_visits','three_second_watch_pct'],ids:['ec_id','rv_id']});
    const gate=dec.gate_status||t.gate_status,next=dec.next_action||t.next_action;
    const nextLbl=t.next_action===next&&t.next_action_label?t.next_action_label:words(next);
    const size=sm.sample_size||t.total||9,frozen=rows.filter(x=>x.locked_at).length;
    const edited=k=>ov[k]!=null?`<small class="hf-edited" title="Edited by you. The Reels add up to ${esc(k==='usr'?fmt(sm.usr_computed)+'%':k==='pvr'?fmt(sm.pvr_computed)+'%':fmt(sm.reach_computed))}">edited</small>`:'';
    const kpis=q?[['Reach',`${nv(sm.combined_reach)} / ${fmt(sm.reach_floor||3000)}`,bar(sm.combined_reach,sm.reach_floor||3000),edited('combined_reach')],
        ['Organic US',`${pctv(sm.usr)} / ${fmt(sm.usr_target)}%`,bullet(sm.usr,sm.usr_target||30,100),edited('usr')],
        ['Profile visits',nv(tot.profile_visits)+(num(sm.pvr)!=null?` <small>${fmt(sm.pvr)}% of reach</small>`:''),'',''],
        ['Link clicks',nv(tot.link_clicks)+(num(sm.link_click_rate)!=null?` <small>${fmt(sm.link_click_rate)}% of visits</small>`:''),'','']]
      :[['Organic US',`${pctv(sm.usr)} / 30%`,bullet(sm.usr,30,100),edited('usr')],['PVR',`${pctv(sm.pvr)} / 2.5%`,bullet(sm.pvr,2.5,5),edited('pvr')],
        ['Reach',nv(sm.combined_reach),'',edited('combined_reach')],['Read at 48 hours',`${fmt(frozen)} / ${fmt(rows.length)}`,bar(frozen,rows.length||1),'']];
    const counts={planned:0,collecting:0,due:0,complete:0};(sm.row_needs||[]).forEach(x=>{counts[x.state]=(counts[x.state]||0)+1;});
    const choices=DECIDE[c.ofm_stage]||DECIDE_LATER,dv=(read.decision||{});
    const anyZ=rows.some(x=>x.post_id);
    host.innerHTML=`<div class="hf-card hf-tp" data-hf-panel="${esc(c.id)}">
      <div class="hf-tp-head"><div class="hf-tp-title"><span class="hf-eyebrow">${esc(c.id)} · ${esc(words(c.ofm_stage))}</span><h2>${esc(t.handle||c.name||c.id)}</h2>
        <p class="hf-tp-setup">${esc(words(c.account_role||'tester'))} · ${esc(lbl(c.strategy_cluster)||'No Cluster set')} · ${esc(lbl(c.format)||'No format set')}
          <button class="hf-link" type="button" onclick="hfViews.editSetup(${!P.setup})">${P.setup?'Close':'Edit setup'}</button></p></div>
        <div class="hf-tp-status">${chip(gate)}${codexBtn({test:c.id},'Copy for Codex')}${t.phase==='failed'?'':'<button class="btn small ghost hf-danger" type="button" onclick="hfViews.failTest()">Mark failed</button>'}</div></div>
      ${t.phase==='failed'?`<div class="hf-tp-failed" role="status">${svg('below',13)}<div><b>Failed</b><span>${esc(t.phase_reason||'')}${t.phase_at?` · ${dshort(t.phase_at)}`:''}</span></div>${/^Account discarded/.test(t.phase_reason||'')?'':'<button class="btn small ghost" type="button" onclick="hfViews.unfailTest()">Undo</button>'}</div>`:''}
      ${P.setup?setupForm(c):''}
      <div class="hf-tp-next"><b>${esc(nextLbl||'—')}</b><span>${esc(dec.reason||'')}</span>
        ${(dec.missing||[]).length?`<details><summary>Missing (${dec.missing.length})</summary><ul>${dec.missing.map(m=>`<li>${esc(m)}</li>`).join('')}</ul></details>`:''}</div>
      <div class="hf-tp-kpis">${kpis.map(([k,v,b,e])=>`<div><small>${k} ${e}</small><b>${v}</b>${b}</div>`).join('')}</div>
      ${q&&t.day?`<p class="hf-tp-clock">Day ${Math.min(t.day,7)} of 7 · read V1 ${dshort(t.read_v1_at)} · decide ${dshort(t.decide_at)}</p>`:''}
      ${t.bridge?`<div class="hf-tp-bridge"><span class="hf-eyebrow">Bio page (bridge) · ${dshort(t.bridge.from)} – ${dshort(t.bridge.to)}</span>
        <span><b>${fmt(t.bridge.visits)}</b> visits</span><span><b>${fmt(t.bridge.clicks)}</b> clicks${num(t.bridge.click_rate_pct)!=null?` · ${fmt(t.bridge.click_rate_pct)}% of visits`:''}</span>
        <span><b>${num(t.bridge.us_click_share_pct)==null?'—':fmt(t.bridge.us_click_share_pct)+'%'}</b> US clicks</span></div>`:''}
      <div class="hf-tp-sub"><button class="hf-link subtle" type="button" onclick="hfViews.editNumbers(${!P.nums})">${P.nums?'Close':'Edit numbers'}</button>${ov.basis?`<small>Edited: ${esc(ov.basis)}</small>`:''}</div>
      ${P.nums?numbersForm(q,ov,sm):''}
      <div class="hf-tp-grid">
        <div class="hf-tp-box" role="region" aria-label="Your call"><h3>Your call</h3>
          ${dv.value?`<p>You chose <b>${esc(DEC_LABEL[dv.value]||dv.value)}</b>${dv.at?` on ${dshort(dv.at)}`:''}${dv.basis?` · ${esc(dv.basis)}`:''}. It overrides the KPIs.</p><button class="btn small ghost" type="button" onclick="hfViews.decide(null)">Undo</button>`
          :`<p>For exceptions: your call overrides the KPIs; the numbers stay as they are.</p><label class="hf-tp-note">Why (optional)<input type="text" id="hf-dec-basis" maxlength="300" autocomplete="off"></label>
            <div class="hf-tp-btns">${choices.map(([v,l],i)=>`<button class="btn small${i?' ghost':''}" type="button" onclick="hfViews.decide('${v}')">${l}</button>`).join('')}</div>`}
        </div>
        <div class="hf-tp-box" role="region" aria-label="Checks"><h3>Checks</h3><p>These checks must be verified for a valid Test.</p>
          ${CHECKS.map(([k,l])=>`<label class="hf-check"><input type="checkbox"${(c.ofm_validation||{})[k]===true?' checked':''} onchange="hfViews.setCheck('${k}',this)"><span>${l}</span>${(c.ofm_validation||{})[k]==null?'<small>not confirmed</small>':''}</label>`).join('')}
          ${q?'':`<p class="hf-check-auto">${frozen===rows.length&&rows.length?svg('pass'):svg('wait')} Read at equal age: ${frozen} of ${rows.length} frozen at 48 hours</p>`}
        </div>
      </div>
      <div class="hf-tp-reels" role="region" aria-label="Reels">
        <div class="hf-card-head"><div><h3>Reels</h3><p>${rows.length} of ${size} assigned${['due','collecting','planned','complete'].filter(k=>counts[k]).map(k=>` · ${counts[k]} ${{due:'need you',collecting:'collecting',planned:'planned',complete:'complete'}[k]}`).join('')}</p></div>
          <div class="hf-tp-btns"><button class="btn small" type="button" onclick="hfViews.pickReels()">Assign from Zernio</button><button class="btn small ghost" type="button" onclick="hfViews.reelForm()">Add manually</button>${anyZ?'<button class="btn small ghost" type="button" onclick="hfViews.syncReels(this)">Update from Zernio</button>':''}</div></div>
        <p class="hf-note">Zernio fills views, reach and engagement until each Reel is 48 hours old (Production: 72 h), then freezes them (the equal-age read). Highlighted fields are yours, from Instagram Insights.</p>
        ${rows.length?`<div class="hf-rc-grid">${rows.map(x=>reelCard(x,needs[x.n]||{},F)).join('')}</div>`:'<p class="hf-empty">No Reels yet. Assign them from Zernio (Codex pre-assigns them when it schedules), or add them by hand.</p>'}
      </div></div>`;
    if(c.archived){
      $$('input,select,textarea',host).forEach(el=>el.disabled=true);
      $$('button',host).filter(el=>!el.classList.contains('hf-codex')&&!String(el.getAttribute('onclick')||'').includes('loadEmbed')).forEach(el=>el.disabled=true);
    }
    window.hfTestManagement?.mount(c,host,{onChanged:async id=>{if(P.id===id)await refreshPanel();else await refresh();}});
    if(P.focusDue){P.focusDue=false;const i=$('.hf-rc-in.due input',host)||$('.hf-tp-reels',host);if(i){i.scrollIntoView({behavior:'smooth',block:'center'});if(i.focus)setTimeout(()=>i.focus({preventScroll:true}),350);}}
  }
  function reelCard(x,nd,F){
    const removed=x.status==='removed',state=removed?'removed':nd.state||'complete';
    const st={planned:chip('UNSCORED','Planned'),collecting:chip('MATURING','Collecting'+(nd.age_hours!=null?` · ${Math.floor(nd.age_hours)}h of 72`:'')),
      due:chip('WAIT','Needs you'),complete:chip('PASS','Complete'),removed:chip('INVALID','Removed')}[state];
    const code=igCode(x.reel_url);
    const media=x.media_url?`<video src="${esc(x.media_url)}"${x.thumbnail_url?` poster="${esc(x.thumbnail_url)}"`:''} controls preload="none" playsinline aria-label="Reel ${esc(x.n)} video"></video>`
      :code?`<button class="hf-rc-load" type="button" onclick="hfViews.loadEmbed(this,'${esc(code)}')" aria-label="Play Reel ${esc(x.n)} from Instagram">${x.thumbnail_url?`<img src="${esc(x.thumbnail_url)}" alt="" loading="lazy">`:''}<span>${svg('play',12)} Play from Instagram</span></button>`
      :`<div class="hf-rc-none">${state==='planned'?(x.scheduled_for?`Scheduled ${dshort(x.scheduled_for)}`:'Not published yet'):'No video'}</div>`;
    const autoShown=F.auto.filter(k=>x.post_id||num(x[k])!=null);
    const stats=autoShown.map(k=>`<div class="hf-rc-stat${num(x[k])==null?' miss':''}"><small>${FIELD[k]}</small><b>${num(x[k])==null?'—':fmt(x[k])+(k.endsWith('_pct')?'%':'')}</b></div>`).join('');
    const extra=EXTRA.filter(k=>num(x[k])!=null&&!F.auto.includes(k)&&!F.manual.includes(k)).map(k=>`<span><b>${fmt(x[k])}${k.endsWith('_pct')?'%':''}</b> ${esc(FIELD[k].replace(/ \(s\)| %/,'').toLowerCase())}${k==='avg_watch_seconds'?' s avg watch':''}</span>`).join('');
    const inputs=[...(x.post_id?[]:F.auto),...F.manual,...F.ids].map(k=>{
      const val=x[k],miss=val==null||val==='',due=!removed&&state==='due'&&miss,later=!removed&&(state==='collecting'||state==='planned')&&miss,id=k.endsWith('_id');
      return `<label class="hf-rc-in${due?' due':''}${later?' later':''}"><span>${FIELD[k]}${due?' <em>needed</em>':later?' <em>at 48h</em>':''}</span>
        <input name="${k}" ${id?'type="text" maxlength="80"':`type="number" inputmode="decimal" min="0" step="any"${k.endsWith('_pct')?' max="100"':''}`} value="${miss?'':esc(val)}" data-orig="${miss?'':esc(val)}"${removed?' disabled':''}></label>`;}).join('');
    return `<article class="hf-rc ${state}" data-n="${esc(x.n)}">
      <div class="hf-rc-media">${media}</div>
      <div class="hf-rc-body">
        <div class="hf-rc-head"><b>#${esc(x.n)}</b>${st}${x.reel_url?`<a href="${esc(x.reel_url)}" target="_blank" rel="noopener">Instagram ↗</a>`:''}</div>
        ${x.desire?`<span class="hf-rc-desire${x.desire==='icp'?' icp':''}">${esc(DESIRE_LABEL[x.desire]||x.desire)}</span>`:''}
        <small class="hf-rc-when">${x.published_at?'Posted '+dshort(x.published_at):''}${x.locked_at?(num(x.read_age_hours)!=null?` · read at ${Math.round(x.read_age_hours)}h`:' · numbers frozen'):''}${x.ec_id||x.rv_id?` · ${esc([x.ec_id,x.rv_id].filter(Boolean).join(' · '))}`:''}</small>
        ${stats?`<div class="hf-rc-stats">${stats}</div>`:''}${extra?`<div class="hf-rc-extra">${extra}</div>`:''}
        <form class="hf-rc-form" novalidate onsubmit="event.preventDefault();hfViews.saveCard(this,${+x.n})" oninput="this.querySelector('[type=submit]').disabled=false">
          ${inputs?`<div class="hf-rc-ins">${inputs}</div>`:''}<div class="hf-rf-err" role="alert" hidden></div>
          <div class="hf-rc-act">${inputs?'<button class="btn small" type="submit" disabled>Save</button>':''}<button class="btn small ghost" type="button" onclick="hfViews.reelForm(${+x.n})">All fields</button><button class="btn small ghost" type="button" onclick="hfViews.removeReel(${+x.n},this)" aria-label="Remove Reel ${esc(x.n)} from the test">Remove</button></div>
        </form></div></article>`;
  }
  function numbersForm(q,ov,sm){
    const v=k=>ov[k]==null?'':esc(ov[k]);
    return `<form class="hf-rf hf-nums" novalidate onsubmit="event.preventDefault();hfViews.saveNumbers(this)">
      <p>For exceptions. Edited numbers are scored instead of what the Reels add up to; the Reels stay as they are.</p>
      <div class="hf-rf-err" role="alert" hidden></div>
      <div class="hf-rf-grid"><label>Combined reach<input type="number" name="combined_reach" inputmode="numeric" min="0" step="1" value="${v('combined_reach')}" placeholder="${esc(fmt(sm.reach_computed))}"></label>
        <label>Organic US %<input type="number" name="usr" inputmode="decimal" min="0" max="100" step="any" value="${v('usr')}" placeholder="${num(sm.usr_computed)==null?'':esc(sm.usr_computed)}"></label>
        ${q?'':`<label>PVR %<input type="number" name="pvr" inputmode="decimal" min="0" max="100" step="any" value="${v('pvr')}" placeholder="${num(sm.pvr_computed)==null?'':esc(sm.pvr_computed)}"></label>`}
        <label class="wide">Why<input type="text" name="basis" maxlength="300" value="${esc(ov.basis||'')}" autocomplete="off"></label></div>
      <div class="hf-rf-act"><button class="btn small" type="submit">Save numbers</button>${Object.keys(ov).length?'<button class="btn small ghost" type="button" onclick="hfViews.clearNumbers()">Use the Reels\' numbers</button>':''}</div></form>`;
  }
  function setupForm(c){
    return `<form class="hf-rf hf-setup" novalidate onsubmit="event.preventDefault();hfViews.saveSetup(this)">
      <div class="hf-rf-err" role="alert" hidden></div>
      <div class="hf-rf-grid"><label>Job<select name="account_role"><option value="tester"${c.account_role!=='production'?' selected':''}>Tester</option><option value="production"${c.account_role==='production'?' selected':''}>Production</option></select></label>
        <label class="wide">Strategy Cluster<input type="text" name="cluster" maxlength="160" value="${esc(lbl(c.strategy_cluster))}"></label>
        <label class="wide">Format<input type="text" name="format" maxlength="80" value="${esc(lbl(c.format))}"></label></div>
      <p class="hf-note">The stage changes through the playbook flow (Codex), which makes a new Test ID.</p>
      <div class="hf-rf-act"><button class="btn small" type="submit">Save setup</button></div></form>`;
  }

  /* One-Reel dialog: every field (Add manually / All fields). */
  let R={edit:null,dirty:false};
  function readDialog(){
    let d=$('#hf-read');if(d)return d;
    d=document.createElement('dialog');d.id='hf-read';d.className='hf-dlg';d.setAttribute('aria-labelledby','hf-read-title');
    d.addEventListener('cancel',e=>{if(R.dirty&&!confirm('Discard the changes to this Reel?'))e.preventDefault();});
    d.addEventListener('close',()=>{R.edit=null;R.dirty=false;});
    d.addEventListener('input',()=>{R.dirty=true;});
    document.body.append(d);return d;
  }
  const pairHtml=(i,c='',p='')=>`<div class="hf-rf-pair"><label>Country<input type="text" name="geo_c${i}" value="${esc(c)}" autocomplete="off"${i===0&&!c?' placeholder="United States"':''}></label><label>%<input type="number" name="geo_p${i}" inputmode="decimal" min="0" max="100" step="any" value="${esc(p)}"></label></div>`;
  function readForm(x,later){
    const v=k=>x[k]==null?'':esc(x[k]);
    const numIn=(k,l,pct)=>`<label>${l}<input type="number" name="${k}" inputmode="decimal" min="0"${pct?' max="100"':''} step="any" value="${v(k)}"></label>`;
    const split=(g,b,val)=>`<label>${esc(b)}<input type="number" name="${g}:${esc(b)}" inputmode="decimal" min="0" max="100" step="any" value="${val==null?'':esc(val)}" aria-label="${esc(b)}, %"></label>`;
    const geo=Object.entries(x.geo||{});while(geo.length<3)geo.push(['','']);
    return `<form class="hf-rf" onsubmit="event.preventDefault();hfViews.saveReel(this)" novalidate>
      <div class="hf-rf-err" role="alert" hidden></div>
      <fieldset><legend>Reel</legend><div class="hf-rf-grid">
        <label>Reel #<input id="hf-rf-first" type="number" name="n" inputmode="numeric" min="1" step="1" value="${v('n')}" placeholder="Next"></label>
        <label class="wide">Reel link<input type="url" name="reel_url" value="${v('reel_url')}" placeholder="https://www.instagram.com/reel/…" autocomplete="off"></label>
        <label>Published<input type="date" name="published_at" value="${x.published_at?esc(String(x.published_at).slice(0,10)):''}"></label>
        ${later?`<label>EC id<input type="text" name="ec_id" maxlength="80" value="${v('ec_id')}"></label><label>RV id<input type="text" name="rv_id" maxlength="80" value="${v('rv_id')}"></label>`:''}
        <label class="wide">Desire tested<select name="desire"><option value="">Not tagged</option>${DESIRES.map(([k,l])=>`<option value="${k}"${x.desire===k?' selected':''}>${esc(l)}</option>`).join('')}</select><small>Decides the ICP: ICP-01 Reels vs alternative-desire Reels, same audience.</small></label>
      </div></fieldset>
      <fieldset><legend>Numbers</legend><div class="hf-rf-grid">${COUNTS.map(([k,l])=>numIn(k,l)).join('')}${numIn('skip_pct','Skip %',1)}${numIn('three_second_watch_pct','3-second watch %',1)}${numIn('avg_watch_seconds','Avg watch (s)')}</div></fieldset>
      <fieldset><legend>Audience <small>Instagram Insights, % of accounts reached</small></legend>
        <div class="hf-rf-grid"><label class="wide">Organic US %<input type="number" name="us_pct" inputmode="decimal" min="0" max="100" step="any" value="${v('us_pct')}"><small>Leave empty to use the United States row below.</small></label></div>
        <div class="hf-rf-sub">Top countries</div>
        <div class="hf-rf-geo">${geo.map(([c,p],i)=>pairHtml(i,c,p)).join('')}</div>
        <div><button class="btn small ghost" type="button" onclick="hfViews.addCountry(this)">Add a country</button></div>
        <div class="hf-rf-sub">Age</div><div class="hf-rf-grid tight">${AGES.map(b=>split('age',b,(x.age||{})[b])).join('')}</div>
        <div class="hf-rf-sub">Gender</div><div class="hf-rf-grid tight">${GENDERS.map(b=>split('gender',b,(x.gender||{})[b])).join('')}</div>
      </fieldset>
      <label>Note<textarea name="note" rows="2">${v('note')}</textarea></label>
      <div class="hf-rf-act"><button class="btn" type="submit">Save Reel</button><button class="btn ghost" type="button" onclick="hfViews.closeRead()">Cancel</button></div>
    </form>`;
  }
  function reelForm(n){
    if(!P.data)return;const rows=(P.data.read||{}).rows||[],x=n==null?{}:{...(rows.find(r=>r.n===n)||{})};
    R={edit:x,dirty:false};const d=readDialog(),t=testById(P.id)||{};
    d.innerHTML=`<div class="hf-dlg-head"><div><h2 id="hf-read-title">${x.n?`Reel #${esc(x.n)}`:'Add a Reel'} · ${esc(t.handle||P.id)}</h2><p>${esc(P.id)}. Fields left empty are cleared; saving re-scores the test.</p></div>
      <button class="hf-dlg-x" type="button" onclick="hfViews.closeRead()" aria-label="Close">×</button></div>
      <div class="hf-dlg-body">${readForm(x,P.camp.ofm_stage!=='account_qualification')}</div>`;
    if(!d.open)d.showModal();$('#hf-rf-first',d)?.focus();
  }
  async function saveReel(f){
    const fd=new FormData(f),get=k=>String(fd.get(k)??'').trim(),orig=R.edit||{},err=$('.hf-rf-err',f);
    const fail=m=>{err.textContent=m;err.hidden=false;err.scrollIntoView({block:'nearest'});return false;};
    const rows=(P.data.read||{}).rows||[],row={},n=get('n');
    if(n){if(!/^\d+$/.test(n)||+n<1)return fail('Reel # must be a whole number from 1.');row.n=+n;}
    if(orig.n)row.match_n=orig.n;
    if(row.n&&row.n!==orig.n&&rows.some(x=>x.n===row.n))return fail(`Reel #${row.n} is already in this test. Edit it instead, or pick another number.`);
    row.reel_url=get('reel_url');
    const pub=get('published_at');if(pub!==(orig.published_at?String(orig.published_at).slice(0,10):''))row.published_at=pub;
    for(const k of ['ec_id','rv_id','desire'])if(fd.has(k))row[k]=get(k);
    for(const [k,l,pct] of [...COUNTS,['skip_pct','Skip %',1],['three_second_watch_pct','3-second watch %',1],['avg_watch_seconds','Avg watch'],['us_pct','Organic US %',1]]){
      const s=get(k);if(s===''){row[k]='';continue;}
      if(Number.isNaN(+s)||+s<0)return fail(`${l} must be a number, 0 or more.`);if(pct&&+s>100)return fail(`${l} must be 100 or less.`);row[k]=+s;}
    const geo={};for(let i=0;fd.has('geo_c'+i);i++){const c=get('geo_c'+i),p=get('geo_p'+i);if(!c&&p==='')continue;
      if(!c||p==='')return fail('Each country needs both a name and a %.');if(Number.isNaN(+p)||+p<0||+p>100)return fail(`${c}: the % must be between 0 and 100.`);geo[c]=+p;}
    row.geo=geo;
    for(const [g,bs] of [['age',AGES],['gender',GENDERS]]){const o={};for(const b of bs){const p=get(g+':'+b);if(p==='')continue;
      if(Number.isNaN(+p)||+p<0||+p>100)return fail(`${words(g)} ${b}: the % must be between 0 and 100.`);o[b]=+p;}row[g]=o;}
    row.note=get('note');
    if(!orig.n&&!row.reel_url&&row.views===''&&row.reach==='')return fail('Add at least the Reel link, its views or its reach.');
    const btn=$('button[type=submit]',f);btn.disabled=true;btn.textContent='Saving…';
    const r=await post('/api/qualification-read/row',{test_id:P.id,row});
    btn.disabled=false;btn.textContent='Save Reel';
    if(r.error)return fail(r.error);
    R.dirty=false;$('#hf-read')?.close();say('Reel saved');await refreshPanel();
  }
  async function saveCard(f,n){
    const err=$('.hf-rf-err',f),fail=m=>{err.textContent=m;err.hidden=false;return false;},row={match_n:n};
    for(const i of $$('input[name]',f)){if(i.value.trim()===(i.dataset.orig||''))continue;const k=i.name,s=i.value.trim();
      if(k.endsWith('_id')){row[k]=s;continue;}
      if(s===''){row[k]='';continue;}
      if(Number.isNaN(+s)||+s<0)return fail(`${FIELD[k]} must be a number, 0 or more.`);if(k.endsWith('_pct')&&+s>100)return fail(`${FIELD[k]} must be 100 or less.`);row[k]=+s;}
    if(Object.keys(row).length===1)return;
    const btn=$('[type=submit]',f);btn.disabled=true;btn.textContent='Saving…';
    const r=await post('/api/qualification-read/row',{test_id:P.id,row});
    btn.textContent='Save';
    if(r.error){btn.disabled=false;return fail(r.error);}
    say(`Reel #${n} saved`);await refreshPanel();
  }

  /* Assign Reels from Zernio: live list per account (read-only), filters, multi-select. */
  let K={profile:null,days:90,q:'',data:null,sel:new Set()};
  function pickDialog(){
    let d=$('#hf-pick');if(d)return d;
    d=document.createElement('dialog');d.id='hf-pick';d.className='hf-dlg wide';d.setAttribute('aria-labelledby','hf-pick-title');
    document.body.append(d);return d;
  }
  async function pickReels(){K={profile:P.camp.profile_id,days:90,q:'',data:null,sel:new Set()};const d=pickDialog();drawPick(true);if(!d.open)d.showModal();await loadPick(false);}
  async function loadPick(fresh){K.data=null;drawPick(true);
    const r=await J(`/api/zernio/test-reels?profile=${encodeURIComponent(K.profile||'')}&days=${K.days}${fresh?'&fresh=1':''}`);K.data=r;drawPick(false);}
  function pickGrid(){
    const r=K.data||{},inTest=new Set((((P.data||{}).read||{}).rows||[]).map(x=>x.post_id).filter(Boolean)),qq=K.q.trim().toLowerCase();
    const posts=(r.posts||[]).filter(p=>!qq||String(p.caption||'').toLowerCase().includes(qq));
    if(r.error)return `<p class="hf-empty">${esc(r.error)}</p>`;
    if(!posts.length)return '<p class="hf-empty">No Reels in this period.</p>';
    return `<ul class="hf-pick-grid">${posts.map(p=>{const m=p.metrics||{},inn=inTest.has(p.id),on=K.sel.has(p.id);
      return `<li><label class="hf-pick-tile${inn?' in':''}${on?' on':''}"><input type="checkbox"${inn?' checked disabled':on?' checked':''} onchange="hfViews.pickToggle('${esc(p.id)}',this)">
        <span class="hf-pick-thumb">${p.thumbnail_url?`<img src="${esc(p.thumbnail_url)}" alt="" loading="lazy">`:''}${inn?'<em>In this test</em>':''}</span>
        <span class="hf-pick-meta"><b>${dshort(p.published_at)}</b><small>${fmt(m.views)} views · ${fmt(m.reach)} reach</small><small class="cap">${esc(String(p.caption||'').slice(0,80))}</small></span></label></li>`;}).join('')}</ul>`;
  }
  function pickFoot(){const n=K.sel.size;return `<span>${n} selected${K.data&&K.data.fetched_at?` · read from Zernio ${esc(String(K.data.fetched_at).slice(11,16))}`:''}</span><button class="btn" type="button"${n?'':' disabled'} onclick="hfViews.assignPicked(this)">Assign ${n||''} Reel${n===1?'':'s'}</button>`;}
  function drawPick(loading){
    const d=pickDialog(),r=K.data||{},t=testById(P.id)||{},accounts=r.accounts||[];
    d.innerHTML=`<div class="hf-dlg-head"><div><h2 id="hf-pick-title">Assign Reels from Zernio</h2><p>To ${esc(t.handle||P.id)} · ${esc(P.id)}. Views, reach and engagement fill in by themselves; organic US and the rest stay for you.</p></div>
        <button class="hf-dlg-x" type="button" onclick="hfViews.closePick()" aria-label="Close">×</button></div>
      <div class="hf-pick-bar">
        <label>Account<select onchange="hfViews.pickFilter('profile',this.value)">${(accounts.length?accounts:[{id:K.profile,handle:t.handle||K.profile}]).map(a=>`<option value="${esc(a.id)}"${a.id===K.profile?' selected':''}>${esc(a.handle?'@'+String(a.handle).replace(/^@/,''):a.id)}</option>`).join('')}</select></label>
        <label>Posted<select onchange="hfViews.pickFilter('days',+this.value)">${[7,30,90,180].map(n=>`<option value="${n}"${K.days===n?' selected':''}>Last ${n} days</option>`).join('')}</select></label>
        <label class="grow">Search captions<input type="search" value="${esc(K.q)}" oninput="hfViews.pickFilter('q',this.value)" autocomplete="off"></label>
        <button class="btn small ghost" type="button" onclick="hfViews.pickRefresh()">Refresh</button></div>
      <div class="hf-dlg-body" id="hf-pick-body">${loading?'<p class="hf-empty">Loading Reels from Zernio…</p>':pickGrid()}</div>
      <div class="hf-dlg-foot" id="hf-pick-foot">${pickFoot()}</div>`;
  }

  /* A short reason popup: quick picks or your own words; resolves with the text, or null when cancelled. */
  function askReason({title,lead,presets,confirm:label,danger}){
    return new Promise(done=>{
      let d=$('#hf-reason');if(!d){d=document.createElement('dialog');d.id='hf-reason';d.className='hf-dlg narrow';d.setAttribute('aria-labelledby','hf-reason-title');document.body.append(d);}
      d.innerHTML=`<form method="dialog" class="hf-reason" novalidate>
        <div class="hf-dlg-head"><div><h2 id="hf-reason-title">${esc(title)}</h2><p>${esc(lead)}</p></div><button class="hf-dlg-x" value="cancel" aria-label="Close">×</button></div>
        <div class="hf-dlg-body"><div class="hf-reason-picks">${presets.map(x=>`<button type="button" class="hf-pick-chip">${esc(x)}</button>`).join('')}</div>
          <label class="hf-tp-note">Reason<textarea name="reason" rows="3" maxlength="300" required></textarea></label><div class="hf-rf-err" role="alert" hidden></div></div>
        <div class="hf-dlg-foot"><span></span><span class="hf-tp-btns"><button class="btn small ghost" value="cancel">Cancel</button><button class="btn small${danger?' hf-danger-solid':''}" value="ok">${esc(label)}</button></span></div></form>`;
      const ta=$('textarea',d),err=$('.hf-rf-err',d);
      $$('.hf-pick-chip',d).forEach(b=>b.onclick=()=>{ta.value=b.textContent;ta.focus();});
      $('form',d).onsubmit=e=>{const v=(e.submitter||{}).value;if(v==='ok'&&!ta.value.trim()){e.preventDefault();err.textContent='Add a short reason.';err.hidden=false;ta.focus();}};
      d.onclose=()=>done(d.returnValue==='ok'?ta.value.trim():null);
      d.returnValue='';d.showModal();ta.focus();
    });
  }

  async function openTestPanel(id,focusDue){P.focusDue=!!focusDue;
    tab('campaigns');const sec=$('#s-campaigns');if(sec){sec.dataset.pane='reels';$$('.hf-subtabs button',sec).forEach(b=>b.classList.toggle('on',b.dataset.p==='reels'));}
    if(typeof selectCampaign==='function')selectCampaign(id);}
  // Reel tests open the panel instead of the old declared-state form; funnel and formal-repair tests keep their views.
  const _openCamp=window.openCampaign;
  if(typeof _openCamp==='function')window.openCampaign=async function(id,...a){
    const r=await _openCamp.call(this,id,...a);
    try{const c=typeof curCamp!=='undefined'?curCamp:null;if(c&&c.id===id&&isReelTest(c))await renderTestPanel(c);}catch(e){console.error('hf test panel',e);}
    return r;};

  /* ── REELS: drafting pipeline ── */
  const PIPE=[['active','All active'],['draft','Draft'],['review','In review'],['approved','Approved'],['in_progress','In progress'],['produced','Produced'],['published','Published']];
  function renderPipe(){
    const host=$('#hf-pipe');if(!host)return;const counts=(typeof WS_COUNTS!=='undefined'&&WS_COUNTS&&Object.keys(WS_COUNTS).length?WS_COUNTS:(S&&S.pipeline))||{},cur=$('#wsView')?.value||'active';
    host.innerHTML=PIPE.map(([k,l])=>`<button class="${cur===k?'on':''}" aria-pressed="${cur===k}" onclick="hfViews.openReels('${k}')">${esc(l)}<b>${fmt(counts[k]||0)}</b></button>`).join('')+
      `<details class="hf-more"><summary>More</summary><div><button onclick="hfViews.openReels('archived')">Archived <b>${fmt(counts.archived||0)}</b></button><button onclick="hfViews.openReels('trash')">Trash <b>${fmt(counts.trash||0)}</b></button></div></details>`;
  }
  function enhanceCards(){
    if(typeof WS_CARDS==='undefined')return;
    $$('#wsList .ws-card').forEach(btn=>{const c=WS_CARDS.find(x=>x.id===btn.dataset.ec);if(!c||btn.dataset.hf)return;btn.dataset.hf='1';
      const req=c.required_variant_count||3,slots=Array.from({length:Math.max(req,1)},(_,i)=>`<i class="${i<c.published_variant_count?'pub':i<c.qa_passed_count?'qa':i<c.produced_count?'prod':''}"></i>`).join('');
      btn.innerHTML=`<span class="hf-ec-top">${chip(c.lifecycle==='published'?'PASS':c.lifecycle==='review'?'WAIT':'SETUP',words(c.lifecycle||'draft'))}<span class="hf-ec-cl">${esc(c.strategy_cluster||'—')}</span></span>
        <b class="hf-ec-title">${esc(String(c.title||c.id).replace(/\s*\[[^\]]*\]\s*$/,''))}</b>
        <small class="hf-ec-meta">${esc(words(String(c.format||'').replaceAll('-','_'))||'Format unset')} · ${esc(c.id)}</small>
        <span class="hf-ec-rv" title="${c.produced_count} produced · ${c.qa_passed_count} QA passed · ${c.published_variant_count} published of ${req}"><span class="slots">${slots}</span><small>${c.published_variant_count}/${req} published</small></span>
        <small class="hf-ec-test">${c.test_ids?.length?esc(c.test_ids.join(', ')):'Not assigned to a test'}</small>`;});
  }
  function enhanceEditor(){
    const ctl=$('#wsEditor .ws-head .ws-controls');if(!ctl||$('.hf-codex',ctl)||typeof WS_CARD==='undefined'||!WS_CARD||!WS_CARD.id)return;
    ctl.insertAdjacentHTML('afterbegin',codexBtn({ec:WS_CARD.id},'Copy EC for Codex','btn small ghost'));
  }

  /* ── ACCOUNTS: the playbook's account model. Mode = account condition (Build → Healthy, Repair, Scale); job = Tester
     until Stage A passes, then Production; at most 3 active clusters. Actions call the original functions. ── */
  const MODE_HINT={Build:'New or unscored account: qualification only',Healthy:'Qualified: Stage A, production and one challenger',Repair:'Formal 7-day US repair',Scale:'Adding volume to a proven line'};
  const origAccountRow=window.accountRow;
  function accountRowHF(a,archived){
    if(archived&&typeof origAccountRow==='function')return origAccountRow(a,archived);
    const SS=S&&S.accounts?S:LAST_S,o=(SS&&SS.accounts||[]).find(x=>x.id===a.id)||{},t=a.active_test||{},m=a.mapping||{},integ=m.integrity||{},ok=!!integ.ok,id=esc(a.id);
    const handle=a.ig_handle?'@'+String(a.ig_handle).replace(/^@/,'').replace(/\s*\(.*$/,''):(o.handle||a.label||a.id),mode=o.mode||(t.stage==='account_qualification'?'Build':'Healthy'),job=o.job||'Tester';
    const accountFailed=!!(a.owner_qualification_controls&&a.qualification_failure),routeDue=o.bio_link_required!==false;
    const fs=a.fresh_setup_summary||{},cd=fs.cooldown||{},missing=(fs.missing||[]).length,notReady=!!(fs.enrolled&&!fs.qualification_ready);
    const ast=a.account_status,astBad=ast&&ast.value&&ast.value!=='ok';
    // one state, one colour, one sentence
    const st=accountFailed?['bad','Failed','Qualification failed by your decision']
      :t.id?[t.gate_status==='PASS'?'ok':['BELOW_TARGET','FAIL','INVALID'].includes(String(t.gate_status||'').toUpperCase())?'bad':'run','Testing',o.next_action_label||words(t.next_action)||'Test running']
      :notReady?['mid','Setting up',missing?`${missing} setup item${missing>1?'s':''} left`:cd.remaining_hours>0?`Cooldown: ${Math.ceil(cd.remaining_hours)} h left`:'Finish the setup checklist']
      :!fs.enrolled&&!fs.qualification_ready&&!fs.exempt?['mid','Not enrolled','Start the setup checklist']
      :['idle','Ready','No test yet: start one'];
    const primary=accountFailed?''
      :t.id?`<button type="button" class="hf-ac-btn pri" onclick="hfViews.openTest('${esc(t.id)}')">Open test</button>`
      :(notReady||(!fs.enrolled&&!fs.qualification_ready&&!fs.exempt))?`<button type="button" class="hf-ac-btn pri" onclick="openAccountSetup('${id}')">Setup checklist</button>`
      :`<button type="button" class="hf-ac-btn pri" onclick="startAccountTest('${id}')">New test</button>`;
    const route=ok?`<span class="hf-ac-route ok">${svg('pass',12)} Route verified</span>`
      :!routeDue?`<span class="hf-ac-route">Bio link comes with Stage A</span>`
      :`<button type="button" class="hf-ac-route warn" onclick="openAccountForm('${id}')" title="${esc((integ.issues||['Route not mapped']).join(' · '))}">${svg('alert',12)} Map route</button>`;
    return `<article class="account-admin-row hf-acct hf-ac2 st-${st[0]}" aria-label="${esc(handle)}">
      <header class="hf-ac-head"><span class="hf-ac-av" aria-hidden="true">${esc(handle.replace(/^@/,'').charAt(0).toUpperCase()||'?')}</span>
        <div class="hf-ac-id"><b${accountFailed?' class="struck"':''}>${esc(handle)}</b><small>${esc(a.label||'')}${a.label?' · ':''}${esc(words(a.platform||''))}</small></div>
        <span class="hf-ac-state">${esc(st[1])}</span></header>
      <p class="hf-ac-line">${esc(st[2])}${astBad?` <span class="hf-ac-warn">· Account Status: ${esc(ast.value)}</span>`:''}</p>
      ${t.id?`<button type="button" class="hf-ac-test" onclick="hfViews.openTest('${esc(t.id)}')"><span><small>Active test</small><b>${esc(t.id)} · ${esc(words(t.stage))}</b></span>${chip(t.gate_status)}</button>`:''}
      <div class="hf-ac-tags"><span title="${esc(MODE_HINT[mode]||'')}">${esc(mode)}</span><span>${esc(job)}</span><span title="Max 3 active clusters per account, challengers included">${o.slots_used!=null?fmt(o.slots_used):'—'}/${fmt(o.slots_limit||3)} clusters</span>${route}</div>
      <footer class="hf-ac-foot">${primary}<button type="button" class="hf-ac-btn" onclick="openAccountForm('${id}')">Edit</button>
        <details class="hf-ac-more"><summary aria-label="More actions for ${esc(handle)}">More</summary><div class="hf-ac-menu" role="menu">
          <button type="button" role="menuitem" onclick="openAccountSetup('${id}')">Setup checklist</button>
          <button type="button" role="menuitem" onclick="hfViews.accountStatus('${id}','${esc(a.ig_handle||a.label||id)}')">Account Status${astBad?' ⚠':''}</button>
          ${t.id?`<button type="button" role="menuitem" onclick="startAccountTest('${id}')" ${accountFailed?'disabled':''}>New test</button>`:''}
          <small class="hf-ac-mid">ID <code>${id}</code></small>
          ${a.owner_qualification_controls&&!accountFailed?`<button type="button" role="menuitem" class="danger" onclick="hfViews.failQualification('${id}')">Fail qualification</button>`:''}
          <button type="button" role="menuitem" class="danger" onclick="hfViews.discardAccount('${id}','${esc(handle)}')">Discard account</button></div></details></footer></article>`;
  }
  function renderAccounts(){
    if(typeof ACCOUNTS==='undefined'||!ACCOUNTS||!ACCOUNTS.accounts)return;
    const s=ACCOUNTS.summary||{},list=$('#accountlist'),sum=$('#accountsummary');
    if(sum)sum.innerHTML=`<div class="hf-stats">${[['Active',fmt(s.active||0)],['Instagram',fmt(s.instagram||0)],['Routes verified',`${fmt(s.mapped||0)} / ${fmt(s.active||0)}`],['With a test',`${fmt(s.with_test||0)} / ${fmt(s.active||0)}`]].map(([k,v])=>`<div><small>${k}</small><b>${v}</b></div>`).join('')}</div>
      <p class="hf-acct-legend">Mode is the account's condition (Build → Healthy, or Repair / Scale). Job is Tester until Stage A passes, then Production. At most 3 active clusters per account.</p>`;
    if(list&&ACCOUNTS.accounts.length)list.innerHTML=ACCOUNTS.accounts.map(a=>accountRowHF(a,false)).join('');
  }
  if(typeof origAccountRow==='function')window.accountRow=accountRowHF;
  document.addEventListener('click',e=>{document.querySelectorAll('.hf-ac-more[open]').forEach(d=>{if(!d.contains(e.target))d.open=false;});});

  /* ── FUNNEL: retire the AdsPower Insights prompts (post stats come from Zernio via Codex; owner 2026-10-13). ── */
  function scrubFunnel(){
    const sec=$('#s-funnel');if(!sec)return;
    $$('span,button,a,div',sec).forEach(el=>{const t=el.textContent||'';if(el.children.length<=1&&t.length<60&&/AdsPower/i.test(t))el.classList.add('hf-hide');});
    const w=document.createTreeWalker(sec,NodeFilter.SHOW_TEXT);let n;
    while((n=w.nextNode())){const v=n.nodeValue;if(/insights scan/i.test(v))n.nodeValue=v.replace(/\s*Run an Insights scan\.?/i,'').replace(/run an Insights scan/i,'No data yet');}
  }

  /* ── Mount: build each view once; the original panels move under Details / sub-tabs. ── */
  function mountToday(){
    const sec=$('#s-control');if(!sec||$('#hf-today'))return;
    const shell=$('.control-shell',sec),host=document.createElement('div');host.id='hf-today';host.className='hf-today';host.innerHTML='<div class="hf-card hf-empty">Loading the current state…</div>';
    const det=document.createElement('details');det.className='hf-legacy';det.innerHTML='<summary>Account panels, factories and destinations</summary>';
    if(shell){shell.before(host);host.after(det);det.append(shell);}else sec.append(host);
  }
  function mountTests(){
    const sec=$('#s-campaigns');if(!sec||$('#hf-board'))return;
    const card=$(':scope>.card',sec),btn=$('#newcampbtn'),head=$(':scope>.hf-head .hf-head-actions',sec);
    if(btn&&head){btn.classList.remove('green');btn.classList.add('primary');btn.textContent='New test';head.append(btn);}
    const bar=document.createElement('div');bar.className='hf-subtabs';bar.setAttribute('role','tablist');
    bar.innerHTML='<button role="tab" data-p="reels" class="on">Reel tests</button><button role="tab" data-p="carousel">Carousels</button><button role="tab" data-p="usr">USR packages</button>';
    const pane=p=>{const el=document.createElement('div');el.className='hf-pane';el.dataset.pane=p;return el;};
    const reels=pane('reels'),car=pane('carousel'),usr=pane('usr');
    const board=document.createElement('div');board.id='hf-board';board.className='hf-board';board.innerHTML='<div class="hf-card hf-empty">Loading tests…</div>';
    [$('#newcampform'),board,$('#campdetail'),$('#camplegacy'),$('#camparchived')].forEach(n=>{if(n)reels.append(n);});
    const ct=document.createElement('div');ct.id='hf-carousel-tests';car.append(ct);renderCarouselTests();
    const lane=$('#carouselQualificationLane');if(lane)car.append(lane);
    const u=$('details.attnbox',sec);if(u){u.open=true;usr.append(u);}
    if(card){card.before(bar,reels,car,usr);card.classList.add('hf-hide');}else sec.append(bar,reels,car,usr);
    sec.dataset.pane='reels';
    bar.onclick=e=>{const p=e.target.closest('button')?.dataset.p;if(!p)return;if(p!=='reels'){panelRequest++;P.id=null;if(typeof campOpenRequest!=='undefined')campOpenRequest++;window.hfTestManagement?.unmount();}sec.dataset.pane=p;$$('button',bar).forEach(b=>b.classList.toggle('on',b.dataset.p===p));};
  }
  function mountReels(){
    const sec=$('#s-create');if(!sec||$('#hf-pipe'))return;
    const shell=$('.ws-shell',sec),pipe=document.createElement('div');pipe.id='hf-pipe';pipe.className='hf-pipebar';pipe.setAttribute('role','toolbar');pipe.setAttribute('aria-label','Reel pipeline');
    const guide=document.createElement('div');guide.className='hf-guide';
    guide.innerHTML=`<details><summary>Qualification + Stage A: direct copy</summary><ul><li>Pick 3 distinct market Reels in one Cluster × Format.</li><li>Copy each source's full Hook → Situation, Trigger, Action, Question → Payoff.</li><li>Change only Scarlett, the outfit and the setting.</li><li>3 shared presentation RVs per EC (e.g. control, caption A, caption B).</li></ul></details>
      <details><summary>Stage B: fresh episodes</summary><ul><li>70% reference-led, 20% coherent remix, 10% original.</li><li>New story = new EC/RV1; same story, new Hook = RV2.</li><li>One Reel per fresh EC in daily production; variants only for a declared test.</li></ul></details>
      <details><summary>US signals (Scarlett's audit)</summary><ul><li>Situation: a recognizable US moment (Starbucks drive-through, Target run, campus, gym, parking lot).</li><li>Trigger: a concrete event (a cashier flirts, a classmate asks for her number), not an opinion in a car.</li><li>The US package changes only Outfit, Background and Presentation; language, music and CTA come from the source Reel.</li></ul></details>
      <details><summary>Finished Reel review</summary><ul><li>Opening: the first moment shows a specific situation or question.</li><li>Script: lines and reactions progress; Scarlett notices a cue.</li><li>Payoff: delivered clearly on first watch, with a reason to visit her profile.</li><li>Optional: one believable value drop for a second watch.</li></ul></details>`;
    if(shell)shell.before(pipe,guide);
  }

  async function refresh(){S=null;await load();renderToday();renderBoard();renderPipe();renderAccounts();}
  window.hfViews={refresh,copyCodex,saveReel,reelForm,pickReels,
    polarisWindow(k){POLW=k;try{localStorage.setItem('hf-polaris-window',k);}catch(_){}
      $$('.hf-pol-win button').forEach(b=>{const on=b.getAttribute('onclick').includes(`'${k}'`);b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);});
      const h=$('#hf-polaris');if(h)h.innerHTML='<p class="hf-empty">Reading…</p>';renderPolaris();},
    async editCard(id){const cd=(S.parent_review||{}).cards||{},all=[cd.icp,cd.pos,cd.bc,...(cd.drafts||[])].filter(Boolean),c=all.find(x=>x.id===id);if(!c)return;
      const fields=((cd.framework||{})[c.kind])||[],refine=c.status==='locked';
      const v=await cardDialog(c,fields,refine);if(!v)return;
      await parentAction({action:'card_save',id,fields:v.fields,note:v.note,name:v.name},`${id} saved`);},
    async editPair(){const cd=(S.parent_review||{}).cards||{},pr=cd.pair||{},icp=(cd.icp||{}).id,pos=(cd.pos||{}).id;
      const c={id:`${icp} × ${pos}`,name:'',fields:{chain:pr.chain||[],role_fit:pr.role_fit||'',weakest_arrow:pr.weakest_arrow||'',challenger:pr.challenger||''}};
      const v=await cardDialog(c,((cd.framework||{}).PAIR)||[],false);if(!v)return;
      await parentAction({action:'pair_save',icp,pos,fields:v.fields},'Pair saved');},
    async lockPair(icp,pos){if(!confirm(`Approve and lock ${icp} + ${pos} together? After this, ${icp} only takes refinements and any Position change is ${pos.replace(/\d+$/,'02')}.`))return;
      await parentAction({action:'pair_lock',icp,pos},`${icp} + ${pos} locked`);},
    async bcCheck(key,el){const bc=(((S.parent_review||{}).cards)||{}).bc;if(!bc)return;const checks={...(bc.checks||{}),[key]:el.checked};
      el.disabled=true;const r=await post('/api/business-state',{action:'bc_checks',id:bc.id,checks});el.disabled=false;
      if(r.error){el.checked=!el.checked;say(r.error,'err');return;}bc.checks=checks;say('Saved');},
    async lockBC(id){const bc=(((S.parent_review||{}).cards)||{}).bc;if(!confirm(`Lock ${id}? Then ICP + Position + Brand Core are the locked parent layers.`))return;
      await parentAction({action:'bc_lock',id,checks:(bc||{}).checks||{}},`${id} locked`);},
    async openBridge(accountId){tab('bridge');
      const pg=(((S&&S.accounts)||[]).find(a=>a.id===accountId)||{}).bridge_pages?.[0];
      for(let i=0;i<40&&!$('#hfBridge [data-act="new-page"], #hfBridge [data-act="pick"]');i++)await new Promise(r=>setTimeout(r,150));
      if(pg){const b=$(`#hfBridge [data-act="pick"][data-id="${CSS.escape(pg.page_id)}"]`);if(b){b.click();b.scrollIntoView({block:'nearest'});return;}}
      const nb=$('#hfBridge [data-act="new-page"]')||$('#s-bridge [data-act="new-page"]');if(!nb){say('Open Bridge links once it has loaded, then create the page','err');return;}
      nb.click();await new Promise(r=>setTimeout(r,60));const sel=$('#new-page-account');if(sel){sel.value=accountId;}$('#new-page-name')?.focus();},
    async startParent(kind,override){const v=await parentDialog(kind,override);if(!v)return;
      await parentAction({action:'parent_start',kind:v.kind,reason:v.reason,evidence:v.evidence,override:!!override},'New version started: write its card, then freeze it');},
    async freezeParent(id){if(!confirm(`Freeze ${id} and make it active? New tests use it and Gate 3 restarts for it; healthy accounts, the Face, old evidence and production winners stay.`))return;
      await parentAction({action:'parent_freeze',id},`${id} is now active`);},
    async cancelParent(id){if(!confirm(`Cancel ${id}? The current pair stays active.`))return;await parentAction({action:'parent_cancel',id},'Cancelled');},
    async refineICP(){const pr=(S.parent_review||{}).pair||{};
      const note=await askReason({title:`Log an ${pr.icp||'ICP'} refinement`,lead:'Same Adult market and Core desire; owned evidence only sharpened its language, context details, triggers or objections. No new version.',
        presets:['Sharper language','New context details','New trigger','New objection'],confirm:'Log refinement'});
      if(note==null)return;await parentAction({action:'parent_refine',note},'Refinement logged');},
    ctAdd(id,form){const row={};for(const [key,,type] of CT_FIELDS){const x=form.elements[key].value.trim();if(!x)continue;
        row[key]=type==='number'?Number(x):type==='datetime-local'?new Date(x).toISOString():x;}row.organic=true;
      return ctSave({test_id:id,post:row},'Post saved');},
    ctRemove(id,pid){if(confirm('Remove this post row?'))return ctSave({test_id:id,remove_id:pid},'Post removed');},
    ctCheck(id,key,on){return ctSave({test_id:id,validation:{[key]:on}},'Check saved');},
    ctBaseline(id){const x=prompt('Reach of the 9 comparable carousels before this Test (comma separated, at 7 days):');if(x==null)return;
      const vals=x.split(/[\s,;]+/).filter(Boolean).map(Number);if(vals.some(n=>!isFinite(n))){say('Numbers only','err');return;}
      return ctSave({test_id:id,baseline_posts:vals},'Baseline saved');},
    apSign(){const rules={};$$('#hf-autopilot [data-rule]').forEach(i=>{rules[i.dataset.rule]=rules[i.dataset.rule]||{};rules[i.dataset.rule][i.dataset.key]=i.type==='checkbox'?i.checked:Number(i.value);});
      return apPost({action:'sign',rules,words:($('#hf-ap-words')||{}).value||''},'Rules signed: the autopilot is live');},
    apUnsign(){if(confirm('Put the autopilot back in preview? It stops deciding.'))return apPost({action:'unsign'},'Autopilot back in preview');},
    apAnswer(n){const v=(($('#hf-ap-a-'+n)||{}).value||'').trim();if(!v){say('Write your answer first','err');return;}return apPost({action:'answer',n,text:v},'Answer saved');},
    apRun(){return apPost({action:'run'},'Autopilot ran');},
    apMode(on){const body={action:'mode',daily_spend_usd:Number(($('#hf-ap-day-usd')||{}).value||0),jobs_per_day:Number(($('#hf-ap-day-jobs')||{}).value||0)};
      if(on!==null){if(!on&&!confirm('Turn Autopilot mode off? Alerts go back to the dashboard only.'))return;body.on=on;}
      return apPost(body,on===true?'Autopilot mode on: Slack only for edge cases':on===false?'Autopilot mode off':'Limits saved');},
    apSlack(){const v=(($('#hf-ap-hook')||{}).value||'').trim();if(!v){say('Paste the webhook URL first','err');return;}return apPost({action:'slack',webhook:v},'Slack connected');},
    apSlackTest(){return apPost({action:'slack_test'},'Test message sent to Slack');},
    apLessonsReviewed(){return apPost({action:'lessons_reviewed'},'Lessons marked reviewed');},
    apCostRow(){return apCostRowTpl;},
    apCostsSave(){const items=Array.from($$('#hf-ap-costs .hf-ap-cost')).map(r=>({name:r.querySelector('[data-f=name]').value.trim(),usd_month:Number(r.querySelector('[data-f=usd_month]').value||0),kind:r.querySelector('[data-f=kind]').value})).filter(x=>x.name);
      return apPost({action:'costs',items},'Costs saved; the next autopilot run counts them');},
    boardFilter(k){BF=k;try{localStorage.setItem('hf-test-filter',k);}catch(_){}renderBoard();},
    async failTest(){const t=testById(P.id)||{};
      const reason=await askReason({title:S?.owner_workflow_corrections?`Fail Test ${P.id}`:`Mark ${t.handle||P.id} failed`,lead:S?.owner_workflow_corrections?'This fails this Test only. Account qualification, role and history remain separate.':'It leaves Today and shows under Failed on the Tests page, with this reason. Its Reels and numbers are kept.',
        presets:['Reach too low','Organic US too low','Account restricted','Account banned','Wrong setup'],confirm:'Mark failed',danger:true});
      if(reason==null)return;const r=await post('/api/campaign',{action:'fail',id:P.id,reason});
      if(r.error){say(r.error,'err');return;}say('Test marked failed');await refreshPanel();},
    async unfailTest(){if(!confirm('Undo "failed"? The test returns to its current workflow status.'))return;
      const r=await post('/api/campaign',{action:'unfail',id:P.id});if(r.error){say(r.error,'err');return;}say('Failed mark removed');await refreshPanel();},
    async failQualification(id){
      const a=(typeof ACCOUNTS!=='undefined'&&ACCOUNTS.accounts||[]).find(a=>a.id===id);
      if(!a?.owner_qualification_controls||!a.qualification_revision){say('Reload Accounts before making this account decision','err');return;}
      const reason=await askReason({title:`Fail qualification for ${a.ig_handle||a.label||id}`,lead:'This is an account-level decision. Test history, results and roles are retained. New qualification work stays blocked.',presets:[],confirm:'Fail account qualification',danger:true});
      if(reason==null)return;const r=await post('/api/accounts',{action:'fail_qualification',profile_id:id,reason,expected_revision:a.qualification_revision});
      if(r.error){say(r.error,'err');return;}say('Account qualification marked failed');if(typeof loadAccounts==='function')await loadAccounts();S=null;await load();renderToday();renderBoard();},
    async nextSteps(fresh){const box=$('#hf-next-steps');if(!box)return;
      let d;try{d=await (await fetch('/api/next-steps'+(fresh?'?fresh=1':''),{credentials:'same-origin'})).json();}catch(e){d={error:String(e)};}
      const body=box.querySelector('.hf-empty,.hf-ns');if(d.error){if(body)body.outerHTML=`<div class="hf-empty">Could not load the next steps (${esc(d.error)}).</div>`;return;}
      const all=[];(d.tests||[]).forEach(g=>(g.steps||[]).forEach(s=>all.push({...s,handle:g.handle,where:`${g.handle?g.handle+' · ':''}${g.test_id} · ${String(g.stage||'').replace(/_/g,' ')}`})));
      [['portfolio','Portfolio'],['production','Production'],['lanes','Lanes']].forEach(([k,l])=>(d[k]||[]).forEach(s=>all.push({...s,where:s.test_id||l})));
      all.sort((a,b)=>a.priority-b.priority);
      const rows=all.slice(0,10).map(s=>`<li class="hf-ns-row${s.action?' act':''}"><span class="hf-ns-p">P${s.priority}</span><span class="hf-ns-t"><b>${esc(s.title)}</b><small>${s.action?esc(s.why||''):`${esc(s.where)} · ${esc(s.why||'')}`}</small>${s.needs_owner&&!s.action?`<em>You decide: ${esc(s.needs_owner)}</em>`:''}</span>${s.action?(s.action.kind==='open_accounts'?`<button class="btn small primary hf-ns-btn" type="button" onclick="tab('accounts')">${esc(s.action.label||'Open Accounts')}</button>`:`<button class="btn small primary hf-ns-btn" type="button" onclick="window.hfTestPopup&&hfTestPopup.open('${esc(s.action.test_id)}',null,'${esc(s.action.kind)}')">${esc(s.action.label||'Open')}</button>`):''}</li>`).join('');
      const eco=d.economics&&d.economics.status==='ready'?`<p class="hf-ns-eco">Scale plan: ${fmt(d.economics.required_production_accounts)} Production accounts, ${fmt(d.economics.required_reels_month)} Reels/month for $${fmt(d.economics.target_monthly_net)}.</p>`:'';
      const E=d.engine||{};const eng=E.mode?`<p class="hf-ns-eng"><b>${E.mode==='ramp_up'?'Ramp-up':'Steady'}</b> · ${esc(E.qualified)} of ${esc(E.target)} accounts qualified (${esc(E.target_source)}) · ${esc(E.stage_a_running)} Stage A running · ${esc(E.production_accounts)} in Production${(E.qualifying||[]).length?` · qualifying: ${esc(E.qualifying.join(', '))}`:''}</p>`:'';
      const html=`<div class="hf-ns">${eng}${rows?`<ol class="hf-ns-list">${rows}</ol>`:'<div class="hf-empty">Nothing waiting.</div>'}${all.length>10?`<p class="hf-ns-more">+${all.length-10} more (ask Dot for the full list)</p>`:''}${eco}</div>`;
      if(body)body.outerHTML=html;},
    async accountStatus(id,handle){
      const v=await askReason({title:`Account Status for ${handle}`,lead:'Open Instagram Settings > Account Status on this account and pick what it shows. A restriction makes its Tests INVALID (not a creative result) and starts Formal Repair.',
        presets:['ok','restricted','action blocked','shadowbanned','disabled','checkpoint'],confirm:'Record status'});
      if(v==null)return;const r=await post('/api/accounts',{action:'account_status',profile_id:id,value:v.split(/[:\n]/)[0].trim()});
      if(r.error){say(r.error,'err');return;}say(`Account Status recorded for ${handle}`);if(typeof loadAccounts==='function')loadAccounts();},
    async discardAccount(id,handle){
      const reason=await askReason({title:`Discard ${handle}`,lead:"For an account that failed. It and its tests leave the dashboard; its evidence is kept and Restore (under Archived accounts) brings it back.",
        presets:['Banned','Restricted','Failed qualification','Lost access'],confirm:'Discard account',danger:true});
      if(reason==null)return;const r=await post('/api/accounts',{action:'discard',profile_id:id,reason});
      if(r.error){say(r.error,'err');return;}say(`${handle} discarded`);if(typeof loadAccounts==='function')loadAccounts();S=null;await load();renderToday();renderBoard();},
    closeRead(){if(R.dirty&&!confirm('Discard the changes to this Reel?'))return;R.dirty=false;$('#hf-read')?.close();},
    addCountry(btn){const box=btn.closest('fieldset').querySelector('.hf-rf-geo'),i=box.querySelectorAll('.hf-rf-pair').length;
      if(i>=12)return;box.insertAdjacentHTML('beforeend',pairHtml(i));box.lastElementChild.querySelector('input').focus();},
    saveCard,
    async removeReel(n,btn){if(!confirm(`Remove Reel #${n} from this test? The previous read stays in the history.`))return;
      if(btn)btn.disabled=true;const r=await post('/api/qualification-read/row',{test_id:P.id,delete:n});
      if(r.error){say('Could not remove the Reel: '+r.error,'err');if(btn)btn.disabled=false;return;}say(`Reel #${n} removed`);await refreshPanel();},
    loadEmbed(btn,code){const f=document.createElement('iframe');f.src=`https://www.instagram.com/reel/${encodeURIComponent(code)}/embed/`;
      f.title='Instagram Reel';f.loading='lazy';f.allow='autoplay; encrypted-media; picture-in-picture';f.setAttribute('allowfullscreen','');btn.replaceWith(f);},
    async syncReels(btn){btn.disabled=true;btn.textContent='Updating…';const r=await post('/api/qualification-read/sync',{test_id:P.id});
      btn.disabled=false;btn.textContent='Update from Zernio';
      if(r.error){say(r.error,'err');return;}say(r.changed?`Updated ${r.updated} Reel${r.updated===1?'':'s'} from Zernio${r.frozen?` · ${r.frozen} frozen at 48h`:''}`:'Already up to date');await refreshPanel();},
    async decide(value){const t=testById(P.id)||{},basis=($('#hf-dec-basis')||{}).value||'';
      if(!confirm(value?`${DEC_LABEL[value]} for ${t.handle||P.id}? This overrides the KPIs.`:'Undo your call? The test goes back to its numbers.'))return;
      const r=await post('/api/qualification-read/decision',{test_id:P.id,value,basis});
      if(r.error){say(r.error,'err');return;}say(value?'Saved: '+DEC_LABEL[value]:'Your call is undone');await refreshPanel();},
    editNumbers(on){P.nums=!!on;drawPanel();if(on)$('.hf-nums input')?.focus();},
    async saveNumbers(f){const fd=new FormData(f),err=$('.hf-rf-err',f),o={};
      for(const [k,l,hi] of [['combined_reach','Combined reach',1e9],['usr','Organic US %',100],['pvr','PVR %',100]]){if(!fd.has(k))continue;const v=String(fd.get(k)).trim();if(v==='')continue;
        if(Number.isNaN(+v)||+v<0||+v>hi){err.textContent=`${l} must be between 0 and ${hi===100?100:'any positive number'}.`;err.hidden=false;return;}o[k]=+v;}
      if(!Object.keys(o).length){err.textContent='Type at least one number, or use the Reels\' numbers.';err.hidden=false;return;}
      o.basis=String(fd.get('basis')||'').trim();
      const r=await post('/api/qualification-read/override',{test_id:P.id,override:o});
      if(r.error){err.textContent=r.error;err.hidden=false;return;}P.nums=false;say('Numbers saved');await refreshPanel();},
    async clearNumbers(){if(!confirm("Go back to the numbers the Reels add up to?"))return;
      const r=await post('/api/qualification-read/override',{test_id:P.id,override:null});if(r.error){say(r.error,'err');return;}P.nums=false;say('Back to the Reels\' numbers');await refreshPanel();},
    async setCheck(k,el){const c=P.camp,v={...(c.ofm_validation||{}),[k]:el.checked};el.disabled=true;
      const r=await post('/api/campaign',{action:'update',id:c.id,patch:{ofm_validation:v}});el.disabled=false;
      if(r.error){el.checked=!el.checked;say(r.error,'err');return;}c.ofm_validation=v;say('Saved');},
    editSetup(on){P.setup=!!on;drawPanel();},
    async saveSetup(f){const fd=new FormData(f),c=P.camp,err=$('.hf-rf-err',f);
      const cl=String(fd.get('cluster')||'').trim(),fo=String(fd.get('format')||'').trim();
      const patch={account_role:fd.get('account_role'),
        strategy_cluster:cl===lbl(c.strategy_cluster)?c.strategy_cluster:{...(typeof c.strategy_cluster==='object'&&c.strategy_cluster||{}),label:cl},
        format:fo===lbl(c.format)?c.format:{...(typeof c.format==='object'&&c.format||{}),label:fo}};
      const r=await post('/api/campaign',{action:'update',id:c.id,patch});
      if(r.error){err.textContent=r.error;err.hidden=false;return;}P.setup=false;say('Setup saved');await refreshPanel();},
    closePick(){$('#hf-pick')?.close();},
    pickFilter(k,v){K[k]=v;if(k==='q'){const b=$('#hf-pick-body');if(b&&K.data)b.innerHTML=pickGrid();return;}if(k==='profile')K.sel=new Set();loadPick(false);},
    pickRefresh(){loadPick(true);},
    pickToggle(id,el){if(el.checked)K.sel.add(id);else K.sel.delete(id);el.closest('.hf-pick-tile')?.classList.toggle('on',el.checked);const f=$('#hf-pick-foot');if(f)f.innerHTML=pickFoot();},
    async assignPicked(btn){btn.disabled=true;btn.textContent='Assigning…';
      const r=await post('/api/qualification-read/assign',{test_id:P.id,profile_id:K.profile,post_ids:[...K.sel]});
      if(r.error){btn.disabled=false;btn.textContent='Assign';say(r.error,'err');return;}
      $('#hf-pick')?.close();say(`Assigned ${r.added} Reel${r.added===1?'':'s'}${r.updated?` · ${r.updated} refreshed`:''}`);await refreshPanel();},
    async mapRoute(id){tab('accounts');for(let i=0;i<30&&!(typeof ACCOUNTS!=='undefined'&&ACCOUNTS&&(ACCOUNTS.accounts||[]).some(a=>a.id===id));i++)await new Promise(r=>setTimeout(r,100));
      if(typeof openAccountForm==='function'){openAccountForm(id);$('#accountform')?.scrollIntoView({behavior:'smooth',block:'start'});}},
    async doneTask(id,btn){if(btn)btn.disabled=true;const r=await fetch('/api/operating-state/task',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})}).then(x=>x.json()).catch(()=>({error:'network'}));
      if(r.error){say('Could not close the task','err');if(btn)btn.disabled=false;return;}say('Task done');refresh();},
    openTest(id,focusDue){openTestPanel(id,focusDue);},
    openProduction(key){openProduction(key);},
    funnelPeriod(k){if(!['7','30','all','custom'].includes(k))return;FPD.period=k;renderToday();renderFunnelPage();if(k!=='custom')loadFunnel();},
    funnelAccount(v){FPD.account=v;drawFunnel();},
    funnelCustom(f){const a=f.from.value,b=f.to.value,err=$('.hf-fp-err',f),today=fpDay(0);
      const valid=v=>/^\d{4}-\d{2}-\d{2}$/.test(v)&&!Number.isNaN(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
      const msg=!valid(a)||!valid(b)?'Choose valid start and end dates':a>b?'The start is after the end':b>today?'The end is in the future':(Date.parse(b)-Date.parse(a))/864e5+1>400?'Choose 400 days or fewer':'';
      if(msg){err.textContent=msg;return;}err.textContent='';FPD.from=a;FPD.to=b;loadFunnel();},
    testStatus(value){if(!TEST_FILTERS.some(([key])=>key===value))return;TF=value;renderToday();},
    // Set the filter before switching tabs: tab('create') runs wsLoad(), which reads #wsView (one load, no race).
    openReels(view){const v=$('#wsView'),changed=!!v&&v.value!==view;if(v)v.value=view;
      if($('#s-create')?.classList.contains('on')){if(changed&&typeof wsFilterChanged==='function')wsFilterChanged();}
      else{if(changed)try{WS_PAGE=1;}catch(_){}tab('create');}
      renderPipe();}};

  // Re-render after the original loaders run (they own the data writes).
  const wrap=(name,after)=>{const f=window[name];if(typeof f!=='function')return;window[name]=function(...a){const r=f.apply(this,a);Promise.resolve(r).then(after,after);return r;};};
  wrap('loadControl',()=>{S=null;load().then(()=>{renderToday();renderPolaris();});});
  wrap('loadCampaigns',()=>{S=null;load().then(renderBoard);});
  wrap('wsRenderList',()=>{enhanceCards();renderPipe();});
  wrap('wsRenderEditor',enhanceEditor);
  const acctDraw=()=>{renderAccounts();(S?Promise.resolve():load()).then(renderAccounts,()=>{});};
  wrap('loadAccounts',acctDraw);
  // the list may have loaded before this file ran (page opened on Accounts): redraw it with the cards
  if(typeof ACCOUNTS!=='undefined'&&ACCOUNTS)setTimeout(acctDraw,0);
  // The Funnel page renders in pieces (sources, audience, recent Reels); scrub after each change settles.
  const fsec=$('#s-funnel');if(fsec){let tm;new MutationObserver(()=>{clearTimeout(tm);tm=setTimeout(scrubFunnel,80);}).observe(fsec,{childList:true,subtree:true});}
  const _tabB=window.tab;
  if(typeof _tabB==='function')window.tab=function(key,...a){if(key!=='campaigns'){panelRequest++;P.id=null;if(typeof campOpenRequest!=='undefined')campOpenRequest++;window.hfTestManagement?.unmount();}const r=_tabB(key,...a);if(key==='bridge'){S=null;load().then(bridgeAccounts);}
    if(key==='funnel'){renderFunnelPage();if(FPD.period!=='custom'||FPD.data[fpKey()])loadFunnel();}
    if(key==='icppos'){document.querySelectorAll('.hf-nav .tab').forEach(e=>e.classList.toggle('on',e.dataset.tab==='icppos'));load().then(renderIcpPos);}return r;};
  mountToday();mountTests();mountReels();mountIcpPos();mountFunnelPage();
  load().then(()=>{renderToday();renderBoard();renderPipe();renderPolaris();});
})();
