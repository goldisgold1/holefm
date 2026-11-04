import type { Aggregation, EntityRecord, ValueType } from './contracts.js'
import { dateValueKey, localDateKey } from './dates.js'
import { aggregateHudValues, canonicalTeamValues, canonicalValues, type HudObservationLike } from './hud.js'

export type OutcomeMetricWindow = 'current_month' | 'goal_period' | 'latest'
export type OutcomeMetricProgress = {
  metricId: string
  metricName: string
  unit: string
  valueType: ValueType
  window: OutcomeMetricWindow
  current: number | null
  target: number | null
  baseline: number | null
  completion: number | null
  readingDate?: string
}

export function formatOutcomeMetricPercent(completion: number | null): string {
  if (completion === null || !Number.isFinite(completion)) return 'No reading'
  if (completion > 0 && completion < 0.01) return '<0.01%'
  const decimals = completion > 0 && completion < 1 ? 2 : completion < 10 ? 1 : 0
  return `${Number(completion.toFixed(decimals))}%`
}

export function formatOutcomeMetricAmount(value: number, progress: Pick<OutcomeMetricProgress, 'unit' | 'valueType'>): string {
  const unit = progress.unit.trim()
  if (progress.valueType === 'currency' && /^[A-Z]{3}$/.test(unit)) {
    try { return new Intl.NumberFormat(undefined, { style: 'currency', currency: unit, minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(value) }
    catch { /* Fall back to a number with its unit. */ }
  }
  const number = value.toLocaleString(undefined, { maximumFractionDigits: 2 })
  return unit ? `${number} ${unit}` : number
}

export function outcomeMetricWindow(goal: EntityRecord, metric: EntityRecord): OutcomeMetricWindow {
  const configured = String(goal.goalMetricWindow ?? '')
  if (configured === 'current_month' || configured === 'goal_period' || configured === 'latest') return configured
  return ['sum', 'count_true'].includes(String(metric.aggregation ?? '')) ? 'current_month' : 'latest'
}

export function calculateOutcomeMetricProgress(
  goal: EntityRecord,
  metric: EntityRecord,
  observations: Array<HudObservationLike | EntityRecord>,
  today = localDateKey()
): OutcomeMetricProgress {
  const metricId = metric.id
  const aggregation = (metric.aggregation ?? 'sum') as Aggregation
  const valueType = (metric.valueType ?? 'number') as ValueType
  const accountingMetric = Boolean(metric.accountingBookId && metric.accountingSource)
  const readings = accountingMetric ? observations.filter((observation) => (observation as EntityRecord).source === 'accounting_daily') : observations
  const canonical = metric.companyScope === 'company' || readings.some((observation) =>
    String(observation.metricId ?? '') === metricId && Boolean((observation as EntityRecord).contributorDeviceId))
    ? canonicalTeamValues(metricId, readings, aggregation, valueType)
    : canonicalValues(metricId, readings)
  const goalStart = dateValueKey(goal.startDate)
  const goalEnd = dateValueKey(goal.endDate ?? goal.deadline)
  const inGoal = [...canonical.entries()].filter(([date]) => (!goalStart || date >= goalStart) && (!goalEnd || date <= goalEnd))
    .sort(([left], [right]) => left.localeCompare(right))
  const window = outcomeMetricWindow(goal, metric)
  const anchor = today < (goalStart ?? today) ? goalStart! : today > (goalEnd ?? today) ? goalEnd! : today
  const relevant = window === 'current_month' ? inGoal.filter(([date]) => date.slice(0, 7) === anchor.slice(0, 7)) : inGoal
  const readingDate = relevant.at(-1)?.[0]
  const current = relevant.length === 0 ? null : window === 'latest'
    ? relevant.at(-1)![1].value
    : aggregateHudValues(relevant.map(([, entry]) => entry.value), accountingMetric ? 'sum' : aggregation, valueType)
  const direction = goal.goalMetricDirection === 'lower_better' || goal.goalMetricDirection === 'higher_better'
    ? goal.goalMetricDirection : metric.direction
  const firstReading = inGoal[0]?.[1].value
  const configuredBaseline = goal.baseline === undefined || goal.baseline === null || goal.baseline === '' ? null : Number(goal.baseline)
  const baseline = configuredBaseline !== null && Number.isFinite(configuredBaseline) ? configuredBaseline
    : direction === 'lower_better' ? firstReading ?? null : 0
  const configuredTarget = goal.target === undefined || goal.target === null || goal.target === '' ? null : Number(goal.target)
  const target = configuredTarget !== null && Number.isFinite(configuredTarget) ? configuredTarget : null
  const rawCompletion = current === null || target === null || baseline === null ? null
    : target === baseline ? (direction === 'lower_better' ? current <= target : current >= target) ? 100 : 0
      : (current - baseline) / (target - baseline) * 100
  const completion = rawCompletion === null || !Number.isFinite(rawCompletion) ? null : Math.max(0, Math.min(100, rawCompletion))
  return { metricId, metricName: String(metric.title ?? metric.name ?? metric.id), unit: String(metric.unit ?? ''), valueType, window, current, target, baseline, completion, readingDate }
}
