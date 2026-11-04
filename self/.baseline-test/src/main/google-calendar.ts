import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { randomBytes } from 'node:crypto'
import type { GoogleCalendarTaskCreateInput, GoogleCalendarTaskPriority } from '../shared/contracts.js'
import { addDateKeyDays } from '../shared/dates.js'
import {
  DEFAULT_HUD_DAY_END_TIME,
  DEFAULT_HUD_DAY_START_TIME,
  HUD_PREFERENCES_STORAGE_KEY,
  hudAgendaWindow,
  hudZonedDateTime,
  normalizeHudDayTime
} from '../shared/hud-day-window.js'

const CALENDAR_API = 'https://www.googleapis.com/calendar/v3'
const OAUTH_CALLBACK_PATH = '/oauth2callback'
const OAUTH_TIMEOUT_MS = 120_000
// Desktop OAuth cannot receive Google push webhooks without a public HTTPS
// endpoint, so connected calendars use a short foreground-safe poll instead.
// Window/HUD focus also requests an immediate refresh in the main process.
const POLL_INTERVAL_MS = 30_000
const FAILURE_RETRY_INTERVAL_MS = 5 * 60_000
const MAX_BACKOFF_MS = 60 * 60_000
const CALENDAR_LIST_MAX_AGE_MS = 24 * 60 * 60_000
const STALE_AFTER_MS = 2 * POLL_INTERVAL_MS
const LOOK_AHEAD_MS = 7 * 24 * 60 * 60_000
const REQUEST_TIMEOUT_MS = 20_000
const MAX_SELECTED_CALENDARS = 20
const MAX_CALENDAR_LIST_PAGES = 5
const MAX_EVENT_PAGES_PER_CALENDAR = 3
const MAX_CACHED_EVENTS = 200

const PRIORITY_COLOR_IDS: Record<GoogleCalendarTaskPriority, string> = {
  mit: '11',
  secondary: '6',
  delegate: '5'
}

export const GOOGLE_CALENDAR_SCOPES = [
  'https://www.googleapis.com/auth/calendar.events',
  'https://www.googleapis.com/auth/calendar.calendarlist.readonly'
] as const

export const GOOGLE_CALENDAR_STORAGE_KEYS = {
  credentials: 'google_oauth_client_v1',
  refreshToken: 'google_calendar_refresh_token_v1',
  config: 'google_calendar_config_v1',
  cache: 'google_calendar_cache_v1',
  authState: 'google_calendar_auth_state_v1'
} as const

type MaybePromise<T> = T | Promise<T>

export type GoogleCalendarConnectionStatus =
  | 'not_configured'
  | 'disconnected'
  | 'connecting'
  | 'connected'
  | 'offline'
  | 'reauthorization_required'

export type GoogleOAuthCredentials = {
  clientId: string
  clientSecret: string
}

export type GoogleOAuthTokens = {
  accessToken?: string
  refreshToken?: string
  expiryDate?: number
}

export type GoogleAuthorizationUrlOptions = {
  accessType: 'offline'
  scope: readonly string[]
  prompt: 'consent'
  includeGrantedScopes: boolean
  state: string
  codeChallenge: string
  codeChallengeMethod: 'S256'
}

export interface GoogleOAuthClient {
  generateCodeVerifier(): Promise<{ codeVerifier: string; codeChallenge: string }>
  generateAuthorizationUrl(options: GoogleAuthorizationUrlOptions): string
  exchangeCode(code: string, codeVerifier: string): Promise<GoogleOAuthTokens>
  getAccessToken(refreshToken: string, forceRefresh?: boolean): Promise<string>
  revokeToken(token: string): Promise<void>
}

export interface GoogleAuthAdapter {
  createClient(credentials: GoogleOAuthCredentials, redirectUri: string): Promise<GoogleOAuthClient>
}

export interface GoogleCalendarStore {
  getSetting(key: string): MaybePromise<string | undefined>
  setSetting(key: string, value: string): MaybePromise<void>
  deleteSetting(key: string): MaybePromise<void>
  getSecret(key: string): MaybePromise<string | undefined>
  setSecret(key: string, value: string): MaybePromise<void>
  deleteSecret(key: string): MaybePromise<void>
}

export interface GoogleCalendarBrowser {
  openExternal(url: string): MaybePromise<void>
}

export interface GoogleCalendarClock {
  now(): Date
  setTimeout(callback: () => void, delayMs: number): unknown
  clearTimeout(handle: unknown): void
}

export interface GoogleLoopbackAuthorization {
  authorize(options: {
    expectedState: string
    timeoutMs: number
    onReady: (redirectUri: string) => MaybePromise<void>
  }): Promise<{ code: string; redirectUri: string }>
}

export type GoogleCalendarFetch = (input: string, init?: RequestInit) => Promise<Response>

export type GoogleCalendarDescriptor = {
  id: string
  name: string
  primary: boolean
  selected: boolean
  accessRole?: string
  color?: string
}

export type GoogleHudCalendarEvent = {
  id: string
  remoteId: string
  calendarId: string
  calendarName: string
  calendarColor?: string
  colorId?: string
  title: string
  start: string
  end: string
  allDay?: boolean
  eventType?: string
  transparency?: string
  etag?: string
  recurringEventId?: string
  originalStartTime?: string
}

export type GoogleCalendarHudState = {
  status: GoogleCalendarConnectionStatus
  current: GoogleHudCalendarEvent | null
  next: GoogleHudCalendarEvent | null
  agenda: GoogleHudCalendarEvent[]
  priorities?: GoogleHudCalendarEvent[]
  overlapCount: number
  calendars: GoogleCalendarDescriptor[]
  selectedCalendarIds: string[]
  lastSyncedAt?: string
  stale: boolean
  failedCalendarIds: string[]
  timezone: string
  message?: string
}

type GoogleCalendarConfig = {
  version: 1
  selectedCalendarIds: string[]
}

type GoogleCalendarCache = {
  version: 1
  calendars: GoogleCalendarDescriptor[]
  events: GoogleHudCalendarEvent[]
  fetchedAt?: string
  calendarListFetchedAt?: string
  failedCalendarIds: string[]
  lastError?: string
}

type GoogleApiObject = Record<string, unknown>

export type GoogleCalendarServiceDependencies = {
  store: GoogleCalendarStore
  browser: GoogleCalendarBrowser
  fetch?: GoogleCalendarFetch
  clock?: GoogleCalendarClock
  authAdapter?: GoogleAuthAdapter
  loadAuthAdapter?: () => Promise<GoogleAuthAdapter>
  loopback?: GoogleLoopbackAuthorization
  onChanged?: (state: GoogleCalendarHudState) => MaybePromise<void>
}

class ReauthorizationRequiredError extends Error {}
class RetryableGoogleCalendarError extends Error {}

const systemClock: GoogleCalendarClock = {
  now: () => new Date(),
  setTimeout: (callback, delayMs) => setTimeout(callback, delayMs),
  clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>)
}

