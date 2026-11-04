import type {
  Aggregation,
  Direction,
  EntityRecord,
  GoogleCalendarHudState,
  HudCalendarChoice,
  HudCalendarEvent,
  HudGoalProgress,
  HudKpi,
  HudSnapshot,
  HudTask,
  MetricObservation,
  ValueType
} from './contracts.js'
import { addDateKeyDays, executionWeekBounds } from './dates.js'

export type {
  GoogleCalendarHudState,
  HudCalendarChoice,
  HudCalendarEvent,
  HudGoalProgress,
  HudKpi,
  HudMode,
  HudPreferences,
  HudSnapshot,
  HudTask
} from './contracts.js'

export const DEFAULT_HUD_TIME_ZONE = 'Asia/Bangkok'

export type HudTimerMode = 'focus' | 'production'
export type HudKpiCadence = 'daily' | 'weekly'
export type HudPriority = 'Low' | 'Medium' | 'High'
export type HudTaskScope = 'today' | 'inbox' | 'thisWeek'
export type HudKpiValueType = Exclude<ValueType, 'text'>

export type HudScopedTasks = Record<HudTaskScope, HudTask[]>
export type HudScores = HudSnapshot['scores']

export type HudKpiGoalGroup = {
  id: string
  title: string
  companyScope?: 'company'
  periodCompletion: number
  unassigned: boolean
  kpis: HudKpi[]
}

export type HudMetricLike = {
  id: string
  companyScope?: 'company'
  name?: string
  title?: string
  unit?: string
  valueType?: ValueType
  direction?: Direction
  aggregation?: Aggregation
  inputFrequency?: 'daily' | 'weekly' | 'monthly' | 'on_demand'
  target?: number
  targetMin?: number
  targetMax?: number
  step?: number
  active?: boolean
  status?: unknown
}

export type HudFloorLike = {
  id?: string
  name?: string
  title?: string
  metricId?: string
  cadence?: 'daily' | 'weekly' | 'monthly'
  desiredFloor?: number
  desiredMax?: number
  complianceOperator?: '>=' | '<=' | 'between' | '=='
  activeStage?: number
  stages?: Array<{ floor: number; roof: number }>
  active?: boolean
  status?: unknown
}

/**
 * Groups Output KPIs under the active Input Goal whose metric evidence drives it.
 * A KPI is shown once, under the highest-priority matching goal. Unlinked KPIs are
 * retained in a final neutral group so presentation changes never hide data.
 */
export function groupHudKpisByInputGoal(kpis: HudKpi[], goals: HudGoalProgress[]): HudKpiGoalGroup[] {
  const identity = (kpi: HudKpi): string => kpi.sourceId ?? kpi.metricId
  const remaining = new Map(kpis.map((kpi) => [identity(kpi), kpi]))
  const groups: HudKpiGoalGroup[] = []
  const periodCompletion = (items: HudKpi[]): number => {
    if (!items.length) return 0
    const average = items.reduce((total, item) => total + Math.max(0, Math.min(100, Number(item.completion) || 0)), 0) / items.length
    return Math.round(average * 10) / 10
  }

  for (const goal of goals) {
    const metricIds = new Set(goal.drivers
      .filter((driver) => driver.kind === 'metric')
      .map((driver) => driver.id))
    const matches = kpis.filter((kpi) => remaining.has(identity(kpi)) && metricIds.has(kpi.metricId))
    if (!matches.length) continue
    matches.forEach((kpi) => remaining.delete(identity(kpi)))
    groups.push({
      id: goal.id,
      title: goal.title,
      companyScope: goal.companyScope,
      periodCompletion: periodCompletion(matches),
      unassigned: false,
      kpis: matches
    })
  }

  if (remaining.size) {
    groups.push({
      id: '__other_kpis__',
      title: 'Other KPIs',
      periodCompletion: periodCompletion([...remaining.values()]),
      unassigned: true,
      kpis: [...remaining.values()]
    })
  }

  return groups
}

export type HudObservationLike = Pick<
  MetricObservation,
  'metricId' | 'date' | 'numericValue' | 'booleanValue' | 'createdAt' | 'updatedAt'
>

export type HudKpiBuildInput = {
  metric: HudMetricLike
  floor?: HudFloorLike
  observations: HudObservationLike[]
  now?: Date | string | number
  timeZone?: string
  liveTodayValue?: number | boolean | null
  cadence?: HudKpiCadence
  editable?: boolean
  weekAnchorStart?: string
}

export type HudKpiEditMode = 'set' | 'increment' | 'toggle'

export type HudKpiEditRequest = {
  metricId: string
  valueType: HudKpiValueType
  date: string
  mode: HudKpiEditMode
  currentTodayValue: number | boolean | null
  value?: number | boolean
  delta?: number
  minimum?: number
  maximum?: number
}

export type HudKpiEdit = {
  metricId: string
  date: string
  numericValue: number | null
  booleanValue: boolean | null
  textValue: null
  source: 'hud'
}

export type HudInputGoalContext = {
  observations: Array<HudObservationLike | EntityRecord>
  floors: Array<{ floorId?: string; id?: string; name?: string; title?: string; currentFloor?: number | null; desiredFloor?: number }>
  metrics?: EntityRecord[]
  projects: EntityRecord[]
  tasks: EntityRecord[]
  habits?: EntityRecord[]
  habitLogs: EntityRecord[]
  workflowSteps: EntityRecord[]
  timeZone?: string
}

