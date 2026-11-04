/* Daily ops (owner 2026-10-21): Stories on the Conquer page, plus daily posting inside the Bonus traffic card.
   Every account posts the same 3 Stories a day; the COO makes one shared set of 21 a week. Each Facebook / Snapchat bonus
   channel posts 3 reposted Reels + 3 Stories a day. Ticks (click a circle) record posted or scheduled posts; the week view
   (Mon-Sun) lets the COO tick days she scheduled ahead. Data: GET / POST /api/daily-ops (core/stories.py). */
(()=>{
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const J=(u,b)=>fetch(u,b?{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}:{credentials:'same-origin'})
    .then(r=>r.json().catch(()=>({error:'HTTP '+r.status}))).catch(e=>({error:String(e)}));
  const toast=(m,k)=>window.toast?window.toast(m,k):console.log(m);
  const store={get(k,d){try{return localStorage.getItem(k)||d}catch{return d}},set(k,v){try{localStorage.setItem(k,v)}catch{}}};
  let data=null,busy=false,open=null,view=store.get('hfdo.view','today'),bview=store.get('hfdo.bview','today');

  async function load(){if(busy)return;busy=true;data=await J('/api/daily-ops');busy=false;render();watchBonus();renderBonus();setTimeout(()=>{watchBonus();renderBonus();},1500);}
  async function act(body){const d=await J('/api/daily-ops',body);if(d.error){toast(d.error,'err');load();return;}data=d;render();renderBonus();}

  const DOW=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'];
  const dayLabel=(iso,i)=>`${DOW[i]} ${Number(iso.slice(8,10))}`;
  /* n of `of` circles for one account/kind/day; clicking circle i sets the count to i+1 (or back to i when it was the last) */
  /* owner 2026-10-22: a channel added this month is counted from the day it started, so say so (a new channel showed
     "1/3 this month" on its first day). */
  function monthLine(x){const per=x.target||0,days=per?Math.round((x.month_target||0)/per):0,head=`${x.today}/${x.target} today`;
    if(days<=1)return `${head} · first day`;
    const d=new Date();if(days>=d.getDate())return `${head} · ${x.month}/${x.month_target} this month`;
    d.setDate(d.getDate()-days+1);return `${head} · ${x.month}/${x.month_target} since ${d.toLocaleDateString(`en-US`,{month:`short`,day:`numeric`})} (${days} days)`;}
  function ticks(pid,kind,day,n,of,label,future,locked){
    const cells=Array.from({length:of},(_,i)=>{const on=i<n;
      return `<button type="button" class="hfdo-dot${on?' on':''}${future&&on?' sched':''}" data-t="${esc(pid)}" data-k="${kind}" data-d="${day}" data-i="${i}" data-n="${n}"
        aria-pressed="${on}" aria-label="${esc(label)} ${i+1} of ${of} on ${day}${future?' (scheduled)':''}"${locked?' disabled':''}></button>`;}).join('');
    return `<span class="hfdo-ticks">${cells}</span>`;
  }
  function wire(root){
    root.querySelectorAll('button.hfdo-dot[data-t]').forEach(b=>b.addEventListener('click',()=>{
      const i=+b.dataset.i,n=+b.dataset.n,value=n===i+1?i:i+1;b.disabled=true;
      act({action:'set',profile_id:b.dataset.t,kind:b.dataset.k,day:b.dataset.d,value});}));
  }
  function seg(cur,attr){return `<div class="hfdo-seg" role="group" aria-label="View">${[['today','Today'],['week','This week']].map(([k,l])=>
    `<button type="button" data-${attr}="${k}" class="${cur===k?'on':''}" aria-pressed="${cur===k}">${l}</button>`).join('')}</div>`;}

  const pctOf=(a,b)=>b?Math.max(0,Math.min(100,Math.round(a/b*100))):0;
  function tile(label,big,sub,p,tone){
    return `<div class="hfdo-tile ${tone||''}"><small>${esc(label)}</small><b>${big}</b><span>${sub}</span>
      ${p==null?'':`<i class="hfdo-meter" role="img" aria-label="${p}%"><em style="width:${p}%"></em></i>`}</div>`;
  }
  function weekHead(days,today){return `<div class="hfdo-wk-h"><span></span>${days.map((d,i)=>`<span class="${d===today?'today':d>today?'future':''}">${dayLabel(d,i)}</span>`).join('')}</div>`;}

  /* ---------- Stories card ---------- */
  function render(){
    const page=document.getElementById((window.hfConquerHome&&window.hfConquerHome('dailyops'))||'s-control');if(!page)return;/* v234: new home off Conquer */
    let host=document.getElementById('hf-daily-ops');if(host&&page.id!=='s-control'&&host.parentElement!==page)page.append(host);
    if(!host){host=document.createElement('div');host.id='hf-daily-ops';host.className='control-panel hfdo';}
    // main Conquer view, right above Bonus traffic, never inside the folded "Account panels" section
    const bonus=page.querySelector(':scope>#hf-bonus-widget');
    if(bonus){if(host.nextElementSibling!==bonus)bonus.before(host);}else{const legacy=page.querySelector(':scope>details.hf-legacy');
      if(legacy&&(host.nextElementSibling!==legacy||host.parentElement!==page))legacy.before(host);else if(!legacy&&!host.isConnected)page.append(host);}
    const d=data||{};
    if(d.error){host.innerHTML=`<div class="hfdo-head"><h3>Daily ops</h3></div><div class="control-empty">Could not load Stories: ${esc(d.error)}</div>`;return;}
    if(!d.accounts){host.innerHTML=`<div class="hfdo-head"><h3>Daily ops</h3></div><div class="control-empty">Loading…</div>`;return;}
    const runway=d.runway_days, rTone=runway==null?'':runway<2?'bad':runway<4?'warn':'good', today=d.date, days=d.week_days||[];
    const left=d.accounts.filter(a=>a.today<a.today_target).length;
    if(open===null)open=left>0;
    const todayRows=d.accounts.map(a=>`<li class="${a.today>=a.today_target?'done':''}"><b>${esc(a.handle)}</b>
        ${ticks(a.id,'stories',today,a.today,a.today_target,'Story',false)}
        <small>${a.month}/${a.month_target} this month${a.short_days.length?` · <em>short ${a.short_days.length} day${a.short_days.length>1?'s':''}</em>`:''}</small></li>`).join('');
    const weekRows=d.accounts.map(a=>`<div class="hfdo-wk-r"><b>${esc(a.handle)}</b>${days.map(day=>
        `<span class="${day===today?'today':''}">${ticks(a.id,'stories',day,(a.week||{})[day]||0,d.per_day,'Story',day>today)}</span>`).join('')}</div>`).join('');
    const plan=(d.plan||[]).map(p=>`<li>${esc(p)}</li>`).join('');
    host.innerHTML=`<div class="hfdo-head"><div><h3>Daily ops <span class="hfdo-tag">Stories</span></h3>
        <small>The same ${d.per_day} Stories on every account each day · the COO makes one set of ${d.per_week} a week · tick a circle when one is posted or scheduled</small></div>
        ${seg(view,'v')}</div>
      <div class="hfdo-tiles">
        ${tile('Today',`${d.today.posted}<i>/${d.today.target}</i>`,left?`${left} account${left>1?'s':''} still to post`:'All accounts posted',pctOf(d.today.posted,d.today.target),left?'':'good')}
        ${tile('Bank',`${Math.max(0,d.bank)}`,runway==null?'—':`${runway} day${runway===1?'':'s'} of runway`,null,rTone)}
        ${tile('This week\'s set',`${d.week.made}<i>/${d.week.target}</i>`,d.week.made>=d.week.target?'Made':`${d.week.target-d.week.made} to make`,pctOf(d.week.made,d.week.target),d.week.made>=d.week.target?'good':'')}
        ${tile('This month',`${d.month.posted}<i>/${d.month.target}</i>`,'Stories posted, all accounts',pctOf(d.month.posted,d.month.target))}
      </div>
      <form class="hfdo-bank" data-bank>
        <label for="hfdo-n">COO made</label><input id="hfdo-n" type="number" min="-200" max="200" step="1" value="${Math.max(1,d.week.target-d.week.made)||d.per_week}" inputmode="numeric">
        <span>new Stories</span><button type="submit" class="btn small">Add to bank</button>
        ${d.bank<0?`<em class="hfdo-neg">Bank is ${d.bank}: more posted than logged as made. Log the made Stories.</em>`:''}
      </form>
      ${plan?`<div class="hfdo-plan"><small>Dot's plan</small><ul>${plan}</ul></div>`:''}
      ${view==='week'?`<div class="hfdo-wk" role="region" aria-label="Stories this week" tabindex="0">${weekHead(days,today)}${weekRows}
          <p class="hfdo-wk-note">Violet = scheduled ahead · green = posted</p></div>`
        :`<details class="hfdo-accts"${open?' open':''}><summary>Accounts today <em>${d.accounts.length}</em></summary>
          ${d.accounts.length?`<ol>${todayRows}</ol>`:'<p class="control-empty">No active Instagram accounts.</p>'}</details>`}`;
    wire(host);
    host.querySelectorAll('[data-v]').forEach(b=>b.addEventListener('click',()=>{view=b.dataset.v;store.set('hfdo.view',view);render();}));
    host.querySelector('details.hfdo-accts')?.addEventListener('toggle',e=>{open=e.target.open;});
    host.querySelector('[data-bank]')?.addEventListener('submit',e=>{e.preventDefault();const n=parseInt(host.querySelector('#hfdo-n').value,10);
      if(!n){toast('Enter how many Stories were made','err');return;}act({action:'bank_add',count:n}).then(()=>toast(`${n} Stories added to the bank`));});
  }

  /* ---------- Bonus traffic: daily posting per Facebook / Snapchat channel ---------- */
  const PL={facebook:'Facebook',snapchat:'Snapchat'};
  function renderBonus(){
    const card=document.getElementById('hf-bonus-widget');if(!card||!data||data.error)return;
    const B=data.bonus||{},ch=B.channels||[],today=data.date,days=data.week_days||[];let box=card.querySelector(':scope>.hfdo-bonus');
    if(!ch.length){box?.remove();return;}
    if(!box){box=document.createElement('div');box.className='hfdo-bonus';const foot=card.querySelector(':scope>.hfbn-foot');foot?foot.before(box):card.append(box);}
    const t=B.today||{},left=['reels','stories'].reduce((n,k)=>n+Math.max(0,((t[k]||{}).target||0)-((t[k]||{}).posted||0)),0);
    const auto=c=>c.via==='zernio';
    const via=c=>auto(c)?'<span class="hfdo-via z" title="Posted and counted through Zernio">Zernio</span>':'<span class="hfdo-via m" title="Scheduled or posted by hand; tick when done">Manual</span>';
    const kindCell=(c,k,label)=>{const x=c[k]||{today:0,target:3,month:0,month_target:0};
      return `<div class="hfdo-kind"><small>${label}</small>${ticks(c.id,k,today,x.today,x.target,label,false,auto(c)&&k==='reels')}<em>${monthLine(x)}</em></div>`;};
    const who=c=>`<div class="hfdo-who"><span class="hfdo-pl ${esc(c.platform)}">${esc(PL[c.platform]||c.platform)}</span><b>${esc(c.handle||c.label)}</b>${via(c)}<small>${c.standalone?'Standalone channel':'mirrors '+esc(c.source_label||'')}</small></div>`;
    const todayList=`<ol>${ch.map(c=>`<li class="${(c.reels?.today>=c.reels?.target&&c.stories?.today>=c.stories?.target)?'done':''}">
        ${who(c)}${kindCell(c,'reels','Reels')}${kindCell(c,'stories','Stories')}</li>`).join('')}</ol>`;
    const weekGrid=`<div class="hfdo-wk" role="region" aria-label="Bonus posting this week" tabindex="0">${weekHead(days,today)}${ch.map(c=>['reels','stories'].map((k,j)=>
        `<div class="hfdo-wk-r${j?' sub':''}"><b>${j?'':`<span class="hfdo-pl ${esc(c.platform)}">${esc(PL[c.platform]||c.platform)}</span> ${esc(c.handle||c.label)} `}<i>${k==='reels'?'Reels':'Stories'}</i></b>${days.map(day=>
          `<span class="${day===today?'today':''}">${ticks(c.id,k,day,((c[k]||{}).week||{})[day]||0,(c[k]||{}).target||3,k==='reels'?'Reel':'Story',day>today,auto(c)&&k==='reels')}</span>`).join('')}</div>`).join('')).join('')}
        <p class="hfdo-wk-note">Violet = scheduled ahead · green = posted${ch.some(auto)?' · Snapchat Reels fill in from Zernio':''}</p></div>`;
    box.innerHTML=`<div class="hfdo-bhead"><div><b>Daily posting</b><small>Each channel: ${B.targets?.reels??3} reposted Reels + ${B.targets?.stories??3} Stories a day · today ${((t.reels||{}).posted||0)+((t.stories||{}).posted||0)}/${((t.reels||{}).target||0)+((t.stories||{}).target||0)}${left?` · ${left} to go`:' · all posted'}</small></div>${seg(bview,'bv')}</div>
      ${bview==='week'?weekGrid:todayList}`;
    wire(box);
    box.querySelectorAll('[data-bv]').forEach(b=>b.addEventListener('click',()=>{bview=b.dataset.bv;store.set('hfdo.bview',bview);renderBonus();}));
  }
  let watched=null;
  function watchBonus(){const card=document.getElementById('hf-bonus-widget');if(!card||card===watched)return;watched=card;
    new MutationObserver(()=>{if(!card.querySelector(':scope>.hfdo-bonus'))renderBonus();}).observe(card,{childList:true});}
  function boot(){load();const prev=window.tab;
    if(typeof prev==='function'&&!prev.__hfdo){const wrapped=function(key,...a){const r=prev.apply(this,[key,...a]);
      if(['control','conquer','today','weekly','create'].includes(key))load();return r;};wrapped.__hfdo=true;window.tab=wrapped;}}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
  window.hfDailyOps={reload:load};
})();
