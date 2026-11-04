import { createTranscendenceApi, type TranscendenceTransport } from '@shared/api-client'
import { decodeWire, encodeWire } from '@shared/wire-codec'

// Browser implementation of the TranscendenceApi: every IPC channel becomes a
// POST to /api/rpc/<channel>, and main-process broadcasts arrive over one
// Server-Sent Events stream. File dialogs become the browser's file picker
// (before the call) and downloads (after it).

let csrfToken = ''
let onUnauthorized: (() => void) | undefined
const clientId = (crypto.randomUUID?.() ?? `${Date.now()}${Math.random()}`).replace(/[^A-Za-z0-9]/g, '').slice(0, 32)

export function setCsrfToken(token: string): void { csrfToken = token }
export function setUnauthorizedHandler(handler: () => void): void { onUnauthorized = handler }

/** Channels whose desktop handler opens a file dialog: pick files in the browser first. */
const FILE_PICKERS: Record<string, { accept: string; multiple?: boolean }> = {
  'accounting:import-json': { accept: '.json,application/json' },
  'integration:import-pdf': { accept: '.pdf,application/pdf' },
  'data:restore': { accept: '.sqlite,.db' },
  'soundtrack:import': { accept: '.mp3,audio/mpeg', multiple: true }
}

/** Argument-free change events. After a reconnect they are replayed so pages refetch anything missed. */
const REFRESH_CHANNELS = ['planning:changed', 'company:changed', 'company:data-changed', 'focus:changed', 'time-tracking:changed', 'hud:changed', 'google-calendar:changed']

function pickFiles(accept: string, multiple = false): Promise<File[]> {
  return new Promise((resolve) => {
    const input = document.createElement('input')
    input.type = 'file'
    input.accept = accept
    input.multiple = multiple
    input.style.display = 'none'
    document.body.append(input)
    let settled = false
    const finish = (files: File[]): void => {
      if (settled) return
      settled = true
      input.remove()
      resolve(files)
    }
    input.addEventListener('change', () => finish([...(input.files ?? [])]), { once: true })
    input.addEventListener('cancel', () => finish([]), { once: true })
    input.click()
  })
}

async function uploadFile(file: File): Promise<string> {
  const response = await fetch('/api/uploads', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/octet-stream', 'X-CSRF-Token': csrfToken, 'X-File-Name': encodeURIComponent(file.name) },
    body: file
  })
  const payload = await response.json().catch(() => ({})) as { id?: string; error?: string }
  if (!response.ok || !payload.id) throw new Error(payload.error ?? `Uploading ${file.name} failed.`)
  return payload.id
}

function startDownload(url: string, filename: string): void {
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.rel = 'noopener'
  document.body.append(link)
  link.click()
  link.remove()
}

export function applyZoom(factor: unknown): void {
  // The app zoom is for the main window; the HUD windows size themselves with the HUD's own scale (as on the desktop).
  if (/^#\/hud/.test(window.location.hash)) return
  const value = Number(factor)
  document.documentElement.style.setProperty('zoom', Number.isFinite(value) && value !== 1 ? String(value) : '')
}

/** The hole.fm desktop app (apps/desktop/preload.cjs) exposes this to Self pages: it owns the floating HUD windows. */
type HolefmShell = { version: number; calendar?: boolean; godMode?: boolean; invoke: (channel: string, ...args: unknown[]) => Promise<unknown>; onClickThrough: (callback: (enabled: boolean) => void) => () => void }
export function holefmShell(): HolefmShell | undefined {
  return (window as unknown as { holefmShell?: HolefmShell }).holefmShell
}
/** The hole.fm desktop app watches the foreground window and shows the God Mode blocker (owner 2026-10-21). */
export function godModeEnforcerAvailable(): boolean {
  return window.transcendence?.runtime?.kind === 'desktop' || holefmShell()?.godMode === true
}
/** The desktop app reaches the server through this page (its session and CSRF token): God Mode channels only. */
const ENFORCER_CHANNELS = new Set(['god-mode:enforcer-sample', 'god-mode:enforcer-tick', 'god-mode:enforcer-return', 'god-mode:enforcer-end'])
if (typeof window !== 'undefined' && (window as unknown as { holefmShell?: HolefmShell }).holefmShell?.godMode === true) {
  Object.defineProperty(window, '__holefmEnforcer', {
    value: Object.freeze({
      call: (channel: string, ...args: unknown[]): Promise<unknown> => {
        if (!ENFORCER_CHANNELS.has(channel)) return Promise.reject(new Error('Not a God Mode channel.'))
        if (!csrfToken) return Promise.reject(new Error('Not signed in yet.'))
        return serverInvoke(channel, ...args)
      }
    })
  })
}
/** Window actions the desktop app performs instead of the server (which has no windows). */
const SHELL_WINDOWS: Record<string, string> = {
  'focus:hud-show': 'hud:show', 'focus:hud-hide': 'hud:hide', 'focus:map-show': 'map:show', 'focus:map-hide': 'map:hide',
  'focus:hud-click-through': 'hud:toggle-click-through', 'hud:fit-content': 'hud:fit'
}

async function invoke(channel: string, ...args: unknown[]): Promise<unknown> {
  const desktop = holefmShell()
  if (desktop?.calendar && (channel === 'google-calendar:connect' || channel === 'google-calendar:import-credentials')) {
    await desktop.invoke(channel.replace('google-calendar:', 'calendar:'))
    return (await serverInvoke('hud:snapshot') as { calendar: unknown }).calendar
  }
  const local = desktop ? SHELL_WINDOWS[channel] : undefined
  if (desktop && local) {
    const result = await desktop.invoke(local, ...args)
    if (channel === 'focus:hud-click-through') dispatch('focus:click-through', [result])
    return result
  }
  const result = await serverInvoke(channel, ...args)
  // The HUD's mode and size are saved on the server; the desktop app sizes its window to match, including when the HUD first
  // loads (its snapshot carries the saved mode and scale), or the window keeps the wrong size and refuses to fit the content.
  if (desktop && (channel === 'hud:set-mode' || channel === 'hud:set-preferences' || channel === 'hud:snapshot')) {
    const preferences = (result as { preferences?: unknown } | undefined)?.preferences
    if (preferences) void desktop.invoke('hud:preferences', preferences).catch(() => undefined)
  }
  return result
}

/**
 * Restore this account's workspace from a database copy the hole.fm desktop app took on this computer (owner 2026-10-15:
 * "migrate data from the PC to the new stuff"): the same server restore as Settings → Restore backup, without a file picker.
 */
export async function restoreFromBytes(bytes: Uint8Array, name = 'transcendence-os.sqlite'): Promise<void> {
  const id = await uploadFile(new File([bytes as BlobPart], name, { type: 'application/octet-stream' }))
  const response = await fetch('/api/rpc/data:restore', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken, 'X-Client-Id': clientId },
    body: encodeWire({ args: [], uploads: [id] })
  })
  const payload = decodeWire<{ ok?: boolean; error?: string }>(await response.text())
  if (!payload?.ok) throw new Error(payload?.error ?? `The server could not restore it (${response.status}).`)
}

