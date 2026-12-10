// upbank-1125 Phase 6 (Owner answers 3, 4, 5, 7, 9 final; mockup model-sheet-v6 + model-life-flow-v2): each LIVE model's sheet at the
// TOP of Bird's-eye, stacked; drafts one road line; Elle no sheet. node tests/test_birdseye_sheet_page_1125.js
const fs = require('fs'), vm = require('vm'), path = require('path')
const html = fs.readFileSync(path.join(__dirname, '..', 'dashboard', 'assets', 'hole', 'birdseye.html'), 'utf8')
const i0 = html.indexOf('<script id="hf-sheet">')
const js = i0 < 0 ? '' : html.slice(html.indexOf('>', i0) + 1, html.indexOf('</script>', i0))
const el = () => ({ innerHTML: '', hidden: false, addEventListener() {}, classList: { toggle() {}, contains() { return false } }, setAttribute() {}, querySelectorAll() { return [] }, querySelector() { return null }, appendChild() {} })
const document = { getElementById: () => el(), addEventListener() {}, querySelectorAll() { return [] }, querySelector() { return null }, documentElement: { scrollHeight: 0 }, createElement: el }
const win = { HF_SHEET_TEST: true, location: { search: '', hash: '' }, addEventListener() {}, parent: { postMessage() {} }, document,
  localStorage: { getItem() { return null }, setItem() {} } }
