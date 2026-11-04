import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import type { GoogleCalendarHudState, PriorityDayLog } from '../src/shared/contracts.js'

const directories: string[] = []
const databases: AppDatabase[] = []

function fixture(): AppDatabase {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-priorities-'))
  directories.push(directory)
  const database = new AppDatabase(join(directory, 'test.sqlite'))
  databases.push(database)
  return database
}

function state(title = 'Ship the test'): GoogleCalendarHudState {
  return {
    status: 'connected', current: null, next: null, overlapCount: 0, stale: false,
    timezone: 'Asia/Bangkok', calendars: [],
    agenda: [{
      id: 'event-1', calendarId: 'calendar-1', calendarTitle: 'Work', colorId: '11', title,
      start: '2026-08-28T02:00:00.000Z', end: '2026-08-28T03:00:00.000Z'
    }]
  }
}

afterEach(() => {
  for (const database of databases.splice(0)) database.close()
  for (const directory of directories.splice(0)) rmSync(directory, { recursive: true, force: true })
})

describe('calendar priority history', () => {
  it('preserves each operational day and updates completion without duplicating records', () => {
    const database = fixture()
    database.capturePriorityDay(state(), '2026-08-28T04:00:00.000Z')
    database.capturePriorityDay(state('Ship the test (done)'), '2026-08-28T05:00:00.000Z')
    database.capturePriorityDay({ ...state(), agenda: [] }, '2026-08-29T04:00:00.000Z')

    const days = database.list('priorityDayLogs') as unknown as PriorityDayLog[]
    expect(days).toHaveLength(2)
    expect(days.find((day) => day.date === '2026-08-28')).toMatchObject({
      total: 1,
      completed: 1,
      mitCount: 1,
      tasks: [expect.objectContaining({ title: 'Ship the test', priority: 'mit', done: true })]
    })
    expect(days.find((day) => day.date === '2026-08-29')).toMatchObject({ total: 0, completed: 0, tasks: [] })
  })
})
