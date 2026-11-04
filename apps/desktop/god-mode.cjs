// God Mode for Self on the server (owner 2026-10-21: "port God Mode into the hole.fm desktop app"). The server keeps the
// state and decides what is blocked, exactly as the Transcendence OS desktop app did; this file is the local half: it
// watches the foreground window (activity-watcher.ps1), closes a blocked app or tab (close-blocked-activity.ps1) and
// covers every screen with the God Mode blocker. It reaches the server through a signed-in Self page (its session and
// CSRF token), which exposes window.__holefmEnforcer for the God Mode channels only.
const { app, BrowserWindow, screen, powerMonitor } = require('electron');
const path = require('path');
const { WindowsActivityWatcher } = require('./activity-watcher.cjs');
const { WindowsActivityBlocker } = require('./activity-blocker.cjs');

const TICK_MS = 15_000;
const STALE_MS = 20_000;
const WATCHER_UNAVAILABLE = '__god_mode_watcher_unavailable__';

function scriptPath(name) { return app.isPackaged ? path.join(process.resourcesPath, name) : path.join(__dirname, name); }

function createGodMode({ selfUrl, partition, preload, selfArg, showSelf }) {
  let selfOrigin = '';
  try { selfOrigin = new URL(selfUrl).origin; } catch { return { start() {}, stop() {} }; }
  const watcher = new WindowsActivityWatcher({ scriptPath: scriptPath('activity-watcher.ps1') });
  const closer = new WindowsActivityBlocker({ scriptPath: scriptPath('close-blocked-activity.ps1'), ownProcessId: process.pid });
  let state = { watch: false, universalActive: false, godModeSessionId: '', universalTargetTitle: '' };
  let healthy = false, lastSampleAt = 0, busy = false, suspended = false, watcherStartedAt = Date.now();
  let blockers = [], signal;
  let hiddenPage;
  let tickTimer;

  // ── The server, through a signed-in Self page ──
  const isSelf = wc => { try { return new URL(wc.getURL()).origin === selfOrigin; } catch { return false; } };
  async function bridgePage() {
    for (const win of BrowserWindow.getAllWindows()) {
      if (win.isDestroyed() || blockers.includes(win) || !isSelf(win.webContents)) continue;
      const ok = await win.webContents.executeJavaScript('Boolean(window.__holefmEnforcer)', true).catch(() => false);
      if (ok) return win.webContents;
    }
    // No Self window open: a hidden one keeps God Mode enforced while the person works elsewhere.
    if (!hiddenPage || hiddenPage.isDestroyed()) {
      hiddenPage = new BrowserWindow({ show: false, width: 800, height: 600, skipTaskbar: true,
        webPreferences: { partition, preload, additionalArguments: [selfArg], contextIsolation: true, sandbox: true, nodeIntegration: false, backgroundThrottling: false } });
      hiddenPage.loadURL(selfUrl).catch(() => {});
    }
    return null;
  }
  async function call(channel, ...args) {
    const wc = await bridgePage();
    if (!wc) return null;
    const js = `window.__holefmEnforcer.call(${JSON.stringify(channel)}, ...${JSON.stringify(args)})`;
    // 2026-10-21: a Self restart mid-call can leave executeJavaScript pending forever, which kept `busy` set, stopped every
    // sample and locked the screen as "tracking unavailable". Give up after 8 s; the next sample or tick retries.
    let timer;
    const timeout = new Promise(resolve => { timer = setTimeout(() => resolve(null), 8_000); });
    try { return await Promise.race([wc.executeJavaScript(js, true), timeout]); } catch { return null; } finally { clearTimeout(timer); }
  }
  function apply(next) {
    if (!next || typeof next !== 'object') return;
    state = { ...state, ...next };
    syncWatcher();
    syncBlocker();
  }

  // ── Foreground watcher ──
  function syncWatcher() {
    if (process.platform !== 'win32') return;
    if (state.watch && !watcher.isStarted) { healthy = false; watcherStartedAt = Date.now(); try { watcher.start(); } catch { /* retried on the next tick */ } }
    else if (!state.watch && watcher.isStarted) { healthy = false; watcher.stop(); }
  }
  watcher.onSample(sample => {
    healthy = true;
    lastSampleAt = Date.now();
    // 2026-10-21: tracking is back, so a "tracking unavailable" lock clears itself (no Retry needed)
    if (signal?.labelId === WATCHER_UNAVAILABLE && blockers.length) { closeBlocker(); void call('god-mode:enforcer-return').then(apply); }
    if (busy) return; // one sample at a time; the next one arrives in five seconds
    busy = true;
    (async () => {
      const res = await call('god-mode:enforcer-sample', { sample, idleSeconds: powerMonitor.getSystemIdleTime() });
      if (!res) return;
      const block = res.block, alert = res.alert;
      apply(res);
      if (block) { await closer.close(block).catch(() => {}); present(block); }
      else if (alert) { await closer.close(alert).catch(() => {}); }
    })().catch(() => {}).finally(() => { busy = false; });
  });
  watcher.onDiagnostic(d => {
    // the watcher restarts itself; the next heartbeat locks only if it stays quiet past STALE_MS (2026-10-21)
    if (d.type === 'process-error' || d.type === 'process-exit') healthy = false;
  });

  // ── Heartbeat (the desktop app's 15-second checkpoint) ──
  async function tick() {
    const res = await call('god-mode:enforcer-tick', { healthy: healthy && Date.now() - lastSampleAt < STALE_MS, idleSeconds: powerMonitor.getSystemIdleTime(), suspended });
    suspended = false;
    if (!res) return;
    apply(res);
    if (res.watcherFailure && trackerDown()) presentWatcherFailure();
  }
  // 2026-10-21: lock only when this PC's tracker itself has gone quiet: never while it warms up after a start, and not
  // when samples flow locally but a call to the server was slow (that used to lock the screen at every app start).
  function trackerDown() {
    if (Date.now() - watcherStartedAt < 30_000) return false;
    return !healthy || Date.now() - lastSampleAt > STALE_MS;
  }

  // ── Blocker windows ──
  function valid(sig) {
    if (!sig) return false;
    return sig.scope === 'universal' ? state.universalActive === true : Boolean(state.godModeSessionId && state.godModeSessionId === String(sig.sessionId));
  }
  function closeBlocker() {
    const wins = blockers; blockers = []; signal = undefined;
    for (const w of wins) if (!w.isDestroyed()) { w.setClosable(true); w.destroy(); }
  }
  function syncBlocker() { if (blockers.length && !valid(signal)) closeBlocker(); }
  function presentWatcherFailure() {
    if (!state.universalActive && !state.godModeSessionId) return;
    present({ sessionId: state.universalActive ? '__universal_god_mode__' : state.godModeSessionId, scope: state.universalActive ? 'universal' : 'session',
      labelId: WATCHER_UNAVAILABLE, labelTitle: 'Activity tracking unavailable', app: 'Foreground tracking heartbeat', detectedAt: new Date().toISOString() });
  }
  function present(sig) {
    if (!valid(sig)) return;
    if (sig.labelId === WATCHER_UNAVAILABLE && signal?.labelId === WATCHER_UNAVAILABLE && blockers.length) return;
    closeBlocker();
    signal = sig;
    const html = blockerHtml(sig, state.universalTargetTitle);
    blockers = screen.getAllDisplays().map((display, index) => {
      const w = new BrowserWindow({ ...display.bounds, show: false, frame: false, transparent: false, resizable: false, movable: false, minimizable: false,
        maximizable: false, closable: false, fullscreenable: false, alwaysOnTop: true, skipTaskbar: true, backgroundColor: '#08070d',
        webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true } });
      w.setAlwaysOnTop(true, 'screen-saver', 1);
      w.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
      w.webContents.on('before-input-event', (event, input) => {
        if (input.key === 'Escape' || (input.alt && input.key === 'F4') || ((input.control || input.meta) && input.key.toLowerCase() === 'w')) event.preventDefault();
      });
      w.webContents.on('will-navigate', (event, url) => {
        if (!url.startsWith('godmode://')) return;
        event.preventDefault();
        const current = signal;
        if (url.startsWith('godmode://end')) {
          if (!current || current.scope === 'universal') return;
          void call('god-mode:enforcer-end', String(current.sessionId)).then(res => { apply(res); closeBlocker(); });
          return;
        }
        if (url.startsWith('godmode://return')) {
          if (current?.labelId === WATCHER_UNAVAILABLE && (!healthy || Date.now() - lastSampleAt > STALE_MS)) return;
          void call('god-mode:enforcer-return').then(res => { apply(res); closeBlocker(); showSelf(); });
        }
      });
      let revealed = false;
      const reveal = () => { if (revealed || w.isDestroyed()) return; revealed = true; w.show(); if (index === 0) w.focus(); };
      w.once('ready-to-show', reveal);
      w.webContents.once('did-finish-load', reveal);
      w.webContents.once('did-fail-load', () => { if (!w.isDestroyed()) w.destroy(); });
      w.once('closed', () => { blockers = blockers.filter(c => c !== w && !c.isDestroyed()); });
      w.loadURL(`data:text/html;charset=utf-8;base64,${Buffer.from(html, 'utf8').toString('base64')}`).catch(() => { if (!w.isDestroyed()) w.destroy(); });
      return w;
    });
  }

  powerMonitor.on('suspend', () => { healthy = false; suspended = true; void tick(); });
  powerMonitor.on('resume', () => { healthy = false; });

  return {
    start() { if (!tickTimer) { tickTimer = setInterval(() => void tick(), TICK_MS); setTimeout(() => void tick(), 4_000); } },
    stop() { clearInterval(tickTimer); tickTimer = undefined; if (watcher.isStarted) watcher.stop(); closeBlocker(); if (hiddenPage && !hiddenPage.isDestroyed()) hiddenPage.destroy(); },
    isBlocker(win) { return blockers.includes(win); }
  };
}