win.window = win
const ctx = vm.createContext({ ...win, URLSearchParams, setInterval() {}, setTimeout() {}, clearTimeout() {}, console, JSON, Math, Number, String, Array, Object, Date, encodeURIComponent })
let fails = 0
const check = (name, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  got=' + String(got).slice(0, 600))); if (!ok) fails++ }
const words = (s) => s.replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/&#39;/g, "'").replace(/\s+/g, ' ')
try { vm.runInContext(js, ctx) } catch (e) { console.log('script error', e.message) }
const S = ctx.window.hfSheet
check('S0 Bird\'s-eye carries the sheet module', S && typeof S.render === 'function', S && Object.keys(S))
if (!S) { console.log(fails + ' FAILED'); process.exit(1) }

const road = (here) => ['built', 'accounts', 'stage_a', 'main_posting', 'reel_persona', 'profile_persona', 'desire', 'pays', 'fit'].map((k, i) => ({
  key: k, name: { built: 'Built', accounts: 'Accounts', stage_a: 'Stage A', main_posting: 'Main posting', reel_persona: 'Reel persona', profile_persona: 'Profile persona', desire: 'Desire', pays: 'Pays', fit: 'Fit' }[k],
  state: k === here ? 'here' : i < 4 ? 'done' : 'todo', here: k === here, value: k === 'pays' ? '1 of 14 bought' : k === here ? '0 of 2 reads' : '' }))
const IDX = { ok: true, models: [{ id: 'M1', name: 'Scarlett', status: 'live', road: road('reel_persona') }, { id: 'M2', name: 'Vivian', status: 'draft', road: road('built') }] }
const SHEET = { ok: true, model: { id: 'M1', name: 'Scarlett', status: 'live' }, road: road('reel_persona'),
  reel_half: { face_refs: [{ kind: 'identity', img: '/api/models/v1/pic?model=M1&kind=identity' }, { kind: 'face close', img: '/api/models/v1/pic?model=M1&kind=face_close' }],
    wardrobe: [{ key: 'LK-a', name: 'Gray 84 jersey', img: '/x.jpg' }], hair: [], cues: [{ key: 'LK-c', name: 'American flag', img: null }] },
  clusters: { stage_a_now: [{ key: 'NC9', name: 'Bed goodnight POV', state: 'next Stage A', posters: [] }],
    main_posting: [{ key: 'C5', name: 'Direct everyday address', state: 'main posting', weeks: 4.6, low: false, posters: [{ img: 'https://p/1.jpg' }, { img: 'https://p/2.jpg' }] },
      { key: 'C2', name: 'Familiar stranger', state: 'main posting', weeks: 2.1, low: false, posters: [] }],
    tried: [{ key: 'C1', name: 'Everyday help or service', state: 'failed', posters: [] }, { key: 'C3', name: 'Ordinary phrase', state: 'held', posters: [] }, { key: 'C6', name: 'a cluster', state: 'held', posters: [] }] },
  slots: [{ handle: 'scarlett.isz.rose', profile_id: 'ig_a', free: 2, over: 0, slots: [{ kind: 'main posting', key: 'C5', name: 'Direct everyday address' }, { kind: 'free' }, { kind: 'free' }] },
    { handle: 'scarlett.rose.i', profile_id: 'ig_b', free: 0, over: 1, slots: [{ kind: 'Stage A', key: 'C1', name: 'Everyday help or service' }, { kind: 'main posting', key: 'C2', name: 'Familiar stranger' }, { kind: 'main posting', key: 'C5', name: 'Direct everyday address' }] }],
  profile_half: { accounts: [{ handle: 'scarlett.rose.i', snapshot: { avatar: '/api/model-sheet/v1/img?p=a.jpg', grid: [{ img: '/api/model-sheet/v1/img?p=g1.jpg' }], highlights: [{ title: 'Gym', img: null }], bio: 'Hi' } }] },
  versions: { first: [], reel: [{ n: 2, half: 'Reel look', state: 'open', read: null, position: 'position version 1' }], profile: [] },
  gauges: { reel: { version: null, judge: 'profile visits per reach', note: 'no version read yet' } },
  guard: { protected: false, note: 'NET 1,080 vs 1,667 on the path to date; money fit: collecting', why: '' },
  drop: { drop: false, why: '' },
  pickers: { outfit: [{ key: 'LK-a', name: 'Gray 84 jersey', img: '/x.jpg' }, { key: 'LK-b', name: 'Cream cami', img: '/y.jpg' }], hair: [], us_cue: [{ key: 'LK-c', name: 'American flag', img: null }, { key: 'LK-d', name: 'US street sign', img: null }] },
  model_after: { reel: { candidates: [{ handle: '@vickyyrossii_' }, { handle: '@m.ai_vu' }] } },
  diagnosis: { columns: ['V1'], verdict: { verdict: 'wait', why: 'not enough proof: 2 types under 9 held Reels' }, cell_need: '9 USR-held Reels read 72 h+',
    rows: [{ key: 'C2', name: 'Familiar stranger', cells: [{ n: 2, pvr: 0.0, enough: false, need: 9, version: 'V1' }] }, { key: 'C5', name: 'Direct everyday address', cells: [{ n: 0, pvr: null, enough: false, need: 9, version: 'V1' }] }] },
  persona_test: { version: 2, looks: { current: { reels: 6, usr_held: 4, pvr: 0.012 }, new: { reels: 0, usr_held: 0, pvr: null } }, progress: '4 of 9', eta: '2026-12-09', verdict: null,
    repairs_waiting: 2, repairs: { running: 1, waiting_cap: 1 }, line: 30 } }

const out = S.render(IDX, { M1: SHEET }, 'Vincent')
const w = words(out)
check('S1 a live model gets her full sheet; the draft one road line', out.includes('class="sh-sheet"') && (out.match(/class="sh-sheet"/g) || []).length === 1 && out.includes('class="sh-line draft"'), out.slice(0, 300))
check('S1 persona card with pictures', out.includes('/api/models/v1/pic?model=M1&amp;kind=identity') && w.includes('Scarlett'), w.slice(0, 300))
check('S1 the road: 9 nodes, YOU ARE HERE once', (out.match(/class="sh-node/g) || []).length === 9 && (w.match(/YOU ARE HERE/g) || []).length === 1, w)
check('S1 his word Stage A, never "first test"', w.includes('Stage A') && !/first test/i.test(w), w)
check('S2 launch buttons only on the HERE node', /sh-node[^"]*here[\s\S]*data-startv/.test(out) && (out.match(/data-startv/g) || []).length === 1, out)
check('S2 Plan Stage A lives on the free slots (slots tracker)', out.includes('data-planh="scarlett.isz.rose"') && (out.match(/data-planh=/g) || []).length === 2, out)
check('S3 Elle: no sheet at all', S.render(IDX, { M1: SHEET }, 'Elle') === '', S.render(IDX, { M1: SHEET }, 'Elle'))
check('S4 see the whole flow: the flow with her node lit', out.includes('class="sh-flow"') && /class="fl lit"[^>]*data-node="reel_persona"/.test(out), out)
check('S5 why are visits low: rows x look columns + verdict', w.includes('Why are visits low?') && (out.match(/class="sh-dcell/g) || []).length === 2 && w.includes('not enough proof'), w)
check('S5 the 4-step ladder', w.includes('Not enough proof') && w.includes('One type low') && w.includes('All types low') && w.includes('All low on V1'), w)
check('S6 slots tracker: 3 per account, over-full flagged', (out.match(/class="sh-slot/g) || []).length === 6 && w.includes('over'), w)
check('S7 persona test tracker: current vs new look, US-cue held counts (ap1129BEL words)', w.includes('US-cue held') && /4\b/.test(w) && w.includes('4 of 9'), w)
check('S8 money guard badge (off: says so with the note)', w.includes('Protected: making money on path') && w.includes('off') && w.includes('NET 1,080'), w)
const prot = words(S.render(IDX, { M1: Object.assign({}, SHEET, { guard: { protected: true, why: 'NET on path', note: '' } }) }, 'Vincent'))
check('S8 protected: drop blocked wording', prot.includes('Protected: making money on path') && /drop blocked/i.test(prot), prot)
check('S9 no builder notes, no codes', !/core\/|\.py\b|\b(NC|C)\d+\b|LK-|camp_|POS-\d/.test(w), w.match(/core\/|\.py\b|\b(NC|C)\d+\b|LK-|camp_|POS-\d/g))
check('S9 an unnamed cluster folds into a count, never "a cluster"', !w.includes('a cluster') && w.includes('+1 more held'), w)
const body = S.startBody('M1', { arm: 'pick', accounts: ['ig_a'], outfit: 'LK-b', hair: '', cues: ['LK-c', 'LK-d'] })
check('S10 Start V2 saves through the persona step (workshop), one half, accounts ticked', JSON.stringify(body) === JSON.stringify({ model: 'M1', step: 'persona', fields: { wardrobe: 'LK-b', cues: 'LK-c LK-d' }, accounts: ['ig_a'] }), JSON.stringify(body))
const all = S.startBody('M1', { arm: 'all', accounts: ['ig_a'], outfit: 'LK-a', hair: 'LK-h', cues: [] })
check('S10 run on all accounts = no account list', JSON.stringify(all) === JSON.stringify({ model: 'M1', step: 'persona', fields: { wardrobe: 'LK-a', hair_ref: 'LK-h' } }), JSON.stringify(all))
check('S10 the picker: run on all / pick accounts, outfit pick 1, hair pick 1, US cue pick any', w.includes('all accounts') && w.includes('pick accounts') && out.includes('name="sh-outfit"') && out.includes('type="checkbox" name="sh-cue"'), w)
check('S11 cue repairs: running and waiting for the cap', w.includes('repairs running 1') && w.includes('waiting for cap 1'), w)
// Owner answer 10: v8 sourcing machine on top (Vincent), v7 additions inside the nodes
const BANK = { ok: true, on: false, bank: [], notices: [],
  watch: [{ cluster: 'C5', name: 'Talking to camera', have: 134, creators: 30, weeks: [10, 13, 26, 19], main: true, flow_low: false },
    { cluster: 'C2', name: 'Neighbor run-in', have: 104, creators: 27, weeks: [25, 2, 13, 0], main: true, flow_low: true },
    { cluster: 'NC9', name: 'Goodnight in bed', have: 1, creators: 0, weeks: [0, 0, 1, 0], main: false, flow_low: true },
    { cluster: 'NC14', name: 'Foot care', have: 14, creators: 2, weeks: [0, 3, 5, 6], main: false, flow_low: true }],
  creators: { added: 0, target: 20, watched: 53, spread: [], life: {} },
  health: { rows: [{ key: 'intake', name: 'Creators added this week', state: 'grey', value: 0, why: '0 of 20 creators added this week' },
    { key: 'scrape', name: 'Creators scraped in 72 h', state: 'yellow', value: 87, why: '46 of 53 watched creators scraped in 72 h' },
    { key: 'labels', name: 'Reels waiting for labels (7 days)', state: 'red', value: 444, why: '444 Reels wait for labels; Gemini credits out' },
    { key: 'reader_a', name: 'Weekly pattern batch', state: 'grey', value: 27, why: '27 Reels ready; first run Sunday' }],
    faults: ['444 Reels wait for labels; Gemini credits out'] } }
const full = S.render(IDX, { M1: SHEET }, 'Vincent', BANK)
const fw = words(full)
check('M1 the sourcing machine: 6 stations from the bank read', (full.match(/class="sh-mst/g) || []).length === 6 && fw.includes('53 watched') && fw.includes('0 of 20'), fw.slice(0, 500))
check('M1 labels red when stopped', /class="sh-mst red"[^>]*data-k="labels"/.test(full), full.slice(0, 2000))
check('M1 machine bottleneck line', fw.includes('Machine bottleneck:') && fw.includes('Gemini credits out'), fw)
check('M1 feeds every model (chips per model)', fw.includes('Scarlett:') && fw.includes('Vivian:'), fw)
check('M2 order: machine, then her sheet, then the draft line', full.indexOf('sh-machine') < full.indexOf('sh-sheet') && full.indexOf('sh-sheet') < full.indexOf('sh-line draft'), '')
check('M2 the draft line offers the bank Reel types', /sh-line draft[\s\S]*Talking to camera/.test(full), full.slice(full.indexOf('sh-line draft')))
check('V7a main posting: weeks of sources + flow per type, drying red, add creators', /data-k="main_posting"[\s\S]*class="sh-ty dry"/.test(full) && fw.includes('Add creators · 0 of 20 this week'), fw)
check('V7b Stage A: testing / free slots + next bank cluster toward 18', fw.includes('2 free slots') && /Next: Goodnight in bed[^·]*1 of 18/.test(fw), fw)
const SH2 = Object.assign({}, SHEET, { pace: { today_left: 2, line: '32 to go by Dec 22 · behind', behind: true }, money: { month: 'Nov', net: 1080, path_to_date: 1667, month_target: 2000, next_month: 'Dec', next_target: 7000 } })
const f2 = words(S.render(IDX, { M1: SH2 }, 'Vincent', BANK))
check('V7c accounts: start N today · behind', f2.includes('start 2 today') && f2.includes('behind'), f2)
check('V7d money strip: NET to date vs the path, month target, next month', f2.includes('$1,080') && f2.includes('of $1,667 to date') && f2.includes('Nov path $2,000') && f2.includes('Dec $7,000'), f2)
const h2 = S.render(IDX, { M1: SH2 }, 'Vincent', BANK)
check('V7d one red Bottleneck line on her card (machine stuck wins)', (h2.match(/class="sh-bn"/g) || []).length === 1 && /class="sh-bn"><b>Bottleneck:<\/b> machine stuck: [^<]*labels/.test(h2), h2.slice(h2.indexOf('sh-bn') - 20, h2.indexOf('sh-bn') + 200))
const dec = words(S.render(IDX, { M1: Object.assign({}, SH2, { money: { month: 'Dec', net: 3000, path_to_date: 2000, month_target: 7000, next_month: 'Jan', next_target: 15000 } }) }, 'Vincent', BANK))
check('V7d the money strip names the month it is in (never a fixed Nov)', dec.includes('Dec path $7,000') && !dec.includes('Nov path'), dec)
check('S11 a stalled repair is shown', words(S.render(IDX, { M1: Object.assign({}, SHEET, { persona_test: Object.assign({}, SHEET.persona_test, { repairs: { running: 0, waiting_cap: 1, stalled: 2 } }) }) }, 'Vincent')).includes('stalled 2'), '')
const noM = Object.assign({}, BANK, { health: { rows: [], faults: [] } })
check('V7d no machine fault: the drying type is the bottleneck', /Bottleneck: Neighbor run-in drying/.test(words(S.render(IDX, { M1: SH2 }, 'Vincent', noM))), words(S.render(IDX, { M1: SH2 }, 'Vincent', noM)))
check('M3 Elle: no machine, no sheet', S.render(IDX, { M1: SHEET }, 'Elle', BANK) === '', '')
const plw = words(S.render(IDX, { M1: Object.assign({}, SH2, { money: Object.assign({}, SH2.money, { costs: 429, profit: 741, pl_scope: 'all models' }) }) }, 'Vincent', BANK))
check('V7e money strip: costs and profit this month, scope named', plw.includes('Costs $429') && plw.includes('Profit $741') && plw.includes('all models'), plw)
check('V7e no costs in the data: no costs line', !f2.includes('Costs $'), f2)
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exitCode = fails ? 1 : 0
