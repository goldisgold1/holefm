import { app, BrowserWindow, dialog, globalShortcut, Menu, net, Notification, powerMonitor, protocol, safeStorage, screen, session, shell, Tray, nativeImage } from 'electron'
import { appendFileSync, existsSync, mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { DatabaseSync } from 'node:sqlite'
import { AppDatabase } from './database.js'
import { AccountingService } from './accounting-service.js'
import { AccountingSyncService } from './accounting-sync.js'
import { CompanyService } from './company-service.js'
import { maintainRollingBackups } from './rolling-backup.js'
import { BrowserManager } from './browser-manager.js'
import { registerIpc } from './ipc.js'
import { createElectronPlatform } from './electron-platform.js'
import { adaptGoogleCalendarState } from './google-calendar-state.js'
import { readServerConnection, registerShellIpc, startServerWindow } from './remote-mode.js'
import type { PlanningService } from './planning-service.js'
import { HudService } from './hud-service.js'
import { WindowsActivityWatcher } from './activity-watcher.js'
import { WindowsActivityBlocker } from './activity-blocker.js'
import { GoogleCalendarService, type GoogleCalendarHudState as ServiceCalendarState } from './google-calendar.js'
import { SoundtrackService } from './soundtrack-service.js'
import {
  clampHudBoundsToWorkArea,
  fitHudBoundsFromTopRight,
  HUD_WINDOW_GEOMETRY,
  hudBoundsFromTopRight,
  isHudContentMeasurement,
  isHudMode,
  normalizeHudWindowScale,
  scaledHudLimits,
  scaledHudSize
} from './hud-window-geometry.js'
import { localDateKey } from '../shared/dates.js'
import type {
  DistractionAlert,
  GoogleCalendarTaskCreateInput,
  GoogleCalendarTaskPriority,
  GoogleCalendarHudState,
  GodModeBlockSignal,
  HudContentSize,
  HudMode,
  HudPreferences,
  HudWindowFitResult
} from '../shared/contracts.js'

const WINDOWS_APP_USER_MODEL_ID = 'com.transcendenceos.desktop'

protocol.registerSchemesAsPrivileged([{
  scheme: 'transcendence-media',
  privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true }
}])

function profileDataScore(directory: string): number {
  const databasePath = join(directory, 'transcendence-os.sqlite')
  if (!existsSync(databasePath)) return -1

  let database: DatabaseSync | undefined
  try {
    database = new DatabaseSync(databasePath, { readOnly: true })
    const weights: Record<string, number> = {
      workspace_records: 5,
      metric_observations: 20,
      tasks: 10,
      goals: 100,
      projects: 50,
      floor_definitions: 30,
      focus_sessions: 5,
      activity_rules: 30
    }
    return Object.entries(weights).reduce((score, [table, weight]) => {
      try {
        const row = database!.prepare(`SELECT COUNT(*) AS count FROM "${table}"`).get() as { count?: number | bigint }
        return score + Number(row.count ?? 0) * weight
      } catch {
        return score
      }
    }, 1)
  } catch {
    return 0
  } finally {
    database?.close()
  }
}

function stableWindowsUserDataPath(): string {
  const commandLinePath = process.argv
    .find((argument) => argument.startsWith('--user-data-dir='))
    ?.slice('--user-data-dir='.length)
    .replace(/^"|"$/g, '')
  const explicitPath = process.env.TRANSCENDENCE_USER_DATA?.trim() || commandLinePath?.trim()
  if (explicitPath) return explicitPath

  const appDataPath = app.getPath('appData')
  const canonicalPath = join(appDataPath, 'transcendence-os')
  const displayNamePath = join(appDataPath, 'TranscendenceOS')
  const canonicalScore = profileDataScore(canonicalPath)
  const displayNameScore = profileDataScore(displayNamePath)

  // Prefer the canonical profile. Recover the display-name profile only when
  // it contains substantially more user-created evidence than a seeded shell.
  if (displayNameScore >= 0 && (canonicalScore < 0 || (displayNameScore >= canonicalScore * 2 && displayNameScore - canonicalScore >= 500))) {
    return displayNamePath
  }
  return canonicalPath
}

if (process.platform === 'win32') {
  // Keep workspace storage independent of display name and taskbar identity,
  // while automatically recovering the more populated legacy profile.
  const userDataPath = stableWindowsUserDataPath()
  mkdirSync(userDataPath, { recursive: true })
  app.setPath('userData', userDataPath)

  // Windows binds the taskbar identity before `whenReady()`. Setting this later
  // leaves the window grouped under Electron's implicit process identity.
  app.setName('TranscendenceOS')
  app.setAppUserModelId(WINDOWS_APP_USER_MODEL_ID)
}

let database: AppDatabase | undefined
let accountingService: AccountingService | undefined
let accountingSyncService: AccountingSyncService | undefined
let companyService: CompanyService | undefined
let planningService: PlanningService | undefined
let soundtrackService: SoundtrackService | undefined
let mainWindow: BrowserWindow | undefined
let hudWindow: BrowserWindow | undefined
let hudMapWindow: BrowserWindow | undefined
let timerWidgetWindow: BrowserWindow | undefined
let celebrationWindow: BrowserWindow | undefined
let celebrationWindowTimer: ReturnType<typeof setTimeout> | undefined
let completionBaseline: Map<string, number> | undefined
let tray: Tray | undefined
let hudClickThrough = false
let hudMode: HudMode = 'compact'
let hudWindowScale = 1
let quitting = false
let hudService: HudService | undefined
let googleCalendarService: GoogleCalendarService | undefined
let activityWatcher: WindowsActivityWatcher | undefined
let activityBlocker: WindowsActivityBlocker | undefined
let activityWatcherSettingsTimer: ReturnType<typeof setInterval> | undefined
let focusCheckpointTimer: ReturnType<typeof setInterval> | undefined
let distractionDialogOpen = false
let godModeBlockSignal: GodModeBlockSignal | undefined
let godModeBlockWindows: BrowserWindow[] = []
let lastActivityUiBroadcastAt = 0
let lastActivitySampleAt = 0
let activityWatcherHealthy = false
let universalGodModeWasActive = false
let lastUniversalCompletionCheckAt = 0
let hudBoundsSaveTimer: ReturnType<typeof setTimeout> | undefined
let hudBoundsPendingMode: HudMode | undefined
let activeBrowser: BrowserManager | undefined
let ipcRegistered = false
/** Set when the app runs as a window onto a TranscendenceOS server instead of the local workspace. */
let serverWindow: BrowserWindow | undefined
let latestGoogleCalendarState: GoogleCalendarHudState = {
  status: 'not_configured',
  current: null,
  next: null,
  agenda: [],
  overlapCount: 0,
  stale: false,
  timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  calendars: []
}
let lastGoogleCalendarRefreshRequestAt = 0
const ownsSingleInstance = !app.isPackaged || app.requestSingleInstanceLock()
const launchedTimerWidget = process.argv.includes('--timer-widget')
const launchedHidden = process.argv.includes('--hidden') || launchedTimerWidget
const GOD_MODE_WATCHER_UNAVAILABLE_LABEL = '__god_mode_watcher_unavailable__'
const ACTIVITY_HEARTBEAT_STALE_MS = 20_000
const browserIpcProxy = new Proxy({} as BrowserManager, {
  get: (_target, property) => {
    const browser = activeBrowser
    if (!browser) return () => { throw new Error('The workspace browser is unavailable until the main window is reopened.') }
    const value = Reflect.get(browser, property, browser) as unknown
    return typeof value === 'function' ? value.bind(browser) : value
  }
})

function usableWindow(window: BrowserWindow | undefined): BrowserWindow | undefined {
  return window && !window.isDestroyed() ? window : undefined
}

function closeCelebrationOverlay(): void {
  if (celebrationWindowTimer) clearTimeout(celebrationWindowTimer)
  celebrationWindowTimer = undefined
  const window = usableWindow(celebrationWindow)
  celebrationWindow = undefined
  if (window) window.destroy()
}

function showCelebrationOverlay(label: string, themeOverride?: 'flame' | 'cat'): void {
  closeCelebrationOverlay()
  const display = screen.getDisplayNearestPoint(screen.getCursorScreenPoint())
  const theme = themeOverride ?? (database?.getSetting('celebration_theme_v1') === 'cat' ? 'cat' : 'flame')
  const parameters = new URLSearchParams({
    label: label.slice(0, 180),
    theme,
    nonce: `${Date.now()}_${Math.random()}`
  })
  const window = new BrowserWindow({
    ...display.bounds,
    show: false,
    frame: false,
    transparent: true,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    focusable: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    hasShadow: false,
    backgroundColor: '#00000000',
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      backgroundThrottling: false,
      autoplayPolicy: 'no-user-gesture-required'
    }
  })
  celebrationWindow = window
  window.setAlwaysOnTop(true, 'screen-saver')
  window.setIgnoreMouseEvents(true, { forward: false })
  window.webContents.setBackgroundThrottling(false)
  window.once('closed', () => {
    if (celebrationWindow === window) celebrationWindow = undefined
    if (celebrationWindowTimer) clearTimeout(celebrationWindowTimer)
    celebrationWindowTimer = undefined
  })
  window.webContents.once('did-finish-load', () => {
    if (window.isDestroyed()) return
    window.showInactive()
    celebrationWindowTimer = setTimeout(closeCelebrationOverlay, 2_650)
  })
  if (!app.isPackaged && process.env.ELECTRON_RENDERER_URL) {
    void window.loadURL(`${process.env.ELECTRON_RENDERER_URL}#/celebration?${parameters.toString()}`)
  } else {
    void window.loadFile(join(__dirname, '../renderer/index.html'), { hash: `/celebration?${parameters.toString()}` })
  }
}

