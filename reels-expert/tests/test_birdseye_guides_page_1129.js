// ap1129BEL (Vincent approved mockup BE, Nov 29): the Bird's-eye guides on the page (dashboard/assets/hole/birdseye.html).
// G1 switch absent (both routes 404 -> nothing read) = nothing added: the page renders exactly as before;
// G2 the widgets are never part of the sheet render itself (they come only from the two routes);
// G3 Vincent: signals + milking with the mockup's words; no tick button for him; visits/follows wait line;
// G4 Elle: the tick button per account (writes the Board-style POST /api/winner-milk/v1 {account, on}); her wait line names US only;
// G5 no codes on screen (no account ids, no rule codes, no cluster codes) and "not read" is never shown as 0.
// node tests/test_birdseye_guides_page_1129.js
const fs = require('fs'), vm = require('vm'), path = require('path')
const html = fs.readFileSync(path.join(__dirname, '..', 'dashboard', 'assets', 'hole', 'birdseye.html'), 'utf8')
const i0 = html.indexOf('<script id="hf-sheet">')
const js = i0 < 0 ? '' : html.slice(html.indexOf('>', i0) + 1, html.indexOf('</script>', i0))
const el = () => ({ innerHTML: '', hidden: false, addEventListener() {}, classList: { toggle() {}, contains() { return false } }, setAttribute() {}, querySelectorAll() { return [] }, querySelector() { return null }, appendChild() {} })
const document = { getElementById: () => el(), addEventListener() {}, querySelectorAll() { return [] }, querySelector() { return null }, documentElement: { scrollHeight: 0 }, createElement: el }
const win = { HF_SHEET_TEST: true, location: { search: '', hash: '' }, addEventListener() {}, parent: { postMessage() {} }, document,
  localStorage: { getItem() { return null }, setItem() {} } }
