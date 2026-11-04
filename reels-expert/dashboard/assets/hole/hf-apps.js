/* hole.fm app switcher (owner 2026-10-19: "revamp the button to switch to other dashboard more easily"). One menu on
   Marketing and Self; Chatting and Generate have the same list in HoleAI. Every switch is a same-tab navigation through
   HoleAI's sign-in hop, so it never opens a blocked popup or lands on a second login. */
(function(){
  const AI='https://ai.holeacquisition.com';
  const APPS=[
    {key:'marketing',label:'Marketing',sub:'Reels, Tests, funnels and the Engine',href:AI+'/api/auth/marketing'},
    {key:'chatting',label:'Chatting',sub:'AI chatting, Stacked, Telegram',href:AI+'/?app=chatting'},
    {key:'generate',label:'Generate',sub:'Create, Vault, Models and Tools',href:AI+'/generate'},
    {key:'self',label:'Self Transcendence',sub:'Your private Transcendence OS workspace',href:AI+'/api/auth/self'},
    {key:'hud',label:'Self HUD',sub:'Phone: today, tasks, focus, KPIs, goals, Reels',href:'https://self.holeacquisition.com/m.html'}];
  const host=location.hostname,here=host.startsWith('self.')?'self':host.startsWith('dashboard.')?'marketing':'';
  const css=`.hfa-menu{position:fixed;z-index:2147483000;min-width:260px;padding:6px;border-radius:14px;background:#1b1b1f;border:1px solid #2e2e34;box-shadow:0 18px 48px rgba(0,0,0,.55);font:14px/1.35 -apple-system,"Segoe UI",Roboto,sans-serif;color:#ececef}
.hfa-menu a{display:flex;align-items:center;gap:10px;padding:9px 10px;border-radius:10px;color:inherit;text-decoration:none}
.hfa-menu a:hover,.hfa-menu a:focus-visible{background:#26262c;outline:none}.hfa-menu a.here{background:#232329}
.hfa-menu b{display:block;font-weight:600}.hfa-menu small{display:block;color:#8b8b93;font-size:12px}.hfa-menu span{flex:1;min-width:0}
.hfa-menu i{font-style:normal;color:#8b8b93}.hfa-menu a.here i{color:#34d399}
.hfa-caret{margin-left:6px;opacity:.6;vertical-align:middle;flex:none}.hfa-brand{cursor:pointer}.hf-side>.hf-brand{flex:none;min-height:34px}
.hfa-pill{position:fixed;z-index:2147482999;left:max(12px,env(safe-area-inset-left,0px));bottom:max(12px,env(safe-area-inset-bottom,0px));display:flex;align-items:center;gap:6px;padding:7px 12px;border-radius:999px;border:1px solid #2e2e34;background:#1b1b1f;color:#ececef;font:600 13px -apple-system,"Segoe UI",Roboto,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.4);cursor:pointer}`;
  const st=document.createElement('style');st.textContent=css;document.head.appendChild(st);
  const caret='<svg class="hfa-caret" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
  function close(btn){document.querySelector('.hfa-menu')?.remove();btn&&btn.setAttribute('aria-expanded','false');}
  function open(btn){
    if(document.querySelector('.hfa-menu')){close(btn);return;}
    const m=document.createElement('div');m.className='hfa-menu';m.setAttribute('role','menu');
    m.innerHTML=APPS.map(a=>`<a role="menuitem" href="${a.href}" class="${a.key===here?'here':''}"><span><b>${a.label}</b><small>${a.sub}</small></span><i>${a.key===here?'✓':'→'}</i></a>`).join('');
    document.body.appendChild(m);
    const r=btn.getBoundingClientRect(),w=m.offsetWidth,h=m.offsetHeight;
    m.style.left=Math.max(8,Math.min(r.left,innerWidth-w-8))+'px';
    m.style.top=(r.bottom+6+h<innerHeight?r.bottom+6:Math.max(8,r.top-h-6))+'px';
    m.querySelectorAll('a.here').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();close(btn);}));
    btn.setAttribute('aria-expanded','true');m.querySelector('a')?.focus();
    setTimeout(()=>document.addEventListener('click',function away(e){if(!m.contains(e.target)&&!btn.contains(e.target)){close(btn);document.removeEventListener('click',away,true);}},true),0);
    m.addEventListener('keydown',e=>{if(e.key==='Escape'){close(btn);btn.focus();}});
  }
  function wire(btn){btn.setAttribute('role','button');btn.tabIndex=0;btn.title='Switch app';btn.setAttribute('aria-haspopup','menu');btn.setAttribute('aria-expanded','false');
    btn.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();open(btn);});
    btn.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open(btn);}});}
  function mount(){
    // Marketing: the hole.fm logo at the top of the sidebar is the switcher.
    const brand=document.querySelector('.hf-side .hf-brand');
    if(brand&&!brand.dataset.hfa){brand.dataset.hfa='1';brand.classList.add('hfa-brand');brand.insertAdjacentHTML('beforeend',caret);wire(brand);return;}
    // Self (and anywhere without that logo): a small "hole.fm" pill in the bottom-left corner.
    if(!brand&&!document.querySelector('.hfa-pill')){const p=document.createElement('button');p.type='button';p.className='hfa-pill';p.innerHTML='hole.fm'+caret;document.body.appendChild(p);wire(p);}
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>setTimeout(mount,50));else setTimeout(mount,50);
})();
