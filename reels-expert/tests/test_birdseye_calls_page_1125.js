// calls-1125 (Vincent Nov 25 "yeah", mockup birdseye-v12 on-node boxes + badges): every open decision ALSO on its own step of the
// Bird's-eye map, with the same buttons as the Board. node tests/test_birdseye_calls_page_1125.js [birdseye.html]
//  P1 each call is drawn on its node (data-call inside that node), badge number = the count the server gave
//  P2 the drying call is mirrored on the creators step with the same button, counted once; the slot tile of a test call is marked
//  P3 the Only-you strip holds Rules & owners + any call whose step is not drawn; nothing is lost
//  P4 every button hits the Board's own endpoint with the Board's own body (callReq)
//  P5 Elle: nothing; no calls = no boxes, no badges, no strip; no codes on screen; his word Stage A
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
const words = (s) => s.replace(/<style[\s\S]*?<\/style>/g, ' ').replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/&#39;/g, "'").replace(/\s+/g, ' ')
try { vm.runInContext(js, ctx) } catch (e) { console.log('script error', e.message) }
const S = ctx.window.hfSheet
check('P0 the sheet module answers calls (callReq, dqP)', S && typeof S.callReq === 'function' && typeof S.dqP === 'function', S && Object.keys(S))
if (!S || typeof S.callReq !== 'function') { console.log(fails + ' FAILED'); process.exit(1) }

const road = (here) => ['built', 'accounts', 'stage_a', 'main_posting', 'reel_persona', 'profile_persona', 'desire', 'pays', 'fit'].map((k) => ({ key: k, name: k.replace('_', ' '), state: 'todo', here: k === here, value: '' }))
const SHEET = { ok: true, model: { id: 'M1', name: 'Scarlett', status: 'live' }, road: road('reel_persona'), reel_half: { face_refs: [], wardrobe: [], hair: [], cues: [] },
  clusters: { stage_a_now: [], main_posting: [{ key: 'C2', name: 'Neighbor run-in', weeks: 1.2, low: true, posters: [] }], tried: [] },
  slots: [{ handle: 'scarlett.rose.i', free: 0, over: 0, slots: [{ kind: 'Stage A', key: 'C1', name: 'Helping a stranger', test: 'T-sa' }, { kind: 'main posting', key: 'C2', name: 'Neighbor run-in', test: 'T-m' }, { kind: 'free' }] }],
  profile_half: { accounts: [] }, versions: { first: [], reel: [], profile: [] }, gauges: {}, guard: {}, drop: {}, pickers: { outfit: [], hair: [], us_cue: [] }, model_after: {} }
