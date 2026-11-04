import { describe, expect, it, vi } from 'vitest'
import {
  GOOGLE_CALENDAR_SCOPES,
  GOOGLE_CALENDAR_STORAGE_KEYS,
  GoogleCalendarService,
  NodeLoopbackAuthorization,
  type GoogleAuthAdapter,
  type GoogleAuthorizationUrlOptions,
  type GoogleCalendarClock,
  type GoogleCalendarStore,
  type GoogleOAuthClient,
  type GoogleOAuthCredentials,
  type GoogleOAuthTokens
} from '../src/main/google-calendar.js'
import { HUD_PREFERENCES_STORAGE_KEY } from '../src/shared/hud-day-window.js'

const credentialsFile = {
  installed: {
    client_id: 'desktop-client.apps.googleusercontent.com',
    client_secret: 'desktop-secret',
    redirect_uris: ['http://localhost']
  }
}

class MemoryStore implements GoogleCalendarStore {
  readonly settings = new Map<string, string>()
  readonly secrets = new Map<string, string>()

  getSetting(key: string): string | undefined { return this.settings.get(key) }
  setSetting(key: string, value: string): void { this.settings.set(key, value) }
  deleteSetting(key: string): void { this.settings.delete(key) }
  getSecret(key: string): string | undefined { return this.secrets.get(key) }
  setSecret(key: string, value: string): void { this.secrets.set(key, value) }
  deleteSecret(key: string): void { this.secrets.delete(key) }
}

class FakeClock implements GoogleCalendarClock {
  private nextTimerId = 1
  readonly timers = new Map<number, { callback: () => void; delayMs: number }>()

  constructor(private current: Date) {}

  now(): Date { return new Date(this.current) }
  setNow(value: Date): void { this.current = new Date(value) }
  setTimeout(callback: () => void, delayMs: number): number {
    const id = this.nextTimerId
    this.nextTimerId += 1
    this.timers.set(id, { callback, delayMs })
    return id
  }
  clearTimeout(handle: unknown): void { this.timers.delete(Number(handle)) }
  pendingDelays(): number[] { return [...this.timers.values()].map((timer) => timer.delayMs).sort((left, right) => left - right) }
}

class FakeOAuthClient implements GoogleOAuthClient {
  authOptions?: GoogleAuthorizationUrlOptions
  exchange?: { code: string; verifier: string }
  readonly accessTokenForces: boolean[] = []
  readonly revoked: string[] = []
  tokens: GoogleOAuthTokens = { refreshToken: 'new-refresh-token', accessToken: 'access-token' }
  accessTokenError?: Error
  authorizationUrl?: string

  async generateCodeVerifier(): Promise<{ codeVerifier: string; codeChallenge: string }> {
    return { codeVerifier: 'pkce-verifier', codeChallenge: 'pkce-challenge' }
  }

  generateAuthorizationUrl(options: GoogleAuthorizationUrlOptions): string {
    this.authOptions = options
    if (this.authorizationUrl) return this.authorizationUrl
    const url = new URL('https://accounts.google.com/o/oauth2/v2/auth')
    url.searchParams.set('state', options.state)
    url.searchParams.set('code_challenge', options.codeChallenge)
    url.searchParams.set('code_challenge_method', options.codeChallengeMethod)
    url.searchParams.set('scope', options.scope.join(' '))
    return url.toString()
  }

  async exchangeCode(code: string, verifier: string): Promise<GoogleOAuthTokens> {
    this.exchange = { code, verifier }
    return this.tokens
  }

  async getAccessToken(_refreshToken: string, forceRefresh = false): Promise<string> {
    this.accessTokenForces.push(forceRefresh)
    if (this.accessTokenError) throw this.accessTokenError
    return 'access-token'
  }

  async revokeToken(token: string): Promise<void> { this.revoked.push(token) }
}

class FakeAuthAdapter implements GoogleAuthAdapter {
  readonly created: Array<{ credentials: GoogleOAuthCredentials; redirectUri: string }> = []

  constructor(readonly client = new FakeOAuthClient()) {}

