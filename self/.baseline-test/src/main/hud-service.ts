import { randomUUID } from 'node:crypto'
import type {
  AccountingMotivationSummary,
  EntityRecord,
  FloorDefinition,
  GoogleCalendarHudState,
  HudIdentityAdoption,
  HudKpi,
  HudMetricMutation,
  HudMode,
  HudPreferences,
  HudResistanceContinueInput,
  HudResistanceDefeatInput,
  HudResistanceEncounterResult,
  HudResistanceFeltInput,
  HudResistanceState,
  HudSnapshot,
  MetricDefinition,
  MetricObservation
} from '../shared/contracts.js'
import { isResistanceType, resistanceTypeLabel } from '../shared/resistance.js'
import {
  buildHudGoalProgress,
  buildHudKpi,
  hudDateKey,
  resolveHudKpiEdit
} from '../shared/hud.js'
import type { AppDatabase } from './database.js'
import {
  DEFAULT_HUD_DAY_END_TIME,
  DEFAULT_HUD_DAY_START_TIME,
  HUD_PREFERENCES_STORAGE_KEY,
  normalizeHudDayTime
} from '../shared/hud-day-window.js'
import { EXECUTION_WEEK_ANCHOR_SETTING, addDateKeyDays, dateValueKey, daysUntilDate, executionWeekState } from '../shared/dates.js'
import { PRODUCTIVITY_IDENTITY_ID } from '../shared/productivity-identity.js'
import { identityEvidenceLogsInWindow } from '../shared/identity-evidence.js'

const HUD_METRIC_PIN_LIMIT = 6
const HUD_INPUT_GOAL_PIN_LIMIT = 5
const HUD_BUILT_IN_FITNESS_METRIC_IDS = new Set([
  'body_weight_kg',
  'body_fat_percent',
  'shoulder_width_cm',
  'waist_circumference_cm',
  'shoulder_width_to_waist_ratio',
  'shoulder_to_waist_ratio',
  'waist_to_height_ratio',
  'fitness_steps',
  'calories_intake',
  'calories_burned',
  'protein_grams',
  'workout_done'
])
const GOAL_PROGRESS_HISTORY_SETTING = 'input_goal_progress_history_v1'
const GOAL_MOMENTUM_LOOKBACK_DAYS = 30
const HUD_MODES = new Set<HudMode>(['timer', 'compact', 'goals', 'kpis', 'expanded'])
const EMPTY_CALENDAR: GoogleCalendarHudState = {
  status: 'not_configured',
  current: null,
  next: null,
  agenda: [],
  overlapCount: 0,
  stale: false,
  timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  calendars: []
}

export interface HudCalendarProvider {
  getState(now?: Date): GoogleCalendarHudState
}

export type HudServiceOptions = {
  calendar?: HudCalendarProvider
  getClickThrough?: () => boolean
  getAccountingMotivation?: () => AccountingMotivationSummary | undefined
  now?: () => Date
}

function normalizeHudMode(value: unknown, fallback: HudMode): HudMode {
  return typeof value === 'string' && HUD_MODES.has(value as HudMode) ? value as HudMode : fallback
}

function normalizeHudScale(value: unknown, minimum: number, maximum: number, fallback: number): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback
  const clamped = Math.max(minimum, Math.min(maximum, value))
  return Number((Math.round(clamped / 0.05) * 0.05).toFixed(2))
}

function sanitizePinnedIds(value: unknown, allowed: ReadonlySet<string>, limit = Number.POSITIVE_INFINITY): string[] {
  if (!Array.isArray(value)) return []
  const unique = new Set<string>()
  for (const candidate of value) {
    const id = String(candidate ?? '').trim()
    if (!id || !allowed.has(id)) continue
    unique.add(id)
    if (unique.size === limit) break
  }
  return [...unique]
}

function latestObservation(observations: MetricObservation[], metricId: string, date: string): MetricObservation | undefined {
  return observations
    .filter((item) => item.metricId === metricId && item.date === date)
    .sort((a, b) => String(b.updatedAt ?? b.createdAt ?? '').localeCompare(String(a.updatedAt ?? a.createdAt ?? '')))[0]
}

function resistanceTextLines(value: unknown): string[] {
  const values = Array.isArray(value) ? value : [value]
  return values
    .flatMap((item) => String(item ?? '').split(/\r?\n/))
    .map((item) => item.trim())
    .filter(Boolean)
}

function resistanceOptionalText(value: unknown): string | undefined {
  const text = resistanceTextLines(value).join('\n')
  return text || undefined
}

export class HudService {
  private readonly processedMutations = new Set<string>()
  private readonly now: () => Date
  private snapshotCache?: { date: string; expiresAt: number; snapshot: HudSnapshot }
  private outputCache?: {
    signature: string
    today: ReturnType<AppDatabase['getOutputSummary']>['todayOutput']
    weekly: ReturnType<AppDatabase['getOutputSummary']>['weeklyOutput']
    todayCompletion: number
    weeklyCompletion: number
  }

  constructor(private readonly database: AppDatabase, private readonly options: HudServiceOptions = {}) {
    this.now = options.now ?? (() => new Date())
  }

  /**
   * A HUD change can be broadcast to several renderers at once. Keep those
   * readers on one authoritative snapshot instead of rebuilding goals, floors,
   * identities and progression separately for every window.
   */
  invalidate(): void {
    this.snapshotCache = undefined
    this.outputCache = undefined
  }

  private rememberMutation(id: string): boolean {
    if (!id || this.processedMutations.has(id)) return false
    this.processedMutations.add(id)
    if (this.processedMutations.size > 500) {
      const oldest = this.processedMutations.values().next().value as string | undefined
      if (oldest) this.processedMutations.delete(oldest)
    }
    return true
  }

  private activeInputGoalIds(metrics: MetricDefinition[]): string[] {
    const now = this.now()
    const timeZone = this.database.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
    const date = hudDateKey(now, timeZone)
    const observations = this.database.list('observations') as MetricObservation[]
    return this.buildGoals(date, timeZone, metrics, observations).map((goal) => goal.id)
  }

  private activeIdentityRecords(): EntityRecord[] {
    const identities = new Map<string, EntityRecord>()
    for (const record of this.database.listWorkspaceRecords('db_identity_votes')) identities.set(record.id, record)
    for (const record of this.database.list('identityVotes')) {
      if (!identities.has(record.id)) identities.set(record.id, record)
    }
    return [...identities.values()]
      .filter((record) => record.active !== false && String(record.status ?? 'Active') !== 'Paused')
      .sort((left, right) => Number(right.id === PRODUCTIVITY_IDENTITY_ID) - Number(left.id === PRODUCTIVITY_IDENTITY_ID))
  }

