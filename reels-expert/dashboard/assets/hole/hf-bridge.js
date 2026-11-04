/* hole.fm Marketing: Bridge links (owner 2026-10-14: "implement the bridge page design and hook it up to hole.fm marketing as a bridge
   link section", "design the editor so I could have multiple links for each account", "make sure it's part of hole.fm marketing themes
   and UIs"). One editor for every account's link-in-bio page: Profile (banner, photo, name, username, bio, socials), Links (any number
   of cards, each with image, destination, 18+ and visibility), Style, Protection, Stats, with a live phone preview.
   Data: /api/bridge/* in dashboard/app.py -> core/bridge_admin.py -> the bridge service's private admin API (tokens stay server-side).
   Edits stay a local draft until Publish; the bridge rejects a stale revision (409) so two editors never overwrite each other. */
(function(){
  const root=document.getElementById('hfBridge');if(!root)return;
  const $=(s,r=root)=>r.querySelector(s),$$=(s,r=root)=>[...r.querySelectorAll(s)];
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const clone=o=>JSON.parse(JSON.stringify(o));
  const rid=p=>p+crypto.randomUUID().replace(/-/g,'').slice(0,12);
  const say=(m,k)=>{if(typeof toast==='function')toast(m,k==='err'?'err':undefined);};
  const compact=v=>new Intl.NumberFormat('en-US',{notation:'compact',maximumFractionDigits:1}).format(+v||0);
  const num=v=>new Intl.NumberFormat('en-US',{maximumFractionDigits:1}).format(+v||0);
  const fileURL=p=>p?'/api/bridge/file?path='+encodeURIComponent(p):'';
  const countryData=window.HFBridgeCountries;
  const insights=window.HFBridgeInsights;
  const library=window.HFBridgeLibrary;
  const countrySearch=value=>String(value).normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase().replace(/['’]/g,'');

  /* One outline icon family (24px grid, 1.8 stroke), the same glyphs the public page uses. */
  const IC={
    instagram:'<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.4" cy="6.6" r="1.1" fill="currentColor" stroke="none"/>',
    tiktok:'<path d="M14 3.5v11a3.6 3.6 0 1 1-3.6-3.6"/><path d="M14 3.5c.6 2.7 2.4 4.4 5 4.7"/>',
    x:'<path d="M4.5 4h4.2l10.8 16h-4.2z"/><path d="M19.2 4l-6.4 7.2M11.2 12.8 4.8 20"/>',
    threads:'<circle cx="12" cy="12" r="3.6"/><path d="M15.6 8.4v4.8a2.8 2.8 0 0 0 5.6 0V12a9.2 9.2 0 1 0-3.7 7.4"/>',
    snapchat:'<path d="M12 3.2c-2.9 0-4.9 2.1-4.9 5.1v2.6l-1.7.6c-.5.2-.4.8.1.9l1.5.4c-.6 1.6-1.8 2.8-3.3 3.3.4.8 1.5 1.1 2.5 1.2.3.9.6 1.2 1.4 1.1 1.3-.3 2.5.2 3.4.9.6.4 1.4.4 2 0 .9-.7 2.1-1.2 3.4-.9.8.1 1.1-.2 1.4-1.1 1-.1 2.1-.4 2.5-1.2-1.5-.5-2.7-1.7-3.3-3.3l1.5-.4c.5-.1.6-.7.1-.9l-1.7-.6V8.3c0-3-2-5.1-4.9-5.1z"/>',
    youtube:'<rect x="2.5" y="5.5" width="19" height="13" rx="4"/><path d="M10.2 9.4v5.2l4.4-2.6z" fill="currentColor"/>',
    telegram:'<path d="M21 4.2 3.2 11.1l5.9 2 2.2 6.3 3.1-4 4.4 3.3z"/><path d="M9.1 13.1l8.4-6.2"/>',
    reddit:'<circle cx="12" cy="14" r="6.2"/><circle cx="18.6" cy="5.6" r="1.5"/><path d="M12 7.8l1.1-3.9 4 1"/><path d="M9.4 16.6c1.6 1 3.6 1 5.2 0"/><circle cx="9.5" cy="13.4" r=".9" fill="currentColor" stroke="none"/><circle cx="14.5" cy="13.4" r=".9" fill="currentColor" stroke="none"/>',
    twitch:'<path d="M4.5 3.5h15v10.2l-4 4h-4l-3 3v-3h-4z"/><path d="M11 8v4M15.2 8v4"/>',
    website:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9M12 3c-2.6 2.6-3.8 5.6-3.8 9s1.2 6.4 3.8 9"/>',
    link:'<path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/>',
    chevron:'<path d="M6 9l6 6 6-6"/>',shield:'<path d="M12 3l7 3v6c0 4.4-3 7.6-7 9-4-1.4-7-4.6-7-9V6z"/><path d="M9 12.2l2.1 2.1 4-4.2"/>',
    grip:'<circle cx="9" cy="6" r="1.2" fill="currentColor" stroke="none"/><circle cx="15" cy="6" r="1.2" fill="currentColor" stroke="none"/><circle cx="9" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="15" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="9" cy="18" r="1.2" fill="currentColor" stroke="none"/><circle cx="15" cy="18" r="1.2" fill="currentColor" stroke="none"/>',
    eye:'<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    eyeoff:'<path d="M3 3l18 18"/><path d="M10.6 5.6A10 10 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a17 17 0 0 1-3 3.8M6.6 6.7C4 8.4 2.5 12 2.5 12s3.5 6.5 9.5 6.5a9.6 9.6 0 0 0 4.4-1"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
    trash:'<path d="M4 7h16M10 11v6M14 11v6M5.5 7l1 12a2 2 0 0 0 2 1.8h7a2 2 0 0 0 2-1.8l1-12M9 7V4.5h6V7"/>',
    up:'<path d="M12 19V5M6 11l6-6 6 6"/>',down:'<path d="M12 5v14M6 13l6 6 6-6"/>',plus:'<path d="M12 5v14M5 12h14"/>',
    image:'<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="10" r="1.8"/><path d="M21 16l-5.5-5.5L5 20"/>',
    copy:'<rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    check:'<path d="M5 12.5l4.5 4.5L19 7.5"/>',alert:'<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.4v.1"/>',
    phone:'<rect x="6" y="2.5" width="12" height="19" rx="3"/><path d="M11 18.5h2"/>',globe:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9M12 3c-2.6 2.6-3.8 5.6-3.8 9s1.2 6.4 3.8 9"/>'
  };
  const ic=(n,s=18)=>`<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${IC[n]||IC.link}</svg>`;
  const PLATFORMS=[['instagram','Instagram'],['tiktok','TikTok'],['x','X'],['threads','Threads'],['snapchat','Snapchat'],['youtube','YouTube'],['telegram','Telegram'],['reddit','Reddit'],['twitch','Twitch'],['website','Website']];
  const PLABEL=Object.fromEntries(PLATFORMS);
  const HANDLE_URL={instagram:h=>`https://www.instagram.com/${h}/`,tiktok:h=>`https://www.tiktok.com/@${h}`,x:h=>`https://x.com/${h}`,threads:h=>`https://www.threads.com/@${h}`,
    snapchat:h=>`https://www.snapchat.com/add/${h}`,youtube:h=>`https://www.youtube.com/@${h}`,telegram:h=>`https://t.me/${h}`,reddit:h=>`https://www.reddit.com/user/${h}`,twitch:h=>`https://www.twitch.tv/${h}`};
  const ACCENTS=[['#2563eb','Blue'],['#7c3aed','Violet'],['#db2777','Pink'],['#e11d48','Rose'],['#ea580c','Orange'],['#16a34a','Green'],['#0f172a','Ink']];
  const TABS=[['profile','Profile'],['links','Links'],['style','Style'],['protection','Protection'],['domains','Domains'],['stats','Insights']];
  const ESCAPE=[['off','Off','Links stay in the current browser.'],['immediate','Open browser first','Try to reopen this page in the phone’s browser before showing the profile. A manual fallback stays available.'],
    ['direct','Straight to link','Skip the profile: visitors confirm 18+ and go to your first visible link.']];

  /** WCAG: white or near-black on the accent, whichever reads better (same rule as the public page). */
  function onAccent(hex){const ch=o=>{const v=parseInt(hex.slice(o,o+2),16)/255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;};
    const L=.2126*ch(1)+.7152*ch(3)+.0722*ch(5);return 1.05/(L+.05)>=(L+.05)/.0567?'#ffffff':'#111418';}

  const st={status:null,saved:null,draft:null,accounts:[],pageId:null,tab:'profile',preview:'page',stats:null,statsFor:'',range:7,
    loading:false,publishing:false,uploads:0,conflict:false,serverError:'',showErrors:false,undo:null,loaded:false,drag:null,domains:null,domainBusy:false,domainError:'',countryPicker:null,
    insightPage:'current',insightMetric:'visits',insightSplit:'total',insightColor:0,insightFrom:'',insightTo:'',insightError:'',statsFetchedAt:null,
    filterSource:'all',filterFolders:[],folderEditor:null,folderFilter:null,selectedPages:new Set(),removePages:[],network:null,networkBusy:false,networkError:''};
  const page=()=>st.draft&&st.draft.pages.find(p=>p.id===st.pageId)||null;
  const routesFor=id=>(st.draft?.routes||[]).filter(r=>r.page_id===id);
  const isLocal=r=>r.host==='localhost'||r.host==='127.0.0.1';
  const urlsFor=id=>routesFor(id).filter(r=>!isLocal(r)).map(r=>`https://${r.host}${r.path}`);
  const account=id=>st.accounts.find(a=>a.id===id);

  /* ── Changes: one per edited field, link, social, address or reorder, like "Publish (3)". ── */
  function flat(cfg){const out={};if(!cfg)return out;
    out.shared_domain={e:'shared_domain',v:cfg.shared_domain||null};
    const walk=(v,key,entity)=>{
      if(Array.isArray(v)){if(v.length&&v[0]&&typeof v[0]==='object'&&'id' in v[0]){out[key+'#order']={e:key+'#order',v:v.map(i=>i.id).join(',')};v.forEach(i=>walk(i,`${key}[${i.id}]`,`${key}[${i.id}]`));}
        else out[key]={e:entity||key,v:JSON.stringify(v)};return;}
      if(v&&typeof v==='object'){for(const k of Object.keys(v))walk(v[k],`${key}.${k}`,entity);return;}
      out[key]={e:entity||key,v};};
    for(const p of cfg.pages)walk(p,'page:'+p.id,null);
    walk(cfg.folders||[],'folders',null);
    for(const r of cfg.routes)out[`route:${r.host}${r.path}`]={e:`route:${r.host}${r.path}`,v:r.page_id};
    return out;}
  function changeCount(){if(!st.saved||!st.draft)return 0;const a=flat(st.saved),b=flat(st.draft),changed=new Set();
    for(const k of new Set([...Object.keys(a),...Object.keys(b)]))if((a[k]&&a[k].v)!==(b[k]&&b[k].v))changed.add((b[k]||a[k]).e);
    return changed.size;}

  /* ── Validation (the bridge validates again on save; these explain the fix next to the field). ── */
  const HTTPS=v=>{try{const u=new URL(v);return u.protocol==='https:'&&!u.username&&!u.password;}catch(e){return false;}};
  function problems(){const errs={};if(!st.draft)return errs;
    for(const p of st.draft.pages){const add=(k,m)=>{errs[`${p.id}|${k}`]=m;};
      if(st.draft.shared_domain&&!validDomain(st.draft.shared_domain))add('cfg:shared_domain','Use a domain without https:// or a path.');
      if(!p.name.trim())add('p:name','Enter a display name.');
      if(!p.account_id.trim())add('p:account_id','Choose a Marketing account.');
      if(!p.handle.replace(/^@+/,'').trim())add('p:handle','Enter a username.');
      if(p.bio.length>300)add('p:bio','Keep the bio to 300 characters.');
      p.links.forEach(l=>{if(!l.title.trim())add(`link:${l.id}:title`,'Give this link a title.');
        if(l.destination_url&&!HTTPS(l.destination_url))add(`link:${l.id}:destination_url`,'Use a full https:// address.');});
      p.socials.forEach(s=>{if(s.url&&!HTTPS(s.url))add(`social:${s.id}:url`,'Use an https:// address or an @handle.');});
      p.socials.forEach(s=>{if(s.followers!==null&&(!Number.isSafeInteger(s.followers)||s.followers<0||s.followers>1e10))add(`social:${s.id}:followers`,'Use a non-negative whole number.');});
      if(!/^#[0-9a-fA-F]{6}$/.test(p.style.accent))add('p:style.accent','Use a six-digit colour such as #2563eb.');
      if(!p.public_preview.title.trim())add('p:public_preview.title','Enter the title link scanners see.');
      if(!p.public_preview.description.trim())add('p:public_preview.description','Enter a short description.');
      if(p.protection.geo.countries.some(c=>!/^[A-Z]{2}$/.test(c)))add('p:countries','Use two-letter country codes such as US, CA, GB.');
      for(const k of ['block_cidrs','strict_block_cidrs'])if(p.protection.ip_rules[k].some(c=>!validCIDR(c)))add('p:protection.ip_rules.'+k,'Use valid IPv4 or IPv6 CIDRs, one per line.');
      routesFor(p.id).forEach((r,i)=>{if(!/^[a-z0-9.-]+$/.test(r.host)||r.host.endsWith('.')||!r.host.includes('.')&&r.host!=='localhost')add(`route:${i}:host`,'Use a domain such as links.example.com (no https://).');
        else if(r.host==='holeacquisition.com'||r.host.endsWith('.holeacquisition.com'))add(`route:${i}:host`,'Use a separate bridge domain, not holeacquisition.com.');
        if(!/^\/(?:[a-zA-Z0-9._-]+(?:\/[a-zA-Z0-9._-]+)*)?$/.test(r.path))add(`route:${i}:path`,'Start with / and use letters, numbers, dots, dashes.');
        else if(/^\/(api|go|handoff|media|_next)(\/|$)/.test(r.path)||r.path.split('/').some(s=>s==='.'||s==='..'))add(`route:${i}:path`,'This path is reserved; pick another.');});}
    const seen={};st.draft.routes.forEach(r=>{const k=r.host+r.path;if(seen[k]){const i=routesFor(r.page_id).indexOf(r);errs[`${r.page_id}|route:${i}:path`]='Another page already uses this address.';}seen[k]=1;});
    return errs;}
  const errFor=(errs,key)=>st.showErrors?errs[`${st.pageId}|${key}`]:'';

  /* ── Draft edits ── */
  function setBind(bind,value){const p=page();if(!p)return;
    if(bind==='cfg:shared_domain'){st.draft.shared_domain=String(value||'').trim().toLowerCase()||null;return;}
    if(bind==='p:countries'){p.protection.geo.countries=[...new Set(String(value).toUpperCase().split(/[,;\s]+/).filter(Boolean))];return;}
    if(/^p:protection\.ip_rules\.(block_cidrs|strict_block_cidrs)$/.test(bind)){value=String(value).split(/[,;\s]+/).filter(Boolean);}
    const [kind,a,b]=bind.split(':');
    if(kind==='p'){if(a==='folder_id'||a==='source')value=value||null;const parts=a.split('.');let o=p;for(const k of parts.slice(0,-1))o=o[k];o[parts.at(-1)]=value;return;}
    if(kind==='link'){const l=p.links.find(x=>x.id===a);if(l)l[b]=value;return;}
    if(kind==='social'){const s=p.socials.find(x=>x.id===a);if(s)s[b]=value;return;}
    if(kind==='route'){const r=routesFor(p.id)[+a];if(r)r[b]=value;}}
  function getBind(bind){const p=page();if(!p)return undefined;const [kind,a,b]=bind.split(':');
    if(bind==='cfg:shared_domain')return st.draft?.shared_domain||'';
    if(bind==='p:countries')return p.protection.geo.countries.join(', ');
    if(kind==='p'){let o=p;for(const k of a.split('.'))o=o?.[k];return o;}
    if(kind==='link')return p.links.find(x=>x.id===a)?.[b];
    if(kind==='social')return p.socials.find(x=>x.id===a)?.[b];
    if(kind==='route')return routesFor(p.id)[+a]?.[b];}
  function move(list,id,delta){const i=list.findIndex(x=>x.id===id),j=i+delta;if(i<0||j<0||j>=list.length)return false;const [x]=list.splice(i,1);list.splice(j,0,x);return true;}

  /* ── Data ── */
  async function api(url,opt={}){try{const r=await fetch(url,{credentials:'same-origin',...opt});let body={};try{body=await r.json();}catch(e){}return {ok:r.ok,status:r.status,body};}
    catch(e){return {ok:false,status:0,body:{error:'The dashboard did not answer. Check your connection.'}};}}
  async function load(force){
    if(st.loading||(st.loaded&&!force))return;st.loading=true;render();
    const [status,accts,bonus]=await Promise.all([api('/api/bridge/status'),api('/api/accounts'),api('/api/bonus-channels')]);
    st.status=status.body||{};st.accounts=(accts.body?.accounts||[]).map(a=>({id:a.id,label:a.label||a.id,handle:a.ig_handle||''}))
      .concat((bonus.body?.accounts||[]).filter(a=>!a.archived).map(a=>({id:a.id,label:`${a.label} (bonus ${a.platform_label})`,handle:a.handle||''})));
    if(st.status.configured&&st.status.reachable!==false){const c=await api('/api/bridge/config');
      if(c.ok){st.saved=c.body;st.draft=clone(c.body);st.conflict=false;st.serverError='';if(!st.draft.pages.some(p=>p.id===st.pageId))st.pageId=st.draft.pages[0]?.id||null;}
      else st.serverError=c.body.error||`The bridge service answered ${c.status}.`;}
    st.loading=false;st.loaded=true;st.stats=null;render();loadDomains();loadNetwork();loadStats();}
  const insightContext=()=>({state:st,config:st.saved||st.draft,draft:st.draft,accounts:st.accounts,page:page()});
  function renderOverview(){const slot=$('.hfb-overview-slot');if(slot)slot.innerHTML=insights?.overview(insightContext())||'';}
  function openInsights(scope='all'){st.insightPage=scope;if(scope!=='all'&&!library?.visiblePages(insightContext()).some(p=>p.id===(scope==='current'?st.pageId:scope))){st.filterSource='all';st.filterFolders=[];}st.tab='stats';render();loadStats();$('#hfb-panel')?.scrollIntoView({block:'start',behavior:'smooth'});}
  async function loadStats(){if(!page())return;
    if(!st.status?.stats){st.stats={error:'Insights are not connected. The bridge statistics connection needs its server key.'};renderOverview();if(st.tab==='stats')renderPanel();return;}
    const range=insights?.dates(st)||{from:new Date(Date.now()-6*864e5).toISOString().slice(0,10),to:new Date().toISOString().slice(0,10)};
    st.insightError=insights?.validRange(range)||'';if(st.insightError){renderOverview();if(st.tab==='stats')renderPanel();return;}
    const key=range.from+'|'+range.to;if(st.statsFor===key&&st.stats)return;
    st.statsFor=key;st.stats={loading:true};renderOverview();if(st.tab==='stats')renderPanel();
    const r=await api(`/api/bridge/stats?from=${range.from}&to=${range.to}`);if(st.statsFor!==key)return;
    st.stats=r.ok?r.body:{error:r.body.error||'Insights are unavailable.'};if(r.ok)st.statsFetchedAt=Date.now();renderOverview();if(st.tab==='stats')renderPanel();}
  async function publish(){
    const errs=problems();st.showErrors=true;
    if(Object.keys(errs).length){const pid=Object.keys(errs)[0].split('|')[0];if(pid!==st.pageId){st.pageId=pid;}
      const key=Object.keys(errs).find(k=>k.startsWith(st.pageId+'|')).split('|')[1];st.tab=bindTab(key);
      render();$('.hfb-errors')?.focus();return;}
    if(st.publishing||st.uploads||st.conflict||!changeCount())return;
    st.publishing=true;render();
    const r=await api('/api/bridge/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({config:st.draft})});
    st.publishing=false;
    if(r.ok){st.saved=r.body;st.draft=clone(r.body);st.showErrors=false;st.undo=null;st.serverError='';st.stats=null;st.statsFor='';const status=await api('/api/bridge/status');if(status.ok)st.status=status.body;say('Bridge pages saved.');render();loadStats();return;}
    if(r.status===409){st.conflict=true;render();return;}
    st.serverError=r.body.error||'The bridge service could not save this.';render();$('.hfb-banner-msg')?.focus();}

  async function upload(target,file){
    if(st.publishing||st.uploads)return;
    const draft=st.draft,pid=st.pageId;st.uploads++;
    if(!/^image\/(png|jpeg|webp)$/.test(file.type)){st.uploads--;say('Use a PNG, JPEG or WebP image.','err');return;}
    if(file.size>8*1024*1024){st.uploads--;say('That image is over 8 MB.','err');return;}
    const btn=$(`[data-act="upload"][data-target="${CSS.escape(target)}"]`);if(btn){btn.disabled=true;btn.setAttribute('aria-busy','true');btn.classList.add('is-busy');}
    announce('Uploading image…');
    renderSavebar();
    const r=await api('/api/bridge/media',{method:'POST',headers:{'Content-Type':file.type},body:file});
    st.uploads--;if(st.draft!==draft){renderSavebar();return;}
    if(!r.ok){say(r.body.error||'Upload failed.','err');renderPanel();renderSavebar();return;}
    const p=st.draft.pages.find(pg=>pg.id===pid);if(!p){renderSavebar();return;}
    if(target==='banner')p.banner_path=r.body.path;else if(target==='photo')p.photo_path=r.body.path;else if(target==='preview')p.public_preview.image_path=r.body.path;
    else if(target.startsWith('link:')){const l=p.links.find(x=>x.id===target.slice(5));if(l)l.image_path=r.body.path;}
    render();announce('Image uploaded.');}

  /* ── Rendering ── */
  const live=()=>`<p class="hfb-live hf-sr" role="status" aria-live="polite"></p>`;
  function announce(m){const l=$('.hfb-live');if(!l)return;l.textContent='';setTimeout(()=>{l.textContent=m;},40);}
  const sw=(bind,on,label,hint)=>`<div class="hfb-switch-row"><div class="hfb-switch-text"><b id="sw-${esc(bind)}">${esc(label)}</b>${hint?`<small>${esc(hint)}</small>`:''}</div>
    <button type="button" class="hfb-switch" role="switch" aria-checked="${on?'true':'false'}" aria-labelledby="sw-${esc(bind)}" data-act="switch" data-bind="${esc(bind)}" data-fk="sw:${esc(bind)}"><span></span></button></div>`;
  const seg=(bind,value,opts,label)=>`<div class="hfb-seg" role="group" aria-label="${esc(label)}">${opts.map(([v,t])=>`<button type="button" aria-pressed="${v===value}" data-act="seg" data-bind="${esc(bind)}" data-value="${esc(v)}" data-fk="seg:${esc(bind)}:${esc(v)}">${esc(t)}</button>`).join('')}</div>`;
  function field(bind,label,{type='text',placeholder='',hint='',max=0,area=false,prefix='',errs={},mode=''}={}){
    const id='f-'+bind.replace(/[^a-z0-9]/gi,'-');const raw=getBind(bind)??'';const v=Array.isArray(raw)?raw.join('\n'):raw;const err=errFor(errs,bind);const desc=[hint?id+'-h':'',err?id+'-e':''].filter(Boolean).join(' ');
    const attrs=`id="${id}" data-bind="${esc(bind)}" data-fk="in:${esc(bind)}"${placeholder?` placeholder="${esc(placeholder)}"`:''}${max?` maxlength="${max}"`:''}${desc?` aria-describedby="${desc}"`:''}${err?' aria-invalid="true"':''}${mode?` inputmode="${mode}"`:''}`;
    const control=area?`<textarea ${attrs} rows="3">${esc(v)}</textarea>`:`<input type="${type}" ${attrs} value="${esc(v)}" autocomplete="off" spellcheck="${type==='text'?'true':'false'}">`;
    return `<div class="hfb-field"><label for="${id}">${esc(label)}</label>${prefix?`<div class="hfb-affix"><span aria-hidden="true">${esc(prefix)}</span>${control}</div>`:control}
      ${max&&area?`<small class="hfb-count" data-count="${esc(bind)}">${String(v).length}/${max}</small>`:''}${hint?`<small class="hfb-hint" id="${id}-h">${esc(hint)}</small>`:''}${err?`<small class="hfb-err" id="${id}-e">${ic('alert',14)} ${esc(err)}</small>`:''}</div>`;}

  function render(){
    root.setAttribute('aria-busy',String(st.loading||st.publishing));
    const fk=document.activeElement&&root.contains(document.activeElement)?document.activeElement.dataset.fk:null;
    if(!st.loaded&&st.loading){root.innerHTML=`<div class="hfb-skeleton" aria-busy="true"><div></div><div></div><div></div></div>`;return;}
    const s=st.status||{};
    if(!s.configured||s.reachable===false||st.serverError&&!st.draft){root.innerHTML=offline(s);head();return;}
    const p=page();
    root.innerHTML=`${live()}${s.preview?'<div class="hfb-banner-msg"><div><b>Local test preview</b><span>Saves affect synthetic data only.</span></div></div>':''}${s.healthy===false?'<div class="hfb-banner-msg is-warn" role="status"><div><b>Protection setup is incomplete.</b><span>The bridge is reachable, but required checks are not ready yet.</span></div></div>':''}${st.conflict?`<div class="hfb-banner-msg is-warn" tabindex="-1" role="alert">${ic('alert')}<div><b>Someone published these pages after you opened them.</b><span>Load the latest version, then redo your edits.</span></div><button class="btn small" data-act="reload">Load latest</button></div>`:''}
      ${st.serverError?`<div class="hfb-banner-msg is-bad" tabindex="-1" role="alert">${ic('alert')}<div><b>Not published.</b><span>${esc(st.serverError)}</span></div></div>`:''}
      <div class="hfb-overview-slot">${insights?.overview(insightContext())||''}</div>
      <div class="hfb-pages" role="listbox" aria-label="Bridge pages">${st.draft.pages.map(pg=>pageChip(pg)).join('')}
        <button type="button" class="hfb-page-add" data-act="new-page" data-fk="new-page">${ic('plus',16)} New page</button></div>
      ${p?`<div class="hfb-grid${st.tab==='stats'?' is-insights':''}"><div class="hfb-main">
        <div class="hfb-tabsrow"><div class="hf-subtabs hfb-tabs" role="tablist" aria-label="Editor sections">${TABS.map(([k,t])=>`<button role="tab" id="hfbt-${k}" aria-selected="${st.tab===k}" aria-controls="hfb-panel" class="${st.tab===k?'on':''}" data-act="tab" data-tab="${k}" data-fk="tab:${k}" tabindex="${st.tab===k?0:-1}">${t}</button>`).join('')}</div>
          <button type="button" class="btn small ghost hfb-preview-open" data-act="preview-open">${ic('phone',15)} Preview</button></div>
        <div id="hfb-panel" role="tabpanel" aria-labelledby="hfbt-${st.tab}" class="hfb-panel"></div>
        <div class="hfb-savebar-slot"></div></div>
        <aside class="hfb-aside" aria-label="Live preview"><div class="hfb-preview"></div></aside></div>`:`<div class="hf-card hf-empty">No pages yet. Create the first one with “New page”.</div>`}
      <dialog class="hfb-dialog" id="hfbDialog"></dialog><input type="file" class="hf-hide" id="hfbFile" accept="image/png,image/jpeg,image/webp">`;
    if(p){renderPanel();renderPreview();renderSavebar();}
    if(st.publishing||st.loading)$$('input,textarea,select,button').forEach(el=>{el.disabled=true;});
    head();
    if(fk){const el=root.querySelector(`[data-fk="${CSS.escape(fk)}"]`);if(el)el.focus();}}
  function offline(s){
    const why=!s.configured?`<p>Add the bridge service’s keys to the dashboard’s <code>.env</code> on the VPS, then restart <code>reels-dash</code>:</p>
      <ul class="hfb-envlist"><li><code>BRIDGE_ADMIN_URL</code> <span>where the bridge runs (default <code>http://127.0.0.1:8788</code>)</span></li><li><code>BRIDGE_ADMIN_TOKEN</code> <span>its admin token</span></li><li><code>BRIDGE_STATS_TOKEN</code> <span>its stats token</span></li></ul>`
      :`<p>${esc(st.serverError||s.error||'The bridge service did not answer.')}</p>`;
    return `${live()}<div class="hf-card hfb-offline"><span class="hfb-offline-ic" aria-hidden="true">${ic('link',22)}</span><div><h3>${s.configured?'Bridge service unreachable':'Connect the bridge service'}</h3>${why}
      <button class="btn small ghost" data-act="reload">${ic('check',14)} Check again</button></div></div>`;}
  function pageChip(pg){
    const acct=account(pg.account_id),routes=routesFor(pg.id),on=pg.id===st.pageId;
    const state=!pg.enabled?['off','Off']:!routes.length?['setup','No address']:routes.every(isLocal)?['setup','Local']:['live','Configured'];
    return `<button type="button" role="option" aria-selected="${on}" class="hfb-page${on?' on':''}" data-act="pick" data-id="${esc(pg.id)}" data-fk="pick:${esc(pg.id)}">
      <img src="${esc(fileURL(pg.photo_path))}" alt="" width="32" height="32" loading="lazy"><span class="hfb-page-text"><b>${esc(pg.name)}</b><small>${esc(acct?acct.label:pg.account_id)} · ${pg.links.length} link${pg.links.length===1?'':'s'}</small></span>
      <span class="hfb-dot is-${state[0]}">${esc(state[1])}</span></button>`;}
  function head(){
    const actions=document.querySelector('#s-bridge .hf-head-actions');if(!actions)return;
    const p=page();actions.innerHTML=p?`<button class="btn small ghost" type="button" data-hfb="insights">${ic('eye',14)} Insights</button><button class="btn small ghost" type="button" data-hfb="copy">${ic('copy',14)} Copy links</button>`:'';
    const b=actions.querySelector('[data-hfb="copy"]');if(b)b.onclick=()=>copyLinks(b);
    const stats=actions.querySelector('[data-hfb="insights"]');if(stats)stats.onclick=()=>openInsights('all');}
  async function copyLinks(btn,pageId=st.pageId){const urls=(st.saved?.routes||[]).filter(r=>r.page_id===pageId&&!isLocal(r)).map(r=>`https://${r.host}${r.path}`);
    if(!urls.length){say('Assign and publish an address in Domains first.','err');st.tab='domains';render();return;}
    let ok=false;try{await navigator.clipboard.writeText(urls.join('\n'));ok=true;}catch(e){}
    say(ok?`Copied ${urls.length} link${urls.length>1?'s':''}.`:'Copy failed. Select the address in Protection.',ok?'ok':'err');
    if(ok&&btn){const o=btn.innerHTML;btn.innerHTML=ic('check',14)+' Copied';setTimeout(()=>{btn.innerHTML=o;},1600);}}

  function renderSavebar(){const slot=$('.hfb-savebar-slot');if(!slot)return;const n=changeCount();
    const undo=st.undo?`<span class="hfb-undo">Removed “${esc(st.undo.label)}”. <button type="button" class="hfb-linkbtn" data-act="undo">Undo</button></span>`:'';
    const text=undo||`<b>${n}</b> unpublished change${n===1?'':'s'}`;
    // Keep action buttons alive when a field blurs onto Publish. Replacing the bar here loses that first click.
    if((n||st.undo)&&slot.querySelector('.hfb-savebar')){
      const info=slot.querySelector('.hfb-savebar-text');if(info.innerHTML!==text)info.innerHTML=text;
      slot.querySelector('[data-act="discard"]').disabled=!n||st.publishing||!!st.uploads;
      const button=slot.querySelector('[data-act="publish"]'),badge=button.querySelector('.hfb-badge');
      button.disabled=!n||st.publishing||!!st.uploads||st.conflict;
      const label=st.publishing?'Publishing…':st.uploads?'Uploading…':'Publish';
      if(badge){button.firstChild.nodeValue=label+' ';badge.textContent=n;badge.hidden=st.publishing||!!st.uploads;}
      else if(button.textContent!==label)button.textContent=label;
      return;
    }
    slot.innerHTML=n||st.undo?`<div class="hfb-savebar" role="region" aria-label="Unpublished changes">
      <span class="hfb-savebar-text">${text}</span>
      <span class="hfb-savebar-actions"><button type="button" class="btn small ghost" data-act="discard"${n?'':' disabled'}>Discard</button>
      <button type="button" class="btn small hfb-publish" data-act="publish"${n&&!st.publishing&&!st.uploads&&!st.conflict?'':' disabled'}${st.publishing?' aria-busy="true"':''}>${st.publishing?'Publishing…':st.uploads?'Uploading…':`Publish <span class="hfb-badge">${n}</span>`}</button></span></div>`:'';}

  function renderPanel(){const el=$('#hfb-panel');const p=page();if(!el||!p)return;
    const errs=problems();
    const list=st.showErrors?Object.entries(errs).filter(([k])=>k.startsWith(p.id+'|')):[];
    const summary=list.length?`<div class="hfb-errors" tabindex="-1" role="alert"><b>${list.length} thing${list.length>1?'s':''} to fix before publishing</b><ul>${list.map(([k,m])=>`<li><button type="button" class="hfb-linkbtn" data-act="goto" data-key="${esc(k.split('|')[1])}">${esc(m)}</button></li>`).join('')}</ul></div>`:'';
    el.innerHTML=summary+({profile:profilePanel,links:linksPanel,style:stylePanel,protection:protectionPanel,domains:domainsPanel,stats:statsPanel}[st.tab]||profilePanel)(p,errs);}

  function profilePanel(p,errs){
    const counted=p.socials.filter(s=>s.visible&&s.followers>0),total=counted.reduce((a,s)=>a+s.followers,0);
    return `<div class="hf-card"><div class="hf-card-head"><div><h3>Header</h3><p>The banner and photo visitors see first.</p></div></div>
      <div class="hfb-banner${p.banner_path?'':' is-empty'}">${p.banner_path?`<img src="${esc(fileURL(p.banner_path))}" alt="Current banner">`:`<span>${ic('image',22)} 3:1 banner, at least 1200 × 400</span>`}
        <div class="hfb-banner-actions"><button type="button" class="btn small" data-act="upload" data-target="banner" data-fk="up:banner">
          ${ic('image',14)} ${p.banner_path?'Replace':'Upload'} banner</button>${p.banner_path?'<button type="button" class="btn small ghost" data-act="remove-image" data-target="banner">Remove</button>':''}</div></div>
      <div class="hfb-avatar-row"><img src="${esc(fileURL(p.photo_path))}" alt="Profile photo" width="76" height="76"><div><b>Profile photo</b><small>Square image; it appears as a circle.</small><button type="button" class="btn small ghost" data-act="upload" data-target="photo" data-fk="up:photo">${ic('image',14)} Change photo</button></div></div>
      ${sw('p:style.avatar_overlap',p.style.avatar_overlap,'Avatar overlaps banner','Turn off to stack the avatar below the banner.')}
      <div class="hfb-fields two">${field('p:name','Display name',{max:80,errs})}${field('p:handle','Username',{prefix:'@',max:80,errs})}</div>
      ${field('p:bio','Bio',{area:true,max:300,placeholder:'A short introduction.',errs})}
      <div class="hfb-field"><label for="hfb-account">Marketing account</label><select id="hfb-account" data-bind="p:account_id" data-fk="in:p:account_id">${[...st.accounts,...(account(p.account_id)?[]:[{id:p.account_id,label:p.account_id}])].map(a=>`<option value="${esc(a.id)}"${a.id===p.account_id?' selected':''}>${esc(a.label)}</option>`).join('')}</select><small class="hfb-hint">Visits and clicks are attributed to this account.</small></div>
      <div class="hfb-fields two"><div class="hfb-field"><label for="hfb-page-folder">Folder</label><select id="hfb-page-folder" data-bind="p:folder_id"><option value="">Unfiled</option>${(st.draft.folders||[]).map(f=>`<option value="${esc(f.id)}"${p.folder_id===f.id?' selected':''}>${esc(f.name)}</option>`).join('')}</select><button type="button" class="hfb-linkbtn" data-act="folders-open">Manage folders</button></div>
      <div class="hfb-field"><label for="hfb-page-source">Page source</label><select id="hfb-page-source" data-bind="p:source"><option value="">Linked account default</option>${(library?.sources||[]).map(([v,label])=>`<option value="${v}"${p.source===v?' selected':''}>${label}</option>`).join('')}</select><small class="hfb-hint">Organizes this page. Insights traffic sources still use visitor information.</small></div></div>
      </div><div class="hf-card"><div class="hf-card-head"><div><h3>Social profiles</h3><p>Icons under the bio. ${compact(total)} total followers across visible profiles.</p></div></div>
      <div class="hfb-items">${p.socials.map((s,i)=>socialEditor(s,i,p,errs)).join('')||'<p class="hfb-empty-note">Add your first social profile.</p>'}</div>
      <button type="button" class="hfb-add" data-act="add-social"${p.socials.length>=12?' disabled':''}>${ic('plus',16)} Add social profile</button></div>`;
  }
  function itemTools(kind,item,i,list){
    const label=kind==='link'?item.title:PLABEL[item.platform];
    return `<div class="hfb-item-tools"><span class="hfb-grip" draggable="true" title="Drag to reorder; arrow buttons also work">${ic('grip',16)}</span>
      <button type="button" class="hfb-iconbtn${item.visible?'':' is-muted'}" data-act="visibility" data-kind="${kind}" data-id="${esc(item.id)}" aria-label="${item.visible?'Hide':'Show'} ${esc(label)}" aria-pressed="${item.visible}">${ic(item.visible?'eye':'eyeoff',17)}</button>
      <span class="hfb-tool-space"></span><button type="button" class="hfb-iconbtn" data-act="move" data-kind="${kind}" data-id="${esc(item.id)}" data-delta="-1" data-fk="up:${esc(item.id)}" aria-label="Move ${esc(label)} up"${i===0?' disabled':''}>${ic('up',16)}</button>
      <button type="button" class="hfb-iconbtn" data-act="move" data-kind="${kind}" data-id="${esc(item.id)}" data-delta="1" data-fk="down:${esc(item.id)}" aria-label="Move ${esc(label)} down"${i===list.length-1?' disabled':''}>${ic('down',16)}</button>
      <button type="button" class="hfb-iconbtn is-danger" data-act="delete-item" data-kind="${kind}" data-id="${esc(item.id)}" aria-label="Remove ${esc(label)}">${ic('trash',17)}</button></div>`;
  }
  function socialEditor(s,i,p,errs){
    return `<div class="hfb-item${s.visible?'':' is-hidden'}" data-item="social" data-id="${esc(s.id)}">${itemTools('social',s,i,p.socials)}
      <div class="hfb-fields social"><div class="hfb-field"><label for="platform-${esc(s.id)}">Platform</label><div class="hfb-select-icon">${ic(s.platform,20)}<select id="platform-${esc(s.id)}" data-bind="social:${esc(s.id)}:platform" data-fk="platform:${esc(s.id)}">${PLATFORMS.map(([key,label])=>`<option value="${key}"${key===s.platform?' selected':''}>${label}</option>`).join('')}</select></div></div>
      ${field(`social:${s.id}:followers`,'Followers',{type:'number',placeholder:'Optional',mode:'numeric',errs})}</div>
      ${field(`social:${s.id}:url`,'Profile URL or @handle',{placeholder:s.platform==='website'?'https://example.com':'@your.handle',errs})}</div>`;
  }
  function linksPanel(p,errs){
    return `<div class="hf-card"><div class="hf-card-head"><div><h3>Destination links</h3><p>Add image cards or buttons. Drag or use the arrows to change their order.</p></div><span class="hfb-counter">${p.links.length}/24</span></div>
      <div class="hfb-items">${p.links.map((l,i)=>`<div class="hfb-item${l.visible?'':' is-hidden'}" data-item="link" data-id="${esc(l.id)}">
        ${itemTools('link',l,i,p.links)}${field(`link:${l.id}:title`,'Link title',{max:120,errs})}${field(`link:${l.id}:destination_url`,'Destination URL',{type:'url',placeholder:'https://...',hint:'Leave empty to show a disabled “Coming soon” card.',errs})}
        <div class="hfb-link-image">${l.image_path?`<img src="${esc(fileURL(l.image_path))}" alt="${esc(l.title)}" width="160" height="80">`:`<span>${ic('image',24)}<small>Button without an image</small></span>`}
          <div><button type="button" class="btn small ghost" data-act="upload" data-target="link:${esc(l.id)}">${ic('image',14)} ${l.image_path?'Replace':'Add'} image</button>${l.image_path?`<button type="button" class="hfb-linkbtn" data-act="remove-image" data-target="link:${esc(l.id)}">Remove image</button>`:''}</div></div>
        ${sw(`link:${l.id}:adult`,l.adult,'18+ confirmation','Visitors confirm their age before following this link.')}</div>`).join('')||'<p class="hfb-empty-note">No destination links yet.</p>'}</div>
      <button type="button" class="hfb-add" data-act="add-link"${p.links.length>=24?' disabled':''}>${ic('plus',16)} Add link</button></div>`;
  }
  function stylePanel(p,errs){
    return `<div class="hf-card"><div class="hf-card-head"><div><h3>Page appearance</h3><p>The public page has its own style. The editor keeps your Marketing theme.</p></div></div>
      <label class="hfb-label">Theme</label>${seg('p:style.theme',p.style.theme,[['light','Light'],['dark','Dark']],'Page theme')}
      <label class="hfb-label">Accent colour</label><div class="hfb-swatches">${ACCENTS.map(([hex,label])=>`<button type="button" class="hfb-swatch${p.style.accent===hex?' on':''}" style="--swatch:${hex}" aria-label="${label}" aria-pressed="${p.style.accent===hex}" data-act="seg" data-bind="p:style.accent" data-value="${hex}">${p.style.accent===hex?ic('check',16):''}</button>`).join('')}
      <label class="hfb-custom-colour" title="Custom colour"><input type="color" value="${/^#[0-9a-f]{6}$/i.test(p.style.accent)?p.style.accent:'#2563eb'}" data-bind="p:style.accent" aria-label="Custom accent colour">${ic('plus',16)}</label></div>
      ${field('p:style.accent','Hex colour',{max:7,errs})}${sw('p:style.avatar_overlap',p.style.avatar_overlap,'Avatar overlaps banner')}
      ${sw('p:style.show_followers',p.style.show_followers,'Show total followers','Use the follower counts entered on Profile.')}</div>`;
  }
  function protectionPanel(p,errs){
    const ip=p.protection.ip_check;
    return `<div class="hf-card"><div class="hf-card-head"><div><h3>Page access</h3><p>Controls for this account’s bridge page.</p></div></div>
      ${sw('p:enabled',p.enabled,'Page enabled','Turning this off makes the saved public page unavailable.')}
      ${sw('p:protection.human_check',p.protection.human_check,'Human Check','Cloudflare Turnstile verifies visitors before protected content appears.')}
      ${p.deeplink.mode==='direct'?'<p class="hfb-hint"><b>18+ age check: Required</b> for Straight to link mode.</p>':sw('p:protection.age_check',p.protection.age_check===true,'18+ age check','Ask visitors to confirm they are 18 or older before opening any link card.')}
      ${sw('p:protection.crawler_blocking',p.protection.crawler_blocking,'Protect link cards from crawlers','Recognized crawlers receive the public preview; protected redirects are unavailable to them.')}
      <label class="hfb-label">IP Check</label>${seg('p:protection.ip_check',ip,[['off','Off'],['standard','Standard'],['strict','Strict']],'IP Check')}
      <p class="hfb-hint">Standard blocks detected VPNs, proxies, Tor and other anonymous connections when network intelligence is connected. Strict also blocks hosting networks and applies your extra IP rules.</p>
      ${library?.protectionSummary(p)||''}
      ${ip!=='off'?`<details class="hfb-details"><summary>IP rules</summary>${field('p:protection.ip_rules.block_cidrs','IP blocklist',{area:true,placeholder:'192.0.2.0/24',hint:'IPv4 or IPv6 CIDRs, one per line.',errs})}
        ${ip==='strict'?`${field('p:protection.ip_rules.strict_block_cidrs','Extra Strict blocklist',{area:true,errs})}${sw('p:protection.ip_rules.strict_block_unknown_country',p.protection.ip_rules.strict_block_unknown_country,'Block unknown countries in Strict mode')}${sw('p:protection.ip_rules.block_tor',p.protection.ip_rules.block_tor,'Block Tor in Strict mode')}`:''}</details>`:''}
      </div>${library?.networkPanel(st.network,st.networkBusy,st.networkError)||''}<div class="hf-card"><div class="hf-card-head"><div><h3>Browser escape</h3><p>How visitors continue from Instagram’s browser.</p></div></div>
      <div class="hfb-options">${ESCAPE.map(([value,label,hint])=>`<button type="button" class="hfb-option${value===p.deeplink.mode?' on':''}" aria-pressed="${value===p.deeplink.mode}" data-act="seg" data-bind="p:deeplink.mode" data-value="${value}"><span class="hfb-radio"></span><span><b>${label}</b><small>${hint}</small></span></button>`).join('')}</div></div>
      <div class="hf-card"><div class="hf-card-head"><div><h3>Country access</h3><p>Country checks use the visitor’s IP location supplied by Cloudflare.</p></div></div>
      ${seg('p:protection.geo.mode',p.protection.geo.mode,[['off','Off'],['block','Block countries'],['allow','Allow only']],'Country access')}
      ${p.protection.geo.mode!=='off'?`<button type="button" class="hfb-country-open" id="hfbCountryPicker" data-act="country-picker" aria-haspopup="dialog">${ic('globe',18)}<span>Select countries to ${p.protection.geo.mode==='allow'?'allow':'block'}<small data-country-summary>${p.protection.geo.countries.length} selected</small></span>${ic('chevron',16)}</button>
      <p class="hfb-hint">Applies to the whole page and its protected redirects. Your choices stay in the draft until Publish.</p>
      <details class="hfb-details"${errFor(errs,'p:countries')?' open':''}><summary>Edit country codes</summary>${field('p:countries','Country codes',{placeholder:'US, CA, GB',hint:'Two-letter country codes, separated by commas.',errs})}</details><label class="hfb-label">When the country is unknown</label>${seg('p:protection.geo.unknown',p.protection.geo.unknown,[['allow','Allow'],['block','Block']],'Unknown country')}`:''}</div>
      <div class="hf-card"><div class="hf-card-head"><div><h3>Public preview</h3><p>The title, description and optional image that link scanners can read.</p></div></div>
      ${field('p:public_preview.title','Preview title',{max:200,errs})}${field('p:public_preview.description','Preview description',{area:true,max:500,errs})}
      <div class="hfb-link-image">${p.public_preview.image_path?`<img src="${esc(fileURL(p.public_preview.image_path))}" alt="Public preview image" width="160" height="80">`:`<span>${ic('globe',24)}<small>No public preview image</small></span>`}<div><button type="button" class="btn small ghost" data-act="upload" data-target="preview">${ic('image',14)} ${p.public_preview.image_path?'Replace':'Add'} image</button>${p.public_preview.image_path?'<button type="button" class="hfb-linkbtn" data-act="remove-image" data-target="preview">Remove image</button>':''}</div></div>
      <p class="hfb-hint">Everything in this preview is public, including its image.</p></div>
      <div class="hf-card"><div class="hf-card-head"><div><h3>Page addresses</h3><p>Add a domain and path for this profile. Saving an address does not configure its DNS.</p></div></div>
      ${routesFor(p.id).map((r,i)=>`<div class="hfb-route"><div class="hfb-fields two">${field(`route:${i}:host`,'Domain',{placeholder:'links.example.com',errs})}${field(`route:${i}:path`,'Path',{placeholder:'/',errs})}</div><button type="button" class="hfb-iconbtn is-danger" data-act="remove-route" data-index="${i}" aria-label="Remove address ${i+1}">${ic('trash',17)}</button></div>`).join('')||'<p class="hfb-empty-note">No address is assigned yet.</p>'}
      <button type="button" class="hfb-add" data-act="add-route">${ic('plus',16)} Add address</button></div>
      <div class="hf-card hfb-danger-zone"><div><h3>Remove this page</h3><p>Removes this page and its addresses from the draft. Recorded stats are kept.</p></div><button type="button" class="btn small ghost" data-act="delete-page"${st.draft.pages.length===1?' disabled':''}>Remove page</button></div>`;
  }
  async function loadDomains(){const r=await api('/api/bridge/domains');st.domains=r.ok?r.body:{error:r.body.error||'Domain setup is unavailable.'};if(st.tab==='domains')renderPanel();}
  async function loadNetwork(){const r=await api('/api/bridge/network');st.network=r.ok?r.body:null;st.networkError=r.ok?'':r.body.error||'Network intelligence is unavailable.';if(st.tab==='protection')renderPanel();}
  async function networkAction(form){
    if(st.networkBusy)return;
    if(!st.network||!Number.isSafeInteger(st.network.revision)){await loadNetwork();if(!st.network||!Number.isSafeInteger(st.network.revision))return;}
    let body={action:'test'};
    if(form){const data=new FormData(form),settings={revision:st.network.revision,enabled:data.has('enabled'),fail_closed:data.has('fail_closed')};
      const key=String(data.get('api_key')||'').trim();if(data.has('remove_key'))settings.api_key='';else if(key)settings.api_key=key;
      body={settings};form.querySelector('[name="api_key"]').value='';}
    st.networkBusy=true;st.networkError='';renderPanel();
    let r=await api('/api/bridge/network',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(r.ok){st.network=r.body.connection||r.body;if(form&&st.network.enabled){r=await api('/api/bridge/network',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'test'})});}}
    if(r.body.connection)st.network=r.body.connection;else if(r.ok)st.network=r.body;
    if(!r.ok)st.networkError=r.status===409?'Connection settings changed. Refreshing them; try again.':r.body.error||'Network check failed. Try again later.';
    if(r.status===409){const fresh=await api('/api/bridge/network');if(fresh.ok)st.network=fresh.body;}
    const status=await api('/api/bridge/status');if(status.ok)st.status=status.body;
    st.networkBusy=false;render();announce(r.ok?'Network connection checked.':'Network connection needs attention.');
  }
  function validDomain(value){return typeof value==='string'&&value.length<=253&&value.includes('.')&&value.split('.').every(label=>/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))&&value!=='holeacquisition.com'&&!value.endsWith('.holeacquisition.com');}
  function applyDomain(value){const host=String(value||'').trim().toLowerCase();if(!validDomain(host)){st.domainError='Enter a valid creator domain without https:// or a path.';st.tab='domains';render();return;}
    if(st.draft.pages.some(p=>st.draft.routes.some(r=>r.host===host&&r.path==='/'+p.id&&r.page_id!==p.id))){st.domainError='An /ID address is already assigned to another page. Edit that page address first.';render();return;}
    st.draft.shared_domain=host;for(const p of st.draft.pages)if(!st.draft.routes.some(r=>r.host===host&&r.path==='/'+p.id&&r.page_id===p.id))st.draft.routes.push({host,path:'/'+p.id,page_id:p.id});
    st.domainError='';render();announce('Shared-domain addresses added to the draft. Publish to save them.');}
  async function domainSubmit(form){if(st.domainBusy)return;const kind=form.dataset.hfbForm,values=new FormData(form);let path,body;
    if(kind==='cloudflare'){path='/api/bridge/cloudflare';body={token:values.get('token'),account_id:values.get('account_id')};}
    else if(kind==='connect-domain'){path='/api/bridge/domains/connect';body={hostname:values.get('hostname'),zone_name:values.get('zone_name'),replace_existing:values.has('replace_existing')};}
    else if(kind==='turnstile'){path='/api/bridge/turnstile';body={site_key:values.get('site_key'),secret_key:values.get('secret_key')};}
    else return;
    // Credentials are used only for this HTTPS request and are never put in the draft configuration.
    form.querySelectorAll('input[type="password"]').forEach(input=>{input.value='';});
    st.domainBusy=true;st.domainError='';renderPanel();
    const r=await api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});body=null;st.domainBusy=false;
    if(!r.ok){st.domainError=r.body.error||'The connection could not be completed.';renderPanel();return;}
    if(kind==='connect-domain')applyDomain(r.body.hostname);
    await loadDomains();if(kind==='turnstile'||kind==='connect-domain'){const status=await api('/api/bridge/status');if(status.ok)st.status=status.body;render();}
    say(kind==='cloudflare'?'Cloudflare connected.':kind==='turnstile'?'Human Check keys saved.':'Domain setup prepared. Publish your page addresses when ready.');}
  async function checkDomain(host){if(st.domainBusy)return;st.domainBusy=true;st.domainError='';renderPanel();const r=await api('/api/bridge/domains/check?hostname='+encodeURIComponent(host));st.domainBusy=false;if(!r.ok)st.domainError=r.body.error||'Domain check failed.';await loadDomains();}
  function domainsPanel(p,errs){const s=st.domains||{},busy=st.domainBusy?' disabled':'',statusLabel=d=>d.status==='ready'?'Connected':d.status==='nameservers'?'Change nameservers':'Preparing HTTPS';
    return `${st.domainError?`<div class="hfb-errors" role="alert">${esc(st.domainError)}</div>`:''}
      <div class="hf-card"><div class="hf-card-head"><div><h3>Shared domain</h3><p>One domain for all your pages, each at its own /ID address.</p></div></div>
        ${field('cfg:shared_domain','Shared domain',{placeholder:'scarlettrose.com',hint:'New pages automatically get https://your-domain/ID. You can also assign a different domain to an individual page.',errs})}
        <button type="button" class="btn small" data-act="apply-domain">Assign /ID addresses</button>
        ${st.draft.shared_domain?`<p class="hfb-domain-url">This page: <code>https://${esc(st.draft.shared_domain)}/${esc(p.id)}</code></p>`:''}
        <p class="hfb-hint">Addresses stay in your draft until Publish. Domain connection below configures DNS and the web server separately.</p></div>
      <div class="hf-card"><div class="hf-card-head"><div><h3>Connect a custom domain</h3><p>${s.origin_ip?'Points to your server at '+esc(s.origin_ip)+'.':'Loading server connection…'}</p></div><span class="hfb-domain-state${s.configured?' is-ready':''}">${s.configured?'Cloudflare connected':'Connect Cloudflare once'}</span></div>
        ${s.error?`<p role="alert">${esc(s.error)}</p><button type="button" class="btn small ghost" data-act="domain-retry">Try again</button>`:`
        <details class="hfb-details"${s.configured?'':' open'}><summary>${s.configured?'Update Cloudflare connection':'One-time Cloudflare connection'}</summary><form data-hfb-form="cloudflare">
          <div class="hfb-field"><label for="hfb-cf-token">Cloudflare API token</label><input id="hfb-cf-token" name="token" type="password" autocomplete="new-password" required placeholder="Paste once; stored only on the server"></div>
          <div class="hfb-field"><label for="hfb-cf-account">Cloudflare account ID</label><input id="hfb-cf-account" name="account_id" value="${esc(s.account_id||'')}" maxlength="32" placeholder="Needed for new zones and automatic Human Check"></div>
          <p class="hfb-hint">In My Profile → API Tokens, create one custom user token with Zone → Zone → Edit, Zone → DNS → Edit, Zone → Zone Settings → Edit and Account → Turnstile → Edit. Zone Edit includes Read. Put all permissions on that same token, then paste its complete secret here. Account API tokens cannot automatically set up Human Check. <a href="https://dash.cloudflare.com/profile/api-tokens" target="_blank" rel="noopener noreferrer">Create user token in Cloudflare ↗</a></p>
          <p class="hfb-hint">If you restrict the token by IP address, allow this server${s.origin_ip?' ('+esc(s.origin_ip)+')':''}; Cloudflare requests come from the server.</p>
          <button type="submit" class="btn small"${busy}>${st.domainBusy?'Connecting…':'Connect Cloudflare'}</button></form></details>
        <form data-hfb-form="connect-domain" class="hfb-domain-form"><div class="hfb-field"><label for="hfb-domain-host">Domain to connect</label><input id="hfb-domain-host" name="hostname" value="${esc(st.draft.shared_domain||'')}" placeholder="scarlettrose.com" required></div>
          <details class="hfb-details"><summary>Using a subdomain?</summary><div class="hfb-field"><label for="hfb-domain-zone">Registered parent domain</label><input id="hfb-domain-zone" name="zone_name" placeholder="example.com for links.example.com"></div></details>
          <label class="hfb-check-row"><input type="checkbox" name="replace_existing"><span>Replace existing website records for this hostname</span></label>
          <p class="hfb-hint">Connect creates a proxied DNS record, sets Full (strict) TLS and geolocation for the Cloudflare zone, and adds this hostname to the web server. Existing email records in the zone are kept.</p>
          <button type="submit" class="btn small"${busy||!s.configured||!s.automatic_server?' disabled':''}>${st.domainBusy?'Working…':'Connect domain'}</button>
          ${s.automatic_server?'':'<p class="hfb-hint">Automatic server configuration is available on the deployed VPS.</p>'}</form>`}
      </div>
      ${(s.domains||[]).map(d=>`<div class="hf-card hfb-connected-domain"><div class="hf-card-head"><div><h3>${esc(d.hostname)}</h3><p>${statusLabel(d)}</p></div><button type="button" class="btn small ghost" data-act="domain-check" data-host="${esc(d.hostname)}"${busy}>Check connection</button></div>
        <div class="hfb-domain-checks"><span>${d.dns_configured?'✓':'○'} DNS</span><span>${d.server_configured?'✓':'○'} Server</span><span>${d.tls_ready?'✓':'○'} HTTPS</span><span>${d.turnstile_ready?'✓':'○'} Human Check</span></div>
        ${d.status==='nameservers'?`<p class="hfb-hint">At your registrar, replace the domain’s nameservers with:</p><ul class="hfb-nameservers">${(d.nameservers||[]).map(ns=>`<li><code>${esc(ns)}</code></li>`).join('')}</ul><p class="hfb-hint">This is a one-time step for this domain. Review existing email/TXT records before moving an existing domain to a new Cloudflare zone.</p>`:''}
        ${d.error?`<p role="alert" class="hfb-err">${esc(d.error)}</p>`:''}${!d.turnstile_ready?'<p class="hfb-hint">Human Check still needs its keys or Account Turnstile Edit permission.</p>':''}</div>`).join('')}
      <div class="hf-card"><details class="hfb-details"><summary>${s.turnstile_ready?'Update Human Check keys':'Set Human Check keys manually'}</summary><form data-hfb-form="turnstile"><p class="hfb-hint">Only needed if automatic widget setup is unavailable. Add your domains to the widget’s hostname list.</p>
        <div class="hfb-field"><label for="hfb-site-key">Turnstile site key</label><input id="hfb-site-key" name="site_key" required autocomplete="off"></div><div class="hfb-field"><label for="hfb-secret-key">Turnstile secret key</label><input id="hfb-secret-key" name="secret_key" type="password" required autocomplete="new-password"></div><button type="submit" class="btn small"${busy||!s.automatic_server?' disabled':''}>Save Human Check keys</button></form></details></div>
      <div class="hf-card"><div class="hf-card-head"><div><h3>This page’s addresses</h3><p>Use /${esc(p.id)} or choose a custom path.</p></div></div>
        ${routesFor(p.id).map((r,i)=>`<div class="hfb-route"><div class="hfb-fields two">${field(`route:${i}:host`,'Domain',{errs})}${field(`route:${i}:path`,'Path',{errs})}</div><button type="button" class="hfb-iconbtn is-danger" data-act="remove-route" data-index="${i}" aria-label="Remove address ${i+1}">${ic('trash',17)}</button></div>`).join('')||'<p class="hfb-empty-note">Assign a shared domain above or add an address.</p>'}
        <button type="button" class="hfb-add" data-act="add-route">${ic('plus',16)} Add address</button></div>`;
  }
  function statsPanel(p){
    if(insights)return insights.panel(insightContext());
    const ranges=`<div class="hfb-stats-head"><h3>Page activity</h3><div class="hfb-seg" role="group" aria-label="Stats period">${[7,30,90].map(n=>`<button type="button" data-act="range" data-range="${n}" aria-pressed="${n===st.range}">${n} days</button>`).join('')}</div></div>`;
    if(!st.status?.stats)return `<div class="hf-card">${ranges}<p class="hfb-empty-note">Stats are not connected yet. The dashboard needs the bridge’s separate stats token.</p></div>`;
    if(!st.stats||st.stats.loading)return `<div class="hf-card" aria-busy="true">${ranges}<p class="hfb-empty-note">Loading activity…</p></div>`;
    if(st.stats.error)return `<div class="hf-card">${ranges}<p role="alert">${esc(st.stats.error)}</p><button type="button" class="btn small ghost" data-act="stats-retry">Try again</button></div>`;
    const item=(st.stats.accounts||[]).find(row=>row.page_id===p.id),percent=v=>v===null||v===undefined?'—':num(v)+'%';
    const metrics=[['Page visits',num(item?.visits)],['Link clicks',num(item?.clicks)],['Click rate',percent(item?.click_rate_pct)],['US click share',percent(item?.us_click_share_pct)]];
    const links=item?.links||[],countries=item?.countries||[];
    return `<div class="hf-card">${ranges}<div class="hfb-metrics">${metrics.map(([label,value])=>`<div><small>${label}</small><b>${value}</b></div>`).join('')}</div>
      ${!item?'<p class="hfb-empty-note">No activity recorded for this page in this period.</p>':''}<p class="hfb-hint">${esc(st.stats.period?.from||'')} — ${esc(st.stats.period?.to||'')} · UTC. Visits and clicks are requests, not unique people or confirmed arrivals.</p></div>
      <div class="hf-card"><div class="hf-card-head"><h3>Clicks by link</h3></div>${links.length?`<div class="hfb-table-wrap"><table class="hfb-table"><thead><tr><th>Link</th><th>Clicks</th><th>US clicks</th></tr></thead><tbody>${links.map(l=>`<tr><td>${esc(p.links.find(x=>x.id===l.link_id)?.title||'Removed link')}</td><td>${num(l.clicks)}</td><td>${num(l.us_clicks)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="hfb-empty-note">Link clicks will appear here.</p>'}</div>
      <div class="hf-card"><div class="hf-card-head"><h3>Countries</h3></div>${countries.length?`<div class="hfb-table-wrap"><table class="hfb-table"><thead><tr><th>Country</th><th>Visits</th><th>Clicks</th></tr></thead><tbody>${countries.map(c=>`<tr><td>${esc(c.country==='XX'?'Unknown':c.country==='T1'?'Tor':c.country)}</td><td>${num(c.visits)}</td><td>${num(c.clicks)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="hfb-empty-note">Country totals will appear here.</p>'}</div>`;
  }

  /* The preview renders draft data and never follows destination URLs or grants verification. */
  function previewMarkup(p){
    const mode=st.preview,accent=/^#[0-9a-f]{6}$/i.test(p.style.accent)?p.style.accent:'#2563eb';
    const toolbar=`<div class="hfb-preview-head"><span>${ic('phone',16)} Live preview</span><span class="hfb-draft-pill">Draft</span></div><div class="hfb-preview-modes" role="group" aria-label="Preview state">${[['page','Page'],['check','Check'],['crawler','Crawler']].map(([k,label])=>`<button type="button" data-act="preview-mode" data-mode="${k}" aria-pressed="${mode===k}">${label}</button>`).join('')}</div>`;
    let content='';
    if(mode==='crawler')content=`<div class="hfb-phone-panel"><span class="hfb-phone-icon">${ic('globe',24)}</span>${p.public_preview.image_path?`<img class="hfb-public-image" src="${esc(fileURL(p.public_preview.image_path))}" alt="Public preview">`:''}<h2>${esc(p.public_preview.title)}</h2><p>${esc(p.public_preview.description)}</p><small>Public preview · no protected cards</small></div>`;
    else if(mode==='check')content=`<div class="hfb-phone-panel"><span class="hfb-phone-icon">${ic('shield',24)}</span><h2>One quick check</h2><p>Verify that you are human to continue.</p><div class="hfb-check-placeholder">${ic('check',18)} Human Check</div><small>Preview only</small></div>`;
    else if(!p.enabled)content='<div class="hfb-phone-panel"><h2>Page unavailable</h2><p>This page is turned off.</p></div>';
    else if(p.deeplink.mode==='direct')content=`<div class="hfb-phone-panel"><span class="hfb-phone-icon">18+</span><h2>Adults only</h2><p>Confirm you’re 18 or older to continue.</p><button type="button" class="hfb-phone-button" data-act="preview-link">I’m 18 or older, continue</button></div>`;
    else{
      const socials=p.socials.filter(s=>s.visible),counted=socials.filter(s=>s.followers>0),total=counted.reduce((sum,s)=>sum+s.followers,0);
      content=`<div class="hfb-phone-profile${p.style.avatar_overlap?' is-overlap':''}"><div class="hfb-phone-banner${p.banner_path?'':' is-empty'}">${p.banner_path?`<img src="${esc(fileURL(p.banner_path))}" alt="">`:''}</div><img class="hfb-phone-avatar" src="${esc(fileURL(p.photo_path))}" alt="" width="84" height="84">
        <h2>${esc(p.name)}</h2><p class="hfb-phone-handle">@${esc(p.handle.replace(/^@+/,''))}</p>${p.bio?`<p class="hfb-phone-bio">${esc(p.bio)}</p>`:''}
        ${p.style.show_followers&&total>0?`<details class="hfb-phone-followers"><summary><b>${compact(total)}</b> Total followers ${ic('chevron',14)}</summary><ul>${counted.map(s=>`<li>${ic(s.platform,16)} ${PLABEL[s.platform]} <b>${compact(s.followers)}</b></li>`).join('')}</ul></details>`:''}
        <div class="hfb-phone-socials">${socials.filter(s=>s.url).map(s=>`<span title="${PLABEL[s.platform]}">${ic(s.platform,22)}</span>`).join('')}</div></div>
        <div class="hfb-phone-links">${p.links.filter(l=>l.visible).map(l=>`<button type="button" class="hfb-phone-link${l.image_path?' is-image':''}${l.destination_url?'':' is-disabled'}" data-act="preview-link" data-adult="${l.adult||p.protection.age_check===true}">${l.image_path?`<img src="${esc(fileURL(l.image_path))}" alt="">`:''}<span class="hfb-phone-link-icon">${ic('link',16)}</span>${l.adult||p.protection.age_check===true?'<span class="hfb-phone-age">18+</span>':''}<span class="hfb-phone-link-title">${esc(l.title)}</span>${!l.destination_url?'<small>Coming soon</small>':''}</button>`).join('')||'<p>New links are on the way.</p>'}</div>`;
    }
    return `${toolbar}<div class="hfb-phone" data-theme="${p.style.theme}" style="--page-accent:${accent};--page-on-accent:${onAccent(accent)}"><div class="hfb-phone-notch"></div><div class="hfb-phone-screen">${content}</div></div><p class="hfb-preview-note">${mode==='page'?'Profile after verification. Preview buttons do not open destinations.':'A visual preview; no access checks are run here.'}</p>`;
  }
  function renderPreview(){const p=page(),slot=$('.hfb-preview');if(!p||!slot)return;const scroll=$('.hfb-phone-screen',slot)?.scrollTop||0;slot.innerHTML=previewMarkup(p);$('.hfb-phone-screen',slot).scrollTop=scroll;
    const dialog=$('#hfbDialog');if(dialog?.open&&dialog.dataset.kind==='preview')dialog.innerHTML=dialogClose('Page preview')+previewMarkup(p);}
  const dialogClose=title=>`<div class="hfb-dialog-head"><h3 id="hfb-dialog-title">${esc(title)}</h3><button type="button" class="hfb-iconbtn" data-act="dialog-close" aria-label="Close dialog">×</button></div>`;
  function showDialog(kind,html){const d=$('#hfbDialog');if(!d)return;d.innerHTML=html;d.dataset.kind=kind;d.setAttribute('aria-labelledby','hfb-dialog-title');d.showModal();}
  function renderFolders(){if(!st.folderEditor)return;const d=$('#hfbDialog');d.innerHTML=dialogClose('Manage folders')+library.folderDialog(st.folderEditor);}
  function openFolders(){if(!library)return;st.folderEditor={folders:clone(st.draft.folders||[]),assignments:Object.fromEntries(st.draft.pages.map(p=>[p.id,p.folder_id||null])),newName:'',error:''};showDialog('folders',dialogClose('Manage folders')+library.folderDialog(st.folderEditor));}
  function folderError(){const names=st.folderEditor.folders.map(f=>f.name.trim().toLowerCase());return names.some(n=>!n)?'Give each folder a name.':new Set(names).size!==names.length?'Folder names must be different.':'';}
  function folderAction(action,id){const editor=st.folderEditor;if(!editor)return;
    if(action==='folder-add'){const name=editor.newName.trim();if(!name){editor.error='Enter a folder name.';renderFolders();return;}if(editor.folders.length>=200)return;if(editor.folders.some(f=>f.name.trim().toLowerCase()===name.toLowerCase())){editor.error='A folder already uses this name.';renderFolders();return;}editor.folders.push({id:rid('folder_'),name});editor.newName='';editor.error='';renderFolders();$('#hfbFolderNewName')?.focus();return;}
    if(action==='folder-remove'){editor.folders=editor.folders.filter(f=>f.id!==id);for(const key in editor.assignments)if(editor.assignments[key]===id)editor.assignments[key]=null;editor.error='';renderFolders();return;}
    if(action==='folders-done'){editor.error=folderError();if(editor.error){renderFolders();return;}st.draft.folders=editor.folders.map(f=>({...f,name:f.name.trim()}));st.draft.pages.forEach(p=>{p.folder_id=editor.assignments[p.id]||null;});st.serverError='';closeDialog();render();announce('Folder changes are in your draft. Publish to apply them.');}
  }
  function openFolderFilter(){if(!library)return;st.folderFilter=new Set(st.filterFolders);showDialog('folder-filter',dialogClose('Filter by folders')+library.folderFilter(insightContext(),st.folderFilter));}
  function applyReportFilters(){st.insightPage='all';st.selectedPages.clear();renderOverview();if(st.tab==='stats')renderPanel();}
  function duplicatePage(id){const original=st.draft.pages.find(p=>p.id===id);if(!original||st.draft.pages.length>=200)return;const next=clone(original);next.id=rid('page_');next.name=original.name.slice(0,75)+' copy';st.draft.pages.push(next);if(st.draft.shared_domain)st.draft.routes.push({host:st.draft.shared_domain,path:'/'+next.id,page_id:next.id});st.pageId=next.id;st.tab='profile';st.undo=null;st.serverError='';render();announce('Page duplicated in your draft. Its stats start separately after Publish.');}
  function askRemovePages(ids){const chosen=st.draft.pages.filter(p=>ids.includes(p.id));if(!chosen.length)return;if(chosen.length>=st.draft.pages.length){say('Keep at least one bridge page.','err');return;}st.removePages=chosen.map(p=>p.id);confirmAction('remove-pages','Remove '+chosen.length+' page'+(chosen.length===1?'?':'s?'),'This removes the selected pages and their addresses from your draft. Recorded stats are kept. Publish to apply it.','Remove pages');}
  function openCountryPicker(){const p=page();if(!p)return;if(!countryData){say('Country picker did not load. Refresh the dashboard and try again.','err');return;}
    st.countryPicker={pageId:p.id,codes:new Set(p.protection.geo.countries),search:''};
    showDialog('countries',`${dialogClose('Select countries to '+(p.protection.geo.mode==='allow'?'allow':'block'))}
      <div class="hfb-field hfb-country-search"><label class="hf-sr" for="hfbCountrySearch">Search countries</label><input type="search" id="hfbCountrySearch" placeholder="Search all ${countryData.countries.length} countries…" autocomplete="off" data-country-search></div>
      <div class="hfb-country-presets" role="group" aria-label="Country shortcuts">${countryData.presets.map(g=>`<button type="button" data-act="country-preset" data-id="${g.id}" title="${esc(g.hint)} · ${g.codes.length} ${g.codes.length===1?'country':'countries'}"><span data-preset-sign>+</span> ${esc(g.label)} <small>${g.codes.length}</small></button>`).join('')}</div>
      <div class="hfb-country-status"><span data-country-count aria-live="polite"></span><button type="button" class="hfb-linkbtn" data-act="country-clear">Clear selection</button></div>
      <div class="hfb-country-list" role="group" aria-label="Countries" data-country-list></div><p class="hfb-hint" data-country-results aria-live="polite"></p>
      <div class="hfb-dialog-actions"><button type="button" class="btn small ghost" data-act="dialog-close">Cancel</button><button type="button" class="btn small" data-act="country-done">Done</button></div>`);
    renderCountryList();$('#hfbCountrySearch')?.focus();}
  function renderCountryList(){const picker=st.countryPicker,d=$('#hfbDialog');if(!picker||!d?.open||d.dataset.kind!=='countries')return;
    const query=countrySearch(picker.search.trim()),list=countryData.countries.filter(c=>countrySearch(`${c.name} ${c.code} ${c.aliases}`).includes(query));
    $('[data-country-list]',d).innerHTML=list.map(c=>`<label class="hfb-country-row"><input type="checkbox" data-country="${c.code}"${picker.codes.has(c.code)?' checked':''}><span>${esc(c.name)}</span><small>${c.code}</small></label>`).join('')||'<p class="hfb-country-empty">No countries match your search.</p>';
    $('[data-country-results]',d).textContent=`${list.length} of ${countryData.countries.length} countries`;
    updateCountrySelection();}
  function updateCountrySelection(){const picker=st.countryPicker,d=$('#hfbDialog');if(!picker||!d?.open||d.dataset.kind!=='countries')return;
    $('[data-country-count]',d).textContent=`${picker.codes.size} selected`;
    $('[data-act="country-clear"]',d).disabled=picker.codes.size===0;
    $$('[data-country]',d).forEach(el=>{el.checked=picker.codes.has(el.dataset.country);});
    countryData.presets.forEach(g=>{const button=$(`[data-act="country-preset"][data-id="${g.id}"]`,d),count=g.codes.filter(c=>picker.codes.has(c)).length,all=count===g.codes.length;
      button.setAttribute('aria-pressed',all?'true':count?'mixed':'false');button.setAttribute('aria-label',`${all?'Remove':'Add'} ${g.label} (${g.codes.length} ${g.codes.length===1?'country':'countries'})`);$('[data-preset-sign]',button).textContent=all?'−':'+';});}
  function countryAction(action,id){const picker=st.countryPicker;if(!picker||picker.pageId!==st.pageId)return;
    if(action==='country-done'){const p=page();if(!p)return;p.protection.geo.countries=[...picker.codes].sort();st.serverError='';closeDialog();render();$('#hfbCountryPicker')?.focus();announce('Country selection updated in your draft. Publish to apply it.');return;}
    if(action==='country-clear')picker.codes.clear();
    else if(action==='country-preset'){const group=countryData.presets.find(g=>g.id===id);if(!group)return;const remove=group.codes.every(c=>picker.codes.has(c));group.codes.forEach(c=>{if(remove)picker.codes.delete(c);else picker.codes.add(c);});}
    updateCountrySelection();}
  function confirmAction(kind,title,text,label){showDialog(kind,`${dialogClose(title)}<p>${esc(text)}</p><div class="hfb-dialog-actions"><button type="button" class="btn small ghost" data-act="dialog-close">Cancel</button><button type="button" class="btn small" data-act="confirm-action" data-kind="${kind}">${esc(label)}</button></div>`);}
  function newPageDialog(){showDialog('new-page',`${dialogClose('Create a bridge page')}<form data-hfb-form="new-page"><div class="hfb-field"><label for="new-page-name">Display name</label><input id="new-page-name" name="name" maxlength="80" required autocomplete="off" placeholder="Profile name"></div><div class="hfb-field"><label for="new-page-account">Marketing account</label>${st.accounts.length?`<select name="account" id="new-page-account">${st.accounts.map(a=>`<option value="${esc(a.id)}">${esc(a.label)}</option>`).join('')}</select>`:'<input name="account" id="new-page-account" required maxlength="100" autocomplete="off" placeholder="Marketing account ID">'}</div><div class="hfb-dialog-actions"><button type="button" class="btn small ghost" data-act="dialog-close">Cancel</button><button type="submit" class="btn small">Create page</button></div></form>`);}
  function createPage(form){if(st.draft.pages.length>=200)return;const values=new FormData(form),name=String(values.get('name')||'').trim(),aid=String(values.get('account')||'').trim();if(!name||!aid)return;
    const a=account(aid);const p={id:rid('page_'),account_id:aid,folder_id:null,source:null,enabled:true,name,handle:a?.handle?.replace(/^@+/,'')||'your.account',bio:'',photo_path:'/profile-placeholder.svg',banner_path:null,links:[],socials:[],style:{theme:'light',accent:'#2563eb',avatar_overlap:true,show_followers:true},public_preview:{title:'Creator profile',description:'Visit my profile and links.',image_path:null},deeplink:{mode:'off',fallback_ms:1800},protection:{crawler_blocking:true,human_check:true,age_check:false,ip_check:'off',geo:{mode:'off',countries:[],unknown:'allow'},ip_rules:{block_cidrs:[],strict_block_cidrs:[],strict_block_unknown_country:true,block_tor:true}}};
    st.draft.pages.push(p);if(st.draft.shared_domain)st.draft.routes.push({host:st.draft.shared_domain,path:'/'+p.id,page_id:p.id});st.pageId=p.id;st.tab='profile';st.stats=null;st.statsFor='';render();announce('Page created in your draft.');}
  function validCIDR(cidr){const parts=cidr.split('/');if(parts.length!==2||!/^\d+$/.test(parts[1]))return false;const ip=parts[0],prefix=+parts[1];
    if(/^\d{1,3}(\.\d{1,3}){3}$/.test(ip))return prefix<=32&&ip.split('.').every(n=>+n<=255);
    if(prefix>128||!ip.includes(':')||!/^[0-9a-f:.]+$/i.test(ip))return false;try{return new URL('http://['+ip+']/').hostname.startsWith('[');}catch(e){return false;}}
  function bindTab(key){return key==='cfg:shared_domain'?'domains':key.startsWith('route')||key.startsWith('p:public')||key==='p:countries'||key.startsWith('p:protection')||key==='p:enabled'?'protection':key.startsWith('link')?'links':key.startsWith('p:style')?'style':'profile';}
  function updateField(el,normalise){const bind=el.dataset.bind;if(!bind)return;let value=el.value;
    if(bind.endsWith(':destination_url')||bind.endsWith(':url')){
      if(normalise&&bind.startsWith('social:')&&!/^https?:\/\//i.test(value)&&value.trim()){
        const social=page()?.socials.find(s=>s.id===bind.split(':')[1]),h=value.trim().replace(/^@+/,'');if(HANDLE_URL[social?.platform]&&/^[\w.-]+$/.test(h)){value=HANDLE_URL[social.platform](encodeURIComponent(h));el.value=value;}}
      value=value.trim()||null;
    }else if(bind.endsWith(':followers'))value=value.trim()===''?null:Number(value);
    else if(bind.startsWith('route:')&&bind.endsWith(':host')&&normalise){value=value.trim().toLowerCase();el.value=value;}
    else if(bind.startsWith('route:')&&bind.endsWith(':path')&&normalise){value=value.trim()||'/';el.value=value;}
    else if(bind==='p:handle'&&normalise){value=value.replace(/^@+/,'').trim();el.value=value;}
    const previous=JSON.stringify(getBind(bind));setBind(bind,value);
    if(normalise&&previous===JSON.stringify(getBind(bind)))return;
    st.serverError='';renderPreview();renderSavebar();const count=$(`[data-count="${CSS.escape(bind)}"]`);if(count)count.textContent=value.length+'/'+el.maxLength;
    if(bind==='p:countries'){const summary=$('[data-country-summary]');if(summary)summary.textContent=`${page().protection.geo.countries.length} selected`;}
    if(bind==='p:account_id'){st.stats=null;st.statsFor='';const label=$(`[data-act="pick"][data-id="${CSS.escape(st.pageId)}"] .hfb-page-text small`);if(label)label.textContent=(account(value)?.label||value)+' · '+page().links.length+' links';}
    if(bind==='p:name'){const chip=$(`[data-act="pick"][data-id="${CSS.escape(st.pageId)}"] .hfb-page-text b`);if(chip)chip.textContent=value;}
  }
  function closeDialog(){const d=$('#hfbDialog');st.countryPicker=null;st.folderEditor=null;st.folderFilter=null;if(d?.open)d.close();}
  root.addEventListener('cancel',e=>{if(e.target.id==='hfbDialog'){st.countryPicker=null;st.folderEditor=null;st.folderFilter=null;}},true);
  root.addEventListener('input',e=>{if(st.publishing)return;if(e.target.matches('[data-country-search]')&&st.countryPicker){st.countryPicker.search=e.target.value;renderCountryList();return;}if(st.folderEditor){if(e.target.id==='hfbFolderNewName')st.folderEditor.newName=e.target.value;const f=st.folderEditor.folders.find(f=>f.id===e.target.dataset.folderName);if(f)f.name=e.target.value;}if(e.target.matches('[data-bind]'))updateField(e.target,false);});
  root.addEventListener('change',e=>{if(st.publishing)return;const el=e.target;
    if(el.matches('[data-insight-date]')){st[el.dataset.insightDate==='from'?'insightFrom':'insightTo']=el.value;return;}
    if(el.matches('[data-insight-field]')){if(el.dataset.insightField==='source'){st.filterSource=el.value;applyReportFilters();return;}if(el.dataset.insightField==='page')st.insightPage=el.value;if(el.dataset.insightField==='metric'&&['visits','clicks','ctr'].includes(el.value))st.insightMetric=el.value;renderPanel();return;}
    if(st.folderFilter&&el.matches('[data-filter-folder],[data-folder-all]')){if(el.hasAttribute('data-folder-all'))st.folderFilter.clear();else if(el.checked)st.folderFilter.add(el.dataset.filterFolder);else st.folderFilter.delete(el.dataset.filterFolder);$('#hfbDialog').innerHTML=dialogClose('Filter by folders')+library.folderFilter(insightContext(),st.folderFilter);return;}
    if(el.matches('[data-select-page]')){if(el.checked)st.selectedPages.add(el.dataset.selectPage);else st.selectedPages.delete(el.dataset.selectPage);renderOverview();return;}
    if(el.matches('[data-select-all-pages]')){for(const pg of library.visiblePages(insightContext())){if(el.checked)st.selectedPages.add(pg.id);else st.selectedPages.delete(pg.id);}renderOverview();return;}
    if(el.matches('[data-bulk-folder]')){if(el.value==='@choose')return;const folder=el.value||null,ids=[...st.selectedPages];st.draft.pages.forEach(p=>{if(ids.includes(p.id))p.folder_id=folder;});st.serverError='';render();announce('Folder assignments updated in your draft. Publish to apply them.');return;}
    if(el.matches('[data-country]')&&st.countryPicker){if(el.checked)st.countryPicker.codes.add(el.dataset.country);else st.countryPicker.codes.delete(el.dataset.country);updateCountrySelection();return;}
    if(el.id==='hfbFile'){const target=el.dataset.target,file=el.files?.[0];if(target&&file)upload(target,file);el.value='';return;}
    if(el.matches('[data-bind]')){updateField(el,true);if(el.tagName==='SELECT'&&el.dataset.bind.endsWith(':platform')){render();$(`[data-fk="${CSS.escape(el.dataset.fk)}"]`)?.focus();}}
  });
  root.addEventListener('submit',e=>{if(!e.target.matches('[data-hfb-form]'))return;e.preventDefault();if(st.publishing)return;if(e.target.dataset.hfbForm==='new-page')createPage(e.target);else if(e.target.dataset.hfbForm==='network')networkAction(e.target);else domainSubmit(e.target);});
  root.addEventListener('click',e=>{
    const button=e.target.closest('[data-act]');if(!button||button.disabled||st.publishing)return;const a=button.dataset.act,p=page(),kind=button.dataset.kind,id=button.dataset.id;
    if(a==='tab'){st.tab=button.dataset.tab;render();if(st.tab==='stats')loadStats();return;}
    if(a==='pick'){st.pageId=id;st.insightPage='current';if(!library?.visiblePages(insightContext()).some(p=>p.id===id)){st.filterSource='all';st.filterFolders=[];}render();if(st.tab==='stats')loadStats();return;}
    if(a==='all-insights'){openInsights('all');return;}
    if(a==='page-insights'||a==='overview-edit'){if(!st.draft.pages.some(pg=>pg.id===id))return;st.pageId=id;st.insightPage='current';if(a==='page-insights'){openInsights('current');return;}st.tab='profile';render();return;}
    if(a==='publish'){publish();return;}
    if(a==='reload'){if(changeCount())confirmAction('reload','Load latest pages?','This replaces all your unpublished edits with the saved version.','Load latest');else load(true);return;}
    if(a==='discard'){confirmAction('discard','Discard unpublished changes?','All pages return to their last saved version.','Discard changes');return;}
    if(a==='dialog-close'){closeDialog();return;}
    if(a==='folders-open'){openFolders();return;}
    if(a==='folder-add'||a==='folder-remove'||a==='folders-done'){folderAction(a,id);return;}
    if(a==='folder-filter'){openFolderFilter();return;}
    if(a==='folder-filter-done'){st.filterFolders=[...(st.folderFilter||[])];closeDialog();applyReportFilters();return;}
    if(a==='clear-filters'){st.filterSource='all';st.filterFolders=[];applyReportFilters();return;}
    if(a==='page-copy'){copyLinks(button,id);return;}
    if(a==='page-duplicate'){duplicatePage(id);return;}
    if(a==='page-remove'){askRemovePages([id]);return;}
    if(a==='bulk-remove'){askRemovePages([...st.selectedPages]);return;}
    if(a==='selection-clear'){st.selectedPages.clear();renderOverview();return;}
    if(a==='network-test'){networkAction();return;}
    if(a==='country-picker'){openCountryPicker();return;}
    if(a==='country-preset'||a==='country-clear'||a==='country-done'){countryAction(a,id);return;}
    if(a==='new-page'){if(st.draft.pages.length<200)newPageDialog();return;}
    if(a==='preview-open'){showDialog('preview',dialogClose('Page preview')+previewMarkup(p));return;}
    if(a==='preview-mode'){st.preview=button.dataset.mode;renderPreview();return;}
    if(a==='preview-link'){if(button.dataset.adult==='true')showDialog('age-preview',`${dialogClose('Adults only')}<p>Confirm you’re 18 or older to continue.</p><p class="hfb-hint">This is a preview; it will not open a destination.</p><button type="button" class="btn" data-act="dialog-close">I’m 18 or older, continue</button>`);else announce('Preview only. Destination links open from the saved public page.');return;}
    if(a==='range'){st.range=button.dataset.range==='custom'?'custom':+button.dataset.range;st.insightError='';st.statsFor='';renderOverview();if(st.tab==='stats')renderPanel();loadStats();return;}
    if(a==='insights-dates'){st.statsFor='';loadStats();return;}
    if(a==='insights-split'){st.insightSplit=button.dataset.value==='url'?'url':'total';renderPanel();return;}
    if(a==='insights-colour'){st.insightColor=(st.insightColor+1)%8;renderPanel();return;}
    if(a==='stats-retry'){st.statsFor='';st.stats=null;loadStats();return;}
    if(a==='domain-retry'){loadDomains();return;}
    if(a==='apply-domain'){applyDomain(st.draft.shared_domain);return;}
    if(a==='domain-check'){checkDomain(button.dataset.host);return;}
    if(a==='confirm-action'){
      closeDialog();if(kind==='reload'){load(true);return;}if(kind==='discard'){st.draft=clone(st.saved);if(!page())st.pageId=st.draft.pages[0].id;st.undo=null;st.serverError='';st.showErrors=false;render();announce('Unpublished changes discarded.');return;}
      if(kind==='remove-pages'){const ids=new Set(st.removePages);if(!ids.size||ids.size>=st.draft.pages.length)return;st.undo={config:clone(st.draft),label:ids.size===1?st.draft.pages.find(p=>ids.has(p.id))?.name:'selected pages'};st.draft.pages=st.draft.pages.filter(p=>!ids.has(p.id));st.draft.routes=st.draft.routes.filter(r=>!ids.has(r.page_id));if(!page())st.pageId=st.draft.pages[0].id;st.selectedPages.clear();st.removePages=[];render();return;}}
    if(a==='undo'){if(st.undo){st.draft=st.undo.config;st.undo=null;render();announce('Removal undone.');}return;}
    if(!p)return;
    if(a==='upload'){const file=$('#hfbFile');file.dataset.target=button.dataset.target;file.click();return;}
    if(a==='remove-image'){const target=button.dataset.target;if(target==='banner')p.banner_path=null;else if(target==='preview')p.public_preview.image_path=null;else if(target==='photo')p.photo_path='/profile-placeholder.svg';else if(target.startsWith('link:')){const l=p.links.find(l=>l.id===target.slice(5));if(l)l.image_path=null;}}
    else if(a==='switch')setBind(button.dataset.bind,!getBind(button.dataset.bind));
    else if(a==='seg')setBind(button.dataset.bind,button.dataset.value);
    else if(a==='add-link'){if(p.links.length>=24)return;p.links.push({id:rid('link_'),title:'New link',image_path:null,destination_url:null,visible:true,adult:false});st.tab='links';}
    else if(a==='add-social'){if(p.socials.length>=12)return;const platform=PLATFORMS.find(([k])=>!p.socials.some(s=>s.platform===k))?.[0]||'website';p.socials.push({id:rid('social_'),platform,url:null,followers:null,visible:true});}
    else if(a==='visibility'){const list=kind==='link'?p.links:p.socials,item=list.find(x=>x.id===id);if(item)item.visible=!item.visible;}
    else if(a==='move'){const list=kind==='link'?p.links:p.socials;if(!move(list,id,+button.dataset.delta))return;}
    else if(a==='delete-item'){const list=kind==='link'?p.links:p.socials,item=list.find(x=>x.id===id);if(!item)return;st.undo={config:clone(st.draft),label:item.title||PLABEL[item.platform]};list.splice(list.indexOf(item),1);}
    else if(a==='add-route')st.draft.routes.push({host:'',path:'/',page_id:p.id});
    else if(a==='remove-route'){const r=routesFor(p.id)[+button.dataset.index];if(r)st.draft.routes.splice(st.draft.routes.indexOf(r),1);}
    else if(a==='delete-page'){askRemovePages([p.id]);return;}
    else if(a==='goto'){st.tab=bindTab(button.dataset.key);render();$(`[data-bind="${CSS.escape(button.dataset.key)}"]`)?.focus();return;}
    else return;
    st.serverError='';render();
  });
  root.addEventListener('keydown',e=>{const tab=e.target.closest('[role="tab"]');if(!tab||!['ArrowRight','ArrowLeft','Home','End'].includes(e.key))return;e.preventDefault();const i=TABS.findIndex(([k])=>k===st.tab),next=e.key==='Home'?0:e.key==='End'?TABS.length-1:(i+(e.key==='ArrowRight'?1:-1)+TABS.length)%TABS.length;st.tab=TABS[next][0];render();$('#hfbt-'+st.tab)?.focus();if(st.tab==='stats')loadStats();});
  root.addEventListener('dragstart',e=>{const grip=e.target.closest('.hfb-grip'),item=grip?.closest('[data-item]');if(!item||st.publishing)return;st.drag={kind:item.dataset.item,id:item.dataset.id,page:st.pageId};e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',item.dataset.id);item.classList.add('is-dragging');});
  root.addEventListener('dragover',e=>{const item=e.target.closest('[data-item]');if(st.drag&&item?.dataset.item===st.drag.kind){e.preventDefault();e.dataTransfer.dropEffect='move';}});
  root.addEventListener('drop',e=>{const item=e.target.closest('[data-item]'),drag=st.drag;if(!drag||drag.page!==st.pageId||!item||item.dataset.item!==drag.kind)return;e.preventDefault();const list=drag.kind==='link'?page().links:page().socials,from=list.findIndex(i=>i.id===drag.id),to=list.findIndex(i=>i.id===item.dataset.id);if(from<0||to<0||from===to)return;const moved=list.splice(from,1)[0];list.splice(to,0,moved);st.drag=null;render();announce('Order updated in the draft.');});
  root.addEventListener('dragend',()=>{st.drag=null;$$('.is-dragging').forEach(el=>el.classList.remove('is-dragging'));});
  window.addEventListener('beforeunload',e=>{if(changeCount()||st.uploads){e.preventDefault();e.returnValue='';}});
  const baseTab=window.tab;
  if(typeof baseTab==='function')window.tab=function(key,...args){const result=baseTab(key,...args);if(key==='bridge'){load(false);head();}return result;};
  const section=document.getElementById('s-bridge');
  new MutationObserver(()=>{if(section.classList.contains('on'))load(false);}).observe(section,{attributes:true,attributeFilter:['class']});
  if(section.classList.contains('on'))load(false);
})();
