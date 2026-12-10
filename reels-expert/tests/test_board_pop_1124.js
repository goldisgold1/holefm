// popup-1124: the Board's own drawings carry the popup hooks (data-pop="object|id"), so a click opens that object's popup.
// Runs board.html's script in a stub window (no browser): node tests/test_board_pop_1124.js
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

const dec = ctx.window.hfBoardDecide({ yours: 1, cards: [{ key: 'doctor:render_cap', kind: 'stuck', who: 'Doctor', title: 'Reels held', flow: [], options: [], pics: [],
  reels: [{ ec: 'C5-PROD-20261029-EC01', label: 'C5 · 20261029-EC01', paid: 3, cap: 2, options: [] }], turn: 'you' }] })
check('a held Reel opens its Reel popup', dec.includes('data-pop="reel|C5-PROD-20261029-EC01"'), dec)

const sup = { ready: 0, ready_need: 2, clusters: [{ cluster: 'C2', kind: 'production', weeks: 2.1 }], live_new: 1, new_7d: 1, last_merge: null }
const td = ctx.window.hfBoardToday({ person: 'Vincent', steps: [{ key: 'sourcing', title: 'Reel sourcing', why: '', pr: '', supply: sup, red: true }] })
check('a supply cluster opens its Cluster popup', td.includes('data-pop="cluster|C2"'), td)

const te = ctx.window.hfBoardToday({ person: 'Elle', steps: [{ key: 'decide', title: 'Decide now', why: '', pr: '', red: true,
  cards: [{ key: 'setup:ig_19', title: 'IG19 setup: 3 steps left', sub: '', btn: 'Checklist', open: 'accounts', tone: '', pics: [], flow: [] }] }] })
check("Elle's setup card opens the Account popup", te.includes('data-pop="account|ig_19"'), te)
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exit(fails ? 1 : 0)
