// upbank-1125e (Vincent Nov 25: "the new one doesn't match the mockup"): Bird's-eye LOOKS like the approved mockups — birdseye-v8
// (machine with pictures), model-sheet-v7 (persona card + picture flowchart, fail branches down to DROP), birdseye-v10 (market map from
// market_poscards.json) + v9's "New this week". Key structure only; the old sheet test (test_birdseye_sheet_page_1125.js) keeps the
// behaviour. node tests/test_birdseye_match_1125.js
const fs = require('fs'), vm = require('vm'), path = require('path')
const html = fs.readFileSync(path.join(__dirname, '..', 'dashboard', 'assets', 'hole', 'birdseye.html'), 'utf8')
const i0 = html.indexOf('<script id="hf-sheet">')
const js = i0 < 0 ? '' : html.slice(html.indexOf('>', i0) + 1, html.indexOf('</script>', i0))
const c0 = html.indexOf('<style id="hf-sheet-css">')
const css = c0 < 0 ? '' : html.slice(c0, html.indexOf('</style>', c0))
const el = () => ({ innerHTML: '', hidden: false, addEventListener() {}, classList: { toggle() {}, contains() { return false } }, setAttribute() {}, querySelectorAll() { return [] }, querySelector() { return null }, appendChild() {} })
const document = { getElementById: () => el(), addEventListener() {}, querySelectorAll() { return [] }, querySelector() { return null }, documentElement: { scrollHeight: 0 }, createElement: el }
const win = { HF_SHEET_TEST: true, location: { search: '', hash: '' }, addEventListener() {}, parent: { postMessage() {} }, document, innerWidth: 1280 }
win.window = win
const ctx = vm.createContext({ ...win, URLSearchParams, setInterval() {}, setTimeout() {}, clearTimeout() {}, console, JSON, Math, Number, String, Array, Object, Date, encodeURIComponent })
let fails = 0
const check = (name, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  got=' + String(got).slice(0, 500))); if (!ok) fails++ }
const words = (s) => s.replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/&#39;/g, "'").replace(/\s+/g, ' ')
try { vm.runInContext(js, ctx) } catch (e) { console.log('script error', e.message) }
const S = ctx.window.hfSheet
check('X0 the sheet module is there', S && typeof S.render === 'function', S && Object.keys(S))
if (!S) { console.log(fails + ' FAILED'); process.exit(1) }

const NAMES = { built: 'Built', accounts: 'Accounts', stage_a: 'Stage A', main_posting: 'Main posting', reel_persona: 'Reel persona', profile_persona: 'Profile persona', desire: 'Desire', pays: 'Pays', fit: 'Fit' }
const road = (here) => Object.keys(NAMES).map((k, i) => ({ key: k, name: NAMES[k], state: k === here ? 'here' : i < 4 ? 'done' : 'todo', here: k === here,
  value: { accounts: '2 of 7 set up · 2 of 7 qualified', stage_a: 'passed', main_posting: '3 of 9 mature', reel_persona: '0 of 2 reads', desire: '0%', pays: '1 of 14 bought · $14/fan · 1 whale', built: here === 'built' ? '1 of 6' : 'Done' }[k] || '' }))
const PICS = { thumbs: { C5: '/frames/a/c5_0.jpg', C2: '/frames/b/c2_0.jpg', NC9: '/frames/c/nc9_0.jpg', C1: '/frames/d/c1_0.jpg', NC14: '/frames/e/nc14_0.jpg', NC22: '/frames/f/nc22_0.jpg' },
  creators: { faces: ['/profile/m.ai_vu/avatar.jpg', '/profile/x/shot_0.jpg'] }, faces: { '@m.ai_vu': '/profile/m.ai_vu/avatar.jpg' },
  scraped: { week: 332, thumbs: ['/frames/s/1_0.jpg', '/frames/s/2_0.jpg'] },
  new_week: { n: 8, items: [{ cluster: 'NC22', name: 'Outfit rating request', img: '/frames/f/nc22_0.jpg', at: 'Nov 23' }, { cluster: 'NC23', name: 'Dinner table interaction', img: null, at: 'Nov 24' }], more: 6, span: 'Nov 18-Nov 24' },
  lines: { M1: 'Attentive first-move everyday crush' },
  market: { cols: [{ key: 'everyday|soft · slim', persona: 'Everyday', look: 'soft · slim' }, { key: 'hobby_host|soft · athletic', persona: 'Hobby host', look: 'soft · athletic' }],
    rows: [{ desire: 'tease', name: 'Playful double-meaning tease', not_counted: 21, cells: { 'everyday|soft · slim': { supply: 1, demand: 75800, face: '/frames/m.ai_vu/x_10.jpg', ours: ['Scarlett'], verdict: 'unproven' },
      'hobby_host|soft · athletic': { supply: 1, demand: 83700, face: null, ours: [], verdict: 'unproven' } } },
      { desire: 'single', name: 'Singled out personal invitation', not_counted: 16, cells: { 'everyday|soft · slim': { supply: 1, demand: 24150, face: null, ours: ['Scarlett'], verdict: 'unproven' } } }],
    other: [{ name: 'Uninhibited sexual candour', n: 1 }, { name: 'Adored and praised: girlfriend warmth', n: 1 }], counted: 4, cards: 43, waiting: 39, counting: false,
    gate_why: 'gold check 2026-11 under the agreement bar: new cards do not count',
    ours: [{ id: 'M1', name: 'Scarlett', placed: true, persona: 'Everyday / girl next door', look: 'soft · slim' }, { id: 'M2', name: 'Vivian', placed: false, why: 'no codebook picks saved yet (persona, face, build)' }] } }
const IDX = { ok: true, pics: PICS, models: [{ id: 'M1', name: 'Scarlett', status: 'live', road: road('reel_persona') }, { id: 'M2', name: 'Vivian', status: 'draft', road: road('built') }] }
const SHEET = { ok: true, model: { id: 'M1', name: 'Scarlett', status: 'live' }, road: road('reel_persona'),
  reel_half: { face_refs: [{ kind: 'identity', img: '/api/models/v1/pic?model=M1&kind=identity' }, { kind: 'face close', img: '/api/models/v1/pic?model=M1&kind=face_close' }, { kind: 'sheet', img: '/api/models/v1/pic?model=M1&kind=sheet' }],
    wardrobe: [], hair: [], cues: [] },
  clusters: { stage_a_now: [{ key: 'NC9', name: 'Bed goodnight POV', state: 'next Stage A', posters: [] }],
    main_posting: [{ key: 'C5', name: 'Direct everyday address', state: 'main posting', weeks: 4.6, low: false, posters: [{ img: 'https://p/1.jpg' }] },
      { key: 'C2', name: 'Familiar stranger or neighbor', state: 'main posting', weeks: 2.1, low: false, posters: [] }],
    tried: [{ key: 'C1', name: 'Everyday help or service', state: 'held', posters: [] }, { key: 'C6', name: 'a cluster', state: 'held', posters: [] }] },
  slots: [{ handle: 'scarlett.rose.i', profile_id: 'ig_b', free: 2, over: 0, slots: [{ kind: 'Stage A', key: 'C1', name: 'Everyday help or service' }, { kind: 'free' }, { kind: 'free' }] },
    { handle: 'scarlett.isz.rose', profile_id: 'ig_a', free: 1, over: 0, slots: [{ kind: 'main posting', key: 'C5', name: 'Direct everyday address' }, { kind: 'Stage A', key: 'C2', name: 'Familiar stranger or neighbor' }, { kind: 'free' }] },
    { handle: 'scarlett_new', profile_id: 'ig_c', free: 0, over: 0, slots: [] }],
  profile_half: { accounts: [{ handle: 'scarlett.rose.i', snapshot: { bio: 'Hi cutie', link: 'https://x', grid: [1, 2, 3, 4, 5, 6, 7].map(i => ({ img: '/api/model-sheet/v1/img?p=g' + i + '.jpg' })), highlights: [] } }] },
  versions: { first: [], reel: [], profile: [] }, gauges: {}, drop: { drop: false },
  guard: { protected: false, note: 'NET 1,080 vs 1,667 on the path to date; money fit: collecting' },
  money: { month: 'Nov', net: 1080, path_to_date: 1667, month_target: 2000, next_month: 'Dec', next_target: 7000 },
  pace: { today_left: 2, behind: false },
  pickers: { outfit: [{ key: 'LK-a', name: 'Gray 84 jersey', img: '/x.jpg' }], hair: [], us_cue: [{ key: 'LK-c', name: 'American flag', img: null }, { key: 'LK-d', name: 'DoorDash bag', img: null }] },
  model_after: { reel: { candidates: [{ handle: '@m.ai_vu' }, { handle: '@vickyyrossii_' }] } },
  diagnosis: { columns: ['V1'], verdict: { verdict: 'wait', why: 'not enough proof: Familiar stranger or neighbor, Direct everyday address under 9 look-held Reels read 72 h+' }, cell_need: '9 USR-held Reels read 72 h+',
    rows: [{ key: 'C2', name: 'Familiar stranger or neighbor', cells: [{ n: 2, excluded: 14, pvr: 0.0, enough: false, need: 9 }] }, { key: 'C5', name: 'Direct everyday address', cells: [{ n: 0, excluded: 5, pvr: null, enough: false, need: 9 }] }] },
  persona_test: null }
const BANK = { ok: true, on: false, bank: [], notices: [],
  watch: [{ cluster: 'C5', name: 'Direct everyday address', have: 136, creators: 30, weeks: [10, 13, 26, 19], main: true, flow_low: false },
    { cluster: 'C2', name: 'Familiar stranger or neighbor', have: 104, creators: 27, weeks: [25, 2, 13, 7], main: true, flow_low: true },
    { cluster: 'NC9', name: 'Bed goodnight POV', have: 4, creators: 1, weeks: [1, 0, 1, 2], main: false, flow_low: true },
    { cluster: 'NC14', name: 'Man tends her foot she approves', have: 1, creators: 1, weeks: [0, 0, 1, 0], main: false, flow_low: true }],
  battlefield: { rows: [{ cluster: 'NC14', name: 'Man tends her foot she approves', have: 1, cells: { M1: { state: 'not tried', open: true } } }, { cluster: 'NC9', name: 'Bed goodnight POV', have: 4, cells: { M1: { state: 'next first test', open: true } } }, { cluster: 'C5', name: 'Direct everyday address', have: 110, cells: { M1: { state: 'main posting', open: false } } }] },
  creators: { added: 0, target: 20, watched: 53 },
  health: { rows: [{ key: 'intake', state: 'grey', value: 0, why: '0 of 20 creators added this week' }, { key: 'scrape', state: 'yellow', value: 87, why: '46 of 53 watched creators scraped in 72 h' },
    { key: 'labels', state: 'red', value: 444, why: '444 Reels wait for labels; Gemini credits out' }, { key: 'reader_a', state: 'grey', value: null, why: 'no weekly batch built yet (the first build is Sunday 22:00 ICT)' }] } }

const out = S.render(IDX, { M1: SHEET }, 'Vincent', BANK)
const w = words(out)
const has = (re) => re.test(out)
check('X1 page header: Bird\'s-eye · one sourcing machine feeds every model', has(/class="bx-pagehd"><h1>Bird&#39;s-eye<\/h1><span>one sourcing machine feeds every model/), out.slice(0, 200))
check('X2 machine: creator avatars in "You add creators"', /data-k="creators"[^]*?<img[^>]*src="\/profile\/m\.ai_vu\/avatar\.jpg"[^]*?data-k="scrape"/.test(out), out.slice(0, 1200))
check('X2 machine: Reel thumbs + "new this week" count in "Reels scraped"', /data-k="scrape"[^]*?src="\/frames\/s\/1_0\.jpg"[^]*?332 <small>new this week/.test(out), '')
check('X2 machine: labels STOPPED with the waiting count when red', /class="sh-mst red" data-k="labels"[^]*?STOPPED[^]*?444 <small>waiting/.test(out), '')
check('X2 machine: watch list rings (one per pattern) + best sources', (out.match(/<svg class="bx-ring"/g) || []).length === 2 && w.includes('2 patterns') && w.includes('best 4 of 18 sources'), w.slice(0, 600))
check('X2 machine: New this week strip with pictures + more', /class="bx-newwk"[^]*?src="\/frames\/f\/nc22_0\.jpg"[^]*?Outfit rating request/.test(out) && w.includes('+6 more'), '')
check('X2 machine: cluster bank rows with Reel thumbs, flow low red', /data-k="bank"[^]*?class="bx-bk"><img[^>]*src="\/frames\/a\/c5_0\.jpg"/.test(out) && /data-k="bank"[^]*?class="bx-bad">7\/wk/.test(out), '')
check('X2 machine: feed chips + next model + red Machine bottleneck line', (out.match(/class="bx-fd/g) || []).length === 3 && /class="bx-mbneck"><b>Machine bottleneck:<\/b>/.test(out), '')
check('X3 market map box: built from the poscards read, gate banner', /data-k="market"[^]*?Positioning bank · market map/.test(out) && w.includes('Map counts 4 of 43 cards') && w.includes('39 wait for the accuracy check'), w)
check('X3 market map: desires x persona.look cells', (out.match(/<tr><th>[A-Z]/g) || []).length === 2 && w.includes('Everyday soft · slim') && w.includes('Hobby host soft · athletic') && w.includes('Playful double-meaning tease'), w)
check('X3 market map: faces + Scarlett placed in her cells', /class="bx-ours"><div class="bx-cf"><img[^>]*src="\/frames\/m\.ai_vu\/x_10\.jpg"/.test(out) && (w.match(/Scarlett · unproven/g) || []).length === 2, w)
check('X3 market map: open cells + empty cells + not counted as grey counts', (out.match(/class="bx-open"/g) || []).length === 1 && (out.match(/class="bx-none"/g) || []).length === 1 && /class="bx-nc"><b>21<\/b> cards/.test(out) && /class="bx-nc"><b>16<\/b> cards/.test(out), '')
check('X3 market map: Vivian not placed (why) + other desires waiting', w.includes('Vivian: not placed yet') && w.includes('no codebook picks saved yet') && w.includes('+2 cards wait in other desires'), w)
check('X4 the flowchart: grid of nodes with ids + one wire layer', /class="bx-flow" data-flow="M1"><svg class="bx-wires"/.test(out) &&
  ['lg', 'n1', 'n2', 'n3', 'n4', 'st', 'sl', 'g1', 'dx', 'pk', 'v2', 'v3', 'd1', 'g2', 'p2', 'p3', 'g3', 'q2', 'q3', 'd2', 'g4', 'end'].every(id => out.includes('data-id="' + id + '"')), '')
check('X4 9 road nodes keep the road (sh-node) and its order', (out.match(/class="sh-node/g) || []).length === 9, '')
check('X5 picture nodes: Built shows her 3 photos', /data-id="n1"[^]*?kind=identity[^]*?kind=face_close[^]*?kind=sheet[^]*?data-id="n2"/.test(out), '')
check('X5 Accounts: dots + pace', /data-id="n2"[^]*?class="bx-dots"><i class="bx-q"><\/i><i class="bx-q"><\/i><i><\/i>/.test(out) && w.includes('start 2 today · on track'), w)
check('X5 Stage A: next bank cluster with its picture toward 18 + Stage A tried strip with pictures', /data-id="n3"[^]*?class="bx-nextb"><img[^>]*nc9_0\.jpg/.test(out) && /data-id="st"[^]*?Stage A tried[^]*?c1_0\.jpg/.test(out) && w.includes('+1 more held'), w)
check('X5 Stage A tried: the bank Reel types to plan, with pictures', /data-id="st"[^]*?class="bx-bankopt"[^]*?nc14_0\.jpg/.test(out), '')
check('X5 Main posting: per type Reel thumb + weeks bar + flow spark + add creators', /data-id="n4"[^]*?class="sh-ty"><img[^>]*c5_0\.jpg[^]*?4\.6 wk[^]*?<svg/.test(out) && /data-id="n4"[^]*?class="sh-ty dry"><img[^>]*c2_0\.jpg[^]*?needs creators/.test(out) && w.includes('+ Add creators · 0 of 20 this week'), '')
check('X5 Slots: tiles with Reel thumbs, free tiles plan Stage A, an account without slots shows empty tiles', /data-id="sl"[^]*?class="sh-slot bx-main"[^]*?c5_0\.jpg/.test(out) && (out.match(/data-planh=/g) || []).length === 3 && (out.match(/class="bx-tnone"/g) || []).length === 3, '')
check('X6 YOU ARE HERE: gold node with look tiles, running-now thumbs, persona test V1 / V2', /class="sh-node bx-node bx-here bx-gate[^"]*" data-id="g1"[^]*?YOU ARE HERE[^]*?class="bx-look4"[^]*?Running now[^]*?c5_0\.jpg[^]*?Persona test[^]*?<b>V1<\/b>[^]*?<b>V2<\/b>/.test(out), '')
check('X6 V1 numbers come from her reads (2 US-cue held of 21 posted; ap1129BEL words)', w.includes('V1 · posted 21 · US-cue held 2'), w)
check('X6 Start V2 only on HERE; the picker box is open next to it with pictures', (out.match(/data-startv=/g) || []).length === 1 && /data-id="pk"[^]*?Start look try 2 · one change[^]*?src="\/x\.jpg"/.test(out) && !/class="sh-start[^"]*" hidden/.test(out), '')
check('X6 US cue picks without a picture get an icon', /data-id="pk"[^]*?class="bx-ic"><svg/.test(out), '')
check('X7 fail branches go DOWN to red DROP boxes with the money guard', /data-id="v2"[^]*?Look try 2/.test(out) && /data-id="d1"[^]*?Drop[^]*?New model[^]*?Protected: making money on path/.test(out) && /data-id="d2"[^]*?New model/.test(out) && /data-id="p3"[^]*?never a drop/.test(out), '')
check('X7 the wires: pass / fail / check again edges listed', /var EDGES = \[/.test(js) && js.includes("['g1', 'v2'") && js.includes("['p3', 'g2'") && js.includes("['q3', 'd2'"), '')
check('X8 persona card: 3 photos, her position line, persona chip, 6 look slots, model-after avatars', /class="bx-pc"><div class="bx-who">(<img[^>]*>){3}/.test(out) && w.includes('Attentive first-move everyday crush') && w.includes('Everyday · girl next door') &&
  (out.match(/class="bx-slot"/g) || []).length === 6 && /class="bx-cand"><img[^>]*src="\/profile\/m\.ai_vu\/avatar\.jpg"/.test(out), w.slice(0, 900))
check('X8 profile persona node shows her real grid (6 of her snapshot)', /data-id="g2"[^]*?class="bx-grid3">(<img[^>]*>){6}<\/div>/.test(out), '')
check('X9 draft Vivian: 8 road steps, Build gold, bank types offered with thumbs', /class="sh-line draft"><div class="bx-vroad">/.test(out) && (out.match(/class="bx-vs/g) || []).length === 8 && /class="bx-vs bx-here"/.test(out) && /class="bx-of"><img/.test(out), '')
check('X10 no codes, Stage A kept, never "first test"', !/\b(NC|C)\d+\b|LK-|camp_|POS-\d/.test(w) && w.includes('Stage A') && !/first test/i.test(w), (w.match(/\b(NC|C)\d+\b|LK-|camp_|POS-\d|first test/gi) || []))
check('X11 Elle: nothing', S.render(IDX, { M1: SHEET }, 'Elle', BANK) === '', '')
const nop = S.render(Object.assign({}, IDX, { pics: { error: 'RuntimeError' } }), { M1: SHEET }, 'Vincent', BANK)
check('X12 pictures not readable: the page still draws (placeholders), no "undefined"', nop.includes('data-id="g1"') && !/undefined|NaN/.test(words(nop)), (words(nop).match(/.{40}(undefined|NaN).{40}/) || [])[0])
const sa = S.render(Object.assign({}, IDX, { models: [{ id: 'M1', name: 'Scarlett', status: 'live', road: road('stage_a') }] }), { M1: Object.assign({}, SHEET, { road: road('stage_a') }) }, 'Vincent', BANK)
check('X13 launch only on HERE: HERE = Stage A plans from its node; no Start V2, no picker', /data-id="n3"[^]*?data-plannode=/.test(sa) && !sa.includes('data-startv') && !sa.includes('data-id="pk"'), '')
check('X13 not HERE: the Stage A node has no plan button', !/data-id="n3"[^]*?data-plannode=[^]*?data-id="n4"/.test(out), '')
const a760 = css.indexOf('@media (max-width:760px){'), m760 = a760 < 0 ? '' : css.slice(a760, (css.indexOf('@media', a760 + 5) + 1 || css.length + 1) - 1)
check('X14 phone: the flow becomes one column, branches indented; the machine stacks', m760.includes('#sheets .bx-flow{display:block}') && m760.includes('#sheets .bx-flow > .bx-br') &&/@media \(max-width:560px\)\{#sheets \.bx-mrow\{grid-template-columns:1fr/.test(css), '')
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exitCode = fails ? 1 : 0
