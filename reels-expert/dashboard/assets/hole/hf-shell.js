/* hole.fm Marketing v4 (owner 2026-10-13: "revamp the whole hole.fm marketing dashboard… match hole.fm chatting UIs and UX; you may
   merge or move sections"). The Chatting app's structure: a left sidebar in groups (Agency, Content, Growth, Settings at the
   bottom), a page header on every page (icon tile, title, one line, actions), and Market Intelligence + Positioning & ICP merged
   into one Market page with two tabs. The sections and their loaders are untouched: this only moves and frames them.
   2026-10-13 (playbook pass): the sidebar follows the operating loop. Operate = Today (where the business is and the one
   bottleneck), Tests (Iterative OFM board), Reels (drafting), Accounts; Grow = Funnel, Market, Strategy Clusters;
   Studio = My Reels, Reels Factory, Reel Board. The views themselves live in hf-views.js. */
(function(){
  const $q=(s,r=document)=>r.querySelector(s),$qa=(s,r=document)=>[...r.querySelectorAll(s)];
  const PAGES={
    control:{title:'Conquer',sub:'The weekly plan, daily work, tracking and the next step.',a:'#a78bfa',b:'#7c3aed'},
    accounts:{title:'Accounts',sub:'Each social account: its funnel, routing and the test it runs.',a:'#60a5fa',b:'#2563eb'},
    create:{title:'Reels',sub:'Draft Execution Concepts, script them, and move each one to published.',a:'#f472b6',b:'#db2777'},
    myreels:{title:'My Reels',sub:'Published and scheduled Reels, with their Instagram insights.',a:'#fb923c',b:'#ea580c'},
    funnel:{title:'Funnel',sub:'From views to paying fans, account by account.',a:'#22d3ee',b:'#0891b2'},
    bridge:{title:'Bridge links',sub:'Each account’s link-in-bio page: profile, links, protection and clicks.',a:'#fb7185',b:'#e11d48'},
    campaigns:{title:'Tests',sub:'Iterative OFM: every declared test by stage, its sample and its gate.',a:'#4ade80',b:'#16a34a'},
    market:{title:'Market',sub:'Trends, the market library and competitor dossiers.',a:'#e879f9',b:'#c026d3'},
    usr:{title:'USR',sub:'Each USR thesis: the outfits, backgrounds and presentation jobs behind every Reel’s first frame and storyboard.',a:'#34d399',b:'#059669'},
    claudejobs:{title:'Reels Factory',sub:'Live: every Claude agent producing Reels, stage by stage.',a:'#c4b5fd',b:'#8b5cf6'},
    settings:{title:'Settings',sub:'Connections, scheduling and data.',a:'#fbbf24',b:'#d97706'},
  };
  const LABEL={control:'Conquer',create:'Reels',campaigns:'Tests',funnel:'Funnel',bridge:'Bridge links',market:'Market',claudejobs:'Reels Factory',usr:'USR','/whiteboard/':'Reel Board','/clusters/':'Strategy Clusters'};
  const GROUPS=[['Operate',['control','ceo','coo','campaigns','usr','create','accounts']],['Grow',['funnel','bridge','market','/clusters/']],['Studio',['myreels','claudejobs','/whiteboard/']]];
  const tabs=$q('.tabs'),header=$q('.wrap>header');if(!tabs||!header)return;
  // Looked up in the whole page: the tabs move from the old bar into the sidebar.
  const byKey=k=>k.startsWith('/')?$qa('a.tab').find(a=>a.getAttribute('href')===k):$q(`.tab[data-tab="${k}"]`);
  const setLabel=(el,text)=>{if(!el||!text)return;[...el.childNodes].filter(n=>n.nodeType===3).forEach(n=>n.remove());el.append(text);};
  // The sidebar: brand on top, the groups, Settings and the live agents at the bottom.
  const side=document.createElement('aside');side.className='hf-side';side.setAttribute('aria-label','Marketing sections');
  const brand=$q('.hf-brand',header);if(brand)side.append(brand);
  const nav=document.createElement('nav');nav.className='hf-nav';side.append(nav);
  for(const [group,keys] of GROUPS){
    const g=document.createElement('div');g.className='hf-group';g.textContent=group;nav.append(g);
    for(const k of keys){const el=byKey(k);if(!el)continue;setLabel(el,LABEL[k]);if(k.startsWith('/')){const x=document.createElement('span');x.className='hf-ext';x.textContent='↗';el.append(x);}nav.append(el);}
  }
  const sp=document.createElement('div');sp.className='hf-sp';nav.append(sp);
  const settings=byKey('settings');if(settings)nav.append(settings);
  const pos=byKey('positioning');if(pos)pos.remove();
  const live=$q('.live',header);if(live)side.append(live);
  header.remove();tabs.remove();document.body.prepend(side);
  // Phones: the sidebar folds into a top bar; the menu button opens it.
  const menu=document.createElement('button');menu.className='hf-menu';menu.setAttribute('aria-label','Menu');menu.innerHTML='<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h16"/></svg>';
  menu.onclick=()=>document.body.classList.toggle('hf-open');document.body.prepend(menu);
  // Page headers.
  const head=(key,section)=>{const p=PAGES[key];if(!p||!section||$q(':scope>.hf-head',section))return;
    const icon=byKey(key==='market'?'market':key)?.querySelector('.e svg')?.cloneNode(true);
    const h=document.createElement('div');h.className='hf-head';h.innerHTML=`<span class="hf-head-ic" style="--a:${p.a};--b:${p.b}"></span><div class="hf-head-text"><h1>${p.title}</h1><p>${p.sub}</p></div><div class="hf-head-actions"></div>`;
    if(icon){icon.setAttribute('width','20');icon.setAttribute('height','20');h.firstChild.append(icon);}
    section.prepend(h);return h;};
  for(const key of Object.keys(PAGES))head(key,$q(`#s-${key}`));
  // Market = Market Intelligence + Positioning & ICP (one page, two tabs).
  const posSec=$q('#s-positioning'),mkSec=$q('#s-market');
  if(posSec&&mkSec){
    const ph=head('market',posSec);
    const bar=k=>{const b=document.createElement('div');b.className='hf-subtabs';b.setAttribute('role','tablist');
      b.innerHTML=`<button role="tab" data-sub="market"${k==='market'?' class="on"':''}>Trends & Library</button><button role="tab" data-sub="positioning"${k==='positioning'?' class="on"':''}>Competitors</button><a class="hf-subtab-link" href="/clusters/">Strategy Clusters ↗</a>`;
      b.onclick=e=>{const s=e.target.closest('button')?.dataset.sub;if(s)window.tab(s);};return b;};
    $q(':scope>.hf-head',mkSec).after(bar('market'));ph.after(bar('positioning'));
  }
  // The add-account and other section actions move into the page header.
  const acctBtn=$q('#accountaddbtn');if(acctBtn)$q('#s-accounts .hf-head-actions')?.append(acctBtn);
  // Sidebar state follows the page (Positioning lights up Market); phones close the menu.
  const base=window.tab;
  window.tab=function(t,...rest){const r=base(t,...rest);const key=t==='positioning'?'market':t;
    $qa('.hf-nav .tab').forEach(e=>e.classList.toggle('on',e.dataset.tab===key));document.body.classList.remove('hf-open');window.scrollTo({top:0});return r;};
  $qa('.hf-nav .tab').forEach(e=>e.classList.toggle('on',e.dataset.tab==='control'));
})();
