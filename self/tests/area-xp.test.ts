import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { AREA_XP_REPAIR_KEY, buildAreaXpRepair } from '../src/main/area-xp-repair.js'
import type { RewardEvent } from '../src/shared/contracts.js'
import { localDateKey } from '../src/shared/dates.js'

const opened: AppDatabase[] = []
afterEach(() => { for (const db of opened.splice(0)) db.close() })
function setup() {
  const db = new AppDatabase(':memory:')
  opened.push(db)
  db.seed('nonexistent-test-doctrine')
  for (const metric of db.listWorkspaceRecords('db_metrics')) db.saveWorkspaceRecord('db_metrics', { id: metric.id, showInTodayOutput: false })
  const sources = Object.fromEntries(Object.keys(db.getProgressionSettings().sources).map((source) => [source, { enabled: source === 'daily_kpi' || source === 'weekly_kpi', xp: 100, coins: 10 }]))
  db.updateProgressionSettings({ sources })
  return db
}
function metric(db: AppDatabase, id: string, areaId: string, cadence = 'daily', withFloor = true) {
  db.saveWorkspaceRecord('db_metrics', { id, title: id, status: 'Active', valueType: 'number', unit: 'reps', aggregation: 'sum', inputFrequency: cadence, direction: 'higher_better', targetMin: 10, targetMax: 10, showInTodayOutput: true })
  db.saveWorkspaceRecord('db_goals', { id: id + '_goal', title: id + ' goal', status: 'Active', target: 1, completionCriteria: 'Complete it', areaId: [areaId], metricIds: [id] })
  if (withFloor) db.saveWorkspaceRecord('db_floors', { id: id + '_floor', title: id + ' floor', status: 'Active', metricId: id, metricIds: [id], cadence, method: 'rolling_average', currentFloorMethod: 'rolling_average', sampleWindowDays: 14, desiredFloor: 10, confirmedFloor: 0, complianceOperator: '>=', ceilingMethod: 'max', flipRule: 'weekly_average', flipWindowDays: 14, minimumCoverage: 0.1, promotionEvidenceReps: 2, promotionStep: 1, floor1: 0, roof1: 10, activeStage: 0 })
}
const areaXp = (db: AppDatabase, id: string) => db.getAreaOverview().areas.find((area) => area.id === id)!.totalXp
const log = (db: AppDatabase, id: string, value: number) => db.logObservation({ id: 'test_' + id, metricId: id, date: localDateKey(), numericValue: value, source: 'manual' })
const balances = (db: AppDatabase) => db.list('rewardEvents').reduce((sum, event) => ({ xp: sum.xp + Number(event.xp), coins: sum.coins + Number(event.coins) }), { xp: 0, coins: 0 })

