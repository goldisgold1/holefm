if (process.argv.includes('--self-calendar-worker')) {
  require('./calendar-worker.cjs');
} else {
// hole.fm desktop (owner 2026-10-12: "apps where we can open many windows at once, a different tray icon and window icon for each
// mode"). Each mode (Chatting, Generate, Marketing, Self Transcendence) opens in its own window with its own icon and its own
// taskbar group (a Windows app id per window) and a tray icon while it is open; one sign-in covers them all (one shared session).
// Tools (desktop) opens the full Hole AI app, whose file and ffmpeg tools stay on this computer. Team alerts show as Windows
// notifications (the server's /api/notifications, checked every 30 seconds while signed in).
const { app, BrowserWindow, Tray, Menu, nativeImage, shell, session, Notification, ipcMain, globalShortcut } = require('electron');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');

const { BASE, MODES, modeOf } = require('./modes.cjs');
const { createHuds, jsonStore } = require('./hud.cjs');
const migrate = require('./migrate.cjs');
const { createCalendarAgent } = require('./calendar-agent.cjs');
const { createGodMode } = require('./god-mode.cjs');
const { createReelsHud } = require('./reels-hud.cjs');
const ICONS = path.join(__dirname, 'build', 'icons');
const PARTITION = 'persist:holefm';

const windows = new Map();
const trays = new Map();
const trayMenus = new Map();
let mainTray;
let huds;
let calendarAgent;
let godMode;
let reelsHud;
const PRELOAD = path.join(__dirname, 'preload.cjs');
const SELF_ARG = `--holefm-self=${MODES.self.url}`;

// Windows reads taskbar / pinned-shortcut icons from disk and cannot look inside app.asar: the packaged app ships the
// .ico files next to it (extraResources "icons"), owner 2026-10-22 (blank taskbar and shortcut icons).
function shellIcon(name) { return app.isPackaged ? path.join(process.resourcesPath, 'icons', `${name}.ico`) : path.join(ICONS, `${name}.ico`); }
function icon(name) { return nativeImage.createFromPath(path.join(ICONS, `${name}.png`)); }

function open(mode) {
  const m = MODES[mode];
  if (!m) return;
  // Without a server address, Self falls back to Transcendence OS on this computer (local data).
  if (mode === 'self' && !m.url) { openSelf(); return; }
  if (!m.url) { new Notification({ title: 'hole.fm', body: `${m.label} is not on the server yet.` }).show(); return; }
  const existing = windows.get(mode);
  if (existing && !existing.isDestroyed()) { if (existing.isMinimized()) existing.restore(); existing.show(); existing.focus(); return existing; }
  const win = new BrowserWindow({
    width: 1440, height: 900, minWidth: 900, minHeight: 600, title: `hole.fm · ${m.label}`, icon: path.join(ICONS, `${mode}.png`),
    backgroundColor: '#141414', autoHideMenuBar: true, show: false,
    // Borderless (owner 2026-10-15: "make the app borderless so it's cool"): no title bar or frame, the page runs edge to edge;
    // Windows still draws its own minimize / maximize / close over the top-right corner, and a thin top strip drags the window.
    titleBarStyle: 'hidden', titleBarOverlay: { color: '#00000000', symbolColor: '#c9ccd1', height: TITLEBAR },
    webPreferences: { partition: PARTITION, contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false,
      ...(mode === 'self' ? { preload: PRELOAD, additionalArguments: [SELF_ARG] } : {}) }
  });
  // Its own taskbar button and icon on Windows (owner: "a different window icon for each"), and a relaunch that reopens this mode.
  if (process.platform === 'win32') win.setAppDetails({ appId: m.appId, appIconPath: shellIcon(mode), relaunchCommand: `"${process.execPath}" ${app.isPackaged ? '' : `"${__dirname}" `}--mode=${mode}`, relaunchDisplayName: `hole.fm ${m.label}` });
  win.once('ready-to-show', () => win.show());
  win.on('page-title-updated', e => { e.preventDefault(); });
  // A link to another mode opens that mode's window; other sites open in the browser.
  const route = (event, url) => {
    const target = modeOf(url);
    if (target && target !== mode) { event?.preventDefault?.(); open(target); return true; }
    if (!target && !/^about:/.test(url)) { event?.preventDefault?.(); shell.openExternal(url); return true; }
    return false;
  };
  win.webContents.on('will-navigate', (e, url) => route(e, url));
  win.webContents.setWindowOpenHandler(({ url }) => { const target = modeOf(url); if (target) { open(target); } else shell.openExternal(url); return { action: 'deny' }; });
  win.webContents.on('dom-ready', () => addDragStrip(win));
  win.loadURL(m.url);
  windows.set(mode, win);
  // A tray icon for each open mode (owner: "a different tray icon for each").
  const tray = new Tray(icon(mode).resize({ width: 16, height: 16 }));
  tray.setToolTip(`hole.fm · ${m.label}`);
  tray.on('click', () => open(mode));
  const menu = () => Menu.buildFromTemplate([{ label: `Show ${m.label}`, click: () => open(mode) }, { label: 'Reload', click: () => win.reload() },
    ...(mode === 'self' ? [{ type: 'separator' }, ...hudMenu()] : []), { type: 'separator' }, { label: `Close ${m.label}`, click: () => win.close() }]);
  tray.setContextMenu(menu());
  trayMenus.set(mode, menu);
  trays.set(mode, tray);
  win.on('closed', () => { windows.delete(mode); trays.get(mode)?.destroy(); trays.delete(mode); trayMenus.delete(mode); });
  return win;
}

// ── Self Transcendence HUDs (hud.cjs) ──
// The same keys as the Transcendence OS desktop app (owner 2026-10-15: "Ctrl+Alt+F and Ctrl+Alt+T rarely work"). Windows gives a
// shortcut to whichever app registers it first, so while the old app runs it keeps them: we say so once and keep trying.
const HUD_SHORTCUTS = {
  'Control+Alt+F': () => huds.toggleHud(),
  'Control+Alt+T': () => (huds.state().timer ? huds.hideTimer() : huds.showTimer()),
  'Control+Alt+C': () => huds.toggleClickThrough(),
  'Control+Alt+X': () => huds.hideHud()
};
let shortcutWarned = false;
function registerHudShortcuts() {
  const taken = Object.entries(HUD_SHORTCUTS).filter(([keys, run]) => !globalShortcut.isRegistered(keys) && !globalShortcut.register(keys, run)).map(([keys]) => keys);
  if (taken.length && !shortcutWarned) {
    shortcutWarned = true;
    new Notification({ title: 'hole.fm HUD shortcuts', body: `${taken.join(', ').replace(/Control/g, 'Ctrl')} ${taken.length === 1 ? 'is' : 'are'} used by another app (usually Transcendence OS on this computer). Quit it from its tray icon and hole.fm takes them within 30 seconds.` }).show();
  }
  if (!taken.length) shortcutWarned = false;
}
function hudMenu() {
  const s = huds?.state() ?? {};
  return [
    { label: s.hud ? 'Hide Focus HUD (Ctrl+Alt+F)' : 'Show Focus HUD (Ctrl+Alt+F)', click: () => huds.toggleHud() },
    { label: s.timer ? 'Hide Timer Widget (Ctrl+Alt+T)' : 'Show Timer Widget (Ctrl+Alt+T)', click: () => (s.timer ? huds.hideTimer() : huds.showTimer()) },
    { label: 'HUD Map', click: () => huds.showMap() },
    { label: 'Click-through HUD (Ctrl+Alt+C)', type: 'checkbox', checked: Boolean(s.clickThrough), click: () => huds.toggleClickThrough() }
  ];
}
function buildMainMenu() {
  if (!mainTray) return;
  mainTray.setContextMenu(Menu.buildFromTemplate([
    ...Object.entries(MODES).map(([k, m]) => ({ label: m.label, enabled: !!m.url, click: () => open(k) })),
    { type: 'separator' },
    ...(MODES.self.url ? hudMenu() : []),
    { label: 'Reels Factory HUD (Ctrl+Alt+R)', click: () => reelsHud?.toggle() },
    { type: 'separator' },
    { label: 'Tools (desktop)', click: openTools },
    { label: 'Transcendence OS (this computer)', click: openSelf },
    ...(MODES.self.url ? [{ label: "Move this computer's Self data to my account…", click: openMigration }] : []),
    { type: 'separator' },
    { label: 'Quit hole.fm', click: () => app.quit() }
  ]));
}
/** Self → Settings with the "bring your data from this computer" step open. */
function openMigration() {
  const win = open('self');
  const target = `${MODES.self.url.replace(/\/$/, '')}/#/settings?migrate=1`;
  if (win && !win.isDestroyed()) win.loadURL(target);
}

/** HUD actions from a Self page; anything else (or another site) is refused. */
function shellIpc() {
  let selfOrigin = '';
  try { selfOrigin = new URL(MODES.self.url).origin; } catch { return; }
  const fromSelf = event => { try { return new URL(event.sender.getURL()).origin === selfOrigin; } catch { return false; } };
  const handle = (channel, fn) => ipcMain.handle(`holefm-shell:${channel}`, (event, ...args) => {
    if (!fromSelf(event)) throw new Error('Not allowed');
    return fn(event, ...args);
  });
  handle('hud:show', () => { huds.showHud(true); });
  handle('hud:hide', event => { huds.hideFrom(event.sender); });
  handle('hud:toggle-click-through', () => huds.toggleClickThrough());
  handle('hud:fit', (event, size) => huds.fit(event.sender, size));
  handle('hud:preferences', (_event, preferences) => { huds.setPreferences(preferences); });
  handle('map:show', () => { huds.showMap(); });
  handle('map:hide', () => { huds.hideMap(); });
  handle('timer:show', () => { huds.showTimer(); });
  handle('timer:hide', () => { huds.hideTimer(); });
  handle('migrate:info', () => migrate.info());
  handle('migrate:snapshot', () => migrate.snapshot());
  handle('calendar:info', () => calendarAgent.info());
  handle('calendar:connect', () => calendarAgent.connect());
  handle('calendar:import-credentials', event => calendarAgent.importCredentials(BrowserWindow.fromWebContents(event.sender)));
}

// ── Borderless windows ──
const TITLEBAR = 30;
/** A thin invisible strip along the top edge that drags the window (double-click maximizes), clear of the window buttons. */
function addDragStrip(win) {
  win.webContents.executeJavaScript(`(() => {
    if (document.getElementById('holefm-drag')) return;
    const strip = document.createElement('div');
    strip.id = 'holefm-drag';
    strip.setAttribute('aria-hidden', 'true');
    strip.style.cssText = 'position:fixed;top:0;left:0;right:140px;height:8px;z-index:2147483647;-webkit-app-region:drag;app-region:drag';
    document.documentElement.appendChild(strip);
  })()`).catch(() => {});
}

/** The full Hole AI app (its file, ffmpeg and Python tools run on this computer). */
function openTools() {
  const candidates = [
    process.env.HOLEFM_TOOLS_EXE,
    path.join(process.env.LOCALAPPDATA || '', 'Programs', 'hole-ai-desktop', 'HoleA.I.exe'),
    path.join(app.getPath('documents'), 'Hole AI', 'release', 'win-unpacked', 'HoleA.I.exe')
  ].filter(Boolean);
  const exe = candidates.find(p => fs.existsSync(p));
  if (!exe) { new Notification({ title: 'hole.fm', body: 'The desktop tools are not installed on this computer.' }).show(); return; }
  spawn(exe, [], { detached: true, stdio: 'ignore' }).unref();
}

/** Self Transcendence: the Transcendence OS app on this computer, with its own private data. */
function openSelf() {
  const candidates = [
    process.env.HOLEFM_SELF_EXE,
    path.join(process.env.ProgramFiles || 'C:\\Program Files', 'TranscendenceOS', 'TranscendenceOS.exe'),
    path.join(process.env.LOCALAPPDATA || '', 'Programs', 'TranscendenceOS', 'TranscendenceOS.exe')
  ].filter(Boolean);
  const exe = candidates.find(p => fs.existsSync(p));
  if (!exe) { new Notification({ title: 'hole.fm', body: 'Transcendence OS is not installed on this computer.' }).show(); return; }
  spawn(exe, [], { detached: true, stdio: 'ignore' }).unref();
}

// ── Team alerts as Windows notifications ──
const seenFile = () => path.join(app.getPath('userData'), 'seen-alerts.json');
let seen = new Set();
async function checkAlerts() {
  try {
    const res = await session.fromPartition(PARTITION).fetch(`${BASE}/api/notifications`, { headers: { accept: 'application/json' } });
    if (!res.ok) return;
    const list = await res.json();
    if (!Array.isArray(list)) return;
    const first = seen.size === 0;
    for (const n of list.slice(0, 30)) {
      if (!n?.id || seen.has(n.id)) continue;
      seen.add(n.id);
      if (first || n.read) continue; // never a burst of old ones on start
      const toast = new Notification({ title: titleOf(n.type), body: `${n.fan || 'A fan'} · open the chat`, icon: path.join(ICONS, 'chatting.png') });
      toast.on('click', () => open('chatting'));
      toast.show();
    }
    fs.writeFileSync(seenFile(), JSON.stringify([...seen].slice(-500)));
  } catch { /* offline or signed out: try again later */ }
}
const TITLES = { whale: 'A whale is waiting', complaint: 'A fan is unhappy', custom_request: 'Custom request', service: 'Service request', refund: 'Refund asked', safety: 'Safety check needed', reply_review: 'A reply needs your OK', payment: 'Payment to review', spam: 'Possible spam' };
const titleOf = t => TITLES[t] || 'hole.fm';

// ── App ──
if (!app.requestSingleInstanceLock()) app.quit();
else {
  const wanted = argv => (argv.find(a => a.startsWith('--mode=')) || '--mode=chatting').slice(7);
  const launch = argv => {
    if (argv.includes('--calendar-check')) {
      fs.writeFileSync(path.join(app.getPath('userData'), 'calendar-health.json'), JSON.stringify(calendarAgent?.info() ?? { available: false }));
      return;
    }
    // --reels-hud: Ctrl+Alt+R from dot-claude-bridge/tools/hud_hotkey.py (the Reels Factory board, signed in here).
    if (argv.includes('--reels-hud')) { reelsHud?.toggle(); return; }
    if (argv.includes('--hud')) huds?.showHud(true); else if (argv.includes('--timer-widget')) huds?.showTimer(); else open(wanted(argv));
    if (argv.includes('--connect-calendar')) calendarAgent?.requestExisting();
  };
  app.on('second-instance', (_e, argv) => launch(argv));
  app.on('will-quit', () => { reelsHud?.close(); godMode?.stop(); calendarAgent?.stop(); globalShortcut.unregisterAll(); huds?.closeAll(); });
  // A hidden boot check (npm run smoke): load Chatting without showing anything, print what loaded, quit.
  if (process.argv.includes('--smoke')) {
    app.whenReady().then(() => {
      const w = new BrowserWindow({ show: false, webPreferences: { partition: PARTITION, sandbox: true, contextIsolation: true } });
      const done = code => { console.log('SMOKE', code, w.webContents.getURL(), w.webContents.getTitle()); app.exit(code); };
      w.webContents.once('did-finish-load', () => setTimeout(() => done(0), 1500));
      w.webContents.once('did-fail-load', (_e, c, d) => { console.log('SMOKE fail', c, d); app.exit(1); });
      w.loadURL(MODES.chatting.url); setTimeout(() => done(2), 25000);
    });
  } else
  app.whenReady().then(() => {
    if (process.platform === 'win32') app.setAppUserModelId('fm.hole.desktop');
    try { seen = new Set(JSON.parse(fs.readFileSync(seenFile(), 'utf8'))); } catch {}
    mainTray = new Tray(nativeImage.createFromPath(path.join(ICONS, 'tray.png')));
    mainTray.setToolTip('hole.fm');
    reelsHud = createReelsHud({ base: BASE, partition: PARTITION, icon: path.join(ICONS, 'marketing.png'),
      onSignIn: () => { open('chatting'); new Notification({ title: 'hole.fm', body: 'Sign in to hole.fm in this window, then press Ctrl+Alt+R again.' }).show(); } });
    if (MODES.self.url) {
      calendarAgent = createCalendarAgent({ selfUrl: MODES.self.url, partition: PARTITION });
      huds = createHuds({ selfUrl: MODES.self.url, partition: PARTITION, preload: PRELOAD, store: jsonStore(path.join(app.getPath('userData'), 'hud-windows.json')),
        onSignIn: () => { open('self'); new Notification({ title: 'hole.fm', body: 'Sign in to Self in this window, then press the HUD shortcut again.' }).show(); },
        onChange: () => { buildMainMenu(); const tray = trays.get('self'), menu = trayMenus.get('self'); if (tray && menu) tray.setContextMenu(menu()); } });
      shellIpc();
      // God Mode for Self on the server: watcher + blocker here, state and decisions on the server (god-mode.cjs).
      godMode = createGodMode({ selfUrl: MODES.self.url, partition: PARTITION, preload: PRELOAD, selfArg: SELF_ARG, showSelf: () => open('self') });
      godMode.start();
      registerHudShortcuts();
      setInterval(registerHudShortcuts, 30_000); // the old Transcendence OS app may hold them; take them once it closes
    }
    buildMainMenu();
    mainTray.on('click', () => open('chatting'));
    launch(process.argv);
    setInterval(checkAlerts, 30_000); setTimeout(checkAlerts, 5_000);
  });
  // Closing every window keeps hole.fm in the tray (alerts keep coming); Quit is in the tray menu.
  app.on('window-all-closed', e => { e.preventDefault?.(); });
}
}
