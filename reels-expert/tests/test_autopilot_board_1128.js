// ap1128 Tasks 3.3 + 3.4 (builder L; owner-approved mockup /root/hudv2/ap1128/mock.py): the Board draws who runs each step, the
// You / Shadow / Autopilot line (Vincent only, one model at a time) and the "Autopilot today" fold first, closed, unnumbered.
// node tests/test_autopilot_board_1128.js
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
const check = (name, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  got=' + String(got).slice(0, 400))); if (!ok) fails++ }

const W = ctx.window
const cells = (who, stage) => ['Build her', 'Accounts', 'Warm up', 'Gets views', 'Profile visits', 'Bio taps', 'Wants her', 'First buy', 'Buys again', 'Makes money']
  .map((n, i) => Object.assign({ key: 'k' + i, name: n, state: i === 4 ? 'here' : 'todo' }, who[i] ? { who: who[i] } : {}, stage && stage[i] ? { stage: stage[i] } : {}))
const VW = ['You', 'Elle', 'Autopilot', 'Autopilot', 'Shadow', 'You', 'You']
const ST = [null, null, 'qualification', 'stage_a', 'look', 'profile']
const sw = { qualification: { mode: 'auto', n: 0, agree: 0 }, stage_a: { mode: 'auto', n: 0, agree: 0 }, look: { mode: 'shadow', n: 7, agree: 6 }, profile: { mode: 'manual', n: 0, agree: 0 } }
const vin = { person: 'Vincent', strip: [{ id: 'M1', name: 'Scarlett', status: 'live', cells: cells(VW, ST), note: 'crush', switch: sw },
                                         { id: 'M2', name: 'Vivian', status: 'draft', cells: cells(VW, ST), note: 'next: Face & body', switch: sw }],
  steps: [{ key: 'autopilot', title: 'Autopilot today', why: 'what it decided, what it spent, what it left for you', pr: '3 done · 1 for you', fold: true, red: false,
            ap: [{ mark: 'ok', title: 'Spent $4.20 and 120 credits', sub: "inside today's caps" }, { mark: 'me', title: 'Left for you: next look', sub: 'open since Nov 28' }] },
          { key: 'money', title: 'Money decisions', why: 'spend', pr: '5 Reels', red: true, dcards: [] }] }

let out = W.hfBoardToday(vin)
check('who word under each step', (out.match(/<em/g) || []).length === 14 && out.includes('<em class="a">Autopilot</em>') && out.includes('<em class="s">Shadow</em>'), out)
check('no word on First buy / Buys again / Makes money', !/First buy<em|Buys again<em|Makes money<em/.test(out), out)
check('a switchable step opens the switch (Vincent)', out.includes('data-apsw="M1|look"') && !out.includes('data-apsw="M1|k0"'), out)
check('header says what the words mean', out.includes('under each step: who runs it'), out)
check('no switch line until a step is clicked', !out.includes('class="apsw"'), out)
check('Autopilot today is the first step, folded', out.indexOf('data-step="autopilot"') > 0 && out.indexOf('data-step="autopilot"') < out.indexOf('data-step="money"') && /class="step fold" data-step="autopilot"/.test(out), out)
const nos = W.hfBoardToday({ person: 'Vincent', strip: [], steps: [{ key: 'autopilot', title: 'A', why: '', pr: '', red: false, fold: true, ap: [] }, { key: 'money', title: 'M', why: '', pr: '', red: true, dcards: [] }] })
  .match(/data-step="[a-z]+"><div class="sh"[^>]*><span class="no">[^<]*/g).map(x => x.slice(-1)).join(',')
check('Money decisions keeps number 1; the fold shows a tick', nos === '✓,1', nos)
check('fold rows: done tick and left-for-you mark', out.includes('<i class="ok">✓</i>') && out.includes('<i class="me">▲</i>') && out.includes('Left for you: next look'), out)

W.hfApSwitch('M1|look')
out = W.hfBoardToday(vin)
check('one line under that model only', (out.match(/class="apsw"/g) || []).length === 1 && out.indexOf('class="apsw"') < out.indexOf('Vivian'), out)
check('its name, three choices, current marked', out.includes('<b>Scarlett · Profile visits</b>') && /class="o on"[^>]*data-apmode="shadow"[^>]*>Shadow</.test(out) &&
  out.includes('data-apmode="manual"') && out.includes('data-apmode="auto"'), out)
check('agreement numbers', out.includes('Shadow agreed with you 6 of 7'), out)

const elle = { person: 'Elle', strip: [{ id: 'M1', name: 'Scarlett', status: 'live', cells: cells(['Vincent', 'You', 'Autopilot', 'Autopilot', 'Shadow', 'Vincent', 'Vincent']), note: 'your part' }], steps: [] }
out = W.hfBoardToday(elle)
check('Elle: words, no switch, no line', out.includes('<em class="a">Autopilot</em>') && !out.includes('data-apsw') && !out.includes('class="apsw"') && !out.includes('agreed'), out)

const empty = { person: 'Vincent', strip: [], steps: [{ key: 'autopilot', title: 'Autopilot today', why: 'w', pr: '0 done · 0 for you', fold: true, red: false, ap: [], empty: 'Nothing decided, spent or left for you today.' }] }
out = W.hfBoardToday(empty)
check('nothing to show: one line', out.includes('Nothing decided, spent or left for you today.') && !out.includes('class="apr"'), out)

console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exit(fails ? 1 : 0)
