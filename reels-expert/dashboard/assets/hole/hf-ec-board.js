/* EC board (owner 2026-10-20): Test popup -> EC cards -> one EC's visual variables board.
   Row 1 = the original competitor Reel, row 2 = our version; every variable is a tile with the frame that shows it.
   The USR look (outfit / background) shows whether it was kept from the competitor and the look loop's US % prediction.
   Data: GET /api/ec-board, /api/ec-board/ec; POST /api/ec-board/analyze (free local read for Qualification / Stage A). */
(() => {
  'use strict';
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const J = async (url, opts) => { const r = await fetch(url, Object.assign({credentials: 'same-origin', headers: {'Content-Type': 'application/json'}}, opts || {}));
    const d = await r.json().catch(() => ({error: 'Bad response'})); if (!r.ok && !d.error) d.error = 'HTTP ' + r.status; return d; };
  const STATUS = {observed: ['ok', 'Observed'], inferred: ['ok', 'Inferred'], transcript: ['ok', 'Transcript'], draft: ['mid', 'Card draft'],
    'kept (planned)': ['keep', 'Kept from source'], 'changed (planned)': ['chg', 'Changed'], planned: ['mid', 'Planned'],
    'kept from competitor': ['keep', 'Kept from competitor'], 'USR choice': ['usr', 'USR choice'], not_shown: ['mid', 'Not shown'],
    'not analyzed': ['none', 'Not analyzed'], missing: ['none', 'Not analyzed'], unknown: ['none', 'Unknown']};
  const VERDICT = {winner: ['win', 'Winner'], promising: ['up', 'Promising'], mixed: ['mid', 'Mixed'], avoid: ['bad', 'Avoid'],
    unscored: ['none', 'Not measured yet'], 'no evidence yet': ['none', 'No evidence yet']};
  let cache = {}, current = null;

  // ------------------------------------------------------------------ EC strip inside the Test popup
  async function strip(panel) {
    const id = panel.getAttribute('data-hf-panel'); if (!id || panel.querySelector('.ecb-strip')) return;
    const host = document.createElement('section'); host.className = 'ecb-strip'; host.setAttribute('aria-label', 'EC cards');
    host.innerHTML = '<div class="ecb-strip-head"><h3>EC cards</h3><p>Loading…</p></div>';
    // right under the Test's KPIs (owner: the EC cards come first), else before the Reels
    const after = panel.querySelector('.hf-tp-clock') || panel.querySelector('.hf-tp-kpis') || panel.querySelector('.hf-tp-next');
    if (after) after.after(host); else { const before = panel.querySelector('.hf-tp-reels'); before ? before.before(host) : panel.append(host); }
    const d = cache[id] || (cache[id] = await J('/api/ec-board?test_id=' + encodeURIComponent(id)));
    if (!host.isConnected) return;
    const ecs = d.ecs || [];
    host.innerHTML = `<div class="ecb-strip-head"><h3>EC cards</h3><p>${ecs.length ? `${ecs.length} EC${ecs.length > 1 ? 's' : ''}. Open one to see the competitor Reel and our version, variable by variable.`
      : 'No EC cards linked to this Test yet.'}</p></div>
      ${ecs.length ? `<div class="ecb-cards">${ecs.map(e => `<button type="button" class="ecb-card" data-ec="${esc(e.ec_id)}" aria-label="Open ${esc(e.title || e.ec_id)}">
        <span class="ecb-poster">${e.poster ? `<img src="${esc(e.poster)}" alt="" loading="lazy">` : '<i>No source frame</i>'}<span class="ecb-play" aria-hidden="true">▶</span></span>
        <span class="ecb-cbody"><b>${esc(e.title || e.ec_id)}</b><small>${esc(e.creator || '')}</small>
        <span class="ecb-hook">${esc(e.hook || '')}</span>
        <span class="ecb-meta">${e.published != null ? `${e.published}/${e.variants || 0} posted` : ''}${e.status ? ' · ' + esc(String(e.status).replace(/_/g, ' ')) : ''}</span></span></button>`).join('')}</div>` : ''}`;
    host.querySelectorAll('[data-ec]').forEach(b => b.addEventListener('click', () => open(b.dataset.ec, id)));
  }

  // ------------------------------------------------------------------ the board (full-screen dialog)
  async function open(ecId, testId) {
    close();
    const ov = document.createElement('div'); ov.className = 'ecb-ov'; ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-modal', 'true');
    ov.setAttribute('aria-label', 'EC variables board');
    ov.innerHTML = '<div class="ecb-box"><div class="ecb-loading">Loading the EC board…</div></div>';
    document.body.append(ov); document.body.classList.add('ecb-lock');
    ov.addEventListener('click', e => { if (e.target === ov) close(); });
    current = {ov, ecId, testId, prev: document.activeElement};
    document.addEventListener('keydown', onKey);
    await render();
  }
  function onKey(e) { if (e.key === 'Escape') { const lb = document.querySelector('.ecb-lb'); lb ? lb.remove() : close(); } }
  function close() {
    if (!current) return; current.ov.remove(); document.body.classList.remove('ecb-lock'); document.removeEventListener('keydown', onKey);
    try { current.prev && current.prev.focus(); } catch (_) {} current = null;
  }

  async function render() {
    const c = current; if (!c) return;
    const d = await J('/api/ec-board/ec?ec_id=' + encodeURIComponent(c.ecId) + '&test_id=' + encodeURIComponent(c.testId || ''));
    if (!current || current !== c) return;
    const box = c.ov.querySelector('.ecb-box');
    if (d.error) { box.innerHTML = `<div class="ecb-loading">Could not load this EC: ${esc(d.error)} <button class="ecb-btn" data-x>Close</button></div>`; box.querySelector('[data-x]').onclick = close; return; }
    c.data = d;
    const vars = d.groups.flatMap(g => g.vars.map(v => ({...v, group: g.id})));
    const groupHead = d.groups.map(g => `<div class="ecb-gh g-${g.id}" style="grid-column:span ${g.vars.length}">${esc(g.label)}</div>`).join('');
    const az = d.analyzer || {}, est = az.estimate, req = az.request;
    const reqLive = req && ['queued', 'running'].includes(req.status);
    const azBtn = reqLive ? `<span class="ecb-az run"><i></i>Analyzer ${esc(req.status)}…</span>`
      : est && (est.reels || []).length ? `<button type="button" class="ecb-btn primary" data-az="${est.estimated_usd_total || 0}">${est.estimated_usd_total ? `Read with the analyzer · US$${est.estimated_usd_total}` : 'Read with the analyzer · free'}</button>`
      : `<span class="ecb-az ok">${az.competitor === 'analyzer' && String(az.ours).startsWith('analyzer') ? 'Both Reels analyzed' : 'Nothing new to read'}</span>`;
    box.innerHTML = `
      <header class="ecb-head">
        <div class="ecb-title"><span class="ecb-eye">${esc(d.ec_id)}${d.test_id ? ' · ' + esc(d.test_id) : ''}</span><h2>${esc(d.title)}</h2>
          <p>${[d.cluster, d.context && d.core_tension ? `${d.context} × ${d.core_tension}` : '', d.format].filter(Boolean).map(esc).join(' · ')}</p>
          ${d.story ? `<p class="ecb-story">${esc(d.story)}</p>` : ''}</div>
        <div class="ecb-hact">${d.mode ? `<span class="ecb-chip">${esc(String(d.mode).replace(/_/g, ' '))}</span>` : ''}${azBtn}
          <button type="button" class="ecb-x" data-x aria-label="Close">×</button></div>
      </header>
      ${req && req.status === 'failed' ? `<p class="ecb-warn">Last analyzer read failed: ${esc((req.result || {}).error || JSON.stringify((req.result || {}).failed || ''))}</p>` : ''}
      ${(d.ours.flags || []).length ? `<details class="ecb-flags"><summary><b>${d.ours.flags.length} difference${d.ours.flags.length > 1 ? 's' : ''} between our posted Reel and the plan</b>
        <span>${esc([...new Set(d.ours.flags.map(f => (f.field || '').replace(/_/g, ' ')))].join(', '))}</span></summary>
        <ul>${d.ours.flags.map(f => `<li><em>${esc((f.code || '').replace(/_/g, ' ').toLowerCase())}</em> <b>${esc((f.field || '').replace(/_/g, ' '))}</b>: ${esc(f.note || '')}</li>`).join('')}</ul></details>` : ''}
      <section class="ecb-usr" aria-label="USR look">${['outfit', 'background'].map(f => usrTile(f, d.usr[f])).join('')}
        <div class="ecb-usr-note"><b>How to read this</b><span>The look loop predicts US % from our Reels with the same look (US % measured on 100+ reach).
          A winner needs 3 measured Reels from 2+ different stories. Correlation only: the source's voice, music and CTA also count.</span></div></section>
      <div class="ecb-board" role="region" aria-label="Variables, competitor vs ours" tabindex="0">
        <div class="ecb-grid" style="--n:${vars.length}">
          <div class="ecb-corner"></div>${groupHead}
          <div class="ecb-vh ecb-corner2"></div>${vars.map(v => `<div class="ecb-vh g-${v.group}">${esc(v.label)}</div>`).join('')}
          ${rowHead(d.competitor, 'competitor')}${vars.map(v => tile(d.competitor.cells[v.key], v, 'competitor')).join('')}
          ${rowHead(d.ours, 'ours')}${vars.map(v => tile(d.ours.cells[v.key], v, 'ours')).join('')}
        </div></div>
      <section class="ecb-foot">
        <div class="ecb-tr"><h4>Competitor script</h4><p>${esc(d.competitor.transcript || 'No transcript yet.')}</p></div>
        <div class="ecb-tr"><h4>Our script</h4><p>${esc(d.ours.transcript || 'Not analyzed yet.')}</p></div>
        <div class="ecb-rvs"><h4>RVs</h4>${(d.rvs || []).map(r => `<div class="ecb-rv"><b>${esc((r.id || '').split('-').slice(-2).join('-'))}</b><span>${esc(r.treatment || '')}</span>
          ${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">Instagram ↗</a>` : '<em>not posted</em>'}</div>`).join('') || '<p>No RVs.</p>'}</div>
      </section>`;
    box.querySelector('[data-x]').onclick = close;
    box.querySelector('[data-az]')?.addEventListener('click', async e => {
      const b = e.currentTarget, usd = Number(b.dataset.az || 0);
      if (usd && b.dataset.confirm !== '1') { b.dataset.confirm = '1'; b.textContent = `Confirm: spend up to US$${usd}`; return; }
      b.disabled = true; b.textContent = 'Queuing…';
      const r = await J('/api/ec-board/analyze', {method: 'POST', body: JSON.stringify({ec_id: d.ec_id, test_id: d.test_id, approved_usd: usd})});
      if (r.error) { b.disabled = false; b.textContent = r.error; return; }
      poll();
    });
    box.querySelectorAll('.ecb-tile[data-k]').forEach(t => t.addEventListener('click', () => lightbox(t.dataset.row, t.dataset.k)));
    box.querySelectorAll('.ecb-tile[data-k]').forEach(t => t.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); t.click(); } }));
    box.querySelector('.ecb-x').focus();
    if (reqLive) poll();
  }

  function poll() {
    const c = current; if (!c) return;
    clearTimeout(c.timer);
    c.timer = setTimeout(async () => { if (current !== c) return; await render(); }, 15000);
  }

  function rowHead(row, kind) {
    const media = row.video ? `<video src="${esc(row.video)}"${row.poster ? ` poster="${esc(row.poster)}"` : ''} controls preload="none" playsinline muted aria-label="${kind === 'ours' ? 'Our Reel' : 'Competitor Reel'}"></video>`
      : row.poster ? `<img src="${esc(row.poster)}" alt="">` : `<div class="ecb-novid">${kind === 'ours' ? 'Not posted / not analyzed yet' : 'No cached video'}</div>`;
    const meta = kind === 'competitor'
      ? [row.creator, row.duration_s ? `${Math.round(row.duration_s * 10) / 10}s` : '', row.us_fit != null ? `US fit ${row.us_fit} (AI guess)` : ''].filter(Boolean)
      : [row.rv, row.duration_s ? `${Math.round(row.duration_s * 10) / 10}s` : ''].filter(Boolean);
    return `<div class="ecb-rh ${kind}"><div class="ecb-rh-t"><b>${esc(row.title)}</b>
      <span class="ecb-src ${row.analyzed === 'analyzer' || String(row.analyzed).startsWith('analyzer') ? 'ok' : ''}">${esc(String(row.analyzed).startsWith('analyzer') ? 'Analyzer read' : row.analyzed === 'no' ? 'Not analyzed' : row.analyzed)}</span></div>
      <div class="ecb-vid">${media}</div><small>${meta.map(esc).join(' · ')}</small>
      ${row.url ? `<a href="${esc(row.url)}" target="_blank" rel="noopener">Instagram ↗</a>` : ''}
      ${(row.flags || []).length ? `<span class="ecb-flag">${row.flags.length} flag${row.flags.length > 1 ? 's' : ''}</span>` : ''}</div>`;
  }

  function tile(cell, v, row) {
    cell = cell || {};
    const [cls, lbl] = STATUS[cell.status] || ['mid', String(cell.status || '').replace(/_/g, ' ')];
    const vs = cell.vs_source ? `<span class="ecb-vs ${cell.vs_source === 'same' ? 'same' : cell.vs_source === 'changed' ? 'chg' : ''}">${cell.vs_source === 'same' ? '= source' : cell.vs_source === 'changed' ? '≠ source' : esc(cell.vs_source)}</span>` : '';
    const empty = !cell.value;
    return `<div class="ecb-tile ${row} g-${v.group}${empty ? ' empty' : ''}" ${empty ? '' : `data-k="${esc(v.key)}" data-row="${row}" role="button" tabindex="0" aria-label="${esc(v.label)}: ${esc(String(cell.value).slice(0, 80))}"`}>
      <div class="ecb-frame">${cell.frame ? `<img src="${esc(cell.frame)}" alt="" loading="lazy">` : `<span>${empty ? '—' : 'no frame'}</span>`}
        ${cell.frame_t != null ? `<em class="ecb-t">${cell.approx ? '≈' : ''}${Math.round(cell.frame_t * 10) / 10}s</em>` : ''}</div>
      <div class="ecb-tb"><span class="ecb-st ${cls}">${esc(lbl)}</span>${vs}
        <p>${empty ? (row === 'ours' ? 'Not analyzed yet' : 'The analyzer fills this') : esc(cell.value)}</p></div></div>`;
  }

  function usrTile(fam, u) {
    u = u || {};
    const p = u.prediction || {}, [vc, vl] = VERDICT[p.verdict] || ['none', p.verdict || 'No evidence yet'];
    const pct = p.usr == null ? null : Math.max(0, Math.min(100, p.usr));
    return `<div class="ecb-ut">
      <div class="ecb-ut-img">${u.image ? `<img src="${esc(u.image)}" alt="">` : '<span>No picture</span>'}</div>
      <div class="ecb-ut-b"><span class="ecb-eye">${fam === 'outfit' ? 'Outfit' : 'Background'}</span>
        <b>${esc(u.label || 'Not chosen yet')}</b>
        <div class="ecb-ut-tags">${u.chosen_by_dot ? '<span class="ecb-chip usr">Chosen by the dot</span>' : '<span class="ecb-chip ghost">Not mapped yet</span>'}${u.kept_from_competitor ? `<span class="ecb-chip keep">Kept from ${esc(u.competitor || 'the competitor')}</span>` : u.item_id ? `<span class="ecb-chip usr">Our USR item${u.status ? ' · ' + esc(u.status) : ''}</span>` : ''}
          <span class="ecb-chip ghost">${esc(u.basis || '')}</span></div>
        ${u.seen_in_our_reel && u.seen_in_our_reel.value ? `<div class="ecb-seen">${u.seen_in_our_reel.frame ? `<img src="${esc(u.seen_in_our_reel.frame)}" alt="">` : ''}<span><b>Seen in our Reel</b> (analyzer check): ${esc(String(u.seen_in_our_reel.value).slice(0, 140))}</span></div>` : ''}
        <div class="ecb-pred"><span class="ecb-v ${vc}">${esc(vl)}</span>
          <div class="ecb-gauge" role="img" aria-label="Predicted US ${pct == null ? 'unknown' : pct + '%'} against the 30% target">
            <i style="width:${pct == null ? 0 : pct}%"></i><b style="left:30%"></b></div>
          <small>${pct == null ? esc(p.note || 'No measured Reel with this look yet') : `US ${pct}% across ${p.reels || 0} measured Reel${p.reels === 1 ? '' : 's'} with this look${p.lower_95 != null ? ` · low bound ${p.lower_95}%` : ''}`}</small></div></div></div>`;
  }

  function lightbox(row, key) {
    const d = current && current.data; if (!d) return;
    const cell = (d[row === 'ours' ? 'ours' : 'competitor'].cells || {})[key] || {};
    const other = (d[row === 'ours' ? 'competitor' : 'ours'].cells || {})[key] || {};
    const label = (d.groups.flatMap(g => g.vars).find(v => v.key === key) || {}).label || key;
    const lb = document.createElement('div'); lb.className = 'ecb-lb'; lb.setAttribute('role', 'dialog'); lb.setAttribute('aria-label', label);
    const side = (c, t) => `<div class="ecb-lbs"><h4>${t}</h4>${c.frame ? `<img src="${esc(c.frame)}" alt="">` : '<div class="ecb-novid">No frame</div>'}
      <p>${esc(c.value || 'Not analyzed yet')}</p>${(c.evidence || []).length ? `<ul>${c.evidence.map(e => `<li>${esc(e)}</li>`).join('')}</ul>` : ''}
      <small>${esc(c.source || '')}${c.approx ? ' · frame placed by position (no timestamp)' : ''}</small></div>`;
    lb.innerHTML = `<div class="ecb-lbbox"><header><h3>${esc(label)}</h3><button type="button" class="ecb-x" aria-label="Close">×</button></header>
      <div class="ecb-lbg">${side(row === 'ours' ? other : cell, 'Competitor')}${side(row === 'ours' ? cell : other, 'Ours')}</div></div>`;
    lb.addEventListener('click', e => { if (e.target === lb) lb.remove(); });
    lb.querySelector('.ecb-x').onclick = () => lb.remove();
    current.ov.append(lb); lb.querySelector('.ecb-x').focus();
  }

  // EC posters right on each Test card of the Tests board (owner: "click on that test, I see the EC cards")
  async function boardCards() {
    for (const art of document.querySelectorAll('#hf-board article.hf-test')) {
      if (art.querySelector('.ecb-mini')) continue;
      const btn = art.querySelector('[onclick*="openTest("]');
      const m = btn && /openTest\('([^']+)'/.exec(btn.getAttribute('onclick') || '');
      if (!m) continue;
      const id = m[1], host = document.createElement('div');
      host.className = 'ecb-mini'; host.innerHTML = '<small>EC cards…</small>';
      art.append(host);
      const d = cache[id] || (cache[id] = await J('/api/ec-board?test_id=' + encodeURIComponent(id)));
      const ecs = d.ecs || [];
      host.innerHTML = ecs.length ? `<small>${ecs.length} EC card${ecs.length > 1 ? 's' : ''}</small><div>${ecs.map(e => `<button type="button" class="ecb-mini-c" data-ec="${esc(e.ec_id)}"
          title="${esc(e.title || e.ec_id)}" aria-label="Open EC board: ${esc(e.title || e.ec_id)}">${e.poster ? `<img src="${esc(e.poster)}" alt="" loading="lazy">` : '<i>EC</i>'}</button>`).join('')}</div>`
        : '<small>No EC cards yet</small>';
      host.querySelectorAll('[data-ec]').forEach(b => b.addEventListener('click', ev => { ev.stopPropagation(); open(b.dataset.ec, id); }));
    }
  }
  const bo = new MutationObserver(() => boardCards());
  (function watchBoard() { const b = document.getElementById('hf-board'); if (!b) return setTimeout(watchBoard, 700); bo.observe(b, {childList: true, subtree: true}); boardCards(); })();

  // mount: watch the Test popup and add the EC strip whenever it is drawn
  const mo = new MutationObserver(() => { const p = document.querySelector('#campdetail [data-hf-panel]'); if (p) strip(p); });
  function start() { const host = document.getElementById('campdetail'); if (!host) return setTimeout(start, 500); mo.observe(host, {childList: true, subtree: true});
    const p = host.querySelector('[data-hf-panel]'); if (p) strip(p); }
  start();
  window.hfEcBoard = {open, close, refresh: () => { cache = {}; }};
})();
