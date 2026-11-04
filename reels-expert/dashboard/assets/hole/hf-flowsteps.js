/* Shared test step sequence (owner 2026-10-20: "pick cluster -> produce -> post ... then the read"). One source for the
   Next steps live-test cards and the Live map flowchart. A test's current step comes from its next-step codes (setup
   choices) and the Test timeline (Reels published / planned posting dates / read due). */
(() => {
  'use strict';
  const READ = ['DECISION_DUE', 'OWNER_DECISION', 'A_PASS_PENDING_PVR', 'KEEP_STRONG_REPLACE_WEAK', 'USR_REPAIR', 'PVR_MISS', 'NEXT_CLUSTER',
    'PARK_AND_NEXT_CLUSTER', 'OWNER_CALL_NOT_MEASURABLE', 'QUALIFICATION_INCONCLUSIVE', 'DECIDE_SHORT_SAMPLE', 'REPLACE_ACCOUNT', 'REPLACE_ACCOUNT_USR',
    'KEEP_CONTROL', 'KEEP_FORMAT', 'KEEP_NEW_TREATMENT', 'B_PASS_KEEP_EPISODES', 'STORY_CHANGE_IS_B', 'REJECT_PACKAGE'];
  const make = n => [
    ['produce', 'Produce the Reels', `${n} · Dot sends the job, Claude makes them`, 'dot', ['FRESH_ECS', 'START_STAGE_A', 'RUN_STAGE_A', 'START_DECLARED_SAMPLE']],
    ['post', 'Post the Reels', 'Dot posts each one through Zernio', 'make', ['POSTING_TIME', 'POSTING_TIME_SPREAD']],
    ['wait', 'Wait 72 h after the last Reel', 'Dot types the readings every day', 'wait', ['FINISH_SAMPLE', 'AWAIT_REACH', 'ENTER_READINGS', 'ENTER_MISSING_READINGS', 'FINISH_DECLARED_SAMPLE']],
    ['read', 'The read', '', 'you', READ]];
  const SIX = '3 ECs × 2 RVs = 6 Reels';
  const SEQ = {
    account_qualification: [['checklist', 'Finish the account checklist', 'Handle, brand profile, clean status, Insights, Zernio, 24-48 h warm-up', 'you', ['FINISH_ACCOUNT_CHECKLIST', 'CONNECT_ZERNIO']],
      ['cluster', 'Pick the qualification cluster', 'Top-ranked cluster, prefilled', 'you', ['CHOOSE_CLUSTER']],
      ['usr', 'Pick the USR approach', 'Copy competitor looks / mixed / our looks', 'you', ['CHOOSE_USR_APPROACH']], ...make(SIX)],
    stage_a: [['cluster', 'Pick the cluster', 'Fits the positioning; ranked by proof, brand fit, ICP fit', 'you', ['CHOOSE_CLUSTER']],
      ['usr', 'Pick the USR approach', 'Discovery / mixed / our approved looks', 'you', ['CHOOSE_USR_APPROACH']], ...make(SIX)],
    usr_repair: [['plan', 'Approve the repair looks', 'Same stories, new Outfit / Background / Presentation', 'you', ['DECLARE_VARIABLES', 'CHOOSE_USR_APPROACH']], ...make('6 Reels')],
    pvr_repair: [['plan', 'Approve the curiosity package', 'Same stories, a stronger reason to visit', 'you', ['DECLARE_VARIABLES', 'PROD_PVR_PACKAGE']], ...make('6 Reels')],
    stage_b: [['plan', 'Pick fresh ECs', '70% reference-led / 20% remix / 10% original', 'you', ['FRESH_ECS', 'PRODUCTION_STAGE_B']], ...make('6 Reels')],
    c1: [['plan', 'Declare the new hook', 'One hook change, same stories', 'you', ['DECLARE_VARIABLES']], ...make('3+ matched pairs')],
    c2: [['plan', 'Declare the new format', 'Same stories in the new format', 'you', ['DECLARE_VARIABLES']], ...make('6 Reels')],
    production: [['produce', 'Produce fresh ECs', '1 Reel per fresh EC · 70/20/10 mix', 'dot', ['FRESH_ECS']],
      ['post', 'Post every day', 'About 3 Normal + 1-2 Trial Reels', 'make', ['POSTING_TIME', 'POSTING_TIME_SPREAD']],
      ['read', 'Health read', '9-Reel windows at 72-96 h', 'wait', ['PRODUCTION_HEALTH_UNREADABLE', 'PROD_USR_REPAIR', 'PROD_PVR_MISS', 'NEW_PRODUCTION_VERSION']]]};
  const SETUP = new Set(['checklist', 'cluster', 'usr', 'plan']);
  const day = v => { const d = v ? new Date(v) : null; return d && !isNaN(d) ? d.toLocaleDateString('en-US', {month: 'short', day: 'numeric'}) : ''; };

  /* g = a /api/next-steps test group; tl = its /api/test-timeline item (optional). */
  function build(g, tl) {
    const seq = SEQ[g.stage]; if (!seq) return null;
    const codes = new Set((g.steps || []).map(s => s.code));
    const pub = Number((tl || {}).published) || 0, tot = Number((tl || {}).total) || 6;
    const now = Date.now(), due = (tl || {}).decide_at ? new Date(tl.decide_at).getTime() : null;
    const verdict = String(g.verdict || ((g.evaluator || {}).gate_status) || '').toUpperCase();
    let cur = seq.findIndex(s => SETUP.has(s[0]) && s[4].some(c => codes.has(c)));
    if (cur < 0 && g.planned) cur = 0;
    // v234: the launch checklist ticks itself from data; once every item is done (data + Elle's taps) the label moves on
    if (cur === 0 && g.checklist && g.checklist.complete && !codes.has('CONNECT_ZERNIO')) cur = 1;
    const at = k => seq.findIndex(s => s[0] === k);
    if (cur < 0) {
      if (g.stage === 'production') cur = at('post');
      // INVALID only reaches the read once Reels were posted (owner 2026-10-20: a new, unposted test never shows "the read")
      else if (seq.some(s => s[0] === 'read' && s[4].some(c => codes.has(c))) || ['PASS', 'BELOW_TARGET'].includes(verdict) || (verdict === 'INVALID' && pub > 0) || (pub >= tot && due && now >= due)) cur = at('read');
      else if (pub >= tot) cur = at('wait');
      else if (pub > 0) cur = at('post');
      else cur = (tl && tl.prepared && tl.prepared.ready >= tl.prepared.target) ? at('post') : at('produce');
    }
    const ch = g.choice || {};
    const auto = ch.auto || /^auto/.test(String(ch.by || '')), autoUsr = ch.usr && (ch.usr.auto || /^auto/.test(String(ch.usr.by || '')));
    const steps = seq.map(([k, label, sub, who], i) => {
      let note = sub;
      if (k === 'checklist' && codes.has('CONNECT_ZERNIO')) { label = 'Connect it to Zernio';  // owner 2026-10-22: name what is missing
        const z = (g.steps || []).find(x => x.code === 'CONNECT_ZERNIO'); note = z && (z.missing || []).length ? 'Missing: ' + z.missing.join('; ') : 'Connect the account to Zernio, then add its Zernio id on the Accounts page'; }
      else if (k === 'checklist' && g.checklist) { const c = g.checklist;  // v234: done / total, auto ticks and who is on the next item
        note = (c.total ? `${c.done} of ${c.total} done${(c.auto || []).length ? ` (${c.auto.length} ticked from data)` : ''} · ` : '') + ((c.missing || []).length ? `Missing: ${(c.missing || []).join('; ')}` : 'Done')
          + ((c.human || []).length ? ` · Elle confirms ${c.human.length} (one card in her inbox)` : '') + (c.next_owner ? ` · next: ${c.next_owner}` : ''); }
      if (k === 'cluster' && ch.cluster_id) note = `${auto ? 'Auto-picked' : 'Confirmed'}: ${ch.cluster_id}${ch.label ? ' · ' + ch.label : ''}${auto ? ' · review at Produce' : ''}`;
      if (k === 'usr' && ch.usr) note = `${autoUsr ? 'Auto-picked' : 'Confirmed'}: ${ch.usr.label || ch.usr.approach}${autoUsr ? ' · review at Produce' : ''}`;
      if (k === 'produce' && (auto || autoUsr) && g.stage !== 'production') note = `${sub} · you + Dot review the cluster (${ch.cluster_id || '?'}) and looks (${(ch.usr || {}).approach || '?'}) here`;
      if (k === 'produce' && tl && tl.prepared) note = `Prepared in advance: ${tl.prepared.ready}/${tl.prepared.target} ready`;
      if (k === 'post' && tl && g.stage !== 'production') note = `${pub} of ${tot} posted${tl.first_post ? ` · planned ${day(tl.first_post)}${tl.last_post && day(tl.last_post) !== day(tl.first_post) ? '–' + day(tl.last_post) : ''}` : ''}`;
      if (k === 'wait' && tl && tl.decide_at) note = `Read due ${day(tl.decide_at)} · ${sub}`;
      if (k === 'read' && tl && tl.decide_at && g.stage !== 'production') note = `Due ${day(tl.decide_at)}`;
      return {k, label, note, who, state: i < cur ? 'done' : i === cur ? 'now' : 'next'};
    });
    const step = (g.steps || [])[0];
    return {steps, cur, now: steps[cur], action: step && (step.lane || 'you') === 'you' ? step : null,
      posted: pub, total: tot, readDue: tl ? day(tl.decide_at) : '', hasData: pub > 0};
  }

  /* ---------- plans (owner 2026-10-21): prepared batches and pencilled tests follow the same flowchart ---------- */
  const BR = {
    account_qualification: {read: '72 h after the LAST Reel: reach-weighted organic US across all 6',
      br: [['US 30% or more', 'QUALIFY → pick its first cluster → Stage A', 'pass'], ['US under 30%', 'One matched V2 (Outfit / Background / Presentation) → under again = replace the account', 'fail'],
        ['Not measurable or no valid read', 'Your call: qualify, V2, replace or wait', 'call']]},
    stage_a: {read: '72 h after the last Reel, 3,000+ reach: attention → US → profile visits',
      br: [['All pass, 2+ qualified ECs', 'A PASS → Production (only ECs with US 30%+)', 'pass'], ['Only profile visits miss', 'Still A PASS → Production (fix visits there)', 'pass'],
        ['US under 30%', 'USR repair → still under = park the cluster', 'fail'], ['Exactly 1 strong EC', 'Keep it, replace the weak ECs → new Stage A (max 2 retries)', 'fail'],
        ['No strong EC', 'Cluster failed → pick the next cluster', 'fail']]}};
  function buildPlan(p) {
    const stage = p.stage || 'stage_a', post = p.kind === 'prepare' ? (p.start || '') : '';
    const ecs = (p.ec_ids || []).length, ready = Number(p.ready) || 0, target = Number(p.ready_target) || 6;
    let seq;
    if (p.kind === 'prepare') {
      seq = [
        ['cluster', 'Pick the cluster', p.cluster ? `Picked: ${p.cluster}` : 'Dot picks the next ranked cluster (or you do)', 'dot', !!p.cluster],
        ['ecs', 'Pick 3 EC cards with working sources', ecs ? `${ecs} EC${ecs === 1 ? '' : 's'}: ${(p.ec_ids || []).slice(0, 3).join(', ')}${ecs > 3 ? '…' : ''}` : 'Dot picks them from the cluster', 'dot', ecs > 0],
        ['prepare', 'Prepare the Reels', `${ready}/${target} ready · each EC: master + 2 RVs · Dot sends the job, Claude makes them`, 'dot', ecs > 0 && ready >= target],
        ['account', 'Assign an account', p.profile_id ? `Assigned: ${p.account || p.profile_id}` : 'You or Dot pick it (an account can run several tests)', 'you', !!p.profile_id],
        ['test', 'Create the Test on that account', p.test_id ? `Test ${p.test_id}` : 'The saved Reels move onto it; nothing is re-made', 'you', !!p.test_id],
        ['post', 'Post the Reels', post ? `Posts from ${day(post)} · the read clock starts at posting` : 'Pick a post-from date when the Test exists', 'make', false],
        ['wait', 'Wait 72 h after the last Reel', 'Dot types the readings every day', 'wait', false],
        ['read', 'The read', (BR[stage] || {}).read || '', 'you', false]];
    } else {
      seq = (SEQ[stage] || SEQ.stage_a).map(([k, label, sub, who]) => [k, label, k === 'post' && p.start ? `Planned start ${day(p.start)}` : sub, who, false]);
    }
    let cur = seq.findIndex(s => !s[4]); if (cur < 0) cur = seq.length - 1;
    const steps = seq.map(([k, label, note, who], i) => ({k, label, note, who, state: i < cur ? 'done' : i === cur ? 'now' : 'next'}));
    return {steps, cur, now: steps[cur], action: null, posted: 0, total: target, readDue: '', hasData: false, plan: true};
  }
  /* the Live map flowchart look (lm-* styles): connected boxes, the read, then its outcomes */
  function render(F, stage, head, ctx) {
    if (!F) return '';
    ctx = ctx || null;  // owner 2026-10-21: with ctx the boxes are actionable (button on "You are here", open boxes clickable)
    const e = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const lab = {done: 'Done', now: 'You are here', next: 'Next'};
    const who = w => w === 'you' ? ' · your call' : w === 'dot' ? ' · Dot is on it' : w === 'make' ? ' · Dot posts' : w === 'wait' ? ' · waiting' : '';
    const node = (cls, k, t, b, step) => {
      const open = ctx && step && cls !== 'done', where = step ? (GO[step] || [])[1] : '';
      const attrs = open ? (where === 'plan' ? ' data-edit' : ctx.test_id ? ` role="button" tabindex="0" data-flow-open="${e(ctx.test_id)}" data-flow-step="${e(step)}"` : '') : '';
      return `<div class="lm-n ${cls}${open ? ' lm-go' : ''}"${attrs}><span class="lm-k">${e(k)}</span><b>${e(t)}</b>${b ? `<span>${e(b)}</span>` : ''}${
        ctx && cls === 'here' && step ? `<div class="lm-do">${go(step, ctx)}</div>` : ''}</div>`;
    };
    const f = BR[stage] || {};
    const body = F.steps.filter(s => s.k !== 'read').map(s => node(s.state === 'now' ? 'here' : s.state === 'done' ? 'done' : 'step',
      s.state === 'now' ? 'You are here' + who(s.who) : lab[s.state], s.label, s.note, s.k)).join('<span class="lm-v" aria-hidden="true"></span>');
    const readNow = F.now && F.now.k === 'read';
    const brs = (f.br || []).length ? `<div class="lm-split" aria-hidden="true"></div><div class="lm-brs">${f.br.map(([c, g, t]) =>
      `<div class="lm-b t-${t}"><span class="lm-if">If ${e(c)}</span><span class="lm-dn" aria-hidden="true">↓</span><span class="lm-then">${e(g)}</span></div>`).join('')}</div>` : '';
    return `<div class="lm-flow">${head ? `<div class="lm-fh">${head}</div>` : ''}${body}<span class="lm-v" aria-hidden="true"></span>
      ${node(readNow ? 'here' : 'read', readNow ? 'You are here · the read' : 'The read', f.read || 'The read', '', 'read')}${brs}</div>`;
  }
  /* (GO / go are used by render above: render only runs after this file has loaded) */
  /* Compact flowchart for drawers (owner 2026-10-21: "not actionable ... bad design"): one short row per step, the current
     step gets the button that does it, the read's outcomes fold away. ctx = {test_id, profile_id}. */
  const GO = {checklist: ['Open the account checklist', 'setup'], cluster: ['Pick it in the test card', 'test'], usr: ['Pick it in the test card', 'test'],
    plan: ['Open the test card', 'test'], produce: ['Open the test card', 'test'], post: ['Open posting', 'test'], wait: ['Enter readings', 'test'],
    read: ['Make the call', 'test'], ecs: ['Edit the plan', 'plan'], prepare: ['Edit the plan', 'plan'], account: ['Assign an account', 'plan'], test: ['Edit the plan', 'plan']};
  function go(k, ctx) {
    const [label, where] = GO[k] || ['Open the test card', 'test'], e = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    if (where === 'setup' && ctx.profile_id) return `<button type="button" class="tl-btn primary" onclick="window.tab&&tab('accounts');window.openAccountSetup&&openAccountSetup('${e(ctx.profile_id)}')">${label}</button>`;
    if (where === 'plan') return `<button type="button" class="tl-btn primary" data-edit>${label}</button>`;
    if (ctx.test_id) return `<button type="button" class="tl-btn primary" onclick="window.hfTestPopup&&hfTestPopup.open('${e(ctx.test_id)}')">${label}</button>`;
    return '';
  }
  function compact(F, stage, ctx = {}) {
    if (!F) return '';
    const e = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const who = w => w === 'you' ? 'Your call' : w === 'dot' ? 'Dot does it' : w === 'make' ? 'Dot posts' : w === 'wait' ? 'Waiting' : '';
    const f = BR[stage] || {};
    const rows = F.steps.map((s, i) => {
      const now = s.state === 'now', done = s.state === 'done';
      return `<li class="tlf-s ${s.state}"><span class="tlf-dot" aria-hidden="true">${done ? '✓' : i + 1}</span><div class="tlf-t"><b>${e(s.label)}</b>${
        !done && s.note ? `<small>${e(s.note)}</small>` : ''}${now ? `<div class="tlf-act"><span class="tlf-who">${e(who(s.who))}</span>${go(s.k, ctx)}</div>` : ''}</div>${
        now ? '<span class="tlf-now">Now</span>' : ''}</li>`;
    }).join('');
    const outs = (f.br || []).length ? `<details class="tlf-outs"><summary>What happens at the read</summary><ul>${f.br.map(([c, g, t]) =>
      `<li class="t-${t}"><span>If ${e(c)}</span><b>${e(g)}</b></li>`).join('')}</ul></details>` : '';
    const n = F.steps.length, at = Math.min(n, (F.cur || 0) + 1);
    return `<div class="tlf"><div class="tlf-h"><b>Step ${at} of ${n}</b><span class="tlf-bar" aria-hidden="true">${F.steps.map(s => `<i class="${s.state}"></i>`).join('')}</span></div><ol>${rows}</ol>${outs}</div>`;
  }
  window.hfFlowSteps = {build, buildPlan, render, compact, SEQ, day};
})();
