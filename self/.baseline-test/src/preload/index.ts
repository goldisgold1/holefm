import { contextBridge, ipcRenderer } from 'electron'
import type { DesktopShell } from '../shared/contracts.js'
import { createTranscendenceApi } from '../shared/api-client.js'

const api = createTranscendenceApi({
  invoke: (channel, ...args) => ipcRenderer.invoke(channel, ...args),
  subscribe: (channel, listener) => {
    const forward = (_event: Electron.IpcRendererEvent, ...args: unknown[]): void => listener(...args)
    ipcRenderer.on(channel, forward)
    return () => ipcRenderer.removeListener(channel, forward)
  }
}, { kind: 'desktop' })

// Same shape as preload/remote.ts; duplicated because sandboxed preloads must each bundle to one file.
const desktopShell: DesktopShell = {
  setTitleBar: (symbolColor) => ipcRenderer.invoke('shell:titlebar', symbolColor),
  server: () => ipcRenderer.invoke('shell:server'),
  connectServer: (url) => ipcRenderer.invoke('shell:connect-server', url),
  useLocalWorkspace: () => ipcRenderer.invoke('shell:use-local')
}

contextBridge.exposeInMainWorld('transcendence', api)
contextBridge.exposeInMainWorld('transcendenceShell', desktopShell)
