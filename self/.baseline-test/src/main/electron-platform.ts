import { app, BrowserWindow, dialog, ipcMain, safeStorage, type IpcMainInvokeEvent } from 'electron'
import type { IpcCallContext, IpcPlatform } from './ipc-host.js'

function callContext(event: IpcMainInvokeEvent): IpcCallContext {
  return {
    get senderId() { return event.sender.id },
    send: (channel, ...args) => event.sender.send(channel, ...args),
    saveFile: async (options, write) => {
      const result = await dialog.showSaveDialog(options)
      if (result.canceled || !result.filePath) return null
      await write(result.filePath)
      return result.filePath
    },
    openFiles: async (options) => {
      const result = await dialog.showOpenDialog({
        title: options.title,
        filters: options.filters,
        properties: options.multiple ? ['openFile', 'multiSelections'] : ['openFile']
      })
      return result.canceled ? [] : result.filePaths
    },
    getZoomFactor: () => event.sender.getZoomFactor(),
    setZoomFactor: (factor) => event.sender.setZoomFactor(factor)
  }
}

export function createElectronPlatform(): IpcPlatform {
  return {
    kind: 'desktop',
    get version() { return app.getVersion() },
    secrets: {
      isAvailable: () => safeStorage.isEncryptionAvailable(),
      encrypt: (value) => safeStorage.encryptString(value),
      decrypt: (value) => safeStorage.decryptString(value)
    },
    handle: (channel, handler) => ipcMain.handle(channel, (event, ...args) => handler(callContext(event), ...args)),
    broadcast: (channel, ...args) => {
      for (const window of BrowserWindow.getAllWindows()) {
        if (!window.isDestroyed()) window.webContents.send(channel, ...args)
      }
    },
    setLaunchOnStartup: (enabled) => {
      if (process.platform === 'win32' && app.isPackaged) {
        app.setLoginItemSettings({ openAtLogin: enabled, path: process.execPath, args: ['--hidden'] })
      }
    },
    restart: () => {
      app.relaunch()
      app.exit(0)
    }
  }
}