describe('KPI Area XP attribution', () => {
  it('resets visible Area XP at every level boundary while retaining lifetime XP', () => {
    const db = setup()
    const date = localDateKey()
    db.upsert('rewardEvents', { id: 'area_boundary', sourceId: 'daily_kpi:boundary', source: 'daily_kpi', kind: 'earned', xp: 700, coins: 0, date, occurredAt: `${date}T10:00:00.000Z`, metadata: { areaWeights: { area_fitness: 1 } } })
    expect(db.getAreaOverview().areas.find((area) => area.id === 'area_fitness')).toMatchObject({ level: 2, currentXp: 0, requiredXp: 700, totalXp: 700 })
    db.upsert('rewardEvents', { id: 'area_after_boundary', sourceId: 'daily_kpi:after-boundary', source: 'daily_kpi', kind: 'earned', xp: 25, coins: 0, date, occurredAt: `${date}T10:01:00.000Z`, metadata: { areaWeights: { area_fitness: 1 } } })
    expect(db.getAreaOverview().areas.find((area) => area.id === 'area_fitness')).toMatchObject({ level: 2, currentXp: 25, requiredXp: 700, totalXp: 725 })
  })
  it.each(['daily', 'weekly'])('inherits the Goal Area through a %s Floor, including undo', (cadence) => {
    const db = setup()
    metric(db, 'training', 'area_fitness', cadence)
    log(db, 'training', 10)
    expect(areaXp(db, 'area_fitness')).toBe(100)
    expect(areaXp(db, 'area_work')).toBe(0)
    expect(balances(db)).toEqual({ xp: 100, coins: 10 })
    const output = db.getOutputSummary(localDateKey())[cadence === 'daily' ? 'todayOutput' : 'weeklyOutput']
    expect(output[0]).toMatchObject({ id: 'training_floor', metricId: 'training', floorId: 'training_floor' })
    log(db, 'training', 0)
    expect(areaXp(db, 'area_fitness')).toBe(0)
    expect(balances(db)).toEqual({ xp: 0, coins: 0 })
  })
  it('does not spread new Fitness XP into Work progress already earned in the same pool', () => {
    const db = setup()
    metric(db, 'work', 'area_work')
    metric(db, 'training', 'area_fitness')
    log(db, 'work', 10)
    expect(areaXp(db, 'area_work')).toBe(50)
    log(db, 'training', 10)
    expect(areaXp(db, 'area_work')).toBe(50)
    expect(areaXp(db, 'area_fitness')).toBe(50)
    log(db, 'training', 0)
    expect(areaXp(db, 'area_work')).toBe(50)
    expect(areaXp(db, 'area_fitness')).toBe(0)
    log(db, 'training', 10)
    expect(balances(db)).toEqual({ xp: 100, coins: 10 })
  })
  it('works without Floors and for renamed custom Areas', () => {
    const db = setup()
    db.saveWorkspaceRecord('db_areas', { id: 'area_reading', title: 'Reading', kind: 'custom', color: '#44872c', status: 'Active', active: true })
    metric(db, 'pages', 'area_reading', 'daily', false)
    log(db, 'pages', 10)
    db.saveWorkspaceRecord('db_areas', { id: 'area_reading', title: 'Learning' })
    expect(areaXp(db, 'area_reading')).toBe(100)
    expect(areaXp(db, 'area_work')).toBe(0)
  })
  it('repairs legacy classification once, preserves the entire reward ledger, and survives reseeding', () => {
    const db = setup()
    metric(db, 'training', 'area_fitness', 'weekly')
    db.deleteSetting(AREA_XP_REPAIR_KEY)
    const date = localDateKey()
    db.upsert('observations', { id: 'old_observation', metricId: 'training', date, numericValue: 10 })
    const entries = [
      { xp: 20, coins: 3, at: '10:00:00.100', proof: '10:00:00.090' },
      { xp: -5, coins: -1, at: '10:01:00.100', proof: '10:01:00.090' }
    ]
    for (const [i, entry] of entries.entries()) {
      db.upsert('auditEvents', { id: 'old_audit_' + i, type: 'entity_upsert', createdAt: date + 'T' + entry.proof + 'Z', detail: { entity: 'observations', id: 'old_observation' } })
      db.upsert('rewardEvents', { id: 'old_reward_' + i, sourceId: 'weekly_kpi:' + date, source: 'weekly_kpi', kind: i ? 'correction' : 'earned', xp: entry.xp, coins: entry.coins, date, occurredAt: date + 'T' + entry.at + 'Z', metadata: { areaWeights: { area_work: 100 } } })
    }
    const before = JSON.stringify(db.list('rewardEvents'))
    const initial = balances(db)
    expect(areaXp(db, 'area_work')).toBe(15)
    db.seed('nonexistent-test-doctrine') // the real startup path runs the repair
    const repair = db.repairLegacyKpiAreaXp()
    expect(Object.keys(repair.overrides)).toHaveLength(2)
    expect(areaXp(db, 'area_fitness')).toBe(15)
    expect(areaXp(db, 'area_work')).toBe(0)
    db.seed('nonexistent-test-doctrine')
    expect(db.repairLegacyKpiAreaXp()).toEqual(repair)
    expect(JSON.stringify(db.list('rewardEvents'))).toBe(before)
    expect(balances(db)).toEqual(initial)
    expect(db.list('auditEvents').filter((row) => row.type === 'area_xp_attribution_repaired')).toHaveLength(2) // empty fresh-install marker + the legacy repair
  })
})

describe('Conservative legacy repair evidence', () => {
  const event = (id: string, metadata = {}): RewardEvent => ({ id, sourceId: 'weekly_kpi:2026-09-04', source: 'weekly_kpi', kind: 'earned', xp: 15, coins: 3, date: '2026-09-06', occurredAt: '2026-09-06T10:00:00.100Z', note: 'KPI pool', metadata })
  it('ignores non-pool derived inputs, but does not guess when two contributing Areas are edited together', () => {
    const observations = [{ id: 'burned', metricId: 'calories_burned', date: '2026-09-06' }, { id: 'deficit', metricId: 'calorie_deficit', date: '2026-09-06' }, { id: 'work', metricId: 'reels', date: '2026-09-06' }]
    const audit = (id: string) => ({ id: 'audit_' + id, type: 'entity_upsert', createdAt: '2026-09-06T10:00:00.090Z', detail: { entity: 'observations', id } })
    const input = { events: [event('old')], observations, audits: [audit('burned'), audit('deficit')], poolMetricIds: { daily_kpi: new Set<string>(), weekly_kpi: new Set(['calorie_deficit', 'reels']) }, resolveMetricArea: (id: string) => id === 'calorie_deficit' ? 'area_fitness' : 'area_work', completedAt: '2026-09-06' }
    expect(buildAreaXpRepair(input).overrides.old?.areaWeights).toEqual({ area_fitness: 1 })
    const ambiguous = buildAreaXpRepair({ ...input, audits: [...input.audits, audit('work')] })
    expect(ambiguous.overrides).toEqual({})
    expect(ambiguous.unresolvedEventIds).toEqual(['old'])
  })
  it('leaves missing history, correctly attributed and v2 rewards untouched', () => {
    const result = buildAreaXpRepair({ events: [event('missing'), event('correct', { areaWeights: { area_fitness: 1 } }), event('new', { areaAttributionVersion: 2, areaWeights: { area_work: 1 } })], observations: [], audits: [], poolMetricIds: { daily_kpi: new Set(), weekly_kpi: new Set() }, resolveMetricArea: () => 'area_fitness', completedAt: '2026-09-06' })
    expect(result.overrides).toEqual({})
    expect(result.unresolvedEventIds).toEqual(['missing'])
  })
})
