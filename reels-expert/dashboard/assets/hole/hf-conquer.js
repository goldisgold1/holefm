/* v234 Conquer: real CEO / COO / ALL views + nav cut to 10 pages (task_v234). Owner words, Vincent (CEO), Oct 29 2026 ICT:
   08:28 "theres so many widget on the conquer but i feel like we need to merge or cut, cause u added the decisiom card is good but is
   so ugly im tellijg u i need a bird eye view so lets audit what meeded"; 08:35 "Ok rebuild it build a coo vers for elle as wrll";
   07:16 "i'm a bird of view type of guy i like to see whats going on like a general and execute on what needed"; 07:17 "Nah not phone
   size, desktop view first"; 07:05 "only edge case for us like blocker and physical thing make it all autopilot".
   Design = the approved v232 draft. Data = GET /api/conquer/v1/<ceo|coo|all> (core/conquer_view.py), ETag 304, 5 s poll + the
   existing live push (hf-live 'hf:dash-summary' event). Timelines = the v233 shared component, moved here (no new renderer).
   Answers: POST /api/ops/answer (v230 path). Elle's checklist taps: POST /api/conquer/v1/confirm (existing account-setup path).
   Old Conquer stays reachable at #conquer/legacy (no rollback needed). Test IDs never appear in text, titles or aria labels. */
