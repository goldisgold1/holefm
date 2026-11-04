/* Live map (owner 2026-10-20): the whole testing engine as one live diagram with every account placed on it, and under it the
   clicked account's own flowchart - where it is now, the next action, the read, and the pass / fail arrows with where each goes.
   Next steps above stays the list; this is the picture. Data: GET /api/roadmap (accounts, money) + GET /api/next-steps (tests). */
(() => {
  'use strict';
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const usd = v => v == null ? '—' : '$' + Number(v).toLocaleString('en-US', {maximumFractionDigits: 0});
  const STAGE = {account_qualification: 'Qualification', stage_a: 'Stage A', usr_repair: 'USR repair', pvr_repair: 'PVR repair',
    stage_b: 'Stage B', production: 'Production', c1: 'Hook test', c2: 'Format test'};
  /* One flowchart per stage: then = the work before the read, read = what is checked, br = [kpi, if, then, tone]. */
  const FLOW = {
    account_qualification: {then: 'Post 6 Reels (3 ECs × 2 RVs)', read: '48 h after the LAST Reel: reach-weighted organic US across all 6',
      br: [['pass', 'US 30% or more', 'You record QUALIFY → pick its first cluster → Stage A', 'pass'],
        ['usr', 'US under 30%', 'One matched V2 (Outfit / Background / Presentation) → under again = replace the account', 'fail'],
        ['call', 'Not measurable or no valid read', 'Your call: qualify, V2, replace or wait', 'call']]},
    stage_a: {then: 'Post 6 Reels (3 ECs × 2 RVs)', read: '48 h after the last Reel, 3,000+ reach: attention → US → profile visits',
      br: [['pass', 'All pass, 2+ qualified ECs', 'A PASS → Production (only ECs with US 30%+)', 'pass'],
        ['pvr', 'Only profile visits miss', 'Still A PASS → Production (fix visits there)', 'pass'],
        ['usr', 'US under 30%', 'USR repair → still under = park the cluster', 'fail'],
        ['attention1', 'Exactly 1 strong EC', 'Keep it, replace the weak ECs → new Stage A (max 2 retries)', 'fail'],
        ['attention', 'No strong EC', 'Cluster failed → pick the next cluster', 'fail']]},
    usr_repair: {then: 'Post the repair: new looks, same stories (6 Reels)', read: 'Same read; cap 18 Reels per account × cluster',
      br: [['pass', 'US 30%+ and attention holds', 'Back to the Stage A checks → A PASS', 'pass'],
        ['attention', 'Repair broke attention', 'Reject the package, keep the original ECs', 'fail'],
        ['usr', 'Still under 30%', 'Park the cluster → next cluster', 'fail']]},
    pvr_repair: {then: 'Post the curiosity package', read: 'Profile visits per view across the batch',
      br: [['pass', 'Visits 2.5%+', 'Keep producing', 'pass'], ['pvr', 'Still under 2.5%', 'Your call: positioning review if 2+ clusters miss', 'call']]},
    production: {then: 'Post about 3 Normal + 1-2 Trial Reels a day', read: '9-Reel health windows read at 72-96 h',
      br: [['pass', 'Within target for 1 week', 'STABLE → test the next cluster (up to 3)', 'pass'],
        ['watch', '1 weak window', 'Watch, keep posting', 'call'],
        ['attention', '2 weak windows: attention', 'Hook test or replace those ECs', 'fail'],
        ['usr', '2 weak windows: US', 'USR repair on the ECs under 30%', 'fail'],
        ['pvr', '2 weak windows: profile visits', 'Curiosity package', 'fail']]},
    stage_b: {then: 'Post a new EC batch (6 Reels)', read: 'Qualified ECs, US, profile visits',
      br: [['pass', '2+ qualified ECs, US 30%+, visits 2.5%+', 'Bank the ECs into Production', 'pass'],
        ['usr', 'Miss', 'Repair: attention → USR → PVR', 'fail']]},
    c1: {then: 'Post 3+ matched pairs (new hook vs control)', read: 'Uplift vs the control',
      br: [['pass', '20%+ uplift, US and visits hold', 'New hook becomes the control', 'pass'], ['attention', 'No uplift', 'Keep the old hook', 'fail']]},
    c2: {then: 'Post 6 Reels in the new format', read: 'New format median vs old',
      br: [['pass', 'New format at least as good', 'New format wins', 'pass'], ['attention', 'It loses', 'Keep the old format', 'fail'],
        ['call', 'The story changed too', 'Invalid → send it to Stage B', 'call']]}};
  const COLS = [['ready', 'Ready', 'not started'], ['qualifying', 'Qualify', 'one at a time'], ['stage_a', 'Stage A', 'one per account'],
    ['production', 'Production', 'up to 3 clusters']];
  let road = null, ns = null, tl = {}, at = 0, pick = null;

  const col = a => a.state === 'not_started' ? 'ready' : a.state === 'qualifying' ? 'qualifying'
    : a.state === 'stage_a' || a.state === 'qualified' ? 'stage_a' : a.state === 'production' ? 'production' : 'call';
  const initial = h => String(h || '?').replace('@', '').slice(0, 1).toUpperCase();
  const clusters = a => `${Number(a.production_clusters) || 0}/3`;

  function lit(g) {
    const e = (g && g.evaluator) || {}; const v = String((g && g.verdict) || e.gate_status || '').toUpperCase();
    if (v === 'PASS') return 'pass';
    const k = String(e.first_failed_kpi || '').toLowerCase();
    if (/attention|view|skip/.test(k)) return 'attention';
    if (/usr|us_|united/.test(k)) return 'usr';
    if (/pvr|profile/.test(k)) return 'pvr';
    return null;
  }

  function pill(a) {
    const sel = pick === a.handle;
    return `<button type="button" class="lm-acct s-${esc(col(a))}${sel ? ' sel' : ''}" data-h="${esc(a.handle)}" aria-pressed="${sel}">
      <span class="lm-av" aria-hidden="true">${esc(initial(a.handle))}</span><span class="lm-h">${esc(a.handle)}</span>${
      col(a) === "production" || a.qualified || a.production_clusters ? `<span class="lm-cl" title="Production clusters">${clusters(a)}</span>` : ''}${a.stable ? '<span class="lm-st">stable</span>' : ''}</button>`;
  }

  /* One row per account, one chip per test / live cluster in its stage column (owner 2026-10-20: an account can be in
     Production and testing its next cluster in Stage A at the same time). */
  const COLMAP = {account_qualification: 'qualify', stage_a: 'stage_a', usr_repair: 'stage_a', pvr_repair: 'stage_a',
    production: 'production', stage_b: 'production', c1: 'production', c2: 'production'};
  const STATE_L = {not_started: 'Ready', qualifying: 'Qualifying', qualified: 'Qualified', stage_a: 'Stage A', production: 'Production',
    failed_qualification: 'Needs your call'};
  const ORDER = {production: 0, stage_a: 1, qualified: 2, qualifying: 3, not_started: 4, failed_qualification: 5};
  let pickTest = null;
  const accts = () => (((ns || {}).engine || {}).accounts || (road || {}).party || []);
  const testsOf = a => ((ns && ns.tests) || []).filter(g => g.account === a.profile_id || (g.handle && g.handle === a.handle));
  const planOf = () => (((ns || {}).engine || {}).plan) || {};

  function chip(g, tone) {
    const F = window.hfFlowSteps ? hfFlowSteps.build(g, tl[g.test_id]) : null;
    const sel = pickTest === g.test_id;
    return `<button type="button" class="lm-chip t-${tone || 'test'}${sel ? ' sel' : ''}${g.planned ? ' planned' : ''}" data-t="${esc(g.test_id)}" aria-pressed="${sel}">
      <b>${esc(g.cluster || (g.choice || {}).cluster_id || '?')}</b><span>${esc(F && F.now ? F.now.label : (g.status || ''))}${g.planned ? ' · planned' : ''}</span></button>`;
  }
  const tag = (t, cls) => `<span class="lm-chip t-${cls} static">${t}</span>`;

  function row(a) {
    const T = testsOf(a); const cells = {qualify: [], stage_a: [], production: [], funnel: []};
    T.forEach(g => { const c = COLMAP[g.stage]; if (c) cells[c].push(chip(g, c === 'production' ? 'live' : 'test')); });
    (a.production_cluster_ids || []).forEach(c => cells.production.push(tag(`<b>${esc(c)}</b><span>live${a.stable ? ' · stable' : ''}</span>`, 'live')));
    if (a.qualified && !cells.qualify.length) cells.qualify.push(tag('<span>✓ qualified</span>', 'done'));
    if (a.state === 'not_started' && !cells.qualify.length) {
      const backup = (planOf().backup || []).includes(a.handle);
      cells.qualify.push(tag(`<span>${backup ? 'backup: waits for a slot' : 'not started'}</span>`, 'wait'));
    }
    if (a.state === 'failed_qualification') cells.qualify.push(tag('<span>missed: your call</span>', 'fail'));
    ((ns || {}).production || []).filter(s => /^FUNNEL_/.test(s.code || '') && String(s.title || '').includes(a.handle))
      .forEach(s => cells.funnel.push(tag(`<span>${esc(String(s.title).replace(/^Funnel:\s*/, '').slice(0, 48))}</span>`, 'fun')));
    const sel = pick === a.handle && !pickTest;
    return `<div class="lm-r s-${esc(a.state)}" role="row">
      <button type="button" class="lm-rh${sel ? ' sel' : ''}" data-h="${esc(a.handle)}" role="rowheader">
        <span class="lm-av" aria-hidden="true">${esc(initial(a.handle))}</span>
        <span class="lm-rt"><b>${esc(a.handle)}</b><small>${esc(STATE_L[a.state] || a.state)}${a.qualified ? ` · ${clusters(a)} clusters` : ''}</small></span></button>
      ${['qualify', 'stage_a', 'production', 'funnel'].map(k => `<div class="lm-cell" role="cell" data-col="${k.replace('_', ' ')}">${cells[k].join('') || '<span class="lm-dash" aria-hidden="true"></span>'}</div>`).join('')}</div>`;
  }

  function engine() {
    const A = accts().slice().sort((x, y) => (ORDER[x.state] ?? 9) - (ORDER[y.state] ?? 9));
    const E = (ns || {}).engine || {};
    return `<div class="lm-engine" role="table" aria-label="Every account by stage">
      <div class="lm-r lm-hd" role="row"><span role="columnheader">Account</span><span role="columnheader">Qualify</span><span role="columnheader">Stage A</span>
        <span role="columnheader">Production <small>live clusters</small></span><span role="columnheader">Funnel</span></div>
      ${A.map(row).join('')}
      <p class="lm-loop">${esc(E.mode_label || '')} mode. A Qualification card turns real once its account checklist is done; a qualified account gets its Stage A card automatically.
        A Production account stable for 1 week gets "test the next cluster" for Dot (up to 3/3).</p></div>`;
  }

  function node(cls, k, title, body, extra) {
    return `<div class="lm-n ${cls}"><span class="lm-k">${esc(k)}</span><b>${esc(title)}</b>${body ? `<span>${esc(body)}</span>` : ''}${extra || ''}</div>`;
  }

  function branches(f, on) {
    return `<div class="lm-split" aria-hidden="true"></div><div class="lm-brs">${f.br.map(([k, cond, go, tone]) => `<div class="lm-b t-${tone}${on && k === on ? ' on' : ''}${on && k !== on ? ' dim' : ''}">
      <span class="lm-if">If ${esc(cond)}</span><span class="lm-dn" aria-hidden="true">↓</span><span class="lm-then">${esc(go)}</span></div>`).join('')}</div>`;
  }

  function act(s) {
    const a = s && s.action; if (!a) return '';
    if (a.kind === 'open_accounts') return `<button class="lm-btn" type="button" onclick="tab('accounts')">${esc(a.label || 'Open Accounts')}</button>`;
    return `<button class="lm-btn" type="button" onclick="window.hfTestPopup&&hfTestPopup.open('${esc(a.test_id)}',null,'${esc(a.kind)}')">${esc(a.label || 'Open')}</button>`;
  }

  function testFlow(a, g) {
    const f = FLOW[g.stage]; if (!f) return '';
    const on = lit(g); const e = g.evaluator || {};
    const F = window.hfFlowSteps ? hfFlowSteps.build(g, tl[g.test_id]) : null;
    const lab = {done: 'Done', now: 'You are here', next: 'Next'};
    const nodes = F ? F.steps.filter(s => s.k !== 'read').map(s => node(s.state === 'now' ? 'here' : s.state === 'done' ? 'done' : 'step',
        s.state === 'now' ? `You are here${s.who === 'you' ? ' · your call' : s.who === 'dot' ? ' · Dot is on it' : s.who === 'make' ? ' · Dot posts' : s.who === 'wait' ? ' · waiting' : ''}` : lab[s.state],
        s.label, s.note, s.state === 'now' && F.action ? act(F.action) : '')).join('<span class="lm-v" aria-hidden="true"></span>') : '';
    const readNow = F && F.now && F.now.k === 'read';
    return `<div class="lm-flow"><div class="lm-fh"><b>${esc(STAGE[g.stage] || g.stage)}</b>${g.stage === 'production' ? `<span>${clusters(a)} clusters</span>` : ''}${g.cluster ? `<span>cluster ${esc(g.cluster)}</span>` : ''}<span>${esc(g.test_id)}</span></div>
      ${nodes}<span class="lm-v" aria-hidden="true"></span>
      ${node(readNow ? 'here' : 'read', on ? (on === 'pass' ? 'The read: passed' : `The read: missed on ${on}`) : readNow ? 'You are here · the read' : `The read${F && F.readDue ? ' · due ' + F.readDue : ''}`, f.read, F && F.hasData && !on && e.reason ? e.reason : '')}
      ${branches(f, on)}</div>`;
  }

  function accountFlow(a) {
    const tests = testsOf(a);
    if (pickTest) { const g = tests.find(x => x.test_id === pickTest); if (g) return testFlow(a, g); }
    if (tests.length) return tests.map(g => testFlow(a, g)).join('');
    if (a.state === 'not_started') return `<div class="lm-flow">${node('here', 'You are here', 'Backup account', a.handle)}<span class="lm-v" aria-hidden="true"></span>
      ${node('step', 'Next', 'Waits for a Qualification slot', 'Ramp-up only qualifies enough accounts to reach the pool target; this one gets its card if another account fails or the target goes up.')}</div>`;
    const port = ((ns && ns.portfolio) || [])[0];
    if (col(a) === 'ready') return `<div class="lm-flow">${node('here', 'You are here', 'Ready to qualify', a.handle)}<span class="lm-v" aria-hidden="true"></span>
      ${node('next', 'Next: your call', 'Start qualifying this account', 'One qualification at a time; nothing is qualifying now.', act(port))}
      <span class="lm-v" aria-hidden="true"></span>${node('step', 'Then', FLOW.account_qualification.then, '')}<span class="lm-v" aria-hidden="true"></span>
      ${node('read', 'The read', FLOW.account_qualification.read, '')}${branches(FLOW.account_qualification, null)}</div>`;
    if (col(a) === 'call') return `<div class="lm-flow">${node('here', 'You are here', 'Qualification missed', a.handle)}<span class="lm-v" aria-hidden="true"></span>
      ${node('next', 'Next: your call', 'Decide what happens to this account', 'Its qualification ended without a QUALIFY.')}
      ${branches({br: [['v2', 'Retest once', 'Matched V2: change Outfit / Background / Presentation', 'call'],
        ['rep', 'Replace it', 'Archive, keep history; the replacement reuses Position and research', 'fail'],
        ['q', 'Qualify anyway', 'Only with a valid read you trust', 'pass']]}, null)}</div>`;
    if (a.qualified) return `<div class="lm-flow">${node('here', 'You are here', 'Qualified, no test yet', a.handle)}<span class="lm-v" aria-hidden="true"></span>
      ${node('next', 'Next: your call', 'Pick its first Stage A cluster', '')}<span class="lm-v" aria-hidden="true"></span>
      ${node('step', 'Then', FLOW.stage_a.then, '')}${branches(FLOW.stage_a, null)}</div>`;
    return `<p class="lm-none">No test on this account.</p>`;
  }

  function render(card) {
    const body = card.querySelector('.lm-body');
    if (!road || road.error) { body.innerHTML = `<div class="hf-empty">Could not load the live map${road && road.error ? ` (${esc(road.error)})` : ''}.</div>`; return; }
    const P = accts();
    if (!pick || !P.some(a => a.handle === pick)) pick = (P.find(a => a.state === 'stage_a') || P.find(a => a.state === 'production') || P[0] || {}).handle;
    const a = P.find(x => x.handle === pick); const m = road.money || {};
    body.innerHTML = engine() + (a ? `<section class="lm-detail" aria-label="Flow for ${esc(a.handle)}"><h4>${esc(a.handle)}${pickTest ? ` · ${esc(pickTest)}` : ''} <small>click a chip or an account above to switch</small></h4>${accountFlow(a)}</section>` : '')
      + `<div class="lm-money"><span>NET this month <b>${usd(m.net_month)}</b> of ${usd(m.target_monthly_net)}</span><span>Factory spend <b>${usd(m.spend_month)}</b></span>
        <span>Profit <b class="${m.profit_month > 0 ? 'up' : m.profit_month < 0 ? 'down' : ''}">${usd(m.profit_month)}</b></span><small>${esc(m.profit_note || '')}</small></div>`;
    body.querySelectorAll('.lm-rh').forEach(b => b.addEventListener('click', () => { pick = b.dataset.h; pickTest = null; render(card); }));
    body.querySelectorAll('.lm-chip[data-t]').forEach(b => b.addEventListener('click', () => {
      pickTest = b.dataset.t; pick = b.closest('.lm-r').querySelector('.lm-rh').dataset.h; render(card);
      const d = card.querySelector('.lm-detail'); if (d) d.scrollIntoView({behavior: 'smooth', block: 'start'}); }));
  }

  async function load(card, fresh) {
    if (!fresh && road && Date.now() - at < 60000) return render(card);
    const q = fresh ? '?fresh=1' : '';
    try {
      let t;
      [road, ns, t] = await Promise.all([fetch('/api/roadmap' + q, {credentials: 'same-origin'}).then(r => r.json()),
        fetch('/api/next-steps' + q, {credentials: 'same-origin'}).then(r => r.json()),
        fetch('/api/test-timeline', {credentials: 'same-origin'}).then(r => r.json()).catch(() => ({}))]);
      tl = {}; (t.items || []).forEach(x => { if (x.test_id) tl[x.test_id] = x; });
      at = Date.now();
    } catch (e) { road = {error: String(e)}; }
    render(card);
  }

  function mount() {
    const nsCard = document.getElementById('hf-next-steps');
    if (!nsCard || document.getElementById('hf-livemap')) return;
    nsCard.insertAdjacentHTML('afterend', `<div class="hf-card lm" id="hf-livemap" aria-label="Live map"><div class="hf-card-head"><div>
      <h3>Live map</h3><p>Every account on the testing engine. Click an account to see where it is, what happens next, and where each result sends it.</p></div>
      <button class="btn small ghost" type="button">Refresh</button></div><div class="lm-body" aria-busy="true"><div class="lm-skel" aria-label="Loading the live map">${'<i></i>'.repeat(5)}</div></div></div>`);
    const card = document.getElementById('hf-livemap');
    card.querySelector('.hf-card-head button').addEventListener('click', () => load(card, true));
    load(card, false);
  }

  new MutationObserver(mount).observe(document.documentElement, {childList: true, subtree: true});
  document.addEventListener('DOMContentLoaded', mount); mount();
  window.hfLiveMap = {reload: () => { const c = document.getElementById('hf-livemap'); if (c) load(c, true); },
    focus: h => { const c = document.getElementById('hf-livemap'); if (!c) return; pick = h; pickTest = null; render(c);
      const d = c.querySelector('.lm-detail') || c; d.scrollIntoView({behavior: 'smooth', block: 'start'}); }};
})();
