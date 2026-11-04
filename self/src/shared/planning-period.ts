import type { EntityRecord } from './contracts.js'
import { addDateKeyDays, dateValueKey, localDateKey } from './dates.js'

export const PLANNING_YEAR_START_MONTH_SETTING = 'planning_year_start_month_v1'
export const PLANNING_YEAR_START_DATE_SETTING = 'planning_year_start_date_v2'
export const CALENDAR_TASK_IMPORT_FROM_SETTING = 'calendar_task_import_from_v1'
export const DEFAULT_PLANNING_YEAR_START_MONTH = 11
export const DEFAULT_PLANNING_YEAR_START_DATE = '09-28'

export function planningYearStartDate(value: unknown): { month: number; day: number } {
  const match = /^(0[1-9]|1[0-2])-([0-2]\d|3[01])$/.exec(String(value ?? ''))
  if (match) {
    const month = Number(match[1])
    const day = Number(match[2])
    if (day >= 1 && day <= new Date(Date.UTC(2024, month, 0)).getUTCDate()) return { month, day }
  }
  return { month: 9, day: 28 }
}

export function validPlanningDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const parsed = new Date(`${value}T00:00:00.000Z`)
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value
}

export function planningYearStartMonth(value: unknown): number {
  const month = Number(value)
  return Number.isInteger(month) && month >= 1 && month <= 12 ? month : DEFAULT_PLANNING_YEAR_START_MONTH
}

export function planningYearForDate(date: string, startMonth: number, startDay = 1): number {
  const key = dateValueKey(date) ?? localDateKey()
  return Number(key.slice(0, 4)) - (key.slice(5, 10) < `${String(startMonth).padStart(2, '0')}-${String(startDay).padStart(2, '0')}` ? 1 : 0)
}

function anchoredMonthStart(year: number, index: number, startMonth: number, startDay: number): string {
  const month = new Date(Date.UTC(year, startMonth - 1 + index, 1))
  const lastDay = new Date(Date.UTC(month.getUTCFullYear(), month.getUTCMonth() + 1, 0)).getUTCDate()
  return new Date(Date.UTC(month.getUTCFullYear(), month.getUTCMonth(), Math.min(startDay, lastDay))).toISOString().slice(0, 10)
}

export function periodMonthInPlanningYear(year: number, index: number, startMonth: number, startDay: number): { year: number; month: number; start: string; end: string; label: string } {
  const start = anchoredMonthStart(year, index, startMonth, startDay)
  const end = addDateKeyDays(anchoredMonthStart(year, index + 1, startMonth, startDay), -1)
  const first = new Date(`${start}T12:00:00Z`)
  const last = new Date(`${end}T12:00:00Z`)
  const firstLabel = first.toLocaleString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
  const lastLabel = last.toLocaleString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
  return { year: first.getUTCFullYear(), month: first.getUTCMonth() + 1, start, end, label: `${firstLabel}–${lastLabel}` }
}

export function monthInPlanningYear(year: number, index: number, startMonth: number): { year: number; month: number; start: string; end: string; label: string } {
  const first = new Date(Date.UTC(year, startMonth - 1 + index, 1))
  const next = new Date(Date.UTC(year, startMonth + index, 1))
  const start = first.toISOString().slice(0, 10)
  return { year: first.getUTCFullYear(), month: first.getUTCMonth() + 1, start, end: addDateKeyDays(next.toISOString().slice(0, 10), -1), label: first.toLocaleString('en-US', { month: 'short', timeZone: 'UTC' }) }
}

export function quarterInPlanningYear(year: number, quarter: number, startMonth: number, startDay = 1): { start: string; end: string; label: string } {
  if (startDay !== 1) {
    const first = periodMonthInPlanningYear(year, (quarter - 1) * 3, startMonth, startDay)
    const last = periodMonthInPlanningYear(year, (quarter - 1) * 3 + 2, startMonth, startDay)
    const startLabel = new Date(`${first.start}T12:00:00Z`).toLocaleString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
    const endLabel = new Date(`${last.end}T12:00:00Z`).toLocaleString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
    return { start: first.start, end: last.end, label: `Q${quarter} · ${startLabel}–${endLabel}` }
  }
  const first = monthInPlanningYear(year, (quarter - 1) * 3, startMonth)
  const last = monthInPlanningYear(year, (quarter - 1) * 3 + 2, startMonth)
  return { start: first.start, end: last.end, label: `Q${quarter} · ${first.label}–${last.label}` }
}

export function planningYearLabel(year: number, startMonth: number, startDay = 1): string {
  if (startDay !== 1) {
    const first = periodMonthInPlanningYear(year, 0, startMonth, startDay)
    const last = periodMonthInPlanningYear(year, 11, startMonth, startDay)
    const label = (date: string) => new Date(`${date}T12:00:00Z`).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' })
    return `${label(first.start)} – ${label(last.end)}`
  }
  const first = monthInPlanningYear(year, 0, startMonth)
  const last = monthInPlanningYear(year, 11, startMonth)
  return `${first.label} ${first.year}–${last.label} ${last.year}`
}

export function goalRange(goal: EntityRecord): { start?: string; end?: string } {
  return {
    start: dateValueKey(goal.startDate),
    end: dateValueKey(goal.endDate ?? goal.deadline)
  }
}

export function goalOverlaps(goal: EntityRecord, start: string, end: string): boolean {
  const range = goalRange(goal)
  if (!range.start && !range.end) return false
  if (!range.start) return Boolean(range.end && range.end >= start && range.end <= end)
  return range.start <= end && (!range.end || range.end >= start)
}

export function moveTaskToDate(task: EntityRecord, day: string): EntityRecord {
  const target = dateValueKey(day)
  if (!target || target !== day || !validPlanningDate(day)) throw new Error('Choose a valid date.')
  const original = String(task.scheduledStart ?? '')
  if (!original.includes('T')) {
    const from = dateValueKey(original)
    const until = dateValueKey(task.scheduledEnd)
    const days = from && until ? Math.max(1, Math.round((Date.parse(`${until}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000)) : 1
    return { ...task, scheduledStart: target, scheduledEnd: addDateKeyDays(target, days), plannedWeekStart: undefined }
  }
  const start = new Date(original)
  const end = new Date(String(task.scheduledEnd ?? ''))
  if (Number.isNaN(start.getTime())) return { ...task, scheduledStart: target, scheduledEnd: addDateKeyDays(target, 1), plannedWeekStart: undefined }
  const shifted = new Date(`${target}T${String(start.getHours()).padStart(2, '0')}:${String(start.getMinutes()).padStart(2, '0')}:${String(start.getSeconds()).padStart(2, '0')}`)
  const duration = Number.isNaN(end.getTime()) ? 30 * 60_000 : Math.max(60_000, end.getTime() - start.getTime())
  return { ...task, scheduledStart: shifted.toISOString(), scheduledEnd: new Date(shifted.getTime() + duration).toISOString(), plannedWeekStart: undefined }
}
