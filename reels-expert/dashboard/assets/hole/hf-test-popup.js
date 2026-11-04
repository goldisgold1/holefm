/* Test popup (owner 2026-10-20): clicking a test card opens a popup right where you are - cluster (see + change + confirm),
   USR approach, EC cards (-> EC board) and a link to the full test page. Also puts the assigned cluster on every test card.
   Data: /api/cluster-choice, /api/ec-board, /api/test-timeline; cluster change = the same /api/campaign update as Edit setup. */
(() => {
  'use strict';
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const J = async (url, opts) => { const r = await fetch(url, Object.assign({credentials: 'same-origin', headers: {'Content-Type': 'application/json'}}, opts || {}));
    const d = await r.json().catch(() => ({error: 'Bad response'})); if (!r.ok && !d.error) d.error = 'HTTP ' + r.status; return d; };
  const lvl = l => { const u = String(l || '').toUpperCase(); return u.startsWith('MARKET') ? 'ok' : (u.startsWith('TESTING') || u.startsWith('PROMISING')) ? 'mid' : 'none'; };
  const chip = (t, cls) => t ? `<span class="tpp-chip ${cls || ''}">${esc(t)}</span>` : '';
  const fit = (k, v) => v ? chip(`${k} ${v}`, v === 'High' ? 'ok' : v === 'Medium' ? 'mid' : 'none') : '';
  let cur = null, opsCache = null, opsInflight = null;

  // 2026-10-21: one request at a time. Every page change used to start another /api/operating-state while the last was
  // still running, which piled up dozens of requests behind the server's lock and froze the dashboard.
  function ops() {
    if (opsCache && Date.now() - opsCache.at < 60000) return Promise.resolve(opsCache.d);
    if (!opsInflight) opsInflight = J('/api/operating-state').then(d => { opsCache = {at: Date.now(), d}; opsInflight = null; return d; },
                                                                     e => { opsInflight = null; throw e; });
    return opsInflight;
  }

  async function open(id, fullPage) {
    close();
    const ov = document.createElement('div'); ov.className = 'tpp-ov'; ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-modal', 'true');
    ov.innerHTML = '<div class="tpp-box"><p class="tpp-load">Loading the test…</p></div>';
    document.body.append(ov); document.body.classList.add('ecb-lock');
    ov.addEventListener('click', e => { if (e.target === ov) close(); });
    cur = {ov, id, fullPage, prev: document.activeElement, edit: false};
    document.addEventListener('keydown', onKey);
    await render();
  }
  function onKey(e) { if (e.key === 'Escape' && !document.querySelector('.ecb-ov')) close(); }
  function close() { if (!cur) return; cur.ov.remove(); document.body.classList.remove('ecb-lock'); document.removeEventListener('keydown', onKey);
    try { cur.prev && cur.prev.focus(); } catch (_) {} cur = null; }

  async function render() {
    const c0 = cur; if (!c0) return;
    const [cc, eb, os, qr] = await Promise.all([J('/api/cluster-choice?test_id=' + encodeURIComponent(c0.id)), J('/api/ec-board?test_id=' + encodeURIComponent(c0.id)), ops(),
      J('/api/qualification-read?test_id=' + encodeURIComponent(c0.id))]);
    if (cur !== c0) return;
    const t = (os.tests || []).find(x => x.id === c0.id) || {};
    const c = cc.cluster || {}, u = cc.usr || {}, dec = c.declared || {}, ecs = eb.ecs || [];
    const box = c0.ov.querySelector('.tpp-box');
    const prepost = !cc.posted;
    const clusterBlock = `
      <section class="tpp-sec"><div class="tpp-sh"><h3>Cluster</h3>${prepost && c.applies ? (c.confirmed ? chip('Confirmed by ' + (c.choice || {}).by, 'ok') : chip('Needs your choice', 'warn')) : ''}</div>
        <div class="tpp-cl"><b>${esc(dec.cluster_id || t.cluster || 'No cluster set')}</b><span>${esc(dec.label || '')}</span>
          ${chip(dec.evidence_level, lvl(dec.evidence_level))}${fit('Brand', dec.brand_fit)}${fit('ICP', dec.icp_fit)}${chip(dec.primary_role, 'none')}${chip(c.format || t.format, 'none')}${chip(c.position, 'none')}</div>
        ${(c.notes || []).length ? `<ul class="tpp-notes">${c.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
        ${c0.edit ? `<div class="tpp-pick"><small>Pick the cluster that fits ${esc(c.position || 'the Positioning')} (market-validated and high brand fit first)</small>
            ${(c.all || []).map(a => `<label class="tpp-opt${a.cluster_id === dec.cluster_id ? ' on' : ''}"><input type="radio" name="tpp-cl" value="${esc(a.cluster_id)}" data-label="${esc(a.label || '')}"${a.cluster_id === dec.cluster_id ? ' checked' : ''}>
              <b>${esc(a.cluster_id)}</b><span>${esc(a.label || '')}</span>${chip(a.evidence_level, lvl(a.evidence_level))}${fit('Brand', a.brand_fit)}${fit('ICP', a.icp_fit)}</label>`).join('')}
            <div class="tpp-act"><button type="button" class="tpp-btn primary" data-save-cl>Save cluster</button><button type="button" class="tpp-btn" data-cancel-cl>Cancel</button></div></div>`
          : `<div class="tpp-act">${prepost && c.applies && !c.confirmed && dec.cluster_id ? `<button type="button" class="tpp-btn primary" data-confirm-cl="${esc(dec.cluster_id)}">Confirm ${esc(dec.cluster_id)}</button>` : ''}
            ${prepost ? '<button type="button" class="tpp-btn" data-edit-cl>Change cluster</button>' : '<small>Locked: Reels are already posted on this cluster.</small>'}</div>`}
      </section>`;
    const ap = u.approaches || {}, ch = (u.choice || {}).approach, rec = u.recommended, lib = u.library || {};
    const libs = k => { const v = lib[k] || {}; const a = [...(v.outfit || []), ...(v.background || [])]; return a.length ? a.slice(0, 3).map(esc).join(' · ') : '—'; };
    const usrBlock = !(u.applies && prepost) ? '' : `
      <section class="tpp-sec"><div class="tpp-sh"><h3>USR approach</h3>${u.confirmed ? chip('Confirmed', 'ok') : chip('Needs your choice', 'warn')}</div>
        <div class="tpp-lib"><span><b>Winners</b> ${libs('winners')}</span><span><b>Promising</b> ${libs('promising')}</span><span><b>Avoid</b> ${libs('avoid')}</span></div>
        <div class="tpp-opts">${['discovery', 'mixed', 'package'].map(k => `<label class="tpp-opt big${k === (ch || rec) ? ' on' : ''}"><input type="radio" name="tpp-usr" value="${k}"${k === (ch || rec) ? ' checked' : ''}>
          <span><b>${esc((ap[k] || {}).label || k)}</b>${k === rec ? '<em>Recommended</em>' : ''}<small>${esc((ap[k] || {}).what || '')}</small></span></label>`).join('')}</div>
        <div class="tpp-act"><button type="button" class="tpp-btn primary" data-confirm-usr>${u.confirmed ? 'Change USR approach' : 'Confirm USR approach'}</button></div>
      </section>`;
    const sm = qr.summary || {}, dc = qr.decision || {}, rows = ((qr.read || {}).rows || []).filter(r => r.status !== 'removed');
    const needs = {}; (sm.row_needs || []).forEach(r => { needs[r.n] = r; });
    const pct = v => v == null ? '—' : (Math.round(v * 10) / 10) + '%';
    const num = v => v == null ? '—' : Math.round(v).toLocaleString('en-US');
    const gate = String(dc.gate_status || 'WAIT').toUpperCase();
    const gateCls = gate === 'PASS' ? 'ok' : ['BELOW_TARGET', 'FAIL', 'INVALID'].includes(gate) ? 'bad' : 'mid';
    const read72 = rows.filter(r => ((needs[r.n] || {}).age_hours || 0) >= 72).length;
    const size = sm.sample_size || (t.total) || rows.length || 6;
    const stat = (label, val, target, ok, sub) => `<div class="tpp-stat ${ok == null ? '' : ok ? 'ok' : 'bad'}"><span>${label}</span><b>${val}</b><small>${target ? 'target ' + target : ''}${sub ? (target ? ' · ' : '') + sub : ''}</small></div>`;
    const statsBlock = `
      <section class="tpp-sec tpp-stats-sec"><div class="tpp-sh"><h3>Status</h3>${chip(gate.replace(/_/g, ' '), gateCls)}</div>
        ${dc.reason ? `<p class="tpp-reason">${esc(dc.reason)}</p>` : ''}
        <div class="tpp-stats">
          ${stat('Organic US', pct(sm.usr), (sm.usr_target || 30) + '%', sm.usr == null ? null : sm.usr >= (sm.usr_target || 30), `${sm.rows_scored || 0} Reels scored`)}
          ${stat('Profile visits (PVR)', pct(sm.pvr), '2.5%', sm.pvr == null ? null : sm.pvr >= 2.5, sm.pvr_reels ? sm.pvr_reels + ' Reels' : 'not read yet')}
          ${stat('Reach', num(sm.combined_reach), num(sm.reach_floor || 3000), sm.combined_reach == null ? null : sm.combined_reach >= (sm.reach_floor || 3000), 'combined')}
          ${stat('Read at 72 h', `${read72} / ${size}`, '', rows.length ? read72 >= size : null, t.decide_at ? 'read due ' + new Date(t.decide_at).toLocaleDateString('en-US', {month: 'short', day: 'numeric'}) : 'Reels posted 72 h+')}
        </div>
        ${(sm.due_manual || []).length ? `<p class="tpp-due">Readings missing: ${sm.due_manual.map(d => 'Reel ' + d.n + ' (' + d.fields.map(f => f === 'us_pct' ? 'US %' : f.replace(/_/g, ' ')).join(', ') + ')').map(esc).join(' · ')}</p>` : ''}
        ${rows.length ? `<div class="tpp-reels">${rows.map(r => { const nd = needs[r.n] || {}; const us = r.us_pct;
          return `<a class="tpp-reel" href="${esc(r.reel_url || '#')}" target="_blank" rel="noopener"><span class="tpp-th">${r.thumbnail_url ? `<img src="${esc(r.thumbnail_url)}" alt="Reel ${esc(r.n)}" loading="lazy">` : ''}<em>${esc(r.n)}</em></span>
            <span class="tpp-rn"><b>${num(r.views)}</b> views · ${num(r.reach)} reach</span>
            <span class="tpp-rn ${us == null ? '' : us >= 30 ? 'ok' : 'bad'}">US ${us == null ? '—' : pct(us)}${nd.age_hours != null ? ' · ' + (nd.age_hours >= 72 ? 'read' : Math.round(72 - nd.age_hours) + ' h to read') : ''}</span></a>`; }).join('')}</div>`
          : '<p class="tpp-empty">No Reels posted on this test yet.</p>'}
      </section>`;
    const ecBlock = `
      <section class="tpp-sec"><div class="tpp-sh"><h3>EC cards</h3><small>${ecs.length} linked</small></div>
        ${ecs.length ? `<div class="tpp-ecs">${ecs.map(e => `<button type="button" class="tpp-ec" data-ec="${esc(e.ec_id)}"><span>${e.poster ? `<img src="${esc(e.poster)}" alt="" loading="lazy">` : ''}</span>
          <b>${esc(e.title || e.ec_id)}</b><small>${esc(e.creator || '')}</small></button>`).join('')}</div>` : '<p class="tpp-empty">No EC cards linked yet. The dot links them when it plans the batch.</p>'}
      </section>`;
    box.innerHTML = `
      <header class="tpp-head"><div><span class="tpp-eye">${esc(c0.id)} · ${esc(String(t.stage || cc.stage || '').replace(/_/g, ' '))} · ${esc(String(t.phase || '').replace(/_/g, ' '))}</span>
        <h2>${esc(t.handle || t.account || c0.id)}</h2>
        <p>${esc(t.next_action_label || '')}${t.published != null ? ` · ${t.published}/${t.total || '?'} Reels posted` : ''}${t.decide_at ? ` · decide ${new Date(t.decide_at).toLocaleString('en-US', {month: 'short', day: 'numeric', hour: 'numeric'})}` : ''}</p></div>
        <button type="button" class="tpp-x" aria-label="Close">×</button></header>
      ${prepost && c.applies ? `<div class="tpp-flow"><span class="${c.confirmed ? 'ok' : 'now'}">1 Cluster</span><i></i><span class="${u.confirmed ? 'ok' : c.confirmed ? 'now' : ''}">2 USR approach</span><i></i><span class="${c.confirmed && u.confirmed ? 'now' : ''}">3 Make + post the batch</span></div>` : ''}
      ${statsBlock}${clusterBlock}${usrBlock}${ecBlock}
      <p class="tpp-err" role="alert" hidden></p>`;
    const err = box.querySelector('.tpp-err');
    const fail = m => { err.textContent = m; err.hidden = false; };
    box.querySelector('.tpp-x').onclick = close;
    box.querySelector('[data-edit-cl]')?.addEventListener('click', () => { cur.edit = true; render(); });
    box.querySelector('[data-cancel-cl]')?.addEventListener('click', () => { cur.edit = false; render(); });
    box.querySelector('[data-save-cl]')?.addEventListener('click', async () => {
      const r = box.querySelector('input[name="tpp-cl"]:checked'); if (!r) return;
      if (r.value === dec.cluster_id) { cur.edit = false; return render(); }
      const camp = await J('/api/campaign?id=' + encodeURIComponent(c0.id));
      if (camp.error) return fail(camp.error);
      const res = await J('/api/campaign', {method: 'POST', body: JSON.stringify({action: 'update', id: c0.id,
        patch: {account_role: camp.account_role || 'tester', strategy_cluster: {id: r.value, label: r.dataset.label}, format: camp.format}})});
      if (res.error) return fail(res.error);
      cur.edit = false; opsCache = null; await render(); refreshViews();
    });
    box.querySelector('[data-confirm-cl]')?.addEventListener('click', async e => {
      const res = await J('/api/cluster-choice', {method: 'POST', body: JSON.stringify({test_id: c0.id, kind: 'cluster', cluster: e.currentTarget.dataset.confirmCl})});
      if (res.error) return fail(res.error); await render(); refreshViews();
    });
    box.querySelector('[data-confirm-usr]')?.addEventListener('click', async () => {
      const r = box.querySelector('input[name="tpp-usr"]:checked'); if (!r) return;
      const res = await J('/api/cluster-choice', {method: 'POST', body: JSON.stringify({test_id: c0.id, kind: 'usr', approach: r.value})});
      if (res.error) return fail(res.error); await render(); refreshViews();
    });
    box.querySelectorAll('.tpp-opt input').forEach(i => i.addEventListener('change', () => box.querySelectorAll(`input[name="${i.name}"]`).forEach(x => x.closest('.tpp-opt').classList.toggle('on', x.checked))));
    box.querySelectorAll('[data-ec]').forEach(b => b.addEventListener('click', () => window.hfEcBoard && window.hfEcBoard.open(b.dataset.ec, c0.id)));
    box.querySelector('.tpp-x').focus();
  }
  function refreshViews() { try { window.hfViews && window.hfViews.refresh && window.hfViews.refresh(); } catch (_) {} }

  // owner 2026-10-20: every Reel-test click opens this popup (numbers included); funnel tests keep their own view
  const isReel = async id => !!((await ops()).tests || []).find(x => x.id === id);
  function hook() {
    const v = window.hfViews;
    if (!v || !v.openTest) return false;
    if (!v.openTest._popup) {
      const wrapped = function (id) { open(id); };
      wrapped._popup = true; v.openTest = wrapped;
    }
    if (v.openTestPanel && !v.openTestPanel._popup) {
      const origP = v.openTestPanel.bind(v);
      const wp = async function (id, ...rest) { (await isReel(id)) ? open(id) : origP(id, ...rest); };
      wp._popup = true; v.openTestPanel = wp;
    }
    if (typeof window.openCampaign === 'function' && !window.openCampaign._popup) {
      const origC = window.openCampaign;
      const wc = async function (id, ...rest) { if (!rest.length && (await isReel(id))) return open(id); return origC.call(this, id, ...rest); };
      wc._popup = true; window.openCampaign = wc;
    }
    return true;
  }
  (function wait(n) { if (!hook() && n < 60) setTimeout(() => wait(n + 1), 250); })(0);

  // the assigned cluster on every test card (Today lanes + Tests board)
  async function decorate() {
    const cards = [...document.querySelectorAll('article.hf-test')].filter(a => !a.querySelector('.tpp-cardcl') && !a.dataset.tppDone);
    if (!cards.length) return;
    const os = await ops();
    for (const a of cards) {
      a.dataset.tppDone = '1';            // checked once: Qualification cards and cards without a cluster stop retriggering
      if (a.querySelector('.tpp-cardcl')) continue;
      const b = a.querySelector('[onclick*="openTest("]'); const m = b && /openTest\('([^']+)'/.exec(b.getAttribute('onclick') || '');
      const t = m && (os.tests || []).find(x => x.id === m[1]);
      if (!t || !t.cluster || t.stage === 'account_qualification') continue;
      const el = document.createElement('div'); el.className = 'tpp-cardcl';
      el.innerHTML = `<span>Cluster</span><b>${esc(t.cluster)}</b>${t.format ? `<em>${esc(t.format)}</em>` : ''}`;
      const head = a.firstElementChild; head ? head.after(el) : a.prepend(el);
    }
  }
  const mo = new MutationObserver(() => { clearTimeout(mo.t); mo.t = setTimeout(decorate, 150); });
  mo.observe(document.body, {childList: true, subtree: true});
  decorate();
  window.hfTestPopup = {open, close};
})();