export type HudGoalBuildContext = HudInputGoalContext & {
  activeStatuses?: string[]
  now?: Date | string | number
}

export type HudWeightedInputProgress = {
  completion: number | null
  inputs: Array<{ id: string; title: string; completion: number; weight: number }>
}

export type HudTaskBuildOptions = {
  now?: Date | string | number
  timeZone?: string
  projects?: EntityRecord[]
  activeFocusTaskId?: string
}

export type GoogleCalendarEventLike = {
  id?: string
  status?: string
  summary?: string
  eventType?: string
  transparency?: string
  start?: { dateTime?: string; date?: string; timeZone?: string }
  end?: { dateTime?: string; date?: string; timeZone?: string }
}

export type GoogleCalendarNormalizationOptions = {
  calendarId?: string
  calendarTitle?: string
}

export type HudCalendarSelectionOptions = {
  now?: Date | string | number
  timeZone?: string
  status?: GoogleCalendarHudState['status']
  lastSyncedAt?: string
  staleAfterMs?: number
  message?: string
  calendars?: HudCalendarChoice[]
}

const formatterCache = new Map<string, Intl.DateTimeFormat>()

function formatter(timeZone: string): Intl.DateTimeFormat {
  const existing = formatterCache.get(timeZone)
  if (existing) return existing
  const created = new Intl.DateTimeFormat('en-US', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  })
  formatterCache.set(timeZone, created)
  return created
}

function instant(value: Date | string | number | undefined): Date {
  const parsed = value instanceof Date ? new Date(value.getTime()) : new Date(value ?? Date.now())
  if (Number.isNaN(parsed.getTime())) throw new RangeError(`Invalid date: ${String(value)}`)
  return parsed
}

function dateOnly(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined
  const match = /^(\d{4}-\d{2}-\d{2})/.exec(value)
  return match?.[1]
}

export function hudDateKey(
  value: Date | string | number = new Date(),
  timeZone = DEFAULT_HUD_TIME_ZONE
): string {
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) return value
  const parts = formatter(timeZone).formatToParts(instant(value))
  const part = (type: Intl.DateTimeFormatPartTypes): string => parts.find((item) => item.type === type)?.value ?? ''
  return `${part('year')}-${part('month')}-${part('day')}`
}

export function hudWeekBounds(
  value: Date | string | number = new Date(),
  timeZone = DEFAULT_HUD_TIME_ZONE,
  weekAnchorStart?: string
): { startDate: string; endDate: string } {
  const date = hudDateKey(value, timeZone)
  return executionWeekBounds(date, weekAnchorStart)
}

export function resolveHudKpiCadence(
  metric: Pick<HudMetricLike, 'inputFrequency'>,
  floor?: Pick<HudFloorLike, 'cadence'>
): HudKpiCadence | null {
  if (floor?.cadence === 'daily' || floor?.cadence === 'weekly') return floor.cadence
  if (floor?.cadence === 'monthly') return null
  if (metric.inputFrequency === 'weekly') return 'weekly'
  if (metric.inputFrequency === 'monthly') return null
  return 'daily'
}

function observationNumber(observation: HudObservationLike | EntityRecord | undefined): number | null {
  if (!observation) return null
  if (typeof observation.numericValue === 'number' && Number.isFinite(observation.numericValue)) return observation.numericValue
  if (typeof observation.booleanValue === 'boolean') return observation.booleanValue ? 1 : 0
  return null
}

export function canonicalValues(
  metricId: string,
  observations: Array<HudObservationLike | EntityRecord>
): Map<string, { value: number; booleanValue: boolean | null; updatedAt: string }> {
  const values = new Map<string, { value: number; booleanValue: boolean | null; updatedAt: string }>()
  for (const observation of observations) {
    if (String(observation.metricId ?? '') !== metricId) continue
    const date = String(observation.date ?? '')
    const value = observationNumber(observation)
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || value === null) continue
    const updatedAt = String(observation.updatedAt ?? observation.createdAt ?? '')
    const existing = values.get(date)
    if (!existing || updatedAt >= existing.updatedAt) {
      values.set(date, {
        value,
        booleanValue: typeof observation.booleanValue === 'boolean' ? observation.booleanValue : null,
        updatedAt
      })
    }
  }
  return values
}

export function canonicalTeamValues(
  metricId: string,
  observations: Array<HudObservationLike | EntityRecord>,
  aggregation: Aggregation = 'sum',
  valueType: ValueType = 'number'
): Map<string, { value: number; booleanValue: boolean | null; updatedAt: string }> {
  const byContributor = new Map<string, { date: string; value: number; updatedAt: string }>()
  for (const observation of observations) {
    if (String(observation.metricId ?? '') !== metricId) continue
    const date = String(observation.date ?? '')
    const value = observationNumber(observation)
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || value === null) continue
    const contributor = String((observation as EntityRecord).contributorDeviceId ?? 'legacy')
    const key = `${date}:${contributor}`
    const updatedAt = String(observation.updatedAt ?? observation.createdAt ?? '')
    if (!byContributor.has(key) || updatedAt >= byContributor.get(key)!.updatedAt) byContributor.set(key, { date, value, updatedAt })
  }
  const byDate = new Map<string, Array<{ value: number; updatedAt: string }>>()
  for (const item of byContributor.values()) byDate.set(item.date, [...(byDate.get(item.date) ?? []), item])
  const result = new Map<string, { value: number; booleanValue: boolean | null; updatedAt: string }>()
  for (const [date, items] of byDate) {
    const values = items.map((item) => item.value)
    const total = values.reduce((sum, value) => sum + value, 0)
    const value = aggregation === 'average' ? total / values.length
      : aggregation === 'min' ? Math.min(...values)
      : aggregation === 'max' ? Math.max(...values)
      : aggregation === 'last' ? items.sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))[0]!.value
      : aggregation === 'percent_true' ? values.filter((item) => item >= 1).length / values.length * 100
      : valueType === 'boolean' || aggregation === 'count_true' ? values.filter((item) => item >= 1).length : total
    result.set(date, { value, booleanValue: valueType === 'boolean' ? value >= 1 : null,
      updatedAt: items.reduce((latest, item) => item.updatedAt > latest ? item.updatedAt : latest, '') })
  }
  return result
}