function currentCompletionTargets(): Array<{ key: string; label: string; completion: number }> {
  if (!database || !hudService) return []
  const snapshot = hudService.getSnapshot()
  const date = localDateKey()
  const week = snapshot.executionWeek.startDate
  return [
    ...snapshot.dailyKpis.map((kpi) => ({
      key: `daily:${date}:${kpi.sourceId ?? kpi.metricId}`,
      label: `${kpi.name} complete today`,
      completion: Math.max(0, Number(kpi.completion) || 0)
    })),
    ...snapshot.weeklyKpis.map((kpi) => ({
      key: `weekly:${week}:${kpi.sourceId ?? kpi.metricId}`,
      label: `${kpi.name} complete this week`,
      completion: Math.max(0, Number(kpi.completion) || 0)
    })),
    ...snapshot.goals.map((goal) => ({
      key: `input:${goal.id}`,
      label: `${goal.title} breached`,
      completion: Math.max(0, Number(goal.inputCompletion) || 0)
    })),
    ...database.listWorkspaceRecords('db_goals').map((goal) => ({
      key: `outcome:${goal.id}`,
      label: `${String(goal.title ?? 'Outcome Goal')} completed`,
      completion: goal.status === 'Done' ? 100 : 0
    }))
  ]
}

function seedCompletionBaseline(): void {
  if (completionBaseline) return
  completionBaseline = new Map(currentCompletionTargets().map((target) => [target.key, target.completion]))
}

function detectCompletionCelebration(): void {
  const targets = currentCompletionTargets()
  const next = new Map(targets.map((target) => [target.key, target.completion]))
  const previous = completionBaseline
  completionBaseline = next
  if (!previous) return
  const completed = targets.filter((target) => (previous.get(target.key) ?? 0) < 100 && target.completion >= 100)
  if (!completed.length) return
  showCelebrationOverlay(completed.length === 1 ? completed[0]!.label : `${completed.length} goals completed`)
}

function systemIdleSeconds(): number {
  // Playwright's synthetic events do not reset Windows' global last-input
  // clock. Keep desktop tests deterministic while production uses the OS
  // value for real idle accounting.
  return process.env.NODE_ENV === 'test' ? 0 : powerMonitor.getSystemIdleTime()
}

function loadAppIcon(): ReturnType<typeof nativeImage.createFromPath> | undefined {
  const iconFile = process.platform === 'win32' ? 'transcendence-os.ico' : 'transcendence-os.png'
  const iconPath = app.isPackaged
    ? join(process.resourcesPath, 'icons', iconFile)
    : join(app.getAppPath(), 'resources', 'icons', iconFile)
  const icon = nativeImage.createFromPath(iconPath)
  return icon.isEmpty() ? undefined : icon
}

function ensureTimerWidgetShortcut(): void {
  if (!app.isPackaged || process.platform !== 'win32') return
  try {
    // `replace` fails when the shortcut does not exist. `create` is the
    // idempotent Electron operation: it creates or overwrites as needed.
    shell.writeShortcutLink(join(app.getPath('desktop'), 'Transcendence Timer Widget.lnk'), 'create', {
      target: process.execPath,
      args: '--timer-widget',
      description: 'Open the TranscendenceOS timer widget',
      icon: process.execPath,
      iconIndex: 0,
      appUserModelId: WINDOWS_APP_USER_MODEL_ID
    })
  } catch {
    // A locked or redirected desktop must not prevent the app from starting.
  }
}

function applyWindowsTaskbarDetails(window: BrowserWindow): void {
  if (process.platform !== 'win32') return

  const iconPath = app.isPackaged
    ? join(process.resourcesPath, 'icons', 'transcendence-os.ico')
    : join(app.getAppPath(), 'resources', 'icons', 'transcendence-os.ico')

  // BrowserWindow's `icon` controls the native window icon, while Windows uses
  // these per-window shell properties for the taskbar button and its relaunch UI.
  window.setAppDetails({
    appId: WINDOWS_APP_USER_MODEL_ID,
    appIconPath: iconPath,
    appIconIndex: 0,
    relaunchCommand: process.execPath,
    relaunchDisplayName: 'TranscendenceOS'
  })
}

function broadcast(channel: string, ...args: unknown[]): void {
  BrowserWindow.getAllWindows()
    // Hidden dashboards do not need to rebuild queries for every tracking
    // sample. Every explicit reveal sends a fresh state signal below.
    .filter((window) => !window.isDestroyed() && !window.webContents.isDestroyed() && window.isVisible())
    .forEach((window) => window.webContents.send(channel, ...args))
}

function refreshRevealedWindow(window: BrowserWindow): void {
  if (window.isDestroyed() || window.webContents.isDestroyed()) return
  window.webContents.send('focus:changed')
  window.webContents.send('time-tracking:changed')
  window.webContents.send('google-calendar:changed', latestGoogleCalendarState)
  window.webContents.send('hud:changed')
}

function showMainApp(): void {
  const window = usableWindow(mainWindow)
  if (window) {
    if (window.isMinimized()) window.restore()
    window.show()
    window.focus()
    refreshRevealedWindow(window)
  } else {
    createWindow()
  }
}

function presentDistractionAlert(alert: DistractionAlert): void {
  if (database?.isGodModeEnforced()) return
  const body = `${alert.labelTitle} has been active for ${alert.durationSeconds}s during this work session.`
  if (alert.mode === 'notification') {
    if (!Notification.isSupported()) return
    const notification = new Notification({
      title: 'Return to the work',
      body: `${body} Switch back now or pause tracking intentionally.`,
      silent: false
    })
    notification.on('click', showMainApp)
    notification.show()
    return
  }
  if (distractionDialogOpen) return
  distractionDialogOpen = true
  const options: Electron.MessageBoxOptions = {
    type: 'warning',
    title: 'Resistance detected',
    message: 'Return to the work.',
    detail: `${body}\n\nThis activity remains in your Focus Score evidence.`,
    buttons: ['Return to work', 'Pause tracking'],
    defaultId: 0,
    cancelId: 0,
    noLink: true
  }
  const parent = usableWindow(mainWindow) ?? usableWindow(hudWindow)
  const prompt = parent ? dialog.showMessageBox(parent, options) : dialog.showMessageBox(options)
  void prompt.then((result) => {
    if (result.response !== 1 || !database) return
    database.setTimeTrackingSettings({ trackingPaused: true })
    buildTray()
    broadcast('focus:changed')
    broadcast('hud:changed')
  }).finally(() => { distractionDialogOpen = false })
}

function closeGodModeBlocker(): void {
  const windows = godModeBlockWindows
  godModeBlockWindows = []
  godModeBlockSignal = undefined
  for (const window of windows) {
    if (!window.isDestroyed()) window.destroy()
  }
}

function reconcileUniversalGodModeCompletion(force = false): boolean {
  const state = database?.getUniversalGodMode()
  if (!state?.active || !state.targetKind || !state.targetId || !hudService) {
    lastUniversalCompletionCheckAt = 0
    return false
  }
  // Foreground samples arrive every five seconds. A full HUD snapshot is much
  // more expensive than one sample and can block window input on slower PCs.
  // Mutations force an immediate check; unchanged evidence only needs a
  // periodic safety check for time-based goals.
  const now = Date.now()
  if (!force && now - lastUniversalCompletionCheckAt < 60_000) return false
  lastUniversalCompletionCheckAt = now
  const completion = hudService.getUniversalTargetCompletion(state.targetKind, state.targetId)
  if (completion == null || completion < 100) return false
  database?.completeUniversalGodMode()
  closeGodModeBlocker()
  return true
}

