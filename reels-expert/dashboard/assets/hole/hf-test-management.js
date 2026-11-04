/* Test metadata and recoverable archive controls. No scoring or publication-clock writes. */
(() => {
  'use strict';
  const ENDPOINT = '/api/test-management';
  const records = new Map();
  let active = null, archivedSequence = 0, requestSequence = 0;
  const esc = value => String(value == null ? '' : value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const idOf = value => String(value == null ? '' : value);
  const current = session => active === session && session.box.isConnected;
  function record(id) {
    if (!records.has(id)) records.set(id, {id, view:null, draft:null, baseRevision:null, error:'', notice:'', busy:false, retry:null, readSequence:0});
    return records.get(id);
  }
  function dateValid(value) {
    if (value === '') return true;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    const [y,m,d] = value.split('-').map(Number);
    const days = [31, y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0) ? 29 : 28,31,30,31,30,31,31,30,31,30,31];
    return y >= 1 && m >= 1 && m <= 12 && d >= 1 && d <= days[m-1];
  }
  function validView(view, id) {
    return view && view.ok === true && view.test_id === id && view.revision != null &&
      Object.prototype.hasOwnProperty.call(view, 'profile_id') && Object.prototype.hasOwnProperty.call(view, 'planned_start') &&
      Array.isArray(view.accounts) && typeof view.archived === 'boolean' && typeof view.can_reassign === 'boolean' &&
      (view.planned_start == null || (typeof view.planned_start === 'string' && dateValid(view.planned_start)));
  }
  function setDraft(r) {
    r.draft = {profile_id:idOf(r.view.profile_id), planned_start:r.view.planned_start || '', workflow_status:r.view.workflow_status || 'auto', reason:''};
    r.baseRevision = r.view.revision;
  }
  function dirty(r) {
    return r.view && r.draft && (r.draft.profile_id !== idOf(r.view.profile_id) || r.draft.planned_start !== (r.view.planned_start || '') || r.draft.workflow_status !== (r.view.workflow_status || 'auto') || r.draft.reason !== '');
  }
  function requestId() {
    return window.crypto && typeof window.crypto.randomUUID === 'function' ? window.crypto.randomUUID() :
      'test-' + Date.now().toString(36) + '-' + (++requestSequence).toString(36) + '-' + Math.random().toString(36).slice(2);
  }
  async function api(url, body) {
    let response, result;
    try {
      response = await fetch(url, {method:body ? 'POST' : 'GET', credentials:'same-origin', cache:'no-store',
        ...(body ? {headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {})});
    } catch (_) { const error = new Error('Connection interrupted. The change may have been saved.'); error.ambiguous = !!body; throw error; }
    try { result = await response.json(); }
    catch (_) { const error = new Error('The server returned an unreadable response.'); error.ambiguous = !!body && (response.ok || response.status >= 500); throw error; }
    if (!response.ok || !result || result.ok !== true) {
      const error = new Error(result && (result.error || result.message) || 'Request failed (HTTP ' + response.status + ').');
      error.ambiguous = !!body && (response.status >= 500 || response.status === 408 || (response.ok && !(result && result.error)));
      throw error;
    }
    return result;
  }
  function paintIfActive(id) { if (active && active.id === id && current(active)) paint(active); }
  function message(r) {
    const text = r.busy ? 'Saving…' : r.error || r.notice;
    return '<p data-tm-status role="status" aria-live="polite" class="' + (r.error ? 'hf-rf-err' : 'hf-note') + '">' + esc(text) + '</p>';
  }
  function paint(session) {
    if (!current(session)) return;
    const r = record(session.id), v = r.view;
    if (!v) {
      session.box.innerHTML = '<h3>Test details</h3>' + (r.error ? message(r) + '<button type="button" class="btn small ghost" data-tm-action="reload">Try again</button>' : '<p class="hf-note" role="status">Loading Test details…</p>');
      bind(session); return;
    }
    if (!r.draft) setDraft(r);
    const locked = r.busy || !!r.retry || v.archived, accountLocked = locked || !v.can_reassign;
    const options = v.accounts.filter(a => idOf(a.id) === idOf(v.profile_id) || a.eligible === true);
    if (!options.some(a => idOf(a.id) === idOf(v.profile_id))) options.unshift({id:v.profile_id,label:idOf(v.profile_id) || 'Unassigned'});
    // Keep a now-ineligible draft visible, but never silently substitute a different account.
    if (!options.some(a => idOf(a.id) === r.draft.profile_id)) options.push({id:r.draft.profile_id,label:r.draft.profile_id + ' (no longer eligible)'});
    const locks = Array.isArray(v.lock_reasons) ? v.lock_reasons : [];
    const history = Array.isArray(v.history) ? v.history : [];
    session.box.innerHTML = `<h3>Test details${v.archived ? ' · Archived' : ''}</h3>
      ${v.archived ? '<p class="hf-note">Archived tests are kept for recovery and evidence. Restore this test to edit it.</p>' : ''}
      <form data-tm-form><div class="hf-rf-grid">
        <label>Account<select name="profile_id"${accountLocked ? ' disabled' : ''}>${options.map(a => `<option value="${esc(a.id)}"${idOf(a.id) === r.draft.profile_id ? ' selected' : ''}>${esc(a.label || a.id)}</option>`).join('')}</select></label>
        <label>Planned start date<input type="date" name="planned_start" value="${esc(r.draft.planned_start)}"${locked ? ' disabled' : ''}></label>
      </div>
      <label>Workflow status<select name="workflow_status" aria-label="Workflow status"${locked || v.can_change_workflow === false ? ' disabled' : ''}>${[['auto','Automatic'],['preparing','Preparing · manual'],['ready_for_launch','Ready for launch · manual'],['in_progress','In progress · manual']].map(([key,label]) => `<option value="${key}"${r.draft.workflow_status === key ? ' selected' : ''}>${label}</option>`).join('')}</select></label>
      <p class="hf-note">Current workflow: <strong>${esc(v.workflow_label || 'Preparing')}</strong> · ${v.workflow_source === 'manual' ? 'Manual' : 'Automatic'}. You or Codex/Dots can set a manual override, then choose Automatic to clear it. Ready for launch moves to In progress when the first Reel publishes.</p>
      <p class="hf-note">Workflow changes keep KPI results, published dates and readings intact.${v.can_change_workflow === false && !v.archived ? ' Undo the Failed mark before changing this status.' : ''}</p>
      <p class="hf-note">This date is for planning. It does not reschedule posts or restart actual-publication clocks or +72-hour reads.</p>
      ${locks.length ? '<p class="hf-note">Account reassignment is locked: ' + locks.map(esc).join('; ') + '</p>' : '<p class="hf-note">Account changes are allowed only when linked Reels, results and baselines can remain intact. Changing the account resets tracking, health and fixed-condition checks to unconfirmed; check them again for the new account.</p>'}
      <label>Reason for change<input name="reason" type="text" maxlength="500" value="${esc(r.draft.reason)}" placeholder="Briefly explain the correction"${locked ? ' disabled' : ''}></label>
      <div class="hf-rf-act"><button class="btn small" type="submit"${locked ? ' disabled' : ''}>Save Test details</button></div></form>
      ${message(r)}
      ${r.retry ? '<p class="hf-note">The previous result is uncertain. Retry the same request before making another change.</p><button type="button" class="btn small" data-tm-action="retry"' + (r.busy ? ' disabled' : '') + '>Retry previous change</button>' : ''}
      <div class="hf-rf-act"><button class="btn small ghost${v.archived ? '' : ' hf-danger'}" type="button" data-tm-action="${v.archived ? 'restore' : 'archive'}"${r.busy || r.retry ? ' disabled' : ''}>${v.archived ? 'Restore test' : 'Archive test'}</button>
        <button class="btn small ghost" type="button" data-tm-action="reload"${r.busy || r.retry ? ' disabled' : ''}>Reload saved details</button></div>
      <p class="hf-note">Archive removes a test from active lists and summaries and pauses its automatic Test reads and reminders. It retains the Test ID, linked Reels, evidence and change history for restore; it does not cancel scheduled posts or delete published Reels.</p>
      ${history.length ? '<details><summary>Change history (' + history.length + ')</summary><ul>' + history.slice().reverse().map(h => '<li>' + esc(h.at || h.timestamp || '') + ' · ' + esc(h.action || 'change') + (h.reason ? ' — ' + esc(h.reason) : '') + '</li>').join('') + '</ul></details>' : ''}`;
    bind(session);
  }
  function bind(session) {
    session.box.oninput = session.box.onchange = event => {
      if (!current(session)) return;
      const r = record(session.id), node = event.target;
      if (r.busy || r.retry || !r.draft || r.view.archived) return;
      if (['profile_id','planned_start','workflow_status','reason'].includes(node.name)) r.draft[node.name] = node.value;
    };
    const form = session.box.querySelector('[data-tm-form]');
    if (form) form.onsubmit = event => { event.preventDefault(); if (current(session)) save(session); };
    session.box.onclick = event => {
      const button = event.target.closest('[data-tm-action]');
      if (!button || !session.box.contains(button) || button.disabled || !current(session)) return;
      const r = record(session.id), action = button.dataset.tmAction;
      if (r.busy) return;
      if (action === 'retry' && r.retry) mutate(r, r.retry, session.onChanged);
      else if (action === 'reload' && !r.retry) {
        if (dirty(r) && !window.confirm('Discard the unsaved Test details and reload the saved values?')) return;
        r.draft = null; r.error = ''; r.notice = ''; load(session);
      } else if (action === 'archive' || action === 'restore') archiveById(session.id, action === 'archive', session.onChanged, session);
    };
  }
  async function load(session) {
    const r = record(session.id), sequence = ++r.readSequence;
    try {
      const view = await api(ENDPOINT + '?test_id=' + encodeURIComponent(session.id));
      if (!validView(view, session.id)) throw new Error('The server returned incomplete Test details.');
      if (!current(session) || sequence !== r.readSequence || r.busy) return;
      const wasDirty = dirty(r);
      r.view = view; if (!r.draft || !wasDirty) setDraft(r);
      if (!r.retry) r.error = '';
    } catch (error) { if (current(session) && sequence === r.readSequence) r.error = error.message; }
    paintIfActive(session.id);
  }
  function save(session) {
    const r = record(session.id);
    if (!current(session) || r.busy || r.retry || !r.view || r.view.archived) return;
    // Read at submit too: autofill and date controls do not always dispatch input events.
    session.box.querySelectorAll('[name]').forEach(node => { if (!node.disabled && ['profile_id','planned_start','workflow_status','reason'].includes(node.name)) r.draft[node.name] = node.value; });
    if (!dateValid(r.draft.planned_start)) { r.error = 'Enter a valid planned date (YYYY-MM-DD), or leave it empty.'; paint(session); return; }
    const patch = {};
    if (r.draft.profile_id !== idOf(r.view.profile_id)) {
      const target = r.view.accounts.find(a => idOf(a.id) === r.draft.profile_id && a.eligible === true);
      if (!r.view.can_reassign || !target) { r.error = 'This account change is no longer available. Reload saved details to review the current restrictions.'; paint(session); return; }
      patch.profile_id = r.draft.profile_id;
    }
    if (r.draft.planned_start !== (r.view.planned_start || '')) patch.planned_start = r.draft.planned_start || null;
    if (r.draft.workflow_status !== (r.view.workflow_status || 'auto')) patch.workflow_status = r.draft.workflow_status;
    if (!Object.keys(patch).length) { r.error = ''; r.notice = 'No Test details changed.'; paint(session); return; }
    const reason = r.draft.reason.trim();
    if (!reason || reason.length > 500) { r.error = 'Enter a reason between 1 and 500 characters.'; paint(session); return; }
    mutate(r, {test_id:r.id,action:'update',patch,expected_revision:r.baseRevision,request_id:requestId(),reason}, session.onChanged);
  }
  async function mutate(r, body, onChanged) {
    if (r.busy) return false;
    r.busy = true; ++r.readSequence; r.error = ''; r.notice = ''; paintIfActive(r.id);
    let confirmed = false;
    try {
      const view = await api(ENDPOINT, body);
      if (!validView(view, r.id)) { const e = new Error('The server did not confirm the updated Test details.'); e.ambiguous = true; throw e; }
      r.view = view; setDraft(r); r.retry = null;
      r.notice = body.action === 'archive' ? 'Test archived. You can restore it from Archived tests.' : body.action === 'restore' ? 'Test restored.' : 'Test details saved.';
      confirmed = true;
    } catch (error) { r.error = error.message; r.retry = error.ambiguous ? body : null; }
    finally { r.busy = false; paintIfActive(r.id); }
    if (confirmed && typeof onChanged === 'function') {
      try { await onChanged(r.id); }
      catch (_) { r.error = 'The change was saved, but the Test list could not refresh. Reload the page to see the updated list.'; paintIfActive(r.id); }
    }
    return confirmed;
  }
  async function archiveById(testId, archived = true, onChanged, session) {
    const id = idOf(testId), r = record(id);
    if (!id || r.busy || r.confirming) return false;
    r.confirming = true;
    try {
      const view = await api(ENDPOINT + '?test_id=' + encodeURIComponent(id));
      if (!validView(view, id)) throw new Error('The server returned incomplete Test details.');
      if (session && !current(session)) return false;
      if (r.retry) {
        if (!window.confirm('A previous change to ' + id + ' has an uncertain result. Retry that same request now?')) return false;
        const retried = await mutate(r, r.retry, onChanged);
        if (!retried && (!active || active.id !== id)) window.alert(r.error);
        return retried;
      }
      if (view.archived === archived) { r.view = view; r.notice = archived ? 'This test is already archived.' : 'This test is already active.'; paintIfActive(id); return true; }
      const wording = archived ? 'Archive test ' + id + '?\n\nThis removes it from active lists and pauses automatic Test reads/reminders. Linked Reels and evidence are retained. Scheduled and published posts are unchanged. You can restore it from Archived tests.' : 'Restore test ' + id + '?\n\nThis returns it to active lists and resumes its applicable Test reads/reminders. Existing evidence and actual-publication clocks are retained.';
      const unsaved = dirty(r) ? '\n\nYour unsaved Test details will not be applied.' : '';
      const reason = window.prompt(wording + unsaved + '\n\nEnter a reason to confirm:', archived ? '' : 'Restore archived test');
      if (reason == null) return false;
      if (!reason.trim() || reason.trim().length > 500) throw new Error('Enter a reason between 1 and 500 characters.');
      if (session && !current(session)) return false;
      const saved = await mutate(r, {test_id:id,action:archived ? 'archive' : 'restore',patch:{},expected_revision:view.revision,request_id:requestId(),reason:reason.trim()}, onChanged);
      if (!saved && (!active || active.id !== id)) window.alert(r.error);
      return saved;
    } catch (error) { r.error = error.message; paintIfActive(id); if (!active || active.id !== id) window.alert(error.message); return false; }
    finally { r.confirming = false; }
  }
  function mount(camp, host, options = {}) {
    const id = idOf(camp && (camp.id || camp.test_id));
    if (!id || !host) return;
    if (active && active.box) active.box.remove();
    const box = document.createElement('div'); box.className = 'hf-rf'; box.dataset.testManagement = id;
    const head = host.querySelector('.hf-tp-head');
    if (head) head.insertAdjacentElement('afterend', box); else host.appendChild(box);
    const session = {id,host,box,onChanged:options.onChanged}; active = session;
    paint(session); load(session);
  }
  function unmount() { if (active) { record(active.id).readSequence++; active.box.remove(); active = null; } }
  function cancelArchived() { ++archivedSequence; }
  async function renderArchived(host, openTest) {
    const sequence = ++archivedSequence;
    host.innerHTML = '<div class="hf-card"><h3>Archived tests</h3><p role="status">Loading archived tests…</p></div>';
    try {
      const result = await api(ENDPOINT + '?archived=1');
      if (!Array.isArray(result.tests)) throw new Error('The server returned an incomplete archived Test list.');
      if (sequence !== archivedSequence || !host.isConnected) return;
      host.innerHTML = '<div class="hf-card"><h3>Archived tests</h3><p class="hf-note">Open a test to review its retained evidence or restore it.</p>' + (result.tests.length ? result.tests.map(t => '<div class="hf-tp-box"><b>' + esc(t.handle || t.name || t.test_id) + '</b><p>' + esc(t.test_id) + ' · Archived ' + esc(t.archived_at || '') + '</p><p>' + esc(t.reason || '') + '</p><button type="button" class="btn small ghost" data-tm-open="' + esc(t.test_id) + '">Open archived test</button></div>').join('') : '<p class="hf-note">No archived tests.</p>') + '</div>';
      host.querySelectorAll('[data-tm-open]').forEach(button => { button.onclick = () => { if (sequence === archivedSequence && host.isConnected) openTest(button.dataset.tmOpen); }; });
    } catch (error) {
      if (sequence !== archivedSequence || !host.isConnected) return;
      host.innerHTML = '<div class="hf-card"><h3>Archived tests</h3><p role="alert" class="hf-rf-err">' + esc(error.message) + '</p><button type="button" class="btn small ghost" data-tm-reload-list>Try again</button></div>';
      host.querySelector('[data-tm-reload-list]').onclick = () => { if (sequence === archivedSequence) renderArchived(host, openTest); };
    }
  }
  window.hfTestManagement = {mount, unmount, renderArchived, cancelArchived, archiveById};
})();
