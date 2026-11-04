import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { HudService } from '../src/main/hud-service.js'
import { localDateKey, EXECUTION_WEEK_ANCHOR_SETTING } from '../src/shared/dates.js'

const resources: Array<{ database: AppDatabase; directory: string }> = []
function setup() {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-morning-'))
  const database = new AppDatabase(join(directory, 'test.sqlite'))
  resources.push({ database, directory })
  database.seed(join(directory, 'no-doctrine'))
  return database
}
function item(database: AppDatabase, id = 'water') {
  return database.saveMorningRoutineItem({ id, title: id, active: true, weekdays: [0, 1, 2, 3, 4, 5, 6], sortOrder: 0 })
}
function totals(database: AppDatabase) {
  return database.list('rewardEvents').filter((event) => event.source === 'morning_routine')
    .reduce((sum, event) => ({ xp: sum.xp + Number(event.xp), coins: sum.coins + Number(event.coins) }), { xp: 0, coins: 0 })
}
afterEach(() => {
  vi.useRealTimers()
  for (const { database, directory } of resources.splice(0)) {
    database.close()
    rmSync(directory, { recursive: true, force: true })
  }
})

describe('Morning routine', () => {
  it('saves recurring items, WHY and snapshots, and starts a fresh local day', () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-09-06T10:00:00'))
    const database = setup()
    item(database)
    database.saveWorkspaceRecord('db_drive_vacuum', { id: 'morning_why', title: 'Why', status: 'Active', whyChain: 'Freedom\nFamily' })
    const today = localDateKey()
    expect(database.getMorningRoutine().whyLines).toEqual(['Freedom', 'Family'])
    expect(database.getMorningRoutine().checks).toHaveLength(1)
    database.setMorningRoutineCheck({ itemId: 'water', date: today, completed: true })
    vi.setSystemTime(new Date('2026-09-07T00:01:00'))
    expect(database.getMorningRoutine().checks[0]?.completed).toBe(false)
    expect(database.getMorningRoutine(today).checks[0]?.completed).toBe(true)
    expect(() => database.setMorningRoutineCheck({ itemId: 'water', date: today, completed: false })).toThrow(/day changed/)
    database.removeMorningRoutineItem('water')
    expect(database.getMorningRoutine().items).toHaveLength(0)
    expect(database.getMorningRoutine(today).checks[0]?.title).toBe('water')
    expect(totals(database)).toEqual({ xp: 5, coins: 1 })
  })

  it('awards once, reverses unchecks and applies edited rates only to future evidence', () => {
    const database = setup()
    item(database); item(database, 'walk')
    const date = localDateKey()
    const toggle = (completed: boolean) => database.setMorningRoutineCheck({ itemId: 'water', date, completed })
    toggle(true); toggle(true)
    expect(totals(database)).toEqual({ xp: 5, coins: 1 })
    database.updateProgressionSettings({ sources: { morning_routine: { xp: 50, coins: 10 } } })
    toggle(false)
    expect(totals(database)).toEqual({ xp: 0, coins: 0 })
    toggle(true); toggle(true)
    expect(totals(database)).toEqual({ xp: 5, coins: 1 })
    database.setMorningRoutineCheck({ itemId: 'walk', date, completed: true })
    expect(totals(database)).toEqual({ xp: 55, coins: 11 })
    expect(database.getAreaOverview().areas.find((area) => area.id === 'area_work')?.totalXp).toBe(0)
  })

  it('logs resistance without touching timers, resolves with evidence and reverses a mistaken check', () => {
    const database = setup()
    item(database)
    const date = localDateKey()
    const result = database.feelMorningRoutineResistance({ itemId: 'water', date, thought: 'Want to stay in bed' })
    const resistanceId = result.checks[0]!.resistanceId!
    expect(database.list('focusSessions')).toHaveLength(0)
    expect(totals(database)).toEqual({ xp: 0, coins: 0 })
    database.setMorningRoutineCheck({ itemId: 'water', date, completed: true })
    expect(database.getWorkspaceRecord('db_resistance', resistanceId)?.defeated).toBe(true)
    database.setMorningRoutineCheck({ itemId: 'water', date, completed: false })
    expect(database.getWorkspaceRecord('db_resistance', resistanceId)?.defeated).toBe(false)
    expect(totals(database)).toEqual({ xp: 0, coins: 0 })
  })

  it('honors recurring days, pause, reward limits and disabled rewards', () => {
    const database = setup()
    const original = item(database)
    const today = localDateKey()
    database.saveMorningRoutineItem({ ...original, weekdays: [(new Date().getDay() + 1) % 7] })
    expect(() => database.setMorningRoutineCheck({ itemId: original.id, date: today, completed: true })).toThrow(/not scheduled/)
    database.saveMorningRoutineItem(original)
    item(database, 'walk')
    database.updateProgressionSettings({ sources: { morning_routine: { limit: 1 } } })
    database.setMorningRoutineCheck({ itemId: 'water', date: today, completed: true })
    database.setMorningRoutineCheck({ itemId: 'walk', date: today, completed: true })
    expect(totals(database)).toEqual({ xp: 5, coins: 1 })
    database.updateProgressionSettings({ sources: { morning_routine: { enabled: false } } })
    item(database, 'read')
    database.setMorningRoutineCheck({ itemId: 'read', date: today, completed: true })
    expect(totals(database)).toEqual({ xp: 5, coins: 1 })
  })
})

