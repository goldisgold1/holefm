/* v228 Qualification bank card (task_v228, Vincent 2026-10-28 23:06 ICT "performing usr get save to qualifcations folder arrow
   back to qualifixatuons", 23:12 ICT "Yes" to automatic saving). Read only, from /api/qual-bank (core/qual_bank.py summary()).
   Placed in Accounts (#s-accounts) as a <div> (index.html hides every <section>); #qualbank opens it. */
(() => {
  'use strict';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const num = v => v == null ? '–' : Math.round(v).toLocaleString('en-US');
  const pct = v => v == null ? '–' : (Math.round(v * 10) / 10) + '%';
  const when = t => { if (!t) return '–'; const d = new Date(t); return isNaN(d) ? esc(t) : d.toLocaleString('en-GB', {timeZone: 'Asia/Bangkok', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit'}) + ' ICT'; };
  const ST = {active: 'ok', pending_media: 'warn', media_missing: 'bad', inactive: 'mut'};
  const pill = t => `<span class="qb-pill qb-${ST[t] || 'mut'}">${esc(String(t || '').replace('_', ' '))}</span>`;
  const CSS = `
  #hf-qb{margin:0 0 14px}#hf-qb .qb-card{border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:var(--card)}
  #hf-qb h3{margin:0 0 4px;font-size:12.5px;letter-spacing:.04em;text-transform:uppercase;color:var(--mut)}
  #hf-qb .qb-stats{display:flex;gap:18px;flex-wrap:wrap;margin:8px 0}#hf-qb .qb-stats b{display:block;font-size:20px}
  #hf-qb .qb-stats small{color:var(--mut);font-size:10px;text-transform:uppercase;letter-spacing:.06em}
  #hf-qb table{width:100%;border-collapse:collapse;font-size:12.5px}#hf-qb td,#hf-qb th{padding:5px 6px;border-top:1px solid var(--line);text-align:left;vertical-align:top}
  #hf-qb th{color:var(--mut);font-weight:500;border-top:0}#hf-qb .qb-sub{color:var(--mut);font-size:11.5px}
  #hf-qb .qb-pill{display:inline-block;font-size:10.5px;padding:2px 8px;border-radius:20px;border:1px solid var(--line2);white-space:nowrap}
  #hf-qb .qb-ok{border-color:#3f8a5e;color:#8fe0b1}#hf-qb .qb-bad{border-color:#8a3f3f;color:#ff9b9b}#hf-qb .qb-warn{border-color:#8a7a3f;color:#f0d68a}#hf-qb .qb-mut{color:var(--mut)}
  #hf-qb a{color:inherit}`;

  function render(o) {
    const c = o.criterion || {}, ls = o.last_sync || {}, d = o.design || {};
    const rows = (o.newest || []).map(i => `<tr><td>${pill(i.status)}</td><td>${esc(i.account || i.profile_id)}<div class="qb-sub">${i.reel_url ? `<a href="${esc(i.reel_url)}" target="_blank" rel="noopener">${esc(i.reel_url.split('/').filter(Boolean).pop())}</a>` : ''}</div></td>
      <td>${esc(i.cluster || '–')}<div class="qb-sub">${esc(i.ec_id || '–')}</div></td><td>${pct(i.usr)}<div class="qb-sub">${num(i.views)} views · ${i.read_age_h == null ? '–' : Math.round(i.read_age_h) + ' h'}</div></td>
      <td>${esc(i.origin === 'auto' ? 'auto' : 'by hand')}<div class="qb-sub">${when(i.added_at)}</div></td><td>${num(i.uses)}</td></tr>`).join('');
    const waiting = (ls.reads_waiting || []).length;
    return `<div class="qb-card"><h3>Qualification bank</h3>
      <div class="qb-sub">A Reel whose 48 h read meets the bank rule is saved here automatically. New accounts qualify from it at zero credits (${esc(d.ecs || 3)} ECs × ${esc(d.rvs_per_ec || 2)}, one unique copy per account).
      Rule: USR ≥ ${esc(c.usr_min)}%, ${num(c.views_min)}+ views, read ≥ ${esc(c.read_age_min_h)} h${c.require_verified_geo ? ', US share from accounts reached' : ''}${c.require_valid_lineage ? ', valid lineage' : ''}${c.require_clean_account ? ', clean account' : ''}.</div>
      <div class="qb-stats"><div><small>Banked</small><b>${num(o.total)}</b></div><div><small>Ready</small><b>${num(o.active)}</b></div>
      <div><small>Waiting for media</small><b>${num((o.counts || {}).pending_media || 0)}</b></div><div><small>Batches built</small><b>${num(o.batches)}</b></div>
      <div><small>Reads waiting for USR evidence</small><b>${num(waiting)}</b></div></div>
      <table><tr><th>Status</th><th>Source account · Reel</th><th>Cluster · EC</th><th>48 h read</th><th>Banked</th><th>Uses</th></tr>
      ${rows || '<tr><td colspan="6" class="qb-sub">Nothing banked yet.</td></tr>'}</table>
      <div class="qb-sub" style="margin-top:6px">Last check ${when(ls.at)}${ls.trigger ? ' (' + esc(ls.trigger) + ')' : ''}.</div></div>`;
  }

  async function load() {
    const host = document.getElementById('s-accounts');
    if (!host) return;
    let box = document.getElementById('hf-qb');
    if (!box) {
      box = document.createElement('div');
      box.id = 'hf-qb';
      const shell = host.querySelector('.accounts-shell');
      shell ? shell.prepend(box) : host.prepend(box);
    }
    try {
      const r = await fetch('/api/qual-bank', {credentials: 'same-origin'});
      const o = await r.json();
      if (o.error) throw new Error(o.error);
      box.innerHTML = render(o);
    } catch (e) {
      box.innerHTML = `<div class="qb-card"><h3>Qualification bank</h3><div class="qb-sub">Could not load: ${esc(e.message)}</div></div>`;
    }
  }

  const st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
  const orig = window.tab;
  if (typeof orig === 'function' && !orig.__qb) {
    window.tab = function (t) { const r = orig.apply(this, arguments); if (t === 'accounts') load(); return r; };
    window.tab.__qb = true;
  }
  function route() {
    if (location.hash === '#qualbank') {
      window.tab('accounts');
      setTimeout(() => document.getElementById('hf-qb')?.scrollIntoView({block: 'start'}), 300);
    }
  }
  window.addEventListener('hashchange', route);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', route); else route();
  window.hfQualBank = load;
})();
