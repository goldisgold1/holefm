/* Read-only bridge reporting. Existing totals are retained; missing historic details stay unknown. */
(function(){
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num=value=>new Intl.NumberFormat('en-US',{maximumFractionDigits:1}).format(+value||0);
  const rate=(clicks,visits)=>visits?num(100*clicks/visits)+'%':'—';
  const sum=(rows,key)=>rows.reduce((n,row)=>n+(+row[key]||0),0);
  const colours=['#a78bfa','#38bdf8','#fb7185','#34d399','#fbbf24','#f472b6','#a3e635','#fb923c'];
  const day=value=>value.toISOString().slice(0,10);
  function dates(state){
    const end=new Date();end.setUTCHours(0,0,0,0);
    if(state.range==='custom')return {from:state.insightFrom||day(new Date(end.getTime()-6*864e5)),to:state.insightTo||day(end)};
    if(state.range===-1)end.setUTCDate(end.getUTCDate()-1);
    return {from:day(new Date(end.getTime()-(Math.max(1,+state.range||1)-1)*864e5)),to:day(end)};
  }
  function validRange(range){
    const parse=value=>/^\d{4}-\d{2}-\d{2}$/.test(value)&&Number.isFinite(Date.parse(value+'T00:00:00Z'))&&day(new Date(value+'T00:00:00Z'))===value;
    if(!parse(range.from)||!parse(range.to)||range.from>range.to)return 'Choose a valid start and end date.';
    if(range.to>day(new Date()))return 'Choose dates through today (UTC).';
    return (Date.parse(range.to)-Date.parse(range.from))/864e5>365?'Choose a range of 366 days or fewer.':'';
  }
  function period(state,label){
    const range=dates(state),prefix=label==='Overview period'?'overview':'insights';
    return `<div class="hfb-insight-period"><div class="hfb-seg" role="group" aria-label="${label}">${[[0,'Today'],[-1,'Yesterday'],[7,'7d'],[30,'30d'],[90,'90d'],['custom','Custom']].map(([value,title])=>`<button type="button" data-act="range" data-range="${value}" aria-pressed="${state.range===value}">${title}</button>`).join('')}</div>
      ${state.range==='custom'?`<div class="hfb-date-range"><label for="hfb-${prefix}-from">From</label><input type="date" id="hfb-${prefix}-from" data-insight-date="from" value="${esc(range.from)}" max="${day(new Date())}"><label for="hfb-${prefix}-to">To</label><input type="date" id="hfb-${prefix}-to" data-insight-date="to" value="${esc(range.to)}" max="${day(new Date())}"><button type="button" class="btn small ghost" data-act="insights-dates">Apply dates</button></div>`:''}</div>`;
  }
  function total(rows){return {visits:sum(rows,'visits'),clicks:sum(rows,'clicks'),us:sum(rows,'us_clicks')};}
  function overview(ctx){
    const {state,config,accounts}=ctx,library=window.HFBridgeLibrary,loading=!state.stats||state.stats.loading,error=state.stats?.error,rows=library?.visibleRows(ctx,state.stats?.accounts||[])||state.stats?.accounts||[],counts=total(rows);
    const pages=library?.visiblePages(ctx)||config?.pages||[],account=id=>accounts.find(a=>a.id===id)?.label||id,selected=state.selectedPages||new Set(),selection=pages.filter(p=>selected.has(p.id));
    return `<div class="hf-card hfb-overview"><div class="hf-card-head"><div><h3>Bridge overview</h3><p>Views, clicks and CTR across your published pages.</p></div><button type="button" class="btn small ghost" data-act="all-insights">All-page insights</button></div>
      ${library?.filters(ctx,'overview')||''}${period(state,'Overview period')}${state.insightError?`<p class="hfb-err" role="alert">${esc(state.insightError)}</p>`:''}
      ${error?`<p class="hfb-err" role="alert">${esc(error)}</p><button type="button" class="btn small ghost" data-act="stats-retry">Try again</button>`:`<div class="hfb-overview-totals"><span><b>${loading?'…':num(counts.visits)}</b> views</span><span><b>${loading?'…':num(counts.clicks)}</b> clicks</span><span><b>${loading?'…':rate(counts.clicks,counts.visits)}</b> CTR</span></div>`}
      ${selection.length?`<div class="hfb-bulk-actions" role="group" aria-label="Selected page actions"><span>${selection.length} selected</span><label class="hf-sr" for="hfb-bulk-folder">Move selected pages to folder</label><select id="hfb-bulk-folder" data-bulk-folder><option value="@choose">Move to folder…</option><option value="">Unfiled</option>${(ctx.draft?.folders||config.folders||[]).map(f=>`<option value="${esc(f.id)}">${esc(f.name)}</option>`).join('')}</select><button type="button" class="btn small ghost" data-act="bulk-remove">Remove selected</button><button type="button" class="hfb-linkbtn" data-act="selection-clear">Clear selection</button></div>`:''}
      <div class="hfb-table-wrap"><table class="hfb-table hfb-overview-table" aria-label="Bridge page performance"><thead><tr><th class="hfb-select-cell"><input type="checkbox" data-select-all-pages aria-label="Select all visible pages"${pages.length&&selection.length===pages.length?' checked':''}${!pages.length?' disabled':''}></th><th>Page</th><th>Account</th><th>Type</th><th>Source</th><th>Views</th><th>Clicks</th><th>CTR</th><th><span class="hf-sr">Actions</span></th></tr></thead><tbody>${pages.map(p=>{
        const item=total(rows.filter(row=>row.page_id===p.id)),urls=(config.routes||[]).filter(r=>r.page_id===p.id&&!['localhost','127.0.0.1'].includes(r.host));
        const folder=(config.folders||[]).find(f=>f.id===p.folder_id)?.name,source=library?.sources.find(([v])=>v===library.pageSource(p,accounts))?.[1]||'Other',exists=(ctx.draft||config).pages.some(pg=>pg.id===p.id);
        return `<tr${p.id===ctx.page?.id?' class="is-selected"':''}><td class="hfb-select-cell"><input type="checkbox" data-select-page="${esc(p.id)}" aria-label="Select ${esc(p.name)}"${selected.has(p.id)?' checked':''}></td><td><button type="button" class="hfb-linkbtn" data-act="overview-edit" data-id="${esc(p.id)}"${exists?'':' disabled'}>${esc(p.name)}</button><small>${urls.length?urls.map(r=>esc(r.host+r.path)).join('<br>'):'No public address'}${!p.enabled?' · Off':''}${folder?' · '+esc(folder):''}${!exists?' · Removed in draft':''}</small></td><td>${esc(account(p.account_id))}</td><td>${p.deeplink.mode==='direct'?'Direct link':'Landing page'}</td><td>${esc(source)}</td><td>${loading||error?'—':num(item.visits)}</td><td>${loading||error?'—':num(item.clicks)}</td><td>${loading||error?'—':rate(item.clicks,item.visits)}</td><td><div class="hfb-row-actions"><button type="button" class="btn small ghost" data-act="page-insights" data-id="${esc(p.id)}" aria-label="Insights for ${esc(p.name)}">Insights</button><button type="button" class="hfb-linkbtn" data-act="overview-edit" data-id="${esc(p.id)}" aria-label="Edit ${esc(p.name)}"${exists?'':' disabled'}>Edit</button><button type="button" class="hfb-linkbtn" data-act="page-copy" data-id="${esc(p.id)}" aria-label="Copy address for ${esc(p.name)}">Copy</button><button type="button" class="hfb-linkbtn" data-act="page-duplicate" data-id="${esc(p.id)}" aria-label="Duplicate ${esc(p.name)}"${exists&&(ctx.draft||config).pages.length<200?'':' disabled'}>Duplicate</button><button type="button" class="hfb-linkbtn" data-act="page-remove" data-id="${esc(p.id)}" aria-label="Remove ${esc(p.name)}"${exists&&(ctx.draft||config).pages.length>1?'':' disabled'}>Remove</button></div></td></tr>`;
      }).join('')||'<tr><td colspan="9">No pages match these filters.</td></tr>'}</tbody></table></div><p class="hfb-hint">${state.stats?.period?esc(state.stats.period.from)+' — '+esc(state.stats.period.to)+' · UTC. ':''}Views and clicks count requests, not unique people or confirmed arrivals.</p></div>`;
  }
  function combined(rows,key,label='value'){
    const values=new Map();
    for(const row of rows)for(const item of row[key]||[]){const value=String(item[label]??'Unknown'),prior=values.get(value)||{value,visits:0,clicks:0};prior.visits+=+item.visits||0;prior.clicks+=+item.clicks||0;values.set(value,prior);}
    return [...values.values()].sort((a,b)=>b.visits-a.visits||b.clicks-a.clicks||a.value.localeCompare(b.value));
  }
  function breakdown(title,rows,label){
    return `<div class="hf-card hfb-insight-breakdown"><div class="hf-card-head"><h3>${title}</h3></div>${rows.length?`<div class="hfb-table-wrap"><table class="hfb-table" aria-label="${title}"><thead><tr><th>${label}</th><th>Views</th><th>Clicks</th></tr></thead><tbody>${rows.map(row=>`<tr><td>${esc(row.value)}<span class="hfb-mini-bar" aria-hidden="true"><i style="width:${Math.max(0,Math.min(100,100*row.visits/Math.max(1,...rows.map(r=>r.visits))))}%"></i></span></td><td>${num(row.visits)}</td><td>${num(row.clicks)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="hfb-empty-note">No activity in this period.</p>'}</div>`;
  }
  function chart(ctx,rows){
    const {state}=ctx,range=state.stats.period,metric=state.insightMetric||'visits',byURL=state.insightSplit==='url',hourly=range.from===range.to&&!byURL;
    const labels=[];
    if(hourly){for(let hour=0;hour<24;hour++)labels.push(range.from+'T'+String(hour).padStart(2,'0'));}
    else for(let stamp=Date.parse(range.from+'T00:00:00Z'),end=Date.parse(range.to+'T00:00:00Z');stamp<=end&&labels.length<366;stamp+=864e5)labels.push(day(new Date(stamp)));
    let series;
    if(!byURL){const data=combined(rows,hourly?'hourly':'daily',hourly?'hour':'day');series=[{name:'Total',data}];}
    else {
      const buckets=new Map();
      for(const row of rows){
        for(const entry of row.url_daily||[]){const name=entry.value||'Unknown',list=buckets.get(name)||[];list.push({value:entry.day,visits:entry.visits,clicks:entry.clicks});buckets.set(name,list);}
        for(const entry of row.daily||[]){const known=(row.url_daily||[]).filter(u=>u.day===entry.day),visits=Math.max(0,entry.visits-sum(known,'visits')),clicks=Math.max(0,entry.clicks-sum(known,'clicks'));
          if(visits||clicks){const list=buckets.get('Unknown (older data)')||[];list.push({value:entry.day,visits,clicks});buckets.set('Unknown (older data)',list);}}
      }
      const ordered=[...buckets.entries()].sort((a,b)=>sum(b[1],'visits')-sum(a[1],'visits'));
      series=ordered.slice(0,7).map(([name,data])=>({name,data}));
      if(ordered.length>7)series.push({name:'Other URLs',data:ordered.slice(7).flatMap(([,data])=>data)});
      if(!series.length)series=[{name:'No activity',data:[]}];
    }
    const value=entry=>metric==='ctr'?(entry.visits?100*entry.clicks/entry.visits:0):+entry[metric]||0;
    series=series.map((s,i)=>{const merged=new Map();for(const item of s.data){const prior=merged.get(item.value)||{visits:0,clicks:0};prior.visits+=+item.visits||0;prior.clicks+=+item.clicks||0;merged.set(item.value,prior);}return {...s,color:colours[(i+(+state.insightColor||0))%colours.length],values:labels.map(label=>value(merged.get(label)||{visits:0,clicks:0}))};});
    const max=Math.max(2,...series.flatMap(s=>s.values)),left=48,right=900,top=20,bottom=205,x=i=>left+(labels.length===1?(right-left)/2:i*(right-left)/(labels.length-1)),y=v=>bottom-v/max*(bottom-top);
    const name=metric==='clicks'?'Link clicks':metric==='ctr'?'CTR':'Page views',counts=total(rows),main=metric==='ctr'?rate(counts.clicks,counts.visits):num(counts[metric]);
    const missing=hourly?rows.reduce((n,r)=>n+(r.hourly_unattributed?.[metric==='clicks'?'clicks':'visits']||0),0):0;
    const tick=i=>hourly?labels[i].slice(11)+':00':labels[i].slice(5),indexes=[...new Set([0,Math.round((labels.length-1)/4),Math.round((labels.length-1)/2),Math.round(3*(labels.length-1)/4),labels.length-1])];
    return `<div class="hf-card hfb-activity"><div class="hf-card-head"><div><h3>Activity</h3><p>${esc(range.from)} — ${esc(range.to)} · ${hourly?'Hourly':'Daily'} totals · UTC</p></div><button type="button" class="btn small ghost" data-act="insights-colour" aria-label="Change chart colours">Colours</button></div>
      <div class="hfb-chart-controls"><label class="hf-sr" for="hfb-insight-metric">Activity metric</label><select id="hfb-insight-metric" data-insight-field="metric">${[['visits','Page views'],['clicks','Link clicks'],['ctr','CTR']].map(([v,l])=>`<option value="${v}"${metric===v?' selected':''}>${l}</option>`).join('')}</select><div class="hfb-seg" role="group" aria-label="Activity grouping">${[['total','Total'],['url','By URL']].map(([v,l])=>`<button type="button" data-act="insights-split" data-value="${v}" aria-pressed="${(byURL?'url':'total')===v}">${l}</button>`).join('')}</div><div class="hfb-chart-value"><small>${name}</small><b>${main}</b></div></div>
      <svg class="hfb-activity-chart" viewBox="0 0 920 245" role="img" aria-label="${name} activity chart"><title>${name} by ${hourly?'hour':'day'} in UTC</title>${[0,max/2,max].map(v=>`<line x1="${left}" x2="${right}" y1="${y(v)}" y2="${y(v)}" class="hfb-chart-grid"/><text x="${left-10}" y="${y(v)+4}" text-anchor="end">${num(v)}${metric==='ctr'?'%':''}</text>`).join('')}
      ${indexes.map(i=>`<text x="${x(i)}" y="232" text-anchor="middle">${tick(i)}</text>`).join('')}${series.map(s=>`<polyline points="${s.values.map((v,i)=>`${x(i)},${y(v)}`).join(' ')}" fill="none" stroke="${s.color}" stroke-width="2.5"/>${s.values.map((v,i)=>`<circle cx="${x(i)}" cy="${y(v)}" r="${s.values.length===1?4:2.5}" fill="${s.color}"><title>${esc(s.name)} · ${esc(labels[i])}: ${num(v)}${metric==='ctr'?'%':''}</title></circle>`).join('')}`).join('')}</svg>
      <div class="hfb-chart-legend">${series.map(s=>`<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>
      ${missing?`<p class="hfb-hint">${num(missing)} earlier ${metric==='clicks'?'clicks':'views'} have no recorded hour. They remain in the total and daily history.</p>`:''}${byURL?'<p class="hfb-hint">By URL uses daily totals. Unknown URL means the original address was not recorded.</p>':''}
      <details class="hfb-details"><summary>View chart data</summary><div class="hfb-table-wrap"><table class="hfb-table" aria-label="Activity data"><thead><tr><th>${hourly?'Hour':'Day'} (UTC)</th>${series.map(s=>`<th>${esc(s.name)}</th>`).join('')}</tr></thead><tbody>${labels.map((label,i)=>`<tr><td>${esc(label)}</td>${series.map(s=>`<td>${num(s.values[i])}${metric==='ctr'?'%':''}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details></div>`;
  }
  function panel(ctx){
    const {state,config,page}=ctx,library=window.HFBridgeLibrary,pages=library?.visiblePages(ctx)||config?.pages||[],scope=state.insightPage==='current'?page?.id:state.insightPage;
    const filter=`<div class="hfb-insights-heading"><div><h3>Insights</h3><p>Performance across your bridge pages.</p></div><div class="hfb-insights-actions"><label class="hf-sr" for="hfb-insight-page">Insight page</label><select id="hfb-insight-page" data-insight-field="page"><option value="all"${scope==='all'?' selected':''}>All pages</option>${pages.map(p=>`<option value="${esc(p.id)}"${scope===p.id?' selected':''}>${esc(p.name)} · ${esc(p.id)}</option>`).join('')}</select><button type="button" class="btn small ghost" data-act="stats-retry">Refresh</button></div></div>${library?.filters(ctx,'insights')||''}${period(state,'Stats period')}${state.insightError?`<p class="hfb-err" role="alert">${esc(state.insightError)}</p>`:''}`;
    if(!state.stats||state.stats.loading)return `${filter}<div class="hf-card" aria-busy="true"><p class="hfb-empty-note">Loading insights…</p></div>`;
    if(state.stats.error)return `${filter}<div class="hf-card"><p class="hfb-err" role="alert">${esc(state.stats.error)}</p></div>`;
    const rows=(library?.visibleRows(ctx,state.stats.accounts||[])||state.stats.accounts||[]).filter(row=>scope==='all'||row.page_id===scope),counts=total(rows),countries=combined(rows,'countries','country').map(r=>({...r,value:r.value==='XX'?'Unknown':r.value==='T1'?'Tor':window.HFBridgeCountries?.countries.find(c=>c.code===r.value)?.name||r.value}));
    const links=[];
    for(const row of rows)for(const link of row.links||[]){const p=pages.find(p=>p.id===row.page_id);links.push({...link,page:p?.name||row.page_id,title:p?.links.find(l=>l.id===link.link_id)?.title||'Removed link'});}
    const linkTotal=sum(links,'clicks'),unassigned=Math.max(0,counts.clicks-linkTotal);
    return `${filter}<div class="hf-card"><div class="hfb-metrics">${[['Page visits',num(counts.visits)],['Link clicks',num(counts.clicks)],['Click rate',rate(counts.clicks,counts.visits)],['US click share',counts.clicks?num(100*counts.us/counts.clicks)+'%':'—']].map(([label,value])=>`<div><small>${label}</small><b>${value}</b></div>`).join('')}</div>${!rows.length?'<p class="hfb-empty-note">No activity recorded for this page in this period.</p>':''}<p class="hfb-hint">${state.statsFetchedAt?'Last refreshed '+esc(new Date(state.statsFetchedAt).toLocaleTimeString())+'. ':''}Views and clicks are requests, not unique people or confirmed arrivals. Blocked requests and incomplete Human Checks are excluded.</p></div>
      ${chart(ctx,rows)}<div class="hfb-insight-grid">${breakdown('Countries',countries,'Country')}${breakdown('Traffic sources',combined(rows,'sources'),'Source')}${breakdown('Devices',combined(rows,'devices'),'Device')}${breakdown('Top browsers',combined(rows,'browsers'),'Browser')}</div>
      <div class="hf-card"><div class="hf-card-head"><h3>Clicks by link</h3></div>${links.length?`<div class="hfb-table-wrap"><table class="hfb-table" aria-label="Link performance"><thead><tr>${scope==='all'?'<th>Page</th>':''}<th>Link</th><th>Clicks</th><th>US clicks</th></tr></thead><tbody>${links.sort((a,b)=>b.clicks-a.clicks).map(l=>`<tr>${scope==='all'?`<td>${esc(l.page)}</td>`:''}<td>${esc(l.title)}</td><td>${num(l.clicks)}</td><td>${num(l.us_clicks)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="hfb-empty-note">Link clicks will appear here.</p>'}${unassigned?`<p class="hfb-hint">${num(unassigned)} older clicks have no recorded card ID.</p>`:''}</div>
      ${breakdown('Page addresses',combined(rows,'urls'),'URL')}<p class="hfb-hint">Source, device and browser labels use available request information and may be missing or inaccurate. Older missing details remain unknown. No raw IP, full user agent or URL query string is stored.</p>`;
  }
  window.HFBridgeInsights=Object.freeze({dates,validRange,overview,panel});
})();
