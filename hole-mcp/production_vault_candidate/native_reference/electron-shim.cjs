// Electron, as the Hole AI desktop app's main process (main.js) sees it when it runs on the HoleAI server for Generate → Tools.
// Its ipcMain handlers run unchanged; windows, trays and menus do nothing; app paths point into the Generate workspace; file
// dialogs are answered by the browser (the page picks and uploads the files, then the call is repeated with them).
const path = require('path');
const fs = require('fs');
const crypto = require('crypto');
const { AsyncLocalStorage } = require('async_hooks');

/** Anything not modelled here: callable, chainable, never thenable, empty when printed. */
function stub(name = 'stub') {
  const fn = function () { return proxy; };
  const proxy = new Proxy(fn, {
    get(_t, key) {
      if (key === 'then') return undefined;
      if (key === Symbol.toPrimitive) return () => '';
      if (key === 'toString' || key === 'valueOf') return () => '';
      if (key === 'isDestroyed') return () => false;
      return proxy;
    },
    apply() { return proxy; },
    construct() { return proxy; }
  });
  return proxy;
}

/** A dialog the page has to answer: the host returns it to the page (HTTP 409) and the page repeats the call with the choice. */
class DialogNeeded extends Error {
  constructor(spec) { super('A file choice is needed'); this.dialog = spec; }
}

