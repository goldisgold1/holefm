// upbank-1125 Phase 6 (mockups upbank-v2-board-vincent / -elle, pos-journey-v1; Owner answers 2, 9 final, 10): the Board's NEW cards
// inside its existing sections, drawn from ONE extra read (/api/bank/v1). node tests/test_upbank_board_page_1125.js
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
const check = (name, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  got=' + String(got).slice(0, 600))); if (!ok) fails++ }
const words = (s) => s.replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/&#39;/g, "'").replace(/\s+/g, ' ')
const U = ctx.window.hfUpbank
check('U0 the Board exposes its new card renderers', U && typeof U.bankCard === 'function' && typeof U.squaresCard === 'function' && typeof U.journeyP === 'function', U && Object.keys(U))

const BANK = {
  ok: true, on: false,
  bank: [{ cluster: 'NC41', name: 'Car song', state: 'bank', have: 30, creators: 7, weeks: [5, 6, 7, 8], why: 'passes the gate', main: false, flow_low: false }],
  watch: [
    { cluster: 'C5', name: 'Direct everyday address', state: 'watch', have: 134, creators: 30, weeks: [10, 13, 26, 19], why: 'passes the gate', main: true, flow_low: false },
    { cluster: 'C2', name: 'Familiar stranger or neighbor', state: 'watch', have: 104, creators: 27, weeks: [25, 2, 13, 7], why: 'needs 4+ new sources a week (had 2 in week 45)', main: true, flow_low: true },
    { cluster: 'NC9', name: 'Bed goodnight POV', state: 'watch', have: 9, creators: 3, weeks: [0, 1, 4, 4], why: 'needs 9 more sources', main: false, flow_low: true },
    ...Array.from({ length: 10 }, (_, i) => ({ cluster: 'NC' + (20 + i), name: 'Pattern ' + i, state: 'watch', have: i, creators: 1, weeks: [0, 0, 0, i], why: 'needs more', main: false, flow_low: true }))],
  notices: [{ id: 'enter-NC41-2026-W48', kind: 'enter', cluster: 'NC41', title: 'Car song entered the bank', why: 'passed the bank gate', at: '2026-11-25T01:00:00Z', by: 'the bank rule', undone: false, can_undo: true },
    { id: 'merge-NC30-2026-W48', kind: 'merge', cluster: 'NC30', title: 'Pattern a was merged into Car song', at: '2026-11-25T01:00:00Z', undone: true, can_undo: false }],
  comebacks: [{ cluster: 'C1', name: 'Everyday help or service', comes_back: true }, { cluster: 'C3', name: 'Ordinary phrase', comes_back: false }],
  creators: { week: '2026-W48', added: 3, target: 20, spread: [{ name: 'Everyday / girl next door', n: 23 }, { name: 'not sure yet', n: 30 }], life: { new: 4, active: 42, quiet: 7, dropped: 1 }, watched: 53 },
  passed: { n: 2, items: [{ code: 'Dp1', cluster: 'C5', name: 'Direct everyday address', img: 'https://cdn/x.jpg' }, { code: 'Dp2', cluster: 'C2', name: 'Familiar stranger or neighbor', img: null }] },
  battlefield: { models: [{ id: 'M1', name: 'Scarlett', position: 'position version 1' }], rows: [
    { cluster: 'C5', name: 'Direct everyday address', cells: { M1: { state: 'main posting', tests: [{ test: 'camp_0016', result: 'main', account: 'ig_a' }] } } },
    { cluster: 'NC9', name: 'Bed goodnight POV', cells: { M1: { state: 'next first test', tests: [] } } },
    { cluster: 'NC13', name: 'Gym mirror check', cells: { M1: { state: 'first test running', tests: [{ test: 'camp_0021', result: null }] } } },
    { cluster: 'C1', name: 'Everyday help or service', cells: { M1: { state: 'failed here', tests: [{ test: 'camp_0010', result: 'fail' }] } } },
    { cluster: 'C3', name: 'Ordinary phrase', cells: { M1: { state: 'held here', tests: [] } } },
    { cluster: 'NC8', name: 'Yes no poll', cells: { M1: { state: 'not tried', tests: [] } } }] }
}

// P1 the bank card
const bk = U.bankCard(BANK)
const bw = words(bk)
check('P1 the bank rows: bank members and main-posting founding members', bw.includes('Car song') && bw.includes('Direct everyday address') && bw.includes('Familiar stranger or neighbor'), bw)
check('P1 a stock bar to 18 per row (line at 18)', (bk.match(/class="ub-stk"/g) || []).length === 3 && bk.includes('data-line="18"'), bk)
check('P1 a 4-week flow sparkline per row', (bk.match(/class="ub-spk"/g) || []).length === 3 && (bk.match(/<i class="ub-w/g) || []).length === 12, bk)
check('P1 creator dots', (bk.match(/class="ub-dots"/g) || []).length === 3, bk)
check('P1 drying = red row only where the flow is low', (bk.match(/class="ub-row dry"/g) || []).length === 1 && /ub-row dry[^>]*data-c="C2"/.test(bk), bk)
check('P1 before the rule is live, main posting rows say when they join', bw.includes('Mon Nov 30'), bw)
// P2 watch chips
const wc = U.watchCard(BANK)
check('P2 watch chips with a ring of 18 (ring = sources / 18)', /data-c="NC9"[^>]*style="--p:50"/.test(wc), wc)
check('P2 at most 8 cluster chips, then +N more', (wc.match(/class="ub-chip" data-pop=/g) || []).length === 8 && words(wc).includes('+3 more'), words(wc))
check('P2 came-back chip counts only clusters that come back', words(wc).includes('1 came back'), words(wc))
check('P2 no gold "ready for your OK" chip (Owner answer 2: automatic)', !/ready for your OK|your OK/i.test(wc + bk), wc)
// P3 done notices
const nc = U.noticesCard(BANK)
const nw = words(nc)
check('P3 a done notice: title, Undo, Review', nw.includes('Car song entered the bank') && nc.includes('data-bundo="enter-NC41-2026-W48"') && nc.includes('data-breview="enter-NC41-2026-W48"'), nc)
check('P3 an undone notice has no Undo, says undone', !nc.includes('data-bundo="merge-NC30-2026-W48"') && nw.includes('undone'), nc)
// P4 creators
const cr = U.creatorsCard(BANK.creators)
const cw = words(cr)
check('P4 ring 3/20', cw.includes('3/20') && /class="ub-ring[^"]*" style="--p:15"/.test(cr), cr)
check('P4 niche spread bar + life counts', (cr.match(/class="ub-seg/g) || []).length === 2 && cw.includes('42 active') && cw.includes('7 quiet') && cw.includes('1 dropped'), cw)
check('P4 + Add opens the add box (handles + niche) that posts to the Sourcing add', cr.includes('data-cadd') && cr.includes('data-cgo') && /<select[^>]*data-cniche/.test(cr), cr)
// P5 squares
const sq = U.squaresCard(BANK.battlefield)
const sw = words(sq)
check('P5 one column per model, one square per cluster', sw.includes('Scarlett') && (sq.match(/data-sq="/g) || []).length === 5, sq)
check('P5 symbols by state', sq.includes('>✓<') && sq.includes('>▶<') && sq.includes('>→<') && sq.includes('>✗<') && sq.includes('>‖<'), sq)
check('P5 groups: in the bank / testing · next / held for her', /IN THE BANK|In the bank/.test(sw) && /Testing/.test(sw) && /Held for her/.test(sw), sw)
check('P5 a square opens its tests (data-sq cluster|model)', sq.includes('data-sq="C1|M1"'), sq)
const pop = U.squarePop(BANK.battlefield, 'C1', 'M1')
check('P5 the square popup lists its tests as popup links', pop.includes('data-pop="test|camp_0010"') && words(pop).includes('failed here'), pop)
// P6 POS journey
const J = [{ id: 'M1', name: 'Scarlett', status: 'live', line: 'Attentive first-move everyday crush', nodes: [
  { key: 'built', name: 'Built', state: 'done', value: 'Done' }, { key: 'accounts', name: 'Accounts', state: 'warn', value: '2 of 7' },
  { key: 'stage_a', name: 'Stage A', state: 'done', value: 'passed' }, { key: 'main_posting', name: 'Main posting', state: 'active', value: '3 of 9' },
  { key: 'reel_persona', name: 'Reel persona', state: 'here', here: true, value: '0 of 2 reads', chips: [{ label: 'V1', state: 'testing' }] },
  { key: 'profile_persona', name: 'Profile persona', state: 'locked', value: 'not read', chips: [{ label: 'P1', state: 'measured' }] },
  { key: 'desire', name: 'Desire', state: 'locked' }, { key: 'pays', name: 'Pays', state: 'todo' }, { key: 'fit', name: 'Fit', state: 'todo' }] },
  { id: 'M2', name: 'Vivian', status: 'draft', next: 'Face & body', nodes: [{ key: 'built', name: 'Built', state: 'active', here: true, value: '1 of 6' }] }]
const jp = U.journeyP(J, 'Vincent')
check('P6 one road per model, HERE marked once each', (jp.match(/class="jn[^"]* here/g) || []).length === 2, jp)
check('P6 tap her name = her sheet in Bird\'s-eye', jp.includes('data-topen="birdseye"') && jp.includes('data-m="M1"'), jp)
check('P6 version chips on her persona nodes', jp.includes('>V1<') && jp.includes('>P1<'), jp)
check('P6 drop line under the road', words(jp).includes('Drop if'), words(jp))
const todayV = ctx.window.hfBoardToday({ person: 'Vincent', names: {}, steps: [{ key: 'pos', title: 'POS decisions', why: '', pr: '1', red: true, journey: J, items: [{ label: 'Scarlett · Pick her wardrobe', done: false, open: 'persona' }], dcards: [] }] })
check('P6 the old gate strip (pg rows) is gone from POS; items stay', !todayV.includes('class="pg"') && words(todayV).includes('Pick her wardrobe') && todayV.includes('class="jr'), todayV)
// P7 Elle: profile ticks
const PS = { ok: true, model: 'M1', accounts: [{ id: 'ig_a', handle: 'scarlett.isz.rose' }, { id: 'ig_b', handle: 'scarlett.rose.i' }],
  rows: [{ key: 'bio', label: 'Bio', text: 'nurse', cells: { ig_a: { state: 'done' }, ig_b: { state: 'todo' } } }, { key: 'highlights', label: 'Highlights', text: 'gym', cells: { ig_a: { state: 'changed' } } }], done: 1, total: 4 }
const pc = U.psetupCard(PS)
check('P7 a tick per item per account, writes through the profile-setup tick', (pc.match(/data-ps2="/g) || []).length === 4 && pc.includes('data-ps2="bio|ig_b|1"') && pc.includes('data-ps2="bio|ig_a|0"'), pc)
check('P7 changed text shows "!" (put up again)', /class="ub-tk changed"[^>]*>!</.test(pc), pc)
const pe = U.psetupCard({ ok: true, rows: [], accounts: [], empty: 'Nothing to set up yet: Vincent writes her profile first.' })
check('P7 no texts yet: says so', words(pe).includes('Nothing to set up yet'), pe)
// P8 Elle: passed Reels + suggest
const pp = U.passedCard(BANK.passed, { can_add: true, suggest: false })
const pw = words(pp)
check('P8 passed Reels wait to go in: pictures, Add all passed', pp.includes('data-addpassed') && pp.includes('https://cdn/x.jpg') && pw.includes('Add all passed'), pp)
check('P8 add creator: rule in force decides the word (switch off = Add)', pw.includes('Add a creator') && !pw.includes('Suggest a creator'), pw)
check('P8 suggest on = Suggest a creator · Vincent ticks', words(U.passedCard(BANK.passed, { can_add: true, suggest: true })).includes('Suggest a creator'), '')
check('P8 Elle\'s new cards carry no money or percent', !/\$|%/.test(words(pp) + words(pc)), pp + pc)
const und = U.addedNote({ rows: [{ code: 'Dp1', cluster: 'C5' }] })
check('P8 after Add all passed: Undo removes exactly what was added (bank remove)', und.includes('data-pundo2=') && und.includes('Dp1') && und.includes('C5'), und)
// P9 wiring into the sections
const tv = ctx.window.hfBoardToday({ person: 'Vincent', names: {}, steps: [{ key: 'production', title: 'Production', why: '', pr: '', red: false, prod: { rows: [] } },
  { key: 'tests', title: 'Tests', why: '', pr: '', red: false, battle: { models: [], stats: [], calls: [] } }], bank: BANK })
check('P9 Production carries notices, bank, watch, creators', tv.indexOf('ub-notice') > 0 && tv.includes('class="ub-card bank"') && tv.includes('class="ub-card watch"') && tv.includes('class="ub-card creators"'), tv)
check('P9 Battlefield carries the squares', tv.includes('class="ub-card squares"'), tv)
const te = ctx.window.hfBoardToday({ person: 'Elle', names: {}, steps: [{ key: 'accounts', title: 'Accounts', why: '', pr: '', red: false, psetup: PS }, { key: 'reelwatch', title: 'Reel supply watch', why: '', pr: '', red: false, supply: { ready: 0, ready_need: 2, clusters: [] } }], bank: { passed: BANK.passed, creators: { can_add: true, suggest: false } } })
check('P9 Elle: tick rows in Accounts, passed card in Reel supply watch', te.includes('data-ps2=') && te.includes('data-addpassed'), te)
check('P9 Elle never gets the bank or squares cards', !te.includes('ub-card bank') && !te.includes('ub-card squares') && !te.includes('ub-card creators'), te)
// P10 no codes in what people read
const all = words(bk + wc + nc + cr + sq + jp + pc + pp)
check('P10 no cluster / position / test code in the text', !/\b(NC|C)\d+\b|POS-\d+|camp_\d+/.test(all), all.match(/\b(NC|C)\d+\b|POS-\d+|camp_\d+/g))
// P11 44 px targets
check('P11 the new buttons are 44 px targets', /\.ub-card button[^{]*\{[^}]*min-height:44px/.test(html) || /\.ub-card button\{[^}]*min-height:44px/.test(html), '')
// P12 live render finding: archived catalog clusters with no plain name (name = its code) never show their code; they fold into the count
const bf2 = JSON.parse(JSON.stringify(BANK.battlefield)); bf2.rows.push({ cluster: 'C11', name: 'C11', cells: { M1: { state: 'held here', tests: [] } } })
const sq2 = U.squaresCard(bf2)
check('P12 an unnamed cluster folds into "+N more held"', !/>C11</.test(sq2) && words(sq2).includes('+1 more held'), words(sq2))
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exitCode = fails ? 1 : 0
