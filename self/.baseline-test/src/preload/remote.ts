import { contextBridge, ipcRenderer } from 'electron'
import type { DesktopShell } from '../shared/contracts.js'

// Server mode loads the server's web app, which talks to the server over HTTP.
// Only the window-shell controls are bridged; no local database is exposed.
// Kept self-contained (not shared with index.ts): sandboxed preloads cannot
// load split chunks, so each preload must bundle to a single file.
const desktopShell: DesktopShell = {
  setTitleBar: (symbolColor) => ipcRenderer.invoke('shell:titlebar', symbolColor),
  server: () => ipcRenderer.invoke('shell:server'),
  connectServer: (url) => ipcRenderer.invoke('shell:connect-server', url),
  useLocalWorkspace: () => ipcRenderer.invoke('shell:use-local')
}

contextBridge.exposeInMainWorld('transcendenceShell', desktopShell)
