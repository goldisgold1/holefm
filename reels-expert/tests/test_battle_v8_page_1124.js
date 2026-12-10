// battle-v8 (mockup battlefield_v8): each test is a step bar on a wider timeline; calls use the real test-decide write.
// node tests/test_battle_v8_page_1124.js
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

const steps = (a) => a.map(([name, state]) => ({ name, state }))
const battle = { stats: [], reserves: [{ cluster: 'NC9', have: 1, need: 14 }],
  calls: [{ test_id: 'camp_0017', model: 'Scarlett', account: '@scarlett.rose.i', question: 'Everyday help or service · repair test: ran 12 days past its end with 1 of 6 Reels posted. Stop it, or let it finish?',
    numbers: [{ label: 'Reach', have: '3,509', target: '3,000', ok: true }], posted: { n: 1, of: 6 },
    answers: [{ outcome: 'fail', label: 'Stop it', does: 'ends the test · say why', needs_reason: true }], if_nothing: 'it keeps going; Pass opens once 6 of 6 are posted' }],
  drafts: [{ model: 'M2', name: 'Vivian', build: { done: 1, of: 6, next: 'Face & body' } }],
  models: [{ model: 'M1', name: 'Scarlett', rows: [
    { handle: '@scarlett.rose.i', state: 'stage_a', next: { cluster: 'NC9' }, making: {}, reels: [{ ec: 'C1-REPAIR-20261108-EC03', step: 'Review', state: 'blocked' }],
      test: { id: 'camp_0017', cluster: 'C1', stage: 'usr_repair', start: '2026-11-01', window: 'day 15', why: '' },
      steps: steps([['Sources', 'done'], ['Make · 4 in work · 1 stuck', 'now'], ['Post 1 of 6', 'late'], ['Read', 'todo'], ['Verdict', 'todo']]) },
    { handle: '@scarlett_2_rosie', state: 'qualifying', next: null, test: null, making: null, reels: [] }] }] }
const out = ctx.window.hfBoardToday({ person: 'Vincent', names: { C1: 'Everyday help or service', NC9: 'Bed goodnight POV' },
  steps: [{ key: 'tests', title: 'Test decisions', why: '', pr: '1 due', red: true, battle, dcards: [] }] })
const text = out.replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/\s+/g, ' ')
check('each test is a step bar with its steps', (out.match(/class="sg (done|now|late|todo)"/g) || []).length >= 5 && out.includes('class="sg now"') && out.includes('class="sg late"'), out)
check('the step it is on is marked', /class="sg now"[^>]*>▲ Make · 4 in work · 1 stuck/.test(out), out)
check('the call answers go to the test-decide write', out.includes('data-tcall="camp_0017|fail"') && out.includes('data-tsend="camp_0017|fail"'), out)
check('a reason box for Stop, hidden until asked', /<div class="tf" hidden/.test(out), out)
check('what happens if you do nothing', text.includes('it keeps going; Pass opens once 6 of 6 are posted'), text)
check('next test: a dashed bar with its sources', out.includes('t8 next') && text.includes('Next: Bed goodnight POV') && text.includes('Sources 1 of 14'), text)
check('an account in setup gets its setup steps', text.includes('Account setup') && text.includes('Next: warm-up test'), text)
check('a draft model gets a lane with its build steps', text.includes('Vivian') && text.includes('Build her') && text.includes('▲ Face & body'), text)
check('no codes in the words', !/\b(camp_\d+|N?C\d+|EC\d+)\b/.test(text), text.match(/\b(camp_\d+|N?C\d+|EC\d+)\b/g))
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exit(fails ? 1 : 0)
