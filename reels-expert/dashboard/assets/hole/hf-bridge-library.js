/* Page organization and protection summaries. All management edits remain drafts until Publish. */
(function(){
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const sources=[['instagram','Instagram'],['facebook','Facebook'],['tiktok','TikTok'],['x','X'],['youtube','YouTube'],['threads','Threads'],['other','Other']];
  function pageSource(page,accounts){return page.source||(accounts.find(a=>a.id===page.account_id)?.handle?'instagram':'other');}
  function visiblePages(ctx){
    const folders=ctx.state.filterFolders||[],source=ctx.state.filterSource||'all';
    return (ctx.config?.pages||[]).filter(p=>(source==='all'||pageSource(p,ctx.accounts)===source)&&(!folders.length||folders.includes(p.folder_id||'@unfiled')));
  }
  function visibleRows(ctx,rows){
    if((ctx.state.filterSource||'all')==='all'&&!(ctx.state.filterFolders||[]).length)return rows;
    const ids=new Set(visiblePages(ctx).map(p=>p.id));return rows.filter(row=>ids.has(row.page_id));
  }
  function filters(ctx,scope){
    const selected=ctx.state.filterFolders||[],folders=ctx.config?.folders||[];
    const label=!selected.length?'All folders':selected.length===1?(selected[0]==='@unfiled'?'Unfiled':folders.find(f=>f.id===selected[0])?.name||'Folder'):selected.length+' folders';
    return `<div class="hfb-library-filters"><div><label for="hfb-${scope}-source">Source</label><select id="hfb-${scope}-source" data-insight-field="source" aria-label="Page source filter"><option value="all">All sources</option>${sources.map(([value,name])=>`<option value="${value}"${ctx.state.filterSource===value?' selected':''}>${name}</option>`).join('')}</select></div>
      <button type="button" class="btn small ghost" data-act="folder-filter" aria-label="Filter by folders">${esc(label)}</button><button type="button" class="hfb-linkbtn" data-act="folders-open">Manage folders</button>${selected.length||ctx.state.filterSource&&ctx.state.filterSource!=='all'?'<button type="button" class="hfb-linkbtn" data-act="clear-filters">Clear filters</button>':''}</div>`;
  }
  function folderDialog(editor){
    const assignments=Object.values(editor.assignments),rows=editor.folders;
    return `<p class="hfb-hint">Rename folders or remove them without deleting their pages. Changes apply after Publish.</p><div class="hfb-folder-list">${rows.map(f=>`<div class="hfb-folder-row"><label class="hf-sr" for="folder-${esc(f.id)}">Folder name</label><input id="folder-${esc(f.id)}" data-folder-name="${esc(f.id)}" value="${esc(f.name)}" maxlength="80" autocomplete="off"><small>${assignments.filter(id=>id===f.id).length} pages</small><button type="button" class="hfb-iconbtn" data-act="folder-remove" data-id="${esc(f.id)}" aria-label="Remove folder ${esc(f.name)}">×</button></div>`).join('')||'<p class="hfb-empty-note">No folders yet.</p>'}</div>
      <div class="hfb-folder-add"><label class="hf-sr" for="hfbFolderNewName">New folder name</label><input id="hfbFolderNewName" placeholder="New folder name" maxlength="80" value="${esc(editor.newName||'')}" autocomplete="off"><button type="button" class="btn small ghost" data-act="folder-add"${rows.length>=200?' disabled':''}>Add folder</button></div>
      <p class="hfb-err" data-folder-error role="alert">${esc(editor.error||'')}</p><div class="hfb-dialog-actions"><button type="button" class="btn small ghost" data-act="dialog-close">Cancel</button><button type="button" class="btn small" data-act="folders-done">Done</button></div>`;
  }
  function folderFilter(ctx,selected){
    return `<div class="hfb-folder-filter-list"><label class="hfb-country-row"><input type="checkbox" data-folder-all${!selected.size?' checked':''}>All folders</label>${[{id:'@unfiled',name:'Unfiled'},...(ctx.config?.folders||[])].map(f=>`<label class="hfb-country-row"><input type="checkbox" data-filter-folder="${esc(f.id)}"${selected.has(f.id)?' checked':''}><span>${esc(f.name)}</span></label>`).join('')}</div><div class="hfb-dialog-actions"><button type="button" class="btn small ghost" data-act="dialog-close">Cancel</button><button type="button" class="btn small" data-act="folder-filter-done">Apply filter</button></div>`;
  }
  function protectionSummary(page){
    const age=page.deeplink.mode==='direct'||page.protection.age_check||page.links.some(l=>l.visible&&l.adult),ip=page.protection.ip_check;
    const points=(ip==='strict'?2:ip==='standard'?1:0)+(page.protection.human_check?1:0)+(age?1:0);
    const chosen=[ip!=='off'?(ip==='strict'?'Strict IP':'Standard IP'):'',page.protection.human_check?'Human Check':'',age?'18+ confirmation':''].filter(Boolean);
    return `<div class="hfb-protection-indicator"><div><span>Conversion</span><span>Safety</span></div><div class="hfb-protection-track" role="meter" aria-label="Selected protection checks" aria-valuemin="0" aria-valuemax="4" aria-valuenow="${points}" aria-valuetext="${esc(chosen.join(', ')||'No optional checks selected')}" style="--checks:${25*points}%"><i></i></div><p><span>More checks can add visitor friction</span><span>Indicative</span></p><small>${esc(chosen.join(' · ')||'No optional checks selected')}. Based on selected settings, not a measured conversion forecast.</small></div>`;
  }
  function networkPanel(status,busy,error){
    const ready=status?.ready,enabled=status?.enabled,hasKey=status?.has_api_key;
    const state=error?'Check connection':!enabled?'Off':ready?'Connected':'Needs attention';
    return `<div class="hf-card"><div class="hf-card-head"><div><h3>Network intelligence</h3><p>Detect VPNs, proxies, Tor, scraping networks and hosting IPs.</p></div><span class="hfb-domain-state${ready?' is-ready':''}">${state}</span></div>
      <p class="hfb-hint">Standard blocks detected anonymous connections. Strict also blocks hosting networks. No extra visitor challenge is added.</p>
      ${status?.error?`<p class="hfb-err" role="alert">${esc(status.error)}</p>`:''}${error?`<p class="hfb-err" role="alert">${esc(error)}</p>`:''}
      <form data-hfb-form="network"><div class="hfb-check-row"><input type="checkbox" id="hfb-network-enabled" name="enabled"${enabled?' checked':''}><label for="hfb-network-enabled">Use network intelligence for Standard and Strict</label></div>
      <div class="hfb-check-row"><input type="checkbox" id="hfb-network-fail" name="fail_closed"${status?.fail_closed!==false?' checked':''}><label for="hfb-network-fail">Block access when the service cannot check a new visitor</label></div>
      <details class="hfb-details"><summary>${hasKey?'Update provider API key':'Optional free provider API key'}</summary><div class="hfb-field"><label for="hfb-network-key">Proxycheck API key</label><input type="password" id="hfb-network-key" name="api_key" placeholder="${hasKey?'Saved on server; leave blank to keep it':'Optional · leave blank for 100 free checks/day'}" autocomplete="new-password"></div>${hasKey?'<label class="hfb-check-row"><input type="checkbox" name="remove_key">Remove saved key and use the account-free tier</label>':''}<a class="hfb-linkbtn" href="https://proxycheck.io/dashboard/" target="_blank" rel="noopener noreferrer">Get a free key ↗</a></details>
      <p class="hfb-hint">Proxycheck.io receives the visitor IP for this check. Results are cached; raw IPs are not stored in your analytics. No account: 100 checks/day. A free key: 1,000/day. No plan is purchased automatically.</p>
      ${status?.daily_limit?`<p class="hfb-network-usage">${+status.lookups_today||0} / ${+status.daily_limit} bridge lookups today · ${+status.cached_results||0} cached results</p>`:''}${status?.last_error?`<p class="hfb-err" role="status">${esc(status.last_error)}${status.retry_at?' · retry after '+esc(new Date(status.retry_at).toLocaleString()):''}</p>`:''}
      <div class="hfb-network-actions"><button type="submit" class="btn small"${busy?' disabled':''}>${busy?'Checking…':'Save connection'}</button><button type="button" class="btn small ghost" data-act="network-test"${busy||!enabled?' disabled':''}>Test connection</button></div></form><p class="hfb-hint">Connection settings apply to all pages using IP checks. Page-specific protection choices still require Publish.</p></div>`;
  }
  window.HFBridgeLibrary=Object.freeze({sources,pageSource,visiblePages,visibleRows,filters,folderDialog,folderFilter,protectionSummary,networkPanel});
})();