  getPreferences(
    metrics = this.liveMetrics(),
    activeInputGoalIds = this.activeInputGoalIds(metrics),
    activeIdentityVoteIds = this.activeIdentityRecords().map((record) => record.id),
    activeRewardIds = this.database.listProgressionRewards().filter((reward) => reward.active).map((reward) => reward.id),
    floors = this.database.exportPreset().floors
  ): HudPreferences {
    const dailyMetricIds = new Set(metrics.filter((metric) => this.metricCadence(metric, floors) === 'daily').map((metric) => metric.id))
    const weeklyMetricIds = new Set(metrics.filter((metric) => this.metricCadence(metric, floors) === 'weekly').map((metric) => metric.id))
    const trackerMetricIds = new Set(metrics.filter((metric) => this.metricEditable(metric) && !HUD_BUILT_IN_FITNESS_METRIC_IDS.has(metric.id)).map((metric) => metric.id))
    const workMetricIds = new Set(metrics.filter((metric) => ['number', 'duration_minutes'].includes(metric.valueType)).map((metric) => metric.id))
    const inputGoalIds = new Set(activeInputGoalIds)
    const identityVoteIds = new Set(activeIdentityVoteIds)
    const rewardIds = new Set(activeRewardIds)
    const legacyMode = normalizeHudMode(this.database.getSetting('hud_mode_v1'), 'compact')
    const defaults = {
      mode: legacyMode,
      pinnedDailyMetricIds: metrics.filter((metric) => metric.showInTodayOutput && dailyMetricIds.has(metric.id)).slice(0, HUD_METRIC_PIN_LIMIT).map((metric) => metric.id),
      pinnedWeeklyMetricIds: metrics.filter((metric) => metric.showInTodayOutput && weeklyMetricIds.has(metric.id)).slice(0, HUD_METRIC_PIN_LIMIT).map((metric) => metric.id),
      trackerMetricIds: [...trackerMetricIds],
      pinnedInputGoalIds: activeInputGoalIds.slice(0, HUD_INPUT_GOAL_PIN_LIMIT),
      pinnedIdentityVoteIds: activeIdentityVoteIds,
      pinnedRewardIds: activeRewardIds.slice(0, 3),
      targetRewardId: '',
      workTodayMetricId: metrics.find((metric) => workMetricIds.has(metric.id) && /focused work|deep work/i.test(`${metric.id} ${metric.name}`))?.id ?? '',
      resistanceIdentityVoteId: identityVoteIds.has(PRODUCTIVITY_IDENTITY_ID) ? PRODUCTIVITY_IDENTITY_ID : '',
      showGoalWarnings: true,
      showGoalMetrics: true,
      showProgressionRail: true,
      showHealthRail: true,
      showRewardValues: true,
      rewardSoundsEnabled: true,
      timerMode: 'focus',
      timerAreaId: 'area_work',
      dayStartTime: DEFAULT_HUD_DAY_START_TIME,
      dayEndTime: DEFAULT_HUD_DAY_END_TIME,
      fontScale: 1,
      windowScale: 1
    } satisfies HudPreferences
    try {
      const stored = JSON.parse(this.database.getSetting(HUD_PREFERENCES_STORAGE_KEY) ?? '{}') as Partial<HudPreferences>
      return {
        mode: normalizeHudMode(stored.mode, defaults.mode),
        pinnedDailyMetricIds: Array.isArray(stored.pinnedDailyMetricIds) ? sanitizePinnedIds(stored.pinnedDailyMetricIds, dailyMetricIds, HUD_METRIC_PIN_LIMIT) : defaults.pinnedDailyMetricIds,
        pinnedWeeklyMetricIds: Array.isArray(stored.pinnedWeeklyMetricIds) ? sanitizePinnedIds(stored.pinnedWeeklyMetricIds, weeklyMetricIds, HUD_METRIC_PIN_LIMIT) : defaults.pinnedWeeklyMetricIds,
        trackerMetricIds: Array.isArray(stored.trackerMetricIds) ? sanitizePinnedIds(stored.trackerMetricIds, trackerMetricIds) : defaults.trackerMetricIds,
        pinnedInputGoalIds: Array.isArray(stored.pinnedInputGoalIds) ? sanitizePinnedIds(stored.pinnedInputGoalIds, inputGoalIds, HUD_INPUT_GOAL_PIN_LIMIT) : defaults.pinnedInputGoalIds,
        pinnedIdentityVoteIds: Array.isArray(stored.pinnedIdentityVoteIds) ? sanitizePinnedIds(stored.pinnedIdentityVoteIds, identityVoteIds) : defaults.pinnedIdentityVoteIds,
        pinnedRewardIds: Array.isArray(stored.pinnedRewardIds) ? sanitizePinnedIds(stored.pinnedRewardIds, rewardIds) : defaults.pinnedRewardIds,
        targetRewardId: typeof stored.targetRewardId === 'string' && rewardIds.has(stored.targetRewardId) ? stored.targetRewardId : '',
        workTodayMetricId: typeof stored.workTodayMetricId === 'string' ? (workMetricIds.has(stored.workTodayMetricId) ? stored.workTodayMetricId : '') : defaults.workTodayMetricId,
        resistanceIdentityVoteId: typeof stored.resistanceIdentityVoteId === 'string' ? (identityVoteIds.has(stored.resistanceIdentityVoteId) ? stored.resistanceIdentityVoteId : '') : defaults.resistanceIdentityVoteId,
        showGoalWarnings: typeof stored.showGoalWarnings === 'boolean' ? stored.showGoalWarnings : defaults.showGoalWarnings,
        showGoalMetrics: typeof stored.showGoalMetrics === 'boolean' ? stored.showGoalMetrics : defaults.showGoalMetrics,
        showProgressionRail: typeof stored.showProgressionRail === 'boolean' ? stored.showProgressionRail : defaults.showProgressionRail,
        showHealthRail: typeof stored.showHealthRail === 'boolean' ? stored.showHealthRail : defaults.showHealthRail,
        showRewardValues: typeof stored.showRewardValues === 'boolean' ? stored.showRewardValues : defaults.showRewardValues,
        rewardSoundsEnabled: typeof stored.rewardSoundsEnabled === 'boolean' ? stored.rewardSoundsEnabled : defaults.rewardSoundsEnabled,
        timerMode: stored.timerMode === 'production' ? 'production' : 'focus',
        timerAreaId: typeof stored.timerAreaId === 'string' && this.database.isAreaAvailable(stored.timerAreaId)
          ? stored.timerAreaId
          : defaults.timerAreaId,
        dayStartTime: normalizeHudDayTime(stored.dayStartTime, defaults.dayStartTime),
        dayEndTime: normalizeHudDayTime(stored.dayEndTime, defaults.dayEndTime),
        fontScale: normalizeHudScale(stored.fontScale, 0.8, 1.4, defaults.fontScale),
        windowScale: normalizeHudScale(stored.windowScale, 0.85, 1.35, defaults.windowScale)
      }
    } catch {
      return defaults
    }
  }