export function aggregateHudValues(values: number[], aggregation: Aggregation, valueType: ValueType): number {
  if (!values.length) return 0
  if (valueType === 'boolean' || aggregation === 'count_true') return values.filter((value) => value >= 1).length
  if (aggregation === 'percent_true') return values.filter((value) => value >= 1).length / values.length * 100
  if (aggregation === 'average') return values.reduce((sum, value) => sum + value, 0) / values.length
  if (aggregation === 'min') return Math.min(...values)
  if (aggregation === 'max') return Math.max(...values)
  if (aggregation === 'last') return values.at(-1) ?? 0
  return values.reduce((sum, value) => sum + value, 0)
}

function clampPercent(value: number): number {
  if (!Number.isFinite(value)) return 0
  return Math.max(0, Math.min(100, value))
}

export function calculateHudKpiCompletion(input: {
  current: number
  target: number
  direction?: Direction
  targetMin?: number
  targetMax?: number
  complianceOperator?: HudFloorLike['complianceOperator']
}): number {
  const { current, target } = input
  const lowerBetter = input.complianceOperator === '<=' || input.direction === 'lower_better'
  const targetRange = input.complianceOperator === 'between' || input.direction === 'target_range'
  if (targetRange) {
    const minimum = Number(input.targetMin ?? target)
    const maximum = Number(input.targetMax ?? minimum)
    if (current >= minimum && current <= maximum) return 100
    if (current < minimum) return clampPercent(minimum === 0 ? (current >= 0 ? 100 : 0) : current / minimum * 100)
    return clampPercent(maximum === 0 ? (current <= 0 ? 100 : 0) : maximum / current * 100)
  }
  if (lowerBetter) {
    if (current <= target) return 100
    return clampPercent(target === 0 ? 0 : target / current * 100)
  }
  if (target === 0) return current > 0 ? 100 : 0
  return clampPercent(current / target * 100)
}

function defaultKpiStep(metric: HudMetricLike): number {
  if (typeof metric.step === 'number' && Number.isFinite(metric.step) && metric.step > 0) return metric.step
  if (metric.valueType === 'duration_minutes') return 5
  return 1
}

function kpiTarget(metric: HudMetricLike, floor?: HudFloorLike): number {
  const stage = floor?.stages?.[Math.max(0, Math.min(floor.stages.length - 1, Number(floor.activeStage ?? 0)))]
  const target = stage?.roof ?? floor?.desiredFloor ?? metric.target ?? metric.targetMax ?? metric.targetMin ?? 1
  return Number.isFinite(Number(target)) ? Number(target) : 1
}

export function buildHudKpi(input: HudKpiBuildInput): HudKpi | null {
  const { metric, floor } = input
  const valueType = metric.valueType ?? 'number'
  if (valueType === 'text' || metric.active === false || String(metric.status ?? '') === 'Paused') return null
  const cadence = input.cadence ?? resolveHudKpiCadence(metric, floor)
  if (!cadence) return null
  const timeZone = input.timeZone ?? DEFAULT_HUD_TIME_ZONE
  const today = hudDateKey(input.now ?? new Date(), timeZone)
  const values = (metric as EntityRecord).companyScope === 'company'
    ? canonicalTeamValues(metric.id, input.observations, metric.aggregation, metric.valueType)
    : canonicalValues(metric.id, input.observations)
  const liveValue = input.liveTodayValue
  if (liveValue !== undefined && liveValue !== null) {
    values.set(today, {
      value: typeof liveValue === 'boolean' ? Number(liveValue) : liveValue,
      booleanValue: typeof liveValue === 'boolean' ? liveValue : null,
      updatedAt: 'live'
    })
  }
  const todayEntry = values.get(today)
  const todayValue = valueType === 'boolean'
    ? todayEntry ? (todayEntry.booleanValue ?? todayEntry.value >= 1) : null
    : todayEntry?.value ?? null
  const periodValues = cadence === 'daily'
    ? (todayEntry ? [todayEntry.value] : [])
    : (() => {
        const week = hudWeekBounds(input.now ?? new Date(), timeZone, input.weekAnchorStart)
        return [...values.entries()]
          .filter(([date]) => date >= week.startDate && date <= week.endDate)
          .sort(([left], [right]) => left.localeCompare(right))
          .map(([, entry]) => entry.value)
      })()
  const aggregation = metric.aggregation ?? (valueType === 'boolean' ? 'count_true' : 'sum')
  const periodValue = aggregateHudValues(periodValues, aggregation, valueType)
  const target = kpiTarget(metric, floor)
  return {
    metricId: metric.id,
    ...((metric as EntityRecord).companyScope === 'company' ? { companyScope: 'company' as const } : {}),
    name: String(floor?.name ?? floor?.title ?? metric.name ?? metric.title ?? metric.id),
    unit: String(metric.unit ?? ''),
    valueType,
    cadence,
    aggregation,
    todayValue,
    periodValue,
    target,
    completion: Math.round(calculateHudKpiCompletion({
      current: periodValue,
      target,
      direction: metric.direction,
      targetMin: floor?.desiredFloor ?? metric.targetMin,
      targetMax: floor?.desiredMax ?? metric.targetMax,
      complianceOperator: floor?.complianceOperator
    })),
    step: defaultKpiStep(metric),
    editable: input.editable ?? true
  }
}

