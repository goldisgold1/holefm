// ap1129 MACROMAP: what the commander marks say (dashboard/assets/hole/macromap.js plan) and which words stay on a box
// (dashboard/assets/hole/diet.js rule). Pure parts only. Run: node tests/test_macromap_js_1129.js
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert');
const dir = process.env.MACROMAP_DIR || path.join(__dirname, '..', 'dashboard', 'assets', 'hole');
const ctx = {window: {}, location: {search: ''}};
vm.runInNewContext(fs.readFileSync(path.join(dir, 'macromap.js'), 'utf8'), ctx);
vm.runInNewContext(fs.readFileSync(path.join(dir, 'diet.js'), 'utf8'), ctx);
const MM = ctx.window.hfMacroMap, DT = ctx.window.hfDiet;
assert.ok(MM && MM.plan && DT && DT.rule, 'both files expose their pure part');
let fails = 0;
const t = (name, fn) => { try { fn(); console.log('ok   ' + name); } catch (e) { fails++; console.log('FAIL ' + name + ': ' + e.message); } };
const NOW = Date.parse('2026-11-29T16:00:00Z');
const base = () => ({
  feed: {at_utc: '2026-11-29T15:59:00+00:00', stale_after_min: 5, map: {here: {light: 'red'}},
    line: {chk: {light: 'red'}, num: {light: 'red'}, post: {light: 'green'}},
    accounts: [{name: 'isz.rose', doing: 'main'}, {name: '2_rosie', doing: 'lost'}],
    macro: {handovers: {post: {in: 16, out: 7}, num: {in: 7, out: 0}}, slot_plan: {M1: {on: true}},
      tests: [{at: 'stage_a', name: 'Bed goodnight POV', have: 0, need: 6, accounts: 1, state: 'waiting'}],
      doctor: {num: {what: '3 waiting', age_h: 30, cause: 'Pixel reads not back', who: 'Elle', fix: 'phone online'},
               chk: {what: '1080p copy failing on every try · 9 Reels wait', age_h: 15, cause: 'Outside: the upscale service says: Insufficient credits', who: 'not named in the records', fix: 'one re-run each'},
               post: {what: '1 waiting', cause: 'x', who: 'Publisher'}},
      locks: {milking: {open: false, accounts: [{chips: [{text: 'profile visits at target', ok: false}, {text: '200+ followers', ok: false}, {text: 'Trial Reel option', ok: false}]}]}}}},
  pmf: {models: [{id: 'M1', status: 'live', here: 'position', pos_since: '2026-11-23', decides: 'Profile visits 2.5%+ on 2 clusters, either way (R-TRACKER)',
    in_the_way: ["Profile-visit read: routine OFF; newest read 18 days old"], steps: [{key: 'production', state: 'active', value: '0 of 9 mature'}],
    fit: {gates: [{key: 'pos', state: 'here'}]}}, {id: 'M2', status: 'draft'}]},
  sheet: {diagnosis: {rows: [{cells: [{n: 2, need: 9, pvr: 0}]}, {cells: [{n: 0, need: 9, pvr: null}]}]}},
  chain: {line: {money: {net: 1215, goal: 2000, line_pct: 96.7}, tight: {key: 'chk'}, stations: [{key: 'chk', pile: 20, out_14: 43}]}},
  spend: {caps: {day: {used: 0, cap: 50}}, profit: {net: {net: 1215}, spend: 431.62}, coverage: {floor: true}},
  inbox: {items: [{group: 'blockers', key: 'p1', title: 'Top up WaveSpeed (1080p upscale)'}, {group: 'decisions', key: 'p2', title: 'phone thing'},
                  {group: 'blockers', key: 'p3', title: 'Sign in to Google Drive'}]}
});