  setPreferences(patch: Partial<HudPreferences>): HudSnapshot {
    const preset = this.database.exportPreset()
    const metrics = this.liveMetrics(preset.metrics)
    const activeInputGoalIds = this.activeInputGoalIds(metrics)
    const activeIdentityVoteIds = this.activeIdentityRecords().map((record) => record.id)
    const activeRewardIds = this.database.listProgressionRewards().filter((reward) => reward.active).map((reward) => reward.id)
    const current = this.getPreferences(metrics, activeInputGoalIds, activeIdentityVoteIds, activeRewardIds, preset.floors)
    const dailyMetricIds = new Set(metrics.filter((metric) => this.metricCadence(metric, preset.floors) === 'daily').map((metric) => metric.id))
    const weeklyMetricIds = new Set(metrics.filter((metric) => this.metricCadence(metric, preset.floors) === 'weekly').map((metric) => metric.id))
    const trackerMetricIds = new Set(metrics.filter((metric) => this.metricEditable(metric) && !HUD_BUILT_IN_FITNESS_METRIC_IDS.has(metric.id)).map((metric) => metric.id))
    const workMetricIds = new Set(metrics.filter((metric) => ['number', 'duration_minutes'].includes(metric.valueType)).map((metric) => metric.id))
    const inputGoalIds = new Set(activeInputGoalIds)
    const identityVoteIds = new Set(activeIdentityVoteIds)
    const rewardIds = new Set(activeRewardIds)
    const next: HudPreferences = {
      mode: normalizeHudMode(patch.mode, current.mode),
      pinnedDailyMetricIds: Array.isArray(patch.pinnedDailyMetricIds) ? sanitizePinnedIds(patch.pinnedDailyMetricIds, dailyMetricIds, HUD_METRIC_PIN_LIMIT) : current.pinnedDailyMetricIds,
      pinnedWeeklyMetricIds: Array.isArray(patch.pinnedWeeklyMetricIds) ? sanitizePinnedIds(patch.pinnedWeeklyMetricIds, weeklyMetricIds, HUD_METRIC_PIN_LIMIT) : current.pinnedWeeklyMetricIds,
      trackerMetricIds: Array.isArray(patch.trackerMetricIds) ? sanitizePinnedIds(patch.trackerMetricIds, trackerMetricIds) : current.trackerMetricIds,
      pinnedInputGoalIds: Array.isArray(patch.pinnedInputGoalIds) ? sanitizePinnedIds(patch.pinnedInputGoalIds, inputGoalIds, HUD_INPUT_GOAL_PIN_LIMIT) : current.pinnedInputGoalIds,
      pinnedIdentityVoteIds: Array.isArray(patch.pinnedIdentityVoteIds) ? sanitizePinnedIds(patch.pinnedIdentityVoteIds, identityVoteIds) : current.pinnedIdentityVoteIds,
      pinnedRewardIds: Array.isArray(patch.pinnedRewardIds) ? sanitizePinnedIds(patch.pinnedRewardIds, rewardIds) : current.pinnedRewardIds,
      targetRewardId: typeof patch.targetRewardId === 'string' ? (rewardIds.has(patch.targetRewardId) ? patch.targetRewardId : '') : current.targetRewardId,
      workTodayMetricId: typeof patch.workTodayMetricId === 'string' ? (workMetricIds.has(patch.workTodayMetricId) ? patch.workTodayMetricId : '') : current.workTodayMetricId,
      resistanceIdentityVoteId: typeof patch.resistanceIdentityVoteId === 'string' ? (identityVoteIds.has(patch.resistanceIdentityVoteId) ? patch.resistanceIdentityVoteId : '') : current.resistanceIdentityVoteId,
      showGoalWarnings: typeof patch.showGoalWarnings === 'boolean' ? patch.showGoalWarnings : current.showGoalWarnings,
      showGoalMetrics: typeof patch.showGoalMetrics === 'boolean' ? patch.showGoalMetrics : current.showGoalMetrics,
      showProgressionRail: typeof patch.showProgressionRail === 'boolean' ? patch.showProgressionRail : current.showProgressionRail,
      showHealthRail: typeof patch.showHealthRail === 'boolean' ? patch.showHealthRail : current.showHealthRail,
      showRewardValues: typeof patch.showRewardValues === 'boolean' ? patch.showRewardValues : current.showRewardValues,
      rewardSoundsEnabled: typeof patch.rewardSoundsEnabled === 'boolean' ? patch.rewardSoundsEnabled : current.rewardSoundsEnabled,
      timerMode: patch.timerMode === 'production' || patch.timerMode === 'focus' ? patch.timerMode : current.timerMode,
      timerAreaId: typeof patch.timerAreaId === 'string' && this.database.isAreaAvailable(patch.timerAreaId)
        ? patch.timerAreaId
        : current.timerAreaId,
      dayStartTime: patch.dayStartTime === undefined ? current.dayStartTime : normalizeHudDayTime(patch.dayStartTime, current.dayStartTime),
      dayEndTime: patch.dayEndTime === undefined ? current.dayEndTime : normalizeHudDayTime(patch.dayEndTime, current.dayEndTime),
      fontScale: normalizeHudScale(patch.fontScale, 0.8, 1.4, current.fontScale),
      windowScale: normalizeHudScale(patch.windowScale, 0.85, 1.35, current.windowScale)
    }
    this.database.setSetting(HUD_PREFERENCES_STORAGE_KEY, JSON.stringify(next))
    this.database.setSetting('hud_mode_v1', next.mode)
    this.invalidate()
    return this.getSnapshot()
  }