(() => {
  'use strict';
  const VIEWS = ['all', 'ceo', 'coo'], LS = 'hf.conquer.view', POLL = 5000, TIMEOUT = 15000;
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const CAMP = /\bcamp_\d{3,8}\b/g;
  const clean = s => String(s == null ? '' : s).replace(CAMP, 'the test');
  const P = {
    flag: 'M4 22V4M4 4h13l-2 4 2 4H4', alert: 'M12 3l10 18H2L12 3zM12 10v5M12 18h.01', chat: 'M21 12a8 8 0 0 1-12 7l-5 1 1-4a8 8 0 1 1 16-4z',
    users: 'M16 20v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 20v-1a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8',
    dollar: 'M12 2v20M17 6H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6', trend: 'M3 17l6-6 4 4 8-8M15 7h6v6', film: 'M4 3h16v18H4zM8 3v18M16 3v18M4 8h4M16 8h4M4 16h4M16 16h4',
    layers: 'M12 2l10 5-10 5L2 7l10-5zM2 12l10 5 10-5M2 17l10 5 10-5', clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2',
    target: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 18a6 6 0 1 0 0-12 6 6 0 0 0 0 12zM12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4',
    phone: 'M7 2h10v20H7zM11 18h2', cal: 'M3 5h18v16H3zM16 3v4M8 3v4M3 10h18', share: 'M18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6M6 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6M18 22a3 3 0 1 0 0-6 3 3 0 0 0 0 6M8.6 13.5l6.8 4M15.4 6.5l-6.8 4',
    eye: 'M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6', check: 'M20 6L9 17l-5-5', key: 'M15 7a4 4 0 1 1-3.9 5H3v3h3v3h3v-3h2.1A4 4 0 0 1 15 7z',
    flow: 'M6 3v6M6 15v6M18 9v6M6 9a3 3 0 1 0 0 6M18 3a3 3 0 1 0 0 6M18 15a3 3 0 1 0 0 6', chev: 'M9 18l6-6-6-6', send: 'M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z',
    ok: 'M22 11.1V12a10 10 0 1 1-5.9-9.1M22 4L12 14l-3-3', retry: 'M1 4v6h6M23 20v-6h-6M20.5 9A9 9 0 0 0 5.6 5.6L1 10m22 4l-4.6 4.4A9 9 0 0 1 3.5 15',
  };
  const ic = (k, sz = 16) => `<svg class="i" viewBox="0 0 24 24" width="${sz}" height="${sz}" aria-hidden="true"><path d="${P[k] || P.flag}"/></svg>`;
  const usd = (v, d = 0) => v == null || v === '' ? '—' : '$' + Number(v).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
  const num = v => v == null || v === '' ? '—' : Number(v).toLocaleString('en-US');
  const ictNow = () => new Date().toLocaleTimeString('en-GB', {timeZone: 'Asia/Bangkok', hour: '2-digit', minute: '2-digit'}) + ' ICT';
  const ictOf = iso => iso ? new Date(iso).toLocaleTimeString('en-GB', {timeZone: 'Asia/Bangkok', hour: '2-digit', minute: '2-digit'}) + ' ICT' : '—';
  const ago = iso => { if (!iso) return 'no data'; const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    return s < 60 ? `${Math.round(s)} s old` : s < 3600 ? `${Math.round(s / 60)} min old` : s < 172800 ? `${Math.round(s / 3600)} h old` : `${Math.round(s / 86400)} d old`; };

  /* ---------- ONE shared fetch helper (all widgets): 15 s AbortController, backoff retry, last good payload, ETag/304 ---------- */
  const NET = {};
  async function hfFetch(url, opt = {}) {
    const st = NET[url] || (NET[url] = {etag: null, data: null, at: 0, fails: 0, next: 0, err: null});
    const ctl = new AbortController(), tm = setTimeout(() => ctl.abort(), opt.timeout || TIMEOUT);
    const h = {Accept: 'application/json'};
    if (st.etag && st.data && !opt.body) h['If-None-Match'] = st.etag;
    if (opt.body) h['Content-Type'] = 'application/json';
    try {
      const r = await fetch(url, {method: opt.method || (opt.body ? 'POST' : 'GET'), headers: h, body: opt.body ? JSON.stringify(opt.body) : undefined,
        credentials: 'same-origin', cache: 'no-store', signal: ctl.signal});
      if (r.status === 304) { st.fails = 0; st.err = null; st.at = Date.now(); return {ok: true, fresh: false, data: st.data, status: 304}; }
      let j = null; try { j = await r.json(); } catch (e) { j = null; }
      if (!r.ok && r.status !== 202) { const e = new Error((j && j.error) || `HTTP ${r.status}`); e.status = r.status; e.body = j; throw e; }
      if (!opt.body) { st.etag = r.headers.get('ETag'); if (j && !j.building) st.data = j; st.at = Date.now(); st.fails = 0; st.err = null; }
      return {ok: true, fresh: true, data: j, status: r.status};
    } catch (e) {
      st.fails++; st.err = e.name === 'AbortError' ? 'timed out after 15 s' : (e.message || String(e));
      st.next = Date.now() + Math.min(60000, 1000 * 2 ** Math.min(st.fails, 6));
      return {ok: false, error: st.err, data: st.data, status: e.status || 0, body: e.body};
    } finally { clearTimeout(tm); }
  }
  window.hfFetch = hfFetch;

  /* ---------- state ---------- */
  /* v237 (Vincent 2026-10-29 08:41 + 08:42 ICT): tabs ALL, CEO, COO; Conquer opens on the signed-in person's view (Elle = COO,
     Vincent = CEO, anyone else = ALL, GET /api/conquer/v1/me); an explicit #conquer/<view> hash still wins. */
  const hashView = (location.hash.match(/^#conquer\/(\w+)/) || [])[1];
  let view = VIEWS.includes(hashView) ? hashView : 'all';
  const ME = VIEWS.includes(hashView) ? Promise.resolve(null) : Promise.race([
    fetch('/api/conquer/v1/me', {credentials: 'same-origin', cache: 'no-store'}).then(r => r.ok ? r.json() : null).catch(() => null),
    new Promise(res => setTimeout(() => res(null), 4000))]);
  let legacy = /^#conquer\/legacy/.test(location.hash);
  const DATA = {};
  let timer = null, lastFail = null, mounted = false, busy = false, pending = false;
  const answered = {}; // problem id -> {text, ok, msg}
  const needsAll = {}; // vstyle: who ('ceo'|'coo') -> every decision shown
  let refOpen = false; // vstyle: the folded widget-states reference on ALL
  const probAll = {};  // vstyle: Problems lists on ALL showing all items
  let flowSel = null;  // vstyle: the pipeline step opened on ALL

  /* ---------- widget chrome + states ---------- */
  function card(key, o, sec, body) {
    const id = `cq-w-${key}`;
    const head = `<div class="wh"><h2 id="${id}-h">${ic(o.icon)}${esc(o.title)}</h2>${o.count != null ? `<span class="cnt num" aria-label="${o.count} items">${o.count}</span>` : ''}${o.q ? `<span class="q">${esc(o.q)}</span>` : ''}`
      + `<span class="age" data-asof="${esc(sec && sec.as_of || '')}" data-refresh="${sec && sec.refresh_s || 60}" data-src="${esc(sec && sec.src_ict || '')}" title="${sec && sec.src_ict ? 'Source data as of ' + esc(sec.src_ict) : ''}">${sec ? ago(sec.as_of) : 'loading'}</span>`
      + (o.go ? `<button type="button" class="more" data-go="${esc(o.go)}">${esc(o.goLabel || 'Open')} ${ic('chev', 14)}</button>` : '') + '</div>';
    let inner;
    if (!sec) inner = '<div class="skel" style="width:80%"></div><div class="skel" style="width:60%"></div><div class="skel" style="width:70%"></div>';
    else if (sec.error && sec.data == null) inner = `<div class="err" role="alert">${ic('alert')}<span>Could not load: ${esc(clean(sec.error))}</span><button type="button" class="btn" data-retry>${ic('retry', 14)} Retry</button></div>`;
    else { try { inner = body(sec.data); } catch (e) { inner = `<div class="err" role="alert">${ic('alert')}<span>Could not draw: ${esc(e.message)}</span><button type="button" class="btn" data-retry>Retry</button></div>`; }
      if (!inner) inner = `<div class="emptyst">${ic('ok', 28)}<b>${esc(o.empty || 'Nothing here')}</b>${o.emptySub ? `<span>${esc(o.emptySub)}</span>` : ''}</div>`; }
    return `<div class="w ${o.cls || ''}" id="${id}" role="region" aria-labelledby="${id}-h" aria-busy="${sec ? 'false' : 'true'}">${head}<div class="wb">${inner}</div><div class="stl">Stale: last update ${esc(sec ? ictOf(sec.as_of) : '')}. Retrying every 5 s.</div></div>`;
  }
  const W = (p, k) => p && p.widgets ? p.widgets[k] : null;
  function bullet(value, target, cls, mark) {
    const pct = target ? Math.max(0, Math.min(100, 100 * (Number(value) || 0) / target)) : 0;
    return `<div class="bullet" role="img" aria-label="${esc(num(value))} of ${esc(num(target))}"><div class="f ${cls || ''}" style="width:${pct}%"></div>${mark != null && target ? `<div class="t" style="left:${Math.min(100, 100 * mark / target)}%"></div>` : ''}</div>`;
  }

  /* ---------- CEO ---------- */
  function kpi(t, sec) {
    const v = t.fmt === 'usd' ? usd(t.value) : t.fmt === 'usd2' ? usd(t.value, 2) : t.fmt === 'pct' ? (t.value == null ? '—' : `${Number(t.value).toFixed(0)}%`) : num(t.value);
    const ic2 = {net: 'dollar', margin: 'trend', cost: 'dollar', posted: 'film', qualified: 'users'}[t.key];
    const red = t.key === 'posted' && t.bad;
    const small = t.key === 'posted' || t.key === 'qualified' ? ` <small>${esc(t.note.split(',')[0])}</small>` : t.key === 'margin' ? ` <small>rule ${Number(t.target).toFixed(0)}%</small>` : '';
    const bar = t.key === 'net' ? bullet(t.value, t.target, t.bad ? 'c-wa' : 'c-ok', t.pace) : t.key === 'margin' ? bullet(t.value, 100, t.bad ? 'c-bd' : 'c-ok', t.target)
      : t.key === 'posted' ? bullet(t.value, t.target || 1, t.bad ? 'c-bd' : 'c-ok') : '';
    const sub = t.key === 'net' ? esc(t.note) : t.key === 'qualified' ? esc(t.sub || '') : t.key === 'cost' ? esc(t.note) : '';
    return `<div class="kpi${red ? ' red' : ''}" title="${esc(clean(t.source || ''))}"><div class="l">${ic(ic2)}${esc(t.label)}</div><div class="v num">${v}${small}</div>${bar}`
      + (sub ? `<div class="s">${sub}</div>` : '') + (t.flag ? `<div class="s"><span class="chip ${t.key === 'margin' || red ? 'c-bd' : 'c-wa'}"><span class="d"></span>${esc(t.flag)}</span></div>` : '')
      + `<div class="s age" data-asof="${esc(sec.as_of)}" data-refresh="${sec.refresh_s}">${ago(sec.as_of)}</div></div>`;
  }
  function scoreHTML(p) {
    const s = W(p, 'scoreboard');
    if (!s) return `<div class="score o-score">${'<div class="kpi"><div class="skel"></div><div class="skel" style="width:50%"></div></div>'.repeat(5)}</div>`;
    if (!s.data) return `<div class="score o-score"><div class="kpi" style="grid-column:1/-1"><div class="err">${ic('alert')}Could not load the scoreboard: ${esc(clean(s.error))} <button type="button" class="btn" data-retry>Retry</button></div></div></div>`;
    return `<div class="score o-score" role="group" aria-label="Scoreboard">${s.data.tiles.map(t => kpi(t, s)).join('')}</div>`;
  }
  function boardHTML(d) {
    const cols = d.columns.map(c => `<div class="col"><h3>${c.key === 'qualifying' ? '<span class="d c-wa"></span>' : ''}${esc(c.label)}<span class="n num">${c.n}</span></h3>`
      + (c.items.length ? c.items.map(i => `<div class="acct${c.key === 'failed' ? ' dead' : ''}" data-ref="${esc(i.ref)}"><b>${esc(clean(i.handle))}</b><span>${esc(clean(i.note))}</span></div>`).join('')
        : `<div class="empty">${c.key === 'qualified' ? `None waiting. ${esc(d.qualified_ever)} qualified all-time; both moved on.` : c.key === 'stage_b' ? 'None. Plan when it starts: 8 Reels/week.' : 'None.'}</div>`) + '</div>').join('');
    return `<div class="board">${cols}</div>`;
  }
  function modelHTML(s) {
    if (!s) return '<div class="strip"><div class="skel" style="width:60%"></div></div>';
    if (!s.data) return `<div class="strip">${ic('layers')}<b>Model check</b><span class="c-bd">could not load: ${esc(clean(s.error))}</span></div>`;
    const d = s.data, days = Math.floor(d.days || 0);
    const dots = Array.from({length: 30}, (_, i) => `<i class="${i < days ? 'on' : ''}"></i>`).join('');
    return `<div class="strip" aria-label="Model check">${ic('layers')}<b>Model check (ICP x POS)</b>${d.conditions.slice(0, 2).map(c => `<span class="chip ${c.met ? 'c-bd' : 'c-gr'}" title="${esc(clean(c.detail))}"><span class="d"></span>${esc(c.label)}: ${c.met ? 'yes' : 'not yet'}</span>`).join('')}`
      + `<span class="num">Day <b>${days}</b> of ${d.days_needed} <span class="dots" aria-hidden="true">${dots}</span></span><span>Clusters at 3,000+ reach: <b class="num">${num(d.clusters_counted)} of ${d.clusters_needed}</b></span>`
      + `<span class="mut small">${d.suspected ? 'Model suspected: Vincent decides.' : 'Judged after 30+ days and 3+ clusters.'}</span><span class="age" data-asof="${esc(s.as_of)}" data-refresh="${s.refresh_s}">${ago(s.as_of)}</span></div>`;
  }
  function nextHTML(s) {
    if (!s || !s.data) return '';
    const it = s.data.items;
    return `<div class="strip" aria-label="Next">${ic('clock')}<b>Next</b>${it.length ? it.map(i => `<span>${esc(clean(i.what))} <b>${esc(i.at_ict || '')}</b>${i.est ? ' <span class="mut">(est.)</span>' : ''}</span>`).join('<span class="mut">·</span>') : '<span class="mut">Nothing scheduled.</span>'}</div>`;
  }
  function decision(x) {
    const a = answered[x.id] || {};
    const opts = x.options.map((o, i) => `<button type="button" class="opt" data-opt="${esc(o)}" aria-pressed="${a.choice === o}">${esc(o)}${x.recommended_option === i ? '<span class="star">COS pick</span>' : ''}</button>`).join('');
    /* vstyle: compact like the approved v232 draft. Context is 2 lines (tap to read all), "What changes" only when it says something
       new, and the note + Send row opens once an option is picked or "Write a note" is tapped. */
    const same = (s, t) => String(s || '').replace(/\W+/g, '').toLowerCase() === String(t || '').replace(/\W+/g, '').toLowerCase();
    const showAns = a.choice || a.note || a.msg;
    return `<li class="item${showAns ? ' ask' : ''}" data-pid="${esc(x.id)}"><div class="t">${ic('chat')}<span>${esc(x.title)}</span></div>`
      + `<div class="m clamp${a.open ? ' open' : ''}" data-clamp tabindex="0" title="Show all">${esc(x.what_happened)}</div>`
      + (x.recommendation ? `<div class="rec"><b>COS recommends:</b> ${esc(x.recommendation)}</div>` : '')
      + (x.what_changes && !same(x.what_changes, x.recommendation) ? `<div class="wc"><b>What changes:</b> ${esc(x.what_changes)}</div>` : '')
      + `<div class="opts" role="group" aria-label="Options">${opts}<button type="button" class="opt note" data-note aria-expanded="${!!showAns}">Write a note</button></div>`
      + `<form class="ans" data-answer="${esc(x.id)}"><label for="cq-a-${esc(x.id)}">Note (optional)</label><input id="cq-a-${esc(x.id)}" placeholder="Pick an option, add a note if you like" autocomplete="off"><button class="btn p" type="submit">${ic('send', 14)} Send</button></form>`
      + `<div class="m">Asked ${esc(x.asked_ict || '')} by ${esc(x.raised_by)}${x.due ? ` · due ${esc(x.due)}` : ''}</div>`
      + (a.msg ? `<div class="sent${a.ok ? '' : ' c-bd'}" role="status">${esc(a.msg)}</div>` : '') + '</li>';
  }
  function blocker(x, who) {
    const a = answered[x.id] || {};
    return `<li class="item c-bd" data-pid="${esc(x.id)}"><div class="t c-bd">${ic('alert')}<span>${esc(x.title)}</span></div><div class="m clamp${a.open ? ' open' : ''}" data-clamp tabindex="0" title="Show all">${esc(x.what_happened)}</div>`
      + `<form class="ans" data-answer="${esc(x.id)}"><label for="cq-a-${esc(x.id)}">Answer</label><input id="cq-a-${esc(x.id)}" placeholder="${who === 'coo' ? 'Done, or what you found' : 'Done, or what to do'}" autocomplete="off"><button class="btn p" type="submit">${ic('send', 14)} ${who === 'coo' ? 'Mark fixed' : 'Send'}</button></form>`
      + `<div class="m">Raised ${esc(x.asked_ict || '')} by ${esc(x.raised_by)}${x.count > 1 ? ` · ${x.count} reports` : ''}</div>`
      + (a.msg ? `<div class="sent${a.ok ? '' : ' c-bd'}" role="status">${esc(a.msg)}</div>` : '') + '</li>';
  }
  function needsHTML(d, who) {
    /* vstyle: first 2 decisions (plus any you are answering), the rest behind "Show N more" so the column stays beside the board */
    const keep = d.decisions.filter((x, i) => needsAll[who] || i < 2 || answered[x.id]), hid = d.decisions.length - keep.length;
    const b = d.blockers.map(x => blocker(x, who)).join(''), q = keep.map(decision).join('')
      + (hid ? `<li><button type="button" class="btn more-n" data-needs-more="${who}">Show ${hid} more decision${hid === 1 ? '' : 's'}</button></li>`
        : d.decisions.length > 2 && needsAll[who] ? `<li><button type="button" class="btn more-n" data-needs-more="${who}">Show fewer</button></li>` : '');
    const cl = (d.checklists || []).map(c => `<li class="item" data-prof="${esc(c.profile_id)}"><div class="t">${ic('key')}<span>${esc(clean(c.title))}</span></div>`
      + c.items.map(i => { const a = answered[c.profile_id + ':' + i.id] || {};
        return `<div class="ck"><span>${esc(i.label)}</span>${a.ok ? `<span class="sent" role="status">${esc(a.msg)}</span>` : `<button type="button" class="btn" data-confirm="${esc(c.profile_id)}" data-key="${esc(i.id)}">${ic('check', 14)} Confirm</button>`}${a.ok === false ? `<span class="sent c-bd">${esc(a.msg)}</span>` : ''}</div>`; }).join('')
      + `<div class="m">One tap each; recorded as yours with the time (ICT). Everything else on this checklist ticks itself from data.</div></li>`).join('');
    if (!b && !q && !cl) return '';
    return (b ? `<div class="subh">${ic('alert', 14)} Blocked (problems)</div><ul style="list-style:none;margin:0;padding:0">${b}</ul>` : '')
      + (q ? `<div class="subh">${ic('chat', 14)} Decisions</div><ul style="list-style:none;margin:0;padding:0">${q}</ul>` : '')
      + (cl ? `<div class="subh">${ic('key', 14)} Checklists only you can confirm</div><ul style="list-style:none;margin:0;padding:0">${cl}</ul>` : '')
      + (d.elle && d.elle.count ? `<div class="foot">Elle has ${d.elle.count} item${d.elle.count === 1 ? '' : 's'} (${d.elle.blockers} blocked) on her own list.</div>` : '')
      + (d.rewrite_n ? `<div class="foot">${d.rewrite_n} vague ask${d.rewrite_n === 1 ? '' : 's'} went back to the bot that raised ${d.rewrite_n === 1 ? 'it' : 'them'} for a rewrite (see System).</div>` : '');
  }
  function moneyHTML(d) {
    const rows = d.rows.map(r => `<tr><td>${esc(clean(r.account))}</td><td>${r.clusters.length ? r.clusters.map(c => esc(c.cluster)).join(', ') : '<span class="mut">—</span>'}</td><td class="r num">${usd(r.net, 2)}</td></tr>`).join('');
    const f = d.funnel || {};
    return `<table><thead><tr><th scope="col">Account</th><th scope="col">Cluster</th><th scope="col" class="r">NET traced</th></tr></thead><tbody>${rows || '<tr><td colspan="3" class="mut">No NET traced to an account yet.</td></tr>'}</tbody></table>`
      + `<div class="foot">NET traced to accounts ${usd(d.net_traced, 2)} of ${usd(d.net_total, 2)}; not traced to an account ${usd(d.net_untraced, 2)}. Month to date NET ${usd(d.month_net, 2)}. ${esc(d.note)}</div>`
      + `<div class="funnel" aria-label="Funnel summary">${[['Views', f.views], ['Subs', f.subs], ['Buyers', f.buyers], ['NET', f.net == null ? null : usd(f.net)]].map(([l, v]) => `<div class="fs"><div class="l">${l}</div><div class="v num">${v == null ? '—' : typeof v === 'string' ? v : num(v)}</div></div>`).join('')}</div>`
      + `<div class="foot">${esc(f.period || '')} · ${esc(f.scope || 'funnel')}</div>`;
  }
  function weekHTML(d) {
    return d.krs.map(k => { const pct = k.target ? (Number(k.actual) || 0) / k.target : 0;
      const cls = k.expected != null ? ((k.actual || 0) < k.expected ? 'c-bd' : 'c-ok') : pct >= 1 ? 'c-ok' : 'c-wa';
      return `<div class="kr"><span class="n">${esc(k.label)}</span><span class="x num ${cls}">${k.fmt === 'usd' ? usd(k.actual) : num(k.actual)} / ${k.fmt === 'usd' ? usd(k.target) : num(k.target)}</span>${bullet(k.actual, k.target || 1, cls, k.expected)}<span class="src">${esc(clean(k.source))}</span></div>`; }).join('')
      + '<div class="foot">White tick = where we should be today. Targets come from the real plan, not from the number of accounts.</div>';
  }
  function ceo(p) {
    const st = W(p, 'stages'), nd = W(p, 'needs');
    const boardCard = card('stages', {icon: 'users', title: 'Accounts by stage', q: 'one record, all accounts', go: 'accounts', goLabel: 'Accounts', cls: 'o-board'}, st,
      d => boardHTML(d) + modelHTML(W(p, 'model')) + nextHTML(W(p, 'next')));
    const needs = card('needs', {icon: 'flag', title: 'Needs you', go: 'inbox', goLabel: 'Inbox', count: nd && nd.data ? nd.data.count : null, empty: 'Nothing needs you', emptySub: 'Bots handle the rest.', cls: 'o-needs'}, nd, d => needsHTML(d, 'ceo'));
    return `<div class="ph"><div><h1>Are we winning?</h1><p>Goal, accounts, timelines, and only what needs you.</p></div><div class="r">${nextLine(p)}</div></div>`
      + `<div class="ceo-stack">${scoreHTML(p)}<div class="g c12"><div class="s8 o-board">${boardCard}</div><div class="s4 o-needs">${needs}</div></div>`
      + `<div class="tlslot o-tl" id="cq-tl" aria-label="Production timeline and Test timeline"></div>`
      + `<div class="o-picks" id="cq-picks" aria-label="Producer picks"></div>`   /* v235: Producer source-picks, below the timelines */
      + `<div class="g c12"><div class="s7 o-money">${card('money', {icon: 'dollar', title: 'Money: account and cluster', q: 'month to date', go: 'funnel', goLabel: 'Funnel'}, W(p, 'money'), moneyHTML)}</div>`
      + `<div class="s5 o-week">${card('week', {icon: 'target', title: 'This week: plan vs actual', q: W(p, 'week') && W(p, 'week').data ? W(p, 'week').data.week : '', go: 'goals', goLabel: 'Goals'}, W(p, 'week'), weekHTML)}</div></div>`
      + (window.hfCarouselsHTML ? `<div class="g" data-crs-slot data-mode="ceo">${window.hfCarouselsHTML('ceo')}</div>` : '') + '</div>';   /* v245: read-only carousel summary */
  }
  function nextLine(p) { const n = W(p, 'next'); const i = n && n.data && n.data.items[0]; return i ? `Next: <b>${esc(clean(i.what))}</b> ${esc(i.at_ict || '')}` : ''; }

  /* ---------- COO ---------- */
  function coo(p) {
    const bl = W(p, 'blocked'), ib = W(p, 'inbox');
    const blocked = card('blocked', {icon: 'alert', title: 'Blocked now', count: bl && bl.data ? bl.data.count : null, go: 'accounts', goLabel: 'Accounts', empty: 'Nothing is blocked'}, bl,
      d => d.items.length ? `<ul style="list-style:none;margin:0;padding:0">${d.items.map(x => x.kind === 'problem'
        ? blocker({id: x.ref, title: x.title, what_happened: x.text, raised_by: x.raised_by || 'a bot', asked_ict: x.asked_ict || '', count: x.count || 1}, 'coo')
        : `<li class="item"><div class="t">${ic('phone')}<span>${esc(x.title)}</span></div><div class="m">${esc(x.text)}</div><div class="opts"><button type="button" class="btn" data-go="${esc(x.action.go)}">${esc(x.action.label)}</button></div></li>`).join('')}</ul>` : '');
    const inbox = card('inbox', {icon: 'chat', title: 'Your inbox', go: 'inbox', goLabel: 'Open', count: ib && ib.data ? ib.data.decisions.length + (ib.data.checklists || []).length : null, empty: 'Nothing needs you', emptySub: 'Only things a person must do reach you: logins, phones, hands-on fixes.'}, ib,
      d => needsHTML({...d, blockers: []}, 'coo'));
    const health = card('health', {icon: 'users', title: 'Account health', q: 'phones, logins, proxy, warm-up', go: 'accounts', goLabel: 'Accounts'}, W(p, 'health'),
      d => d.rows.length ? `<table><thead><tr><th scope="col">Account</th><th scope="col">Stage</th><th scope="col">Phone</th><th scope="col">Login</th><th scope="col">Proxy</th><th scope="col">Warm-up</th><th scope="col">Issue</th></tr></thead><tbody>`
        + d.rows.map(r => `<tr><td>${esc(clean(r.account))}</td><td>${esc(r.stage)}</td><td>${esc(r.phone)}</td><td><span class="chip ${r.login === 'ok' ? 'c-ok' : r.login === 'needed' ? 'c-bd' : 'c-gr'}"><span class="d"></span>${esc(r.login)}</span></td>`
          + `<td><span class="chip ${r.proxy === 'US' ? 'c-ok' : 'c-gr'}"><span class="d"></span>${esc(r.proxy)}</span></td><td>${esc(r.warmup)}</td><td class="${r.bad ? 'c-bd' : ''}">${esc(clean(r.issue))}</td></tr>`).join('')
        + `</tbody></table><div class="foot">${esc(d.note)}</div>` : '');
    const tasks = card('tasks', {icon: 'cal', title: 'Tasks by day', q: 'owner on each line', go: 'goals', goLabel: 'Goals', empty: 'No tasks for today or tomorrow'}, W(p, 'tasks'),
      d => (d.late.length ? `<div class="day c-bd">Late</div>${d.late.map(t => `<div class="task late"><span>${esc(clean(t.title))} <span class="mut">(${esc(t.day)})</span></span><span class="chip c-bd"><span class="d"></span>${esc(t.owner)}</span></div>`).join('')}` : '')
        + d.days.map(g => `<div class="day">${esc(g.label)}</div>` + (g.items.length ? g.items.map(t => `<div class="task${t.late ? ' late' : ''}"><span>${esc(clean(t.title))}</span><span class="chip ${t.owner === 'Elle' ? 'c-wa' : 'c-gr'}"><span class="d"></span>${esc(t.owner)}</span></div>`).join('') : '<div class="mut small">Nothing planned.</div>')).join(''));
    const stories = card('stories', {icon: 'share', title: 'Stories and daily ops', go: 'create', goLabel: 'Reels'}, W(p, 'stories'),
      d => d.rows.map(r => `<div class="task"><span>${esc(r.account)}</span><span class="ticks" aria-label="${r.hold ? 'held on purpose' : 'Stories this week'}">${r.days.map(x => `<i class="${r.hold ? 'hold' : x.n >= (d.per_day || 1) ? 'on' : r.late ? 'late' : ''}" title="${esc(x.date)}: ${x.n}"></i>`).join('')}</span></div>`).join('')
        + (d.hold_line ? `<div class="line"><span class="chip c-gr"><span class="d"></span>${esc(d.hold_line)}</span></div>` : '') + `<div class="foot">${esc(d.note)}</div>`);
    const bonus = card('bonus', {icon: 'share', title: 'FB / Snap bonus', go: 'funnel', goLabel: 'Funnel'}, W(p, 'bonus'),
      d => `<div class="line">${ic('film')} ${esc(d.fb_feed.line)}</div><div class="line">${ic('users')} ${esc(d.fb.line)}</div><div class="line">${ic('share')} ${esc(d.snap.line)}</div><div class="foot">${esc(d.note)}</div>`);
    const reads = card('reads', {icon: 'eye', title: 'Reads queue + Pixel', go: 'campaigns', goLabel: 'Tests', empty: 'No reads due'}, W(p, 'reads'),
      d => `<table><tbody>${d.rows.map(r => `<tr><td>${esc(clean(r.what))}</td><td class="r"><span class="chip ${r.late ? 'c-bd' : 'c-inf'}"><span class="d"></span>${esc(r.due)}</span></td></tr>`).join('')}`
        + `<tr><td>Pixel reader: ${esc(d.pixel.text)}</td><td class="r"><span class="chip ${d.pixel.level === 'ok' ? 'c-ok' : d.pixel.level === 'warn' ? 'c-wa' : 'c-bd'}"><span class="d"></span>${esc(d.pixel.word)}</span></td></tr></tbody></table>`);
    return `<div class="ph"><div><h1>Elle's hands-on queue</h1><p>Phones, logins, warm-ups and daily ops. Red only when late or blocked.</p></div></div>`
      + `<div class="g c12"><div class="s7">${blocked}</div><div class="s5">${inbox}</div></div>`
      + `<div class="g c12"><div class="s7">${health}</div><div class="s5">${tasks}</div></div>`
      + `<div class="g c12"><div class="s4">${stories}</div><div class="s4">${bonus}</div><div class="s4">${reads}</div></div>`
      + (window.hfCarouselsHTML ? `<div class="g" data-crs-slot data-mode="full">${window.hfCarouselsHTML('full')}</div>` : '')   /* v245: Carousels this week */
      + (window.hfWakesHTML ? `<div class="g" data-wk-slot>${window.hfWakesHTML()}</div>` : '');   /* v236: bot wakes */
  }

  /* ---------- ALL ---------- */
  const DOT = {working: 'c-ok', broken: 'c-bd', vincent: 'c-wa', hold: 'c-gr'};
  const FIC = {working: 'check', broken: 'alert', vincent: 'flag', hold: 'clock'};
  function all(p) {
    const pr = W(p, 'problems'), sp = W(p, 'spine');
    const plist = who => card('p-' + who, {icon: who === 'ceo' ? 'flag' : 'phone', title: who === 'ceo' ? 'Problems: Vincent' : 'Problems: Elle', count: pr && pr.data ? pr.data.lists[who].count : null,
      go: 'conquer/' + who, goLabel: who === 'ceo' ? 'CEO view' : 'COO view', empty: 'Nothing open'}, pr,
      d => { const l = d.lists[who]; const items = [...l.blockers, ...l.decisions];
        /* vstyle merge: 3 per list, the rest behind "Show N more" so both lists stay short beside each other */
        const show = probAll[who] ? items : items.slice(0, 3), hid = items.length - show.length;
        return items.length ? show.map(x => `<div class="item${x.kind === 'blocker' ? ' c-bd' : ''}" title="${esc(x.title)} · ${esc(x.raised_by)} · ${esc(x.asked_ict || '')}"><div class="t">${ic(x.kind === 'blocker' ? 'alert' : 'chat')}<span>${esc(x.title)}</span></div><div class="m">${esc(x.raised_by)} · ${esc(x.asked_ict || '')}</div></div>`).join('')
          + (hid ? `<button type="button" class="btn more-n" data-prob-more="${who}">Show ${hid} more</button>` : items.length > 3 ? `<button type="button" class="btn more-n" data-prob-more="${who}">Show fewer</button>` : '') : ''; });
    /* vstyle (Vincent: "so many words leading me not to get it at all ... i like the approach where i can see bottleneck"): the 12
       flowchart sections as one pipeline of status nodes (colour + icon + number); the words only for the step you tap */
    const spine = card('spine', {icon: 'flow', title: 'Pipeline', q: 'tap a step', go: 'sysmap', goLabel: 'System map'}, sp, d => {
      const cnt = {}; d.rows.forEach(r => { cnt[r.status] = (cnt[r.status] || 0) + 1; });
      const sum = [['broken', 'broken'], ['vincent', 'need you'], ['hold', 'on hold'], ['working', 'working']].filter(([k]) => cnt[k])
        .map(([k, l]) => `<span class="chip ${DOT[k]}"><span class="d"></span><b class="num">${cnt[k]}</b> ${l}</span>`).join('');
      const sel = d.rows.find(r => r.id === flowSel);
      return `<div class="pl-sum">${sum}</div><ol class="pipe">${d.rows.map(r => `<li class="st-${esc(r.status)}${sel === r ? ' on' : ''}"><button type="button" class="pn" data-step="${esc(r.id)}" aria-pressed="${sel === r}" aria-label="${r.n}. ${esc(r.title)}: ${esc(r.word)}">`
        + `<span class="dot ${DOT[r.status] || 'c-gr'}"><span class="no num">${r.n}</span><span class="bd">${ic(FIC[r.status] || 'clock', 11)}</span></span><span class="tt">${esc(r.title)}</span></button></li>`).join('')}</ol>`
        + (sel ? `<div class="pl-det st-${esc(sel.status)}" role="region" aria-label="${esc(sel.title)}"><div class="h"><span class="chip ${DOT[sel.status] || 'c-gr'}"><span class="d"></span>${esc(sel.word)}</span><b>${sel.n} · ${esc(sel.title)}</b>`
          + `<button type="button" class="more" data-go="${esc(sel.go)}">Open ${ic('chev', 14)}</button></div><p>${esc(clean(sel.summary))}</p>`
          + `<div class="body">${sel.schedule ? sched(sel.schedule) : [...(sel.nodes || [])].sort((a, b) => (a.status === 'working') - (b.status === 'working')).map(n => `<div class="mini"><div class="l"><span class="d ${DOT[n.status] || 'c-gr'}"></span> ${esc(clean(n.label))}</div><div class="v">${esc(clean(n.text || ''))}</div></div>`).join('')}</div></div>` : '');
    });
    /* vstyle merge (Vincent 2026-11-03: likes the earlier overview and the v234 ALL, wants them merged into one page): the earlier
       overview (hf-live #s-live: team map, Needs you, Stage B, tests, live log, spend, systems, timelines, inbox) and these blocks
       are interleaved by the cq-all CSS (flex order on #s-control): the pipeline right after the alerts, then the Problems lists;
       carousels + wakes after the Inbox, the widget-states reference folded last. */
    return `<div class="cq-x x-prob g c12"><div class="s6">${plist('ceo')}</div><div class="s6">${plist('coo')}</div></div>`
      + `<div class="cq-x x-flow">${spine}</div>`
      + `<div class="cq-x x-side g c12">`
      + (window.hfCarouselsHTML ? `<div class="s7" data-crs-slot data-mode="full">${window.hfCarouselsHTML('full')}</div>` : '')   /* v245: Carousels this week */
      + (window.hfWakesHTML ? `<div class="s5" data-wk-slot>${window.hfWakesHTML()}</div>` : '') + '</div>'   /* v236: bot wakes */
      + `<details class="cq-x x-ref cq-flow" id="cq-ref"${refOpen ? ' open' : ''}><summary>${ic('layers')}<span>Every widget has 4 states</span><span class="q">reference</span><span class="chev">${ic('chev')}</span></summary>${statesRef()}</details>`;
  }
  function sched(s) {
    const runs = [];
    (s.lanes || []).forEach(l => (l.items || []).forEach(i => runs.push({...i, lane: l.title, held: l.held})));
    return `<div class="runs">${runs.slice(0, 36).map(r => `<div class="run${r.held ? ' held' : ''}"><b>${esc(r.when)}</b>${esc(r.lane)}<br><span class="mut">${esc(r.what)}</span></div>`).join('')}</div>`
      + `<div class="mut small" style="grid-column:1/-1">${esc(s.note || '')} Static copy of flowchart section 12 (${runs.length} runs).</div>`;
  }
  function statesRef() {
    return `<div class="w"><div class="wh"><h2>${ic('layers')}Every widget has 4 states (reference)</h2><span class="q">same card, same size, no layout jump</span></div><div class="states">`
      + `<div class="w"><div class="wh"><h2>${ic('check')}Live</h2><span class="age">8 s old</span></div><div class="small">Data age shown on every card. Live push, 5 s poll fallback.</div></div>`
      + `<div class="w"><div class="wh"><h2>${ic('clock')}Loading</h2></div><div class="skel" style="width:85%"></div><div class="skel" style="width:60%"></div></div>`
      + `<div class="w stale"><div class="wh"><h2>${ic('alert')}Stale</h2><span class="age">4 min old</span></div><div class="wb small">Turns grey past 2x its refresh time.</div><div class="stl">Stale: retrying every 5 s.</div></div>`
      + `<div class="w"><div class="wh"><h2>${ic('ok')}Empty</h2></div><div class="emptyst">${ic('ok', 28)}<b>Nothing needs you</b><span>Bots handle the rest.</span></div></div></div></div>`;
  }

  /* ---------- shell: top bar, render, poll ---------- */
  function topHTML(p) {
    const chips = (p && p.top && p.top.chips) || [];
    const lv = {ok: 'c-ok', warn: 'c-wa', bad: 'c-bd'};
    return `<div class="seg" role="group" aria-label="View">${VIEWS.map(v => `<button type="button" data-view="${v}" aria-pressed="${v === view}">${v.toUpperCase()}</button>`).join('')}</div>`
      + (window.hfInboxEntry ? window.hfInboxEntry() : '')   /* v235: Inbox entry + unread badge next to the switch */
      + `<div class="fresh" id="cq-fresh"><span class="pulse" aria-hidden="true"></span><span>Live · as of <b class="num">${esc(p ? p.built_ict : '—')}</b> ${esc(p ? p.date_ict : '')}</span></div>`
      + `<div class="health" aria-label="Health">${chips.map(c => `<span class="hc" title="${esc((c.exceptions || []).join('; '))}"><span class="d ${lv[c.level] || 'c-gr'}"></span>${esc(c.label)}${c.exceptions && c.exceptions.length ? ` <span class="mut">(${esc(c.exceptions.join(', '))})</span>` : ''}</span>`).join('')}</div>`;
  }
  function root() {
    const sec = document.getElementById('s-control'); if (!sec) return null;
    let r = document.getElementById('cq');
    if (!r) { r = document.createElement('div'); r.id = 'cq'; r.innerHTML = '<a class="cq-skip" href="#cq-main">Skip to content</a><div class="top" id="cq-top"></div><div class="banner" id="cq-banner" role="status" hidden></div><div id="cq-main" tabindex="-1"></div>';
      const head = sec.querySelector(':scope>.hf-head'); head ? head.after(r) : sec.prepend(r); }
    return r;
  }
  function placeTimelines() {
    const slot = document.getElementById('cq-tl'); if (!slot) return;
    const row = document.querySelector('.lv2-tlrow');
    if (row && row.parentElement !== slot) { if (!row.__cqHome) row.__cqHome = {parent: row.parentElement, next: row.nextSibling};
      /* vstyle: moving a node drops its scroll, so each re-render threw both timelines back to their first week (September);
         keep every scroller where it was */
      const sc = [...row.querySelectorAll('[data-scroller]')].map(e => [e, e.__cqSl != null ? e.__cqSl : e.scrollLeft]);
      slot.append(row); sc.forEach(([e, x]) => { if (x) e.scrollLeft = x; e.__cqSl = null; }); }
    if (!row && !slot.children.length) slot.innerHTML = '<div class="w"><div class="skel"></div><div class="skel" style="width:70%"></div></div><div class="w"><div class="skel"></div><div class="skel" style="width:70%"></div></div>';
  }
  function unplaceTimelines() {
    const row = document.querySelector('#cq-tl .lv2-tlrow');
    if (row) row.querySelectorAll('[data-scroller]').forEach(e => { e.__cqSl = e.scrollLeft; });   /* vstyle: restored by placeTimelines */
    if (row && row.__cqHome && row.__cqHome.parent.isConnected) row.__cqHome.parent.insertBefore(row, row.__cqHome.next && row.__cqHome.next.parentNode === row.__cqHome.parent ? row.__cqHome.next : null);
  }
  function render() {
    const r = root(); if (!r) return;
    const p = DATA[view];
    $('#cq-top', r).innerHTML = topHTML(p);
    unplaceTimelines();
    const main = $('#cq-main', r);
    const focus = document.activeElement && main.contains(document.activeElement) && document.activeElement.id;
    const typed = {}; $$('form[data-answer] input', main).forEach(i => { if (i.value) typed[i.id] = i.value; });
    const open = $$('details.sec[open]', main).map(d => d.querySelector('.no') && d.querySelector('.no').textContent);
    const fl = $('#cq-ref', main); if (fl) refOpen = fl.open;
    allMode(view === 'all');
    main.innerHTML = view === 'ceo' ? ceo(p) : view === 'coo' ? coo(p) : all(p);
    Object.entries(typed).forEach(([id, v]) => { const i = document.getElementById(id); if (i) i.value = v; });
    if (open.length) $$('details.sec', main).forEach(d => { const n = d.querySelector('.no'); if (n && open.includes(n.textContent)) d.open = true; });
    if (focus) document.getElementById(focus)?.focus();
    if (view === 'ceo') placeTimelines();
    ages();
  }
  function ages() {
    const r = document.getElementById('cq'); if (!r) return;
    $$('.age[data-asof]', r).forEach(a => { const iso = a.dataset.asof; if (!iso) return; a.textContent = 'updated ' + ago(iso).replace(' old', ' ago') + (a.dataset.src ? ' · data ' + a.dataset.src : '');
      /* vstyle: the server rebuilds a view at most every 20-30 s and the page polls every 5 s, so 2x a 10 s refresh greyed Needs you
         half the time; grey only past 90 s (or 2x a slower refresh) = really stale */
      const stale = (Date.now() - new Date(iso).getTime()) / 1000 > Math.max(90, 2 * (Number(a.dataset.refresh) || 60));
      const w = a.closest('.w,.kpi,.strip'); if (w) w.classList.toggle('stale', stale); });
    const p = DATA[view], f = $('#cq-fresh', r), b = $('#cq-banner', r);
    if (f && p) f.classList.toggle('stale', (Date.now() - new Date(p.built_at).getTime()) / 1000 > 60);
    if (b) { const st = NET[url()]; if (lastFail && p) { b.hidden = false; b.innerHTML = `${ic('alert')} Connection problem (${esc(lastFail)}). Showing data from ${esc(p.built_ict)}; retrying ${st && st.next > Date.now() ? 'in ' + Math.ceil((st.next - Date.now()) / 1000) + ' s' : 'now'}. <button type="button" class="btn" data-retry>Retry now</button>`; }
      else if (lastFail && !p) { b.hidden = false; b.innerHTML = `${ic('alert')} Could not load Conquer (${esc(lastFail)}). <button type="button" class="btn" data-retry>Retry</button>`; }
      else b.hidden = true; }
  }
  const url = () => `/api/conquer/v1/${view}`;
  async function load(force) {
    if (legacy) return; if (busy) { pending = true; return; } const st = NET[url()];
    if (!force && st && st.next > Date.now() && st.fails) return;
    busy = true;
    try {
      const r = await hfFetch(url());
      if (!r.ok) { lastFail = r.error; if (r.data) DATA[view] = r.data; render(); return; }
      lastFail = null;
      if (r.status === 202 || (r.data && r.data.building && !r.data.widgets)) { render(); setTimeout(() => load(true), 1500); return; }
      if (r.fresh || !DATA[view]) { DATA[view] = r.data; render(); } else ages();
    } finally { busy = false; if (pending) { pending = false; setTimeout(() => load(true), 0); } }
  }
  const visible = () => !legacy && document.visibilityState === 'visible' && document.getElementById('s-control')?.classList.contains('on');
  function start() { if (timer) return; load(true); timer = setInterval(() => { if (visible()) load(); }, POLL); }
  function stop() { clearInterval(timer); timer = null; }

  /* ---------- actions ---------- */
  async function answer(pid, text, el) {
    const btn = el && el.querySelector('button[type=submit]'); if (btn) btn.disabled = true;
    const r = await hfFetch('/api/ops/answer', {body: {problem_id: pid, text}});
    answered[pid] = {...(answered[pid] || {}), ok: r.ok, msg: r.ok ? `Sent to ${clean(r.data.to || 'the owning agent')} ${r.data.at_ict ? 'at ' + r.data.at_ict : ''}. It closes when they act on your answer.` : `Not sent: ${clean(r.error)}`};
    if (r.ok) { NET[url()] && (NET[url()].etag = null); }
    render(); setTimeout(() => load(true), 900);
  }
  async function confirmItem(pid, key, btn) {
    btn.disabled = true;
    const r = await hfFetch('/api/conquer/v1/confirm', {body: {profile_id: pid, key}});
    answered[pid + ':' + key] = {ok: r.ok, msg: r.ok ? `Confirmed by ${r.data.by} ${r.data.at_ict}` : `Not saved: ${clean(r.error)}`};
    render(); setTimeout(() => load(true), 900);
  }
  function onClick(e) {
    const t = e.target;
    const vb = t.closest('[data-view]'); if (vb && vb.closest('#cq-top')) { setView(vb.dataset.view, true); return; }
    if (t.closest('[data-retry]')) { const st = NET[url()]; if (st) { st.next = 0; st.fails = 0; } load(true); return; }
    const go = t.closest('[data-go]'); if (go) { e.preventDefault(); e.stopPropagation(); const k = go.dataset.go;
      if (k.startsWith('conquer/')) setView(k.split('/')[1], true); else window.tab(k); return; }
    const ps = t.closest('[data-step]'); if (ps) { flowSel = flowSel === ps.dataset.step ? null : ps.dataset.step; render(); return; }
    const pm = t.closest('[data-prob-more]'); if (pm) { const w = pm.dataset.probMore; probAll[w] = !probAll[w]; render(); return; }
    const mn = t.closest('[data-needs-more]'); if (mn) { const w = mn.dataset.needsMore; needsAll[w] = !needsAll[w]; render(); return; }
    const cl = t.closest('[data-clamp]'); if (cl) { const pid = cl.closest('[data-pid]')?.dataset.pid;   /* vstyle: tap the context to read all */
      if (pid) { answered[pid] = {...(answered[pid] || {}), open: !(answered[pid] || {}).open}; } cl.classList.toggle('open'); return; }
    const nt = t.closest('[data-note]'); if (nt) { const li = nt.closest('[data-pid]'); const pid = li.dataset.pid; answered[pid] = {...(answered[pid] || {}), note: true};
      li.classList.add('ask'); nt.setAttribute('aria-expanded', 'true'); li.querySelector('.ans input')?.focus(); return; }
    const o = t.closest('.opt'); if (o) { const li = o.closest('[data-pid]'); const pid = li.dataset.pid; answered[pid] = {...(answered[pid] || {}), choice: o.dataset.opt};
      $$('.opt:not([data-note])', li).forEach(x => x.setAttribute('aria-pressed', String(x === o))); li.classList.add('ask'); return; }
    const c = t.closest('[data-confirm]'); if (c) { confirmItem(c.dataset.confirm, c.dataset.key, c); }
  }
  function onSubmit(e) {
    const f = e.target.closest('form[data-answer]'); if (!f) return; e.preventDefault();
    const pid = f.dataset.answer, note = (f.querySelector('input').value || '').trim(), choice = (answered[pid] || {}).choice;
    const li = f.closest('[data-pid]'), isDecision = li && li.querySelector('.opts');
    if (isDecision && !choice && !note) { answered[pid] = {...(answered[pid] || {}), ok: false, msg: 'Pick an option or write a note first.'}; render(); return; }
    answer(pid, [choice, note].filter(Boolean).join(' — ') || 'Done', f);
  }

  /* ---------- view switch + hash ---------- */
  function setView(v, push) {
    if (v === 'legacy') { setLegacy(true); return; }
    if (!VIEWS.includes(v)) v = 'ceo';
    setLegacy(false); view = v;
    try { localStorage.setItem(LS, v); } catch (e) {}
    if (push !== false) history.replaceState(null, '', '#conquer/' + v);
    if (!document.getElementById('s-control')?.classList.contains('on')) { window.tab('control'); return; }
    highlight('control'); render(); load(true);
  }
  /* vstyle: ALL = the earlier overview (hf-live #s-live + the other Conquer panels), opened, in its pre-v230 order */
  function allMode(on) {
    const sec = document.getElementById('s-control'); if (!sec) return;
    sec.classList.toggle('cq-all', on && !legacy);
    const more = document.getElementById('lv2-more'); if (on && more && !more.open) more.open = true;
  }
  function setLegacy(on) {
    legacy = on; const sec = document.getElementById('s-control'); if (!sec) return;
    if (on) sec.classList.remove('cq-all');
    sec.classList.toggle('cq-on', !on); document.body.classList.toggle('cq-mode', !on);
    if (on) { unplaceTimelines(); history.replaceState(null, '', '#conquer/legacy'); stop(); }
  }
  window.hfConquer = {legacy: () => legacy, view: () => view, setView, reload: () => load(true)};
  window.hfCqKit = {card, ic, esc, ago, ictOf, clean, num};   /* v235: the Inbox page + Producer picks reuse this card chrome */
  window.hfConquerHome = w => legacy ? 's-control' : ({bonus: 's-funnel', fbfeed: 's-funnel', dailyops: 's-create'}[w] || 's-control');

  /* ---------- nav: 10 pages (old tabs stay in the DOM, hidden, so every old link / hash still works) ---------- */
  const PAGES = [
    ['Command', [['control', 'Conquer', ['control', 'ceo', 'coo', 'live']]]],
    ['Work', [['campaigns', 'Tests', ['campaigns']], ['create', 'Reels', ['create', 'myreels', 'claudejobs', '/whiteboard/']], ['accounts', 'Accounts', ['accounts']], ['usr', 'USR', ['usr']]]],
    ['Grow', [['funnel', 'Funnel', ['funnel', 'bridge']], ['market', 'Market', ['market', 'positioning', 'icppos', '/clusters/']]]],
    ['Plan', [['goals', 'Goals', ['goals', 'weekly']]]],
    ['System', [['sysmap', 'System', ['sysmap', 'autopilot', 'engine']], ['settings', 'Settings', ['settings', 'setup', 'team']]]],
  ];
  const SUBLABEL = {create: 'Reels', myreels: 'My Reels', claudejobs: 'Reels Factory', '/whiteboard/': 'Reel Board', funnel: 'Funnel', bridge: 'Bridge links',
    market: 'Trends & Library', positioning: 'Competitors', icppos: 'ICP x Position', '/clusters/': 'Strategy Clusters', sysmap: 'System map', autopilot: 'Autopilot',
    engine: 'Engine', settings: 'Settings', setup: 'Setup', team: 'Team'};
  const owner = k => { for (const [, ps] of PAGES) for (const [key, , m] of ps) if (m.includes(k)) return key; return null; };
  function buildNav() {
    const nav = document.querySelector('.hf-nav'); if (!nav || nav.dataset.cq === '1') return;
    const byKey = k => k.startsWith('/') ? [...nav.querySelectorAll('a.tab')].find(a => a.getAttribute('href') === k) : nav.querySelector(`.tab[data-tab="${k}"]`);
    let sys = byKey('sysmap');
    if (!sys) { sys = document.createElement('div'); sys.className = 'tab'; sys.dataset.tab = 'sysmap'; sys.setAttribute('role', 'button'); sys.tabIndex = 0;
      sys.innerHTML = `<span class="e">${ic('flow', 18)}</span>`; sys.onclick = () => window.tab('sysmap'); sys.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); window.tab('sysmap'); } }; }
    const tops = new Set();
    nav.querySelectorAll(':scope>.hf-group').forEach(g => g.remove());
    const sp = nav.querySelector(':scope>.hf-sp');
    for (const [grp, ps] of PAGES) {
      const g = document.createElement('div'); g.className = 'hf-group'; g.textContent = grp; nav.insertBefore(g, sp || null);
      for (const [key, label] of ps) { const el = key === 'sysmap' ? sys : byKey(key); if (!el) continue; tops.add(el);
        [...el.childNodes].filter(n => n.nodeType === 3).forEach(n => n.remove()); el.append(label); el.classList.remove('cq-merged'); nav.insertBefore(el, sp || null); }
    }
    nav.querySelectorAll('.tab').forEach(el => { if (!tops.has(el)) el.classList.add('cq-merged'); });
    nav.dataset.cq = '1';
    if (!nav.__cqObs) { nav.__cqObs = new MutationObserver(() => nav.querySelectorAll('.tab').forEach(el => { if (!tops.has(el) && !el.classList.contains('cq-merged')) el.classList.add('cq-merged'); }));
      nav.__cqObs.observe(nav, {childList: true}); }
  }
  function subnav(key) {
    const page = owner(key); if (!page) return;
    const members = (PAGES.flatMap(([, ps]) => ps).find(p => p[0] === page) || [])[2] || [];
    const real = members.filter(m => m.startsWith('/') || document.getElementById('s-' + m));
    if (real.length < 2 || page === 'control') return;
    const sec = document.getElementById('s-' + key); if (!sec) return;
    let bar = sec.querySelector(':scope>.cq-subnav');
    if (!bar) { bar = document.createElement('nav'); bar.className = 'cq-subnav'; bar.setAttribute('aria-label', 'Sections of this page');
      const head = sec.querySelector(':scope>.hf-head'); head ? head.after(bar) : sec.prepend(bar);
      bar.addEventListener('click', e => { const b = e.target.closest('button[data-sub]'); if (b) window.tab(b.dataset.sub); }); }
    bar.innerHTML = real.map(m => m.startsWith('/') ? `<a href="${m}">${esc(SUBLABEL[m] || m)} ↗</a>` : `<button type="button" data-sub="${m}"${m === key ? ' aria-current="page"' : ''}>${esc(SUBLABEL[m] || m)}</button>`).join('');
    sec.querySelectorAll(':scope>.hf-subtabs').forEach(x => { x.style.display = 'none'; });
  }
  function highlight(key) {
    const page = owner(key) || key;
    document.querySelectorAll('.hf-nav .tab').forEach(e => e.classList.toggle('on', !e.classList.contains('cq-merged') && e.dataset.tab === page));
  }

  /* ---------- System page: needs-rewrite count + bots/logs moved from Conquer ---------- */
  async function systemExtras() {
    const sec = document.getElementById('s-sysmap'); if (!sec) return;
    let box = sec.querySelector('#cq-rewrite');
    if (!box) { box = document.createElement('div'); box.id = 'cq-rewrite'; box.className = 'cq-sys'; box.setAttribute('aria-live', 'polite');
      const at = sec.querySelector(':scope>.cq-subnav') || sec.querySelector(':scope>.hf-head'); if (at) at.after(box); else sec.prepend(box); }
    const r = await hfFetch('/api/conquer/v1/all');
    const d = r.data && r.data.widgets && r.data.widgets.problems && r.data.widgets.problems.data;
    if (!d) { box.innerHTML = `<h2>Needs rewrite</h2><div class="m">${r.ok ? 'Loading…' : 'Could not load: ' + esc(clean(r.error))}</div>`; if (r.status === 202) setTimeout(systemExtras, 1500); return; }
    box.innerHTML = `<h2>Needs rewrite: <span class="num">${d.needs_rewrite_n}</span></h2><div class="m">Bot asks that lack what happened, 2-3 options, a recommendation or what changes. Vincent and Elle do not see them; each went back to the bot that raised it (one card, v230 routing). Records are kept; nothing was answered.</div>`
      + (d.needs_rewrite.length ? `<ul>${d.needs_rewrite.map(x => `<li><b>${esc(x.raiser)}</b>: ${esc(clean(x.title))} <span class="m">(${esc(x.reason)}; for ${x.owner === 'ceo' ? 'Vincent' : 'Elle'})</span></li>`).join('')}</ul>` : '<div class="m">None.</div>');
    const more = document.getElementById('lv2-more');
    if (more && !legacy && more.parentElement !== sec) { if (!more.__cqHome) more.__cqHome = {parent: more.parentElement}; sec.append(more); more.open = true; }
  }

  /* ---------- Tests page: "Where each live test goes" + next steps live there now ---------- */
  function testsExtras() {
    const sec = document.getElementById('s-campaigns'); if (!sec || legacy) return;
    let slot = sec.querySelector('#cq-ns-slot');
    if (!slot) { slot = document.createElement('div'); slot.id = 'cq-ns-slot'; const at = sec.querySelector(':scope>.cq-subnav') || sec.querySelector(':scope>.hf-head'); if (at) at.after(slot); else sec.prepend(slot); }
    const ns = document.querySelector('#hf-today #hf-next-steps');
    if (ns) { slot.querySelectorAll('#hf-next-steps').forEach(x => x.remove()); slot.append(ns); }
  }

  /* ---------- tab wrapper (outermost): views, redirects, nav, homes ---------- */
  function wrapTab() {
    const prev = window.tab; if (typeof prev !== 'function' || prev.__cq) return;
    const w = function (k, ...a) {
      if (k === 'ceo' || k === 'coo') { view = k; try { localStorage.setItem(LS, k); } catch (e) {} k = 'control'; }
      if (k === 'live' || k === 'conquer' || k === 'today') k = 'control';
      if (k === 'weekly') k = 'goals';
      const r = prev.call(this, k, ...a);
      highlight(k); subnav(k);
      if (k === 'control') { if (!legacy) { document.getElementById('s-control').classList.add('cq-on'); document.body.classList.add('cq-mode'); history.replaceState(null, '', '#conquer/' + view); render(); start(); } else history.replaceState(null, '', '#conquer/legacy'); }
      else stop();
      if (k === 'sysmap') systemExtras();
      if (k === 'campaigns') testsExtras();
      if (k === 'goals') setTimeout(() => document.getElementById('hf-weekly-planner')?.scrollIntoView({block: 'nearest'}), 0);
      return r;
    };
    w.__cq = true; window.tab = w;
  }
  function fromHash() {
    const h = location.hash;
    if (/^#inbox(\/(ceo|coo))?$/.test(h)) return true;   /* v235: hf-inbox.js opens the Inbox page */
    let m;
    if ((m = h.match(/^#conquer\/(\w+)/))) { if (m[1] === 'legacy') { setLegacy(true); window.tab('control'); } else { legacy = false; view = VIEWS.includes(m[1]) ? m[1] : view; window.tab('control'); } return true; }
    if (h === '#ceo' || h === '#coo') { setView(h.slice(1)); return true; }
    if (['#conquer', '#control', '#today', '#live'].includes(h)) { window.tab('control'); return true; }
    if (h === '#weekly') { window.tab('goals'); history.replaceState(null, '', '#goals'); return true; }
    if (h === '#goals' || h === '#tests' || h === '#system') { window.tab({'#goals': 'goals', '#tests': 'campaigns', '#system': 'sysmap'}[h]); return true; }
    return false;
  }

  function boot() {
    if (mounted) return; mounted = true;
    wrapTab(); buildNav();
    const sec = document.getElementById('s-control');
    if (sec && !legacy) { sec.classList.add('cq-on'); document.body.classList.add('cq-mode'); }
    root();
    const r = document.getElementById('cq');
    r.addEventListener('click', onClick); r.addEventListener('submit', onSubmit);
    document.addEventListener('hf:dash-summary', () => { if (visible()) load(); });
    document.addEventListener('visibilitychange', () => { if (visible()) load(true); });
    window.addEventListener('hashchange', () => setTimeout(fromHash, 0));
    // the old Conquer children keep their hidden home; watch for the timelines row and the next-steps card being (re)built
    new MutationObserver(() => { if (!legacy && view === 'ceo' && document.querySelector('.lv2-tlrow') && !document.querySelector('#cq-tl .lv2-tlrow')) placeTimelines();
      if (!legacy && document.querySelector('#hf-today #hf-next-steps') && document.getElementById('s-campaigns')?.classList.contains('on')) testsExtras(); })
      .observe(document.body, {childList: true, subtree: true});
    setInterval(ages, 5000);
    const cur = document.querySelector('section.on'); if (cur) { const k = cur.id.slice(2); highlight(k); subnav(k); if (k === 'sysmap') systemExtras(); if (k === 'campaigns') testsExtras(); }
    if (!fromHash()) { if (sec && sec.classList.contains('on')) { history.replaceState(null, '', '#conquer/' + view); render(); start(); } }
    setTimeout(buildNav, 1500); setTimeout(() => { const n = document.querySelector('.hf-nav'); if (n) { n.dataset.cq = ''; buildNav(); } const on = document.querySelector('section.on'); if (on) highlight(on.id.slice(2)); }, 4000);
  }
  const go = () => ME.then(m => { if (m && VIEWS.includes(m.role) && !/^#conquer\/\w+/.test(location.hash)) view = m.role; }).finally(boot);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(go, 0)); else setTimeout(go, 0);
})();
