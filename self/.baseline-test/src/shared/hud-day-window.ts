export const HUD_PREFERENCES_STORAGE_KEY = 'hud_preferences_v1'
export const DEFAULT_HUD_DAY_START_TIME = '06:00'
export const DEFAULT_HUD_DAY_END_TIME = '23:00'

const CLOCK_TIME_PATTERN = /^(?:[01]\d|2[0-3]):[0-5]\d$/

export function normalizeHudDayTime(value: unknown, fallback: string): string {
  return typeof value === 'string' && CLOCK_TIME_PATTERN.test(value) ? value : fallback
}

type ZonedDateParts = {
  year: number
  month: number
  day: number
  hour: number
  minute: number
  second: number
}

const zonedFormatterCache = new Map<string, Intl.DateTimeFormat>()

function zonedFormatter(timeZone: string): Intl.DateTimeFormat {
  const cached = zonedFormatterCache.get(timeZone)
  if (cached) return cached
  const formatter = new Intl.DateTimeFormat('en-US', {
    timeZone,
    calendar: 'iso8601',
    numberingSystem: 'latn',
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit'
  })
  zonedFormatterCache.set(timeZone, formatter)
  return formatter
}

function zonedParts(value: Date, timeZone: string): ZonedDateParts {
  const parts = Object.fromEntries(
    zonedFormatter(timeZone)
      .formatToParts(value)
      .filter((part) => part.type !== 'literal')
      .map((part) => [part.type, Number(part.value)])
  )
  return {
    year: parts.year ?? 1970,
    month: parts.month ?? 1,
    day: parts.day ?? 1,
    hour: parts.hour ?? 0,
    minute: parts.minute ?? 0,
    second: parts.second ?? 0
  }
}

function dateKey(parts: Pick<ZonedDateParts, 'year' | 'month' | 'day'>): string {
  return `${String(parts.year).padStart(4, '0')}-${String(parts.month).padStart(2, '0')}-${String(parts.day).padStart(2, '0')}`
}

function addDateKeyDays(value: string, days: number): string {
  const segments = value.split('-')
  const year = Number(segments[0])
  const month = Number(segments[1])
  const day = Number(segments[2])
  const shifted = new Date(Date.UTC(year, month - 1, day + days))
  return `${String(shifted.getUTCFullYear()).padStart(4, '0')}-${String(shifted.getUTCMonth() + 1).padStart(2, '0')}-${String(shifted.getUTCDate()).padStart(2, '0')}`
}

export function hudZonedDateTime(date: string, time: string, timeZone: string): Date {
  const dateSegments = date.split('-')
  const timeSegments = time.split(':')
  const year = Number(dateSegments[0])
  const month = Number(dateSegments[1])
  const day = Number(dateSegments[2])
  const hour = Number(timeSegments[0])
  const minute = Number(timeSegments[1])
  const desiredWallTime = Date.UTC(year, month - 1, day, hour, minute, 0)
  let timestamp = desiredWallTime

  // Resolve the zone offset at the requested wall time. Repeating handles DST
  // transitions where the offset at the initial UTC-shaped guess differs.
  for (let attempt = 0; attempt < 4; attempt += 1) {
    const actual = zonedParts(new Date(timestamp), timeZone)
    const actualWallTime = Date.UTC(actual.year, actual.month - 1, actual.day, actual.hour, actual.minute, actual.second)
    const adjustment = desiredWallTime - actualWallTime
    if (adjustment === 0) break
    timestamp += adjustment
  }
  return new Date(timestamp)
}

export type HudAgendaWindow = {
  start: Date
  end: Date
  rollover: Date
  date: string
}

/**
 * Returns the user's configured operational day in the selected timezone.
 * Equal or earlier end times describe an overnight window. Before that
 * overnight end, "today" is the operational day that began yesterday.
 */
export function hudAgendaWindow(
  now: Date,
  timeZone: string,
  startTime: string,
  endTime: string
): HudAgendaWindow {
  const normalizedStart = normalizeHudDayTime(startTime, DEFAULT_HUD_DAY_START_TIME)
  const normalizedEnd = normalizeHudDayTime(endTime, DEFAULT_HUD_DAY_END_TIME)
  const nowParts = zonedParts(now, timeZone)
  const nowDate = dateKey(nowParts)
  const nowClock = `${String(nowParts.hour).padStart(2, '0')}:${String(nowParts.minute).padStart(2, '0')}`
  const overnight = normalizedEnd <= normalizedStart
  const operationalDate = overnight && nowClock < normalizedEnd ? addDateKeyDays(nowDate, -1) : nowDate
  const endDate = overnight ? addDateKeyDays(operationalDate, 1) : operationalDate
  const rolloverDate = addDateKeyDays(operationalDate, 1)
  return {
    start: hudZonedDateTime(operationalDate, normalizedStart, timeZone),
    end: hudZonedDateTime(endDate, normalizedEnd, timeZone),
    rollover: overnight
      ? hudZonedDateTime(endDate, normalizedEnd, timeZone)
      : hudZonedDateTime(rolloverDate, '00:00', timeZone),
    date: operationalDate
  }
}
