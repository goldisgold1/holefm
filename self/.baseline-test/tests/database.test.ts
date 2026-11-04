import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { localDateKey } from '../src/shared/dates.js'
import {
  PRODUCTIVITY_IDENTITY_ID,
  PRODUCTIVITY_IDENTITY_STATEMENT
} from '../src/shared/productivity-identity.js'

type TestResource = {
  directory: string
  database?: AppDatabase
}

const resources: TestResource[] = []

function createDatabase(seed = true): AppDatabase {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-os-'))
  const database = new AppDatabase(join(directory, 'test.sqlite'))
  resources.push({ directory, database })
  if (seed) database.seed(join(directory, 'missing-doctrine'))
  return database
}

function closeNow(database: AppDatabase): void {
  database.close()
  const resource = resources.find((item) => item.database === database)
  if (resource) resource.database = undefined
}

afterEach(() => {
  for (const resource of resources.splice(0)) {
    try {
      resource.database?.close()
    } catch {
      // A failed assertion must not leave the temporary SQLite file locked.
    }
    rmSync(resource.directory, { recursive: true, force: true })
  }
})

describe('AppDatabase retained product contract', () => {
  it('seeds only the retained operating system and its canonical defaults', () => {
    const database = createDatabase()
    const bundle = database.workspaceBundle()
    const databaseIds = bundle.databases.map((item) => item.id)

    expect(database.migrationCount()).toBe(14)
    expect(database.list('metrics').length).toBeGreaterThan(10)
    expect(databaseIds).toEqual(expect.arrayContaining([
      'db_goals',
      'db_input_goals',
      'db_metrics',
      'db_floors',
      'db_identity_votes',
      'db_events',
      'db_resistance',
      'db_drive_vacuum',
      'db_fitness',
      'db_meals',
      'db_time_labels',
      'db_time_sessions'
    ]))
    for (const retired of [
      'db_projects',
      'db_tasks',
      'db_habits',
      'db_workflow',
      'db_missions',
      'db_drift',
      'db_reviews',
      'db_business_metrics',
      'db_sop_library',
      'db_levels',
      'db_rewards',
      'db_game_rules'
    ]) {
      expect(databaseIds).not.toContain(retired)
      expect(database.listWorkspaceRecords(retired)).toEqual([])
    }

    expect(database.getWorkspaceRecord('db_identity_votes', PRODUCTIVITY_IDENTITY_ID)).toMatchObject({
      identityStatement: PRODUCTIVITY_IDENTITY_STATEMENT,
      status: 'Active',
      category: 'productivity',
      adoptionThreshold: 400
    })
    expect(database.getWorkspaceRecord('db_fitness', 'fitness_profile_default')).toMatchObject({
      status: 'Active',
      aiModel: 'gpt-5-mini'
    })
  })

  it('rejects dangling core configuration references and protected deletes', () => {
    const database = createDatabase()
    expect(() =>
      database.upsert('metrics', {
        id: 'metric_invalid_domain',
        domainId: 'missing_domain',
        name: 'Invalid metric',
        unit: 'count',
        valueType: 'number',
        direction: 'higher_better',
        aggregation: 'sum',
        inputFrequency: 'daily',
        requiredForDayClose: false,
        active: true
      })
    ).toThrow(/references missing domains/)
    expect(() => database.remove('domains', 'business')).toThrow(/referenced by/)
  })

  it('proposes and confirms a higher floor after configured evidence', () => {
    const database = createDatabase()
    const floor = database.list('floors')[0]!
    database.upsert('floors', {
      ...floor,
      confirmedFloor: 4,
      promotionEvidenceReps: 5,
      promotionStep: 0.5
    })
    for (let day = 1; day <= 5; day += 1) {
      database.logObservation({
        id: 'promotion_observation_' + day,
        metricId: String(floor.metricId),
        date: '2026-06-' + String(day).padStart(2, '0'),
        numericValue: 5.2,
        booleanValue: null,
        source: 'test'
      })
    }
    const candidate = database.floorPromotionCandidates('2026-06-05')[0]!
    expect(candidate.suggestedFloor).toBe(5.5)
    expect(candidate.reps).toBe(5)
    database.decideFloorPromotion(String(floor.id), candidate.suggestedFloor, true)
    expect(database.get('floors', String(floor.id))?.confirmedFloor).toBe(5.5)
  })

  it('routes weekly output through the custom seven-day execution week', () => {
    const database = createDatabase()
    database.setSetting('execution_week_anchor_v1', '2026-06-16')
    database.saveWorkspaceRecord('db_metrics', { id: 'reels_posted', showInTodayOutput: true })
    database.saveWorkspaceRecord('db_floors', {
      id: 'floor_weekly_output_reels',
      title: 'Weekly output reels',
      status: 'Active',
      metricId: 'reels_posted',
      metricIds: ['reels_posted'],
      cadence: 'weekly',
      method: 'rolling_average',
      currentFloorMethod: 'rolling_average',
      sampleWindowDays: 14,
      desiredFloor: 20,
      confirmedFloor: 0,
      complianceOperator: '>=',
      ceilingMethod: 'max',
      flipRule: 'weekly_average',
      flipWindowDays: 14,
      minimumCoverage: 0.1,
      promotionEvidenceReps: 2,
      promotionStep: 1,
      trackFrom: '2026-06-01',
      trackUntil: '2026-06-30',
      floor1: 0,
      roof1: 20,
      activeStage: 0
    })
    database.logObservation({ id: 'weekly_output_before', metricId: 'reels_posted', date: '2026-06-15', numericValue: 5, booleanValue: null, source: 'test' })
    database.logObservation({ id: 'weekly_output_inside', metricId: 'reels_posted', date: '2026-06-16', numericValue: 15, booleanValue: null, source: 'test' })

    const summary = database.getCommandCenterSummary('2026-06-21')
    expect(summary.todayOutput.some((item) => item.id === 'floor_weekly_output_reels')).toBe(false)
    expect(summary.weeklyOutput.find((item) => item.id === 'floor_weekly_output_reels')).toMatchObject({
      current: 15,
      target: 20,
      completion: 75
    })
  })

  it('logs multiple meal estimates as rows with one canonical daily total', () => {
    const database = createDatabase()
    database.applyMealEstimate('2026-06-17', {
      calories: 1200,
      proteinGrams: 75,
      carbsGrams: 120,
      fatGrams: 35,
      confidence: 0.74,
      meals: [
        { name: 'Breakfast', description: 'eggs and rice', calories: 450, proteinGrams: 30, carbsGrams: 45, fatGrams: 14, confidence: 0.8, items: [], notes: '' },
        { name: 'Lunch', description: 'chicken bowl', calories: 750, proteinGrams: 45, carbsGrams: 75, fatGrams: 21, confidence: 0.7, items: [], notes: '' }
      ],
      items: [],
      notes: 'two meals',
      source: 'openai'
    }, 'Breakfast and lunch prompt')

    const meals = database.listWorkspaceRecords('db_meals')
    const observations = database.list('observations')
    expect(meals).toHaveLength(2)
    expect(observations.find((item) => item.metricId === 'calories_intake' && item.date === '2026-06-17')?.numericValue).toBe(1200)
    expect(observations.find((item) => item.metricId === 'protein_grams' && item.date === '2026-06-17')?.numericValue).toBe(75)
  })

  it('keeps the editable fitness profile authoritative', () => {
    const database = createDatabase()
    const date = '2026-06-17'
    database.saveWorkspaceRecord('db_fitness', {
      ...database.getWorkspaceRecord('db_fitness', 'fitness_profile_default')!,
      sex: 'female',
      heightCm: 170,
      age: 21
    })
    database.logObservation({ id: 'female_weight', metricId: 'body_weight_kg', date, numericValue: 80, booleanValue: null, source: 'test' })
    expect(database.getFitnessSummary(date).bmr).toBe(1596.5)
  })

  it('tracks body fat, shoulder width, and waist while deriving the V-taper ratio', () => {
    const database = createDatabase()
    const date = '2026-06-17'
    for (const metricId of ['body_fat_percent', 'shoulder_width_cm', 'waist_circumference_cm', 'shoulder_width_to_waist_ratio']) {
      database.remove('metrics', metricId)
      database.remove('workspaceRecords', `db_metrics:${metricId}`)
    }
    database.upsert('metrics', { id: 'waist_to_height_ratio', domainId: 'body', name: 'Waist-to-height ratio', unit: 'ratio', valueType: 'number', direction: 'target_range', aggregation: 'last', inputFrequency: 'daily', requiredForDayClose: false, active: true })
    database.saveWorkspaceRecord('db_metrics', { id: 'waist_to_height_ratio', title: 'Waist-to-height ratio', status: 'Active', unit: 'ratio', valueType: 'number', direction: 'target_range', aggregation: 'last', requiredForDayClose: false })
    database.seed('missing-doctrine-directory')
    expect(database.getWorkspaceRecord('db_metrics', 'body_fat_percent')).toMatchObject({ title: 'Body fat', unit: '%' })
    expect(database.getWorkspaceRecord('db_metrics', 'shoulder_width_cm')).toMatchObject({ title: 'Shoulder width', unit: 'cm' })
    expect(database.getWorkspaceRecord('db_metrics', 'waist_circumference_cm')).toMatchObject({ title: 'Waist', unit: 'cm' })
    expect(database.getWorkspaceRecord('db_metrics', 'shoulder_width_to_waist_ratio')).toMatchObject({ title: 'V-taper ratio', unit: 'ratio' })
    expect(database.get('metrics', 'waist_to_height_ratio')).toMatchObject({ active: false, archived: true })
    expect(database.get('workspaceRecords', 'db_metrics:waist_to_height_ratio')).toMatchObject({ archived: true })

    database.logObservation({ id: 'body_fat', metricId: 'body_fat_percent', date, numericValue: 17.2, booleanValue: null, source: 'test' })
    database.logObservation({ id: 'shoulder_width', metricId: 'shoulder_width_cm', date, numericValue: 50, booleanValue: null, source: 'test' })
    database.logObservation({ id: 'waist', metricId: 'waist_circumference_cm', date, numericValue: 82, booleanValue: null, source: 'test' })

    expect(database.getFitnessSummary(date)).toMatchObject({
      bodyFatPercent: 17.2,
      shoulderWidthCm: 50,
      waistCm: 82,
      shoulderWidthToWaistRatio: 0.61
    })
    expect(database.list('observations').find((item) => item.id === `fitness_shoulder_width_to_waist_ratio_${date}`)?.numericValue).toBe(0.61)
  })

  it('casts one identity repetition for ordinary positive metric evidence', () => {
    const database = createDatabase()
    const date = '2026-06-13'
    database.saveWorkspaceRecord('db_metrics', {
      id: 'identity_metric_reps',
      title: 'Identity metric reps',
      status: 'Active',
      valueType: 'number',
      direction: 'higher_better',
      aggregation: 'sum'
    })
    database.saveWorkspaceRecord('db_identity_votes', {
      id: 'positive_metric_identity',
      title: 'I ship output',
      status: 'Active',
      category: 'productivity',
      metricIds: ['identity_metric_reps']
    })
    database.logObservation({ id: 'identity_metric_zero', metricId: 'identity_metric_reps', date, numericValue: 0, booleanValue: null, source: 'test' })
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === 'positive_metric_identity')).toHaveLength(0)
    database.logObservation({ id: 'identity_metric_positive', metricId: 'identity_metric_reps', date, numericValue: 6, booleanValue: null, source: 'test' })
    database.logObservation({ id: 'identity_metric_more_positive', metricId: 'identity_metric_reps', date, numericValue: 10, booleanValue: null, source: 'test' })
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === 'positive_metric_identity')).toHaveLength(1)
  })

  it('casts threshold-based work repetitions without duplicating progression rewards', () => {
    const database = createDatabase()
    const date = '2026-06-13'
    database.saveWorkspaceRecord('db_metrics', {
      id: 'threshold_work_hours',
      title: 'Hours Worked',
      status: 'Active',
      valueType: 'number',
      unit: 'Hours',
      direction: 'higher_better',
      aggregation: 'sum'
    })
    database.saveWorkspaceRecord('db_identity_votes', {
      id: 'threshold_work_identity',
      title: 'I am an executor',
      status: 'Active',
      category: 'productivity',
      metricIds: ['threshold_work_hours'],
      evidenceRules: {
        'metric:threshold_work_hours': { mode: 'threshold', threshold: 50, dailyCap: 6, thresholdUnit: 'minutes' }
      }
    })
    database.logObservation({ id: 'threshold_work_today', metricId: 'threshold_work_hours', date, numericValue: 8, booleanValue: null, source: 'test' })
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === 'threshold_work_identity' && log.completed === true)).toHaveLength(6)
    expect(database.getIdentityRepProgress('threshold_work_identity', date)).toMatchObject({
      todayReps: 6,
      remaining: 0,
      progress: 100
    })
    expect(database.list('rewards').filter((reward) => String(reward.note).includes('I am an executor'))).toHaveLength(0)
  })

  it('reconciles identity assignments immediately and keeps manual correction separate', () => {
    const database = createDatabase()
    const date = localDateKey()
    database.saveWorkspaceRecord('db_metrics', {
      id: 'identity_reconcile_metric',
      title: 'Reconcile metric',
      status: 'Active',
      valueType: 'number',
      direction: 'higher_better',
      aggregation: 'sum'
    })
    database.logObservation({ id: 'identity_reconcile_today', metricId: 'identity_reconcile_metric', date, numericValue: 1, booleanValue: null, source: 'test' })
    database.saveWorkspaceRecord('db_identity_votes', {
      id: 'identity_reconcile_vote',
      title: 'I act on evidence',
      status: 'Active',
      category: 'productivity',
      trackFrom: date,
      metricIds: ['identity_reconcile_metric'],
      repCorrection: 4
    })
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === 'identity_reconcile_vote' && log.completed === true)).toHaveLength(1)
    const linked = database.getWorkspaceRecord('db_identity_votes', 'identity_reconcile_vote')!
    database.saveWorkspaceRecord('db_identity_votes', { ...linked, metricIds: [] })
    expect(database.getWorkspaceRecord('db_identity_votes', 'identity_reconcile_vote')?.metricIds).toEqual([])
    expect(database.getWorkspaceRecord('db_identity_votes', 'identity_reconcile_vote')?.repCorrection).toBe(4)
    database.saveWorkspaceRecord('db_identity_votes', { ...database.getWorkspaceRecord('db_identity_votes', 'identity_reconcile_vote')!, trackFrom: '2026-08-22' })
    expect(database.getWorkspaceRecord('db_identity_votes', 'identity_reconcile_vote')?.repCorrection).toBe(0)
  })

  it('keeps recurring events, reminders, and conflict detection in the retained calendar', () => {
    const database = createDatabase()
    database.saveWorkspaceRecord('db_events', {
      id: 'event_recurring',
      title: 'Recurring focus block',
      status: 'Scheduled',
      scheduledStart: '2026-06-15T09:00:00.000Z',
      scheduledEnd: '2026-06-15T10:00:00.000Z',
      recurrence: 'Daily',
      reminderMinutes: 15
    })
    database.saveWorkspaceRecord('db_events', {
      id: 'event_overlap',
      title: 'Overlapping appointment',
      status: 'Scheduled',
      scheduledStart: '2026-06-16T09:30:00.000Z',
      scheduledEnd: '2026-06-16T10:30:00.000Z',
      recurrence: 'None'
    })

    const items = database.calendarItems('2026-06-15T00:00:00.000Z', '2026-06-18T00:00:00.000Z')
    const recurring = items.filter((item) => item.recordId === 'event_recurring')
    expect(recurring).toHaveLength(3)
    expect(recurring[0]?.reminderMinutes).toBe(15)
    expect(recurring[1]?.conflict).toBe(true)
    expect(items.find((item) => item.recordId === 'event_overlap')?.conflict).toBe(true)
  })

  it('keeps resistance evidence canonical and reverses it when archived', () => {
    const database = createDatabase()
    const resistanceDatabase = database.workspaceBundle().databases.find((item) => item.id === 'db_resistance')!
    expect(resistanceDatabase.properties.map((property) => property.id)).toEqual(expect.arrayContaining([
      'severity',
      'exactThought',
      'twoMinuteAction',
      'defeatedAt',
      'failedAt',
      'mutationId'
    ]))
    const captured = database.quickCapture('resistance', {
      date: '2026-08-20',
      note: 'I want the instant reward instead.',
      resistanceType: 'instant_gratification',
      severity: 'medium'
    })
    expect(database.getWorkspaceRecord('db_resistance', captured.id)).toMatchObject({
      status: 'Observed',
      resistanceType: 'instant_gratification',
      exactThought: 'I want the instant reward instead.',
      defeated: false
    })
    database.archiveWorkspaceRecord('db_resistance', captured.id)
    expect(database.listWorkspaceRecords('db_resistance')).toEqual([])
    expect(database.get('resistanceLogs', captured.id)).toMatchObject({ active: false, archived: true })
  })

  it('migrates an existing Drive Vacuum into the retained Why page', () => {
    const database = createDatabase(false)
    database.upsert('driveVacuums', {
      id: 'legacy_drive_test',
      title: 'Legacy drive map',
      whyChain: 'Freedom\nFamily',
      painIfUnchanged: 'Stay stuck',
      identityAtStake: 'A person who keeps promises',
      nextProof: 'Do the work',
      active: true
    })
    const directory = resources.find((item) => item.database === database)!.directory
    database.seed(join(directory, 'missing-doctrine'))
    expect(database.getWorkspaceRecord('db_drive_vacuum', 'legacy_drive_test')).toMatchObject({
      title: 'Legacy drive map',
      status: 'Active',
      whyChain: 'Freedom\nFamily',
      nextProof: 'Do the work'
    })
  })

  it('repairs a missing custom domain before mirroring existing metrics on startup', () => {
    const database = createDatabase()
    const resource = resources.find((item) => item.database === database)!
    const path = join(resource.directory, 'test.sqlite')
    database.upsert('domains', {
      id: 'custom',
      name: 'Custom',
      description: '',
      color: '#8b7cf6',
      icon: 'circle',
      sortOrder: 6,
      active: true
    })
    database.saveWorkspaceRecord('db_metrics', {
      id: 'custom_metric',
      title: 'Custom metric',
      status: 'Active',
      domainId: 'custom',
      unit: 'count',
      valueType: 'number',
      direction: 'higher_better',
      aggregation: 'sum',
      inputFrequency: 'daily',
      requiredForDayClose: false
    })
    closeNow(database)

    const raw = new DatabaseSync(path)
    raw.prepare('DELETE FROM domain_definitions WHERE id = ?').run('custom')
    raw.close()

    const reopened = new AppDatabase(path)
    resource.database = reopened
    reopened.seed(join(resource.directory, 'missing-doctrine'))
    expect(reopened.get('domains', 'custom')).toMatchObject({ id: 'custom', name: 'Custom', active: true })
    expect(reopened.get('metrics', 'custom_metric')).toMatchObject({ domainId: 'custom', name: 'Custom metric' })
    expect(existsSync(path + '.pre-migration.bak')).toBe(false)
  })

  it('does not write audit events while dashboards and HUD summaries only read', () => {
    const database = createDatabase()
    expect(database.get('domains', 'business'), 'seeded business domain').toBeDefined()
    database.getProgressionSummary()
    const before = database.list('auditEvents').length
    for (let index = 0; index < 5; index += 1) {
      database.getCommandCenterSummary('2026-08-20')
      const commandAudit = database.list('auditEvents')
      expect(commandAudit.length, `command center read ${index + 1}: ${JSON.stringify(commandAudit.at(0))}`).toBe(before)
      database.getProgressionSummary()
      expect(database.list('auditEvents'), `progression read ${index + 1}`).toHaveLength(before)
      database.workspaceBundle()
      expect(database.list('auditEvents'), `workspace read ${index + 1}`).toHaveLength(before)
    }
  })

  it('preserves provider secrets and user records across a reseed', () => {
    const database = createDatabase()
    database.saveSecret('notion_api_key', Buffer.from('encrypted-token'))
    database.saveWorkspaceRecord('db_drive_vacuum', {
      id: 'drive_user_owned',
      title: 'My Why',
      status: 'Active',
      whyChain: 'Freedom\nFamily'
    })
    database.seed(join(tmpdir(), 'missing-doctrine'))
    expect(database.getSecret('notion_api_key')).toBeDefined()
    expect(database.getWorkspaceRecord('db_drive_vacuum', 'drive_user_owned')).toMatchObject({
      whyChain: 'Freedom\nFamily'
    })
  })

  it('compacts a temporary database without changing core records', () => {
    const database = createDatabase()
    const metricCount = database.list('metrics').length
    const identityCount = database.listWorkspaceRecords('db_identity_votes').length
    database.compactDatabase()
    expect(database.list('metrics')).toHaveLength(metricCount)
    expect(database.listWorkspaceRecords('db_identity_votes')).toHaveLength(identityCount)
  })
})