win.window = win
const ctx = vm.createContext({ ...win, URLSearchParams, setInterval() {}, setTimeout() {}, clearTimeout() {}, console, JSON, Math, Number, String, Array, Object, Date, encodeURIComponent, isNaN })
let fails = 0
const check = (name, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  got=' + String(got).slice(0, 600))); if (!ok) fails++ }
const words = (s) => s.replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/&#39;/g, "'").replace(/\s+/g, ' ')
try { vm.runInContext(js, ctx) } catch (e) { console.log('script error', e.message) }
const S = ctx.window.hfSheet
check('G0 the page carries the guides', S && typeof S.beBox === 'function' && typeof S.beSignals === 'function' && typeof S.beMilk === 'function', S && Object.keys(S))
if (!S || typeof S.beBox !== 'function') { console.log(fails + ' FAILED'); process.exit(1) }

// real shapes (core/post_signals.model_posts / winner_milk.model_state, as the routes answer them)
const G = (k, v, st, extra) => Object.assign({ key: k, label: k, value: v, guide: [5, null], unit: '', state: st }, extra || {})
const SIG = (person) => ({ ok: true, model: 'M1', rule: 'R-REEL-SIGNALS', person, never_read: ['Replays', 'Non-followers'], phone_rows: 3,
  posts: [{ handle: 'scarlett.isz.rose', profile_id: 'ig_zernio_6ac074', url: 'https://x/reel/1', thumb: null, published_at: '2026-11-27T02:16:34.000Z',
    readings: Object.assign({ views: 307, reach: 232, sends: 0, saves: 0, watch_s: 6.9, replays: null, nonfollower_pct: null, us_pct: null }, person === 'Vincent' ? { visits: null, follows: null } : {}),
    guides: [G('sends', 0, 'under'), G('saves', 0, 'under')].concat(person === 'Vincent' ? [G('visits', null, 'not read'), G('follows', null, 'not read')] : [])
      .concat([G('nonfollower', null, 'not read'), G('watch', 6.9, 'meets', { guide: null, usual: 6.8 }), G('replays', null, 'not read', { guide: null })]),
    why: { pattern: 'held up', line: 'reach at or above her usual · nothing to explain' } }],
  accounts: [{ profile_id: 'ig_zernio_6ac074', handle: 'scarlett.isz.rose', base: { reach: 147 }, state: 'read' }, { profile_id: 'ig_3', handle: 'scarlett_2_rosie', base: { reach: null }, state: 'not read yet' }] })
const chips = [{ key: 'visits', ok: false, text: 'profile visits at target · not passed yet' }, { key: 'followers', ok: false, text: '200+ followers · not on record' }, { key: 'tick', ok: false, text: 'Trial Reel option · not ticked' }]
const WIN = { ok: true, model: 'M1', rule: 'R-WINNER-RECYCLE', visits: { state: 'not passed' }, accounts: [
  { profile_id: 'ig_zernio_6ac074', handle: 'scarlett.isz.rose', followers: null, tick: null, unlock: { unlocked: false, chips }, median: 206, winners: [], would_be: [],
    past: [{ thumb: null, published_at: '2026-10-30T22:16:45.000Z', views: 10967, us_pct: 26.6, age_d: 29.0, check: { x_median: 53.2 } }] }] }

// G1 + G2: nothing read (routes 404 / switch absent) = nothing added
S.BE.data = {}
check('G1 nothing read: no widget', S.beBox('M1', 'Vincent') === '' && S.beBox('M1', 'Elle') === '', S.beBox('M1', 'Vincent'))
S.BE.data = { M1: { sig: null, win: null } }
check('G1 both routes off (404 -> null): still no widget', S.beBox('M1', 'Vincent') === '' && S.beBox('M1', 'Elle') === '', S.beBox('M1', 'Vincent'))
const IDX = { models: [{ id: 'M1', name: 'Scarlett', status: 'live' }, { id: 'M2', name: 'Vivian', status: 'draft' }] }
const r1 = S.render(IDX, { M1: { ok: true, model: { id: 'M1', name: 'Scarlett', status: 'live' }, road: [] } }, 'Vincent', null)
check('G2 the sheet render never carries the widgets itself', !/be-two|data-be=/.test(r1), r1.slice(0, 300))

// G3 Vincent
S.BE.data = { M1: { sig: SIG('Vincent'), win: WIN } }; S.BE.silent = 'phone silent 17 days'
const v = S.beBox('M1', 'Vincent'), vw = words(v)
check('G3 both widgets, signals then milking', /data-be="signals"[^]*data-be="milking"/.test(v), v.slice(0, 200))
check('G3 the mockup words', vw.includes('Why each post got its views') && vw.includes('Winner milking') && vw.includes('meets the guide') && vw.includes('307 views') &&
  vw.includes('Reach at or above her usual · nothing to explain') && vw.includes('Profile visits, follows and US share wait on the phone (phone silent 17 days)') &&
  vw.includes('No winner in the last 7 days.') && vw.includes('her 30-day median 206 views · a winner needs 3,000+') && vw.includes('Last one that popped: Oct 30, 10,967 views (53.2x her median) · too old to milk at day 29, US 26.6%') &&
  vw.includes('variants 0 of 6 · none posted'), vw)
check('G3 three unlock chips per account, all unmet in red', (v.match(/class="be-c no"/g) || []).length === 3, v)
check('G3 no tick button for Vincent (Elle ticks it)', !/data-eq="trial/.test(v), v)
check('G3 not read shows as one grey chip, never 0', vw.includes('4 not read yet') && !/Visits 0/.test(vw), vw)

// G4 Elle
S.BE.data = { M1: { sig: SIG('Elle'), win: WIN } }
const e = S.beBox('M1', 'Elle'), ew = words(e)
check('G4 her tick button per account, wired to the tick', /data-eq="trial\|ig_zernio_6ac074\|1"/.test(e) && ew.includes('Tick: Trial Reel option shows'), e.slice(0, 2000))
const q = S.elleReq('trial', ['ig_zernio_6ac074', '1'])
check('G4 the tick posts {account, on} to /api/winner-milk/v1', q && q.url === '/api/winner-milk/v1' && JSON.stringify(q.body) === JSON.stringify({ account: 'ig_zernio_6ac074', on: true }), JSON.stringify(q))
check('G4 her wait line names US share only', ew.includes('US share waits on the phone') && !/Visits|Follows|Profile visits,/.test(ew), ew)
const W2 = JSON.parse(JSON.stringify(WIN)); W2.accounts[0].tick = { on: true, by: 'Elle' }; W2.accounts[0].unlock.chips[2] = { key: 'tick', ok: true, text: 'Trial Reel option · ticked' }
S.BE.data = { M1: { sig: null, win: W2 } }
const e2 = S.beBox('M1', 'Elle')
check('G4 ticked: the button takes it back, the chip is no longer red', /data-eq="trial\|ig_zernio_6ac074\|0"/.test(e2) && (e2.match(/class="be-c no"/g) || []).length === 2, e2.slice(0, 1500))

// G5 no codes
const all = words(v) + ' ' + words(e)
check('G5 no account ids, rule codes or cluster codes on screen', !/ig_zernio|R-REEL|R-WINNER|\bN?C\d+\b|\bEC\d+/.test(all), all)
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exitCode = fails ? 1 : 0