const items = [
  { id: 'card:doctor:render_cap', kind: 'dcard', where: 'M1:main_posting', also: [], tag: 'Money', tone: 'red', src: { key: 'doctor:render_cap', title: 'Render limit', reels: [{ ec: 'C2-PROD-1', label: 'Neighbor run-in Reel 1', paid: 3, cap: 3, options: [{ label: 'Remake once more' }, { label: 'Skip this source' }, { label: 'Park', rec: true }] }] } },
  { id: 'test:T-sa', kind: 'test', where: 'M1:stage_a', also: [], tag: 'Overdue test', tone: 'red', slot_test: 'T-sa', src: { test_id: 'T-sa', account: '@scarlett.rose.i', question: 'Helping a stranger · Stage A: ran 13 days past its end with 2 of 6 Reels posted. Stop it, or let it finish?',
    answers: [{ outcome: 'fail', label: 'Stop it', needs_reason: true }], if_nothing: 'it keeps going' } },
  { id: 'dry:C2', kind: 'creators', where: 'M1:main_posting', also: ['machine:creators'], tag: 'Supply drying', tone: 'red', src: { cluster: 'C2', name: 'Neighbor run-in', weeks: 1.2, why: '2 new sources a week (needs 4+)' } },
  { id: 'pos:Scarlett · Pick her wardrobe + hairstyle', kind: 'pos', where: 'M1:persona', also: [], tag: 'To do', tone: 'gold', src: { text: 'Pick her wardrobe + hairstyle', open: 'persona' } },
  { id: 'pos:Scarlett · Write her profile (0 of 7) · Elle puts it up', kind: 'pos', where: 'M1:profile_persona', also: [], tag: 'To do', tone: 'gold', src: { text: 'Write her profile (0 of 7) · Elle puts it up', open: 'persona' } },
  { id: 'pos:Vivian · Open the studio: Face & body', kind: 'pos', where: 'M2:built', also: [], tag: 'Next', tone: 'gold', src: { text: 'Open the studio: Face & body', open: 'positioning' } },
  { id: 'card:inbox:r1', kind: 'dcard', where: 'you', also: [], tag: 'Only you', tone: 'gold', src: { key: 'inbox:r1', title: 'Rule change: 2 Reels a day', options: [{ i: 0, label: 'Yes', rec: true }, { i: 1, label: 'No' }] } },
  { id: 'card:doctor:goal_ceo_sources', kind: 'dcard', where: 'you', also: [], tag: 'Only you', tone: 'red', src: { key: 'doctor:goal_ceo_sources', title: 'Sources has not moved since the order', problem: 'PB-1', options: [{ i: 0, label: 'Keep it', rec: true }, { i: 1, label: 'Hand it on' }] } },
  { id: 'bank:a1', kind: 'bank', where: 'machine:bank', also: [], tag: 'Bank move', tone: 'gold', src: { id: 'a1', title: 'Neighbor run-in entered the bank', can_undo: true, by: 'the bank rule', at: '2026-11-25T01:00:00Z' } },
  { id: 'labels', kind: 'labels', where: 'machine:labels', also: [], tag: 'Only you', tone: 'gold', src: { key: 'labels', state: 'yellow', value: 68, why: '68 Reels of the last 7 days wait for labels; failing: video download blocked by Instagram 9' } },
  { id: 'gold', kind: 'gold', where: 'machine:labels', also: [], tag: 'Only you', tone: 'gold', src: { n: 2, rows: [{ handle: '@a', gold: 'everyday', read: 'travel_beach' }, { handle: '@b', gold: 'glamour', read: 'everyday' }] } },
  { id: 'test:T-x', kind: 'test', where: 'M9:stage_a', also: [], tag: 'Test ready', tone: 'gold', src: { test_id: 'T-x', question: 'Lost one: ready', answers: [{ outcome: 'pass', label: 'Pass it' }] } },
]
const count = {}; items.forEach((i) => { count[i.where] = (count[i.where] || 0) + 1 })
const IDX = { ok: true, models: [{ id: 'M1', name: 'Scarlett', status: 'live', road: road('reel_persona') }, { id: 'M2', name: 'Vivian', status: 'draft', road: road('built') }], calls: { items, count, total: items.length } }
const BK = { ok: true, on: false, bank: [], watch: [], notices: [], creators: { watched: 53, added: 0, target: 20 }, health: { rows: [{ key: 'labels', state: 'yellow', value: 68, why: 'x' }] } }
const out = S.render(IDX, { M1: SHEET }, 'Vincent', BK)
const w = words(out)

// cut the html into node chunks: a node's chunk runs from its opening tag to the next node's opening tag
function chunk(re) { const m = re.exec(out); if (!m) return ''; const rest = out.slice(m.index + 1); const nx = rest.search(/<div class="(sh-node|sh-mst|bx-vs|bx-node|bx-strip|bx-panel|bx-mm)[ "]/); return out.slice(m.index, nx < 0 ? out.length : m.index + 1 + nx) }
const node = (k) => chunk(new RegExp('<div class="sh-node[^"]*"[^>]*data-k="' + k + '"'))
const mst = (k) => chunk(new RegExp('<div class="sh-mst[^"]*" data-k="' + k + '"'))
const badge = (h) => { const m = /<span class="dqb[^"]*"[^>]*>(\d+)<\/span>/.exec(h); return m ? +m[1] : 0 }
const has = (h, id) => h.includes('data-call="' + id.replace(/&/g, '&amp;') + '"')

