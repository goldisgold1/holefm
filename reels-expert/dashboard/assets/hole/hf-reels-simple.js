/* Reels page, simplified (owner 2026-10-20: "the reels page so clutter with settings and filter, make it easy to use").
   - One row: Search, Account, Sort (+direction), Cards/Table.
   - The state counts on top become tabs (they filter the list); the State select hides behind them.
   - Every other filter (Test, Stage, Cluster, Origin, Source, Virality, Group) sits under "More filters" with an active count.
   - Reel Workspace and Content Inbox fold into sections below the library (remembered per browser).
   Works on top of the existing library renderer: it only moves the same controls, so every filter keeps working. */
(() => {
  'use strict';
  const PRIMARY = ['q', 'acct', 'sort'];
  const MORE = ['test', 'stage', 'cluster', 'origin', 'src', 'viral', 'group'];
  const STATE_OF = {'Drafts & review': 'in_review', 'Approved': 'approved', 'Produced': 'produced', 'Published': 'published'};
  let moreOpen = false;
  const store = {get: k => { try { return localStorage.getItem(k); } catch (_) { return null; } },
                 set: (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} }};

  function fire(el) { el.dispatchEvent(new Event('change', {bubbles: true})); el.dispatchEvent(new Event('input', {bubbles: true})); }

  function tools() {
    const t = document.getElementById('rlTools');
    if (!t || t.querySelector('.rls-row') || !t.querySelector('[data-k="q"]')) return;
    const field = k => t.querySelector(`[data-k="${k}"]`)?.closest('.rl-f');
    const row = document.createElement('div'); row.className = 'rls-row';
    PRIMARY.forEach(k => { const f = field(k); if (f) row.append(f); });
    const dir = t.querySelector('[data-dir]')?.parentElement; if (dir) row.append(dir);
    const view = t.querySelector('[data-view]')?.parentElement; if (view && view !== dir) row.append(view);
    const active = MORE.filter(k => { const e = t.querySelector(`[data-k="${k}"]`); return e && e.value; }).length;
    const det = document.createElement('details'); det.className = 'rls-more'; det.open = moreOpen || false;
    det.innerHTML = `<summary><span>More filters</span>${active ? `<em>${active} active</em>` : ''}</summary><div class="rls-more-body"></div>`;
    MORE.forEach(k => { const f = field(k); if (f) det.querySelector('.rls-more-body').append(f); });
    det.addEventListener('toggle', () => { moreOpen = det.open; });
    const state = field('state'); if (state) { state.classList.add('rls-hidden'); row.append(state); }
    row.append(det);
    [...t.querySelectorAll('.rl-trow')].forEach(r => { if (!r.querySelector('select,input,button')) r.remove(); });
    t.prepend(row);
  }

  function stateTabs() {
    const sum = document.getElementById('rlSum'), sel = document.querySelector('#rlTools [data-k="state"]');
    if (!sum || !sel) return;
    sum.querySelectorAll('.rl-stat').forEach(st => {
      const label = st.querySelector('span')?.textContent.trim(); const v = STATE_OF[label];
      if (!v) { st.classList.add('rls-info'); return; }
      st.classList.add('rls-tab'); st.classList.toggle('on', sel.value === v);
      st.setAttribute('role', 'button'); st.tabIndex = 0; st.setAttribute('aria-pressed', String(sel.value === v));
      if (st._rls) return; st._rls = true;
      const go = () => { const s = document.querySelector('#rlTools [data-k="state"]'); if (!s) return; s.value = s.value === v ? '' : v; fire(s); };
      st.addEventListener('click', go);
      st.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
    });
  }

  function folds() {
    const sec = document.getElementById('s-create'); if (!sec || sec.dataset.rls) return;
    const ws = sec.querySelector('.ws-shell'), inbox = [...sec.children].find(c => c.querySelector && c.querySelector('#gencomposer'));
    [[ws, 'rls-ws', 'Reel Workspace', 'Draft an EC, write its script, assign the Test'], [inbox, 'rls-inbox', 'Content Inbox', 'Stage video Reels or carousels for Codex']].forEach(([el, key, title, sub]) => {
      if (!el) return;
      const d = document.createElement('details'); d.className = 'rls-fold'; d.open = store.get(key) === '1';
      d.innerHTML = `<summary><b>${title}</b><small>${sub}</small></summary>`;
      el.before(d); d.append(el);
      d.addEventListener('toggle', () => store.set(key, d.open ? '1' : '0'));
    });
    sec.dataset.rls = '1';
  }

  function apply() { tools(); stateTabs(); folds(); }
  const mo = new MutationObserver(() => { clearTimeout(mo.t); mo.t = setTimeout(apply, 60); });
  const start = () => { const lib = document.getElementById('reelLibrary'); if (lib) mo.observe(lib, {childList: true, subtree: true}); apply(); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
