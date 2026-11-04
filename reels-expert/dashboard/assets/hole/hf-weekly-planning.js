/* Weekly work planning. Work completion never changes a Test decision or publication schedule. */
(() => {
  'use strict';
  const ENDPOINT = '/api/work-planning', NEW = '__new__';
  const KINDS = {account_setup:'Account setup',qualification_prep:'Qualification preparation',source_research:'Source research',usr_thesis:'USR thesis',cluster_format_selection:'Cluster × Format selection',ec_selection:'EC selection',ec_writing:'EC writing',ec_approval:'EC approval',variable_locks:'Variable locks',ec_batch:'EC batch',reel_batch:'Reel batch preparation',reel_generation:'Generate or repurpose Reels',reel_review:'Reel review',reel_scheduling:'Reel scheduling',stories:'Stories',carousel:'Carousel',production_supply:'Fresh Production supply',production_review:'Production review',weekly_review:'Weekly review',next_week_planning:'Next-week planning',test:'Test work',custom:'Custom work'};
  const STATUSES = {planned:'Planned', in_progress:'In progress', waiting:'Waiting', blocked:'Blocked', done:'Done', cancelled:'Cancelled'};
  const LINK_FIELDS = {profile_id:'Account', test_id:'Test', reel_batch_id:'Reel batch'};
  const LINK_CHOICES = {profile_id:'accounts', test_id:'tests', reel_batch_id:'reel_batches'};
  const records = new Map();
  let active = null, editor = null, chosenWeek = '', boardSequence = 0, requestSequence = 0;
  const esc = value => String(value == null ? '' : value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const copy = value => JSON.parse(JSON.stringify(value));
  const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
  const current = session => active === session && session.box.isConnected;
  const editing = session => editor === session && session.box.isConnected;
  function validDate(value) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value || '')) return false;
    const [y,m,d] = value.split('-').map(Number);
    const days = [31, y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0) ? 29 : 28,31,30,31,30,31,31,30,31,30,31];
    return y >= 1 && m >= 1 && m <= 12 && d >= 1 && d <= days[m-1];
  }
  function dateAt(value) { return new Date(value + 'T12:00:00Z'); }
  function shiftDate(value, days) { const d = dateAt(value); d.setUTCDate(d.getUTCDate() + days); return d.toISOString().slice(0,10); }
  function dayLabel(value) { return dateAt(value).toLocaleDateString('en-US', {timeZone:'UTC', weekday:'short',month:'short',day:'numeric'}); }
  function taskValid(task) {
    return task && typeof task.id === 'string' && task.id !== '' && typeof task.title === 'string' && own(KINDS,task.kind) &&
      own(STATUSES,task.status) && own(task,'scheduled_date') && (task.scheduled_date === null || validDate(task.scheduled_date)) &&
      typeof task.owner === 'string' && task.links && typeof task.links === 'object' && !Array.isArray(task.links) &&
      (!own(task,'done_checks') || (Array.isArray(task.done_checks) && task.done_checks.length<=20 && task.done_checks.every(c=>c && typeof c.text==='string' && c.text.trim() && c.text.length<=240 && typeof c.done==='boolean')));
  }
  function choicesValid(choices) { return choices && ['owners','accounts','tests','ecs','reel_batches'].every(key => Array.isArray(choices[key])); }
  const ecIds = links => Array.isArray(links && links.ec_ids) ? links.ec_ids : links && links.ec_id ? [links.ec_id] : [];
  const linksLocked = task => !!task && (task.links_editable === false || (!!task.source_key && !task.source_key.startsWith('manual:')));
  function kindChoices(result) { return Array.isArray(result.kind_choices) && result.kind_choices.length ? result.kind_choices.filter(row=>row && typeof row.id==='string' && own(KINDS,row.id)) : Object.keys(KINDS).map(id=>({id,label:KINDS[id]})); }
  function viewValid(view) {
    return view && view.ok === true && typeof view.revision === 'string' && view.revision && validDate(view.week_start) &&
      Array.isArray(view.tasks) && Array.isArray(view.unscheduled) && view.tasks.every(taskValid) && view.unscheduled.every(taskValid) && choicesValid(view.choices);
  }
  function requestId() { return window.crypto && typeof window.crypto.randomUUID === 'function' ? window.crypto.randomUUID() : 'work-' + Date.now().toString(36) + '-' + (++requestSequence).toString(36) + '-' + Math.random().toString(36).slice(2); }
  async function api(url, body) {
    let response, result;
    try { response = await fetch(url,{method:body ? 'POST':'GET',credentials:'same-origin',cache:'no-store',...(body ? {headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {})}); }
    catch (_) { const e = new Error(body ? 'Connection interrupted. This change may have been saved.' : 'Could not load the work plan. Check your connection and try again.'); e.ambiguous = !!body; throw e; }
    try { result = await response.json(); }
    catch (_) { const e = new Error('The server returned an unreadable response.'); e.ambiguous = !!body && (response.ok || response.status >= 500); throw e; }
    if (!response.ok || !result || result.ok !== true) {
      const e = new Error(result && (result.error || result.message) || 'Request failed (HTTP ' + response.status + ').');
      e.ambiguous = !!body && (response.status >= 500 || response.status === 408 || (response.ok && !(result && result.error)));
      throw e;
    }
    return result;
  }
  function styles() {
    if (document.querySelector('[data-wp-style]')) return;
    const style = document.createElement('style'); style.setAttribute('data-wp-style','');
    style.textContent = `.hf-wp{color:var(--txt,#e1e4e8)}.hf-wp-bar,.hf-wp-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.hf-wp-bar{justify-content:space-between;margin-bottom:16px}.hf-wp-bar h2,.hf-wp-bar p{margin:0}.hf-wp-note{font-size:12px;color:var(--mut,#9da5ad);line-height:1.6}.hf-wp-grid{display:grid;grid-template-columns:repeat(7,minmax(140px,1fr));gap:9px;overflow-x:auto;align-items:start}.hf-wp-day{min-height:170px;background:var(--soft,rgba(49,54,59,.35));border:1px solid var(--hl,#40454a);border-radius:12px;padding:10px}.hf-wp-day.is-today{border-color:var(--violet,#a78bfa)}.hf-wp-day h3{font-size:12px;margin:0 0 9px}.hf-wp-day h3 span{display:block;font-size:11px;color:var(--mut,#9da5ad);font-weight:400}.hf-wp-card{border:1px solid var(--hl,#40454a);border-radius:10px;padding:10px;margin-bottom:8px;background:var(--card,#24292e);overflow-wrap:anywhere}.hf-wp-card button[data-wp-open]{display:block;width:100%;padding:0;border:0;background:none;color:var(--txt,#e1e4e8);font:600 13px/1.5 var(--sans,sans-serif);text-align:left;cursor:pointer}.hf-wp-card button[data-wp-open]:hover{text-decoration:underline}.hf-wp-card p{margin:5px 0 0}.hf-wp-meta{display:flex;gap:5px;flex-wrap:wrap;font-size:11px;color:var(--mut,#9da5ad)}.hf-wp-status{display:inline-block;padding:1px 6px;border-radius:5px;border:1px solid var(--hl,#40454a);font-size:11px}.hf-wp-status.done{color:#85d9a2}.hf-wp-status.blocked{color:#ffcf83}.hf-wp-status.cancelled{color:var(--mut,#9da5ad)}.hf-wp-id{display:block;font-size:10px;color:var(--mut,#9da5ad);margin-top:7px}.hf-wp-loose{margin-top:20px}.hf-wp-loose h3{font-size:15px;margin-bottom:3px}.hf-wp-loose-list,.hf-wp-today-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(215px,1fr));gap:10px}.hf-wp-empty{font-size:12px;color:var(--mut,#9da5ad);margin:12px 0}.hf-wp-error{color:#ff9b9b;font-size:13px}.hf-wp-overlay{position:fixed;inset:0;z-index:250;background:rgba(0,0,0,.7);display:flex;align-items:center;justify-content:center;padding:20px;color:var(--txt,#e1e4e8)}.hf-wp-editor{width:720px;max-width:100%;max-height:92vh;overflow-y:auto;padding:24px;background:var(--card,#24292e);border:1px solid var(--hl,#40454a);border-radius:16px;box-shadow:0 20px 65px #0008}.hf-wp-editor h2{font-size:18px;margin:0}.hf-wp-fields{display:grid;grid-template-columns:1fr 1fr;gap:13px;margin:16px 0}.hf-wp-fields label{display:flex;flex-direction:column;gap:5px}.hf-wp-fields input,.hf-wp-fields select,.hf-wp-fields textarea{box-sizing:border-box;width:100%;min-width:0}.hf-wp-wide{grid-column:1/-1}.hf-wp-editor textarea{min-height:70px}.hf-wp-editor button:disabled{opacity:.5;cursor:wait}.hf-wp-setup{padding:8px;border-left:2px solid var(--violet,#a78bfa);font-size:12px;margin-top:8px}.hf-wp-setup a{color:var(--violet,#a78bfa)}@media(max-width:1100px){.hf-wp-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.hf-wp-day{min-height:120px}}@media(max-width:600px){.hf-wp-grid,.hf-wp-fields{grid-template-columns:1fr}.hf-wp-wide{grid-column:auto}.hf-wp-overlay{padding:8px}.hf-wp-editor{padding:16px}}`;
    style.textContent += '.hf-wp-day-picker{width:420px}.hf-wp-card button[data-wp-schedule],.hf-wp-day-picker button{min-height:40px}.hf-wp-loose[data-wp-inbox]{margin:0 0 20px}';
    style.textContent += `.hf-wp-inbox>summary{display:flex;align-items:center;gap:8px;min-height:36px;box-sizing:border-box;padding:6px 10px;border:1px solid var(--hl,#40454a);border-radius:9px;list-style:none;font-size:13px;font-weight:600;cursor:pointer}.hf-wp-inbox>summary::-webkit-details-marker{display:none}.hf-wp-inbox>summary::before{content:'›';font-size:19px;line-height:1;transition:transform .15s}.hf-wp-inbox[open]>summary::before{transform:rotate(90deg)}.hf-wp-inbox>summary:focus-visible{outline:2px solid var(--violet,#a78bfa);outline-offset:2px}.hf-wp-inbox-count{padding:1px 6px;border-radius:6px;background:var(--soft,rgba(49,54,59,.35));color:var(--mut,#9da5ad);font-size:11px}.hf-wp-inbox-list{max-height:min(320px,50vh);overflow-y:auto;margin-top:5px;border:1px solid var(--hl,#40454a);border-radius:9px}.hf-wp-inbox-row{display:grid;grid-template-columns:minmax(0,1fr) auto auto;align-items:center;gap:10px;min-height:38px;box-sizing:border-box;padding:4px 10px;border-bottom:1px solid var(--hl,#40454a)}.hf-wp-inbox-row:last-child{border-bottom:0}.hf-wp-inbox-title{min-width:0;padding:4px 0;border:0;background:none;color:var(--txt,#e1e4e8);font:600 13px/1.4 var(--sans,sans-serif);text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}.hf-wp-inbox-title:hover{text-decoration:underline}.hf-wp-inbox-owner{max-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--mut,#9da5ad);font-size:11px}.hf-wp-inbox-row button[data-wp-schedule]{min-height:28px;padding:4px 8px;white-space:nowrap;font-size:12px}.hf-wp-inbox-list>.hf-wp-empty{padding:0 10px}@media(max-width:600px){.hf-wp-inbox-row{grid-template-columns:minmax(0,1fr) auto;gap:6px}.hf-wp-inbox-owner{display:none}}`;
    // Match Self's CurrentWeekTasks: bounded day columns and compact task rows.
    style.textContent += `.hf-wp{min-width:0}.hf-wp-grid{grid-template-columns:repeat(7,minmax(112px,1fr));gap:6px;scrollbar-width:thin;padding-bottom:4px}.hf-wp-grid:focus-visible{outline:2px solid var(--violet,#a78bfa);outline-offset:2px}.hf-wp-grid .hf-wp-day{display:flex;flex-direction:column;box-sizing:border-box;min-width:0;min-height:0;height:240px;padding:8px;border-radius:9px}.hf-wp-day-head{display:flex;align-items:baseline;justify-content:space-between;gap:4px;padding-bottom:7px;margin-bottom:3px;border-bottom:1px solid var(--hl,#40454a)}.hf-wp-day-head h3{margin:0;font-size:12px;line-height:1.4}.hf-wp-day-count{color:var(--mut,#9da5ad);font-size:11px;font-variant-numeric:tabular-nums}.hf-wp-day-tasks{flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin}.hf-wp-task{display:grid;grid-template-columns:minmax(0,1fr) 26px;gap:4px;margin:4px 0 6px;padding:5px 0 6px 6px;border:0;border-left:2px solid var(--violet,#a78bfa);border-bottom:1px solid var(--hl,#40454a);border-radius:0;background:transparent;overflow-wrap:break-word}.hf-wp-task.is-done{border-left-color:var(--good,#85d9a2)}.hf-wp-task.is-blocked{border-left-color:var(--warn,#ffcf83)}.hf-wp-task.is-cancelled{opacity:.7}.hf-wp-task button[data-wp-open]{min-width:0;min-height:44px;font-size:12px;line-height:1.4}.hf-wp-task-title{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden}.hf-wp-task.is-done .hf-wp-task-title{text-decoration:line-through;color:var(--mut,#9da5ad)}.hf-wp-task-copy{display:grid;min-width:0;gap:3px}.hf-wp-task-meta,.hf-wp-task-kind,.hf-wp-task-account{display:block;min-width:0;color:var(--mut,#9da5ad);font-size:11px;font-weight:400;line-height:1.4;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.hf-wp-task-copy .hf-wp-task-meta{margin-top:0}.hf-wp-task button.hf-wp-move{display:grid;place-items:center;align-self:start;min-height:28px;width:26px;padding:3px;border:0;border-radius:5px;background:transparent;color:var(--mut,#9da5ad);cursor:pointer}.hf-wp-move:hover{color:var(--txt,#e1e4e8);background:var(--soft,rgba(49,54,59,.35))}.hf-wp-task button:focus-visible{outline:2px solid var(--violet,#a78bfa);outline-offset:2px}.hf-wp-task-info{grid-column:1/-1;display:flex;align-items:center;gap:5px;min-width:0;font-size:11px;color:var(--mut,#9da5ad)}.hf-wp-task-info .hf-wp-task-kind{flex:1}.hf-wp-task-info .hf-wp-task-checks{white-space:nowrap;font-variant-numeric:tabular-nums}.hf-wp-task-warning{grid-column:1/-1;margin:0;font-size:11px;line-height:1.4;color:var(--warn,#ffcf83)}.hf-wp-day>button[data-wp-action=add]{align-self:flex-start;min-height:30px;margin-top:5px;padding:4px 7px;font-size:11px}.hf-wp-day .hf-wp-empty{font-size:11px;margin:9px 0}.hf-wp-scroll-hint{display:none}@media(max-width:850px){.hf-wp-grid{grid-template-columns:repeat(7,minmax(156px,1fr))}.hf-wp-scroll-hint{display:block;margin:4px 0 8px;font-size:12px;color:var(--mut,#9da5ad)}}@media(pointer:coarse){.hf-wp-task{grid-template-columns:minmax(0,1fr) 44px}.hf-wp-task button.hf-wp-move{width:44px;min-height:44px}.hf-wp-day>button[data-wp-action=add],.hf-wp-bar button,.hf-wp-inbox-row button[data-wp-schedule]{min-height:44px}}`;
    document.head.appendChild(style);
  }
  function setupContext(task) {
    if (task.kind !== 'account_setup') return '';
    const context = task.setup_context || {}, link = context.setup_link || task.setup_link || '', cooldown = context.cooldown_until || task.cooldown_until || '';
    const safeLink = /^https?:\/\/[^\s]+$/i.test(link);
    return '<div class="hf-wp-setup">' + (context.profile_id ? '<button type="button" class="btn small ghost" data-wp-setup="'+esc(context.profile_id)+'">Open setup checklist</button>' : '') + (context.error ? '<div role="alert">'+esc(context.error)+'</div>' : '') + (safeLink ? '<a href="' + esc(link) + '" target="_blank" rel="noopener noreferrer">Open account setup link</a>' : '') +
      (cooldown ? '<div>Cooldown until ' + esc(cooldown) + '</div>' : '') +
      (context.qualification_ready === true ? '<div>Ready for qualification. This is separate from QUALIFIED or Test PASS.</div>' : '<div>Choose the workday after reviewing the account setup and cooldown.</div>') + '</div>';
  }
  function card(task, choices = {}, showDate = false) {
    const owner = (choices.owners || []).find(row => row.id === task.owner), links = task.links || {};
    const account = (choices.accounts || []).find(row => row.id === links.profile_id);
    const ownerLabel = task.owner_label || owner && owner.label || task.owner || '';
    const checks = task.done_checks || [], moveLabel = task.scheduled_date ? 'Change day' : 'Choose day';
    // owner 2026-10-21: War map week. Tick = done (here and in the person's Self); drag = move to another day.
    const done = task.status === 'done', canTick = !['cancelled','waiting'].includes(task.status) && !task.source_waiting;
    const canMove = !['done','cancelled','waiting'].includes(task.status) && !task.source_waiting;
    const tick = '<button type="button" class="hf-wp-check" data-wp-tick="'+esc(task.id)+'" aria-pressed="'+done+'"'+(canTick?'':' disabled')+' aria-label="'+(done?'Reopen ':'Complete ')+esc(task.title)+'" title="'+(canTick?(done?'Reopen':'Mark done'):'Not tickable')+'">'+
      (done?'<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>':'<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/></svg>')+'</button>';
    return `<div class="hf-wp-card hf-wp-task is-${esc(task.status)}" data-wp-task="${esc(task.id)}"${canMove ? ' draggable="true"' : ''}>
      ${tick}<div class="hf-wp-task-copy"><button type="button" data-wp-open="${esc(task.id)}" title="${esc(task.title)}"><span class="hf-wp-task-title">${esc(task.title)}</span></button>
      <span class="hf-wp-task-meta" title="${esc(ownerLabel)}">${esc([ownerLabel,STATUSES[task.status]].filter(Boolean).join(' · '))}</span>
      ${account && !task.title.includes(account.label) ? '<span class="hf-wp-task-account">'+esc(account.label)+'</span>' : ''}
      ${showDate ? '<span class="hf-wp-task-meta">'+(task.scheduled_date ? esc(dayLabel(task.scheduled_date)) : 'Unscheduled')+(task.is_overdue ? ' · Overdue' : '')+'</span>' : ''}</div>
      ${!['done','cancelled','waiting'].includes(task.status) && !task.source_waiting ? '<button class="hf-wp-move" type="button" data-wp-schedule="'+esc(task.id)+'" title="'+moveLabel+'" aria-label="'+moveLabel+': '+esc(task.title)+'"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18m-7 4 3 3-3 3m-4-3h7"/></svg></button>' : ''}
      <div class="hf-wp-task-info"><span class="hf-wp-task-kind" title="${esc(KINDS[task.kind])}">${esc(KINDS[task.kind])}</span>${checks.length ? '<span class="hf-wp-task-checks">'+checks.filter(c=>c.done).length+'/'+checks.length+' checks</span>' : ''}</div>
      ${task.kind === 'account_setup' ? '<div class="hf-wp-task-info">'+setupContext(task)+'</div>' : ''}
      ${task.source_eligible === false ? '<p class="hf-wp-task-warning">Source no longer needs this work</p>' : ''}
      ${task.source_waiting ? '<p class="hf-wp-task-warning">Waiting · open for details</p>' : ''}
      ${canMove ? '<svg class="hf-wp-grip" width="10" height="14" viewBox="0 0 10 14" aria-hidden="true"><g fill="currentColor"><circle cx="3" cy="3" r="1.2"/><circle cx="7" cy="3" r="1.2"/><circle cx="3" cy="7" r="1.2"/><circle cx="7" cy="7" r="1.2"/><circle cx="3" cy="11" r="1.2"/><circle cx="7" cy="11" r="1.2"/></g></svg>' : ''}</div>`;
  }
  function constraints(task) {
    return (task.linked_test_planned_start ? '<p class="hf-wp-note">Test planned start: '+esc(task.linked_test_planned_start)+' (reference)</p>' : '') +
      (task.source_constraints || []).map(row=>'<p class="hf-wp-note">'+esc(row.label || 'Read due')+': '+esc(row.at)+'</p>').join('') +
      (task.source_eligible === false ? '<p class="hf-wp-note">The source no longer needs this work. Your saved plan is retained for review.</p>' : '');
  }
  function inbox(view, open = false) {
    const tasks = uniqueTasks(view.unscheduled);
    const rows = tasks.map(task => {
      const owner = (view.choices.owners || []).find(row => row.id === task.owner);
      return '<div class="hf-wp-inbox-row" data-wp-task="'+esc(task.id)+'"'+(!['done','cancelled','waiting'].includes(task.status) && !task.source_waiting ? ' draggable="true"' : '')+'><button type="button" class="hf-wp-inbox-title" data-wp-open="'+esc(task.id)+'" title="'+esc(task.title)+'">'+esc(task.title)+'</button><span class="hf-wp-inbox-owner">'+esc(task.owner_label || owner && owner.label || task.owner || '')+'</span>'+
        (!['done','cancelled','waiting'].includes(task.status) && !task.source_waiting ? '<button class="btn small ghost" type="button" data-wp-schedule="'+esc(task.id)+'">Choose day</button>' : '<span class="hf-wp-note">'+esc(STATUSES[task.status] || '')+'</span>')+'</div>';
    }).join('');
    return '<details class="hf-wp-loose hf-wp-inbox" data-wp-inbox'+(open ? ' open' : '')+'><summary><span>Unscheduled work</span><span class="hf-wp-inbox-count">'+tasks.length+'</span></summary><div class="hf-wp-inbox-list">'+(rows || '<p class="hf-wp-empty">No unscheduled work.</p>')+'</div></details>';
  }
  function uniqueTasks(tasks) { const seen = new Set(); return tasks.filter(task => { if (seen.has(task.id)) return false; seen.add(task.id); return true; }); }
  function paintBoard(session) {
    if (!current(session)) return;
    const view = session.view;
    const previousInbox = session.box.querySelector('[data-wp-inbox]');
    if (previousInbox) session.inboxOpen = previousInbox.open;
    session.box.innerHTML = `<div class="hf-wp-bar"><div><h2>Weekly work</h2><p class="hf-wp-note">${view ? esc(dayLabel(view.week_start) + ' – ' + dayLabel(shiftDate(view.week_start,6))) : 'Loading the week…'}</p></div><div class="hf-wp-actions">
      <button class="btn small ghost" type="button" data-wp-action="prev"${!view ? ' disabled' : ''} aria-label="Previous week">←</button><button class="btn small ghost" type="button" data-wp-action="current">Current week</button><button class="btn small ghost" type="button" data-wp-action="next"${!view ? ' disabled' : ''} aria-label="Next week">→</button><button class="btn small ghost" type="button" data-wp-action="reload">Refresh</button><button class="btn small" type="button" data-wp-action="add"${!view ? ' disabled' : ''}>Add work</button></div></div>
      ${view ? whoBar(session, view) : ''}
      <p class="hf-wp-note">Tick to mark done, drag a task to another day or onto Unscheduled. Each person's Self shows the same week within seconds.</p>
      ${session.error ? '<p class="hf-wp-error" role="alert">' + esc(session.error) + '</p>' : ''}${session.loading ? '<p class="hf-wp-note" role="status">Loading work…</p>' : ''}
      ${view ? inbox(view, session.inboxOpen) + '<p class="hf-wp-scroll-hint">Swipe the week to see more days.</p><div class="hf-wp-grid" tabindex="0" role="region" aria-label="Scheduled work by day">' + Array.from({length:7}, (_,i) => {
        const date = shiftDate(view.week_start,i), tasks = uniqueTasks(view.tasks).filter(task => task.scheduled_date === date && mine(session, task));
        const today = typeof view.today === 'string' ? view.today : view.today && view.today.date;
        return '<div class="hf-wp-day' + (today === date ? ' is-today' : '') + '" data-wp-day="' + date + '"><header class="hf-wp-day-head"><h3>' + esc(dayLabel(date)) + (today === date ? '<span>Today</span>' : '') + '</h3><span class="hf-wp-day-count" aria-label="'+tasks.length+' tasks">'+tasks.length+'</span></header><div class="hf-wp-day-tasks">' + (tasks.length ? tasks.map(task => card(task,view.choices)).join('') : '<p class="hf-wp-empty">No work planned.</p>') + '</div><button type="button" class="btn small ghost" data-wp-action="add" data-wp-date="' + date + '">+ Add work</button></div>';
      }).join('') + '</div>' + ((view.waiting || []).length ? '<div class="hf-wp-loose" data-wp-waiting><h3>Waiting</h3><p class="hf-wp-note">Cooldowns and waits are kept separate from actionable work.</p><div class="hf-wp-loose-list">'+uniqueTasks(view.waiting).map(t=>card(t,view.choices)).join('')+'</div></div>' : '') : ''}`;
    wireDrag(session);
    session.box.onclick = event => {
      if (!current(session)) return;
      const who = event.target.closest('[data-wp-who]');
      if (who && session.box.contains(who)) { session.who = who.dataset.wpWho; try { localStorage.setItem('hfwp.who', session.who); } catch (_) {} paintBoard(session); return; }
      const tickBtn = event.target.closest('[data-wp-tick]');
      if (tickBtn && session.box.contains(tickBtn)) { if (!tickBtn.disabled) tickTask(session, tickBtn.dataset.wpTick); return; }
      const setup = event.target.closest('[data-wp-setup]');
      if (setup && session.box.contains(setup)) { window.tab?.('accounts'); window.openAccountSetup?.(setup.dataset.wpSetup); return; }
      const schedule = event.target.closest('[data-wp-schedule]');
      if (schedule && session.box.contains(schedule)) { openEditor(schedule.dataset.wpSchedule,{scheduleOnly:true,onChanged:session.onChanged}); return; }
      const open = event.target.closest('[data-wp-open]');
      if (open && session.box.contains(open)) { openEditor(open.dataset.wpOpen,{onChanged:session.onChanged}); return; }
      const button = event.target.closest('[data-wp-action]');
      if (!button || !session.box.contains(button) || button.disabled) return;
      const action = button.dataset.wpAction;
      if (action === 'add') openEditor(null,{scheduledDate:button.dataset.wpDate || '',onChanged:session.onChanged});
      else {
        if (action === 'current') chosenWeek = '';
        else if (action === 'prev' || action === 'next') chosenWeek = shiftDate(view.week_start,action === 'prev' ? -7 : 7);
        if (action !== 'reload') session.view = null;
        loadBoard(session);
      }
    };
  }
  /* ---------- War map week (owner 2026-10-21) ---------- */
  // owner 2026-10-25: the Grok bots own cards too (chief, strategist, producer, publisher, analyst, growth)
  const BOTS = ['chief','strategist','producer','publisher','analyst','growth'];
  const WHO = [['all','Everyone'],['ceo','CEO'],['coo','COO'],['bots','Grok bots'],['ai','Dot']];
  function ownerGroup(task) { const o = String(task.owner || ''); return o === 'you' || o === 'ceo' ? 'ceo' : o === 'codex' ? 'ai' : BOTS.includes(o) ? 'bots' : o; }
  function mine(session, task) { const w = session.who || 'all'; return w === 'all' || ownerGroup(task) === w; }
  function whoBar(session, view) {
    const week = uniqueTasks(view.tasks).filter(t => t.status !== 'cancelled' && mine(session, t)), done = week.filter(t => t.status === 'done').length;
    return '<div class="hf-wp-who"><span class="hf-wp-done-count"><b>'+done+'/'+week.length+'</b> done this week</span><span class="hf-wp-who-seg" role="group" aria-label="Whose work to show">'+
      WHO.map(([k,l]) => '<button type="button" data-wp-who="'+k+'" aria-pressed="'+((session.who||'all')===k)+'">'+l+'</button>').join('')+'</span></div>';
  }
  function allTasks(view) { return uniqueTasks([...(view.tasks||[]), ...(view.unscheduled||[]), ...(view.waiting||[])]); }
  async function quick(session, body, optimistic) {
    if (!current(session) || !session.view) return;
    if (optimistic) { optimistic(); paintBoard(session); }
    session.error = '';
    try { await api(ENDPOINT, {...body, expected_revision: session.view.revision, request_id: requestId()}); }
    catch (error) { session.error = /changed|revision/i.test(error.message) ? 'Someone else changed this week just now. It has been reloaded: try again.' : error.message; }
    if (typeof session.onChanged === 'function') { try { await session.onChanged(); } catch (_) {} }
    loadBoard(session);
  }
  function tickTask(session, id) {
    const task = allTasks(session.view).find(t => t.id === id); if (!task) return;
    const done = task.status === 'done';
    quick(session, {action:'status', task_id:id, patch: done ? {status:'planned'} : {status:'done', done_evidence:'Ticked done in Weekly work'}, reason: done ? 'Reopened in Weekly work' : 'Ticked done in Weekly work'},
      () => { task.status = done ? 'planned' : 'done'; });
  }
  function moveTask(session, id, date) {
    const task = allTasks(session.view).find(t => t.id === id); if (!task || (task.scheduled_date || null) === (date || null)) return;
    quick(session, {action:'update', task_id:id, patch:{scheduled_date: date || null}, reason: date ? 'Dragged to ' + date + ' in Weekly work' : 'Dragged to Unscheduled in Weekly work'}, () => {
      const v = session.view; task.scheduled_date = date || null;
      v.tasks = (v.tasks || []).filter(t => t.id !== id); v.unscheduled = (v.unscheduled || []).filter(t => t.id !== id);
      (date ? v.tasks : v.unscheduled).push(task);
    });
  }
  function wireDrag(session) {
    const box = session.box; let dragId = '';
    box.ondragstart = e => { const card = e.target.closest && e.target.closest('[data-wp-task][draggable="true"]'); if (!card) return;
      dragId = card.dataset.wpTask; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/x-wp-task', dragId); e.dataTransfer.setData('text/plain', dragId); card.classList.add('is-dragging'); };
    box.ondragend = () => { dragId = ''; box.querySelectorAll('.is-dragging,.is-drop').forEach(el => el.classList.remove('is-dragging','is-drop')); };
    const zone = e => e.target.closest && (e.target.closest('[data-wp-day]') || e.target.closest('[data-wp-inbox]'));
    box.ondragover = e => { const z = zone(e); if (!z || !dragId) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move';
      box.querySelectorAll('.is-drop').forEach(el => { if (el !== z) el.classList.remove('is-drop'); }); z.classList.add('is-drop'); };
    box.ondragleave = e => { const z = zone(e); if (z && !z.contains(e.relatedTarget)) z.classList.remove('is-drop'); };
    box.ondrop = e => { const z = zone(e); if (!z) return; e.preventDefault(); const id = e.dataTransfer.getData('text/x-wp-task') || dragId; z.classList.remove('is-drop');
      if (id) moveTask(session, id, z.dataset.wpDay || ''); };
  }
  async function loadBoard(session) {
    const sequence = ++boardSequence; session.loading = true; session.error = ''; paintBoard(session);
    try {
      const result = await api(ENDPOINT + (chosenWeek ? '?week=' + encodeURIComponent(chosenWeek) : ''));
      if (!viewValid(result)) throw new Error('The server returned an incomplete work plan. Refresh to try again.');
      if (!current(session) || sequence !== boardSequence) return;
      session.view = result; chosenWeek = result.week_start;
    } catch (error) { if (current(session) && sequence === boardSequence) session.error = error.message; }
    finally { if (current(session) && sequence === boardSequence) { session.loading = false; paintBoard(session); } }
  }
  function record(id) {
    if (!records.has(id)) records.set(id,{id,view:null,choices:null,kindChoices:null,draft:null,baseRevision:null,error:'',notice:'',busy:false,retry:null,readSequence:0,changed:false});
    return records.get(id);
  }
  function editorRecord(session) { const r=record(session.recordKey || session.id);r.id=session.id;return r; }
  function draftFrom(task, date = '') {
    return {title:task && task.title || '',details:task && task.details || '',kind:task && task.kind || 'custom',scheduled_date:task && task.scheduled_date || date,
      owner:task && task.owner || '',status:task && task.status || 'planned',...Object.fromEntries(Object.keys(LINK_FIELDS).map(key => [key,task && task.links[key] || ''])),ec_ids:ecIds(task && task.links).slice(),done_checks:copy(task && task.done_checks || []),done_evidence:task && task.done_evidence || '',reason:''};
  }
  function setSaved(r, task, revision) { r.view = task; r.draft = draftFrom(task); r.baseRevision = revision; r.changed = false; }
  function select(name,label,value,items,locked = false) {
    const rows = items.slice();
    if (!rows.some(item => item.id === value)) rows.push({id:value,label:value ? value + ' (saved value)' : 'Unassigned'});
    return '<label>' + esc(label) + '<select name="' + name + '"' + (locked ? ' disabled' : '') + '>' + rows.map(item => '<option value="' + esc(item.id) + '"' + (item.id === value ? ' selected' : '') + '>' + esc(item.label || item.id) + '</option>').join('') + '</select></label>';
  }
  function ecSelect(d,choices,locked) {
    const items=choices.ecs.slice();d.ec_ids.forEach(id=>{if(!items.some(row=>row.id===id))items.push({id,label:id+' (saved link)'});});
    return '<label class="hf-wp-wide">Linked ECs<select name="ec_ids" multiple size="4"'+(locked?' disabled':'')+'>'+items.map(row=>'<option value="'+esc(row.id)+'"'+(d.ec_ids.includes(row.id)?' selected':'')+'>'+esc(row.label||row.id)+'</option>').join('')+'</select><span class="hf-wp-note">Choose all ECs this work belongs to. These links organize work; they do not assign published evidence.</span></label>';
  }
  function captureEditor(session) {
    const r=editorRecord(session);if(!editing(session)||r.busy||r.retry||!r.draft)return;
    session.box.querySelectorAll('[name]').forEach(node=>{
      if(node.disabled||!own(r.draft,node.name))return;
      const value=node.name==='ec_ids'?Array.from(node.selectedOptions).map(option=>option.value):node.value;
      if(JSON.stringify(r.draft[node.name])!==JSON.stringify(value)){r.draft[node.name]=value;r.changed=true;}
    });
    if (session.scheduleOnly) return;
    const checks=Array.from(session.box.querySelectorAll('[data-wp-done-check]')).map(row=>({text:row.querySelector('[data-wp-check-text]').value,done:row.querySelector('[data-wp-check-done]').checked}));
    if(JSON.stringify(checks)!==JSON.stringify(r.draft.done_checks)){r.draft.done_checks=checks;r.changed=true;}
  }
  function paintEditor(session) {
    if (!editing(session)) return;
    if (session.scheduleOnly) return paintDayPicker(session);
    const r = editorRecord(session), d = r.draft, locked = r.busy || !!r.retry;
    session.box.dataset.wpEditor = session.id;
    session.box.innerHTML = `<div class="hf-wp-editor" role="dialog" aria-modal="true" aria-label="${session.id === NEW ? 'Add work' : 'Edit work'}"><div class="hf-wp-bar"><h2>${session.id === NEW ? 'Add work' : 'Edit work'}</h2><button class="btn small ghost" type="button" data-wp-edit-action="close" aria-label="Close work editor">Close</button></div>
      ${session.id !== NEW ? '<p class="hf-wp-note">' + esc(session.id) + '</p>' : ''}
      ${d && r.choices ? `<form data-wp-form><div class="hf-wp-fields">
        <label class="hf-wp-wide">Work title<input name="title" value="${esc(d.title)}" maxlength="200" required${locked ? ' disabled' : ''} placeholder="What needs to be finished?"></label>
        ${select('kind','Work type',d.kind,r.kindChoices || Object.keys(KINDS).map(id => ({id,label:KINDS[id]})),locked || session.id !== NEW)}
        <label>Workday<input type="date" name="scheduled_date" value="${esc(d.scheduled_date)}"${locked ? ' disabled' : ''}></label>
        ${select('owner','Owner',d.owner,[{id:'',label:'Choose an owner'},...r.choices.owners.filter(row => row.active !== false || row.id === d.owner)],locked)}
        ${select('status','Work status',d.status,Object.keys(STATUSES).map(id => ({id,label:STATUSES[id]})),locked)}
        <label class="hf-wp-wide">Details<textarea name="details" maxlength="2000"${locked ? ' disabled' : ''}>${esc(d.details)}</textarea></label>
        ${Object.keys(LINK_FIELDS).map(key => select(key,LINK_FIELDS[key],d[key],[{id:'',label:'No link'},...r.choices[LINK_CHOICES[key]]],locked || linksLocked(r.view))).join('')}
        ${ecSelect(d,r.choices,locked || linksLocked(r.view))}
        ${linksLocked(r.view)?'<p class="hf-wp-note hf-wp-wide">These links come from the source record and cannot be reassigned here.</p>':''}
        ${r.view && r.view.linked_test_planned_start?'<p class="hf-wp-note hf-wp-wide">Linked Test planned start: '+esc(r.view.linked_test_planned_start)+' (reference only; changing the workday does not change it).</p>':''}
        <div class="hf-wp-wide"><h3>Done checks</h3><p class="hf-wp-note">Optional concrete checks for this task. Tick each only after verifying it; all must be checked before marking the task Done.</p>${d.done_checks.map((c,i)=>'<div class="hf-wp-card" data-wp-done-check="'+i+'"><label>Check '+(i+1)+'<input data-wp-check-text maxlength="240" value="'+esc(c.text)+'"'+(locked?' disabled':'')+'></label><label style="flex-direction:row;align-items:center"><input data-wp-check-done type="checkbox" style="width:auto"'+(c.done?' checked':'')+(locked?' disabled':'')+'>Completed</label><button class="btn small ghost" type="button" data-wp-edit-action="remove-check" data-wp-check-index="'+i+'"'+(locked?' disabled':'')+'>Remove check</button></div>').join('')}<button class="btn small ghost" type="button" data-wp-edit-action="add-check"${locked||d.done_checks.length>=20?' disabled':''}>Add done check</button></div>
        <label class="hf-wp-wide">Completion evidence <span class="hf-wp-note">Required for Done: describe or link the finished work.</span><textarea name="done_evidence" maxlength="2000"${locked ? ' disabled' : ''}>${esc(d.done_evidence)}</textarea></label>
        <label class="hf-wp-wide">Reason for this change<input name="reason" value="${esc(d.reason)}" maxlength="500" required${locked ? ' disabled' : ''} placeholder="Briefly explain the plan or update"></label>
      </div><p class="hf-wp-note">An empty workday keeps this work unscheduled. Use Waiting for cooldowns or other waits; it is shown separately from Today’s work. Done records work completion; it does not award Test PASS or QUALIFIED, publish, generate or create a calendar event.</p>
      ${r.view ? setupContext(r.view) : ''}<div class="hf-wp-actions"><button class="btn small" type="submit"${locked ? ' disabled' : ''}>${r.busy ? 'Saving…' : session.id === NEW ? 'Create work' : 'Save work'}</button><button class="btn small ghost" type="button" data-wp-edit-action="reload"${locked ? ' disabled' : ''}>Reload saved values</button></div></form>` : '<p class="hf-wp-note" role="status">Loading work details…</p>'}
      <p class="${r.error ? 'hf-wp-error' : 'hf-wp-note'}" role="status" aria-live="polite">${esc(r.error || r.notice)}</p>
      ${r.retry ? '<p class="hf-wp-note">The result is uncertain. Retry the same change to check its outcome before editing again.</p><button class="btn small" type="button" data-wp-edit-action="retry"' + (r.busy ? ' disabled' : '') + '>Retry previous change</button>' : !d && r.error ? '<button class="btn small ghost" type="button" data-wp-edit-action="reload">Try again</button>' : ''}</div>`;
    session.box.oninput = session.box.onchange = event => {
      if (!editing(session) || r.busy || r.retry || !r.draft) return;
      captureEditor(session);
    };
    const form = session.box.querySelector('[data-wp-form]');
    if (form) form.onsubmit = event => { event.preventDefault(); if (editing(session)) save(session); };
    session.box.onclick = event => {
      const button = event.target.closest('[data-wp-edit-action]');
      if (!button || !session.box.contains(button) || button.disabled || !editing(session)) return;
      const action = button.dataset.wpEditAction;
      if (action === 'close') closeEditor();
      else if((action==='add-check'||action==='remove-check')&&!r.busy&&!r.retry){captureEditor(session);if(action==='add-check'&&r.draft.done_checks.length<20)r.draft.done_checks.push({text:'',done:false});else if(action==='remove-check')r.draft.done_checks.splice(Number(button.dataset.wpCheckIndex),1);r.changed=true;paintEditor(session);}
      else if (action === 'retry' && r.retry && !r.busy) mutate(r,r.retry,session);
      else if (action === 'reload' && !r.busy && !r.retry) {
        captureEditor(session);
        if (r.changed && !window.confirm('Discard this unsaved draft and reload saved work?')) return;
        r.draft = null; r.changed = false; r.error = ''; r.notice = ''; loadEditor(session);
      }
    };
  }
  async function loadEditor(session) {
    const r = editorRecord(session), sequence = ++r.readSequence;
    try {
      const result = await api(ENDPOINT + (session.id === NEW ? '' : '?task_id=' + encodeURIComponent(session.id)));
      const task = result.task || (result.tasks || []).find(row => row.id === session.id);
      if (typeof result.revision !== 'string' || !result.revision || !choicesValid(result.choices) || (session.id !== NEW && (!taskValid(task) || task.id !== session.id))) throw new Error('The server returned incomplete work details.');
      if (!editing(session) || sequence !== r.readSequence || r.busy) return;
      captureEditor(session);r.choices = result.choices;r.kindChoices=kindChoices(result);
      if (!r.draft || (!r.changed && !r.retry)) { setSaved(r,session.id === NEW ? null : task,result.revision); if (session.id === NEW) r.draft.scheduled_date = session.scheduledDate || ''; }
      if (!r.retry) r.error = '';
    } catch (error) { if (editing(session) && sequence === r.readSequence) r.error = error.message; }
    if (editing(session)) paintEditor(session);
  }
  function save(session) {
    const r = editorRecord(session);
    if (!editing(session) || !r.draft || !r.choices || !r.baseRevision || r.busy || r.retry) return;
    captureEditor(session);
    const d = r.draft;
    const fail = message => { r.error = message; paintEditor(session); };
    if (!d.title.trim() || d.title.trim().length > 200) return fail('Enter a work title between 1 and 200 characters.');
    if (d.scheduled_date && !validDate(d.scheduled_date)) return fail('Enter a valid workday (YYYY-MM-DD), or leave it empty.');
    if (!own(KINDS,d.kind) || !own(STATUSES,d.status)) return fail('Choose a valid work type and status.');
    if(session.id===NEW && !r.kindChoices.some(row=>row.id===d.kind))return fail('Choose an available work type.');
    const validOwner=r.choices.owners.some(row=>row.id===d.owner && row.active!==false);
    if(!d.owner || (!validOwner && !(r.view && d.owner===r.view.owner)))return fail('Choose a permitted owner before saving this work.');
    if (d.status === 'done' && !d.done_evidence.trim()) return fail('Add completion evidence before marking this work Done.');
    if(d.done_checks.length>20||d.done_checks.some(c=>!c.text.trim()||c.text.length>240||typeof c.done!=='boolean'))return fail('Each done check needs 1–240 characters; use at most 20 checks.');
    if(d.status==='done'&&d.done_checks.some(c=>!c.done))return fail('Complete every done check before marking this work Done.');
    if (!d.reason.trim() || d.reason.trim().length > 500) return fail('Enter a reason between 1 and 500 characters.');
    if (d.details.length > 2000 || d.done_evidence.length > 2000) return fail('Details and completion evidence must each be 2,000 characters or fewer.');
    const patch = {title:d.title.trim(),details:d.details,scheduled_date:d.scheduled_date || null,owner:d.owner,status:d.status,done_checks:d.done_checks.map(c=>({text:c.text.trim(),done:c.done})),done_evidence:d.done_evidence.trim()};
    if(!linksLocked(r.view)) {
      for(const key of Object.keys(LINK_FIELDS))if(d[key] && !r.choices[LINK_CHOICES[key]].some(row=>row.id===d[key]) && !(r.view && d[key]===r.view.links[key]))return fail('Choose an available '+LINK_FIELDS[key].toLowerCase()+' link.');
      if(d.ec_ids.some(id=>!r.choices.ecs.some(row=>row.id===id)&&!(r.view&&ecIds(r.view.links).includes(id))))return fail('Choose available EC links.');
      patch.links={...Object.fromEntries(Object.keys(LINK_FIELDS).filter(key=>d[key]).map(key=>[key,d[key]])),ec_ids:[...new Set(d.ec_ids)]};
    }
    if (session.id === NEW) patch.kind = d.kind;
    mutate(r,{action:session.id === NEW ? 'create' : 'update',...(session.id === NEW ? {} : {task_id:session.id}),patch,expected_revision:r.baseRevision,request_id:requestId(),reason:d.reason.trim()},session);
  }
  async function mutate(r,body,session) {
    if (r.busy) return;
    r.busy = true; r.error = ''; r.notice = ''; ++r.readSequence;
    if (editing(session)) paintEditor(session);
    let saved = false;
    try {
      const result = await api(ENDPOINT,body);
      if (typeof result.revision !== 'string' || !result.revision || !taskValid(result.task) || (body.task_id && result.task.id !== body.task_id)) {
        const e = new Error('The server did not confirm the saved work.'); e.ambiguous = true; throw e;
      }
      setSaved(r,result.task,result.revision); r.retry = null; r.notice = 'Work saved.'; saved = true;
      if (r.id === NEW) { records.delete(NEW); r.id = result.task.id; records.set(r.id,r); session.id = r.id; if(editor && editor.id===NEW)editor.id=r.id; }
    } catch (error) { r.error = error.message; r.retry = error.ambiguous ? copy(body) : null; }
    finally { r.busy = false; if(editor && editorRecord(editor)===r && editing(editor))paintEditor(editor); }
    if (saved) {
      if (active && current(active)) loadBoard(active);
      const visible=editor && editorRecord(editor)===r && editing(editor)?editor:null;
      if (visible && typeof visible.onChanged === 'function') {
        try { await visible.onChanged(r.id); }
        catch (_) { r.error = 'Work was saved, but the surrounding view could not refresh. Refresh that view to see the change.'; if(editor && editorRecord(editor)===r && editing(editor))paintEditor(editor); }
      }
    }
  }
  function paintDayPicker(session) {
    const r=editorRecord(session),d=r.draft,locked=r.busy || !!r.retry;
    session.box.innerHTML='<div class="hf-wp-editor hf-wp-day-picker" role="dialog" aria-modal="true" aria-label="Choose workday"><div class="hf-wp-bar"><h2>Choose workday</h2><button class="btn small ghost" type="button" data-wp-day-action="close" aria-label="Close work editor">Close</button></div>'+
      (d && r.choices ? '<p>'+esc(r.view.title)+'</p>'+constraints(r.view)+'<form data-wp-day-form><div class="hf-wp-fields"><label>Workday<input type="date" name="scheduled_date" value="'+esc(d.scheduled_date)+'"'+(locked?' disabled':'')+'></label>'+select('owner','Owner',d.owner,r.choices.owners.filter(o=>o.active!==false || o.id===d.owner),locked)+'</div><div class="hf-wp-actions"><button class="btn small" type="submit"'+(locked?' disabled':'')+'>Save day</button><button class="btn small ghost" type="button" data-wp-day-action="remove"'+(locked?' disabled':'')+'>Remove day</button>'+(!r.view.scheduled_date?'<button class="btn small ghost" type="button" data-wp-day-action="dismiss"'+(locked?' disabled':'')+'>Dismiss work</button>':'')+'</div></form>' : '<p>Loading work.</p>')+
      '<p class="'+(r.error?'hf-wp-error':'hf-wp-note')+'" role="status">'+esc(r.error||r.notice)+'</p>'+(r.retry?'<button class="btn small" type="button" data-wp-day-action="retry"'+(r.busy?' disabled':'')+'>Retry previous change</button>':'')+'</div>';
    session.box.oninput=session.box.onchange=()=>captureEditor(session);
    const form=session.box.querySelector('[data-wp-day-form]');if(form)form.onsubmit=e=>{e.preventDefault();saveDay(session);};
    session.box.onclick=e=>{const b=e.target.closest('[data-wp-day-action]');if(!b || b.disabled)return;const action=b.dataset.wpDayAction;if(action==='close')closeEditor();else if(action==='retry' && r.retry)mutate(r,r.retry,session);else if(!locked)saveDay(session,action);};
  }
  function saveDay(session, action='save') {
    const r=editorRecord(session);if(!editing(session)||!r.draft||!r.baseRevision||r.busy||r.retry)return;captureEditor(session);
    const patch=action==='dismiss'?{status:'cancelled'}:{scheduled_date:action==='remove'?null:r.draft.scheduled_date || null};
    if(action==='save' && !validDate(patch.scheduled_date)){r.error='Choose a valid workday, or use Remove day.';paintEditor(session);return;}
    if(action!=='dismiss' && r.draft.owner!==r.view.owner)patch.owner=r.draft.owner;
    mutate(r,{action:'update',task_id:session.id,patch,expected_revision:r.baseRevision,request_id:requestId(),reason:action==='dismiss'?'Dismissed work from the Unscheduled inbox':action==='remove'?'Removed the workday in Weekly':'Selected the workday and owner in Weekly'},session);
  }
  function closeEditor() { if (editor) { captureEditor(editor);editorRecord(editor).readSequence++; editor.box.remove(); editor = null; } }
  function openEditor(taskId, options = {}) {
    styles(); closeEditor();
    const id = taskId ? String(taskId) : NEW, box = document.createElement('div'); box.className = 'hf-wp-overlay'; box.dataset.wpEditor = id;
    document.body.appendChild(box);
    const session = {id,box,scheduleOnly:!!options.scheduleOnly,recordKey:options.scheduleOnly?id+'|day':null,onChanged:options.onChanged || active && active.onChanged,scheduledDate:validDate(options.scheduledDate) ? options.scheduledDate : ''}; editor = session;
    paintEditor(session); loadEditor(session);
  }
  function mount(host, options = {}) {
    if (!host) return; styles();
    if (active) { active.box.remove(); ++boardSequence; }
    const box = document.createElement('div'); box.className = 'hf-wp'; box.dataset.wpBoard = ''; host.appendChild(box);
    let who = 'all'; try { who = localStorage.getItem('hfwp.who') || 'all'; } catch (_) {}
    active = {box,host,onChanged:options.onChanged,view:null,error:'',loading:false,inboxOpen:false,who}; loadBoard(active);
  }
  function unmount() { ++boardSequence; if (active) active.box.remove(); active = null; closeEditor(); }
  function renderToday(host,tasks,options = {}) {
    if (!host) return; styles();
    const all=uniqueTasks([...(Array.isArray(tasks)?tasks:[]),...(Array.isArray(options.waiting)?options.waiting:[])].filter(taskValid)),rows=all.filter(t=>t.status!=='waiting'),waiting=all.filter(t=>t.status==='waiting');
    host.innerHTML = '<div class="hf-wp"><div class="hf-wp-today-list">' + (rows.length ? rows.map(task => card(task,options.choices || {},true)).join('') : '<p class="hf-wp-empty">No planned work due today.</p>') + '</div>'+(waiting.length?'<div data-wp-waiting><h3>Waiting</h3><p class="hf-wp-note">Status to watch; these are not work blocks.</p><div class="hf-wp-today-list">'+waiting.map(task=>card(task,options.choices||{},true)).join('')+'</div></div>':'')+'</div>';
    host.onclick = event => { const setup=event.target.closest('[data-wp-setup]');if(setup && host.isConnected && host.contains(setup)){window.tab?.('accounts');window.openAccountSetup?.(setup.dataset.wpSetup);return;} const button = event.target.closest('[data-wp-open]'); if (button && host.isConnected && host.contains(button)) openEditor(button.dataset.wpOpen,{onChanged:options.onChanged}); };
  }
  window.hfWeeklyPlanning = {mount,unmount,renderToday,openEditor};
})();
