/* v227 System map (task_v227, Vincent 2026-10-28 23:04 ICT "Ok good now implement what is necessary so this work"): the approved
   11-section flowchart with a live status dot per node and arrow. Read only, from /api/system-map (core/system_map.py snapshot,
   rebuilt every 5 min by reels-system-map.timer). Own tab "System map" (#systemmap); content is a <div> (index.html hides
   every <section> that is not .on). */
(() => {
  'use strict';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const COL = {working: '#3fbf7f', broken: '#ff6b6b', hold: '#9a9aa6', vincent: '#f0c44a'};
  const NAME = {working: 'working', broken: 'broken', hold: 'on hold', vincent: 'needs Vincent / Elle'};
  const dot = (st, waiting) => `<span class="sm-dot" title="${esc(NAME[st] || st)}${waiting ? ' (waiting for input)' : ''}" style="${waiting
    ? `background:transparent;border:2px solid ${COL[st]}` : `background:${COL[st] || '#666'}`}"></span>`;
  const CSS = `
  #hf-sysmap{padding:4px 0 24px}#hf-sysmap .sm-head{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap;margin:0 0 12px}
  #hf-sysmap .sm-head h2{margin:0 0 4px}#hf-sysmap .sm-head p{margin:0;color:var(--mut);font-size:13px;max-width:820px}
  #hf-sysmap .sm-legend{display:flex;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--mut)}#hf-sysmap .sm-legend span{display:inline-flex;gap:5px;align-items:center}
  #hf-sysmap .sm-count{font-size:12.5px;margin:0 0 12px;color:var(--txt)}#hf-sysmap .sm-count b{margin-right:10px}
  #hf-sysmap .sm-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:12px}
  #hf-sysmap .sm-sec{border:1px solid var(--line);border-radius:12px;padding:10px 12px;background:var(--card);position:relative}
  #hf-sysmap .sm-sec h3{margin:0 0 6px;font-size:12.5px;letter-spacing:.04em;text-transform:uppercase;color:var(--mut);display:flex;gap:8px;align-items:center}
  #hf-sysmap .sm-node{display:grid;grid-template-columns:14px 34px 1fr;gap:6px;align-items:start;padding:5px 0;border-top:1px solid var(--line);font-size:12.5px;cursor:pointer}
  #hf-sysmap .sm-node .sm-id{color:var(--mut);font-size:11px;padding-top:1px}#hf-sysmap .sm-node .sm-t{color:var(--mut);font-size:11.5px;display:none;margin-top:2px}
  #hf-sysmap .sm-node.open .sm-t,#hf-sysmap .sm-node.bad .sm-t{display:block}#hf-sysmap .sm-own{color:var(--mut);font-size:10.5px;margin-left:4px}
  #hf-sysmap .sm-dot{display:inline-block;width:11px;height:11px;border-radius:50%;margin-top:3px;box-sizing:border-box}
  #hf-sysmap .sm-key{font-weight:600}#hf-sysmap .sm-loop{color:#f0a35a}
  #hf-sysmap .sm-edges{margin-top:6px;font-size:11.5px;color:var(--mut)}#hf-sysmap .sm-edge{display:flex;gap:6px;align-items:baseline;padding:2px 0}
  #hf-sysmap .sm-flow{display:flex;flex-wrap:wrap;gap:4px;align-items:center;font-size:11.5px;color:var(--mut);margin:0 0 12px}
  #hf-sysmap .sm-flow span{display:inline-flex;gap:4px;align-items:center;border:1px solid var(--line);border-radius:20px;padding:2px 8px;cursor:pointer}
  #hf-sysmap .sm-cards{margin-top:14px}#hf-sysmap .sm-card{font-size:12.5px;padding:5px 0;border-top:1px solid var(--line)}
  #hf-sysmap .sm-sub{color:var(--mut);font-size:11.5px}`;

  function section(s, edges) {
    const nodes = s.nodes.map(n => {
      const bad = n.status === 'broken' || n.status === 'vincent';
      return `<div class="sm-node${bad ? ' bad' : ''}" onclick="this.classList.toggle('open')">${dot(n.status, n.waiting)}<span class="sm-id">${esc(n.id)}</span>
        <span><span class="${n.key ? 'sm-key' : ''}${n.loop ? ' sm-loop' : ''}">${esc(n.label)}</span><span class="sm-own">${esc(n.owner)}</span>
        <div class="sm-t">${esc(n.text)}</div></span></div>`;
    }).join('');
    const es = edges.filter(e => e.section === s.id);
    const ed = es.map(e => `<div class="sm-edge">${dot(e.status)}<span>${esc(e.from)} → ${esc(e.to)}${e.label ? ` <i>(${esc(e.label)})</i>` : ''}${e.status !== 'working' ? ` — ${esc(e.evidence)}` : ''}</span></div>`).join('');
    return `<div class="sm-sec" id="sm-${esc(s.id)}"><h3>${dot(s.status)}${esc(s.title)}</h3>${nodes}<div class="sm-edges">${ed}</div></div>`;
  }

  function cards(o) {
    const c = Object.entries(o.cards || {}).filter(([, v]) => v.status === 'open' || v.status === 'linked');
    if (!c.length) return '';
    return `<div class="sm-sec sm-cards"><h3>Open cards from the map</h3>${c.map(([k, v]) => `<div class="sm-card"><b>${esc(v.title)}</b>
      <div class="sm-sub">${esc(v.owner || '')} · ${esc(v.status)} · ${esc(v.task_id)}</div></div>`).join('')}</div>`;
  }

  async function load() {
    const box = document.getElementById('hf-sysmap');
    if (!box) return;
    try {
      const r = await fetch('/api/system-map', {credentials: 'same-origin'});
      const o = await r.json();
      if (o.error) throw new Error(o.error);
      const n = o.counts.nodes, e = o.counts.edges;
      const flow = o.sections.map(s => `<span onclick="document.getElementById('sm-${esc(s.id)}').scrollIntoView({block:'start',behavior:'smooth'})">${dot(s.status)}${esc(s.id)}</span>`).join('<span style="border:0;padding:0">→</span>');
      box.innerHTML = `<div class="sm-head"><div><h2>System map</h2><p>Vincent's approved flowchart, 11 sections, checked live against hole.fm every 5 minutes (data, timers, tools, skills, routine check-ins). Click a node for its evidence. Read only.</p></div>
        <div class="sm-legend">${['working', 'broken', 'hold', 'vincent'].map(k => `<span>${dot(k)}${esc(NAME[k])}</span>`).join('')}<span>${dot('working', true)}waiting for input</span></div></div>
        <div class="sm-count"><b>Nodes: ${n.working} working · ${n.broken} broken · ${n.hold} on hold · ${n.vincent} needs Vincent</b>Arrows: ${e.working} working · ${e.broken} broken · ${e.hold} on hold · ${e.vincent} needs Vincent
        <span class="sm-sub"> — checked ${esc(o.built_at)}${o.stale ? ' (STALE: the map timer has not run for ' + Math.round((o.age_s || 0) / 60) + ' min)' : ''}</span></div>
        <div class="sm-flow">${flow}</div>
        <div class="sm-grid">${o.sections.map(s => section(s, o.edges)).join('')}</div>${cards(o)}`;
    } catch (err) {
      box.innerHTML = `<div class="sm-sec"><h3>System map</h3><div class="sm-sub">Could not load: ${esc(err.message)}</div></div>`;
    }
  }

  const st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
  let timer = null;
  const orig = window.tab;
  if (typeof orig === 'function' && !orig.__sm) {
    window.tab = function (t) {
      const r = orig.apply(this, arguments);
      clearInterval(timer);
      if (t === 'sysmap') { load(); timer = setInterval(load, 60000); }
      return r;
    };
    Object.assign(window.tab, orig);
    window.tab.__sm = true;
  }
  function route() { if (location.hash === '#systemmap') window.tab('sysmap'); }
  window.addEventListener('hashchange', route);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', route); else route();
  window.hfSystemMap = load;
})();
