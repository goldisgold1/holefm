export type AreaLevelState = {
  level: number
  currentXp: number
  requiredXp: number
  xpRemaining: number
}

/**
 * Area levels use a fixed requirement and expose only XP earned inside the
 * current level. Lifetime XP remains available for history, but never drives
 * the visible progress bar directly.
 */
export function areaLevelState(totalXp: number, requiredXp: number): AreaLevelState {
  const total = Math.max(0, Math.round(Number(totalXp) || 0))
  const requirement = Math.max(1, Math.round(Number(requiredXp) || 1))
  const completedLevels = Math.floor(total / requirement)
  const currentXp = total - completedLevels * requirement
  return {
    level: completedLevels + 1,
    currentXp,
    requiredXp: requirement,
    xpRemaining: requirement - currentXp
  }
}