t('her step, day N from the day it started, and the step light', () => {
  const p = MM.plan(base(), NOW);
  assert.strictEqual(p.step.name, 'visits step');
  assert.strictEqual(p.step.day, 7);
  assert.strictEqual(p.step.light, 'red');
});
t('no phone read = "no read" (never a number), with the sample as have/need and the leak mark', () => {
  const p = MM.plan(base(), NOW).polaris;
  assert.strictEqual(p.read, null);
  assert.strictEqual(p.have, 2); assert.strictEqual(p.need, 9);
  assert.strictEqual(p.target, '2.5%');
  assert.strictEqual(p.leak, true);
});
t('a fresh read shows the number', () => {
  const I = base(); I.feed.map.here.light = 'green'; I.sheet.diagnosis.rows[0].cells[0].pvr = 1.8;
  assert.strictEqual(MM.plan(I, NOW).polaris.read, 1.8);
});
t('a stale feed is no signal: her number reads "no read"', () => {
  const I = base(); I.feed.map.here.light = 'green'; I.sheet.diagnosis.rows[0].cells[0].pvr = 1.8; I.feed.at_utc = '2026-11-29T15:00:00+00:00';
  assert.strictEqual(MM.plan(I, NOW).polaris.read, null);
});
t('the part holding her step is the one her record names, and only while it is red', () => {
  assert.strictEqual(MM.plan(base(), NOW).holds, 'num');
  const I = base(); I.feed.line.num.light = 'amber';
  assert.strictEqual(MM.plan(I, NOW).holds, null);
});
t('slot plan mark only when off', () => {
  assert.strictEqual(MM.plan(base(), NOW).slotOff, false);
  const I = base(); I.feed.macro.slot_plan = {};
  assert.strictEqual(MM.plan(I, NOW).slotOff, true);
});
t('money: behind pace, spent today of the cap, $ back per $ said as account level', () => {
  const p = MM.plan(base(), NOW);
  assert.strictEqual(p.money.behind, 719);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(p.spent)), {used: 0, cap: 50});
  assert.strictEqual(p.back.x, 2.8); assert.strictEqual(p.back.basis, 'account'); assert.strictEqual(p.back.floor, true);
  assert.strictEqual(p.pathMoney, 1215);
});
t('two live models: no single model gets the account NET on her path', () => {
  const I = base(); I.pmf.models[1].status = 'live';
  assert.strictEqual(MM.plan(I, NOW).pathMoney, null);
});
t('tests in flight: Stage A from the feed, the main window from her ladder, cannot be judged with no read', () => {
  const p = MM.plan(base(), NOW).tests;
  assert.strictEqual(p.length, 2);
  assert.strictEqual(p[1].at, 'main'); assert.strictEqual(p[1].name, 'first 9 Reels'); assert.strictEqual(p[1].state, 'no_read');
});
t('only the tightest (the line rule, unchanged) prints its rate; the rest are hover text', () => {
  const p = MM.plan(base(), NOW);
  assert.strictEqual(p.neck.key, 'chk'); assert.strictEqual(p.neck.text, '20 wait · 43 out/14d');
  assert.strictEqual(p.hover.num, '7→0 · 7d');
});
t('his blockers land on the part they block; decisions and unmatched blockers do not', () => {
  const p = MM.plan(base(), NOW);
  assert.deepStrictEqual(Object.keys(p.blockers), ['chk']);
});
t('a stuck part opens a doctor card; with his blocker it has his button, else "nothing for you"', () => {
  const p = MM.plan(base(), NOW);
  assert.ok(/You: Top up WaveSpeed/.test(p.doc.chk.who)); assert.strictEqual(p.doc.chk.button.href, '/#inbox');
  assert.strictEqual(p.doc.num.button, null); assert.ok(/^Elle/.test(p.doc.num.who));
  assert.strictEqual(p.doc.post, undefined);   // a green part opens no card
});
t('accounts say what they do; locks from records', () => {
  const p = MM.plan(base(), NOW);
  assert.strictEqual(p.units[1].doing, 'lost');
  assert.strictEqual(p.locks[0].k, 'milking'); assert.strictEqual(p.locks[0].open, false); assert.strictEqual(p.locks[0].chips.length, 3);
  assert.strictEqual(p.locks[1].k, 'originals'); assert.strictEqual(p.locks[1].open, false);
});
t('no live model: nothing is drawn', () => {
  const I = base(); I.pmf.models = [{id: 'M2', status: 'draft'}];
  assert.strictEqual(MM.plan(I, NOW).ok, false);
});

const c = (o) => Object.assign({keepIn: false, dqTitle: false, btnLink: false, fontPx: 13, chip: false}, o || {});
t('diet keeps names, numbers, money, states, buttons, a decision line', () => {
  for (const [s, o] of [['FIND CREATORS', {keepIn: true}], ['20→5', {}], ['2 of 7', {}], ['18d', {}], ['$1,215', {}], ['Costs $432 · profit $783 this month', {}], ['passed', {fontPx: 22}],
                        ['PASS', {}], ['Top up WaveSpeed', {dqTitle: true}], ['WRITE IT', {keepIn: true}]])
    assert.strictEqual(DT.rule(s, c(o)), 'keep', s);
});
t('diet hides sentences, captions, rules and chip names', () => {
  for (const [s, o] of [['Only Reels with US share 30%+ count.', {}], ['found · added today', {}], ['phone\'s newest read is 18 days old', {}],
                        ['No verdict under 3,000 views a try', {}], ['Producer', {chip: true}]])
    assert.strictEqual(DT.rule(s, c(o)), 'hide', s);
});

t('the Board Decide part renders nothing when no card waits, and its cards when one does', () => {
  const board = fs.readFileSync(process.env.BOARD_HTML || path.join(dir, 'board.html'), 'utf8');
  const i = board.indexOf('  function decideP(d){'), k = board.indexOf('window.hfBoardDecide', i);
  assert.ok(i > 0 && k > i, 'decideP found');
  const c2 = {esc: (x) => String(x), decideCard: (c) => '<div class="card">' + c.t + '</div>'};
  vm.runInNewContext(board.slice(i, k) + '; this.decideP = decideP;', c2);
  assert.strictEqual(c2.decideP({cards: [], yours: 0}), '');
  assert.ok(/class="card"/.test(c2.decideP({cards: [{t: 'x'}], yours: 1})));
});

if (fails) { console.log(fails + ' failed'); process.exit(1); }
console.log('all passed');