export function buildHudScores(kpis: HudKpi[]): HudScores {
  const average = (cadence: HudKpiCadence): number | null => {
    const matching = kpis.filter((kpi) => kpi.cadence === cadence)
    return matching.length
      ? Math.round(matching.reduce((sum, kpi) => sum + clampPercent(kpi.completion), 0) / matching.length)
      : null
  }
  return { today: average('daily'), week: average('weekly') }
}

export function resolveHudKpiEdit(request: HudKpiEditRequest): HudKpiEdit {
  if (request.valueType === 'boolean') {
    if (request.mode === 'increment') throw new TypeError('Boolean KPIs cannot be incremented.')
    const booleanValue = request.mode === 'toggle'
      ? request.currentTodayValue !== true
      : typeof request.value === 'boolean'
        ? request.value
        : Boolean(request.value)
    return {
      metricId: request.metricId,
      date: request.date,
      numericValue: null,
      booleanValue,
      textValue: null,
      source: 'hud'
    }
  }
  if (request.mode === 'toggle') throw new TypeError('Numeric KPIs cannot be toggled.')
  const current = typeof request.currentTodayValue === 'number' && Number.isFinite(request.currentTodayValue)
    ? request.currentTodayValue
    : 0
  const raw = request.mode === 'increment'
    ? current + (request.delta ?? 1)
    : request.value
  if (typeof raw !== 'number' || !Number.isFinite(raw)) throw new TypeError('HUD KPI values must be finite numbers.')
  const minimum = request.minimum ?? Number.NEGATIVE_INFINITY
  const maximum = request.maximum ?? Number.POSITIVE_INFINITY
  const numericValue = Math.max(minimum, Math.min(maximum, raw))
  return {
    metricId: request.metricId,
    date: request.date,
    numericValue,
    booleanValue: null,
    textValue: null,
    source: 'hud'
  }
}

function relationIds(record: EntityRecord, property: string): string[] {
  const value = record[property]
  if (Array.isArray(value)) return value.map(String)
  return value === undefined || value === null || value === '' ? [] : [String(value)]
}

function recordDateKey(value: unknown, timeZone: string): string | undefined {
  const direct = dateOnly(value)
  if (!direct || typeof value !== 'string') return undefined
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return direct
  try {
    return hudDateKey(value, timeZone)
  } catch {
    return direct
  }
}

export function hudDaysUntil(
  value: unknown,
  now: Date | string | number = new Date(),
  timeZone = DEFAULT_HUD_TIME_ZONE
): number | undefined {
  const deadline = recordDateKey(value, timeZone)
  if (!deadline) return undefined
  const today = hudDateKey(now, timeZone)
  return Math.round((Date.parse(`${deadline}T00:00:00.000Z`) - Date.parse(`${today}T00:00:00.000Z`)) / 86_400_000)
}

function inputWindow(input: EntityRecord, timeZone: string): { start?: string; end?: string } {
  return {
    start: recordDateKey(input.startDate ?? input.createdAt, timeZone),
    end: recordDateKey(input.endDate ?? input.deadline, timeZone)
  }
}

function evidenceDate(record: EntityRecord | HudObservationLike): unknown {
  const evidence = record as Record<string, unknown>
  return evidence.date ?? evidence.observedAt ?? evidence.completedAt ?? evidence.createdAt ?? evidence.updatedAt
}

function withinInputWindow(value: unknown, input: EntityRecord, timeZone: string): boolean {
  const date = recordDateKey(value, timeZone)
  const window = inputWindow(input, timeZone)
  if (!date) return !window.start && !window.end
  return (!window.start || date >= window.start) && (!window.end || date <= window.end)
}

function metricWindowTotal(metricId: string, input: EntityRecord, context: HudInputGoalContext): number {
  const filtered = context.observations.filter((observation) =>
    String(observation.metricId ?? '') === metricId &&
    withinInputWindow(evidenceDate(observation), input, context.timeZone ?? DEFAULT_HUD_TIME_ZONE)
  )
  const metric = context.metrics?.find((item) => item.id === metricId) as EntityRecord | undefined
  const values = metric?.companyScope === 'company' || filtered.some((observation) => Boolean((observation as EntityRecord).contributorDeviceId))
    ? canonicalTeamValues(metricId, filtered, (metric?.aggregation ?? 'sum') as Aggregation, (metric?.valueType ?? 'number') as ValueType)
    : canonicalValues(metricId, filtered)
  return [...values.values()].reduce((sum, entry) => sum + entry.value, 0)
}

