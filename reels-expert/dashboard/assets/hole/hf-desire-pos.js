/* v225 Desire / POS / Model view (task_v225, Vincent 2026-10-28 22:36 ICT "Lets hardwire these new stuff with claude if needed
   for both the dashboard and our grokbot systems"). Read only, from /api/desire-pos (core/market_desire.py overview()).
   Placed first in Positioning & ICP (#s-positioning) as a <div> (index.html hides every <section>); #desire opens it.
   Test IDs render as readable names (hf-test-labels.js v2 decorates any camp_00XX left in the text). */
(() => {
  'use strict';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const pct = v => v == null ? '–' : (Math.round(v * 100) / 100) + '%';
  const num = v => v == null ? '–' : Math.round(v).toLocaleString('en-US');
  const ST = {validated: 'ok', weak: 'bad', failed: 'bad', testing: 'warn', untested: 'mut', retired: 'mut', active: 'ok',
              approved: 'ok', proposed: 'warn', submitted: 'warn', draft: 'mut', none: 'mut', rejected: 'bad'};
  const pill = (t, k) => `<span class="dpm-pill dpm-${ST[k || t] || 'mut'}">${esc(t)}</span>`;
  const CSS = `
  #hf-dpm{margin:0 0 16px}#hf-dpm .dpm-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
  #hf-dpm .dpm-card{border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:var(--card)}
  #hf-dpm h3{margin:0 0 8px;font-size:12.5px;letter-spacing:.04em;text-transform:uppercase;color:var(--mut);display:flex;justify-content:space-between;gap:8px;align-items:center}
  #hf-dpm table{width:100%;border-collapse:collapse;font-size:12.5px}#hf-dpm td,#hf-dpm th{padding:5px 6px;border-top:1px solid var(--line);text-align:left;vertical-align:top}
  #hf-dpm th{color:var(--mut);font-weight:500;border-top:0}#hf-dpm .dpm-sub{color:var(--mut);font-size:11.5px}
  #hf-dpm .dpm-pill{display:inline-block;font-size:10.5px;padding:2px 8px;border-radius:20px;border:1px solid var(--line2);white-space:nowrap}
  #hf-dpm .dpm-ok{border-color:#3f8a5e;color:#8fe0b1}#hf-dpm .dpm-bad{border-color:#8a3f3f;color:#ff9b9b}
  #hf-dpm .dpm-warn{border-color:#8a7a3f;color:#f0d68a}#hf-dpm .dpm-mut{color:var(--mut)}
  #hf-dpm .dpm-cond{display:flex;gap:8px;align-items:baseline;padding:4px 0;font-size:12.5px}#hf-dpm .dpm-cond b{min-width:16px}
  #hf-dpm .dpm-note{font-size:12px;color:var(--mut);border-left:3px solid var(--acc);padding:6px 10px;margin:8px 0 0;background:var(--card2);border-radius:6px}
  #hf-dpm .dpm-dec{font-size:12.5px;padding:6px 0;border-top:1px solid var(--line)}#hf-dpm .dpm-wide{grid-column:1/-1;overflow-x:auto}
  #hf-dpm .dpm-head{margin:0 0 10px}#hf-dpm .dpm-head h2{margin:0 0 4px}#hf-dpm .dpm-head p{margin:0;color:var(--mut);font-size:13px}`;

  function bank(o) {
    const b = o.bank || {}, rows = o.desires || [];
    const head = b.state === 'approved' ? pill('approved v' + b.approved.version, 'approved')
      : b.state === 'proposed' ? pill('proposed v' + b.proposal.version + ' — waiting for Vincent', 'proposed') : pill('no list yet', 'none');
    const body = rows.length ? `<table><tr><th>Desire</th><th>Status</th><th>Competitors</th><th>Clusters</th><th>Attention · USR · PVR</th></tr>${rows.map(r => {
      const ru = r.rollup || {};
      const pv = (ru.pvr_passing || []).map(x => `${esc(x.cluster)} ${pct(x.pvr)}`).join(', ') || '–';
      return `<tr><td><b>${esc(r.label)}</b><div class="dpm-sub">${esc(r.description || '')}</div></td><td>${pill(r.status)}<div class="dpm-sub">${esc(r.progress || '')}</div></td>
        <td>${r.competitors || 0}<div class="dpm-sub">reach ${num(r.competitor_reach)}</div></td>
        <td>${esc((r.clusters_confirmed || []).join(', ') || '–')}${(r.clusters_proposed || []).length ? `<div class="dpm-sub">proposed: ${esc(r.clusters_proposed.join(', '))}</div>` : ''}</td>
        <td>att ${esc(ru.attention_pass || '–')} · USR max ${pct(ru.usr_max)}<div class="dpm-sub">PVR (passing): ${esc(pv)}</div></td></tr>`;
    }).join('')}</table>`
      : `<div class="dpm-sub">No bank list yet. The Grok Analyst reads competitors (${o.competitors ? o.competitors.read_current + '/' + o.competitors.processable + ' processable read' : ''}), then proposes 3-6 core desires; Vincent approves.</div>`;
    return `<div class="dpm-card dpm-wide"><h3>Desire bank (ICP-01) ${head}</h3>${body}<div class="dpm-note">${esc(o.rules.desire)}</div></div>`;
  }

  // v226 (task_v226 item 2): Analyst read progress (competitor ICP + POS reads, source Reel video reads)
  function progress(o) {
    const p = o.progress; if (!p) return '';
    const c = p.competitor_reads || {}, s = p.source_reads || {}, b = s.open_batch, busy = c.due || s.pending;
    return `<div class="dpm-card dpm-wide"><h3>Analyst reads ${pill(busy ? 'in progress' : 'done', busy ? 'testing' : 'validated')}</h3>
      <div class="dpm-cond"><b>${c.read || 0}/${c.processable || 0}</b><span>competitor ICP + POS reads done${c.due ? ` · ${c.due} due` : ''}${c.stale ? ` · ${c.stale} stale` : ''}</span></div>
      <div class="dpm-cond"><b>${s.pending || 0}</b><span>source Reels waiting for the video read${s.oldest_queued_at ? ` · oldest queued ${esc(String(s.oldest_queued_at).slice(0, 10))}` : ''}${b ? ` · open batch ${b.read}/${b.of}` : ''}${s.stalled_h ? ` · <span class="dpm-pill dpm-bad">no progress ${s.stalled_h} h</span>` : ''}</span></div>
      <div class="dpm-sub">${esc(p.rule || '')}</div></div>`;
  }

  function posCard(p) {
    const pas = (p.passing || []).map(x => `<tr><td>${esc(x.cluster)}</td><td>${pct(x.pvr)}</td><td>${num(x.reach)}</td><td>${esc(x.test || '')}</td></tr>`).join('');
    const extra = p.hypothesis ? `<div class="dpm-sub">${esc(p.hypothesis)}</div>` : '';
    return `<div class="dpm-card"><h3>${esc(p.id)} ${pill(p.status)}</h3>${extra}
      <div class="dpm-sub">${esc(p.plain)}</div>
      <div style="margin:6px 0;font-size:12.5px">Clusters: <b>${esc((p.members || []).join(', ') || '–')}</b></div>
      ${pas ? `<table><tr><th>Passed Stage A</th><th>PVR</th><th>Reach</th><th>Read</th></tr>${pas}</table>` : '<div class="dpm-sub">No cluster passed Stage A in this set yet.</div>'}</div>`;
  }

  function model(m) {
    const c = (m.conditions || []).map(x => `<div class="dpm-cond"><b>${x.met ? '✓' : '✗'}</b><span>${esc(x.label)}<div class="dpm-sub">${esc(x.detail)}</div></span></div>`).join('');
    const head = m.suspected ? pill('suspected', 'failed') : m.early_warning ? pill('early warning', 'testing') : pill('not suspected', 'validated');
    return `<div class="dpm-card"><h3>Model check ${head}</h3>${c}<div class="dpm-note">${esc(m.status)}<br>ICP-02 probe: ${esc(m.icp02_probe || '')}</div></div>`;
  }

  function clusters(o) {
    const lab = {}; (o.desires || []).forEach(d => { lab[d.key] = d.label; });
    const tag = t => !t ? '–' : t.confirmed ? `${esc(lab[t.confirmed] || t.confirmed_label || t.confirmed)} ${pill('confirmed', 'approved')}` : t.proposed ? `${esc(lab[t.proposed] || t.proposed_label || t.proposed)} ${pill('proposed', 'proposed')}` : '–';
    const rows = (o.clusters || []).map(c => `<tr><td><b>${esc(c.cluster_id)}</b><div class="dpm-sub">${esc(c.label || '')}</div></td><td>${tag(c.desire)}</td>
      <td>${esc(c.pos)} <span class="dpm-sub">${esc(c.pos_source)}</span></td>
      <td>${c.passed_stage_a ? pill('Stage A PASS', 'validated') : c.parked_low_attention ? pill('parked: low attention', 'weak') : '–'}</td>
      <td>${num(c.reach)} · att ${c.attention_pass ? '✓' : '✗'} · USR ${pct(c.usr)} · PVR ${pct(c.pvr)}<div class="dpm-sub">${(c.tests || []).map(t => esc(t.name) + (t.status ? ' — ' + esc(t.status) : '')).join('<br>')}</div></td></tr>`).join('');
    const pick = (o.next_cluster_pick || []).map(x => `<tr><td><b>${esc(x.cluster_id)}</b> ${esc(x.label || '')}</td><td>${esc(x.core_desire || '–')}${x.desire_tag ? ' ' + pill(x.desire_tag.state, x.desire_tag.state === 'confirmed' ? 'approved' : 'proposed') : ''}</td><td>${esc((x.pos_tag || {}).id || 'POS-01')} <span class="dpm-sub">${esc((x.pos_tag || {}).state || '')}</span></td></tr>`).join('');
    return `<div class="dpm-card dpm-wide"><h3>Clusters: desire + POS tags</h3>
      <table><tr><th>Cluster</th><th>Desire</th><th>POS</th><th>Result</th><th>Reach · attention · USR · PVR · Tests</th></tr>${rows || '<tr><td colspan="5" class="dpm-sub">No cluster tested yet.</td></tr>'}</table>
      <h3 style="margin-top:12px">Next-cluster pick (Vincent confirms)</h3><table><tr><th>Cluster</th><th>Desire</th><th>POS</th></tr>${pick || '<tr><td colspan="3" class="dpm-sub">No ranked cluster.</td></tr>'}</table></div>`;
  }

  function decisions(o) {
    const items = (o.brief_items || []).map(b => `<div class="dpm-dec">${pill(b.who)} ${esc(b.text)}</div>`).join('');
    const cards = Object.entries(o.cards || {}).filter(([, c]) => c.status === 'open').map(([k, c]) => `<div class="dpm-dec">${pill('card', 'proposed')} ${esc(c.title)}</div>`).join('');
    return `<div class="dpm-card"><h3>Decisions for Vincent</h3>${items || cards ? items + cards : '<div class="dpm-sub">Nothing to decide now.</div>'}</div>`;
  }

  async function load() {
    const host = document.getElementById('s-positioning');
    if (!host) return;
    let box = document.getElementById('hf-dpm');
    if (!box) {
      box = document.createElement('div');
      box.id = 'hf-dpm';
      const hero = host.querySelector('.research-hero');
      hero ? hero.after(box) : host.prepend(box);
    }
    try {
      const r = await fetch('/api/desire-pos', {credentials: 'same-origin'});
      const o = await r.json();
      if (o.error) throw new Error(o.error);
      box.innerHTML = `<div class="dpm-head"><div><h2>Desire / POS / Model</h2><p>One ICP → a fixed bank of core desires → many clusters. Each cluster carries a desire tag and a POS tag. Read only: the bots propose, Vincent decides.</p></div></div>
        <div class="dpm-grid">${progress(o)}${bank(o)}${decisions(o)}${posCard(o.pos['POS-01'])}${posCard(o.pos['POS-02'])}${model(o.model)}${clusters(o)}</div>`;
    } catch (e) {
      box.innerHTML = `<div class="dpm-card"><h3>Desire / POS / Model</h3><div class="dpm-sub">Could not load: ${esc(e.message)}</div></div>`;
    }
  }

  const st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
  const orig = window.tab;
  if (typeof orig === 'function' && !orig.__dpm) {
    window.tab = function (t) { const r = orig.apply(this, arguments); if (t === 'positioning') load(); return r; };
    window.tab.__dpm = true;
  }
  function route() {
    if (location.hash === '#desire') {
      window.tab('positioning');
      setTimeout(() => document.getElementById('hf-dpm')?.scrollIntoView({block: 'start'}), 300);
    }
  }
  window.addEventListener('hashchange', route);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', route); else route();
  window.hfDesirePos = load;
})();
