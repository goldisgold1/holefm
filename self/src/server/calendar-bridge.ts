import { randomUUID } from 'node:crypto'
import { z } from 'zod'
import { adaptGoogleCalendarState, emptyGoogleCalendarState } from '../main/google-calendar-state.js'
import type { GoogleCalendarHudState as LocalState } from '../main/google-calendar.js'
import type { GoogleCalendarTaskCreateInput, GoogleCalendarTaskPriority } from '../shared/contracts.js'
import type { PlannerCalendar } from '../main/planning-service.js'

// Google credentials stay in the desktop's OS vault. Only calendar data and
// allowlisted operations cross this account-scoped, authenticated bridge.
const text = z.string().max(4096)
const id = z.string().min(1).max(1024)
const eventSchema = z.object({
  id, remoteId: id, calendarId: id, calendarName: text, title: text,
  start: z.string().max(100), end: z.string().max(100),
  calendarColor: text.optional(), colorId: text.optional(), etag: text.optional(),
  allDay: z.boolean().optional(), eventType: text.optional(), transparency: text.optional(),
  recurringEventId: text.optional(), originalStartTime: text.optional()
})
const stateSchema = z.object({
  status: z.enum(['not_configured', 'disconnected', 'connecting', 'connected', 'offline', 'reauthorization_required']),
  current: eventSchema.nullable(), next: eventSchema.nullable(),
  agenda: z.array(eventSchema).max(2000), priorities: z.array(eventSchema).max(2000).optional(),
  calendars: z.array(z.object({ id, name: text, primary: z.boolean(), selected: z.boolean(), accessRole: text.optional(), color: text.optional() })).max(100),
  selectedCalendarIds: z.array(id).max(100), failedCalendarIds: z.array(id).max(100),
  overlapCount: z.number().int().min(0).max(10000), stale: z.boolean(),
  timezone: z.string().max(100), lastSyncedAt: z.string().max(100).optional(), message: text.optional()
})

type Store = { getSetting(key: string): string | undefined; setSetting(key: string, value: string): unknown }
type Command = { id: string; method: string; args: unknown[] }
type Pending = { command: Command; resolve(value: unknown): void; reject(error: Error): void; timer: ReturnType<typeof setTimeout> }
const CACHE_KEY = 'desktop_calendar_public_cache_v1'
const OFFLINE = 'Open hole.fm on your connected computer to sync Calendar.'

export class DesktopCalendarBridge {
  private cached?: LocalState
  private provider?: { client: string; lease: string; seen: number }
  private readonly pending = new Map<string, Pending>()
  private queue: Command[] = []
  private wake?: () => void
  private readonly expiry: ReturnType<typeof setInterval>

  constructor(private readonly store: Store, private readonly changed: () => void,
    private readonly leaseMs = 75_000, private readonly requestMs = 35_000) {
    try { this.cached = stateSchema.parse(JSON.parse(store.getSetting(CACHE_KEY) ?? 'null')) } catch { /* No synced calendar yet. */ }
    this.expiry = setInterval(() => { if (this.provider && !this.online()) this.offline() }, Math.min(5000, leaseMs))
    this.expiry.unref?.()
  }

  private online(): boolean { return Boolean(this.provider && Date.now() - this.provider.seen < this.leaseMs) }
  private check(lease: unknown): void {
    if (!this.online() || typeof lease !== 'string' || lease !== this.provider?.lease) throw new Error('Calendar computer disconnected. Reconnect from hole.fm.')
    this.provider!.seen = Date.now()
  }

  register(client: unknown): { lease: string } {
    if (typeof client !== 'string' || !/^[A-Za-z0-9_-]{8,64}$/.test(client)) throw new Error('Invalid calendar computer.')
    if (this.online() && this.provider?.client !== client) throw new Error('Another computer is syncing this Calendar. Disconnect it first.')
    if (this.provider) this.offline()
    this.provider = { client, lease: randomUUID(), seen: Date.now() }
    return { lease: this.provider.lease }
  }

  publish(lease: unknown, input: unknown): void {
    this.check(lease)
    this.acceptState(input)
  }

  private acceptState(input: unknown): void {
    const clean = stateSchema.parse(input)
    const serialized = JSON.stringify(clean)
    if (JSON.stringify(this.cached) === serialized) return
    this.cached = clean
    this.store.setSetting(CACHE_KEY, serialized)
    this.changed()
  }

  getState(): ReturnType<typeof emptyGoogleCalendarState> {
    if (!this.cached) return { ...emptyGoogleCalendarState(), message: OFFLINE }
    const state = adaptGoogleCalendarState(this.cached)
    if (this.online()) return state
    return { ...state, status: state.status === 'disconnected' ? 'disconnected' : 'offline', current: null, next: null, stale: true, message: OFFLINE }
  }

