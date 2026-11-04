import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import type { AccountingSyncStatus, BrowserViewState, HudWindowFitResult } from '../shared/contracts.js'
import { encodeWire } from '../shared/wire-codec.js'
import { AccountingService } from '../main/accounting-service.js'
import { CompanyService } from '../main/company-service.js'
import { AppDatabase } from '../main/database.js'
import { DesktopCalendarBridge } from './calendar-bridge.js'
import { HudService } from '../main/hud-service.js'
import { decryptSecret, type IpcCallContext, type IpcHandler, type IpcPlatform, type SecretCipher } from '../main/ipc-host.js'
import { registerIpc, type AccountingSyncController, type BrowserController, type CompanyController } from '../main/ipc.js'
import type { PlanningService } from '../main/planning-service.js'
import { maintainRollingBackups } from '../main/rolling-backup.js'
import { SoundtrackService } from '../main/soundtrack-service.js'

// One signed-in account's private workspace: its own SQLite database and the
// same services the desktop app runs, registered behind the HTTP RPC bridge.

export const DESKTOP_ONLY_MESSAGE = 'This needs the TranscendenceOS desktop app.'

export type EventSink = { clientId: string; write: (chunk: string) => void; close: () => void }

export type WorkspaceOptions = {
  accountId: string
  dataDir: string
  appRoot: string
  version: string
  cipher: SecretCipher
  /** Builds the Company controller; on the server it is backed by the account's organization. */
  companyController: (workspace: WorkspaceRuntime) => CompanyController
  onCompanyChanged: (workspace: WorkspaceRuntime) => void
  onReloadRequested: (workspace: WorkspaceRuntime) => void
  /** What Accounting says about sharing, and an immediate organization sync (the shared Company book). */
  accountingMessage: (workspace: WorkspaceRuntime) => string
  syncOrganization: (workspace: WorkspaceRuntime) => void
}

class WorkspacePlatform implements IpcPlatform {
  readonly kind = 'server' as const
  readonly handlers = new Map<string, IpcHandler>()

  constructor(
    readonly version: string,
    readonly secrets: SecretCipher,
    private readonly emit: (channel: string, args: unknown[]) => void,
    private readonly reload: () => void
  ) {}

  handle(channel: string, handler: IpcHandler): void { this.handlers.set(channel, handler) }
  broadcast(channel: string, ...args: unknown[]): void { this.emit(channel, args) }
  setLaunchOnStartup(): void { /* Launch-on-login is a desktop setting. */ }
  restart(): void { this.reload() }
}

function browserlessController(): BrowserController {
  const state = (): BrowserViewState => ({ visible: false, attackMode: false, zoomFactor: 1 })
  const unavailable = async (): Promise<never> => { throw new Error(DESKTOP_ONLY_MESSAGE) }
  return {
    show: unavailable,
    hide: () => undefined,
    setLayout: state,
    setBounds: state,
    navigate: unavailable,
    back: state,
    forward: state,
    reload: state,
    setZoom: state,
    setAttackMode: (enabled) => ({ ...state(), attackMode: enabled }),
    showEmbed: unavailable,
    hideEmbed: () => undefined,
    setEmbedBounds: () => undefined,
    getEmbedBounds: () => null,
    getEmbedUrl: () => null,
    reloadEmbed: () => undefined,
    navigateEmbed: unavailable,
    setEmbedZoom: () => 1
  }
}

/** On the server, books live here; the Business book is shared through the organization (no computer-to-computer pairing). */
function serverAccountingSync(database: AppDatabase, message: () => string, sync: () => void): AccountingSyncController {
  const status = (): AccountingSyncStatus => ({
    state: 'local_only', paired: false, active: false,
    deviceId: database.companyDeviceId(), deviceName: database.companyDeviceName(),
    message: message()
  })
  const unavailable = async (): Promise<never> => {
    throw new Error('Computer-to-computer Accounting pairing is not needed on the server. Sign in from any device instead.')
  }
  return {
    openWindow: async () => { try { sync() } catch { /* The next change retries. */ } return status() },
    status,
    stop: () => status(),
    syncNow: async () => { try { sync() } catch { /* The next change retries. */ } return status() },
    createPairingCode: unavailable,
    joinPairing: unavailable,
    revoke: () => status()
  }
}

export class WorkspaceRuntime {
  readonly accountId: string
  readonly dir: string
  readonly database: AppDatabase
  readonly accounting: AccountingService
  readonly company: CompanyService
  readonly hud: HudService
  readonly calendar: DesktopCalendarBridge
  readonly soundtrack: SoundtrackService
  readonly planning: PlanningService
  readonly platform: WorkspacePlatform
  /** Company event cursors last pushed to the organization hub. */
  lastPushedCursors = ''
  lastSyncAt?: string
  lastActiveAt = Date.now()
  private readonly sinks = new Map<string, EventSink>()
  private readonly timers: Array<ReturnType<typeof setInterval>> = []
  private closed = false