function godModeBlockerHtml(signal: GodModeBlockSignal): string {
  const safe = (value: string): string => value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;')
  const context = signal.siteHost || signal.app
  const watcherUnavailable = signal.labelId === GOD_MODE_WATCHER_UNAVAILABLE_LABEL
  const universal = signal.scope === 'universal'
  const eyebrow = watcherUnavailable ? 'GOD MODE · TRACKING GUARD' : 'GOD MODE · NON-FOCUS BLOCKED'
  const heading = watcherUnavailable ? 'Activity tracking is unavailable.' : universal ? 'Blocked until God Mode ends.' : 'Not available during this session.'
  const explanation = watcherUnavailable
    ? 'No app was classified or blocked. GOD MODE temporarily locked the screen because its foreground tracker stopped reporting. Retry once tracking resumes.'
    : `<strong>${safe(signal.labelTitle)}</strong> is one of your Non-Focus categories. GOD MODE has no snooze or temporary allow action.`
  const returnLabel = watcherUnavailable ? 'Retry tracking' : 'Return to work'
  const endAction = universal ? '' : '<button class="end" id="end"><i></i><span>Hold to end session</span></button>'
  const until = universal
    ? `Reach <strong>${safe(database?.getUniversalGodMode().targetTitle ?? 'the assigned target')}</strong> to unlock. If you abandon it, use the red GIVE UP action inside TranscendenceOS.`
    : 'Ending the focus session is the only way to disable GOD MODE.'
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Blocked by GOD MODE</title><style>
:root{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
*{box-sizing:border-box}html,body{width:100%;height:100%;margin:0;overflow:hidden;background:#08070d;color:#f6f3ff}
body{display:grid;place-items:center;background:radial-gradient(circle at 50% 36%,rgba(130,92,255,.16),transparent 32%),#08070d}
.shell{width:min(680px,calc(100vw - 48px));padding:52px;border:1px solid #292534;border-radius:26px;background:rgba(16,14,23,.98);box-shadow:0 30px 100px rgba(0,0,0,.62);text-align:center}
.bolt{width:66px;height:66px;margin:0 auto 24px;display:grid;place-items:center;color:#a58aff;font-size:52px;filter:drop-shadow(0 0 22px rgba(150,115,255,.48))}
.eyebrow{font-size:11px;letter-spacing:.24em;text-transform:uppercase;color:#a58aff;font-weight:800}
h1{margin:13px 0 10px;font-size:40px;letter-spacing:-.04em}p{margin:0 auto;color:#aaa5b5;font-size:16px;line-height:1.65;max-width:530px}
.blocked{margin:28px 0;padding:16px 18px;border:1px solid #2c2738;border-radius:14px;background:#0c0b11;text-align:left;display:flex;justify-content:space-between;gap:20px}
.blocked span{color:#817a8d;font-size:12px;text-transform:uppercase;letter-spacing:.1em}.blocked strong{font-size:14px;color:#e7e1f4;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.actions{display:flex;justify-content:center;gap:12px;margin-top:28px}.actions button{height:44px;padding:0 20px;border-radius:12px;border:1px solid #332d40;background:#17141f;color:#eee9f8;font-weight:750;cursor:pointer}
.actions .return{background:#8d6cff;border-color:#8d6cff;color:#0c0914}.end{position:relative;overflow:hidden}.end i{position:absolute;inset:0 auto 0 0;width:0;background:rgba(141,108,255,.22);pointer-events:none}
.hint{margin-top:18px;color:#686270;font-size:12px}
</style></head><body><main class="shell">
<div class="bolt">ϟ</div><div class="eyebrow">${eyebrow}</div><h1>${heading}</h1>
<p>${explanation}</p>
<div class="blocked"><span>${watcherUnavailable ? 'Safety status' : 'Blocked activity'}</span><strong>${watcherUnavailable ? 'Waiting for foreground tracking' : safe(context)}</strong></div>
<div class="actions"><button class="return" onclick="location.href='godmode://return'">${returnLabel}</button>${endAction}</div>
<div class="hint">${until}</div>
</main><script>
const button=document.getElementById('end');const fill=button?.querySelector('i');let timer;let started=0;
const cancel=()=>{clearInterval(timer);timer=undefined;started=0;fill.style.width='0'};
const begin=()=>{if(timer)return;started=Date.now();timer=setInterval(()=>{const progress=Math.min(1,(Date.now()-started)/3000);fill.style.width=(progress*100)+'%';if(progress>=1){cancel();location.href='godmode://end'}},30)};
if(button){button.addEventListener('pointerdown',begin);button.addEventListener('pointerup',cancel);button.addEventListener('pointerleave',cancel);button.addEventListener('pointercancel',cancel)}
</script></body></html>`
}

function presentGodModeBlock(signal: GodModeBlockSignal): void {
  const active = database?.getActiveFocusSession(false)
  const universal = database?.getUniversalGodMode()
  const valid = signal.scope === 'universal'
    ? universal?.active === true
    : Boolean(active && active.status === 'running' && active.godMode === true && active.id === signal.sessionId)
  if (!valid) return
  if (signal.labelId === GOD_MODE_WATCHER_UNAVAILABLE_LABEL && godModeBlockSignal?.labelId === signal.labelId && godModeBlockWindows.length) return
  closeGodModeBlocker()
  godModeBlockSignal = signal
  const html = godModeBlockerHtml(signal)
  godModeBlockWindows = screen.getAllDisplays().map((display, displayIndex) => {
    const blocker = new BrowserWindow({
      ...display.bounds,
      show: false,
      frame: false,
      transparent: false,
      resizable: false,
      movable: false,
      minimizable: false,
      maximizable: false,
      closable: false,
      fullscreenable: false,
      alwaysOnTop: true,
      skipTaskbar: true,
      backgroundColor: '#08070d',
      webPreferences: {
        nodeIntegration: false,
        contextIsolation: true,
        sandbox: true
      }
    })
    blocker.setAlwaysOnTop(true, 'screen-saver', 1)
    blocker.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true })
    blocker.webContents.on('before-input-event', (event, input) => {
      if (input.key === 'Escape' || (input.alt && input.key === 'F4') || ((input.control || input.meta) && input.key.toLowerCase() === 'w')) event.preventDefault()
    })
    blocker.webContents.on('will-navigate', (event, url) => {
      if (!url.startsWith('godmode://')) return
      event.preventDefault()
      if (url.startsWith('godmode://end')) {
        if (signal.scope === 'universal') return
        database?.stopFocusSession(false)
        closeGodModeBlocker()
        buildTray()
        broadcast('focus:changed')
        broadcast('hud:changed')
        return
      }
      if (url.startsWith('godmode://return')) {
        if (godModeBlockSignal?.labelId === GOD_MODE_WATCHER_UNAVAILABLE_LABEL && (!activityWatcherHealthy || Date.now() - lastActivitySampleAt > ACTIVITY_HEARTBEAT_STALE_MS)) return
        database?.resetGodModeBlockLatch()
        closeGodModeBlocker()
        showMainApp()
      }
    })
    let revealed = false
    const reveal = (): void => {
      if (revealed || blocker.isDestroyed()) return
      revealed = true
      blocker.show()
      if (displayIndex === 0) blocker.focus()
    }
    blocker.once('ready-to-show', reveal)
    blocker.webContents.once('did-finish-load', reveal)
    blocker.webContents.once('did-fail-load', () => {
      if (!blocker.isDestroyed()) blocker.destroy()
    })
    blocker.once('closed', () => {
      godModeBlockWindows = godModeBlockWindows.filter((candidate) => candidate !== blocker && !candidate.isDestroyed())
    })
    const blockerUrl = `data:text/html;charset=utf-8;base64,${Buffer.from(html, 'utf8').toString('base64')}`
    void blocker.loadURL(blockerUrl).catch(() => {
      if (!blocker.isDestroyed()) blocker.destroy()
    })
    return blocker
  })
}

function presentGodModeWatcherFailure(): void {
  const active = database?.getActiveFocusSession(false)
  const universal = database?.getUniversalGodMode()
  if ((!active || active.status !== 'running' || active.godMode !== true) && !universal?.active) return
  presentGodModeBlock({
    sessionId: universal?.active ? '__universal_god_mode__' : String(active?.id ?? ''),
    scope: universal?.active ? 'universal' : 'session',
    labelId: GOD_MODE_WATCHER_UNAVAILABLE_LABEL,
    labelTitle: 'Activity tracking unavailable',
    app: 'Foreground tracking heartbeat',
    detectedAt: new Date().toISOString()
  })
}

function syncGodModeBlockerLifecycle(): void {
  if (!godModeBlockWindows.length) return
  const active = database?.getActiveFocusSession(false)
  const universal = database?.getUniversalGodMode()
  const valid = godModeBlockSignal?.scope === 'universal'
    ? universal?.active === true
    : Boolean(active && active.status === 'running' && active.godMode === true && active.id === godModeBlockSignal?.sessionId)
  if (!valid) closeGodModeBlocker()
}

function broadcastActivityChanged(force = false, focusLifecycleChanged = false): void {
  const timestamp = Date.now()
  if (!force && timestamp - lastActivityUiBroadcastAt < 10_000) return
  lastActivityUiBroadcastAt = timestamp
  broadcast('time-tracking:changed')
  if (focusLifecycleChanged) broadcast('focus:changed')
}

function applyGoogleCalendarState(state: ServiceCalendarState): GoogleCalendarHudState {
  latestGoogleCalendarState = adaptGoogleCalendarState(state)
  database?.capturePriorityDay(latestGoogleCalendarState)
  hudService?.invalidate()
  broadcast('google-calendar:changed', latestGoogleCalendarState)
  broadcast('hud:changed')
  return latestGoogleCalendarState
}

function refreshGoogleCalendar(): void {
  const now = Date.now()
  if (now - lastGoogleCalendarRefreshRequestAt < 10_000) return
  lastGoogleCalendarRefreshRequestAt = now
  void googleCalendarService?.refresh().catch(() => undefined)
}

function maybeNotifyFitness(): void {
  if (!database || !Notification.isSupported()) return
  const profile = database.getWorkspaceRecord('db_fitness', 'fitness_profile_default')
  if (profile?.notificationsEnabled === false) return
  const date = localDateKey()
  const minutesNow = new Date().getHours() * 60 + new Date().getMinutes()
  const afterTime = (value: unknown, fallback: string): boolean => {
    const parts = String(value ?? fallback).split(':').map(Number)
    const hour = parts[0] ?? Number.NaN
    const minute = parts[1] ?? Number.NaN
    return Number.isFinite(hour) && Number.isFinite(minute) ? minutesNow >= hour * 60 + minute : false
  }
  const summary = database.getFitnessSummary(date)
  if (summary.missingInputs.length && afterTime(profile?.calorieReminderTime, '20:30') && database.getSetting(`fitness_calorie_notified_${date}`) !== '1') {
    new Notification({ title: 'Update fitness tracker', body: `Missing: ${summary.missingInputs.join(', ')}. Log it so deficit and floors stay accurate.` }).show()
    database.setSetting(`fitness_calorie_notified_${date}`, '1')
  }
  const workout = database.getWorkspaceRecord('db_metrics', 'workout_done')
  if (workout && afterTime(profile?.workoutReminderTime, '18:00') && database.getSetting(`fitness_workout_notified_${date}`) !== '1') {
    new Notification({ title: 'Workout check', body: 'If workout is part of today, log it or schedule the recovery cost honestly.' }).show()
    database.setSetting(`fitness_workout_notified_${date}`, '1')
  }
}

function maybeNotifyGoalMomentum(): void {
  if (!database || !hudService || !Notification.isSupported()) return
  const profile = database.getWorkspaceRecord('db_fitness', 'fitness_profile_default')
  if (profile?.notificationsEnabled === false) return
  const now = new Date()
  const date = localDateKey(now)
  const minute = now.getHours() * 60 + now.getMinutes()
  const slot = [
    { id: 'morning', minute: 9 * 60 },
    { id: 'midday', minute: 14 * 60 },
    { id: 'evening', minute: 19 * 60 }
  ].filter((candidate) => minute >= candidate.minute).at(-1)
  if (!slot || database.getSetting(`goal_momentum_notified_${date}_${slot.id}`) === '1') return
  const slipping = hudService.getSnapshot().goals.filter((goal) => goal.momentumWarning)
  if (!slipping.length) return
  const primary = slipping[0]!
  const extra = slipping.length > 1 ? ` · ${slipping.length - 1} more goal${slipping.length === 2 ? '' : 's'} need attention.` : ''
  const notification = new Notification({
    title: 'Your Input Goals are slipping',
    body: `${primary.title}: ${primary.momentumMessage}${extra}`
  })
  notification.on('click', showMainApp)
  notification.show()
  database.setSetting(`goal_momentum_notified_${date}_${slot.id}`, '1')
}

function setHudClickThrough(enabled: boolean): void {
  if (hudClickThrough === enabled) return
  hudClickThrough = enabled
  const window = usableWindow(hudWindow)
  if (window) {
    window.setIgnoreMouseEvents(enabled, { forward: true })
    if (!window.webContents.isDestroyed()) window.webContents.send('focus:click-through', enabled)
  }
  buildTray()
  broadcast('hud:changed')
}

function hideHudWindow(): void {
  // HUD visibility is presentation-only. Do not mutate click-through, tracking,
  // or focus-session state when the user hides the window.
  const window = usableWindow(hudWindow)
  if (!window) return
  // A hidden renderer does not need to repaint a one-second timer. Elapsed time
  // remains authoritative in the database and catches up immediately on show.
  window.webContents.setBackgroundThrottling(true)
  window.hide()
}

function toggleHudWindow(): void {
  const window = usableWindow(hudWindow)
  if (window?.isVisible()) {
    hideHudWindow()
    return
  }
  createHudWindow(false)
}

function hideTimerWidgetWindow(): void {
  const window = usableWindow(timerWidgetWindow)
  if (!window) return
  window.webContents.setBackgroundThrottling(true)
  window.hide()
}

function toggleTimerWidgetWindow(): void {
  const window = usableWindow(timerWidgetWindow)
  if (window?.isVisible()) {
    hideTimerWidgetWindow()
    return
  }
  createTimerWidgetWindow()
}

function hideHudSurface(senderId: number): void {
  const timer = usableWindow(timerWidgetWindow)
  if (timer && !timer.webContents.isDestroyed() && timer.webContents.id === senderId) {
    hideTimerWidgetWindow()
    return
  }
  hideHudWindow()
}

function createWindow(showOnReady = true): void {
  const icon = loadAppIcon()
  const window = new BrowserWindow({
    width: 1500,
    height: 960,
    minWidth: 1100,
    minHeight: 720,
    show: false,
    backgroundColor: '#141414',
    titleBarStyle: 'hidden',
    // Transparent so the HoleAI gradient shows through; the renderer sets the symbol colour per theme.
    titleBarOverlay: {
      color: '#00000000',
      symbolColor: '#e1e4e8',
      height: 40
    },
    ...(icon ? { icon } : {}),
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      webviewTag: false
    }
  })
  applyWindowsTaskbarDetails(window)
  mainWindow = window

  const browser = new BrowserManager(window, database!)
  activeBrowser = browser
  window.once('closed', () => {
    if (mainWindow === window) mainWindow = undefined
    if (activeBrowser === browser) activeBrowser = undefined
  })
  const notifyFocusChanged = (): void => {
    hudService?.invalidate()
    reconcileUniversalGodModeCompletion(true)
    syncGodModeBlockerLifecycle()
    detectCompletionCelebration()
    buildTray()
    broadcast('focus:changed')
    broadcast('hud:changed')
  }
  if (!hudService) {
    hudService = new HudService(database!, {
      calendar: { getState: () => latestGoogleCalendarState },
      getClickThrough: () => hudClickThrough,
      getAccountingMotivation: () => accountingService?.motivationSummary()
    })
  }
  seedCompletionBaseline()
  const googleCalendar = googleCalendarService ? {
    state: async () => applyGoogleCalendarState(await googleCalendarService!.getState()),
    importCredentials: async (input: unknown) => {
      await googleCalendarService!.importCredentials(input)
      return adaptGoogleCalendarState(await googleCalendarService!.getState())
    },
    connect: async () => adaptGoogleCalendarState(await googleCalendarService!.connect()),
    setSelectedCalendarIds: async (ids: string[]) => adaptGoogleCalendarState(await googleCalendarService!.setSelectedCalendars(ids)),
    setEventDone: async (calendarId: string, eventId: string, done: boolean) => adaptGoogleCalendarState(await googleCalendarService!.setEventDone(calendarId, eventId, done)),
    setEventPriority: async (calendarId: string, eventId: string, priority: GoogleCalendarTaskPriority) => adaptGoogleCalendarState(await googleCalendarService!.setEventPriority(calendarId, eventId, priority)),
    createPriorityTask: async (input: GoogleCalendarTaskCreateInput) => adaptGoogleCalendarState(await googleCalendarService!.createPriorityTask(input)),
    listPlannerEvents: (start: string, end: string) => googleCalendarService!.listPlannerEvents(start, end),
    getPlannerEvent: (calendarId: string, eventId: string) => googleCalendarService!.getPlannerEvent(calendarId, eventId),
    savePlannerEvent: (input: Parameters<GoogleCalendarService['savePlannerEvent']>[0]) => googleCalendarService!.savePlannerEvent(input),
    deletePlannerEvent: (calendarId: string, eventId: string, etag?: string) => googleCalendarService!.deletePlannerEvent(calendarId, eventId, etag),
    refresh: async () => adaptGoogleCalendarState(await googleCalendarService!.refresh()),
    disconnect: async () => adaptGoogleCalendarState(await googleCalendarService!.disconnect())
  } : undefined
  if (!ipcRegistered) {
    planningService = registerIpc(createElectronPlatform(), database!, browserIpcProxy, {
      show: () => createHudWindow(),
      hide: (senderId) => hideHudSurface(senderId),
      showMap: () => createHudMapWindow(),
      hideMap: () => hideHudMapWindow(),
      toggleClickThrough: () => {
        setHudClickThrough(!hudClickThrough)
        return hudClickThrough
      },
      setPreferences: (preferences) => applyHudWindowPreferences(preferences),
      fitContent: (senderId, size) => fitHudWindowToContent(senderId, size),
      changed: notifyFocusChanged
    }, hudService, googleCalendar, accountingService!, accountingSyncService!, soundtrackService, companyService)
    void planningService.syncAssignedCompanyCalendar().catch(() => undefined)
    ipcRegistered = true
  }
  const storedZoom = Number(database!.getSetting('ui_zoom') || 1)
  const appZoom = Number.isFinite(storedZoom) && storedZoom >= 0.75 && storedZoom <= 1.5 ? storedZoom : 1
  const applyAppZoom = (): void => {
    const currentDatabase = database
    if (!currentDatabase || window.isDestroyed() || window.webContents.isDestroyed()) return
    const configured = Number(currentDatabase.getSetting('ui_zoom') || 1)
    const normalized = Number.isFinite(configured) && configured >= 0.75 && configured <= 1.5 ? configured : 1
    if (window.webContents.getZoomFactor() !== normalized) window.webContents.setZoomFactor(normalized)
    currentDatabase.setSetting('ui_zoom', String(normalized))
  }
  const zoomTimers = new Set<ReturnType<typeof setTimeout>>()
  const scheduleAppZoom = (): void => {
    const timer = setTimeout(() => {
      zoomTimers.delete(timer)
      applyAppZoom()
    }, 50)
    zoomTimers.add(timer)
  }
  window.once('closed', () => {
    zoomTimers.forEach((timer) => clearTimeout(timer))
    zoomTimers.clear()
  })
  window.webContents.setZoomFactor(appZoom)
  database!.setSetting('ui_zoom', String(appZoom))
  window.webContents.on('before-input-event', (event, input) => {
    if ((input.control || input.meta) && ['+', '-', '=', '0'].includes(input.key)) event.preventDefault()
  })
  window.on('restore', scheduleAppZoom)
  window.on('show', scheduleAppZoom)
  window.on('focus', () => {
    scheduleAppZoom()
    refreshGoogleCalendar()
  })
  window.on('unmaximize', scheduleAppZoom)
  window.on('ready-to-show', () => {
    // Reassert the taskbar identity after Chromium has created the native shell
    // surface. This prevents Windows from falling back to Electron's identity.
    applyWindowsTaskbarDetails(window)
    if (showOnReady) window.show()
  })
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) void shell.openExternal(url)
    return { action: 'deny' }
  })

  if (!app.isPackaged && process.env.ELECTRON_RENDERER_URL) {
    void window.loadURL(process.env.ELECTRON_RENDERER_URL)
  } else {
    void window.loadFile(join(__dirname, '../renderer/index.html'))
  }
}

function parseHudBounds(key: string): Electron.Rectangle | undefined {
  try {
    const value = JSON.parse(database?.getSetting(key) ?? 'null') as Partial<Electron.Rectangle> | null
    if (!value || ![value.x, value.y, value.width, value.height].every((item) => typeof item === 'number' && Number.isFinite(item))) return undefined
    if (Number(value.width) < 1 || Number(value.height) < 1) return undefined
    return { x: Number(value.x), y: Number(value.y), width: Number(value.width), height: Number(value.height) }
  } catch {
    return undefined
  }
}

function parseHudBoundsScale(mode: HudMode): number | undefined {
  const value = Number(database?.getSetting(`hud_bounds_${mode}_scale_v1`))
  if (!Number.isFinite(value) || value < 0.85 || value > 1.35) return undefined
  return normalizeHudWindowScale(value)
}

function clampHudBounds(bounds: Electron.Rectangle, mode: HudMode, windowScale = hudWindowScale): Electron.Rectangle {
  const geometry = HUD_WINDOW_GEOMETRY[mode]
  const scaled = scaledHudSize(mode, windowScale)
  const limits = scaledHudLimits(mode, windowScale)
  const candidate = {
    ...bounds,
    width: geometry.resizable
      ? Math.max(limits.minWidth, Math.min(limits.maxWidth, Math.round(bounds.width)))
      : scaled.width,
    height: geometry.resizable || mode === 'compact' || mode === 'timer'
      ? Math.max(limits.minHeight, Math.min(limits.maxHeight, Math.round(bounds.height)))
      : scaled.height
  }
  const displays = screen.getAllDisplays()
  const intersects = displays.some(({ workArea }) => {
    const left = Math.max(candidate.x, workArea.x)
    const top = Math.max(candidate.y, workArea.y)
    const right = Math.min(candidate.x + candidate.width, workArea.x + workArea.width)
    const bottom = Math.min(candidate.y + candidate.height, workArea.y + workArea.height)
    return right - left >= 60 && bottom - top >= 50
  })
  const workArea = (intersects ? screen.getDisplayMatching(candidate) : screen.getPrimaryDisplay()).workArea
  return clampHudBoundsToWorkArea(candidate, mode, windowScale, workArea)
}

function defaultHudBounds(mode: HudMode, windowScale = hudWindowScale): Electron.Rectangle {
  const workArea = screen.getPrimaryDisplay().workArea
  return clampHudBounds(hudBoundsFromTopRight(mode, windowScale, {
    right: workArea.x + workArea.width - (mode === 'timer' ? 4 : 18),
    top: workArea.y + (mode === 'timer' ? 0 : 64)
  }), mode, windowScale)
}

function restoredHudBounds(
  mode: HudMode,
  windowScale: number,
  anchor?: Electron.Rectangle,
  legacy?: Electron.Rectangle
): Electron.Rectangle {
  const stored = parseHudBounds(`hud_bounds_${mode}_v1`) ?? legacy
  const storedScale = parseHudBoundsScale(mode)
  if (stored && storedScale !== undefined && Math.abs(storedScale - windowScale) < 0.001) {
    return clampHudBounds(stored, mode, windowScale)
  }
  const prior = stored ?? anchor
  if (!prior) return defaultHudBounds(mode, windowScale)
  return clampHudBounds(hudBoundsFromTopRight(mode, windowScale, {
    right: prior.x + prior.width,
    top: prior.y
  }), mode, windowScale)
}

function hudMinimumSize(mode: HudMode, bounds: Electron.Rectangle): { width: number; height: number } {
  const geometry = HUD_WINDOW_GEOMETRY[mode]
  return geometry.resizable
    ? { width: Math.min(geometry.minWidth, bounds.width), height: Math.min(geometry.minHeight, bounds.height) }
    : { width: bounds.width, height: bounds.height }
}

function hudMaximumSize(mode: HudMode, windowScale: number): { width: number; height: number } {
  const limits = scaledHudLimits(mode, windowScale)
  return { width: limits.maxWidth, height: limits.maxHeight }
}

function configureHudWindow(window: BrowserWindow, mode: HudMode, bounds: Electron.Rectangle, animate: boolean): void {
  const geometry = HUD_WINDOW_GEOMETRY[mode]
  const minimum = hudMinimumSize(mode, bounds)
  const maximum = hudMaximumSize(mode, hudWindowScale)
  const current = window.getBounds()
  // Temporarily unlock both constraints so another mode's limits cannot block this fit.
  window.setResizable(true)
  window.setMinimumSize(1, 1)
  window.setMaximumSize(
    Math.max(current.width, bounds.width, maximum.width),
    Math.max(current.height, bounds.height, maximum.height)
  )
  window.setBounds(bounds, animate)
  window.setMinimumSize(minimum.width, minimum.height)
  window.setMaximumSize(
    Math.max(minimum.width, maximum.width),
    Math.max(minimum.height, maximum.height)
  )
  window.setResizable(geometry.resizable)
}

function revealHudWindow(window: BrowserWindow, focus: boolean): void {
  if (window.isMinimized()) window.restore()
  const current = window.getBounds()
  const safe = clampHudBounds(current, hudMode, hudWindowScale)
  if (safe.x !== current.x || safe.y !== current.y || safe.width !== current.width || safe.height !== current.height) {
    configureHudWindow(window, hudMode, safe, false)
  }
  window.webContents.setBackgroundThrottling(false)
  // Windows can demote an always-on-top transparent window after display,
  // sleep, or full-screen transitions. Reassert its z-order every time the
  // shortcut reveals it so it cannot remain alive behind other apps.
  window.setAlwaysOnTop(true, 'screen-saver')
  if (focus) {
    window.show()
    window.focus()
  } else {
    window.showInactive()
  }
  window.moveTop()
  refreshRevealedWindow(window)
}

function fitHudWindowToContent(senderId: number, size: HudContentSize): HudWindowFitResult {
  const mainHud = usableWindow(hudWindow)
  const timerWidget = usableWindow(timerWidgetWindow)
  const isTimerWidget = Boolean(timerWidget && !timerWidget.webContents.isDestroyed() && timerWidget.webContents.id === senderId)
  const window = isTimerWidget ? timerWidget : mainHud
  const mode: HudMode = isTimerWidget ? 'timer' : hudMode
  const windowScale = isTimerWidget ? 1 : hudWindowScale
  if (!window || window.webContents.isDestroyed() || window.webContents.id !== senderId) {
    return { applied: false, mode: hudMode }
  }
  const current = window.getBounds()
  if (!size
    || !isHudMode(size.mode)
    || size.mode !== mode
    || typeof size.windowScale !== 'number'
    || !Number.isFinite(size.windowScale)
    || Math.abs(normalizeHudWindowScale(size.windowScale) - windowScale) >= 0.001
    || !isHudContentMeasurement(size)) {
    return { applied: false, mode, bounds: current }
  }
  const workArea = screen.getDisplayMatching(current).workArea
  // Content fitting may change height, but it must never feed renderer width
  // measurements back into the native window. Browser zoom, DPI rounding and
  // scrollbars can otherwise make the right-anchored HUD grow left forever.
  const stableMeasurement = {
    ...size,
    width: current.width / windowScale
  }
  const fitted = fitHudBoundsFromTopRight(size.mode, windowScale, stableMeasurement, {
    right: current.x + current.width,
    top: current.y
  }, workArea)
  const changed = Math.abs(fitted.x - current.x) > 1
    || Math.abs(fitted.y - current.y) > 1
    || Math.abs(fitted.width - current.width) > 1
    || Math.abs(fitted.height - current.height) > 1
  if (!changed) return { applied: false, mode, bounds: current }

  if (isTimerWidget) {
    configureTimerWidgetWindow(window, fitted)
    saveTimerWidgetBounds()
  } else {
    configureHudWindow(window, mode, fitted, false)
    saveHudBounds(mode)
  }
  return { applied: true, mode, bounds: window.getBounds() }
}

function saveHudBounds(mode = hudMode): void {
  const window = usableWindow(hudWindow)
  if (!window || window.isMinimized()) return
  database?.setSetting(`hud_bounds_${mode}_v1`, JSON.stringify(window.getBounds()))
  database?.setSetting(`hud_bounds_${mode}_scale_v1`, String(hudWindowScale))
}

function queueHudBoundsSave(): void {
  hudBoundsPendingMode = hudMode
  if (hudBoundsSaveTimer) clearTimeout(hudBoundsSaveTimer)
  hudBoundsSaveTimer = setTimeout(() => {
    const mode = hudBoundsPendingMode ?? hudMode
    hudBoundsSaveTimer = undefined
    hudBoundsPendingMode = undefined
    saveHudBounds(mode)
  }, 150)
}

function flushHudBoundsSave(): void {
  if (hudBoundsSaveTimer) clearTimeout(hudBoundsSaveTimer)
  hudBoundsSaveTimer = undefined
  const mode = hudBoundsPendingMode ?? hudMode
  hudBoundsPendingMode = undefined
  saveHudBounds(mode)
}

function applyHudWindowPreferences(preferences: Pick<HudPreferences, 'mode' | 'windowScale'>): void {
  const mode = isHudMode(preferences.mode) ? preferences.mode : hudMode
  const windowScale = normalizeHudWindowScale(preferences.windowScale, hudWindowScale)
  const window = usableWindow(hudWindow)
  const modeChanged = mode !== hudMode
  const scaleChanged = Math.abs(windowScale - hudWindowScale) >= 0.001
  if (!modeChanged && !scaleChanged) return
  const current = window?.getBounds()
  if (window) flushHudBoundsSave()
  hudMode = mode
  hudWindowScale = windowScale
  database?.setSetting('hud_mode_v1', mode)
  if (!window) return
  const bounds = restoredHudBounds(mode, windowScale, current)
  configureHudWindow(window, mode, bounds, true)
  saveHudBounds(mode)
  broadcast('hud:changed')
}

function createHudWindow(focus = true): void {
  if (hudWindow && !hudWindow.isDestroyed()) {
    revealHudWindow(hudWindow, focus)
    return
  }
  const preferences = hudService?.getPreferences()
  const storedMode = database?.getSetting('hud_mode_v1')
  hudMode = isHudMode(preferences?.mode) ? preferences.mode : isHudMode(storedMode) ? storedMode : 'compact'
  hudWindowScale = normalizeHudWindowScale(preferences?.windowScale)
  const geometry = HUD_WINDOW_GEOMETRY[hudMode]
  const legacy = hudMode === 'expanded' ? parseHudBounds('hud_bounds') : undefined
  const saved = restoredHudBounds(hudMode, hudWindowScale, undefined, legacy)
  const minimum = hudMinimumSize(hudMode, saved)
  const maximum = hudMaximumSize(hudMode, hudWindowScale)
  const icon = loadAppIcon()
  hudWindow = new BrowserWindow({
    width: saved.width,
    height: saved.height,
    x: saved.x,
    y: saved.y,
    minWidth: minimum.width,
    minHeight: minimum.height,
    maxWidth: Math.max(minimum.width, maximum.width),
    maxHeight: Math.max(minimum.height, maximum.height),
    frame: false,
    transparent: true,
    resizable: geometry.resizable,
    alwaysOnTop: true,
    skipTaskbar: true,
    hasShadow: false,
    backgroundColor: '#00000000',
    ...(icon ? { icon } : {}),
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      backgroundThrottling: false,
      autoplayPolicy: 'no-user-gesture-required'
    }
  })
  hudWindow.setIgnoreMouseEvents(hudClickThrough, { forward: true })
  hudWindow.on('move', queueHudBoundsSave)
  hudWindow.on('resize', queueHudBoundsSave)
  hudWindow.on('show', () => {
    const window = usableWindow(hudWindow)
    if (window) window.setAlwaysOnTop(true, 'screen-saver')
  })
  hudWindow.on('blur', flushHudBoundsSave)
  // Showing or focusing the HUD is presentation-only. The renderer derives
  // elapsed time from timestamps and remains subscribed while hidden, so a
  // visibility toggle must not checkpoint the database or rebuild snapshots.
  hudWindow.on('hide', flushHudBoundsSave)
  hudWindow.on('minimize', flushHudBoundsSave)
  hudWindow.on('close', (event) => { flushHudBoundsSave(); if (!quitting) { event.preventDefault(); hideHudWindow() } })
  saveHudBounds(hudMode)
  hudWindow.webContents.on('before-input-event', (event, input) => {
    if (input.key === 'Escape' || ((input.control || input.meta) && input.key.toLowerCase() === 'w')) {
      event.preventDefault()
      hideHudWindow()
    }
  })
  if (!app.isPackaged && process.env.ELECTRON_RENDERER_URL) void hudWindow.loadURL(`${process.env.ELECTRON_RENDERER_URL}#/hud`)
  else void hudWindow.loadFile(join(__dirname, '../renderer/index.html'), { hash: '/hud' })
  revealHudWindow(hudWindow, focus)
  refreshGoogleCalendar()
}

function hideHudMapWindow(): void {
  const window = usableWindow(hudMapWindow)
  if (window) window.close()
  const hud = usableWindow(hudWindow)
  if (hud?.isVisible()) hud.focus()
}

function createHudMapWindow(): void {
  const existing = usableWindow(hudMapWindow)
  if (existing) { existing.show(); existing.focus(); return }
  const parent = usableWindow(hudWindow)
  const workArea = screen.getDisplayMatching(parent?.getBounds() ?? screen.getPrimaryDisplay().workArea).workArea
  const width = Math.max(640, Math.min(1560, workArea.width - 32))
  const height = Math.max(520, Math.min(980, workArea.height - 32))
  const window = new BrowserWindow({
    x: workArea.x + Math.round((workArea.width - width) / 2),
    y: workArea.y + Math.round((workArea.height - height) / 2),
    width, height, minWidth: Math.min(640, width), minHeight: Math.min(520, height),
    parent, frame: false, resizable: true, show: false, alwaysOnTop: true,
    skipTaskbar: true, backgroundColor: '#0d0c12',
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'), nodeIntegration: false,
      // Map exists only while visible; never let Chromium throttle its input
      // because the always-on-top parent HUD overlaps its bounds.
      contextIsolation: true, sandbox: true, backgroundThrottling: false
    }
  })
  hudMapWindow = window
  window.setAlwaysOnTop(true, 'screen-saver')
  window.on('closed', () => { if (hudMapWindow === window) hudMapWindow = undefined })
  window.webContents.on('before-input-event', (event, input) => {
    if (input.key === 'Escape' || ((input.control || input.meta) && input.key.toLowerCase() === 'w')) {
      event.preventDefault()
      hideHudMapWindow()
    }
  })
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.once('ready-to-show', () => { if (!window.isDestroyed()) { window.show(); window.focus() } })
  if (!app.isPackaged && process.env.ELECTRON_RENDERER_URL) void window.loadURL(`${process.env.ELECTRON_RENDERER_URL}#/hud-map`)
  else void window.loadFile(join(__dirname, '../renderer/index.html'), { hash: '/hud-map' })
}

function timerWidgetBounds(): Electron.Rectangle {
  const workArea = screen.getPrimaryDisplay().workArea
  const stored = parseHudBounds('timer_widget_bounds_v1')
  const candidate = stored ?? hudBoundsFromTopRight('timer', 1, {
    right: workArea.x + workArea.width - 4,
    top: workArea.y
  })
  return clampHudBoundsToWorkArea({ ...candidate, width: HUD_WINDOW_GEOMETRY.timer.width, height: 40 }, 'timer', 1, workArea)
}

function configureTimerWidgetWindow(window: BrowserWindow, bounds: Electron.Rectangle): void {
  const limits = scaledHudLimits('timer', 1)
  const current = window.getBounds()
  window.setResizable(true)
  window.setMinimumSize(1, 1)
  window.setMaximumSize(
    Math.max(current.width, bounds.width, limits.maxWidth),
    Math.max(current.height, bounds.height, limits.maxHeight)
  )
  window.setBounds(clampHudBounds(bounds, 'timer', 1), false)
  window.setMinimumSize(limits.minWidth, limits.minHeight)
  window.setMaximumSize(limits.maxWidth, limits.maxHeight)
  window.setResizable(false)
}

function saveTimerWidgetBounds(): void {
  const window = usableWindow(timerWidgetWindow)
  if (!window || window.isMinimized()) return
  const bounds = window.getBounds()
  database?.setSetting('timer_widget_bounds_v1', JSON.stringify({ ...bounds, width: HUD_WINDOW_GEOMETRY.timer.width, height: 40 }))
}

function revealTimerWidgetWindow(window: BrowserWindow): void {
  if (window.isMinimized()) window.restore()
  const current = window.getBounds()
  const workArea = screen.getDisplayMatching(current).workArea
  const safe = clampHudBoundsToWorkArea(current, 'timer', 1, workArea)
  if (safe.x !== current.x || safe.y !== current.y || safe.width !== current.width || safe.height !== current.height) {
    configureTimerWidgetWindow(window, safe)
  }
  window.setIgnoreMouseEvents(false)
  window.webContents.setBackgroundThrottling(false)
  window.setAlwaysOnTop(true, 'screen-saver')
  window.showInactive()
  window.moveTop()
  refreshRevealedWindow(window)
}

function createTimerWidgetWindow(): void {
  const existing = usableWindow(timerWidgetWindow)
  if (existing) {
    revealTimerWidgetWindow(existing)
    return
  }
  const saved = timerWidgetBounds()
  const limits = scaledHudLimits('timer', 1)
  const icon = loadAppIcon()
  const window = new BrowserWindow({
    ...saved,
    minWidth: limits.minWidth,
    minHeight: limits.minHeight,
    maxWidth: limits.maxWidth,
    maxHeight: limits.maxHeight,
    frame: false,
    transparent: true,
    resizable: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    hasShadow: false,
    backgroundColor: '#00000000',
    ...(icon ? { icon } : {}),
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      backgroundThrottling: false,
      autoplayPolicy: 'no-user-gesture-required'
    }
  })
  timerWidgetWindow = window
  window.on('move', saveTimerWidgetBounds)
  window.on('show', () => window.setAlwaysOnTop(true, 'screen-saver'))
  window.on('hide', saveTimerWidgetBounds)
  window.on('close', (event) => {
    saveTimerWidgetBounds()
    if (!quitting) {
      event.preventDefault()
      hideTimerWidgetWindow()
    }
  })
  window.once('closed', () => {
    if (timerWidgetWindow === window) timerWidgetWindow = undefined
  })
  window.webContents.on('before-input-event', (event, input) => {
    if (input.key === 'Escape' || ((input.control || input.meta) && input.key.toLowerCase() === 'w')) {
      event.preventDefault()
      hideTimerWidgetWindow()
    }
  })
  if (!app.isPackaged && process.env.ELECTRON_RENDERER_URL) {
    void window.loadURL(`${process.env.ELECTRON_RENDERER_URL}#/hud?standaloneTimer=1`)
  } else {
    void window.loadFile(join(__dirname, '../renderer/index.html'), { hash: '/hud?standaloneTimer=1' })
  }
  revealTimerWidgetWindow(window)
}

function buildTray(): void {
  if (!tray) {
    const icon = loadAppIcon()
    tray = new Tray(icon ? icon.resize({ width: 20, height: 20 }) : nativeImage.createEmpty())
  }
  const trackingSettings = database?.getTimeTrackingSettings()
  const activeFocus = database?.getActiveFocusSession(false)
  const universalGodMode = database?.getUniversalGodMode()
  const godModeLocked = activeFocus?.godMode === true || universalGodMode?.active === true
  tray.setToolTip('TranscendenceOS Focus HUD')
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Show TranscendenceOS', click: () => {
      const window = usableWindow(mainWindow)
      if (window) {
        if (window.isMinimized()) window.restore()
        window.show()
        window.focus()
      } else {
        createWindow()
      }
    } },
    { label: 'Show Timer Widget (Ctrl+Alt+T)', click: () => createTimerWidgetWindow() },
    { label: 'Hide Timer Widget', enabled: Boolean(usableWindow(timerWidgetWindow)?.isVisible()), click: () => hideTimerWidgetWindow() },
    { label: 'Toggle Focus HUD (Ctrl+Alt+F)', click: () => toggleHudWindow() },
    { label: 'Hide Focus HUD (Ctrl+Alt+X)', click: () => hideHudWindow() },
    {
      label: 'Test completion celebration',
      submenu: [
        { label: 'Selected style', click: () => showCelebrationOverlay('Test goal completed') },
        { label: 'Flame', click: () => showCelebrationOverlay('Test goal completed', 'flame') },
        { label: 'Neko Cat Ears', click: () => showCelebrationOverlay('Test goal completed', 'cat') }
      ]
    },
    { label: 'HUD click-through (Ctrl+Alt+C)', type: 'checkbox', checked: hudClickThrough, click: () => {
      setHudClickThrough(!hudClickThrough)
    } },
    ...(godModeLocked ? [] : [{
        label: trackingSettings?.trackingPaused ? 'Resume tracking' : 'Pause tracking',
        click: () => {
          if (!database) return
          database.setTimeTrackingSettings({ trackingPaused: !database.getTimeTrackingSettings().trackingPaused })
          syncGodModeBlockerLifecycle()
          buildTray()
          broadcast('focus:changed')
          broadcast('hud:changed')
        }
      }]),
    ...(universalGodMode?.active === true
      ? [{ label: `GOD MODE → ${universalGodMode.targetTitle || 'Assigned target'}`, enabled: false }]
      : activeFocus?.godMode === true
        ? [{ label: 'End GOD MODE session', click: () => { database?.stopFocusSession(false); closeGodModeBlocker(); buildTray(); broadcast('focus:changed'); broadcast('hud:changed') } }]
      : activeFocus?.status === 'running'
        ? [{ label: 'Pause focus session', click: () => { database?.pauseFocusSession('tray'); buildTray(); broadcast('focus:changed'); broadcast('hud:changed') } }]
        : []),
    { type: 'separator' },
    ...(godModeLocked
      ? [{ label: 'Quit locked by GOD MODE', enabled: false }]
      : [{ label: 'Quit', click: () => app.quit() }])
  ]))
}

if (!ownsSingleInstance) {
  app.quit()
} else {
  app.on('second-instance', (_event, commandLine) => {
    if (serverWindow && !serverWindow.isDestroyed()) {
      if (serverWindow.isMinimized()) serverWindow.restore()
      serverWindow.show()
      serverWindow.focus()
      return
    }
    if (commandLine.includes('--timer-widget')) createTimerWidgetWindow()
    else showMainApp()
  })
}

if (ownsSingleInstance) app.whenReady().then(() => {
  if (process.platform === 'win32') {
    // Electron initializes the Windows shell integration during `ready`. Apply
    // the packaged AppUserModelID again afterward so that initialization cannot
    // replace our early process identity with Electron's fallback identity.
    app.setAppUserModelId(WINDOWS_APP_USER_MODEL_ID)
  }
  Menu.setApplicationMenu(null)
  session.defaultSession.setPermissionRequestHandler((_webContents, _permission, callback) => callback(false))
  registerShellIpc()
  const serverConnection = readServerConnection()
  if (serverConnection.enabled && serverConnection.url) {
    // Server mode: the local database, HUD and activity watcher stay closed and untouched.
    serverWindow = startServerWindow(serverConnection.url, loadAppIcon())
    return
  }
  const userDataPath = process.env.TRANSCENDENCE_USER_DATA || app.getPath('userData')
  const databasePath = join(userDataPath, 'transcendence-os.sqlite')
  database = new AppDatabase(databasePath)
  soundtrackService = new SoundtrackService(database, (state) => {
    BrowserWindow.getAllWindows()
      .filter((window) => !window.isDestroyed() && !window.webContents.isDestroyed())
      .forEach((window) => window.webContents.send('soundtrack:changed', state))
  })
  protocol.handle('transcendence-media', (request) => {
    try {
      const url = new URL(request.url)
      const trackId = url.hostname === 'track' ? decodeURIComponent(url.pathname.replace(/^\//, '')) : ''
      const mediaPath = trackId ? soundtrackService?.mediaPath(trackId) : undefined
      return mediaPath
        ? net.fetch(pathToFileURL(mediaPath).toString())
        : new Response('Soundtrack not found.', { status: 404 })
    } catch {
      return new Response('Invalid soundtrack request.', { status: 400 })
    }
  })
  accountingService = new AccountingService(databasePath, database, () => {
    BrowserWindow.getAllWindows().filter((window) => !window.isDestroyed() && !window.webContents.isDestroyed())
      .forEach((window) => { window.webContents.send('planning:changed'); window.webContents.send('hud:changed') })
  })
  accountingSyncService = new AccountingSyncService(accountingService, app.getVersion(), {
    get: () => {
      const encrypted = database?.getSecret('accounting_sync_secret_v1')
      if (!encrypted || !safeStorage.isEncryptionAvailable()) return undefined
      try { return safeStorage.decryptString(encrypted) } catch { return undefined }
    },
    set: (value) => {
      if (!database || !safeStorage.isEncryptionAvailable()) throw new Error('Windows credential encryption is unavailable.')
      database.saveSecret('accounting_sync_secret_v1', safeStorage.encryptString(value))
    },
    clear: () => database?.deleteSecret('accounting_sync_secret_v1')
  })
  const alignAccountingWithTeam = (): void => {
    if (!database || !accountingService || !accountingSyncService) return
    const teamSpace = database.getSetting('company_sync_sync_space_id_v1')
    const teamSecret = database.getSecret('company_sync_secret_v1')
    const alignedSpace = database.getSetting('accounting_aligned_team_space_v1')
    if (!teamSpace && alignedSpace && accountingService.getStateValue('sync_space_id') === alignedSpace) {
      accountingSyncService.revoke()
      database.deleteSetting('accounting_aligned_team_space_v1')
      return
    }
    if (!teamSpace || !teamSecret || database.companyMembers().length < 2) return
    if (accountingService.getStateValue('sync_space_id') === teamSpace
      && database.getSecret('accounting_sync_secret_v1')?.equals(teamSecret)) {
      if (alignedSpace !== teamSpace) database.setSetting('accounting_aligned_team_space_v1', teamSpace)
      return
    }
    accountingSyncService.stop()
    accountingService.setStateValue('sync_space_id', teamSpace)
    accountingService.setStateValue('pair_salt', database.getSetting('company_sync_pair_salt_v1') ?? '')
    database.saveSecret('accounting_sync_secret_v1', teamSecret)
    database.setSetting('accounting_aligned_team_space_v1', teamSpace)
  }
  companyService = new CompanyService(database, app.getVersion(), {
    get: () => {
      const encrypted = database?.getSecret('company_sync_secret_v1')
      if (!encrypted || !safeStorage.isEncryptionAvailable()) return undefined
      try { return safeStorage.decryptString(encrypted) } catch { return undefined }
    },
    set: (value) => {
      if (!database || !safeStorage.isEncryptionAvailable()) throw new Error('OS credential encryption is unavailable.')
      database.saveSecret('company_sync_secret_v1', safeStorage.encryptString(value))
    },
    clear: () => database?.deleteSecret('company_sync_secret_v1')
  }, () => {
    BrowserWindow.getAllWindows().filter((window) => !window.isDestroyed() && !window.webContents.isDestroyed())
      .forEach((window) => { window.webContents.send('company:changed'); window.webContents.send('company:data-changed'); window.webContents.send('planning:changed'); window.webContents.send('hud:changed') })
    void planningService?.syncAssignedCompanyCalendar().catch(() => undefined)
  }, () => {
    BrowserWindow.getAllWindows().filter((window) => !window.isDestroyed() && !window.webContents.isDestroyed())
      .forEach((window) => window.webContents.send('company:changed'))
  }, () => {
    alignAccountingWithTeam()
    accountingService?.refreshCompanyMetrics()
  })
  alignAccountingWithTeam()
  const doctrineDirectory = join(app.getAppPath(), 'resources', 'doctrine')
  database.seed(doctrineDirectory)
  accountingService.refreshCompanyMetrics()
  if (database.companyMembers().length > 1) {
    void companyService.openLive().catch((error) => companyService?.setSyncStatus({ state: 'error', active: false, message: String(error) }))
  }
  void maintainRollingBackups({ database, databasePath, userDataPath }).catch((error) => {
    try {
      appendFileSync(join(userDataPath, 'startup-error.log'), `[${new Date().toISOString()}] Automatic backup failed: ${error instanceof Error ? error.message : String(error)}\n`)
    } catch {
      // Backup failures remain non-fatal and never reset or replace live data.
    }
  })
  database.recoverInterruptedTracking()
  universalGodModeWasActive = database.getUniversalGodMode().active
  if (process.platform === 'win32' && app.isPackaged) {
    const storedLaunchPreference = database.getSetting('launch_on_startup')
    const launchOnStartup = storedLaunchPreference === undefined || storedLaunchPreference !== '0'
    if (storedLaunchPreference === undefined) database.setSetting('launch_on_startup', '1')
    app.setLoginItemSettings({ openAtLogin: launchOnStartup, path: process.execPath, args: ['--hidden'] })
    ensureTimerWidgetShortcut()
  }
  activityWatcher = new WindowsActivityWatcher()
  activityBlocker = new WindowsActivityBlocker()
  activityWatcher.onSample((sample) => {
    void (async () => {
    activityWatcherHealthy = true
    lastActivitySampleAt = Date.now()
    try {
      const trackingSettings = database?.getTimeTrackingSettings()
      const idleSeconds = systemIdleSeconds()
      const focusBefore = database?.getActiveFocusSession(false)
      const focusBeforeKey = focusBefore ? `${focusBefore.id}:${focusBefore.status}` : ''
      database?.ingestActivitySample({
        ...sample,
        idle: Boolean(trackingSettings && idleSeconds >= trackingSettings.idleThresholdSeconds)
      })
      const universalCompleted = reconcileUniversalGodModeCompletion()
      const focusAfter = database?.getActiveFocusSession(false)
      const focusAfterKey = focusAfter ? `${focusAfter.id}:${focusAfter.status}` : ''
      const godModeBlock = database?.consumeGodModeBlock()
      const distractionAlert = database?.consumeDistractionAlert()
      if (godModeBlock) {
        await activityBlocker?.close(godModeBlock)
        presentGodModeBlock(godModeBlock)
      } else if (distractionAlert) {
        await activityBlocker?.close(distractionAlert)
        presentDistractionAlert(distractionAlert)
      }
      syncGodModeBlockerLifecycle()
      broadcastActivityChanged(Boolean(godModeBlock || distractionAlert), universalCompleted || focusBeforeKey !== focusAfterKey)
    } catch {
      // A transient foreground-window race must never interrupt focus tracking.
    }
    })().catch(() => {
      // Blocking is fail-safe: an unexpected helper or overlay error cannot crash Electron.
    })
  })
  activityWatcher.onDiagnostic((diagnostic) => {
    if (diagnostic.type === 'process-error' || diagnostic.type === 'process-exit') {
      activityWatcherHealthy = false
      presentGodModeWatcherFailure()
    }
  })
  const syncActivityWatcher = (): void => {
    const trackingSettings = database?.getTimeTrackingSettings()
    const universalGodModeActive = database?.getUniversalGodMode().active === true
    const shouldRun = process.platform === 'win32'
      && process.env.NODE_ENV !== 'test'
      && trackingSettings?.watcherEnabled === true
      && (trackingSettings.trackingPaused === false || universalGodModeActive)
    if (shouldRun && !activityWatcher?.isStarted) {
      activityWatcherHealthy = false
      try { activityWatcher?.start() } catch { /* The settings page remains available if Windows blocks the helper. */ }
    } else if (!shouldRun && activityWatcher?.isStarted) {
      activityWatcherHealthy = false
      activityWatcher.stop()
    }
  }
  syncActivityWatcher()
  activityWatcherSettingsTimer = setInterval(syncActivityWatcher, 5_000)
  googleCalendarService = new GoogleCalendarService({
    store: {
      getSetting: (key) => database?.getSetting(key),
      setSetting: (key, value) => database?.setSetting(key, value),
      deleteSetting: (key) => database?.deleteSetting(key),
      getSecret: (key) => {
        const encrypted = database?.getSecret(key)
        if (!encrypted || !safeStorage.isEncryptionAvailable()) return undefined
        try { return safeStorage.decryptString(encrypted) } catch { return undefined }
      },
      setSecret: (key, value) => {
        if (!database || !safeStorage.isEncryptionAvailable()) throw new Error('OS credential encryption is unavailable.')
        database.saveSecret(key, safeStorage.encryptString(value))
      },
      deleteSecret: (key) => database?.deleteSecret(key)
    },
    browser: { openExternal: (url) => shell.openExternal(url) },
    onChanged: (state) => {
      const wasConnected = latestGoogleCalendarState.status === 'connected'
      applyGoogleCalendarState(state)
      if (!wasConnected && latestGoogleCalendarState.status === 'connected') {
        void planningService?.syncAssignedCompanyCalendar().catch(() => undefined)
      }
    }
  })
  createWindow(!launchedHidden)
  // v1.6.40 briefly reused the main HUD preference for the shortcut widget.
  // Restore that accidental mode once; the timer is now an independent window.
  if (hudService?.getPreferences().mode === 'timer') hudService.setPreferences({ mode: 'compact' })
  if (launchedTimerWidget) createTimerWidgetWindow()
  else createHudWindow(false)
  void googleCalendarService.start().catch(() => undefined)
  buildTray()
  globalShortcut.register('CommandOrControl+Alt+F', () => toggleHudWindow())
  globalShortcut.register('CommandOrControl+Alt+T', () => toggleTimerWidgetWindow())
  globalShortcut.register('CommandOrControl+Alt+C', () => setHudClickThrough(!hudClickThrough))
  globalShortcut.register('CommandOrControl+Alt+X', () => hideHudWindow())
  focusCheckpointTimer = setInterval(() => {
    const currentDatabase = database
    if (!currentDatabase) return
    syncGodModeBlockerLifecycle()
    reconcileUniversalGodModeCompletion()
    const universalGodMode = currentDatabase.getUniversalGodMode()
    if (universalGodMode.active !== universalGodModeWasActive) {
      universalGodModeWasActive = universalGodMode.active
      buildTray()
      broadcast('focus:changed')
      broadcast('hud:changed')
    }
    if (universalGodMode.active && (!activityWatcherHealthy || Date.now() - lastActivitySampleAt > ACTIVITY_HEARTBEAT_STALE_MS)) {
      presentGodModeWatcherFailure()
    }
    if (!universalGodMode.active && godModeBlockSignal?.scope === 'universal') closeGodModeBlocker()
    currentDatabase.expireStaleAutomaticTracking(new Date(), false)
    const active = currentDatabase.getActiveFocusSession()
    if (active?.status !== 'running') return
    const timerStyle = String(active.timerStyle ?? '')
    const timerTargetSeconds = Math.max(0, Number(active.targetMinutes ?? 0) * 60)
    const timerElapsedSeconds = Math.max(0, Number(active.elapsedSeconds ?? 0))
    if ((timerStyle === 'countdown' || timerStyle === 'stopwatch') && timerTargetSeconds > 0 && timerElapsedSeconds >= timerTargetSeconds) {
      const exactEnd = new Date(Date.now() - Math.max(0, timerElapsedSeconds - timerTargetSeconds) * 1000)
      currentDatabase.stopFocusSession(true, exactEnd)
      syncGodModeBlockerLifecycle()
      buildTray()
      broadcast('focus:changed')
      broadcast('hud:changed')
      return
    }
    const idleSeconds = systemIdleSeconds()
    const idleThreshold = currentDatabase.getTimeTrackingSettings().idleThresholdSeconds
    if (idleSeconds >= idleThreshold) {
      if (active.godMode === true) currentDatabase.suspendFocusAccounting('idle', idleSeconds)
      else if (active.automatic === true) currentDatabase.stopFocusSession(false, new Date(Date.now() - idleSeconds * 1000))
      else currentDatabase.pauseFocusSession('idle', idleSeconds)
      syncGodModeBlockerLifecycle()
      broadcast('focus:changed')
      broadcast('hud:changed')
      return
    }
    if (active.godMode === true && (!activityWatcherHealthy || Date.now() - lastActivitySampleAt > ACTIVITY_HEARTBEAT_STALE_MS)) {
      if (active.accountingSuspended !== true) {
        const sessionStart = Date.parse(String(active.sessionStartedAt ?? active.startedAt ?? active.checkpointAt ?? ''))
        const fallbackCutoff = Number.isFinite(sessionStart) ? sessionStart : Date.now()
        const accountingCutoff = Math.max(lastActivitySampleAt || fallbackCutoff, fallbackCutoff)
        currentDatabase.suspendFocusAccounting('activity_watcher_unavailable', 0, new Date(accountingCutoff))
      }
      presentGodModeWatcherFailure()
      broadcast('focus:changed')
      broadcast('hud:changed')
      return
    }
    currentDatabase.checkpointFocusSession()
    const resistanceReward = currentDatabase.reconcileActiveResistanceRewards()
    if (resistanceReward) broadcast('hud:changed')
  }, 15_000)
  setInterval(() => {
    maybeNotifyFitness()
    maybeNotifyGoalMomentum()
  }, 10 * 60_000)
  maybeNotifyGoalMomentum()
  powerMonitor.on('suspend', () => {
    const active = database?.getActiveFocusSession(false)
    if (active?.status === 'running') {
      activityWatcherHealthy = false
      if (active.godMode === true) database?.suspendFocusAccounting('suspend')
      else if (active.automatic === true) database?.stopFocusSession(false)
      else database?.pauseFocusSession('suspend')
      syncGodModeBlockerLifecycle()
      broadcast('focus:changed')
      broadcast('hud:changed')
    }
  })
  powerMonitor.on('resume', () => {
    activityWatcherHealthy = false
    refreshGoogleCalendar()
  })
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
}).catch((error: unknown) => {
  const detail = error instanceof Error ? (error.stack || error.message) : String(error)
  console.error('TranscendenceOS failed during startup:', detail)
  try {
    appendFileSync(
      join(app.getPath('userData'), 'startup-error.log'),
      `[${new Date().toISOString()}] ${detail}\n\n`,
      'utf8'
    )
  } catch {
    // The visible error below remains available if the log directory is unavailable.
  }
  dialog.showErrorBox(
    'TranscendenceOS could not start',
    `Your data was not reset or deleted.\n\n${error instanceof Error ? error.message : String(error)}\n\nA diagnostic was saved to startup-error.log.`
  )
  app.quit()
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

app.on('before-quit', (event) => {
  if (serverWindow) return
  const active = database?.getActiveFocusSession(false)
  if (active?.godMode === true || database?.getUniversalGodMode().active === true) {
    event.preventDefault()
    quitting = false
    showMainApp()
    createHudWindow()
    buildTray()
    return
  }
  quitting = true
  closeGodModeBlocker()
  closeCelebrationOverlay()
  completionBaseline = undefined
  flushHudBoundsSave()
  globalShortcut.unregisterAll()
  if (activityWatcherSettingsTimer) clearInterval(activityWatcherSettingsTimer)
  if (focusCheckpointTimer) clearInterval(focusCheckpointTimer)
  activityWatcherSettingsTimer = undefined
  focusCheckpointTimer = undefined
  activityWatcher?.stop()
  activityWatcher = undefined
  googleCalendarService?.stop()
  accountingSyncService?.stop()
  accountingSyncService = undefined
  companyService?.stop()
  companyService = undefined
  accountingService?.close()
  accountingService = undefined
  soundtrackService = undefined
  hudService = undefined
  googleCalendarService = undefined
  if (active?.automatic === true) database?.stopFocusSession(false)
  else database?.pauseFocusSession('app_exit')
  database?.close()
  database = undefined
})
