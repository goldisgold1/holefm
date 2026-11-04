import type { HudKpiGoalGroup } from './hud.js'

export type HudKpiOverviewGoal = {
  id: string
  title: string
  unassigned: boolean
  today?: HudKpiGoalGroup
  week?: HudKpiGoalGroup
}

/** One card per goal, retaining each period's actual KPI set and score. */
export function mergeHudKpiPeriods(today: HudKpiGoalGroup[], week: HudKpiGoalGroup[]): HudKpiOverviewGoal[] {
  const result = new Map<string, HudKpiOverviewGoal>()
  // Weekly order leads so adding a daily-only goal never pushes weekly goals
  // behind duplicate copies of the same daily groups.
  for (const [period, groups] of [['week', week], ['today', today]] as const) {
    for (const group of groups) {
      const entry = result.get(group.id) ?? { id: group.id, title: group.title, unassigned: group.unassigned }
      result.set(group.id, { ...entry, [period]: group })
    }
  }
  return [...result.values()].sort((a, b) => Number(a.unassigned) - Number(b.unassigned))
}

/** Balance whole goal cards; CSS multicolumn balancing mismeasures zoomed HUDs. */
export function distributeHudKpiGroups(groups: HudKpiGoalGroup[], count: number): HudKpiGoalGroup[][] {
  const length = Math.min(groups.length, Math.max(1, Math.min(3, Math.floor(count) || 1)))
  const columns: HudKpiGoalGroup[][] = Array.from({ length }, () => [])
  const heights = columns.map(() => 0)
  for (const group of groups) {
    const target = heights.indexOf(Math.min(...heights))
    columns[target]!.push(group)
    heights[target] = heights[target]! + group.kpis.length + 2 + Math.ceil(group.title.length / 45) * 0.5
  }
  return columns
}
