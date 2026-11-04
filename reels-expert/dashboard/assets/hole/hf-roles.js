/* CEO and COO views of Conquer (owner 2026-10-21: "make a COO Conquer and a CEO Conquer ... make it sync"). One page, one
   set of live widgets: a view only shows the role's widgets and sets the role filter, so an edit anywhere shows everywhere.
   Overview = Conquer, with its duplicate panels folded behind one button. Also the Production runway card.
   Data: GET /api/production-runway (dashboard/prod_runway.py). */
(()=>{
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const store={get(k,d){try{return localStorage.getItem(k)||d}catch{return d}},set(k,v){try{localStorage.setItem(k,v)}catch{}}};
  const VIEWS={overview:{label:'Overview',sub:'Everything at a glance. Duplicate panels are folded at the bottom.',filter:'all'},
    ceo:{label:'CEO',sub:'Your decisions, money, strategy and production runway. Same live data as Overview.',filter:'ceo'},
    coo:{label:'COO',sub:'Today\'s execution: posting, Stories, setup and the week. Same live data as Overview.',filter:'coo'}};
  let switching=false, view='overview', runway=null, showAll=store.get('hfroles.showall','')==='1', filtered=null, placing=false;

  function page(){return document.getElementById('s-control');}
  function bar(){
    const p=page();if(!p)return;
    let b=p.querySelector(':scope>#hf-role-bar');
    if(!b){b=document.createElement('div');b.id='hf-role-bar';b.className='hf-role-bar';
      const head=p.querySelector(':scope>.hf-head');head?head.after(b):p.prepend(b);}
    b.innerHTML=`<h2 class="hf-role-title">${view==='ceo'?'CEO dashboard':view==='coo'?'COO dashboard':''}</h2><div class="hf-role-seg" role="tablist" aria-label="Dashboard view">${Object.entries(VIEWS).map(([k,v])=>
      `<button type="button" role="tab" aria-selected="${view===k}" class="${view===k?'on':''}" data-role-view="${k}">${v.label}</button>`).join('')}</div>
      <small>${esc(VIEWS[view].sub)}</small>`;
    b.querySelectorAll('[data-role-view]').forEach(x=>x.onclick=()=>window.tab(x.dataset.roleView==='overview'?'control':x.dataset.roleView));
    const fold=p.querySelector(':scope>#hf-role-fold');
    let f=fold;
    if(!f){f=document.createElement('div');f.id='hf-role-fold';f.className='hf-role-fold';
      const legacy=p.querySelector(':scope>details.hf-legacy');legacy?legacy.before(f):p.append(f);}
    f.hidden=view!=='overview';
    f.innerHTML=`<button type="button" class="btn small ghost" data-fold>${showAll?'Fold the duplicate panels again':'Show 4 folded panels'}</button>
      <small>${showAll?'Shown: The one thing, Tasks, Scheduled work, Qualification clocks.':'The one thing, Tasks, Scheduled work and Qualification clocks repeat What to do and the Test timeline.'}</small>`;
    f.querySelector('[data-fold]').onclick=()=>{showAll=!showAll;store.set('hfroles.showall',showAll?'1':'');apply();};
  }
  function apply(){
    const p=page();if(!p)return;
    p.dataset.view=view;p.classList.toggle('hf-show-all',showAll);
    bar();runwayCard();
    if(filtered!==view&&window.hfNextSteps&&typeof hfNextSteps.filter==='function'){filtered=view;try{hfNextSteps.filter(VIEWS[view].filter);}catch{}}
    document.querySelectorAll('.tab[data-tab]').forEach(t=>{
      const k=t.dataset.tab;if(!['control','ceo','coo'].includes(k))return;
      const on=(view==='overview'&&k==='control')||k===view;t.classList.toggle('on',on);
    });
  }

  /* ---------- Production runway ---------- */
  async function loadRunway(){
    try{const r=await fetch('/api/production-runway',{credentials:'same-origin'});runway=await r.json();}catch(e){runway={error:String(e)};}
    runwayCard();
  }
  function runwayCard(){
    const p=page();if(!p)return;
    let c=p.querySelector(':scope>#hf-prod-runway');
    if(!c){c=document.createElement('div');c.id='hf-prod-runway';c.className='control-panel hf-runway';
      const b=p.querySelector(':scope>#hf-role-bar');b?b.after(c):p.prepend(c);}
    const d=runway;
    if(!d){c.innerHTML='<div class="hf-rw-head"><h3>Production runway</h3></div><div class="control-empty">Loading…</div>';return;}
    if(d.error){c.innerHTML=`<div class="hf-rw-head"><h3>Production runway</h3></div><div class="control-empty">Could not load: ${esc(d.error)}</div>`;return;}
    const days=d.runway_days, tone=days==null?'':days<2?'bad':days<5?'warn':'good';
    const big=days==null?'—':`${days}<i> day${days===1?'':'s'}</i>`;
    const prod=d.in_production||{};
    const clusters=(d.by_cluster||[]).map(b=>`<span class="hf-rw-chip">${esc(b.cluster)} · ${b.on_tests+b.prepared} ready${b.prepared?` (${b.prepared} prepared)`:''}</span>`).join('');
    c.innerHTML=`<div class="hf-rw-head"><div><h3>Production runway</h3><small>Days of finished Reels you can post, at ${d.daily_need||0} Normal Reels a day across ${(d.posting_accounts||[]).length} posting account${(d.posting_accounts||[]).length===1?'':'s'}</small></div>
        <button type="button" class="btn small ghost" data-rw-reload>Refresh</button></div>
      <div class="hf-rw-grid">
        <div class="hf-rw-big ${tone}"><small>Runway now</small><b>${big}</b><span>${d.runway_with_production_days!=null?`${d.runway_with_production_days} days once the Reels in production finish`:'Set account cadence to see days'}</span></div>
        <div class="hf-rw-tile"><small>Ready to post</small><b>${d.ready}</b><span>${d.ready_on_tests} on tests · ${d.ready_prepared} prepared</span></div>
        <div class="hf-rw-tile"><small>In production</small><b>${prod.reels||0}</b><span>${prod.jobs||0} Reels Factory job${prod.jobs===1?'':'s'}${prod.error?' · bridge unreadable':''}</span></div>
        <div class="hf-rw-tile"><small>Tests still need</small><b>${d.test_need}</b><span>posts across ${(d.tests||[]).length} open test${(d.tests||[]).length===1?'':'s'}</span></div>
      </div>
      ${clusters?`<div class="hf-rw-chips">${clusters}</div>`:''}
      <p class="hf-rw-note">${days!=null&&days<2?'<b>Under 2 days.</b> Prepare a batch on the Test timeline (+ Prepare a batch) or resume the Reels worker.':'Prepared batches on the Test timeline add to this as their Reels pass QA.'}</p>`;
    c.querySelector('[data-rw-reload]').onclick=()=>{runway=null;runwayCard();loadRunway();};
  }

  /* ---------- the tab: ceo / coo are views of Conquer ---------- */
  function hook(){
    const prev=window.tab;if(typeof prev!=='function'||prev.__hfroles)return;
    const wrapped=function(key,...a){
      if(key==='ceo'||key==='coo'){switching=true;let r;try{r=prev.call(this,'control',...a);}finally{switching=false;}view=key;apply();history.replaceState(null,'','#'+key);return r;}
      const r=prev.call(this,key,...a);
      if(!switching&&['control','conquer','today'].includes(key)&&(this&&this.__user!==false)){view='overview';apply();}
      return r;};
    wrapped.__hfroles=true;window.tab=wrapped;
  }
  function boot(){
    hook();
    if(['#ceo','#coo'].includes(location.hash))window.tab(location.hash.slice(1));else apply();
    loadRunway();
    // widgets redraw on their own schedules; keep the role filter and the bar in place
    // only put the bar / runway card back if a redraw removed them; never re-filter here (debounced)
    const p=page();if(p)new MutationObserver(()=>{if(placing)return;placing=true;setTimeout(()=>{placing=false;
      if(!p.querySelector(':scope>#hf-role-bar'))bar();if(!p.querySelector(':scope>#hf-prod-runway'))runwayCard();},300);}).observe(p,{childList:true});
  }
  /* Settings (owner audit 2026-10-21): fold the tools the current workflow no longer uses into one closed section.
     Kling element creation stays (still used). Nothing is deleted; open "Old tools" to use them. */
  const OLD=['Reference pictures','Autopilot','Campaign defaults','Data (debug)'];
  function foldOldTools(){
    const sec=document.getElementById('s-settings');if(!sec||sec.querySelector('#hf-old-tools'))return;
    const cards=[...sec.querySelectorAll('.card')].filter(c=>{const h=c.querySelector('h2');const t=(h&&h.textContent||'').replace(/\s+/g,' ').trim();
      return OLD.some(o=>t.includes(o));});
    if(!cards.length)return;
    const det=document.createElement('details');det.id='hf-old-tools';det.className='card hf-old-tools';
    det.innerHTML=`<summary><b>Old tools (${cards.length})</b> <small>not part of the current workflow: ${cards.map(c=>esc(c.querySelector('h2').textContent.replace(/[^A-Za-z ().-]/g,'').trim().split(' —')[0])).join(', ')}</small></summary>`;
    sec.append(det);cards.forEach(c=>det.append(c));
  }
  window.addEventListener('load',()=>setTimeout(()=>{boot();foldOldTools();},400));
  window.addEventListener('hashchange',()=>{if(['#ceo','#coo'].includes(location.hash))window.tab(location.hash.slice(1));});
  window.hfRoles={view:()=>view,reload:loadRunway};
})();
