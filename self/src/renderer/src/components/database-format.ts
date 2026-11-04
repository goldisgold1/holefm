import type { PropertyDefinition } from '@shared/contracts'

const GOOD = /^(done|complete|completed|achieved|won|active|on track|protected|yes|connected|healthy|kept)$/i
const WARN = /^(paused|at risk|blocked|waiting|doing|in progress|scheduled|review|pending|draft|planned)$/i
const BAD = /^(failed|missed|abandoned|off track|rebuild|lost|overdue|broken|cancelled|canceled)$/i

/** Badge tone class for a status-like value, e.g. " is-good". */
export function valueTone(value: string): string {
  if (GOOD.test(value)) return ' is-good'
  if (WARN.test(value)) return ' is-warn'
  if (BAD.test(value)) return ' is-danger'
  return ''
}

const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' })

export function formatDate(value: unknown): string {
  const date = new Date(String(value))
  return Number.isFinite(date.getTime()) ? dateFormat.format(date) : String(value)
}

export function formatDuration(value: unknown): string {
  const minutes = Number(value)
  if (!Number.isFinite(minutes)) return String(value)
  const hours = Math.floor(minutes / 60)
  const rest = Math.round(minutes % 60)
  return hours ? `${hours}h${rest ? ` ${rest}m` : ''}` : `${rest}m`
}

export function isEmptyValue(value: unknown): boolean {
  return value === undefined || value === null || value === '' || (Array.isArray(value) && value.length === 0)
}

const NUMERIC = new Set(['number', 'currency', 'progress', 'duration'])

export function isNumericProperty(property: PropertyDefinition): boolean {
  return NUMERIC.has(property.type)
}
