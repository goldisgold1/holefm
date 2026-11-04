/* Bonus channels (owner 2026-10-21): one Facebook and one Snapchat account per IG account repost its Reels. Never tested,
   never in test reads; each has its own bridge link and Stacked link. Conquer: the "Bonus traffic" widget (link taps ->
   revenue, % of subs and % of revenue). Accounts: one row per IG account with its Facebook / Snapchat slots.
   Data: GET / POST /api/bonus-channels (dashboard/bonus_channels.py). This file never invents a number. */
(()=>{
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const J=u=>fetch(u,{credentials:'same-origin'}).then(r=>r.json().catch(()=>({error:'HTTP '+r.status}))).catch(e=>({error:String(e)}));
  const post=b=>fetch('/api/bonus-channels',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})
    .then(r=>r.json().catch(()=>({error:'HTTP '+r.status}))).catch(e=>({error:String(e)}));
  const n=v=>v==null?'—':Number(v).toLocaleString();
  const usd=v=>v==null?'—':'$'+Number(v).toLocaleString(undefined,{minimumFractionDigits:v%1?2:0,maximumFractionDigits:2});
  const pct=v=>v==null?'—':v+'%';
  const toast=(m,k)=>window.toast?window.toast(m,k):console.log(m);
  const ICON={facebook:'<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M14 8h3V4h-3c-2.8 0-4 1.8-4 4.3V10H7v4h3v8h4v-8h3l1-4h-4V8.6c0-.4.3-.6.6-.6z"/></svg>',
              snapchat:'<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2.5c3.3 0 5.4 2.5 5.4 5.6v2.2c.6.1 1.4-.4 1.9-.1.7.4.2 1.3-.5 1.6-.6.3-1.6.5-1.6 1.2.2 1.6 2.1 3.6 3.6 4 .6.2.6.8 0 1.1-.9.4-2 .5-2.4.8-.3.3-.1 1.2-.7 1.3-.7.1-1.6-.4-2.7-.1-1 .3-1.8 1.6-3 1.6s-2-1.3-3-1.6c-1.1-.3-2 .2-2.7.1-.6-.1-.4-1-.7-1.3-.4-.3-1.5-.4-2.4-.8-.6-.3-.6-.9 0-1.1 1.5-.4 3.4-2.4 3.6-4 0-.7-1-.9-1.6-1.2-.7-.3-1.2-1.2-.5-1.6.5-.3 1.3.2 1.9.1V8.1c0-3.1 2.1-5.6 5.4-5.6z"/></svg>'};
  let win='month',data=null,busy=false,form=null;

  async function load(force){
    if(busy)return;busy=true;
    const d=await J('/api/bonus-channels?window='+encodeURIComponent(win)+(force?'&fresh=1':''));busy=false;
    data=d;renderConquer();renderAccounts();
  }

  /* ---------- Conquer widget ---------- */
  function ring(value,label,sub,tone){
    const v=Math.max(0,Math.min(100,Number(value)||0));
    return `<div class="hfbn-ring-tile"><div class="hfbn-ring ${tone}" style="--p:${v}" role="img" aria-label="${esc(label)} ${pct(value)}"><span>${value==null?'—':v.toFixed(v<10?1:0)+'%'}</span></div>
      <div><b>${esc(label)}</b><small>${sub}</small></div></div>`;
  }
  function funnel(steps){
    const max=Math.max(1,...steps.map(s=>Number(s.value)||0));
    return `<ol class="hfbn-funnel">${steps.map((s,i)=>{const w=s.value?Math.max(6,Math.sqrt(s.value/max)*100):3;
      return `<li><div class="hfbn-step-top"><span>${esc(s.label)}</span><b>${n(s.value)}</b></div>
        <div class="hfbn-bar"><i style="width:${w}%;animation-delay:${i*70}ms"></i></div>
        ${i?`<em class="${s.rate_pct==null?'':'on'}">${s.rate_pct==null?'—':s.rate_pct+'% of previous'}</em>`:'<em>start</em>'}</li>`;}).join('')}</ol>`;
  }
  function renderConquer(){
    const page=document.getElementById((window.hfConquerHome&&window.hfConquerHome('bonus'))||'s-control');if(!page)return;/* v234: new home off Conquer */
    let host=document.getElementById('hf-bonus-widget');if(host&&page.id!=='s-control'&&host.parentElement!==page)page.append(host);
    if(!host){host=document.createElement('div');host.id='hf-bonus-widget';host.className='control-panel hfbn';}
    // owner 2026-10-21: main Conquer view, above the folded "Account panels" section (not inside it)
    const legacy=page.querySelector(':scope>details.hf-legacy');if(legacy&&(host.nextElementSibling!==legacy||host.parentElement!==page))legacy.before(host);else if(!legacy&&!host.isConnected)page.append(host);
    const d=data||{};
    if(d.error){host.innerHTML=`<div class="hfbn-head"><h3>Bonus traffic</h3></div><div class="control-empty">Could not load bonus channels: ${esc(d.error)}</div>`;return;}
    const t=d.totals||{},sh=d.share||{},bp=d.by_platform||{};
    const issues=(d.accounts||[]).filter(a=>!a.archived&&a.issues.length).length;
    const tabs=[['month','This month'],['7','7 days'],['30','30 days']].map(([k,l])=>`<button type="button" class="${k===win?'on':''}" aria-pressed="${k===win}" data-bw="${k}">${l}</button>`).join('');
    host.innerHTML=`<div class="hfbn-head"><div><h3>Bonus traffic <span class="hfbn-tag">Facebook + Snapchat</span></h3>
        <small>Reposted IG Reels · ${n(d.live_accounts)} live channel${d.live_accounts===1?'':'s'} · never tested</small></div>
        <div class="hfbn-seg" role="group" aria-label="Period">${tabs}</div></div>
      ${!d.accounts?'<div class="control-empty">Loading…</div>':!d.accounts.length?`<div class="control-empty">No bonus channels yet. <button class="btn small" onclick="tab('accounts')">Add Facebook / Snapchat</button></div>`:`
      <div class="hfbn-hero">
        <div class="hfbn-money"><small>Revenue from bonus channels</small><b>${usd(t.net)}</b><span>${n(t.subs)} subscribers · ${n(t.first_buyers)} first buyers</span></div>
        ${ring(sh.net_pct,'of all revenue',`${usd(t.net)} of ${usd(sh.business_net)}`,'g')}
        ${ring(sh.subs_pct,'of all subscribers',`${n(t.subs)} of ${n(sh.business_subs)}`,'v')}
      </div>
      ${funnel(t.steps||[])}
      <div class="hfbn-split">${['facebook','snapchat'].map(pl=>{const p=bp[pl]||{};return `<div class="hfbn-plat ${pl}"><span class="hfbn-ico">${ICON[pl]}</span>
        <div><b>${esc(p.label||pl)}</b><small>${n(p.accounts)} live · ${n(p.taps)} taps · ${n(p.subs)} subs</small></div><strong>${usd(p.net)}</strong></div>`;}).join('')}</div>`}
      <div class="hfbn-foot">${d.chat_error?`<span class="warn">Stacked stats unavailable: ${esc(d.chat_error)}</span>`:''}
        ${issues?`<button class="btn small" onclick="tab('accounts')">${issues} channel${issues>1?'s need':' needs'} setup</button>`:''}
        <small>${esc(d.from||'')} → ${esc(d.to||'')}</small></div>`;
    host.querySelectorAll('[data-bw]').forEach(b=>b.onclick=()=>{win=b.dataset.bw;load();});
  }

  /* ---------- Accounts: Facebook / Snapchat slots per IG account ---------- */
  function slot(s,pl){
    const a=(data.accounts||[]).find(x=>x.id===s[pl]);
    if(form&&form.ig===s.ig_id&&form.platform===pl&&s.ig_id!=='standalone')return formHtml(a);
    if(!a)return s.retired?'<div class="hfbn-slot empty"><small>Source retired</small></div>':
      `<div class="hfbn-slot empty"><button class="btn small" data-add="${esc(s.ig_id)}" data-pl="${pl}">+ Add ${pl==='facebook'?'Facebook':'Snapchat'}</button></div>`;
    const chips=[a.bridge_addresses.length?`<span class="ok">Bridge link live</span>`:`<span class="bad">No bridge link</span>`,
                 a.stacked_links.length?`<span class="ok">Stacked: ${esc(a.stacked_links.join(', '))}</span>`:`<span class="bad">No Stacked link</span>`].join('');
    return `<div class="hfbn-slot ${pl}"><div class="hfbn-slot-head"><span class="hfbn-ico">${ICON[pl]}</span><b>@${esc(a.handle||a.label)}</b></div>
      <div class="hfbn-chips">${chips}</div>${a.bridge_addresses.length?`<small class="hfbn-addr">${a.bridge_addresses.map(x=>`<a href="https://${esc(x)}" target="_blank" rel="noopener">${esc(x)}</a>`).join(' · ')}</small>`:''}
      <div class="hfbn-mini"><span><small>Taps</small>${n(a.taps)}</span><span><small>Subs</small>${n(a.subs)}</span><span><small>NET</small>${usd(a.net)}</span></div>
      ${a.issues.length?`<small class="hfbn-issue">${esc(a.issues[0])}</small>`:''}
      <div class="hfbn-actions"><button class="btn small" data-edit="${esc(a.id)}" data-ig="${esc(s.ig_id)}" data-pl="${pl}">Edit</button>
        <button class="btn small" data-archive="${esc(a.id)}">Archive</button></div></div>`;
  }
  /* owner 2026-10-21: standalone channels (no IG account): any number of each */
  function standaloneRow(d){
    const mine=(d.accounts||[]).filter(a=>a.standalone&&!a.archived);
    const card=a=>(form&&form.id===a.id)?formHtml(a):slot({ig_id:'standalone',[a.platform]:a.id},a.platform);
    const adding=pl=>(form&&form.ig==='standalone'&&!form.id&&form.platform===pl)?formHtml(null)
      :`<div class="hfbn-slot empty"><button class="btn small" data-add="standalone" data-pl="${pl}">+ Add ${pl==='facebook'?'Facebook':'Snapchat'}</button></div>`;
    return `<div class="hfbn-row hfbn-standalone"><div class="hfbn-src"><b>Standalone channels</b><small>Not tied to an IG account${mine.length?' · '+mine.length+' live':''}</small></div>
      <div class="hfbn-sa-grid">${mine.map(card).join('')}${adding('facebook')}${adding('snapchat')}</div></div>`;
  }
  function formHtml(a){
    return `<form class="hfbn-slot hfbn-form" data-form>
      <label>${form.platform==='facebook'?'Facebook page':'Snapchat'} handle<input name="handle" required autocomplete="off" value="${esc(a?.handle||'')}" placeholder="scarlett.rose"></label>
      <label>Stacked tracking link name<input name="stacked" autocomplete="off" value="${esc((a?.stacked_links||[]).join(', '))}" placeholder="${form.platform==='facebook'?'FB':'Snap'} @handle"></label>
      <label>Bridge link<select name="bridge"><option value="">${(data.bridge_pages||[]).length?'— none / keep as is —':'No bridge pages yet'}</option>${(data.bridge_pages||[]).map(p=>
        `<option value="${esc(p.id)}"${(a?.bridge_page_ids||[]).includes(p.id)?' selected':''}>${esc((p.address||'(no address) '+p.id)+(p.account_id?' · now: '+(p.account_label||p.account_id):' · unassigned')+(p.enabled?'':' · off'))}</option>`).join('')}</select></label>
      <small>Pick the bridge page this channel's bio points to. New page for it? Duplicate the IG page in Bridge links (or ask Dot), then pick it here.</small>
      <div class="hfbn-actions"><button class="btn small green" type="submit">${a?'Save':'Add channel'}</button><button class="btn small" type="button" data-cancel>Cancel</button></div></form>`;
  }
  function renderAccounts(){
    const page=document.getElementById('s-accounts');if(!page)return;
    let host=page.querySelector('#hf-bonus-accounts');
    if(!host){host=document.createElement('div');host.id='hf-bonus-accounts';host.className='hf-card hfbn hfbn-admin';
      (page.querySelector('.accounts-shell')||page).appendChild(host);}
    const d=data||{};
    const head=`<div class="hfbn-head"><div><h3>Bonus channels</h3><small>Facebook and Snapchat accounts that repost our Reels. Link one to an IG account (one of each per IG account), or add it standalone. Each has its own bridge link and Stacked link, and never counts in tests.</small></div></div>`;
    if(d.error){host.innerHTML=head+`<div class="account-empty">${esc(d.error)}</div>`;return;}
    if(!d.slots){host.innerHTML=head+'<div class="account-empty">Loading…</div>';return;}
    host.innerHTML=head+`<div class="hfbn-rows">${d.slots.map(s=>`<div class="hfbn-row"><div class="hfbn-src"><b>${esc(s.label)}</b><small>@${esc(s.handle||s.ig_id)}${s.retired?' · retired':''}</small></div>
      ${slot(s,'facebook')}${slot(s,'snapchat')}</div>`).join('')||'<div class="account-empty">No Instagram accounts yet.</div>'}
      ${standaloneRow(d)}</div>`;
    host.querySelectorAll('[data-add]').forEach(b=>b.onclick=()=>{form={ig:b.dataset.add,platform:b.dataset.pl,id:null};renderAccounts();});
    host.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>{form={ig:b.dataset.ig,platform:b.dataset.pl,id:b.dataset.edit};renderAccounts();});
    host.querySelectorAll('[data-cancel]').forEach(b=>b.onclick=()=>{form=null;renderAccounts();});
    host.querySelectorAll('[data-archive]').forEach(b=>b.onclick=async()=>{
      if(b.dataset.confirm!=='1'){b.dataset.confirm='1';b.textContent='Confirm archive';return;}
      const r=await post({action:'archive',profile_id:b.dataset.archive,archived:true});
      if(r.error)return toast(r.error,'err');toast('Bonus channel archived');load(true);});
    const f=host.querySelector('[data-form]');
    if(f){f.querySelector('input')?.focus();f.onsubmit=async e=>{e.preventDefault();const v=new FormData(f);
      const btn=f.querySelector('[type=submit]');btn.disabled=true;
      const body=form.id?{action:'update',profile_id:form.id,patch:{handle:v.get('handle'),stacked_link_ids:v.get('stacked')}}
                        :{action:'create',ig_id:form.ig,platform:form.platform,handle:v.get('handle'),stacked_link_ids:v.get('stacked')};
      const r=await post(body);
      if(r.error){btn.disabled=false;return toast(r.error,'err');}
      // owner 2026-10-22: attach the chosen bridge page to this channel
      const page=v.get('bridge'),pid=form.id||(r.account&&r.account.id),had=((data.accounts||[]).find(x=>x.id===form.id)||{}).bridge_page_ids||[];
      if(page&&pid&&!had.includes(page)){const b2=await post({action:'attach_bridge',profile_id:pid,page_id:page});
        if(b2.error){btn.disabled=false;toast('Saved, but the bridge link was not attached: '+b2.error,'err');form=null;load(true);return;}}
      btn.disabled=false;toast(form.id?'Bonus channel saved':'Bonus channel added');form=null;load(true);};}
  }

  function boot(){load();const prev=window.tab;
    if(typeof prev==='function'&&!prev.__hfbn){const wrapped=function(key,...a){const r=prev.call(this,key,...a);
      if(['accounts','control','conquer','today','weekly','funnel'].includes(key))load();return r;};wrapped.__hfbn=true;window.tab=wrapped;}}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>setTimeout(boot,0));else setTimeout(boot,0);
  window.hfBonus={load};
})();