export function calculateProjectProgress(project: EntityRecord, context: HudInputGoalContext): {
  completion: number
  taskCompletion: number | null
  kpiCompletion: number | null
  tasksDone: number
  tasksTotal: number
  kpis: Array<{ id: string; current: number; target: number; completion: number }>
} {
  const tasks = context.tasks.filter((task) => relationIds(task, 'projectId').includes(project.id)
    && !['cancelled', 'archived'].includes(String(task.status ?? '').toLowerCase()))
  const tasksDone = tasks.filter((task) => ['Done', 'Completed'].includes(String(task.status))).length
  const taskCompletion = tasks.length ? tasksDone / tasks.length * 100 : null
  const configured = project.sourceTargets && typeof project.sourceTargets === 'object'
    ? project.sourceTargets as Record<string, unknown> : {}
  const kpis = relationIds(project, 'metricIds').map((id) => {
    const metric = context.metrics?.find((candidate) => candidate.id === id)
    const target = Math.max(0.0001, Number(configured[`metric:${id}`] ?? metric?.target ?? metric?.targetMax ?? metric?.targetMin ?? 1))
    const current = metricWindowTotal(id, project, context)
    return { id, current, target, completion: clampPercent(current / target * 100) }
  })
  const kpiCompletion = kpis.length ? kpis.reduce((sum, item) => sum + item.completion, 0) / kpis.length : null
  const completion = taskCompletion === null ? kpiCompletion ?? 0
    : kpiCompletion === null ? taskCompletion : (taskCompletion + kpiCompletion) / 2
  return { completion, taskCompletion, kpiCompletion, tasksDone, tasksTotal: tasks.length, kpis }
}

function sourceTarget(kind: string, id: string, input: EntityRecord, context: HudInputGoalContext): number {
  const configured = input.sourceTargets && typeof input.sourceTargets === 'object'
    ? (input.sourceTargets as Record<string, unknown>)[`${kind}:${id}`]
    : undefined
  if (Number.isFinite(Number(configured)) && Number(configured) > 0) return Number(configured)
  if (kind === 'project') return 100
  if (kind === 'metric') {
    const metric = context.metrics?.find((candidate) => candidate.id === id)
    return Math.max(0.0001, Number(metric?.target ?? metric?.targetMax ?? metric?.targetMin ?? 1))
  }
  if (kind === 'floor') {
    const floor = context.floors.find((candidate) => String(candidate.floorId ?? candidate.id) === id)
    return Math.max(0.0001, Number(floor?.desiredFloor ?? 1))
  }
  if (kind === 'habit') {
    const habit = context.habits?.find((candidate) => candidate.id === id)
    return Math.max(0.0001, Number(habit?.target ?? habit?.minimum ?? 1))
  }
  return 1
}

function sourceCurrent(kind: string, id: string, input: EntityRecord, context: HudInputGoalContext): number {
  const timeZone = context.timeZone ?? DEFAULT_HUD_TIME_ZONE
  if (kind === 'metric') return metricWindowTotal(id, input, context)
  if (kind === 'floor') return Number(context.floors.find((floor) => String(floor.floorId ?? floor.id) === id)?.currentFloor ?? 0)
  if (kind === 'project') {
    const project = context.projects.find((candidate) => candidate.id === id)
    return project ? calculateProjectProgress(project, context).completion : 0
  }
  if (kind === 'task') {
    const task = context.tasks.find((candidate) => candidate.id === id)
    if (!task || !withinInputWindow(task.completedAt ?? task.scheduledStart ?? task.deadline, input, timeZone)) return 0
    return ['Done', 'Completed'].includes(String(task.status)) ? 1 : 0
  }
  if (kind === 'habit') {
    return context.habitLogs.filter((log) =>
      String(log.habitId ?? '') === id &&
      log.skipped !== true &&
      withinInputWindow(evidenceDate(log), input, timeZone)
    ).length
  }
  const step = context.workflowSteps.find((candidate) => candidate.id === id || candidate.templateStepId === id)
  return step && ['Done', 'Completed'].includes(String(step.status)) ? 1 : 0
}

type HudInputEvidenceSource = {
  kind: 'metric' | 'floor' | 'project' | 'task' | 'habit' | 'workflow'
  id: string
}

function inputEvidenceSources(input: EntityRecord, context: HudInputGoalContext): HudInputEvidenceSource[] {
  const projectIds = relationIds(input, 'projectIds')
  const nestedMetricIds = new Set(context.projects.filter((project) => projectIds.includes(project.id))
    .flatMap((project) => relationIds(project, 'metricIds')))
  const nestedTaskIds = new Set(context.tasks.filter((task) => projectIds.includes(String(task.projectId ?? ''))).map((task) => task.id))
  return [
    ...relationIds(input, 'metricIds').filter((id) => !nestedMetricIds.has(id)).map((id) => ({ kind: 'metric' as const, id })),
    ...relationIds(input, 'floorIds').map((id) => ({ kind: 'floor' as const, id })),
    ...projectIds.map((id) => ({ kind: 'project' as const, id })),
    ...relationIds(input, 'taskIds').filter((id) => !nestedTaskIds.has(id)).map((id) => ({ kind: 'task' as const, id })),
    ...relationIds(input, 'habitIds').map((id) => ({ kind: 'habit' as const, id })),
    ...relationIds(input, 'workflowStepIds').map((id) => ({ kind: 'workflow' as const, id }))
  ]
}

export function calculateHudInputGoalCompletion(input: EntityRecord, context: HudInputGoalContext): number {
  const sources = inputEvidenceSources(input, context)
  if (!sources.length) return 0
  const progress = sources.map(({ kind, id }) => {
    const current = sourceCurrent(kind, id, input, context)
    const target = sourceTarget(kind, id, input, context)
    return { current, target, completion: clampPercent(current / target * 100) }
  })
  if (input.progressMode === 'lowest_completion') return Math.min(...progress.map((source) => source.completion))
  if (input.progressMode === 'sum_completion' && !sources.some((source) => source.kind === 'project')) {
    const current = progress.reduce((sum, source) => sum + source.current, 0)
    const target = progress.reduce((sum, source) => sum + source.target, 0)
    return clampPercent(current / Math.max(0.0001, target) * 100)
  }
  return progress.reduce((sum, source) => sum + source.completion, 0) / progress.length
}

