/* Next steps widget (owner 2026-10-20): shows the testing engine - mode + OKR progress, where every account is
   (qualifying / Stage A / Production with clusters of 3 and the stable badge), then the steps in three groups:
   Your call (buttons) / Dot is on it / Waiting. Data: GET /api/next-steps (engine + steps with lanes). */
(() => {
  'use strict';
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COLS = [
    ['not_started', 'Ready to qualify'], ['qualifying', 'Qualifying'], ['stage_a', 'Stage A'], ['production', 'Production'],
    ['failed_qualification', 'Needs a decision']];
  const LANES = [['you', 'Your call', 'Other decisions waiting on you (each test\'s own step is in its row above)'], ['dot', 'Dot is on it', 'Work in progress, nothing for you'],
    ['wait', 'Waiting', 'On a clock or a sample']];
  const STAGE = {account_qualification: 'Qualification', stage_a: 'Stage A', usr_repair: 'USR repair', pvr_repair: 'PVR repair',
    stage_b: 'Stage B', production: 'Production', c1: 'Hook test', c2: 'Format test'};

  /* The flowchart, per stage: what is checked at the read, and where each outcome goes. The row key is the evaluator KPI
     it answers (attention / usr / pvr / pass), so the live verdict lights up the branch the test took. */
  const FLOW = {
    account_qualification: {check: 'Read 48 h after the LAST of the 6 Reels: reach-weighted organic US share across all 6 (counts once US% covers 60%+ of reach).',
      rows: [['pass', 'US 30%+', 'You record QUALIFY → pick its first cluster → Stage A'],
        ['usr', 'US under 30%', 'One matched V2 (6 Reels, change only Outfit / Background / Presentation) → under 30% again → replace the account'],
        ['call', 'Not measurable, or no valid read at the deadline', 'Your call: QUALIFY, V2, replace, or wait (never automatic)']]},
    stage_a: {check: 'Read at 48 h per Reel, 3,000+ combined reach, tracking + account health OK. Checked in order: attention → USR → PVR.',
      rows: [['attention', '0 strong ECs (no RV hit 1.5× baseline views with skip ≤40%)', 'Cluster fails on this account → next cluster'],
        ['attention1', 'Exactly 1 strong EC', 'Keep the strong EC, replace the weak ones → new Stage A test'],
        ['usr', '2+ strong ECs, batch US under 30%', 'USR repair (new look package, same stories, 6 Reels)'],
        ['pvr', 'Attention + US pass, profile visits under 2.5%', 'A PASS (you record it) → Production; PVR is fixed there with the curiosity package'],
        ['pass', '2+ qualified ECs, US 30%+, PVR 2.5%+', 'A PASS (you record it) → the cluster goes to Production']]},
    usr_repair: {check: 'Same read as Stage A. Repair cap: 18 Reels per account × cluster.',
      rows: [['pass', 'US 30%+ and attention still holds', 'Back to the Stage A checks → PVR → A PASS'],
        ['attention', 'The repair broke attention', 'Reject the package, keep the original ECs as control'],
        ['usr', 'US still under 30%, or the next repair would pass 18 Reels', 'Park this cluster on this account → next cluster']]},
    pvr_repair: {check: 'Profile visits per view across the batch.',
      rows: [['pass', 'PVR 2.5%+', 'Continue in Production'], ['pvr', 'Still under 2.5%', 'Owner review: curiosity package, or positioning if 2+ clusters miss']]},
    production: {check: 'About 3 Normal + 1-2 Trial Reels a day, 1 Reel per fresh EC. Health is read in 9-Reel windows at 72-96 h.',
      rows: [['pass', 'Within target for 1 week (views floor, US 30%+, PVR 2.5%+)', 'STABLE → test the next cluster on this account (max 3)'],
        ['watch', '1 weak window', 'Watch: keep posting'],
        ['attention', '2 weak windows in a row on attention', 'Hook test (C1) or replace those ECs'],
        ['usr', '2 weak windows on US', 'USR repair on the ECs under 30% (every cluster weak → Formal Repair)'],
        ['pvr', '2 weak windows on profile visits', 'Curiosity package'],
        ['ver', '40 Reels posted', 'New Production version']]},
    stage_b: {check: 'A new EC batch (6 Reels) next to Production.',
      rows: [['pass', '2+ qualified ECs, US 30%+, PVR 2.5%+', 'Bank the ECs into Production'], ['usr', 'Miss', 'Repair in order: attention → USR → PVR']]},
    c1: {check: 'Hook test: 3+ matched pairs (6 Reels), new hook vs control.',
      rows: [['pass', '20%+ uplift, US 30%+, PVR 2.5%+', 'The new hook becomes the control'], ['attention', 'No uplift', 'Keep the old hook; a new story goes to Stage B']]},
    c2: {check: 'Format test: 6 Reels, the same stories in the new format.',
      rows: [['pass', 'New format median ≥ old, 2+ qualified ECs', 'The new format wins'], ['attention', 'It loses', 'Keep the old format'],
        ['call', 'The story changed too', 'Invalid → send it to Stage B']]}};
  const LOOP = [['qualifying', 'Qualify', 'cards for the gap'], ['stage_a', 'Stage A', 'one per qualified account'],
    ['production', 'Production', '3 + 1-2 Reels a day'], ['stable', 'Stable 1 week', 'every cluster within target'],
    ['next', 'Next cluster', 'up to 3 per account'], ['new', 'New account', 'when every account is full']];

  /* Funnel ladder (flowchart section C; next_test FUNNEL_ORDER / FUNNEL_VARS / FUNNEL_SAMPLE): stop at the first step under
     target, try its variables in order; won locks it and moves to the next step, lost reverts and tries the next variable. */
  const FUNNEL = [
    ['bio_link', 'Bio link', 'link taps / profile visits', '30%', '200 profile visits per version + 72 h',
      ['reason to click', 'bio call to action', 'link trust', 'pinned Reels', 'highlights', 'profile picture', 'feed consistency']],
    ['platform_card', 'Bridge card', 'card clicks / bridge visits', '90%', '100 bridge visits per version + 72 h',
      ['card wording (remove scammy language)', 'card call to action', 'picture', 'background']],
    ['platform_arrival', 'Platform arrival', 'arrivals / card clicks', '90%', '100 card clicks per version + 72 h',
      ['deep link', 'redirect', 'Instagram in-app browser', 'page speed', 'link provider']],
    ['subscriber_cvr', 'Subscribers', 'subscribers / platform visits', '12%', '500 platform visits + 250K views',
      ['Instagram-to-Platform promise match', 'banner', 'bio copy', 'profile picture', 'free-page positioning', 'model consistency', 'content quantity']],
    ['first_buyer_cvr', 'First buyers (Chatting)', 'first PPV within 7 days / new subscribers', '12%', '400 new subscribers, 7 days each',
      ['welcome-message sequence', 'first-PPV delay', 'teaser asset', 'curiosity gap', 'chatter-script wording', 'price', 'free-content quantity']],
    ['repeat_buyer_cvr', 'Repeat buyers (Chatting)', 'second purchase within 14 days / first buyers', '30%', '160 first buyers, 14 days each',
      ['follow-up timing and frequency', 'teaser-to-purchase match', 'PPV quality', 'story/content continuity', 'relationship interaction', 'segmentation rule', 'second offer']]];
  /* Interrupts (flowchart INTERRUPTS): any of these pauses the read it hits. codes = next_test step codes that raise it. */
  const INTERRUPTS = [
    [['RECONNECT_OR_RETIRE'], 'Zernio lost the account', 'Test INVALID until reconnected; you reconnect or retire it.'],
    [['FIX_TRACKING', 'RECONCILE_TRACKING', 'FUNNEL_FIX_TRACKING'], 'Gate 1: tracking check fails at a 48 h read', 'Test INVALID, rerun the same version (not a creative fail); Dot fixes and reconciles tracking.'],
    [['CHECK_ACCOUNT_STATUS', 'ACCOUNT_RESTRICTED'], 'Gate 2: reach collapse or a 0-view Reel', 'Last 3 Reels under 20% of the earlier median, or a 0-view Reel: you read Account Status, Dot records it. Restricted = INVALID, ECs kept. A qualified account gets a 7-day Formal Repair (KEEP 40%+ / RETEST 25-40% / REPLACE under 25%); a new account is your call.'],
    [['INVALID_UNDECLARED_CHANGE'], 'Our Reel changed something undeclared', 'The whole window is INVALID; you confirm the flag or correct the analysis; rerun.'],
    [['ENTER_READINGS', 'ENTER_MISSING_READINGS', 'RESTORE_US_GEOGRAPHY_METRIC'], 'Readings missing at the read', 'Dot enters them from Insights before the read.'],
    [['DECIDE_SHORT_SAMPLE', 'DECISION_DUE', 'OWNER_CALL', 'OWNER_CALL_NOT_MEASURABLE'], 'Sample short or not measurable at the deadline', 'Your call: wait, or decide now (QUALIFY / V2 / replace); never automatic.'],
    [['PRODUCTION_FAULT', 'JOB_CAP', 'GATE_BLOCKED'], 'Production fault', 'A job hit its US$30 cap or a gate is BLOCKED: you decide.']];

  function funnelLadder(steps, E) {
    const fs = steps.filter(s => /^FUNNEL_/.test(s.code || ''));
    const at = {}; fs.forEach(s => { const k = (s.proposal || {}).step; if (k) (at[k] = at[k] || []).push(s); });
    const prod = (E.accounts || []).filter(a => a.state === 'production').length;
    const rows = FUNNEL.map(([k, name, ratio, tgt, sample, vars], i) => {
      const live = at[k] || []; const nxt = live.map(s => (s.proposal || {}).next_variable).find(Boolean);
      return `<li class="ns2-fs${live.length ? ' on' : ''}"><div class="ns2-fs-h"><span class="ns2-fs-n">${i + 1}</span><b>${esc(name)}</b>
          <span class="ns2-chip">${esc(ratio)} · target ${esc(tgt)}</span><span class="ns2-test">sample: ${esc(sample)}</span>
          ${live.length ? `<span class="ns2-now w">${esc(live.map(s => s._who).filter(Boolean).join(', ') || 'live')}</span>` : ''}</div>
        <ol class="ns2-vars">${vars.map((v, j) => `<li class="${nxt && String(nxt).trim().toLowerCase() === v.toLowerCase() ? 'on' : ''}">${String.fromCharCode(65 + j)}. ${esc(v)}</li>`).join('<span class="ns2-lost" aria-hidden="true">lost →</span>')}
          <span class="ns2-lost" aria-hidden="true">all lost →</span><li class="call">your call: positioning review or move on</li></ol>
        <p class="ns2-fs-r">Under ${esc(tgt)} → test A first; <b>won</b> = lock it → step ${i < 5 ? i + 2 : 'per-1M check'}; <b>lost</b> = back to V1, try the next.
          ${i < 4 ? 'Passed before and now dropped → check the route first.' : ''} ${tgt} or more → step ${i < 5 ? i + 2 : 'per-1M check'}.</p></li>`; }).join('');
    return `<details class="ns2-lane ns2-det"${fs.length ? ' open' : ''}><summary><h4>Funnel ladder <em>${fs.length}</em><small>${prod ? `${prod} account(s) in Production` :
        'Starts when an account reaches Production'} · one change at a time; never change winning Reels for a funnel problem</small></h4></summary>
      <p class="ns2-check">First: funnel set up and tracked (Dot finishes setup / fixes tracking). Then go through the steps in order and stop at the FIRST one under target.</p>
      <ol class="ns2-ladder">${rows}<li class="ns2-fs end"><div class="ns2-fs-h"><span class="ns2-fs-n">✓</span><b>Per-1M check</b>
        <span class="ns2-chip">400+ subscribers and 48+ first buyers per 1M views</span></div>
        <p class="ns2-fs-r">Low → your call (more reach per Reel or a better step). Pass → 30-day NET per 1M views → whole funnel passes, keep scaling Reels.</p></li></ol></details>`;
  }

  function interrupts(steps) {
    const codes = new Set(steps.map(s => s.code));
    const n = INTERRUPTS.filter(([c]) => c.some(x => codes.has(x))).length;
    return `<details class="ns2-lane ns2-det"${n ? ' open' : ''}><summary><h4>Interrupts <em>${n}</em><small>${n ? 'Active now - these pause a read' : 'None active · any of these can stop any stage'}</small></h4></summary>
      <ul class="ns2-int">${INTERRUPTS.map(([c, t, r]) => { const on = c.some(x => codes.has(x));
        return `<li class="${on ? 'on' : ''}"><b>${esc(t)}</b>${on ? '<span class="ns2-now f">Active</span>' : ''}<span>${esc(r)}</span></li>`; }).join('')}</ul></details>`;
  }

  /* Still open (flowchart "STILL OPEN" box): where the docs and the code disagree; the owner decides. */
  /* Decided 2026-10-20: replace after 3 clusters miss on US (live); 1 stable week is enough (live); no Formal Repair for a
     new account (live); qualification read 48 h after the last Reel (since 2026-10-26, v177). */
  const OPEN = [];  // all decided 2026-10-20 (owner): see the rule notes in the flow

  function openDecisions() {
    if (!OPEN.length) return '';
    return `<details class="ns2-lane ns2-det"><summary><h4>Still open <em>${OPEN.length}</em><small>Each has a suggested answer - say yes or change it, then the flow is updated</small></h4></summary>
      <ul class="ns2-int ns2-open">${OPEN.map(([t, r]) => `<li><b>${esc(t)}</b><span>${esc(r)}</span></li>`).join('')}</ul></details>`;
  }

  function lit(g) {
    const e = g.evaluator || {}; const v = String(g.verdict || e.gate_status || '').toUpperCase();
    if (v === 'PASS') return 'pass';
    const k = String(e.first_failed_kpi || '').toLowerCase();
    if (/attention|view|skip/.test(k)) return 'attention';
    if (/usr|us_|united/.test(k)) return 'usr';
    if (/pvr|profile/.test(k)) return 'pvr';
    return null;
  }

  /* Compact live-test card (owner 2026-10-20: the per-row red/green list was messy): now → the read → pass / miss.
     The full branch-by-branch flowchart lives in the Live map card below (hf-roadmap.js); "Full flow" jumps there. */
  const SUMMARY = {
    account_qualification: ['Reach-weighted US read, 48 h after the last Reel', 'QUALIFY → pick its first cluster', 'One V2 retest → still under = replace'],
    stage_a: ['48 h after the last Reel: attention → US → visits', 'A PASS → Production (ECs with US 30%+)', 'USR repair, keep strong ECs (max 2 retries), or next cluster'],
    usr_repair: ['Same read; cap 18 Reels per cluster', 'Back to the Stage A checks', 'Park the cluster → next cluster'],
    pvr_repair: ['Profile visits across the batch', 'Keep producing', 'Your call: positioning review'],
    production: ['9-Reel health windows at 72-96 h', 'Stable 1 week → next cluster', 'Watch → hook test, USR repair or curiosity'],
    stage_b: ['Qualified ECs, US, profile visits', 'Bank the ECs into Production', 'Repair: attention → USR → PVR'],
    c1: ['New hook vs control', 'New hook becomes the control', 'Keep the old hook'],
    c2: ['New format vs old', 'New format wins', 'Keep the old format']};

  let TL = {}; let ASG = null; let WP = null, WP_AT = 0, WP_BUSY = false; let FILTER = 'all'; let SHOW_ALL = false; const OPEN_ROWS = new Set(); let LAST = null;
  function flowCard(g) {
    const m = SUMMARY[g.stage]; if (!m) return '';
    const on = lit(g); const e = g.evaluator || {}; const h = g.handle || g.account;
    const F = window.hfFlowSteps ? hfFlowSteps.build(g, TL[g.test_id]) : null;
    const cur = F && F.now;
    const now = on === 'pass' ? ['p', 'Passed'] : on ? ['f', `Missed on ${on}`] : cur ? [cur.who === 'you' ? 'y' : 'w', `Now: ${cur.label}`] : ['w', 'Waiting for the read'];
    /* The steps ARE the flowchart (owner 2026-10-20): one column of connected boxes; the read is the last box and forks. */
    const act = F && F.action && F.action.action ? button(F.action) : '';
    const box = (s, i) => {
      const read = s.k === 'read';
      const note = read ? `${m[0]}${s.note ? ' · ' + s.note : ''}` : s.note;
      return `<li class="fb st-${s.state}${read ? ' fb-read' : ''}"><span class="st-dot" aria-hidden="true">${s.state === 'done' ? '✓' : i + 1}</span>
        <span class="st-t"><b>${esc(s.label)}</b>${s.state !== 'done' && note ? `<small class="${note.length > 160 ? 'clamp' : ''}" title="${esc(note)}">${esc(note)}</small>` : ''}${
        read && F.hasData && !on && e.reason ? `<em>${esc(e.reason)}</em>` : ''}</span>${
        s.state === 'now' ? '<span class="fb-now">Now</span>' : ''}</li>`;
    };
    const flow = F ? `<ol class="ns2-fb">${F.steps.map(box).join('')}</ol>`
      : `<ol class="ns2-fb"><li class="fb st-now fb-read"><span class="st-dot">1</span><span class="st-t"><b>The read</b><small>${esc(m[0])}</small></span></li></ol>`;
    const lane = opsLane(g, cur ? (cur.who === 'you' ? 'you' : cur.who === 'dot' ? 'dot' : cur.who === 'make' ? 'post' : 'wait') : 'wait');
    const total = F ? F.steps.length : 1, idx = F ? F.cur + 1 : 1;
    const dots = F ? F.steps.map(s2 => `<i class="d-${s2.state}"></i>`).join('') : '';
    const open = OPEN_ROWS.has(g.test_id);
    return `<li class="ns2-tr" data-lane="${lane}" data-role="${esc((roleOf(g.test_id, lane) || {}).id || 'wait')}"><details${open ? ' open' : ''} data-t="${esc(g.test_id)}" ontoggle="window.hfNextSteps&&hfNextSteps.toggled(this)">
      <summary><span class="ns2-av" aria-hidden="true">${esc(String(h).replace('@', '').slice(0, 1).toUpperCase())}</span>
        <span class="ns2-tr-id"><b>${esc(h)}</b><small>${esc(STAGE[g.stage] || g.stage)}${g.cluster ? ' · ' + esc(g.cluster) : ''}${g.planned ? ' · planned' : ''}</small></span>
        <span class="ns2-tr-step"><span class="ns2-dots" role="img" aria-label="Step ${idx} of ${total}">${dots}</span>
          <small>Step ${idx} of ${total} · <b>${esc(cur ? cur.label : 'The read')}</b></small></span>
        ${roleTag(g.test_id, lane)}
        ${act ? `<span class="ns2-tr-act" onclick="event.stopPropagation()">${act}</span>` : '<span class="ns2-tr-act"></span>'}
        <span class="ns2-chev" aria-hidden="true"></span></summary>
      <div class="ns2-tr-body"><div class="ns2-tc-track">${flow}
        <div class="ns2-tc-fork" aria-hidden="true"></div>
        <div class="ns2-tc-outs">
          <div class="ns2-tc-o pass${on === 'pass' ? ' on' : on ? ' dim' : ''}"><span>If it passes</span><b>${esc(m[1])}</b></div>
          <div class="ns2-tc-o miss${on && on !== 'pass' ? ' on' : on === 'pass' ? ' dim' : ''}"><span>If it misses</span><b>${esc(m[2])}</b></div>
        </div></div>
      <button class="ns2-tc-btn" type="button" onclick="window.hfLiveMap&&hfLiveMap.focus('${esc(h)}')">Open in the Live map →</button></div></details></li>`;
  }

  /* Modes (owner 2026-10-20): Ramp-up builds the pool, Steady fills Production, Scale grows NET. The engine picks the mode;
     each mode has its own goals; the standing targets are edited here (POST /api/portfolio-modes). */
  const MODE_INFO = [['ramp_up', 'Ramp-up', 'Build the pool: Ready accounts get Qualification cards for the gap, readiest first; each qualified account gets its Stage A card.'],
    ['steady', 'Steady', 'Fill Production: a stable account (1 week) gets "test the next cluster" for Dot to review, up to 3 clusters.'],
    ['scale', 'Scale', 'Grow NET: every account is 3/3 and stable, so one new account qualifies at a time toward the capacity target.']];
  function goalTile(t) {
    const has = t.actual != null && t.actual !== '';
    const money = v => typeof v === 'number' && v > 999;
    const fmt = v => money(v) ? '$' + Math.round(v).toLocaleString('en-US') : (Math.round(Number(v) * 10) / 10).toLocaleString('en-US');
    const tgt = typeof t.target === 'number' ? t.target : null;
    const fill = tgt ? Math.max(0, Math.min(100, 100 * (Number(t.actual) || 0) / tgt)) : 0;
    const pace = tgt && typeof t.pace === 'number' ? Math.max(0, Math.min(100, t.pace)) : null;
    const expected = pace != null ? tgt * pace / 100 : null;
    const done = tgt && has && Number(t.actual) >= tgt;
    const behind = !done && expected != null && has && Number(t.actual) < expected * 0.85 && expected - Number(t.actual) >= 1;
    const state = !tgt ? 'none' : done ? 'done' : behind ? 'behind' : has ? 'ok' : 'none';
    const chip = state === 'done' ? '<span class="ns2-st-chip done">Done</span>'
      : state === 'behind' ? `<span class="ns2-st-chip behind">Behind by ${esc(fmt(Math.ceil(expected - Number(t.actual))))}</span>`
      : state === 'ok' && pace != null ? '<span class="ns2-st-chip ok">On pace</span>' : '';
    const aria = `${t.label}: ${has ? fmt(t.actual) : 'no data'}${tgt ? ' of ' + fmt(tgt) : ''}${expected != null ? ', about ' + fmt(expected) + ' expected by now' : ''}`;
    return `<div class="ns2-kr s-${state}${t.core ? ' core' : ''}">
      <div class="ns2-kr-top"><span class="ns2-kr-l">${esc(t.label)}</span>${chip}</div>
      <b>${has ? esc(fmt(t.actual)) : '—'}${tgt != null ? `<small> / ${esc(fmt(tgt))}</small>` : ''}</b>
      ${tgt ? `<span class="hfg-meter ns2-meter" role="img" aria-label="${esc(aria)}"><i style="width:${fill.toFixed(1)}%"></i>${
        pace != null ? `<b style="left:${pace.toFixed(1)}%" title="Where you should be by now: ${esc(fmt(expected))}"></b>` : ''}</span>` : '<span class="ns2-meter-none"></span>'}
      <span class="ns2-kr-s">${esc(t.note || '')}</span></div>`;
  }

  /* Edit goals (owner 2026-10-20, "merge it into 1"): one list per mode. It starts from the mode's TEMPLATE goals; remove
     the ones you don't need, give a template goal its own target, add your own. Core goals (where the mode stands) stay. */
  let EDIT_MODE = null, DRAFT = null;
  const TPL = (G, m) => ((G.template || {})[m] || []);
  function goalEditor(G) {
    const metrics = (G.metrics || []).filter(m => !m.modes || m.modes.includes(EDIT_MODE)); const groups = [...new Set(metrics.map(m => m.group))];
    const opts = sel => groups.map(gr => `<optgroup label="${esc(gr[0].toUpperCase() + gr.slice(1))}">${metrics.filter(m => m.group === gr).map(m =>
      `<option value="${esc(m.id)}"${m.id === sel ? ' selected' : ''}>${esc(m.label)}${m.kind === 'level' ? ' (now)' : ''}</option>`).join('')}</optgroup>`).join('');
    const kind = id => (metrics.find(m => m.id === id) || {}).kind;
    const tpl = TPL(G, EDIT_MODE), byKey = Object.fromEntries(tpl.map(t => [t.key, t]));
    const tiles = Object.fromEntries((G[EDIT_MODE] || []).map(t => [t.key, t]));
    const removed = tpl.filter(t => !DRAFT.some(r => r.t === t.key));
    const own = DRAFT.filter(r => !r.t).length;
    const row = (r, i) => {
      if (r.t) {
        const t = byKey[r.t] || {label: r.t}; const cur = tiles[r.t] || {};
        const sys = cur.overridden ? '' : (cur.target != null ? cur.target : '');
        return `<li class="tpl${t.core ? ' core' : ''}"><span class="ns2-ge-name">${esc(t.label)}<small>${t.core ? 'Core · always shown' : 'Template'}</small></span>
          <label><span>Target</span>${t.target_editable
            ? `<input type="number" min="0" step="any" value="${esc(r.target ?? '')}" placeholder="${esc(sys === '' ? 'system' : 'system: ' + sys)}"
                 aria-label="${esc(t.label)} target (empty = the system target)" oninput="hfNextSteps.draft(${i},'target',this.value)">`
            : `<em class="ns2-ge-now">${t.key === 'pool' ? 'Pool target above' : t.key === 'net' ? 'Monthly NET above' : 'set by the system'}</em>`}</label>
          <label><span>Per</span><em class="ns2-ge-now">${esc(t.period || '-')}</em></label>
          ${t.core ? '<span class="ns2-ge-lock" aria-label="Core goal, always shown">Locked</span>'
            : `<button type="button" class="ns2-ge-x" aria-label="Remove ${esc(t.label)}" onclick="hfNextSteps.draft(${i},'remove')">Remove</button>`}</li>`;
      }
      return `<li class="own"><label><span>Metric</span><select onchange="hfNextSteps.draft(${i},'metric',this.value)">${opts(r.metric)}</select></label>
        <label><span>Target</span><input type="number" min="0" step="any" value="${esc(r.target)}" oninput="hfNextSteps.draft(${i},'target',this.value)"></label>
        <label><span>Per</span>${kind(r.metric) === 'level' ? '<em class="ns2-ge-now">now</em>' : `<select onchange="hfNextSteps.draft(${i},'period',this.value)">
          <option value="week"${r.period !== 'month' ? ' selected' : ''}>week</option><option value="month"${r.period === 'month' ? ' selected' : ''}>month</option></select>`}</label>
        <button type="button" class="ns2-ge-x" aria-label="Remove this goal" onclick="hfNextSteps.draft(${i},'remove')">Remove</button></li>`;
    };
    return `<div class="ns2-ge" role="region" aria-label="Edit goals">
      <div class="ns2-ge-modes" role="group" aria-label="Edit the goals of"><span class="ns2-ge-for">Goals for</span>${MODE_INFO.map(([k, l]) => `<button type="button" class="ns2-fc${k === EDIT_MODE ? ' on' : ''}"
        aria-pressed="${k === EDIT_MODE}" onclick="hfNextSteps.editGoals('${k}')">${l}${k === (G.active || '') ? ' · now' : ''}</button>`).join('')}</div>
      <p class="ns2-ge-help">This mode's goals start from its template. Remove what you don't need, give a goal its own target, or add your own.
        Locked goals show where the mode stands. The dashboard picks the mode by itself.</p>
      <ol class="ns2-ge-rows">${DRAFT.map(row).join('')}</ol>
      ${removed.length ? `<div class="ns2-ge-back"><span>Add back:</span>${removed.map(t =>
        `<button type="button" class="ns2-more" onclick="hfNextSteps.draft(-1,'back','${esc(t.key)}')">+ ${esc(t.label)}</button>`).join('')}</div>` : ''}
      <div class="ns2-ge-bar">${own < 8 ? '<button type="button" class="ns2-more" onclick="hfNextSteps.draft(-1,\'add\')">+ Add your own goal</button>' : ''}
        <button type="button" class="ns2-tc-btn" onclick="hfNextSteps.resetGoals(this)">Reset to template</button>
        <span class="ns2-tg-msg" role="status"></span>
        <button type="button" class="ns2-tc-btn" onclick="hfNextSteps.editGoals(null)">Cancel</button>
        <button type="button" class="ns2-btn" onclick="hfNextSteps.saveGoals(this)">Save goals</button></div></div>`;
  }

  function modeTrack(E) {
    const G = E.mode_goals || {}; const act = E.mode || G.active || 'ramp_up'; const st = E.settings || {};
    const plan = E.plan || {};
    return `<div class="ns2-modes" role="list" aria-label="Portfolio modes">${MODE_INFO.map(([k, l, d], i) => `<div role="listitem" class="ns2-md${k === act ? ' on' : ''}">
        <span class="ns2-md-n">${i + 1}</span><b>${l}</b>${k === act ? '<em>You are here</em>' : ''}<small>${esc(d)}</small></div>${i < 2 ? '<span class="ns2-arrow" aria-hidden="true">→</span>' : ''}`).join('')}</div>
      <form class="ns2-mh" onsubmit="event.preventDefault();window.hfNextSteps&&hfNextSteps.saveTargets(this)"
          oninput="this.classList.toggle('dirty',[...this.querySelectorAll('input')].some(i=>i.value!==i.defaultValue))">
        <h5>${esc((MODE_INFO.find(m => m[0] === act) || [])[1] || act)} goals <small class="ns2-auto" title="Ramp-up until the pool target is qualified, Steady while Production fills, Scale when every Production account is 3/3 and stable">set automatically</small></h5>
        <button type="button" class="ns2-eg" aria-expanded="${EDIT_MODE ? 'true' : 'false'}" onclick="event.preventDefault();hfNextSteps.editGoals('${act}')">Edit goals</button>
        <div class="ns2-tgt">
          <label class="ns2-tp" title="Qualified accounts that end ramp-up"><span>Pool target</span>
            <input name="pool_target" type="number" min="1" max="50" value="${esc(E.target)}" required aria-label="Pool target, qualified accounts"></label>
          <label class="ns2-tp" title="Monthly NET the Scale mode works toward"><span>Monthly NET</span><i aria-hidden="true">$</i>
            <input name="monthly_net" type="number" min="100" step="100" value="${esc(Math.round(st.monthly_net || 20000))}" required aria-label="Monthly NET target in dollars"></label>
          <button type="submit" class="ns2-save" aria-label="Save targets">✓ Save</button><span class="ns2-tg-msg" role="status"></span></div></form>
      ${EDIT_MODE ? goalEditor(G) : ''}
      <div class="ns2-krs">${(G[act] || []).map(goalTile).join('')}</div>
      <details class="ns2-other"><summary>Goals of the other modes</summary>${MODE_INFO.filter(m => m[0] !== act).map(([k, l]) =>
        `<div class="ns2-oh">${l}</div><div class="ns2-krs">${(G[k] || []).map(goalTile).join('')}</div>`).join('')}</details>`;
  }

  function loopStrip(E) {
    const a = E.accounts || [];
    const n = {qualifying: a.filter(x => x.state === 'qualifying').length, stage_a: a.filter(x => x.state === 'stage_a' || x.state === 'qualified').length,
      production: a.filter(x => x.state === 'production').length, stable: a.filter(x => x.stable).length,
      next: a.filter(x => x.state === 'production' && x.stable && x.production_clusters < 3).length, new: 0};
    return `<div class="ns2-loop" aria-label="Testing loop">${LOOP.map(([k, l, sub], i) => `<div class="ns2-node${n[k] ? ' live' : ''}"><b>${l}</b><small>${sub}</small><em>${
      k === 'new' ? (E.mode === 'ramp_up' ? 'ramp-up: cards for the gap' : E.mode === 'scale' ? 'scale: one at a time' : 'steady: not yet') : `${n[k]} account${n[k] === 1 ? '' : 's'}`}</em></div>${
      i < LOOP.length - 1 ? '<span class="ns2-arrow" aria-hidden="true">→</span>' : '<span class="ns2-arrow back" aria-hidden="true">↺</span>'}`).join('')}</div>`;
  }

  function who(s, g) {
    if (g && g.handle) return g.handle;
    const m = /^(@[\w.]+|Portfolio)\s*:/.exec(s.title || '');
    return m ? m[1] : (s.where || 'Portfolio');
  }
  function title(s) { return String(s.title || '').replace(/^(@[\w.]+|Portfolio)\s*:\s*/, ''); }

  function button(s) {
    const a = s.action; if (!a) return '';
    if (a.kind === 'open_accounts') return `<button class="ns2-btn" type="button" onclick="tab('accounts')${a.profile_id ? `;window.openAccountSetup&&openAccountSetup('${esc(a.profile_id)}')` : ''}">${esc(a.label || 'Open Accounts')}</button>`;
    if (a.kind === 'failed_qual') return `<button class="ns2-btn" type="button" onclick="hfNextSteps.failedQual('${esc(a.test_id)}','${esc(a.profile_id)}','${esc(a.handle)}')">${esc(a.label || 'Decide')}</button>`;
    return `<button class="ns2-btn" type="button" onclick="window.hfTestPopup&&hfTestPopup.open('${esc(a.test_id)}',null,'${esc(a.kind)}')">${esc(a.label || 'Open')}</button>`;
  }

  // Fix 2 (review 2026-10-20): long text shows two lines and a "more" toggle instead of a wall of text.
  function why(t) {
    t = String(t || '');
    return t.length > 170 ? `<details class="ns2-whyd"><summary><span class="ns2-why">${esc(t)}</span><span class="ns2-moreb">more</span></summary></details>`
      : `<p class="ns2-why">${esc(t)}</p>`;
  }

  function card(s) {
    const h = s._who;
    const avatar = h === 'Portfolio' ? 'P' : String(h).replace('@', '').slice(0, 1).toUpperCase();
    return `<li class="ns2-card l-${esc(s.lane)}"><span class="ns2-av${h === 'Portfolio' ? ' pf' : ''}" aria-hidden="true">${esc(avatar)}</span>
      <div class="ns2-body"><div class="ns2-meta"><b>${esc(h)}</b>${s._stage ? `<span class="ns2-chip">${esc(s._stage)}</span>` : ''}${s._test ? `<span class="ns2-test">${esc(s._test)}</span>` : ''}</div>
        <p class="ns2-title">${esc(title(s))}</p>${s.why ? why(s.why) : ''}</div>${s.lane === 'you' ? button(s) : ''}</li>`;
  }

  const LANE_WORD = {you: 'decides', post: 'posts', ops: 'sets up', dot: 'on it', wait: ''};
  // Team Operating Plan: account setup / readiness is the COO's (ops) work
  const opsLane = (g, lane) => ['FINISH_ACCOUNT_CHECKLIST', 'CONNECT_ZERNIO'].includes(((g.steps || [])[0] || {}).code) ? 'ops' : lane;
  // owner 2026-10-21: a joint owner (e.g. CEO + Dot) counts under each of its members' filters
  const inRole = (id, filt) => id === filt || ((((ASG || {}).roles || []).find(r => r.id === id) || {}).members || []).includes(filt);
  function roleOf(testId, lane) {
    const A = ASG || {}, roles = A.roles || [], ov = (A.overrides || {})[testId];
    const id = ov ? ov.role : (A.defaults || {})[lane];
    const r = roles.find(x => x.id === id);
    return r ? {id: r.id, title: r.title, taken: !!ov, by: ov && ov.by, reason: ov && ov.reason} : null;
  }
  function roleTag(testId, lane) {
    const r = roleOf(testId, lane);
    const text = r ? `${r.title}${r.taken ? ' · took over' : LANE_WORD[lane] ? ' · ' + LANE_WORD[lane] : ''}` : 'Waiting';
    return `<button type="button" class="ns2-role r-${esc(r ? r.id : 'wait')}${r && r.taken ? ' taken' : ''}" aria-haspopup="menu"
      title="${esc(r && r.taken ? 'Taken over' + (r.reason ? ': ' + r.reason : '') + ' - click to reassign' : 'Click to reassign this test')}"
      onclick="event.preventDefault();event.stopPropagation();hfNextSteps.owner(this,'${esc(testId)}','${lane}')">${esc(text)}<i aria-hidden="true">⇄</i></button>`;
  }
  function owner(btn, testId, lane) {
    document.getElementById('ns2-own')?.remove();
    const A = ASG || {}, cur = roleOf(testId, lane), def = (A.defaults || {})[lane];
    const roles = (A.roles || []).map(r => `<button type="button" role="menuitem" data-r="${esc(r.id)}"${cur && cur.id === r.id ? ' aria-current="true"' : ''}>${
      esc(cur && cur.id === r.id ? r.title + (cur.taken ? ' (took over)' : ' (owner now)') : r.kind === 'ai' ? 'Hand to ' + r.title : r.title + ' takes over')}${cur && cur.id === r.id ? ' ✓' : ''}</button>`).join('');
    const box = document.createElement('div'); box.id = 'ns2-own'; box.className = 'ns2-own'; box.setAttribute('role', 'menu');
    box.innerHTML = `<small>Who does ${esc(testId)}'s next move?</small>${roles}${cur && cur.taken ? `<button type="button" role="menuitem" data-r="default">Back to default (${esc(((A.roles || []).find(r => r.id === def) || {}).title || 'Waiting')})</button>` : ''}<p class="ns2-own-msg" role="status"></p>`;
    document.body.append(box);
    const b = btn.getBoundingClientRect();
    box.style.top = Math.min(window.innerHeight - box.offsetHeight - 8, b.bottom + 6) + 'px';
    box.style.left = Math.max(8, Math.min(window.innerWidth - box.offsetWidth - 8, b.right - box.offsetWidth)) + 'px';
    const close = () => { box.remove(); document.removeEventListener('click', away, true); };
    const away = e => { if (!box.contains(e.target)) close(); };
    setTimeout(() => document.addEventListener('click', away, true), 0);
    box.addEventListener('keydown', e => { if (e.key === 'Escape') { close(); btn.focus(); } });
    box.querySelectorAll('[data-r]').forEach(x => x.addEventListener('click', async () => {
      const msg = box.querySelector('.ns2-own-msg'); msg.textContent = 'Saving…';
      try {
        const r = await fetch('/api/assignments', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({key: testId, role: x.dataset.r, by: 'dashboard', reason: 'Reassigned on Next steps'})});
        const d = await r.json().catch(() => ({}));
        if (!r.ok || d.error) { msg.textContent = d.error || 'Could not save'; return; }
        ASG = {roles: d.roles, defaults: d.defaults, overrides: d.overrides, revision: d.revision};
        close(); rerender();
      } catch (e) { msg.textContent = 'Could not save: ' + e; }
    }));
    box.querySelector('[data-r]')?.focus();
  }

  /* What to do (owner 2026-10-20): one list under the live tests, same owners and filter. Weekly planner owners map to
     roles: you/ceo -> CEO, coo -> COO, ai (Codex + HoleAI) -> Dot, codex -> Claude. */
  const WP_ROLE = {you: 'ceo', ceo: 'ceo', coo: 'coo', ai: 'dot', codex: 'claude'};
  async function loadWP() {
    if (WP_BUSY || (WP && Date.now() - WP_AT < 60000)) return;
    WP_BUSY = true;
    try { const r = await fetch('/api/work-planning', {credentials: 'same-origin'}); const d = await r.json(); if (d && d.ok !== false && !d.error) { WP = d; WP_AT = Date.now(); rerender(); } }
    catch (e) { /* the list still shows the test moves */ } finally { WP_BUSY = false; }
  }
  /* What to do (owner 2026-10-21): automatic tasks say what clears them; every task routes to where it gets finished,
     or says to work with Dot when it has no one place. */
  const AUTO_CLEARS = [
    [/^bio-link:/, 'its bridge page gets a first visit from outside Vietnam'],
    [/^route:/, "the account's bridge page and Stacked link are mapped"],
    [/^fresh-setup:/, 'every setup step is done'],
    [/^reconnect:/, 'the account reconnects in Zernio'],
    [/^goal:carousel/, "this week's Carousels are logged"],
    [/^goal:/, 'the goal is back on pace'],
    [/^(match|reach|assign|ids):/, "the test's Reels are linked to it"],
    [/^fill:/, "the test's readings are entered"],
    [/^(decide|audience):/, 'the decision is recorded on the test'],
    [/^declare:/, "the account's stage is declared"],
    [/^(publication|batch|stage-a):/, 'the Reels are posted'],
    [/^lesson:/, 'the lesson is saved'],
  ];
  function wpRoute(t) {
    const key = String(t.source_key || ''), rid = key.replace(/^rule:/, ''), L = t.links || {}, auto = !key.startsWith('manual:') && !/^goal:carousel_assets:/.test(rid);
    const b = (fn, label) => `<button type="button" class="td-open" onclick="${fn}">${label}</button>`;
    const readings = /^(fill|decide|audience):/.test(rid);
    let go = '';
    if (/^bio-link:/.test(rid) && L.profile_id) go = b(`hfViews.openBridge('${esc(L.profile_id)}')`, 'Open bridge link');
    else if (/^route:/.test(rid) && L.profile_id) go = b(`hfViews.mapRoute('${esc(L.profile_id)}')`, 'Map route');
    else if ((t.kind === 'account_setup' || /^fresh-setup:/.test(rid)) && L.profile_id) go = b(`tab('accounts');openAccountSetup('${esc(L.profile_id)}')`, 'Open setup');
    else if (/^goal:carousel_assets:/.test(rid)) go = '';
    else if (/^goal:carousel/.test(rid)) go = b(`tab('goals')`, 'Log carousels');
    else if (/^goal:/.test(rid)) go = b(`tab('goals')`, 'Open goals');
    else if (L.test_id) go = b(`hfViews.openTest('${esc(L.test_id)}'${readings ? ',true' : ''})`, readings ? 'Enter readings' : 'Open test');
    else if (L.profile_id) go = b(`tab('accounts')`, 'Open account');
    if (!go && !/^goal:carousel_assets:/.test(rid)) {
      const todo = (t.done_checks || []).filter(c => !c.done).map(c => c.text).filter(Boolean);
      go = `<span class="td-dot">Work with Dot to finish ${esc(todo.length ? todo.join(', ') : t.title)} to clear it</span>`;
    }
    const why = auto ? ((AUTO_CLEARS.find(([re]) => re.test(rid)) || [])[1] || (key.startsWith('test:') ? 'the test moves to its next step' : 'its data shows the work is done')) : '';
    return {auto, go, note: auto ? 'Clears by itself when ' + why : ''};
  }
  async function wpDone(btn) {
    if (btn.dataset.confirm !== '1') { btn.dataset.confirm = '1'; btn.textContent = 'Confirm done'; setTimeout(() => { if (btn.isConnected && btn.dataset.confirm === '1') { btn.dataset.confirm = ''; btn.textContent = 'Done'; } }, 6000); return; }
    const id = btn.dataset.wp, all = WP ? [].concat(WP.tasks || [], (WP.today || {}).tasks || [], (WP.today || {}).waiting || [], WP.waiting || [], WP.unscheduled || []) : [];
    const t = all.find(x => x && x.id === id) || {};
    btn.disabled = true; btn.textContent = 'Saving…';
    try {
      const r = await fetch('/api/work-planning', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({action: 'status', task_id: id, expected_revision: WP && WP.revision, request_id: 'todo-done-' + id + '-' + Date.now(),
                              reason: 'Marked done from What to do',
                              patch: {status: 'done', done_evidence: t.done_evidence || 'Marked done from What to do on the dashboard',
                                      done_checks: (t.done_checks || []).map(c => ({text: c.text, done: true}))}})});
      const d = await r.json().catch(() => ({}));
      if (!r.ok || d.error) throw new Error(d.error || 'Could not save');
      WP_AT = 0; await loadWP();
    } catch (e) { btn.disabled = false; btn.dataset.confirm = ''; btn.textContent = 'Done'; btn.title = e.message; }
  }
  const TD_OPEN = new Set();
  // owner 2026-10-22: any task can be handed to Dot with everything it needs, so nobody has to guess what to do
  function dotMsg(i) {
    return ['Dot, help me finish this task: ' + i.title + '.', (i.missing || []).length ? 'Missing: ' + i.missing.join('; ') + '.' : '',
      i.todo ? 'Planned action: ' + i.todo + '.' : '', i.why ? 'Context: ' + String(i.why).slice(0, 600) : '',
      'Do what you can with your tools, and tell me the exact steps for anything I have to do myself.'].filter(Boolean).join('\n');
  }
  async function copyDot(btn) {
    const msg = btn.dataset.msg || '';
    try { await navigator.clipboard.writeText(msg); } catch (e) { const ta = document.createElement('textarea'); ta.value = msg; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); } catch (_) {} ta.remove(); }
    const was = btn.textContent; btn.textContent = 'Copied - paste to Dot'; setTimeout(() => { if (btn.isConnected) btn.textContent = was; }, 2500);
  }
  function todoSection(live, laneOf, steps) {
    const roles = (ASG || {}).roles || [], title = id => id === 'wait' ? 'Waiting' : (((roles.find(r => r.id === id) || {}).title) || id);
    // owner 2026-10-22: today is the viewer's own date (toISOString was UTC: wrong Today/Overdue before 07:00 in Vietnam)
    const _d = new Date(), today = `${_d.getFullYear()}-${String(_d.getMonth() + 1).padStart(2, '0')}-${String(_d.getDate()).padStart(2, '0')}`, items = [], defs = (ASG || {}).defaults || {};
    live.forEach(g => {
      const lane = laneOf(g), r = roleOf(g.test_id, lane), F = window.hfFlowSteps ? hfFlowSteps.build(g, TL[g.test_id]) : null;
      // owner 2026-10-22: a blocked step names what is missing, and a setup step opens the account checklist, not the test
      const s0 = (g.steps || [])[0] || {}, miss = (s0.missing || (g.checklist || {}).missing || []).filter(Boolean);
      const setup = String(g.test_id || '').startsWith('plan:') || (s0.action || {}).kind === 'open_accounts';
      items.push({role: r ? r.id : 'wait', title: `${g.handle || g.account}: ${F && F.now ? F.now.label : 'the 48 h read'}`, src: 'Test step', when: r ? 'now' : 'wait',
                  rank: r ? 1 : 4, sub: (STAGE[g.stage] || g.stage) + (g.planned ? ' · planned card' : ''), why: s0.why || '', missing: miss, todo: miss.length ? '' : (F && F.now && F.now.note) || s0.needs_owner || '',
                  btn: (F && F.action ? button(F.action) : setup && s0.action ? button(s0) : '') +
                       (setup ? '' : `<button type="button" class="td-open" onclick="hfViews.openTest('${esc(g.test_id)}')">Open test</button>`)});
    });
    // every other step (was: the Your call / Dot is on it / Waiting lanes), with its own buttons and reason
    steps.forEach(x => {
      const lane = x.lane || 'you', role = lane === 'wait' ? 'wait' : (x._test ? roleOf(x._test, lane === 'dot' ? 'dot' : 'you') || {} : {}).id || defs[lane] || defs.you || 'ceo';
      items.push({role, title: (x._who ? x._who + ': ' : '') + title2(x), src: lane === 'you' ? 'Decision' : lane === 'dot' ? 'Dot is on it' : 'Waiting',
                  when: lane === 'wait' ? 'wait' : 'now', rank: lane === 'wait' ? 4 : 1, sub: [x._stage, x._test].filter(Boolean).join(' · '),
                  whyHtml: x.why ? why(x.why) : '', btn: lane === 'you' ? button(x) : '', missing: x.missing || [],
                  todo: lane === 'dot' ? 'Dot is doing this' + (x.needs_owner ? '; you then ' + x.needs_owner : '') : lane === 'wait' ? '' : x.needs_owner ? 'You: ' + x.needs_owner : ''});
    });
    const seen = new Set();
    const wp = WP ? [].concat(WP.tasks || [], (WP.today || {}).tasks || [], (WP.today || {}).waiting || [], WP.waiting || [], WP.unscheduled || []) : [];
    wp.forEach(t => {
      if (!t || seen.has(t.id) || ['done', 'cancelled'].includes(t.status)) return; seen.add(t.id);
      if (!String(t.source_key || '').startsWith('manual:') && t.source_eligible === false) return;   // its condition cleared
      // owner 2026-10-22: no second "Test:" row when the test already has its own Test step row above
      if (String(t.source_key || '').startsWith('test:') && live.some(g => g.test_id === (t.links || {}).test_id)) return;
      const day = t.scheduled_date, over = t.is_overdue || (day && day < today), R = wpRoute(t);
      // owner 2026-10-21: automatic tasks clear by themselves, so they get no day to schedule and no Done
      items.push({role: WP_ROLE[t.owner] || t.owner, title: t.title, src: (R.auto ? 'Automatic' : 'Weekly task') + (t.status === 'waiting' ? ' · waiting' : t.status === 'blocked' ? ' · blocked' : ''),
                  when: over ? 'overdue' : R.auto && !day ? 'auto' : !day ? 'noday' : day === today ? 'today' : day, rank: over ? 0 : day === today ? 1 : day ? 2 : 3,
                  sub: t.owner_label && !WP_ROLE[t.owner] ? t.owner_label : '', why: t.details || '', note: R.note, missing: t.missing || [], todo: t.todo || '',
                  btn: R.go + (!day && !R.auto ? `<span class="td-day"><input type="date" min="${today}" aria-label="Day for ${esc(t.title)}" data-wp="${esc(t.id)}"><button type="button" class="td-open ghost" onclick="hfNextSteps.setDay(this)">Set day</button></span>` : '') +
                       (R.auto ? '' : `<button type="button" class="td-open ghost td-done" data-wp="${esc(t.id)}" onclick="hfNextSteps.wpDone(this)">Done</button>`)});
    });
    const filt = FILTER;
    const shown = items.filter(i => filt === 'all' || inRole(i.role, filt)).sort((x, y) => x.rank - y.rank || String(x.when).localeCompare(String(y.when)));
    const whenChip = w => w === 'overdue' ? '<span class="td-when over">Overdue</span>' : w === 'now' ? '<span class="td-when now">Now</span>'
      : w === 'today' ? '<span class="td-when today">Today</span>' : w === 'noday' ? '<span class="td-when noday">No day</span>'
      : w === 'wait' ? '<span class="td-when">Waiting</span>' : w === 'auto' ? '<span class="td-when auto">Automatic</span>'
      : `<span class="td-when">${esc(new Date(w + 'T12:00').toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric'}))}</span>`;
    const order = roles.map(r => r.id).concat(['wait']);
    const groups = order.map(id => [id, shown.filter(i => i.role === id)]).filter(([, xs]) => xs.length)
      .concat([['other', shown.filter(i => !order.includes(i.role))]]).filter(([, xs]) => xs.length);
    const row = i => `<li class="td-row${i.when === 'overdue' ? ' over' : ''}"><span class="ns2-role r-${esc(i.role)}">${esc(title(i.role))}</span>
        <span class="td-t"><b>${esc(i.title)}</b><small>${esc(i.src)}${i.sub ? ' · ' + esc(i.sub) : ''}</small>${i.note ? `<small class="td-auto">${esc(i.note)}</small>` : ''}${(i.missing || []).length ? `<small class="td-miss"><b>Missing:</b> ${i.missing.map(esc).join(' · ')}</small>` : ''}${i.todo ? `<small class="td-do"><b>Do:</b> ${esc(i.todo)}</small>` : ''}${
          i.whyHtml || (i.why ? `<details class="td-why"><summary>Why</summary><p>${esc(i.why)}</p></details>` : '')}</span>${whenChip(i.when)}
        <span class="td-acts">${i.btn || ''}<button type="button" class="td-open ghost td-dotask" data-msg="${esc(dotMsg(i))}" onclick="hfNextSteps.copyDot(this)">Copy for Dot</button></span></li>`;
    const LIMIT = 6;
    const group = ([id, xs]) => { const open = TD_OPEN.has(id), more = xs.length - LIMIT;
      return `<div class="td-group"><h5>${esc(id === 'other' ? 'Other' : title(id))} <em>${xs.length}</em>${
        xs.some(i => i.when === 'overdue') ? `<span class="td-when over">${xs.filter(i => i.when === 'overdue').length} overdue</span>` : ''}</h5>
        <ol class="td-list">${(open ? xs : xs.slice(0, LIMIT)).map(row).join('')}</ol>${
        more > 0 ? `<button type="button" class="ns2-more" onclick="hfNextSteps.tdMore('${esc(id)}')">${open ? 'Show fewer' : `Show all ${xs.length}`}</button>` : ''}</div>`; };
    const noDay = items.filter(i => i.when === 'noday').length, overdue = items.filter(i => i.when === 'overdue').length;
    return `<section class="ns2-lane ns2-todo" aria-label="What to do"><h4>What to do <em>${shown.length}</em>
        <small>Everything in one list: each test's move, every decision with its buttons, and the Weekly planner tasks${filt !== 'all' ? ' · filtered: ' + esc(title(filt)) : ''}</small></h4>
        ${overdue || noDay ? `<p class="td-sum">${overdue ? `<b class="over">${overdue} overdue</b>` : ''}${overdue && noDay ? ' · ' : ''}${noDay ? `<b>${noDay} with no day</b>: set a day here or in the Weekly planner (automatic tasks need no day)` : ''}</p>` : ''}
        ${!WP ? '<p class="ns2-empty">Loading the Weekly planner tasks…</p>' : ''}
        ${groups.length ? groups.map(group).join('') : '<p class="ns2-empty">Nothing to do for this filter.</p>'}</section>`;
  }
  async function setDay(btn) {
    const inp = btn.parentElement.querySelector('input'), id = inp.dataset.wp;
    if (!inp.value) { inp.focus(); return; }
    btn.disabled = true; btn.textContent = 'Saving…';
    try {
      const r = await fetch('/api/work-planning', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({action: 'update', task_id: id, patch: {scheduled_date: inp.value}, expected_revision: WP && WP.revision,
                              request_id: 'todo-' + id + '-' + Date.now(), reason: 'Day set from What to do'})});
      const d = await r.json().catch(() => ({}));
      if (!r.ok || d.error) throw new Error(d.error || 'Could not save');
      WP_AT = 0; await loadWP();
    } catch (e) { btn.disabled = false; btn.textContent = 'Set day'; btn.title = e.message; inp.setCustomValidity(e.message); inp.reportValidity(); }
  }
  function title2(x) { return title(x); }

  function render(box, d) {
    LAST = [box, d]; // keep the newest owners: a reassignment saved here is newer than this (cached) payload
    if (d.assignments && !d.assignments.error && (!ASG || (d.assignments.revision || 0) >= (ASG.revision || 0))) ASG = d.assignments;
    const E = d.engine || {};
    const steps = [];
    // Fix 1 (review 2026-10-20): a live test's current step is shown in its row below, so the lanes skip it.
    (d.tests || []).forEach(g => (g.steps || []).forEach((s, i) => { if (i === 0 && SUMMARY[g.stage]) return;
      steps.push({...s, _who: who(s, g), _stage: STAGE[g.stage] || g.stage, _test: g.test_id}); }));
    [['portfolio', ''], ['production', 'Production'], ['lanes', '']].forEach(([k, st]) => (d[k] || []).forEach(s => steps.push({...s, lane: s.lane || 'you', _who: who(s), _stage: st, _test: s.test_id})));
    steps.sort((a, b) => a.priority - b.priority);
    const accts = E.accounts || [];
        const head = E.mode ? `
      <div class="ns2-engine">
        ${modeTrack(E)}
      </div>` : '';
    const lanes = LANES.map(([k, l, sub]) => { const xs = steps.filter(s => (s.lane || 'you') === k);
      if (!xs.length && k !== 'you') return '';
      return `<section class="ns2-lane" aria-label="${l}"><h4>${l} <em>${xs.length}</em><small>${sub}</small></h4>
        ${xs.length ? `<ol class="ns2-list">${xs.slice(0, k === 'you' ? 12 : 8).map(card).join('')}</ol>` : '<p class="ns2-empty">Nothing else waiting on you.</p>'}</section>`; }).join('');
    const live = (d.tests || []).filter(g => SUMMARY[g.stage]);
    const laneOf = g => { const F = window.hfFlowSteps ? hfFlowSteps.build(g, TL[g.test_id]) : null; const w = F && F.now ? F.now.who : 'wait';
      return opsLane(g, w === 'you' ? 'you' : w === 'dot' ? 'dot' : w === 'make' ? 'post' : 'wait'); };
    const rank = {you: 0, ops: 1, dot: 2, post: 3, wait: 4};
    live.sort((a, b) => rank[laneOf(a)] - rank[laneOf(b)]);
    // owner 2026-10-20: filter by who owns the move (CEO / COO / Dot), takeovers included
    const ownerOf = g => (roleOf(g.test_id, laneOf(g)) || {}).id || 'wait';
    const roleList = ((ASG || {}).roles || []).filter(r => r.kind !== 'pair').map(r => [r.id, r.title]);
    const counts = {all: live.length, wait: 0}; roleList.forEach(([k]) => { counts[k] = 0; }); live.forEach(g => { const k = ownerOf(g); const r = ((ASG || {}).roles || []).find(x => x.id === k);
      (r && r.members ? r.members : [k]).forEach(m => { counts[m] = (counts[m] || 0) + 1; }); });
    const filt = FILTER in counts ? FILTER : 'all';
    const shown = live.filter(g => filt === 'all' || inRole(ownerOf(g), filt));
    const LIMIT = 6, more = Math.max(0, shown.length - LIMIT);
    const chips = [['all', 'All'], ...roleList, ['wait', 'Waiting']].map(([k, l]) =>
      `<button type="button" class="ns2-fc${filt === k ? ' on' : ''}" aria-pressed="${filt === k}" onclick="hfNextSteps.filter('${k}')">${l} <em>${counts[k]}</em></button>`).join('');
    const flows = live.length ? `<section class="ns2-lane" aria-label="Where each live test goes"><h4>Where each live test goes <em>${live.length}</em>
        <small>One row per test - open a row for its flowchart</small></h4>
        <div class="ns2-fcs" role="group" aria-label="Filter tests">${chips}</div>
        <ol class="ns2-trs${SHOW_ALL ? ' all' : ''}">${shown.map(flowCard).join('')}</ol>
        ${more ? `<button type="button" class="ns2-more" onclick="hfNextSteps.showAll()">${SHOW_ALL ? 'Show fewer' : `Show all ${shown.length} tests`}</button>` : ''}</section>` : '';
    loadWP();
    const todo = todoSection(live, laneOf, steps);
    const body = box.querySelector('.hf-empty,.hf-ns,.ns2');
    const html = `<div class="ns2">${head}${flows}${todo}${funnelLadder(steps, E)}${interrupts(steps)}${openDecisions()}</div>`;
    if (body) body.outerHTML = html; else box.insertAdjacentHTML('beforeend', html);
  }

  async function nextSteps(fresh) {
    const box = document.getElementById('hf-next-steps'); if (!box) return;
    let d;
    try {
      const [a, t] = await Promise.all([fetch('/api/next-steps' + (fresh ? '?fresh=1' : ''), {credentials: 'same-origin'}).then(r => r.json()),
        fetch('/api/test-timeline', {credentials: 'same-origin'}).then(r => r.json()).catch(() => ({}))]);
      d = a; TL = {}; (t.items || []).forEach(x => { if (x.test_id) TL[x.test_id] = x; });
    } catch (e) { d = {error: String(e)}; }
    if (d.error) { const b = box.querySelector('.hf-empty,.hf-ns,.ns2'); if (b) b.outerHTML = `<div class="hf-empty">Could not load the next steps (${esc(d.error)}).</div>`; return; }
    render(box, d);
  }

  async function saveTargets(form) {
    const msg = form.querySelector('.ns2-tg-msg'); msg.textContent = 'Saving…';
    try {
      const r = await fetch('/api/portfolio-modes', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({pool_target: form.pool_target.value, monthly_net: form.monthly_net.value})});
      const d = await r.json();
      if (!r.ok || d.error) { msg.textContent = d.error || 'Could not save'; return; }
      msg.textContent = 'Saved'; form.classList.remove('dirty'); setTimeout(() => { nextSteps(true); if (window.hfLiveMap) hfLiveMap.reload(); }, 900);
    } catch (e) { msg.textContent = 'Could not save: ' + e; }
  }
  const rerender = () => { if (LAST) render(LAST[0], LAST[1]); };
  /* Failed qualification (owner 2026-10-20): one popup, three choices; the account decision stays the owner's. */
  function failedQual(testId, pid, handle) {
    document.getElementById('ns2-fq')?.remove();
    document.body.insertAdjacentHTML('beforeend', `<div class="ns2-fq-back" id="ns2-fq" role="dialog" aria-modal="true" aria-labelledby="ns2-fq-t">
      <div class="ns2-fq"><h3 id="ns2-fq-t">${esc(handle)}: qualification failed</h3>
        <p>Its qualification Test (${esc(testId)}) ended as Failed. Pick what happens to the account.</p>
        <div class="ns2-fq-opts">
          <button type="button" data-a="retest"><b>Retest once (V2)</b><span>Same stories and design; change only Outfit / Background / Presentation. Its own 48 h read.</span></button>
          <button type="button" data-a="replace" class="danger"><b>Replace the account</b><span>Archive it (history kept). A Ready account gets its Qualification card automatically.</span></button>
          <button type="button" data-a="keep"><b>Keep it for now</b><span>Nothing changes; the step stays here.</span></button>
        </div><p class="ns2-fq-msg" role="status"></p>
        <button type="button" class="ns2-tc-btn ns2-fq-close">Close</button></div></div>`);
    const box = document.getElementById('ns2-fq'), msg = box.querySelector('.ns2-fq-msg');
    const close = () => box.remove();
    box.addEventListener('click', e => { if (e.target === box) close(); });
    box.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
    box.querySelector('.ns2-fq-close').addEventListener('click', close);
    box.querySelectorAll('[data-a]').forEach(b => b.addEventListener('click', async () => {
      const a = b.dataset.a; if (a === 'keep') return close();
      if (a === 'replace' && b.dataset.sure !== '1') { b.dataset.sure = '1'; b.querySelector('b').textContent = 'Click again to archive ' + handle; return; }
      msg.textContent = 'Working…'; box.querySelectorAll('[data-a]').forEach(x => x.disabled = true);
      try {
        const r = a === 'retest'
          ? await fetch('/api/campaign', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({action: 'new_version', id: testId, owner_approved: true, patch: {}})})
          : await fetch('/api/accounts', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({action: 'archive', profile_id: pid, archived: true})});
        const d = await r.json().catch(() => ({}));
        if (!r.ok || d.error) { msg.textContent = (d.error || 'Could not do that') + ''; box.querySelectorAll('[data-a]').forEach(x => x.disabled = false); return; }
        msg.textContent = a === 'retest' ? 'V2 created.' : 'Archived.'; setTimeout(() => { close(); nextSteps(true); if (window.hfLiveMap) hfLiveMap.reload(); }, 700);
      } catch (e) { msg.textContent = 'Could not do that: ' + e; box.querySelectorAll('[data-a]').forEach(x => x.disabled = false); }
    }));
    box.querySelector('[data-a]').focus();
  }
  function editGoals(mode) {
    EDIT_MODE = mode;
    const G = ((LAST && LAST[1].engine) || {}).mode_goals || {};
    DRAFT = mode ? (((G.layout || {})[mode]) || TPL(G, mode).map(t => ({t: t.key, target: null}))).map(k => ({...k})) : null;
    rerender();
    if (mode) { const ed = document.querySelector('.ns2-ge'); if (ed) ed.querySelector('button.ns2-fc.on, select, button')?.focus(); }
  }
  function draft(i, field, v) {
    const G = ((LAST && LAST[1].engine) || {}).mode_goals || {};
    if (field === 'add') { const first = (G.metrics || []).find(m => (m.modes || []).includes(EDIT_MODE));
      DRAFT.push({metric: first ? first.id : 'ecs_made', target: 1, period: 'week'}); return rerender(); }
    if (field === 'back') { const order = TPL(G, EDIT_MODE).map(t => t.key); const at = order.indexOf(v);
      let pos = DRAFT.findIndex(r => r.t && order.indexOf(r.t) > at); if (pos < 0) pos = DRAFT.filter(r => r.t).length;
      DRAFT.splice(pos, 0, {t: v, target: null}); return rerender(); }
    if (field === 'remove') { DRAFT.splice(i, 1); return rerender(); }
    DRAFT[i][field] = v;
    if (field === 'metric') rerender();
  }
  async function postGoals(btn, body) {
    const msg = btn.parentElement.querySelector('.ns2-tg-msg');
    msg.textContent = 'Saving…'; btn.disabled = true;
    try {
      const r = await fetch('/api/portfolio-modes', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body)});
      const d = await r.json();
      if (!r.ok || d.error) { msg.textContent = d.error || 'Could not save'; btn.disabled = false; return; }
      msg.textContent = 'Saved'; EDIT_MODE = null; DRAFT = null; setTimeout(() => nextSteps(true), 400);
    } catch (e) { msg.textContent = 'Could not save: ' + e; btn.disabled = false; }
  }
  function saveGoals(btn) {
    const msg = btn.parentElement.querySelector('.ns2-tg-msg');
    const bad = DRAFT.find(k => !k.t && (k.target === '' || isNaN(Number(k.target)) || Number(k.target) < 0))
      || DRAFT.find(k => k.t && k.target !== null && k.target !== '' && (isNaN(Number(k.target)) || Number(k.target) < 0));
    if (bad) { msg.textContent = 'Targets must be 0 or more (leave a template target empty to use the system one).'; return; }
    return postGoals(btn, {mode: EDIT_MODE, goals: DRAFT.map(k => k.t
      ? {t: k.t, target: k.target === null || k.target === '' ? null : Number(k.target)}
      : {id: k.id, metric: k.metric, target: Number(k.target), period: k.period || 'week'})});
  }
  function resetGoals(btn) {
    if (btn.dataset.sure !== '1') { btn.dataset.sure = '1'; btn.textContent = 'Click again: drop your own goals'; return; }
    return postGoals(btn, {mode: EDIT_MODE, reset: true});
  }
  const planner = () => { const el = document.getElementById('hf-weekly-planner'); if (el) el.scrollIntoView({behavior: 'smooth', block: 'start'}); };
  const tdMore = id => { TD_OPEN.has(id) ? TD_OPEN.delete(id) : TD_OPEN.add(id); rerender(); };
  window.hfNextSteps = {owner, planner, setDay, wpDone, tdMore, copyDot, saveTargets, reload: () => nextSteps(true), editGoals, draft, saveGoals, resetGoals, failedQual,
    group: id => ((LAST && LAST[1] && LAST[1].tests) || []).find(g => g.test_id === id) || null,  // owner 2026-10-21: timeline flowchart
    filter: k => { FILTER = k; rerender(); },
    showAll: () => { SHOW_ALL = !SHOW_ALL; rerender(); },
    toggled: el => { if (el.open) OPEN_ROWS.add(el.dataset.t); else OPEN_ROWS.delete(el.dataset.t); }};

  (function hook(n) {
    if (window.hfViews && typeof window.hfViews.nextSteps === 'function') {
      window.hfViews.nextSteps = nextSteps;
      if (document.getElementById('hf-next-steps')) nextSteps();
      return;
    }
    if (n < 80) setTimeout(() => hook(n + 1), 150);
  })(0);
})();
