// Runtime-neutral contract between the IPC handlers in ipc.ts and the host that
// carries them: Electron's ipcMain on the desktop, or the HTTP RPC bridge when
// TranscendenceOS runs as a server. Handlers never import Electron directly.

export type FileFilter = { name: string; extensions: string[] }

export type SaveFileOptions = { title: string; defaultPath: string; filters?: FileFilter[] }
export type OpenFilesOptions = { title: string; filters?: FileFilter[]; multiple?: boolean }

/** The window (desktop) or browser connection (server) that made one call. */
export interface IpcCallContext {
  readonly senderId: number
  send(channel: string, ...args: unknown[]): void
  /** Ask where to save, then write there. Resolves to the saved name, or null when cancelled. */
  saveFile(options: SaveFileOptions, write: (path: string) => void | Promise<void>): Promise<string | null>
  /** Local paths of the files the user picked; empty when cancelled. */
  openFiles(options: OpenFilesOptions): Promise<string[]>
  getZoomFactor(): number
  setZoomFactor(factor: number): void
}

export type IpcHandler = (context: IpcCallContext, ...args: any[]) => unknown

export interface SecretCipher {
  isAvailable(): boolean
  encrypt(value: string): Buffer
  decrypt(value: Buffer): string
}

export interface IpcPlatform {
  readonly kind: 'desktop' | 'server'
  readonly version: string
  readonly secrets: SecretCipher
  handle(channel: string, handler: IpcHandler): void
  broadcast(channel: string, ...args: unknown[]): void
  setLaunchOnStartup(enabled: boolean): void
  /** Restart the whole app, for example after restoring a backup over the live database. */
  restart(): void
}

export function decryptSecret(secrets: SecretCipher, encrypted: Buffer | undefined): string | undefined {
  if (!encrypted || !secrets.isAvailable()) return undefined
  try {
    return secrets.decrypt(encrypted)
  } catch {
    // A secret encrypted by another machine's credential store cannot be read here.
    return undefined
  }
}
