// Self Transcendence HUDs in the hole.fm desktop app (owner 2026-10-15: "include the HUD features into the apps; open Chatting,
// Marketing, Generate, Self at the same time along with the HUDs"). The HUD, HUD map and timer widget are the Self web app's own
// pages (#/hud, #/hud-map, #/hud?standaloneTimer=1) from the server, signed in with the same session, in floating always-on-top
// windows. Their data (timer, goals, KPIs) is the person's server workspace; only the windows live here. Sizing comes from
// Transcendence's own geometry (hud-geometry.cjs, generated from its source) and follows its desktop app's window rules.
const { BrowserWindow, screen } = require('electron');
const path = require('path');
const fs = require('fs');
const G = require('./hud-geometry.cjs');

function createHuds({ selfUrl, partition, preload, store, onChange = () => {}, onSignIn = () => {} }) {
  let hud, map, timer;
  let mode = 'compact', scale = 1, clickThrough = false;
  const usable = w => (w && !w.isDestroyed() ? w : undefined);
  // The HUD pages get the same bridge as the Self window (the preload only answers on the Self address).
  const prefs = { webPreferences: { partition, preload, additionalArguments: [`--holefm-self=${selfUrl}`], contextIsolation: true, sandbox: true, nodeIntegration: false, backgroundThrottling: false, autoplayPolicy: 'no-user-gesture-required', spellcheck: false } };
  const url = hash => `${selfUrl.replace(/\/$/, '')}/#${hash}`;

  // ── Remembered bounds (this computer only) ──
  const read = key => { const v = store.get(key); return v && [v.x, v.y, v.width, v.height].every(n => Number.isFinite(n)) && v.width > 0 && v.height > 0 ? v : undefined; };
  const clamp = (bounds, m, s = scale) => {
    const geo = G.HUD_WINDOW_GEOMETRY[m], size = G.scaledHudSize(m, s), lim = G.scaledHudLimits(m, s);
    const c = { ...bounds,
      width: geo.resizable ? Math.max(lim.minWidth, Math.min(lim.maxWidth, Math.round(bounds.width))) : size.width,
      height: geo.resizable || m === 'compact' || m === 'timer' ? Math.max(lim.minHeight, Math.min(lim.maxHeight, Math.round(bounds.height))) : size.height };
    const visible = screen.getAllDisplays().some(({ workArea: a }) =>
      Math.min(c.x + c.width, a.x + a.width) - Math.max(c.x, a.x) >= 60 && Math.min(c.y + c.height, a.y + a.height) - Math.max(c.y, a.y) >= 50);
    return G.clampHudBoundsToWorkArea(c, m, s, (visible ? screen.getDisplayMatching(c) : screen.getPrimaryDisplay()).workArea);
  };
  const defaults = (m, s = scale) => { const a = screen.getPrimaryDisplay().workArea;
    return clamp(G.hudBoundsFromTopRight(m, s, { right: a.x + a.width - (m === 'timer' ? 4 : 18), top: a.y + (m === 'timer' ? 0 : 64) }), m, s); };
  const restored = (m, s, anchor) => {
    const stored = read(`hud.${m}`), storedScale = store.get(`hud.${m}.scale`);
    if (stored && Number.isFinite(storedScale) && Math.abs(storedScale - s) < 0.001) return clamp(stored, m, s);
    const prior = stored || anchor;
    return prior ? clamp(G.hudBoundsFromTopRight(m, s, { right: prior.x + prior.width, top: prior.y }), m, s) : defaults(m, s);
  };
  const save = () => { const w = usable(hud); if (!w || w.isMinimized()) return; store.set(`hud.${mode}`, w.getBounds()); store.set(`hud.${mode}.scale`, scale); };
  const minSize = (m, b) => { const g = G.HUD_WINDOW_GEOMETRY[m]; return g.resizable ? { width: Math.min(g.minWidth, b.width), height: Math.min(g.minHeight, b.height) } : { width: b.width, height: b.height }; };
  const configure = (w, m, b, animate) => {
    const geo = G.HUD_WINDOW_GEOMETRY[m], min = minSize(m, b), lim = G.scaledHudLimits(m, m === 'timer' ? 1 : scale), cur = w.getBounds();
    w.setResizable(true); w.setMinimumSize(1, 1);
    w.setMaximumSize(Math.max(cur.width, b.width, lim.maxWidth), Math.max(cur.height, b.height, lim.maxHeight));
    w.setBounds(b, animate);
    w.setMinimumSize(min.width, min.height); w.setMaximumSize(Math.max(min.width, lim.maxWidth), Math.max(min.height, lim.maxHeight));
    w.setResizable(geo.resizable);
  };
  const selfOrigin = new URL(selfUrl).origin;
  const floating = (w, hide) => {
    // Not signed in yet: Self sends the page to the HoleAI login, which has no place in a tiny HUD. Close it and open the main
    // Self window to sign in there; the HUD works on the next press.
    w.webContents.on('did-navigate', (_e, url) => { try { if (new URL(url).origin !== selfOrigin && !w.isDestroyed()) { w.destroy(); onSignIn(); } } catch { /* keep it */ } });
    w.on('show', () => w.setAlwaysOnTop(true, 'screen-saver'));
    w.webContents.on('before-input-event', (e, input) => { if (input.key === 'Escape' || ((input.control || input.meta) && input.key.toLowerCase() === 'w')) { e.preventDefault(); hide(); } });
    w.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  };
  const reveal = (w, focus) => {
    if (w.isMinimized()) w.restore();
    w.webContents.setBackgroundThrottling(false);
    w.setAlwaysOnTop(true, 'screen-saver'); // Windows can demote it after sleep or full screen: reassert every time
    if (focus) { w.show(); w.focus(); } else w.showInactive();
    w.moveTop();
  };

  // ── Focus HUD ──
  function showHud(focus = true) {
    const existing = usable(hud);
    if (existing) { reveal(existing, focus); onChange(); return; }
    const b = restored(mode, scale), geo = G.HUD_WINDOW_GEOMETRY[mode], min = minSize(mode, b), lim = G.scaledHudLimits(mode, scale);
    hud = new BrowserWindow({ ...b, minWidth: min.width, minHeight: min.height, maxWidth: Math.max(min.width, lim.maxWidth), maxHeight: Math.max(min.height, lim.maxHeight),
      frame: false, transparent: true, resizable: geo.resizable, alwaysOnTop: true, skipTaskbar: true, hasShadow: false, backgroundColor: '#00000000', show: false, ...prefs });
    hud.setIgnoreMouseEvents(clickThrough, { forward: true });
    let timerId;
    const queueSave = () => { clearTimeout(timerId); timerId = setTimeout(save, 150); };
    hud.on('move', queueSave); hud.on('resize', queueSave); hud.on('blur', save); hud.on('hide', save);
    hud.on('closed', () => { hud = undefined; onChange(); });
    floating(hud, hideHud);
    hud.once('ready-to-show', () => reveal(hud, focus));
    hud.loadURL(url('/hud'));
    onChange();
  }
  function hideHud() { const w = usable(hud); if (w) { save(); w.webContents.setBackgroundThrottling(true); w.hide(); onChange(); } }
  function toggleHud() { usable(hud)?.isVisible() ? hideHud() : showHud(false); }

  /** The HUD's mode or size setting changed in Self (saved on the server): resize the window to match. */
  function setPreferences(p) {
    const nextMode = G.isHudMode(p?.mode) ? p.mode : mode, nextScale = G.normalizeHudWindowScale(p?.windowScale, scale);
    if (nextMode === mode && Math.abs(nextScale - scale) < 0.001) return;
    const w = usable(hud), current = w?.getBounds();
    if (w) save();
    mode = nextMode; scale = nextScale; store.set('hud.mode', mode); store.set('hud.windowScale', scale);
    if (!w) return;
    configure(w, mode, restored(mode, scale, current), true); save();
  }

  /** The HUD page measured its content: fit the window's height (never its width) from the top-right corner. */
  function fit(sender, size) {
    const isTimer = usable(timer)?.webContents === sender;
    const w = isTimer ? usable(timer) : usable(hud);
    const m = isTimer ? 'timer' : mode, s = isTimer ? 1 : scale;
    if (!w || w.webContents !== sender) return { applied: false, mode };
    const current = w.getBounds();
    if (!size || !G.isHudMode(size.mode) || size.mode !== m || !Number.isFinite(size.windowScale)
      || Math.abs(G.normalizeHudWindowScale(size.windowScale) - s) >= 0.001 || !G.isHudContentMeasurement(size)) return { applied: false, mode: m, bounds: current };
    const fitted = G.fitHudBoundsFromTopRight(m, s, { ...size, width: current.width / s }, { right: current.x + current.width, top: current.y }, screen.getDisplayMatching(current).workArea);
    if (['x', 'y', 'width', 'height'].every(k => Math.abs(fitted[k] - current[k]) <= 1)) return { applied: false, mode: m, bounds: current };
    configure(w, m, fitted, false);
    if (isTimer) store.set('hud.timerWidget', w.getBounds()); else save();
    return { applied: true, mode: m, bounds: w.getBounds() };
  }

  function toggleClickThrough() {
    clickThrough = !clickThrough;
    const w = usable(hud);
    if (w) { w.setIgnoreMouseEvents(clickThrough, { forward: true }); w.webContents.send('holefm-shell:click-through', clickThrough); }
    onChange();
    return clickThrough;
  }

  // ── HUD map ──
  function showMap() {
    const existing = usable(map);
    if (existing) { existing.show(); existing.focus(); return; }
    const a = screen.getDisplayMatching(usable(hud)?.getBounds() ?? screen.getPrimaryDisplay().workArea).workArea;
    const width = Math.max(640, Math.min(1560, a.width - 32)), height = Math.max(520, Math.min(980, a.height - 32));
    map = new BrowserWindow({ x: a.x + Math.round((a.width - width) / 2), y: a.y + Math.round((a.height - height) / 2), width, height,
      minWidth: Math.min(640, width), minHeight: Math.min(520, height), parent: usable(hud), frame: false, resizable: true, show: false,
      alwaysOnTop: true, skipTaskbar: true, backgroundColor: '#0d0c12', ...prefs });
    map.setAlwaysOnTop(true, 'screen-saver');
    map.on('closed', () => { map = undefined; });
    floating(map, hideMap);
    map.once('ready-to-show', () => { const w = usable(map); if (w) { w.show(); w.focus(); } });
    map.loadURL(url('/hud-map'));
  }
  function hideMap() { usable(map)?.close(); const h = usable(hud); if (h?.isVisible()) h.focus(); }

  // ── Timer widget ──
  function showTimer() {
    const existing = usable(timer);
    if (existing) { reveal(existing, false); onChange(); return; }
    const a = screen.getPrimaryDisplay().workArea;
    const stored = read('hud.timerWidget') ?? G.hudBoundsFromTopRight('timer', 1, { right: a.x + a.width - 4, top: a.y });
    const b = G.clampHudBoundsToWorkArea({ ...stored, width: G.HUD_WINDOW_GEOMETRY.timer.width, height: 40 }, 'timer', 1, a);
    const lim = G.scaledHudLimits('timer', 1);
    timer = new BrowserWindow({ ...b, minWidth: lim.minWidth, minHeight: lim.minHeight, maxWidth: lim.maxWidth, maxHeight: lim.maxHeight,
      frame: false, transparent: true, resizable: false, alwaysOnTop: true, skipTaskbar: true, hasShadow: false, backgroundColor: '#00000000', show: false, ...prefs });
    timer.on('move', () => { const w = usable(timer); if (w) store.set('hud.timerWidget', { ...w.getBounds(), width: G.HUD_WINDOW_GEOMETRY.timer.width, height: 40 }); });
    timer.on('closed', () => { timer = undefined; onChange(); });
    floating(timer, hideTimer);
    timer.once('ready-to-show', () => reveal(timer, false));
    timer.loadURL(url('/hud?standaloneTimer=1'));
    onChange();
  }
  function hideTimer() { usable(timer)?.close(); onChange(); }

  mode = G.isHudMode(store.get('hud.mode')) ? store.get('hud.mode') : 'compact';
  scale = G.normalizeHudWindowScale(store.get('hud.windowScale'));
  const owns = sender => [hud, map, timer].some(w => usable(w)?.webContents === sender);
  return {
    showHud, hideHud, toggleHud, setPreferences, fit, toggleClickThrough, showMap, hideMap, showTimer, hideTimer, owns,
    state: () => ({ hud: Boolean(usable(hud)?.isVisible()), timer: Boolean(usable(timer)), clickThrough }),
    /** Hide whichever HUD surface asked (Escape / the HUD's own close button). */
    hideFrom: sender => { if (usable(timer)?.webContents === sender) hideTimer(); else if (usable(map)?.webContents === sender) hideMap(); else hideHud(); },
    closeAll: () => { save(); [hud, map, timer].forEach(w => usable(w)?.destroy()); }
  };
}

/** A tiny JSON store in the app's data folder (window positions only). */
function jsonStore(file) {
  let data = {};
  try { data = JSON.parse(fs.readFileSync(file, 'utf8')); } catch { /* first run */ }
  let timer;
  return { get: k => data[k], set: (k, v) => { data[k] = v; clearTimeout(timer); timer = setTimeout(() => { try { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, JSON.stringify(data)); } catch { /* best effort */ } }, 200); } };
}

module.exports = { createHuds, jsonStore };