async function serverInvoke(channel: string, ...args: unknown[]): Promise<unknown> {
  const picker = FILE_PICKERS[channel]
  const uploads = picker ? await Promise.all((await pickFiles(picker.accept, picker.multiple)).map(uploadFile)) : []
  const send = () => fetch(`/api/rpc/${channel}`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken, 'X-Client-Id': clientId },
    body: encodeWire({ args, uploads })
  })
  let response = await send()
  // The workspace reloads after a restore and the server restarts on an update: a call caught in that second gets one retry.
  if ((response.status === 502 || response.status === 503) && !uploads.length) {
    await new Promise((done) => setTimeout(done, 1500))
    response = await send()
  }
  if (response.status === 401) {
    onUnauthorized?.()
    throw new Error('Your session ended. Sign in again.')
  }
  const text = await response.text()
  let payload: { ok?: boolean; result?: unknown; error?: string; downloads?: Array<{ url: string; filename: string }> } | undefined
  try {
    payload = decodeWire(text)
  } catch {
    throw new Error(response.ok ? 'The server sent an unreadable reply.' : `The server is unavailable (${response.status}).`)
  }
  if (!payload?.ok) throw new Error(payload?.error ?? `The server could not complete that (${response.status}).`)
  for (const download of payload.downloads ?? []) startDownload(download.url, download.filename)
  if (channel === 'app:zoom:get' || channel === 'app:zoom:set') applyZoom(payload.result)
  return payload.result
}

const listeners = new Map<string, Set<(...args: unknown[]) => void>>()
let events: EventSource | undefined
let connectedOnce = false

function dispatch(channel: string, args: unknown[]): void {
  for (const listener of listeners.get(channel) ?? []) {
    try { listener(...args) } catch (error) { console.error(`Listener for ${channel} failed`, error) }
  }
}

function ensureEvents(): void {
  if (events) return
  events = new EventSource(`/api/events?client=${clientId}`, { withCredentials: true })
  events.onmessage = (message) => {
    try {
      const { channel, args } = decodeWire<{ channel: string; args: unknown[] }>(message.data)
      dispatch(channel, Array.isArray(args) ? args : [])
    } catch { /* Ignore malformed frames. */ }
  }
  events.onopen = () => {
    if (connectedOnce) for (const channel of REFRESH_CHANNELS) dispatch(channel, [])
    connectedOnce = true
  }
}

export function closeEvents(): void {
  events?.close()
  events = undefined
  connectedOnce = false
}

const transport: TranscendenceTransport = {
  invoke,
  subscribe(channel, listener) {
    ensureEvents()
    const set = listeners.get(channel) ?? new Set()
    set.add(listener)
    listeners.set(channel, set)
    return () => { set.delete(listener) }
  }
}

export function installWebApi(): void {
  window.transcendence = createTranscendenceApi(transport, { kind: 'web' })
  // Click-through toggled from the hole.fm tray reaches the HUD page like the desktop app's own event.
  holefmShell()?.onClickThrough((enabled) => dispatch('focus:click-through', [enabled]))
}