// Same screen as the Transcendence OS desktop app (src/main/index.ts godModeBlockerHtml).
function blockerHtml(signal, targetTitle) {
  const safe = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#039;');
  const context = signal.siteHost || signal.app;
  const watcherUnavailable = signal.labelId === WATCHER_UNAVAILABLE;
  const universal = signal.scope === 'universal';
  const eyebrow = watcherUnavailable ? 'GOD MODE · TRACKING GUARD' : 'GOD MODE · NON-FOCUS BLOCKED';
  const heading = watcherUnavailable ? 'Activity tracking is unavailable.' : universal ? 'Blocked until God Mode ends.' : 'Not available during this session.';
  const explanation = watcherUnavailable
    ? 'No app was classified or blocked. GOD MODE temporarily locked the screen because its foreground tracker stopped reporting. Retry once tracking resumes.'
    : `<strong>${safe(signal.labelTitle)}</strong> is one of your Non-Focus categories. GOD MODE has no snooze or temporary allow action.`;
  const returnLabel = watcherUnavailable ? 'Retry tracking' : 'Return to work';
  const endAction = universal ? '' : '<button class="end" id="end"><i></i><span>Hold to end session</span></button>';
  const until = universal
    ? `Reach <strong>${safe(targetTitle || 'the assigned target')}</strong> to unlock. If you abandon it, use the red GIVE UP action inside TranscendenceOS.`
    : 'Ending the focus session is the only way to disable GOD MODE.';
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Blocked by GOD MODE</title><style>
:root{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
*{box-sizing:border-box}html,body{width:100%;height:100%;margin:0;overflow:hidden;background:#08070d;color:#f6f3ff}
body{display:grid;place-items:center;background:radial-gradient(circle at 50% 36%,rgba(130,92,255,.16),transparent 32%),#08070d}
.shell{width:min(680px,calc(100vw - 48px));padding:52px;border:1px solid #292534;border-radius:26px;background:rgba(16,14,23,.98);box-shadow:0 30px 100px rgba(0,0,0,.62);text-align:center}
.bolt{width:66px;height:66px;margin:0 auto 24px;display:grid;place-items:center;color:#a58aff;font-size:52px;filter:drop-shadow(0 0 22px rgba(150,115,255,.48))}
.eyebrow{font-size:11px;letter-spacing:.24em;text-transform:uppercase;color:#a58aff;font-weight:800}
h1{margin:13px 0 10px;font-size:40px;letter-spacing:-.04em}p{margin:0 auto;color:#aaa5b5;font-size:16px;line-height:1.65;max-width:530px}
.blocked{margin:28px 0;padding:16px 18px;border:1px solid #2c2738;border-radius:14px;background:#0c0b11;text-align:left;display:flex;justify-content:space-between;gap:20px}
.blocked span{color:#817a8d;font-size:12px;text-transform:uppercase;letter-spacing:.1em}.blocked strong{font-size:14px;color:#e7e1f4;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.actions{display:flex;justify-content:center;gap:12px;margin-top:28px}.actions button{height:44px;padding:0 20px;border-radius:12px;border:1px solid #332d40;background:#17141f;color:#eee9f8;font-weight:750;cursor:pointer}
.actions .return{background:#8d6cff;border-color:#8d6cff;color:#0c0914}.end{position:relative;overflow:hidden}.end i{position:absolute;inset:0 auto 0 0;width:0;background:rgba(141,108,255,.22);pointer-events:none}
.hint{margin-top:18px;color:#686270;font-size:12px}
</style></head><body><main class="shell">
<div class="bolt">ϟ</div><div class="eyebrow">${eyebrow}</div><h1>${heading}</h1>
<p>${explanation}</p>
<div class="blocked"><span>${watcherUnavailable ? 'Safety status' : 'Blocked activity'}</span><strong>${watcherUnavailable ? 'Waiting for foreground tracking' : safe(context)}</strong></div>
<div class="actions"><button class="return" onclick="location.href='godmode://return'">${returnLabel}</button>${endAction}</div>
<div class="hint">${until}</div>
</main><script>
const button=document.getElementById('end');const fill=button?.querySelector('i');let timer;let started=0;
const cancel=()=>{clearInterval(timer);timer=undefined;started=0;fill.style.width='0'};
const begin=()=>{if(timer)return;started=Date.now();timer=setInterval(()=>{const progress=Math.min(1,(Date.now()-started)/3000);fill.style.width=(progress*100)+'%';if(progress>=1){cancel();location.href='godmode://end'}},30)};
if(button){button.addEventListener('pointerdown',begin);button.addEventListener('pointerup',cancel);button.addEventListener('pointerleave',cancel);button.addEventListener('pointercancel',cancel)}
</script></body></html>`;
}

module.exports = { createGodMode, blockerHtml };
