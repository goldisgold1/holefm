import { afterEach, describe, expect, it, vi } from 'vitest'
import { DesktopCalendarBridge } from '../src/server/calendar-bridge.js'
import type { GoogleCalendarHudState } from '../src/main/google-calendar.js'

const event = { id: 'primary:event1', remoteId: 'event1', calendarId: 'primary', calendarName: 'Main',
  title: 'Calendar task', start: '2026-10-15', end: '2026-10-16', allDay: true, colorId: '11', etag: 'v1' }
const state: GoogleCalendarHudState = { status: 'connected', current: null, next: null, agenda: [event], priorities: [event],
  calendars: [{ id: 'primary', name: 'Main', primary: true, selected: true }], selectedCalendarIds: ['primary'],
  failedCalendarIds: [], overlapCount: 0, stale: false, timezone: 'Asia/Bangkok', lastSyncedAt: '2026-10-15T16:00:00Z' }
const bridges: DesktopCalendarBridge[] = []
function setup(leaseMs = 75000, requestMs = 35000) {
  const store = new Map<string, string>()
  const bridge = new DesktopCalendarBridge({ getSetting: (key) => store.get(key), setSetting: (key, value) => store.set(key, value) }, () => {}, leaseMs, requestMs)
  bridges.push(bridge)
  const { lease } = bridge.register('calendar-computer1')
  bridge.publish(lease, state)
  return { bridge, lease, store }
}
afterEach(() => { for (const bridge of bridges.splice(0)) bridge.close(); vi.useRealTimers() })

describe('Desktop Calendar bridge', () => {
  it('stores a validated public cache and strips credential-shaped fields', () => {
    const { bridge, lease, store } = setup()
    bridge.publish(lease, { ...state, refresh_token: 'never-upload', credentials: { clientSecret: 'private' } })
    expect([...store.values()].join('')).not.toMatch(/never-upload|clientSecret|private/)
    expect(bridge.getState()).toMatchObject({ status: 'connected', calendars: [{ summary: 'Main' }], priorities: [{ title: 'Calendar task' }] })
  })
  it('rejects forged leases, a second computer, and malformed or oversized data', () => {
    const { bridge, lease } = setup()
    expect(() => bridge.publish('forged', state)).toThrow(/disconnected/)
    expect(() => bridge.register('another-computer')).toThrow(/Another computer/)
    expect(() => bridge.publish(lease, { ...state, agenda: [null] })).toThrow()
    expect(() => bridge.publish(lease, { ...state, calendars: Array(101).fill(state.calendars[0]) })).toThrow()
    expect(bridge.getState().status).toBe('connected')
  })
  it('round-trips planner reads, updates and deletion through only their matching request', async () => {
    const { bridge, lease } = setup()
    const listing = bridge.listPlannerEvents('2026-10-12', '2026-10-18')
    const commands = (await bridge.poll(lease)).commands
    expect(commands[0]).toMatchObject({ method: 'listPlannerEvents', args: ['2026-10-12', '2026-10-18'] })
    expect(() => bridge.respond('forged', { id: commands[0]!.id, result: [] })).toThrow()
    bridge.respond(lease, { id: commands[0]!.id, result: [event] })
    expect(await listing).toEqual([event])
    const changes = { title: 'Moved task', start: '2026-10-16', end: '2026-10-17', allDay: true, priority: 'mit' as const, done: false }
    const saving = bridge.savePlannerEvent({ calendarId: 'primary', eventId: 'event1', etag: 'v1', changes })
    const saved = (await bridge.poll(lease)).commands[0]!
    expect(saved).toMatchObject({ method: 'savePlannerEvent', args: [{ etag: 'v1', changes }] })
    bridge.respond(lease, { id: saved.id, result: { ...event, ...changes, etag: 'v2' } })
    expect(await saving).toMatchObject({ title: 'Moved task', etag: 'v2' })
    expect(() => bridge.respond(lease, { id: saved.id, result: event })).toThrow(/expired/)
    const deleting = bridge.deletePlannerEvent('primary', 'event1', 'v2')
    const deletion = (await bridge.poll(lease)).commands[0]!
    expect(deletion).toMatchObject({ method: 'deletePlannerEvent', args: ['primary', 'event1', 'v2'] })
    bridge.respond(lease, { id: deletion.id, result: null }); await deleting
  })
  it('updates HUD state after completion and preserves provider failures', async () => {
    const { bridge, lease } = setup()
    const completing = bridge.setEventDone('primary', 'primary:event1', true)
    const command = (await bridge.poll(lease)).commands[0]!
    expect(command).toMatchObject({ method: 'setEventDone', args: ['primary', 'primary:event1', true] })
    bridge.respond(lease, { id: command.id, result: { ...state, priorities: [{ ...event, title: 'Calendar task (done)' }] } })
    expect((await completing).priorities?.[0]?.title).toContain('(done)')
    const failed = bridge.refresh()
    const assertion = expect(failed).rejects.toThrow('Reconnect Calendar')
    const refresh = (await bridge.poll(lease)).commands[0]!
    bridge.respond(lease, { id: refresh.id, error: 'Reconnect Calendar' })
    await assertion
  })
  it('expires offline, cancels pending requests and restores cached data without claiming connection', async () => {
    vi.useFakeTimers()
    const { bridge, lease, store } = setup(1000)
    const pending = bridge.refresh()
    const assertion = expect(pending).rejects.toThrow(/connected computer/)
    await bridge.poll(lease)
    await vi.advanceTimersByTimeAsync(1100)
    await assertion
    expect(bridge.getState()).toMatchObject({ status: 'offline', stale: true, current: null, next: null })
    expect(() => bridge.publish(lease, state)).toThrow()
    const restored = new DesktopCalendarBridge({ getSetting: key => store.get(key), setSetting: () => {} }, () => {})
    bridges.push(restored)
    expect(restored.getState()).toMatchObject({ status: 'offline', agenda: [{ title: 'Calendar task' }] })
  })
  it('bounds request waits and never forwards OAuth through the web', async () => {
    vi.useFakeTimers()
    const { bridge } = setup(75000, 100)
    const request = bridge.refresh()
    const assertion = expect(request).rejects.toThrow(/timed out/)
    await vi.advanceTimersByTimeAsync(101); await assertion
    await expect(bridge.connect()).rejects.toThrow(/from hole.fm/)
    await expect(bridge.importCredentials()).rejects.toThrow(/from hole.fm/)
  })
  it('wakes a long poll for a new operation, and rejects invalid operation results', async () => {
    const { bridge, lease } = setup()
    const polling = bridge.poll(lease)
    const request = bridge.getPlannerEvent('primary', 'event1')
    const assertion = expect(request).rejects.toThrow(/invalid response/)
    const command = (await polling).commands[0]!
    bridge.respond(lease, { id: command.id, result: { title: 'incomplete' } })
    await assertion
  })
})
