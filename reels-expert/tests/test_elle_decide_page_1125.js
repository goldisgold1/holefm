// elle-1125 (mockup elle_decide_v1): Elle's decision cards in the same renderer as Vincent's dcards (drow).
// node tests/test_elle_decide_page_1125.js
const fs = require('fs'), vm = require('vm'), path = require('path')
const html = fs.readFileSync(path.join(__dirname, '..', 'dashboard', 'assets', 'hole', 'board.html'), 'utf8')
const js = html.slice(html.indexOf('<script>') + 8, html.indexOf('</script>', html.indexOf('<script>')))
const el = () => ({ innerHTML: '', addEventListener() {}, classList: { toggle() {}, contains() { return false } }, setAttribute() {}, querySelectorAll() { return [] }, appendChild() {} })
const document = { getElementById: () => el(), addEventListener() {}, querySelectorAll() { return [] }, querySelector() { return null }, documentElement: { scrollHeight: 0 }, createElement: el, title: '' }
const win = { HF_BOARD_TEST: true, location: { search: '?part=today' }, addEventListener() {}, parent: { postMessage() {} }, document,
  MutationObserver: function () { this.observe = () => {} }, localStorage: { getItem() { return null }, setItem() {} }, sessionStorage: { getItem() { return null }, setItem() {} } }
win.window = win
const ctx = vm.createContext({ ...win, URLSearchParams, setInterval() {}, setTimeout() {}, clearTimeout() {}, console, JSON, Math, Number, String, Array, Object, Date })
vm.runInContext(js, ctx)
let fails = 0
const check = (name, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  got=' + String(got).slice(0, 500))); if (!ok) fails++ }
const words = (s) => s.replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/&#39;/g, "'").replace(/\s+/g, ' ')

const phone = { key: 'wp_b2', kind: 'ask', who: 'Doctor · 3 alerts merged into 1', title: 'The Insights phone stopped reading',
  say: 'Newest read is 13 days old.', flow: [{ name: 'Posted', done: true }, { name: 'Read', held: true }, { name: 'Judged' }],
  options: [{ i: 0, label: "It's back on", does: 'the ask closes', rec: true }, { i: 1, label: 'Tomorrow', does: 'comes back tomorrow' }],
  default: 'the reads stay missing', pics: [], tag: 'Urgent · 13 days', tone: 'red', strip: true, words: true }
const pace = { key: 'elle:pace:M1', kind: 'stuck', who: 'Accounts', title: 'Start 2 accounts today', say: '32 to go by Dec 22 · on track',
  flow: [{ name: 'Start', held: true }, { name: 'Setup' }], options: [], default: 'the rest spreads', pics: [], tag: '28 days left', tone: 'gold',
  strip: true, open: 'accounts', open_label: 'Start accounts', detail: 'warm-up takes about 9 days (GUESS)', words: false }
const steps = [{ key: 'fix', title: 'Fix requests', why: '', pr: '1', red: true, dcards: [phone] },
  { key: 'accountsd', title: 'Account decisions', why: '', pr: '1', red: true, dcards: [pace] },
  { key: 'cleared', title: 'Cleared today', why: '', pr: '2 old asks', red: false, fold: true, items: [{ label: 'Sent back to Board: FB mix-in folder', done: true }] },
  { key: 'rounds', title: 'Rounds', why: '', pr: '', red: false }]
const out = ctx.window.hfBoardToday({ person: 'Elle', names: {}, steps })
const w = words(out)
check('E1 the tag and who line show', w.includes('Urgent · 13 days Doctor · 3 alerts merged into 1'), w)
check('E1 the held step strip shows, Read held', /<span class="d">Posted<\/span><span class="h">Read<\/span><span class="">Judged<\/span>/.test(out), out)
check('E1 a red card gets the red border', out.includes('class="dc dr t-red"'), out)
check('E2 answers go through the existing inbox answer (data-dopt key|index)', out.includes('data-dopt="wp_b2|0"') && out.includes('data-dopt="wp_b2|1"'), out)
check('E2 each answer says what it does', w.includes("It's back on the ask closes"), w)
check('E2 the recommended answer is marked', /class="db rec"[^>]*data-dopt="wp_b2\|0"/.test(out), out)
check('E3 a card with no write behind it: an Open link, no answers, no Your words', out.includes('data-topen="accounts"') && w.includes('Start accounts') && !out.includes('data-dmore="elle:pace:M1"') && !out.includes('data-dopt="elle:pace:M1'), out)
check('E3 the GUESS detail shows', w.includes('warm-up takes about 9 days (GUESS)'), w)
check('E4 If no answer line on every card', (w.match(/If no answer:/g) || []).length === 2, w)
check('E5 Cleared today starts folded', /class="step ok fold" data-step="cleared"/.test(out), out)
check('E5 other steps do not start folded', !/fold" data-step="(fix|accountsd|rounds)"/.test(out), out)
const v = ctx.window.hfBoardToday({ person: 'Vincent', names: {}, steps: [{ key: 'rules', title: 'Rules', why: '', pr: '1', red: true,
  dcards: [{ key: 'p1', kind: 'ask', title: 'A rule', say: 's', flow: [{ name: 'Review', held: true }], options: [{ i: 0, label: 'Yes', does: 'x', rec: true }], default: 'd', pics: [] }] }] })
check('E6 Vincent\'s compact rows are unchanged: no strip, no tag, Your words kept', !v.includes('class="dfl"') && !v.includes('class="dtag"') && v.includes('data-dmore="p1"'), v)
console.log(fails ? fails + ' FAILED' : 'ALL OK')
