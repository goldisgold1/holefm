/* FB Reels feed (v197, Vincent 2026-10-27): the bonus channels' Facebook schedule from two sources - Mode 1 recycles every
   IG Reel that went live (any stage), Mode 2 mixes in Elle's weekly Drive folder. Per account, per New York day, at most
   3 slots. Everything is HELD until Vincent's FB go-ahead. Data: GET / POST /api/fb-feed (core/fb_feed.py). */
(()=>{
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const J=u=>fetch(u,{credentials:'same-origin'}).then(r=>r.json().catch(()=>({error:'HTTP '+r.status}))).catch(e=>({error:String(e)}));
  const post=b=>fetch('/api/fb-feed',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})
    .then(r=>r.json().catch(()=>({error:'HTTP '+r.status}))).catch(e=>({error:String(e)}));
  const toast=(m,k)=>window.toast?window.toast(m,k):console.log(m);
  const DAY=d=>new Date(d+'T12:00:00').toLocaleDateString('en-US',{weekday:'short',month:'short',day:'numeric'});
  const TIME=a=>new Date(a).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',timeZone:'America/New_York'});
  let data=null,wk=null,busy=false;

  async function load(){if(busy)return;busy=true;data=await J('/api/fb-feed');busy=false;render();}
  function weekKeys(){return Object.keys((data&&data.weeks)||{}).sort();}
  function render(){
    const page=document.getElementById((window.hfConquerHome&&window.hfConquerHome('fbfeed'))||'s-control');if(!page)return;/* v234: new home off Conquer */
    let host=document.getElementById('hf-fbfeed');if(host&&page.id!=='s-control'&&host.parentElement!==page)page.append(host);
    if(!host){host=document.createElement('div');host.id='hf-fbfeed';host.className='control-panel hffb';}
    const anchor=page.querySelector('#hf-bonus-widget');
    if(anchor&&host.previousElementSibling!==anchor)anchor.after(host);else if(!anchor&&!host.isConnected)page.append(host);
    const d=data||{};
    if(d.error){host.innerHTML=`<div class="hffb-head"><h3>Facebook Reels feed</h3></div><div class="control-empty">Could not load: ${esc(d.error)}</div>`;return;}
    const ks=weekKeys();if(!wk||!ks.includes(wk))wk=ks[0];
    const p=(d.weeks||{})[wk]||{accounts:[],days:[]},f=d.flags||{},folder=(d.weekly_folders||{})[wk];
    const tabs=ks.map((k,i)=>`<button type="button" class="${k===wk?'on':''}" aria-pressed="${k===wk}" data-wk="${k}">${i?'Next week':'This week'} <small>${esc(k)}</small></button>`).join('');
    const chip=(on,mode,label)=>`<button type="button" class="hffb-mode ${mode} ${on?'on':''}" aria-pressed="${!!on}" data-mode="${mode}">${label}: ${on?'on':'off'}</button>`;
    const n1=p.accounts.reduce((a,x)=>a+x.mode1,0),n2=p.accounts.reduce((a,x)=>a+x.mode2,0);
    const folderHtml=folder
      ?`<span class="hffb-set">${folder.kind==='drive'?`<a href="${esc(folder.url)}" target="_blank" rel="noopener">Drive folder ${esc(folder.id)}</a>`:esc(folder.path||'')} <small>set by ${esc(folder.set_by)}</small></span>
         <button type="button" class="btn small" data-clear="1">Clear</button>`
      :`<input id="hffb-f" name="folder" placeholder="https://drive.google.com/drive/folders/…" autocomplete="off"><button class="btn small">Set</button>`;
    const grid=!p.accounts.length?'<div class="control-empty">No active Facebook accounts.</div>':`<div class="hffb-grid" style="--days:${p.days.length}">
        <div></div>${p.days.map(x=>`<div class="hffb-day">${DAY(x)}</div>`).join('')}
        ${p.accounts.map(a=>`<div class="hffb-acct"><b>${esc(a.label)}</b><small>${a.mode1} recycled · ${a.mode2} folder${a.backlog_mode1?` · ${a.backlog_mode1} waiting`:''}</small></div>`
          +p.days.map(x=>`<div class="hffb-cell">${a.slots.filter(s=>s.day===x).map(s=>`<span class="hffb-slot ${s.mode} ${esc(s.status)}" title="${esc(s.label)} · ${esc(s.status)}">${TIME(s.at)} <i>${s.mode==='mode2'?'Folder':'IG'}</i></span>`).join('')}</div>`).join('')).join('')}
      </div>`;
    host.innerHTML=`<div class="hffb-head"><div><h3>Facebook Reels feed ${f.fb_go?'<span class="hffb-tag live">FB go</span>':'<span class="hffb-tag held">HELD</span>'}</h3>
        <small>${n1} recycled IG Reels + ${n2} from Elle's weekly folder · ${p.cap_per_day||3} a day per account · ${d.snapshot_at?'updated '+new Date(d.snapshot_at).toLocaleTimeString():'not built yet'}</small></div>
        <div class="hffb-seg" role="group" aria-label="Week">${tabs}</div></div>
      <div class="hffb-modes">${chip(f.mode1_on,'mode1','Mode 1 · recycle every live IG Reel')}${chip(f.mode2_on,'mode2',"Mode 2 · Elle's weekly folder")}</div>
      <form class="hffb-folder" data-week="${esc(wk)}"><label for="hffb-f">Weekly folder ${esc(wk)}</label>${folderHtml}</form>
      ${(d.blockers||[]).length?`<ul class="hffb-block">${d.blockers.map(b=>`<li>${esc(b)}</li>`).join('')}</ul>`:''}
      ${grid}
      <div class="hffb-foot"><span class="hffb-key mode1">IG = recycled IG Reel (any stage)</span><span class="hffb-key mode2">Folder = Elle's weekly folder</span>
        ${(d.skipped_mode1||[]).length?`<span>${d.skipped_mode1.length} IG Reel(s) skipped (removed / policy / failed QA)</span>`:''}</div>`;
  }
  document.addEventListener('click',async e=>{
    const h=e.target.closest('#hf-fbfeed');if(!h)return;
    const w=e.target.closest('[data-wk]');if(w){wk=w.dataset.wk;render();return;}
    const m=e.target.closest('[data-mode]');
    if(m){const on=!m.classList.contains('on');const r=await post({action:'mode',mode:m.dataset.mode,on});
      if(r.error)toast(r.error,'err');else{toast((m.dataset.mode==='mode1'?'Mode 1':'Mode 2')+(on?' on':' off')+' (schedule refreshes within 10 min)');data={...data,flags:r.flags};render();}return;}
    if(e.target.closest('[data-clear]')){const r=await post({action:'folder_clear',week:wk});if(r.error)toast(r.error,'err');else{data={...data,weekly_folders:r.weekly_folders};render();}}
  });
  document.addEventListener('submit',async e=>{
    const fm=e.target.closest('#hf-fbfeed form.hffb-folder');if(!fm)return;e.preventDefault();
    const r=await post({action:'folder_set',week:fm.dataset.week,folder:fm.folder.value.trim()});
    if(r.error)toast(r.error,'err');else{toast('Weekly folder set; it mixes in after the FB go-ahead');data={...data,weekly_folders:r.weekly_folders};render();}
  });
  function boot(){load();setInterval(()=>{if(document.getElementById('s-control')?.classList.contains('on'))load();},120000);}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>setTimeout(boot,0));else setTimeout(boot,0);
})();
