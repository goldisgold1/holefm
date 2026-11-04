import { mkdtempSync, rmSync } from 'node:fs'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { decodeWire, encodeWire } from '../src/shared/wire-codec.js'
import type { ServerConfig } from '../src/server/config.js'
import { createHttpServer } from '../src/server/http.js'
import { Organizations } from '../src/server/organizations.js'
import { ServerStore } from '../src/server/store.js'
import { WorkspaceManager } from '../src/server/workspaces.js'
import type { GoogleCalendarHudState, GoogleHudCalendarEvent } from '../src/main/google-calendar.js'

const KEY = 'test-calendar-sso-0123456789abcdef'
let base = ''
let shutdown: () => void = () => {}
const abort = new AbortController()
let lease = ''
let providerLoop: Promise<void> | undefined
let event: GoogleHudCalendarEvent = { id: 'primary:work1', remoteId: 'work1', calendarId: 'primary', calendarName: 'Work',
  title: 'Synthetic calendar work', start: '2026-10-15', end: '2026-10-16', allDay: true, colorId: '11', etag: 'v1' }
const state = (): GoogleCalendarHudState => ({ status: 'connected', current: null, next: null, agenda: [event], priorities: [event],
  calendars: [{ id: 'primary', name: 'Work', primary: true, selected: true }], selectedCalendarIds: ['primary'],
  failedCalendarIds: [], overlapCount: 0, stale: false, timezone: 'Asia/Bangkok', lastSyncedAt: new Date().toISOString() })
const operations: string[] = []

beforeAll(async () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'tos-server-calendar-'))
  const config: ServerConfig = { host: '127.0.0.1', port: 0, dataDir, appRoot: resolve('.'), webRoot: join(dataDir, 'none'),
    version: 'test', trustProxy: false, cookieSecure: false, allowSignup: false, lanSync: false, ssoKey: KEY, holefmUrl: 'http://holefm.test' }
  const store = new ServerStore(join(dataDir, 'server.sqlite'))
  const organizations = new Organizations(store)
  const workspaces = new WorkspaceManager({ dataDir, appRoot: config.appRoot, version: 'test', masterKey: Buffer.alloc(32, 3) }, organizations)
  const server = createHttpServer({ config, store, workspaces, organizations })
  await new Promise<void>(done => server.listen(0, '127.0.0.1', done))
  base = 'http://127.0.0.1:' + (server.address() as AddressInfo).port
  shutdown = () => { server.closeAllConnections(); server.close(); workspaces.closeAll(); store.close(); rmSync(dataDir, { recursive: true, force: true }) }
})
afterAll(async () => { abort.abort(); await providerLoop?.catch(() => {}); shutdown() })

function client(user: string) {
  let cookie = '', csrf = ''
  async function send(path: string, body?: unknown, signal?: AbortSignal, csrfOverride?: string) {
    const response = await fetch(base + path, { method: body === undefined ? 'GET' : 'POST', signal,
      headers: { Origin: base, 'X-Holeai-Self-Key': KEY, 'X-Holeai-User': user, 'X-Holeai-Name': user,
        'X-Holeai-Role': 'owner', 'X-Holeai-Modes': 'self', Cookie: cookie, 'X-CSRF-Token': csrfOverride ?? csrf,
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
      body: body === undefined ? undefined : JSON.stringify(body) })
    const payload = await response.json() as any
    const setCookie = response.headers.get('set-cookie')
    if (setCookie) cookie = setCookie.split(';')[0]!
    if (payload.csrf) csrf = payload.csrf
    return { status: response.status, payload }
  }
  return { send, rpc: async (channel: string, args: unknown[] = []) => {
    const result = await send('/api/rpc/' + channel, JSON.parse(encodeWire({ args })))
    return decodeWire<{ ok: boolean; result?: any; error?: string }>(JSON.stringify(result.payload))
  } }
}
const owner = client('calendar.owner-0001')
const other = client('calendar.other-0002')

describe('Calendar through authenticated Self HTTP and planner', () => {
  it('publishes event data into only the connected account HUD', async () => {
    await owner.send('/api/auth/status'); await other.send('/api/auth/status')
    const registration = await owner.send('/api/calendar/bridge/register', { client: 'calendar-desktop-1' })
    expect(registration.status).toBe(200); lease = registration.payload.lease
    expect((await owner.send('/api/calendar/bridge/state', { lease, state: state() })).status).toBe(200)
    expect((await owner.rpc('hud:snapshot')).result.calendar).toMatchObject({ status: 'connected', agenda: [{ title: event.title }] })
    expect(JSON.stringify((await other.rpc('hud:snapshot')).result.calendar)).not.toContain(event.title)
  })
  it('refuses cross-account leases, missing CSRF, and remote OAuth', async () => {
    expect((await other.send('/api/calendar/bridge/state', { lease, state: state() })).status).toBe(409)
    expect((await owner.send('/api/calendar/bridge/state', { lease, state: state() }, undefined, '')).status).toBe(403)
    expect((await owner.rpc('google-calendar:connect')).ok).toBe(false)
    expect((await owner.send('/api/calendar/bridge/register', { client: 'second-computer' })).status).toBe(409)
  })
  it('imports once, moves a task back to Calendar, and synchronizes completion', async () => {
    providerLoop = (async () => {
      while (!abort.signal.aborted) {
        const poll = await owner.send('/api/calendar/bridge/poll', { lease }, abort.signal)
        if (poll.status !== 200) return
        for (const command of poll.payload.commands) {
          operations.push(command.method)
          let result: unknown
          if (command.method === 'listPlannerEvents') result = [event]
          else if (command.method === 'getPlannerEvent') result = event
          else if (command.method === 'savePlannerEvent') {
            const changes = command.args[0].changes
            event = { ...event, ...changes, title: changes.title + (changes.done ? ' (done)' : ''), etag: 'v2' }
            result = event
          } else if (command.method === 'setEventDone') {
            event = { ...event, title: event.title.replace(/ \(done\)$/, '') + (command.args[2] ? ' (done)' : '') }
            result = state()
          } else result = state()
          expect((await owner.send('/api/calendar/bridge/result', { lease, id: command.id, result })).status).toBe(200)
        }
      }
    })()
    const first = await owner.rpc('planning:list', ['2026-10-15', true, 'week'])
    expect(first.ok).toBe(true)
    const listed = (await owner.rpc('workspace:list-records', ['db_tasks'])).result
    const imported = Array.isArray(listed) ? listed.find((item: any) => item.calendarEventId === 'work1') : undefined
    expect(imported).toBeTruthy()
    await owner.rpc('planning:list', ['2026-10-15', true, 'week'])
    const again = (await owner.rpc('workspace:list-records', ['db_tasks'])).result
    expect(again.filter((item: any) => item.calendarEventId === 'work1')).toHaveLength(1)
    const saved = await owner.rpc('planning:save-task', [{ ...imported, scheduledStart: '2026-10-16', scheduledEnd: '2026-10-17' }])
    expect(saved.ok).toBe(true)
    expect(event.start).toBe('2026-10-16')
    const done = await owner.rpc('google-calendar:set-event-done', ['primary', 'primary:work1', true, 'mit'])
    expect(done.ok).toBe(true)
    expect(done.result.priorities[0].title).toContain('(done)')
    expect(operations).toContain('savePlannerEvent')
  }, 60000)
})
