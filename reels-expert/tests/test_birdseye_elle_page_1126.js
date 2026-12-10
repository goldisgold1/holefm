// elle-1126 + onlyyou-1126 (mockups birdseye-elle-v2, birdseye-v11). node tests/test_birdseye_elle_page_1126.js [birdseye.html]
//  E1 Elle's map renders non-empty: Today in order, Blocking now + phone fix, the machine (no market map), her road with counts, supply, drafts
//  E2 no money, no positioning, no market map, no chat, no codes on her page
//  E3 every button = the Board's own endpoint + body (and the Board posts to each of them)
//  E4 "Tell Vincent: supply low" only when a cluster is under 2 weeks; a line, not a button (no Elle -> Vincent path exists)
//  E5 Elle never gets Only-you; Vincent's render for Elle stays ''
//  E6 Vincent's Only-you strip draws the owner tasks + the Labels mirrors; nothing when the state is clear
const fs = require('fs'), vm = require('vm'), path = require('path')
const file = process.argv[2] || path.join(__dirname, '..', 'dashboard', 'assets', 'hole', 'birdseye.html')
const html = fs.readFileSync(file, 'utf8')
const boardFile = path.join(path.dirname(file), 'board.html')
const board = fs.existsSync(boardFile) ? fs.readFileSync(boardFile, 'utf8') : ''
const i0 = html.indexOf('<script id="hf-sheet">')
const js = i0 < 0 ? '' : html.slice(html.indexOf('>', i0) + 1, html.indexOf('</script>', i0))
const el = () => ({ innerHTML: '', hidden: false, addEventListener() {}, classList: { toggle() {}, contains() { return false } }, setAttribute() {}, querySelectorAll() { return [] }, querySelector() { return null }, appendChild() {} })
const document = { getElementById: () => el(), addEventListener() {}, querySelectorAll() { return [] }, querySelector() { return null }, documentElement: { scrollHeight: 0 }, createElement: el }
const win = { HF_SHEET_TEST: true, location: { search: '', hash: '' }, addEventListener() {}, parent: { postMessage() {} }, document, localStorage: { getItem() { return null }, setItem() {} } }
win.window = win
const ctx = vm.createContext({ ...win, URLSearchParams, setInterval() {}, setTimeout() {}, clearTimeout() {}, console, JSON, Math, Number, String, Array, Object, Date, encodeURIComponent })
let fails = 0
const check = (name, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  got=' + String(got).slice(0, 500))); if (!ok) fails++ }
const words = (s) => s.replace(/<style[\s\S]*?<\/style>/g, ' ').replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/&#39;/g, "'").replace(/&middot;/g, '·').replace(/\s+/g, ' ')
try { vm.runInContext(js, ctx) } catch (e) { console.log('script error', e.message) }
const S = ctx.window.hfSheet
check('E0 the sheet module draws Elle\'s map (renderElle, elleReq)', S && typeof S.renderElle === 'function' && typeof S.elleReq === 'function', S && Object.keys(S))
if (!S || typeof S.renderElle !== 'function') { console.log(fails + ' FAILED'); process.exit(1) }

const FIX = { key: 'wp_fix1', title: 'The Insights phone stopped reading', say: 'Newest read is 14 days old.', steps: ['Phone on', 'Same Wi-Fi as the PC', 'Settings > Developer options > Wireless debugging ON'],
  who: 'Still offline? Send Rosie the screenshots.', options: [{ i: 0, label: "It's back on", rec: true }, { i: 1, label: 'Tomorrow' }], problem: null }
const MAP = {
  today: [{ key: 'fix', no: '1', title: 'Fix requests', pr: '1', red: true, now: true }, { key: 'review', no: '2', title: 'Review', pr: '35 waiting', red: true, now: false }, { key: 'alerts', no: '!', title: 'Alerts', pr: '1', red: true, now: false }],
  blocking: { line: 'Insights phone offline · Review 35 waiting', fix: FIX },
  machine: { steps: [{ key: 'creators', name: 'You add creators', state: 'grey', value: 0, why: '0 of 20 creators added this week' }, { key: 'scrape', name: 'Reels scraped', state: 'yellow', value: 96, why: '46 of 48 scraped in 72 h' },
    { key: 'labels', name: 'Labels', state: 'yellow', value: 10, why: '10 Reels wait for labels; failing: video download blocked by Instagram 9' }, { key: 'reader_a', name: 'Weekly batch', state: 'grey', value: null, why: 'first build Sunday' },
    { key: 'watch', name: 'Watch list', state: 'grey', value: null, why: '' }, { key: 'bank', name: 'Cluster bank', state: 'grey', value: 0, why: '' }],
  creators: { faces: ['/a.jpg'], can_add: true, suggest: false }, scraped: { thumbs: ['/s.jpg'], week: 412 }, new_week: { items: [{ name: 'Public approach', img: '/n.jpg' }], more: 4, span: 'Nov 20-24' },
  watch: [{ name: 'Public approach', have: 6 }], bank: [{ name: 'Familiar stranger or neighbor', img: '/c2.jpg', weeks: 1.9, low: true }, { name: 'Direct everyday address', img: '/c5.jpg', weeks: 4.5, low: false }],
  bottleneck: 'labels behind: video download blocked by Instagram', passed: 40 },
  road: [
    { key: 'accounts', name: 'Accounts', count: '2 of 7', unit: 'qualified', state: 'warn', sub: '32 to go by Dec 22', rows: [{ handle: '@scarlett.rose.i', word: 'Stage A', state: 'ok' }, { handle: '@scarlett_2_rosie', word: 'setup · 3 steps left', state: 'bad' }],
      cards: [{ key: 'accounts', title: 'Make new accounts', btn: '+ Make account', open: 'accounts' }] },
    { key: 'warmup', name: 'Warm-up', count: '1', unit: 'warming', state: 'bad', phone_off: true, cards: [{ key: 'wp_set1', title: 'Set up account: scalett_2_rosie', say: '', options: [{ i: 0, label: 'Mark done' }, { i: 1, label: 'Move to tomorrow' }], problem: null },
      { key: 'doctor:x', title: 'A loop card', options: [{ i: 0, label: 'Keep it' }], problem: 'PB-1' }] },
    { key: 'slots', name: 'Slots', count: '6', unit: 'free', state: 'ok', accounts: [{ handle: '@scarlett.rose.i', free: 2, tiles: [{ kind: 'Stage A', name: 'Everyday help or service', img: '/c1.jpg' }, { kind: 'free' }, { kind: 'free' }] }] },
    { key: 'making', name: 'Making', count: '', unit: '', state: 'grey' },
    { key: 'review', name: 'Review', count: '35', unit: 'waiting', state: 'bad', passed: 40, cards: [{ title: '19 Reels wait for you', n: 19, open: 'review', btn: 'Review', pics: ['https://x/1.jpg'] }] },
    { key: 'posting', name: 'Posting', count: '1', unit: 'red', state: 'bad', routes: [{ content: 'CTA selfie Story', route: 'phone', state: '0 of 4 posted today', color: 'red' }], fb: [{ fb: 'FB1', label: 'Facebook 1 · Scarlett Rose', tick: null }, { fb: 'FB2', label: 'Facebook 2 · Scarlett Rose', tick: { by: 'Elle', at: '09:10' } }] },
    { key: 'profile', name: 'Profile', count: '1 of 2', unit: 'up', state: 'warn', model: 'M1', accounts: [{ id: 'ig_19', handle: 'scarlett_2_rosie' }], rows: [{ key: 'bio', label: 'Bio', cells: { ig_19: { state: 'done' } } }, { key: 'grid', label: 'Grid', cells: {} }], empty: '' }],
  supply: { bars: [{ label: 'Stories (14 days)', value: '14 short', pct: 0 }], low: [{ name: 'Familiar stranger or neighbor', weeks: 1.9 }], cards: [{ title: 'Stories and carousel sources are short', say: '14 short', open: 'sourcing', label: 'Open Sourcing' }] },
  drafts: [{ name: 'Vivian', step: 'Build · Vincent' }]
}
const CHAIN = { role: 'coo', person: 'Elle', stations: [{ key: 'making', label: 'Making', n: 4, unit: 'of 14', sub: 'made this week', state: 'red' }] }
const out = S.renderElle(MAP, CHAIN)
const w = words(out)
check('E1 non-empty, her title', out.length > 2000 && w.includes("Bird's-eye") && w.includes('ELLE'), out.length)
const tw = w.slice(w.indexOf('Today, in order'))
check('E1 Today, in order: chips in order, first = now', /Today, in order/.test(w) && tw.indexOf('Fix requests') >= 0 && tw.indexOf('Fix requests') < tw.indexOf('Review') && /class="tstep now"[^>]*>[\s\S]{0,80}Fix requests/.test(out), tw.slice(0, 300))
check('E1 Blocking now + the phone fix steps + who to message', w.includes('Blocking now') && w.includes('Wireless debugging ON') && w.includes('Send Rosie the screenshots'), w)
const order = ['Accounts', 'Warm-up', 'Slots', 'Making', 'Review', 'Posting', 'Profile'].map((k) => out.indexOf('data-road="' + k.toLowerCase().replace('-', '') + '"'))
check('E1 her road in order with each step drawn', order.every((x, i) => x > 0 && (i === 0 || x > order[i - 1])), order)
check('E1 counts on the road: 2 of 7, 1 warming, 6 free, Making 4 of 14 from the chain, 35 waiting, profile 1 of 2',
  w.includes('2 of 7') && /1 warming/.test(w) && /6 free/.test(w) && /4 of 14/.test(w) && /35 waiting/.test(w) && /1 of 2/.test(w), w)
check('E1 picture-first: slot tile, machine and review pictures', out.includes('src="/c1.jpg"') && out.includes('src="/s.jpg"') && out.includes('src="https://x/1.jpg"'), '')
check('E1 the sourcing machine without the market map', w.includes('Sourcing machine') && !/market|Positioning bank/i.test(w) && !out.includes('data-k="market"'), '')
check('E1 drafts: Vivian one line', w.includes('Vivian') && w.includes('your part starts when her build is done'), '')

check('E2 no money words on her page', !/\$\s?\d|\bNET\b|profit|\bprice|\bcost|revenue|\bpath\b/i.test(w), w.match(/\$\s?\d|\bNET\b|profit|\bprice|\bcost|revenue|\bpath\b/i))
check('E2 no positioning / persona / market / chat', !/position|persona|market|\bchat\b/i.test(w), w.match(/position|persona|market|\bchat\b/i))
check('E2 no codes on screen', !/\b(NC|CC|C)\d+\b|camp_\d+|wp_[0-9a-f]+|\bFB\d\b|ig_\d+|R-[A-Z]{2,}/.test(w), w.match(/\b(NC|CC|C)\d+\b|camp_\d+|wp_[0-9a-f]+|\bFB\d\b|ig_\d+|R-[A-Z]{2,}/g))
check('E2 Stage A allowed', w.includes('Stage A'))

const J = (k, a, x) => JSON.stringify(S.elleReq(k, a, x))
check('E3 a Decide answer = /api/inbox/answer {key, option}', J('opt', ['wp_set1', '1']) === JSON.stringify({ url: '/api/inbox/answer', body: { key: 'wp_set1', option: 1 } }), J('opt', ['wp_set1', '1']))
check('E3 a loop card = /api/decide/v1 op problem', J('prob', ['PB-1', 'Keep it']) === JSON.stringify({ url: '/api/decide/v1', body: { op: 'problem', problem_id: 'PB-1', text: 'Keep it' } }))
check('E3 + Add a creator = /api/sourcing/v1/handles {action add, handles}', J('addc', [], { text: '@x' }) === JSON.stringify({ url: '/api/sourcing/v1/handles', body: { action: 'add', handles: '@x' } }))
check('E3 Add all passed = /api/bank/v1/add-passed {}', J('passed', []) === JSON.stringify({ url: '/api/bank/v1/add-passed', body: {} }))
check('E3 Facebook tick = /api/today/v1 {fb, on}', J('fb', ['FB1', '1']) === JSON.stringify({ url: '/api/today/v1', body: { fb: 'FB1', on: true } }) && JSON.parse(J('fb', ['FB2', '0'])).body.on === false)
check('E3 profile tick = /api/profile-setup/v1 {model, key, account, on}', J('ps', ['M1', 'grid', 'ig_19', '1']) === JSON.stringify({ url: '/api/profile-setup/v1', body: { model: 'M1', key: 'grid', account: 'ig_19', on: true } }))
if (board) check('E3 the Board itself posts to every one of them', ["'/api/inbox/answer'", "'/api/decide/v1'", "'/api/sourcing/v1/handles'", "'/api/bank/v1/add-passed'", "'/api/today/v1'", "'/api/profile-setup/v1'"].every((u) => board.includes(u)), 'board.html')
const cqs = (out.match(/data-eq="([^"]*)"/g) || []).map((s) => s.slice(9, -1).replace(/&amp;/g, '&').split('|'))
check('E3 every drawn write button maps to one of those writes', cqs.length >= 8 && cqs.every((p) => S.elleReq(p[0], p.slice(1), { text: 'x' })), cqs.filter((p) => !S.elleReq(p[0], p.slice(1), { text: 'x' })))
check('E3 the drawn buttons: Decide, phone fix, loop, passed, FB ticks, profile ticks',
  out.includes('data-eq="opt|wp_set1|0"') && out.includes('data-eq="opt|wp_fix1|0"') && out.includes('data-eq="prob|PB-1|Keep it"') && out.includes('data-eq="passed"') &&
  out.includes('data-eq="fb|FB1|1"') && out.includes('data-eq="fb|FB2|0"') && out.includes('data-eq="ps|M1|grid|ig_19|1"') && out.includes('data-eq="ps|M1|bio|ig_19|0"'), '')
const opens = (out.match(/data-copen="([^"]*)"/g) || []).map((s) => s.slice('data-copen="'.length, -1))
check('E3 the open buttons use the Board\'s own Open map (accounts, review, sourcing)', opens.length >= 3 && opens.every((k) => ['accounts', 'review', 'sourcing', 'publishing', 'bonus'].indexOf(k) >= 0), opens)

const noOpt = JSON.parse(JSON.stringify(MAP)); noOpt.blocking.fix.options = []; noOpt.blocking.fix.open = 'publishing'; noOpt.blocking.fix.open_label = 'Open phone'
const fo = S.renderElle(noOpt, CHAIN)
check('E3 a fix card with no answers shows the Board Open button (publishing)', /data-copen="publishing"[^>]*>Open phone</.test(fo), fo.match(/e-fixcard[\s\S]{0,600}/))
check('E4 supply low -> the low row shows, but no Tell-Vincent line (Vincent sees supply in his own workflow)', w.includes('Familiar stranger or neighbor') && !w.includes('Tell Vincent'), '')
const noLow = JSON.parse(JSON.stringify(MAP)); noLow.supply.low = []; noLow.machine.bank.forEach((b) => { b.low = false; b.weeks = 2.1 })
check('E4 no cluster under 2 weeks -> no Tell-Vincent line', !words(S.renderElle(noLow, CHAIN)).includes('Tell Vincent'), '')

check('E5 Elle never gets Only-you', !out.includes('class="oy"') && !/ONLY YOU/.test(w), '')
check('E5 Vincent\'s render for Elle stays empty', S.render({ ok: true, models: [] }, {}, 'Elle', null) === '')

const items = [
  { id: 'owner:apify', kind: 'owner', where: 'you', also: [], tag: 'Only you', tone: 'red', src: { title: 'Add the Apify token on the server', sub: 'creator search by Apify is off' } },
  { id: 'owner:rules', kind: 'owner', where: 'you', also: [], tag: 'Only you', tone: 'red', src: { title: '17 rule changes wait for Monday', sub: 'they bind Mon 06:00 · read them before then' } },
  { id: 'labels', kind: 'labels', where: 'machine:labels', also: ['you'], tag: 'Only you', tone: 'gold', src: { state: 'yellow', value: 10, why: '10 Reels wait; failing: video download blocked by Instagram 9' } },
  { id: 'gold', kind: 'gold', where: 'machine:labels', also: ['you'], tag: 'Only you', tone: 'gold', src: { n: 4, rows: [] } }]
const count = { you: 2, 'machine:labels': 2 }
const BK = { ok: true, on: false, bank: [], watch: [], notices: [], creators: { watched: 53, added: 0, target: 20 }, health: { rows: [{ key: 'labels', state: 'yellow', value: 10, why: 'x' }] } }
const vo = S.render({ ok: true, models: [], calls: { items, count, total: 4 } }, {}, 'Vincent', BK)
const oy = vo.slice(vo.indexOf('<div class="oy">'), vo.indexOf('sh-machine'))
check('E6 Only-you draws the owner tasks, one line each', words(oy).includes('Add the Apify token on the server') && words(oy).includes('17 rule changes wait for Monday'), words(oy))
check('E6 Labels behind + creators to label mirrored in the strip (also still on Labels)', oy.includes('data-call="labels"') && oy.includes('data-call="gold"') && words(oy).includes('video download blocked by Instagram') &&
  (vo.match(/data-call="labels"/g) || []).length === 2, words(oy))
check('E6 strip badge counts only its own lines (2)', /<div class="oh">[\s\S]*?class="dqb[^"]*"[^>]*>2</.test(oy), oy.slice(0, 300))
const clear = S.render({ ok: true, models: [], calls: { items: [], count: {}, total: 0 } }, {}, 'Vincent', BK)
check('E6 state clear -> no strip', !clear.includes('class="oy"'))
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exit(fails ? 1 : 0)