  private liveMetrics(presetMetrics = this.database.exportPreset().metrics): MetricDefinition[] {
    const byId = new Map(presetMetrics.map((metric) => [metric.id, metric]))
    for (const record of this.database.listWorkspaceRecords('db_metrics')) {
      const id = String(record.id)
      const fallback = byId.get(id)
      const valueType = String(record.valueType ?? fallback?.valueType ?? 'number')
      if (valueType === 'text') continue
      byId.set(id, {
        id,
        domainId: String(record.domainId ?? fallback?.domainId ?? 'custom'),
        name: String(record.title ?? record.name ?? fallback?.name ?? id),
        description: String(record.description ?? fallback?.description ?? ''),
        unit: String(record.unit ?? fallback?.unit ?? ''),
        valueType: (['number', 'boolean', 'duration_minutes', 'currency', 'percent'].includes(valueType) ? valueType : 'number') as MetricDefinition['valueType'],
        direction: (record.direction ?? fallback?.direction ?? 'higher_better') as MetricDefinition['direction'],
        aggregation: (record.aggregation ?? fallback?.aggregation ?? 'sum') as MetricDefinition['aggregation'],
        inputFrequency: (record.inputFrequency ?? fallback?.inputFrequency ?? 'daily') as MetricDefinition['inputFrequency'],
        requiredForDayClose: Boolean(record.requiredForDayClose ?? fallback?.requiredForDayClose ?? false),
        showInTodayOutput: typeof record.showInTodayOutput === 'boolean' ? record.showInTodayOutput : fallback?.showInTodayOutput,
        showInDailyScorecard: typeof record.showInDailyScorecard === 'boolean' ? record.showInDailyScorecard : fallback?.showInDailyScorecard,
        targetMin: typeof record.targetMin === 'number' ? record.targetMin : fallback?.targetMin,
        targetMax: typeof record.targetMax === 'number' ? record.targetMax : fallback?.targetMax,
        energyMode: (record.energyMode ?? fallback?.energyMode) as MetricDefinition['energyMode'],
        energyCostPerUnit: typeof record.energyCostPerUnit === 'number' ? record.energyCostPerUnit : fallback?.energyCostPerUnit,
        intensityZone: typeof record.intensityZone === 'number' ? record.intensityZone : fallback?.intensityZone,
        active: String(record.status ?? 'Active') !== 'Paused' && record.active !== false,
        ...(record.companyScope === 'company' ? { companyScope: 'company' } : {})
      })
    }
    return [...byId.values()].filter((metric) => metric.active && metric.valueType !== 'text' && !/focused work|deep work/i.test(`${metric.id} ${metric.name}`))
  }

  private metricFloor(metricId: string, floors = this.database.exportPreset().floors) {
    return floors.find((floor) => floor.active && (floor.metricId === metricId || floor.metricIds?.includes(metricId)))
  }

  private metricCadence(metric: MetricDefinition, floors?: FloorDefinition[]): 'daily' | 'weekly' {
    return this.metricFloor(metric.id, floors)?.cadence === 'weekly' || metric.inputFrequency === 'weekly' ? 'weekly' : 'daily'
  }

  private metricEditable(metric: MetricDefinition): boolean {
    return !['fitness_bmr', 'fitness_neat', 'calorie_deficit'].includes(metric.id)
  }

  private buildKpi(metric: MetricDefinition, observations: MetricObservation[], now: Date, timeZone: string, floors?: FloorDefinition[], weekAnchorStart?: string): HudKpi | null {
    const floor = this.metricFloor(metric.id, floors)
    return buildHudKpi({
      metric,
      floor,
      observations,
      now,
      timeZone,
      weekAnchorStart: weekAnchorStart ?? this.database.getSetting(EXECUTION_WEEK_ANCHOR_SETTING),
      editable: this.metricEditable(metric)
    })
  }

  private dashboardOutput(
    date: string,
    timeZone: string,
    metrics: MetricDefinition[],
    observations: MetricObservation[],
    floors: FloorDefinition[],
    weekAnchor: string | undefined
  ): NonNullable<HudService['outputCache']> {
    const signature = JSON.stringify({
      date,
      timeZone,
      weekAnchor,
      metrics: metrics.map((metric) => [metric.id, metric.name, metric.unit, metric.valueType, metric.direction, metric.aggregation, metric.inputFrequency, metric.targetMin, metric.targetMax, metric.showInTodayOutput, metric.active]),
      floors: floors.map((floor) => [floor.id, floor.metricId, floor.metricIds, floor.habitIds, floor.name, floor.cadence, floor.active, floor.trackFrom, floor.trackUntil, floor.desiredFloor, floor.complianceOperator, floor.activeStage, floor.stages]),
      observations: observations.map((observation) => [observation.id, observation.metricId, observation.date, observation.numericValue, observation.booleanValue, observation.updatedAt])
    })
    if (this.outputCache?.signature === signature) return this.outputCache
    const output = this.database.getOutputSummary(date)
    this.outputCache = {
      signature,
      today: output.todayOutput,
      weekly: output.weeklyOutput,
      todayCompletion: output.todayOutputCompletion,
      weeklyCompletion: output.weeklyOutputCompletion
    }
    return this.outputCache
  }

  private outputKpis(
    items: ReturnType<AppDatabase['getOutputSummary']>['todayOutput'],
    cadence: 'daily' | 'weekly',
    metrics: MetricDefinition[],
    observations: MetricObservation[],
    now: Date,
    timeZone: string,
    floorDefinitions: FloorDefinition[],
    weekAnchorStart: string | undefined
  ): HudKpi[] {
    const floors = new Map(floorDefinitions.filter((floor) => floor.active).map((floor) => [floor.id, floor]))
    return items.flatMap((item) => {
      const floor = floors.get(item.id)
      const metricId = floor?.metricId ?? item.id
      const metric = metrics.find((candidate) => candidate.id === metricId)
      if (!metric) return []
      const singleMetricFloor = !floor || ((floor.metricIds?.length ?? 1) <= 1 && (floor.habitIds?.length ?? 0) === 0)
      const kpi = buildHudKpi({
        metric,
        floor,
        observations,
        now,
        timeZone,
        cadence,
        weekAnchorStart,
        editable: singleMetricFloor && this.metricEditable(metric)
      })
      if (!kpi) return []
      return [{
        ...kpi,
        sourceId: item.id,
        name: item.name,
        unit: item.unit,
        cadence,
        periodValue: item.current,
        target: item.target,
        completion: item.completion
      }]
    })
  }