  state = async (): Promise<ReturnType<typeof emptyGoogleCalendarState>> => this.getState()

  async poll(lease: unknown, signal?: AbortSignal): Promise<{ commands: Command[] }> {
    this.check(lease)
    if (this.wake) throw new Error('A calendar poll is already open.')
    if (!this.queue.length && !signal?.aborted) await new Promise<void>((resolve) => {
      const done = (): void => { clearTimeout(timer); signal?.removeEventListener('abort', done); if (this.wake === done) this.wake = undefined; resolve() }
      const timer = setTimeout(done, 20_000)
      signal?.addEventListener('abort', done, { once: true })
      this.wake = done
    })
    this.check(lease)
    return { commands: this.queue.splice(0, 8) }
  }

  respond(lease: unknown, input: Record<string, unknown>): void {
    this.check(lease)
    const entry = this.pending.get(String(input.id))
    if (!entry) throw new Error('This calendar operation expired.')
    this.pending.delete(entry.command.id)
    clearTimeout(entry.timer)
    if (input.error) { entry.reject(new Error(String(input.error).slice(0, 400))); return }
    try {
      const method = entry.command.method
      let result: unknown
      if (method === 'listPlannerEvents') result = z.array(eventSchema).max(10000).parse(input.result)
      else if (method === 'getPlannerEvent') result = input.result == null ? undefined : eventSchema.parse(input.result)
      else if (method === 'savePlannerEvent') result = eventSchema.parse(input.result)
      else if (method === 'deletePlannerEvent') result = undefined
      else { this.acceptState(input.result); result = this.getState() }
      entry.resolve(result)
    } catch { entry.reject(new Error('The calendar computer sent an invalid response.')) }
  }

  unregister(lease: unknown): void { this.check(lease); this.offline() }

  private offline(): void {
    this.provider = undefined
    this.wake?.()
    this.queue = []
    for (const entry of this.pending.values()) { clearTimeout(entry.timer); entry.reject(new Error(OFFLINE)) }
    this.pending.clear()
    this.changed()
  }

  private request<T>(method: string, args: unknown[] = []): Promise<T> {
    if (!this.online()) return Promise.reject(new Error(OFFLINE))
    if (this.pending.size >= 40) return Promise.reject(new Error('Calendar is busy. Try again shortly.'))
    return new Promise<T>((resolve, reject) => {
      const command = { id: randomUUID(), method, args }
      const timer = setTimeout(() => {
        this.pending.delete(command.id)
        this.queue = this.queue.filter((item) => item.id !== command.id)
        reject(new Error('Calendar sync timed out. Open hole.fm on your connected computer and retry.'))
      }, this.requestMs)
      this.pending.set(command.id, { command, resolve: (value) => resolve(value as T), reject, timer })
      this.queue.push(command)
      this.wake?.()
    })
  }

  // OAuth UI is opened only by an explicit click in the native app, never by a web RPC.
  importCredentials = async (): Promise<never> => { throw new Error('Import Google credentials from hole.fm on this computer.') }
  connect = async (): Promise<never> => { throw new Error('Connect Google Calendar from hole.fm on this computer.') }
  refresh = (): ReturnType<typeof this.state> => this.request('refresh')
  disconnect = (): ReturnType<typeof this.state> => this.request('disconnect')
  setSelectedCalendarIds = (ids: string[]): ReturnType<typeof this.state> => this.request('setSelectedCalendars', [ids])
  setEventDone = (calendarId: string, eventId: string, done: boolean): ReturnType<typeof this.state> => this.request('setEventDone', [calendarId, eventId, done])
  setEventPriority = (calendarId: string, eventId: string, priority: GoogleCalendarTaskPriority): ReturnType<typeof this.state> => this.request('setEventPriority', [calendarId, eventId, priority])
  createPriorityTask = (input: GoogleCalendarTaskCreateInput): ReturnType<typeof this.state> => this.request('createPriorityTask', [input])
  listPlannerEvents: PlannerCalendar['listPlannerEvents'] = (start, end) => this.request('listPlannerEvents', [start, end])
  getPlannerEvent: PlannerCalendar['getPlannerEvent'] = (calendarId, eventId) => this.request('getPlannerEvent', [calendarId, eventId])
  savePlannerEvent: PlannerCalendar['savePlannerEvent'] = (input) => this.request('savePlannerEvent', [input])
  deletePlannerEvent: PlannerCalendar['deletePlannerEvent'] = (calendarId, eventId, etag) => this.request('deletePlannerEvent', [calendarId, eventId, etag])
  close(): void { clearInterval(this.expiry); this.offline() }
}
