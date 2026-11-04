/* v235 personal Inbox (Vincent = CEO, Elle = COO) + Producer source-picks widget (task_v235). Owner words, Vincent (CEO), Oct 29 2026 ICT:
   09:06 "maybe we should develop an Inbox page for both elles and me , the inbox wll pull the task that need me and any agent that need me
   answer if needed"; 09:07 "make it clean with UI ux prox max on claude"; 09:02 C2 Production stays held "until we finish all the dashboard
   and theres a widge tto see what the Producer pick".
   Reuses v234 (hf-conquer.js): window.hfFetch (15 s AbortController, backoff, last good payload, ETag/304) and window.hfCqKit (card chrome,
   icons, escaping, ages). No second fetch helper, card style or timeline renderer. Inbox = section#s-inbox (#inbox, #inbox/ceo, #inbox/coo),
   opened from the Inbox entry in the Conquer top bar (nav stays 10 pages). Data: GET /api/inbox?role=me (login-based), POST /api/inbox/answer
   (existing v230 answer path), POST /api/inbox/seen. Picks: GET /api/producer-picks (read-only; never lifts or changes a hold).
   Test IDs never appear in text, titles or aria labels (ids only in data-attributes). All times ICT. */
(() => {
  'use strict';
  const K = () => window.hfCqKit;
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const CAMP = /\bcamp_\d{3,8}\b/g;
  const clean = s => String(s == null ? '' : s).replace(CAMP, 'the test');
  const ic = (k, sz) => (K() ? K().ic(k, sz) : '');
  const ictNow = () => new Date().toLocaleTimeString('en-GB', {timeZone: 'Asia/Bangkok', hour: '2-digit', minute: '2-digit'}) + ' ICT';
  const ageTxt = h => h == null ? '' : h < 1 ? `${Math.max(1, Math.round(h * 60))} min` : h < 48 ? `${Math.round(h)} h` : `${Math.round(h / 24)} d`;
  const API = '/api/inbox?role=me', PK = '/api/producer-picks';
  const fetchJ = (u, o) => window.hfFetch ? window.hfFetch(u, o) : Promise.resolve({ok: false, error: 'dashboard not ready'});

  /* ============================== Inbox: state ============================== */
  const S = {d: null, err: null, at: 0, sel: null, filter: 'all', bot: '', choice: {}, sent: {}, drafts: {}, lastPush: 0, busy: false, baseTitle: null};

  function count() { return S.d && S.d.role ? (S.d.counts || {}).unanswered || 0 : 0; }
  function setTitle() {
    if (S.baseTitle == null) S.baseTitle = document.title.replace(/^\(\d+\)\s*/, '');
    const n = count(); const t = n > 0 ? `(${n}) ${S.baseTitle}` : S.baseTitle; if (document.title !== t) document.title = t;
  }
  // the Inbox entry in the Conquer top bar (v234 topHTML calls this next to the CEO / COO / ALL switch)
  window.hfInboxEntry = () => {
    const n = count(), nw = S.d && S.d.counts ? S.d.counts.new : 0;
    const lab = n ? `Inbox, ${n} unanswered${nw ? `, ${nw} new` : ''}` : 'Inbox, nothing needs you';
    return `<button type="button" class="ib-entry" data-inbox aria-label="${esc(lab)}" title="${esc(lab)}">${ic('chat', 16)}<span>Inbox</span>`
      + (n ? `<span class="ib-badge num" aria-hidden="true">${n > 99 ? '99+' : n}</span>` : '') + (nw ? '<span class="ib-new" aria-hidden="true"></span>' : '') + '</button>';
  };
  function paintEntries() { $$('.ib-entry').forEach(b => { const w = document.createElement('div'); w.innerHTML = window.hfInboxEntry(); b.replaceWith(w.firstChild); }); setTitle(); }

  async function load(force) {
    if (S.busy && !force) return; S.busy = true;
    try {
      const r = await fetchJ(API);
      if (!r.ok) { S.err = r.error || 'could not load'; if (r.data) S.d = r.data; }
      else if (r.status === 202 || (r.data && r.data.building)) { S.err = null; setTimeout(() => load(true), 1500); }
      else { S.err = null; if (r.fresh || !S.d) { S.d = r.data; S.at = Date.now(); } }
    } finally { S.busy = false; }
    paintEntries();
    if (onPage()) render();
  }
  const onPage = () => document.getElementById('s-inbox')?.classList.contains('on');

  /* ============================== Inbox: page ============================== */
  function section() {
    let sec = document.getElementById('s-inbox');
    if (!sec) { sec = document.createElement('section'); sec.className = 'inbox'; sec.id = 's-inbox';
      const after = document.getElementById('s-control'); after ? after.after(sec) : document.querySelector('.wrap')?.append(sec);
      sec.innerHTML = '<div id="ib"><a class="cq-skip" href="#ib-list">Skip to the list</a><div class="top" id="ib-top"></div><div class="banner" id="ib-banner" role="status" hidden></div><div id="ib-main"></div></div>';
      const r = $('#ib', sec); r.addEventListener('click', onClick); r.addEventListener('submit', onSubmit); r.addEventListener('input', onInput); r.addEventListener('change', onChange); }
    return sec;
  }
  const GROUPS = [['blockers', 'Blockers', 'alert'], ['decisions', 'Decisions', 'chat'], ['tasks', 'Board tasks', 'cal']];
  function visibleItems() {
    const it = (S.d && S.d.items) || [];
    return it.filter(x => (S.filter === 'all' || x.group === S.filter) && (!S.bot || x.bot === S.bot) && !S.sent[x.key]);
  }
  function topHTML() {
    const d = S.d || {}, c = d.counts || {};
    const bots = [...new Set(((d.items) || []).map(x => x.bot))].sort();
    const seg = [['all', 'All', c.unanswered], ['blockers', 'Blockers', c.blockers], ['decisions', 'Decisions', c.decisions], ['tasks', 'Tasks', c.tasks]]
      .map(([k, l, n]) => `<button type="button" data-filter="${k}" aria-pressed="${S.filter === k}">${l}${n ? ` <span class="num ib-n">${n}</span>` : ''}</button>`).join('');
    return `<button type="button" class="btn ib-back" data-back aria-label="Back to Conquer">${ic('chev', 14)}<span>Conquer</span></button>`
      + `<h1 class="ib-h">Inbox</h1><span class="ib-who">${d.person ? esc(d.person) + (d.role ? ` (${d.role.toUpperCase()})` : '') : ''}</span>`
      + (d.role ? `<div class="seg" role="group" aria-label="Filter">${seg}</div>`
        + `<label class="ib-bot"><span class="sr">Bot</span><select data-botf aria-label="Filter by bot"><option value="">All bots</option>${bots.map(b => `<option${b === S.bot ? ' selected' : ''}>${esc(b)}</option>`).join('')}</select></label>` : '')
      + `<div class="fresh${S.at && Date.now() - S.at > 60000 ? ' stale' : ''}"><span class="pulse" aria-hidden="true"></span><span>as of <b class="num">${esc(d.built_ict || '—')}</b></span></div>`;
  }
  function row(x) {
    const late = x.deadline && x.deadline.late, dl = x.deadline && x.deadline.date ? x.deadline.label.replace(/^due /, '').replace(/ ICT$/, '') : '';
    return `<li role="option" tabindex="${x.key === S.sel ? 0 : -1}" aria-selected="${x.key === S.sel}" class="ib-row${x.state === 'new' ? ' is-new' : ''}" data-key="${esc(x.key)}">`
      + `<span class="ib-dot" aria-hidden="true"></span><span class="ib-t">${esc(clean(x.title))}</span>`
      + `<span class="ib-meta"><span>${esc(x.bot)}</span><span class="num">${esc(ageTxt(x.age_h))}</span>${dl ? `<span class="ib-dl${late ? ' late' : ''}">${late ? 'late · ' : ''}${esc(dl)}</span>` : ''}</span>`
      + `<span class="sr">${x.state === 'new' ? 'new' : 'seen'}</span></li>`;
  }
  function listHTML() {
    const its = visibleItems(), d = S.d;
    let h = '';
    for (const [g, l, i] of GROUPS) {
      const xs = its.filter(x => x.group === g); if (!xs.length) continue;
      h += `<div class="ib-gh" id="ib-g-${g}">${ic(i, 14)}<span>${l}</span><span class="num">${xs.length}</span></div><ul role="listbox" aria-labelledby="ib-g-${g}" class="ib-ul">${xs.map(row).join('')}</ul>`;
    }
    const ans = ((d && d.answered_today) || []).concat(Object.values(S.sent).filter(s => s.item && !((d && d.answered_today) || []).some(a => a.key === s.item.key)).map(s => ({key: s.item.key, title: s.item.title, bot: s.item.bot, at_ict: s.at, answer: s.text})));
    if (ans.length) h += `<details class="ib-ans"><summary>${ic('ok', 14)}<span>Answered today</span><span class="num">${ans.length}</span></summary><ul class="ib-ul">${ans.map(a => `<li class="ib-arow"><span class="ib-t">${esc(clean(a.title))}</span><span class="ib-meta"><span>${esc(a.bot || '')}</span><span class="num">${esc(String(a.at_ict || '').replace(/^.* (\d\d:\d\d ICT)$/, '$1'))}</span></span></li>`).join('')}</ul></details>`;
    return h;
  }
  function detailHTML(x) {
    if (!x) return `<div class="emptyst ib-pick">${ic('chat', 28)}<b>Pick an item</b><span>j / k to move, 1-3 to pick an option, Enter to send, Esc to close.</span></div>`;
    const ch = S.choice[x.key], s = S.sent[x.key];
    const meta = [`Asked by <b>${esc(x.bot)}</b>`, x.age_h != null ? `<span class="num">${esc(ageTxt(x.age_h))}</span> ago` : '', x.asked_ict ? `<span class="num">${esc(x.asked_ict)}</span>` : '',
      x.deadline && x.deadline.date ? `<span class="${x.deadline.late ? 'c-bd' : ''}">${esc(x.deadline.label)}</span>` : ''].filter(Boolean).join(' · ');
    const opts = x.options.map((o, i) => `<div class="ib-opt"><button type="button" class="opt${o.recommended ? ' rec' : ''}" data-opt="${i}" aria-pressed="${ch === i}" aria-describedby="ib-wc-${i}"><span class="ib-k num" aria-hidden="true">${i + 1}</span><span>${esc(clean(o.label))}</span>${o.recommended ? '<span class="star">Recommended</span>' : ''}</button>`
      + `<div class="ib-wc" id="ib-wc-${i}">${esc(clean(o.changes))}</div></div>`).join('');
    const kind = {blocker: 'Blocker', decision: 'Decision', task: 'Board task'}[x.kind] || 'Item';
    const sendLbl = ch != null ? `Send: ${clean(x.options[ch].label)}` : 'Send';
    return `<article class="ib-item" aria-labelledby="ib-title">`
      + `<div class="ib-kind${x.kind === 'blocker' ? ' c-bd' : ''}">${ic(x.kind === 'blocker' ? 'alert' : x.kind === 'task' ? 'cal' : 'chat', 14)}${kind}${x.status === 'parked' ? ' · parked' : ''}</div>`
      + `<h2 id="ib-title">${esc(clean(x.title))}</h2><div class="ib-m">${meta}</div>`
      + (x.link && x.link.label ? `<button type="button" class="ib-link" data-link data-ref="${esc(x.link.ref || '')}">${ic('target', 14)}<span>${esc(clean(x.link.label))}</span></button>` : '')
      + `<h3 class="ib-sh">What happened</h3><p class="ib-wh">${esc(clean(x.what_happened))}</p>`
      + (x.recommendation ? `<div class="ib-rec"><b>${esc(x.bot)} recommends</b> ${esc(clean(x.recommendation))}</div>` : '')
      + (opts ? `<h3 class="ib-sh">Options</h3><div class="ib-opts" role="group" aria-label="Options">${opts}</div>` : '')
      + (s ? `<div class="sent${s.ok ? '' : ' c-bd'}" role="status">${esc(s.msg)}</div>` : '')
      + `<form class="ib-reply" data-key="${esc(x.key)}"><label for="ib-ta">Reply in your own words${ch != null ? ' (sent with the option)' : ''}</label>`
      + `<textarea id="ib-ta" rows="3" maxlength="2000" placeholder="Optional. Goes straight to ${esc(x.bot)}.">${esc(S.drafts[x.key] || '')}</textarea>`
      + `<div class="ib-acts"><button class="btn p" type="submit"${s && s.ok ? ' disabled' : ''}>${ic('send', 14)}<span>${esc(sendLbl)}</span></button><span class="ib-hint">Enter sends · Shift+Enter new line</span></div></form>`
      + ((x.sources || []).length ? `<div class="ib-src">${x.sources.map(esc).join(' · ')}</div>` : '')
      + ((x.history || []).length ? `<details class="ib-hist"><summary>History (${x.history.length})</summary><ul>${x.history.map(h => `<li><span class="num">${esc(h.at_ict || '')}</span> ${esc(clean(h.line))}</li>`).join('')}</ul></details>` : '')
      + `</article>`;
  }
  function render() {
    section();
    const top = $('#ib-top'), main = $('#ib-main'), ban = $('#ib-banner'); if (!top) return;
    top.innerHTML = topHTML();
    const d = S.d;
    if (ban) { if (S.err && d) { ban.hidden = false; ban.innerHTML = `${ic('alert')} Connection problem (${esc(clean(S.err))}). Showing your Inbox from ${esc(d.built_ict || '')}; retrying. <button type="button" class="btn" data-retry>Retry now</button>`; } else ban.hidden = true; }
    const focusKey = document.activeElement && document.activeElement.closest && document.activeElement.closest('.ib-row') && document.activeElement.dataset.key;
    const typing = document.activeElement && document.activeElement.id === 'ib-ta';
    if (!d && !S.err) { main.innerHTML = `<div class="ib-grid" aria-busy="true"><div class="w ib-list"><div class="skel" style="width:70%"></div><div class="skel"></div><div class="skel" style="width:85%"></div><div class="skel" style="width:60%"></div></div><div class="w ib-detail"><div class="skel" style="width:50%"></div><div class="skel"></div><div class="skel" style="width:90%"></div></div></div>`; return; }
    if (!d && S.err) { main.innerHTML = `<div class="w"><div class="err" role="alert">${ic('alert')}<span>Could not load your Inbox: ${esc(clean(S.err))}</span><button type="button" class="btn" data-retry>${ic('retry', 14)} Retry</button></div></div>`; return; }
    if (!d.role) { main.innerHTML = `<div class="w"><div class="emptyst">${ic('eye', 28)}<b>The Inbox is personal</b><span>Sign in as Vincent or Elle to see your own items. Nothing to show here.</span></div></div>`; return; }
    const its = visibleItems();
    if (S.sel === null || (S.sel && !its.some(x => x.key === S.sel))) S.sel = matchMedia('(max-width:900px)').matches ? '' : (its[0] && its[0].key) || '';   // '' = closed on purpose (Esc / List)
    const want = (location.hash.match(/^#inbox\/(ceo|coo)/) || [])[1];
    const note = want && want !== d.role ? `<div class="ib-note">${ic('eye', 14)} You are signed in as ${esc(d.person)}; this is your Inbox. ${want === 'coo' ? "Elle's" : "Vincent's"} items stay on ${want === 'coo' ? 'hers' : 'his'}.</div>` : '';
    const esl = d.escalation ? `<div class="ib-note">${ic('flag', 14)} ${esc(d.escalation.text)}</div>` : '';
    if (!its.length && !(d.items || []).length) {
      main.innerHTML = note + esl + `<div class="w ib-empty"><div class="emptyst">${ic('ok', 28)}<b>${esc(d.empty_text || 'Nothing needs you')}</b><span>${d.last_answer_ict ? 'Last answered ' + esc(d.last_answer_ict) + '.' : 'Bots handle the rest.'}</span></div>${listHTML() ? `<div class="ib-list">${listHTML()}</div>` : ''}</div>`;
      return;
    }
    if (typing && $('#ib-detail-body') && $('#ib-detail-body').dataset.key === S.sel) { $('#ib-list-body').innerHTML = listHTML() || '<div class="emptyst"><b>Nothing in this filter</b></div>'; return; }
    const x = its.find(i => i.key === S.sel);
    main.innerHTML = note + esl + `<div class="ib-grid${S.sel ? ' has-sel' : ''}"><nav class="w ib-list" id="ib-list" aria-label="Inbox items"><div id="ib-list-body">${listHTML() || '<div class="emptyst"><b>Nothing in this filter</b></div>'}</div></nav>`
      + `<div class="w ib-detail" id="ib-detail" aria-live="polite"><button type="button" class="btn ib-close" data-close aria-label="Back to the list">${ic('chev', 14)}<span>List</span></button><div id="ib-detail-body" data-key="${esc(S.sel || '')}">${detailHTML(x)}</div></div></div>`;
    if (focusKey) $(`.ib-row[data-key="${CSS.escape(focusKey)}"]`)?.focus();
    if (x && x.state === 'new') seen(x);
  }
  let seenT = null;
  function seen(x) {
    clearTimeout(seenT);
    seenT = setTimeout(async () => { if (S.sel !== x.key || x.state !== 'new') return; x.state = 'seen';
      const r = await fetchJ('/api/inbox/seen', {body: {keys: [x.key]}}); if (r.ok) { if (S.d && S.d.counts) S.d.counts.new = Math.max(0, (S.d.counts.new || 1) - 1); paintEntries(); $(`.ib-row[data-key="${CSS.escape(x.key)}"]`)?.classList.remove('is-new'); } }, 1200);
  }
  function pick(key, focus) {
    S.sel = key; render();
    if (focus) $(`.ib-row[data-key="${CSS.escape(key)}"]`)?.focus();
    if (matchMedia('(max-width:900px)').matches) $('#ib-detail')?.scrollIntoView({block: 'start'});
  }
  async function send(key) {
    const x = ((S.d && S.d.items) || []).find(i => i.key === key); if (!x) return;
    const text = (S.drafts[key] || '').trim(), ch = S.choice[key];
    if (ch == null && !text) { S.sent[key] = {ok: false, msg: 'Pick an option or write a reply first.'}; render(); setTimeout(() => { if (S.sent[key] && !S.sent[key].ok) delete S.sent[key]; }, 4000); return; }
    const btn = $('#ib-detail button[type=submit]'); if (btn) { btn.disabled = true; btn.lastChild.textContent = 'Sending…'; }
    const body = {key, text}; if (ch != null) { body.option = ch; if (x.options[ch].action) body.action = x.options[ch].action; }
    const r = await fetchJ('/api/inbox/answer', {body});
    if (r.ok) {
      const at = (r.data && r.data.at_ict) ? String(r.data.at_ict).replace(/^.* (\d\d:\d\d ICT)$/, '$1') : ictNow();
      S.sent[key] = {ok: true, item: x, at, text: [ch != null ? x.options[ch].label : '', text].filter(Boolean).join(' — '),
        msg: `Sent to ${clean((r.data && r.data.to) || x.bot)} at ${at}. Recorded as your own words.`};
      delete S.drafts[key];
      const its = visibleItems(); S.sel = (its[0] && its[0].key) || '';   // next item
      if (S.d && S.d.counts) S.d.counts.unanswered = Math.max(0, S.d.counts.unanswered - 1);
      paintEntries(); render(); setTimeout(() => load(true), 900);
      const live = $('#ib-banner'); if (live && !S.err) { live.hidden = false; live.className = 'banner ib-ok'; live.innerHTML = `${ic('ok')} Sent to ${esc(clean((r.data && r.data.to) || x.bot))} at ${esc(at)}.`; setTimeout(() => { live.hidden = true; live.className = 'banner'; }, 5000); }
    } else { S.sent[key] = {ok: false, msg: `Not sent: ${clean(r.error)}`}; render(); setTimeout(() => { if (S.sent[key] && !S.sent[key].ok) { delete S.sent[key]; } }, 6000); }
  }
  function onClick(e) {
    const t = e.target;
    if (t.closest('[data-back]')) { window.tab('control'); return; }
    if (t.closest('[data-retry]')) { const st = null; load(true); return; }
    const f = t.closest('[data-filter]'); if (f) { S.filter = f.dataset.filter; S.sel = null; render(); return; }
    const r = t.closest('.ib-row'); if (r) { pick(r.dataset.key, false); return; }
    const o = t.closest('.opt[data-opt]'); if (o && S.sel) { const i = Number(o.dataset.opt); S.choice[S.sel] = S.choice[S.sel] === i ? undefined : i; render(); $(`.opt[data-opt="${i}"]`)?.focus(); return; }
    if (t.closest('[data-close]')) { S.sel = ''; render(); return; }
    const l = t.closest('[data-link]'); if (l) { const ref = l.dataset.ref; if (/^camp_/.test(ref) && typeof window.tab === 'function') { window.tab('campaigns'); setTimeout(() => { if (window.openCampaign) window.openCampaign(ref); }, 80); } else if (ref) window.tab('accounts'); }
  }
  function onSubmit(e) { const f = e.target.closest('form.ib-reply'); if (!f) return; e.preventDefault(); send(f.dataset.key); }
  function onInput(e) { if (e.target.id === 'ib-ta' && S.sel) S.drafts[S.sel] = e.target.value; }
  function onChange(e) { if (e.target.matches('[data-botf]')) { S.bot = e.target.value; S.sel = null; render(); } }
  function onKey(e) {
    if (!onPage() || e.ctrlKey || e.metaKey || e.altKey) return;
    const inText = /^(TEXTAREA|INPUT|SELECT)$/.test((e.target && e.target.tagName) || '');
    if (e.key === 'Escape') { if (inText) { e.target.blur(); return; } if (S.sel) { S.sel = ''; render(); } return; }
    if (inText) { if (e.key === 'Enter' && !e.shiftKey && e.target.id === 'ib-ta') { e.preventDefault(); S.sel && send(S.sel); } return; }
    const its = visibleItems(), i = its.findIndex(x => x.key === S.sel);
    if (e.key === 'j' || e.key === 'ArrowDown') { e.preventDefault(); const n = its[Math.min(its.length - 1, i + 1)]; if (n) pick(n.key, true); }
    else if (e.key === 'k' || e.key === 'ArrowUp') { e.preventDefault(); const n = its[Math.max(0, i - 1)]; if (n) pick(n.key, true); }
    else if (/^[1-3]$/.test(e.key) && S.sel) { const x = its[i]; const k = Number(e.key) - 1; if (x && x.options[k]) { S.choice[S.sel] = k; render(); } }
    else if (e.key === 'Enter' && S.sel && (e.target.closest && (e.target.closest('.ib-row') || e.target === document.body || e.target.closest('#ib-detail')))) { if (!e.target.closest('button,a')) { e.preventDefault(); send(S.sel); } }
  }

  /* ============================== Producer source-picks (one component: Conquer compact + Reels page full) ============================== */
  const PS = {d: null, err: null, at: 0, open: null, f: {account: '', cluster: '', status: ''}, hosts: new Set(), busy: false};
  const STC = {queued: 'c-gr', making: 'c-inf', made: 'c-ok', posted: 'c-ok', blocked: 'c-bd'};
  async function pkLoad(force) {
    if (PS.busy && !force) return; PS.busy = true;
    try {
      const r = await fetchJ(PK);
      if (!r.ok) { PS.err = r.error || 'could not load'; if (r.data) PS.d = r.data; }
      else if (r.status === 202 || (r.data && r.data.building)) { PS.err = null; setTimeout(() => pkLoad(true), 1500); }
      else { PS.err = null; if (r.fresh || !PS.d) PS.d = r.data; PS.at = Date.now(); }
    } finally { PS.busy = false; }
    pkPaint();
  }
  function sec() { return PS.d || PS.err ? {data: PS.d, error: PS.err, as_of: PS.d && PS.d.built_at, refresh_s: 60} : null; }
  function thumb(r) {
    const s = r.source || {};
    return s.thumb ? `<img class="pk-th" src="${esc(s.thumb)}" alt="" loading="lazy" width="40" height="40">` : `<span class="pk-th pk-ph" aria-hidden="true">${ic('film', 16)}</span>`;
  }
  const short = (t, n) => { t = String(t || ''); return t.length > n ? t.slice(0, n - 1).replace(/\s+\S*$/, '') + '…' : t; };
  function holdLine(d, compact) {
    const shown = compact ? (d.rows || []).slice(0, 5) : (d.rows || []);
    const hs = (d.holds || []).filter(h => shown.some(r => r.hold && r.hold.ref === h.ref && r.hold.scope === h.scope));
    if (compact) return hs.map(h => `<div class="pk-hold" role="note">${ic('flag', 14)}<span><b>${esc(h.scope === 'cluster' ? 'Production ' + h.name : 'Production ' + (h.cluster || '') + (h.account ? '' : ''))}</b> held by ${esc(h.by)}${h.scope === 'waiting' ? ', waiting on his answer' : ''}: “${esc(short(clean(h.words), 90))}” <span class="mut">${esc(h.since_ict || '')}</span>${h.problem_ref ? ` <button type="button" class="more" data-inbox-open="${esc(h.problem_ref)}">Answer in Inbox</button>` : ''}</span></div>`).join('');
    return hs.map(h => `<div class="pk-hold" role="note">${ic('flag', 14)}<span>${h.scope === 'waiting'
      ? `<b>${esc(clean(h.name))}</b>: held by ${esc(h.by)}, waiting on his answer (${esc(clean(h.waiting_on))}). His last words, ${esc(h.since_ict || '')}: “${esc(clean(h.words))}”`
      : `<b>${esc(h.scope === 'cluster' ? 'Production ' + h.name : clean(h.name))}</b> is held by ${esc(h.by)}, since ${esc(h.since_ict || '')}: “${esc(clean(h.words))}”`}</span></div>`).join('');
  }
  function pkRow(r, compact) {
    const s = r.source || {};
    return `<li class="pk-row" tabindex="0" role="button" data-pk="${esc(r.id)}" aria-label="${esc(`${r.status_label}: source ${s.account || 'not recorded'} for ${r.target || 'an account not set yet'}, ${r.cluster}`)}">${thumb(r)}`
      + `<span class="pk-src"><b>${esc(s.account || 'source not recorded')}</b><span class="mut">${esc(r.cluster)} · ${esc(compact ? short(clean(r.cluster_name), 34) : clean(r.cluster_name))}</span></span>`
      + `<span class="pk-tg"><span aria-hidden="true" class="mut">→</span><span>${esc(r.target || 'account not set')}</span></span>`
      + `<span class="chip ${STC[r.status] || ''}"><span class="d"></span>${esc(r.status_label)}</span>`
      + `<span class="pk-why mut">${r.score_label ? `<span class="num">${esc(r.score_label)}</span>` : ''}${r.why ? '' : `${r.score_label ? ' · ' : ''}reason not recorded`}</span>`
      + `<span class="pk-left num${r.left_low ? ' c-wa' : ''}">${esc(r.left_label)}</span>`
      + `<span class="pk-dt num mut">${esc(r.prep_ict || '')}</span></li>`;
  }
  function filtered(d) { return (d.rows || []).filter(r => (!PS.f.account || r.target === PS.f.account) && (!PS.f.cluster || r.cluster === PS.f.cluster) && (!PS.f.status || r.status === PS.f.status)); }
  function pkBody(compact) {
    return d => {
      if (!d || !(d.rows || []).length) return '';
      if (compact) {
        const c = d.counts || {};
        return holdLine(d, true) + `<ul class="pk-ul">${d.rows.slice(0, 5).map(r => pkRow(r, true)).join('')}</ul>`
          + `<div class="foot">${d.total} Reels picked: ${['queued', 'making', 'made', 'posted', 'blocked'].filter(k => c[k]).map(k => `<span class="num">${c[k]}</span> ${k}`).join(' · ')}. Why is recorded for ${d.why_recorded_n} of ${d.total}. Read only.</div>`;
      }
      const sel = (k, l, vs) => `<label class="pk-f"><span>${l}</span><select data-pkf="${k}"><option value="">All</option>${vs.map(v => `<option${PS.f[k] === v ? ' selected' : ''}>${esc(v)}</option>`).join('')}</select></label>`;
      const rows = filtered(d), keys = new Set(rows.map(r => r.run_key));
      const groups = (d.groups || []).filter(g => keys.has(g.key));
      return holdLine(d) + `<div class="pk-fs">${sel('account', 'Account', d.filters.accounts)}${sel('cluster', 'Cluster', d.filters.clusters)}${sel('status', 'Status', d.filters.statuses)}<span class="mut num">${rows.length} of ${d.total}</span></div>`
        + (groups.length ? groups.map((g, i) => `<details class="pk-g"${i === 0 ? ' open' : ''}><summary><b>${esc(clean(g.name))}</b><span class="mut">${esc(g.stage)} · ${esc(clean(g.cluster_name))}</span><span class="num pk-gn">${g.n} Reel${g.n === 1 ? '' : 's'} · ${Object.entries(g.by_status).map(([k, n]) => `${n} ${k}`).join(', ')}</span></summary>`
          + `<ul class="pk-ul">${rows.filter(r => r.run_key === g.key).map(r => pkRow(r, false)).join('')}</ul></details>`).join('') : '<div class="emptyst"><b>No picks match these filters</b></div>')
        + `<div class="foot">Read only: this list never re-picks, sends or lifts a hold. “Reason not recorded” = the Producer did not store why it picked that source (US fit is the score saved on the Reel's card).</div>`;
    };
  }
  function pkPaint() {
    if (!K()) return;
    for (const h of PS.hosts) {
      if (!h.el.isConnected && !h.keep) continue;
      const compact = h.compact, typing = h.el.contains(document.activeElement) && document.activeElement.tagName === 'SELECT';
      if (typing) continue;
      h.el.innerHTML = K().card(compact ? 'picks' : 'picks-all', {icon: 'film', title: 'Producer picks', q: compact ? 'newest source Reels picked for jobs' : 'every source Reel picked for a Reel job',
        count: null, go: compact ? 'create' : null, goLabel: 'See all', empty: 'The Producer has not picked any sources yet', emptySub: 'A row appears when a Reel job is queued with its source.', cls: 'pk-w'}, sec(), pkBody(compact));
    }
    if (PS.open) drawer(PS.open, true);
  }
  function drawer(id, repaint) {
    const r = PS.d && (PS.d.rows || []).find(x => x.id === id); let a = document.getElementById('pk-drawer');
    if (!r) { if (a) a.hidden = true; PS.open = null; return; }
    if (!a) { a = document.createElement('aside'); a.id = 'pk-drawer'; a.className = 'tl-drawer pk-drw'; a.setAttribute('role', 'dialog'); a.setAttribute('aria-modal', 'false'); a.setAttribute('aria-labelledby', 'pk-dh'); document.body.append(a);
      a.addEventListener('click', e => { if (e.target.closest('[data-close]')) closeDrawer(); }); a.addEventListener('submit', pkAnswer); }
    if (repaint && a.contains(document.activeElement) && document.activeElement.tagName === 'TEXTAREA') return;
    PS.open = id;
    const kv = (k, v) => v == null || v === '' ? '' : `<div class="kv"><span>${k}</span><b>${v}</b></div>`;
    const s = r.source || {}, an = r.analyst, h = r.hold;
    const steps = [['Picked (job queued)', r.prep_ict], [r.status === 'blocked' ? 'Blocked' : r.status === 'queued' ? 'Waiting to start' : r.status === 'making' ? 'Making now' : 'Made', r.updated_ict], ['Posted', r.post_ict || (r.status === 'posted' ? 'yes' : 'not yet')]];
    const q = h && h.scope === 'waiting' && h.problem_ref ? `<h5 class="tl-qh">Open question for Vincent</h5><form class="pk-ans" data-key="${esc(h.problem_ref)}"><p class="notes">${esc(clean(h.waiting_on))}</p>`
      + `<label class="sr" for="pk-ta">Your answer</label><textarea id="pk-ta" rows="2" maxlength="2000" placeholder="Answer in your own words; or open it in the Inbox for the options"></textarea>`
      + `<div class="acts"><button type="submit" class="btn p">${ic('send', 14)} Send</button><button type="button" class="btn" data-inbox-open="${esc(h.problem_ref)}">Open in Inbox</button><span class="msg" aria-live="polite"></span></div></form>` : '';
    a.innerHTML = `<div class="dh"><div><h4 id="pk-dh">${esc(s.account || 'Source not recorded')} → ${esc(r.target || 'account not set')}</h4><p>${esc(r.cluster)} · ${esc(clean(r.cluster_name))}</p></div><button type="button" class="btn" data-close aria-label="Close">×</button></div>`
      + `<div class="pillrow"><span class="chip ${STC[r.status] || ''}"><span class="d"></span>${esc(r.status_label)}</span><span class="chip">${esc(r.stage)}</span></div>`
      + (s.thumb ? `<img class="pk-big" src="${esc(s.thumb)}" alt="First frame of the source Reel by ${esc(s.account || '')}" loading="lazy">` : '')
      + (s.url ? `<p><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">Open the original Reel ↗</a></p>` : '<p class="fine">No source link on record for this Reel.</p>')
      + kv('Why picked', r.why ? esc(clean(r.why)) : 'reason not recorded') + kv('Score', esc(r.score_label || 'not recorded')) + kv('Sources left in ' + esc(r.cluster), esc(r.left_label))
      + kv('Run', esc(clean(r.run))) + kv('Prep', esc(r.prep_ict || '—')) + kv('Posting', esc(r.post_ict || 'not scheduled'))
      + (r.blocked_reason ? `<p class="notes why">Blocked: ${esc(clean(r.blocked_reason))}</p>` : '')
      + `<ul class="segs">${steps.map(([k, v]) => `<li><span>${esc(k)}</span><b>${esc(v || '—')}</b></li>`).join('')}</ul>`
      + (an ? `<h5 class="tl-qh">Analyst read of this source</h5>${kv('Best cluster', esc(an.best_cluster || '—'))}${kv('Fit', esc(an.fit == null ? '—' : an.fit))}${kv('US score', esc(an.us == null ? '—' : an.us))}${an.reasons.length ? `<p class="fine">${an.reasons.map(x => esc(clean(x))).join(' · ')}</p>` : ''}<p class="fine">Read ${esc(an.judged_ict || '')}. This is the Analyst's read, not the Producer's reason.</p>` : '')
      + (h ? `<div class="pk-hold">${ic('flag', 14)}<span>${h.scope === 'waiting' ? `Held by ${esc(h.by)}: “${esc(clean(h.words))}” (${esc(h.since_ict || '')})` : `Held by ${esc(h.by)} since ${esc(h.since_ict || '')}: “${esc(clean(h.words))}”`}</span></div>` : '')
      + q + `<p class="fine">Read only. Nothing here re-picks a source, sends a job or changes a hold.</p>`;
    a.hidden = false;
    if (!repaint) a.querySelector('[data-close]').focus();
  }
  function closeDrawer() { const a = document.getElementById('pk-drawer'); if (a) a.hidden = true; const id = PS.open; PS.open = null; if (id) document.querySelector(`.pk-row[data-pk="${CSS.escape(id)}"]`)?.focus(); }
  async function pkAnswer(e) {
    const f = e.target.closest('form.pk-ans'); if (!f) return; e.preventDefault();
    const ta = f.querySelector('textarea'), msg = f.querySelector('.msg'), text = (ta.value || '').trim();
    if (!text) { msg.textContent = 'Write your answer first.'; ta.focus(); return; }
    const b = f.querySelector('[type=submit]'); b.disabled = true; msg.textContent = 'Sending…';
    const r = await fetchJ('/api/inbox/answer', {body: {key: f.dataset.key, text}});
    if (r.ok) { msg.textContent = `Sent to ${clean((r.data && r.data.to) || 'the asking bot')} at ${String((r.data && r.data.at_ict) || ictNow()).replace(/^.* (\d\d:\d\d ICT)$/, '$1')}. Recorded as your own words.`; ta.value = ''; load(true); }
    else { msg.textContent = 'Not sent: ' + clean(r.error); b.disabled = false; }
  }
  function mountPicks(el, compact) { const h = {el, compact}; PS.hosts.add(h); pkPaint(); pkLoad(); return h; }
  window.hfPicks = {mount: mountPicks, reload: () => pkLoad(true)};
  document.addEventListener('click', e => {
    const t = e.target;
    if (t.closest('[data-inbox]')) { e.preventDefault(); window.tab('inbox'); return; }
    const io = t.closest('[data-inbox-open]'); if (io) { closeDrawer(); S.sel = io.dataset.inboxOpen; window.tab('inbox'); return; }
    const pr = t.closest('.pk-row'); if (pr) { drawer(pr.dataset.pk); return; }
    const host = t.closest('.pk-w'); if (host && t.closest('[data-retry]')) { e.stopPropagation(); pkLoad(true); }
  }, true);
  document.addEventListener('change', e => { const s = e.target.closest && e.target.closest('[data-pkf]'); if (s) { PS.f[s.dataset.pkf] = s.value; pkPaint(); } });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && PS.open) { closeDrawer(); return; }
    const pr = e.target.closest && e.target.closest('.pk-row'); if (pr && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); drawer(pr.dataset.pk); return; }
    onKey(e);
  });

  // Conquer CEO slot (v234 renders #cq-picks below the timelines) + Reels page (Production list at the top of the Reels page)
  let cqNode = null, pageNode = null;
  function placeCq() {
    const slot = document.getElementById('cq-picks'); if (!slot) return;
    if (!cqNode) { cqNode = document.createElement('div'); cqNode.className = 'pk-host'; mountPicks(cqNode, true).keep = true; }
    if (cqNode.parentElement !== slot) { slot.innerHTML = ''; slot.append(cqNode); pkPaint(); }
  }
  function placePage() {
    const sec = document.getElementById('s-create'); if (!sec) return;
    if (!pageNode) { pageNode = document.createElement('div'); pageNode.id = 'pkp'; pageNode.className = 'pk-page'; mountPicks(pageNode, false).keep = true; }
    const at = sec.querySelector(':scope>.cq-subnav') || sec.querySelector(':scope>.hf-head');
    if (pageNode.parentElement !== sec) { if (at) at.after(pageNode); else sec.prepend(pageNode); }
    pkLoad(true);
  }

  /* ============================== tab + hash + refresh ============================== */
  function wrapTab() {
    const prev = window.tab; if (typeof prev !== 'function' || prev.__ib) return false;
    const w = function (k, ...a) {
      if (k === 'inbox') {
        section(); document.querySelectorAll('section').forEach(e => e.classList.toggle('on', e.id === 's-inbox'));
        document.querySelectorAll('.hf-nav .tab').forEach(e => e.classList.remove('on'));
        if (!/^#inbox/.test(location.hash)) history.replaceState(null, '', '#inbox');
        try { prev.call(this, '__inbox__'); } catch (e) {}   // lets earlier wrappers stop their polls (no section matches this key)
        document.querySelectorAll('section').forEach(e => e.classList.toggle('on', e.id === 's-inbox'));
        render(); load(true); scrollTo(0, 0); return;
      }
      const r = prev.call(this, k, ...a);
      if (k === 'create') setTimeout(placePage, 0);
      return r;
    };
    w.__ib = true; w.__cq = prev.__cq; window.tab = w; return true;
  }
  function fromHash() { if (/^#inbox(\/(ceo|coo))?$/.test(location.hash)) { window.tab('inbox'); return true; } return false; }
  function boot() {
    if (!window.hfFetch || !window.hfCqKit || typeof window.tab !== 'function' || !window.tab.__cq) { setTimeout(boot, 120); return; }
    wrapTab();
    S.baseTitle = document.title.replace(/^\(\d+\)\s*/, '');
    window.addEventListener('hashchange', fromHash);
    fromHash();
    load(true); pkLoad(true);
    // live: the existing push (hf-live SSE -> 'hf:dash-summary') refreshes the badge; a 5 s ETag/304 check runs only while no push arrives
    document.addEventListener('hf:dash-summary', () => { S.lastPush = Date.now(); load(); if (document.getElementById('cq-picks')) pkLoad(); });
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') { load(true); } });
    setInterval(() => { if (document.visibilityState === 'visible' && Date.now() - S.lastPush > 6000) { load(); if (onPage() === false && document.getElementById('cq-picks')?.isConnected) pkLoad(); } }, 5000);
    new MutationObserver(() => { if (document.getElementById('cq-picks')) placeCq(); if ($('#cq-top') && !$('#cq-top .ib-entry')) { const seg = $('#cq-top .seg'); if (seg) seg.insertAdjacentHTML('afterend', window.hfInboxEntry()); } })
      .observe(document.body, {childList: true, subtree: true});
    placeCq();
    if (document.getElementById('s-create')?.classList.contains('on')) placePage();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(boot, 0)); else setTimeout(boot, 0);
})();