  private buildGoals(date: string, timeZone: string, metrics: MetricDefinition[], observations: MetricObservation[]): HudSnapshot['goals'] {
    const inputGoals = this.database.listWorkspaceRecords('db_input_goals')
    const asOfStatus = (record: EntityRecord): EntityRecord => {
      const completionDate = dateValueKey(record.completedAt)
      if (['Done', 'Completed'].includes(String(record.status)) && completionDate && completionDate > date) {
        return { ...record, status: 'Active', completedAt: null }
      }
      return record
    }
    const tasks = this.database.listWorkspaceRecords('db_tasks').map(asOfStatus)
    const projects = this.database.listWorkspaceRecords('db_projects').map(asOfStatus)
    const habits = this.database.listWorkspaceRecords('db_habits')
    const habitLogs = this.database.list('habitLogs').filter((log) => String(log.date ?? '').slice(0, 10) <= date)
    const floors = this.database.calculateFloors(date)
    const workflow = (this.database.list('workflowRuns').find((run) => run.date === date)?.steps ?? []) as EntityRecord[]
    return buildHudGoalProgress(inputGoals, {
      observations: observations.filter((observation) => observation.date <= date),
      floors,
      metrics: metrics.map((metric) => ({ ...metric, title: metric.name })),
      projects,
      tasks,
      habits,
      habitLogs,
      workflowSteps: workflow,
      timeZone,
      now: date
    })
  }

  /** Check a GOD MODE target without building accounting, rewards, and the rest of the HUD. */
  getUniversalTargetCompletion(kind: 'input_goal' | 'daily_kpi', targetId: string): number | undefined {
    const now = this.now()
    const timeZone = this.database.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
    const date = hudDateKey(now, timeZone)
    const cached = this.snapshotCache
    if (cached?.date === date && cached.expiresAt > now.getTime()) {
      return kind === 'input_goal'
        ? cached.snapshot.goals.find((goal) => goal.id === targetId)?.inputCompletion ?? undefined
        : cached.snapshot.availableKpis.find((kpi) => kpi.metricId === targetId && kpi.cadence === 'daily')?.completion ?? undefined
    }
    const preset = this.database.exportPreset()
    const metrics = this.liveMetrics(preset.metrics)
    const observations = this.database.list('observations') as MetricObservation[]
    if (kind === 'input_goal') return this.buildGoals(date, timeZone, metrics, observations)
      .find((goal) => goal.id === targetId)?.inputCompletion ?? undefined
    const metric = metrics.find((candidate) => candidate.id === targetId)
    if (!metric) return undefined
    const kpi = this.buildKpi(metric, observations, now, timeZone, preset.floors)
    return kpi?.cadence === 'daily' ? kpi.completion ?? undefined : undefined
  }

