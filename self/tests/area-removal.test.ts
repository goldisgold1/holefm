import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { HudService } from '../src/main/hud-service.js'
import { localDateKey } from '../src/shared/dates.js'

const opened: AppDatabase[] = []
afterEach(() => { for (const db of opened.splice(0)) db.close() })
function setup() {
  const db = new AppDatabase(':memory:')
  opened.push(db)
  db.seed('nonexistent-test-doctrine')
  return { db, hud: new HudService(db) }
}

describe('Recoverable Area removal', () => {
  it.each(['area_hobby', 'area_custom'])('removes %s without changing history, restores it, and does not reseed it', (id) => {
    const { db, hud } = setup()
    if (id === 'area_custom') db.saveWorkspaceRecord('db_areas', { id, title: 'Reading', kind: 'custom', color: '#888888', active: true, status: 'Active' })
    const date = localDateKey()
    db.upsert('rewardEvents', { id: 'saved-xp', sourceId: 'proof', source: 'resistance', kind: 'earned', xp: 37, coins: 8, date, occurredAt: new Date().toISOString(), metadata: { areaWeights: { [id]: 1 } } })
    db.upsert('focusSessions', { id: 'old-session', areaId: id, date, status: 'completed', mode: 'focus', elapsedSeconds: 600 })
    hud.setPreferences({ timerAreaId: id })
    const before = JSON.stringify(db.list('rewardEvents'))
    const sessions = JSON.stringify(db.list('focusSessions'))
    const workXp = db.getAreaOverview().areas.find((area) => area.id === 'area_work')!.totalXp
    db.archiveWorkspaceRecord('db_areas', id)
    expect(db.isAreaAvailable(id)).toBe(false)
    expect(db.getAreaOverview().areas.some((area) => area.id === id)).toBe(false)
    expect(hud.getPreferences().timerAreaId).toBe('area_work')
    expect(() => db.startFocusSession({ areaId: id })).toThrow('no longer available')
    db.seed('nonexistent-test-doctrine')
    expect(db.isAreaAvailable(id)).toBe(false)
    expect(db.getAreaOverview().areas.find((area) => area.id === 'area_work')!.totalXp).toBe(workXp)
    expect(JSON.stringify(db.list('rewardEvents'))).toBe(before)
    expect(JSON.stringify(db.list('focusSessions'))).toBe(sessions)
    db.restoreTrash('trash_record_db_areas_' + id)
    expect(db.isAreaAvailable(id)).toBe(true)
    expect(db.getAreaOverview().areas.find((area) => area.id === id)!.totalXp).toBe(37)
  })

  it('protects the default Work Area', () => {
    const { db } = setup()
    expect(() => db.archiveWorkspaceRecord('db_areas', 'area_work')).toThrow('default Area')
    expect(db.isAreaAvailable('area_work')).toBe(true)
  })

  it('names linked goals instead of silently changing their Area', () => {
    const { db } = setup()
    db.saveWorkspaceRecord('db_goals', { id: 'training', title: 'Training goal', status: 'Active', target: 1, completionCriteria: 'Done', areaId: ['area_fitness'] })
    expect(() => db.archiveWorkspaceRecord('db_areas', 'area_fitness')).toThrow('Training goal')
    expect(db.isAreaAvailable('area_fitness')).toBe(true)
    expect(db.getWorkspaceRecord('db_goals', 'training')!.areaId).toEqual(['area_fitness'])
  })

  it('protects reward locks and pending completion check-ins', () => {
    const { db } = setup()
    db.upsert('rewardCatalog', { id: 'watch', title: 'Watch', requiredAreaId: 'area_hobby', requiredAreaLevel: 2 })
    expect(() => db.archiveWorkspaceRecord('db_areas', 'area_hobby')).toThrow('Watch')
    db.upsert('focusSessions', { id: 'check-in', areaId: 'area_fitness', status: 'completed', completionReviewPending: true })
    expect(() => db.archiveWorkspaceRecord('db_areas', 'area_fitness')).toThrow('completion check-in')
  })
})

describe('New Goal-owned HUD metrics', () => {
  it('offers JKD in Fitness completion metrics and Tracker settings without opting it into the KPI reward pool', () => {
    const { db, hud } = setup()
    db.saveWorkspaceRecord('db_goals', { id: 'parent', title: 'Outcome', status: 'Active', target: 1, completionCriteria: 'Done' })
    db.saveWorkspaceRecord('db_input_goals', { id: 'fitness-goal', title: 'Training goal', status: 'Active', goalId: 'parent', progressMode: 'average_completion', areaId: 'area_fitness' })
    db.saveWorkspaceRecord('db_metrics', { id: 'jkd', title: 'JKD & Boxing', status: 'Active', valueType: 'number', direction: 'higher_better', aggregation: 'sum', showInDailyScorecard: true, showInTodayOutput: false, inputGoalIds: ['fitness-goal'] })
    db.saveWorkspaceRecord('db_input_goals', { id: 'fitness-goal', metricIds: ['jkd'] })
    hud.setPreferences({ trackerMetricIds: [] })
    const snapshot = hud.getSnapshot()
    expect(snapshot.availableKpis.find((kpi) => kpi.metricId === 'jkd')).toMatchObject({ name: 'JKD & Boxing', editable: true })
    expect(snapshot.areas.find((area) => area.id === 'area_fitness')!.metricIds).toContain('jkd')
    expect([...snapshot.dailyKpis, ...snapshot.weeklyKpis].some((kpi) => kpi.metricId === 'jkd')).toBe(false)
    const pinned = hud.setPreferences({ trackerMetricIds: ['jkd'] })
    expect(pinned.preferences.trackerMetricIds).toContain('jkd')
    expect(db.getWorkspaceRecord('db_metrics', 'jkd')!.showInTodayOutput).toBe(false)
  })
})