check('P1 money + drying on Main posting, badge 2', has(node('main_posting'), 'card:doctor:render_cap') && has(node('main_posting'), 'dry:C2') && badge(node('main_posting')) === 2, node('main_posting').slice(0, 400))
check('P1 overdue test on Stage A, badge 1', has(node('stage_a'), 'test:T-sa') && badge(node('stage_a')) === 1, node('stage_a').slice(0, 300))
check('P1 write her profile on Profile persona, badge 1', has(node('profile_persona'), 'pos:Scarlett · Write her profile (0 of 7) · Elle puts it up') && badge(node('profile_persona')) === 1, node('profile_persona').slice(0, 300))
const pc = chunk(/<div class="bx-pc">/)
check('P1 wardrobe + hair on her persona card, badge 1', has(pc, 'pos:Scarlett · Pick her wardrobe + hairstyle') && badge(pc) === 1, pc.slice(0, 300))
const viv = out.slice(out.indexOf('sh-line draft'))
check('P1 Vivian: on her Built step, badge 1', has(viv, 'pos:Vivian · Open the studio: Face & body') && /data-call="pos:Vivian[^"]*"[\s\S]*?class="dqb g"[^>]*>1</.test(viv), viv.slice(0, 400))
check('P1 bank move on Cluster bank (Undo / Review)', has(mst('bank'), 'bank:a1') && mst('bank').includes('data-cq="undo|a1"') && mst('bank').includes('data-cq="review|a1"') && badge(mst('bank')) === 1, mst('bank').slice(0, 300))
check('P1 Labels: labels behind (cause in words) + creators to label, badge 2', has(mst('labels'), 'labels') && has(mst('labels'), 'gold') && badge(mst('labels')) === 2 &&
  words(mst('labels')).includes('video download blocked by Instagram') && words(mst('labels')).includes('2 creators to label'), words(mst('labels')))
check('P2 drying mirrored on the creators step, same button, no badge there', has(mst('creators'), 'dry:C2') && mst('creators').includes('dq r dqm') && badge(mst('creators')) === 0 &&
  words(mst('creators')).includes('same call as Main posting') && (out.match(/data-call="dry:C2"/g) || []).length === 2, words(mst('creators')))
check('P2 the slot tile of the test call is marked (once), the other tile not', (out.match(/class="dqt"/g) || []).length === 1, (out.match(/class="dqt"/g) || []).length)
const oy = chunk(/<div class="oy">/)
check('P3 Only-you strip: rules + Doctor/loop card + the call whose step is not drawn', has(oy, 'card:inbox:r1') && has(oy, 'card:doctor:goal_ceo_sources') && has(oy, 'test:T-x') && !has(oy, 'dry:C2'), words(oy))
const drawn = items.every((i) => out.includes('data-call="' + i.id.replace(/&/g, '&amp;') + '"'))
check('P3 nothing is lost: every call is drawn somewhere', drawn, items.filter((i) => !out.includes('data-call="' + i.id.replace(/&/g, '&amp;') + '"')).map((i) => i.id))
check('P3 the strip comes first, under the page title', out.indexOf('class="oy"') > out.indexOf('bx-pagehd') && out.indexOf('class="oy"') < out.indexOf('sh-machine'), out.indexOf('class="oy"'))

// P4 the same endpoints + bodies as the Board
const R = (k, a, x) => JSON.stringify(S.callReq(k, a, x))
check('P4 an Inbox option = the Board\'s /api/inbox/answer {key, option}', R('opt', ['inbox:r1', '0']) === JSON.stringify({ url: '/api/inbox/answer', body: { key: 'inbox:r1', option: 0 } }), R('opt', ['inbox:r1', '0']))
check('P4 a loop card = /api/decide/v1 op problem', R('prob', ['PB-1', 'Keep it']) === JSON.stringify({ url: '/api/decide/v1', body: { op: 'problem', problem_id: 'PB-1', text: 'Keep it' } }), R('prob', ['PB-1', 'Keep it']))
check('P4 own words = /api/decide/v1 op discuss; on a loop card "Change the plan: "', R('send', ['inbox:r1'], { text: 'hi' }) === JSON.stringify({ url: '/api/decide/v1', body: { key: 'inbox:r1', op: 'discuss', text: 'hi' } }) &&
  S.callReq('probsend', ['PB-1'], { text: 'x' }).body.text === 'Change the plan: x', R('send', ['inbox:r1'], { text: 'hi' }))
