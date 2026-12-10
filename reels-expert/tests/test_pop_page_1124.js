// popup-1124 final-review fix: the popup page never loads a non-Instagram play link or an unsafe picture URL (scraped data).
// node tests/test_pop_page_1124.js
const fs = require('fs'), vm = require('vm'), path = require('path')
const html = fs.readFileSync(path.join(__dirname, '..', 'dashboard', 'assets', 'hole', 'pop.html'), 'utf8')
const js = html.slice(html.indexOf('<script>') + 8, html.indexOf('</script>', html.indexOf('<script>')))
const el = () => ({ innerHTML: '', addEventListener() {} })
const win = { HF_POP_TEST: true, location: { search: '?o=cluster&id=NC9' }, parent: { postMessage() {} }, document: { getElementById: el, addEventListener() {} } }
win.window = win
const ctx = vm.createContext({ ...win, URLSearchParams, console, JSON, Math, Number, String, Array, Object })
vm.runInContext(js, ctx)
let fails = 0
const check = (n, ok, got) => { console.log((ok ? 'OK   ' : 'FAIL ') + n + (ok ? '' : '  got=' + String(got).slice(0, 240))); if (!ok) fails++ }
const out = ctx.window.hfPopDraw.cluster({ object: 'cluster', id: 'NC9', title: 't', sources: { fresh: 1, need: 14 }, where: [], examples: [],
  reels: [{ embed: 'javascript:alert(1)', thumb: "https://x/a.jpg');background:url('//evil", creator: 'a' },
          { embed: 'https://www.instagram.com/reel/AbC/embed/', thumb: 'https://scontent.cdninstagram.com/v/a.jpg?x=1&y=2', creator: 'b' }] })
check('a javascript: play link is not loadable', !out.includes('javascript:'), out)
check('an unsafe picture URL is dropped', !out.includes('evil'), out)
check('a real Instagram Reel still plays', out.includes('data-play="https://www.instagram.com/reel/AbC/embed/"'), out)
check('a real picture still shows', out.includes('scontent.cdninstagram.com'), out)
console.log(fails ? fails + ' FAILED' : 'ALL OK')
process.exit(fails ? 1 : 0)
