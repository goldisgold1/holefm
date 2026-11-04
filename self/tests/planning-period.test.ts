import { describe, expect, it } from 'vitest'
import { goalOverlaps, monthInPlanningYear, moveTaskToDate, periodMonthInPlanningYear, planningYearForDate, planningYearLabel, planningYearStartDate, quarterInPlanningYear } from '../src/shared/planning-period.js'

describe('planning periods', () => {
  it('maps the November planning year across calendar years and leap February', () => {
    expect(planningYearForDate('2024-01-15', 11)).toBe(2023)
    expect(monthInPlanningYear(2023, 2, 11)).toMatchObject({ year: 2024, month: 1, start: '2024-01-01', end: '2024-01-31' })
    expect(quarterInPlanningYear(2023, 1, 11)).toMatchObject({ start: '2023-11-01', end: '2024-01-31' })
    expect(quarterInPlanningYear(2023, 2, 11)).toMatchObject({ start: '2024-02-01', end: '2024-04-30' })
    expect(monthInPlanningYear(2023, 3, 11).end).toBe('2024-02-29')
  })

  it('anchors custom quarters on September 28 without moving calendar months', () => {
    expect(planningYearStartDate(undefined)).toEqual({ month: 9, day: 28 })
    expect(planningYearStartDate('09-28')).toEqual({ month: 9, day: 28 })
    expect(planningYearForDate('2026-09-27', 9, 28)).toBe(2025)
    expect(planningYearForDate('2026-09-28', 9, 28)).toBe(2026)
    expect(planningYearLabel(2026, 9, 28)).toBe('Sep 28, 2026 – Sep 27, 2027')
    expect(quarterInPlanningYear(2026, 1, 9, 28)).toMatchObject({ start: '2026-09-28', end: '2026-12-27' })
    expect(quarterInPlanningYear(2026, 2, 9, 28)).toMatchObject({ start: '2026-12-28', end: '2027-03-27' })
    expect(periodMonthInPlanningYear(2026, 0, 9, 28)).toMatchObject({ start: '2026-09-28', end: '2026-10-27' })
    expect(periodMonthInPlanningYear(2026, 2, 9, 28)).toMatchObject({ start: '2026-11-28', end: '2026-12-27' })
    expect(monthInPlanningYear(2026, 0, 9)).toMatchObject({ start: '2026-09-01', end: '2026-09-30' })
  })

  it('places one spanning goal in each overlapping month', () => {
    const goal = { id: 'goal', startDate: '2023-11-01', deadline: '2024-01-31' }
    expect(goalOverlaps(goal, '2023-12-01', '2023-12-31')).toBe(true)
    expect(goalOverlaps(goal, '2024-01-01', '2024-01-31')).toBe(true)
    expect(goalOverlaps(goal, '2024-02-01', '2024-02-29')).toBe(false)
  })

  it('keeps task time and duration when moving dates', () => {
    const start = new Date('2026-09-20T09:15:00')
    const original = { id: 'task', scheduledStart: start.toISOString(), scheduledEnd: new Date(start.getTime() + 90 * 60_000).toISOString(), status: 'Done' }
    const moved = moveTaskToDate(original, '2026-09-27')
    expect(new Date(String(moved.scheduledStart)).getHours()).toBe(9)
    expect(new Date(String(moved.scheduledStart)).getMinutes()).toBe(15)
    expect(Date.parse(String(moved.scheduledEnd)) - Date.parse(String(moved.scheduledStart))).toBe(90 * 60_000)
    expect(moved.status).toBe('Done')
    expect(moveTaskToDate({ id: 'long', scheduledStart: '2026-09-20', scheduledEnd: '2026-09-23' }, '2026-10-01').scheduledEnd).toBe('2026-10-04')
    expect(() => moveTaskToDate(original, '2026-02-30')).toThrow('valid date')
  })
})