  async createClient(credentials: GoogleOAuthCredentials, redirectUri: string): Promise<GoogleOAuthClient> {
    this.created.push({ credentials, redirectUri })
    return this.client
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function seedConnectedStore(store: MemoryStore, now: Date, events: unknown[] = []): void {
  store.secrets.set(GOOGLE_CALENDAR_STORAGE_KEYS.credentials, JSON.stringify({
    clientId: credentialsFile.installed.client_id,
    clientSecret: credentialsFile.installed.client_secret
  }))
  store.secrets.set(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken, 'stored-refresh-token')
  store.settings.set(GOOGLE_CALENDAR_STORAGE_KEYS.config, JSON.stringify({ version: 1, selectedCalendarIds: ['primary'] }))
  store.settings.set(GOOGLE_CALENDAR_STORAGE_KEYS.cache, JSON.stringify({
    version: 1,
    calendars: [{ id: 'primary', name: 'Main', primary: true, selected: true, color: '#4285f4' }],
    events,
    fetchedAt: now.toISOString(),
    calendarListFetchedAt: now.toISOString(),
    failedCalendarIds: []
  }))
}

describe('GoogleCalendarService', () => {
  it('keeps early-morning priorities all day without expanding the configured agenda', async () => {
    const now = new Date('2026-09-06T03:00:00Z')
    const store = new MemoryStore()
    store.settings.set('timezone', 'Asia/Bangkok')
    store.settings.set(HUD_PREFERENCES_STORAGE_KEY, JSON.stringify({ dayStartTime: '06:00', dayEndTime: '23:00' }))
    seedConnectedStore(store, now)
    let requestedStart = ''
    const service = new GoogleCalendarService({
      store, clock: new FakeClock(now), browser: { openExternal: vi.fn() }, authAdapter: new FakeAuthAdapter(),
      fetch: async (input) => {
        requestedStart = new URL(input).searchParams.get('timeMin') ?? ''
        return json({ items: [
          { id: 'early', summary: 'Early MIT', colorId: '11', start: { dateTime: '2026-09-05T18:15:00Z' }, end: { dateTime: '2026-09-05T20:15:00Z' } },
          { id: 'later', summary: 'Morning MIT', colorId: '11', start: { dateTime: '2026-09-06T01:00:00Z' }, end: { dateTime: '2026-09-06T02:00:00Z' } },
          { id: 'tomorrow', summary: 'Tomorrow', colorId: '11', start: { dateTime: '2026-09-06T18:15:00Z' }, end: { dateTime: '2026-09-06T20:15:00Z' } }
        ] })
      }
    })
    const state = await service.refresh()
    expect(requestedStart).toBe('2026-09-05T17:00:00.000Z')
    expect(state.priorities?.map((event) => event.title)).toEqual(['Early MIT', 'Morning MIT'])
    expect(state.agenda.map((event) => event.title)).toEqual(['Morning MIT'])
    service.stop()
  })
  it('validates Desktop credentials before replacing encrypted integration state', async () => {
    const store = new MemoryStore()
    store.secrets.set(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken, 'keep-me')
    store.settings.set(GOOGLE_CALENDAR_STORAGE_KEYS.cache, '{"private":"cache"}')
    const service = new GoogleCalendarService({
      store,
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter()
    })

    await expect(service.importCredentials({ web: credentialsFile.installed })).rejects.toThrow(/Desktop app/)
    expect(store.secrets.get(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)).toBe('keep-me')

    const result = await service.importCredentials(JSON.stringify(credentialsFile))

    expect(result.clientId).toBe(credentialsFile.installed.client_id)
    expect(store.secrets.get(GOOGLE_CALENDAR_STORAGE_KEYS.credentials)).toBe(JSON.stringify(result))
    expect(store.secrets.has(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)).toBe(false)
    expect(store.settings.has(GOOGLE_CALENDAR_STORAGE_KEYS.cache)).toBe(false)
  })

  it('connects through PKCE loopback and returns timed current/next plus the whole configured agenda', async () => {
    const now = new Date('2026-08-20T07:30:00.000Z')
    const clock = new FakeClock(now)
    const store = new MemoryStore()
    store.settings.set('timezone', 'Asia/Bangkok')
    const oauth = new FakeOAuthClient()
    const adapter = new FakeAuthAdapter(oauth)
    let expectedState = ''
    const opened: string[] = []
    const requested: URL[] = []
    const fetchMock = vi.fn(async (input: string) => {
      const url = new URL(input)
      requested.push(url)
      if (url.pathname.endsWith('/users/me/calendarList')) {
        return json({
          items: [
            { id: 'primary', summary: 'Personal', primary: true, selected: true, backgroundColor: '#4285f4' },
            { id: 'work@example.com', summary: 'Work', selected: true, backgroundColor: '#34a853' },
            { id: 'hidden@example.com', summary: 'Hidden', selected: false }
          ]
        })
      }
      if (url.pathname.includes(encodeURIComponent('work@example.com'))) {
        return json({ items: [{ id: 'work-next', summary: 'Client call', start: { dateTime: '2026-08-20T07:50:00Z' }, end: { dateTime: '2026-08-20T08:20:00Z' } }] })
      }
      return json({
        items: [
          { id: 'deep-work', summary: 'Deep work', start: { dateTime: '2026-08-20T07:00:00Z' }, end: { dateTime: '2026-08-20T08:00:00Z' } },
          { id: 'break', summary: 'Break', start: { dateTime: '2026-08-20T07:15:00Z' }, end: { dateTime: '2026-08-20T07:45:00Z' } },
          { id: 'next', summary: 'Review', start: { dateTime: '2026-08-20T08:00:00Z' }, end: { dateTime: '2026-08-20T08:30:00Z' } },
          { id: 'cancelled', status: 'cancelled', summary: 'Cancelled', start: { dateTime: '2026-08-20T07:20:00Z' }, end: { dateTime: '2026-08-20T07:40:00Z' } },
          { id: 'all-day', summary: 'Holiday', start: { date: '2026-08-20' }, end: { date: '2026-08-21' } },
          { id: 'declined', summary: 'Declined', attendees: [{ self: true, responseStatus: 'declined' }], start: { dateTime: '2026-08-20T07:20:00Z' }, end: { dateTime: '2026-08-20T07:40:00Z' } },
          { id: 'location', eventType: 'workingLocation', summary: 'Office', start: { dateTime: '2026-08-20T07:00:00Z' }, end: { dateTime: '2026-08-20T17:00:00Z' } },
          { id: 'transparent', transparency: 'transparent', summary: 'FYI', start: { dateTime: '2026-08-20T07:20:00Z' }, end: { dateTime: '2026-08-20T07:40:00Z' } }
        ]
      })
    })
    const service = new GoogleCalendarService({
      store,
      clock,
      fetch: fetchMock,
      browser: { openExternal: async (url) => { opened.push(url) } },
      authAdapter: adapter,
      loopback: {
        async authorize(options) {
          expectedState = options.expectedState
          await options.onReady('http://127.0.0.1:54321/oauth2callback')
          return { code: 'authorization-code', redirectUri: 'http://127.0.0.1:54321/oauth2callback' }
        }
      }
    })
    await service.importCredentials(credentialsFile)

    const state = await service.connect()

    expect(opened).toHaveLength(1)
    expect(new URL(opened[0]!).searchParams.get('state')).toBe(expectedState)
    expect(oauth.authOptions).toMatchObject({ codeChallengeMethod: 'S256', accessType: 'offline', prompt: 'consent' })
    expect(oauth.authOptions?.scope).toEqual(GOOGLE_CALENDAR_SCOPES)
    expect(oauth.exchange).toEqual({ code: 'authorization-code', verifier: 'pkce-verifier' })
    expect(store.secrets.get(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)).toBe('new-refresh-token')
    expect(state.status).toBe('connected')
    expect(state.timezone).toBe('Asia/Bangkok')
    expect(state.selectedCalendarIds).toEqual(['primary'])
    expect(state.current?.title).toBe('FYI')
    expect(state.current?.transparency).toBe('transparent')
    expect(state.overlapCount).toBe(2)
    expect(state.next?.title).toBe('Review')
    expect(state.agenda.map((event) => event.title)).toEqual(['Holiday', 'Deep work', 'Break', 'FYI', 'Review'])
    expect(state.agenda[0]).toMatchObject({ title: 'Holiday', allDay: true, start: '2026-08-20', end: '2026-08-21' })
    const eventsRequest = requested.find((url) => url.pathname.endsWith('/calendars/primary/events'))
    expect(eventsRequest?.searchParams.get('singleEvents')).toBe('true')
    expect(eventsRequest?.searchParams.get('orderBy')).toBe('startTime')
    expect(eventsRequest?.searchParams.get('timeMin')).toBe('2026-08-19T17:00:00.000Z')
    expect(eventsRequest?.searchParams.get('timeMax')).toBe('2026-08-27T07:30:00.000Z')

    const workOnly = await service.setSelectedCalendars(['work@example.com'])
    expect(workOnly.current).toBeNull()
    expect(workOnly.next?.title).toBe('Client call')
    expect(workOnly.agenda.map((event) => event.title)).toEqual(['Client call'])
    expect(workOnly.selectedCalendarIds).toEqual(['work@example.com'])
  })

  it('selects past, current, upcoming, and all-day events within exclusive configured boundaries', async () => {
    const now = new Date('2026-08-20T07:30:00.000Z')
    const store = new MemoryStore()
    store.settings.set('timezone', 'Asia/Bangkok')
    store.settings.set(HUD_PREFERENCES_STORAGE_KEY, JSON.stringify({ dayStartTime: '08:00', dayEndTime: '18:00' }))
    seedConnectedStore(store, now, [
      { id: 'primary:all-day', remoteId: 'all-day', calendarId: 'primary', calendarName: 'Main', title: 'Holiday', start: '2026-08-20', end: '2026-08-21', allDay: true },
      { id: 'primary:before', remoteId: 'before', calendarId: 'primary', calendarName: 'Main', title: 'Ends at start', start: '2026-08-20T00:00:00.000Z', end: '2026-08-20T01:00:00.000Z' },
      { id: 'primary:past', remoteId: 'past', calendarId: 'primary', calendarName: 'Main', title: 'Morning planning', start: '2026-08-20T02:00:00.000Z', end: '2026-08-20T03:00:00.000Z' },
      { id: 'primary:current', remoteId: 'current', calendarId: 'primary', calendarName: 'Main', title: 'Deep work', start: '2026-08-20T07:00:00.000Z', end: '2026-08-20T08:00:00.000Z' },
      { id: 'primary:future', remoteId: 'future', calendarId: 'primary', calendarName: 'Main', title: 'Review', start: '2026-08-20T10:00:00.000Z', end: '2026-08-20T11:00:00.000Z' },
      { id: 'primary:after', remoteId: 'after', calendarId: 'primary', calendarName: 'Main', title: 'Starts at end', start: '2026-08-20T11:00:00.000Z', end: '2026-08-20T12:00:00.000Z' }
    ])
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter()
    })

    const state = await service.getState()

    expect(state.agenda.map((event) => event.title)).toEqual(['Holiday', 'Morning planning', 'Deep work', 'Review'])
    expect(state.current?.title).toBe('Deep work')
    expect(state.next?.title).toBe('Review')
  })

  it('uses the earliest chronological upcoming event even when the cache is out of order', async () => {
    const now = new Date('2026-08-21T12:30:00.000Z')
    const store = new MemoryStore()
    store.settings.set('timezone', 'Asia/Bangkok')
    seedConnectedStore(store, now, [
      { id: 'primary:sunday', remoteId: 'sunday', calendarId: 'primary', calendarName: 'Main', title: 'Sunday event', start: '2026-08-22T23:15:00.000Z', end: '2026-08-23T00:00:00.000Z' },
      { id: 'primary:tomorrow', remoteId: 'tomorrow', calendarId: 'primary', calendarName: 'Main', title: 'Tomorrow event', start: '2026-08-21T23:15:00.000Z', end: '2026-08-22T00:00:00.000Z' }
    ])
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter()
    })

    const state = await service.getState()

    expect(state.next?.title).toBe('Tomorrow event')
    expect(state.next?.start).toBe('2026-08-21T23:15:00.000Z')
  })

  it('preserves Google event order when simultaneous events compete for the HUD next slot', async () => {
    const now = new Date('2026-08-21T13:00:00.000Z')
    const store = new MemoryStore()
    store.settings.set('timezone', 'Asia/Bangkok')
    seedConnectedStore(store, now, [
      { id: 'primary:dreamina', remoteId: 'dreamina', calendarId: 'primary', calendarName: 'Main', title: 'Dreamina Seedance Set-up', start: '2026-08-22T00:00:00.000Z', end: '2026-08-22T01:00:00.000Z' },
      { id: 'primary:telegram', remoteId: 'telegram', calendarId: 'primary', calendarName: 'Main', title: 'Buy 10 Spam Telegram Accounts + 10 profiles for it', start: '2026-08-22T00:00:00.000Z', end: '2026-08-22T01:15:00.000Z' }
    ])
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter()
    })

    const state = await service.getState()

    expect(state.next?.title).toBe('Dreamina Seedance Set-up')
  })

  it('keeps compact current and next events when the configured agenda starts later today', async () => {
    const now = new Date('2026-08-20T07:00:00.000Z')
    const store = new MemoryStore()
    store.settings.set('timezone', 'UTC')
    store.settings.set(HUD_PREFERENCES_STORAGE_KEY, JSON.stringify({ dayStartTime: '08:00', dayEndTime: '18:00' }))
    seedConnectedStore(store, now)
    const requests: URL[] = []
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter(),
      fetch: async (input) => {
        requests.push(new URL(input))
        return json({
          items: [
            { id: 'current', summary: 'Early current', start: { dateTime: '2026-08-20T06:30:00.000Z' }, end: { dateTime: '2026-08-20T07:30:00.000Z' } },
            { id: 'next', summary: 'Early next', start: { dateTime: '2026-08-20T07:15:00.000Z' }, end: { dateTime: '2026-08-20T07:45:00.000Z' } },
            { id: 'agenda', summary: 'Agenda event', start: { dateTime: '2026-08-20T09:00:00.000Z' }, end: { dateTime: '2026-08-20T10:00:00.000Z' } }
          ]
        })
      }
    })

    const state = await service.refresh()

    const eventsRequest = requests.find((url) => url.pathname.endsWith('/calendars/primary/events'))
    expect(eventsRequest?.searchParams.get('timeMin')).toBe('2026-08-20T00:00:00.000Z')
    expect(state.current?.title).toBe('Early current')
    expect(state.next?.title).toBe('Early next')
    expect(state.agenda.map((event) => event.title)).toEqual(['Agenda event'])
  })

  it('retains a failed calendar current and next cache before a future agenda start', async () => {
    const now = new Date('2026-08-20T07:00:00.000Z')
    const store = new MemoryStore()
    store.settings.set('timezone', 'UTC')
    store.settings.set(HUD_PREFERENCES_STORAGE_KEY, JSON.stringify({ dayStartTime: '08:00', dayEndTime: '18:00' }))
    seedConnectedStore(store, now, [
      { id: 'primary:current', remoteId: 'current', calendarId: 'primary', calendarName: 'Main', title: 'Cached current', start: '2026-08-20T06:30:00.000Z', end: '2026-08-20T07:30:00.000Z' },
      { id: 'primary:next', remoteId: 'next', calendarId: 'primary', calendarName: 'Main', title: 'Cached next', start: '2026-08-20T07:15:00.000Z', end: '2026-08-20T07:45:00.000Z' }
    ])
    store.settings.set(GOOGLE_CALENDAR_STORAGE_KEYS.config, JSON.stringify({ version: 1, selectedCalendarIds: ['primary', 'work'] }))
    const cache = JSON.parse(store.settings.get(GOOGLE_CALENDAR_STORAGE_KEYS.cache) ?? '{}') as { calendars: unknown[] }
    cache.calendars.push({ id: 'work', name: 'Work', primary: false, selected: true })
    store.settings.set(GOOGLE_CALENDAR_STORAGE_KEYS.cache, JSON.stringify(cache))
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter(),
      fetch: async (input) => {
        const url = new URL(input)
        if (url.pathname.endsWith('/calendars/primary/events')) throw new Error('primary unavailable')
        return json({ items: [{ id: 'work-event', summary: 'Work agenda', start: { dateTime: '2026-08-20T09:00:00.000Z' }, end: { dateTime: '2026-08-20T10:00:00.000Z' } }] })
      }
    })

    const state = await service.refresh()

    expect(state.status).toBe('offline')
    expect(state.current?.title).toBe('Cached current')
    expect(state.next?.title).toBe('Cached next')
    expect(state.agenda.map((event) => event.title)).toEqual(['Work agenda'])
    const saved = JSON.parse(store.settings.get(GOOGLE_CALENDAR_STORAGE_KEYS.cache) ?? '{}') as { events?: Array<{ title?: string }> }
    expect(saved.events?.map((event) => event.title)).toEqual(['Cached current', 'Cached next', 'Work agenda'])
  })

  it('anchors an overnight agenda to yesterday before its configured end time', async () => {
    const now = new Date('2026-08-20T18:00:00.000Z') // 01:00 on Aug 21 in Bangkok
    const store = new MemoryStore()
    store.settings.set('timezone', 'Asia/Bangkok')
    store.settings.set(HUD_PREFERENCES_STORAGE_KEY, JSON.stringify({ dayStartTime: '22:00', dayEndTime: '06:00' }))
    seedConnectedStore(store, now, [
      { id: 'primary:too-early', remoteId: 'too-early', calendarId: 'primary', calendarName: 'Main', title: 'Ends at start', start: '2026-08-20T14:00:00.000Z', end: '2026-08-20T15:00:00.000Z' },
      { id: 'primary:evening', remoteId: 'evening', calendarId: 'primary', calendarName: 'Main', title: 'Evening work', start: '2026-08-20T16:00:00.000Z', end: '2026-08-20T17:00:00.000Z' },
      { id: 'primary:current', remoteId: 'current', calendarId: 'primary', calendarName: 'Main', title: 'Late break', start: '2026-08-20T17:30:00.000Z', end: '2026-08-20T18:30:00.000Z' },
      { id: 'primary:morning', remoteId: 'morning', calendarId: 'primary', calendarName: 'Main', title: 'Early review', start: '2026-08-20T22:00:00.000Z', end: '2026-08-20T22:30:00.000Z' },
      { id: 'primary:too-late', remoteId: 'too-late', calendarId: 'primary', calendarName: 'Main', title: 'Starts at end', start: '2026-08-20T23:00:00.000Z', end: '2026-08-20T23:30:00.000Z' }
    ])
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter()
    })

    const state = await service.getState()

    expect(state.agenda.map((event) => event.title)).toEqual(['Evening work', 'Late break', 'Early review'])
    expect(state.current?.title).toBe('Late break')
  })

  it('refuses to open a non-Google authorization destination', async () => {
    const store = new MemoryStore()
    const oauth = new FakeOAuthClient()
    oauth.authorizationUrl = 'https://attacker.example/oauth?code_challenge=stolen'
    const openExternal = vi.fn()
    const service = new GoogleCalendarService({
      store,
      browser: { openExternal },
      authAdapter: new FakeAuthAdapter(oauth),
      loopback: {
        async authorize(options) {
          await options.onReady('http://127.0.0.1:54321/oauth2callback')
          return { code: 'authorization-code', redirectUri: 'http://127.0.0.1:54321/oauth2callback' }
        }
      }
    })
    await service.importCredentials(credentialsFile)

    await expect(service.connect()).rejects.toThrow(/unexpected destination/)
    expect(openExternal).not.toHaveBeenCalled()
    expect(store.secrets.has(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)).toBe(false)
  })

  it('caps the persisted event cache even when Google returns excessive pages', async () => {
    const now = new Date('2026-08-20T07:30:00.000Z')
    const store = new MemoryStore()
    seedConnectedStore(store, now)
    const events = Array.from({ length: 250 }, (_, index) => ({
      id: `event-${index}`,
      summary: `Event ${index}`,
      start: { dateTime: new Date(now.getTime() + (index + 1) * 60_000).toISOString() },
      end: { dateTime: new Date(now.getTime() + (index + 2) * 60_000).toISOString() }
    }))
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter(),
      fetch: async () => json({ items: events })
    })

    await service.refresh()

    const cache = JSON.parse(store.settings.get(GOOGLE_CALENDAR_STORAGE_KEYS.cache) ?? '{}') as { events?: unknown[] }
    expect(cache.events).toHaveLength(200)
  })

  it('serves the last bounded cache offline and backs off from five to ten minutes', async () => {
    const now = new Date('2026-08-20T07:30:00.000Z')
    const store = new MemoryStore()
    seedConnectedStore(store, now, [{
      id: 'primary:cached',
      remoteId: 'cached',
      calendarId: 'primary',
      calendarName: 'Main',
      title: 'Cached focus block',
      start: '2026-08-20T07:00:00.000Z',
      end: '2026-08-20T08:00:00.000Z'
    }])
    const clock = new FakeClock(now)
    const service = new GoogleCalendarService({
      store,
      clock,
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter(),
      fetch: async () => { throw new Error('network unavailable') }
    })

    const first = await service.start()

    expect(first.status).toBe('offline')
    expect(first.stale).toBe(true)
    expect(first.current?.title).toBe('Cached focus block')
    expect(clock.pendingDelays()).toContain(5 * 60_000)

    await service.refresh()
    expect(clock.pendingDelays()).toContain(10 * 60_000)
    service.stop()
  })

  it('retries one Calendar 401 with a forced token refresh', async () => {
    const now = new Date('2026-08-20T07:30:00.000Z')
    const store = new MemoryStore()
    seedConnectedStore(store, now)
    const oauth = new FakeOAuthClient()
    let calls = 0
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter(oauth),
      fetch: async () => {
        calls += 1
        return calls === 1 ? json({ error: { message: 'expired' } }, 401) : json({ items: [] })
      }
    })

    const state = await service.refresh()

    expect(state.status).toBe('connected')
    expect(oauth.accessTokenForces).toEqual([false, true])
  })

  it('persists reauthorization state when the refresh grant is invalid', async () => {
    const now = new Date('2026-08-20T07:30:00.000Z')
    const store = new MemoryStore()
    seedConnectedStore(store, now)
    const oauth = new FakeOAuthClient()
    oauth.accessTokenError = new Error('invalid_grant')
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter(oauth),
      fetch: async () => json({ items: [] })
    })

    const state = await service.start()

    expect(state.status).toBe('reauthorization_required')
    expect(store.settings.get(GOOGLE_CALENDAR_STORAGE_KEYS.authState)).toBe('reauthorization_required')
    service.stop()
  })

  it('revokes best-effort and removes tokens, cached titles, and selections on disconnect', async () => {
    const now = new Date('2026-08-20T07:30:00.000Z')
    const store = new MemoryStore()
    seedConnectedStore(store, now)
    const oauth = new FakeOAuthClient()
    const service = new GoogleCalendarService({
      store,
      clock: new FakeClock(now),
      browser: { openExternal: vi.fn() },
      authAdapter: new FakeAuthAdapter(oauth)
    })

    const state = await service.disconnect()

    expect(oauth.revoked).toEqual(['stored-refresh-token'])
    expect(store.secrets.has(GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken)).toBe(false)
    expect(store.secrets.has(GOOGLE_CALENDAR_STORAGE_KEYS.credentials)).toBe(true)
    expect(store.settings.has(GOOGLE_CALENDAR_STORAGE_KEYS.cache)).toBe(false)
    expect(store.settings.has(GOOGLE_CALENDAR_STORAGE_KEYS.config)).toBe(false)
    expect(state.status).toBe('disconnected')
  })
})

