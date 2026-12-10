// workflow-v4b (Vincent: "So crowded and doesnt make sense"): the sections draw the mockup's compact rows, not the old Decide card.
// node tests/test_board_compact_1124.js
const fs = require('fs'), vm = require('vm'), path = require('path')
const html = fs.readFileSync(path.join(__dirname, '..', 'dashboard', 'assets', 'hole', 'board.html'), 'utf8')
const js = html.slice(html.indexOf('<script>') + 8, html.indexOf('</script>', html.indexOf('<script>')))
const el = () => ({ innerHTML: '', addEventListener() {}, classList: { toggle() {}, contains() { return false } }, setAttribute() {}, querySelectorAll() { return [] }, appendChild() {} })
const document = { getElementById: () => el(), addEventListener() {}, querySelectorAll() { return [] }, documentElement: { scrollHeight: 0 }, createElement: el, title: '' }
const win = { HF_BOARD_TEST: true, location: { search: '?part=decide' }, addEventListener() {}, parent: { postMessage() {} }, document,
  MutationObserver: function () { this.observe = () => {} }, localStorage: { getItem() { return null }, setItem() {} }, sessionStorage: { getItem() { return null }, setItem() {} } }
win.window = win
const ctx = vm.createContext({ ...win, URLSearchParams, setInterval() {}, setTimeout() {}, clearTimeout() {}, console, JSON, Math, Number, String, Array, Object, Date })
vm.runInContext(js, ctx)
let fails = 0
const check = (name, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  got=' + String(got).slice(0, 300))); if (!ok) fails++ }

const cap = { key: 'doctor:render_cap', kind: 'stuck', who: 'Doctor', age_h: 14, n: 5, title: 'Reels held at the render cap', flow: [{ name: 'Making', held: true }],
  options: [], pics: [], say: '1 Reels are at their paid-render limit', default: 'nothing more is spent (Park)', turn: 'you',
  reels: [{ ec: 'C2-PROD-20261027-EC14', label: 'C2 · 20261027-EC14', paid: 2, cap: 2, why: 'Elle: regenarate without caption',
            options: [{ label: 'Remake once more', does: 'one extra paid render', rec: false }, { label: 'Park', does: 'nothing more is spent', rec: true }] }] }
const loop = { key: 'doctor:goal_ceo_sources', kind: 'stuck', title: 'S2 Sources has not moved', problem: 'PB-1', flow: [], pics: [], turn: 'you', reels: [],
  say: 'the Strategist got one order', default: 'keep as is', options: [{ i: 0, label: 'Keep it', does: 'stays open', rec: true }, { i: 1, label: 'Hand it on', does: 'next owner', rec: false }] }
const ask = { key: 't1', kind: 'ask', who: 'Chief of Staff', title: 'Test: C2 Production (owner override)', flow: [], turn: 'you', thread: null,
  pics: [{ thumb: 'https://x/a.jpg', embed: 'https://www.instagram.com/reel/A/embed/', label: '@a' }], say: 'held until the dashboard work is done',
  options: [{ i: 0, label: 'Mark done', does: 'closes', rec: false }] }
const lane = (reels, making) => ({ handle: '@scarlett.rose.i', state: 'stage_a', next: null, making, reels,
  test: { id: 'camp_0017', cluster: 'C1', stage: 'usr_repair', start: '2026-11-01', window: 'day 15', why: '1 of 6 posted' } })
const zero = { Source: 0, 'First frame': 0, Render: 0, 'Captions + QA': 0, Review: 0, Scheduled: 0, Posted: 0 }
const battle = { stats: [], reserves: [], models: [{ name: 'Scarlett', rows: [
  lane([{ ec: 'C1-REPAIR-20261108-EC03', step: 'Review', state: 'blocked', mark: '' }], Object.assign({}, zero, { Review: 1 })),
  Object.assign(lane([], zero), { handle: '@scarlett.isz.rose', test: { id: 'camp_0011', cluster: 'C2', stage: 'stage_a', start: '2026-10-30', window: 'day 25', why: '' } })] }] }
const out = ctx.window.hfBoardToday({ person: 'Vincent', steps: [
  { key: 'money', title: 'Money decisions', why: '', pr: '1 Reel', red: true, dcards: [cap], open: 'funnel' },
  { key: 'tests', title: 'Test decisions', why: '', pr: '1 due', red: true, battle, dcards: [ask] },
  { key: 'rules', title: 'Rules & owners', why: '', pr: '1', red: true, dcards: [loop] }] })
check('no Doctor header or held-here chips in the sections', !/Doctor · stuck|held here/i.test(out), out)
check('the render cap reads plainly, singular', out.includes('1 Reel used all its paid renders') && !out.includes('1 Reels'), out)
check('each held Reel: its reason and its answers', out.includes('Elle: regenarate without caption') && out.includes('data-dcap="C2-PROD-20261027-EC14|Park"'), out)
check('own words only behind a button (hidden box)', !/<div class="own">/.test(out) && out.includes('data-dmore="t1"') && out.includes('<div class="own" hidden>'), out)
check('loop answers post to the problem', out.includes('data-dprob="PB-1|Keep it"') && out.includes('data-dprobsend="PB-1"'), out)
check('the ask keeps its pictures and answers', out.includes('data-play="https://www.instagram.com/reel/A/embed/"') && out.includes('data-dopt="t1|0"'), out)
check('no big orphan button: Funnel & money is a small link', !/class="go[^"]*" data-topen="funnel"/.test(out) && out.includes('data-topen="funnel"'), out)
check('Reels being made: one line that opens the test', out.includes('1 Reel in work') && out.includes('data-pop="test|camp_0017"'), out)
check('a test with no Reel in making has no making line', (out.match(/in work/g) || []).length === 1, out)
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exit(fails ? 1 : 0)