export function inputGoalMetricProgress(input: EntityRecord, context: HudInputGoalContext): Array<{ id: string; title: string; unit: string; current: number; target: number; completion: number }> {
  return relationIds(input, 'metricIds').map((id) => {
    const metric = context.metrics?.find((item) => item.id === id)
    const current = sourceCurrent('metric', id, input, context)
    const target = sourceTarget('metric', id, input, context)
    return { id, title: String(metric?.title ?? metric?.name ?? id), unit: String(metric?.unit ?? ''), current, target, completion: clampPercent(current / target * 100) }
  })
}

const inactiveStatuses = new Set(['done', 'completed', 'cancelled', 'archived', 'paused'])

function isActiveRecord(record: EntityRecord): boolean {
  return !inactiveStatuses.has(String(record.status ?? '').trim().toLowerCase())
}

export function weightedActiveInputGoalProgress(
  goalId: string,
  inputGoals: EntityRecord[],
  context: HudInputGoalContext,
  explicitlyLinkedInputGoalIds: string[] = []
): HudWeightedInputProgress {
  const linkedIds = new Set(explicitlyLinkedInputGoalIds)
  const related = inputGoals.filter((input) => (relationIds(input, 'goalId').includes(goalId) || linkedIds.has(input.id)) && isActiveRecord(input))
  const inputs = related.map((input) => ({
    id: input.id,
    title: String(input.title ?? input.id),
    completion: calculateHudInputGoalCompletion(input, context),
    weight: Math.max(0, Number(input.weight ?? 1))
  }))
  if (!inputs.length) return { completion: null, inputs }
  const totalWeight = inputs.reduce((sum, input) => sum + input.weight, 0)
  const completion = totalWeight > 0
    ? inputs.reduce((sum, input) => sum + input.completion * input.weight, 0) / totalWeight
    : inputs.reduce((sum, input) => sum + input.completion, 0) / inputs.length
  return { completion: clampPercent(completion), inputs }
}

export function calculateConfiguredOutcomeProgress(baseline: number, target: number, current: number): number {
  if (![baseline, target, current].every(Number.isFinite)) return 0
  if (target === baseline) return current === target ? 100 : 0
  return clampPercent((current - baseline) / (target - baseline) * 100)
}

function normalizePriority(value: unknown): HudPriority {
  const normalized = String(value ?? '').trim().toLowerCase()
  if (['high', 'primary', 'urgent', 'p0', 'p1'].includes(normalized)) return 'High'
  if (['low', 'backlog', 'p3', 'p4'].includes(normalized)) return 'Low'
  return 'Medium'
}

function evidenceRecord(source: HudInputEvidenceSource, context: HudInputGoalContext): EntityRecord | undefined {
  if (source.kind === 'metric') return context.metrics?.find((record) => record.id === source.id)
  if (source.kind === 'project') return context.projects.find((record) => record.id === source.id)
  if (source.kind === 'task') return context.tasks.find((record) => record.id === source.id)
  if (source.kind === 'habit') return context.habits?.find((record) => record.id === source.id)
  if (source.kind === 'workflow') return context.workflowSteps.find((record) => record.id === source.id || record.templateStepId === source.id)
  const floor = context.floors.find((record) => String(record.floorId ?? record.id) === source.id)
  return floor ? { ...floor, id: String(floor.id ?? floor.floorId ?? source.id) } : undefined
}

function evidenceLabel(source: HudInputEvidenceSource, context: HudInputGoalContext): string {
  const record = evidenceRecord(source, context)
  const fallback: Record<HudInputEvidenceSource['kind'], string> = {
    metric: 'Metric',
    floor: 'Floor',
    project: 'Project',
    task: 'Task',
    habit: 'Habit',
    workflow: 'Workflow'
  }
  return String(record?.title ?? record?.name ?? fallback[source.kind])
}

function evidenceUnit(source: HudInputEvidenceSource, context: HudInputGoalContext): string {
  if (source.kind === 'metric') return String(evidenceRecord(source, context)?.unit ?? '')
  if (source.kind === 'project') return '%'
  if (source.kind === 'habit') return 'reps'
  if (source.kind === 'task' || source.kind === 'workflow') return 'done'
  return ''
}

function evidenceNumber(value: number): string {
  const rounded = Math.round(value * 10) / 10
  return Number.isInteger(rounded) ? rounded.toLocaleString('en-US') : rounded.toFixed(1)
}

function inputEvidenceDrivers(input: EntityRecord, context: HudInputGoalContext): HudGoalProgress['drivers'] {
  return inputEvidenceSources(input, context).map((source) => {
    const current = sourceCurrent(source.kind, source.id, input, context)
    const target = sourceTarget(source.kind, source.id, input, context)
    return {
      kind: source.kind,
      id: source.id,
      name: evidenceLabel(source, context),
      current,
      target,
      unit: evidenceUnit(source, context),
      completion: clampPercent(current / Math.max(0.0001, target) * 100)
    }
  })
}

