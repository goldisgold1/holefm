import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { PlanningService, type PlannerCalendar } from '../src/main/planning-service.js'
import type { GoogleHudCalendarEvent } from '../src/main/google-calendar.js'

const opened: AppDatabase[] = []
afterEach(() => { for (const db of opened.splice(0)) db.close() })

describe('task Archive Calendar failure and retry', () => {
  it.each(['get', 'delete'])('preserves the active task on %s failure, then archives once on retry', async stage => {
    const db = new AppDatabase(':memory:'); opened.push(db); db.seed('no-fixture-doctrine')
    const event = { id: 'fixture-event', calendarId: 'fixture-calendar', title: 'Fixture Calendar task',
      start: '2026-10-16', end: '2026-10-17', allDay: true, colorId: '6', etag: 'fixture-etag' } as GoogleHudCalendarEvent
    let fail = true, reads = 0, deletes = 0
    const calendar = {
      async getPlannerEvent() { reads++; if (fail && stage === 'get') throw new Error('Fixture Calendar offline'); return event },
      async deletePlannerEvent() { deletes++; if (fail && stage === 'delete') throw new Error('Fixture Calendar refused deletion') }
    } as unknown as PlannerCalendar
    const planning = new PlanningService(db, calendar)
    db.saveWorkspaceRecord('db_tasks', { id: 'fixture-archive', title: event.title, status: 'Scheduled',
      scheduledStart: event.start, scheduledEnd: event.end, calendarId: event.calendarId,
      calendarEventId: event.id, calendarEventKey: 'fixture-calendar:fixture-event', completionEvidence: 'Retain my evidence' })
    await expect(planning.archiveTask('fixture-archive', true)).rejects.toThrow('Fixture Calendar')
    expect(db.listWorkspaceRecords('db_tasks').some(t => t.id === 'fixture-archive')).toBe(true)
    expect(db.listTrash().some(t => t.entityId === 'fixture-archive')).toBe(false)
    fail = false
    await planning.archiveTask('fixture-archive', true)
    expect(db.listWorkspaceRecords('db_tasks').some(t => t.id === 'fixture-archive')).toBe(false)
    const archived = db.listTrash().find(t => t.entityId === 'fixture-archive')!
    expect(archived.snapshot).toMatchObject({ title: event.title, completionEvidence: 'Retain my evidence' })
    const calls = [reads, deletes]
    await planning.archiveTask('fixture-archive', true)
    expect([reads, deletes]).toEqual(calls)
    expect(db.listTrash().find(t => t.entityId === 'fixture-archive')).toEqual(archived)
  })
})
