// elle-1125b: the "N Reels need a remake" card on Vincent's Money decisions (drow: Reel rows + whole-card buttons).
// node tests/test_remake_page_1125.js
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
const card = { key: 'money:remake', kind: 'stuck', who: 'Posting check', title: '3 Reels need a remake', say: '2 were made without their source video: the Producer must send it with every render.',
  flow: [{ name: 'Making', held: true }], options: [], default: 'they stay held; nothing is spent', pics: [], rtitle: true,
  reels: [{ label: 'Reel 34', why: 'her spoken words match the source 22% (needs 90%)', path: { tab: 'production', rv: 'X-RV1', ec: 'X' } },
    { label: 'A first-test Reel', why: 'made without the source video · not in Review, no button reaches it', path: null }],
  bulk: [{ action: 'fix', label: 'Remake the 1 in Review', does: 'one paid render each', rec: false }, { action: 'reject', label: 'Drop the 1 in Review', does: 'never posts', rec: false }] }
const out = ctx.window.hfBoardToday({ person: 'Vincent', names: {}, steps: [{ key: 'money', title: 'Money decisions', why: '', pr: '', red: true, dcards: [card] }] })
const w = words(out)
check('M1 the card title, not the render-limit text', w.includes('3 Reels need a remake') && !w.includes('paid renders'), w)
check('M1 the root-cause line shows', w.includes('2 were made without their source video'), w)
check('M2 each Reel with its reason', w.includes('Reel 34') && w.includes('22% (needs 90%)') && w.includes('A first-test Reel'), w)
check('M3 a Reel in Review carries its Review path', out.includes('data-rp="production|X-RV1|X"'), out)
check('M3 a Reel not in Review carries none', (out.match(/data-rp=/g) || []).length === 1, out)
check('M4 whole-card buttons post the Review action', out.includes('data-dbulk="fix"') && out.includes('data-dbulk="reject"'), out)
check('M4 no render-cap buttons on it', !out.includes('data-dcap'), out)
check('M5 If no answer line', w.includes('If no answer: they stay held; nothing is spent'), w)
const cap = ctx.window.hfBoardToday({ person: 'Vincent', names: {}, steps: [{ key: 'money', title: 'Money', why: '', pr: '', red: true, dcards: [{ key: 'doctor:render_cap', reels: [{ ec: 'E1', label: 'Reel 1', paid: 2, cap: 2, options: [{ label: 'Park', does: 'x', rec: true }] }], default: 'Park' }] }] })
check('M6 the render-cap card is unchanged', words(cap).includes('1 Reel used all its paid renders') && cap.includes('data-dcap="E1|Park"'), cap)
console.log(fails ? fails + ' FAILED' : 'ALL OK')
