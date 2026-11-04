/* Autopilot page (owner 2026-10-25: "add it as its own page instead of being in Conquer and make it look good").
   Its own sidebar tab under Operate (#autopilot). Reads GET /api/autoloop and posts the same actions the old card did
   (sign / unsign / mode / slack / slack_test / answer / costs / lessons_reviewed / run). Conquer keeps a one-line status
   link only. Everything owner-facing is plain words; nothing here changes a rule without the owner's click. */
(function(){
  const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const J=u=>fetch(u,{credentials:'same-origin'}).then(r=>r.ok?r.json():{error:'HTTP '+r.status}).catch(e=>({error:String(e)}));
  const post=b=>fetch('/api/autoloop',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})
    .then(async r=>{let j={};try{j=await r.json();}catch(_){}return r.ok&&!j.error?j:{error:j.error||('HTTP '+r.status)};}).catch(e=>({error:String(e)}));
  const say=(m,k)=>{if(typeof window.toast==='function')window.toast(m,k==='err'?'err':undefined);};
  const usd=v=>v==null?'—':'$'+Number(v).toLocaleString(undefined,{maximumFractionDigits:2});
  const when=s=>s?String(s).slice(5,16).replace('T',' '):'never';

  /* icons: one stroke family (lucide geometry), decorative next to visible text */
  const P={check:'<path d="M20 6 9 17l-5-5"/>',alert:'<path d="m21.7 18-8-14a2 2 0 0 0-3.4 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3Z"/><path d="M12 9v4M12 17h.01"/>',
    stop:'<path d="M7.9 2h8.2L22 7.9v8.2L16.1 22H7.9L2 16.1V7.9Z"/><path d="M12 8v4M12 16h.01"/>',help:'<circle cx="12" cy="12" r="10"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01"/>',
    msg:'<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2Z"/>',shield:'<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/>',
    plane:'<path d="M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2Z"/>',
    play:'<path d="m6 3 14 9-14 9V3Z"/>',coin:'<circle cx="12" cy="12" r="10"/><path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8M12 18V6"/>',
    bot:'<rect x="3" y="11" width="18" height="10" rx="2"/><circle cx="12" cy="5" r="2"/><path d="M12 7v4M8 16h.01M16 16h.01"/>',clock:'<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>'};
  const ic=(k,s=16)=>`<svg class="ap-ic" viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[k]}</svg>`;
  const pill=(tone,label,icon)=>`<span class="ap-pill ${tone}">${icon?ic(icon,13):''}${esc(label)}</span>`;

  const NAMES={R1:'Qualification',R2:'Stage A',R3:'Accounts',R4:'Spend caps',R5:'PPV price band',R6:'Stage B & Production',R7:'Scale',
    R8:'Stops & alerts',R9:'Lessons',R10:'Cluster to account',R11:'New sources & first jobs',R12:'Funnel tests',R13:'PPV prices'};
  const GROUPS=[['Decisions',['R1','R2','R6','R3']],['Money',['R4','R5','R7']],['Safety',['R8']],['Autopilot mode only',['R9','R10','R11','R12','R13']]];
  const FIELD={incomplete_wait_days:'Wait days before asking',warm_spares:'Warm spare accounts',generation_month_usd:'Generation $ / month',
    tools_month_usd:'Fixed costs $ / month',ppv_min_usd:'Lowest PPV $',ppv_max_usd:'Highest PPV $',margin_min_pct:'Minimum margin %',
    cost_per_net_max_cents:'Max cost per $1 NET (cents)',accounts_max:'Max accounts',failed_jobs_pause:'Failed jobs before alert',
    no_jobs_hours:'Hours without a job',post_late_hours:'Hours a post may be late',rollback_hours:'Test window (hours)'};
  const MONEY=new Set(['generation_month_usd','tools_month_usd','ppv_min_usd','ppv_max_usd','margin_min_pct','cost_per_net_max_cents','accounts_max']);
  let D=null,busy=false;

  /* ---------- mount: sidebar tab + section + Conquer status line ---------- */
  function mount(){
    if($('#s-autopilot'))return true;
    const nav=$('.hf-nav'),control=$('#s-control');if(!nav||!control)return false;
    const t=document.createElement('div');t.className='tab';t.dataset.tab='autopilot';t.setAttribute('role','button');t.tabIndex=0;
    t.innerHTML=`<span class="e">${ic('plane',15)}</span>Autopilot<span class="ap-navbadge" hidden></span>`;
    t.onclick=()=>window.tab('autopilot');t.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();window.tab('autopilot');}};
    const after=$('.hf-nav .tab[data-tab="coo"]')||$('.hf-nav .tab[data-tab="control"]');(after?after.after(t):nav.prepend(t));
    const sec=document.createElement('section');sec.className='autopilot';sec.id='s-autopilot';
    sec.innerHTML=`<div class="hf-head"><span class="hf-head-ic" style="--a:#a78bfa;--b:#6d28d9">${ic('plane',20)}</span><div class="hf-head-text"><h1>Autopilot</h1>
      <p>Runs the business on the rules you sign. Asks you only what the rules can't decide.</p></div>
      <div class="hf-head-actions"><button class="btn small ghost ap-run" type="button">${ic('play',14)} Run now</button></div></div><div id="ap-root" aria-live="polite"><div class="ap-skel"></div><div class="ap-skel"></div></div>`;
    control.parentNode.insertBefore(sec,control.nextSibling);
    $('.ap-run',sec).onclick=()=>act({action:'run'},'Autopilot ran');
    const prev=window.tab;
    window.tab=function(k,...a){const r=prev.call(this,k,...a);if(k==='autopilot'){load();history.replaceState(null,'','#autopilot');}return r;};
    window.addEventListener('hashchange',()=>{if(location.hash==='#autopilot')window.tab('autopilot');});
    if(location.hash==='#autopilot')window.tab('autopilot');
    J('/api/autoloop').then(d=>{if(!d.error){D=d;badge();strip();}});
    return true;
  }
  function badge(){
    const n=(D.exceptions||[]).filter(e=>e.status==='open').length,b=$('.ap-navbadge');if(!b)return;
    b.hidden=!n;b.textContent=n;b.setAttribute('aria-label',`${n} question${n===1?'':'s'} for you`);
  }
  function strip(){ /* Conquer: one quiet line that links here */
    const today=$('#hf-today');if(!today)return;let s=$('#ap-strip');
    if(!s){s=document.createElement('button');s.id='ap-strip';s.type='button';s.className='ap-strip';s.onclick=()=>window.tab('autopilot');today.parentNode.insertBefore(s,today);}
    const p=D.policy||{},m=D.autopilot_mode||{},q=(D.exceptions||[]).filter(e=>e.status==='open').length,c=(D.alerts||[]).filter(a=>a.level==='critical').length;
    s.innerHTML=`${ic('plane',15)}<b>Autopilot</b><span>${p.live?(m.on?'Autopilot mode on':'Live, asking you'):'Preview: rules not signed'}</span>
      ${q?pill('warn',`${q} question${q>1?'s':''}`,'help'):''}${c?pill('bad',`${c} critical`,'stop'):''}<span class="ap-strip-go">Open</span>`;
  }

  /* ---------- page ---------- */
  async function load(){
    const root=$('#ap-root');if(!root)return;
    const d=await J('/api/autoloop');
    if(d.error){root.innerHTML=`<div class="ap-card ap-empty">${ic('alert')}<p>Autopilot is unavailable (${esc(d.error)}).</p><button class="btn small" type="button" onclick="hfAutopilot.load()">Retry</button></div>`;return;}
    D=d;badge();strip();render(root);
  }
  function render(root){
    const p=D.policy||{},live=!!p.live,m=D.autopilot_mode||{},sl=m.slack||{},q=(D.exceptions||[]),al=D.alerts||[];
    const open=q.filter(e=>e.status==='open'),crit=al.filter(a=>a.level==='critical');
    root.innerHTML=`
    <div class="ap-status">
      ${tile(live?'good':'warn',live?'check':'shield','Rules',live?'Signed':'Not signed',live?`Signed ${when((p.signed||{}).at)}`:'Preview: it shows what it would do and changes nothing.')}
      ${tile(m.on?'good':'mut','plane','Autopilot mode',m.on?'On':'Off',m.on?`Since ${when(m.on_at)}. You hear only edge cases.`:(live?'Turn it on when you step away.':'Needs signed rules first.'),
        `<button class="ap-switch" type="button" role="switch" aria-checked="${!!m.on}" aria-label="Autopilot mode" ${live||m.on?'':'disabled'} data-act="mode-toggle"><span></span></button>`)}
      ${tile(sl.connected?'good':'mut','msg','Slack',sl.connected?'Connected':'Not connected',sl.connected?(sl.waiting?`${sl.waiting} message(s) waiting`:'Edge cases arrive here.'):'Connect it below so edge cases reach you.')}
      ${tile(open.length||crit.length?'warn':'good','help','Needs you',`${open.length} question${open.length===1?'':'s'}`,crit.length?`${crit.length} critical alert${crit.length>1?'s':''}`:`Last run ${when(D.last_run)}`)}
    </div>

    <div class="ap-lanes" aria-label="Who decides each stage">
      ${lane('Qualification','Decides by itself','good')}${lane('Stage A',m.on?'Decides by itself (you are away)':'Asks you with its pick','warn')}${lane('Stage B & Production','Runs by itself','good')}
    </div>

    ${open.length||al.length?`<div class="ap-card ap-needs"><div class="ap-card-h"><h2>${ic('help',18)} Needs you</h2><span class="ap-sub">Answer here or tell the Chief of Staff "4 yes".</span></div>
      ${al.map(alert).join('')}${q.map(question).join('')}</div>`:
      `<div class="ap-card ap-calm">${ic('check',20)}<div><b>Nothing needs you.</b><p>The autopilot and the bots are working. Last run ${when(D.last_run)}.</p></div></div>`}

    <div class="ap-grid">
      <div class="ap-col">
        ${activity(live)}
        ${botTasks()}
      </div>
      <div class="ap-col">
        ${money()}
        ${modeCard(m,live)}
        ${slackCard(sl)}
      </div>
    </div>

    ${rulesCard(p,live)}
    <div class="ap-more">${costsBlock()}${lessons()}${funnel()}${attribution()}${insights()}</div>`;
    wire(root);
    costs();
  }
  const tile=(tone,icon,label,value,sub,extra='')=>`<div class="ap-tile ${tone}"><div class="ap-tile-h"><span class="ap-tile-ic">${ic(icon,16)}</span><span>${esc(label)}</span>${extra}</div>
    <div class="ap-tile-v">${esc(value)}</div><p>${esc(sub)}</p></div>`;
  const lane=(name,txt,tone)=>`<div class="ap-lane ${tone}"><span class="ap-dot" aria-hidden="true"></span><b>${esc(name)}</b><span>${esc(txt)}</span></div>`;
  function alert(a){const crit=a.level==='critical';
    return `<div class="ap-alert ${crit?'bad':'warn'}">${ic(crit?'stop':'alert',18)}<div><b>${esc(a.title)}</b>${a.detail?`<p>${esc(a.detail)}</p>`:''}
      <span class="ap-meta">${crit?'Critical':'Warning'}${a.owner?` · ${esc(a.owner)} bot is on it`:''}</span></div></div>`;}
  function question(e){
    const done=e.status!=='open';
    return `<div class="ap-q${done?' done':''}"><div class="ap-q-n">Q${e.n}</div><div class="ap-q-b">
      <b>${esc(e.question||e.code)}</b>
      <span class="ap-meta">${[e.test_id&&e.test_id!=='-'?e.test_id:'',e.account||'',e.raised_by?'from '+e.raised_by:'',e.level==='critical'?'critical':''].filter(Boolean).map(esc).join(' · ')}</span>
      ${e.why?`<p>${esc(e.why)}</p>`:''}
      ${(e.options||[]).length?`<ol class="ap-opts">${e.options.map(o=>`<li>${esc(o)}</li>`).join('')}</ol>`:''}
      ${e.recommendation?`<div class="ap-rec">${ic('check',13)} ${esc(e.recommendation)}</div>`:''}
      ${done?`<div class="ap-answered">${e.status==='done'?'Done':'Answered'}: ${esc(e.answer||e.result||'')}</div>`:
      `<div class="ap-ans">${e.recommendation?`<button class="btn small" type="button" data-act="yes" data-n="${e.n}">Yes, do it</button>`:''}
        <label class="ap-vh" for="ap-a-${e.n}">Your answer to Q${e.n}</label><input id="ap-a-${e.n}" type="text" placeholder="${e.recommendation?'Or write your own answer':'Your answer'}">
        <button class="btn small ghost" type="button" data-act="answer" data-n="${e.n}">Answer</button></div>`}
    </div></div>`;}
  function activity(live){
    const rows=live?(D.actions||[]).slice(0,10).map(a=>({t:a.at,r:a.rule,id:a.test_id,x:a.result||('failed: '+(a.error||'')),bad:!!a.error})):
      (D.would||[]).map(w=>({t:null,r:w.rule,id:w.test_id,x:w.summary||w.code}));
    return `<div class="ap-card"><div class="ap-card-h"><h2>${ic('clock',18)} ${live?'Recent actions':'Would do now'}</h2>${live?'':pill('mut','Preview')}</div>
      ${rows.length?`<ul class="ap-feed">${rows.map(r=>`<li class="${r.bad?'bad':''}"><span class="ap-rule">${esc(r.r)}</span><div><b>${esc(r.id||'')}</b> ${esc(r.x)}${r.t?`<span class="ap-meta">${when(r.t)}</span>`:''}</div></li>`).join('')}</ul>`:
      `<p class="ap-emptyline">Nothing at a decision point right now.</p>`}</div>`;}
  function botTasks(){const b=D.bot_tasks||[];if(!b.length)return '';
    return `<div class="ap-card"><div class="ap-card-h"><h2>${ic('bot',18)} Bot work</h2><span class="ap-sub">The Chief of Staff hands these out.</span></div>
      <ul class="ap-feed">${b.map(t=>`<li><span class="ap-rule">${esc(t.bot)}</span><div><b>${esc(t.test_id||'')}</b> ${esc(t.summary||t.code)}</div></li>`).join('')}</ul></div>`;}
  function money(){const m=D.money||{},g=m.generation_detail||{},paused=D.paid_jobs_paused;
    const k=(l,v,s)=>`<div class="ap-kpi"><span>${esc(l)}</span><b>${v}</b>${s?`<small>${esc(s)}</small>`:''}</div>`;
    return `<div class="ap-card"><div class="ap-card-h"><h2>${ic('coin',18)} Money · ${esc(m.month||'this month')}</h2></div>
      ${paused?`<div class="ap-alert bad">${ic('stop',16)}<div><b>New paid jobs are paused</b><p>${esc(paused.reason||'')}</p></div></div>`:''}
      <div class="ap-kpis">${k('NET',usd(m.net))}${k('Generation',usd(m.generation),`jobs ${usd(g.factory_reports)} · WaveSpeed ${usd(g.wavespeed_ledger)}`)}
      ${k('Fixed costs',usd(m.fixed_total),`${m.fixed_items||0} on your list`)}${k('Margin',m.margin_pct==null?'—':m.margin_pct+'%')}${k('Cost per $1 NET',m.cost_per_net==null?'—':usd(m.cost_per_net))}</div></div>`;}
  function modeCard(m,live){
    return `<div class="ap-card"><div class="ap-card-h"><h2>${ic('plane',18)} Day limits</h2><span class="ap-sub">In Autopilot mode, past either limit new paid jobs wait for tomorrow.</span></div>
      <div class="ap-form">
        <label class="ap-field"><span>Daily spend limit ($)</span><input type="number" min="0" id="ap-day-usd" value="${esc(m.daily_spend_usd??50)}"></label>
        <label class="ap-field"><span>Reel jobs a day</span><input type="number" min="0" id="ap-day-jobs" value="${esc(m.jobs_per_day??8)}"></label>
        <button class="btn small ghost" type="button" data-act="limits">Save limits</button>
      </div><p class="ap-help">0 means no limit.${live?'':' Autopilot mode itself needs signed rules.'}</p></div>`;}
  function slackCard(sl){
    return `<div class="ap-card"><div class="ap-card-h"><h2>${ic('msg',18)} Slack</h2>${sl.connected?pill('good','Connected','check'):pill('mut','Not connected')}</div>
      ${sl.connected?`<div class="ap-row"><button class="btn small" type="button" data-act="slack-test">Send a test message</button><button class="btn small ghost" type="button" data-act="slack-change">Change</button></div>`:''}
      <div class="ap-slack" ${sl.connected?'hidden':''}>
        <ol class="ap-steps"><li>Open <a href="https://api.slack.com/apps?new_app=1" target="_blank" rel="noopener">api.slack.com/apps</a> → Create New App → From scratch, name it "hole.fm autopilot".</li>
          <li>Incoming Webhooks → On → Add New Webhook → pick the channel or your DM → Allow.</li><li>Paste the webhook URL here.</li></ol>
        <div class="ap-row"><label class="ap-vh" for="ap-hook">Slack webhook URL</label><input id="ap-hook" type="password" autocomplete="off" placeholder="https://hooks.slack.com/services/…">
          <button class="btn small" type="button" data-act="slack-save">Save</button></div></div>
      ${(sl.last||[]).length?`<ul class="ap-feed slim">${sl.last.slice(0,3).map(x=>`<li><span class="ap-rule">${x.sent_at?'sent':'waiting'}</span><div>${esc(x.text||'')}<span class="ap-meta">${when(x.queued_at)}${x.error?' · '+esc(x.error):''}</span></div></li>`).join('')}</ul>`:''}</div>`;}
  function rulesCard(p,live){
    const rules=p.rules||{},txt=p.text||{};
    const row=k=>{const r=rules[k];if(!r)return '';const nums=Object.entries(r).filter(([kk])=>kk!=='on');
      return `<div class="ap-rulerow"><label class="ap-toggle"><input type="checkbox" data-rule="${k}" data-key="on" ${r.on?'checked':''}><span class="ap-tg" aria-hidden="true"></span>
        <span class="ap-vh">${k} ${esc(NAMES[k]||'')} on</span></label><div class="ap-rule-b"><b><span class="ap-rule">${k}</span> ${esc(NAMES[k]||'')}</b><p>${esc(txt[k]||'')}</p>
        ${nums.length?`<div class="ap-nums">${nums.map(([kk,v])=>`<label class="ap-field sm"><span>${esc(FIELD[kk]||kk)}</span><input type="number" min="${MONEY.has(kk)?0:1}" data-rule="${k}" data-key="${kk}" value="${esc(v)}"></label>`).join('')}</div>`:''}</div></div>`;};
    const changed=!live&&p.signed;
    return `<details class="ap-card ap-rules" ${live?'':'open'}><summary><h2>${ic('shield',18)} Rules</h2>${live?pill('good','Signed '+when((p.signed||{}).at),'check'):changed?pill('warn','Changed since you signed'):pill('warn','Not signed')}</summary>
      <p class="ap-help ap-signnote">${live?'Saving a changed value puts the autopilot back in preview until you sign again.':changed?'You changed values after signing: the autopilot is in preview until you sign again.':'Save values any time; nothing acts until you sign.'}</p>
      ${GROUPS.map(([g,ks])=>`<div class="ap-rgroup"><h3>${esc(g)}</h3>${ks.map(row).join('')}</div>`).join('')}
      <div class="ap-sign"><label class="ap-field"><span>Type <b>I sign</b> to ${live?'re-sign the changed rules':'sign these rules'}</span><input id="ap-words" type="text" autocomplete="off" placeholder="I sign"></label>
        <button class="btn" type="button" data-act="sign">${live?'Re-sign rules':'Sign rules'}</button>
        <button class="btn small ghost" type="button" data-act="save-rules">Save values${live?' (needs signing again)':''}</button>
        ${live?'<button class="btn small ghost ap-danger" type="button" data-act="unsign">Back to preview</button>':''}</div></details>`;}
  const fold=(title,count,body)=>`<details class="ap-card ap-fold"><summary><h2>${esc(title)}</h2>${count!=null?`<span class="ap-count">${esc(count)}</span>`:''}</summary>${body}</details>`;
  const costsBlock=()=>fold('Monthly costs',null,'<div id="ap-costs"><p class="ap-emptyline">Loading…</p></div>');
  function lessons(){const L=D.lessons_to_review||{},rows=(L.lessons||[]).slice(-10).reverse();
    return fold('Lessons to review',L.count||0,`${rows.length?`<ul class="ap-feed">${rows.map(x=>`<li><span class="ap-rule">${esc(x.test_id)}</span><div>${esc(x.learned||'')}<span class="ap-meta">${when(x.at)}</span></div></li>`).join('')}</ul>`:'<p class="ap-emptyline">None since your last review.</p>'}
      <div class="ap-row"><button class="btn small ghost" type="button" data-act="lessons">Mark this week reviewed</button></div>`);}
  function funnel(){const F=Array.isArray(D.funnel_tests)?D.funnel_tests:[];
    return fold('Funnel tests',F.filter(t=>t.status==='running').length+' running',F.length?`<ul class="ap-feed">${F.map(t=>`<li><span class="ap-rule">${esc(t.status||'')}</span><div><b>${esc(t.page_id||'')}</b> ${esc((t.change||[]).join(', '))} · ${esc(t.hypothesis||'')}${t.result&&t.result.why?`<span class="ap-meta">${esc(t.result.why)}</span>`:''}</div></li>`).join('')}</ul>`:'<p class="ap-emptyline">No funnel test yet. The Growth bot runs one at a time in Autopilot mode.</p>');}
  function attribution(){const N=D.net_attribution||{},c=N.coverage||{},t=Object.entries(N.by_test||{});
    return fold('NET traced',c.net_total==null?null:`${usd(c.net_attributed)} of ${usd(c.net_total)}`,`<p class="ap-help">${esc(N.note||'Not computed yet.')}</p>${t.length?`<ul class="ap-feed">${t.map(([k,v])=>`<li><span class="ap-rule">${esc(k)}</span><div>${usd(v.net)}${v.net_per_1m_views!=null?` · ${usd(v.net_per_1m_views)} per 1M views`:''}</div></li>`).join('')}</ul>`:''}`);}
  function insights(){const I=D.insights||{},a=Object.entries(I.accounts||{});
    return fold('Organic US estimate',null,`${a.length?`<ul class="ap-feed">${a.map(([k,v])=>`<li><span class="ap-rule">${v.us_pct_est==null?'n/a':esc(v.us_pct_est)+'%'}</span><div><b>${esc(k)}</b>${v.us_pct_est==null?` ${esc(v.why||v.basis||'')}`:' US, engaged audience, 7 days'}</div></li>`).join('')}</ul>`:'<p class="ap-emptyline">Not read yet.</p>'}<p class="ap-help">${esc(I.note||'')}</p>`);}

  /* ---------- costs (own endpoint) ---------- */
  async function costs(){
    const box=$('#ap-costs');if(!box)return;const c=await J('/api/autoloop/costs');const items=c.items||[];
    const row=it=>`<div class="ap-cost"><label class="ap-vh">Cost name</label><input type="text" placeholder="Name (e.g. Zernio)" value="${esc(it.name||'')}" data-f="name">
      <label class="ap-vh">USD a month</label><input type="number" min="0" step="0.01" placeholder="$ / month" value="${esc(it.usd_month??'')}" data-f="usd_month">
      <label class="ap-vh">Kind</label><select data-f="kind">${['tools','accounts','people','other'].map(k=>`<option ${it.kind===k?'selected':''}>${k}</option>`).join('')}</select>
      <button class="btn small ghost" type="button" aria-label="Remove this cost" data-act="cost-del">Remove</button></div>`;
    box.innerHTML=`<div class="ap-costs">${items.map(row).join('')}</div><div class="ap-row"><button class="btn small ghost" type="button" data-act="cost-add">Add a cost</button>
      <button class="btn small" type="button" data-act="costs-save">Save costs</button>${c.updated?`<span class="ap-meta">Saved ${when(c.updated)}</span>`:''}</div>`;
    box.onclick=e=>{const b=e.target.closest('[data-act]');if(!b)return;
      if(b.dataset.act==='cost-del')b.closest('.ap-cost').remove();
      if(b.dataset.act==='cost-add')$('.ap-costs',box).insertAdjacentHTML('beforeend',row({kind:'tools'}));
      if(b.dataset.act==='costs-save'){const items=$$('.ap-cost',box).map(r=>({name:$('[data-f=name]',r).value.trim(),usd_month:Number($('[data-f=usd_month]',r).value||0),kind:$('[data-f=kind]',r).value})).filter(x=>x.name);
        act({action:'costs',items},'Costs saved');}};
  }

  /* ---------- actions ---------- */
  async function act(body,msg,btn){
    if(busy)return;busy=true;if(btn){btn.disabled=true;btn.setAttribute('aria-busy','true');}
    const r=await post(body);busy=false;if(btn){btn.disabled=false;btn.removeAttribute('aria-busy');}
    if(r.error){say(r.error,'err');return false;}say(msg);await load();return true;
  }
  function wire(root){
    root.onclick=e=>{const b=e.target.closest('[data-act]');if(!b||b.closest('#ap-costs'))return;const a=b.dataset.act,n=Number(b.dataset.n);
      if(a==='yes')return act({action:'answer',n,text:'yes'},`Q${n}: yes recorded`,b);
      if(a==='answer'){const v=($('#ap-a-'+n)||{}).value?.trim();if(!v){say('Write your answer first','err');$('#ap-a-'+n)?.focus();return;}return act({action:'answer',n,text:v},'Answer saved',b);}
      if(a==='mode-toggle'){const on=b.getAttribute('aria-checked')!=='true';if(!on&&!confirm('Turn Autopilot mode off? Alerts go back to the dashboard only.'))return;
        return act({action:'mode',on},on?'Autopilot mode on: Slack only for edge cases':'Autopilot mode off',b);}
      if(a==='limits')return act({action:'mode',daily_spend_usd:Number($('#ap-day-usd').value||0),jobs_per_day:Number($('#ap-day-jobs').value||0)},'Limits saved',b);
      if(a==='slack-change'){const s=$('.ap-slack',root);s.hidden=false;$('#ap-hook')?.focus();return;}
      if(a==='slack-save'){const v=$('#ap-hook').value.trim();if(!v){say('Paste the webhook URL first','err');return;}return act({action:'slack',webhook:v},'Slack connected',b);}
      if(a==='slack-test')return act({action:'slack_test'},'Test message sent to Slack',b);
      if(a==='lessons')return act({action:'lessons_reviewed'},'Lessons marked reviewed',b);
      if(a==='unsign'){if(confirm('Put the autopilot back in preview? It stops deciding.'))return act({action:'unsign'},'Autopilot back in preview',b);return;}
      if(a==='sign'||a==='save-rules'){const rules={};$$('.ap-rules [data-rule]',root).forEach(i=>{(rules[i.dataset.rule]=rules[i.dataset.rule]||{})[i.dataset.key]=i.type==='checkbox'?i.checked:Number(i.value);});
        if(a==='sign')return act({action:'sign',rules,words:$('#ap-words').value||''},'Rules signed: the autopilot is live',b);
        if((D.policy||{}).live&&!confirm('Save these values? The autopilot goes back to preview until you sign again.'))return;
        return act({action:'save_rules',rules},(D.policy||{}).live?'Values saved: sign again to go live':'Values saved (not signed)',b);}
    };
  }

  window.hfAutopilot={load,mount};
  let tries=0;(function boot(){if(mount())return;if(++tries<40)setTimeout(boot,150);})();
})();
