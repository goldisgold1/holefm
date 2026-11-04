/* v236 Wakes panel (task_v236). Owner words, Vincent (CEO), Oct 29 2026 ICT: 09:28 "we need a better loop where it onyl wake up
   when needed and call upon? and you sort of keep track of them but dont rely on routiens"; 07:07 "Wtf is this clutter bs".
   ONE widget on Conquer COO + ALL (slot rendered by hf-conquer.js) and on the System page: one row per bot, status dot (ok /
   waiting / stuck / not configured), last wake HH:MM ICT, items open, wakes today / cap. Data = GET /api/wake/status (ETag 304).
   Reuses v234 window.hfFetch (15 s AbortController, backoff, last good payload) and window.hfCqKit.card (same chrome + 4 states).
   Red only for stuck / key invalid. Never a test id in text, titles or aria. */
(() => {
  'use strict';
  const URL = '/api/wake/status', POLL = 15000, REFRESH_S = 60;
  const DOT = {ok: 'c-ok', waiting: 'c-wa', stuck: 'c-bd', key_invalid: 'c-bd', not_configured: 'c-gr', off: 'c-gr'};
  const WORD = {ok: 'ok', waiting: 'waiting', stuck: 'stuck', key_invalid: 'key invalid', not_configured: 'not configured', off: 'off'};
  const WHY = {coalescing: 'batching', cooldown: 'batching', cap: 'daily cap reached', 'backing off': 'retrying', 'kill switch on': 'wakes paused',
    'Autopilot mode is off': 'Autopilot off: logged only', 'endpoint disabled': 'switched off', 'key invalid': 'key refused', 'not configured': 'no webhook key yet'};
  const CAMP = /\bcamp_\d+\b/g;
  let sec = null, busy = false;
  const K = () => window.hfCqKit;

  function body(d) {
    const k = K(), e = k.esc;
    if (!d || !(d.bots || []).length) return '';
    const rows = d.bots.map(b => {
      const why = b.status === 'waiting' && b.waiting_why ? WHY[b.waiting_why] || b.waiting_why : '';   /* not configured: the chip says it, the footer explains */
      const word = WORD[b.status] || b.status;
      const label = `${b.label}: ${word}${why && why !== word ? ', ' + why : ''}`;
      return `<tr data-bot="${e(b.bot)}"><th scope="row">${e(b.label)}</th>`
        + `<td><span class="chip ${DOT[b.status] || 'c-gr'}" title="${e(label)}" aria-label="${e(label)}"><span class="d"></span>${e(word)}</span>`
        + (why && why !== word ? ` <span class="mut small">${e(why)}</span>` : '') + '</td>'
        + `<td class="r num">${b.last_wake_ict ? e(b.last_wake_ict) : '<span class="mut">—</span>'}</td>`
        + `<td class="r num">${e(b.open)}${b.stuck && b.stuck.length ? ` <span class="c-bd">(${b.stuck.length} stuck)</span>` : ''}</td>`
        + `<td class="r num">${e(b.today)}/${e(b.cap)}</td></tr>`;
    }).join('');
    const foot = d.kill ? 'Kill switch on: no bot is woken.' : d.autopilot && d.autopilot !== 'on' ? `Autopilot: ${d.autopilot}. Wakes are logged, not sent.`
      : `Batched ${d.coalesce_min} min. ${d.note || ''}`;
    return `<table class="wk-t"><caption class="wk-cap">Bot wakes, times in ICT</caption><thead><tr><th scope="col">Bot</th><th scope="col">Status</th>`
      + `<th scope="col" class="r">Last wake (ICT)</th><th scope="col" class="r">Open</th><th scope="col" class="r">Today</th></tr></thead><tbody>${rows}</tbody></table>`
      + `<div class="foot mut small">${e(String(foot).replace(CAMP, 'a test'))}</div>`;
  }
  function html() {
    const k = K(); if (!k) return '';
    return k.card('wakes', {icon: 'clock', title: 'Wakes', q: 'bots wake only when there is work', cls: 'wk'}, sec, body);
  }
  window.hfWakesHTML = html;

  function stale() {
    document.querySelectorAll('#cq-w-wakes, #wk-sys .w').forEach(w => {
      const a = w.querySelector('.age[data-asof]'); const iso = a && a.dataset.asof; if (!iso) return;
      const old = (Date.now() - new Date(iso).getTime()) / 1000 > 2 * REFRESH_S;
      w.classList.toggle('stale', old);
      if (w.closest('#wk-sys')) a.textContent = 'updated ' + K().ago(iso).replace(' old', ' ago');
    });
  }
  function paint() {
    document.querySelectorAll('[data-wk-slot]').forEach(el => { el.innerHTML = html(); });
    const sys = document.getElementById('wk-sys'); if (sys) sys.innerHTML = html();
    stale();
  }
  function shown() {
    if (document.visibilityState !== 'visible') return false;
    if (document.querySelector('[data-wk-slot]')?.isConnected && document.getElementById('s-control')?.classList.contains('on')) return true;
    return !!document.getElementById('s-sysmap')?.classList.contains('on');
  }
  async function load(force) {
    if (busy || !window.hfFetch) return; busy = true;
    try {
      const r = await window.hfFetch(URL);
      if (r.ok && r.data) sec = {data: r.data, as_of: r.data.as_of, refresh_s: REFRESH_S, src_ict: r.data.as_of_ict ? r.data.as_of_ict + ' ICT' : ''};
      else sec = {error: r.error || 'no data', data: sec ? sec.data : null, as_of: sec ? sec.as_of : null, refresh_s: REFRESH_S};
      if (r.status !== 304 || force) paint(); else stale();
    } finally { busy = false; }
  }
  function sysBox() {
    const s = document.getElementById('s-sysmap'); if (!s) return;
    let box = document.getElementById('wk-sys');
    if (!box) { box = document.createElement('div'); box.id = 'wk-sys'; box.setAttribute('aria-live', 'polite');
      const at = s.querySelector('#cq-rewrite') || s.querySelector(':scope>.cq-subnav') || s.querySelector(':scope>.hf-head'); if (at) at.after(box); else s.prepend(box); }
    if (!box.innerHTML) box.innerHTML = html();
  }
  function boot() {
    if (!window.hfFetch || !window.hfCqKit) { setTimeout(boot, 150); return; }
    document.addEventListener('click', e => { const b = e.target.closest('#cq-w-wakes [data-retry], #wk-sys [data-retry]'); if (b) { e.stopPropagation(); sec = null; paint(); load(true); } }, true);
    setInterval(() => { if (document.getElementById('s-sysmap')?.classList.contains('on')) sysBox(); if (shown()) load(); else stale(); }, POLL);
    new MutationObserver(() => { const sl = document.querySelector('[data-wk-slot]'); if (sl && !sl.innerHTML) sl.innerHTML = html();
      if (document.getElementById('s-sysmap')?.classList.contains('on')) sysBox(); }).observe(document.body, {childList: true, subtree: true, attributes: true, attributeFilter: ['class']});
    load(true);
  }
  window.hfWakes = {reload: () => load(true)};
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
