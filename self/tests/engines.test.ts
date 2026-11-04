import { describe, expect, it } from 'vitest'
import type {
  DayGateContext,
  FloorDefinition,
  LevelDefinition,
  MetricObservation,
  RuleNode
} from '../src/shared/contracts.js'
import {
  advanceRobotContext,
  calculateFloor,
  calculateRecovery,
  canCloseDay,
  deriveRobotState,
  evaluateLevels,
  evaluateRuleNode,
  percentile
} from '../src/shared/engines.js'
import { aggregateMetricValue, evaluateBusinessFormula } from '../src/shared/business-metrics.js'

function observation(metricId: string, date: string, value: number): MetricObservation {
  return {
    id: `${metricId}_${date}`,
    metricId,
    date,
    numericValue: value,
    booleanValue: null,
    textValue: null,
    source: 'test',
    createdAt: `${date}T00:00:00.000Z`,
    updatedAt: `${date}T00:00:00.000Z`
  }
}

const baseFloor: FloorDefinition = {
  id: 'floor_output',
  metricId: 'output',
  name: 'Output floor',
  cadence: 'daily',
  showOnDashboard: true,
  currentFloorMethod: 'percentile',
  percentile: 25,
  sampleWindowDays: 4,
  desiredFloor: 4,
  complianceOperator: '>=',
  ceilingMethod: 'percentile',
  ceilingPercentile: 90,
  flipRule: 'days_out_of_window',
  flipConsecutiveDays: 3,
  flipDaysRequired: 3,
  flipWindowDays: 4,
  minimumCoverage: 0.75,
  active: true
}

describe('floor engine', () => {
  it('calculates interpolated percentiles', () => {
    expect(percentile([1, 2, 3, 4], 25)).toBe(1.75)
    expect(percentile([], 25)).toBeNull()
  })

  it('flips only with sufficient coverage and qualifying days', () => {
    const values = [
      observation('output', '2026-06-08', 4),
      observation('output', '2026-06-09', 5),
      observation('output', '2026-06-10', 3),
      observation('output', '2026-06-11', 6)
    ]
    const result = calculateFloor(baseFloor, values, '2026-06-11')
    expect(result.coverage).toBe(1)
    expect(result.qualifyingDays).toBe(3)
    expect(result.flipped).toBe(true)
  })

  it('does not flip when missing evidence violates coverage', () => {
    const values = [observation('output', '2026-06-14', 6)]
    const result = calculateFloor(baseFloor, values, '2026-06-14')
    expect(result.coverage).toBe(0.5)
    expect(result.flipped).toBe(false)
  })

  it('treats recent missing evidence as pending instead of an immediate miss', () => {
    const values = [observation('output', '2026-06-10', 5), observation('output', '2026-06-11', 6)]
    const result = calculateFloor(baseFloor, values, '2026-06-11')
    expect(result.coverage).toBeCloseTo(2 / 3)
    expect(result.explanation).toContain('1 recent missing day(s) pending evidence')
    expect(result.flipped).toBe(false)
  })

  it('keeps the confirmed floor when sparse evidence produces a higher one-day estimate', () => {
    const result = calculateFloor(
      { ...baseFloor, confirmedFloor: 3 },
      [observation('output', '2026-06-11', 15)],
      '2026-06-11'
    )
    expect(result.currentFloor).toBe(3)
    expect(result.averageState).toBe(15)
    expect(result.currentCeiling).toBe(15)
    expect(result.status).toBe('at_floor')
  })

  it('supports lower-is-better and target ranges', () => {
    const lower = calculateFloor(
      { ...baseFloor, desiredFloor: 3, complianceOperator: '<=', flipDaysRequired: 2 },
      [observation('output', '2026-06-08', 4), observation('output', '2026-06-09', 3), observation('output', '2026-06-10', 2), observation('output', '2026-06-11', 1)],
      '2026-06-11'
    )
    expect(lower.qualifyingDays).toBe(3)
    const range = calculateFloor(
      { ...baseFloor, desiredFloor: 7, desiredMax: 9, complianceOperator: 'between', flipDaysRequired: 3 },
      [observation('output', '2026-06-08', 7), observation('output', '2026-06-09', 8), observation('output', '2026-06-10', 9), observation('output', '2026-06-11', 10)],
      '2026-06-11'
    )
    expect(range.qualifyingDays).toBe(3)
  })

  it('calculates boolean floors as percent-true compliance', () => {
    const result = calculateFloor(
      { ...baseFloor, currentFloorMethod: 'compliance_rate', desiredFloor: 75 },
      [
        { ...observation('output', '2026-06-08', 0), numericValue: null, booleanValue: true },
        { ...observation('output', '2026-06-09', 0), numericValue: null, booleanValue: true },
        { ...observation('output', '2026-06-10', 0), numericValue: null, booleanValue: false },
        { ...observation('output', '2026-06-11', 0), numericValue: null, booleanValue: true }
      ],
      '2026-06-11'
    )
    expect(result.currentFloor).toBe(75)
    expect(result.qualifyingDays).toBe(3)
    expect(result.flipped).toBe(true)
  })
})

