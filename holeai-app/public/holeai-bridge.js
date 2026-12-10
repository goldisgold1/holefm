// Connect the retained public interface to hole.fm's local, authenticated backend.
// This adapter replaces the sample configuration/script methods before React starts.
(() => {
  if(!localStorage.getItem('whale.theme'))localStorage.setItem('whale.theme','dark');
  if(!localStorage.getItem('whale.aiLayout'))localStorage.setItem('whale.aiLayout','final');
  // hole.fm branding (owner 2026-10-12): the planet mark where the old H was, the wordmark where the name was and on sign-in.
  const PLANET='/brand/holefm-planet-white.png',WORDMARK='/brand/holefm-wordmark-white.png';
  const brandLogo=()=>{
    document.querySelectorAll('img.brand-mark').forEach(img=>{if(!img.src.endsWith(PLANET))img.src=PLANET;});
    document.querySelectorAll('img.login-logo').forEach(img=>{if(!img.src.endsWith(WORDMARK)){img.src=WORDMARK;img.classList.add('hx-login-wordmark');}});
    document.querySelectorAll('.brand .brand-name').forEach(el=>{if(!el.querySelector('img')){el.textContent='';const w=document.createElement('img');w.src=WORDMARK;w.alt='hole.fm';w.className='hx-wordmark';el.append(w);}});
  };
  let section='workspace', originalTitle='', lastHealth, uiAnnounced=false, bootstrapped=false, initialPageShown=false;
  const labels={playground:'Playground',telegram:'Telegram',generate:'Generate',connection:'AI connection',activity:'Engine activity',phone:'Phone app',agencies:'Agency accounts',logins:'Team logins'};
  // Settings (owner 2026-10-12: "hide card lab, agency setting, model connection behind a setting tab"): ours open in the host,
  // the dashboard's own two are clicked through (their sidebar buttons stay hidden).
  const SETTINGS_PAGES=['logins','connection','phone','activity','agencies'],NATIVE_SETTINGS=['Agency Settings','Card Lab'];
  // The hole.fm logo opens the mode menu (owner 2026-10-12): Marketing and Self Transcendence are separate dashboards.
  // 2026-10-19: every switch is a same-tab move (top window) through the sign-in hop; new-tab links from this sandboxed frame were blocked.
  const MODES=[{key:'marketing',label:'Marketing',sub:'Reels, Tests, funnels and the Engine',href:'/api/auth/marketing'},{key:'chatting',label:'Chatting',sub:'AI chatting, Stacked, Telegram'},{key:'generate',label:'Generate',sub:'Create, Vault, Models and Tools',href:'/generate'},{key:'self',label:'Self Transcendence',sub:'Your private Transcendence OS workspace',href:'/api/auth/self'}];
  const icons={telegram:'M22 2 11 13M22 2l-7 20-4-9-9-4 20-7z',settings:'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm7.4-3a7.4 7.4 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7.6 7.6 0 0 0-2-1.2L14.5 2h-5l-.4 2.6a7.6 7.6 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6a7.4 7.4 0 0 0 0 2.4l-2 1.6 2 3.4 2.4-1a7.6 7.6 0 0 0 2 1.2l.4 2.6h5l.4-2.6a7.6 7.6 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2z',generate:'M12 3l1.9 4.6L18.5 9l-4.6 1.9L12 15.5l-1.9-4.6L5.5 9l4.6-1.4L12 3m6 11l.9 2.1L21 17l-2.1.9L18 20l-.9-2.1L15 17l2.1-.9L18 14',playground:'M9 3h6m-5 0v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3M8 14h8',connection:'M8 3v5m8-5v5M6 8h12v3a6 6 0 0 1-12 0V8m6 9v4',activity:'M3 12h4l3-8 4 16 3-8h4'};
  function positionHost(){const header=document.querySelector('#root .col > .topbar'),host=document.getElementById('holeai-extension-host');if(!header||!host)return;const rect=header.getBoundingClientRect();host.style.left=`${rect.left}px`;host.style.top=`${rect.bottom}px`;}
  // Stacked Mode pages open in the same host as the tools above; the dashboard's sidebar picks which one.
  const STACKED_PAGES={messages:'Messages',fans:'Fans',lists:'Lists',vault:'Vault',posts:'Posts',mass:'Mass Messages',earnings:'Earnings',links:'Paid Links',tracking:'Tracking Links',memberships:'Memberships',settings:'Stacked Settings'};
  const stackedView={view:'messages',accountId:'',fanId:''};
  // Telegram Mode (owner 2026-10-13): her Telegram account is a page of hers like a Stacked page; HoleAI renders its pages.
  const TELEGRAM_PAGES={messages:'Messages',vault:'Vault',mass:'Mass Messages',settings:'Telegram Settings'};
  const telegramView={view:'messages',accountId:'',fanId:''};
  const titleFor=page=>page==='stacked'?`Stacked · ${STACKED_PAGES[stackedView.view]}`:page==='telegram'?`Telegram · ${TELEGRAM_PAGES[telegramView.view]}`:labels[page];
  const isOurTitle=text=>Object.values(labels).includes(text)||text.startsWith('Stacked · ')||text.startsWith('Telegram · ');
  function show(next){
    section=Object.hasOwn(labels,next)||next==='stacked'||next==='telegram'?next:'workspace';
    const host=document.getElementById('holeai-extension-host'),stage=document.querySelector('#root .col > .stage'),title=document.querySelector('#root .col > .topbar > .title');
    const local=section!=='workspace';
    if(host)host.hidden=!local;
    if(stage){stage.inert=local;stage.style.visibility=local?'hidden':'';}
    document.documentElement.toggleAttribute('data-holeai-tool-open',local);
    if(title){if(local){const want=titleFor(section);if(title.textContent!==want){if(!isOurTitle(title.textContent))originalTitle=title.textContent;title.textContent=want;}}else if(isOurTitle(title.textContent))title.textContent=originalTitle;}
    document.querySelectorAll('[data-holeai-tool]').forEach(btn=>btn.classList.toggle('active',btn.dataset.holeaiTool===section));
    const inSettings=SETTINGS_PAGES.includes(section);document.getElementById('hx-settings-nav')?.classList.toggle('active',inSettings);if(inSettings)document.getElementById('hx-settings-group')?.classList.add('open');
    positionHost();
  }
  function health(value){lastHealth=value;const stop=document.getElementById('holeai-global-stop'),cost=document.getElementById('holeai-model-cost');if(stop){stop.textContent=value?.control?.stopped?'Resume AI':'Stop AI';stop.classList.toggle('holeai-stopped',!!value?.control?.stopped);}if(cost)cost.textContent=`$${Number(value?.spend?.total??0).toFixed(4)}`;}
  // Only the modes this account has (team roles, server/accounts.ts); everything shows until /api/me answers.
  let myModes=null;fetch('/api/me',{credentials:'same-origin'}).then(r=>r.ok?r.json():null).then(u=>{if(Array.isArray(u?.modes))myModes=u.modes;}).catch(()=>{});
  function modeMenu(aside){
    const brand=aside.querySelector('.brand');if(!brand||brand.dataset.hxModes)return;brand.dataset.hxModes='1';brand.setAttribute('role','button');brand.tabIndex=0;brand.title='Switch mode';brand.setAttribute('aria-haspopup','menu');
    brand.insertAdjacentHTML('beforeend','<svg class="hx-brand-caret" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>');
    const close=()=>{document.getElementById('hx-mode-menu')?.remove();brand.setAttribute('aria-expanded','false');};
    const open=()=>{
      if(document.getElementById('hx-mode-menu')){close();return;}
      const menu=document.createElement('div');menu.id='hx-mode-menu';menu.setAttribute('role','menu');const box=brand.getBoundingClientRect();menu.style.left=`${Math.max(8,box.left)}px`;menu.style.top=`${box.bottom+6}px`;
      for(const m of MODES){const here=m.key==='chatting',off=!here&&!m.url&&!m.href;if(myModes&&!myModes.includes(m.key))continue;
        const item=document.createElement(m.url||m.href?'a':'button');item.className='hx-mode'+(here?' here':'')+(off?' off':'');item.setAttribute('role','menuitem');if(m.url){item.href=m.url;item.target='_blank';item.rel='noopener';}else if(m.href)item.href=m.href;if(off)item.setAttribute('aria-disabled','true');
        item.innerHTML=`<span class="hx-mode-text"><b>${m.label}</b><small>${m.sub}</small></span><span class="hx-mode-go" aria-hidden="true">${here?'✓':m.url?'↗':'→'}</span>`;
        item.addEventListener('click',e=>{if(off){e.preventDefault();return;}if(m.href){top.location.href=m.href;e.preventDefault();}else if(!m.url){show('workspace');notify('holeai:navigate',{page:'workspace'});}close();});menu.append(item);}
      document.body.append(menu);brand.setAttribute('aria-expanded','true');
      setTimeout(()=>document.addEventListener('click',function away(e){if(!menu.contains(e.target)&&!brand.contains(e.target)){close();document.removeEventListener('click',away,true);}},true),0);
    };
    brand.addEventListener('click',open);brand.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open();}if(e.key==='Escape')close();});
  }
  function installUi(){
    const aside=document.querySelector('#root .app > .sidebar'),header=document.querySelector('#root .col > .topbar');
    if(!aside||!header)return;
    if(!document.getElementById('holeai-extension-style')){const css=document.createElement('link');css.id='holeai-extension-style';css.rel='stylesheet';css.href='/holeai-workspace.css?v=20261013c';document.head.append(css);}
    if(!document.getElementById('holeai-extension-host')){const host=document.createElement('div');host.id='holeai-extension-host';host.hidden=true;document.body.append(host);const notices=document.createElement('div');notices.id='holeai-notice-host';document.body.append(notices);}
    if(!aside.querySelector('[data-holeai-tool]')){
      const anchor=[...aside.querySelectorAll('.nav-list button')].find(btn=>btn.textContent.trim()==='Script Center');
      const group=document.createDocumentFragment();
      const tool=(page,label,cls='nav')=>{const btn=document.createElement('button');btn.className=cls;btn.title=label;btn.dataset.holeaiTool=page;btn.innerHTML=(cls==='nav'?`<svg class="nav-ic" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[page]}"/></svg>`:'')+`<span class="nav-label">${label}</span>`;btn.addEventListener('click',()=>{show(page);notify('holeai:navigate',{page});});return btn;};
      group.append(tool('playground',labels.playground));
      // Settings: one entry that opens its pages underneath.
      const box=document.createElement('div');box.id='hx-settings-group';const head=document.createElement('button');head.id='hx-settings-nav';head.className='nav';head.title='Settings';head.setAttribute('aria-expanded','false');
      head.innerHTML=`<svg class="nav-ic" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons.settings}"/></svg><span class="nav-label">Settings</span><svg class="hx-caret" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>`;
      head.addEventListener('click',()=>{const open=box.classList.toggle('open');head.setAttribute('aria-expanded',String(open));});
      const subs=document.createElement('div');subs.className='hx-settings-subs';
      for(const page of SETTINGS_PAGES)subs.append(tool(page,labels[page],'nav hx-sub'));
      for(const name of NATIVE_SETTINGS){const b=document.createElement('button');b.className='nav hx-sub';b.title=name;b.innerHTML=`<span class="nav-label">${name}</span>`;b.addEventListener('click',()=>{const native=[...aside.querySelectorAll('.nav-list button')].find(x=>x.dataset.hxHidden===name);native?.click();});subs.append(b);}
      box.append(head,subs);group.append(box);
      if(anchor)anchor.after(group);else aside.querySelector('.nav-list')?.append(group);
    }
    // The dashboard's own Agency Settings and Card Lab are reached from Settings only.
    aside.querySelectorAll('.nav-list button:not([data-holeai-tool]):not(.hx-sub):not(#hx-settings-nav)').forEach(btn=>{const name=btn.textContent.trim();if(NATIVE_SETTINGS.includes(name)&&!btn.hidden){btn.hidden=true;btn.dataset.hxHidden=name;}});
    modeMenu(aside);
    // Owner 2026-10-12: a clean top bar with only what a customer needs ("remove anything the customer dont need to see like spend"):
    // no Stop AI, AI live status, model spend or Reload (each creator's Pause AI stays on Creator AI Settings, model cost on Engine
    // activity); SFW stays as an eye icon next to the theme button (holeai-workspace.css).
    for(const b of header.querySelectorAll(':scope > button'))if(b.textContent.trim()==='Reload')b.style.display='none';
    show(section);
    if(!uiAnnounced){uiAnnounced=true;new ResizeObserver(positionHost).observe(header);notify('holeai:ui-ready');}
    if(bootstrapped&&!initialPageShown){const settings=[...aside.querySelectorAll('button')].find(btn=>btn.textContent.trim()==='Creator AI Settings');if(settings){initialPageShown=true;if(section==='workspace'){settings.click();aside.scrollTop=0;}}}
  }
  // PKG5 1130 (Vincent approved the new-model mockups, Nov 30): "Copy from another page" on Selling, Funnel pacing and Script
  // Center (the server copies; scripts as structure only, switched off, no prices), and three more items on the Voice checklist:
  // Selling, Script, Her chats. Prices, her voice lines, bio, facts, chats and fans are never copied.
  const setup={id:'',at:0,status:null,pages:[],loading:false};
  const COPY={
    selling:{page:'.aics-selling',after:'.aics-hero',title:'Copy selling from',what:'Sales pressure, how she sells, not-buying and whale rules.'},
    pacing:{page:'.aics-pacing',after:'.aics-hero',title:'Copy pacing from',what:'When she warms up, teases and sends her first PPV.'},
    scripts:{page:'.mc.scx',after:'.mc-head',title:'Copy scripts from',what:'Steps and order, switched off; you set the prices.'}};
  async function loadSetup(id){
    setup.loading=true;
    try{const [st,pg]=await Promise.all([api(`/api/setup/${encodeURIComponent(id)}/status`),setup.pages.length?{pages:setup.pages}:api('/api/setup/pages')]);setup.status=st;setup.pages=pg.pages??[];}
    catch{setup.status=null;}
    finally{setup.id=id;setup.at=Date.now();setup.loading=false;paintSetup();}
  }
  function setupStyle(){
    if(document.getElementById('hx-setup-style'))return;
    const st=document.createElement('style');st.id='hx-setup-style';
    st.textContent=`.hx-copy{margin:14px 0;padding:14px 16px}.hx-copy-row{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:center}
.hx-copy-text{flex:1 1 220px;min-width:0}.hx-copy-eyebrow{display:block;font-size:11px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;opacity:.75}
.hx-copy-text b{display:block;font-size:15px;margin-top:2px}.hx-copy-what{display:block;font-size:13px;opacity:.8;overflow-wrap:anywhere}
.hx-copy select{min-height:44px;max-width:100%;padding:0 10px;border-radius:10px;background:transparent;color:inherit;border:1px solid currentColor}
.hx-copy select option{color:#111}.hx-copy-go{min-height:44px;padding:0 18px;font-weight:700}.hx-copy-go:disabled{opacity:.45;cursor:default}
.hx-sr{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
.hx-copy-never{margin:10px 0 0;font-size:12.5px;opacity:.75}.hx-copy-msg{margin:6px 0 0;font-size:13px;font-weight:600}.hx-copy-msg:empty{display:none}
.hx-copy select:focus-visible,.hx-copy-go:focus-visible{outline:3px solid #a78bfa;outline-offset:2px}
@media (max-width:760px){.hx-copy-row{flex-direction:column;align-items:stretch}.hx-copy-text{flex:none}.hx-copy-pick{display:block}.hx-copy select,.hx-copy-go{width:100%}
/* Phones: her AI settings scroll as one page (the section box was squeezed to about 190 px under the creators card). */
.aic.aic-final .aicp-main,.aic.aic-final .aicp-scroll{height:auto!important;flex:none!important;overflow:visible!important}
/* Phones: a wide setting tile (Chatter hours) put its controls beside a one-word-wide text column. */
.hx-tile.is-wide{flex-wrap:wrap}.hx-tile.is-wide .hx-tile-text{flex:1 1 0;min-width:0}.hx-tile.is-wide .hx-tile-ctl{flex:1 1 100%;flex-wrap:wrap;justify-content:flex-start;margin-left:0}}`;
    document.head.append(st);
  }
  function paintCopy(part){
    const c=COPY[part],root=document.querySelector(c.page),anchor=root?.querySelector(c.after);if(!root||!anchor)return;
    let card=root.querySelector(':scope .hx-copy[data-part="'+part+'"]');
    if(card&&card.dataset.for===active){if(anchor.nextElementSibling!==card)anchor.after(card);return;}
    setupStyle();if(!card){card=document.createElement('section');card.className='aics-card hx-copy';card.dataset.part=part;}
    card.dataset.for=active;const others=setup.pages.filter(p=>p.id!==active),sid=`hx-copy-${part}`;
    card.setAttribute('aria-labelledby',sid+'-t');
    card.innerHTML=`<div class="hx-copy-row"><div class="hx-copy-text"><span class="hx-copy-eyebrow">Start from another page</span><b id="${sid}-t">${esc(c.title)}</b><span class="hx-copy-what">${esc(c.what)}</span></div>
<label class="hx-copy-pick"><span class="hx-sr">Page to copy from</span><select id="${sid}-s"><option value="">Choose a page</option>${others.map(p=>`<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('')}</select></label>
<button type="button" class="aic-btn hx-copy-go" disabled>Copy</button></div>
<p class="hx-copy-never">Never copied: prices, her voice lines, bio, facts, chats, fans.</p><p class="hx-copy-msg" role="status" aria-live="polite"></p>`;
    const sel=card.querySelector('select'),go=card.querySelector('.hx-copy-go'),msg=card.querySelector('.hx-copy-msg');
    sel.addEventListener('change',()=>{go.disabled=!sel.value;msg.textContent='';});
    go.addEventListener('click',async()=>{if(!sel.value)return;go.disabled=true;msg.textContent='Copying…';
      try{await api(`/api/setup/${encodeURIComponent(active)}/copy`,'POST',{from:sel.value,part});msg.textContent=`Copied from ${sel.options[sel.selectedIndex].text}. Reloading…`;
        // The page shows her settings from its own copy: reload, then come back to this page and section.
        try{sessionStorage.setItem('hx-after-copy',JSON.stringify({name:setup.pages.find(p=>p.id===active)?.name??'',nav:part==='scripts'?'Script Center':'Creator AI Settings',section:part==='selling'?'Selling':part==='pacing'?'Funnel pacing':''}));}catch{}
        setTimeout(()=>location.reload(),900);}
      catch(e){msg.textContent=e.message;go.disabled=false;}});
    if(anchor.nextElementSibling!==card)anchor.after(card);
  }
  function paintChecklist(){
    const ul=document.querySelector('.aics-persona .pz-items'),st=setup.status;if(!ul||!st)return;
    const key=JSON.stringify([active,st]);if(ul.dataset.hxSetup===key&&ul.querySelector('[data-hx-setup]'))return;
    ul.querySelectorAll('[data-hx-setup]').forEach(n=>n.remove());ul.dataset.hxSetup=key;
    const items=[
      ['selling','Selling',st.selling.done,st.selling.from?`From ${st.selling.from}`:st.selling.done?'Set':'Copy from another page'],
      ['script','Script',st.script.done,!st.script.scripts?'No script yet':`${st.script.steps} steps${st.script.done?'':', off'}${st.script.pricesToSet?', set prices':''}`],
      ['chats','Her chats',st.chats.done,st.chats.done?`${st.chats.lines} real lines${st.chats.imported?`, ${st.chats.imported} chats`:''}`:'None yet']];
    for(const [k,title,done,sub] of items){
      const li=document.createElement('li');li.dataset.hxSetup=k;
      li.innerHTML=`<button type="button" class="pz-item ${done?'is-done':'is-todo'}"><span class="pz-item-mark" aria-hidden="true"></span><span class="pz-item-text"><b>${esc(title)}</b><span>${esc(sub)}</span></span><span class="pc-sr">, ${done?'done':'not started'}.</span></button>`;
      li.querySelector('button').addEventListener('click',()=>{const nav=t=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===t)?.click();
        if(k==='selling')nav('Selling');else if(k==='script')nav('Script Center');
        else [...document.querySelectorAll('.hx-voice *,section *')].find(e=>e.childElementCount===0&&/^Learn from my chats$/.test(e.textContent.trim()))?.scrollIntoView({block:'start',behavior:'smooth'});});
      ul.append(li);
    }
  }
  let returning=false;
  async function returnAfterCopy(){
    let hint;try{hint=JSON.parse(sessionStorage.getItem('hx-after-copy')||'null');sessionStorage.removeItem('hx-after-copy');}catch{return;}
    if(!hint?.name)return;returning=true;const wait=ms=>new Promise(r=>setTimeout(r,ms)),btn=t=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===t);
    try{
      // Let the page finish its own first steps (it opens a default page), then pick her, the page and the section.
      for(let i=0;i<25&&!document.querySelector('.sidebar .nav-list');i++)await wait(400);await wait(2500);
      for(let tries=0;tries<3;tries++){
        const cur=document.querySelector('button.creator-current');if(!cur)break;
        if(cur.textContent.trim().startsWith(hint.name))break;
        cur.click();await wait(600);[...document.querySelectorAll('button')].filter(b=>b!==cur&&b.textContent.trim().startsWith(hint.name)).pop()?.click();await wait(1500);
      }
      btn(hint.nav)?.click();await wait(1800);if(hint.section)btn(hint.section)?.click();}finally{returning=false;}
  }
  function paintSetup(){
    if(!bootstrapped)return;
    setupStyle();
    if(!returning&&document.querySelector('button.creator-current')){try{if(sessionStorage.getItem('hx-after-copy'))void returnAfterCopy();}catch{}}
    if(!active)return;
    if(!document.querySelector('.aics-selling,.aics-pacing,.mc.scx,.aics-persona .pz-items'))return;
    if(active!==setup.id||Date.now()-setup.at>60_000){if(!setup.loading)void loadSetup(active);if(active!==setup.id)return;}
    for(const part of Object.keys(COPY))paintCopy(part);
    paintChecklist();
  }
  window.holeaiUi={show,health};

  // 2fans (DropFans) <-> Stacked seller toggle & Script Center vault switcher (2026-12-06)
  const tgSeller={status:null,loading:false,at:0,vaultPick:'auto',busy:''};
  async function loadTgSeller(force){
    if(tgSeller.loading)return;
    if(!force&&tgSeller.status&&Date.now()-tgSeller.at<30_000)return;
    tgSeller.loading=true;
    try{tgSeller.status=await api('/api/telegram/status');tgSeller.at=Date.now();}catch{tgSeller.status=null;}
    finally{tgSeller.loading=false;paintTgSeller();}
  }
  function paintTgSeller(){
    const host=document.querySelector('.mc.scx')||document.querySelector('.aics-selling');
    if(!host||!active)return;
    const isScx=host.classList.contains('mc');
    if(!tgSeller.status){if(!tgSeller.loading)void loadTgSeller(false);return;}
    const st=tgSeller.status;
    if(!st?.configured||!st.creatorId)return;
    const matches=isTelegram(active);
    const existing=host.querySelector('.hx-tg-seller');
    if(!matches){existing?.remove();return;}
    const anchor=host.querySelector(isScx?'.scx-dhead,.mc-head':'.aics-hero');if(!anchor)return;
    let bar=existing;
    const afterEl=anchor.nextElementSibling?.classList?.contains('hx-copy')?anchor.nextElementSibling:anchor;
    if(!bar){
      bar=document.createElement('section');bar.className='aics-card hx-tg-seller';
      bar.style.cssText='margin:10px 0 14px;padding:12px 16px;border-radius:14px;border:1.5px solid rgba(22,163,74,.45);background:rgba(22,163,74,.08);display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;';
      afterEl.insertAdjacentElement('afterend',bar);
    }else if(bar.parentElement!==anchor.parentElement){
      afterEl.insertAdjacentElement('afterend',bar);
    }
    const cur=st.seller==='stacked'?'stacked':'dropfans';
    const vPick=tgSeller.vaultPick==='auto'?(isTelegram(active)?cur:'stacked'):tgSeller.vaultPick;
    const key=`${cur}|${vPick}|${isScx?1:0}|${active}|${tgSeller.busy}`;
    if(bar.dataset.key===key)return;
    bar.dataset.key=key;
    const btnCss=(on)=>`padding:6px 12px;border-radius:999px;font-size:12.5px;font-weight:600;cursor:pointer;border:${on?'1.5px solid #16a34a':'1px solid rgba(100,116,139,.45)'};background:${on?'#16a34a':'rgba(100,116,139,.10)'};color:${on?'#ffffff':'inherit'};`;
    const subCss=`padding:6px 11px;border-radius:999px;font-size:12px;font-weight:600;cursor:pointer;border:1px solid rgba(100,116,139,.45);background:rgba(100,116,139,.10);color:inherit;`;
    bar.innerHTML=
      `<div style="display:flex;flex-direction:column;gap:2px;min-width:220px;">`+
        `<div style="font-size:13px;font-weight:700;">Telegram Chatbot Paywall &amp; Vault</div>`+
        `<div class="hx-tg-sub" style="font-size:12px;opacity:.75;">`+
          (cur==='dropfans'?'Bot sells via <b>2fans (DropFans)</b> · uses 2fans scripts &amp; vault':'Bot sells via <b>Stacked paid links</b> · uses Stacked scripts &amp; vault')+
          (isScx?` · Picker: <b>${vPick==='dropfans'?'2fans Vault':'Stacked Vault'}</b>`:'')+
        `</div>`+
      `</div>`+
      `<div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;">`+
        `<button type="button" data-tg-seller="dropfans" ${tgSeller.busy?'disabled':''} style="${btnCss(cur==='dropfans')}">2fans (DropFans)</button>`+
        `<button type="button" data-tg-seller="stacked" ${tgSeller.busy?'disabled':''} style="${btnCss(cur==='stacked')}">Stacked</button>`+
        (isScx?`<button type="button" data-tg-sync="1" ${tgSeller.busy?'disabled':''} style="${subCss}">${tgSeller.busy==='sync'?'Syncing…':'↻ Sync 2fans'}</button>`:'')+
      `</div>`;
    bar.querySelectorAll('[data-tg-seller]').forEach(btn=>btn.addEventListener('click',async()=>{
      const next=btn.dataset.tgSeller;if(!next||tgSeller.busy)return;
      tgSeller.busy=next;bar.dataset.key='';paintTgSeller();
      try{
        await api('/api/telegram/seller','PUT',{seller:next});
        tgSeller.status={...tgSeller.status,seller:next};
        tgSeller.vaultPick=next;
        tgSeller.at=Date.now();
        vaultIds.clear();
        notify('holeai:settings',{id:own(active)});
        if(isScx&&!document.querySelector('.scx-modal,.scx-editor-open')){
          const sub=bar.querySelector('.hx-tg-sub');
          if(sub)sub.innerHTML=`Switched to <b>${next==='dropfans'?'2fans (DropFans)':'Stacked'}</b>! Re-open any step's Attach media picker to see ${next==='dropfans'?'2fans':'Stacked'} items.`;
        }
      }catch(error){notify('holeai:error',{error:'Could not switch chatbot seller: '+error.message});}
      finally{tgSeller.busy='';bar.dataset.key='';paintTgSeller();}
    }));
    const syncBtn=bar.querySelector('[data-tg-sync]');
    if(syncBtn)syncBtn.addEventListener('click',async()=>{
      if(tgSeller.busy)return;
      tgSeller.busy='sync';bar.dataset.key='';paintTgSeller();
      try{
        const r=await api('/api/telegram/vault-sync','POST',{});
        tgSeller.vaultPick='dropfans';
        vaultIds.clear();
        const sub=bar.querySelector('.hx-tg-sub');
        if(sub)sub.innerHTML=`Synced <b>${r?.items??'all'}</b> 2fans items! Re-open Attach media to pick them.`;
      }catch(error){notify('holeai:error',{error:'2fans sync failed: '+error.message});}
      finally{tgSeller.busy='';bar.dataset.key='';paintTgSeller();}
    });
  }

  new MutationObserver(()=>{brandLogo();installUi();paintVoice();paintNeg();paintNb();paintWhale();paintAggro();paintAssetInfo();paintPhotos();paintSetup();paintTgSeller();}).observe(document.documentElement,{subtree:true,childList:true});
  window.addEventListener('resize',positionHost);
  // Phones (owner 2026-10-12: "I cannot see the chat properly on mobile"): the sidebar is a drawer over the page. It starts closed,
  // closes after picking a page and when the dimmed page behind it is tapped; the shell's own collapse state drives it.
  const phone=window.matchMedia('(max-width:760px)');
  const drawerOpen=()=>!!document.querySelector('#root .app:not(.collapsed)');
  const closeDrawer=()=>{if(phone.matches&&drawerOpen())document.querySelector('#root .topbar-toggle')?.click();};
  let drawerReady=false;
  new MutationObserver(()=>{
    if(!document.getElementById('hx-nav-backdrop')&&document.body){const shade=document.createElement('div');shade.id='hx-nav-backdrop';shade.addEventListener('click',closeDrawer);document.body.append(shade);}
    if(!drawerReady&&document.querySelector('#root .topbar-toggle')){drawerReady=true;closeDrawer();}
  }).observe(document.documentElement,{subtree:true,childList:true});
  phone.addEventListener?.('change',()=>{closeDrawer();positionHost();});
  document.addEventListener('click',event=>{if(event.target.closest?.('.sidebar .nav-list button.nav:not(.nav-sub-head):not(#hx-settings-nav)'))setTimeout(closeDrawer,0);});
  document.addEventListener('click',event=>{const native=event.target.closest?.('.sidebar .nav-list button:not([data-holeai-tool]):not(#hx-settings-nav)');if(native&&section!=='workspace'){show('workspace');notify('holeai:navigate',{page:'workspace'});}},true);
  let bridge, base, csrf='', ready=Promise.resolve(), active='', accountList=[];
  const rawFetch=window.fetch.bind(window);
  async function api(path,method='GET',body){
    if(!csrf){const status=await rawFetch('/api/auth/status').then(r=>r.json());if(!status.authenticated)throw new Error('Sign in to hole.fm first');csrf=status.csrf;}
    const hdrs={'Content-Type':'application/json','X-HoleAI-CSRF':csrf};if(isTelegram(active)&&String(path).startsWith('/api/telegram'))hdrs['X-HoleAI-TG-Page']=own(active);
    const response=await rawFetch(path,{method,credentials:'same-origin',headers:hdrs,...(body!==undefined?{body:JSON.stringify(body)}:{})});
    const result=await response.json();if(!response.ok)throw new Error(result.error||'Local request failed');return result;
  }
  const notify=(type,detail={})=>window.parent.postMessage({type,...detail},location.origin);
  function openTelegram(accountId,path='/messages'){
    const [,view='messages',fanId='']=String(path||'/messages').split('/');
    Object.assign(telegramView,{view:Object.hasOwn(TELEGRAM_PAGES,view)?view:'messages',accountId,fanId:decodeURIComponent(fanId)});
    show('telegram');notify('holeai:navigate',{page:'telegram',telegram:{...telegramView,creatorId:String(accountId).replace(/^tg_/,'')}});
  }
  const isTelegram=id=>String(id||'').startsWith('tg_');
  // Telegram Mode's centers (owner 2026-10-13: "telegram as a platform, it has its own center"): her Telegram page runs on her
  // creator, so Creator AI Settings, Script Center and Custom Requests are hers; Fan Center lists her Telegram fans.
  const own=id=>isTelegram(id)?String(id).slice(3):id;
  /** Her Telegram account as a dashboard page (Telegram Mode): there once the bot is connected to a creator. */
  async function telegramPages(){try{const t=await api('/api/telegram/status');if(!t?.configured||!t.creatorId)return [];const all=await api('/api/creators'),c=all.find(x=>x.id===t.creatorId);const name=c?.config?.creatorName||c?.name||'Her Telegram';const out=[{id:`tg_${t.creatorId}`,creatorId:t.creatorId,name,username:t.bot?.username?`${name.toLowerCase().replace(/\s+/g,'')}·tg`:'telegram',live:!!t.liveSend,connected:(t.connections??[]).some(x=>x.enabled)}];/* tg-accounts-1111: every other model's Telegram page (her own account on the same bot) */try{for(const p of (await api('/api/telegram/pages')).pages??[]){if(p.primary||p.creatorId===t.creatorId)continue;const pc=all.find(x=>x.id===p.creatorId),pn=pc?.config?.creatorName||pc?.name||p.name||'Her Telegram';out.push({id:`tg_${p.creatorId}`,creatorId:p.creatorId,name:pn,username:`${pn.toLowerCase().replace(/\s+/g,'')}·tg`,live:!!p.liveSend,connected:!!p.connected});}}catch{/* not the owner, or an older server: her first page only */}return out;}catch{return [];}}
  function openStacked(accountId,path='/messages'){
    const [,view='messages',fanId='']=String(path||'/messages').split('/');
    Object.assign(stackedView,{view:Object.hasOwn(STACKED_PAGES,view)?view:'messages',accountId,fanId:decodeURIComponent(fanId)});
    show('stacked');notify('holeai:navigate',{page:'stacked',stacked:{...stackedView}});
  }
  const isStacked=id=>String(id||'').startsWith('st_');
  const initials=name=>String(name||'?').split(/\s+/).map(w=>w[0]).join('').slice(0,2).toUpperCase();
  const stackedAvatar=name=>`data:image/svg+xml;utf8,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96"><rect width="96" height="96" rx="48" fill="#f59e0b"/><text x="48" y="58" font-family="Arial" font-size="34" font-weight="700" fill="#fff" text-anchor="middle">${initials(name)}</text></svg>`)}`;
  /** Stacked creators the server key reaches, as dashboard pages (empty without a key). */
  async function stackedAccounts(){try{return (await api('/api/stacked/accounts')).accounts??[];}catch{return [];}}
  // The retained dashboard's sample creators (acct_demo_…, fv_demo_…) and sample team never show (owner 2026-10-13: "remove other
  // placeholder creators, I only have Scarlett Rose").
  const isDemo=id=>/^[a-z]{2,5}_demo_/.test(String(id??''));
  // Her own photo (owner 2026-10-13: "the creator management picture editable so I can add my own creator face"): saved on the
  // server, shown wherever the dashboard shows her (cards, tables, pickers); a camera button on her Creator Management card.
  let photos={},pages=[],photosLoaded=false;
  const photoOf=id=>photos[id]?`/api/creators/${encodeURIComponent(id)}/photo?v=${photos[id]}`:undefined;
  async function loadPhotos(){try{photos=(await api('/api/creators/photos'))??{};}catch{photos={};}photosLoaded=true;paintPhotos();}
  const CAMERA='<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/></svg>';
  function pickPhoto(page){
    const input=document.createElement('input');input.type='file';input.accept='image/*';
    input.onchange=()=>{const file=input.files?.[0];if(!file)return;if(file.size>10_000_000){notify('holeai:error',{error:'That photo is over 10 MB'});return;}
      const reader=new FileReader();reader.onload=async()=>{try{const r=await api(`/api/creators/${encodeURIComponent(page.id)}/photo`,'PUT',{image:reader.result});photos[page.id]=r.updatedAt;paintPhotos(true);}
        catch(error){notify('holeai:error',{error:'Photo not saved: '+error.message});}};reader.readAsDataURL(file);};
    input.click();
  }
  function paintPhotos(force){
    if(!photosLoaded)return;
    for(const poster of document.querySelectorAll('.csw-poster')){
      const handle=/@([^,\s+]+)/.exec(poster.getAttribute('aria-label')??'')?.[1],page=pages.find(p=>p.username===handle);if(!page)continue;
      const face=poster.querySelector('img.csw-face'),src=photoOf(page.id);if(face&&src&&(force||face.getAttribute('src')!==src))face.setAttribute('src',src);
      if(!poster.querySelector('.hx-photo-btn')){const b=document.createElement('span');b.className='hx-photo-btn';b.setAttribute('role','button');b.tabIndex=0;b.title='Change photo';b.setAttribute('aria-label',`Change ${page.name}'s photo`);b.innerHTML=CAMERA;
        const go=e=>{e.preventDefault();e.stopPropagation();pickPhoto(page);};b.addEventListener('click',go);b.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' ')go(e);});poster.append(b);}
    }
  }
  async function mergedAccounts(legacy){
    const [all,stacked]=await Promise.all([legacy.listAccounts(),stackedAccounts()]),own=(all??[]).filter(a=>!isDemo(a.id));
    if(!photosLoaded)await loadPhotos();
    const list=[...own.map(a=>({...a,avatar:photoOf(a.id)??a.avatar})),...stacked.map(a=>({id:a.id,name:a.name,username:a.username,live:true,platform:'stacked',avatar:photoOf(a.id)??stackedAvatar(a.name),connected:a.linked}))];
    for(const t of await telegramPages())list.push({id:t.id,name:t.name,username:t.username,live:t.live,platform:'telegram',avatar:photoOf(t.creatorId)??'/holeai-telegram-mark.svg',connected:t.connected});
    pages=list.map(a=>({id:a.id,name:a.name,username:a.username}));return list;
  }
  async function mergedCreators(legacy){
    const [all,stacked]=await Promise.all([legacy.listCreators(),stackedAccounts()]),own=(all??[]).filter(c=>!isDemo(c.id)&&!(c.pages?.length&&c.pages.every(p=>isDemo(p.id))));
    if(!photosLoaded)await loadPhotos();
    const list=[...own.map(c=>({...c,avatar:photoOf(c.id)??c.avatar})),...stacked.map(a=>({id:a.id,name:a.name,username:a.username,avatar:photoOf(a.id)??stackedAvatar(a.name),live:true,connected:a.linked,platform:'Stacked',nickname:a.name.split(' ')[0],tag:'Stacked',timezone:'',employees:[],group:null,pageType:'free'}))];
    for(const t of await telegramPages())list.push({id:t.id,name:t.name,username:t.username,avatar:photoOf(t.creatorId)??'/holeai-telegram-mark.svg',live:t.live,connected:t.connected,platform:'Telegram',nickname:t.name.split(' ')[0],tag:'Telegram',timezone:'',employees:[],group:null,pageType:'free'});
    for(const c of list)for(const p of [c,...(c.pages??[])])if(p.username&&!pages.some(x=>x.id===p.id))pages.push({id:p.id,name:p.name??c.name,username:p.username});
    return list;
  }
  /** Agency totals from each real page's analytics: money and counts add up; rates and averages are worked out again. */
  function mergeDetail(parts,period){
    if(parts.length===1)return parts[0];
    const now=new Date().toISOString(),out={window:period??'month',rangeStart:parts[0]?.rangeStart??now,rangeEnd:parts[0]?.rangeEnd??now,creatorCount:parts.length,gross:0,prevGross:0,count:0,payingFans:0,newSubscribers:0,byType:[],brackets:[]};
    const addRows=(into,rows,key)=>{for(const r of rows??[]){const k=r?.[key]??r?.key??r?.label;const hit=into.find(x=>(x[key]??x.key??x.label)===k);if(!hit){into.push({...r});continue;}for(const [f,v] of Object.entries(r))if(typeof v==='number')hit[f]=(hit[f]??0)+v;}};
    for(const p of parts){for(const f of ['gross','prevGross','count','payingFans','newSubscribers'])out[f]+=Number(p[f]??0);addRows(out.byType,p.byType,'type');addRows(out.brackets,p.brackets,'label');}
    out.grossChangePct=out.prevGross?Math.round(1000*(out.gross-out.prevGross)/out.prevGross)/10:0;out.avgTx=out.count?Math.round(100*out.gross/out.count)/100:0;out.avgPayment=out.avgTx;
    out.spendPerFan=out.payingFans?Math.round(100*out.gross/out.payingFans)/100:0;out.gross=Math.round(out.gross*100)/100;return out;
  }
  // A dry run (Dashboard actions off) is reported to dashboard pages as a refusal they can show.
  const dryRunRefusal=result=>result?.dryRun?{ok:false,error:'Preview mode: nothing changed on Stacked. Turn on Dashboard actions in Stacked Settings.'}:{ok:true,...result};
  Object.defineProperty(window,'whale',{configurable:true,get:()=>bridge,set:legacy=>{
    if(bridge)return;
    base=legacy;
    ready=(async()=>{
      const [accounts,creators,scripts,preferences,sensitiveWords,lists]=await Promise.all([mergedAccounts(legacy),mergedCreators(legacy),legacy.listScriptFunnels(),legacy.getSettings(),legacy.listSensitiveWords(),legacy.getLists()]);
      const ids=new Set([...accounts.map(a=>a.id),...scripts.map(s=>s.accountId)].filter(Boolean));
      const configs={};await Promise.all([...ids].filter(id=>!isStacked(id)&&!isTelegram(id)).map(async id=>{configs[id]=await legacy.getAiConfig(id);}));
      accountList=accounts;await api('/api/reference/bootstrap','POST',{accounts,creators,configs,scripts,preferences,sensitiveWords,lists});bootstrapped=true;notify('holeai:ready');installUi();
    })().catch(error=>{notify('holeai:error',{error:error.message});throw error;});
    const call=async(path,method='GET',body)=>{await ready;return api(path,method,body);};
    const methods={
      // Read-only previews and linked-page comparisons must never change account selection.
      getAiConfig:async id=>call(`/api/creators/${encodeURIComponent(own(id))}/config`),
      // Voice line tags and Negotiation are saved by their own cards; the page's copy may be stale, so it never overwrites them.
      saveAiConfig:async(id,config)=>{const {voiceCategories,creatorInfo,voiceExamples,negotiation,voiceCheck,vaultAutoDescribe,spendAnchor,whales,moreFacts,timezone,texting,...rest}=config??{};const result=await call(`/api/creators/${encodeURIComponent(own(id))}/config`,'PUT',rest);notify('holeai:settings',{id:own(id)});return result;},
      getSettings:()=>call('/api/preferences'),setSettings:settings=>call('/api/preferences','PUT',settings),
      getAiStatus:async()=>{const h=await call('/api/health');return {ok:true,paused:h.control.stopped,configured:h.hasKey};},
      getEngineHealth:()=>call('/api/health'),
      // Reads with no selected creator return nothing; writes refuse. Nothing falls back to a demo account (OPUS-026).
      listScriptFunnels:async id=>(id||active)?call(`/api/creators/${encodeURIComponent(own(id||active))}/scripts`):[],
      saveScriptFunnel:async(...args)=>{await ready;const script=typeof args[0]==='string'?{...args[1],accountId:args[0]}:args[0];const id=own(script.accountId||active);if(!id)throw new Error('Select a creator before saving a script');const scripts=await call(`/api/creators/${encodeURIComponent(id)}/scripts`);const next=script.id?scripts.map(s=>s.id===script.id?script:s):scripts; if(!next.some(s=>s.id===script.id))next.push({...script,id:script.id||crypto.randomUUID(),accountId:id});const fixed=next.map(s=>isTelegram(s.accountId)?{...s,accountId:id}:s);next.splice(0,next.length,...fixed);const result=await call(`/api/creators/${encodeURIComponent(id)}/scripts`,'PUT',next);notify('holeai:settings',{id});return result;},
      deleteScriptFunnel:async(id,sid)=>{const scripts=await call(`/api/creators/${encodeURIComponent(own(id))}/scripts`);return call(`/api/creators/${encodeURIComponent(own(id))}/scripts`,'PUT',scripts.filter(s=>s.id!==sid));},
      reorderScriptFunnels:async(id,order)=>{const scripts=await call(`/api/creators/${encodeURIComponent(own(id))}/scripts`);const reordered=order.map(sid=>scripts.find(s=>s.id===sid)).filter(Boolean);return call(`/api/creators/${encodeURIComponent(own(id))}/scripts`,'PUT',[...reordered,...scripts.filter(s=>!order.includes(s.id))]);},
      getLists:async id=>isStacked(own(id||active))?call(`/api/stacked/c/${encodeURIComponent(own(id||active))}/dash/lists`):(id||active)?call(`/api/creators/${encodeURIComponent(own(id||active))}/lists`):[],
      // Fan Center, AI dossier and Custom requests come from hole.fm's records; the writer reads the same notes and requests.
      getFans:async id=>isTelegram(id||active)?call('/api/telegram/fan-center'):isStacked(id||active)?call(`/api/stacked/c/${encodeURIComponent(id||active)}/fan-center`):(id||active)?call(`/api/creators/${encodeURIComponent(id||active)}/fans`):{fans:[],lists:[]},
      setFanNote:async(id,fanId,note)=>call(`/api/creators/${encodeURIComponent(own(id||active))}/fans/${encodeURIComponent(fanId)}/note`,'PUT',{note:String(note??'')}),
      getFanDossier:async(id,fanId)=>call(`/api/creators/${encodeURIComponent(own(id||active))}/fans/${encodeURIComponent(fanId)}/dossier`),
      getCustoms:async id=>(id||active)?call(`/api/creators/${encodeURIComponent(own(id||active))}/customs`):[],
      createCustom:async(id,body)=>call(`/api/creators/${encodeURIComponent(own(id||active))}/customs`,'POST',{fanId:String(body?.fanId??''),fanName:body?.fanName,type:String(body?.type??'other'),priceUsd:typeof body?.priceUsd==='number'?body.priceUsd:undefined,request:String(body?.request??'')}),
      updateCustomStatus:async(customId,status)=>call(`/api/customs/${encodeURIComponent(customId)}`,'PATCH',{status}),
      listSensitiveWords:()=>call('/api/sensitive-words'),
      addSensitiveWord:async(...args)=>{const words=await call('/api/sensitive-words');const word=typeof args[0]==='object'?{id:crypto.randomUUID(),...args[0]}:{id:crypto.randomUUID(),word:args[0],category:args[1]||'custom',source:'custom'};return call('/api/sensitive-words','PUT',[...words,word]);},
      removeSensitiveWord:async id=>{const words=await call('/api/sensitive-words');return call('/api/sensitive-words','PUT',words.filter(w=>w.id!==id));},
      openExternal:async()=>({ok:false,message:'External connections are disabled in this local workspace'}),
      connectFanvue:async()=>({cancelled:true}),startLinkCapture:async()=>({cancelled:true}),registerCapturedSession:async()=>({status:'local_only'}),
      logout:async()=>{await call('/api/auth/logout','POST',{});notify('holeai:logout');return {ok:true};},
      // Stacked Mode: the account list carries the Stacked pages; their dashboard pages read Stacked.
      listAccounts:()=>mergedAccounts(legacy),listCreators:()=>mergedCreators(legacy),
      showInbox:async(id,path)=>{if(isStacked(id)){openStacked(id,path);return {ok:true};}if(isTelegram(id)){openTelegram(id,path);return {ok:true};}return legacy.showInbox(id,path);},
      showNative:(...args)=>{if(section==='stacked'||section==='telegram'){show('workspace');notify('holeai:navigate',{page:'workspace'});}return legacy.showNative?.(...args);},
      getVault:async(opts={})=>{const lim=isTelegram(active)?Math.max(Number(opts.limit??200)||200,200):Number(opts.limit??60);const q=`limit=${lim}&offset=${Number(opts.offset??0)}${opts.type?`&type=${encodeURIComponent(opts.type)}`:''}`;const viaQ=tgSeller.vaultPick!=='auto'?`&via=${encodeURIComponent(tgSeller.vaultPick)}`:'';return rememberVault(await (isTelegram(active)?call(`/api/telegram/chats/dash-vault?${q}${viaQ}`):isStacked(active)?call(`/api/stacked/c/${encodeURIComponent(active)}/dash/vault?${q}`):legacy.getVault(opts)));},
      getVaultLists:async(...args)=>{const viaQ=tgSeller.vaultPick!=='auto'?`?via=${encodeURIComponent(tgSeller.vaultPick)}`:'';return isTelegram(active)?call(`/api/telegram/chats/dash-vault-lists${viaQ}`):isStacked(active)?call(`/api/stacked/c/${encodeURIComponent(active)}/dash/vault-lists`):legacy.getVaultLists(...args);},
      getMass:async(id,...args)=>isTelegram(id||active)?{messages:[],best:[],queue:[]}:isStacked(id||active)?call(`/api/stacked/c/${encodeURIComponent(id||active)}/dash/mass`):legacy.getMass(id,...args),
      massAction:async(id,action,body)=>isStacked(id||active)?{ok:false,error:'Stacked cannot unsend a mass message that has gone out. Scheduled ones can be cancelled on the Stacked Mass Messages page.'}:legacy.massAction(id,action,body),
      listChats:async(id,...args)=>isTelegram(id||active)?call('/api/telegram/dash/chats'):isStacked(id||active)?call(`/api/stacked/c/${encodeURIComponent(id||active)}/dash/chats`):legacy.listChats(id,...args),
      getSpendMap:async(id,...args)=>isTelegram(id||active)?call('/api/telegram/dash/spend'):isStacked(id||active)?call(`/api/stacked/c/${encodeURIComponent(id||active)}/dash/spend`):legacy.getSpendMap(id,...args),
      getFanSales:async(id,fanId,...args)=>isTelegram(id||active)?call(`/api/telegram/dash/fan-sales/${encodeURIComponent(fanId)}`):isStacked(id||active)?call(`/api/stacked/c/${encodeURIComponent(id||active)}/dash/fan-sales/${encodeURIComponent(fanId)}`):legacy.getFanSales(id,fanId,...args),
      fanListAction:async(id,fanId,listId,op)=>isTelegram(id||active)?{ok:false,error:'Telegram has no fan lists: use her notes and the AI settings instead.'}:isStacked(id||active)?dryRunRefusal(await call(`/api/stacked/c/${encodeURIComponent(id||active)}/lists/${encodeURIComponent(listId)}/members`,'POST',{userIds:[String(fanId)],remove:op!=='add'}).catch(error=>({ok:false,error:error.message}))):legacy.fanListAction(id,fanId,listId,op),
      getAnalyticsDetail:async(period,id,...args)=>{
        const one=pid=>call(`/api/stacked/c/${encodeURIComponent(pid)}/dash/analytics-detail?window=${encodeURIComponent(period??'month')}`);
        if(isStacked(id))return one(id);
        // Telegram: her real recorded sales (server/telegram-analytics.ts), never the built-in sample earnings (owner 2026-10-15).
        if(isTelegram(id))return call(`/api/telegram/dash/analytics-detail?window=${encodeURIComponent(period??'month')}`);
        if(id&&id!=='all'&&!isDemo(id))return legacy.getAnalyticsDetail(period,id,...args);
        // The whole agency = her real pages added up (the sample agency's made-up totals never show).
        const ids=(await stackedAccounts()).map(a=>a.id),parts=(await Promise.all(ids.map(pid=>one(pid).catch(()=>null)))).filter(Boolean);
        return mergeDetail(parts,period);
      },
      getAnalytics:async(period,...args)=>{
        // Real pages only: the sample creators' made-up earnings are left out (the keys stay, at zero).
        const own=await legacy.getAnalytics(period,...args),stacked=await call(`/api/stacked/analytics?period=${encodeURIComponent(period??'month')}`).catch(()=>({perCreator:[]}));
        const combined=Object.fromEntries(Object.keys(own?.combined??{}).map(k=>[k,0]));
        for(const row of stacked.perCreator??[])for(const [key,value] of Object.entries(row.earnings))combined[key]=(combined[key]??0)+value;
        const realOwn=(own?.perCreator??[]).filter(c=>!isDemo(c.id));
        return {...own,combined,perCreator:[...realOwn,...(stacked.perCreator??[]).map(row=>({...row,avatar:photoOf(row.id)??stackedAvatar(row.name)}))]};
      },
      // Employee Management = the real team (server/team.ts); its scopes are what the server enforces (server/scopes.ts).
      listEmployees:()=>call('/api/team'),
      saveEmployee:async t=>{await call('/api/team','POST',{...t,accountIds:t?.accountIds??t?.assignedAccountIds});return {ok:true};},
      deleteEmployee:async id=>{await call(`/api/team/${encodeURIComponent(id)}`,'DELETE');return {ok:true};},
      generateEmployeeInvite:async id=>{try{return await call(`/api/team/${encodeURIComponent(id)}/invite`,'POST',{});}catch(error){return {ok:false,error:error.message};}},
      revokeEmployeeInvite:async id=>{await call(`/api/team/${encodeURIComponent(id)}/invite`,'DELETE');return {ok:true};},
      getEmployeeMetrics:period=>call(`/api/team/metrics?window=${encodeURIComponent(period??'month')}`),
      getShifts:()=>call('/api/team/shifts'),
      setAccount:async id=>{active=typeof id==='string'?id:id?.id||active;tgSeller.vaultPick='auto';notify('holeai:creator',{id:own(active)});setTimeout(paintTgSeller,50);return {ok:true};}
    };
    bridge=new Proxy(legacy,{get:(target,key)=>key in methods?methods[key]:target[key]});
    window.holeaiBridge={api,ready:()=>ready};
  }});
  // Persona → Voice lines: each of her lines can be tagged with the moment it fits. The writer reaches for tagged lines
  // in that moment (after a buy, pouting, saying no…); untagged lines are matched by how heated the chat is.
  // Persona → Voice lines by moment: one card per moment of a chat (the fan's message, then her answers, as many as she
  // likes). It takes the place of the phone list; her lines and their moments are saved from here, and the page's own
  // save never touches them. Her facts sit underneath.
  const voice={id:'',loading:'',moments:null,stages:[],entries:[],facts:{},factsShown:'',painted:'',accountsAt:0,timer:0,stage:0};
  function personaAccount(){
    const handle=document.querySelector('.pz-phone-who span')?.textContent?.trim()??'',name=handle.startsWith('@')?handle.slice(1):'';
    const matches=accountList.filter(a=>a.username===name);
    if(name&&!matches.length&&base&&Date.now()-voice.accountsAt>5000){voice.accountsAt=Date.now();Promise.resolve(base.listAccounts()).then(list=>{accountList=list;paintVoice();}).catch(()=>{});}
    return (matches.find(a=>a.id===active)??matches[0])?.id||active;
  }
  async function loadVoice(id){
    voice.loading=id;
    let config={};
    // The stages carry when each comes in this page's chats (its pacing and aggressiveness), so they load per page.
    try{config=(await api(`/api/creators/${encodeURIComponent(id)}/config`)).config??{};const m=await api(`/api/voice-moments?creatorId=${encodeURIComponent(id)}`);voice.moments=m.moments;voice.guide=m.guide??{};voice.stages=m.stages;voice.pacing=m.pacing;voice.levels=m.levels??[];voice.level=m.level;}catch{/* shown on the next load */}
    if(voice.loading!==id)return;
    const cats=config.voiceCategories??{};
    const levels=config.voiceLevels??{};
    voice.id=id;voice.cardLevel={};voice.entries=(config.voiceExamples??[]).map(text=>({text,moment:cats[String(text).trim()]??'his_day',level:levels[String(text).trim()]}));
    voice.check=config.voiceCheck!==false;voice.candidates=[];voice.learnAt=0;voice.learnScanned=0;
    if(isStacked(id))try{const c=await api(`/api/creators/${encodeURIComponent(id)}/voice-candidates`);if(voice.loading===id){voice.candidates=c.candidates??[];voice.learnAt=c.at??0;voice.learnScanned=c.scanned??0;}}catch{/* none yet */}
    voice.facts={...(config.creatorInfo??{})};voice.more=[...(config.moreFacts??[])];voice.stats=null;voice.factsShown='';voice.painted='';paintVoice();
    if(isStacked(id)&&!voice.learnAt&&!voice.learning)learnFromChats(id);
  }
  const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const grow=area=>{area.style.height='auto';area.style.height=`${Math.min(area.scrollHeight,160)}px`;};
  function setVoiceStatus(text){const node=document.querySelector('.hx-voice-saved');if(node)node.textContent=text;}
  function saveVoice(){
    const id=voice.id,lines=voice.entries.map(e=>({...e,text:e.text.trim()})).filter(e=>e.text);
    const body={voiceExamples:lines.map(e=>e.text),voiceCategories:Object.fromEntries(lines.map(e=>[e.text,e.moment])),voiceLevels:Object.fromEntries(lines.filter(e=>e.level&&voice.moments?.[e.moment]?.pressure).map(e=>[e.text,e.level]))};
    clearTimeout(voice.timer);setVoiceStatus('Saving…');
    voice.timer=setTimeout(()=>api(`/api/creators/${encodeURIComponent(id)}/config`,'PUT',body).then(()=>{setVoiceStatus('Saved');notify('holeai:settings',{id});})
      .catch(error=>{setVoiceStatus('');notify('holeai:error',{error:`Voice lines were not saved: ${error.message}`});}),700);
  }
  function paintCounts(root){
    const counts={};for(const e of voice.entries)if(e.text.trim())counts[e.moment]=(counts[e.moment]??0)+1;
    root.querySelectorAll('[data-count]').forEach(node=>{const n=counts[node.dataset.count]??0;node.textContent=String(n);node.closest('.hx-voice-chip,.hx-voice-card')?.classList.toggle('is-empty',!n);});
    root.querySelectorAll('[data-stage-count]').forEach(node=>{const st=voice.stages[Number(node.dataset.stageCount)],n=(st?.moments??[]).reduce((a,k)=>a+(counts[k]??0),0),empty=(st?.moments??[]).filter(k=>!counts[k]).length;node.textContent=`${n} line${n===1?'':'s'}${empty?` · ${empty} empty`:''}`;node.closest('button')?.classList.toggle('has-gap',!!empty);node.closest('button')?.classList.toggle('is-bare',!n);});
    const missing=Object.keys(voice.moments??{}).filter(k=>!counts[k]);
    const gap=root.querySelector('.hx-voice-gap');
    if(gap)gap.textContent=missing.length?`${missing.length} moment${missing.length===1?' has':'s have'} none of her lines yet: the AI writes ${missing.length===1?'it':'those'} without an example of her.`:'Every moment has her lines.';
  }
  /** Her chat as a timeline from her Funnel pacing: one block per stage, sized by its messages, with her line count. */
  function timeline(){
    const p=voice.pacing??{rapportTurns:4,firstPpvFloor:6,hotTurns:3,nudgeWindow:3,ladder:[12,18,27]};
    const R=p.rapportTurns,F=p.firstPpvFloor,H=p.hotTurns,N=p.nudgeWindow;
    const span={rapport:[Math.max(1,R-1),R>2?`msg 1–${R-1}`:'msg 1'],tease:[Math.max(1,F-R),F-1>R?`msg ${R}–${F-1}`:`msg ${R}`],ppv:[1.4,`msg ${F}`],waiting:[Math.min(Math.max(N,1),5),`up to ${N} msgs`],after:[1.4,'next msg'],heated:[Math.max(H,1.6),`${H} heated → next PPV`]};
    const seg=(st,g)=>{const [grow,range]=span[st.id]??[1,''];return `<button type="button" role="tab" class="hx-tl-seg is-${st.id}${g===voice.stage?' active':''}" style="flex-grow:${grow}" aria-selected="${g===voice.stage}" data-stage="${g}" title="${esc(st.when??'')}"><small>${esc(range)}</small><b>${esc(st.label)}</b><i>${st.moments.map(k=>esc(voice.moments?.[k]?.label??k)).join(' · ')}</i><em data-stage-count="${g}"></em></button>`;};
    const flow=voice.stages.map((st,g)=>[st,g]).filter(([st])=>st.id!=='anytime'),any=voice.stages.findIndex(st=>st.id==='anytime');
    return `<p class="hx-tl-intro">Her chats move through these stages, as set in <b>Funnel pacing</b>. Fill each one with how she answers there: when a chat reaches that point, the AI uses your lines for it.</p>
      <div class="hx-tl" role="tablist" aria-label="Her chat, stage by stage">${flow.map(([st,g])=>seg(st,g)).join('')}</div>
      ${any>=0?`<div class="hx-tl-any"><span>Anytime</span><button type="button" role="tab" class="hx-tl-seg is-anytime${any===voice.stage?' active':''}" aria-selected="${any===voice.stage}" data-stage="${any}"><b>${voice.stages[any].moments.map(k=>esc(voice.moments?.[k]?.label??k)).join(' · ')}</b><em data-stage-count="${any}"></em></button></div>`:''}`;
  }
  function renderVoice(root){
    const M=voice.moments??{};
    // Selling moments are written per Aggressiveness level (the dashboard's Relaxed · Balanced · Assertive · Max): a switch on the
    // card picks the level being written; lines without a level fit any level.
    const shown=k=>voice.cardLevel?.[k]??voice.level??'balanced';
    const levelLabel=id=>(voice.levels.find(l=>l.id===id)?.label)??id;
    const levels=k=>`<div class="hx-voice-levels" role="group" aria-label="Aggressiveness level">${voice.levels.map(l=>`<button type="button" data-card-level="${k}" data-level="${l.id}" aria-pressed="${shown(k)===l.id}" class="${shown(k)===l.id?'on':''}">${esc(l.label)}${l.id===voice.level?'<i title="This page\'s Aggressiveness">●</i>':''}<b>${voice.entries.filter(e=>e.moment===k&&e.level===l.id&&e.text.trim()).length||''}</b></button>`).join('')}</div>
      <p class="hx-voice-lean">This page is at ${esc(levelLabel(voice.level))} (${Number(voice.pacing?.aggro??1).toFixed(2)}×). A fan list with its own Aggressiveness gets its level's lines.</p>`;
    const line=i=>{const e=voice.entries[i],any=M[e?.moment]?.pressure&&!e?.level;return `<div class="hx-voice-line${any?' any-level':''}"><textarea rows="1" maxlength="2000" data-line="${i}" aria-label="Her answer"></textarea><button type="button" class="hx-voice-x" data-remove="${i}" aria-label="Remove this answer">×</button>${any?'<small>any level</small>':''}</div>`;};
    const visible=(e,k)=>e.moment===k&&(!M[k]?.pressure||!e.level||e.level===shown(k));
    const suggestions=k=>{const list=(voice.candidates??[]).map((c,i)=>({c,i})).filter(x=>x.c.moment===k);if(!list.length)return '';
      return `<div class="hx-sugg" aria-label="Suggested from her chats"><small>From her chats</small>${list.map(({c,i})=>`<div class="hx-sugg-line"><span><b>${esc(c.text)}</b>${c.fan?`<i>he said: ${esc(c.fan)}</i>`:''}</span><button type="button" data-sugg-add="${i}">Add</button><button type="button" class="ghost" data-sugg-skip="${i}" aria-label="Skip this suggestion">Skip</button></div>`).join('')}</div>`;};
    root.innerHTML=`<div class="hx-moments-head"><b>Voice lines</b><span>Your AI already knows how to chat and sell. Voice lines make it sound like her, and not like anyone else: under each moment, write 3–5 replies exactly the way she would text them. The AI takes her wording and attitude from them and never sends one word for word. No names in lines (he is "babe", not "Dan"). Facts about her go in Her facts below.</span></div>
      <div class="hx-voice-cover">${voice.stages.flatMap(st=>st.moments).map(k=>`<button type="button" class="hx-voice-chip" data-jump="${k}">${esc(M[k]?.label??k)}<b data-count="${k}">0</b></button>`).join('')}</div>
      ${isStacked(voice.id)?`<div class="hx-learn"><button type="button" data-learn ${voice.learning?'disabled':''}>${voice.learning?'Reading her chats…':voice.learnAt?'Read her chats again':'Learn from her chats'}</button>${!voice.learning&&voice.candidates?.length>1?`<button type="button" data-learn-all>Add all ${voice.candidates.length}</button>`:''}<span>${voice.learning?'Picking her best replies from her latest 30 chats.':voice.learnAt?`${voice.candidates.length} suggestion${voice.candidates.length===1?'':'s'} waiting (from ${voice.learnScanned} chats). Add the ones that sound like her; nothing is added until you do.`:'Finds her best replies in her latest chats (short, her style, and he kept talking) and sorts them into moments for you to add.'}</span></div>`:''}
      <div class="hx-voice-check"><button type="button" class="toggle${voice.check===false?'':' on'}" data-voice-check aria-pressed="${voice.check!==false}" aria-label="Voice check"><span class="knob"></span></button><span><b>Voice check</b> A second, cheaper model checks each reply sounds like these lines; a miss is rewritten once (about 10% more model cost).</span></div>
      <p class="hx-voice-gap"></p><small class="hx-voice-saved" aria-live="polite"></small>
      ${timeline()}
      ${voice.stages.filter((_,g)=>g===voice.stage).map(st=>`<p class="hx-funnel-when"><b>${esc(st.label)}</b> · ${esc(st.when??'')}</p><div class="hx-voice-strip" role="tabpanel">${st.moments.map(k=>`<div class="hx-voice-card" data-moment="${k}" id="hx-voice-${k}">
        <div class="hx-voice-card-head"><b>${esc(M[k]?.label??k)}</b><span>${esc(M[k]?.hint??'')}</span><em data-count="${k}">0</em></div>${M[k]?.pressure?levels(k):''}
        ${(M[k]?.fan??[]).length?`<div class="hx-voice-fan" aria-label="The fan says">${M[k].fan.map(f=>`<span>${esc(f)}</span>`).join('')}</div>`:'<p class="hx-voice-starts">She starts this one: her own questions to him.</p>'}
        ${voice.guide?.[k]?`<div class="hx-voice-guide"><p><b>What to write</b> ${esc(voice.guide[k].write)}</p><div class="hx-voice-eg" aria-label="Examples"><small>e.g.</small>${voice.guide[k].examples.map(x=>`<span>${esc(x)}</span>`).join('')}</div></div>`:''}
        <div class="hx-voice-lines">${voice.entries.map((e,i)=>visible(e,k)?line(i):'').join('')}</div>${suggestions(k)}
        <button type="button" class="hx-voice-add" data-add="${k}">+ Add her answer${M[k]?.pressure?` (${esc(levelLabel(shown(k)))})`:''}</button></div>`).join('')}</div>`).join('')}`;
    root.querySelectorAll('textarea[data-line]').forEach(area=>{area.value=voice.entries[Number(area.dataset.line)]?.text??'';grow(area);});
    paintCounts(root);
  }
  function paintVoice(){
    const phone=document.querySelector('section.pz-phone');if(!phone||!bootstrapped)return;
    const id=personaAccount();if(!id)return;
    if(id!==voice.id){if(id!==voice.loading)void loadVoice(id);return;}
    // The phone list gives way to the editor, which sits right under "Who she is" (full width, moments side by side).
    const wrap=phone.closest('.pz-phone-wrap')??phone.parentElement,who=document.querySelector('.pz-who');if(!wrap||!who)return;
    if(wrap.style.display!=='none')wrap.style.display='none';
    let root=document.querySelector('.hx-voice');
    if(!root){root=document.createElement('section');root.className='hx-voice aics-card';root.setAttribute('aria-label','Voice lines by moment');voice.painted='';}
    if(root.previousElementSibling!==who)who.after(root);
    if(voice.painted!==voice.id&&voice.moments){voice.painted=voice.id;renderVoice(root);}
    paintFacts(root);paintChats();paintLife();paintTexting();paintVoiceCount();
  }
  // The page's header and checklist count her lines from its own (stale) copy; the editor's count is the real one. Text
  // nodes are updated in place, so the page's own later renders still land.
  function paintVoiceCount(){
    const n=voice.entries.filter(e=>String(e.text).trim()).length,set=(node,text)=>{if(node&&node.nodeValue!==text)node.nodeValue=text;};
    for(const fact of document.querySelectorAll('.aics-hero-fact')){const label=fact.lastChild;if(label?.nodeType!==3||!/^voice lines?$/i.test(label.nodeValue))continue;set(fact.querySelector('b')?.firstChild,String(n));set(label,n===1?'voice line':'voice lines');}
    for(const item of document.querySelectorAll('.pz-item-text')){if(item.querySelector('b')?.textContent!=='Voice lines')continue;const text=item.querySelector('span')?.firstChild,m=/^\d+ of (\d+)$/.exec(text?.nodeValue??'');if(m)set(text,`${n} of ${m[1]}`);}
  }
  // Selling → Negotiation (server/rules.ts negotiationOf): while a PPV waits and he pushes back on the price, she asks his
  // number or gives one deal, never under her lowest price; when he lets one go, a milder, cheaper version. Saved on its own,
  // like the voice line tags, so the page's own save never overwrites it.
  const setText=(node,text)=>{if(node)node.textContent=text;};
  const NEG_DEFAULTS={enabled:true,maxDiscountPct:40,floorUsd:8,downsell:true,forBuyers:true};
  const neg={id:'',loading:'',value:null,timer:0};
  async function loadNeg(id){
    neg.loading=id;let value={};
    let anchor=true;
    try{const config=(await api('/api/creators/'+encodeURIComponent(id)+'/config')).config??{};value=config.negotiation??{};anchor=config.spendAnchor!==false;neg.aggro=config.aggroMult;}catch{/* shown on the next paint */}
    if(neg.loading!==id)return;neg.id=id;neg.value={...NEG_DEFAULTS,...value};neg.anchor=anchor;paintNeg();
  }
  const negLowest=(list,v)=>Math.min(list,Math.max(Math.max(5,v.floorUsd),Math.ceil(list*(1-v.maxDiscountPct/100))));
  // hole.fm's cards in the dashboard's own style (owner 2026-10-12: "some sections feel vibecoded"): every setting is a tile
  // with an icon, like Content & limits, in the section's colour; line icons on a 24px grid at the dashboard's stroke weight.
  const ICONS={tag:'<path d="M12 2H2v10l9.3 9.3a1 1 0 0 0 1.4 0l8.6-8.6a1 1 0 0 0 0-1.4z"/><circle cx="7" cy="7" r="1.5"/>',percent:'<path d="M19 5 5 19"/><circle cx="6.5" cy="6.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/>',
    floor:'<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',users:'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.9"/><path d="M16 3.1a4 4 0 0 1 0 7.8"/>',
    down:'<circle cx="12" cy="12" r="10"/><path d="m8 12 4 4 4-4"/><path d="M12 8v8"/>',up:'<path d="M22 7 13.5 15.5l-5-5L2 17"/><path d="M16 7h6v6"/>',crown:'<path d="M2 18h20l-2-10-5 4-3-7-3 7-5-4z"/>',
    zap:'<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',clock:'<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',chat:'<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    user:'<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',hourglass:'<path d="M5 22h14M5 2h14"/><path d="M17 22v-4.2a2 2 0 0 0-.6-1.4L12 12l-4.4 4.4a2 2 0 0 0-.6 1.4V22"/><path d="M7 2v4.2a2 2 0 0 0 .6 1.4L12 12l4.4-4.4a2 2 0 0 0 .6-1.4V2"/>',
    heart:'<path d="M19 14c1.5-1.5 3-3.2 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.8 0-3 .5-4.5 2-1.5-1.5-2.7-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4 3 5.5l7 7z"/>',
    pause:'<circle cx="12" cy="12" r="10"/><path d="M10 15V9M14 15V9"/>',swap:'<path d="M16 3h5v5"/><path d="M21 3 14 10"/><path d="M8 21H3v-5"/><path d="M3 21l7-7"/>'};
  const icon=name=>'<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(ICONS[name]??ICONS.tag)+'</svg>';
  const cardHead=(ic,id,title,sub,right)=>'<header class="sl-head hx-head"><span class="hx-head-icon">'+icon(ic)+'</span><div><h3 class="aics-card-title" id="'+id+'">'+title+'</h3><p class="sl-sub">'+sub+'</p></div>'+(right??'')+'</header>';
  // Her holds before "just for u", by Aggressiveness (server/rules.ts holdsFor) and a clean deal price (dealPrice), for the example.
  const negHolds=aggro=>{const a=Number(aggro??1);return a<1.25?1:a<1.75?2:3;};
  const negClean=(target,low,current)=>Math.max(low,Math.min(target>=20?Math.round(target/5)*5:Math.round(target),current-(current>20?5:1)));
  function negFlow(v){
    if(!v.enabled)return '<p class="hx-flow-off">Off: she never drops a price. A fan who pushes back gets a playful no.</p>';
    const list=25,low=negLowest(list,v),half=negClean((list+low)/2,low,list),offer=15,mid=negClean((list+offer)/2,low,list),fin=Math.max(low,offer);
    const step=(k,t,s,cls)=>'<div class="hx-flow-step'+(cls?' '+cls:'')+'"><small>'+k+'</small><b>'+t+'</b><span>'+s+'</span></div>',arrow='<span class="hx-flow-arrow" aria-hidden="true">→</span>';
    return '<div class="hx-flow" role="group" aria-label="Example on a $25 PPV">'
      +'<div class="hx-flow-row"><span class="hx-flow-who">He says “so expensive”</span>'+step('Holds','×'+negHolds(neg.aggro),'same price')+arrow+step('Just for u','$'+half,'sent again','is-mid')+arrow+step('Final','$'+low,'never lower','is-final')+'</div>'
      +'<div class="hx-flow-row"><span class="hx-flow-who">He says “can u do $'+offer+'?”</span>'+step('Middle','$'+mid,'right away','is-mid')+arrow+step('Final','$'+fin,'his number','is-final')+'</div>'
      +'<p class="hx-flow-note">Example on a $25 PPV. “Im broke” is never haggling: no new price, she keeps it light.</p></div>';
  }
  const negToggle=(key,label)=>'<button type="button" class="toggle'+(neg.value[key]?' on':'')+'" data-neg="'+key+'" aria-pressed="'+!!neg.value[key]+'" aria-label="'+label+'"><span class="knob"></span></button>';
  // A setting as a tile: icon, name, one line, its control. Lit when its switch is on (or it holds a value).
  const negRow=(label,hint,ctl,sub,ic)=>'<div class="hx-tile'+(sub==='wide'?' is-wide':sub?' is-sub':'')+(/class="toggle on"/.test(ctl)||!/class="toggle/.test(ctl)?' is-on':'')+'"><span class="hx-tile-icon">'+icon(ic)+'</span><div class="hx-tile-text"><b>'+label+'</b><span>'+hint+'</span></div><div class="hx-tile-ctl">'+ctl+'</div></div>';
  function fillNeg(card){
    const v=neg.value,on=v.enabled;
    card.dataset.for=neg.id;
    card.innerHTML=cardHead('tag','hx-neg-title','Negotiation','When a fan pushes back on a PPV price. She holds it playfully first, then gives in just for him, never under her lowest.',negToggle('enabled','Negotiate prices'))
      +'<div class="hx-flow-wrap">'+negFlow(v)+'</div>'
      +'<div class="hx-neg-rows">'
      +(on?negRow('Biggest discount','Her final price is at most this far off.','<span class="hx-neg-num"><input class="aic-input" type="number" min="0" max="60" step="5" data-neg-num="maxDiscountPct" value="'+v.maxDiscountPct+'" aria-label="Biggest discount, percent"><i>%</i></span>',false,'percent')
        +negRow('Lowest price','Never under this, whatever the discount.','<span class="hx-neg-num"><i>$</i><input class="aic-input" type="number" min="5" max="500" step="1" data-neg-num="floorUsd" value="'+v.floorUsd+'" aria-label="Lowest price, dollars"></span>',false,'floor')
        +negRow('Deals for buyers','Off: fans who already bought pay full price.',negToggle('forBuyers','Deals for buyers'),false,'users')
        +negRow('Cheaper version','A milder item at her lowest, once, when he lets one go without haggling.',negToggle('downsell','Cheaper version'),false,'down'):'')
      +negRow('Big spenders start higher','His PPV ladder starts near a tenth of what he spent on her page.','<button type="button" class="toggle'+(neg.anchor?' on':'')+'" data-anchor aria-pressed="'+!!neg.anchor+'" aria-label="Big spenders start higher"><span class="knob"></span></button>',false,'up')
      +'</div><small class="hx-facts-saved hx-neg-saved" aria-live="polite"></small>';
  }
  function saveNeg(card){
    const id=neg.id,value={...neg.value};
    clearTimeout(neg.timer);setText(card.querySelector('.hx-neg-saved'),'Saving…');
    neg.timer=setTimeout(()=>api('/api/creators/'+encodeURIComponent(id)+'/config','PUT',{negotiation:value}).then(()=>{setText(card.querySelector('.hx-neg-saved'),'Saved');notify('holeai:settings',{id});}).catch(error=>{setText(card.querySelector('.hx-neg-saved'),'');notify('holeai:error',{error:'Negotiation was not saved: '+error.message});}),500);
  }
  function paintNeg(){
    if(!bootstrapped||!active)return;
    // The Selling page's cards (Sales pressure, Where fans go); Negotiation goes last.
    const cards=document.querySelector('.aics-selling .sl');if(!cards)return;
    if(active!==neg.id){if(active!==neg.loading)void loadNeg(active);return;}
    let card=cards.querySelector(':scope > .hx-neg');
    if(!card){
      card=document.createElement('section');card.className='aics-card sl-card hx-neg';card.setAttribute('aria-labelledby','hx-neg-title');
      card.addEventListener('click',event=>{
        const a=event.target.closest?.('[data-anchor]');
        if(a){const id=neg.id;neg.anchor=!neg.anchor;fillNeg(card);setText(card.querySelector('.hx-neg-saved'),'Saving…');
          api('/api/creators/'+encodeURIComponent(id)+'/config','PUT',{spendAnchor:neg.anchor}).then(()=>{setText(card.querySelector('.hx-neg-saved'),'Saved');notify('holeai:settings',{id});}).catch(error=>{setText(card.querySelector('.hx-neg-saved'),'');notify('holeai:error',{error:'Big spenders setting was not saved: '+error.message});});return;}
        const t=event.target.closest?.('[data-neg]');if(!t||!neg.value)return;
        neg.value[t.dataset.neg]=!neg.value[t.dataset.neg];fillNeg(card);saveNeg(card);
      });
      card.addEventListener('change',event=>{
        const input=event.target.closest?.('input[data-neg-num]');if(!input||!neg.value)return;
        const key=input.dataset.negNum,[lo,hi]=key==='floorUsd'?[5,500]:[0,60],n=Math.round(Number(input.value));
        neg.value[key]=Number.isFinite(n)?Math.min(hi,Math.max(lo,n)):NEG_DEFAULTS[key];input.value=neg.value[key];
        const flow=card.querySelector('.hx-flow-wrap');if(flow)flow.innerHTML=negFlow(neg.value);saveNeg(card);
      });
    }
    // Negotiation goes after the page's own cards; only hole.fm's cards follow it (Not buying, Whales, Your real chats), so the
    // cards never re-order one another.
    let tailOnly=true;for(let n=card.nextElementSibling;n;n=n.nextElementSibling)if(!['hx-nb','hx-whale','hx-real'].some(c=>n.classList.contains(c))){tailOnly=false;break;}
    if(!card.parentElement||!tailOnly)cards.append(card);
    if(card.dataset.for!==neg.id)fillNeg(card);
  }
  // Selling → Not buying (server/director.ts salesTries, owner 2026-10-11): after he lets a PPV go she chats a bit and tries again,
  // up to a number of tries by who he is; past them she chats a few more messages, wraps up and stays quiet for the session.
  // Saved on its own, after the Negotiation card.
  const NB_TIERS=[['whale','Whales'],['regular','Past buyers'],['new','New subs'],['timewaster','Time wasters']];
  const NB_DEFAULTS={tries:{whale:3,regular:2,new:1,timewaster:0},freeChat:{whale:8,regular:5,new:3,timewaster:2},gfeFreeChat:20};
  const nb={id:'',loading:'',value:null,timer:0};
  async function loadNb(id){
    nb.loading=id;let value={};
    try{value=(await api('/api/creators/'+encodeURIComponent(id)+'/config')).config?.notBuying??{};}catch{/* shown on the next paint */}
    if(nb.loading!==id)return;nb.id=id;
    nb.value={tries:{...NB_DEFAULTS.tries,...value.tries},freeChat:{...NB_DEFAULTS.freeChat,...value.freeChat},gfeFreeChat:value.gfeFreeChat??NB_DEFAULTS.gfeFreeChat};paintNb();
  }
  const nbNum=(group,key,value,max,label)=>'<input class="aic-input hx-nb-num" type="number" min="0" max="'+max+'" step="1" data-nb="'+group+'" data-nb-key="'+key+'" value="'+value+'" aria-label="'+label+'">';
  function fillNb(card){
    const v=nb.value;card.dataset.for=nb.id;
    const NB_ICON={whale:'crown',regular:'users',new:'user',timewaster:'hourglass'};
    const tile=(ic,label,tries,chat)=>'<div class="hx-tile is-on hx-nb-tile"><span class="hx-tile-icon">'+icon(ic)+'</span><div class="hx-tile-text"><b>'+label+'</b><span class="hx-nb-pair"><label>'+tries+'</label><label>then '+chat+' msgs</label></span></div></div>';
    card.innerHTML=cardHead('pause','hx-nb-title','Not buying','After he lets a PPV go she chats a bit and tries again. Past his tries she chats a few more messages, wraps up warmly and goes quiet for the session.')
      +'<div class="hx-neg-rows hx-nb-tiles">'
      +NB_TIERS.map(([k,l])=>tile(NB_ICON[k],l,nbNum('tries',k,v.tries[k],10,l+': more tries')+' more tries',nbNum('freeChat',k,v.freeChat[k],60,l+': messages after the last try'))).join('')
      +tile('heart','GFE fans','same tries',nbNum('gfe','gfeFreeChat',v.gfeFreeChat,60,'GFE fans: messages after the last try'))
      +'</div><p class="hx-neg-example">From 2.00× Aggressiveness everyone gets one more try. A whale with 2 sessions in a row without buying goes to a chatter; a time waster with 3 gets mass messages only.</p><small class="hx-facts-saved hx-nb-saved" aria-live="polite"></small>';
  }
  function saveNb(card){
    const id=nb.id,value=JSON.parse(JSON.stringify(nb.value));
    clearTimeout(nb.timer);setText(card.querySelector('.hx-nb-saved'),'Saving…');
    nb.timer=setTimeout(()=>api('/api/creators/'+encodeURIComponent(id)+'/config','PUT',{notBuying:value}).then(()=>{setText(card.querySelector('.hx-nb-saved'),'Saved');notify('holeai:settings',{id});}).catch(error=>{setText(card.querySelector('.hx-nb-saved'),'');notify('holeai:error',{error:'Not buying was not saved: '+error.message});}),500);
  }
  function paintNb(){
    if(!bootstrapped||!active)return;
    const cards=document.querySelector('.aics-selling .sl');if(!cards)return;
    if(active!==nb.id){if(active!==nb.loading)void loadNb(active);return;}
    let card=cards.querySelector(':scope > .hx-nb');
    if(!card){
      card=document.createElement('section');card.className='aics-card sl-card hx-nb';card.setAttribute('aria-labelledby','hx-nb-title');
      card.addEventListener('change',event=>{
        const input=event.target.closest?.('input[data-nb]');if(!input||!nb.value)return;
        const max=Number(input.max),n=Math.round(Number(input.value)),v=Number.isFinite(n)?Math.min(max,Math.max(0,n)):0;input.value=v;
        if(input.dataset.nb==='gfe')nb.value.gfeFreeChat=v;else nb.value[input.dataset.nb][input.dataset.nbKey]=v;
        saveNb(card);
      });
    }
    // Right after the Negotiation card.
    const negCard=cards.querySelector(':scope > .hx-neg');
    if(negCard&&negCard.nextElementSibling!==card)negCard.after(card);else if(!negCard&&card.parentElement!==cards)cards.append(card);
    if(card.dataset.for!==nb.id)fillNb(card);
  }
  // Selling → Whales and hand-off (server/director.ts whalesOf): who counts as a whale (spent over the threshold, or spends
  // fast at full price without haggling) and when he goes to a chatter. Saved on its own, after the Negotiation card.
  const WHALE_DEFAULTS={spendUsd:200,fast:true,fastBuys:2,fastHours:24,fastMinutes:15,handoffUsd:null,handoffFast:false,chatterHours:null};
  const whale={id:'',loading:'',value:null,chatters:true,timer:0};
  async function loadWhale(id){
    whale.loading=id;let value={},chatters=true;
    try{const config=(await api('/api/creators/'+encodeURIComponent(id)+'/config')).config??{};value=config.whales??{};chatters=config.humanChatters!==false;}catch{/* shown on the next paint */}
    if(whale.loading!==id)return;whale.id=id;whale.value={...WHALE_DEFAULTS,...value};whale.chatters=chatters;paintWhale();
  }
  const hourText=h=>{const n=Number(h);return ((Math.floor(n)+11)%12+1)+(n%24<12?'am':'pm');};
  function whaleExample(v){
    const fast=v.fast?', or bought '+v.fastBuys+' PPVs at full price within '+v.fastHours+'h, opening each within '+v.fastMinutes+' min and never haggling (a likely whale)':'';
    const hand=v.handoffUsd?' At $'+v.handoffUsd+' spent'+(v.handoffFast?' (or as soon as he is a likely whale)':'')+' he goes to a chatter'+(v.chatterHours?', between '+hourText(v.chatterHours.start)+' and '+hourText(v.chatterHours.end)+'; outside those hours the AI keeps him and the team is told once.':'.'):v.handoffFast?' A likely whale goes to a chatter.':' The AI keeps every fan; set a hand-off amount to bring in a chatter.';
    return 'Whale: spent over $'+v.spendUsd+fast+'. Whales start the PPV ladder higher and go in the Whales list.'+hand;
  }
  const whaleNum=(key,label,min,max,step,prefix,suffix,value)=>'<span class="hx-neg-num">'+(prefix?'<i>'+prefix+'</i>':'')+'<input class="aic-input" type="number" min="'+min+'" max="'+max+'" step="'+step+'" data-whale-num="'+key+'" value="'+(value??'')+'" placeholder="'+(key==='handoffUsd'?'never':'')+'" aria-label="'+label+'">'+(suffix?'<i>'+suffix+'</i>':'')+'</span>';
  const whaleToggle=(key,label)=>'<button type="button" class="toggle'+(whale.value[key]?' on':'')+'" data-whale="'+key+'" aria-pressed="'+!!whale.value[key]+'" aria-label="'+label+'"><span class="knob"></span></button>';
  function fillWhale(card){
    const v=whale.value,h=v.chatterHours;
    card.dataset.for=whale.id;
    card.innerHTML=cardHead('crown','hx-whale-title','Whales and hand-off','Who counts as a whale, and when a fan goes from the AI to one of your chatters.')
      +'<div class="hx-neg-rows">'
      +negRow('Whale threshold','Spent more than this on her page.',whaleNum('spendUsd','Whale threshold, dollars',20,100000,10,'$','',v.spendUsd),false,'crown')
      +negRow('Fast spenders are whales too','Quick buys at full price, never haggles.',whaleToggle('fast','Fast spenders are whales too'),false,'zap')
      +(v.fast?negRow('PPVs bought','At full price.',whaleNum('fastBuys','PPVs bought',2,10,1,'','',v.fastBuys),true,'tag')
        +negRow('Within','All of them within these hours.',whaleNum('fastHours','Within hours',1,168,1,'','h',v.fastHours),true,'clock')
        +negRow('Each opened within','From sent to opened.',whaleNum('fastMinutes','Opened within minutes',1,240,1,'','min',v.fastMinutes),true,'clock'):'')
      +negRow('Hand off to a chatter at','A chatter takes over with a short briefing. Empty: the AI keeps every fan.'+(whale.chatters?'':' Needs Human chatters on.'),whaleNum('handoffUsd','Hand-off amount, dollars',0,100000,10,'$','',v.handoffUsd??''),false,'swap')
      +negRow('Hand off likely whales too','A fast spender goes to a chatter at once.',whaleToggle('handoffFast','Hand off likely whales too'),false,'zap')
      +negRow('Chatter hours','Outside them the AI keeps him and the team is told once. Empty: always.','<span class="hx-neg-num"><input class="aic-input" type="number" min="0" max="23" step="1" data-whale-hour="start" value="'+(h?h.start:'')+'" aria-label="Chatters start, hour 0 to 23"><i>to</i><input class="aic-input" type="number" min="0" max="23" step="1" data-whale-hour="end" value="'+(h?h.end:'')+'" aria-label="Chatters stop, hour 0 to 23"><i>UTC</i><input class="aic-input" type="number" min="-12" max="14" step="1" data-whale-hour="tzOffset" value="'+(h?h.tzOffset??0:'')+'" aria-label="Time zone, hours from UTC"></span>','wide','clock')
      +'</div><p class="hx-neg-example hx-whale-example">'+whaleExample(v)+'</p><small class="hx-facts-saved hx-whale-saved" aria-live="polite"></small>';
  }
  function saveWhale(card){
    const id=whale.id,value={...whale.value};
    clearTimeout(whale.timer);setText(card.querySelector('.hx-whale-saved'),'Saving…');
    whale.timer=setTimeout(()=>api('/api/creators/'+encodeURIComponent(id)+'/config','PUT',{whales:value}).then(()=>{setText(card.querySelector('.hx-whale-saved'),'Saved');notify('holeai:settings',{id});}).catch(error=>{setText(card.querySelector('.hx-whale-saved'),'');notify('holeai:error',{error:'Whales and hand-off was not saved: '+error.message});}),500);
  }
  // Selling → What Sales pressure changes (owner 2026-10-12: "what does aggressiveness affect again, explain that in selling"), right
  // under the dial: each effect at every level, hers lit. Numbers come from the server's own selling rules (/aggro-effects); they
  // follow her saved level (the dial's Save refreshes them).
  const aggro={id:'',loading:'',value:null,at:0};
  async function loadAggro(id){
    aggro.loading=id;let value=null;
    try{value=await api('/api/creators/'+encodeURIComponent(id)+'/aggro-effects');}catch{/* shown on the next paint */}
    if(aggro.loading!==id)return;aggro.id=id;aggro.value=value;aggro.at=Date.now();
    const card=document.querySelector('.aics-selling .sl > .hx-aggro');if(card)fillAggro(card);else paintAggro();
  }
  const AGGRO_ROWS=[['Pushes toward the sale','push',v=>v+'% of msgs','zap'],['Nudges a waiting PPV for','nudges',v=>v+' msgs','chat'],['First PPV, calm fan, by msg','firstCalm',v=>'#'+v,'tag'],
    ['Next PPV, calm buyer, after','nextCalm',v=>v+' msgs','clock'],['His flirts before the first PPV','flirts',v=>String(v),'heart'],['Facts before she flirts','facts',v=>String(v),'user'],
    ['Holds before "just for u"','holds',v=>'×'+v,'floor'],['Eager fan\'s next PPV after','eager',v=>v+' heated','up'],['Extra try after a let-go','extraTry',v=>v?'+1':'–','swap']];
  const LEVEL_NAME={relaxed:'Relaxed',balanced:'Balanced',assertive:'Assertive',max:'Max'};
  function fillAggro(card){
    const v=aggro.value;card.dataset.for=aggro.id;
    if(!v){card.innerHTML=cardHead('zap','hx-aggro-title','What Sales pressure changes','Loading…');return;}
    const mine=v.current.level;
    card.innerHTML=cardHead('zap','hx-aggro-title','What Sales pressure changes','Your Funnel pacing numbers never move. The dial sets how hard she sells inside them. She is at '+v.current.aggro.toFixed(2)+'× ('+LEVEL_NAME[mine]+').')
      +'<div class="hx-aggro" role="table" aria-label="Sales pressure effects by level">'
      +'<div class="hx-aggro-row hx-aggro-headrow" role="row"><span role="columnheader"></span>'+v.levels.map(l=>'<span role="columnheader" class="'+(l.level===mine?'is-mine':'')+'">'+LEVEL_NAME[l.level]+'<small>'+l.aggro.toFixed(1)+'×</small></span>').join('')+'</div>'
      +AGGRO_ROWS.map(([label,key,fmt,ic])=>'<div class="hx-aggro-row" role="row"><span role="rowheader"><i class="hx-aggro-ic">'+icon(ic)+'</i>'+label+'</span>'+v.levels.map(l=>'<span role="cell" class="'+(l.level===mine?'is-mine':'')+'">'+escHtml(fmt(l[key]))+'</span>').join('')+'</div>').join('')
      +'</div><p class="hx-neg-example">With her pacing: first PPV at message '+v.pacing.firstPpvFloor+' at the earliest for a fan who warms up; a calm fan waits longer, as above.</p>';
  }
  function paintAggro(){
    if(!bootstrapped||!active)return;
    const cards=document.querySelector('.aics-selling .sl'),press=cards?.querySelector(':scope > .sl-press');if(!cards||!press)return;
    if(active!==aggro.id||Date.now()-aggro.at>60_000){if(active!==aggro.loading||Date.now()-aggro.at>60_000){aggro.loading=active;aggro.at=Date.now();void loadAggro(active);}if(active!==aggro.id)return;}
    // Shown only once its numbers have loaded (an older server has no /aggro-effects yet).
    if(!aggro.value){cards.querySelector(':scope > .hx-aggro')?.remove();return;}
    let card=cards.querySelector(':scope > .hx-aggro');
    if(!card){card=document.createElement('section');card.className='aics-card sl-card hx-aggro-card';card.classList.add('hx-aggro');card.setAttribute('aria-labelledby','hx-aggro-title');}
    if(press.nextElementSibling!==card)press.after(card);
    if(card.dataset.for!==aggro.id)fillAggro(card);
  }
  // The dial's own Save: her new level shows up here.
  document.addEventListener('click',event=>{const b=event.target.closest?.('button');if(b&&/^Save changes$/.test(b.textContent.trim())&&document.querySelector('.aics-selling'))setTimeout(()=>{if(active)void loadAggro(active);},1200);},true);
  // Script Center media (owner 2026-10-12: "click over and it pops up, auto describe or adjust the context"): a small "i" on each
  // vault item opens what the AI knows about it (src/asset-details.tsx, opened by the parent page). The cells carry only the
  // thumbnail, so the item is found from the vault pages the editor loaded through getVault.
  const vaultIds=new Map(),vaultMeta=new Map();
  let tgVaultCacheAt=0,tgVaultCacheLoading=false;
  function keyThumb(u){if(!u)return '';try{return new URL(u,location.origin).pathname;}catch{return String(u).split('?')[0];}}
  function indexVaultItem(it){
    if(!it?.id)return;
    const thumb=it.thumb||'',videoUrl=it.videoUrl||(it.type==='video'&&it.full&&it.full!==thumb?it.full:undefined);
    const meta={id:it.id,thumb,type:it.type==='video'?'video':'photo',videoUrl,full:videoUrl||it.full||thumb,title:it.title||it.name||'',description:it.description||''};
    if(thumb){vaultIds.set(thumb,it.id);vaultMeta.set(thumb,meta);const kp=keyThumb(thumb);if(kp)vaultMeta.set(kp,meta);}
    vaultMeta.set(it.id,meta);
  }
  function lookupMeta(src){if(!src)return undefined;return vaultMeta.get(src)||vaultMeta.get(keyThumb(src));}
  function rememberVault(page){for(const it of page?.items??[])indexVaultItem(it);return page;}
  async function warmTgVaultMeta(){
    if(tgVaultCacheLoading||Date.now()-tgVaultCacheAt<60_000)return;
    tgVaultCacheLoading=true;
    try{const list=await api('/api/telegram/chats/vault-full');for(const it of list??[])indexVaultItem(it);tgVaultCacheAt=Date.now();paintAssetInfo();}
    catch{}finally{tgVaultCacheLoading=false;}
  }
  function openMediaPreview(meta){
    if(!meta)return;
    let dlg=document.getElementById('hx-vid-preview');
    if(!dlg){
      dlg=document.createElement('dialog');dlg.id='hx-vid-preview';
      dlg.style.cssText='padding:0;border:0;border-radius:14px;background:#111318;color:#f8fafc;max-width:min(460px,92vw);max-height:92vh;overflow:hidden;box-shadow:0 24px 60px rgba(0,0,0,.6);';
      dlg.addEventListener('click',e=>{if(e.target===dlg)closeMediaPreview();});
      dlg.addEventListener('cancel',e=>{e.preventDefault();closeMediaPreview();});
      document.body.append(dlg);
    }
    const closeMediaPreview=()=>{const v=dlg.querySelector('video');if(v){try{v.pause();v.removeAttribute('src');v.load();}catch{}}try{dlg.close();}catch{}};
    const isVid=meta.type==='video'&&!!(meta.videoUrl||meta.full);
    const src=isVid?(meta.videoUrl||meta.full):(meta.full||meta.thumb);
    dlg.innerHTML=
      `<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 14px;border-bottom:1px solid rgba(255,255,255,.12);">`+
        `<span style="font:600 13px/1.3 system-ui,sans-serif;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(meta.title||(isVid?'Video preview':'Photo preview'))}</span>`+
        `<button type="button" data-hx-close style="border:0;background:rgba(255,255,255,.12);color:#fff;width:28px;height:28px;border-radius:999px;font:700 16px/1 system-ui,sans-serif;cursor:pointer;flex-shrink:0;">×</button>`+
      `</div>`+
      `<div style="padding:12px;display:flex;flex-direction:column;align-items:center;gap:8px;max-height:82vh;overflow:auto;">`+
        (isVid
          ?`<video src="${esc(src)}" ${meta.thumb?`poster="${esc(meta.thumb)}"`:''} controls autoplay playsinline style="width:100%;max-width:420px;max-height:68vh;border-radius:10px;background:#000;display:block;"></video>`
          :`<img src="${esc(src)}" alt="" style="width:100%;max-width:420px;max-height:68vh;object-fit:contain;border-radius:10px;background:#000;display:block;"/>`)+
        (meta.description?`<p style="margin:0;font:400 12px/1.45 system-ui,sans-serif;color:rgba(248,250,252,.78);max-width:420px;">${esc(meta.description)}</p>`:'')+
      `</div>`;
    dlg.querySelector('[data-hx-close]')?.addEventListener('click',closeMediaPreview);
    if(!dlg.open)dlg.showModal();
  }
  function paintAssetInfo(){
    if(isTelegram(active)&&document.querySelector('.mc.scx')&&!tgVaultCacheAt&&!tgVaultCacheLoading)void warmTgVaultMeta();
    for(const cell of document.querySelectorAll('.scx-media-cell:not([data-hx-info])')){
      const src=cell.querySelector('img')?.getAttribute('src');
      const meta=lookupMeta(src),id=meta?.id||vaultIds.get(src);if(!id)continue;
      cell.dataset.hxInfo='1';
      const info=document.createElement('span');info.className='hx-asset-info';info.setAttribute('role','button');info.tabIndex=0;info.textContent='i';
      info.title='What the AI knows about it: Auto describe or correct it';info.setAttribute('aria-label','What the AI knows about it');
      const preview=meta?{thumb:meta.thumb,url:meta.videoUrl||meta.full,video:meta.type==='video'}:undefined;
      const open=event=>{event.preventDefault();event.stopPropagation();notify('holeai:asset',{accountId:active,id,preview});};
      info.addEventListener('click',open);info.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' ')open(event);});
      cell.append(info);
      if(meta?.type==='video'&&(meta.videoUrl||meta.full)){
        const play=document.createElement('span');play.className='hx-vid-play';play.setAttribute('role','button');play.tabIndex=0;play.textContent='▶';
        play.title='Play video preview';play.setAttribute('aria-label','Play video preview');
        play.style.cssText='position:absolute;left:5px;bottom:5px;display:grid;place-items:center;width:24px;height:24px;border-radius:50%;background:rgba(0,0,0,.74);color:#fff;border:1px solid rgba(255,255,255,.4);font:700 10px/1 system-ui,sans-serif;padding-left:2px;cursor:pointer;z-index:4;';
        const go=event=>{event.preventDefault();event.stopPropagation();openMediaPreview(meta);};
        play.addEventListener('click',go);play.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' ')go(event);});
        cell.append(play);
      }
    }
    for(const img of document.querySelectorAll('.scx-thumbs img:not([data-hx-play])')){
      const meta=lookupMeta(img.getAttribute('src'));
      if(!meta)continue;
      img.dataset.hxPlay='1';
      if(meta.type==='video'&&(meta.videoUrl||meta.full)){
        img.style.cursor='pointer';img.title='Click to play video preview';
        img.addEventListener('click',event=>{event.preventDefault();event.stopPropagation();openMediaPreview(meta);});
      }
    }
  }
  function paintWhale(){
    if(!bootstrapped||!active)return;
    const cards=document.querySelector('.aics-selling .sl');if(!cards)return;
    if(active!==whale.id){if(active!==whale.loading)void loadWhale(active);return;}
    let card=cards.querySelector(':scope > .hx-whale');
    if(!card){
      card=document.createElement('section');card.className='aics-card sl-card hx-whale';card.setAttribute('aria-labelledby','hx-whale-title');
      card.addEventListener('click',event=>{
        const t=event.target.closest?.('[data-whale]');if(!t||!whale.value)return;
        whale.value[t.dataset.whale]=!whale.value[t.dataset.whale];fillWhale(card);saveWhale(card);
      });
      card.addEventListener('change',event=>{
        if(!whale.value)return;
        const num=event.target.closest?.('input[data-whale-num]'),hour=event.target.closest?.('input[data-whale-hour]');
        if(num){
          const key=num.dataset.whaleNum,raw=num.value.trim(),n=Number(raw);
          const range={spendUsd:[20,100000],fastBuys:[2,10],fastHours:[1,168],fastMinutes:[1,240],handoffUsd:[0,100000]}[key];
          whale.value[key]=key==='handoffUsd'&&(!raw||n<=0)?null:Number.isFinite(n)?Math.min(range[1],Math.max(range[0],key==='fastBuys'?Math.round(n):n)):WHALE_DEFAULTS[key];
          num.value=whale.value[key]??'';
        }
        if(hour){
          const get=k=>card.querySelector('input[data-whale-hour="'+k+'"]').value.trim(),s=get('start'),e=get('end');
          whale.value.chatterHours=s===''||e===''||Number(s)===Number(e)?null:{start:Math.min(23,Math.max(0,Math.round(Number(s)))),end:Math.min(23,Math.max(0,Math.round(Number(e)))),tzOffset:Math.min(14,Math.max(-12,Math.round(Number(get('tzOffset')||0))))};
        }
        if(num||hour){setText(card.querySelector('.hx-whale-example'),whaleExample(whale.value));saveWhale(card);}
      });
    }
    // Order: Negotiation, Not buying, Whales, Your real chats.
    const neg=cards.querySelector(':scope > .hx-nb')??cards.querySelector(':scope > .hx-neg');
    if(neg?neg.nextElementSibling!==card:cards.lastElementChild!==card)(neg??cards.lastElementChild).after(card);
    if(card.dataset.for!==whale.id)fillWhale(card);
    paintReal(cards,card);
  }
  // Selling → Your real chats (server/playbook.ts realPacing): what she did in her imported chats, next to her Funnel pacing.
  // Read-only: a suggestion; the Funnel pacing settings decide when each step happens.
  const real={id:'',loading:'',data:null};
  async function loadReal(id){
    real.loading=id;let data=null;
    try{const [chats,config]=await Promise.all([api('/api/creators/'+encodeURIComponent(id)+'/chats'),api('/api/creators/'+encodeURIComponent(id)+'/config')]);data={pacing:chats.realPacing,settings:(config.config??{}).pacing??{},ladder:((config.config??{}).funnelSteps??[]).map(s=>s.priceUsd).filter(Boolean)};}catch{/* older server: no card */}
    if(real.loading!==id)return;real.id=id;real.data=data;paintWhale();
  }
  function paintReal(cards,after){
    if(real.id!==whale.id){if(real.loading!==whale.id)void loadReal(whale.id);return;}
    let card=cards.querySelector(':scope > .hx-real');
    const p=real.data?.pacing;
    if(!p){card?.remove();return;}
    if(!card){card=document.createElement('section');card.className='aics-card sl-card hx-real';card.setAttribute('aria-labelledby','hx-real-title');}
    if(after.nextElementSibling!==card)after.after(card);
    if(card.dataset.for===real.id)return;
    card.dataset.for=real.id;
    const s=real.data.settings,pct=x=>Math.round(x*100)+'%',ladder=real.data.ladder;
    card.innerHTML='<header class="sl-head"><div><h3 class="aics-card-title" id="hx-real-title">Your real chats</h3><p class="sl-sub">What you did in '+p.chats+' of your imported chats ('+p.ppvs+' PPVs). A suggestion only: Funnel pacing decides.</p></div></header>'
      +'<div class="hx-neg-rows">'
      +negRow('First PPV','After about '+p.firstAfter+' of his turns in your chats.',escHtml(s.firstPpvFloor!==undefined?'Setting: '+s.firstPpvFloor:''),false,'tag')
      +negRow('Between PPVs','About '+p.between+' of his turns from one PPV to the next.',escHtml(s.hotTurns!==undefined?'Setting: '+s.hotTurns+' heated':''),false,'clock')
      +(p.prices.length?negRow('Prices','Your 1st, 2nd, 3rd… PPV in a chat: $'+p.prices.join(' → $')+'.',escHtml(ladder.length?'Ladder: $'+ladder.join(' → $'):''),false,'up'):'')
      +(p.bought.length?negRow('Bought','How often he bought your 1st, 2nd, 3rd… PPV: '+p.bought.map(pct).join(' → ')+'.','',false,'users'):'')
      +negRow('Nudges','About '+p.nudges+' nudge'+(p.nudges===1?'':'s')+' on a PPV he had not opened.','',false,'chat')
      +'</div>'
      // How the AI reads Funnel pacing (owner 2026-10-11): each fan has his own pace; she creates the moment herself.
      +'<p class="hx-neg-example"><b>How the AI uses Funnel pacing.</b> She opens with a free teaser (a script\'s free step, or a vault item tagged Free that leads to its PPVs), then the first PPV rides it. Each fan gets his own pace: rapport first, then flirting; once he is <b>warm enough</b> (from Rapport turns, two warm turns of his at 1.00× Aggressiveness, fewer when pushier) her free one goes and the first PPV right after his reaction. A fan who is <b>just chatting</b> gets it at his own moment, with Turns before first PPV as the usual point. She never waits for him to flirt, and a warm fan never waits on a script delay. Heated turns set the gap between PPVs. A <b>turn</b> is his messages until she replies: "hey" + "u there?" + "how was ur day" is one turn.</p>';
  }
  // Persona → Her facts: fixed facts about her the AI always keeps (saved on their own, like the voice line tags).
  const FACTS=[['age','Age','19'],['studies','Studies or work','nursing student, second year'],['hobbies','Hobbies','guitar, the gym, thrifting'],['music','Music','indie, sza'],['games','Games','minecraft, cozy games'],['shows','Shows and films','gilmore girls, horror films'],['food','Food','sushi, iced coffee'],['pets','Pets','a grey cat called mochi'],['personality','Personality','shy at first, then teasing'],['birthday','Birthday','MM-DD, e.g. 10-13'],['family','Family','her mom calls a lot, a younger brother'],['ambitions','Ambitions','wants to be a nurse in LA'],['never','She never','says "baby"; talks about her ex']];
  function paintFacts(after){
    let card=after.parentElement?.querySelector(':scope > .hx-facts');
    if(!card){
      card=document.createElement('section');card.className='hx-facts';card.setAttribute('aria-label','Her facts');
      card.innerHTML=`<div class="hx-moments-head"><b>Her facts</b><span>Always true about her. The AI shares from these (one at a time) instead of making things up, and never contradicts them.</span></div><div class="hx-facts-grid">${FACTS.map(([key,label,hint])=>`<label><span>${label}</span><input data-fact="${key}" maxlength="300" placeholder="${hint.replace(/"/g,'&quot;')}"><small class="hx-fact-stat" data-stat="fact:${key}"></small></label>`).join('')}</div><label class="hx-more-facts"><span>More facts (one per line)</span><textarea data-more rows="3" maxlength="4000" placeholder="e.g. she has a tattoo of a moon on her hip"></textarea></label><ul class="hx-more-stats"></ul><small class="hx-facts-saved" aria-live="polite"></small>`;
      card.addEventListener('input',event=>{
        const more=event.target.closest?.('textarea[data-more]');
        if(more&&voice.id){const lines=more.value.split(String.fromCharCode(10)).map(x=>x.trim()).filter(Boolean).slice(0,60);voice.more=lines.map(text=>voice.more.find(m=>m.text===text)??{id:Math.random().toString(36).slice(2,10),text});saveMore(card);return;}
        const input=event.target.closest?.('input[data-fact]');if(!input||!voice.id)return;voice.facts[input.dataset.fact]=input.value;saveFacts(card);});
      after.after(card);
    }
    if(voice.factsShown!==voice.id){voice.factsShown=voice.id;card.querySelectorAll('input[data-fact]').forEach(input=>{if(document.activeElement!==input)input.value=voice.facts?.[input.dataset.fact]??'';});
      const more=card.querySelector('textarea[data-more]');if(more&&document.activeElement!==more)more.value=(voice.more??[]).map(m=>m.text).join(String.fromCharCode(10));
      const id=voice.id;api('/api/creators/'+encodeURIComponent(id)+'/facts/stats').then(stats=>{if(voice.id===id){voice.stats=stats;paintStats(card);}}).catch(()=>{});}
  }
  // How many fans each fact was told to (server/facts.ts factStats), by the Director's fan types.
  const TYPE_LABELS={whale:'whales',regular:'regulars',timewaster:'time wasters',gfe:'GFE',transactional:'transactional'};
  const statText=row=>!row||!voice.stats?.fans?'':'told to '+row.fans+' of '+voice.stats.fans+' fans'+Object.entries(row.types||{}).map(([k,n])=>' · '+n+' '+(TYPE_LABELS[k]||k)).join('');
  function paintStats(card){
    const by=new Map((voice.stats?.facts??[]).map(r=>[r.id,r]));
    card.querySelectorAll('[data-stat]').forEach(el=>setText(el,statText(by.get(el.dataset.stat))));
    const list=card.querySelector('.hx-more-stats');if(list)list.innerHTML=(voice.more??[]).map(m=>{const t=statText(by.get('fact:'+m.id));return t?'<li>'+escHtml(m.text.slice(0,60))+': '+t+'</li>':'';}).join('');
  }
  function saveMore(card){
    const id=voice.id,more=[...voice.more];
    clearTimeout(voice.moreTimer);setText(card.querySelector('.hx-facts-saved'),'Saving…');
    voice.moreTimer=setTimeout(()=>api('/api/creators/'+encodeURIComponent(id)+'/config','PUT',{moreFacts:more}).then(()=>{setText(card.querySelector('.hx-facts-saved'),'Saved');notify('holeai:settings',{id});}).catch(error=>{setText(card.querySelector('.hx-facts-saved'),'');notify('holeai:error',{error:'More facts were not saved: '+error.message});}),600);
  }
  function saveFacts(card){
    const id=voice.id,info=Object.fromEntries(Object.entries(voice.facts??{}).map(([k,v])=>[k,String(v).trim()]).filter(([,v])=>v));
    clearTimeout(voice.factsTimer);setText(card.querySelector('.hx-facts-saved'),'Saving…');
    voice.factsTimer=setTimeout(()=>api(`/api/creators/${encodeURIComponent(id)}/config`,'PUT',{creatorInfo:info}).then(()=>{setText(card.querySelector('.hx-facts-saved'),'Saved');notify('holeai:settings',{id});}).catch(error=>{setText(card.querySelector('.hx-facts-saved'),'');notify('holeai:error',{error:`Her facts were not saved: ${error.message}`});}),600);
  }
  // Persona → Learn from my chats (server/chats.ts): Telegram exports of the owner chatting as her. The routes return counts
  // and the two senders only (never message text); the owner says which sender is her, then imports.
  const chats={id:'',loading:'',data:null,busy:false,me:{}};
  async function loadChats(id){
    chats.loading=id;let data=null;
    try{data=await api('/api/creators/'+encodeURIComponent(id)+'/chats');}catch{/* the card says the server is older */}
    try{if(data)data.fanvue=await api('/api/fanvue/accounts');}catch{/* older server: no Fanvue */}
    if(chats.loading!==id)return;chats.id=id;chats.data=data;chats.shown='';paintChats();
  }
  const escHtml=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function fillChats(card){
    const d=chats.data;card.dataset.for=chats.id;
    if(!d){card.innerHTML='<div class="hx-moments-head"><b>Learn from my chats</b><span>Not available on this server yet.</span></div>';return;}
    // Telegram chats one by one; Stacked and Fanvue (many chats each) as one line per source. Bot turns (Substy, Fanvue's AI,
    // mass messages) are left out of her playbook.
    const bySource={};for(const c of d.imports){if(c.source==='telegram')continue;const s=bySource[c.source]=bySource[c.source]||{chats:0,her:0,bot:0};s.chats++;s.her+=c.herTurns;s.bot+=c.botTurns||0;}
    const imported=d.imports.filter(c=>c.source==='telegram').map(c=>'<li><b>'+c.herTurns+' of your replies</b> · '+c.turns+' turns over '+c.days+' days <button type="button" class="hx-chat-remove" data-remove="'+escHtml(c.id)+'">Remove</button></li>').join('')
      +Object.entries(bySource).map(([source,s])=>'<li><b>'+s.her+' of your replies</b> · '+escHtml(source)+', '+s.chats+' chats'+(s.bot?' · '+s.bot+' bot or mass messages left out':'')+'</li>').join('')
      +(d.steps&&Object.keys(d.steps).length?'<li><b>Your playbook</b> · '+Object.entries(d.steps).map(([k,n])=>escHtml(k)+' '+n).join(' · ')+'</li>':'')
      +(d.live&&Object.keys(d.live).length?'<li><b>Learning from live chats</b> · '+Object.entries(d.live).map(([k,n])=>n+' '+escHtml(k)+(n===1?'':'s')+(k==='drop'?' ('+((d.liveWorked||{}).drop||0)+' sold)':'')).join(' · ')+'</li>':'');
    const folders=d.folders.map(f=>f.error?'<li>'+escHtml(f.folder)+': '+escHtml(f.error)+'</li>'
      :f.stacked?'<li><b>'+escHtml(f.folder)+'</b> · exported chats <button type="button" class="hx-chat-import" data-folder="'+escHtml(f.folder)+'" data-nome="1"'+(chats.busy?' disabled':'')+'>Import</button></li>'
      :'<li><b>'+escHtml(f.folder)+'</b> · '+f.messages+' messages<div class="hx-chat-me">Which one is you? '+f.senders.map(s=>'<label><input type="radio" name="me-'+escHtml(f.folder)+'" value="'+escHtml(s.id)+'"'+(chats.me[f.folder]===s.id?' checked':'')+'> '+escHtml(s.name||s.id)+' ('+s.messages+')</label>').join(' ')+'</div><button type="button" class="hx-chat-import" data-folder="'+escHtml(f.folder)+'"'+(chats.busy?' disabled':'')+'>Import</button></li>').join('');
    card.innerHTML='<div class="hx-moments-head"><b>Learn from my chats</b><span>Your own chats as her teach the AI how she really talks: her rhythm, how she reacts, cares and flirts. In Telegram Desktop open the chat, ⋮ → Export chat history → format JSON, then put the export folder in <code>'+escHtml(d.dir)+'</code>. Only counts are shown here; your messages stay on this computer.</span></div>'
      +(folders?'<ul class="hx-chat-list">'+folders+'</ul>':'<p class="hx-chat-empty">No export folders yet.</p>')
      +(imported?'<div class="hx-moments-head"><b>Imported</b></div><ul class="hx-chat-list">'+imported+'</ul>':'')
      +(d.fanvue?'<div class="hx-moments-head"><b>Fanvue (read-only)</b><span>'+(d.fanvue.accounts.length?'Connect signs in on Fanvue itself (new tab); Export reads her chats into the list above, then Import.':'Add each account\'s app keys to .env (FANVUE_1_CLIENT_ID and FANVUE_1_CLIENT_SECRET, then 2, 3), register <code>'+escHtml(d.fanvue.redirectUri)+'</code> as the redirect in the Fanvue Developer Area, and restart.')+'</span></div>'
        +(d.fanvue.accounts.length?'<ul class="hx-chat-list">'+d.fanvue.accounts.map(a=>'<li><b>Fanvue account '+a.slot+'</b> · '+(a.connected?'connected':'not connected')+' <button type="button" data-fv-connect="'+a.slot+'">'+(a.connected?'Reconnect':'Connect')+'</button>'+(a.connected?'<button type="button" data-fv-export="'+a.slot+'">Export her chats</button>':'')+'</li>').join('')+'</ul>':''):'')
      +'<small class="hx-facts-saved hx-chats-saved" aria-live="polite"></small>';
  }
  function paintChats(){
    const facts=document.querySelector('.hx-facts');if(!facts||!voice.id)return;
    if(voice.id!==chats.id){if(voice.id!==chats.loading)void loadChats(voice.id);return;}
    let card=facts.parentElement?.querySelector(':scope > .hx-chats');
    if(!card){
      card=document.createElement('section');card.className='hx-facts hx-chats';card.setAttribute('aria-label','Learn from my chats');
      card.addEventListener('change',event=>{const r=event.target.closest?.('input[type=radio]');if(r)chats.me[r.name.slice(3)]=r.value;});
      card.addEventListener('click',event=>{
        const imp=event.target.closest?.('[data-folder]'),rem=event.target.closest?.('[data-remove]'),id=chats.id;
        if(imp){
          const folder=imp.dataset.folder,me=chats.me[folder];
          if(!me&&!imp.dataset.nome){setText(card.querySelector('.hx-chats-saved'),'Pick which sender is you first.');return;}
          chats.busy=true;setText(card.querySelector('.hx-chats-saved'),'Importing…');
          api('/api/creators/'+encodeURIComponent(id)+'/chats/import','POST',me?{folder,me}:{folder}).then(s=>{chats.busy=false;notify('holeai:settings',{id});return loadChats(id).then(()=>setText(document.querySelector('.hx-chats-saved'),'Imported '+s.herTurns+' of your replies.'));})
            .catch(error=>{chats.busy=false;setText(card.querySelector('.hx-chats-saved'),'');notify('holeai:error',{error:'Import failed: '+error.message});});
        }
        const fvc=event.target.closest?.('[data-fv-connect]'),fve=event.target.closest?.('[data-fv-export]');
        if(fvc){window.open('/api/fanvue/connect/'+encodeURIComponent(fvc.dataset.fvConnect),'_blank','noopener');setText(card.querySelector('.hx-chats-saved'),'Sign in on the Fanvue tab, then come back and reload this page.');return;}
        if(fve){setText(card.querySelector('.hx-chats-saved'),'Reading her Fanvue chats…');api('/api/fanvue/'+encodeURIComponent(fve.dataset.fvExport)+'/export','POST',{}).then(r=>loadChats(id).then(()=>setText(document.querySelector('.hx-chats-saved'),'Fanvue: '+r.chats+' chats, '+r.paid+' paid messages ('+r.bought+' bought). Import the "'+r.folder+'" folder above.'))).catch(error=>notify('holeai:error',{error:'Fanvue export failed: '+error.message}));return;}
        if(rem)api('/api/creators/'+encodeURIComponent(id)+'/chats/'+encodeURIComponent(rem.dataset.remove),'DELETE').then(()=>loadChats(id)).catch(error=>notify('holeai:error',{error:'Could not remove it: '+error.message}));
      });
    }
    if(facts.nextElementSibling!==card)facts.after(card);
    if(chats.shown!==chats.id){chats.shown=chats.id;fillChats(card);}
  }
  // Persona → Her life (server/life.ts): her time zone, her storylines (yours, and the AI's proposals to approve) and today
  // (written each morning; your edits win for the day). Hardships and life events come only from here and Her facts.
  const life={id:'',loading:'',data:null,shown:'',busy:false};
  const KIND_LABELS={studies:'Studies',work:'Work',content:'Content',hobby:'Hobby',plans:'Plans',family:'Family',health:'Health',money:'Money',other:'Other'};
  const MOOD_LIST=['happy','chill','tired','stressed','flirty','low'];
  async function loadLife(id){
    life.loading=id;let data=null;
    try{data=await api('/api/creators/'+encodeURIComponent(id)+'/life');}catch{/* older server */}
    if(life.loading!==id)return;life.id=id;life.data=data;life.shown='';paintLife();
  }
  const slotText=s=>s.from+'-'+s.to+' '+s.doing+(s.busy?' (busy)':'');
  const parseSlots=text=>text.split('\n').map(l=>l.trim()).filter(Boolean).map(l=>{const m=l.match(/^(\d{1,2})\s*[-–]\s*(\d{1,2})\s+(.+?)(\s*\(busy\))?$/i);return m?{from:Math.min(23,Number(m[1])),to:Math.min(24,Number(m[2])),doing:m[3].slice(0,80),busy:!!m[4]}:null;}).filter(Boolean);
  function fillLife(card){
    const d=life.data;card.dataset.for=life.id;
    if(!d){card.innerHTML='<div class="hx-moments-head"><b>Her life</b><span>Not available on this server yet.</span></div>';return;}
    const t=d.today,clock=d.clock,hh=Math.floor(clock.hour),mm=String(Math.round((clock.hour%1)*60)).padStart(2,'0');
    const story=(s,i)=>'<li class="hx-story'+(s.status==='proposed'?' is-proposed':'')+'" data-i="'+i+'"><input data-s="title" maxlength="60" value="'+escHtml(s.title)+'" aria-label="Storyline title"><select data-s="kind" aria-label="Kind">'+Object.entries(KIND_LABELS).map(([k,l])=>'<option value="'+k+'"'+(s.kind===k?' selected':'')+'>'+l+'</option>').join('')+'</select><input data-s="about" maxlength="200" value="'+escHtml(s.about)+'" placeholder="What is going on" aria-label="What is going on">'
      +(s.status==='proposed'?'<button type="button" data-act="approve" data-i="'+i+'">Approve</button><button type="button" data-act="dismiss" data-i="'+i+'">Dismiss</button>':'<button type="button" data-act="end" data-i="'+i+'">'+(s.status==='ended'?'Restart':'End')+'</button>')
      +(s.beats?.length?'<small>Latest: '+escHtml(s.beats[s.beats.length-1].text)+'</small>':'')+'</li>';
    card.innerHTML='<div class="hx-moments-head"><b>Her life</b><span>Her day and the threads that carry over days, so she has a real life to share (one thing at a time, only when it fits). The AI never invents life events or hardships: they come only from here and Her facts. Your edits to today win for the day.</span></div>'
      +'<p class="hx-life-clock">Her time now: <b>'+clock.weekday+' '+hh+':'+mm+'</b> · '+(clock.zoned?'from her time zone in Chat behavior':'set her time zone in Chat behavior (next to quiet hours) so her day follows her clock')+'</p>'
      +'<div class="hx-moments-head"><b>Today</b><span>'+(t?(t.source==='owner'?'Edited by you.':'Written this morning from her facts and storylines.'):'Not written yet (needs the model connection and a page in use).')+'</span></div>'
      +'<div class="hx-life-today"><label>Mood<select data-today="mood">'+MOOD_LIST.map(m=>'<option'+(t?.mood===m?' selected':'')+'>'+m+'</option>').join('')+'</select></label>'
      +'<label>Schedule (one per line: "9-12 online class (busy)")<textarea data-today="schedule" rows="4">'+escHtml((t?.schedule??[]).map(slotText).join('\n'))+'</textarea></label>'
      +'<label>Small moments she could mention (one per line)<textarea data-today="moments" rows="3">'+escHtml((t?.moments??[]).map(m=>m.text).join('\n'))+'</textarea></label>'
      +'<div class="hx-life-actions"><button type="button" data-act="save-today">Save today</button><button type="button" data-act="regen">Write today again</button></div></div>'
      +'<div class="hx-moments-head"><b>Storylines</b><span>Ongoing threads (her studies, content she is making, a week with her period, money being tight). One small step each day.</span></div>'
      +'<ul class="hx-story-list">'+(d.storylines.length?d.storylines.map(story).join(''):'<li class="hx-chat-empty">No storylines yet.</li>')+'</ul>'
      +'<div class="hx-life-actions"><button type="button" data-act="add">Add storyline</button><button type="button" data-act="propose">Suggest from her facts</button><button type="button" data-act="save-stories">Save storylines</button></div>'
      +'<small class="hx-facts-saved hx-life-saved" aria-live="polite"></small>';
  }
  function lifeCall(card,promise,done){
    life.busy=true;setText(card.querySelector('.hx-life-saved'),'Saving…');
    promise.then(data=>{life.busy=false;if(data){life.data=data;fillLife(card);}setText(card.querySelector('.hx-life-saved'),done);notify('holeai:settings',{id:life.id});})
      .catch(error=>{life.busy=false;setText(card.querySelector('.hx-life-saved'),'');notify('holeai:error',{error:error.message});});
  }
  function storiesFrom(card){
    return [...card.querySelectorAll('.hx-story')].map(li=>{const s=life.data.storylines[Number(li.dataset.i)];return {...s,title:li.querySelector('[data-s=title]').value.trim()||'Untitled',kind:li.querySelector('[data-s=kind]').value,about:li.querySelector('[data-s=about]').value.trim()};});
  }
  function paintLife(){
    const after=document.querySelector('.hx-chats')??document.querySelector('.hx-facts');if(!after||!voice.id)return;
    if(voice.id!==life.id){if(voice.id!==life.loading)void loadLife(voice.id);return;}
    let card=after.parentElement?.querySelector(':scope > .hx-life');
    if(!card){
      card=document.createElement('section');card.className='hx-facts hx-life';card.setAttribute('aria-label','Her life');
      card.addEventListener('change',event=>{
        const z=event.target.closest?.('[data-life=timezone]');if(!z)return;
        lifeCall(card,api('/api/creators/'+encodeURIComponent(life.id)+'/config','PUT',{timezone:z.value.trim()||undefined}).then(()=>api('/api/creators/'+encodeURIComponent(life.id)+'/life')),'Time zone saved');
      });
      card.addEventListener('click',event=>{
        const b=event.target.closest?.('[data-act]');if(!b||life.busy||!life.data)return;
        const id=encodeURIComponent(life.id),act=b.dataset.act,i=Number(b.dataset.i);
        if(act==='save-today')lifeCall(card,api('/api/creators/'+id+'/life/today','PUT',{mood:card.querySelector('[data-today=mood]').value,schedule:parseSlots(card.querySelector('[data-today=schedule]').value),moments:card.querySelector('[data-today=moments]').value.split('\n').map(x=>x.trim()).filter(Boolean).slice(0,5)}),'Today saved');
        if(act==='regen')lifeCall(card,api('/api/creators/'+id+'/life/regenerate','POST',{}),'Today written');
        if(act==='propose')lifeCall(card,api('/api/creators/'+id+'/life/propose','POST',{}),'Suggestions below: approve the ones that are true');
        if(act==='add'){life.data.storylines=[...storiesFrom(card),{title:'',kind:'studies',about:'',status:'active',beats:[]}];fillLife(card);}
        const stories=()=>storiesFrom(card);
        if(act==='save-stories')lifeCall(card,api('/api/creators/'+id+'/life','PUT',{storylines:stories()}),'Storylines saved');
        if(act==='approve'||act==='dismiss'||act==='end'){
          let list=stories();
          if(act==='dismiss')list=list.filter((_,k)=>k!==i);
          else list=list.map((s,k)=>k!==i?s:{...s,status:act==='approve'?'active':s.status==='ended'?'active':'ended'});
          lifeCall(card,api('/api/creators/'+id+'/life','PUT',{storylines:list}),act==='approve'?'Approved':act==='dismiss'?'Dismissed':'Saved');
        }
      });
    }
    if(after.nextElementSibling!==card)after.after(card);
    if(life.shown!==life.id){life.shown=life.id;fillLife(card);}
  }
  // Persona → Texting (server/texting.ts): her habits as measured from her chats, typos, busy delays and "u there?".
  const texting={id:'',loading:'',data:null,shown:''};
  async function loadTexting(id){
    texting.loading=id;let data=null;
    try{data=await api('/api/creators/'+encodeURIComponent(id)+'/texting');}catch{/* older server */}
    if(texting.loading!==id)return;texting.id=id;texting.data=data;texting.shown='';paintTexting();
  }
  const pct=n=>Math.round((n||0)*100)+'%';
  function fillTexting(card){
    const d=texting.data;card.dataset.for=texting.id;
    if(!d){card.innerHTML='<div class="hx-moments-head"><b>Texting</b><span>Not available on this server yet.</span></div>';return;}
    const p=d.profile,s=d.settings;
    card.innerHTML='<div class="hx-moments-head"><b>Texting</b><span>How she types, applied by code after each reply is written (the safety checks always read the clean text first).'+(p.lines>=8?' Measured from '+p.lines+' of her messages: drops apostrophes '+pct(p.noApostropheShare)+' · lowercase "i" '+pct(p.lowerIShare)+' · about '+p.bubbleWords+' words a bubble · stretches a word '+pct(p.stretchShare)+' of the time.':' Import her chats (Learn from my chats) so her habits can be measured.')+'</span></div>'
      +'<div class="hx-life-today"><label>Typos<select data-tx="typos"><option value="off"'+(s.typos==='off'?' selected':'')+'>Off</option><option value="rare"'+(s.typos==='rare'?' selected':'')+'>Rare (about 1 reply in 15)</option><option value="like_her"'+(s.typos==='like_her'?' selected':'')+'>Like her</option></select></label>'
      +'<label>When her day says she is busy (class, work, gym), the first reply waits up to (minutes, 0 = never)<input data-tx="busyMaxMinutes" type="number" min="0" max="60" value="'+(s.busyMaxMinutes??10)+'"></label>'
      +'<label>"u there?" after he goes quiet this many minutes after she asked him something (empty = off)<input data-tx="pingMinutes" type="number" min="1" max="60" value="'+(s.pingMinutes??'')+'" placeholder="off"></label>'
      +'<label>Second thoughts (she adds a bubble a few seconds after her reply, before he answers)<select data-tx="secondThoughts">'+[['like_her','Like her (about 1 reply in 4)'],['rarely','Rarely'],['chatty','Chatty'],['off','Off']].map(([v,l])=>'<option value="'+v+'"'+((s.secondThoughts===false?'off':s.secondThoughts===true||!s.secondThoughts?'like_her':s.secondThoughts)===v?' selected':'')+'>'+l+'</option>').join('')+'</select></label></div>'
      +'<small class="hx-facts-saved hx-tx-saved" aria-live="polite"></small>';
  }
  function paintTexting(){
    const after=document.querySelector('.hx-life')??document.querySelector('.hx-chats');if(!after||!voice.id)return;
    if(voice.id!==texting.id){if(voice.id!==texting.loading)void loadTexting(voice.id);return;}
    let card=after.parentElement?.querySelector(':scope > .hx-texting');
    if(!card){
      card=document.createElement('section');card.className='hx-facts hx-texting';card.setAttribute('aria-label','Texting');
      card.addEventListener('change',event=>{
        const el=event.target.closest?.('[data-tx]');if(!el||!texting.data)return;
        const s={...texting.data.settings},k=el.dataset.tx;
        if(k==='typos')s.typos=el.value;
        if(k==='busyMaxMinutes')s.busyMaxMinutes=Math.min(60,Math.max(0,Math.round(Number(el.value)||0)));
        if(k==='pingMinutes')s.pingMinutes=el.value.trim()?Math.min(60,Math.max(1,Math.round(Number(el.value)))):null;
        if(k==='secondThoughts')s.secondThoughts=el.value;
        texting.data.settings=s;setText(card.querySelector('.hx-tx-saved'),'Saving…');
        api('/api/creators/'+encodeURIComponent(texting.id)+'/config','PUT',{texting:{typos:s.typos,busyMaxMinutes:s.busyMaxMinutes,pingMinutes:s.pingMinutes,...(s.secondThoughts!==undefined?{secondThoughts:s.secondThoughts}:{})}}).then(()=>{setText(card.querySelector('.hx-tx-saved'),'Saved');notify('holeai:settings',{id:texting.id});}).catch(error=>{setText(card.querySelector('.hx-tx-saved'),'');notify('holeai:error',{error:'Texting was not saved: '+error.message});});
      });
    }
    if(after.nextElementSibling!==card)after.after(card);
    if(texting.shown!==texting.id){texting.shown=texting.id;fillTexting(card);}
  }
  // Learn from her chats: reads her latest 30 chats (no model cost) and keeps her best replies as suggestions.
  function learnFromChats(id){
    voice.learning=true;const root=document.querySelector('.hx-voice');if(root&&voice.id===id)renderVoice(root);
    api(`/api/creators/${encodeURIComponent(id)}/voice-candidates/learn`,'POST',{chats:30}).then(r=>{if(voice.id!==id)return;voice.candidates=r.candidates??[];voice.learnAt=r.at;voice.learnScanned=r.scanned;})
      .catch(error=>notify('holeai:error',{error:`Could not read her chats: ${error.message}`}))
      .finally(()=>{voice.learning=false;const node=document.querySelector('.hx-voice');if(node&&voice.id===id)renderVoice(node);});
  }
  // Voice check switch: saved on its own (the page's save never sends it).
  // The dashboard's own toggle switch (like Selling's), not a checkbox.
  document.addEventListener('click',event=>{
    const box=event.target.closest?.('.hx-voice [data-voice-check]');if(!box||!voice.id)return;
    const on=!box.classList.contains('on');box.classList.toggle('on',on);box.setAttribute('aria-pressed',String(on));
    const id=voice.id;voice.check=on;setVoiceStatus('Saving…');
    api('/api/creators/'+encodeURIComponent(id)+'/config','PUT',{voiceCheck:on}).then(()=>{setVoiceStatus('Saved');notify('holeai:settings',{id});}).catch(error=>{setVoiceStatus('');notify('holeai:error',{error:'Voice check was not saved: '+error.message});});
  });
  // Voice line editor: typing saves (debounced), + adds an answer under the moment, × removes one, a chip jumps to its card.
  document.addEventListener('input',event=>{
    const area=event.target.closest?.('.hx-voice textarea[data-line]');if(!area||!voice.id)return;
    const entry=voice.entries[Number(area.dataset.line)];if(!entry)return;
    entry.text=area.value;grow(area);paintCounts(area.closest('.hx-voice'));saveVoice();
  });
  document.addEventListener('click',event=>{
    const root=event.target.closest?.('.hx-voice');if(!root||!voice.id)return;
    const learn=event.target.closest('[data-learn]'),take=event.target.closest('[data-sugg-add]'),skip=event.target.closest('[data-sugg-skip]');
    if(learn&&!voice.learning){learnFromChats(voice.id);return;}
    const all=event.target.closest('[data-learn-all]');
    if(all&&voice.candidates?.length){const id=voice.id,picked=[...voice.candidates];
      api(`/api/creators/${encodeURIComponent(id)}/voice-candidates/accept`,'POST',{texts:picked.map(c=>c.text)}).then(()=>{if(voice.id!==id)return;for(const c of picked)if(!voice.entries.some(e=>e.text.trim()===c.text))voice.entries.push({text:c.text,moment:c.moment});voice.candidates=[];renderVoice(root);setVoiceStatus(`Added ${picked.length}`);notify('holeai:settings',{id});})
        .catch(error=>notify('holeai:error',{error:`The suggestions were not saved: ${error.message}`}));return;}
    if(take||skip){const i=Number((take??skip).dataset[take?'suggAdd':'suggSkip']),c=voice.candidates?.[i];if(!c)return;const id=voice.id;
      api(`/api/creators/${encodeURIComponent(id)}/voice-candidates/${take?'accept':'dismiss'}`,'POST',{texts:[c.text]}).then(()=>{if(voice.id!==id)return;voice.candidates=voice.candidates.filter(x=>x!==c);if(take&&!voice.entries.some(e=>e.text.trim()===c.text))voice.entries.push({text:c.text,moment:c.moment});renderVoice(root);setVoiceStatus(take?'Added':'Skipped');notify('holeai:settings',{id});})
        .catch(error=>notify('holeai:error',{error:`That suggestion was not saved: ${error.message}`}));return;}
    const add=event.target.closest('[data-add]'),remove=event.target.closest('[data-remove]'),jump=event.target.closest('[data-jump]');
    if(add){const k=add.dataset.add;voice.entries.push({text:'',moment:k,level:voice.moments?.[k]?.pressure?(voice.cardLevel?.[k]??voice.level??'balanced'):undefined});renderVoice(root);const areas=root.querySelectorAll(`.hx-voice-card[data-moment="${add.dataset.add}"] textarea`);areas[areas.length-1]?.focus();}
    else if(remove){voice.entries.splice(Number(remove.dataset.remove),1);renderVoice(root);saveVoice();}
    else if(event.target.closest('[data-card-level]')){const b=event.target.closest('[data-card-level]');voice.cardLevel={...voice.cardLevel,[b.dataset.cardLevel]:b.dataset.level};renderVoice(root);}
    else if(event.target.closest('[data-stage]')){voice.stage=Number(event.target.closest('[data-stage]').dataset.stage);renderVoice(root);}
    else if(jump){const g=voice.stages.findIndex(st=>st.moments.includes(jump.dataset.jump));if(g>=0&&g!==voice.stage){voice.stage=g;renderVoice(root);}root.querySelector(`#hx-voice-${jump.dataset.jump}`)?.scrollIntoView({behavior:'smooth',block:'nearest',inline:'center'});}
  });
  document.addEventListener('click',event=>{const link=event.target.closest?.('a[href]'),ownMode=link?.closest('#hx-mode-menu')&&MODES.some(m=>m.url===link.href);if(link&&!ownMode&&new URL(link.href,location.href).origin!==location.origin){event.preventDefault();event.stopPropagation();notify('holeai:error',{error:'External platform connections come after local testing.'});}},true);
})();