function inputEvidenceSummary(input: EntityRecord, context: HudInputGoalContext): string {
  const evidence = inputEvidenceDrivers(input, context).map((driver) => {
    return `${driver.name} ${evidenceNumber(driver.current)}/${evidenceNumber(driver.target)}${driver.unit ? ` ${driver.unit}` : ''}`
  })
  if (!evidence.length) return 'No evidence sources connected'
  return `${evidence.slice(0, 2).join(' · ')}${evidence.length > 2 ? ` · +${evidence.length - 2} more` : ''}`
}

/** Builds HUD cards from active Input Goals only; outcome goals are never a fallback. */
export function buildHudGoalProgress(inputGoals: EntityRecord[], context: HudGoalBuildContext): HudGoalProgress[] {
  const activeStatuses = new Set((context.activeStatuses ?? ['Active', 'Doing', 'Scheduled']).map((status) => status.toLowerCase()))
  const weightById = new Map(inputGoals.map((input) => [input.id, Math.max(0, Number(input.weight ?? 1))]))
  return inputGoals
    .filter((input) => activeStatuses.has(String(input.status ?? 'Active').toLowerCase()))
    .map((input) => {
      const completion = calculateHudInputGoalCompletion(input, context)
      const deadline = typeof (input.endDate ?? input.deadline) === 'string' ? String(input.endDate ?? input.deadline) : undefined
      const drivers = inputEvidenceDrivers(input, context)
      return {
        id: input.id,
        title: String(input.title ?? input.id),
        ...(input.companyScope === 'company' ? { companyScope: 'company' as const } : {}),
        priority: normalizePriority(input.priority),
        deadline,
        daysLeft: hudDaysUntil(deadline, context.now, context.timeZone),
        inputCompletion: Math.round(completion),
        outcomeCompletion: null,
        inputSummary: inputEvidenceSummary(input, context),
        drivers,
        todayProgressDelta: 0,
        progressStreak: 0,
        inactiveDays: 0,
        momentumState: 'neutral' as const,
        momentumWarning: false,
        momentumMessage: 'Building today’s momentum baseline.'
      }
    })
    .sort((left, right) => {
      const rank: Record<HudPriority, number> = { High: 0, Medium: 1, Low: 2 }
      return rank[normalizePriority(left.priority)] - rank[normalizePriority(right.priority)]
        || Number(weightById.get(right.id) ?? 1) - Number(weightById.get(left.id) ?? 1)
        || String(left.deadline ?? '9999').localeCompare(String(right.deadline ?? '9999'))
        || left.title.localeCompare(right.title)
    })
}

function scheduledDateKey(schedule: string | undefined, timeZone: string): string | undefined {
  if (!schedule) return undefined
  if (/^\d{4}-\d{2}-\d{2}$/.test(schedule)) return schedule
  try {
    return hudDateKey(schedule, timeZone)
  } catch {
    return dateOnly(schedule)
  }
}

function isOverdue(schedule: string | undefined, now: Date, timeZone: string): boolean {
  if (!schedule) return false
  const scheduledDate = scheduledDateKey(schedule, timeZone)
  const today = hudDateKey(now, timeZone)
  if (!scheduledDate) return false
  if (scheduledDate < today) return true
  if (scheduledDate > today || /^\d{4}-\d{2}-\d{2}$/.test(schedule)) return false
  const timestamp = Date.parse(schedule)
  return Number.isFinite(timestamp) && timestamp < now.getTime()
}

export function buildHudTask(record: EntityRecord, options: HudTaskBuildOptions = {}): HudTask {
  const now = instant(options.now)
  const timeZone = options.timeZone ?? DEFAULT_HUD_TIME_ZONE
  const projectId = relationIds(record, 'projectId')[0]
  const projectRecord = options.projects?.find((candidate) => candidate.id === projectId)
  const scheduledStart = typeof (record.scheduledStart ?? record.dueDate ?? record.deadline) === 'string'
    ? String(record.scheduledStart ?? record.dueDate ?? record.deadline)
    : undefined
  const scheduledEnd = typeof record.scheduledEnd === 'string' ? record.scheduledEnd : undefined
  const metricIds = relationIds(record, 'metricIds')
  if (!metricIds.length) metricIds.push(...relationIds(record, 'metricId'))
  const keyAction = record.keyAction === true
  return {
    id: record.id,
    title: String(record.title ?? record.id),
    status: String(record.status ?? 'Backlog'),
    priority: normalizePriority(record.priority),
    projectId,
    projectTitle: projectRecord ? String(projectRecord.title ?? projectRecord.id) : undefined,
    goalId: relationIds(record, 'goalId')[0],
    inputGoalIds: relationIds(record, 'inputGoalIds'),
    successCondition: typeof record.successCondition === 'string' ? record.successCondition : '',
    estimateMinutes: Math.max(0, Number(record.estimateMinutes ?? 30)),
    scheduledStart,
    scheduledEnd,
    taskType: typeof record.taskType === 'string' ? record.taskType : 'Output',
    difficulty: typeof record.difficulty === 'string' ? record.difficulty : undefined,
    keyAction,
    metricIds: [...new Set(metricIds)],
    focused: options.activeFocusTaskId === record.id,
    overdue: isOverdue(scheduledStart, now, timeZone)
  }
}

export function sortHudTasks(tasks: HudTask[]): HudTask[] {
  const priority: Record<HudPriority, number> = { High: 0, Medium: 1, Low: 2 }
  return [...tasks].sort((left, right) =>
    Number(right.focused) - Number(left.focused)
    || Number(right.overdue) - Number(left.overdue)
    || Number(right.keyAction) - Number(left.keyAction)
    || String(left.scheduledStart ?? '9999').localeCompare(String(right.scheduledStart ?? '9999'))
    || priority[left.priority] - priority[right.priority]
    || left.title.localeCompare(right.title)
  )
}