describe('Area and deleted metric regression fixes', () => {
  it.each([{ areaId: 'area_fitness' }, { areaId: ['area_fitness'] }, { areaId: [{ id: 'area_fitness' }] }])('inherits Fitness from relation format %j', ({ areaId }) => {
    const database = setup()
    database.saveWorkspaceRecord('db_goals', { id: 'fitness_parent', title: 'Fitness parent', target: 1, completionCriteria: 'Train', status: 'Active', areaId })
    database.saveWorkspaceRecord('db_input_goals', { id: 'fitness_input', title: 'Training', status: 'Active', goalId: ['fitness_parent'], progressMode: 'average_completion', weight: 1, metricIds: ['reels_posted'] })
    expect(database.resolveAreaId('db_input_goals', 'fitness_input')).toBe('area_fitness')
    expect(database.resolveAreaId('db_metrics', 'reels_posted')).toBe('area_fitness')
    expect(database.getAreaOverview().areas.find((area) => area.id === 'area_fitness')?.metricIds).toContain('reels_posted')
  })

  it('unlinks deleted metrics from both goal kinds and repairs old stale links on startup', () => {
    const database = setup()
    database.saveWorkspaceRecord('db_goals', { id: 'parent', title: 'Parent', target: 1, completionCriteria: 'Ship', metricIds: ['reels_posted'], status: 'Active' })
    database.saveWorkspaceRecord('db_input_goals', { id: 'input', title: 'Input', goalId: 'parent', progressMode: 'average_completion', weight: 1, metricIds: ['reels_posted'], status: 'Active' })
    database.archiveWorkspaceRecord('db_metrics', 'reels_posted')
    expect(database.getWorkspaceRecord('db_goals', 'parent')?.metricIds).toEqual([])
    expect(database.getWorkspaceRecord('db_input_goals', 'input')?.metricIds).toEqual([])
    database.saveWorkspaceRecord('db_input_goals', { id: 'old_input', title: 'Old', goalId: 'parent', progressMode: 'average_completion', weight: 1, metricIds: [], status: 'Active' })
    const wrapper = database.get('workspaceRecords', 'db_input_goals:old_input')!
    database.upsert('workspaceRecords', { ...wrapper, values: { ...(wrapper.values as object), metricIds: ['nonexistent_deleted_metric'] } })
    database.seed('missing-doctrine')
    expect(database.getWorkspaceRecord('db_input_goals', 'old_input')?.metricIds).toEqual([])
  })

  it('exposes weekly identity reps and real per-metric repeat rules', () => {
    const database = setup()
    const date = localDateKey()
    database.setSetting(EXECUTION_WEEK_ANCHOR_SETTING, date)
    database.saveWorkspaceRecord('db_identity_votes', {
      id: 'routine_identity', title: 'Creator', status: 'Active', metricIds: ['reels_posted'],
      evidenceRules: { 'metric:reels_posted': { mode: 'threshold', threshold: 2, dailyCap: 3, thresholdUnit: 'source' } }
    })
    database.logObservation({ id: 'reels_today', metricId: 'reels_posted', date, numericValue: 4, source: 'manual' })
    const hud = new HudService(database)
    const identity = hud.getSnapshot().identities.find((entry) => entry.id === 'routine_identity')
    expect(identity).toMatchObject({ todayReps: 2, weekReps: 2 })
    expect(identity?.inputs?.[0]).toMatchObject({ dailyCap: 3, todayReps: 2, weekReps: 2, current: 4 })
    expect(identity?.inputs?.[0]?.rule).toContain('1 rep / 2')
    database.archiveWorkspaceRecord('db_metrics', 'reels_posted')
    expect(database.getIdentityHudInputs('routine_identity', date)).toEqual([])
  })
})
