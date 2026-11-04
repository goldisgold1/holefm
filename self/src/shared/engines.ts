import type {
  ConfigurableRule,
  DayGateContext,
  FloorCalculation,
  FloorDefinition,
  FormulaNode,
  LevelDefinition,
  LevelEvaluation,
  MetricDefinition,
  MetricObservation,
  MissionTemplate,
  OscillationAnalysis,
  RecoveryInput,
  RecoveryResult,
  RobotState,
  RuleNode
} from './contracts.js'

type NumericObservation = { date: string; value: number }
const FLOOR_PENDING_EVIDENCE_DAYS = 3

export function percentile(values: number[], requestedPercentile: number): number | null {
  if (!values.length) return null
  const sorted = [...values].sort((a, b) => a - b)
  const index = (requestedPercentile / 100) * (sorted.length - 1)
  const lower = Math.floor(index)
  const upper = Math.ceil(index)
  if (lower === upper) return sorted[lower] ?? null
  const lowerValue = sorted[lower] ?? 0
  const upperValue = sorted[upper] ?? lowerValue
  return lowerValue + (upperValue - lowerValue) * (index - lower)
}

export function mean(values: number[]): number | null {
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null
}

export function observationNumber(observation: MetricObservation): number | null {
  if (typeof observation.numericValue === 'number') return observation.numericValue
  if (typeof observation.booleanValue === 'boolean') return observation.booleanValue ? 1 : 0
  return null
}

