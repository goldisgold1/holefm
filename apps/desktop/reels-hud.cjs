// Reels Factory HUD in the hole.fm desktop app (owner 2026-10-21: the Ctrl+Alt+R HUD kept asking to sign in). The board at
// /bridge/jobs/hud used to open as a Chrome app window, whose HoleAI sign-in (24 hours) lapsed whenever Chrome was not used for a
// day. Here it opens in the app's own signed-in session (the same partition as every hole.fm window), always on top. Ctrl+Alt+R
// is still caught by dot-claude-bridge/tools/hud_hotkey.py, which now hands the press to this app (`hole.fm.exe --reels-hud`).
const { BrowserWindow, screen } = require('electron');

function createReelsHud({ base, partition, icon, onSignIn = () => {} }) {
  const URL_ = `${base.replace(/\/$/, '')}/bridge/jobs/hud`;
  let win;
  const usable = () => (win && !win.isDestroyed() ? win : undefined);

  function bounds() {
    const a = screen.getPrimaryDisplay().workArea;
    const width = Math.min(1500, Math.round(a.width * 0.9)), height = Math.min(900, Math.round(a.height * 0.9));
    return { width, height, x: a.x + Math.round((a.width - width) / 2), y: a.y + Math.max(12, Math.round((a.height - height) / 2) - 10) };
  }

  function reveal(w) {
    if (w.isMinimized()) w.restore();
    w.setAlwaysOnTop(true, 'screen-saver'); // Windows can demote it after sleep or full screen: reassert every time
    w.show(); w.focus(); w.moveTop();
  }

  function show() {
    const existing = usable();
    if (existing) { reveal(existing); return existing; }
    win = new BrowserWindow({ ...bounds(), minWidth: 720, minHeight: 480, title: 'Reels Factory HUD', icon,
      backgroundColor: '#141414', autoHideMenuBar: true, show: false, alwaysOnTop: true,
      titleBarStyle: 'hidden', titleBarOverlay: { color: '#00000000', symbolColor: '#c9ccd1', height: 30 },
      webPreferences: { partition, contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false, backgroundThrottling: false } });
    win.on('page-title-updated', e => e.preventDefault());
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    win.webContents.on('before-input-event', (e, input) => { if (input.key === 'Escape' && input.type === 'keyDown') { e.preventDefault(); hide(); } });
    // Signed out: the bridge answers 403 with "Sign in to the hole.fm dashboard". Sign in in a normal hole.fm window instead.
    win.webContents.on('did-navigate', (_e, _url, code) => { if (code === 401 || code === 403) { const w = usable(); if (w) w.destroy(); onSignIn(); } });
    win.on('closed', () => { win = undefined; });
    win.once('ready-to-show', () => reveal(win));
    win.loadURL(URL_);
    return win;
  }

  function hide() { const w = usable(); if (w) w.hide(); }

  /** Ctrl+Alt+R: open it, bring it to the front, or hide it when it is already in front. */
  function toggle() {
    const w = usable();
    if (!w) return show();
    if (w.isVisible() && !w.isMinimized() && w.isFocused()) { w.hide(); return w; }
    reveal(w); return w;
  }

  return { show, hide, toggle, close: () => { const w = usable(); if (w) w.destroy(); } };
}

module.exports = { createReelsHud };
