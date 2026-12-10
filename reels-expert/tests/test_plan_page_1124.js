// plan-1124 (mockup plan_v1): the Next box plans an account's next first test: drag a ready cluster onto it, or tap it and pick.
// node tests/test_plan_page_1124.js
const fs = require('fs'), vm = require('vm'), path = require('path')
const html = fs.readFileSync(path.join(__dirname, '..', 'dashboard', 'assets', 'hole', 'board.html'), 'utf8')
const js = html.slice(html.indexOf('<script>') + 8, html.indexOf('</script>', html.indexOf('<script>')))
const el = () => ({ innerHTML: '', addEventListener() {}, classList: { toggle() {}, contains() { return false } }, setAttribute() {}, querySelectorAll() { return [] }, appendChild() {} })
const document = { getElementById: () => el(), addEventListener() {}, querySelectorAll() { return [] }, querySelector() { return null }, documentElement: { scrollHeight: 0 }, createElement: el, title: '' }
const win = { HF_BOARD_TEST: true, location: { search: '?part=decide' }, addEventListener() {}, parent: { postMessage() {} }, document,
  MutationObserver: function () { this.observe = () => {} }, localStorage: { getItem() { return null }, setItem() {} }, sessionStorage: { getItem() { return null }, setItem() {} } }
win.window = win
const ctx = vm.createContext({ ...win, URLSearchParams, setInterval() {}, setTimeout() {}, clearTimeout() {}, console, JSON, Math, Number, String, Array, Object, Date })
vm.runInContext(js, ctx)
let fails = 0
const check = (name, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  got=' + String(got).slice(0, 400))); if (!ok) fails++ }
const words = (s) => s.replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/\s+/g, ' ')

const battle = { stats: [], reserves: [{ cluster: 'NC9', have: 1, need: 14 }], calls: [], drafts: [],
  models: [{ model: 'M1', name: 'Scarlett', rows: [
    { handle: '@scarlett.rose.i', state: 'stage_a', plan: true, next: { cluster: 'NC9' }, making: {}, reels: [],
      test: { id: 'camp_0017', cluster: 'C1', stage: 'usr_repair', start: '2026-11-01' }, steps: [{ name: 'Sources', state: 'done' }] },
    { handle: '@scarlett.rose.v', state: 'production', plan: false, next: null, making: {}, reels: [],
      test: { id: 'camp_0016', cluster: 'C5', stage: 'production', start: '2026-11-05' }, steps: [{ name: 'Make', state: 'done' }] },
    { handle: '@scarlett_3', state: 'qualified', plan: true, next: null, test: null, making: null, reels: [] }] }] }
const names = { C1: 'Everyday help or service', C5: 'Direct everyday address', NC9: 'Bed goodnight POV' }
let out = ctx.window.hfBoardToday({ person: 'Vincent', names, steps: [{ key: 'tests', title: 'Test decisions', why: '', pr: '', red: true, battle, dcards: [] }] })
check('P1 a test account\'s Next box can be planned (tap or drop)', out.includes('data-plan="@scarlett.rose.i"') && words(out).includes('tap or drop to plan'), out)
check('P1 a main-posting account has no plan box', !out.includes('data-plan="@scarlett.rose.v"'), out)
check('P1 a test account with nothing planned gets an empty Next box', out.includes('data-plan="@scarlett_3"') && words(out).includes('Next first test · not planned'), words(out))
check('P2 the tray of next first tests is there to drag from', out.includes('data-plantray'), out)

const opts = [{ cluster: 'NC1', name: 'Mirror outfit check', have: 14, need: 14, ready: true, why: null },
  { cluster: 'NC9', name: 'Bed goodnight POV', have: 1, need: 14, ready: false, why: 'needs 13 more sources' },
  { cluster: 'NC4', name: 'Old one', have: 20, need: 14, ready: false, why: 'tested before' }]
const tray = ctx.window.hfPlanTray(opts)
check('P2 a ready cluster is a draggable chip', /draggable="true" data-pchip="NC1"/.test(tray) && words(tray).includes('Mirror outfit check'), tray)
check('P2 a cluster not ready is grey with what it has', /class="cl8 no"[^>]*data-pop="cluster\|NC9"/.test(tray) && !tray.includes('data-pchip="NC9"') && words(tray).includes('1 of 14'), tray)
check('P2 with none ready the tray says so', words(ctx.window.hfPlanTray(opts.slice(1))).includes('none ready yet'), ctx.window.hfPlanTray(opts.slice(1)))

let pk = ctx.window.hfPlanPick('@scarlett.rose.i', { account: { handle: '@scarlett.rose.i', state: 'stage_a', can_plan: true }, options: opts })
check('P3 the pick list: a ready cluster has Plan it', pk.includes('data-pgo="@scarlett.rose.i|NC1"') && words(pk).includes('Plan it'), pk)
check('P3 a short cluster says what it needs, no Plan it', !pk.includes('data-pgo="@scarlett.rose.i|NC9"') && words(pk).includes('1 of 14 sources') && words(pk).includes('needs 13 more sources'), words(pk))
check('P3 a tested cluster just says tested before', words(pk).includes('Old one tested before') && !words(pk).includes('20 of 14'), words(pk))
check('P3 the rules are written on the list', words(pk).includes('14 sources') && words(pk).includes('never tested'), words(pk))
check('P3 it can be closed', pk.includes('data-pclose'), pk)
pk = ctx.window.hfPlanPick('@scarlett.rose.i', { account: { handle: '@scarlett.rose.i', state: 'stage_a', can_plan: false, why_not: 'Elle plans warm-up accounts only.' }, options: opts })
check('P3 a person who may not plan sees why, and no Plan it', !pk.includes('data-pgo') && words(pk).includes('Elle plans warm-up accounts only.'), pk)

ctx.window.hfPlanned({ ok: true, name: 'Mirror outfit check', handle: '@scarlett.rose.i' })
out = ctx.window.hfBoardToday({ person: 'Vincent', names, steps: [{ key: 'tests', title: 'Test decisions', why: '', pr: '', red: true, battle, dcards: [] }] })
check('P4 after planning: Planned ✓ with Undo', words(out).includes('Planned ✓ Mirror outfit check → @scarlett.rose.i') && out.includes('data-pundo="@scarlett.rose.i"'), words(out))
ctx.window.hfPlanned({ ok: false, error: 'Bed goodnight POV has 1 of 14 sources. Add creators first.' })
out = ctx.window.hfBoardToday({ person: 'Vincent', names, steps: [{ key: 'tests', title: 'Test decisions', why: '', pr: '', red: true, battle, dcards: [] }] })
check('P4 a refused pick says why', words(out).includes('Not planned: Bed goodnight POV has 1 of 14 sources'), words(out))
ctx.window.hfPlanned(null)

out = ctx.window.hfBoardToday({ person: 'Elle', names, steps: [{ key: 'accounts', title: 'Accounts', why: '', pr: '', red: false,
  plan: [{ handle: '@scarlett_2_rosie', next: null }, { handle: '@scarlett_4_rosie', next: 'Mirror outfit check' }] }] })
check('P5 Elle: each warm-up account with Plan', out.includes('data-plan="@scarlett_2_rosie"') && words(out).includes('not planned yet') && words(out).includes('planned: Mirror outfit check'), words(out))
check('P6 no codes in the words', !/\b(camp_\d+|N?C\d+|EC\d+)\b/.test(words(out + tray + pk)), words(out + tray + pk).match(/\b(camp_\d+|N?C\d+|EC\d+)\b/g))
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exit(fails ? 1 : 0)