module.exports = function createElectron({ appDir, workspace, broadcast, secret }) {
  const handlers = new Map();
  const listeners = new Map();
  const dialogChoice = new AsyncLocalStorage();
  const paths = {
    home: path.join(workspace, 'home'), appData: path.join(workspace, 'userData'), userData: path.join(workspace, 'userData'),
    sessionData: path.join(workspace, 'userData'), temp: path.join(workspace, 'temp'), exe: process.execPath, module: process.execPath,
    desktop: path.join(workspace, 'desktop'), documents: path.join(workspace, 'documents'), downloads: path.join(workspace, 'downloads'),
    music: path.join(workspace, 'music'), pictures: path.join(workspace, 'pictures'), videos: path.join(workspace, 'videos'),
    logs: path.join(workspace, 'userData', 'logs'), crashDumps: path.join(workspace, 'temp')
  };
  for (const dir of Object.values(paths)) if (dir.startsWith(workspace)) fs.mkdirSync(dir, { recursive: true });

  const webContents = {
    id: 1,
    send: (channel, ...args) => broadcast(channel, args),
    isDestroyed: () => false, isLoading: () => false, getURL: () => '', getTitle: () => 'HoleA.I',
    on() { return webContents; }, once() { return webContents; }, removeListener() { return webContents; },
    executeJavaScript: async () => undefined, openDevTools() {}, closeDevTools() {}, setWindowOpenHandler() {},
    loadURL: async () => {}, reload() {}, focus() {}, setZoomFactor() {}, getZoomFactor: () => 1, setAudioMuted() {},
    session: stub('session'), debugger: stub('debugger'), ipc: stub('ipc')
  };

  class BrowserWindow {
    constructor() { this.webContents = webContents; this.id = 1; }
    static getAllWindows() { return []; }
    static getFocusedWindow() { return null; }
    static fromWebContents() { return null; }
    loadURL() { return Promise.resolve(); } loadFile() { return Promise.resolve(); }
    on() { return this; } once() { return this; } removeListener() { return this; } removeAllListeners() { return this; }
    show() {} showInactive() {} hide() {} close() {} destroy() {} focus() {} blur() {} minimize() {} maximize() {} restore() {}
    isDestroyed() { return false; } isVisible() { return false; } isMinimized() { return false; } isFocused() { return false; }
    setBounds() {} getBounds() { return { x: 0, y: 0, width: 1280, height: 800 }; } setPosition() {} setSize() {} getSize() { return [1280, 800]; }
    setAlwaysOnTop() {} setIgnoreMouseEvents() {} setMenu() {} setMenuBarVisibility() {} setTitle() {} setIcon() {} setSkipTaskbar() {}
    setProgressBar() {} flashFrame() {} setOpacity() {} center() {} moveTop() {} setVisibleOnAllWorkspaces() {} setContentProtection() {}
  }

  const app = {
    isPackaged: false, name: 'HoleA.I', commandLine: stub('commandLine'), dock: stub('dock'),
    getPath: (name) => paths[name] || path.join(workspace, String(name)),
    setPath: (name, value) => { paths[name] = value; },
    getAppPath: () => appDir, getVersion: () => '1.4.30', getName: () => 'HoleA.I', getLocale: () => 'en-US',
    // Never ready: the desktop app's start-up (windows, supervisor, scheduled reels, background automations) does not run on the
    // server; only the handlers registered when main.js loads answer the page.
    whenReady: () => new Promise(() => {}), isReady: () => false,
    requestSingleInstanceLock: () => true, releaseSingleInstanceLock() {}, hasSingleInstanceLock: () => true,
    on() { return app; }, once() { return app; }, quit() {}, exit() {}, relaunch() {}, focus() {},
    setAppUserModelId() {}, setLoginItemSettings() {}, getLoginItemSettings: () => ({ openAtLogin: false }),
    disableHardwareAcceleration() {}, setAboutPanelOptions() {}, getGPUFeatureStatus: () => ({})
  };

  const ipcMain = {
    handle: (channel, fn) => { handlers.set(channel, fn); },
    handleOnce: (channel, fn) => { handlers.set(channel, fn); },
    removeHandler: (channel) => { handlers.delete(channel); },
    on: (channel, fn) => { if (!listeners.has(channel)) listeners.set(channel, []); listeners.get(channel).push(fn); return ipcMain; },
    once: (channel, fn) => ipcMain.on(channel, fn),
    removeListener: (channel, fn) => { listeners.set(channel, (listeners.get(channel) || []).filter(f => f !== fn)); return ipcMain; },
    removeAllListeners: (channel) => { if (channel) listeners.delete(channel); else listeners.clear(); return ipcMain; }
  };

  // Dialogs: an open dialog is answered by the page; a save dialog lands in the workspace downloads folder.
  const openDialog = async (...args) => {
    const opts = (args.length > 1 ? args[1] : args[0]) || {};
    const choice = dialogChoice.getStore();
    if (choice) return { canceled: !!choice.canceled, filePaths: choice.filePaths || [] };
    throw new DialogNeeded({ kind: 'open', title: opts.title || '', properties: opts.properties || ['openFile'], filters: opts.filters || [], defaultPath: opts.defaultPath || '' });
  };
  const saveDialog = async (...args) => {
    const opts = (args.length > 1 ? args[1] : args[0]) || {};
    const base = path.basename(String(opts.defaultPath || 'download')).replace(/[^\w.\- ()]+/g, '_') || 'download';
    return { canceled: false, filePath: path.join(paths.downloads, base) };
  };
  const dialog = {
    showOpenDialog: openDialog,
    showOpenDialogSync: () => { throw new DialogNeeded({ kind: 'open', properties: ['openFile'] }); },
    showSaveDialog: saveDialog,
    showSaveDialogSync: (...a) => path.join(paths.downloads, path.basename(String(((a.length > 1 ? a[1] : a[0]) || {}).defaultPath || 'download'))),
    showMessageBox: async (...a) => { const o = (a.length > 1 ? a[1] : a[0]) || {}; broadcast('holeai-web-message', [{ title: o.title || '', message: o.message || '', detail: o.detail || '' }]); return { response: 0, checkboxChecked: false }; },
    showMessageBoxSync: () => 0,
    showErrorBox: (title, content) => broadcast('holeai-web-message', [{ title, message: content }])
  };

  // Saved API keys (OpenAI, Gemini, ElevenLabs, aio.fm) are sealed with the host's secret instead of the OS keychain.
  const key = crypto.createHash('sha256').update(String(secret || 'holeai-tools')).digest();
  const safeStorage = {
    isEncryptionAvailable: () => true,
    encryptString: (text) => { const iv = crypto.randomBytes(12); const c = crypto.createCipheriv('aes-256-gcm', key, iv); const body = Buffer.concat([c.update(String(text), 'utf8'), c.final()]); return Buffer.concat([iv, c.getAuthTag(), body]); },
    decryptString: (buf) => { const b = Buffer.from(buf); const d = crypto.createDecipheriv('aes-256-gcm', key, b.subarray(0, 12)); d.setAuthTag(b.subarray(12, 28)); return Buffer.concat([d.update(b.subarray(28)), d.final()]).toString('utf8'); }
  };

  const shell = {
    openExternal: async (url) => { broadcast('holeai-web-open', [{ url: String(url) }]); },
    openPath: async (p) => { broadcast('holeai-web-open', [{ path: String(p) }]); return ''; },
    showItemInFolder: (p) => { broadcast('holeai-web-open', [{ path: path.dirname(String(p)) }]); },
    beep() {}, trashItem: async () => {}
  };

  class Notification {
    constructor(opts = {}) { this.opts = opts; }
    static isSupported() { return true; }
    show() { broadcast('holeai-web-message', [{ title: this.opts.title || '', message: this.opts.body || '' }]); }
    on() { return this; } close() {}
  }

  const electron = {
    app, BrowserWindow, ipcMain, dialog, safeStorage, shell, Notification,
    session: { defaultSession: stub('defaultSession'), fromPartition: () => stub('session') },
    protocol: { registerSchemesAsPrivileged() {}, handle() {}, registerFileProtocol() {}, interceptFileProtocol() {}, unhandle() {} },
    net: { fetch: (...a) => fetch(...a), request: stub('net.request'), isOnline: () => true },
    Tray: class { constructor() {} setToolTip() {} setContextMenu() {} on() { return this; } setImage() {} destroy() {} displayBalloon() {} },
    Menu: { buildFromTemplate: () => stub('menu'), setApplicationMenu() {}, getApplicationMenu: () => null },
    nativeImage: { createFromPath: () => stub('image'), createFromBuffer: () => stub('image'), createFromDataURL: () => stub('image'), createEmpty: () => stub('image') },
    screen: { getPrimaryDisplay: () => ({ workAreaSize: { width: 1920, height: 1080 }, size: { width: 1920, height: 1080 }, bounds: { x: 0, y: 0, width: 1920, height: 1080 }, workArea: { x: 0, y: 0, width: 1920, height: 1080 }, scaleFactor: 1 }), getAllDisplays: () => [], getCursorScreenPoint: () => ({ x: 0, y: 0 }), on() {} },
    clipboard: { writeText() {}, readText: () => '', writeImage() {} },
    globalShortcut: { register: () => true, unregister() {}, unregisterAll() {} },
    powerSaveBlocker: { start: () => 1, stop() {} },
    webContents: { getAllWebContents: () => [], fromId: () => webContents }
  };

  /** Runs a handler the page invoked; `choice` answers its file dialog when the page already picked. */
  async function invoke(channel, args, choice) {
    const fn = handlers.get(channel);
    if (!fn) throw Object.assign(new Error(`This tool is not available on the server: ${channel}`), { code: 'NO_HANDLER' });
    const event = { sender: webContents, senderFrame: null, frameId: 0, processId: 0 };
    return choice ? dialogChoice.run(choice, () => fn(event, ...args)) : fn(event, ...args);
  }
  function send(channel, args) {
    const event = { sender: webContents, reply: (ch, ...a) => broadcast(ch, a), returnValue: undefined };
    for (const fn of listeners.get(channel) || []) fn(event, ...args);
  }
  return { electron, handlers, invoke, send, DialogNeeded };
};
