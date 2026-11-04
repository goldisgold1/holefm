import { describe, expect, it } from 'vitest'
import { distributeHudKpiGroups, mergeHudKpiPeriods } from '../src/shared/hud-kpi-overview.js'
import type { HudKpiGoalGroup } from '../src/shared/hud.js'
import type { HudKpi } from '../src/shared/contracts.js'

const group = (id: string, completion: number, count = 1, unassigned = false): HudKpiGoalGroup => ({
  id, title: id, unassigned, periodCompletion: completion,
  kpis: Array.from({ length: count }, (_, index) => ({ metricId: id + index, completion }) as HudKpi)
})

describe('KPI goal overview', () => {
  it('uses every available column while keeping whole goals and all their metrics', () => {
    const groups = [9, 4, 2, 3, 3, 2].map((count, index) => group('goal-' + index, 20, count))
    const columns = distributeHudKpiGroups(groups, 3)
    expect(columns.map((column) => column.length)).toEqual([1, 2, 3])
    expect(new Set(columns.flat().map((item) => item.id)).size).toBe(6)
    expect(columns.flat().reduce((sum, item) => sum + item.kpis.length, 0)).toBe(23)
    expect(distributeHudKpiGroups(groups, 1)[0]).toEqual(groups)
    expect(distributeHudKpiGroups([], 3)).toEqual([])
  })
  it('merges duplicate goals without mixing daily and weekly progress or metrics', () => {
    const daily = group('fitness', 100, 2)
    const weekly = group('fitness', 20, 6)
    const result = mergeHudKpiPeriods([daily], [weekly])
    expect(result).toHaveLength(1)
    expect(result[0]!.today).toBe(daily)
    expect(result[0]!.week).toBe(weekly)
    expect(result[0]!.today!.periodCompletion).toBe(100)
    expect(result[0]!.week!.kpis).toHaveLength(6)
  })
  it('retains daily-only, weekly-only and unassigned metrics, with weekly goals first', () => {
    const daily = [group('daily-only', 30), group('other', 0, 3, true)]
    const weekly = [group('weekly-only', 70), group('other', 50, 2, true)]
    const result = mergeHudKpiPeriods(daily, weekly)
    expect(result.map((goal) => goal.id)).toEqual(['weekly-only', 'daily-only', 'other'])
    expect(result[0]!.today).toBeUndefined()
    expect(result[1]!.week).toBeUndefined()
    expect(result[2]!.today!.kpis).toHaveLength(3)
    expect(result[2]!.week!.kpis).toHaveLength(2)
  })
  it('never drops goals as the collection grows or mutates the source groups', () => {
    const weekly = Array.from({ length: 40 }, (_, index) => group('goal-' + index, index, index + 1))
    const original = JSON.stringify(weekly)
    expect(mergeHudKpiPeriods(weekly.slice(0, 10), weekly)).toHaveLength(40)
    expect(JSON.stringify(weekly)).toBe(original)
    expect(mergeHudKpiPeriods([], [])).toEqual([])
  })
})