describe('business metric table engine', () => {
  it('aggregates metric observations inside a selected date window', () => {
    const observations = [
      observation('reels', '2026-06-10', 3),
      observation('reels', '2026-06-11', 5),
      observation('reels', '2026-06-12', 7),
      observation('reels', '2026-06-13', 11)
    ]
    expect(aggregateMetricValue({ metricId: 'reels', aggregate: 'sum', from: '2026-06-11', until: '2026-06-12' }, observations)).toBe(12)
    expect(aggregateMetricValue({ metricId: 'reels', aggregate: 'average', from: '2026-06-11', until: '2026-06-12' }, observations)).toBe(6)
    expect(aggregateMetricValue({ metricId: 'reels', aggregate: 'last', from: '2026-06-11', until: '2026-06-12' }, observations)).toBe(7)
  })

  it('evaluates safe formulas from cell references and ranges', () => {
    const values = new Map<string, number>([
      ['A1', 4],
      ['A2', 6],
      ['B1', 3],
      ['B2', 7]
    ])
    expect(evaluateBusinessFormula('=A1+B1*2', (key) => values.get(key) ?? null)).toBe(10)
    expect(evaluateBusinessFormula('=SUM(A1:B2)', (key) => values.get(key) ?? null)).toBe(20)
    expect(evaluateBusinessFormula('=AVG(A1:B2)', (key) => values.get(key) ?? null)).toBe(5)
    expect(evaluateBusinessFormula('=window.alert(1)', (key) => values.get(key) ?? null)).toBeNull()
  })
})

describe('level and rule engines', () => {
  it('assigns the highest fully satisfied level', () => {
    const levels: LevelDefinition[] = [
      { id: 'l0', levelNumber: 0, title: 'Baseline', description: '', requiredConditions: [], unlocks: [], active: true },
      {
        id: 'l1',
        levelNumber: 1,
        title: 'Operator',
        description: '',
        requiredConditions: [{ metricId: 'output', operator: '>=', value: 10, windowDays: 2, aggregation: 'sum' }],
        unlocks: [],
        active: true
      }
    ]
    const result = evaluateLevels(
      levels,
      [observation('output', '2026-06-10', 5), observation('output', '2026-06-11', 6)],
      '2026-06-11'
    )
    expect(result.currentLevel).toBe(1)
  })

  it('maps floor conditions from metric ids to floor snapshot ids', () => {
    const levels: LevelDefinition[] = [
      { id: 'l0', levelNumber: 0, title: 'Baseline', description: '', requiredConditions: [], unlocks: [], active: true },
      {
        id: 'l1',
        levelNumber: 1,
        title: 'Floor holder',
        description: '',
        requiredConditions: [{ metricId: 'output', operator: '>=', value: 4, windowDays: 14, aggregation: 'floor' }],
        unlocks: [],
        active: true
      }
    ]
    const result = evaluateLevels(
      levels,
      [],
      '2026-06-11',
      [
        {
          floorId: 'floor_output',
          currentFloor: 5,
          averageState: 6,
          currentCeiling: 8,
          desiredFloor: 4,
          status: 'above_floor',
          flipped: false,
          coverage: 1,
          qualifyingDays: 10,
          consecutiveDays: 4,
          explanation: []
        }
      ],
      [baseFloor]
    )
    expect(result.currentLevel).toBe(1)
  })

  it('evaluates nested rule ASTs and missing policy', () => {
    const node: RuleNode = {
      kind: 'all',
      children: [
        { kind: 'metric', metricId: 'output', aggregation: 'sum', windowDays: 2, operator: '>=', value: 10, missing: 'fail' },
        {
          kind: 'not',
          child: { kind: 'metric', metricId: 'drift', aggregation: 'sum', windowDays: 1, operator: '>', value: 0, missing: 'pass' }
        }
      ]
    }
    const values = [observation('output', '2026-06-10', 5), observation('output', '2026-06-11', 6)]
    expect(evaluateRuleNode(node, values, '2026-06-11')).toBe(false)
  })
})

describe('recovery and robot mode', () => {
  it('forces recovery mode after two bad-sleep days', () => {
    const result = calculateRecovery({
      sleepHours: 5.5,
      sleepQuality: 2,
      deepWorkMinutes: 400,
      attackBlocksCompleted: 4,
      workoutDone: false,
      stressScore: 8,
      badSleepStreak: 2
    })
    expect(result.debtScore).toBeGreaterThanOrEqual(85)
    expect(result.prescription).toBe('full_recovery')
  })

  it('advances the deterministic robot sequence and enforces close gates', () => {
    const initial: DayGateContext = {
      bootCompleted: false,
      floorChecked: false,
      activeMissionScheduled: false,
      attackCompleted: false,
      engineCompleted: false,
      requiredMetricsComplete: false,
      requiredIdentityVotesComplete: false,
      recoveryChecked: false,
      nightReviewComplete: false
    }
    expect(deriveRobotState(initial)).toBe('boot_required')
    const booted = advanceRobotContext('boot_required', initial)
    expect(deriveRobotState(booted)).toBe('floor_check_required')
    expect(canCloseDay(initial).closed).toBe(false)
    expect(
      canCloseDay({
        ...initial,
        requiredMetricsComplete: true,
        requiredIdentityVotesComplete: true,
        recoveryChecked: true,
        nightReviewComplete: true
      }).closed
    ).toBe(true)
  })
})