export function buildHudTaskScopes(records: EntityRecord[], options: HudTaskBuildOptions = {}): HudScopedTasks {
  const now = instant(options.now)
  const timeZone = options.timeZone ?? DEFAULT_HUD_TIME_ZONE
  const today = hudDateKey(now, timeZone)
  const week = hudWeekBounds(now, timeZone)
  const tasks = records
    .filter(isActiveRecord)
    .map((record) => buildHudTask(record, { ...options, now, timeZone }))
  const date = (task: HudTask): string | undefined => scheduledDateKey(task.scheduledStart, timeZone)
  return {
    today: sortHudTasks(tasks.filter((task) => task.focused || ['Active', 'Doing'].includes(task.status) || task.overdue || date(task) === today)),
    inbox: sortHudTasks(tasks.filter((task) => !task.focused && task.status === 'Backlog' && !task.scheduledStart)),
    thisWeek: sortHudTasks(tasks.filter((task) => {
      const key = date(task)
      return Boolean(key && key >= week.startDate && key <= week.endDate)
    }))
  }
}

export function normalizeGoogleCalendarEvent(
  event: GoogleCalendarEventLike,
  options: GoogleCalendarNormalizationOptions = {}
): HudCalendarEvent | null {
  if (event.status?.toLowerCase() === 'cancelled') return null
  const start = event.start?.dateTime ?? event.start?.date
  if (!start) return null
  const allDay = Boolean(event.start?.date && !event.start.dateTime)
  const startTimestamp = Date.parse(start)
  if (!allDay && !Number.isFinite(startTimestamp)) return null
  const end = event.end?.dateTime
    ?? event.end?.date
    ?? (allDay ? addDateKeyDays(start, 1) : new Date(startTimestamp + 30 * 60_000).toISOString())
  const rawId = event.id ?? `${start}:${event.summary ?? 'event'}`
  return {
    id: `google:${options.calendarId ?? 'primary'}:${rawId}`,
    calendarId: options.calendarId ?? 'primary',
    title: event.summary?.trim() || '(Untitled event)',
    calendarTitle: options.calendarTitle,
    start,
    end,
    allDay,
    eventType: event.eventType,
    transparency: event.transparency
  }
}

function activeCalendarEvent(event: HudCalendarEvent, now: Date, timeZone: string): boolean {
  if (/^\d{4}-\d{2}-\d{2}$/.test(event.start)) {
    const today = hudDateKey(now, timeZone)
    const start = dateOnly(event.start)
    const end = dateOnly(event.end) ?? (start ? addDateKeyDays(start, 1) : undefined)
    return Boolean(start && end && today >= start && today < end)
  }
  const start = Date.parse(event.start)
  const end = event.end ? Date.parse(event.end) : start + 30 * 60_000
  return Number.isFinite(start) && Number.isFinite(end) && start <= now.getTime() && now.getTime() < end
}

function futureCalendarEvent(event: HudCalendarEvent, now: Date, timeZone: string): boolean {
  if (/^\d{4}-\d{2}-\d{2}$/.test(event.start)) {
    const start = dateOnly(event.start)
    return Boolean(start && start > hudDateKey(now, timeZone))
  }
  const start = Date.parse(event.start)
  return Number.isFinite(start) && start > now.getTime()
}

function calendarSortKey(event: HudCalendarEvent): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(event.start)) return `${event.start}T00:00:00`
  const timestamp = Date.parse(event.start)
  return Number.isFinite(timestamp) ? new Date(timestamp).toISOString() : event.start
}

export function selectHudCalendarState(
  events: HudCalendarEvent[],
  options: HudCalendarSelectionOptions = {}
): GoogleCalendarHudState {
  const now = instant(options.now)
  const timeZone = options.timeZone ?? DEFAULT_HUD_TIME_ZONE
  const currentEvents = events
    .filter((event) => activeCalendarEvent(event, now, timeZone))
    .sort((left, right) => Number(/^\d{4}-\d{2}-\d{2}$/.test(left.start)) - Number(/^\d{4}-\d{2}-\d{2}$/.test(right.start)) || calendarSortKey(right).localeCompare(calendarSortKey(left)) || left.title.localeCompare(right.title))
  const nextEvents = events
    .filter((event) => futureCalendarEvent(event, now, timeZone))
    .sort((left, right) => calendarSortKey(left).localeCompare(calendarSortKey(right)) || left.title.localeCompare(right.title))
  const status = options.status ?? (events.length ? 'connected' : 'not_configured')
  const staleAfterMs = options.staleAfterMs ?? 15 * 60_000
  const syncedAt = options.lastSyncedAt ? Date.parse(options.lastSyncedAt) : Number.NaN
  const stale = ['connected', 'offline'].includes(status) && (!Number.isFinite(syncedAt) || now.getTime() - syncedAt > staleAfterMs)
  return {
    status,
    current: currentEvents[0] ?? null,
    next: nextEvents[0] ?? null,
    agenda: [...events].sort((left, right) => calendarSortKey(left).localeCompare(calendarSortKey(right)) || left.title.localeCompare(right.title)),
    overlapCount: Math.max(0, currentEvents.length - 1),
    lastSyncedAt: options.lastSyncedAt,
    stale,
    timezone: timeZone,
    message: options.message,
    calendars: options.calendars ?? []
  }
}
