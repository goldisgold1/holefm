/* Test timeline (owner 2026-10-20): Notion-style timeline of the Tests - what runs this week and what is coming.
   Live bars come from the real Test clocks (prep -> posting -> 48 h read -> decision). Plans are pencil only: dragging or
   editing a plan never creates a Test, schedules a Reel or changes a clock. Data: GET/POST /api/test-timeline.
   v233 (Vincent 2026-10-29 08:17 ICT "the production timeline need it own timeline sort of like test timeline"): one
   timeline component, mounted per kind: 'tests' (above) and 'production' (GET /api/production-timeline, one row per
   Production run, prep -> posting -> 72 h read, read only except the owner's inline answer). Every load has a 15 s timeout
   and a visible error + Retry (auto-retry with backoff); the last good data stays on screen with a stale banner. */
(() => {
  'use strict';
  const API = '/api/test-timeline', DAY = 86400000, TIMEOUT = 15000, STALE = 5 * 60000, BACKOFF = [5000, 15000, 45000, 120000];
  const ZOOM = {day: 230, week: 112, month: 36};   // vstyle: day = zoomed in (Vincent 2026-11-03 "things are hard to see")
  const STATUS = {planned: 'Planned', posting: 'Posting', reading: 'Reading (48 h)', decision_due: 'Decision due',
                  passed: 'Passed', failed: 'Stopped'};
  const GLYPH = {account_qualification: 'Q', stage_a: 'A', usr_repair: 'U', pvr_repair: 'P', production: 'P',
                 stage_b: 'B', c1: 'C1', c2: 'C2', funnel_path: 'F', other: '•'};
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const rid = () => (crypto.randomUUID ? crypto.randomUUID() : 'tl-' + Date.now() + '-' + Math.random().toString(16).slice(2));
  const store = {get(k, d) { try { return localStorage.getItem('hf-tl-' + k) || d; } catch (e) { return d; } },
                 set(k, v) { try { localStorage.setItem('hf-tl-' + k, v); } catch (e) {} }};
  const ms = v => v ? new Date(v).getTime() : null;
  const dayStart = t => { const d = new Date(t); d.setHours(0, 0, 0, 0); return d.getTime(); };
  const iso = t => { const d = new Date(t); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  const fmt = v => v ? new Date(v).toLocaleString('en-US', {weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'}) : '—';
  const fmtDay = v => v ? new Date(v).toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric'}) : '—';
  const sessions = new Set();
  const PH = {prep: 'prep', posting: 'posting', read: 'the 48 h read'};
  // v233: what differs per kind; everything else (axis, rows, zoom, scroller, keys, drawer) is the same component
  const KINDS = {
    tests: {api: API, title: 'Test timeline', sub: 'What runs each week and what is coming. Real clocks: prep → posting → 48 h read → decision.',
            legend: '<span><i class="lg prep"></i>Prep</span><span><i class="lg post"></i>Posting</span><span><i class="lg read"></i>48 h read</span><span><i class="lg dec"></i>Decision</span>',
            groups: [['none', 'No grouping'], ['account', 'By account'], ['stage', 'By stage'], ['status', 'By status']], status: STATUS,
            edit: true, rowH: 44, empty: 'No Tests yet. Plan one with “+ Plan a test”.'},
    production: {api: '/api/production-timeline', title: 'Production timeline', sub: 'What each Production run is making and posting. Real clocks: prep → posting → 72 h read.',
            legend: '<span><i class="lg prep"></i>Prep</span><span><i class="lg post"></i>Posting</span><span><i class="lg read"></i>72 h read</span><span><i class="lg est"></i>est. (no record yet)</span>',
            groups: [['none', 'No grouping'], ['account', 'By account'], ['cluster', 'By cluster'], ['status', 'By status']],
            status: {planned: 'Planned', releasing: 'Releasing', making: 'Making', posting: 'Posting', reading: 'Reading (72 h)', done: 'Done', blocked: 'Blocked'},
            edit: false, rowH: 62, empty: 'No Production run planned yet.', poll: 30000}};
  const KEY = {prep: 'prep_days', posting: 'post_days', read: 'read_hours'};
  const LIM = {prep_days: [0, 21], post_days: [0, 21], read_hours: [24, 336]};
  const durText = du => `Prep ${du.prep_days} d · posting ${du.post_days} d · read ${du.read_hours} h`;
  let accountsCache = null;

  // v233: never an endless wait. A request that does not answer in 15 s is aborted and shown as an error with Retry.
  async function getJSON(url, opts) {
    const ctl = window.AbortController ? new AbortController() : null;
    const ms_ = (opts && opts.timeout) || TIMEOUT;
    const timer = ctl ? setTimeout(() => ctl.abort(), ms_) : null;
    try {
      const o = Object.assign({credentials: 'same-origin', headers: {'Content-Type': 'application/json'}}, opts || {});
      delete o.timeout; if (ctl) o.signal = ctl.signal;
      let r;
      try { r = await fetch(url, o); }
      catch (e) { throw new Error(e && e.name === 'AbortError' ? `no answer in ${Math.round(ms_ / 1000)} s` : 'network error'); }
      if (r.redirected && !/\/api\//.test(r.url)) throw new Error('signed out (reload the page to sign in)');
      const d = await r.json().catch(() => ({error: r.ok ? 'Bad response' : 'HTTP ' + r.status}));
      if (!r.ok) throw Object.assign(new Error(d.error || ('HTTP ' + r.status)), {code: d.code});
      return d;
    } finally { if (timer) clearTimeout(timer); }
  }
  async function accounts() {
    if (accountsCache) return accountsCache;
    try {
      const d = await getJSON('/api/accounts');
      accountsCache = (d.accounts || []).filter(a => !a.archived).map(a => ({id: a.id, label: (String(a.label || a.id).match(/@[\w.]+/) || [a.label || a.id])[0]}));
    } catch (e) { accountsCache = []; }
    return accountsCache;
  }

  function mount(host, opts) {
    opts = opts || {};
    const key = opts.key || 'main', kind = KINDS[opts.kind] ? opts.kind : 'tests', K = KINDS[kind];
    for (const x of sessions) if (x.host === host) return x;      // v233: one session per host, never two loaders
    const s = {host, key, kind, K, zoom: store.get(key + '-zoom', opts.zoom || 'month'), group: store.get(key + '-group', 'none'),
               data: null, origin: 0, days: 0, sel: null, compact: !!opts.compact, busy: false, fails: 0, lastGood: 0, err: null};
    if (!K.groups.some(g => g[0] === s.group)) s.group = 'none';
    sessions.add(s);
    host.classList.add('tl-card', 'tl-' + kind);
    host.dataset.tlKind = kind;
    host.innerHTML = `
      <div class="tl-top">
        <div class="tl-title"><h3>${esc(opts.title || K.title)}</h3><p>${esc(opts.subtitle || K.sub)}</p></div>
        <div class="tl-week" data-week aria-live="polite"></div>
      </div>
      <div class="tl-bar" role="toolbar" aria-label="${esc((opts.title || K.title) + ' controls')}">
        <div class="tl-legend" aria-hidden="true">${K.legend}</div>
        <span class="tl-spacer"></span>
        <button type="button" class="tl-btn ghost" data-nodate hidden></button>
        <label class="tl-sel"><span class="sr">Group</span><select data-group aria-label="Group rows">
          ${K.groups.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}</select></label>
        <div class="tl-seg" role="group" aria-label="Zoom"><button type="button" data-zoom="day" title="Zoom in: wider days, full bar text">Zoom in</button><button type="button" data-zoom="week">Week</button><button type="button" data-zoom="month">Month</button></div>
        <div class="tl-nav"><button type="button" class="tl-icon" data-step="-1" aria-label="Earlier">‹</button><button type="button" class="tl-btn ghost" data-today>Today</button><button type="button" class="tl-icon" data-step="1" aria-label="Later">›</button></div>
        ${K.edit ? `<button type="button" class="tl-btn" data-prep title="Make the Reels today, post them later (no account or Test needed)">+ Prepare a batch</button>
        <button type="button" class="tl-btn primary" data-new>+ Plan a test</button>` : ''}
      </div>
      <div class="tl-stale" data-stale hidden role="status"></div>
      <div class="tl-scroller" data-scroller tabindex="0" aria-label="${esc((opts.title || K.title) + ', scroll sideways for other weeks')}" aria-busy="true">${skeleton()}</div>
      <aside class="tl-drawer" data-drawer hidden></aside>`;
    const $ = sel => host.querySelector(sel);
    $('[data-group]').value = s.group;
    host.addEventListener('click', e => onClick(s, e));
    host.addEventListener('submit', e => { const f = e.target.closest('form[data-answer]'); if (f) { e.preventDefault(); sendAnswer(s, f); } });
    $('[data-group]').addEventListener('change', e => { s.group = e.target.value; store.set(key + '-group', s.group); render(s, true); });
    $('[data-scroller]').addEventListener('keydown', e => {
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); $('[data-scroller]').scrollBy({left: (e.key === 'ArrowRight' ? 1 : -1) * ZOOM[s.zoom] * (s.zoom === 'month' ? 7 : 1), behavior: 'smooth'}); }
    });
    s.$ = $;
    if (window.ResizeObserver) new ResizeObserver(() => { const sc = $('[data-scroller]');
      if (s.owesToday && sc.clientWidth) { s.owesToday = false; sc.scrollLeft = s.todayLeft || 0; } }).observe($('[data-scroller]'));
    load(s, true);
    return s;
  }
  function unmount(host) { for (const s of sessions) if (s.host === host) { clearTimeout(s.retryT); sessions.delete(s); } }
  function skeleton() { return '<div class="tl-skel" aria-label="Loading the timeline"><i></i><i></i><i></i></div>'; }

  // v233: a load either renders data or shows why it could not, with Retry; the last good data is never blanked
  async function load(s, scrollToday) {
    if (s.loading) return s.loading;
    clearTimeout(s.retryT);
    s.loading = (async () => {
      try {
        const d = await getJSON(s.K.api);
        s.data = d; s.lastGood = Date.now(); s.fails = 0; s.err = null;
        try { render(s, scrollToday); }
        catch (e) { s.err = 'could not draw it: ' + (e && e.message || e); showError(s); }
      } catch (e) {
        s.fails++; s.err = String(e && e.message || e);
        showError(s);
        const wait = BACKOFF[Math.min(s.fails - 1, BACKOFF.length - 1)];
        s.retryT = setTimeout(() => { if (s.host.isConnected && !document.hidden) load(s, !s.data); }, wait);
      } finally { s.loading = null; s.$('[data-scroller]').setAttribute('aria-busy', 'false'); staleBanner(s); }
    })();
    return s.loading;
  }
  function showError(s) {
    if (s.data && s.$('[data-scroller] .tl-canvas')) { staleBanner(s); return; }      // keep the last good rows
    s.$('[data-scroller]').innerHTML = `<div class="tl-error" role="alert"><b>Could not load the timeline</b><span>(${esc(s.err)})</span>
      <button type="button" class="tl-btn" data-retry>Retry</button><small>Trying again by itself.</small></div>`;
  }
  function staleBanner(s) {
    const b = s.$('[data-stale]'); if (!b) return;
    const built = s.data && s.data.built_at ? Date.parse(s.data.built_at) : null;
    const old = s.lastGood && Date.now() - s.lastGood > STALE, srcOld = built && Date.now() - built > STALE;
    const show = s.data && (s.err || old || srcOld);
    b.hidden = !show;
    if (!show) { b.innerHTML = ''; return; }
    const at = new Date(srcOld ? built : s.lastGood).toLocaleTimeString('en-US', {hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Bangkok'}) + ' ICT';
    b.innerHTML = `<span>${s.err ? `Could not refresh (${esc(s.err)}).` : 'This may be out of date.'} Showing data from ${esc(at)}.</span><button type="button" class="tl-btn ghost" data-retry>Retry</button>`;
  }

  function groupOf(s, it) {
    if (s.group === 'account') return it.account || 'No account';
    if (s.group === 'stage') return it.stage_label || 'Other';
    if (s.group === 'cluster') return it.cluster || it.cluster_id || 'No cluster';
    if (s.group === 'status') return s.K.status[it.status] || it.status;
    return '';
  }

  function render(s, scrollToday) {
    const d = s.data; if (!d) return;
    const prod = s.kind === 'production';
    const px = ZOOM[s.zoom], now = Date.now(), today = dayStart(now);
    s.$('[data-zoom="day"]').setAttribute('aria-pressed', s.zoom === 'day');
    s.$('[data-zoom="week"]').setAttribute('aria-pressed', s.zoom === 'week');
    s.$('[data-zoom="month"]').setAttribute('aria-pressed', s.zoom === 'month');
    // Today (compact): only what is live, recent (last 7 days) or coming; the Tests page shows the full history
    const items = (d.items || []).filter(i => !s.compact || (ms(i.end) || ms(i.start)) >= now - 7 * DAY);
    let lo = today - 42 * DAY, hi = today + 120 * DAY;
    items.forEach(i => { lo = Math.min(lo, ms(i.start)); hi = Math.max(hi, ms(i.end) || ms(i.start)); });
    lo = dayStart(lo - 7 * DAY); const wd = (new Date(lo).getDay() + 6) % 7; lo -= wd * DAY;  // start on a Monday
    hi = dayStart(hi + 21 * DAY);
    s.origin = lo; s.days = Math.round((hi - lo) / DAY); s.px = px;
    const W = s.days * px;
    const x = t => (t - lo) / DAY * px;
    // header: months + days
    let months = '', days = '';
    for (let i = 0; i < s.days; i++) {
      const t = lo + i * DAY, dt = new Date(t), dow = dt.getDay();
      if (dt.getDate() === 1 || i === 0) {
        const len = Math.min(new Date(dt.getFullYear(), dt.getMonth() + 1, 1).getTime() - t, (s.days - i) * DAY) / DAY;
        months += `<div class="tl-month" style="left:${i * px}px;width:${Math.round(len) * px}px"><span>${dt.toLocaleDateString('en-US', {month: 'long', year: 'numeric'})}</span></div>`;
      }
      const isT = t === today;
      days += `<div class="tl-day${dow === 0 || dow === 6 ? ' we' : ''}${isT ? ' now' : ''}${dow === 1 ? ' mon' : ''}" style="left:${i * px}px;width:${px}px">${
        s.zoom !== 'month' ? `<span class="dw">${dt.toLocaleDateString('en-US', {weekday: 'short'})}</span>` : ''}<b>${dt.getDate()}</b></div>`;
    }
    // rows
    const groups = new Map();
    // live and upcoming first (by start), finished ones after (most recent first) - the week's work stays on top
    const done = i => (i.status === 'failed' || i.status === 'passed' || i.status === 'done') && (ms(i.end) || ms(i.start)) < now;
    items.slice().sort((a, b) => (done(a) - done(b)) || (done(a) ? (ms(b.end) - ms(a.end)) : (ms(a.start) - ms(b.start)))).forEach(it => { const g = groupOf(s, it); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(it); });
    const RH = s.compact ? 40 : s.K.rowH;
    let y = 0, rows = '', labels = '';
    for (const [g, list] of groups) {
      if (g) { labels += `<div class="tl-group" style="top:${y}px"><span>${esc(g)}<em>${list.length}</em></span></div>`; y += 34; }
      for (const it of list) { rows += bar(s, it, x, y + 6, RH - 10, now); y += RH; }
    }
    if (!items.length) labels += `<div class="tl-group" style="top:0"><span>${esc(s.K.empty)}</span></div>`, y = 60;
    const H = Math.max(y + 24, s.compact ? 160 : 240);
    const nowX = x(now);
    const sc = s.$('[data-scroller]');
    const keep = sc.querySelector('.tl-canvas') ? sc.scrollLeft / (sc._px || px) : null;
    sc.style.setProperty('--px', px + 'px');
    sc.innerHTML = `<div class="tl-canvas" style="width:${W}px">
        <div class="tl-head"><div class="tl-months">${months}</div><div class="tl-days">${days}</div></div>
        <div class="tl-body" style="height:${H}px;background-size:${7 * px}px 100%">
          <div class="tl-todaycol" style="left:${x(today)}px;width:${px}px"></div>
          ${labels}${rows}
          <div class="tl-now" style="left:${nowX}px"><i></i></div>
        </div></div>`;
    sc._px = px;
    s.todayLeft = Math.max(0, nowX - (s.zoom === 'day' ? px * .35 : s.zoom === 'week' ? px * 1.5 : px * 7));
    if (scrollToday || keep == null) sc.scrollLeft = s.todayLeft;
    else sc.scrollLeft = keep * px;
    // v233: set while the card is hidden (width 0) the browser drops it; the ResizeObserver in mount() applies it later
    s.owesToday = (scrollToday || keep == null) && !sc.clientWidth;
    // week strip + no date
    const wk = d.week || {}, byId = Object.fromEntries(items.map(i => [i.id, i]));
    if (prod) {   // v230 line kept: "Next production: <cluster> - <account> - posts <day> (est.)"
      const nx = d.next;
      s.$('[data-week]').innerHTML = nx ? `<span class="tl-next">Next production: <b>${esc(nx.name)}</b> · ${esc(nx.account || '')} · posts ${esc(nx.post_day || 'schedule unknown')}${nx.post_est ? ' (est.)' : ''}</span>`
        : items.length ? '<span class="tl-next">No production can start: every run is blocked.</span>' : '';
    } else {
    const chip = (k, label, cls) => { const n = (wk[k] || []).length; return `<button type="button" class="tl-chip ${cls}${n ? '' : ' zero'}" data-chip="${k}" title="${esc((wk[k] || []).map(id => byId[id]?.title || id).join(', '))}"><b>${n}</b>${label}</button>`; };
    s.$('[data-week]').innerHTML = `<span class="tl-wk">This week · ${fmtDay(wk.from + 'T12:00')} – ${fmtDay(wk.to + 'T12:00')}</span>` +
      chip('running', 'running', 'run') + chip('posting', 'posting', 'post') + chip('decisions', 'decisions due', 'dec') + chip('starting', 'starting', 'start') + chip('upcoming', 'upcoming', 'up');
    }
    const nd = s.$('[data-nodate]'); const n = (d.no_date || []).length; nd.hidden = !n; nd.textContent = `${prod ? 'Schedule unknown' : 'No date'} (${n})`;
    if (s.K.edit) bindDrag(s); else bindKeys(s);
    staleBanner(s);
    if (s.sel) { const it = byId[s.sel] || (d.no_date || []).find(i => i.id === s.sel); if (it) (prod ? prodDrawer : drawer)(s, it); else closeDrawer(s); }
  }

  function bar(s, it, x, top, h, now) {
    const a = ms(it.start), b = Math.max(ms(it.end) || a, a + DAY * 0.5), L = x(a), W = Math.max(x(b) - L, 26);
    const segs = (it.segments || []).filter(g => g.start && g.end).map(g => {
      const l = (x(ms(g.start)) - L) / W * 100, w = Math.max((x(ms(g.end)) - x(ms(g.start))) / W * 100, 0);
      return `<i class="sg ${g.kind}${g.est ? ' est' : ''}" style="left:${l}%;width:${w}%"></i>`;
    }).join('');
    const dec = it.decide_at && it.status !== 'failed' ? `<i class="dm${ms(it.decide_at) < now && it.status === 'decision_due' ? ' late' : ''}" style="left:${x(ms(it.decide_at)) - L}px" title="Decide ${esc(fmt(it.decide_at))}"></i>` : '';
    const ST = s.K.status;
    const movable = s.K.edit && (it.source === 'plan' || (it.projected && it.status === 'planned'));
    const edges = s.K.edit && it.resizable && it.durations ? (it.segments || []).filter(g => g.start && g.end).map(g =>
      `<span class="eh e-${g.kind}" data-edge="${g.kind}" style="left:${(x(ms(g.end)) - L) / W * 100}%" title="Drag to change ${PH[g.kind]}"></span>`).join('') : '';
    const prog = it.total ? `<span class="pg">${it.published || 0}/${it.total}${s.kind === 'production' ? ' posted' : ''}</span>` : '';
    const head = `<div class="tl-item st-${esc(it.status)}${it.projected ? ' proj' : ''}${it.source === 'plan' ? ' plan' : ''}${s.sel === it.id ? ' sel' : ''}${movable ? ' mv' : ''}"
      data-id="${esc(it.id)}" role="button" tabindex="0"`;
    if (s.kind === 'production' && it.source === 'batch') {   // v247: a Mon / Thu Production batch, planned like a Test
      const b = it.batch || {};
      const flags = (b.flags || []).length ? `<span class="why">${esc(b.flags[0])}</span> · ` : '';
      const why = it.status === 'blocked' && it.reason ? `<span class="why">Blocked: ${esc(it.reason)}</span> · ` : flags;
      const facts = `Release ${esc(b.release_ict || it.prepare_day || '')} · ${esc(b.window || '')} · ${esc(b.counts_text || '')}${it.pace ? ' · ' + esc(it.pace) : ''}`;
      const aria = `${it.title || 'Batch'}, ${ST[it.status] || it.status}, ${it.progress || ''}, release ${b.release_ict || ''}, ${b.counts_text || ''}${it.pace ? ', ' + it.pace : ''}${it.reason ? ', blocked: ' + it.reason : ''}`;
      return `${head} aria-label="${esc(aria)}" style="left:${L}px;width:${W}px;top:${top}px;height:${h}px">${segs}
        <span class="lb lb2"><span class="r1"><span class="gl g-production">B</span><span class="tt">${esc(it.title || 'Batch')}</span><span class="sub">${esc(it.account || '')}</span><span class="pg">${esc(it.progress || '')}</span><span class="pill">${esc(ST[it.status] || it.status)}</span>${b.current ? '<span class="pill nx">now</span>' : ''}</span>
        <span class="r2">${why}${facts}</span></span></div>`;
    }
    if (s.kind === 'production') {   // v233: row label = full cluster name + account; facts + the blocked reason on the row
      const est = b => b ? ' <em class="est">est.</em>' : '';
      const pend = (it.segments || []).find(g => g.kind === 'posting');
      const facts = it.schedule_unknown ? 'schedule unknown'
        : `Prep ${esc(it.prepare_day || '—')} · Post ${esc(it.post_day || '—')}${pend ? ' → ' + esc(fmtDay(pend.end)) : ''}${est(it.post_est)} · Read ${esc(it.read_day || '—')}${est(it.read_est)}${it.pace ? ' · ' + esc(it.pace) : ''}`;
      const why = it.status === 'blocked' && it.reason ? `<span class="why">Blocked: ${esc(it.reason)}</span>` : (it.note ? `<span class="note">${esc(it.note)}</span>` : '');
      const aria = `${it.cluster || ''}, ${it.account || ''}, ${ST[it.status] || it.status}, ${it.progress || ''}, prep ${it.prepare_day || 'unknown'}, posting ${it.post_day || 'unknown'}${it.post_est ? ' estimated' : ''}, read ${it.read_day || 'unknown'}${it.read_est ? ' estimated' : ''}${it.reason ? ', blocked: ' + it.reason : ''}`;
      const nq = (it.questions || []).length;
      const q = nq ? `<span class="qn" title="${nq} open question${nq === 1 ? '' : 's'} for you">${nq} ?</span>` : '';
      return `${head} aria-label="${esc(aria)}" style="left:${L}px;width:${W}px;top:${top}px;height:${h}px">${segs}
        <span class="lb lb2"><span class="r1"><span class="gl g-production">P</span><span class="tt">${esc(it.cluster || it.cluster_id || '')}</span><span class="sub">${esc(it.account || '')}</span>${prog}<span class="pill">${esc(ST[it.status] || it.status)}</span>${it.next ? '<span class="pill nx">next</span>' : ''}${q}</span>
        <span class="r2">${why ? why + ' · ' : ''}${facts}</span></span></div>`;
    }
    return `${head} aria-label="${esc(it.title + ', ' + (ST[it.status] || it.status) + ', ' + fmtDay(it.start) + ' to ' + fmtDay(it.end))}"
      style="left:${L}px;width:${W}px;top:${top}px;height:${h}px">${segs}${dec}
      <span class="lb"><span class="gl g-${esc(it.stage)}">${esc(GLYPH[it.stage] || '•')}</span><span class="tt">${esc(it.title)}</span><span class="sub">${esc(it.subtitle || '')}</span>${prog}<span class="pill">${esc(ST[it.status] || it.status)}</span></span>
      ${edges}</div>`;
  }

  function onClick(s, e) {
    const t = e.target.closest('button,[data-id],[data-chip]'); if (!t || !s.host.contains(t)) return;
    if (t.hasAttribute('data-retry')) { s.fails = 0; if (!s.data) s.$('[data-scroller]').innerHTML = skeleton(); load(s, !s.data); return; }
    if (t.dataset.opt != null) { const f = t.closest('form'), ta = f && f.querySelector('textarea'); if (ta) { ta.value = t.dataset.opt; ta.focus(); } return; }
    if (t.dataset.zoom) { s.zoom = t.dataset.zoom; store.set(s.key + '-zoom', s.zoom); render(s, true); return; }
    if (t.hasAttribute('data-today')) { render(s, true); return; }
    if (t.dataset.step) { const sc = s.$('[data-scroller]'); sc.scrollBy({left: Number(t.dataset.step) * s.px * (s.zoom === 'day' ? 3 : s.zoom === 'week' ? 7 : 28), behavior: 'smooth'}); return; }
    if (t.hasAttribute('data-new')) { s.sel = null; formDrawer(s, null); return; }
    if (t.hasAttribute('data-prep')) { s.sel = null; prepDrawer(s, null); return; }
    if (t.hasAttribute('data-nodate')) { listDrawer(s, 'No date', s.data.no_date || []); return; }
    if (t.dataset.chip) { const ids = (s.data.week || {})[t.dataset.chip] || []; listDrawer(s, t.textContent.replace(/^\d+/, ''), (s.data.items || []).filter(i => ids.includes(i.id))); return; }
    if (t.dataset.close != null) { closeDrawer(s); return; }
    if (t.dataset.id && !s._dragged) { const it = find(s, t.dataset.id); if (it) { s.sel = it.id; mark(s); (s.kind === 'production' ? prodDrawer : drawer)(s, it); } }
  }
  function find(s, id) { return ((s.data || {}).items || []).concat((s.data || {}).no_date || []).find(i => i.id === id); }
  function mark(s) { s.host.querySelectorAll('.tl-item').forEach(n => n.classList.toggle('sel', n.dataset.id === s.sel)); }
  function closeDrawer(s) { s.sel = null; mark(s); const d = s.$('[data-drawer]'); d.hidden = true; d.innerHTML = ''; delete d.dataset.for; }

  /* v233: a Production run's drawer (same drawer chrome): run facts, jobs, dates, why, and the owner's open questions with
     the v230 inline answer box (POST /api/ops/answer; it goes to the asking agent and closes only by the owner's answer) */
  function prodDrawer(s, it) {
    const d = s.$('[data-drawer]'), ST = s.K.status;
    if (d.contains(document.activeElement) && document.activeElement.tagName === 'TEXTAREA' && d.dataset.for === it.id) return;  // never redraw under typing
    d.dataset.for = it.id;
    const row = (k, v) => v == null || v === '' ? '' : `<div class="kv"><span>${k}</span><b>${v}</b></div>`;
    if (it.source === 'batch') {   // v247: batch drawer: release, window, per-cluster counts, cap split, flags
      const b = it.batch || {};
      const cl = (b.clusters || []).map(c => `<li><span>${esc(c.cluster_id)} · ${esc(c.account || '')}</span><b>${c.held ? 'held: ' + esc(c.held) : `${c.made || 0} of ${c.make != null ? c.make : c.target} made`}${c.fill_in ? ` (incl. ${c.fill_in} for ${esc(c.fill_for || '')})` : ''}${c.short ? ` · ${c.short} short of fresh sources` : ''}</b></li>`).join('');
      d.innerHTML = `<div class="dh"><span class="gl g-production">B</span><div><h4>${esc(it.title || 'Batch')}</h4><p>${esc(b.window || '')}</p></div><button type="button" class="tl-icon" data-close aria-label="Close">×</button></div>
        <div class="pillrow"><span class="pill st-${esc(it.status)}">${esc(ST[it.status] || it.status)}</span>${b.current ? '<span class="pill ghost">Current batch</span>' : ''}${it.projected ? '<span class="pill ghost">Planned</span>' : ''}</div>
        ${it.status === 'blocked' && it.reason ? `<p class="notes why">Blocked: ${esc(it.reason)}</p>` : ''}
        ${row('Release', esc(b.release_ict || ''))}${row('Window', esc(b.window || ''))}${row('Reels', esc(b.counts_text || ''))}
        ${row('Progress', esc(b.progress || ''))}${row('Cap split', esc(b.split_text || '—'))}
        ${cl ? `<ul class="segs">${cl}</ul>` : ''}
        ${(b.flags || []).map(f => `<p class="notes why">${esc(f)}</p>`).join('')}${(b.partial_holds || []).map(f => `<p class="notes">${esc(f)}</p>`).join('')}
        <p class="fine">Mon + Thu 07:00 ICT batches (Vincent, Oct 29): half a week of the factory plan each, minus Reels already made. Caps unchanged: a spilling batch keeps 1 job a day free for a redo and goes on the next server day.</p>`;
      d.hidden = false;
      return;
    }
    const est = b => b ? ' <em class="est">est.</em>' : '';
    const j = it.jobs || {};
    const jobs = ['queued', 'running', 'completed', 'blocked', 'failed'].map(k => `${j[k] || 0} ${k}`).join(' · ');
    const segs = (it.segments || []).map(g => `<li class="k-${g.kind}"><span>${{prep: 'Prep', posting: 'Posting', read: '72 h read'}[g.kind] || g.kind}${g.est ? ' (est.)' : ''}</span><b>${fmtDay(g.start)} → ${fmtDay(g.end)}</b></li>`).join('');
    let view = 'all'; try { const v = window.hfRoles && hfRoles.view(); if (v === 'ceo' || v === 'coo') view = v; } catch (e) {}
    const qs = (it.questions || []).filter(q => view === 'all' || q.owner === view);
    const drafts = s._drafts || (s._drafts = {});
    const qHtml = qs.map(q => `<li class="tl-q"><b>${esc(q.title)}</b>${(q.lines || []).length > 1 ? `<p>${q.lines.map(esc).join(' · ')}</p>` : ''}
      <small>for ${q.owner === 'coo' ? 'Elle (COO)' : 'Vincent (CEO)'} · asked by ${esc(q.raised_by || '?')}</small>
      ${q.source === 'system' ? '' : `<form class="tl-ans" data-answer="${esc(q.id)}">${(q.asks_for || []).length ? `<div class="opts" role="group" aria-label="Options">${q.asks_for.map(o => `<button type="button" class="tl-btn ghost" data-opt="${esc(o)}">${esc(o)}</button>`).join('')}</div>` : ''}
        <label class="sr" for="tla-${esc(q.id)}">Your answer</label><textarea id="tla-${esc(q.id)}" rows="2" maxlength="2000" placeholder="Your answer goes straight back to ${esc(q.raised_by || 'the agent')}">${esc(drafts[q.id] || '')}</textarea>
        <div class="acts"><button type="submit" class="tl-btn primary">Send</button><span class="msg" aria-live="polite"></span></div></form>`}</li>`).join('');
    d.innerHTML = `<div class="dh"><span class="gl g-production">P</span><div><h4>${esc(it.title)}</h4><p>${esc(it.cluster || '')}</p></div><button type="button" class="tl-icon" data-close aria-label="Close">×</button></div>
      <div class="pillrow"><span class="pill st-${esc(it.status)}">${esc(ST[it.status] || it.status)}</span>${it.projected ? '<span class="pill ghost">Has estimates</span>' : ''}${it.next ? '<span class="pill ghost">Next production</span>' : ''}</div>
      ${it.status === 'blocked' && it.reason ? `<p class="notes why">Blocked: ${esc(it.reason)}</p>` : ''}
      ${row('Cluster', esc(it.cluster || it.cluster_id || ''))}${row('Account', esc(it.account || ''))}
      ${row('Reels', esc(it.progress || ''))}${it.scheduled ? row('Scheduled', esc(String(it.scheduled))) : ''}${row('Pace', esc(it.pace || ''))}
      ${it.source_reels != null ? row('Source Reels', esc(String(it.source_reels))) : ''}${row('Jobs', esc(jobs))}
      ${row('Prep', esc(it.prepare_day || '—'))}${row('Posting', it.schedule_unknown ? 'schedule unknown' : esc(it.post_day || '—') + est(it.post_est))}
      ${row('72 h read', it.read_day ? esc(it.read_day) + est(it.read_est) : 'schedule unknown')}${row('Started by', esc(it.via || ''))}
      ${it.note ? `<p class="notes">${esc(it.note)}${it.note_by ? ` <small>(${esc(it.note_by)})</small>` : ''}</p>` : ''}
      ${segs ? `<ul class="segs">${segs}</ul>` : ''}
      <h5 class="tl-qh">Open questions${view === 'all' ? '' : view === 'ceo' ? ' for Vincent' : ' for Elle'}</h5>
      ${qHtml ? `<ol class="tl-qs">${qHtml}</ol>` : '<p class="fine">Nothing on this run needs an answer.</p>'}
      <p class="fine">Real clocks from hole.fm. est. = no record yet. Agents update a run with ops_update; this view is read only.</p>`;
    d.hidden = false;
    d.querySelectorAll('form[data-answer] textarea').forEach(ta => ta.addEventListener('input', () => { drafts[ta.closest('form').dataset.answer] = ta.value; }));
  }
  async function sendAnswer(s, form) {
    const pid = form.dataset.answer, ta = form.querySelector('textarea'), msg = form.querySelector('.msg'), btn = form.querySelector('[type=submit]'), text = (ta.value || '').trim();
    if (!text) { msg.textContent = 'Write your answer first.'; ta.focus(); return; }
    btn.disabled = true; msg.textContent = 'Sending…';
    try {
      const d = await getJSON('/api/ops/answer', {method: 'POST', body: JSON.stringify({problem_id: pid, text}), timeout: 30000});
      if (s._drafts) delete s._drafts[pid];
      msg.textContent = `Sent as ${d.author}'s words (${d.at_ict}).${d.to ? ` ${d.to} sees it on its next read.` : ''}`;
      setTimeout(() => load(s, false), 1500);
    } catch (e) { msg.textContent = e.message; btn.disabled = false; }
  }
  function bindKeys(s) {
    s.host.querySelectorAll('.tl-item').forEach(el => el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); el.click(); } }));
  }

  function drawer(s, it) {
    const d = s.$('[data-drawer]');
    const row = (k, v) => v == null || v === '' ? '' : `<div class="kv"><span>${k}</span><b>${v}</b></div>`;
    const segs = (it.segments || []).map(g => `<li class="k-${g.kind}"><span>${{prep: 'Prep', posting: 'Posting', read: '48 h read'}[g.kind] || g.kind}</span><b>${fmtDay(g.start)} → ${fmtDay(g.end)}</b></li>`).join('');
    const canPlan = it.source === 'test' && it.projected && it.status === 'planned';
    // owner 2026-10-21: every plan and test shows its flowchart (the same one as Next steps / the Live map)
    const FS = window.hfFlowSteps;
    // owner 2026-10-21: the test's REAL state (cluster, checklist, next-step codes) from Next steps, never "step 1" by default
    let g = it.test_id && window.hfNextSteps && hfNextSteps.group ? hfNextSteps.group(it.test_id) : null;
    if (!g && it.test_id && s._ns) g = (s._ns.tests || []).find(x => x.test_id === it.test_id) || null;
    if (!g && it.test_id && !s._ns && !s._nsLoading) {
      s._nsLoading = true;
      fetch('/api/next-steps', {credentials: 'same-origin'}).then(r => r.json()).then(d => { s._ns = d || {}; }).catch(() => { s._ns = {}; })
        .finally(() => { s._nsLoading = false; if (s.sel === it.id) drawer(s, it); });
    }
    // owner 2026-10-22: never drop the flowchart silently. No script yet: load it and redraw. A failure shows its error.
    if (!FS && !window.__hfFlowLoading) {
      window.__hfFlowLoading = true;
      const sc = document.createElement('script'); sc.src = '/assets/hole/hf-flowsteps.js?v=' + Date.now();
      sc.onload = sc.onerror = () => { window.__hfFlowLoading = false; if (s.sel === it.id) drawer(s, it); };
      document.head.appendChild(sc);
    }
    let flowF = null, flowError = '';
    try { flowF = !FS ? null : it.source === 'plan' ? FS.buildPlan(it) : (g || s._ns) ? FS.build(g || {stage: it.stage, steps: []}, it) : null; }
    catch (err) { flowError = String(err && err.message || err); }
    let flowHtml = '';
    try {
    flowHtml = !FS ? '<div class="tl-flow"><h5>Flowchart</h5><p class="fine">Loading the flowchart…</p></div>'
      : flowError ? `<div class="tl-flow"><h5>Flowchart</h5><p class="fine">Could not draw it: ${esc(flowError)}</p></div>`
      : flowF ? `<div class="tl-flow"><h5>Flowchart · click a step to do it</h5>${FS.render(flowF, it.stage,
      `<b>${esc(it.kind === 'prepare' ? 'Prepared batch' : (it.stage_label || it.stage))}</b>${(g && (g.cluster || (g.choice || {}).cluster_id)) || it.cluster ? `<span>cluster ${esc((g && (g.cluster || (g.choice || {}).cluster_id)) || it.cluster)}</span>` : ''}${it.test_id ? `<span>${esc(it.test_id)}</span>` : ''}`,
      {test_id: it.test_id, profile_id: it.profile_id})}</div>`
      : it.test_id ? '<div class="tl-flow"><h5>Flowchart</h5><p class="fine">Loading this test\'s steps…</p></div>'
      : `<div class="tl-flow"><h5>Flowchart</h5><p class="fine">No steps for this item (stage ${esc(it.stage || '?')}).</p></div>`;
    } catch (err) { flowHtml = `<div class="tl-flow"><h5>Flowchart</h5><p class="fine">Could not draw it: ${esc(String(err && err.message || err))}</p></div>`; }
    d.innerHTML = `<div class="dh"><span class="gl g-${esc(it.stage)}">${esc(GLYPH[it.stage] || '•')}</span><div><h4>${esc(it.title)}</h4><p>${esc(it.subtitle || '')}</p></div><button type="button" class="tl-icon" data-close aria-label="Close">×</button></div>
      <div class="pillrow"><span class="pill st-${esc(it.status)}">${esc(STATUS[it.status] || it.status)}</span>${it.projected ? '<span class="pill ghost">Projected</span>' : ''}${it.source === 'plan' ? '<span class="pill ghost">Plan (pencil)</span>' : ''}</div>
      ${row('Test', it.test_id ? esc(it.test_id) : '')}${row('Reels posted', it.total ? `${it.published || 0} of ${it.total}` : '')}
      ${row('First Reel', it.first_post ? esc(fmt(it.first_post)) : '')}${row('Last Reel', it.last_post ? esc(fmt(it.last_post)) : '')}
      ${row('Decide', it.decide_at ? esc(fmt(it.decide_at)) : '')}${row('Why', esc(it.reason || ''))}${row('Next', esc(it.next || ''))}
      ${flowHtml}
      ${segs ? `<ul class="segs">${segs}</ul>` : ''}
      ${it.resizable && it.durations ? `<p class="fine">${esc(durText(it.durations))}${it.durations.custom ? ' (pencilled)' : ' (default)'} · drag a phase's edge or right-click the bar to change it.</p>` : ''}
      ${it.notes ? `<p class="notes">${esc(it.notes)}</p>` : ''}${it.by ? `<p class="by">Planned by ${esc(it.by)}</p>` : ''}
      <div class="acts">
        ${it.source === 'plan' ? '<button type="button" class="tl-btn primary" data-edit>Edit plan</button><button type="button" class="tl-btn danger" data-cancel>Remove plan</button>' : ''}
        ${canPlan ? `<button type="button" class="tl-btn primary" data-edit>${it.plan_id ? 'Edit planned start' : 'Set planned start'}</button>` : ''}
        ${it.test_id ? '<button type="button" class="tl-btn ghost" data-open>Open test</button>' : ''}
      </div>
      <p class="fine">${it.source === 'plan' || canPlan ? 'Plans are pencil: they never create a Test, schedule a Reel or move a real clock.' : 'Real clock from the Test. It changes when Reels post.'}</p>`;
    d.hidden = false;
    d.querySelector('[data-open]')?.addEventListener('click', () => openTest(it.test_id));
    d.querySelector('[data-cancel]')?.addEventListener('click', () => confirmCancel(s, it));
    d.querySelectorAll('[data-edit]').forEach(b => b.addEventListener('click', () => it.source === 'plan' ? formDrawer(s, it) : formDrawer(s, null, it)));
    // flowchart boxes: open the test card at that step (owner 2026-10-21: "actionable like before")
    const openStep = el => { if (window.hfTestPopup) hfTestPopup.open(el.dataset.flowOpen, null, el.dataset.flowStep); };
    d.querySelectorAll('[data-flow-open]').forEach(el => { el.addEventListener('click', ev => { if (!ev.target.closest('button')) openStep(el); });
      el.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); openStep(el); } }); });
  }

  function listDrawer(s, title, list) {
    const d = s.$('[data-drawer]');
    d.innerHTML = `<div class="dh"><div><h4>${esc(title)}</h4><p>${list.length} ${list.length === 1 ? 'item' : 'items'}</p></div><button type="button" class="tl-icon" data-close aria-label="Close">×</button></div>
      <div class="lst">${list.map(i => `<button type="button" class="li st-${esc(i.status)}" data-pick="${esc(i.id)}"><span class="gl g-${esc(i.stage)}">${esc(GLYPH[i.stage] || '•')}</span><span><b>${esc(i.title)}</b><small>${esc(s.K.status[i.status] || i.status)} · ${i.start ? fmtDay(i.start) + ' → ' + fmtDay(i.end) : 'schedule unknown'}</small></span></button>`).join('') || '<p class="fine">Nothing here.</p>'}</div>`;
    d.hidden = false;
    d.querySelectorAll('[data-pick]').forEach(b => b.addEventListener('click', () => {
      const it = find(s, b.dataset.pick); if (!it) return; s.sel = it.id; mark(s); (s.kind === 'production' ? prodDrawer : drawer)(s, it);
      const el = s.host.querySelector(`.tl-item[data-id="${CSS.escape(it.id)}"]`); if (el) el.scrollIntoView({behavior: 'smooth', block: 'nearest', inline: 'center'});
    }));
  }

  /* owner 2026-10-21: prepare a batch today (no account, no Test), optionally pencil when it posts; Dot gets the job */
  async function prepDrawer(s, plan) {
    const d = s.$('[data-drawer]'), accts = await accounts();
    let opts;
    try { opts = await getJSON(API + '/prep-options'); } catch (e) { opts = {clusters: [], error: e.message}; }
    const v = plan || {stage: 'stage_a', prepare_on: iso(Date.now()), ec_ids: []};
    const chosen = new Set(v.ec_ids || []), per = opts.rvs_per_ec || 2;
    const stages = {stage_a: 'Stage A', account_qualification: 'Qualification'};
    d.innerHTML = `<div class="dh"><div><h4>${plan ? 'Edit prepared batch' : 'Prepare a batch'}</h4><p>Make the Reels now, post them later. No account or Test needed: Dot makes each EC's master + ${per} variants and keeps them as unposted inventory.</p></div><button type="button" class="tl-icon" data-close aria-label="Close">×</button></div>
      <form class="fm" novalidate>
        <div class="two"><label>Stage<select name="stage">${Object.entries(stages).map(([k, l]) => `<option value="${k}"${k === v.stage ? ' selected' : ''}>${l}</option>`).join('')}</select></label>
        <label>Cluster<select name="cluster"><option value="">Let Dot pick</option>${(opts.clusters || []).map(c => `<option value="${esc(c.id)}"${c.id === v.cluster ? ' selected' : ''}>${esc(c.id)} · ${c.ecs.length} EC${c.ecs.length === 1 ? '' : 's'}</option>`).join('')}</select></label></div>
        <label>Account<select name="profile_id"><option value="">Assign later (me or Dot)</option>${accts.map(a => `<option value="${esc(a.id)}"${a.id === v.profile_id ? ' selected' : ''}>${esc(a.label)}</option>`).join('')}</select></label>
        <fieldset class="tl-ecs"><legend>EC cards <small>(1-12, or leave it to Dot)</small></legend><div data-ecs><p class="muted">Dot picks the cluster and 3 ECs, or pick a cluster here.</p></div></fieldset>
        <div class="two"><label>Make on<input type="date" name="prepare_on" value="${esc((v.prepare_on || '').slice(0, 10))}"></label>
        <label>Post from <small>(optional)</small><input type="date" name="start" value="${esc((v.start && v.kind === 'prepare' ? v.start : '').slice(0, 10))}"></label></div>
        <label>Notes<textarea name="notes" rows="2" maxlength="600">${esc(v.notes || '')}</textarea></label>
        ${opts.error ? `<p class="err">${esc(opts.error)}</p>` : ''}
        <p class="err" role="alert" hidden></p>
        <div class="acts"><button type="submit" class="tl-btn primary">${plan ? 'Save' : 'Prepare it'}</button><button type="button" class="tl-btn ghost" data-close>Cancel</button></div>
      </form>`;
    d.hidden = false;
    const f = d.querySelector('form'), box = f.querySelector('[data-ecs]');
    const drawEcs = () => {
      const c = (opts.clusters || []).find(x => x.id === f.cluster.value);
      box.innerHTML = !c ? '<p class="muted">Dot picks the cluster and 3 ECs, or pick a cluster here.</p>' : c.ecs.map(e => `<label class="tl-ec"><input type="checkbox" value="${esc(e.id)}"${chosen.has(e.id) ? ' checked' : ''}>
        <span><b>${esc(e.id)}</b>${e.label ? `<small>${esc(e.label)}</small>` : ''}</span>
        <em>${e.ready}/${per} ready${e.tests && e.tests.length ? ' · on ' + esc(e.tests.join(', ')) : ''}</em></label>`).join('');
      box.querySelectorAll('input').forEach(i => i.addEventListener('change', () => { i.checked ? chosen.add(i.value) : chosen.delete(i.value); }));
    };
    f.cluster.addEventListener('change', () => { chosen.clear(); drawEcs(); });
    drawEcs();
    f.addEventListener('submit', async e => {
      e.preventDefault();
      const err = f.querySelector('.err[role=alert]'), fd = Object.fromEntries(new FormData(f).entries());
      const ecs = [...chosen];
      if (fd.cluster && (!ecs.length || ecs.length > 12)) { err.textContent = 'Pick 1-12 EC cards (or set the cluster back to "Let Dot pick").'; err.hidden = false; return; }
      if (fd.start && fd.prepare_on && fd.start < fd.prepare_on) { err.textContent = 'Posting starts before the batch is made.'; err.hidden = false; return; }
      const patch = {kind: 'prepare', stage: fd.stage, cluster: fd.cluster || null, ec_ids: fd.cluster ? ecs : [], profile_id: fd.profile_id || null,
                     prepare_on: fd.prepare_on || null, start: fd.start || null, notes: fd.notes || null};
      const btn = f.querySelector('[type=submit]'); btn.disabled = true; btn.textContent = 'Saving…';
      try {
        const r = await post(s, plan ? {action: 'update', plan_id: plan.plan_id, patch} : {action: 'add', patch});
        if (r.dot_task && r.dot_task !== 'created' && window.toast) window.toast('Saved, but Dot\'s task was ' + r.dot_task, 'err');
        else if (r.dot_task === 'created' && window.toast) window.toast('Batch planned: Dot has a task to prepare it');
        s.sel = plan ? plan.id : r.plan.id;
        await reloadAll();
      } catch (ex) { err.textContent = ex.message; err.hidden = false; btn.disabled = false; btn.textContent = plan ? 'Save' : 'Prepare it'; }
    });
  }

  async function formDrawer(s, plan, test) {
    if (plan && plan.kind === 'prepare') return prepDrawer(s, plan);
    const d = s.$('[data-drawer]'), accts = await accounts();
    const v = plan || {stage: test ? test.stage : 'stage_a', profile_id: test ? test.profile_id : '', start: test ? (test.start || '').slice(0, 10) : iso(Date.now() + 7 * DAY)};
    const stages = s.data.stages || {};
    d.innerHTML = `<div class="dh"><div><h4>${plan ? 'Edit plan' : test ? 'Planned start · ' + esc(test.title) : 'Plan a test'}</h4><p>Pencil only. It never creates the Test or schedules Reels.</p></div><button type="button" class="tl-icon" data-close aria-label="Close">×</button></div>
      <form class="fm" novalidate>
        ${test ? '' : `<label>Title<input name="title" required maxlength="160" value="${esc(v.title || '')}" placeholder="e.g. Stage A · C5 × Talking Head"></label>
        <label>Account<select name="profile_id"><option value="">—</option>${accts.map(a => `<option value="${esc(a.id)}"${a.id === v.profile_id ? ' selected' : ''}>${esc(a.label)}</option>`).join('')}</select></label>
        <label>Stage<select name="stage">${Object.entries(stages).map(([k, l]) => `<option value="${k}"${k === v.stage ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>`}
        <div class="two"><label>Start<input type="date" name="start" required value="${esc((v.start || '').slice(0, 10))}"></label>
        ${test ? '' : `<label>Decision by <small>(optional)</small><input type="date" name="end" value="${esc((v.end || '').slice(0, 10))}"></label>`}</div>
        ${test ? '' : `<label>Test ID <small>(optional, once created)</small><input name="test_id" maxlength="40" value="${esc(v.test_id || '')}" placeholder="camp_0012"></label>`}
        <label>Notes<textarea name="notes" rows="3" maxlength="600">${esc(v.notes || '')}</textarea></label>
        <p class="err" role="alert" hidden></p>
        <div class="acts"><button type="submit" class="tl-btn primary">${plan ? 'Save' : 'Add to timeline'}</button><button type="button" class="tl-btn ghost" data-close>Cancel</button></div>
      </form>`;
    d.hidden = false;
    const f = d.querySelector('form');
    f.querySelector('input,select')?.focus();
    f.addEventListener('submit', async e => {
      e.preventDefault();
      const fd = Object.fromEntries(new FormData(f).entries()), err = f.querySelector('.err');
      const patch = {};
      for (const [k, val] of Object.entries(fd)) patch[k] = val === '' ? null : val;
      if (!test && !patch.title) { err.textContent = 'Give the plan a title.'; err.hidden = false; return; }
      if (!patch.start) { err.textContent = 'Pick a start date.'; err.hidden = false; return; }
      if (patch.end && patch.end < patch.start) { err.textContent = 'The decision date is before the start.'; err.hidden = false; return; }
      const btn = f.querySelector('[type=submit]'); btn.disabled = true; btn.textContent = 'Saving…';
      try {
        let body;
        if (plan) body = {action: 'update', plan_id: plan.plan_id, patch};
        else if (test && test.plan_id) body = {action: 'update', plan_id: test.plan_id, patch: {start: patch.start, notes: patch.notes}};
        else if (test) body = {action: 'add', patch: {test_id: test.test_id, title: test.title, profile_id: test.profile_id, stage: test.stage, start: patch.start, notes: patch.notes}};
        else body = {action: 'add', patch};
        const r = await post(s, body);
        s.sel = test ? test.id : r.plan.id;
        await reloadAll();
      } catch (ex) { err.textContent = ex.message; err.hidden = false; btn.disabled = false; btn.textContent = plan ? 'Save' : 'Add to timeline'; }
    });
  }

  function confirmCancel(s, it) {
    const acts = s.$('[data-drawer] .acts');
    acts.innerHTML = `<span class="ask">Remove “${esc(it.title)}” from the timeline?</span><button type="button" class="tl-btn danger" data-yes>Remove</button><button type="button" class="tl-btn ghost" data-no>Keep</button>`;
    acts.querySelector('[data-no]').onclick = () => drawer(s, it);
    acts.querySelector('[data-yes]').onclick = async () => {
      try { await post(s, {action: 'cancel', plan_id: it.plan_id}); closeDrawer(s); await reloadAll(); }
      catch (e) { acts.insertAdjacentHTML('beforeend', `<p class="err">${esc(e.message)}</p>`); }
    };
  }

  function post(s, body) {
    return getJSON(API, {method: 'POST', body: JSON.stringify(Object.assign({request_id: rid(), expected_revision: s.data.revision}, body))});
  }
  async function reloadAll(kind) {
    for (const x of [...sessions]) {
      if (!x.host.isConnected) { clearTimeout(x.retryT); sessions.delete(x); continue; }
      if (typeof kind === 'string' && x.kind !== kind) continue;
      if (x.loading) await x.loading;
      await load(x, false);
    }
  }
  function openTest(id) {
    if (typeof window.tab === 'function') window.tab('campaigns');
    const sec = document.getElementById('s-campaigns'); if (sec) { sec.dataset.pane = 'reels'; sec.querySelectorAll('.hf-subtabs button').forEach(b => b.classList.toggle('on', b.dataset.p === 'reels')); }
    setTimeout(() => { if (typeof window.openCampaign === 'function') window.openCampaign(id); }, 60);
  }

  // drag plans (and not-yet-posted Tests) to pencil new dates; the right edge of a plan sets its decision date
  function bindDrag(s) {
    s.host.querySelectorAll('.tl-item.mv').forEach(el => {
      el.addEventListener('pointerdown', e => {
        if (e.button !== 0) return;
        const it = find(s, el.dataset.id); if (!it) return;
        if (e.target.closest('[data-edge]')) { edgeDrag(s, el, it, e); return; }
        const resize = !!e.target.closest('[data-resize]'), x0 = e.clientX, L0 = el.offsetLeft, W0 = el.offsetWidth;
        let moved = 0, started = false;
        const mv = ev => {
          const dx = ev.clientX - x0;
          if (!started && Math.abs(dx) < 6) return;          // threshold before a drag starts
          started = true; s._dragged = true; el.classList.add('drag'); el.setPointerCapture?.(e.pointerId);
          moved = Math.round(dx / s.px);
          if (resize) el.style.width = Math.max(s.px * 0.5, W0 + moved * s.px) + 'px'; else el.style.left = (L0 + moved * s.px) + 'px';
          el.dataset.shift = (moved > 0 ? '+' : '') + moved + 'd';
        };
        const up = async () => {
          window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up);
          el.classList.remove('drag'); delete el.dataset.shift;
          setTimeout(() => { s._dragged = false; }, 0);
          if (!started || !moved) { el.style.left = L0 + 'px'; el.style.width = W0 + 'px'; return; }
          const sh = v => v ? iso(ms(v) + moved * DAY) : null;
          try {
            if (it.source === 'plan') await post(s, {action: 'update', plan_id: it.plan_id, patch: resize ? {end: sh(it.end)} : {start: sh(it.start), end: it.end ? sh(it.end) : null}});
            else if (it.plan_id) await post(s, {action: 'update', plan_id: it.plan_id, patch: {start: sh(it.start)}});
            else await post(s, {action: 'add', patch: {test_id: it.test_id, title: it.title, profile_id: it.profile_id, stage: it.stage, start: sh(it.start)}});
            s.sel = it.id; await reloadAll();
          } catch (ex) { el.style.left = L0 + 'px'; el.style.width = W0 + 'px'; el.title = ex.message; await load(s, false); }
        };
        window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up);
      });
    });
    s.host.querySelectorAll('.tl-item').forEach(el => {
      el.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); el.click(); }
        if (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) { e.preventDefault(); const r = el.getBoundingClientRect(); phaseMenu(s, el, r.left + 20, r.bottom); }
      });
      el.addEventListener('contextmenu', e => { e.preventDefault(); phaseMenu(s, el, e.clientX, e.clientY); });
    });
  }

  // Drag one phase's right edge: that phase gets longer or shorter, the later phases move with it (owner 2026-10-20)
  function edgeDrag(s, el, it, e) {
    e.preventDefault(); e.stopPropagation();
    const kind = e.target.closest('[data-edge]').dataset.edge, key = KEY[kind], du0 = Object.assign({}, it.durations);
    const x0 = e.clientX, W0 = el.offsetWidth, step = kind === 'read' ? 12 : 0.5;     // half days; the read in 12 h steps
    const unitPx = kind === 'read' ? s.px / 24 : s.px;
    let val = du0[key], started = false;
    const tip = document.createElement('span'); tip.className = 'tl-tip';
    const mv = ev => {
      const dx = ev.clientX - x0;
      if (!started && Math.abs(dx) < 4) return;
      started = true; s._dragged = true; el.classList.add('drag');
      const [lo, hi] = LIM[key];
      val = Math.min(hi, Math.max(lo, Math.round((du0[key] + dx / unitPx) / step) * step));
      const deltaPx = (val - du0[key]) * unitPx;
      el.style.width = Math.max(26, W0 + deltaPx) + 'px';
      tip.textContent = `${kind === 'read' ? '48 h read' : kind[0].toUpperCase() + kind.slice(1)}: ${val} ${kind === 'read' ? 'h' : (val === 1 ? 'day' : 'days')}`;
      if (!tip.isConnected) el.append(tip);
    };
    const up = async () => {
      window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up);
      el.classList.remove('drag'); tip.remove(); setTimeout(() => { s._dragged = false; }, 0);
      if (!started || val === du0[key]) { el.style.width = W0 + 'px'; return; }
      try { await savePhases(s, it, {[key]: val}); }
      catch (ex) { el.style.width = W0 + 'px'; el.title = ex.message; await load(s, false); }
    };
    window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up);
  }

  async function savePhases(s, it, patch) {
    if (it.source === 'plan' || it.plan_id) await post(s, {action: 'update', plan_id: it.plan_id, patch: it.source === 'plan' ? Object.assign({end: null}, patch) : patch});
    else await post(s, {action: 'add', patch: Object.assign({test_id: it.test_id, title: it.title, profile_id: it.profile_id, stage: it.stage,
                                                             start: iso(ms(it.start))}, patch)});
    s.sel = it.id; await reloadAll();
  }

  // Right-click a bar: type each phase's length (owner 2026-10-20)
  function phaseMenu(s, el, cx, cy) {
    document.getElementById('tl-phase-menu')?.remove();
    const it = find(s, el.dataset.id); if (!it) return;
    const m = document.createElement('div'); m.id = 'tl-phase-menu'; m.className = 'tl-pmenu'; m.setAttribute('role', 'dialog');
    m.setAttribute('aria-label', 'Phase lengths for ' + it.title);
    if (!it.resizable || !it.durations) {
      m.innerHTML = `<b>${esc(it.title)}</b><p>This Test is posting or finished, so its clock is real: it moves only when Reels post.</p><div class="pm-acts"><button type="button" class="tl-btn ghost" data-x>Close</button></div>`;
    } else {
      const du = it.durations, f = (k, label, unit, stp) => `<label><span>${label}</span><input type="number" name="${k}" min="${LIM[k][0]}" max="${LIM[k][1]}" step="${stp}" value="${du[k]}"><em>${unit}</em></label>`;
      m.innerHTML = `<b>${esc(it.title)}</b><p>Pencil only: it never schedules a Reel or moves a real clock.</p>
        <form>${f('prep_days', 'Prep', 'days', 0.5)}${f('post_days', 'Posting', 'days', 0.5)}${f('read_hours', '48 h read', 'hours', 12)}
        <p class="err" role="alert" hidden></p>
        <div class="pm-acts"><button type="submit" class="tl-btn primary">Save</button>${du.custom ? '<button type="button" class="tl-btn ghost" data-reset>Reset to default</button>' : ''}<button type="button" class="tl-btn ghost" data-x>Cancel</button></div></form>`;
    }
    document.body.append(m);
    m.style.left = Math.max(8, Math.min(window.innerWidth - m.offsetWidth - 8, cx)) + 'px';
    m.style.top = Math.max(8, Math.min(window.innerHeight - m.offsetHeight - 8, cy)) + 'px';
    const close = () => { m.remove(); document.removeEventListener('pointerdown', away, true); el.focus(); };
    const away = ev => { if (!m.contains(ev.target)) close(); };
    setTimeout(() => document.addEventListener('pointerdown', away, true), 0);
    m.addEventListener('keydown', ev => { if (ev.key === 'Escape') close(); });
    m.querySelectorAll('[data-x]').forEach(b => b.addEventListener('click', close));
    const form = m.querySelector('form');
    m.querySelector('[data-reset]')?.addEventListener('click', async () => {
      try { await savePhases(s, it, {prep_days: null, post_days: null, read_hours: null}); close(); }
      catch (ex) { const er = m.querySelector('.err'); er.textContent = ex.message; er.hidden = false; }
    });
    form?.addEventListener('submit', async ev => {
      ev.preventDefault();
      const patch = {}, er = m.querySelector('.err');
      for (const [k, v] of Object.entries(Object.fromEntries(new FormData(form).entries()))) {
        const n = Number(v), [lo, hi] = LIM[k];
        if (v === '' || !Number.isFinite(n) || n < lo || n > hi) { er.textContent = `${k.replace('_', ' ')}: between ${lo} and ${hi}`; er.hidden = false; return; }
        if (n !== it.durations[k]) patch[k] = n;
      }
      if (!Object.keys(patch).length) return close();
      try { await savePhases(s, it, patch); close(); } catch (ex) { er.textContent = ex.message; er.hidden = false; }
    });
    (m.querySelector('input') || m.querySelector('button')).focus();
  }

  // v233: a host moved in the page (hf-live puts the Today timeline next to Production) loses its scroll: back to today
  function refit(host) { for (const x of sessions) if (x.host === host && x.data) render(x, true); }
  window.hfTestTimeline = {mount, unmount, reload: reloadAll, refit, kinds: KINDS};

  // Mount: Tests page (a "Timeline" sub-tab, first) and Today (this week, compact).
  function mountTests() {
    // Owner 2026-10-20: the timeline sits above the Reel test cards (same pane), not on its own sub-tab.
    const sec = document.getElementById('s-campaigns'), pane = sec?.querySelector('.hf-pane[data-pane="reels"]');
    if (!sec || !pane) return false;
    if (pane.querySelector('#hf-tests-timeline')) return true;
    const host = document.createElement('div'); host.id = 'hf-tests-timeline'; host.className = 'hf-card';
    host.style.marginBottom = '18px';
    pane.prepend(host);
    mount(host, {key: 'tests', zoom: 'month'});
    return true;
  }
  function mountToday() {
    const page = document.getElementById('s-control'); if (!page || page.querySelector('#hf-test-timeline')) return;
    const host = document.createElement('div'); host.id = 'hf-test-timeline'; host.className = 'hf-card';
    const after = page.querySelector('#hf-weekly-planner') || page.querySelector('.hf-head');
    if (!after) return;
    after.after(host);
    mount(host, {key: 'today', zoom: 'week', compact: true});
  }
  let tries = 0;
  (function wait() {
    const ok = mountTests(); mountToday();
    if ((!ok || !document.getElementById('hf-test-timeline')) && tries++ < 40) setTimeout(wait, 250);
  })();
  setInterval(() => { if (!document.hidden) reloadAll('tests'); }, 120000);
  // Production rows change with the 60 s ops tick and ops_update: a cheap ETag poll (304 when nothing changed)
  setInterval(() => { if (!document.hidden) reloadAll('production'); }, KINDS.production.poll);
})();
