import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { join, resolve, win32 } from 'node:path'
import { domainToASCII } from 'node:url'
import type { Readable } from 'node:stream'

// Five-second foreground sampling is still far below every detection/grace
// threshold. It avoids continuously waking Electron and PowerShell when the
// foreground window is unchanged, which matters on fanless/Surface hardware.
const DEFAULT_SAMPLE_INTERVAL_MS = 5_000
const MIN_SAMPLE_INTERVAL_MS = 250
const MAX_SAMPLE_INTERVAL_MS = 60_000
const DEFAULT_RESTART_DELAY_MS = 1_000
const DEFAULT_MAX_RESTART_DELAY_MS = 30_000
// A valid record can contain both a full Win32 title and a long browser URL.
// Leave ample framing headroom while still bounding malformed helper output.
const MAX_PENDING_LINE_LENGTH = 512 * 1024
const MAX_APP_LENGTH = 260
const MAX_BROWSER_URL_LENGTH = 32_768
const MAX_WINDOW_TITLE_LENGTH = 32_767

const BROWSER_EXECUTABLES = new Set([
  'brave.exe',
  'chrome.exe',
  'chromium.exe',
  'firefox.exe',
  'msedge.exe',
  'opera.exe',
  'vivaldi.exe'
])

export type ActivityWatcherSample = {
  capturedAt: string
  app: string
  processId?: number
  siteHost?: string
  url?: string
  windowTitle?: string
}

export type ActivityWatcherDiagnostic = {
  type: 'malformed-sample' | 'process-error' | 'process-exit' | 'stderr'
  message: string
}

export interface ActivityWatcherClock {
  setTimeout(callback: () => void, delayMs: number): unknown
  clearTimeout(handle: unknown): void
}

export interface ActivityWatcherChildProcess {
  stdout: Readable | null
  stderr: Readable | null
  once(event: 'error', listener: (error: Error) => void): this
  once(event: 'exit', listener: (code: number | null, signal: NodeJS.Signals | null) => void): this
  kill(): boolean
}

export type ActivityWatcherSpawn = (
  executable: string,
  args: readonly string[],
  options: {
    windowsHide: true
    shell: false
    stdio: ['ignore', 'pipe', 'pipe']
  }
) => ActivityWatcherChildProcess

export type WindowsActivityWatcherOptions = {
  intervalMs?: number
  maxRestartDelayMs?: number
  platform?: NodeJS.Platform
  powershellExecutable?: string
  restartDelayMs?: number
  scriptPath?: string
  spawnProcess?: ActivityWatcherSpawn
  clock?: ActivityWatcherClock
  scriptExists?: (path: string) => boolean
}

export type ActivityWatcherSampleListener = (sample: ActivityWatcherSample) => void
export type ActivityWatcherDiagnosticListener = (diagnostic: ActivityWatcherDiagnostic) => void

const systemClock: ActivityWatcherClock = {
  setTimeout: (callback, delayMs) => setTimeout(callback, delayMs),
  clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>)
}

function defaultScriptPath(): string {
  const resourcesPath = (process as NodeJS.Process & { resourcesPath?: string }).resourcesPath
  if (resourcesPath) {
    const packagedPath = join(resourcesPath, 'activity-watcher.ps1')
    if (existsSync(packagedPath)) return packagedPath
  }
  return resolve(process.cwd(), 'resources', 'activity-watcher.ps1')
}

function boundedInteger(value: number | undefined, fallback: number, minimum: number, maximum: number): number {
  if (!Number.isFinite(value)) return fallback
  return Math.min(maximum, Math.max(minimum, Math.round(value as number)))
}

function cleanSingleLine(value: unknown, maxLength: number): string | undefined {
  if (typeof value !== 'string') return undefined
  const withoutControls = [...value].map((character) => {
    const codePoint = character.codePointAt(0) ?? 0
    return codePoint <= 31 || codePoint === 127 ? ' ' : character
  }).join('')
  const cleaned = withoutControls.replace(/\s+/g, ' ').trim()
  if (!cleaned) return undefined
  return cleaned.slice(0, maxLength)
}

function normalizeApp(value: unknown): string | undefined {
  const cleaned = cleanSingleLine(value, MAX_APP_LENGTH)
  if (!cleaned) return undefined

  // The PowerShell helper emits only a process basename. Keep that privacy
  // boundary even if a malformed/replaced helper sends a full path.
  const basename = win32.basename(cleaned)
  return basename ? basename.slice(0, MAX_APP_LENGTH) : undefined
}

