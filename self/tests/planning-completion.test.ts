import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { PlanningService, type PlannerCalendar } from '../src/main/planning-service.js'
import type { GoogleHudCalendarEvent } from '../src/main/google-calendar.js'
import type { EntityRecord, PriorityDayLog } from '../src/shared/contracts.js'
import { addDateKeyDays, localDateKey } from '../src/shared/dates.js'
import { taskDoneForMember } from '../src/shared/current-week-tasks.js'
import { planningHistoryRows } from '../src/shared/planning-history.js'

const databases: AppDatabase[] = []
afterEach(() => { for (const database of databases.splice(0)) database.close() })
const calendarId = 'test@example.com'
const day = localDateKey()

function fixture() {
  const database = new AppDatabase(':memory:')
  databases.push(database)
  database.seed('nonexistent-test-doctrine')
  const events = new Map<string, GoogleHudCalendarEvent>()
  let version = 0
  let connected = true
  let nextWrite: { started: () => void; wait: Promise<void>; fail: boolean } | undefined
  const calendar: PlannerCalendar = {
    state: async () => ({ status: connected ? 'connected' : 'disconnected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
    listPlannerEvents: async () => [...events.values()],
    getPlannerEvent: async (_calendarId, eventId) => events.get(eventId),
    savePlannerEvent: async ({ eventId, changes }) => {
      const delayed = nextWrite
      nextWrite = undefined
      if (delayed) { delayed.started(); await delayed.wait; if (delayed.fail) throw new Error('Delayed failure') }
      if (!connected) throw new Error('Offline')
      const remoteId = eventId ?? `event_${++version}`
      const event: GoogleHudCalendarEvent = { id: `${encodeURIComponent(calendarId)}:${remoteId}`, remoteId, calendarId,
        calendarName: 'Test', title: changes.title + (changes.done ? ' (done)' : ''), start: changes.start, end: changes.end,
        allDay: changes.allDay, colorId: changes.priority === 'mit' ? '11' : '6', etag: String(++version) }
      events.set(remoteId, event)
      return event
    },
    deletePlannerEvent: async (_calendarId, eventId) => { events.delete(eventId) }
  }
  const planning = new PlanningService(database, calendar)
  const me = database.companyDeviceId()
  const pauseNextWrite = (fail = false) => {
    let release!: () => void
    let started!: () => void
    const ready = new Promise<void>((resolve) => { started = resolve })
    const wait = new Promise<void>((resolve) => { release = resolve })
    nextWrite = { started, wait, fail }
    return { started: ready, release }
  }
  return { database, events, planning, me, pauseNextWrite, offline: () => { connected = false }, online: () => { connected = true } }
}

async function shared(f: ReturnType<typeof fixture>, extra: Partial<EntityRecord> = {}) {
  await f.planning.saveTask({ id: 'oopsie', title: 'Make New Oopsie.bio Assets', companyScope: 'company',
    status: 'Doing', priority: 'mit', deadline: day, assigneeDeviceIds: [f.me], completionMode: 'shared', ...extra })
  return f.database.listCompanyWorkBlocks()[0]!
}

function history(event: GoogleHudCalendarEvent): PriorityDayLog[] {
  return [{ id: 'day', date: day, timezone: 'Asia/Bangkok', total: 1, completed: 1, mitCount: 1,
    secondaryCount: 0, delegateCount: 0, capturedAt: new Date().toISOString(), tasks: [{ id: event.id,
      eventId: event.id, calendarId: event.calendarId, title: event.title.replace(/ \(done\)$/, ''),
      start: event.start, end: event.end, done: true, priority: 'mit' }] }]
}

describe('completion identity across planner, Calendar and Company', () => {
  it.each([false, true])('preserves the latest edit during a slow personal Calendar write (failure=%s)', async (fail) => {
    const f = fixture()
    const gate = f.pauseNextWrite(fail)
    const creating = f.planning.saveTask({ id: 'mine', title: 'Personal', status: 'Scheduled', scheduledStart: day })
    await gate.started
    const completing = f.planning.saveTask({ id: 'mine', status: 'Done' })
    gate.release()
    await Promise.all([creating, completing])
    await f.planning.syncWeek(day)
    expect(f.database.getWorkspaceRecord('db_tasks', 'mine')?.status).toBe('Done')
    expect(f.database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
    expect(f.events.size).toBe(1)
    expect([...f.events.values()][0]?.title).toBe('Personal (done)')
  })

  it('preserves completion while an assigned Company event is still being created', async () => {
    const f = fixture()
    const gate = f.pauseNextWrite()
    const creating = shared(f)
    await gate.started
    const completing = f.planning.saveTask({ id: 'oopsie', status: 'Done' })
    gate.release()
    await Promise.all([creating, completing])
    await f.planning.syncWeek(day)
    expect(f.database.getWorkspaceRecord('db_tasks', 'oopsie')?.status).toBe('Done')
    expect(f.database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
    expect(f.events.size).toBe(1)
    expect([...f.events.values()][0]?.title).toBe('Make New Oopsie.bio Assets (done)')
  })

  it('repairs the reported completed legacy session without importing or rendering a second MINE task', async () => {
    const f = fixture()
    const block = await shared(f)
    const event = f.events.get(String(block.calendarEventId))!
    // Reproduce 1.6.88: Calendar and the block are done; the Company task stays Doing.
    f.events.set(event.remoteId, { ...event, title: `${event.title} (done)` })
    f.database.saveCompanyWorkBlock({ ...block, completed: true, taskCompletionBase: undefined,
      calendarBase: { ...(block.calendarBase as object), done: true } })
    f.database.setCalendarTaskCompletionReward({ calendarId, eventId: event.id, done: true, date: day, priority: 'mit' })
    const earnedBefore = f.database.list('rewardEvents').reduce((total, reward) => total + Number(reward.xp), 0)
    f.database.upsert('priorityDayLogs', history(event)[0]!)
    const snapshot = await f.planning.list(day, true)
    expect(snapshot.tasks.filter((task) => task.title === event.title)).toHaveLength(1)
    expect(snapshot.tasks.find((task) => task.id === 'oopsie')?.status).toBe('Done')
    expect(planningHistoryRows(snapshot.priorityHistory, snapshot.tasks, snapshot.workBlocks)).toEqual([])
    await f.planning.list(day, true)
    expect(f.database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
    expect(f.events.size).toBe(1)
    expect(f.database.list('rewardEvents').reduce((total, reward) => total + Number(reward.xp), 0)).toBe(earnedBefore)
    await f.planning.saveTask({ id: 'oopsie', status: 'Scheduled' })
    expect(f.database.list('rewardEvents').reduce((total, reward) => total + Number(reward.xp), 0)).toBe(0)
    await f.planning.saveTask({ id: 'oopsie', status: 'Done' })
    expect(f.database.list('rewardEvents').reduce((total, reward) => total + Number(reward.xp), 0)).toBe(earnedBefore)
  })

  it.each([false, true])('completes and reopens the same Company task and event (timed=%s)', async (timed) => {
    const f = fixture()
    let block = await shared(f)
    if (timed) block = await f.planning.saveWorkBlock({ id: 'timed', taskId: 'oopsie', assigneeDeviceId: f.me,
      start: `${day}T09:00:00+07:00`, end: `${day}T10:00:00+07:00` })
    const eventId = String(block.calendarEventId)
    for (const status of ['Done', 'Done', 'Scheduled', 'Scheduled', 'Done']) {
      await f.planning.saveTask({ id: 'oopsie', status })
      await f.planning.syncWeek(day)
      expect(f.database.getWorkspaceRecord('db_tasks', 'oopsie')?.status).toBe(status)
      expect(f.database.getCompanyWorkBlock(block.id)?.completed).toBe(status === 'Done')
      expect(f.events.get(eventId)?.title.endsWith(' (done)')).toBe(status === 'Done')
      expect(f.database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
      expect(f.database.listCompanyWorkBlocks()).toHaveLength(1)
      expect([...f.events.keys()]).toEqual([eventId])
    }
  })

  it.each(['raw', 'encoded'])('maps a Calendar checkbox back to its Company task (%s ID)', async (format) => {
    const f = fixture()
    const block = await shared(f)
    const event = f.events.get(String(block.calendarEventId))!
    const id = format === 'raw' ? event.remoteId : event.id
    f.events.set(event.remoteId, { ...event, title: `${event.title} (done)`, etag: 'external-done' })
    await f.planning.reconcileCalendarCompletion(calendarId, id, true)
    await f.planning.reconcileCalendarCompletion(calendarId, id, true)
    await f.planning.syncWeek(day)
    expect(f.database.getWorkspaceRecord('db_tasks', 'oopsie')?.status).toBe('Done')
    expect(f.database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
    expect(f.events.size).toBe(1)
    const rewards = f.database.list('rewardEvents').filter((item) => item.source === 'calendar_task_mit' && Number(item.xp) > 0)
    expect(rewards).toHaveLength(1)
  })

  it('imports external completion and reopening into the existing Company record', async () => {
    const f = fixture()
    const block = await shared(f)
    const event = f.events.get(String(block.calendarEventId))!
    for (const done of [true, false, true]) {
      f.events.set(event.remoteId, { ...event, title: event.title + (done ? ' (done)' : ''), etag: `external-${done}` })
      await f.planning.syncWeek(day)
      expect(f.database.getWorkspaceRecord('db_tasks', 'oopsie')?.status).toBe(done ? 'Done' : 'Scheduled')
      expect(f.database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
      expect(f.events.size).toBe(1)
    }
  })

  it('reconciles completion at the start of a local month even when its UTC date is the previous month', async () => {
    const f = fixture()
    const first = `${day.slice(0, 7)}-01`
    await shared(f, { deadline: first })
    const block = await f.planning.saveWorkBlock({ id: 'midnight', taskId: 'oopsie', assigneeDeviceId: f.me,
      start: new Date(`${first}T00:30:00`).toISOString(), end: new Date(`${first}T01:30:00`).toISOString() })
    const event = f.events.get(String(block.calendarEventId))!
    f.events.set(event.remoteId, { ...event, title: `${event.title} (done)`, etag: 'external-midnight-done' })
    const snapshot = await f.planning.list(first, true, 'month')
    expect(snapshot.tasks.find((task) => task.id === 'oopsie')?.status).toBe('Done')
    expect(f.database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
    expect(f.events.size).toBe(1)
  })

  it('keeps per-person completion independent and preserves a peer completion from a stale checkbox snapshot', async () => {
    const f = fixture()
    const block = await shared(f, { completionMode: 'everyone', assigneeDeviceIds: [f.me, 'peer'] })
    const stale = f.database.getWorkspaceRecord('db_tasks', 'oopsie')!
    await f.planning.saveTask({ id: 'oopsie', status: 'Done' })
    expect(f.database.getWorkspaceRecord('db_tasks', 'oopsie')).toMatchObject({ status: 'Doing', completedByDeviceIds: [f.me] })
    expect(f.database.getCompanyWorkBlock(block.id)?.completed).toBe(true)
    const current = f.database.getWorkspaceRecord('db_tasks', 'oopsie')!
    f.database.saveWorkspaceRecord('db_tasks', { ...current, completedByDeviceIds: [f.me, 'peer'], status: 'Done' })
    await f.planning.saveTask({ ...stale, status: 'Scheduled' })
    const reopened = f.database.getWorkspaceRecord('db_tasks', 'oopsie')!
    expect(reopened).toMatchObject({ status: 'Doing', completedByDeviceIds: ['peer'] })
    expect(taskDoneForMember(reopened, f.me)).toBe(false)
    expect(taskDoneForMember(reopened, 'peer')).toBe(true)
    expect(f.database.getCompanyWorkBlock(block.id)?.completed).toBe(false)
  })

  it('publishes shared completion received from the other PC without altering either person’s scheduled time', async () => {
    const alice = fixture()
    const bob = fixture()
    await shared(alice, { assigneeDeviceIds: [alice.me, bob.me] })
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    await bob.planning.syncAssignedCompanyCalendar()
    const bobBlock = bob.database.listCompanyWorkBlocks().find((block) => block.assigneeDeviceId === bob.me)!
    await bob.planning.saveWorkBlock({ ...bobBlock, start: `${day}T14:00:00+07:00`, end: `${day}T15:00:00+07:00` })
    alice.database.applyCompanyEvents(bob.database.companyEventsAfter(alice.database.companyEventCursors()))
    await alice.planning.saveTask({ id: 'oopsie', status: 'Done' })
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter(bob.database.companyEventCursors()))
    await bob.planning.syncAssignedCompanyCalendar()
    expect(bob.database.getWorkspaceRecord('db_tasks', 'oopsie')?.status).toBe('Done')
    expect(bob.database.getCompanyWorkBlock(bobBlock.id)).toMatchObject({ completed: true,
      start: `${day}T14:00:00+07:00`, end: `${day}T15:00:00+07:00` })
    expect(alice.events.size).toBe(1)
    expect(bob.events.size).toBe(1)
    expect([...bob.events.values()][0]?.title).toBe('Make New Oopsie.bio Assets (done)')
  })

  it('retries an offline completion without creating another task or event', async () => {
    const f = fixture()
    const block = await shared(f)
    f.offline()
    await f.planning.saveTask({ id: 'oopsie', status: 'Done' })
    expect(f.database.getCompanyWorkBlock(block.id)).toMatchObject({ completed: true, calendarSyncStatus: 'pending' })
    f.online()
    await f.planning.syncWeek(day)
    await f.planning.syncWeek(day)
    expect(f.database.getWorkspaceRecord('db_tasks', 'oopsie')?.status).toBe('Done')
    expect(f.database.listCompanyWorkBlocks()).toHaveLength(1)
    expect(f.events.size).toBe(1)
  })

  it('finishes a focus session using the same Company task and Calendar event', async () => {
    const f = fixture()
    await shared(f)
    f.database.saveWorkspaceRecord('db_tasks', { id: 'oopsie', status: 'Done' })
    await f.planning.completeFromFocus('oopsie')
    await f.planning.completeFromFocus('oopsie')
    expect([...f.events.values()][0]?.title).toBe('Make New Oopsie.bio Assets (done)')
    expect(f.database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
    expect(f.events.size).toBe(1)
  })

  it('keeps a personal task stable through completion, reopening and sync', async () => {
    const f = fixture()
    await f.planning.saveTask({ id: 'mine', title: 'Personal task', status: 'Scheduled', scheduledStart: day,
      scheduledEnd: addDateKeyDays(day, 1), priority: 'secondary' })
    for (const status of ['Done', 'Scheduled', 'Done']) {
      await f.planning.saveTask({ id: 'mine', status })
      await f.planning.syncWeek(day)
      expect(f.database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
      expect(f.events.size).toBe(1)
    }
  })
})

describe('Calendar history identity', () => {
  it('suppresses a linked session’s history even when its Company task has no Calendar fields', () => {
    const event = { id: `${encodeURIComponent(calendarId)}:remote`, remoteId: 'remote', calendarId, calendarName: 'Test',
      title: 'Oopsie', start: day, end: addDateKeyDays(day, 1) }
    expect(planningHistoryRows(history(event), [{ id: 'shared', title: 'Oopsie', companyScope: 'company' }],
      [{ id: 'block', taskId: 'shared', calendarId, calendarEventId: 'remote' }])).toEqual([])
  })

  it('retains unrelated same-title tasks and collapses repeated history captures by event identity', () => {
    const event = { id: 'primary:one', remoteId: 'one', calendarId: 'primary', calendarName: 'Test', title: 'Same title', start: day, end: day }
    const logs = history(event)
    expect(planningHistoryRows([...logs, ...logs], [{ id: 'different', title: event.title, calendarId: 'other',
      calendarEventId: 'one', scheduledStart: day }], [])).toHaveLength(1)
  })
})