function parseJson(value: string | undefined): unknown {
  if (!value) return undefined
  try {
    return JSON.parse(value) as unknown
  } catch {
    return undefined
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function cleanMessage(error: unknown, fallback = 'Google Calendar could not be refreshed.'): string {
  const raw = error instanceof Error ? error.message : typeof error === 'string' ? error : fallback
  return raw.replace(/[\r\n]+/g, ' ').replace(/(access|refresh|id)_token=[^\s&]+/gi, '$1_token=[redacted]').slice(0, 240) || fallback
}

function isReauthorizationError(error: unknown): boolean {
  if (error instanceof ReauthorizationRequiredError) return true
  const message = cleanMessage(error, '').toLowerCase()
  return message.includes('invalid_grant') || message.includes('invalid token') || message.includes('unauthorized')
}

function normalizeCredentials(input: unknown): GoogleOAuthCredentials {
  const parsed = typeof input === 'string' ? parseJson(input) : input
  if (!isRecord(parsed) || !isRecord(parsed.installed)) {
    throw new Error('Choose Google OAuth credentials created with the Desktop app application type.')
  }
  const clientId = typeof parsed.installed.client_id === 'string' ? parsed.installed.client_id.trim() : ''
  const clientSecret = typeof parsed.installed.client_secret === 'string' ? parsed.installed.client_secret.trim() : ''
  if (!clientId.endsWith('.apps.googleusercontent.com') || !clientSecret) {
    throw new Error('The Google Desktop OAuth credentials file is missing its client ID or client secret.')
  }
  return { clientId, clientSecret }
}

function normalizeCalendar(value: unknown): GoogleCalendarDescriptor | undefined {
  if (!isRecord(value) || typeof value.id !== 'string' || !value.id) return undefined
  return {
    id: value.id,
    name: typeof value.name === 'string' && value.name.trim() ? value.name.trim()
      : typeof value.summaryOverride === 'string' && value.summaryOverride.trim()
      ? value.summaryOverride.trim()
      : typeof value.summary === 'string' && value.summary.trim() ? value.summary.trim() : value.id,
    primary: value.primary === true,
    selected: value.selected === true || value.primary === true,
    accessRole: typeof value.accessRole === 'string' ? value.accessRole : undefined,
    color: typeof value.color === 'string' ? value.color : typeof value.backgroundColor === 'string' ? value.backgroundColor : undefined
  }
}

function selfDeclined(value: unknown): boolean {
  if (!Array.isArray(value)) return false
  return value.some((attendee) => isRecord(attendee) && attendee.self === true && attendee.responseStatus === 'declined')
}

function validDateKey(value: unknown): value is string {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const segments = value.split('-')
  const year = Number(segments[0])
  const month = Number(segments[1])
  const day = Number(segments[2])
  const parsed = new Date(Date.UTC(year, month - 1, day))
  return parsed.getUTCFullYear() === year && parsed.getUTCMonth() + 1 === month && parsed.getUTCDate() === day
}

function normalizeEvent(value: unknown, calendar: GoogleCalendarDescriptor): GoogleHudCalendarEvent | undefined {
  if (!isRecord(value) || typeof value.id !== 'string' || !isRecord(value.start) || !isRecord(value.end)) return undefined
  if (value.status === 'cancelled' || value.eventType === 'workingLocation') return undefined
  if (selfDeclined(value.attendees)) return undefined
  const timedStart = typeof value.start.dateTime === 'string' ? value.start.dateTime : undefined
  const timedEnd = typeof value.end.dateTime === 'string' ? value.end.dateTime : undefined
  const allDayStart = value.start.date
  const allDayEnd = value.end.date
  const allDay = !timedStart && !timedEnd && validDateKey(allDayStart) && validDateKey(allDayEnd)
  let startValue: string
  let endValue: string
  if (allDay) {
    if (allDayEnd <= allDayStart) return undefined
    startValue = allDayStart
    endValue = allDayEnd
  } else {
    if (!timedStart || !timedEnd) return undefined
    const start = new Date(timedStart)
    const end = new Date(timedEnd)
    if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || end <= start) return undefined
    startValue = start.toISOString()
    endValue = end.toISOString()
  }
  const remoteId = value.id
  return {
    id: `${encodeURIComponent(calendar.id)}:${remoteId}`,
    remoteId,
    calendarId: calendar.id,
    calendarName: calendar.name,
    calendarColor: calendar.color,
    colorId: typeof value.colorId === 'string' && value.colorId.trim() ? value.colorId.trim() : undefined,
    title: typeof value.summary === 'string' && value.summary.trim() ? value.summary.trim() : 'Busy',
    start: startValue,
    end: endValue,
    allDay,
    eventType: typeof value.eventType === 'string' ? value.eventType : undefined,
    transparency: typeof value.transparency === 'string' ? value.transparency : undefined,
    etag: typeof value.etag === 'string' ? value.etag : undefined,
    recurringEventId: typeof value.recurringEventId === 'string' ? value.recurringEventId : undefined,
    originalStartTime: isRecord(value.originalStartTime) ? String(value.originalStartTime.dateTime ?? value.originalStartTime.date ?? '') : undefined
  }
}

function normalizeCache(value: unknown): GoogleCalendarCache {
  const record = isRecord(value) ? value : {}
  const calendars = Array.isArray(record.calendars)
    ? record.calendars.map(normalizeCalendar).filter((item): item is GoogleCalendarDescriptor => Boolean(item)).slice(0, 250)
    : []
  const events = Array.isArray(record.events)
    ? record.events.filter(isRecord).map((event) => {
      const calendar = calendars.find((item) => item.id === event.calendarId)
      if (!calendar || typeof event.remoteId !== 'string') return undefined
      return normalizeEvent({
        id: event.remoteId,
        summary: event.title,
        start: event.allDay === true ? { date: event.start } : { dateTime: event.start },
        end: event.allDay === true ? { date: event.end } : { dateTime: event.end },
        eventType: event.eventType,
        transparency: event.transparency,
        colorId: event.colorId,
        etag: event.etag,
        recurringEventId: event.recurringEventId,
        originalStartTime: event.originalStartTime ? { dateTime: event.originalStartTime } : undefined
      }, calendar)
    }).filter((item): item is GoogleHudCalendarEvent => Boolean(item)).slice(0, MAX_CACHED_EVENTS)
    : []
  return {
    version: 1,
    calendars,
    events,
    fetchedAt: typeof record.fetchedAt === 'string' ? record.fetchedAt : undefined,
    calendarListFetchedAt: typeof record.calendarListFetchedAt === 'string' ? record.calendarListFetchedAt : undefined,
    failedCalendarIds: Array.isArray(record.failedCalendarIds) ? record.failedCalendarIds.filter((id): id is string => typeof id === 'string').slice(0, MAX_SELECTED_CALENDARS) : [],
    lastError: typeof record.lastError === 'string' ? record.lastError : undefined
  }
}

function normalizeConfig(value: unknown): GoogleCalendarConfig {
  const record = isRecord(value) ? value : {}
  const ids = Array.isArray(record.selectedCalendarIds)
    ? [...new Set(record.selectedCalendarIds.filter((id): id is string => typeof id === 'string' && Boolean(id)))].slice(0, MAX_SELECTED_CALENDARS)
    : []
  return { version: 1, selectedCalendarIds: ids }
}

function validTimezone(value: string | undefined): string {
  const fallback = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  if (!value) return fallback
  try {
    new Intl.DateTimeFormat('en', { timeZone: value }).format(new Date())
    return value
  } catch {
    return fallback
  }
}

function dayTimes(value: string | undefined): { start: string; end: string } {
  const parsed = parseJson(value)
  const record = isRecord(parsed) ? parsed : {}
  return {
    start: normalizeHudDayTime(record.dayStartTime, DEFAULT_HUD_DAY_START_TIME),
    end: normalizeHudDayTime(record.dayEndTime, DEFAULT_HUD_DAY_END_TIME)
  }
}

function eventInterval(event: GoogleHudCalendarEvent, timeZone: string): { start: number; end: number } | undefined {
  const start = event.allDay ? hudZonedDateTime(event.start, '00:00', timeZone) : new Date(event.start)
  const end = event.allDay ? hudZonedDateTime(event.end, '00:00', timeZone) : new Date(event.end)
  const startTime = start.getTime()
  const endTime = end.getTime()
  return Number.isFinite(startTime) && Number.isFinite(endTime) && endTime > startTime
    ? { start: startTime, end: endTime }
    : undefined
}

function validateAuthorizationUrl(rawUrl: string): string {
  let url: URL
  try {
    url = new URL(rawUrl)
  } catch {
    throw new Error('Google authorization returned an invalid URL.')
  }
  if (url.protocol !== 'https:' || url.hostname !== 'accounts.google.com' || url.pathname !== '/o/oauth2/v2/auth') {
    throw new Error('Google authorization returned an unexpected destination.')
  }
  return url.toString()
}

function htmlResponse(response: ServerResponse, status: number, heading: string, detail: string): void {
  response.writeHead(status, {
    'Content-Type': 'text/html; charset=utf-8',
    'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'",
    'Cache-Control': 'no-store'
  })
  response.end(`<!doctype html><meta charset="utf-8"><title>${heading}</title><style>body{font:16px system-ui;background:#090d12;color:#e5e7eb;padding:48px}p{color:#94a3b8}</style><h1>${heading}</h1><p>${detail}</p>`)
}

export class NodeLoopbackAuthorization implements GoogleLoopbackAuthorization {
  async authorize(options: {
    expectedState: string
    timeoutMs: number
    onReady: (redirectUri: string) => MaybePromise<void>
  }): Promise<{ code: string; redirectUri: string }> {
    return new Promise((resolve, reject) => {
      let settled = false
      let redirectUri = ''
      const finish = (error?: Error, code?: string): void => {
        if (settled) return
        settled = true
        clearTimeout(timeout)
        server.close()
        if (error) reject(error)
        else if (code) resolve({ code, redirectUri })
        else reject(new Error('Google authorization did not return a code.'))
      }
      const handler = (request: IncomingMessage, response: ServerResponse): void => {
        if (request.method !== 'GET') {
          response.writeHead(405, { Allow: 'GET', 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' })
          response.end('Method not allowed')
          return
        }
        let requestUrl: URL
        try {
          requestUrl = new URL(request.url ?? '/', 'http://127.0.0.1')
        } catch {
          response.writeHead(400, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' })
          response.end('Invalid request')
          return
        }
        if (requestUrl.pathname !== OAUTH_CALLBACK_PATH) {
          response.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' })
          response.end('Not found')
          return
        }
        const returnedState = requestUrl.searchParams.get('state')
        const oauthError = requestUrl.searchParams.get('error')
        const code = requestUrl.searchParams.get('code')
        if (returnedState !== options.expectedState) {
          htmlResponse(response, 400, 'Authorization rejected', 'The security state did not match. Return to TranscendenceOS and try again.')
          finish(new Error('Google authorization state did not match.'))
          return
        }
        if (oauthError) {
          htmlResponse(response, 400, 'Authorization cancelled', 'No calendar access was granted. You can close this tab.')
          finish(new Error(oauthError === 'access_denied' ? 'Google Calendar connection was cancelled.' : 'Google authorization failed.'))
          return
        }
        if (!code) {
          htmlResponse(response, 400, 'Authorization incomplete', 'No authorization code was returned. Return to TranscendenceOS and try again.')
          finish(new Error('Google authorization did not return a code.'))
          return
        }
        htmlResponse(response, 200, 'Google Calendar connected', 'You can close this tab and return to TranscendenceOS.')
        finish(undefined, code)
      }
      const server: Server = createServer(handler)
      const timeout = setTimeout(() => finish(new Error('Google Calendar connection timed out.')), Math.max(1, options.timeoutMs))
      server.once('error', (error) => finish(error))
      server.listen(0, '127.0.0.1', () => {
        const address = server.address() as AddressInfo | null
        if (!address) {
          finish(new Error('The local Google authorization callback could not start.'))
          return
        }
        redirectUri = `http://127.0.0.1:${address.port}${OAUTH_CALLBACK_PATH}`
        Promise.resolve(options.onReady(redirectUri)).catch((error: unknown) => finish(error instanceof Error ? error : new Error(String(error))))
      })
    })
  }
}

type DynamicOAuth2Client = {
  generateCodeVerifierAsync(): Promise<{ codeVerifier: string; codeChallenge?: string }>
  generateAuthUrl(options: Record<string, unknown>): string
  getToken(options: { code: string; codeVerifier: string }): Promise<{ tokens?: Record<string, unknown> } | Record<string, unknown>>
  setCredentials(credentials: Record<string, unknown>): void
  getAccessToken(): Promise<{ token?: string | null } | string | null>
  revokeToken(token: string): Promise<unknown>
}

/**
 * Loaded lazily so the backend and its tests work before package wiring. The
 * application must add google-auth-library before invoking connect/refresh.
 */
export async function loadGoogleAuthLibraryAdapter(): Promise<GoogleAuthAdapter> {
  const moduleName = 'google-auth-library'
  const library = await import(moduleName) as { OAuth2Client?: new (clientId: string, clientSecret: string, redirectUri: string) => DynamicOAuth2Client }
  if (!library.OAuth2Client) throw new Error('google-auth-library is unavailable. Install it before connecting Google Calendar.')
  return {
    async createClient(credentials, redirectUri) {
      const client = new library.OAuth2Client!(credentials.clientId, credentials.clientSecret, redirectUri)
      let currentRefreshToken: string | undefined
      return {
        async generateCodeVerifier() {
          const result = await client.generateCodeVerifierAsync()
          if (!result.codeChallenge) throw new Error('Google OAuth PKCE challenge generation failed.')
          return { codeVerifier: result.codeVerifier, codeChallenge: result.codeChallenge }
        },
        generateAuthorizationUrl(options) {
          return client.generateAuthUrl({
            access_type: options.accessType,
            scope: [...options.scope],
            prompt: options.prompt,
            include_granted_scopes: options.includeGrantedScopes,
            state: options.state,
            code_challenge: options.codeChallenge,
            code_challenge_method: options.codeChallengeMethod
          })
        },
        async exchangeCode(code, codeVerifier) {
          const result = await client.getToken({ code, codeVerifier })
          let tokens: Record<string, unknown> = {}
          if (isRecord(result)) tokens = isRecord(result.tokens) ? result.tokens : result
          client.setCredentials(tokens)
          currentRefreshToken = typeof tokens.refresh_token === 'string' ? tokens.refresh_token : currentRefreshToken
          return {
            accessToken: typeof tokens.access_token === 'string' ? tokens.access_token : undefined,
            refreshToken: typeof tokens.refresh_token === 'string' ? tokens.refresh_token : undefined,
            expiryDate: typeof tokens.expiry_date === 'number' ? tokens.expiry_date : undefined
          }
        },
        async getAccessToken(refreshToken, forceRefresh = false) {
          if (currentRefreshToken !== refreshToken || forceRefresh) {
            client.setCredentials({ refresh_token: refreshToken, ...(forceRefresh ? { access_token: null, expiry_date: 0 } : {}) })
            currentRefreshToken = refreshToken
          }
          const result = await client.getAccessToken()
          const token = typeof result === 'string' ? result : result?.token
          if (!token) throw new ReauthorizationRequiredError('Google Calendar authorization is unavailable.')
          return token
        },
        async revokeToken(token) {
          await client.revokeToken(token)
        }
      }
    }
  }
}

export class GoogleCalendarService {
  private readonly fetch: GoogleCalendarFetch
  private readonly clock: GoogleCalendarClock
  private readonly loopback: GoogleLoopbackAuthorization
  private readonly loadAuthAdapter: () => Promise<GoogleAuthAdapter>
  private authAdapter?: GoogleAuthAdapter
  private apiClient?: { key: string; client: GoogleOAuthClient }
  private refreshTimer?: unknown
  private boundaryTimer?: unknown
  private refreshPromise?: Promise<GoogleCalendarHudState>
  private running = false
  private consecutiveFailures = 0
  private phase?: GoogleCalendarConnectionStatus
  private lastMessage?: string

  constructor(private readonly dependencies: GoogleCalendarServiceDependencies) {
    this.fetch = dependencies.fetch ?? ((input, init) => globalThis.fetch(input, init))
    this.clock = dependencies.clock ?? systemClock
    this.loopback = dependencies.loopback ?? new NodeLoopbackAuthorization()
    this.authAdapter = dependencies.authAdapter
    this.loadAuthAdapter = dependencies.loadAuthAdapter ?? loadGoogleAuthLibraryAdapter
  }

  async importCredentials(input: unknown): Promise<GoogleOAuthCredentials> {
    const credentials = normalizeCredentials(input)
    const serialized = JSON.stringify(credentials)
    const existing = await this.dependencies.store.getSecret(GOOGLE_CALENDAR_STORAGE_KEYS.credentials)
    if (existing !== serialized) {
      await this.dependencies.store.deleteSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)
      await this.dependencies.store.deleteSetting(GOOGLE_CALENDAR_STORAGE_KEYS.cache)
      await this.dependencies.store.deleteSetting(GOOGLE_CALENDAR_STORAGE_KEYS.config)
      await this.dependencies.store.deleteSetting(GOOGLE_CALENDAR_STORAGE_KEYS.authState)
    }
    await this.dependencies.store.setSecret(GOOGLE_CALENDAR_STORAGE_KEYS.credentials, serialized)
    this.apiClient = undefined
    this.phase = undefined
    this.lastMessage = undefined
    await this.emitChanged()
    return credentials
  }

  async connect(): Promise<GoogleCalendarHudState> {
    const credentials = await this.credentials()
    if (!credentials) throw new Error('Import Google Desktop OAuth credentials before connecting Calendar.')
    const previousPhase = this.phase
    this.phase = 'connecting'
    this.lastMessage = undefined
    await this.emitChanged()
    let authClient: GoogleOAuthClient | undefined
    let verifier: string | undefined
    const state = randomBytes(32).toString('base64url')
    try {
      const authorization = await this.loopback.authorize({
        expectedState: state,
        timeoutMs: OAUTH_TIMEOUT_MS,
        onReady: async (redirectUri) => {
          const adapter = await this.adapter()
          authClient = await adapter.createClient(credentials, redirectUri)
          const pkce = await authClient.generateCodeVerifier()
          verifier = pkce.codeVerifier
          const url = validateAuthorizationUrl(authClient.generateAuthorizationUrl({
            accessType: 'offline',
            scope: GOOGLE_CALENDAR_SCOPES,
            prompt: 'consent',
            includeGrantedScopes: true,
            state,
            codeChallenge: pkce.codeChallenge,
            codeChallengeMethod: 'S256'
          }))
          await this.dependencies.browser.openExternal(url)
        }
      })
      if (!authClient || !verifier) throw new Error('Google authorization did not initialize correctly.')
      const tokens = await authClient.exchangeCode(authorization.code, verifier)
      const existingRefreshToken = await this.dependencies.store.getSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)
      const refreshToken = tokens.refreshToken ?? existingRefreshToken
      if (!refreshToken) throw new Error('Google did not return offline access. Reconnect and grant Calendar access.')
      await this.dependencies.store.setSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken, refreshToken)
      await this.dependencies.store.deleteSetting(GOOGLE_CALENDAR_STORAGE_KEYS.authState)
      this.apiClient = { key: this.clientKey(credentials, refreshToken), client: authClient }
      this.phase = 'connected'
      this.consecutiveFailures = 0
    } catch (error) {
      this.phase = previousPhase ?? 'disconnected'
      this.lastMessage = cleanMessage(error, 'Google Calendar connection failed.')
      await this.emitChanged()
      throw error
    }

    try {
      await this.listCalendars(true)
    } catch (error) {
      await this.handleRefreshFailure(error)
      return this.getState()
    }
    return this.refresh()
  }

  async disconnect(revoke = true): Promise<GoogleCalendarHudState> {
    const credentials = await this.credentials()
    const refreshToken = await this.dependencies.store.getSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)
    if (revoke && credentials && refreshToken) {
      try {
        const client = await this.authorizedClient(credentials, refreshToken)
        await client.revokeToken(refreshToken)
      } catch {
        // Local disconnect must complete even when Google or the network is unavailable.
      }
    }
    await this.dependencies.store.deleteSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)
    await this.dependencies.store.deleteSetting(GOOGLE_CALENDAR_STORAGE_KEYS.cache)
    await this.dependencies.store.deleteSetting(GOOGLE_CALENDAR_STORAGE_KEYS.config)
    await this.dependencies.store.deleteSetting(GOOGLE_CALENDAR_STORAGE_KEYS.authState)
    this.apiClient = undefined
    this.phase = credentials ? 'disconnected' : 'not_configured'
    this.lastMessage = undefined
    this.consecutiveFailures = 0
    this.clearTimers()
    await this.emitChanged()
    return this.getState()
  }

  async start(): Promise<GoogleCalendarHudState> {
    this.running = true
    const credentials = await this.credentials()
    const refreshToken = await this.dependencies.store.getSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)
    if (credentials && refreshToken) return this.refresh()
    await this.scheduleBoundary()
    await this.emitChanged()
    return this.getState()
  }

  stop(): void {
    this.running = false
    this.clearTimers()
    this.refreshPromise = undefined
  }

  async listCalendars(force = false): Promise<GoogleCalendarDescriptor[]> {
    const cache = await this.cache()
    const fetchedAt = cache.calendarListFetchedAt ? new Date(cache.calendarListFetchedAt).getTime() : 0
    if (!force && cache.calendars.length && this.clock.now().getTime() - fetchedAt < CALENDAR_LIST_MAX_AGE_MS) {
      return cache.calendars
    }
    const calendars: GoogleCalendarDescriptor[] = []
    let pageToken: string | undefined
    for (let page = 0; page < MAX_CALENDAR_LIST_PAGES; page += 1) {
      const url = new URL(`${CALENDAR_API}/users/me/calendarList`)
      url.searchParams.set('maxResults', '250')
      url.searchParams.set('showDeleted', 'false')
      url.searchParams.set('showHidden', 'false')
      if (pageToken) url.searchParams.set('pageToken', pageToken)
      const result = await this.googleJson(url)
      const items = Array.isArray(result.items) ? result.items : []
      calendars.push(...items.map(normalizeCalendar).filter((item): item is GoogleCalendarDescriptor => Boolean(item)))
      pageToken = typeof result.nextPageToken === 'string' && result.nextPageToken ? result.nextPageToken : undefined
      if (!pageToken) break
    }
    const normalized = [...new Map(calendars.map((calendar) => [calendar.id, calendar])).values()]
    const nextCache: GoogleCalendarCache = { ...cache, calendars: normalized, calendarListFetchedAt: this.clock.now().toISOString() }
    await this.saveCache(nextCache)
    const config = await this.config()
    const validConfigured = config.selectedCalendarIds.filter((id) => normalized.some((calendar) => calendar.id === id))
    if (!validConfigured.length) {
      const fallback = normalized.find((calendar) => calendar.primary)?.id ?? normalized[0]?.id
      await this.saveConfig({ version: 1, selectedCalendarIds: fallback ? [fallback] : [] })
    } else if (validConfigured.length !== config.selectedCalendarIds.length) {
      await this.saveConfig({ version: 1, selectedCalendarIds: validConfigured })
    }
    await this.emitChanged()
    return normalized
  }

  async setSelectedCalendars(calendarIds: string[]): Promise<GoogleCalendarHudState> {
    const ids = [...new Set(calendarIds.map((id) => id.trim()).filter(Boolean))]
    if (!ids.length) throw new Error('Select at least one Google calendar.')
    if (ids.length > MAX_SELECTED_CALENDARS) throw new Error(`Select no more than ${MAX_SELECTED_CALENDARS} Google calendars.`)
    const calendars = await this.listCalendars(false)
    const unknown = ids.filter((id) => !calendars.some((calendar) => calendar.id === id))
    if (unknown.length) throw new Error('One or more selected Google calendars are unavailable. Refresh the calendar list and try again.')
    await this.saveConfig({ version: 1, selectedCalendarIds: ids })
    await this.scheduleBoundary()
    return this.refresh()
  }

  async setEventDone(calendarId: string, eventId: string, done: boolean): Promise<GoogleCalendarHudState> {
    const cache = await this.cache()
    const event = cache.events.find((candidate) => candidate.calendarId === calendarId && candidate.id === eventId)
    if (!event) throw new Error('That calendar task is no longer available. Refresh Calendar and try again.')
    const calendar = cache.calendars.find((candidate) => candidate.id === calendarId)
    if (calendar?.accessRole && !['owner', 'writer'].includes(calendar.accessRole)) {
      throw new Error('This calendar is read-only, so its task cannot be renamed.')
    }
    const originalTitle = event.title.replace(/\s+\(done\)\s*$/i, '').trim() || 'Busy'
    const title = done ? `${originalTitle} (done)` : originalTitle
    if (title === event.title) return this.getState()
    const url = new URL(`${CALENDAR_API}/calendars/${encodeURIComponent(calendarId)}/events/${encodeURIComponent(event.remoteId)}`)
    try {
      await this.googleJson(url, false, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ summary: title })
      })
    } catch (error) {
      const message = cleanMessage(error)
      if (/insufficient|permission|scope|forbidden/i.test(message)) {
        throw new Error('Reconnect Google Calendar once to grant event editing, then try again.')
      }
      throw error
    }
    await this.saveCache({
      ...cache,
      events: cache.events.map((candidate) => candidate.id === event.id && candidate.calendarId === calendarId ? { ...candidate, title } : candidate)
    })
    await this.emitChanged()
    return this.getState()
  }

  async setEventPriority(calendarId: string, eventId: string, priority: GoogleCalendarTaskPriority): Promise<GoogleCalendarHudState> {
    const colorId = PRIORITY_COLOR_IDS[priority]
    if (!colorId) throw new Error('Choose MIT, Secondary, or Delegate / Delay.')
    const cache = await this.cache()
    const event = cache.events.find((candidate) => candidate.calendarId === calendarId && candidate.id === eventId)
    if (!event) throw new Error('That calendar task is no longer available. Refresh Calendar and try again.')
    const calendar = cache.calendars.find((candidate) => candidate.id === calendarId)
    if (calendar?.accessRole && !['owner', 'writer'].includes(calendar.accessRole)) {
      throw new Error('This calendar is read-only, so its task priority cannot be changed.')
    }
    if (event.colorId === colorId) return this.getState()
    const url = new URL(`${CALENDAR_API}/calendars/${encodeURIComponent(calendarId)}/events/${encodeURIComponent(event.remoteId)}`)
    try {
      await this.googleJson(url, false, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ colorId })
      })
    } catch (error) {
      const message = cleanMessage(error)
      if (/insufficient|permission|scope|forbidden/i.test(message)) {
        throw new Error('Reconnect Google Calendar once to grant event editing, then try again.')
      }
      throw error
    }
    await this.saveCache({
      ...cache,
      events: cache.events.map((candidate) => candidate.id === event.id && candidate.calendarId === calendarId ? { ...candidate, colorId } : candidate)
    })
    await this.emitChanged()
    return this.getState()
  }

  async createPriorityTask(input: GoogleCalendarTaskCreateInput): Promise<GoogleCalendarHudState> {
    const title = String(input?.title ?? '').trim().slice(0, 240)
    const colorId = PRIORITY_COLOR_IDS[input?.priority]
    if (!title) throw new Error('Enter a task name first.')
    if (!colorId) throw new Error('Choose MIT, Secondary, or Delegate / Delay.')

    const [cache, config, timezoneSetting] = await Promise.all([
      this.cache(),
      this.config(),
      this.dependencies.store.getSetting('timezone')
    ])
    const selected = new Set(this.selectedIds(cache.calendars, config))
    const writable = cache.calendars
      .filter((calendar) => selected.has(calendar.id) && (!calendar.accessRole || ['owner', 'writer'].includes(calendar.accessRole)))
      .sort((left, right) => Number(right.primary) - Number(left.primary))[0]
    if (!writable) throw new Error('Select a writable Google calendar before adding a task.')

    const timezone = validTimezone(timezoneSetting)
    const taskDate = hudAgendaWindow(this.clock.now(), timezone, '00:00', '00:00').date
    const url = new URL(`${CALENDAR_API}/calendars/${encodeURIComponent(writable.id)}/events`)
    let result: GoogleApiObject
    try {
      result = await this.googleJson(url, false, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          summary: title,
          colorId,
          transparency: 'transparent',
          start: { date: taskDate },
          end: { date: addDateKeyDays(taskDate, 1) }
        })
      })
    } catch (error) {
      const message = cleanMessage(error)
      if (/insufficient|permission|scope|forbidden/i.test(message)) {
        throw new Error('Reconnect Google Calendar once to grant event editing, then try again.')
      }
      throw error
    }
    const created = normalizeEvent(result, writable)
    if (!created) return this.refresh()
    await this.saveCache({
      ...cache,
      events: [created, ...cache.events.filter((candidate) => candidate.calendarId !== created.calendarId || candidate.id !== created.id)].slice(0, MAX_CACHED_EVENTS)
    })
    await this.emitChanged()
    return this.getState()
  }

  async listPlannerEvents(startDate: string, endDate: string): Promise<GoogleHudCalendarEvent[]> {
    const [cache, config] = await Promise.all([this.cache(), this.config()])
    const selected = new Set(this.selectedIds(cache.calendars, config))
    // Pad the query around local-day boundaries; timed events arrive in UTC.
    const start = new Date(`${addDateKeyDays(startDate, -1)}T00:00:00.000Z`)
    const end = new Date(`${addDateKeyDays(endDate, 2)}T00:00:00.000Z`)
    const events: GoogleHudCalendarEvent[] = []
    for (const calendar of cache.calendars.filter((item) => selected.has(item.id))) {
      events.push(...await this.fetchCalendarEvents(calendar, start, this.clock.now(), end, 12, 250))
    }
    return events.filter((event) => Object.values(PRIORITY_COLOR_IDS).includes(event.colorId ?? '') || event.colorId === '4')
  }

  async getPlannerEvent(calendarId: string, eventId: string): Promise<GoogleHudCalendarEvent | undefined> {
    const cache = await this.cache()
    const calendar = cache.calendars.find((item) => item.id === calendarId)
    if (!calendar) return undefined
    const url = new URL(`${CALENDAR_API}/calendars/${encodeURIComponent(calendarId)}/events/${encodeURIComponent(eventId)}`)
    try {
      const result = await this.googleJson(url)
      return normalizeEvent(result, calendar)
    } catch (error) {
      if (/\b404\b|not found/i.test(cleanMessage(error))) return undefined
      throw error
    }
  }

  async savePlannerEvent(input: {
    calendarId?: string
    eventId?: string
    etag?: string
    changes: { title: string; start: string; end: string; allDay: boolean; priority: GoogleCalendarTaskPriority; done: boolean }
  }): Promise<GoogleHudCalendarEvent> {
    const cache = await this.cache()
    const config = await this.config()
    const selected = new Set(this.selectedIds(cache.calendars, config))
    const calendar = input.calendarId
      ? cache.calendars.find((item) => item.id === input.calendarId)
      : cache.calendars.filter((item) => selected.has(item.id) && (!item.accessRole || ['owner', 'writer'].includes(item.accessRole)))
        .sort((a, b) => Number(b.primary) - Number(a.primary))[0]
    if (!calendar || (calendar.accessRole && !['owner', 'writer'].includes(calendar.accessRole))) throw new Error('Select a writable Google calendar for this task.')
    const body = {
      summary: `${input.changes.title.replace(/\s+\(done\)\s*$/i, '').trim()}${input.changes.done ? ' (done)' : ''}`,
      colorId: PRIORITY_COLOR_IDS[input.changes.priority],
      transparency: 'transparent',
      start: input.changes.allDay ? { date: input.changes.start.slice(0, 10) } : { dateTime: input.changes.start },
      end: input.changes.allDay ? { date: input.changes.end.slice(0, 10) } : { dateTime: input.changes.end }
    }
    const url = new URL(`${CALENDAR_API}/calendars/${encodeURIComponent(calendar.id)}/events${input.eventId ? `/${encodeURIComponent(input.eventId)}` : ''}`)
    const result = await this.googleJson(url, false, {
      method: input.eventId ? 'PATCH' : 'POST',
      headers: { 'Content-Type': 'application/json', ...(input.etag ? { 'If-Match': input.etag } : {}) },
      body: JSON.stringify(body)
    })
    const event = normalizeEvent(result, calendar)
    if (!event) throw new Error('Google Calendar returned an invalid task.')
    await this.saveCache({
      ...cache,
      events: [event, ...cache.events.filter((candidate) => candidate.calendarId !== event.calendarId || candidate.remoteId !== event.remoteId)].slice(0, MAX_CACHED_EVENTS)
    })
    await this.emitChanged()
    return event
  }

  async deletePlannerEvent(calendarId: string, eventId: string, etag?: string): Promise<void> {
    const cache = await this.cache()
    const calendar = cache.calendars.find((item) => item.id === calendarId)
    if (!calendar || (calendar.accessRole && !['owner', 'writer'].includes(calendar.accessRole))) throw new Error('This calendar is read-only.')
    const url = new URL(`${CALENDAR_API}/calendars/${encodeURIComponent(calendarId)}/events/${encodeURIComponent(eventId)}`)
    await this.googleJson(url, false, { method: 'DELETE', headers: etag ? { 'If-Match': etag } : {} })
    await this.saveCache({ ...cache, events: cache.events.filter((event) => event.calendarId !== calendarId || event.remoteId !== eventId) })
    await this.emitChanged()
  }

  async refresh(): Promise<GoogleCalendarHudState> {
    if (this.refreshPromise) return this.refreshPromise
    this.refreshPromise = this.performRefresh()
      .catch(async (error: unknown) => {
        await this.handleRefreshFailure(error)
        return this.getState()
      })
      .finally(() => {
        this.refreshPromise = undefined
      })
    return this.refreshPromise
  }

  async getState(): Promise<GoogleCalendarHudState> {
    const [credentials, refreshToken, authState, cache, config, timezoneSetting, hudPreferences] = await Promise.all([
      this.credentials(),
      this.dependencies.store.getSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken),
      this.dependencies.store.getSetting(GOOGLE_CALENDAR_STORAGE_KEYS.authState),
      this.cache(),
      this.config(),
      this.dependencies.store.getSetting('timezone'),
      this.dependencies.store.getSetting(HUD_PREFERENCES_STORAGE_KEY)
    ])
    let status = this.phase
    if (!status) {
      status = !credentials ? 'not_configured'
        : authState === 'reauthorization_required' ? 'reauthorization_required'
          : refreshToken ? 'connected' : 'disconnected'
    }
    const selectedCalendarIds = this.selectedIds(cache.calendars, config)
    const selected = new Set(selectedCalendarIds)
    const now = this.clock.now().getTime()
    const timezone = validTimezone(timezoneSetting)
    const times = dayTimes(hudPreferences)
    const agendaWindow = hudAgendaWindow(new Date(now), timezone, times.start, times.end)
    const agendaStart = agendaWindow.start.getTime()
    const agendaEnd = agendaWindow.end.getTime()
    const selectedEvents = cache.events.filter((event) => selected.has(event.calendarId))
    const priorityWindow = hudAgendaWindow(new Date(now), timezone, '00:00', '00:00')
    const priorities = selectedEvents.filter((event) => {
      const interval = eventInterval(event, timezone)
      return Boolean(interval && interval.end > priorityWindow.start.getTime() && interval.start < priorityWindow.end.getTime())
    }).sort((left, right) => left.start.localeCompare(right.start))
    const sourceOrder = new Map(selectedEvents.map((event, index) => [event, index]))
    const sourceRank = (event: (typeof selectedEvents)[number]): number => sourceOrder.get(event) ?? Number.MAX_SAFE_INTEGER
    const events = selectedEvents
      .filter((event) => {
        if (event.allDay) return false
        const interval = eventInterval(event, timezone)
        return Boolean(interval && interval.end > now)
      })
      .sort((left, right) => {
        const leftStart = eventInterval(left, timezone)?.start ?? Number.POSITIVE_INFINITY
        const rightStart = eventInterval(right, timezone)?.start ?? Number.POSITIVE_INFINITY
        return leftStart - rightStart || sourceRank(left) - sourceRank(right)
      })
    const agenda = selectedEvents
      .filter((event) => {
        const interval = eventInterval(event, timezone)
        return Boolean(interval && interval.end > agendaStart && interval.start < agendaEnd)
      })
      .sort((left, right) => {
        const leftStart = eventInterval(left, timezone)?.start ?? Number.POSITIVE_INFINITY
        const rightStart = eventInterval(right, timezone)?.start ?? Number.POSITIVE_INFINITY
        return leftStart - rightStart || Number(right.allDay) - Number(left.allDay) || sourceRank(left) - sourceRank(right)
      })
    const currentEvents = events
      .filter((event) => {
        const interval = eventInterval(event, timezone)
        return Boolean(interval && interval.start <= now && now < interval.end)
      })
      .sort((left, right) => {
        const leftStart = eventInterval(left, timezone)?.start ?? Number.NEGATIVE_INFINITY
        const rightStart = eventInterval(right, timezone)?.start ?? Number.NEGATIVE_INFINITY
        return rightStart - leftStart || sourceRank(left) - sourceRank(right)
      })
    const next = events.find((event) => (eventInterval(event, timezone)?.start ?? Number.NEGATIVE_INFINITY) > now) ?? null
    const fetchedAt = cache.fetchedAt ? new Date(cache.fetchedAt).getTime() : 0
    const stale = Boolean(cache.fetchedAt) && (
      status === 'offline'
      || status === 'reauthorization_required'
      || cache.failedCalendarIds.length > 0
      || !Number.isFinite(fetchedAt)
      || now - fetchedAt > STALE_AFTER_MS
    )
    return {
      status,
      current: currentEvents[0] ?? null,
      next,
      agenda,
      priorities,
      overlapCount: Math.max(0, currentEvents.length - 1),
      calendars: cache.calendars.map((calendar) => ({ ...calendar, selected: selected.has(calendar.id) })),
      selectedCalendarIds,
      lastSyncedAt: cache.fetchedAt,
      stale,
      failedCalendarIds: cache.failedCalendarIds,
      timezone,
      message: this.lastMessage ?? cache.lastError
    }
  }

  private async performRefresh(): Promise<GoogleCalendarHudState> {
    const credentials = await this.credentials()
    const refreshToken = await this.dependencies.store.getSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)
    if (!credentials || !refreshToken) {
      this.phase = credentials ? 'disconnected' : 'not_configured'
      this.clearRefreshTimer()
      await this.emitChanged()
      return this.getState()
    }
    if (await this.dependencies.store.getSetting(GOOGLE_CALENDAR_STORAGE_KEYS.authState) === 'reauthorization_required') {
      this.phase = 'reauthorization_required'
      this.clearRefreshTimer()
      return this.getState()
    }
    let cache = await this.cache()
    if (!cache.calendars.length || !cache.calendarListFetchedAt || this.clock.now().getTime() - new Date(cache.calendarListFetchedAt).getTime() >= CALENDAR_LIST_MAX_AGE_MS) {
      await this.listCalendars(true)
      cache = await this.cache()
    }
    const config = await this.config()
    const selectedIds = this.selectedIds(cache.calendars, config)
    if (!selectedIds.length) throw new Error('No readable Google calendar is selected.')
    const now = this.clock.now()
    const [timezoneSetting, hudPreferences] = await Promise.all([
      this.dependencies.store.getSetting('timezone'),
      this.dependencies.store.getSetting(HUD_PREFERENCES_STORAGE_KEY)
    ])
    const timezone = validTimezone(timezoneSetting)
    const times = dayTimes(hudPreferences)
    const agenda = hudAgendaWindow(now, timezone, times.start, times.end)
    // Agenda bounds may begin later today. The compact strip still promises the
    // actual current/next event, so never let its fetch lower bound move into
    // the future just because the configured agenda has not started yet.
    const priorityWindow = hudAgendaWindow(now, timezone, '00:00', '00:00')
    const fetchStart = new Date(Math.min(agenda.start.getTime(), priorityWindow.start.getTime(), now.getTime()))
    const freshEvents: GoogleHudCalendarEvent[] = []
    const failedCalendarIds: string[] = []
    const errors: unknown[] = []
    for (const calendarId of selectedIds) {
      const calendar = cache.calendars.find((candidate) => candidate.id === calendarId)
      if (!calendar) continue
      try {
        freshEvents.push(...await this.fetchCalendarEvents(calendar, fetchStart, now))
      } catch (error) {
        if (isReauthorizationError(error)) throw error
        failedCalendarIds.push(calendarId)
        errors.push(error)
      }
    }
    if (failedCalendarIds.length === selectedIds.length) throw errors[0] ?? new RetryableGoogleCalendarError('Google Calendar is temporarily unavailable.')
    const failed = new Set(failedCalendarIds)
    const retained = cache.events.filter((event) => {
      const interval = eventInterval(event, timezone)
      return failed.has(event.calendarId) && Boolean(interval && interval.end > fetchStart.getTime())
    })
    const events = [...freshEvents, ...retained]
      .sort((left, right) => left.start.localeCompare(right.start))
      .slice(0, MAX_CACHED_EVENTS)
    const partialMessage = failedCalendarIds.length ? `${failedCalendarIds.length} selected calendar${failedCalendarIds.length === 1 ? '' : 's'} could not be refreshed.` : undefined
    const nextCache: GoogleCalendarCache = {
      ...cache,
      events,
      fetchedAt: now.toISOString(),
      failedCalendarIds,
      lastError: partialMessage
    }
    await this.saveCache(nextCache)
    this.phase = failedCalendarIds.length ? 'offline' : 'connected'
    this.lastMessage = partialMessage
    this.consecutiveFailures = failedCalendarIds.length ? this.consecutiveFailures + 1 : 0
    await this.dependencies.store.deleteSetting(GOOGLE_CALENDAR_STORAGE_KEYS.authState)
    this.scheduleRefresh(this.nextPollDelay())
    await this.scheduleBoundary(nextCache)
    await this.emitChanged()
    return this.getState()
  }

  private async fetchCalendarEvents(calendar: GoogleCalendarDescriptor, rangeStart: Date, now: Date, rangeEnd = new Date(now.getTime() + LOOK_AHEAD_MS), maximumPages = MAX_EVENT_PAGES_PER_CALENDAR, pageSize = 50): Promise<GoogleHudCalendarEvent[]> {
    const events: GoogleHudCalendarEvent[] = []
    let pageToken: string | undefined
    for (let page = 0; page < maximumPages; page += 1) {
      const url = new URL(`${CALENDAR_API}/calendars/${encodeURIComponent(calendar.id)}/events`)
      url.searchParams.set('timeMin', rangeStart.toISOString())
      url.searchParams.set('timeMax', rangeEnd.toISOString())
      url.searchParams.set('singleEvents', 'true')
      url.searchParams.set('orderBy', 'startTime')
      url.searchParams.set('showDeleted', 'false')
      url.searchParams.set('maxResults', String(pageSize))
      if (pageToken) url.searchParams.set('pageToken', pageToken)
      const result = await this.googleJson(url)
      const items = Array.isArray(result.items) ? result.items : []
      events.push(...items.map((event) => normalizeEvent(event, calendar)).filter((event): event is GoogleHudCalendarEvent => Boolean(event)))
      pageToken = typeof result.nextPageToken === 'string' && result.nextPageToken ? result.nextPageToken : undefined
      if (!pageToken) break
    }
    if (pageToken && pageSize > 50) throw new Error(`Calendar has more priority events than the planner can safely load for ${calendar.name}. Narrow the month or check Calendar.`)
    return events
  }

  private async googleJson(url: URL, retried = false, init: RequestInit = {}): Promise<GoogleApiObject> {
    const token = await this.accessToken(retried)
    const controller = new AbortController()
    const timeout = this.clock.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)
    let response: Response
    try {
      response = await this.fetch(url.toString(), {
        ...init,
        headers: { ...init.headers, Authorization: `Bearer ${token}`, Accept: 'application/json' },
        signal: controller.signal
      })
    } catch (error) {
      throw new RetryableGoogleCalendarError(cleanMessage(error, 'Google Calendar is offline.'))
    } finally {
      this.clock.clearTimeout(timeout)
    }
    if (response.status === 401 && !retried) return this.googleJson(url, true, init)
    if (response.status === 401) throw new ReauthorizationRequiredError('Google Calendar authorization expired. Reconnect Calendar.')
    if (response.status === 412) throw new Error('Calendar conflict: this event changed on Google Calendar. Review its latest version.')
    if (response.status === 429 || response.status >= 500) throw new RetryableGoogleCalendarError(`Google Calendar is temporarily unavailable (${response.status}).`)
    let body: unknown
    try {
      body = await response.json() as unknown
    } catch {
      body = {}
    }
    if (!response.ok) {
      const apiMessage = isRecord(body) && isRecord(body.error) && typeof body.error.message === 'string' ? body.error.message : undefined
      throw new Error(apiMessage ? `Google Calendar: ${apiMessage}` : `Google Calendar request failed (${response.status}).`)
    }
    return isRecord(body) ? body : {}
  }

  private async handleRefreshFailure(error: unknown): Promise<void> {
    this.consecutiveFailures += 1
    this.lastMessage = cleanMessage(error)
    const cache = await this.cache()
    await this.saveCache({ ...cache, lastError: this.lastMessage })
    if (isReauthorizationError(error)) {
      this.phase = 'reauthorization_required'
      await this.dependencies.store.setSetting(GOOGLE_CALENDAR_STORAGE_KEYS.authState, 'reauthorization_required')
      this.clearRefreshTimer()
    } else {
      this.phase = 'offline'
      this.scheduleRefresh(this.nextPollDelay())
    }
    await this.scheduleBoundary(cache)
    await this.emitChanged()
  }

  private nextPollDelay(): number {
    if (!this.consecutiveFailures) return POLL_INTERVAL_MS
    return Math.min(MAX_BACKOFF_MS, FAILURE_RETRY_INTERVAL_MS * (2 ** Math.max(0, this.consecutiveFailures - 1)))
  }

  private scheduleRefresh(delayMs: number): void {
    this.clearRefreshTimer()
    if (!this.running || this.phase === 'reauthorization_required') return
    this.refreshTimer = this.clock.setTimeout(() => { void this.refresh() }, delayMs)
  }

  private async scheduleBoundary(existingCache?: GoogleCalendarCache): Promise<void> {
    if (this.boundaryTimer !== undefined) this.clock.clearTimeout(this.boundaryTimer)
    this.boundaryTimer = undefined
    if (!this.running) return
    const cache = existingCache ?? await this.cache()
    const config = await this.config()
    const [timezoneSetting, hudPreferences] = await Promise.all([
      this.dependencies.store.getSetting('timezone'),
      this.dependencies.store.getSetting(HUD_PREFERENCES_STORAGE_KEY)
    ])
    const timezone = validTimezone(timezoneSetting)
    const times = dayTimes(hudPreferences)
    const selected = new Set(this.selectedIds(cache.calendars, config))
    const nowDate = this.clock.now()
    const now = nowDate.getTime()
    const agenda = hudAgendaWindow(nowDate, timezone, times.start, times.end)
    const eventBoundaries = cache.events
      .filter((event) => selected.has(event.calendarId))
      .flatMap((event) => {
        const interval = eventInterval(event, timezone)
        return interval ? [interval.start, interval.end] : []
      })
    const boundaries = [
      ...eventBoundaries,
      agenda.start.getTime(),
      agenda.end.getTime(),
      agenda.rollover.getTime(),
      hudAgendaWindow(nowDate, timezone, '00:00', '00:00').rollover.getTime()
    ]
      .filter((boundary) => Number.isFinite(boundary) && boundary > now)
      .sort((left, right) => left - right)
    const boundary = boundaries[0]
    if (boundary === undefined) return
    const delay = Math.min(2_147_000_000, Math.max(1, boundary - now + 25))
    this.boundaryTimer = this.clock.setTimeout(() => {
      void this.emitChanged().finally(() => this.scheduleBoundary())
    }, delay)
  }

  private clearRefreshTimer(): void {
    if (this.refreshTimer !== undefined) this.clock.clearTimeout(this.refreshTimer)
    this.refreshTimer = undefined
  }

  private clearTimers(): void {
    this.clearRefreshTimer()
    if (this.boundaryTimer !== undefined) this.clock.clearTimeout(this.boundaryTimer)
    this.boundaryTimer = undefined
  }

  private async emitChanged(): Promise<void> {
    if (!this.dependencies.onChanged) return
    try {
      await this.dependencies.onChanged(await this.getState())
    } catch {
      // A renderer closing during a broadcast must not break calendar state.
    }
  }

  private async adapter(): Promise<GoogleAuthAdapter> {
    if (!this.authAdapter) this.authAdapter = await this.loadAuthAdapter()
    return this.authAdapter
  }

  private clientKey(credentials: GoogleOAuthCredentials, refreshToken: string): string {
    return `${credentials.clientId}\u0000${refreshToken}`
  }

  private async authorizedClient(credentials?: GoogleOAuthCredentials, refreshToken?: string): Promise<GoogleOAuthClient> {
    const resolvedCredentials = credentials ?? await this.credentials()
    const resolvedRefreshToken = refreshToken ?? await this.dependencies.store.getSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)
    if (!resolvedCredentials || !resolvedRefreshToken) throw new ReauthorizationRequiredError('Google Calendar is not connected.')
    const key = this.clientKey(resolvedCredentials, resolvedRefreshToken)
    if (this.apiClient?.key === key) return this.apiClient.client
    const adapter = await this.adapter()
    const client = await adapter.createClient(resolvedCredentials, 'http://127.0.0.1')
    this.apiClient = { key, client }
    return client
  }

  private async accessToken(forceRefresh = false): Promise<string> {
    const refreshToken = await this.dependencies.store.getSecret(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)
    if (!refreshToken) throw new ReauthorizationRequiredError('Google Calendar is not connected.')
    try {
      const client = await this.authorizedClient(undefined, refreshToken)
      return await client.getAccessToken(refreshToken, forceRefresh)
    } catch (error) {
      if (isReauthorizationError(error)) throw new ReauthorizationRequiredError('Google Calendar authorization expired. Reconnect Calendar.')
      throw error
    }
  }

  private async credentials(): Promise<GoogleOAuthCredentials | undefined> {
    const parsed = parseJson(await this.dependencies.store.getSecret(GOOGLE_CALENDAR_STORAGE_KEYS.credentials))
    if (!isRecord(parsed) || typeof parsed.clientId !== 'string' || typeof parsed.clientSecret !== 'string') return undefined
    return { clientId: parsed.clientId, clientSecret: parsed.clientSecret }
  }

  private async cache(): Promise<GoogleCalendarCache> {
    return normalizeCache(parseJson(await this.dependencies.store.getSetting(GOOGLE_CALENDAR_STORAGE_KEYS.cache)))
  }

  private async saveCache(cache: GoogleCalendarCache): Promise<void> {
    await this.dependencies.store.setSetting(GOOGLE_CALENDAR_STORAGE_KEYS.cache, JSON.stringify({ ...cache, version: 1 }))
  }

  private async config(): Promise<GoogleCalendarConfig> {
    return normalizeConfig(parseJson(await this.dependencies.store.getSetting(GOOGLE_CALENDAR_STORAGE_KEYS.config)))
  }

  private async saveConfig(config: GoogleCalendarConfig): Promise<void> {
    await this.dependencies.store.setSetting(GOOGLE_CALENDAR_STORAGE_KEYS.config, JSON.stringify(config))
  }

  private selectedIds(calendars: GoogleCalendarDescriptor[], config: GoogleCalendarConfig): string[] {
    const available = new Set(calendars.map((calendar) => calendar.id))
    const configured = config.selectedCalendarIds.filter((id) => available.has(id))
    if (configured.length) return configured
    const fallback = calendars.find((calendar) => calendar.primary)?.id ?? calendars[0]?.id
    return fallback ? [fallback] : []
  }
}
