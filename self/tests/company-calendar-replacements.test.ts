import { describe, expect, it } from 'vitest'
import { matchesCalendarEventLink, timedCompanyEventReplacements } from '../src/shared/company-calendar-replacements.js'

const task = { id: 'task', title: 'Launch tests', companyScope: 'company' }
const automatic = { id: 'auto', taskId: 'task', assigneeDeviceId: 'me', autoAllDay: true,
  start: '2026-09-29', end: '2026-09-30', calendarId: 'primary', calendarEventId: 'all_day', calendarSyncStatus: 'synced' }
const allDay = { id: 'primary:all_day', calendarId: 'primary', title: 'Launch tests',
  start: '2026-09-29', allDay: true }
const timed = { id: 'primary:timed', calendarId: 'primary', title: 'Launch tests',
  start: '2026-09-29T06:30:00.000Z', allDay: false }

describe('company Calendar replacement matching', () => {
  it('matches composite HUD IDs to the raw Calendar event ID', () => {
    expect(matchesCalendarEventLink(allDay, 'primary', 'all_day')).toBe(true)
    expect(matchesCalendarEventLink(allDay, 'other', 'all_day')).toBe(false)
  })

  it('matches one timed session but not another assignee or day', () => {
    expect(timedCompanyEventReplacements([allDay, timed], [automatic], [task], 'me'))
      .toEqual([{ block: automatic, event: timed }])
    expect(timedCompanyEventReplacements([allDay, timed], [automatic], [task], 'other')).toEqual([])
    expect(timedCompanyEventReplacements([allDay, { ...timed, start: '2026-09-30T06:30:00.000Z' }], [automatic], [task], 'me')).toEqual([])
  })

  it('leaves ambiguous or already-linked events alone', () => {
    expect(timedCompanyEventReplacements([allDay, timed, { ...timed, id: 'primary:second' }], [automatic], [task], 'me')).toEqual([])
    const manual = { ...automatic, id: 'manual', autoAllDay: false, calendarEventId: 'timed' }
    expect(timedCompanyEventReplacements([allDay, timed], [automatic, manual], [task], 'me')).toEqual([])
    const secondTask = { id: 'other_task', title: 'Launch tests' }
    const secondAutomatic = { ...automatic, id: 'other_auto', taskId: 'other_task', calendarEventId: 'other_all_day' }
    expect(timedCompanyEventReplacements([allDay, timed], [automatic, secondAutomatic], [task, secondTask], 'me')).toEqual([])
  })
})
