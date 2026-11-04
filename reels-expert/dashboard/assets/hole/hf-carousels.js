/* v245 "Carousels this week" (task_v245). Owner words, Vincent (CEO), Oct 29 2026 ICT: 21:04 "elle need to handle carousels every week ,
   base on kpis and okr but u need to make 3 of them"; 21:07 "Elles also in charge of the branding accoridng to our brand core and positioning".
   Conquer COO + ALL: per active account made / approved / posted vs 3, plan status (Elle review / confirmed / auto-confirmed) + deadline,
   each item's carousel cluster + format, Brand Core + POS refs and Analyst audit, the carousel cluster registry, the Carousel Maker wake state. CEO: one read-only summary line.
   Data = GET /api/carousels/week (ETag 304). Reuses window.hfFetch + window.hfCqKit.card (same chrome + 4 states). Never a test id. */
(() => {
  'use strict';
  const URL = '/api/carousels/week', POLL = 30000, REFRESH_S = 60, TARGET = 3;
  const CAMP = /\bcamp_\d+\b/g;
  const PLAN_CHIP = {proposed: 'c-wa', elle_edited: 'c-ok', confirmed: 'c-ok', auto_confirmed: 'c-inf', superseded: 'c-gr', no_confirmed_clusters: 'c-wa'};
  const ITEM = {planned: ['c-gr', 'planned'], made: ['c-wa', 'made'], approved: ['c-ok', 'approved'], posted: ['c-ok', 'posted'], dropped: ['c-gr', 'dropped']};
  let sec = null, busy = false;
  const K = () => window.hfCqKit;
  const t = s => String(s == null ? '' : s).replace(CAMP, 'a test');

  function ticks(r) {
    const k = K(), e = k.esc;
    const cells = [];
    for (let i = 0; i < Math.max(TARGET, r.planned); i++) {
      const cls = i < r.posted ? 'p' : i < r.approved ? 'a' : i < r.made ? 'm' : i < r.planned ? 'pl' : '';
      cells.push(`<i class="${cls}"></i>`);
    }
    const label = `${r.made} made, ${r.approved} approved, ${r.posted} posted of ${r.target}`;
    return `<span class="crs-ticks" role="img" aria-label="${e(label)}" title="${e(label)}">${cells.join('')}</span>`;
  }
  function dueTxt(d) {
    if (!d) return '—';
    const x = new Date(d + 'T12:00:00+07:00');
    return isNaN(x) ? d : x.toLocaleDateString('en-GB', {weekday: 'short', day: 'numeric', timeZone: 'Asia/Bangkok'});
  }
  function audit(a) {
    const e = K().esc;
    if (!a) return '<span class="mut" aria-label="not audited yet">—</span>';
    const ok = a.verdict === 'approve';
    const why = ['identity', 'brand_pos_fit', 'realism', 'cluster_match'].filter(x => a[x] === 'fail')
      .map(x => ({identity: 'identity', brand_pos_fit: 'brand', realism: 'realism', cluster_match: 'cluster'})[x]);
    if (a.overlay_text === 'found') why.push('text on a slide');
    if (a.slides && (a.slides < 2 || a.slides > 10)) why.push(`${a.slides} slides`);
    return `<span class="chip ${ok ? 'c-ok' : 'c-bd'}" title="${e(why.join(', ') || 'identity, brand, realism, cluster all pass')}"><span class="d"></span>${ok ? 'approved' : 'redo'}</span>`;
  }
  function makerLine(d) {
    const m = d.maker || {}, c = d.carousel_maker || {};
    if (!c.configured) return 'Carousel Maker: not configured yet (webhook URL + key on Vincent’s daily decision card); its work waits in hole.fm.';
    return `Carousel Maker: ${m.status === 'ok' ? 'ok' : t(m.status || 'configured')}, last wake ${m.last_wake_ict ? m.last_wake_ict + ' ICT' : '—'}, ${m.today || 0}/${m.cap || 6} wakes today.`;
  }
  const CL_CHIP = {confirmed: 'c-ok', proposed: 'c-wa', retired: 'c-gr'};
  function registry(d) {
    const e = K().esc;
    const rows = (d.clusters || []).map(c => {
      const kpi = c.kpi ? `${Number(c.kpi.reach || 0).toLocaleString('en-US')} reach · ${c.kpi.saves} saves` : c.market_score != null ? `market score ${c.market_score}` : '—';
      return `<tr><td><b>${e(c.cluster_id)} ${e(t(c.name))}</b><div class="mut small">${e(c.format || '')}${c.example ? ' · example, needs market sources' : ''}</div></td>`
        + `<td><span class="chip ${CL_CHIP[c.status] || 'c-gr'}"><span class="d"></span>${e(c.status)}</span></td>`
        + `<td class="num">${e(c.sources)} source${c.sources === 1 ? '' : 's'}</td><td class="num">${e(kpi)}</td></tr>`;
    }).join('');
    return `<div class="crs-sub">Carousel clusters <span class="mut small">(their own set, found from the market; Elle confirms)</span></div>`
      + (rows ? `<table class="crs-t crs-reg"><caption class="wk-cap">Carousel cluster registry</caption><thead><tr><th scope="col">Cluster</th>`
        + `<th scope="col">Status</th><th scope="col">Sources</th><th scope="col">Score / KPI</th></tr></thead><tbody>${rows}</tbody></table>` : '<div class="mut small">No carousel cluster yet.</div>')
      + (d.research_due ? `<div class="line small"><span class="mut">Strategist research due:</span> ${e(t(d.research_due))}</div>` : '');
  }
  function body(d, mode) {
    const k = K(), e = k.esc;
    const p = d && d.plan;
    if (!p) return '';
    const st = `<span class="chip ${PLAN_CHIP[p.status] || 'c-gr'}"><span class="d"></span>${e(p.status_word)}</span>`;
    const dl = p.status === 'proposed' ? ` <span class="mut small">auto-confirms ${e(p.confirm_deadline_ict)}</span>`
      : p.brand_check && p.brand_check.result ? ` <span class="mut small">brand check: ${e(t(p.brand_check.result))}</span>` : '';
    const accts = (p.accounts || []).map(r => `<div class="crs-acct"><span class="n">${e(t(r.account))}</span>${ticks(r)}`
      + `<span class="x num">${e(r.made)}/${e(r.target)} made · ${e(r.approved)} approved · ${e(r.posted)} posted</span></div>`).join('');
    const waiting = p.status === 'no_confirmed_clusters';
    const nconf = d.clusters_confirmed || 0, nprop = (d.clusters || []).filter(c => c.status === 'proposed').length;
    if (mode === 'ceo') {
      return `<div class="crs-top">${st}${dl}</div>`
        + (waiting ? `<div class="mut small">${e(nprop)} carousel cluster proposal(s); none confirmed yet. Nothing is made until Elle confirms one.</div>`
          : accts || '<div class="mut small">No active account this week.</div>')
        + `<div class="foot mut small">Read only. ${e(nconf)} confirmed carousel cluster(s). Elle reviews the brand fit; the plan auto-confirms if she does not.</div>`;
    }
    if (waiting) {
      return `<div class="crs-top">${st}</div>`
        + `<div class="crs-empty"><b>No confirmed carousel cluster yet.</b> The Strategist researches top girl carousels and proposes clusters with `
        + `source carousels; Elle confirms them through Rosie. The plan fills itself (3 per active account) on the first run after a confirmation.</div>`
        + registry(d)
        + `<div class="foot mut small">${e(makerLine(d))} No text on slides. Posting switch ${e(String(d.post_switch || 'off').split(' ')[0])}.</div>`;
    }
    const rows = (p.items || []).map(i => {
      const [cls, word] = ITEM[i.status] || ['c-gr', i.status];
      return `<tr${i.status === 'dropped' ? ' class="drop"' : ''}><td class="num">${e(i.n)}</td>`
        + `<td><b>${e(t(i.cluster))}</b><div class="mut small">${e(t(i.account))}${i.locked ? ' · edited by Elle' : i.source === 'strategist' ? ' · Strategist' : ''}</div></td>`
        + `<td>${e(i.format || '—')}${i.desire ? `<div class="mut small">${e(i.desire)}</div>` : ''}</td>`
        + `<td class="num due">${e(dueTxt(i.due_day))}</td>`
        + `<td><span class="ref" title="${e((i.brand_sections || []).join(', '))}">${e(i.brand_core || '?')} · ${e(i.pos || '?')}</span></td>`
        + `<td><span class="chip ${cls}"><span class="d"></span>${e(word)}</span></td><td class="${i.audit ? 'au' : 'au na'}">${audit(i.audit)}</td></tr>`;
    }).join('');
    const rr = p.rerun && ((p.rerun.add || []).length || (p.rerun.remove || []).length || (p.rerun.flag || []).length)
      ? `<div class="line small c-wa">Desire bank changed: ${(p.rerun.flag || []).length} desire-tagged item(s) flagged for Elle (nothing changed by itself).</div>` : '';
    return `<div class="crs-top">${st}${dl}</div>`
      + `<div class="crs-accts">${accts}</div>`
      + `<table class="crs-t"><caption class="wk-cap">Carousel plan items</caption><thead><tr><th scope="col">#</th><th scope="col">Carousel cluster</th><th scope="col">Format</th>`
      + `<th scope="col">Due</th><th scope="col">Brand</th><th scope="col">Status</th><th scope="col">Audit</th></tr></thead><tbody>${rows}</tbody></table>`
      + rr + registry(d)
      + `<div class="foot mut small">${e(makerLine(d))} No text on slides. Posting switch ${e(String(d.post_switch || 'off').split(' ')[0])}: carousels are prepared, not posted. Training items from Elle: ${e((d.training || {}).rev || 0)}.</div>`;
  }
  function html(mode) {
    const k = K(); if (!k) return '';
    const q = sec && sec.data && sec.data.plan ? sec.data.plan.week_ict : 'weekly plan';
    return k.card(mode === 'ceo' ? 'carousels-ceo' : 'carousels', {icon: 'layers', title: 'Carousels this week', q, cls: 'crs' + (mode === 'ceo' ? ' crs-ceo' : ''),
      empty: 'No carousel plan yet', emptySub: 'The automatic pick writes it Monday 08:00 ICT from the carousel clusters Elle confirmed.'}, sec, d => body(d, mode));
  }
  window.hfCarouselsHTML = html;

  function paint() {
    document.querySelectorAll('[data-crs-slot]').forEach(el => { el.innerHTML = html(el.dataset.mode || 'full'); });
  }
  function shown() {
    return document.visibilityState === 'visible' && !!document.querySelector('[data-crs-slot]')?.isConnected
      && !!document.getElementById('s-control')?.classList.contains('on');
  }
  async function load(force) {
    if (busy || !window.hfFetch) return; busy = true;
    try {
      const r = await window.hfFetch(URL);
      if (r.ok && r.data) sec = {data: r.data, as_of: r.data.as_of, refresh_s: REFRESH_S, src_ict: r.data.as_of_ict ? r.data.as_of_ict + ' ICT' : ''};
      else sec = {error: r.error || 'no data', data: sec ? sec.data : null, as_of: sec ? sec.as_of : null, refresh_s: REFRESH_S};
      if (r.status !== 304 || force) paint();
    } finally { busy = false; }
  }
  function boot() {
    if (!window.hfFetch || !window.hfCqKit) { setTimeout(boot, 150); return; }
    document.addEventListener('click', ev => { const b = ev.target.closest('#cq-w-carousels [data-retry], #cq-w-carousels-ceo [data-retry]'); if (b) { ev.stopPropagation(); sec = null; paint(); load(true); } }, true);
    setInterval(() => { if (shown()) load(); }, POLL);
    new MutationObserver(() => { document.querySelectorAll('[data-crs-slot]').forEach(el => { if (!el.innerHTML) el.innerHTML = html(el.dataset.mode || 'full'); }); })
      .observe(document.body, {childList: true, subtree: true});
    load(true);
  }
  window.hfCarousels = {reload: () => load(true)};
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
