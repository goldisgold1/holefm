// livemap-1129: what the page shows from the feed (dashboard/assets/hole/livemap.js, pure part). Run: node tests/test_livemap_js_1129.js
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert');
const file = process.env.LIVEMAP_JS || path.join(__dirname, '..', 'dashboard', 'assets', 'hole', 'livemap.js');
const ctx = {window: {}};
vm.runInNewContext(fs.readFileSync(file, 'utf8'), ctx);
const LM = ctx.window.hfLiveMap;
assert.ok(LM && typeof LM.view === 'function', 'livemap.js exposes hfLiveMap.view');

const AT = Date.parse('2026-11-29T12:00:00Z');
const FEED = {at_utc: '2026-11-29T12:00:00+00:00', stale_after_min: 5,
  map: {main: {light: 'green', age_min: 1, done: 3, plan: 3}, here: {light: 'red', age_min: 25000}, fit: {light: 'off'}},
  line: {chk: {light: 'red', age_min: 0}, post: {light: 'green', age_min: 0, done: 4, plan: 4}},
  bots: {Analyst: {light: 'green', age_min: 10}},
  accounts: [{name: 'isz.rose', at: 'main', posted: 3, slots: 4, next_min: 120, live: true}],
  flow: {into_main: {moving: 1, pile: 12}}};
const OFF = ['built', 'profile', 'fit', 'look2', 'look3', 'prof2', 'prof3', 'stk1', 'stk2', 'drop1', 'drop2'];   // steps not switched on: drawn 'off', not a signal
let fails = 0;
const t = (name, fn) => { try { fn(); console.log('ok   ' + name); } catch (e) { fails++; console.log('FAIL ' + name + ': ' + e.message); } };

t('fresh feed shows its lights, ages move on with the clock', () => {
  const v = LM.view(FEED, AT + 2 * 60000);
  assert.strictEqual(v.live, true);
  assert.strictEqual(v.map.main.light, 'green');
  assert.strictEqual(v.map.main.age, 3);
  assert.strictEqual(v.line.chk.light, 'red');
  assert.strictEqual(v.accounts[0].next, 118);
});
t('a feed older than 5 minutes turns every light grey, no signal', () => {
  const v = LM.view(FEED, AT + 6 * 60000);
  assert.strictEqual(v.live, false);
  for (const grp of ['map', 'line', 'bots'])
    for (const [k, s] of Object.entries(v[grp])) assert.strictEqual(s.light, OFF.includes(k) && grp === 'map' ? 'off' : 'grey', grp + '.' + k);
  assert.strictEqual(v.accounts.length, 0);
  assert.deepStrictEqual(Object.keys(v.flow), []);
});
t('no feed at all (fetch failed) = no signal, nothing green', () => {
  const v = LM.view(null, AT);
  assert.strictEqual(v.live, false);
  assert.ok(!JSON.stringify(v).includes('green'));
});
t('no feed: every step, tile and bot still gets a grey light (no signal), not nothing', () => {
  const v = LM.view(null, AT);
  for (const k of ['accounts', 'stage_a', 'main', 'here', 'subs', 'money']) assert.strictEqual((v.map[k] || {}).light, 'grey', 'map.' + k);
  for (const k of ['find', 'map', 'src', 'make', 'chk', 'post', 'num', 'judge']) assert.strictEqual((v.line[k] || {}).light, 'grey', 'line.' + k);
  for (const k of ['Producer', 'Analyst', 'Rosie', 'Chief of staff']) assert.strictEqual((v.bots[k] || {}).light, 'grey', 'bot ' + k);
  assert.strictEqual(v.map.fit.light, 'off');
});
t('a feed with a broken time = no signal', () => {
  const v = LM.view(Object.assign({}, FEED, {at_utc: 'yesterday-ish'}), AT);
  assert.strictEqual(v.live, false);
  assert.strictEqual(v.map.main.light, 'grey');
});
t('an unknown colour is shown as grey, never green', () => {
  const v = LM.view(Object.assign({}, FEED, {map: {main: {light: 'purple'}}}), AT);
  assert.strictEqual(v.map.main.light, 'grey');
});
t('ages and countdowns read short', () => {
  assert.strictEqual(LM.ago(0.4), '1m');
  assert.strictEqual(LM.ago(125), '2h');
  assert.strictEqual(LM.ago(25337), '18d');
  assert.strictEqual(LM.cd(671), '11h11');
  assert.strictEqual(LM.cd(-3), 'now');
});
console.log(fails ? `FAILED (${fails})` : 'OK');
process.exit(fails ? 1 : 0);
