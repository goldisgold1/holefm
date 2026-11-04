/* Stage A setup card (owner 2026-10-20): before a Test's first batch - 1. choose the cluster that fits the Positioning,
   2. choose how the Test finds its USR (discovery with competitor looks / mixed / our package). Shown at the top of the
   Test popup until both are confirmed and the first Reel is posted. Data: GET/POST /api/cluster-choice. */
(() => {
  'use strict';
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const J = async (url, opts) => { const r = await fetch(url, Object.assign({credentials: 'same-origin', headers: {'Content-Type': 'application/json'}}, opts || {}));
    const d = await r.json().catch(() => ({error: 'Bad response'})); if (!r.ok && !d.error) d.error = 'HTTP ' + r.status; return d; };
  const lvl = l => { const u = String(l || '').toUpperCase(); return u.startsWith('MARKET') ? 'ok' : u.startsWith('TESTING') ? 'mid' : u.startsWith('PROMISING') ? 'mid' : 'none'; };
  const fitChip = (k, v) => v ? `<span class="sts-fit ${v === 'High' ? 'ok' : v === 'Medium' ? 'mid' : 'none'}">${k} ${esc(v)}</span>` : '';

  async function mount(panel) {
    const id = panel.getAttribute('data-hf-panel');
    if (!id || panel.querySelector('.sts-card')) return;
    const d = await J('/api/cluster-choice?test_id=' + encodeURIComponent(id));
    if (!panel.isConnected || panel.querySelector('.sts-card') || d.error) return;
    const c = d.cluster || {}, u = d.usr || {};
    if (d.posted || (!c.applies && !u.applies)) return;           // only before the first Reel is posted
    render(panel, d, (c.confirmed || !c.applies) && !!u.confirmed);
  }

  function render(panel, d, done) {
    const old = panel.querySelector('.sts-card'); if (old) old.remove();
    const c = d.cluster || {}, u = d.usr || {}, dec = c.declared || {};
    const host = document.createElement('section'); host.className = 'sts-card'; host.setAttribute('aria-label', 'Stage A setup');
    const step1 = !c.applies ? '' : `
      <div class="sts-step ${c.confirmed ? 'done' : 'todo'}"><div class="sts-num">${c.confirmed ? '✓' : '1'}</div><div class="sts-body">
        <h4>Choose the cluster that fits ${esc(c.position || 'the Positioning')}</h4>
        <div class="sts-declared"><b>${esc(dec.cluster_id || 'No cluster')}</b> ${esc(dec.label || '')}
          <span class="sts-fit ${lvl(dec.evidence_level)}">${esc(dec.evidence_level || 'level unknown')}</span>${fitChip('Brand', dec.brand_fit)}${fitChip('ICP', dec.icp_fit)}
          ${dec.primary_role ? `<span class="sts-fit none">${esc(dec.primary_role)}</span>` : ''}${c.format ? `<span class="sts-fit none">${esc(c.format)}</span>` : ''}</div>
        ${(c.notes || []).length ? `<ul class="sts-notes">${c.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
        ${(c.alternatives || []).length ? `<div class="sts-alts"><small>Ranked alternatives for this account</small>${c.alternatives.map(a => `<div class="sts-alt">
          <b>${esc(a.cluster_id)}</b><span>${esc(a.label || '')}</span><span class="sts-fit ${lvl(a.evidence_level)}">${esc(a.evidence_level || '')}</span>${fitChip('Brand', a.brand_fit)}${fitChip('ICP', a.icp_fit)}</div>`).join('')}</div>` : ''}
        ${c.confirmed ? `<p class="sts-ok">Confirmed ${esc(c.choice.cluster_id)} by ${esc(c.choice.by)}${c.choice.basis ? ' · ' + esc(c.choice.basis) : ''}</p>` : `
        <div class="sts-act"><input type="text" class="sts-why" maxlength="300" placeholder="Why (optional)" aria-label="Why this cluster">
          <button type="button" class="sts-btn primary" data-confirm-cluster="${esc(dec.cluster_id || '')}"${dec.cluster_id ? '' : ' disabled'}>Confirm ${esc(dec.cluster_id || '')}</button>
          <button type="button" class="sts-btn" data-edit-setup>Change cluster (Edit setup)</button></div>`}
      </div></div>`;
    const ap = u.approaches || {}, rec = u.recommended, lib = u.library || {};
    const libLine = k => { const v = lib[k] || {}; const all = [...(v.outfit || []), ...(v.background || [])]; return all.length ? all.slice(0, 4).map(esc).join(' · ') : '—'; };
    const step2 = !u.applies ? '' : `
      <div class="sts-step ${u.confirmed ? 'done' : (c.applies && !c.confirmed ? 'later' : 'todo')}"><div class="sts-num">${u.confirmed ? '✓' : c.applies ? '2' : '1'}</div><div class="sts-body">
        <h4>Choose how this Test finds its USR (outfit + background)</h4>
        <div class="sts-lib"><span><b>Winners</b> ${libLine('winners')}</span><span><b>Promising</b> ${libLine('promising')}</span><span><b>Avoid</b> ${libLine('avoid')}</span></div>
        <div class="sts-opts">${['discovery', 'mixed', 'package'].map(k => `<label class="sts-opt${k === (u.choice || {}).approach || (!u.confirmed && k === rec) ? ' on' : ''}">
          <input type="radio" name="sts-usr-${esc(d.test_id)}" value="${k}"${k === ((u.choice || {}).approach || rec) ? ' checked' : ''}${u.confirmed ? ' disabled' : ''}>
          <span><b>${esc((ap[k] || {}).label || k)}</b>${k === rec ? '<em>Recommended</em>' : ''}<small>${esc((ap[k] || {}).what || '')}</small>
          <i>First frame: ${esc((ap[k] || {}).first_frame_mode || '')} · ~${(ap[k] || {}).swap_share_pct}% swap</i></span></label>`).join('')}</div>
        ${u.why ? `<p class="sts-why-txt">Look loop: ${esc(u.why)}</p>` : ''}
        ${u.confirmed ? `<p class="sts-ok">Confirmed: ${esc(u.choice.label)} · by ${esc(u.choice.by)}</p>` : `
        <div class="sts-act"><button type="button" class="sts-btn primary" data-confirm-usr${c.applies && !c.confirmed ? ' disabled title="Confirm the cluster first"' : ''}>Confirm USR approach</button></div>`}
      </div></div>`;
    host.innerHTML = `<header><h3>${done ? 'Stage A setup confirmed' : 'Before the first batch'}</h3>
      <p>${done ? 'The dot plans the batch with these choices.' : 'Two owner choices, then the dot makes and posts the batch.'}</p></header>${step1}${step2}<p class="sts-err" role="alert" hidden></p>`;
    const anchor = panel.querySelector('.hf-tp-next') || panel.querySelector('.hf-tp-head');
    anchor ? anchor.after(host) : panel.prepend(host);
    const err = host.querySelector('.sts-err');
    const post = async body => {
      const r = await J('/api/cluster-choice', {method: 'POST', body: JSON.stringify({test_id: d.test_id, ...body})});
      if (r.error) { err.textContent = r.error; err.hidden = false; return; }
      const fresh = await J('/api/cluster-choice?test_id=' + encodeURIComponent(d.test_id));
      render(panel, fresh, (fresh.cluster.confirmed || !fresh.cluster.applies) && fresh.usr.confirmed);
      try { window.hfViews && window.hfViews.refresh && window.hfViews.refresh(); } catch (_) {}
    };
    host.querySelector('[data-confirm-cluster]')?.addEventListener('click', e => post({kind: 'cluster', cluster: e.currentTarget.dataset.confirmCluster, basis: host.querySelector('.sts-why')?.value || ''}));
    host.querySelector('[data-edit-setup]')?.addEventListener('click', () => { try { window.hfViews.editSetup(true); } catch (_) {} });
    host.querySelector('[data-confirm-usr]')?.addEventListener('click', () => {
      const v = host.querySelector(`input[name="sts-usr-${CSS.escape(d.test_id)}"]:checked`); if (!v) return;
      post({kind: 'usr', approach: v.value});
    });
    host.querySelectorAll('.sts-opt input').forEach(i => i.addEventListener('change', () => host.querySelectorAll('.sts-opt').forEach(l => l.classList.toggle('on', l.contains(i) && i.checked))));
  }

  const mo = new MutationObserver(() => { const p = document.querySelector('#campdetail [data-hf-panel]'); if (p) mount(p); });
  (function start() { const h = document.getElementById('campdetail'); if (!h) return setTimeout(start, 500); mo.observe(h, {childList: true, subtree: true});
    const p = h.querySelector('[data-hf-panel]'); if (p) mount(p); })();
})();
