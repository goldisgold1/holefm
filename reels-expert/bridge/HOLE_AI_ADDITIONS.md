# Hole AI — minimal additions to fully enable the browser bridge

These are the *only* changes needed in your Hole AI Electron app so reels-expert can drive its
proven automation headlessly. Both are additive and safe (no changes to existing behavior).
**Do not apply without your review** — this doc just specifies the thin glue.

Hole AI already exposes everything as IPC channels + a generic scraper. We only need (1) a
single-target scrape flag and (2) a tiny localhost HTTP relay to the existing IPC handlers.

---

## 1. Single-target scrape flag (enables Instagram + arbitrary handles)

`scrapeSocialProfile({sourceUrl, rawDir, cookiesFile})` is already generic. The headless
harness just hardcodes X/Threads/TikTok. Add one flag that scrapes a single URL from env:

```js
// near the other process.argv flags at top of main.js
const isScrapeOne = process.argv.includes('--scrape-one');

// in app.whenReady(), alongside isSocialScraperSmokeTest:
if (isScrapeOne) {
  try {
    const out = await scrapeSocialProfile({
      sourceUrl: process.env.SCRAPE_URL,
      rawDir: process.env.SCRAPE_OUT,
      cookiesFile: process.env.SCRAPE_COOKIES || '',
      maxPosts: Number(process.env.SCRAPE_MAX) || 30,
      debug: true,
    });
    console.log(JSON.stringify({ type: 'scrape-one', ok: true, out }, null, 2));
    app.quit(); return;
  } catch (e) {
    console.error(JSON.stringify({ type: 'scrape-one', ok: false, error: e?.message }, null, 2));
    app.exit(1); return;
  }
}
```

Then reels-expert calls: `electron --scrape-one` with `SCRAPE_URL/SCRAPE_OUT/SCRAPE_COOKIES`.
Needs an **Instagram cookie export** (Netscape txt), like your existing `X cookie.txt`.

---

## 2. Localhost IPC relay (enables Kling MC / AIO / GPT-web from the running app)

Kling/AIO/GPT need the app *running* (live logged-in sessions). Add a tiny HTTP server that
forwards to the existing IPC handlers. ~30 lines, localhost-only:

```js
// after app.whenReady(), when not in a smoke-test flag:
if (process.env.HOLEAI_BRIDGE_PORT) {
  const http = require('http');
  const HANDLERS = {                      // whitelist only what the bridge needs
    'hole-ai-kling-stagehand-submit': submitKlingStagehandJob,
    'hole-ai-kling-stagehand-check':  (p) => klingStagehandCheck(p),   // wrap existing handler body
    'hole-ai-aio-fm-submit':          (p) => aioFmSubmit(p),
    'hole-ai-seedance-ai-gemini-analyze': (p) => seedanceGeminiAnalyze(p),
    'hole-ai-seedance-ai-stitch-clips':   (p) => seedanceStitchClips(p),
  };
  http.createServer(async (req, res) => {
    if (req.url !== '/ipc' || req.method !== 'POST') { res.writeHead(404); return res.end(); }
    let body = ''; req.on('data', c => body += c);
    req.on('end', async () => {
      try {
        const { channel, payload } = JSON.parse(body);
        const fn = HANDLERS[channel];
        if (!fn) { res.writeHead(400); return res.end('unknown channel'); }
        const out = await fn(payload);
        res.writeHead(200, {'content-type':'application/json'}); res.end(JSON.stringify(out));
      } catch (e) { res.writeHead(500); res.end(String(e?.message || e)); }
    });
  }).listen(Number(process.env.HOLEAI_BRIDGE_PORT), '127.0.0.1');
}
```

Then set `browser_lanes.holeai_bridge_url` = `http://127.0.0.1:<port>` in `local.config.json`,
launch Hole AI with `HOLEAI_BRIDGE_PORT=8777`, and reels-expert's `browser_bridge.ipc_call()`
drives Kling/AIO/GPT through the app's real sessions.

---

## Until these land
`browser_bridge` raises `BridgeUnavailable` for Kling/AIO, and the pipeline falls back to
**human handoff**: reels-expert preps the exact inputs + prompt, you run the web step, drop the
output file into `outputs/<job>/` and the pipeline resumes. Nothing breaks — it just needs a hand.