check('P4 render limit = /api/decide/v1 op cap {ec, choice}', R('cap', ['C2-PROD-1', 'Park']) === JSON.stringify({ url: '/api/decide/v1', body: { op: 'cap', ec: 'C2-PROD-1', choice: 'Park' } }), R('cap', ['C2-PROD-1', 'Park']))
check('P4 approve = /api/decide/v1 op approve', R('approve', ['k']) === JSON.stringify({ url: '/api/decide/v1', body: { key: 'k', op: 'approve' } }))
check('P4 a test call = the battlefield\'s /api/day/v1/warroom/decide {test_id, outcome, reason}', R('test', ['T-sa', 'fail'], { reason: 'Not getting views' }) === JSON.stringify({ url: '/api/day/v1/warroom/decide', body: { test_id: 'T-sa', outcome: 'fail', reason: 'Not getting views' } }) &&
  R('test', ['T-pr', 'pass']) === JSON.stringify({ url: '/api/day/v1/warroom/decide', body: { test_id: 'T-pr', outcome: 'pass' } }), R('test', ['T-sa', 'fail'], { reason: 'Not getting views' }))
check('P4 bank Undo / Review = /api/bank/v1/undo, /api/bank/v1/action', R('undo', ['a1']) === JSON.stringify({ url: '/api/bank/v1/undo', body: { id: 'a1' } }) && S.callReq('review', ['a1']).url === '/api/bank/v1/action?id=a1' && S.callReq('review', ['a1']).method === 'GET')
check('P4 + Add creators = /api/sourcing/v1/handles {action add}', R('addc', [], { text: '@x' }) === JSON.stringify({ url: '/api/sourcing/v1/handles', body: { action: 'add', handles: '@x' } }))
check('P4 the remake card = the Board\'s Review Fix / Reject write', JSON.stringify(S.callReq('bulk', ['fix', 'production', 'rv1', 'ec1']).body) === JSON.stringify({ tab: 'production', action: 'fix', rv_id: 'rv1', ec_id: 'ec1', note: 'Vincent (Money decisions): remake it; the posting check held it' }))
if (board) check('P4 every endpoint used here is one the Board itself posts to', ['/api/inbox/answer', '/api/decide/v1', '/api/day/v1/warroom/decide', '/api/bank/v1/undo', '/api/bank/v1/action', '/api/sourcing/v1/handles', '/api/coo/v1/review'].every((u) => board.includes("'" + u)), 'board.html')
check('P4 the drawn buttons carry those writes', out.includes('data-cq="opt|inbox:r1|0"') && out.includes('data-cq="prob|PB-1|Keep it"') && out.includes('data-cq="cap|C2-PROD-1|Park"') && out.includes('data-ctform="fail"') && out.includes('data-copen="persona"'), '')

// P5
check('P5 Elle: nothing at all', S.render(IDX, { M1: SHEET }, 'Elle', BK) === '')
const none = S.render(Object.assign({}, IDX, { calls: undefined }), { M1: SHEET }, 'Vincent', BK)
check('P5 no calls: no boxes, no badges, no strip', !/class="dq[ "]|class="dqb|class="oy"|class="dqt"/.test(none), none.match(/class="dq[^"]*"/))
check('P5 no codes on screen (cluster codes, test ids, ec ids)', !/\b(NC|CC|C)\d+\b|T-sa|C2-PROD/.test(w), (w.match(/\b(NC|CC|C)\d+\b|T-sa|C2-PROD/g) || []))
check('P5 his word Stage A on the test call', words(node('stage_a')).includes('Stage A'), words(node('stage_a')))
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exit(fails ? 1 : 0)