  private addGoalMomentum(
    goals: HudSnapshot['goals'],
    date: string,
    timeZone: string,
    metrics: MetricDefinition[],
    observations: MetricObservation[]
  ): HudSnapshot['goals'] {
    type GoalHistory = Record<string, Record<string, number>>
    let history: GoalHistory = {}
    const stored = this.database.getSetting(GOAL_PROGRESS_HISTORY_SETTING)
    try { history = JSON.parse(stored ?? '{}') as GoalHistory } catch { history = {} }

    for (let offset = GOAL_MOMENTUM_LOOKBACK_DAYS; offset >= 0; offset -= 1) {
      const historyDate = addDateKeyDays(date, -offset)
      if (historyDate !== date && history[historyDate]) continue
      const datedGoals = historyDate === date ? goals : this.buildGoals(historyDate, timeZone, metrics, observations)
      history[historyDate] = Object.fromEntries(datedGoals.map((goal) => [goal.id, Number(goal.inputCompletion ?? 0)]))
    }

    const retainedDates = Object.keys(history).sort().slice(-(GOAL_MOMENTUM_LOOKBACK_DAYS + 2))
    history = Object.fromEntries(retainedDates.map((historyDate) => [historyDate, history[historyDate]!]))
    const serialized = JSON.stringify(history)
    if (serialized !== stored) this.database.setSetting(GOAL_PROGRESS_HISTORY_SETTING, serialized)

    const inputGoals = new Map(this.database.listWorkspaceRecords('db_input_goals').map((goal) => [goal.id, goal]))
    const dayDistance = (from: string, to: string): number => Math.max(0, Math.floor(
      (Date.parse(`${to}T00:00:00.000Z`) - Date.parse(`${from}T00:00:00.000Z`)) / 86_400_000
    ))
    const signedPercent = (value: number): string => {
      const rounded = Math.round(value * 10) / 10
      return `${rounded > 0 ? '+' : ''}${Number.isInteger(rounded) ? rounded : rounded.toFixed(1)}%`
    }

    return goals.map((goal) => {
      const record = inputGoals.get(goal.id)
      const goalStart = dateValueKey(record?.startDate ?? record?.createdAt) ?? retainedDates[0] ?? date
      const dates = retainedDates.filter((historyDate) => historyDate >= goalStart && historyDate <= date)
      const values = dates.map((historyDate) => Number(history[historyDate]?.[goal.id] ?? 0))
      const deltas = values.map((value, index) => index === 0 ? 0 : value - Number(values[index - 1] ?? 0))
      const todayDelta = Math.round((Number(values.at(-1) ?? goal.inputCompletion ?? 0) - Number(values.at(-2) ?? 0)) * 10) / 10
      const week = executionWeekState(date, this.database.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
      const baseline = goalStart >= week.startDate ? 0 : Number(history[addDateKeyDays(week.startDate, -1)]?.[goal.id] ?? 0)
      const weekDelta = Math.round((Number(goal.inputCompletion ?? 0) - baseline) * 10) / 10
      let progressStreak = 0
      for (let index = deltas.length - 1; index >= 1; index -= 1) {
        if (Number(deltas[index]) > 0.05) progressStreak += 1
        else break
      }
      let lastProgressDate: string | undefined
      for (let index = deltas.length - 1; index >= 1; index -= 1) {
        if (Number(deltas[index]) > 0.05) {
          lastProgressDate = dates[index]
          break
        }
      }
      const inactiveDays = todayDelta > 0.05
        ? 0
        : lastProgressDate
          ? Math.max(0, dayDistance(lastProgressDate, date) - 1)
          : dayDistance(goalStart, date)
      const completion = Number(goal.inputCompletion ?? 0)
      const momentumWarning = completion < 100 && (todayDelta < -0.05 || inactiveDays >= 2)
      const celebrationCount = todayDelta >= 4
        ? Math.min(3, Math.max(1, progressStreak))
        : progressStreak >= 2 ? Math.min(3, progressStreak) : 0
      const celebration = celebrationCount ? '🎉'.repeat(celebrationCount) : undefined
      const momentumState = completion >= 100
        ? 'complete'
        : todayDelta < -0.05
          ? 'regressing'
            : completion >= 90
              ? 'near_completion'
            : todayDelta > 0.05
              ? 'progressing'
              : inactiveDays >= 2 ? 'stalled' : 'neutral'
      const momentumMessage = momentumState === 'complete'
        ? 'Goal breached. Lock in the win.'
        : momentumState === 'regressing'
          ? `${signedPercent(todayDelta)} today · You are failing this goal today.`
          : momentumState === 'near_completion'
            ? `${todayDelta > 0.05 ? `↑ ${signedPercent(todayDelta)} today · ` : ''}Hold tight — you’re about to breach it.`
            : momentumState === 'progressing'
              ? `↑ ${signedPercent(todayDelta)} today${celebration ? ` ${celebration}` : ''}`
              : momentumState === 'stalled'
                ? `You have not worked on this goal for ${inactiveDays} full day${inactiveDays === 1 ? '' : 's'}.`
                : '0% today · No progress logged yet.'
      return {
        ...goal,
        todayProgressDelta: todayDelta,
        weekProgressDelta: weekDelta,
        progressStreak,
        inactiveDays,
        momentumState,
        momentumWarning,
        momentumMessage,
        celebration
      }
    })
  }

  private buildIdentities(date: string): HudIdentityAdoption[] {
    const logs = this.database.list('identityVoteLogs')
    return this.activeIdentityRecords().map((identity) => {
      const trackFrom = dateValueKey(identity.trackFrom)
      const trackUntil = dateValueKey(identity.trackUntil)
      const identityLogs = identityEvidenceLogsInWindow(logs, identity, date)
      const reps = this.database.getEffectiveIdentityRepCount(identity.id, date)
      const todayReps = identityLogs.filter((log) => dateValueKey(log.date) === date).length
      const week = executionWeekState(date, this.database.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
      const weekReps = identityLogs.filter((log) => String(dateValueKey(log.date) ?? '') >= week.startDate && String(dateValueKey(log.date) ?? '') <= date).length
      const configuredTarget = Number(identity.adoptionThreshold ?? 100)
      const target = Number.isFinite(configuredTarget) && configuredTarget > 0 ? configuredTarget : 100
      const nextRep = this.database.getIdentityRepProgress(identity.id, date)
      return {
        id: identity.id,
        title: String(identity.title ?? 'Identity'),
        statement: resistanceOptionalText(identity.identityStatement),
        category: String(identity.category ?? 'identity'),
        reps,
        target,
        completion: Math.min(100, Math.max(0, Math.round(reps / target * 1000) / 10)),
        adopted: reps >= target,
        todayReps,
        weekReps,
        inputs: this.database.getIdentityHudInputs(identity.id, date),
        trackFrom,
        trackUntil,
        daysLeft: daysUntilDate(trackUntil, date),
        nextRepCurrent: nextRep?.current,
        nextRepThreshold: nextRep?.threshold,
        nextRepRemaining: nextRep?.remaining,
        nextRepProgress: nextRep?.progress,
        todayRepCap: nextRep?.dailyCap,
        nextRepUnit: nextRep?.unit
      }
    })
  }

  private buildResistanceState(date: string, now: Date): HudResistanceState {
    const driveMaps = this.database.listWorkspaceRecords('db_drive_vacuum')
    const driveMap = driveMaps.find((record) => String(record.status ?? 'Active') === 'Active')
      ?? driveMaps.find((record) => String(record.status) === 'Recharged')
      ?? driveMaps[0]
    const whyLines = resistanceTextLines(driveMap?.whyChain)
    const driveVacuum = driveMap
      ? {
          id: driveMap.id,
          title: String(driveMap.title ?? 'Why I fight'),
          whyLines,
          painIfUnchanged: resistanceOptionalText(driveMap.painIfUnchanged),
          identityAtStake: resistanceOptionalText(driveMap.identityAtStake),
          nextProof: resistanceOptionalText(driveMap.nextProof)
        }
      : null
    const analytics = this.database.getResistanceAnalytics(date, now)
    return { driveVacuum, defeatedToday: analytics.overcameToday, analytics }
  }

  getSnapshot(): HudSnapshot {
    const now = this.now()
    const timeZone = this.database.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
    const date = hudDateKey(now, timeZone)
    const cached = this.snapshotCache
    if (cached?.date === date && cached.expiresAt > now.getTime()) return cached.snapshot
    const preset = this.database.exportPreset()
    const weekAnchor = this.database.getSetting(EXECUTION_WEEK_ANCHOR_SETTING)
    const metrics = this.liveMetrics(preset.metrics)
    const observations = this.database.list('observations') as MetricObservation[]
    const availableKpis = metrics.map((metric) => this.buildKpi(metric, observations, now, timeZone, preset.floors, weekAnchor)).filter((item): item is HudKpi => Boolean(item))
    const focus = this.database.getFocusState(date)
    const goals = this.addGoalMomentum(this.buildGoals(date, timeZone, metrics, observations), date, timeZone, metrics, observations)
    const identities = this.buildIdentities(date)
    const areas = this.database.getAreaOverview(date).areas
    const accounting = this.options.getAccountingMotivation?.()
    const rewards = this.database.listProgressionRewards().filter((reward) => reward.active)
    const preferences = this.getPreferences(metrics, goals.map((goal) => goal.id), identities.map((identity) => identity.id), rewards.map((reward) => reward.id), preset.floors)
    const rewardSources = this.database.getProgressionSettings().sources
    const dashboardOutput = this.dashboardOutput(date, timeZone, metrics, observations, preset.floors, weekAnchor)
    const dailyKpis = this.outputKpis(dashboardOutput.today, 'daily', metrics, observations, now, timeZone, preset.floors, weekAnchor)
    const weeklyKpis = this.outputKpis(dashboardOutput.weekly, 'weekly', metrics, observations, now, timeZone, preset.floors, weekAnchor)
    const scores = { today: dashboardOutput.todayCompletion, week: dashboardOutput.weeklyCompletion }
    const executionWeek = executionWeekState(date, this.database.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    const snapshot: HudSnapshot = {
      generatedAt: now.toISOString(),
      timezone: timeZone,
      preferences,
      focus,
      universalGodMode: this.database.getUniversalGodMode(),
      scores,
      executionWeek,
      // Output cards are a direct mirror of the TranscendenceOS dashboard flags.
      // HUD Tracker preferences are intentionally irrelevant here.
      dailyKpis,
      weeklyKpis,
      availableKpis,
      fitness: this.database.getFitnessSummary(date),
      sleep: this.database.getSleepOverview(date),
      goals,
      tasks: { today: [], inbox: [], thisWeek: [] },
      calendar: this.options.calendar?.getState(now) ?? { ...EMPTY_CALENDAR, timezone: timeZone },
      resistance: this.buildResistanceState(date, now),
      identities,
      progression: this.database.getHudProgressionSummary(accounting),
      areas,
      penalties: this.database.getHudPenaltySummary(date),
      rewards,
      rewardRates: {
        calendarTasks: {
          mit: rewardSources.calendar_task_mit,
          secondary: rewardSources.calendar_task_secondary,
          delegate: rewardSources.calendar_task_delegate
        },
        dailyKpi: rewardSources.daily_kpi,
        weeklyKpi: rewardSources.weekly_kpi,
        inputGoalMilestone: rewardSources.input_goal_milestone,
        inputGoalCompletion: rewardSources.input_goal_completion
      },
      accounting,
      clickThrough: this.options.getClickThrough?.() ?? false
    }
    // Long enough to collapse bursty renderer invalidations; short enough that
    // a missed legacy event can never make the HUD feel stale.
    this.snapshotCache = { date, expiresAt: now.getTime() + 1_250, snapshot }
    return snapshot
  }

  setMetric(input: HudMetricMutation): HudSnapshot {
    if (!this.rememberMutation(input.mutationId)) return this.getSnapshot()
    const metric = this.liveMetrics().find((item) => item.id === input.metricId)
    if (!metric) throw new Error('Metric not found.')
    const now = this.now()
    const timeZone = this.database.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
    const date = hudDateKey(now, timeZone)
    const observations = this.database.list('observations') as MetricObservation[]
    const existing = latestObservation(observations, metric.id, date)
    const kpi = this.buildKpi(metric, observations, now, timeZone)
    if (!kpi) throw new Error('Metric is not available in the HUD.')
    if (!kpi.editable) throw new Error('This metric is calculated automatically.')
    const edit = resolveHudKpiEdit({
      metricId: metric.id,
      valueType: kpi.valueType,
      date,
      mode: input.operation,
      currentTodayValue: kpi.todayValue,
      value: input.value,
      delta: typeof input.value === 'number' ? input.value : kpi.step
    })
    this.database.logObservation({ id: existing?.id ?? `hud_${date}_${metric.id}`, ...edit })
    this.invalidate()
    return this.getSnapshot()
  }

  defeatResistance(input: HudResistanceDefeatInput): HudResistanceEncounterResult {
    const thought = input.thought?.trim()
    const whatNeedsDone = input.whatNeedsDone?.trim()
    const inputGoalId = input.inputGoalId?.trim()
    const twoMinuteAction = input.twoMinuteAction?.trim()
    if (!thought) throw new Error('Name the exact resistance thought first.')
    if (!whatNeedsDone) throw new Error('Write what needs to be done.')
    if (!inputGoalId) throw new Error('Choose the Input Goal this action serves.')
    if (!twoMinuteAction) throw new Error('Break it down to a two-minute action you can start now.')
    if (!isResistanceType(input.resistanceType)) throw new Error('Select a valid resistance type.')
    const mutationId = input.mutationId?.trim()
    if (!mutationId) throw new Error('Resistance encounter mutation ID is required.')
    const existing = this.database.listWorkspaceRecords('db_resistance').find((record) => record.mutationId === mutationId)
    if (existing) return {
      snapshot: this.getSnapshot(),
      resistanceId: existing.id,
      focusSessionId: String(existing.focusSessionId ?? ''),
      twoMinuteAction: String(existing.twoMinuteAction ?? twoMinuteAction)
    }
    if (!this.rememberMutation(mutationId)) throw new Error('This resistance encounter is already being recorded.')
    try {
      const snapshot = this.getSnapshot()
      const goal = snapshot.goals.find((candidate) => candidate.id === inputGoalId)
      if (!goal) throw new Error('That Input Goal is no longer active.')
      const allowedMetricIds = new Set(goal.drivers.filter((driver) => driver.kind === 'metric').map((driver) => driver.id))
      const metricIds = [...new Set((input.metricIds ?? []).map(String).filter(Boolean))]
      if (metricIds.some((id) => !allowedMetricIds.has(id))) throw new Error('Choose metrics linked to the selected Input Goal.')
      if (allowedMetricIds.size && !metricIds.length) throw new Error('Choose at least one metric for this Input Goal.')
      const explicitGoalAreaId = this.database.resolveAreaId('db_input_goals', inputGoalId)
      const metricAreaIds = [...new Set(metricIds.map((id) => this.database.resolveAreaId('db_metrics', id)))]
      const areaId = explicitGoalAreaId !== 'area_work'
        ? explicitGoalAreaId
        : metricAreaIds.length === 1 ? metricAreaIds[0] : explicitGoalAreaId
      let focus = this.database.getFocusState()
      const activeAreaId = focus.active ? String(focus.active.areaId ?? 'area_work') : ''
      if (!focus.active || activeAreaId !== areaId) {
        if (focus.active?.godMode === true) throw new Error('End the current GOD MODE session before switching this resistance timer to another Area.')
        const requestedCompletionMetricId = String(input.startOptions?.completionMetricId ?? '').trim()
        const completionMetricId = requestedCompletionMetricId || undefined
        focus = this.database.startFocusSession({
          ...input.startOptions,
          areaId,
          ...(areaId === 'area_work' ? {} : {
            timerStyle: input.startOptions?.timerStyle ?? (input.startOptions?.targetMinutes ? 'countdown' : 'stopwatch')
          }),
          completionMetricId,
          completionMetricValue: completionMetricId ? input.startOptions?.completionMetricValue : undefined,
          title: input.startOptions?.title?.trim() || twoMinuteAction,
          description: input.startOptions?.description?.trim() || whatNeedsDone
        })
      } else if (focus.active.status === 'paused') {
        focus = this.database.resumeFocusSession()
      }
      if (!focus.active || focus.active.status !== 'running') {
        throw new Error('The timer could not be started for this resistance encounter.')
      }
      const encounteredAt = this.now()
      const timeZone = this.database.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
      const resistanceId = `resistance_${randomUUID()}`
      const date = hudDateKey(encounteredAt, timeZone)
      this.database.saveWorkspaceRecord('db_resistance', {
        id: resistanceId,
        title: resistanceTypeLabel(input.resistanceType),
        status: 'Failed',
        date,
        resistanceType: input.resistanceType,
        severity: 'medium',
        exactThought: thought,
        rawThought: thought,
        whatNeedsDone,
        inputGoalId,
        areaId: String(focus.active.areaId ?? 'area_work'),
        metricIds,
        twoMinuteAction,
        defeated: false,
        resolved: false,
        failed: true,
        failedAt: encounteredAt.toISOString(),
        focusSessionId: focus.active.id,
        mutationId,
        source: 'hud'
      })
      this.invalidate()
      return { snapshot: this.getSnapshot(), resistanceId, focusSessionId: focus.active.id, twoMinuteAction }
    } catch (error) {
      this.processedMutations.delete(mutationId)
      throw error
    }
  }

  feelResistance(input: HudResistanceFeltInput): HudResistanceEncounterResult {
    const mutationId = input.mutationId?.trim()
    if (!mutationId) throw new Error('Resistance encounter mutation ID is required.')
    const existing = this.database.listWorkspaceRecords('db_resistance').find((record) => record.mutationId === mutationId)
    if (existing) return {
      snapshot: this.getSnapshot(),
      resistanceId: existing.id,
      focusSessionId: String(existing.focusSessionId ?? ''),
      twoMinuteAction: String(existing.twoMinuteAction ?? 'Do the next visible action.')
    }
    const focus = this.database.getFocusState()
    if (!focus.active || focus.active.status !== 'running') {
      throw new Error('Start focused work before logging mid-session resistance.')
    }
    if (!this.rememberMutation(mutationId)) {
      throw new Error('This resistance encounter is already being recorded.')
    }
    try {
      const at = this.now()
      const timeZone = this.database.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone
      const resistanceId = `resistance_${randomUUID()}`
      const twoMinuteAction = String(focus.active.title ?? focus.active.description ?? 'Do the next visible action.').trim() || 'Do the next visible action.'
      this.database.saveWorkspaceRecord('db_resistance', {
        id: resistanceId,
        title: 'Resistance felt',
        status: 'Failed',
        date: hudDateKey(at, timeZone),
        resistanceType: 'uncertainty',
        severity: 'medium',
        exactThought: 'Resistance surfaced during focused work.',
        rawThought: 'Resistance surfaced during focused work.',
        feltAt: at.toISOString(),
        defeated: false,
        resolved: false,
        failed: true,
        failedAt: at.toISOString(),
        whatNeedsDone: String(focus.active.description ?? focus.active.title ?? twoMinuteAction),
        twoMinuteAction,
        focusSessionId: focus.active.id,
        areaId: String(focus.active.areaId ?? 'area_work'),
        mutationId,
        source: 'hud_mid_session'
      })
      this.invalidate()
      return { snapshot: this.getSnapshot(), resistanceId, focusSessionId: focus.active.id, twoMinuteAction }
    } catch (error) {
      this.processedMutations.delete(mutationId)
      throw error
    }
  }

  continueResistance(input: HudResistanceContinueInput): HudSnapshot {
    const resistanceId = input.resistanceId?.trim()
    const mutationId = input.mutationId?.trim()
    if (!resistanceId) throw new Error('Choose the resistance encounter to overcome.')
    if (!mutationId) throw new Error('Resistance continuation mutation ID is required.')
    const record = this.database.getWorkspaceRecord('db_resistance', resistanceId)
    if (!record || !['hud', 'hud_mid_session'].includes(String(record.source))) throw new Error('That resistance encounter no longer exists.')
    const date = String(record.date ?? '').slice(0, 10) || hudDateKey(this.now(), this.database.getSetting('timezone') ?? Intl.DateTimeFormat().resolvedOptions().timeZone)
    const selectedIdentityVoteId = Object.prototype.hasOwnProperty.call(record, 'identityVoteId')
      ? String(record.identityVoteId ?? '')
      : this.getPreferences().resistanceIdentityVoteId
    if (record.resolved === true || record.defeated === true || record.status === 'Resolved') {
      if (selectedIdentityVoteId) this.database.castResistanceIdentityEvidence(record.id, date, selectedIdentityVoteId)
      this.invalidate()
      return this.getSnapshot()
    }
    if (!this.rememberMutation(mutationId)) return this.getSnapshot()
    try {
      let focus = this.database.getFocusState()
      if (!focus.active || focus.active.id !== record.focusSessionId) {
        throw new Error('The original focus session has ended. This encounter remains logged, but it was not counted as overcome.')
      }
      if (focus.active.status === 'paused') focus = this.database.resumeFocusSession()
      if (!focus.active || focus.active.status !== 'running') {
        throw new Error('Resume focused work before claiming this resistance victory.')
      }
      const defeatedAt = this.now().toISOString()
      this.database.saveWorkspaceRecord('db_resistance', {
        ...record,
        status: 'Resolved',
        defeated: true,
        defeatedAt,
        resolved: true,
        resolvedAt: defeatedAt,
        failed: false,
        failedAt: undefined,
        continuedAt: defeatedAt,
        identityVoteId: selectedIdentityVoteId,
        continueMutationId: mutationId
      })
      if (selectedIdentityVoteId) this.database.castResistanceIdentityEvidence(record.id, date, selectedIdentityVoteId)
      this.invalidate()
      return this.getSnapshot()
    } catch (error) {
      this.processedMutations.delete(mutationId)
      throw error
    }
  }

  failResistance(input: HudResistanceContinueInput): HudSnapshot {
    const resistanceId = input.resistanceId?.trim()
    const mutationId = input.mutationId?.trim()
    if (!resistanceId) throw new Error('Choose the resistance encounter to mark failed.')
    if (!mutationId) throw new Error('Resistance failure mutation ID is required.')
    const record = this.database.getWorkspaceRecord('db_resistance', resistanceId)
    if (!record) throw new Error('That resistance encounter no longer exists.')
    if (record.status === 'Resolved' || record.defeated === true || record.resolved === true) return this.getSnapshot()
    if (!this.rememberMutation(mutationId)) return this.getSnapshot()
    try {
      const failedAt = this.now().toISOString()
      this.database.saveWorkspaceRecord('db_resistance', {
        ...record,
        status: 'Failed',
        defeated: false,
        resolved: false,
        failed: true,
        failedAt: record.failedAt ?? failedAt,
        giveUpAt: failedAt,
        giveUpMutationId: mutationId
      })
      this.invalidate()
      return this.getSnapshot()
    } catch (error) {
      this.processedMutations.delete(mutationId)
      throw error
    }
  }
}
