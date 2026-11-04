export function localDateKey(date = new Date()): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export const EXECUTION_WEEK_ANCHOR_SETTING = 'execution_week_anchor_v1'

export function addDateKeyDays(date: string, days: number): string {
  const parsed = new Date(`${date}T00:00:00.000Z`)
  parsed.setUTCDate(parsed.getUTCDate() + days)
  return parsed.toISOString().slice(0, 10)
}

export function localDateTimeKey(date = new Date()): string {
  const hours = String(date.getHours()).padStart(2, '0')
  const minutes = String(date.getMinutes()).padStart(2, '0')
  return `${localDateKey(date)}T${hours}:${minutes}`
}

export function dateValueKey(value: unknown): string | undefined {
  if (!value) return undefined
  if (typeof value === 'string') {
    const direct = /^(\d{4}-\d{2}-\d{2})/.exec(value)?.[1]
    if (direct) return direct
  }
  const parsed = value instanceof Date ? value : new Date(String(value))
  return Number.isNaN(parsed.getTime()) ? undefined : localDateKey(parsed)
}

export function daysUntilDate(value: unknown, today: Date | string = new Date()): number | undefined {
  const deadline = dateValueKey(value)
  const current = typeof today === 'string' ? dateValueKey(today) : localDateKey(today)
  if (!deadline || !current) return undefined
  return Math.round((Date.parse(`${deadline}T00:00:00.000Z`) - Date.parse(`${current}T00:00:00.000Z`)) / 86_400_000)
}

export function daysLeftLabel(value: unknown, today: Date | string = new Date()): string | undefined {
  const days = daysUntilDate(value, today)
  if (days === undefined) return undefined
  if (days < 0) return `${Math.abs(days)} day${Math.abs(days) === 1 ? '' : 's'} overdue`
  if (days === 0) return 'Due today'
  return `${days} day${days === 1 ? '' : 's'} left`
}

export function executionWeekBounds(
  value: string,
  anchor?: string
): { startDate: string; endDate: string } {
  const date = dateValueKey(value) ?? localDateKey()
  const anchorDate = dateValueKey(anchor)
  if (!anchorDate) {
    const cursor = new Date(`${date}T00:00:00.000Z`)
    const daysAfterMonday = (cursor.getUTCDay() + 6) % 7
    const startDate = addDateKeyDays(date, -daysAfterMonday)
    return { startDate, endDate: addDateKeyDays(startDate, 6) }
  }
  const dayDifference = Math.floor(
    (Date.parse(`${date}T00:00:00.000Z`) - Date.parse(`${anchorDate}T00:00:00.000Z`)) / 86_400_000
  )
  const startDate = addDateKeyDays(anchorDate, Math.floor(dayDifference / 7) * 7)
  return { startDate, endDate: addDateKeyDays(startDate, 6) }
}

export function executionWeekState(
  value: string,
  anchor?: string
): { startDate: string; endDate: string; day: number; daysLeft: number } {
  const date = dateValueKey(value) ?? localDateKey()
  const bounds = executionWeekBounds(date, anchor)
  const elapsedDays = Math.floor(
    (Date.parse(`${date}T00:00:00.000Z`) - Date.parse(`${bounds.startDate}T00:00:00.000Z`)) / 86_400_000
  )
  const day = Math.max(1, Math.min(7, elapsedDays + 1))
  return { ...bounds, day, daysLeft: 7 - day }
}
