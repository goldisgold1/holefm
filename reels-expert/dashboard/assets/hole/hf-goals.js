/* Weekly KPIs and monthly OKRs (owner 2026-10-14). Today: a "This week" card under the one-thing row, plus key-result badges
   on the Macro roadmap. Goals page: this month's OKRs (read as cards, edited one objective at a time), each account's
   posting cadence (one table, one Save), and the log for posts made outside Zernio. Data: GET / POST /api/goals
   (core/goals.py). Weekly targets are calculated there (cadence × 7, monthly key result × 7 / days in month); this file
   never invents a number. UI pass 2026-10-14 (ui-ux-pro-max): visible labels, one primary action per section, empty state
   with a next step, bullet-style progress (value / target as text + a "by now" marker), dark native selects, 44 px targets. */
(()=>{
  const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const J=u=>fetch(u,{credentials:'same-origin'}).then(r=>r.ok?r.json():{error:'HTTP '+r.status}).catch(e=>({error:String(e)}));
  // A save that a restart or a full queue drops (502 / reset) is retried once; any other failure is shown, never swallowed.
  const send=async b=>{for(let i=0;i<2;i++){try{const r=await fetch('/api/goals',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});
      if([502,503,504].includes(r.status)&&i===0){await new Promise(x=>setTimeout(x,1500));continue;}
      const j=await r.json().catch(()=>null);
      if(!r.ok)return {error:(j&&(j.error||j.message))||`The server answered ${r.status}. Try again.`};
      return j&&j.ok===true?j:{error:(j&&j.error)||'The server did not confirm the save. Try again.'};}
    catch(e){if(i===0){await new Promise(x=>setTimeout(x,1500));continue;}return {error:'Could not reach the server. Check the connection and try again.'};}}};
  const fmt=v=>v==null?'—':(Math.round(v*10)/10).toLocaleString();
  const money=(v,u)=>u==='$'&&v!=null?'$'+fmt(v):fmt(v);
  const STATUS={done:['pass','Done'],on_pace:['pass','On pace'],behind:['below','Behind'],unknown:['unscored','No data'],
                no_target:['unscored','No target'],off:['unscored','Off']};
  const chip=(st,label)=>{const [t,l]=STATUS[st]||['unscored',st];return `<span class="hf-chip ${t}">${esc(label||l)}</span>`;};
  const meter=(a,t,e,label)=>{const max=Math.max(t||0,a||0,1),pa=Math.min(100,(a||0)/max*100),pe=Math.min(100,(e||0)/max*100);
    return `<span class="hfg-meter" role="img" aria-label="${esc(label||`${fmt(a)} of ${fmt(t)}`)}"><i style="width:${pa.toFixed(1)}%"></i>${t?`<b style="left:${pe.toFixed(1)}%" title="Where you should be by now: ${fmt(e)}"></b>`:''}</span>`;};
  const KIND_LABEL={normal_reels:'Normal Reels',trial_reels:'Trial Reels',stories:'Stories',carousels:'Carousels'};
  const KIND_ONE={normal_reels:'Normal Reel',trial_reels:'Trial Reel',stories:'Story',carousels:'Carousel'};
  const SVG=(d,w=16)=>`<svg viewBox="0 0 24 24" width="${w}" height="${w}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const I={left:SVG('<path d="m15 18-6-6 6-6"/>'),right:SVG('<path d="m9 18 6-6-6-6"/>'),down:SVG('<path d="m6 9 6 6 6-6"/>',14),
           x:SVG('<path d="M18 6 6 18M6 6l12 12"/>'),target:SVG('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',22),
           plus:SVG('<path d="M12 5v14M5 12h14"/>',14),spark:SVG('<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',14)};
  let G=null,OPEN=new Set(),MONTH=null,BUSY=false,EDIT=null,DRAFT=null,LOGKIND='stories',LOGN=1,LOGALL=false,LOAD_SEQ=0,LOAD_ERROR=null;
  const say=(id,msg,bad)=>{const el=$('#'+id);if(!el)return;el.textContent=msg;el.className='hfg-say'+(bad?' bad':'');clearTimeout(el._t);if(!bad)el._t=setTimeout(()=>{el.textContent='';},4500);};

  // A restart (deploy) answers 502/503 for a few seconds: retry quietly before showing an error.
  async function load(fresh){const seq=++LOAD_SEQ;let next;
    for(let i=0;i<4;i++){next=await J('/api/goals'+(fresh?'?fresh=1':''));
      if(seq!==LOAD_SEQ)return G;
      if(!next||!next.error||!/HTTP 50[234]|Failed to fetch|NetworkError/.test(String(next.error)))break;await new Promise(r=>setTimeout(r,2500));}
    if(seq!==LOAD_SEQ)return G;
    LOAD_ERROR=next&&next.error||(!next||!next.month||!next.okrs?'The server returned incomplete goals data.':null);
    // A failed refresh must never replace the month used by an open editor.
    if(!LOAD_ERROR)G=next;else if(!G||G.error)G={error:LOAD_ERROR};
    if(!MONTH&&G&&G.month)MONTH=G.month.key;return G;}

  /* ---------- Today: This week ---------- */
  function outRow(r){
    const open=OPEN.has(r.metric),n=r.accounts.filter(a=>a.enabled).length,gap=Math.ceil(Math.max(0,(r.expected||0)-(r.actual||0)));
    return `<div class="hfg-row ${r.status}">
      <button type="button" class="hfg-main" aria-expanded="${open}" aria-controls="hfg-acc-${r.metric}" onclick="hfGoals.toggle('${r.metric}')">
        <span class="hfg-l"><b>${esc(r.label)}</b><small>${r.per==='day'?'Daily cadence × 7':'Weekly cadence'} · ${n} account${n===1?'':'s'}</small>${r.production?`<small>${fmt(r.production.target)} unique assets to prepare: ${r.production.groups.map(g=>g.scope==='shared'?`shared set of ${fmt(g.target)}`:`${esc(g.handles[0])}: ${fmt(g.target)} account-specific`).join('; ')}. Asset completion is tracked in Weekly; posts are logged per account.</small>`:''}</span>
        <span class="hfg-n"><b>${fmt(r.actual)}</b><span>/ ${fmt(r.target)}</span></span>${chip(r.status,r.status==='behind'?`Behind by ${fmt(gap)}`:null)}
        <span class="hfg-caret">${I.down}</span>
        ${meter(r.actual,r.target,r.expected,`${r.label}: ${fmt(r.actual)} of ${fmt(r.target)}, about ${fmt(r.expected)} expected by now`)}</button>
      ${open?`<ul class="hfg-accts" id="hfg-acc-${r.metric}">${r.accounts.filter(a=>a.enabled||a.actual).map(a=>`<li><span class="hfg-h">${esc(a.handle)}</span>
        <span class="hfg-n"><b>${fmt(a.actual)}</b><span>/ ${fmt(a.target)}</span></span>${chip(a.status)}
        <button type="button" class="btn small ghost hfg-plus" onclick="hfGoals.logOne('${esc(a.id)}','${r.metric}',this)" aria-label="Log one ${esc(KIND_ONE[r.metric])} for ${esc(a.handle)}">${I.plus}1</button></li>`).join('')
        ||'<li class="hf-empty">No account has this cadence on.</li>'}</ul>`:''}
    </div>`;
  }
  function krRows(krs){
    const by={};krs.forEach(k=>{(by[k.objective_id]=by[k.objective_id]||{title:k.objective,rows:[]}).rows.push(k);});
    return Object.values(by).map(o=>`<div class="hfg-obj"><small>${esc(o.title)}</small>${o.rows.map(k=>{
      const flow=k.kind==='flow',a=flow?k.week_actual:k.month_actual,t=flow?k.week_target:k.month_target;
      return `<div class="hfg-row ${k.status}"><div class="hfg-main static">
        <span class="hfg-l"><b>${esc(k.label)}${k.account_handle?` · ${esc(k.account_handle)}`:''}</b><small>${flow?`This week · month ${money(k.month_actual,k.unit)} / ${money(k.month_target,k.unit)}`:'Where it stands now · month target'}</small></span>
        <span class="hfg-n"><b>${money(a,k.unit)}</b><span>/ ${money(t,k.unit)}</span></span>${chip(k.status)}
        ${meter(a,t,k.expected,`${k.label}: ${fmt(a)} of ${fmt(t)}`)}</div></div>`;}).join('')}</div>`).join('');
  }
  function weekCard(){
    const btns=`<span class="hf-tp-btns"><button type="button" class="btn small ghost" onclick="hfGoals.refresh(this)">Refresh</button><button type="button" class="btn small ghost" onclick="tab('goals')">Set goals</button></span>`;
    if(!G||G.error)return `<div class="hf-card hfg-week" id="hfg-week" aria-label="This week" aria-busy="${!G}"><div class="hf-card-head"><div><span class="hf-eyebrow">This week</span><h3>${G?'Could not load':'Counting this week…'}</h3>${G?`<p>${esc(G.error)}</p>`:''}</div>${btns}</div>${G?'':'<div class="hfg-skel"><i></i><i></i><i></i></div>'}</div>`;
    const w=G.week,m=G.month,out=(G.output||[]).filter(r=>r.target||r.actual),krs=G.key_results||[];
    const all=[...out,...krs],cnt=s=>all.filter(x=>x.status===s).length;
    return `<div class="hf-card hfg-week" id="hfg-week" aria-label="This week">
      <div class="hf-card-head"><div><span class="hf-eyebrow">This week · ${esc(w.label)}</span><h3>Day ${w.day} of 7</h3></div>${btns}</div>
      <div class="hfg-weekbar" role="img" aria-label="${w.elapsed_pct}% of the week has passed"><i style="width:${w.elapsed_pct}%"></i></div>
      <p class="hfg-sum">${all.length?`<span class="b">${cnt('behind')} behind pace</span> · ${cnt('on_pace')} on pace · ${cnt('done')} done`:'No targets yet'} <span class="hfg-sum-hint">· the white marker shows where you should be by now</span></p>
      <div class="hfg-cols">
        <div><h4>Posting · each account’s cadence</h4>${out.map(outRow).join('')||'<p class="hf-empty">No account cadence is on yet. Qualified accounts get one by default, or turn one on in Goals.</p>'}</div>
        <div><h4>Key results · ${esc(m.label)}</h4>${krs.length?krRows(krs):`<div class="hfg-mini-empty"><p>No OKRs for ${esc(m.label)} yet.</p><button type="button" class="btn small" onclick="tab('goals')">Set this month’s OKRs</button></div>`}</div>
      </div>
      ${(G.gaps||[]).length?`<p class="hfg-gaps">Missing data: ${G.gaps.map(esc).join(' · ')}</p>`:''}
      <p class="hfg-say" id="hfg-say" role="status" aria-live="polite"></p>
    </div>`;
  }
  /* The roadmap (Macro journey on Today) carries its key results (owner 2026-10-14: "tie the Macro widget to our OKRs /
     KPIs"): a badge per Macro with linked key results, and the current Macro's key results under its exit rule. */
  function decorateJourney(){
    const j=$('#hf-today .hf-journey');if(!j||!G||G.error||j.dataset.hfg==='1')return;j.dataset.hfg='1';
    const bm=G.by_macro||{},badge=b=>`<em class="hfg-mk${b.behind?' behind':b.done===b.krs?' done':''}">${b.krs} KR${b.krs===1?'':'s'}${b.behind?` · ${b.behind} behind`:b.done?` · ${b.done} done`:''}</em>`;
    j.querySelectorAll('.hf-phase').forEach(ph=>{let tot={krs:0,behind:0,done:0};
      ph.querySelectorAll('li[title^="Macro "]').forEach(li=>{const n=(li.getAttribute('title').match(/^Macro ([\d.]+) ·/)||[])[1],b=bm[n];
        if(b){li.insertAdjacentHTML('beforeend',badge(b));tot.krs+=b.krs;tot.behind+=b.behind;tot.done+=b.done;}});
      const name=ph.querySelector('.hf-phase-name');if(name&&tot.krs&&!ph.classList.contains('on'))name.insertAdjacentHTML('beforeend',' '+badge(tot));});
    const cur=((j.querySelector('.hf-phase li.current')||{getAttribute:()=>''}).getAttribute('title').match(/^Macro ([\d.]+) ·/)||[])[1]||G.current_macro,b=bm[cur],top=j.querySelector('.hf-journey-top');if(!top||!cur)return;
    top.insertAdjacentHTML('afterend',`<div class="hfg-jkr"><small>Key results for Macro ${esc(cur)} · ${esc((G.month||{}).label||'')}</small>${b?`<ul>${b.items.map(i=>`<li class="${i.status}"><b>${esc(i.label)}</b> ${fmt(i.actual)} / ${fmt(i.target)}${i.kind==='flow'?' this week':''} ${chip(i.status)}</li>`).join('')}</ul>`
      :`<span>None set for this Macro yet.</span> <button type="button" class="btn small ghost" onclick="hfGoals.openSuggest('${esc(cur)}')">Suggest key results</button>`}</div>`);
  }
  function placeWeek(){
    decorateJourney();
    const host=$('#hf-today');if(!host)return;
    const html=weekCard(),cur=$('#hfg-week');
    if(cur){cur.outerHTML=html;return;}
    const grid=host.querySelector('.hf-today-grid');if(!grid)return;
    grid.insertAdjacentHTML('afterend',html);
  }

  /* ---------- Goals page ---------- */
  const ICON=SVG('<path d="M12 3v3M12 18v3M3 12h3M18 12h3"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',15);
  function mountPage(){
    if(!$('#s-goals')){
      const sec=document.createElement('section');sec.className='goals';sec.id='s-goals';
      sec.innerHTML=`<div class="hf-head"><span class="hf-head-ic" style="--a:#86efac;--b:#16a34a">${ICON.replace('width="15" height="15"','width="20" height="20"')}</span><div class="hf-head-text"><h1>Goals</h1><p>This month’s OKRs and each account’s posting cadence. Weekly targets are worked out from them and shown on Today.</p></div></div><div id="hfg-page" class="hfg-page"><div class="hf-card"><div class="hfg-skel"><i></i><i></i><i></i></div></div></div>`;
      const after=$('#s-icppos')||$('#s-market');if(after)after.after(sec);else document.body.append(sec);
    }
    const nav=$('.hf-nav');if(!nav){setTimeout(mountPage,300);return;}
    if(!$('.hf-nav .tab[data-tab="goals"]')){
      const t=document.createElement('div');t.className='tab';t.dataset.tab='goals';t.setAttribute('onclick',"tab('goals')");
      t.innerHTML=`<span class="e">${ICON}</span>Goals`;
      const m=$('.hf-nav .tab[data-tab="icppos"]')||$('.hf-nav .tab[data-tab="market"]');if(m)m.after(t);else nav.append(t);
    }
  }
  const shiftMonth=(k,d)=>{let [y,m]=k.split('-').map(Number);m+=d;while(m<1){m+=12;y--;}while(m>12){m-=12;y++;}return `${y}-${String(m).padStart(2,'0')}`;};
  const monthName=k=>{const [y,m]=k.split('-').map(Number);return new Date(y,m-1,15).toLocaleString('en-US',{month:'long',year:'numeric'});};
  const daysIn=k=>{const [y,m]=k.split('-').map(Number);return new Date(y,m,0).getDate();};
  const metricOf=id=>(G.metrics||[]).find(x=>x.id===id);
  const macroOf=n=>(G.macros||[]).find(x=>x.n===n);
  const acctOf=id=>(G.accounts_os||[]).find(a=>a.id===id);
  const objectives=()=>(((G.okrs||{})[MONTH]||{}).objectives||[]);
  const weekHint=(m,t)=>m&&m.kind==='flow'&&t!==''&&t!=null&&!isNaN(t)?`≈ ${fmt(Number(t)*7/daysIn(MONTH))} a week`:m&&m.kind==='level'?'Where it stands, not a count':'';

  function krLine(k){
    const m=metricOf(k.metric),live=MONTH===(G.month||{}).key?(G.key_results||[]).find(x=>x.id===k.id):null,unit=k.metric==='net'?'$':null;
    const act=live?live.month_actual:null,exp=(k.target||0)*((G.month||{}).elapsed_pct||0)/100;
    const sub=[k.account?((acctOf(k.account)||{}).handle||'One account'):'All accounts',weekHint(m,k.target)].filter(Boolean).join(' · ');
    return `<li class="hfg-krline ${live?live.status:''}">
      <span class="hfg-l"><b>${esc(m?m.label:k.metric)}</b><small>${esc(sub)}</small></span>
      <span class="hfg-n">${live?`<b>${money(act,unit)}</b><span>/ ${money(k.target,unit)}</span>`:`<span>Target</span> <b>${money(k.target,unit)}</b>`}</span>
      ${live?chip(live.status):''}${live?meter(act,k.target,exp,`${m?m.label:k.metric}: ${fmt(act)} of ${fmt(k.target)} this month`):''}</li>`;
  }
  function objCard(o){
    const mac=macroOf(o.macro);
    return `<article class="hfg-ocard" aria-label="Objective: ${esc(o.title)}">
      <header><div>${mac?`<span class="hfg-mtag">Macro ${esc(mac.n)} · ${esc(mac.short)}</span>`:'<span class="hfg-mtag soft">Macro from each metric</span>'}<h4>${esc(o.title)}</h4></div>
        <button type="button" class="btn small ghost" onclick="hfGoals.edit('${esc(o.id)}')" aria-label="Edit objective ${esc(o.title)}">Edit</button></header>
      <ul class="hfg-krl">${(o.krs||[]).map(krLine).join('')||'<li class="hf-empty">No key results yet.</li>'}</ul></article>`;
  }
  function metricSelect(sel){
    const groups={};(G.metrics||[]).forEach(x=>{(groups[x.group_label]=groups[x.group_label]||[]).push(x);});
    return `<select data-f="metric" onchange="hfGoals.hint(this)" required><option value="">Choose a number…</option>${Object.entries(groups).map(([g,xs])=>`<optgroup label="${esc(g)}">${xs.map(x=>`<option value="${x.id}"${x.id===sel?' selected':''}>${esc(x.label)}</option>`).join('')}</optgroup>`).join('')}</select>`;
  }
  function krRow(k,i){
    const m=metricOf(k.metric),uid='kr'+i+'_'+Math.random().toString(36).slice(2,7);
    return `<div class="hfg-krrow" data-kr="${esc(k.id||'')}">
      <label class="hfg-f"><span class="hfg-sl" id="${uid}m">Metric</span>${metricSelect(k.metric)}</label>
      <label class="hfg-f"><span class="hfg-sl">Monthly target</span><input data-f="target" type="number" min="0" step="any" inputmode="decimal" value="${k.target??''}" oninput="hfGoals.hint(this)" required>
        <small class="hfg-hint" data-hint>${esc(weekHint(m,k.target))}</small></label>
      <label class="hfg-f"><span class="hfg-sl">Account</span><select data-f="account"><option value="">All accounts</option>${(G.accounts_os||[]).map(a=>`<option value="${esc(a.id)}"${a.id===k.account?' selected':''}>${esc(a.handle)}</option>`).join('')}</select></label>
      <button type="button" class="hfg-x" aria-label="Remove this key result" onclick="this.closest('.hfg-krrow').remove()">${I.x}</button></div>`;
  }
  function objForm(d){
    const existing=!!d.id&&objectives().some(o=>o.id===d.id),cur=G.current_macro;
    return `<form class="hfg-ocard editing" id="hfg-edit" onsubmit="event.preventDefault();hfGoals.saveObj(this)" aria-label="${existing?'Edit objective':'New objective'}">
      <div class="hfg-fgrid">
        <label class="hfg-f"><span>Objective</span><input id="hfg-e-title" value="${esc(d.title||'')}" placeholder="e.g. Finish Macro 3 and start Production" required maxlength="200"></label>
        <label class="hfg-f"><span>Roadmap Macro</span><select id="hfg-e-macro"><option value="">From each key result’s number</option>${(G.macros||[]).map(m=>`<option value="${esc(m.n)}"${m.n===(d.macro||'')?' selected':''}>Macro ${esc(m.n)} · ${esc(m.short)}${m.n===cur?' (now)':''}</option>`).join('')}</select></label>
      </div>
      <fieldset class="hfg-krs-edit"><legend>Key results</legend>
        <div class="hfg-krhead" aria-hidden="true"><span>Metric</span><span>Monthly target</span><span>Account</span><span></span></div>
        <div id="hfg-e-krs">${(d.krs||[]).map(krRow).join('')}</div>
        <div class="hfg-inline-actions"><button type="button" class="btn small ghost" onclick="hfGoals.addKr()">${I.plus} Key result</button>
          <button type="button" class="btn small ghost" onclick="hfGoals.suggest()">${I.spark} Suggest for this Macro</button></div>
      </fieldset>
      <footer class="hfg-formfoot">
        ${existing?'<button type="button" class="btn small ghost hfg-danger" onclick="hfGoals.delObj()">Delete objective</button>':''}
        <span class="hfg-say" id="hfg-say-okr" role="status" aria-live="polite"></span>
        <button type="button" class="btn ghost" onclick="hfGoals.cancel()">Cancel</button>
        <button type="submit" class="btn primary">Save objective</button>
      </footer></form>`;
  }
  function okrCard(){
    const objs=objectives(),cur=G.current_macro,curM=macroOf(cur),isNow=MONTH===(G.month||{}).key;
    const nKr=objs.reduce((n,o)=>n+(o.krs||[]).length,0);
    let body;
    if(EDIT)body=objs.filter(o=>o.id!==EDIT).map(objCard).join('')+objForm(DRAFT);
    else if(objs.length)body=objs.map(objCard).join('');
    else body=`<div class="hfg-emptybox"><div class="hfg-emptyic">${I.target}</div><h4>No OKRs for ${esc(monthName(MONTH))}</h4>
      <p>Pick a few outcomes for the month. Each key result is one number with a monthly target; Today shows its share for the week and flags it when it falls behind.</p>
      <div class="hfg-emptyact">${curM?`<button type="button" class="btn primary" onclick="hfGoals.startFrom('${esc(cur)}')">Start from Macro ${esc(curM.n)} · ${esc(curM.short)}</button>`:''}
        <button type="button" class="btn ghost" onclick="hfGoals.newObj()">Blank objective</button></div></div>`;
    return `<div class="hf-card hfg-okr">
      <div class="hfg-okr-head">
        <div class="hfg-month" role="group" aria-label="Month">
          <button type="button" class="hfg-arrow" onclick="hfGoals.month(-1)" aria-label="Previous month">${I.left}</button>
          <div><span class="hf-eyebrow">OKRs${isNow?' · this month':''}</span><h3>${esc(monthName(MONTH))}</h3></div>
          <button type="button" class="hfg-arrow" onclick="hfGoals.month(1)" aria-label="Next month">${I.right}</button></div>
        <p class="hfg-okr-meta">${objs.length?`${objs.length} objective${objs.length===1?'':'s'} · ${nKr} key result${nKr===1?'':'s'}`:''}${isNow&&objs.length?` · ${(G.month||{}).elapsed_pct}% of the month gone`:''}</p>
        ${objs.length&&!EDIT?`<button type="button" class="btn small" onclick="hfGoals.newObj()">${I.plus} Objective</button>`:''}
      </div>${body}</div>`;
  }
  function cadRow(a){
    const ks=['normal_reels','trial_reels','stories','carousels'],unit={normal_reels:'day',trial_reels:'day',stories:'day',carousels:'week'};
    const wk=ks.reduce((n,k)=>n+(unit[k]==='day'?a.values[k]*7:a.values[k]),0);
    return `<tr data-acct="${esc(a.id)}" class="${a.enabled?'':'off'}">
      <th scope="row"><b>${esc(a.handle)}</b><span class="hfg-stage">${esc(a.column.replace('_',' '))} · ${esc(a.mode)}</span></th>
      <td data-label="Cadence"><label class="hfg-switch"><input type="checkbox" data-k="enabled"${a.enabled?' checked':''} onchange="hfGoals.cad(this)" aria-label="Posting cadence on for ${esc(a.handle)}"><span aria-hidden="true"></span></label></td>
      ${ks.map(k=>{const v=a.values[k],def=a.defaults[k];return `<td data-label="${KIND_LABEL[k]} / ${unit[k]}"><input class="hfg-num${v===def?' is-default':''}" type="number" min="0" max="50" step="1" inputmode="numeric" data-k="${k}" data-def="${def}" value="${v}" oninput="hfGoals.cad(this)" aria-label="${KIND_LABEL[k]} per ${unit[k]} for ${esc(a.handle)}"></td>`;}).join('')}
      ${a.carousel_scope?`<td data-label="Carousel assets"><select data-k="carousel_scope" onchange="hfGoals.cad(this)" aria-label="Carousel assets for ${esc(a.handle)}"><option value="shared"${a.carousel_scope==='shared'?' selected':''}>Shared weekly set</option><option value="account_specific"${a.carousel_scope==='account_specific'?' selected':''}>Account-specific exception</option></select></td>`:''}
      <td class="hfg-wk" data-label="Per week"><b data-wk>${wk}</b> posts</td></tr>`;
  }
  function cadCard(){
    const list=G.accounts_os||[],active=list.filter(a=>a.column!=='failed'),idle=list.filter(a=>a.column==='failed');
    const table=rows=>`<div class="hfg-tablewrap"><table class="hfg-cadtab"><thead><tr><th scope="col">Account</th><th scope="col">On</th>
      <th scope="col">Normal Reels<small>per day</small></th><th scope="col">Trial Reels<small>per day</small></th><th scope="col">Stories<small>per day</small></th><th scope="col">Carousels<small>placements per week</small></th>${list.some(a=>a.carousel_scope)?'<th scope="col">Carousel assets</th>':''}<th scope="col">Per week</th></tr></thead>
      <tbody>${rows.map(cadRow).join('')}</tbody></table></div>`;
    return `<div class="hf-card hfg-cad"><div class="hf-card-head"><div><h3>Posting cadence</h3>
      <p>Per account. Defaults: healthy 3 Normal + 2 Trial Reels a day, repair 2 + 5 (20K - NEW), Stories 3 a day, Carousels 3 placements a week. ${list.some(a=>a.carousel_scope)?'Carousel assets use one shared weekly set by default; choose an account-specific exception when required. ':''} On once an account qualifies. Grey numbers are defaults.</p></div></div>
      ${active.length?table(active):'<p class="hf-empty">No active accounts.</p>'}
      ${idle.length?`<details class="hfg-idle"><summary>${idle.length} account${idle.length===1?'':'s'} with failed tests ${I.down}</summary>${table(idle)}</details>`:''}
      <div class="hfg-savebar"><span class="hfg-say" id="hfg-say-cad" role="status" aria-live="polite"></span>
        <button type="button" class="btn primary" id="hfg-cad-save" onclick="hfGoals.saveCadence(this)" disabled>Save cadence</button></div></div>`;
  }
  function logCard(){
    const accts=(G.accounts_os||[]).filter(a=>a.column!=='failed'),log=G.log||[],shown=LOGALL?log:log.slice(0,6);
    return `<div class="hf-card hfg-logcard"><div class="hf-card-head"><div><h3>Log posts made outside Zernio</h3>
      <p>Zernio counts what goes through it. Log what was posted by hand. A Trial Reel posted through Zernio: add its post id so it counts as Trial.</p></div></div>
      <form class="hfg-logform" onsubmit="event.preventDefault();hfGoals.logForm(this)">
        <div class="hf-filter hfg-kinds" role="radiogroup" aria-label="What was posted">${Object.entries(KIND_LABEL).map(([k,l])=>`<button type="button" role="radio" aria-checked="${LOGKIND===k}" class="${LOGKIND===k?'on':''}" onclick="hfGoals.kind('${k}')">${l}</button>`).join('')}</div>
        <label class="hfg-f"><span>Account</span><select id="hfg-l-acct">${accts.map(a=>`<option value="${esc(a.id)}">${esc(a.handle)}</option>`).join('')}</select></label>
        <div class="hfg-f"><span id="hfg-l-n-l">How many</span><div class="hfg-step" role="group" aria-labelledby="hfg-l-n-l">
          <button type="button" onclick="hfGoals.step(-1)" aria-label="One fewer">−</button><output id="hfg-l-n" aria-live="polite">${LOGN}</output><button type="button" onclick="hfGoals.step(1)" aria-label="One more">+</button></div></div>
        <label class="hfg-f grow"><span>Zernio post id <em>optional</em></span><input id="hfg-l-post" autocomplete="off" spellcheck="false"></label>
        <button type="submit" class="btn primary">Log ${esc(KIND_LABEL[LOGKIND])}</button>
        <span class="hfg-say" id="hfg-say-log" role="status" aria-live="polite"></span></form>
      ${log.length?`<ul class="hfg-log">${shown.map(e=>{const a=acctOf(e.profile_id);const when=new Date(e.at);
        return `<li><span class="hfg-logwhat"><b>${e.n} ${esc(e.n===1?KIND_ONE[e.kind]:KIND_LABEL[e.kind]||e.kind)}</b> · ${esc(a?a.handle:e.profile_id)}</span>
          <span class="hfg-logmeta">${isNaN(when)?esc(e.at):when.toLocaleString('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})} · by ${esc(e.by)}${e.post_id?` · ${esc(e.post_id)}`:''}</span>
          <button type="button" class="btn small ghost" onclick="hfGoals.unlog('${esc(e.id)}',this)" aria-label="Undo: ${e.n} ${esc(KIND_LABEL[e.kind])} for ${esc(a?a.handle:'')}">Undo</button></li>`;}).join('')}</ul>
        ${log.length>6?`<button type="button" class="btn small ghost hfg-more" onclick="hfGoals.allLog()">${LOGALL?'Show less':`Show all ${log.length}`}</button>`:''}`
        :'<p class="hf-empty hfg-log-empty">Nothing logged yet.</p>'}</div>`;
  }
  /* Team hours (owner 2026-10-15: "your hours worked in Self shown in Marketing"): each person's week-to-date hours, sent from their
     Self Transcendence (core/team_hours.py). Shown only when someone has sent hours. */
  let HOURS;
  function hoursCard(){
    if(!HOURS||HOURS.error||!(HOURS.people||[]).length)return '';
    return `<div class="hf-card hfg-hours"><div class="hf-card-head"><div><span class="hf-eyebrow">Team hours · week of ${esc(HOURS.week_start)}</span><h3>${esc(HOURS.total)} hours worked</h3><p>What each person tracked in Self Transcendence this week.</p></div></div>
      <ul class="hfg-hlist">${HOURS.people.map(p=>`<li><span>${esc(p.label)}${p.title?` <small>${esc(p.title)}</small>`:''}</span><b>${esc(p.hours)} h</b></li>`).join('')}</ul></div>`;
  }
  function catalogCard(){
    return `<details class="hf-card hfg-cat"><summary><span><h3>What each number counts</h3><small>Where every metric comes from, and whether it counts inside the period or shows where things stand.</small></span>${I.down}</summary>
      <div class="hfg-tablewrap"><table class="hfg-tab"><thead><tr><th scope="col">Metric</th><th scope="col">Group</th><th scope="col">Counts</th><th scope="col">Source</th></tr></thead><tbody>
      ${(G.metrics||[]).map(x=>`<tr><td>${esc(x.label)}</td><td>${esc(x.group_label)}</td><td>${x.kind==='flow'?'In the period':'Where it stands'}</td><td>${esc(x.source)}</td></tr>`).join('')}</tbody></table></div></details>`;
  }
  function page(preserveDraft=false){
    const host=$('#hfg-page');if(!host)return;
    // Async startup/tab/refresh callbacks can finish while the person is typing.
    if(preserveDraft&&EDIT&&$('#hfg-edit'))DRAFT=readDraft();
    if(!G||G.error){host.innerHTML=G?`<div class="hf-card"><p class="hf-empty">Could not load goals: ${esc(G.error)}</p><button type="button" class="btn small" onclick="hfGoals.refresh()">Try again</button></div>`:'<div class="hf-card"><div class="hfg-skel"><i></i><i></i><i></i></div></div>';return;}
    if(HOURS===undefined){HOURS=null;J('/api/team-hours').then(h=>{HOURS=h;page(true);});}
    host.innerHTML=(LOAD_ERROR?`<div class="hf-card"><p class="hfg-say bad" role="status">Could not refresh goals. Showing the last loaded data. ${esc(LOAD_ERROR)}</p></div>`:'')+okrCard()+cadCard()+hoursCard()+logCard()+catalogCard();
  }
  async function after(){await load(true);placeWeek();page(true);}
  const readDraft=()=>{const f=$('#hfg-edit');if(!f)return DRAFT;
    return {id:DRAFT&&DRAFT.id,title:f.querySelector('#hfg-e-title').value.trim(),macro:f.querySelector('#hfg-e-macro').value||null,
      krs:[...f.querySelectorAll('.hfg-krrow')].map(k=>({id:k.dataset.kr||undefined,metric:k.querySelector('[data-f="metric"]').value,
        target:k.querySelector('[data-f="target"]').value===''?null:Number(k.querySelector('[data-f="target"]').value),account:k.querySelector('[data-f="account"]').value||null}))};};
  const focusEdit=()=>setTimeout(()=>{const f=$('#hfg-edit');if(!f)return;f.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'center'});const t=f.querySelector('#hfg-e-title');if(t&&!t.value)t.focus();},60);
  const suggestions=mac=>(G.suggest||{})[mac]||[];

  window.hfGoals={
    async refresh(btn){if(btn){btn.disabled=true;btn.textContent='Counting…';}await load(true);placeWeek();page(true);},
    toggle(m){OPEN.has(m)?OPEN.delete(m):OPEN.add(m);placeWeek();},
    async logOne(pid,kind,btn){if(BUSY)return;BUSY=true;if(btn)btn.disabled=true;const r=await send({action:'log',profile_id:pid,kind,n:1});BUSY=false;
      if(r.error){if(btn)btn.disabled=false;say('hfg-say',r.error,true);return;}await after();const a=acctOf(pid);say('hfg-say',`Logged one ${KIND_ONE[kind]} for ${a?a.handle:'the account'}.`);},
    month(d){if(EDIT&&!confirm('Leave this objective without saving?'))return;EDIT=null;DRAFT=null;MONTH=shiftMonth(MONTH,d);page();},
    newObj(){EDIT='new';DRAFT={title:'',macro:null,krs:[{}]};page();focusEdit();},
    startFrom(mac){const m=macroOf(mac);EDIT='new';DRAFT={title:m?`Macro ${m.n}: ${m.name}`:'',macro:mac,krs:suggestions(mac).map(x=>({metric:x.metric,target:x.target}))};page();focusEdit();},
    edit(id){const o=objectives().find(x=>x.id===id);if(!o)return;EDIT=id;DRAFT=JSON.parse(JSON.stringify(o));page();focusEdit();},
    cancel(){EDIT=null;DRAFT=null;page();},
    addKr(){DRAFT=readDraft();DRAFT.krs.push({});page();const rows=$$('#hfg-e-krs .hfg-krrow');const s=rows.length&&rows[rows.length-1].querySelector('select');if(s)s.focus();},
    suggest(){DRAFT=readDraft();const mac=DRAFT.macro||G.current_macro||'3',have=new Set(DRAFT.krs.map(k=>k.metric).filter(Boolean));
      DRAFT.krs=DRAFT.krs.filter(k=>k.metric||k.target!=null).concat(suggestions(mac).filter(x=>!have.has(x.metric)).map(x=>({metric:x.metric,target:x.target})));
      if(!DRAFT.macro)DRAFT.macro=mac;if(!DRAFT.title){const m=macroOf(mac);DRAFT.title=m?`Macro ${m.n}: ${m.name}`:'';}page();say('hfg-say-okr','Suggested from the Macro’s exit rule. Adjust the targets, then save.');},
    hint(el){const row=el.closest('.hfg-krrow');if(!row)return;const m=metricOf(row.querySelector('[data-f="metric"]').value),t=row.querySelector('[data-f="target"]').value;
      row.querySelector('[data-hint]').textContent=weekHint(m,t===''?null:Number(t));},
    openSuggest(mac){tab('goals');setTimeout(()=>hfGoals.startFrom(mac),200);},
    async saveObj(form){
      if(!G||G.error){say('hfg-say-okr','Goals are not loaded. Refresh and try again.',true);return;}
      if(EDIT!=='new'&&!objectives().some(o=>o.id===EDIT)){say('hfg-say-okr','This objective is no longer in the loaded month. Reopen it before saving.',true);return;}
      const d=readDraft();d.krs=d.krs.filter(k=>k.metric||k.target!=null);
      if(!d.title){say('hfg-say-okr','Give the objective a name.',true);$('#hfg-e-title').focus();return;}
      if(d.krs.some(k=>!k.metric||k.target==null)){say('hfg-say-okr','Each key result needs a metric and a monthly target.',true);return;}
      const others=objectives().filter(o=>o.id!==EDIT),objs=EDIT==='new'?[...others,d]:objectives().map(o=>o.id===EDIT?{...d,id:o.id}:o);
      const btn=form.querySelector('[type=submit]');btn.disabled=true;btn.textContent='Saving…';
      const r=await send({action:'okrs',month:MONTH,objectives:objs});btn.disabled=false;btn.textContent='Save objective';
      if(r.error){DRAFT=d;say('hfg-say-okr',r.error,true);return;}EDIT=null;DRAFT=null;await after();},
    async delObj(){if(!confirm('Delete this objective and its key results? Today stops tracking them.'))return;
      const objs=objectives().filter(o=>o.id!==EDIT);const r=await send({action:'okrs',month:MONTH,objectives:objs});
      if(r.error){say('hfg-say-okr',r.error,true);return;}EDIT=null;DRAFT=null;await after();},
    cad(el){const tr=el.closest('tr');if(el.dataset.k==='enabled')tr.classList.toggle('off',!el.checked);
      else el.classList.toggle('is-default',String(Number(el.value))===String(Number(el.dataset.def))&&el.value!=='');
      const unit={normal_reels:7,trial_reels:7,stories:7,carousels:1};let wk=0;
      tr.querySelectorAll('input[type=number]').forEach(i=>{wk+=(Number(i.value)||0)*unit[i.dataset.k];});tr.querySelector('[data-wk]').textContent=wk;
      const b=$('#hfg-cad-save');if(b)b.disabled=false;say('hfg-say-cad','Unsaved changes');},
    async saveCadence(btn){
      const jobs=[];
      $$('.hfg-cadtab tbody tr[data-acct]').forEach(tr=>{const a=acctOf(tr.dataset.acct);if(!a)return;
        const values={},on=tr.querySelector('[data-k="enabled"]').checked;let changed=on!==a.enabled;
        tr.querySelectorAll('input[type=number]').forEach(i=>{const k=i.dataset.k,v=i.value===''?'':Number(i.value),def=Number(i.dataset.def);
          const store=v===''||v===def?'':v;values[k]=store;if(String(store)!==String(a.custom[k]??''))changed=true;});
        const scope=tr.querySelector('[data-k="carousel_scope"]');if(scope&&scope.value!==a.carousel_scope){values.carousel_scope=scope.value;changed=true;}
        if(changed)jobs.push({action:'account_os',profile_id:a.id,values,enabled:on});});
      if(!jobs.length){say('hfg-say-cad','Nothing changed.');btn.disabled=true;return;}
      btn.disabled=true;btn.textContent='Saving…';
      for(const j of jobs){const r=await send(j);if(r.error){btn.disabled=false;btn.textContent='Save cadence';say('hfg-say-cad',`${(acctOf(j.profile_id)||{}).handle||''}: ${r.error}`,true);return;}}
      btn.textContent='Save cadence';await after();say('hfg-say-cad',`Saved ${jobs.length} account${jobs.length===1?'':'s'}. Weekly targets updated on Today.`);},
    kind(k){LOGKIND=k;$$('.hfg-kinds button').forEach(b=>{const on=b.getAttribute('onclick').includes(`'${k}'`);b.classList.toggle('on',on);b.setAttribute('aria-checked',on);});
      const s=$('.hfg-logform [type=submit]');if(s)s.textContent='Log '+KIND_LABEL[k];},
    step(d){LOGN=Math.max(1,Math.min(50,LOGN+d));const o=$('#hfg-l-n');if(o)o.textContent=LOGN;},
    async logForm(form){const b=form.querySelector('[type=submit]');b.disabled=true;
      const r=await send({action:'log',profile_id:$('#hfg-l-acct').value,kind:LOGKIND,n:LOGN,post_id:$('#hfg-l-post').value.trim()||null});b.disabled=false;
      if(r.error){say('hfg-say-log',r.error,true);return;}const n=LOGN;LOGN=1;await after();say('hfg-say-log',`Logged ${n} ${n===1?KIND_ONE[LOGKIND]:KIND_LABEL[LOGKIND]}.`);},
    async unlog(id,btn){btn.disabled=true;const r=await send({action:'unlog',id});if(r.error){btn.disabled=false;say('hfg-say-log',r.error,true);return;}await after();say('hfg-say-log','Removed.');},
    allLog(){LOGALL=!LOGALL;page();},
  };

  // Today re-renders #hf-today wholesale: re-insert the card only when a render removed it; decorating the journey never
  // touches #hf-today's own children, so neither path can re-trigger this observer in a loop.
  const watch=()=>{const host=$('#hf-today');if(!host){setTimeout(watch,400);return;}
    new MutationObserver(()=>{if(!$('#hfg-week')&&host.querySelector('.hf-today-grid'))placeWeek();else decorateJourney();}).observe(host,{childList:true});placeWeek();};
  const _tab=window.tab;
  if(typeof _tab==='function')window.tab=function(key,...a){const r=_tab(key,...a);
    if(key==='goals'){document.querySelectorAll('.hf-nav .tab').forEach(e=>e.classList.toggle('on',e.dataset.tab==='goals'));(G?Promise.resolve():load()).then(()=>page(true));}return r;};
  mountPage();watch();
  load().then(()=>{placeWeek();page(true);});
  setInterval(()=>{if(document.visibilityState==='visible'&&!EDIT)load().then(()=>{placeWeek();});},5*60*1000);
})();