  constructor(private readonly options: WorkspaceOptions) {
    this.accountId = options.accountId
    this.dir = join(options.dataDir, 'workspaces', options.accountId)
    mkdirSync(this.dir, { recursive: true })
    const databasePath = join(this.dir, 'transcendence-os.sqlite')
    this.database = new AppDatabase(databasePath)
    this.database.seed(join(options.appRoot, 'resources', 'doctrine'))
    this.platform = new WorkspacePlatform(options.version, options.cipher, (channel, args) => this.emit(channel, args), () => options.onReloadRequested(this))

    const secret = (key: string) => ({
      get: () => decryptSecret(options.cipher, this.database.getSecret(key)),
      set: (value: string) => this.database.saveSecret(key, options.cipher.encrypt(value)),
      clear: () => this.database.deleteSecret(key)
    })
    this.accounting = new AccountingService(databasePath, this.database, () => {
      this.emit('planning:changed', [])
      this.emit('hud:changed', [])
    })
    this.soundtrack = new SoundtrackService(this.database, (state) => this.emit('soundtrack:changed', [state]),
      (trackId) => `/media/track/${encodeURIComponent(trackId)}`)
    this.company = new CompanyService(this.database, options.version, secret('company_sync_secret_v1'), () => {
      for (const channel of ['company:changed', 'company:data-changed', 'planning:changed', 'hud:changed']) this.emit(channel, [])
      options.onCompanyChanged(this)
    }, () => this.emit('company:changed', []))
    this.calendar = new DesktopCalendarBridge(this.database, () => {
      this.hud?.invalidate()
      this.emit('google-calendar:changed', [])
      this.emit('hud:changed', [])
      this.emit('planning:changed', [])
    })
    this.hud = new HudService(this.database, {
      calendar: this.calendar,
      getClickThrough: () => false,
      getAccountingMotivation: () => this.accounting.motivationSummary()
    })

    this.database.recoverInterruptedTracking()
    this.accounting.refreshCompanyMetrics()
    this.planning = registerIpc(this.platform, this.database, browserlessController(), {
      show: () => undefined,
      hide: () => undefined,
      showMap: () => undefined,
      hideMap: () => undefined,
      toggleClickThrough: () => false,
      setPreferences: () => undefined,
      fitContent: (): HudWindowFitResult => ({ applied: false, mode: 'compact' }),
      changed: () => {
        this.hud.invalidate()
        this.emit('focus:changed', [])
        this.emit('hud:changed', [])
      }
    }, this.hud, this.calendar, this.accounting, serverAccountingSync(this.database, () => options.accountingMessage(this), () => options.syncOrganization(this)), this.soundtrack, options.companyController(this))

    this.timers.push(setInterval(() => this.checkpoint(), 15_000))
    const backup = (): void => {
      void maintainRollingBackups({ database: this.database, databasePath, userDataPath: this.dir }).catch(() => undefined)
    }
    backup()
    this.timers.push(setInterval(backup, 6 * 3_600_000))
    for (const timer of this.timers) timer.unref?.()
  }

  get deviceId(): string { return this.database.companyDeviceId() }

  hasChannel(channel: string): boolean { return this.platform.handlers.has(channel) }

  async invoke(channel: string, context: IpcCallContext, args: unknown[]): Promise<unknown> {
    const handler = this.platform.handlers.get(channel)
    if (!handler) throw new Error(`Unknown action: ${channel}`)
    this.lastActiveAt = Date.now()
    return handler(context, ...args)
  }

  addSink(sink: EventSink): void {
    this.sinks.get(sink.clientId)?.close()
    this.sinks.set(sink.clientId, sink)
  }

  removeSink(clientId: string, sink?: EventSink): void {
    if (!sink || this.sinks.get(clientId) === sink) this.sinks.delete(clientId)
  }

  get connectedClients(): number { return this.sinks.size }

  emit(channel: string, args: unknown[]): void {
    if (this.closed) return
    const chunk = `data: ${encodeWire({ channel, args })}\n\n`
    for (const sink of this.sinks.values()) sink.write(chunk)
  }

  sendTo(clientId: string, channel: string, args: unknown[]): void {
    this.sinks.get(clientId)?.write(`data: ${encodeWire({ channel, args })}\n\n`)
  }

  /** The desktop app's 15-second focus checkpoint, minus window and OS-idle handling. */
  private checkpoint(): void {
    if (this.closed) return
    try {
      this.database.expireStaleAutomaticTracking(new Date(), false)
      const active = this.database.getActiveFocusSession()
      if (active?.status !== 'running') return
      const timerStyle = String(active.timerStyle ?? '')
      const targetSeconds = Math.max(0, Number(active.targetMinutes ?? 0) * 60)
      const elapsedSeconds = Math.max(0, Number(active.elapsedSeconds ?? 0))
      if ((timerStyle === 'countdown' || timerStyle === 'stopwatch') && targetSeconds > 0 && elapsedSeconds >= targetSeconds) {
        this.database.stopFocusSession(true, new Date(Date.now() - Math.max(0, elapsedSeconds - targetSeconds) * 1000))
        this.hud.invalidate()
        this.emit('focus:changed', [])
        this.emit('hud:changed', [])
        return
      }
      this.database.checkpointFocusSession()
      if (this.database.reconcileActiveResistanceRewards()) this.emit('hud:changed', [])
    } catch {
      // A checkpoint failure must never take the server down; the next tick retries.
    }
  }

  close(): void {
    if (this.closed) return
    this.closed = true
    for (const timer of this.timers) clearInterval(timer)
    for (const sink of this.sinks.values()) sink.close()
    this.sinks.clear()
    this.calendar.close()
    try { this.company.stop() } catch { /* Transport may already be stopped. */ }
    try { this.accounting.close() } catch { /* Already closed by a restore. */ }
    try { this.database.close() } catch { /* Already closed by a restore. */ }
  }
}