describe('NodeLoopbackAuthorization', () => {
  it('accepts one matching-state callback on a random 127.0.0.1 port', async () => {
    const loopback = new NodeLoopbackAuthorization()
    const result = await loopback.authorize({
      expectedState: 'expected-state',
      timeoutMs: 2_000,
      onReady: async (redirectUri) => {
        const response = await fetch(`${redirectUri}?state=expected-state&code=one-time-code`)
        expect(response.status).toBe(200)
      }
    })

    expect(result.code).toBe('one-time-code')
    expect(result.redirectUri).toMatch(/^http:\/\/127\.0\.0\.1:\d+\/oauth2callback$/)
  })

  it('rejects a callback whose OAuth state does not match', async () => {
    const loopback = new NodeLoopbackAuthorization()
    await expect(loopback.authorize({
      expectedState: 'expected-state',
      timeoutMs: 2_000,
      onReady: async (redirectUri) => {
        const response = await fetch(`${redirectUri}?state=attacker-state&code=stolen-code`)
        expect(response.status).toBe(400)
      }
    })).rejects.toThrow(/state did not match/)
  })

  it('ignores non-GET callback attempts without consuming the one-shot listener', async () => {
    const loopback = new NodeLoopbackAuthorization()
    const result = await loopback.authorize({
      expectedState: 'expected-state',
      timeoutMs: 2_000,
      onReady: async (redirectUri) => {
        const rejected = await fetch(`${redirectUri}?state=expected-state&code=posted-code`, { method: 'POST' })
        expect(rejected.status).toBe(405)
        const accepted = await fetch(`${redirectUri}?state=expected-state&code=get-code`)
        expect(accepted.status).toBe(200)
      }
    })

    expect(result.code).toBe('get-code')
  })
})
