import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { join, resolve, win32 } from 'node:path'
import { isProtectedActivityApp } from '../shared/protected-activity.js'

const BROWSER_EXECUTABLES = new Set([
  'brave.exe',
  'chrome.exe',
  'chromium.exe',
  'firefox.exe',
  'msedge.exe',
  'opera.exe',
  'vivaldi.exe'
])

export type ActivityCloseTarget = {
  app: string
  processId?: number
  siteHost?: string
  url?: string
}

export type ActivityBlockerRunResult = {
  status: number | null
  error?: Error
}

export type ActivityBlockerRun = (
  executable: string,
  args: readonly string[],
  options: {
    windowsHide: true
    shell: false
    stdio: 'ignore'
    timeout: number
  }
) => ActivityBlockerRunResult | Promise<ActivityBlockerRunResult>

export type WindowsActivityBlockerOptions = {
  platform?: NodeJS.Platform
  powershellExecutable?: string
  scriptPath?: string
  scriptExists?: (path: string) => boolean
  runProcess?: ActivityBlockerRun
  ownProcessId?: number
}

export type ActivityCloseKind = 'browser-tab' | 'app-window'

function defaultScriptPath(): string {
  const resourcesPath = (process as NodeJS.Process & { resourcesPath?: string }).resourcesPath
  if (resourcesPath) {
    const packagedPath = join(resourcesPath, 'close-blocked-activity.ps1')
    if (existsSync(packagedPath)) return packagedPath
  }
  return resolve(process.cwd(), 'resources', 'close-blocked-activity.ps1')
}

function normalizeExecutableName(value: string): string | undefined {
  const cleaned = [...value].filter((character) => {
    const code = character.charCodeAt(0)
    return code >= 32 && code !== 127
  }).join('').trim()
  if (!cleaned || cleaned.length > 260 || win32.basename(cleaned) !== cleaned || !cleaned.toLowerCase().endsWith('.exe')) {
    return undefined
  }
  return cleaned
}

export function isBrowserExecutable(app: string): boolean {
  return BROWSER_EXECUTABLES.has(app.toLowerCase())
}

export class WindowsActivityBlocker {
  private readonly platform: NodeJS.Platform
  private readonly powershellExecutable: string
  private readonly scriptPath: string
  private readonly scriptExists: (path: string) => boolean
  private readonly runProcess: ActivityBlockerRun
  private readonly ownProcessId: number

  constructor(options: WindowsActivityBlockerOptions = {}) {
    this.platform = options.platform ?? process.platform
    this.powershellExecutable = options.powershellExecutable ?? 'powershell.exe'
    this.scriptPath = options.scriptPath ?? defaultScriptPath()
    this.scriptExists = options.scriptExists ?? existsSync
    this.runProcess = options.runProcess ?? ((executable, args, spawnOptions) => new Promise<ActivityBlockerRunResult>((resolveResult) => {
      let settled = false
      const finish = (result: ActivityBlockerRunResult): void => {
        if (settled) return
        settled = true
        clearTimeout(timeout)
        resolveResult(result)
      }
      let child: ReturnType<typeof spawn>
      try {
        child = spawn(executable, [...args], {
          windowsHide: spawnOptions.windowsHide,
          shell: spawnOptions.shell,
          stdio: spawnOptions.stdio
        })
      } catch (error) {
        resolveResult({ status: null, error: error instanceof Error ? error : new Error('Could not start the activity blocker.') })
        return
      }
      const timeout = setTimeout(() => {
        try { child.kill() } catch { /* The process may already have exited. */ }
        finish({ status: null, error: new Error('Activity blocker timed out.') })
      }, spawnOptions.timeout)
      child.once('error', (error) => finish({ status: null, error }))
      child.once('exit', (status) => finish({ status }))
    }))
    this.ownProcessId = options.ownProcessId ?? process.pid
  }

  async close(target: ActivityCloseTarget): Promise<ActivityCloseKind | undefined> {
    if (this.platform !== 'win32' || !this.scriptExists(this.scriptPath)) return undefined
    const processId = target.processId
    const app = normalizeExecutableName(target.app)
    if (!Number.isSafeInteger(processId) || !processId || processId <= 0 || processId > 0xffff_ffff || processId === this.ownProcessId || !app) {
      return undefined
    }
    if (isProtectedActivityApp(app)) return undefined

    // A browser target is always handled as the active tab. This also covers
    // title-based rules when address-bar inspection is temporarily unavailable.
    const kind: ActivityCloseKind = isBrowserExecutable(app)
      ? 'browser-tab'
      : 'app-window'
    const args = [
      '-NoLogo',
      '-NoProfile',
      '-NonInteractive',
      '-ExecutionPolicy',
      'Bypass',
      '-File',
      this.scriptPath,
      '-TargetProcessId',
      String(processId),
      '-ExpectedApp',
      app
    ]
    if (kind === 'browser-tab') args.push('-CloseBrowserTab')

    try {
      // Wait for the helper before presenting any blocker UI. Showing the God
      // Mode overlay first changes the foreground window and intentionally makes
      // the helper's stale-target safety check fail.
      const result = await this.runProcess(this.powershellExecutable, args, {
        windowsHide: true,
        shell: false,
        stdio: 'ignore',
        timeout: 2_000
      })
      return !result.error && result.status === 0 ? kind : undefined
    } catch {
      return undefined
    }
  }
}
