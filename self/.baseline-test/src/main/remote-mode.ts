import { app, BrowserWindow, ipcMain, Menu, nativeImage, net, shell, Tray, type IpcMainInvokeEvent } from 'electron'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

// Desktop "connect to server" mode: the app becomes a window onto a
// TranscendenceOS server (accounts, organizations, every device in sync)
// instead of running its own local database. Switching back is one click in
// the tray; the local workspace is never modified while connected.

export type ServerConnection = { url?: string; enabled: boolean }

const settingsFile = (): string => join(app.getPath('userData'), 'server-connection.json')

export function readServerConnection(): ServerConnection {
  try {
    if (!existsSync(settingsFile())) return { enabled: false }
    const stored = JSON.parse(readFileSync(settingsFile(), 'utf8')) as Partial<ServerConnection>
    const url = typeof stored.url === 'string' ? normalizeServerUrl(stored.url) : undefined
    return { url, enabled: Boolean(url && stored.enabled === true) }
  } catch {
    return { enabled: false }
  }
}

function writeServerConnection(connection: ServerConnection): void {
  writeFileSync(settingsFile(), JSON.stringify(connection, null, 2), 'utf8')
}

export function normalizeServerUrl(input: string): string {
  const url = new URL(input.trim().includes('://') ? input.trim() : `https://${input.trim()}`)
  if (url.protocol !== 'https:' && url.protocol !== 'http:') throw new Error('Use an http:// or https:// address.')
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname) || /^(10|192\.168|172\.(1[6-9]|2\d|3[01]))\./.test(url.hostname) || url.hostname.endsWith('.local') || url.hostname.endsWith('.ts.net')
  if (url.protocol === 'http:' && !local) throw new Error('Use https:// for servers on the internet so your sign-in is encrypted in transit.')
  return `${url.origin}${url.pathname.replace(/\/+$/, '')}`
}

async function checkServer(url: string): Promise<{ ok: boolean; message?: string }> {
  try {
    const response = await net.fetch(`${url}/api/health`, { signal: AbortSignal.timeout(8_000) })
    const body = await response.json().catch(() => ({})) as { ok?: boolean; version?: string }
    if (!response.ok || body.ok !== true) return { ok: false, message: 'That address answered, but it is not a TranscendenceOS server.' }
    return { ok: true, message: `Connected to TranscendenceOS ${body.version ?? ''}`.trim() }
  } catch {
    return { ok: false, message: 'Could not reach that server. Check the address and that it is running.' }
  }
}

function relaunch(): void {
  app.relaunch()
  app.exit(0)
}

function setTitleBar(event: IpcMainInvokeEvent, symbolColor: unknown): void {
  const window = BrowserWindow.fromWebContents(event.sender)
  if (!window || typeof symbolColor !== 'string' || !/^#[0-9a-f]{6}$/i.test(symbolColor)) return
  try { window.setTitleBarOverlay({ color: '#00000000', symbolColor, height: 40 }) } catch { /* Windows without an overlay (HUD, map). */ }
}

/** Shell IPC shared by local and server mode: title-bar colours and the server connection. */
export function registerShellIpc(): void {
  ipcMain.handle('shell:titlebar', (event, symbolColor: unknown) => setTitleBar(event, symbolColor))
  ipcMain.handle('shell:server', () => readServerConnection())
  ipcMain.handle('shell:connect-server', async (_event, input: unknown) => {
    let url: string
    try { url = normalizeServerUrl(String(input ?? '')) } catch (error) { return { ok: false, message: error instanceof Error ? error.message : 'Enter a server address.' } }
    const check = await checkServer(url)
    if (!check.ok) return check
    writeServerConnection({ url, enabled: true })
    setTimeout(relaunch, 300)
    return check
  })
  ipcMain.handle('shell:use-local', () => {
    const current = readServerConnection()
    writeServerConnection({ url: current.url, enabled: false })
    setTimeout(relaunch, 100)
  })
}

let tray: Tray | undefined

/** Opens the server's web app in a desktop window with its own persistent sign-in. */
export function startServerWindow(url: string, icon: Electron.NativeImage | undefined): BrowserWindow {
  const origin = new URL(url).origin
  const window = new BrowserWindow({
    width: 1500,
    height: 960,
    minWidth: 900,
    minHeight: 640,
    show: false,
    backgroundColor: '#141414',
    titleBarStyle: 'hidden',
    titleBarOverlay: { color: '#00000000', symbolColor: '#e1e4e8', height: 40 },
    ...(icon ? { icon } : {}),
    webPreferences: {
      partition: 'persist:transcendence-server',
      preload: join(__dirname, '../preload/remote.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webviewTag: false
    }
  })
  window.webContents.session.setPermissionRequestHandler((_contents, permission, callback) => callback(permission === 'clipboard-sanitized-write'))
  // Stay on the server; everything else (docs, invite emails, OAuth) opens in the real browser.
  window.webContents.on('will-navigate', (event, target) => {
    if (new URL(target).origin !== origin) {
      event.preventDefault()
      if (/^https?:/.test(target)) void shell.openExternal(target)
    }
  })
  window.webContents.setWindowOpenHandler(({ url: target }) => {
    const sameOrigin = (() => { try { return new URL(target, origin).origin === origin } catch { return false } })()
    if (sameOrigin) return { action: 'allow', overrideBrowserWindowOptions: { width: 480, height: 780, autoHideMenuBar: true, backgroundColor: '#141414' } }
    if (/^https?:/.test(target)) void shell.openExternal(target)
    return { action: 'deny' }
  })
  window.once('ready-to-show', () => window.show())
  window.webContents.on('did-fail-load', (_event, code, description, failedUrl) => {
    if (code === -3 || !failedUrl.startsWith(origin)) return
    void window.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(offlinePage(url, description))}`)
  })
  void window.loadURL(url)

  tray = new Tray(icon ?? nativeImage.createEmpty())
  tray.setToolTip(`TranscendenceOS · ${new URL(url).host}`)
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Open TranscendenceOS', click: () => { window.show(); window.focus() } },
    { label: 'Reload', click: () => void window.loadURL(url) },
    { type: 'separator' },
    { label: `Server: ${new URL(url).host}`, enabled: false },
    { label: 'Use local workspace instead', click: () => { writeServerConnection({ url, enabled: false }); relaunch() } },
    { type: 'separator' },
    { label: 'Quit', click: () => app.quit() }
  ]))
  tray.on('click', () => { window.show(); window.focus() })
  return window
}

function offlinePage(url: string, reason: string): string {
  const safe = (value: string) => value.replace(/[&<>"]/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[character]!)
  return `<!doctype html><meta charset="utf-8"><title>TranscendenceOS</title>
<body style="margin:0;height:100vh;display:grid;place-items:center;background:linear-gradient(#4a4616,#0a1423);font:14px system-ui;color:#e1e4e8">
<div style="width:min(380px,90vw);padding:28px;border-radius:14px;background:#1a1a1a;border:1px solid #40454a">
<h1 style="font-size:22px;margin:0 0 8px">Can’t reach your server</h1>
<p style="color:#8b949e;line-height:1.5">${safe(new URL(url).host)} did not answer (${safe(reason)}). Your data is safe on the server.</p>
<p><a href="${safe(url)}" style="display:inline-block;margin-top:8px;padding:9px 14px;border-radius:10px;background:#e1e4e8;color:#24292e;text-decoration:none;font-weight:500">Try again</a></p>
<p style="color:#6e7681;font-size:12px">Right-click the tray icon to switch back to the local workspace.</p></div></body>`
}
