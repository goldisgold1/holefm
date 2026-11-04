/* Live tab v2 (owner 2026-10-26: "Are my agents OK, and what needs me?"). OBSERVE-ONLY: GET /api/dash/v2/* only; no control
   here changes anything, links open the existing pages where a person acts with their own login. Times shown in ICT.
   Data: /summary (answer line, queue, agents, tests, spend) pushed by /stream (Server-Sent Events) or polled every 5 s;
   /timeline and /systems every 60 s. Every card shows its data age; stale data turns grey and is never shown as OK. */
(function(){
  const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const J=u=>fetch(u,{credentials:'same-origin',cache:'no-store'}).then(r=>r.ok?r.json():{error:'HTTP '+r.status}).catch(e=>({error:String(e)}));
  const API='/api/dash/v2/';

  /* One table for every code the data can carry. Unknown codes show as "Other (CODE)" in a small grey tag. */
  const LABELS={
    FINISH_DECLARED_SAMPLE:'Waiting for the last Reels to reach read age',ENTER_MISSING_READINGS:'Waiting for phone reads (US %, profile visits)',
    AWAIT_REACH:'Waiting for reach',AWAIT_POSTS:'Waiting for the Reels to post',BELOW_TARGET:'Below target',WAIT:'Waiting',PASS:'Passed',FAIL:'Failed',
    RUN_USR_REPAIR:'Next: US-share repair (6 new versions)',USR_REPAIR:'Next: US-share repair (6 new versions)',
    RUN_PVR_REPAIR:'Next: lesson + next source',PVR_REPAIR:'Next: lesson + next source',PVR_MISS:'Next: lesson + next source',
    A_PASS_PENDING_PVR:'Passed (profile visits are tracked separately)',INVALID:"Numbers don't add up (engineering is fixing it)",
    FIX_METRIC_CALCULATION:"Numbers don't add up (engineering is fixing it)",DECISION_DUE:'Decision due',CONFIRM_REEL_MAPPING:'Match each Reel to its test angle',
    decision_due:'Decision due',planned:'Planned',posting:'Posting',reading:'Reading results',passed:'Passed',failed:'Failed',discarded:'Dropped',
    account_qualification:'Qualifying',qualification:'Qualifying',stage_a:'Stage A',usr_repair:'US-share repair',pvr_repair:'Profile-visit repair',stage_b:'Stage B',production:'Production',
    USR:'US share',PVR:'Profile visits per reach',EC:'Ad angle',RV:'Version',
    BOT_QUESTION:'Question from a bot',CHOOSE_USR_APPROACH:'Planner picked how to fix US share',CHOOSE_CLUSTER:'Planner picked the next cluster',
    QUALIFY_READY:'Account qualified',QUALIFICATION_V2:'Qualification retest',REPLACE_ACCOUNT:'Replace the account',REPLACE_ACCOUNT_USR:'Replace the account (US share)',
    PARK_AND_NEXT_CLUSTER:'Park this cluster, start the next',NEXT_CLUSTER:'Start the next cluster',PRODUCTION_STAGE_B:'Move to Stage B',
    scale_margin:'Not scaling: margin is under 50%',spend_cap:'Spend cap reached',tools_cap:'Tools cap reached',no_jobs:'No Reel jobs running',
    failed_streak:'3 jobs failed in a row',worker_down:'Claude worker down','backup:pc':"Backups haven't reached the PC",
    claude_blocked:"Stopped by a brief rule (source didn't fit)",agent_unavailable:'Claude not signed in on the PC',RuntimeError:'Job crashed',
    deliverables_missing:'Deliverables missing',claimed:'Picked up',running:'Running',completed:'Done',cancelled:'Cancelled',blocked:'Stopped',queued:'Queued',waiting:'Waiting',
    wrong_reel_on_screen:'Opened the wrong Reel',deferred_session_stopped:'Session stopped early',insights_not_opened:"Insights didn't open",
    deferred_daily_limit:'Daily limit reached',deferred_session_cap:'Session cap reached',proxy_off:'VPN off',vpn_dropped:'VPN dropped',
    not_measurable:'Instagram needs 100+ engagements first',ceo:'Vincent',you:'Vincent',coo:'Elle (COO)',chief:'Chief of Staff',ai:'AI worker',
    POST_MORE_OR_REVIEW_ACCOUNT:'Too few Reels with 100+ views: post more or review the account',LOW_VIEWS:'Under 100 views (not counted)',
    RUN_NEW_STAGE_A_TEST:'Next: a new Stage A test',RUN_FRESH_ECS:'Next: fresh ad angles',CHANGE_CLUSTER_OR_EC:'Next: change the cluster or ad angle',
    RECONNECT_OR_RETIRE:'Gone from Zernio: reconnect or retire',ASSIGN_TESTER_ROLE:'Qualified: set up Stage A',AWAIT_READ_AGE:'Waiting for the 48 h read',
    AWAIT_ACTUAL_PUBLICATION:'Waiting for the Reels to post',DECIDE_SHORT_SAMPLE:'Short sample: your call',AUTO_VARIABLES_RUN:'Free variables read',
    CHECK_ACCOUNT_STATUS:'Check the account status',ACCOUNT_RESTRICTED:'Account restricted',REPEATABILITY:'Repeatability',
    done:'Done',in_progress:'In progress',live:'Rules live',preview:'Preview only'
  };
  const lab=c=>c==null||c===''?'':(LABELS[c]||null);
  const tagOther=c=>`<span class="lv2-tag">Other (${esc(c)})</span>`;
  const codeText=c=>{const l=lab(c);return l!=null?esc(l):tagOther(c);};
  let H={};  // profile id -> @handle
  const PID=/\b(ig_zernio_[0-9a-f]{6,}|instagram_[a-z0-9_]+|facebook_[a-z0-9_]+|bonus_[a-z0-9_]+|fb_\d+|ig_\d+)\b/g;
  /* Free text from cards and questions: Test numbers for camp ids, @handles for profile ids, plain words for codes. */
  const human=s=>String(s??'')
    .replace(/\bcamp_0*(\d+)\b/g,'Test $1').replace(PID,m=>H[m]||'the account')
    .replace(/\bEC-DRAFT-[0-9A-F]{6,}(?:-RV\d+)?\b/g,'a draft Reel')
    .replace(/\b(?:marketing|holefm|hole|self)_([a-z][a-z0-9_]+)\b/g,(m,x)=>x.replace(/_/g,' '))
    .replace(/\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b/g,m=>LABELS[m]?LABELS[m].replace(/^Next: /,'').toLowerCase():m.toLowerCase().replace(/_/g,' '))
    .replace(/\b(wrong_reel_on_screen|deferred_session_stopped|insights_not_opened|claude_blocked|agent_unavailable|scale_margin|decision_due|not_measurable|proxy_off|vpn_dropped)\b/g,m=>LABELS[m].toLowerCase())
    .replace(/\bUSR\b/g,'US share').replace(/\bPVR\b/g,'profile visits');
  const H_=s=>esc(human(s));

  /* ICT (UTC+7) */
  const ICT=7*3600e3,p2=n=>String(n).padStart(2,'0'),MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const tms=s=>{if(s==null||s==='')return NaN;const d=typeof s==='number'?new Date(s<1e12?s*1000:s):new Date(s);return d.getTime();};
  const ict=s=>{const t=tms(s);if(isNaN(t))return '—';const x=new Date(t+ICT),n=new Date(Date.now()+ICT);
    const hm=`${p2(x.getUTCHours())}:${p2(x.getUTCMinutes())}`;
    return (x.getUTCFullYear()===n.getUTCFullYear()&&x.getUTCMonth()===n.getUTCMonth()&&x.getUTCDate()===n.getUTCDate())?`${hm} ICT`:`${MON[x.getUTCMonth()]} ${x.getUTCDate()} ${hm} ICT`;};
  const dur=m=>m<1?'under a minute':m<90?`${Math.round(m)} min`:m<2880?`${Math.round(m/60)} h`:`${Math.round(m/1440)} days`;
  const ago=s=>{const t=tms(s);if(isNaN(t))return '';const m=(Date.now()-t)/60000;return m<1?'just now':dur(m)+' ago';};
  const until=s=>{const t=tms(s);if(isNaN(t))return '';const m=(t-Date.now())/60000;return m<0?dur(-m)+' ago':'in '+dur(m);};
  const agoS=s=>{const t=tms(s);if(isNaN(t))return '';const m=(Date.now()-t)/60000;return m<1?'now':m<60?Math.round(m)+'m':m<2880?Math.round(m/60)+'h':Math.round(m/1440)+'d';};
  const usd=v=>v==null?'—':'$'+Number(v).toLocaleString('en-US',{maximumFractionDigits:v>=100?0:2});
  const num=v=>v==null?'—':Number(v).toLocaleString('en-US',{maximumFractionDigits:2});

  const ICON={pulse:'<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',ok:'<path d="M20 6 9 17l-5-5"/>',warn:'<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
    bad:'<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/>',arrow:'<path d="M5 12h14M13 6l6 6-6 6"/>',chev:'<path d="m9 6 6 6-6 6"/>',
    clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',ext:'<path d="M7 17 17 7M7 7h10v10"/>'};
  const ic=(k,s=16)=>`<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[k]}</svg>`;
  const STATUS={paused:['Paused (quota)','s-idle'],working:['Working','s-ok'],idle:['Idle, as expected','s-idle'],late:['Late','s-warn'],stuck:['Stuck','s-bad'],down:['Down','s-bad'],unknown:["Can't tell",'s-grey'],stale:['Stale','s-grey']};
  const TABNAME={'#autopilot':'Autopilot','#weekly':'Weekly work','#accounts':'Accounts','#claudejobs':'Claude jobs','#bridge':'PCs','#campaigns':'Tests','#live':'this page'};

  let S=null,TL=null,SY=null,es=null,poll=null,slow=null,retry=null,asOfLocal=0,conn='connecting',openSet=new Set(['q-more']),showAllQ=false,rerender=null;

  /* data age = the source's own age when the summary was built + the time since it arrived */
  function age(src){const s=(S&&S.sources||{})[src]||{};if(s.age_s==null)return {m:null,cls:'a-stale',txt:'no data'};
    const a=s.age_s+(Date.now()-asOfLocal)/1000,iv=s.every_s||60;
    return {m:a/60,cls:a>4*iv?'a-stale':a>2*iv?'a-amber':'',txt:a<60?'just now':`${dur(a/60)} old`};}
  const ageTag=src=>{const a=age(src);return `<span class="lv2-age ${a.cls}">${a.cls==='a-stale'?'stale · ':''}${esc(a.txt)}</span>`;};

  function mount(){
    if($('#s-live'))return true;
    const control=$('#s-control'),today=$('#hf-today');if(!control||!today)return false;  // Conquer builds #hf-today itself
    const sec=document.createElement('div');sec.className='lv2 on';sec.id='s-live';
    sec.innerHTML=`<div class="lv2-headline"><h2 class="lv2-title">Right now</h2><div id="lv2-mode" class="lv2-mode"></div></div>
      <div id="lv2-answer" class="lv2-answer s-grey" aria-live="polite"><div class="lv2-skel"></div></div>
      <div id="lv2-badbots" class="lv2-badbots"></div>
      <div id="lv2-auto" class="lv2-autolog" hidden></div>
      <div id="lv2-inbox" class="lv2-inbox"></div>
      <div class="lv2-tlrow"><div id="lv2-prodtl" class="lv2-card lv2-prodtl"></div><div id="lv2-testtl" class="lv2-testtl"></div></div>
      <details class="lv2-more" id="lv2-more" data-k="more"><summary><span>Team, plan, Stage B, tests board, live log, spend and systems</span><small id="lv2-more-sum"></small></summary>
      <div id="lv2-strip" class="lv2-strip"></div>
      <div class="lv2-grid g1"><div class="lv2-card lv2-army-card" id="lv2-army"><div class="lv2-h"><h2>Your team</h2><span id="lv2-army-stats" class="lv2-army-stats"></span></div>
          <div id="lv2-army-map" class="lv2-army-map"></div><div id="lv2-agents" class="lv2-pop"></div><div id="lv2-plan" class="lv2-plan" aria-live="polite"></div></div>
        <div id="lv2-queue"></div></div>
      <div class="lv2-grid g2"><div class="lv2-stack"><div id="lv2-prod"></div><div id="lv2-tests"></div></div><div class="lv2-card lv2-feedc"><div class="lv2-h"><h2>Live log</h2><span class="lv2-livedot" aria-hidden="true"></span></div><ol id="lv2-feed" class="lv2-feed"></ol></div></div>
      <div class="lv2-grid g3"><div id="lv2-timeline"></div><div id="lv2-spend"></div></div>
      <div id="lv2-systems"></div></details>
      <div id="lv2-foldbar" class="lv2-foldbar" hidden></div>`;
    const top=$('#hf-role-bar',control)||$(':scope>.hf-head',control);(top?top.after(sec):control.prepend(sec));control.classList.add('hf-merged');let pl;new MutationObserver(()=>{clearTimeout(pl);pl=setTimeout(placeLive,350);}).observe(control,{childList:true});
    sec.addEventListener('click',e=>{
      const go=e.target.closest('[data-go]');if(go){e.preventDefault();const k=go.dataset.go;if(k==='live')return;window.tab(k);history.replaceState(null,'','#'+k);return;}
      const ag=e.target.closest('[data-agent]');if(ag){e.preventDefault();sel=sel===ag.dataset.agent?null:ag.dataset.agent;renderAgents();renderArmy();
        if(sel){const p=$('#lv2-agents');p&&p.scrollIntoView({block:'nearest',behavior:motion.matches?'auto':'smooth'});}return;}
      if(e.target.closest('[data-close]')){sel=null;renderAgents();renderArmy();return;}
      const j=e.target.closest('[data-jump]');if(j){e.preventDefault();const el=document.getElementById(j.dataset.jump);if(el){el.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});const f=el.querySelector('summary,button,a,[tabindex]');f&&f.focus({preventScroll:true});}return;}
      if(e.target.closest('#lv2-qmore')){showAllQ=!showAllQ;renderQueue();}
      const au=e.target.closest('[data-auto]');if(au){const el=$('#lv2-auto');el.hidden=!el.hidden;au.setAttribute('aria-expanded',String(!el.hidden));if(!el.hidden)renderAuto();return;}
      const im=e.target.closest('[data-ibmore]');if(im){const k='ibm:'+im.dataset.ibmore;openSet.has(k)?openSet.delete(k):openSet.add(k);renderInbox();return;}
      const op=e.target.closest('[data-opt]');if(op){const f=op.closest('form'),ta=$('textarea',f);ta.value=op.dataset.opt;drafts[f.dataset.answer]=ta.value;ta.focus();return;}
      const mb=e.target.closest('#lv2-mapbtn');if(mb){const w=$('#lv2-army'),o=w.classList.toggle('map-open');mb.setAttribute('aria-expanded',String(o));mb.textContent=o?'Hide the team map':'Show the team map';if(o){armyL=null;renderArmy();}}
    });
    sec.addEventListener('submit',e=>{const f=e.target.closest('form[data-answer]');if(f){e.preventDefault();sendAnswer(f);}});
    sec.addEventListener('input',e=>{const f=e.target.closest('form[data-answer]');if(f&&e.target.tagName==='TEXTAREA')drafts[f.dataset.answer]=e.target.value;});
    document.addEventListener('click',e=>{if(e.target.closest('#lv2-foldbar [data-foldall]')){foldOpen=!foldOpen;foldOthers();}});
    sec.addEventListener('keydown',e=>{const n=e.target.closest&&e.target.closest('.node[data-agent]');if(n&&(e.key==='Enter'||e.key===' ')){e.preventDefault();n.dispatchEvent(new MouseEvent('click',{bubbles:true}));}});
    let rz;window.addEventListener('resize',()=>{clearTimeout(rz);rz=setTimeout(()=>{if(S&&armyLayout()!==armyL)renderArmy();},200);});
    sec.addEventListener('toggle',e=>{const d=e.target;if(d.tagName==='DETAILS'&&d.dataset.k){d.open?openSet.add(d.dataset.k):openSet.delete(d.dataset.k);}},true);
    const prev=window.tab;
    window.tab=function(k,...a){if(k==='live')k='control';const r=prev.call(this,k,...a);if(k==='control'||k==='sysmap')start();else stop();/* v234: bots + live log now live on the System page */return r;};
    const fromHash=()=>{if(/^#live\b/.test(location.hash)){window.tab('control');history.replaceState(null,'','#control');scrollTo(0,0);}};
    window.addEventListener('hashchange',fromHash);fromHash();
    if($('#s-control.on'))start();
    document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();else if($('#s-control.on'))start();});
    return true;
  }

  function start(){stop();loadSummary();loadSlow();connect();slow=setInterval(loadSlow,60000);rerender=setInterval(()=>S&&renderAll(),30000);}
  function stop(){if(es){es.close();es=null;}[poll,slow,retry,rerender].forEach(x=>{clearInterval(x);clearTimeout(x);});poll=slow=retry=rerender=null;}
  function connect(){
    if(!window.EventSource)return startPolling();
    try{es=new EventSource(API+'stream');}catch(e){return startPolling();}
    es.addEventListener('summary',ev=>{try{setSummary(JSON.parse(ev.data));conn='live';stopPolling();}catch(e){}});
    es.addEventListener('busy',()=>{es.close();es=null;startPolling();});
    es.addEventListener('bye',()=>{});  // the server closes after 10 min; EventSource reconnects by itself
    es.onerror=()=>{if(es&&es.readyState===2){es=null;startPolling();retry=setTimeout(()=>{if($('#s-control.on')&&!es)connect();},60000);}else if(!poll){startPolling();}};
  }
  function startPolling(){if(poll)return;conn='polling';poll=setInterval(loadSummary,5000);}
  function stopPolling(){if(poll){clearInterval(poll);poll=null;}}
  async function loadSummary(){const r=await J(API+'summary');if(r.error){conn='down';renderAnswer();return;}if(conn==='down')conn=poll?'polling':'connecting';setSummary(r);}
  async function loadSlow(){const [t,s]=await Promise.all([J(API+'timeline?hours=24'),J(API+'systems')]);if(!t.error)TL=t;if(!s.error)SY=s;renderTimeline();renderSystems();renderArmy();}
  function setSummary(s){S=s;asOfLocal=Date.now();H=s.handles||{};renderAll();try{document.dispatchEvent(new CustomEvent('hf:dash-summary'));}catch(e){}}/* v234: Conquer views refresh on the live push */
  function placeLive(){const sec=$('#s-live'),c=$('#s-control');if(!sec||!c)return;const top=$('#hf-role-bar',c)||$(':scope>.hf-head',c);
    if(top&&top.nextElementSibling!==sec)top.after(sec);placeTestTL();foldOthers();}
  function renderAll(){placeLive();renderAnswer();renderBadBots();renderInbox();renderProdTL();placeTestTL();foldOthers();renderStrip();renderArmy();renderQueue();renderAgents();renderProd();renderTests();renderSpend();renderTimeline();renderSystems();}

  /* 1. the answer line */
  function renderAnswer(){
    const el=$('#lv2-answer');if(!el)return;
    if(!S){el.className='lv2-answer s-grey';el.innerHTML=`<p class="lv2-big">${conn==='down'?'Live data unavailable right now.':'Loading…'}</p>`;return;}
    const a=S.answer||{},stale=age('autopilot').cls==='a-stale';
    const lvl=stale?'grey':a.level==='ok'?'ok':a.level==='bad'?'bad':'warn';
    const word={ok:'All OK',warn:'Needs attention',bad:'Problem',grey:'Data is stale'}[lvl];
    const st=conn==='live'?'live':conn==='polling'?'refreshing every 5 s':conn==='connecting'?'connecting…':'connection lost';
    const old=(Date.now()-asOfLocal)/60000;
    el.className='lv2-answer s-'+lvl;
    el.innerHTML=`<span class="lv2-ans-ic">${ic(lvl==='ok'?'ok':lvl==='bad'?'bad':'warn',26)}</span>
      <div class="lv2-ans-body"><span class="lv2-ans-word">${esc(word)}</span>
      ${a.counts&&a.counts.need?`<a class="lv2-big" href="#lv2-queue" data-jump="lv2-queue">${esc(a.text)} ${ic('chev',20)}</a>`:`<p class="lv2-big">${esc(a.text)}</p>`}
      <p class="lv2-sub ${old>2||conn==='down'?'a-stale':''}">${ic('clock',13)} Updated ${esc(ict(S.as_of))} · ${old>2?`data ${esc(dur(old))} old`:esc(st)}${autoTag()}</p></div>`;
    const m=S.mode||{};
    $('#lv2-mode').innerHTML=`<span class="lv2-pill ${m.rules==='live'?'':'p-warn'}">${esc(LABELS[m.rules]||m.rules)}</span><span class="lv2-pill ${m.autopilot_on?'p-auto':'p-appr'}">${m.autopilot_on?'Autopilot on':'Approval mode'}</span>`;
  }
  const stWord=(a)=>{const stale=age(a.source).cls==='a-stale'&&a.status!=='down';const k=stale?'stale':a.status;return STATUS[k]||STATUS.unknown;};
  /* 1b. the team map: every agent as a live node around the Chief of Staff. Dots move along a link while its sender worked in
     the last hour (work passing on); a spinning ring = working now; a flash = a new action just came in. */
  const ARMY=['strategist','producer','worker','publisher','analyst','reader','growth','planner'];
  const EDGES=[['strategist','producer','decisions become Reel jobs'],['producer','worker','Reel jobs'],['worker','publisher','finished Reels'],
    ['publisher','analyst','posts to read'],['reader','analyst','phone reads'],['analyst','growth','funnel numbers'],['analyst','planner','results'],['planner','strategist','next steps']];
  const GLYPH={chief:'<path d="M3 8l4 3 5-6 5 6 4-3-2 10H5z"/>',strategist:'<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5z"/>',
    producer:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18M7 5l2 4M12 5l2 4M17 5l2 4"/>',
    worker:'<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    publisher:'<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',analyst:'<path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/>',
    reader:'<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/>',growth:'<path d="M12 22V11"/><path d="M12 11c0-4 3-7 8-7 0 5-3 8-8 7zM12 14c0-3-2-6-7-6 0 4 2 7 7 6z"/>',
    planner:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'};
  const SHORT={chief:'Chief of Staff',planner:'Planner',worker:'Claude worker',reader:'Phone reader'};
  let armyL=null,seen={},feedSeen=new Set(),sel=null;
  const armyLayout=()=>{const el=$('#lv2-army-map');return el&&el.clientWidth<640?'p':'l';};
  function armyPos(L){const [cx,cy,rx,ry]=L==='p'?[200,300,138,232]:[500,272,395,205],P={chief:[cx,cy]};
    ARMY.forEach((k,i)=>{const a=(-157.5+i*45)*Math.PI/180;P[k]=[cx+rx*Math.cos(a),cy+ry*Math.sin(a)];});return P;}
  const f1=n=>n.toFixed(1);
  const bend=(a,b,c,k)=>{const mx=(a[0]+b[0])/2,my=(a[1]+b[1])/2;return `M${f1(a[0])},${f1(a[1])} Q${f1(mx+(mx-c[0])*k)},${f1(my+(my-c[1])*k)} ${f1(b[0])},${f1(b[1])}`;};
  const motion=matchMedia('(prefers-reduced-motion: reduce)');
  function buildArmy(L){
    const P=armyPos(L),C=P.chief,p=L==='p',R=p?30:40,RC=p?40:54,dots=motion.matches?0:3;
    const parts=(id,n,dur)=>Array.from({length:n},(_,j)=>`<circle class="pt" r="${p?3.2:3.6}"><animateMotion dur="${dur}s" begin="-${(j*dur/n+.01).toFixed(2)}s" repeatCount="indefinite" rotate="auto"><mpath href="#${id}"/></animateMotion></circle>`).join('');
    const spokes=ARMY.map(k=>`<path id="lv2s-${k}" class="spoke" d="M${f1(C[0])},${f1(C[1])} L${f1(P[k][0])},${f1(P[k][1])}"/>${parts('lv2s-'+k,dots?1:0,3.2)}`).join('');
    const edges=EDGES.map(([a,b,what],i)=>`<g class="edge" data-from="${a}"><title>${esc((SHORT[a]||a)+' → '+(SHORT[b]||b)+': '+what)}</title><path id="lv2e-${i}" d="${bend(P[a],P[b],C,a==='analyst'&&b==='planner'?.62:.22)}"/>${parts('lv2e-'+i,dots,2.6)}</g>`).join('');
    const node=k=>{const [x,y]=P[k],r=k==='chief'?RC:R,lab=(S.agents||[]).find(a=>a.key===k)||{label:k};
      return `<g class="node" id="lv2n-${k}" data-agent="${k}" tabindex="0" role="link" aria-label="${esc(lab.label)}" transform="translate(${f1(x)},${f1(y)})">
        <circle class="halo" r="${r}"/><circle class="spin" r="${r+7}"/><circle class="ring" r="${r}"/>
        <g class="ico" transform="translate(${-r*.45},${-r*.45}) scale(${(r*.9/24).toFixed(3)})">${GLYPH[k]}</g>
        <g class="badge" transform="translate(${f1(r*.72)},${f1(-r*.72)})"><circle r="${p?8:10}"/><text dy="4">!</text></g>
        <text class="nm" y="${r+(p?17:23)}">${esc(p?(SHORT[k]||lab.label):lab.label)}</text><text class="st" y="${r+(p?31:42)}"></text></g>`;};
    return `<svg viewBox="${p?'0 0 400 600':'0 0 1000 560'}" class="lv2-army-svg" role="group" aria-label="The team: each agent with its status. Moving dots show work passing between agents.">
      <defs><linearGradient id="lv2rg" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#a78bfa" stop-opacity="0"/><stop offset="1" stop-color="#a78bfa" stop-opacity=".28"/></linearGradient></defs>
      <circle class="orbit" cx="${f1(C[0])}" cy="${f1(C[1])}" r="${RC+38}"/><circle class="orbit" cx="${f1(C[0])}" cy="${f1(C[1])}" r="${RC+86}"/>
      ${motion.matches?'':`<path class="radar" style="transform-origin:${f1(C[0])}px ${f1(C[1])}px" d="M${f1(C[0])},${f1(C[1])} L${f1(C[0]+RC+86)},${f1(C[1])} A${RC+86},${RC+86} 0 0,0 ${f1(C[0]+(RC+86)*Math.cos(-0.7))},${f1(C[1]+(RC+86)*Math.sin(-0.7))} Z" fill="url(#lv2rg)"/>`}
      <g class="spokes">${spokes}</g>${edges}${['chief',...ARMY].map(node).join('')}</svg>`;
  }
  function renderArmy(){
    const map=$('#lv2-army-map');if(!map||!S)return;
    const L=armyLayout();if(L!==armyL||!$('svg',map)){map.innerHTML=buildArmy(L);armyL=L;}
    const ag=Object.fromEntries((S.agents||[]).map(a=>[a.key,a])),now=Date.now();
    const busy=k=>{const a=ag[k];if(!a)return false;if(a.status==='working')return true;const t=tms(a.last&&a.last.at);return !isNaN(t)&&now-t<3600e3;};
    let n={working:0,ok:0,late:0,bad:0,grey:0};
    ['chief',...ARMY].forEach(k=>{const g=$('#lv2n-'+k,map),a=ag[k];if(!g||!a)return;const [w,c]=stWord(a);
      const at=a.last&&a.last.at,fresh=seen[k]&&at&&at>seen[k];if(at)seen[k]=at;
      g.setAttribute('class',`node ${c}${a.status==='working'?' working':''}${busy(k)?' busy':''}${fresh?' ping':''}${k===sel?' sel':''}`);
      if(fresh)setTimeout(()=>g.classList.remove('ping'),3400);
      $('.st',g).textContent=w.replace(', as expected','');
      g.setAttribute('aria-label',`${a.label}: ${w}${at?', last action '+ago(at):''}`);
      a.status==='working'?n.working++:a.status==='idle'?n.ok++:a.status==='late'?n.late++:a.status==='unknown'?n.grey++:n.bad++;});
    $$('.edge',map).forEach(e=>e.classList.toggle('on',busy(e.dataset.from)));
    $('.spokes',map).classList.toggle('on',busy('chief'));
    const acts=TL?TL.lanes.reduce((s,l)=>s+l.dots.length,0):null;
    $('#lv2-army-stats').innerHTML=`<span class="c-ok"><b>${n.working}</b> working</span><span class="c-idle"><b>${n.ok}</b> idle</span>${n.late?`<span class="c-warn"><b>${n.late}</b> late</span>`:''}${n.grey?`<span class="c-grey"><b>${n.grey}</b> can't tell</span>`:''}${n.bad?`<span class="c-bad"><b>${n.bad}</b> need help</span>`:''}${acts!=null?`<span><b>${acts}</b> actions today</span>`:''}`;
    renderFeed();renderPlan();
  }
  /* today's plan: one line per bot, straight from its cards (v185) */
  function renderPlan(){
    const el=$('#lv2-plan');if(!el||!S)return;
    const rows=(S.agents||[]).filter(a=>a.plan&&(a.plan.now||a.plan.next_n||a.plan.planned_today||a.plan.done_today));
    const t=x=>`“${esc(human(x.title))}”${x.checks?` <span class="lv2-plan-ck">${esc(x.checks)} checks</span>`:''}`;
    const pl=rows.reduce((s,a)=>s+(a.plan.planned_today||0),0),dn=rows.reduce((s,a)=>s+(a.plan.done_today||0),0);
    const ms=$('#lv2-more-sum');if(ms)ms.textContent=`plan: ${pl} planned / ${dn} done today`;
    el.innerHTML=`<details class="lv2-plan-d" data-k="plan"${openSet.has('plan')?' open':''}><summary><h3>Today's plan</h3><span>plan: ${pl} planned / ${dn} done</span></summary>`+(rows.length?`<ul>${rows.map(a=>{const p=a.plan,nx=p.next||[];
      return `<li><b>${esc(SHORT[a.key]||a.label)}</b> · ${p.planned_today} planned today (${p.done_today} done)${p.now?` · <span class="lv2-plan-now">doing</span> ${t(p.now)}`:''}${nx.length?` · next ${nx.map(t).join(', ')}${p.next_n>nx.length?` +${p.next_n-nx.length} more`:''}`:''}</li>`;}).join('')}</ul>`
      :'<p class="lv2-empty sm">No cards planned for today yet.</p>')+'</details>';
  }
  /* the live log: newest actions across the whole team; new lines slide in */
  function renderFeed(){
    const el=$('#lv2-feed');if(!el||!S)return;
    const rows=(S.agents||[]).flatMap(a=>(a.recent||[]).map(r=>({...r,who:a.label,k:a.key}))).filter(r=>r.at).sort((x,y)=>tms(y.at)-tms(x.at)).slice(0,8);
    const first=!feedSeen.size;
    el.innerHTML=rows.length?rows.map(r=>{const id=r.k+r.at+r.text,isNew=!first&&!feedSeen.has(id);feedSeen.add(id);const t=human(r.text);
      return `<li class="${isNew?'new':''}${r.fail?' x':''}" title="${esc((SHORT[r.k]||r.who)+': '+t)}"><span class="lv2-fic" aria-label="${esc(SHORT[r.k]||r.who)}"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${GLYPH[r.k]||''}</svg></span>
        <span class="lv2-ftxt">${esc(t)}</span><time>${esc(agoS(r.at))}</time></li>`;}).join(''):'<li class="lv2-empty sm">Nothing yet today.</li>';
  }
  /* 2. all 9 statuses at a glance, right under the answer */
  function renderStrip(){
    if(!S)return;
    $('#lv2-strip').innerHTML=`<h2 class="sr-only">Agent status at a glance</h2><ul>${(S.agents||[]).map(a=>{const [w,c]=stWord(a);
      return `<li><a href="#lv2-army" data-agent="${esc(a.key)}" class="lv2-chip ${c}"><i aria-hidden="true"></i><span class="n">${esc(a.label)}</span><span class="w">${esc(w)}</span></a></li>`;}).join('')}</ul>`;
  }
  /* 3. what needs you */
  function renderQueue(){
    if(!S)return;const q=S.queue||[],MAX=5,list=showAllQ?q:q.slice(0,MAX);
    $('#lv2-queue').innerHTML=`<div class="lv2-card" id="lv2-q"><div class="lv2-h"><h2>Needs you</h2><span class="lv2-count">${q.length}</span></div>
      ${q.length?`<ol class="lv2-q">${list.map(i=>`<li class="u${i.urgency}"><div class="lv2-q-top">${i.who&&i.who!=='Vincent'?`<span class="lv2-who">for ${esc(i.who)}</span>`:''}<b>${H_(i.ask)}</b></div>
        <div class="lv2-q-meta">${i.since?`<span>${esc(agoS(i.since))}</span>`:''}
        ${i.link&&i.link!=='#live'?`<a href="${esc(i.link)}" data-go="${esc(i.link.slice(1))}" aria-label="Open ${esc(TABNAME[i.link]||'page')}">Open ${ic('arrow',13)}</a>`:'<span>On your PC</span>'}</div></li>`).join('')}</ol>
        ${q.length>MAX?`<button type="button" id="lv2-qmore" class="lv2-more">${showAllQ?'Show fewer':`Show ${q.length-MAX} more`}</button>`:''}`
      :`<p class="lv2-empty">${ic('ok',16)} Nothing needs you.</p>`}</div>`;
  }
  /* 4. one card per agent */
  function renderAgents(){
    const el=$('#lv2-agents');if(!el||!S)return;
    const a=(S.agents||[]).find(x=>x.key===sel);
    if(!a){el.innerHTML='<p class="lv2-hint">Tap an agent to see what it\'s doing.</p>';return;}
    const [w,c]=stWord(a),nx=a.next||{};
    el.innerHTML=`<article class="lv2-agent ${c}" id="ag-${esc(a.key)}"><div class="lv2-ag-h"><h3>${esc(a.label)}</h3><span class="lv2-st ${c}"><i aria-hidden="true"></i>${esc(w)}</span>
        <button type="button" class="lv2-x" data-close aria-label="Close">${ic('bad',18)}</button></div>
      ${a.why?`<p class="lv2-why">${H_(a.why)}</p>`:''}
      <dl class="lv2-kv"><dt>Last</dt><dd>${a.last?`${H_(a.last.text||'—')}${a.last.at?` <span class="t">${esc(agoS(a.last.at))} ago</span>`:''}`:'Nothing yet'}</dd>
        <dt>Next</dt><dd>${H_(nx.what||'—')}${nx.at?` <span class="t">${esc(ict(nx.at))}</span>`:''}</dd></dl>
      ${a.link&&a.link!=='#live'?`<a class="lv2-deep" href="${esc(a.link)}" data-go="${esc(a.link.slice(1))}">Open ${esc(TABNAME[a.link]||'page')} ${ic('arrow',13)}</a>`:''}</article>`;
  }
  /* 5. last 24 h */
  function renderTimeline(){
    const el=$('#lv2-timeline');if(!el)return;
    if(!TL){el.innerHTML='';return;}
    const from=tms(TL.from),to=tms(TL.to),span=to-from||1,x=t=>Math.max(0,Math.min(100,(tms(t)-from)/span*100));
    const ticks=[0,6,12,18,24].map(h=>{const t=from+h*3600e3;return `<span style="left:${h/24*100}%">${h===24?'now':esc(ict(new Date(t).toISOString()).replace(' ICT',''))}</span>`;}).join('');
    el.innerHTML=`<div class="lv2-card"><div class="lv2-h"><h2>Last 24 hours</h2></div>
      <div class="lv2-tl">${TL.lanes.map(l=>`<div class="lv2-lane"><span class="lv2-lane-n">${esc(l.label)}</span>
        <div class="lv2-track" role="img" aria-label="${esc(l.label)}: ${l.dots.length} actions in 24 h${l.dots.some(d=>d.fail)?', with failures':''}">
          ${l.bands.map(b=>`<i class="band ${(STATUS[b.status]||STATUS.unknown)[1]}" style="left:${x(b.from)}%;width:${Math.max(.4,x(b.to)-x(b.from))}%"></i>`).join('')}
          ${l.dots.map(d=>`<b class="dot ${d.fail?'d-fail':''}${d.run?' d-run':''}" style="left:${x(d.at)}%" title="${esc(ict(d.at))} · ${esc(human(d.text))}"></b>`).join('')}
        </div></div>`).join('')}<div class="lv2-ticks" aria-hidden="true">${ticks}</div></div>
      <p class="lv2-legend"><span><b class="dot"></b> action</span><span><b class="dot d-fail"></b> failed</span></p></div>`;
  }
  /* 6. tests board */
  const COLS=[['q','Qualifying'],['a','Stage A'],['r','Repair'],['b','Stage B / Production'],['d','Done']];
  const colOf=t=>['passed','failed','discarded'].includes(t.status)?'d':t.stage==='account_qualification'||t.stage==='qualification'?'q':t.stage==='stage_a'?'a':/repair/.test(t.stage||'')?'r':'b';
  function pill(name,v,target,unit,fmt){
    if(target==null)return '';
    const tip=`${name}: target ${fmt(target)}${unit}`;
    if(v==null)return `<span class="lv2-kpi k-none" title="${esc(tip)}">${esc(name)} –</span>`;
    const ok=v>=target;return `<span class="lv2-kpi ${ok?'k-pass':'k-fail'}" title="${esc(tip)}">${esc(name)} ${esc(fmt(v))}${unit} ${ok?'✓':'✗'}<span class="sr-only">${ok?' passes':' below target'}</span></span>`;
  }
  const PVRC=/^(RUN_PVR_REPAIR|PVR_REPAIR|A_PASS_PENDING_PVR)$/;
  function viewsPill(t){
    if(t.counting_reels==null||!t.sample_size)return '';
    const ok=t.counting_reels>=t.sample_size,mv=t.min_views||100,tip=`Reels with ${mv}+ views (others don't count)`;
    if(!t.published)return `<span class="lv2-kpi k-none" title="${esc(tip)}">Reels 0/${num(t.sample_size)}</span>`;
    return `<span class="lv2-kpi ${ok?'k-pass':'k-fail'}" title="${esc(tip)}">Reels ${num(t.counting_reels)}/${num(t.sample_size)} ${ok?'✓':'✗'}</span>`;
  }
  /* the Test's ad angles (ECs), each with its versions (RVs): green = US share at target, red = under, grey = not read yet.
     A version links to its Reel. */
  function ecBlock(t){
    const ecs=t.ecs||[];if(!ecs.length)return '';
    const tgt=t.usr_target||30;
    return `<ul class="lv2-ecs" aria-label="Ad angles">${ecs.map(e=>{const ok=e.usr==null?'':e.usr>=tgt?'k-pass':'k-fail';
      const head=e.unmatched?`<span class="lv2-ec-tag q">?</span><span class="lv2-ec-t dim">Not matched to an ad angle yet</span>`
        :`<span class="lv2-ec-tag">${esc(e.short)}</span><span class="lv2-ec-t" title="${esc(e.title||e.id)}">${esc(e.title||'Untitled angle')}</span>`;
      return `<li><div class="lv2-ec-h">${head}${e.usr!=null?`<span class="lv2-ec-us ${ok}">US ${Math.round(e.usr)}%</span>`:''}</div>
        <div class="lv2-rvs">${e.rvs.map(r=>{const c=r.us==null?(r.posted?'r-wait':'r-plan'):r.us>=tgt?'r-pass':'r-fail';
          const tip=`${r.rv||'Reel'}: ${r.us==null?'US not read yet':'US '+r.us+'%'} · reach ${r.reach==null?'—':num(r.reach)}${r.pv!=null?' · '+num(r.pv)+' profile visits':''}`;
          const body=`<b>${esc(r.rv||'·')}</b>${r.us!=null?`<span>${Math.round(r.us)}%</span>`:''}`;
          return r.url?`<a class="lv2-rv ${c}" href="${esc(r.url)}" target="_blank" rel="noopener" title="${esc(tip)}" aria-label="${esc(tip)}. Open the Reel">${body}</a>`
            :`<span class="lv2-rv ${c}" title="${esc(tip)}">${body}</span>`;}).join('')}</div></li>`;}).join('')}</ul>`;
  }
  function testCard(t){
    const head=`${esc(t.no)} · ${H_(String(t.account||'').replace(/\(\s+/g,'(').replace(/\s+\)/g,')'))}`,done=['passed','failed','discarded'].includes(t.status);
    let when='';
    if(t.waiting_reach)when=`Waiting for reach`;
    else if(t.decide_at&&!['passed','failed','discarded'].includes(t.status)){const m=(tms(t.decide_at)-Date.now())/60000;
      when=m>=0?`Decide ${until(t.decide_at)}`:`Decision due`;}
    let nx=t.next;if(nx&&PVRC.test(nx)&&t.stage!=='pvr_repair')nx=t.gate&&!PVRC.test(t.gate)?t.gate:null;  // v180: Stage A has no PVR gate
    const next=t.waiting_reach?'':(nx?(lab(nx)!=null?esc(lab(nx)):tagOther(nx)):(t.status&&!done?codeText(t.status):''));
    const kpis=done?'':`${viewsPill(t)}${pill('US',t.usr,t.usr_target,'%',v=>Number(v).toFixed(0))}${pill('Reach',t.reach,t.reach_floor,'',v=>Number(v)>=1000?(v/1000).toFixed(1)+'k':num(v))}${pill('Visits',t.pvr,t.pvr_target,'%',v=>Number(v).toFixed(2))}`;
    const cl=t.cluster&&t.cluster.label?`<p class="lv2-cl">${t.cluster.id?`<span class="lv2-cl-id">${esc(t.cluster.id)}</span>`:''}<span>${esc(t.cluster.label)}${t.format?` <small>· ${esc(t.format)}</small>`:''}</span></p>`:'';
    return `<li class="lv2-test"><b>${head}</b>${cl}
      ${kpis?`<div class="lv2-kpis">${kpis}</div>`:''}${done?'':ecBlock(t)}
      ${t.follow_on?`<p class="lv2-next">${esc(t.follow_on)}</p>`:next?`<p class="lv2-next">${next}</p>`:''}${when?`<p class="lv2-when ${t.waiting_reach?'':'w-due'}">${ic('clock',13)} ${esc(when)}</p>`:''}</li>`;
  }
  /* 6a. Stage B / Production: the Autopilot runs it (rule R6). One card per account x cluster: status, views per Reel against
     the account's own baseline, US share and profile visits against target, Reels posted / maturing / queued, and the
     Stage A angles feeding it. Same source as Conquer's Production health. */
  const PH_CLS={within:'s-ok',below:'s-bad',waiting:'s-idle',unscored:'s-warn',not_configured:'s-grey'};
  const kfmt=v=>v==null?'—':Number(v)>=1000?(v/1000).toFixed(1)+'k':num(Math.round(v));
  function prodCard(g,slots){
    const c=PH_CLS[g.status]||'s-grey',up=g.extra_views!=null&&g.extra_views>=0;
    const stat=(n,l)=>`<span class="lv2-pstat"><b>${num(n)}</b><small>${l}</small></span>`;
    return `<li class="lv2-prodc ${c}"><div class="lv2-prod-h"><b>${H_(g.handle||'')}</b>${slots?`<span class="lv2-slots" title="Production clusters on this account (max ${slots.slot_limit})">${num(slots.slots_used)}/${num(slots.slot_limit)} clusters</span>`:''}
        <span class="lv2-st ${c}"><i aria-hidden="true"></i>${esc(g.status_word||'—')}</span></div>
      <p class="lv2-cl">${g.cluster_id?`<span class="lv2-cl-id">${esc(g.cluster_id)}</span>`:''}<span>${esc(g.cluster||'')}${g.format?` <small>· ${esc(g.format)}</small>`:''}</span></p>
      <div class="lv2-lift" title="Average views per Reel: the account's frozen baseline, then Production's Reels at the same age">
        <span><small>Views per Reel</small><b>${kfmt(g.views_base)} <i aria-hidden="true">→</i> ${g.views_now==null?'<em>not read yet</em>':kfmt(g.views_now)}</b></span>
        ${g.extra_views!=null?`<span class="lv2-up ${up?'up':'down'}">${up?'+':'−'}${kfmt(Math.abs(g.extra_views))} extra views</span>`:''}</div>
      <div class="lv2-kpis">${pill('US',g.usr,g.usr_target,'%',v=>Number(v).toFixed(0))}${pill('Visits',g.pvr,g.pvr_target,'%',v=>Number(v).toFixed(2))}</div>
      <div class="lv2-pstats">${stat(g.posted,'posted')}${stat(g.maturing,'maturing')}${stat(g.scheduled+g.produced,'in queue')}</div>
      ${(g.feeding_ecs||[]).length?`<div class="lv2-feed-ecs"><small>Angles from ${esc((g.source_tests||[]).join(', '))}</small>${g.feeding_ecs.map(e=>`<span class="lv2-rv r-pass" title="${esc(e.title||'')}"><b>${esc(e.short||'EC')}</b><span>${Math.round(e.usr)}%</span> <em>${esc(e.title||'')}</em></span>`).join('')}</div>`:''}
      ${g.status!=='within'&&g.why?`<p class="lv2-next">${H_(g.why)}</p>`:''}</li>`;
  }
  function renderProd(){
    const el=$('#lv2-prod');if(!el||!S)return;const P=S.production||{},gs=P.groups||[];
    const slots=Object.fromEntries((P.accounts||[]).flatMap(a=>(a.groups||[]).map(k=>[k,a])));
    const m=S.mode||{};
    el.innerHTML=`<div class="lv2-card lv2-prod"><div class="lv2-h"><h2>Stage B · Production</h2><span class="lv2-count">${gs.length}</span>
        <span class="lv2-auto">${m.autopilot_on?'Autopilot runs this':'Runs by itself (rule R6)'}</span></div>
      ${P.error?`<p class="lv2-note n-bad">${esc(P.error)}</p>`:gs.length?`<ol class="lv2-prodl">${gs.map(g=>prodCard(g,slots[g.key])).join('')}</ol>`
        :'<p class="lv2-empty sm">No cluster in Stage B yet. A Stage A pass starts one.</p>'}</div>`;
  }
  function renderTests(){
    if(!S)return;const by={};(S.tests||[]).forEach(t=>(by[colOf(t)]=by[colOf(t)]||[]).push(t));
    const col=([k,l])=>{const ts=by[k]||[];if(!ts.length&&k!=='d')return '';if(k==='d')return `<details class="lv2-col done" data-k="col:d"${openSet.has('col:d')?' open':''}><summary><h3>${l}</h3><span class="lv2-count">${ts.length}</span></summary><ol>${ts.map(testCard).join('')}</ol></details>`;
      return `<div class="lv2-col"><div class="lv2-col-h"><h3>${l}</h3><span class="lv2-count">${ts.length}</span></div>${ts.length?`<ol>${ts.map(testCard).join('')}</ol>`:'<p class="lv2-empty sm">None</p>'}</div>`;};
    $('#lv2-tests').innerHTML=`<div class="lv2-card"><div class="lv2-h"><h2>Tests</h2></div><div class="lv2-board">${COLS.map(col).join('')}</div></div>`;
  }
  /* 7. spend vs caps */
  function bar(name,o,money){
    const v=o.value||0,cap=o.cap||0,f=cap?v/cap:0,cls=f>=1?'s-bad':f>=.7?'s-warn':'s-ok';
    return `<div class="lv2-bar"><div class="lv2-bar-h"><span>${esc(name)}</span><b>${money?usd(v):num(v)} <small>of ${money?usd(cap):num(cap)} cap</small></b></div>
      <div class="lv2-track2" role="meter" aria-label="${esc(name)}" aria-valuemin="0" aria-valuemax="${cap}" aria-valuenow="${v}"><i class="${cls}" style="width:${Math.min(100,f*100)}%"></i><em aria-hidden="true"></em></div>
      <small class="${cls}">${f>=1?'Cap reached':f>=.7?'Near the cap':Math.round(f*100)+'% used'}</small></div>`;
  }
  function renderSpend(){
    if(!S)return;const s=S.spend||{};const neg=(s.margin_pct??0)<(s.margin_target||50);
    $('#lv2-spend').innerHTML=`<div class="lv2-card"><div class="lv2-h"><h2>Spend</h2></div>
      ${bar('Today',s.day||{},true)}${bar('This month',s.month||{},true)}${bar('Reel jobs today',s.jobs||{},false)}
      <p class="lv2-money">NET 30 d <b>${usd(s.net_30d)}</b> · margin <b class="${neg?'m-neg':''}">${s.margin_pct==null?'—':String(s.margin_pct).replace('-','−')+'%'}</b> (target ${s.margin_target||50}%)</p>
</div>`;
  }
  /* 8. systems (collapsed) */
  function renderSystems(){
    const el=$('#lv2-systems');if(!el||!SY)return;
    const tBad=(SY.timers||[]).filter(t=>!t.ok),sBad=(SY.services||[]).filter(s=>!s.ok),pOff=(SY.pcs||[]).filter(p=>!p.online),errN=(SY.errors||[]).reduce((n,g)=>n+g.count,0);
    const sum=[`${(SY.timers||[]).length-tBad.length} of ${(SY.timers||[]).length} timers OK`,`${(SY.services||[]).length-sBad.length} of ${(SY.services||[]).length} services up`,
      `${pOff.length} PC${pOff.length===1?'':'s'} offline`,`${errN} error${errN===1?'':'s'} in 72 h`].join(' · ');
    const a=SY.age_s==null?null:SY.age_s/60;
    el.innerHTML=`<details class="lv2-card lv2-sys" data-k="sys"${openSet.has('sys')?' open':''}><summary><h2>Systems</h2><span class="lv2-sys-sum ${tBad.length||sBad.length?'p-warn':''}">${esc(sum)}</span>
        <span class="lv2-age ${a!=null&&a>4?'a-stale':a!=null&&a>2?'a-amber':''}">${a==null?'no data':a<1?'just now':esc(dur(a))+' old'}</span></summary>
      <div class="lv2-sys-grid">
        <div><h3>Timers</h3><ul class="lv2-mini">${(SY.timers||[]).map(t=>`<li class="${t.ok?'':'x'}"><span>${esc(t.what)} <small>${esc(t.schedule)}</small></span><time>${t.ok?'OK':'Failed'} · ${t.last?esc(ago(t.last)):'—'}</time></li>`).join('')}</ul></div>
        <div><h3>Services</h3><ul class="lv2-mini">${(SY.services||[]).map(s=>`<li class="${s.ok?'':'x'}"><span>${esc(s.unit)}</span><time>${s.ok?'running':esc(s.active||'stopped')}</time></li>`).join('')}</ul>
          <h3>PCs</h3><ul class="lv2-mini">${(SY.pcs||[]).map(p=>`<li class="${p.online?'':'x'}"><span>${esc(p.label||p.pc)}</span><time>${p.online?'online':'offline since '+esc(ict(p.last_seen))}</time></li>`).join('')}</ul></div>
        <div><h3>Errors, last 72 h</h3>${(SY.errors||[]).length?(SY.errors||[]).map(g=>`<div class="lv2-errg"><b>${esc(g.source)} <span class="lv2-count">${g.count}</span></b><ul class="lv2-mini">${g.items.map(i=>`<li class="x"><span>${H_(i.message)}${i.n>1?` <small>×${i.n}</small>`:''}</span><time>${esc(ict(i.at))}</time></li>`).join('')}</ul></div>`).join(''):'<p class="lv2-empty sm">No errors in the last 72 h.</p>'}
          ${SY.tracebacks_24h?`<p class="lv2-note n-bad">The planner crashed ${SY.tracebacks_24h} time(s) in 24 h.</p>`:''}</div>
      </div></details>`;
  }


  /* ---- v230 (Vincent 2026-10-29 07:05-07:07 ICT): health rows, CEO/COO Inbox with answer boxes, Production timeline ---- */
  const autoTag=()=>{const a=(S&&S.ops&&S.ops.auto)||{};if(a.today==null)return '';
    return ` · <button type="button" class="lv2-linkbtn" data-auto aria-expanded="false">${num(a.today)} auto-handled today / ${num(a.week)} in 7 days</button>`;};
  const roleView=()=>{try{const v=window.hfRoles&&hfRoles.view();return v==='ceo'||v==='coo'?v:'all';}catch(e){return 'all';}};
  function renderBadBots(){
    const el=$('#lv2-badbots');if(!el||!S)return;const h=S.health||{},b=h.bots||[];
    el.innerHTML=b.length?`<ul>${b.map(x=>`<li class="${x.status==='late'?'s-warn':'s-bad'}"><b>${esc(x.label)}</b> ${H_(x.why||x.status)}</li>`).join('')}</ul>`:'';
  }
  function renderAuto(){
    const el=$('#lv2-auto');if(!el||!S)return;const a=(S.ops&&S.ops.auto)||{},rows=a.last||[];
    const W={dedupe:'Merged a repeat',auto_close:'Closed (hole.fm already had the answer)',route:'Sent back to its bot',expire_recheck:'72 h re-check asked',park:'Parked',auto_approve:'Auto-approved',decision_card:'Daily decision card'};
    el.innerHTML=`<div class="lv2-card"><div class="lv2-h"><h2>Auto-handled</h2><a class="lv2-linkbtn" href="/api/ops/audit" target="_blank" rel="noopener">Full audit log</a></div>
      <ul class="lv2-mini">${rows.map(r=>`<li><span>${esc(W[r.action]||r.action)} · ${H_(r.evidence||'')} <small>${esc(r.rule||'')}</small></span><time>${esc(String(r.at_ict||'').slice(11))}</time></li>`).join('')||'<li class="lv2-empty sm">Nothing yet.</li>'}</ul></div>`;
  }
  const drafts={};
  function inboxItem(p){
    const sys=p.source==='system',opts=(p.asks_for||[]).slice(0,4),age=p.age_h!=null?(p.age_h<1?'just now':p.age_h<48?Math.round(p.age_h)+' h':Math.round(p.age_h/24)+' days'):'';
    const lines=(p.lines||[]).filter(Boolean);
    return `<li class="lv2-ib-item${p.alert?' alert':''}" data-pid="${esc(p.id)}">
      <div class="lv2-ib-q">${p.alert?`<span class="lv2-alert">${esc(p.alert)}</span> `:''}<b>${H_(p.title)}</b></div>
      ${lines.length>1?`<p class="lv2-ib-lines">${lines.map(l=>H_(l)).join(' · ')}</p>`:''}
      <p class="lv2-ib-meta">asked by ${esc(p.raised_by||'?')}${age?` · ${esc(age)}`:''}${p.count>1?` · asked ${p.count}×`:''}${p.recommendation?` · <span title="${esc(p.recommendation)}">recommends: ${H_(String(p.recommendation).slice(0,90))}</span>`:''}</p>
      ${sys?(p.link?`<a class="lv2-deep" href="${esc(p.link)}" data-go="${esc(String(p.link).slice(1))}">Open ${ic('arrow',13)}</a>`:''):`
      <form class="lv2-ib-form" data-answer="${esc(p.id)}">${opts.length?`<div class="lv2-ib-opts" role="group" aria-label="Options">${opts.map(o=>`<button type="button" class="lv2-opt" data-opt="${esc(o)}">${H_(o)}</button>`).join('')}</div>`:''}
        <label class="sr-only" for="ib-${esc(p.id)}">Your answer</label>
        <textarea id="ib-${esc(p.id)}" rows="2" maxlength="2000" placeholder="Your answer goes straight back to ${esc(p.raised_by||'the agent')}">${esc(drafts[p.id]||'')}</textarea>
        <div class="lv2-ib-act"><button type="submit" class="lv2-send">Send</button><span class="lv2-ib-msg" aria-live="polite"></span></div></form>`}</li>`;
  }
  function renderInbox(){
    const el=$('#lv2-inbox');if(!el||!S)return;
    if(el.contains(document.activeElement)&&document.activeElement.tagName==='TEXTAREA')return;   // never redraw under the person typing
    const ib=S.inbox||{ceo:[],coo:[]},v=roleView(),cols=v==='all'?['ceo','coo']:[v];
    const col=o=>{const all=ib[o]||[],pk=ib[o+'_parked']||[],more=openSet.has('ibm:'+o),it=more?all:all.slice(0,4);return `<div class="lv2-ib-col"><div class="lv2-h"><h2>${o==='ceo'?'Vincent (CEO)':'Elle (COO)'}</h2><span class="lv2-count">${all.length}</span></div>
      ${all.length?`<ol class="lv2-ib">${it.map(inboxItem).join('')}</ol>${all.length>4?`<button type="button" class="lv2-more-btn" data-ibmore="${o}">${more?'Show fewer':`Show ${all.length-4} more`}</button>`:''}`:`<p class="lv2-empty">${ic('ok',16)} Nothing needs ${o==='ceo'?'Vincent':'Elle'}.</p>`}
      ${pk.length?`<details class="lv2-parked" data-k="pk:${o}"${openSet.has('pk:'+o)?' open':''}><summary>${pk.length} parked (no answer for 6 days; on the daily decision card)</summary><ul class="lv2-mini">${pk.map(x=>`<li><span>${H_(x.title)}</span></li>`).join('')}</ul></details>`:''}</div>`;};
    el.innerHTML=`<div class="lv2-card lv2-inboxc"><div class="lv2-h"><h2>Inbox</h2><small>Only edge cases reach you (policy ${esc((S.ops&&S.ops.policy)||'')}). Your answer goes straight back to the agent.</small></div>
      <div class="lv2-ib-cols c${cols.length}">${cols.map(col).join('')}</div></div>`;
  }
  async function sendAnswer(form){
    const pid=form.dataset.answer,ta=$('textarea',form),msg=$('.lv2-ib-msg',form),btn=$('.lv2-send',form),text=(ta.value||'').trim();
    if(!text){msg.textContent='Write your answer first.';ta.focus();return;}
    btn.disabled=true;msg.textContent='Sending…';
    try{const r=await fetch('/api/ops/answer',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({problem_id:pid,text})});
      const d=await r.json().catch(()=>({error:'Bad response'}));
      if(!r.ok||d.error){msg.textContent=d.error||('HTTP '+r.status);btn.disabled=false;return;}
      delete drafts[pid];msg.textContent=`Sent as ${d.author}'s words (${d.at_ict}). ${d.to?`${d.to} sees it on its next read.`:''}`;
      setTimeout(loadSummary,800);
    }catch(e){msg.textContent=String(e);btn.disabled=false;}
  }
  /* Production timeline. v233 (Vincent 2026-10-29 08:17 ICT "the production timeline need it own timeline sort of like test
     timeline"): the SAME component as the Test timeline (hf-test-timeline.js, kind 'production', GET /api/production-timeline),
     mounted once; a new ops tick (live push / 5 s poll) refreshes its rows. v230's stacked cards are gone. */
  let prodBuilt=null;
  function renderProdTL(){
    const el=$('#lv2-prodtl');if(!el)return;const TLc=window.hfTestTimeline;
    if(!TLc){if(!el.firstChild)el.innerHTML='<div class="lv2-card"><div class="lv2-h"><h2>Production timeline</h2></div><div class="lv2-skel"></div></div>';return;}
    let host=$('#hf-prod-timeline',el);
    if(!host){el.innerHTML='';host=document.createElement('div');host.id='hf-prod-timeline';host.className='hf-card';el.appendChild(host);
      TLc.mount(host,{key:'production',kind:'production',zoom:'week'});prodBuilt=S&&S.ops&&S.ops.built_at;return;}
    const b=S&&S.ops&&S.ops.built_at;if(b&&b!==prodBuilt){prodBuilt=b;TLc.reload('production');}
  }
  /* the existing Test timeline (hf-test-timeline.js, week view) moves next to the Production timeline */
  function placeTestTL(){const slot=$('#lv2-testtl'),tl=document.getElementById('hf-test-timeline');if(slot&&tl&&tl.parentElement!==slot){slot.appendChild(tl);try{window.hfTestTimeline&&hfTestTimeline.refit(tl);}catch(e){}}}   // v233: refit = scroll back to today after the move
  /* the overview shows only the Inbox and the timelines; the other Conquer panels fold behind one button */
  let foldOpen=false;
  function foldOthers(){
    const c=$('#s-control'),bar=$('#lv2-foldbar');if(!c||!bar)return;
    const ov=!c.dataset.view||c.dataset.view==='overview';
    const keep=new Set(['s-live','hf-role-bar','cq']);/* v234: never fold the new Conquer views */
    const others=[...c.children].filter(k=>!keep.has(k.id)&&!k.classList.contains('hf-head')&&k.id!=='lv2-foldbar'&&k.tagName!=='SCRIPT');
    others.forEach(k=>k.classList.toggle('lv2-folded',ov&&!foldOpen));
    bar.hidden=!ov||!others.length;
    bar.innerHTML=`<button type="button" class="lv2-more-btn" data-foldall aria-expanded="${foldOpen}">${foldOpen?'Fold the other panels again':`Show ${others.length} other panel${others.length===1?'':'s'} (runway, weekly work, accounts …)`}</button>`;
    if(bar.parentElement!==c)c.appendChild(bar);
  }
  const boot=()=>{if(!mount())setTimeout(boot,300);};
  document.readyState==='loading'?document.addEventListener('DOMContentLoaded',boot):boot();
})();