export function normalizeActivitySiteHost(value: unknown): string | undefined {
  const cleaned = cleanSingleLine(value, 2_048)
  if (!cleaned || /\s/.test(cleaned)) return undefined

  let parsed: URL
  try {
    parsed = new URL(cleaned.includes('://') ? cleaned : `https://${cleaned}`)
  } catch {
    return undefined
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return undefined

  const asciiHost = domainToASCII(parsed.hostname).toLowerCase().replace(/\.$/, '')
  if (!asciiHost || asciiHost.length > 253 || asciiHost.includes('..')) return undefined
  return asciiHost
}

export function normalizeActivityBrowserUrl(value: unknown): { siteHost: string; url: string } | undefined {
  const cleaned = cleanSingleLine(value, MAX_BROWSER_URL_LENGTH)
  if (!cleaned || /\s/.test(cleaned)) return undefined

  let parsed: URL
  try {
    parsed = new URL(cleaned.includes('://') ? cleaned : `https://${cleaned}`)
  } catch {
    return undefined
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return undefined
  const siteHost = normalizeActivitySiteHost(parsed.toString())
  if (!siteHost) return undefined
  return { siteHost, url: parsed.toString().slice(0, MAX_BROWSER_URL_LENGTH) }
}

export function parseActivityWatcherSample(line: string): ActivityWatcherSample | undefined {
  let parsed: unknown
  try {
    parsed = JSON.parse(line)
  } catch {
    return undefined
  }

  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return undefined
  const record = parsed as Record<string, unknown>
  const app = normalizeApp(record.app)
  const rawCapturedAt = cleanSingleLine(record.capturedAt, 128)
  if (!app || !rawCapturedAt) return undefined

  const capturedAtMs = Date.parse(rawCapturedAt)
  if (!Number.isFinite(capturedAtMs)) return undefined

  const sample: ActivityWatcherSample = {
    capturedAt: new Date(capturedAtMs).toISOString(),
    app
  }

  const processId = typeof record.processId === 'number' ? record.processId : Number.NaN
  if (Number.isSafeInteger(processId) && processId > 0 && processId <= 0xffff_ffff) {
    sample.processId = processId
  }

  const windowTitle = cleanSingleLine(record.windowTitle, MAX_WINDOW_TITLE_LENGTH)
  if (windowTitle) sample.windowTitle = windowTitle

  const normalizedApp = app.toLowerCase()
  if (BROWSER_EXECUTABLES.has(normalizedApp)) {
    const browserLocation = normalizeActivityBrowserUrl(record.url)
    if (browserLocation) {
      sample.siteHost = browserLocation.siteHost
      sample.url = browserLocation.url
    } else {
      const siteHost = normalizeActivitySiteHost(record.siteHost)
      if (siteHost) sample.siteHost = siteHost
    }
  }

  return sample
}

export class WindowsActivityWatcher {
  private readonly intervalMs: number
  private readonly maxRestartDelayMs: number
  private readonly platform: NodeJS.Platform
  private readonly powershellExecutable: string
  private readonly restartDelayMs: number
  private readonly scriptPath: string
  private readonly spawnProcess: ActivityWatcherSpawn
  private readonly clock: ActivityWatcherClock
  private readonly scriptExists: (path: string) => boolean
  private readonly sampleListeners = new Set<ActivityWatcherSampleListener>()
  private readonly diagnosticListeners = new Set<ActivityWatcherDiagnosticListener>()

  private child: ActivityWatcherChildProcess | null = null
  private restartTimer: unknown
  private restartAttempt = 0
  private requested = false
  private lineBuffer = ''

  constructor(options: WindowsActivityWatcherOptions = {}) {
    this.intervalMs = boundedInteger(
      options.intervalMs,
      DEFAULT_SAMPLE_INTERVAL_MS,
      MIN_SAMPLE_INTERVAL_MS,
      MAX_SAMPLE_INTERVAL_MS
    )
    this.restartDelayMs = boundedInteger(
      options.restartDelayMs,
      DEFAULT_RESTART_DELAY_MS,
      1,
      DEFAULT_MAX_RESTART_DELAY_MS
    )
    this.maxRestartDelayMs = boundedInteger(
      options.maxRestartDelayMs,
      DEFAULT_MAX_RESTART_DELAY_MS,
      this.restartDelayMs,
      5 * 60_000
    )
    this.platform = options.platform ?? process.platform
    this.powershellExecutable = options.powershellExecutable ?? 'powershell.exe'
    this.scriptPath = options.scriptPath ?? defaultScriptPath()
    this.spawnProcess = options.spawnProcess ?? ((executable, args, spawnOptions) => (
      spawn(executable, [...args], spawnOptions) as ActivityWatcherChildProcess
    ))
    this.clock = options.clock ?? systemClock
    this.scriptExists = options.scriptExists ?? existsSync
  }

  get isStarted(): boolean {
    return this.requested
  }

  onSample(listener: ActivityWatcherSampleListener): () => void {
    this.sampleListeners.add(listener)
    return () => this.sampleListeners.delete(listener)
  }

  onDiagnostic(listener: ActivityWatcherDiagnosticListener): () => void {
    this.diagnosticListeners.add(listener)
    return () => this.diagnosticListeners.delete(listener)
  }

  start(): void {
    if (this.requested) return
    if (this.platform !== 'win32') throw new Error('Foreground activity tracking is supported only on Windows.')
    if (!this.scriptExists(this.scriptPath)) throw new Error(`Activity watcher helper not found: ${this.scriptPath}`)

    this.requested = true
    this.restartAttempt = 0
    this.launch()
  }

  stop(): void {
    this.requested = false
    this.restartAttempt = 0
    this.lineBuffer = ''

    if (this.restartTimer !== undefined) {
      this.clock.clearTimeout(this.restartTimer)
      this.restartTimer = undefined
    }

    const child = this.child
    this.child = null
    if (child) {
      try {
        child.kill()
      } catch {
        // The helper may have exited between the foreground check and stop().
      }
    }
  }

  private launch(): void {
    if (!this.requested || this.child) return

    let child: ActivityWatcherChildProcess
    try {
      child = this.spawnProcess(
        this.powershellExecutable,
        [
          '-NoLogo',
          '-NoProfile',
          '-NonInteractive',
          '-ExecutionPolicy',
          'Bypass',
          '-File',
          this.scriptPath,
          '-IntervalMilliseconds',
          String(this.intervalMs)
        ],
        {
          windowsHide: true,
          shell: false,
          stdio: ['ignore', 'pipe', 'pipe']
        }
      )
    } catch (error) {
      this.emitDiagnostic('process-error', error instanceof Error ? error.message : String(error))
      this.scheduleRestart()
      return
    }

    this.child = child
    this.lineBuffer = ''

    child.stdout?.setEncoding('utf8')
    child.stdout?.on('data', (chunk: string | Buffer) => {
      if (this.child !== child) return
      this.consumeOutput(typeof chunk === 'string' ? chunk : chunk.toString('utf8'))
    })
    child.stdout?.on('error', (error) => {
      if (this.child !== child) return
      this.emitDiagnostic('process-error', error.message)
    })

    child.stderr?.setEncoding('utf8')
    child.stderr?.on('data', (chunk: string | Buffer) => {
      if (this.child !== child) return
      const message = cleanSingleLine(typeof chunk === 'string' ? chunk : chunk.toString('utf8'), 1_024)
      if (message) this.emitDiagnostic('stderr', message)
    })

    child.once('error', (error: Error) => {
      this.handleChildEnd(child, 'process-error', error.message)
    })
    child.once('exit', (code: number | null, signal: NodeJS.Signals | null) => {
      const detail = signal ? `Activity watcher exited with signal ${signal}.` : `Activity watcher exited with code ${code ?? 'unknown'}.`
      this.handleChildEnd(child, 'process-exit', detail)
    })
  }

  private consumeOutput(chunk: string): void {
    this.lineBuffer += chunk

    if (this.lineBuffer.length > MAX_PENDING_LINE_LENGTH && !this.lineBuffer.includes('\n')) {
      this.lineBuffer = ''
      this.emitDiagnostic('malformed-sample', 'Discarded an oversized activity watcher output line.')
      return
    }

    let newlineIndex = this.lineBuffer.indexOf('\n')
    while (newlineIndex >= 0) {
      const line = this.lineBuffer.slice(0, newlineIndex).replace(/\r$/, '').trim()
      this.lineBuffer = this.lineBuffer.slice(newlineIndex + 1)
      if (line) {
        if (line.length > MAX_PENDING_LINE_LENGTH) {
          this.emitDiagnostic('malformed-sample', 'Discarded an oversized activity watcher output line.')
        } else {
          const sample = parseActivityWatcherSample(line)
          if (sample) {
            this.restartAttempt = 0
            for (const listener of this.sampleListeners) listener(sample)
          } else {
            this.emitDiagnostic('malformed-sample', 'Ignored malformed activity watcher output.')
          }
        }
      }
      newlineIndex = this.lineBuffer.indexOf('\n')
    }
  }

  private handleChildEnd(
    child: ActivityWatcherChildProcess,
    type: 'process-error' | 'process-exit',
    message: string
  ): void {
    if (this.child !== child) return
    this.child = null
    this.lineBuffer = ''
    this.emitDiagnostic(type, message)
    this.scheduleRestart()
  }

  private scheduleRestart(): void {
    if (!this.requested || this.restartTimer !== undefined) return

    const delay = Math.min(this.maxRestartDelayMs, this.restartDelayMs * (2 ** this.restartAttempt))
    this.restartAttempt += 1
    this.restartTimer = this.clock.setTimeout(() => {
      this.restartTimer = undefined
      this.launch()
    }, delay)
  }

  private emitDiagnostic(type: ActivityWatcherDiagnostic['type'], message: string): void {
    const diagnostic = { type, message }
    for (const listener of this.diagnosticListeners) listener(diagnostic)
  }
}