function dayDistance(from: string, to: string): number {
  return Math.floor((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000)
}

function dateKeyFromOffset(date: string, offset: number): string {
  const current = new Date(`${date}T00:00:00Z`)
  current.setUTCDate(current.getUTCDate() - offset)
  return current.toISOString().slice(0, 10)
}

function isPendingEvidence(date: string, endDate: string): boolean {
  const distance = dayDistance(date, endDate)
  return distance >= 0 && distance < FLOOR_PENDING_EVIDENCE_DAYS
}

function effectiveWindowDays(values: NumericObservation[], date: string, windowDays: number): number {
  const observedDates = new Set(values.map((item) => item.date))
  const pendingMissingDays = Array.from({ length: windowDays }, (_, offset) => dateKeyFromOffset(date, offset))
    .filter((day) => !observedDates.has(day) && isPendingEvidence(day, date)).length
  return Math.max(1, windowDays - pendingMissingDays)
}

export function observationsInWindow(
  observations: MetricObservation[],
  date: string,
  windowDays: number
): NumericObservation[] {
  return observations
    .filter((observation) => observation.metricId && dayDistance(observation.date, date) >= 0)
    .filter((observation) => dayDistance(observation.date, date) < windowDays)
    .map((observation) => ({ date: observation.date, value: observationNumber(observation) }))
    .filter((item): item is NumericObservation => item.value !== null)
    .sort((a, b) => a.date.localeCompare(b.date))
}

export function meetsTarget(
  value: number,
  operator: FloorDefinition['complianceOperator'] | '>=' | '<=' | '==' | 'between',
  target: number,
  targetMax?: number
): boolean {
  if (operator === '>=') return value >= target
  if (operator === '<=') return value <= target
  if (operator === '==') return value === target
  return value >= target && value <= (targetMax ?? target)
}

function consecutiveQualifyingDays(
  values: NumericObservation[],
  date: string,
  definition: FloorDefinition
): number {
  const byDate = new Map(values.map((item) => [item.date, item.value]))
  let count = 0
  for (let offset = 0; offset < definition.flipWindowDays; offset += 1) {
    const key = dateKeyFromOffset(date, offset)
    const value = byDate.get(key)
    if (value === undefined) {
      if (isPendingEvidence(key, date)) continue
      break
    }
    if (!meetsTarget(value, definition.complianceOperator, definition.desiredFloor, definition.desiredMax)) {
      break
    }
    count += 1
  }
  return count
}

export function calculateFloor(
  definition: FloorDefinition,
  observations: MetricObservation[],
  date: string
): FloorCalculation {
  const sample = observationsInWindow(
    observations.filter((observation) => observation.metricId === definition.metricId),
    date,
    definition.sampleWindowDays
  )
  const values = sample.map((item) => item.value)
  const effectiveSampleWindowDays = effectiveWindowDays(sample, date, definition.sampleWindowDays)
  const coverage = values.length / effectiveSampleWindowDays
  let currentFloor: number | null = null
  if (definition.currentFloorMethod === 'manual') currentFloor = definition.manualFloor ?? null
  if (definition.currentFloorMethod === 'percentile') currentFloor = percentile(values, definition.percentile)
  if (definition.currentFloorMethod === 'rolling_average') currentFloor = mean(values)
  if (definition.currentFloorMethod === 'min_sustained') currentFloor = values.length ? Math.min(...values) : null
  if (definition.currentFloorMethod === 'compliance_rate') {
    currentFloor = values.length ? values.filter((value) => value >= 1).length / values.length * 100 : null
  }
  if (definition.currentFloorMethod === 'count_threshold') {
    currentFloor = values.filter((value) => meetsTarget(value, definition.complianceOperator, 1)).length
  }
  if (definition.confirmedFloor !== undefined) {
    if (currentFloor === null) currentFloor = definition.confirmedFloor
    else currentFloor = definition.complianceOperator === '<='
      ? Math.min(currentFloor, definition.confirmedFloor)
      : Math.max(currentFloor, definition.confirmedFloor)
  }
  // Sparse evidence can describe today's performance, average, and ceiling, but
  // it cannot silently redefine the established behavioral floor.
  if (
    coverage < definition.minimumCoverage &&
    definition.confirmedFloor !== undefined &&
    definition.currentFloorMethod !== 'manual'
  ) currentFloor = definition.confirmedFloor

  const averageState = mean(values)
  let currentCeiling: number | null = null
  if (definition.ceilingMethod === 'percentile') {
    currentCeiling = percentile(values, definition.ceilingPercentile)
  } else if (definition.ceilingMethod === 'max') {
    currentCeiling = values.length ? Math.max(...values) : null
  } else {
    currentCeiling = definition.manualCeiling ?? null
  }

  const flipSample = observationsInWindow(
    observations.filter((observation) => observation.metricId === definition.metricId),
    date,
    definition.flipWindowDays
  )
  const booleanCompliance = definition.currentFloorMethod === 'compliance_rate'
  const qualifyingDays = flipSample.filter((item) =>
    booleanCompliance
      ? item.value >= 1
      : meetsTarget(item.value, definition.complianceOperator, definition.desiredFloor, definition.desiredMax)
  ).length
  const consecutiveDays = consecutiveQualifyingDays(flipSample, date, definition)
  const effectiveFlipWindowDays = effectiveWindowDays(flipSample, date, definition.flipWindowDays)
  const hasCoverage = flipSample.length / effectiveFlipWindowDays >= definition.minimumCoverage
  const weeklyAverage = booleanCompliance
    ? (flipSample.length ? qualifyingDays / flipSample.length * 100 : null)
    : mean(flipSample.map((item) => item.value))
  const flipped =
    hasCoverage &&
    (definition.flipRule === 'consecutive_days'
      ? consecutiveDays >= definition.flipConsecutiveDays
      : definition.flipRule === 'days_out_of_window'
        ? booleanCompliance
          ? weeklyAverage !== null && meetsTarget(weeklyAverage, definition.complianceOperator, definition.desiredFloor, definition.desiredMax)
          : qualifyingDays >= definition.flipDaysRequired
        : weeklyAverage !== null &&
          meetsTarget(weeklyAverage, definition.complianceOperator, definition.desiredFloor, definition.desiredMax))

  let status: FloorCalculation['status'] = 'insufficient_data'
  if (currentFloor !== null) {
    const establishedFloor = definition.confirmedFloor ?? definition.manualFloor
    if (coverage < definition.minimumCoverage && establishedFloor !== undefined) status = 'at_floor'
    else status = meetsTarget(currentFloor, definition.complianceOperator, definition.desiredFloor, definition.desiredMax)
      ? currentFloor === definition.desiredFloor
        ? 'at_floor'
        : 'above_floor'
      : 'below_floor'
  }
  if (flipped) status = 'flipped'

  return {
    floorId: definition.id,
    currentFloor,
    averageState,
    currentCeiling,
    desiredFloor: definition.desiredFloor,
    status,
    flipped,
    coverage,
    qualifyingDays,
    consecutiveDays,
    explanation: [
      `${values.length}/${effectiveSampleWindowDays} observations in the sample window`,
      ...(effectiveSampleWindowDays < definition.sampleWindowDays
        ? [`${definition.sampleWindowDays - effectiveSampleWindowDays} recent missing day(s) pending evidence`]
        : []),
      `current floor method: ${definition.currentFloorMethod}`,
      `flip rule: ${definition.flipRule}`,
      hasCoverage ? 'minimum evidence coverage met' : 'minimum evidence coverage not met'
    ]
  }
}

function formulaNumber(value: unknown): number {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'boolean') return value ? 1 : 0
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

export function evaluateFormula(node: FormulaNode, context: Record<string, unknown>): unknown {
  if (node.kind === 'literal') return node.value
  if (node.kind === 'field') return context[node.field] ?? null
  if (node.kind === 'unary') {
    const value = evaluateFormula(node.value, context)
    return node.operator === 'not' ? !value : -formulaNumber(value)
  }
  if (node.kind === 'if') {
    return evaluateFormula(node.condition, context)
      ? evaluateFormula(node.whenTrue, context)
      : evaluateFormula(node.whenFalse, context)
  }
  if (node.kind === 'binary') {
    const left = evaluateFormula(node.left, context)
    if (node.operator === 'and') return Boolean(left) && Boolean(evaluateFormula(node.right, context))
    if (node.operator === 'or') return Boolean(left) || Boolean(evaluateFormula(node.right, context))
    const right = evaluateFormula(node.right, context)
    if (node.operator === '==') return left === right
    if (node.operator === '>') return formulaNumber(left) > formulaNumber(right)
    if (node.operator === '>=') return formulaNumber(left) >= formulaNumber(right)
    if (node.operator === '<') return formulaNumber(left) < formulaNumber(right)
    if (node.operator === '<=') return formulaNumber(left) <= formulaNumber(right)
    if (node.operator === '+') return formulaNumber(left) + formulaNumber(right)
    if (node.operator === '-') return formulaNumber(left) - formulaNumber(right)
    if (node.operator === '*') return formulaNumber(left) * formulaNumber(right)
    return formulaNumber(right) === 0 ? null : formulaNumber(left) / formulaNumber(right)
  }

  const values = node.args.map((argument) => evaluateFormula(argument, context))
  const flattened = values.flatMap((value) => (Array.isArray(value) ? value : [value]))
  const numbers = flattened.map(formulaNumber)
  if (node.name === 'count') return flattened.filter((value) => value !== null && value !== undefined).length
  if (node.name === 'completion_rate') {
    return flattened.length ? flattened.filter(Boolean).length / flattened.length : 0
  }
  if (node.name === 'sum') return numbers.reduce((sum, value) => sum + value, 0)
  if (node.name === 'average') return mean(numbers) ?? 0
  if (node.name === 'min') return numbers.length ? Math.min(...numbers) : null
  if (node.name === 'max') return numbers.length ? Math.max(...numbers) : null
  if (node.name === 'percentile') return percentile(numbers.slice(0, -1), numbers.at(-1) ?? 50)
  const value = numbers[0] ?? 0
  const minimum = numbers[1] ?? 0
  const maximum = numbers[2] ?? 1
  return maximum === minimum ? 0 : (value - minimum) / (maximum - minimum)
}

function dateKeys(endDate: string, days: number): string[] {
  const result: string[] = []
  const end = new Date(`${endDate}T00:00:00Z`)
  for (let offset = days - 1; offset >= 0; offset -= 1) {
    const date = new Date(end)
    date.setUTCDate(date.getUTCDate() - offset)
    result.push(date.toISOString().slice(0, 10))
  }
  return result
}

function normalizedValue(value: number, direction: MetricDefinition['direction'], targetMin?: number, targetMax?: number): number {
  if (direction === 'lower_better') return -value
  if (direction === 'target_range') {
    if (targetMin === undefined || targetMax === undefined) return value
    if (value < targetMin) return value - targetMin
    if (value > targetMax) return targetMax - value
    return Math.min(value - targetMin, targetMax - value)
  }
  return value
}

export function analyzeOscillation(
  metric: MetricDefinition,
  floorDefinition: FloorDefinition,
  observations: MetricObservation[],
  events: Array<{ date: string; type: string; severity?: string; note?: string }>,
  recovery: Array<{ date: string; prescription?: string; recoveryPrescription?: string }>,
  endDate: string,
  rangeDays = 90
): OscillationAnalysis {
  const metricObservations = observations.filter((item) => item.metricId === metric.id)
  const byDate = new Map(
    metricObservations.map((item) => [item.date, observationNumber(item)])
  )
  const points = dateKeys(endDate, rangeDays).map((date) => {
    const window = observationsInWindow(metricObservations, date, floorDefinition.sampleWindowDays)
    const values = window.map((item) => item.value)
    const recent = observationsInWindow(metricObservations, date, 7).map((item) => item.value)
    const calculation = calculateFloor(floorDefinition, metricObservations, date)
    return {
      date,
      value: byDate.get(date) ?? null,
      smoothed: mean(recent),
      floor: calculation.currentFloor,
      average: mean(values),
      ceiling: values.length ? percentile(values, floorDefinition.ceilingPercentile) : null,
      desiredFloor: floorDefinition.desiredFloor,
      recoveryState:
        recovery.find((item) => item.date === date)?.prescription ??
        recovery.find((item) => item.date === date)?.recoveryPrescription,
      events: events.filter((event) => event.date === date).map(({ type, severity, note }) => ({ type, severity, note }))
    }
  })

  const valid = points.filter((point) => point.value !== null)
  const current = calculateFloor(floorDefinition, metricObservations, endDate)
  const recent = valid.slice(-7).map((point) =>
    normalizedValue(point.value!, metric.direction, metric.targetMin, metric.targetMax)
  )
  const previous = valid.slice(-14, -7).map((point) =>
    normalizedValue(point.value!, metric.direction, metric.targetMin, metric.targetMax)
  )
  const recentAverage = mean(recent)
  const previousAverage = mean(previous)
  const operatingRange = Math.max(
    1,
    Math.abs((current.currentCeiling ?? current.desiredFloor) - (current.currentFloor ?? current.desiredFloor))
  )
  const movement = recentAverage !== null && previousAverage !== null ? recentAverage - previousAverage : 0
  const threshold = operatingRange * 0.1
  const recentBreaches = valid
    .slice(-5)
    .filter((point) => point.value !== null && !meetsTarget(point.value, floorDefinition.complianceOperator, current.currentFloor ?? floorDefinition.desiredFloor, floorDefinition.desiredMax))
    .length
  const latestRecovery = recovery
    .filter((item) => item.date <= endDate)
    .sort((a, b) => b.date.localeCompare(a.date))[0]
  const recoveryActive = ['light_day', 'floor_only', 'full_recovery', 'reduced', 'recovery'].includes(
    String(latestRecovery?.prescription ?? latestRecovery?.recoveryPrescription ?? '')
  )

  let phase: OscillationAnalysis['phase'] = 'baseline'
  if (valid.length >= Math.ceil(floorDefinition.sampleWindowDays * floorDefinition.minimumCoverage)) {
    if (recentBreaches >= 3 || (current.currentFloor !== null && current.currentFloor < floorDefinition.desiredFloor * 0.8)) {
      phase = recoveryActive ? 'recovery' : 'collapse'
    } else if (recoveryActive) {
      phase = 'recovery'
    } else if (current.flipped) {
      phase = 'established'
    } else if (current.qualifyingDays >= Math.max(1, floorDefinition.flipDaysRequired - 3)) {
      phase = 'consolidating'
    } else if (movement > threshold && (current.currentCeiling ?? 0) - (current.currentFloor ?? 0) > operatingRange * 0.8) {
      phase = 'unstable_peak'
    } else if (movement > threshold) {
      phase = 'climbing'
    } else if (movement < -threshold) {
      phase = 'declining'
    } else {
      phase = 'stable'
    }
  }

  const distractingEvents = events.filter(
    (event) => event.date >= points[Math.max(0, points.length - 14)]!.date &&
      ['browser_block', 'strategy_switch', 'fake_work', 'unscheduled_priority', 'sacrifice_relapse'].includes(event.type)
  ).length
  let prescription: OscillationAnalysis['prescription'] = 'maintain'
  if (phase === 'baseline') prescription = 'collect_data'
  if (phase === 'consolidating') prescription = 'consolidate'
  if (phase === 'established') prescription = 'raise'
  if (phase === 'unstable_peak' || phase === 'declining') prescription = 'reduce'
  if (phase === 'collapse' || phase === 'recovery') prescription = 'recover'
  if (distractingEvents >= 3 && !recoveryActive) prescription = 'repair_environment'

  return {
    metricId: metric.id,
    floorId: floorDefinition.id,
    rangeDays,
    phase,
    prescription,
    confidence: Math.min(1, valid.length / Math.max(14, floorDefinition.sampleWindowDays)),
    currentFloor: current.currentFloor,
    average: current.averageState,
    ceiling: current.currentCeiling,
    desiredFloor: floorDefinition.desiredFloor,
    evidenceRemaining: Math.max(0, floorDefinition.flipDaysRequired - current.qualifyingDays),
    points,
    explanation: [
      `${valid.length}/${rangeDays} days contain evidence`,
      `recent movement: ${movement.toFixed(1)} against a ${threshold.toFixed(1)} material threshold`,
      `${recentBreaches} of the last ${Math.min(5, valid.length)} observations breached the operating floor`,
      distractingEvents ? `${distractingEvents} recent environment or switching events detected` : 'no repeated environment drift detected'
    ]
  }
}

function aggregate(
  observations: MetricObservation[],
  metricId: string,
  date: string,
  windowDays: number,
  mode: string,
  floors: FloorCalculation[] = []
): number | null {
  if (mode === 'floor') {
    return floors.find((floor) => floor.floorId === metricId)?.currentFloor ?? null
  }
  const sample = observationsInWindow(
    observations.filter((observation) => observation.metricId === metricId),
    date,
    windowDays
  )
  const values = sample.map((item) => item.value)
  if (!values.length) return null
  if (mode === 'sum') return values.reduce((sum, value) => sum + value, 0)
  if (mode === 'average') return mean(values)
  if (mode === 'percent_true') return (values.filter(Boolean).length / values.length) * 100
  if (mode === 'min') return Math.min(...values)
  if (mode === 'max') return Math.max(...values)
  if (mode === 'count') return values.length
  return values.at(-1) ?? null
}

export function evaluateLevels(
  definitions: LevelDefinition[],
  observations: MetricObservation[],
  date: string,
  floors: FloorCalculation[] = [],
  floorDefinitions: FloorDefinition[] = []
): LevelEvaluation {
  const active = definitions.filter((definition) => definition.active).sort((a, b) => a.levelNumber - b.levelNumber)
  const results: LevelEvaluation['conditions'] = []
  let current = active[0]

  for (const level of active) {
    const passed = level.requiredConditions.every((condition) => {
      const floorId = floorDefinitions.find(
        (definition) => definition.active && definition.metricId === condition.metricId
      )?.id
      const actual =
        condition.aggregation === 'floor'
          ? floors.find((floor) => floor.floorId === (floorId ?? condition.metricId))?.currentFloor ?? null
          : aggregate(observations, condition.metricId, date, condition.windowDays, condition.aggregation)
      const result =
        actual !== null &&
        meetsTarget(actual, condition.operator, condition.value, condition.valueMax)
      results.push({ levelId: level.id, metricId: condition.metricId, passed: result, actual })
      return result
    })
    if (passed) current = level
  }

  const next = active.find((level) => level.levelNumber === (current?.levelNumber ?? 0) + 1)
  const nextConditions = results.filter((result) => result.levelId === next?.id)
  const progress = nextConditions.length
    ? nextConditions.filter((condition) => condition.passed).length / nextConditions.length
    : 1
  return {
    currentLevel: current?.levelNumber ?? 0,
    currentTitle: current?.title ?? 'Unmapped',
    progress,
    conditions: results
  }
}

function evaluateMetricNode(
  node: Extract<RuleNode, { kind: 'metric' }>,
  observations: MetricObservation[],
  date: string
): boolean {
  const actual = aggregate(observations, node.metricId, date, node.windowDays, node.aggregation)
  if (actual === null) return node.missing === 'pass' || node.missing === 'ignore'
  if (node.operator === '>') return actual > node.value
  if (node.operator === '<') return actual < node.value
  return meetsTarget(actual, node.operator, node.value, node.valueMax)
}

export function evaluateRuleNode(node: RuleNode, observations: MetricObservation[], date: string): boolean {
  if (node.kind === 'metric') return evaluateMetricNode(node, observations, date)
  if (node.kind === 'all') return node.children.every((child) => evaluateRuleNode(child, observations, date))
  if (node.kind === 'any') return node.children.some((child) => evaluateRuleNode(child, observations, date))
  return !evaluateRuleNode(node.child, observations, date)
}

export function evaluateRules(
  rules: ConfigurableRule[],
  observations: MetricObservation[],
  date: string
): ConfigurableRule[] {
  return rules
    .filter((rule) => rule.active && evaluateRuleNode(rule.condition, observations, date))
    .sort((a, b) => b.priority - a.priority)
}

export function calculateRecovery(input: RecoveryInput): RecoveryResult {
  let debtScore = 0
  const reasons: string[] = []
  if (input.sleepHours < 6) {
    debtScore += 35
    reasons.push('sleep below 6 hours')
  } else if (input.sleepHours < 7) {
    debtScore += 20
    reasons.push('sleep below 7 hours')
  }
  if (input.sleepQuality <= 2) {
    debtScore += 15
    reasons.push('low sleep quality')
  }
  if (input.deepWorkMinutes >= 360) {
    debtScore += 35
    reasons.push('extreme deep-work load')
  } else if (input.deepWorkMinutes >= 240) {
    debtScore += 20
    reasons.push('high deep-work load')
  } else if (input.deepWorkMinutes >= 180) {
    debtScore += 10
    reasons.push('sustained deep-work load')
  } else if (input.deepWorkMinutes >= 120) {
    debtScore += 5
    reasons.push('meaningful deep-work load')
  }
  if (input.attackBlocksCompleted >= 4) {
    debtScore += 10
    reasons.push('high attack-block load')
  }
  if (input.stressScore >= 8) {
    debtScore += 25
    reasons.push('high stress')
  } else if (input.stressScore >= 6) {
    debtScore += 10
    reasons.push('elevated stress')
  }
  if (!input.workoutDone && input.deepWorkMinutes > 300) debtScore += 5
  if (input.badSleepStreak >= 2) {
    debtScore = Math.max(debtScore, 70)
    reasons.push('two consecutive bad-sleep days')
  }
  debtScore = Math.min(100, debtScore)
  const prescription =
    debtScore >= 85
      ? 'full_recovery'
      : debtScore >= 70
        ? 'floor_only'
        : debtScore >= 45
          ? 'light_day'
          : 'normal'
  return { debtScore, prescription, reasons }
}

const robotSequence: RobotState[] = [
  'boot_required',
  'floor_check_required',
  'calendar_required',
  'attack_required',
  'engine_required',
  'metrics_required',
  'identity_votes_required',
  'recovery_check_required',
  'review_required',
  'shutdown_complete'
]

export function deriveRobotState(context: DayGateContext): RobotState {
  if (!context.bootCompleted) return 'boot_required'
  if (!context.floorChecked) return 'floor_check_required'
  if (!context.activeMissionScheduled) return 'calendar_required'
  if (!context.attackCompleted) return 'attack_required'
  if (!context.engineCompleted) return 'engine_required'
  if (!context.requiredMetricsComplete) return 'metrics_required'
  if (!context.requiredIdentityVotesComplete) return 'identity_votes_required'
  if (!context.recoveryChecked) return 'recovery_check_required'
  if (!context.nightReviewComplete) return 'review_required'
  return 'shutdown_complete'
}

export function advanceRobotContext(state: RobotState, context: DayGateContext): DayGateContext {
  const next = { ...context }
  if (state === 'boot_required') next.bootCompleted = true
  if (state === 'floor_check_required') next.floorChecked = true
  if (state === 'calendar_required') next.activeMissionScheduled = true
  if (state === 'attack_required') next.attackCompleted = true
  if (state === 'engine_required') next.engineCompleted = true
  if (state === 'metrics_required') next.requiredMetricsComplete = true
  if (state === 'identity_votes_required') next.requiredIdentityVotesComplete = true
  if (state === 'recovery_check_required') next.recoveryChecked = true
  if (state === 'review_required') next.nightReviewComplete = true
  return next
}

export function nextRobotState(state: RobotState): RobotState {
  const index = robotSequence.indexOf(state)
  return robotSequence[Math.min(index + 1, robotSequence.length - 1)] ?? 'shutdown_complete'
}

export function canCloseDay(context: DayGateContext): { closed: boolean; reasons: string[] } {
  const reasons: string[] = []
  if (!context.requiredMetricsComplete) reasons.push('Required metrics are incomplete.')
  if (!context.requiredIdentityVotesComplete) reasons.push('Required identity votes are incomplete.')
  if (!context.recoveryChecked) reasons.push('Recovery check is incomplete.')
  if (!context.nightReviewComplete) reasons.push('Night review is incomplete.')
  return { closed: reasons.length === 0, reasons }
}

export function generateMissionCandidates(
  templates: MissionTemplate[],
  metrics: MetricDefinition[],
  floorDefinitions: FloorDefinition[],
  floorResults: FloorCalculation[]
): Array<Record<string, unknown> & { id: string }> {
  return floorResults
    .filter((floor) => floor.status === 'below_floor' || floor.status === 'insufficient_data')
    .map((floor) => {
      const floorDefinition = floorDefinitions.find((definition) => definition.id === floor.floorId)
      const metric = metrics.find((definition) => definition.id === floorDefinition?.metricId)
      const template =
        templates.find((candidate) => candidate.triggerMetricId === metric?.id && candidate.active) ??
        templates.find((candidate) => candidate.domainId === metric?.domainId && candidate.active)
      const id = `mission_${floor.floorId}_${Date.now()}`
      return {
        id,
        templateId: template?.id ?? null,
        floorId: floor.floorId,
        title: template?.name ?? `Raise ${metric?.name ?? 'floor'}`,
        type: 'floor_upgrade',
        difficulty: template?.difficulty ?? 'medium',
        why: `Current evidence is ${floor.status.replaceAll('_', ' ')}.`,
        successCondition:
          template?.successCondition ??
          `Reach ${floorDefinition?.desiredFloor ?? 'the desired floor'} ${metric?.unit ?? ''}`.trim(),
        estimatedMinutes: template?.estimatedMinutes ?? 30,
        scheduled: false,
        status: 'proposed',
        createdAt: new Date().toISOString()
      }
    })
}
