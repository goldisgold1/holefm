import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { HudService } from '../src/main/hud-service.js'
import { EXECUTION_WEEK_ANCHOR_SETTING } from '../src/shared/dates.js'
import { PRODUCTIVITY_IDENTITY_ID, PRODUCTIVITY_IDENTITY_STATEMENT } from '../src/shared/productivity-identity.js'

const directories: string[] = []
const fixedNow = new Date('2026-08-20T05:00:00.000Z')

function setup(): { database: AppDatabase; hud: HudService } {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-hud-'))
  directories.push(directory)
  const database = new AppDatabase(join(directory, 'test.sqlite'))
  database.seed(join(directory, 'missing-doctrine'))
  return { database, hud: new HudService(database, { now: () => fixedNow }) }
}

function seedInputGoals(database: AppDatabase): void {
  database.saveWorkspaceRecord('db_goals', {
    id: 'goal_pin_parent',
    title: 'Pinned input parent',
    status: 'Active',
    target: 1,
    completionCriteria: 'Configure the HUD inputs'
  })
  for (let index = 1; index <= 7; index += 1) {
    database.saveWorkspaceRecord('db_input_goals', {
      id: `input_pin_${index}`,
      title: `Input pin ${index}`,
      status: index === 7 ? 'Paused' : 'Active',
      goalId: 'goal_pin_parent',
      progressMode: 'average_completion',
      weight: index
    })
  }
}

afterEach(() => {
  for (const directory of directories.splice(0)) rmSync(directory, { recursive: true, force: true })
})

describe('HudService', () => {
  it('exposes the same custom execution-week position used by Weekly Output', () => {
    const { database, hud } = setup()
    database.setSetting(EXECUTION_WEEK_ANCHOR_SETTING, '2026-08-18')

    expect(hud.getSnapshot().executionWeek).toEqual({
      startDate: '2026-08-18',
      endDate: '2026-08-24',
      day: 3,
      daysLeft: 4
    })
    database.close()
  })

  it('updates numeric and boolean KPIs idempotently', () => {
    const { database, hud } = setup()
    hud.setPreferences({ pinnedDailyMetricIds: ['reels_posted', 'chats_checked'] })
    hud.setMetric({ metricId: 'reels_posted', operation: 'set', value: 2, mutationId: 'set-reels' })
    hud.setMetric({ metricId: 'reels_posted', operation: 'set', value: 99, mutationId: 'set-reels' })
    hud.setMetric({ metricId: 'reels_posted', operation: 'increment', value: 1, mutationId: 'increment-reels' })
    hud.setMetric({ metricId: 'chats_checked', operation: 'toggle', mutationId: 'toggle-chat' })

    const snapshot = hud.getSnapshot()
    expect(snapshot.availableKpis.find((item) => item.metricId === 'reels_posted')?.todayValue).toBe(3)
    expect(snapshot.availableKpis.find((item) => item.metricId === 'chats_checked')?.todayValue).toBe(true)
    expect(database.list('observations').filter((item) => item.metricId === 'reels_posted')).toHaveLength(1)
    database.close()
  })

  it('logs the built-in fitness tracker through the HUD and refreshes derived fitness values', () => {
    const { database, hud } = setup()
    const fitnessInputs = [
      ['body_weight_kg', 72],
      ['fitness_steps', 5000],
      ['calories_intake', 2000],
      ['calories_burned', 300],
      ['protein_grams', 140]
    ] as const

    for (const [metricId, value] of fitnessInputs) {
      hud.setMetric({ metricId, operation: 'set', value, mutationId: `fitness-${metricId}` })
    }
    hud.setMetric({ metricId: 'workout_done', operation: 'set', value: 1, mutationId: 'fitness-workout' })

    const snapshot = hud.getSnapshot()
    expect(snapshot.fitness).toMatchObject({
      weightKg: 72,
      steps: 5000,
      calories: 2000,
      burned: 300,
      protein: 140,
      bmr: 1682.5,
      neat: 450,
      deficit: 632.5,
      missingInputs: []
    })
    expect(snapshot.availableKpis.find((item) => item.metricId === 'workout_done')?.todayValue).toBe(true)
    database.close()
  })

  it('exposes active Input Goals directly and never falls back to their outcome goal', () => {
    const { database, hud } = setup()
    database.saveWorkspaceRecord('db_goals', {
      id: 'goal_hud_test',
      title: 'Publish ten reels',
      status: 'Active',
      priority: 'Primary',
      baseline: 0,
      target: 10,
      metricId: 'reels_posted',
      completionCriteria: 'Ten published reels'
    })
    database.saveWorkspaceRecord('db_input_goals', {
      id: 'input_hud_test',
      title: 'Reels produced',
      status: 'Active',
      goalId: 'goal_hud_test',
      metricIds: ['reels_posted'],
      progressMode: 'average_completion',
      sourceTargets: { 'metric:reels_posted': 10 },
      weight: 2,
      endDate: '2026-08-30'
    })
    database.saveWorkspaceRecord('db_input_goals', {
      id: 'input_hud_paused',
      title: 'Paused input',
      status: 'Paused',
      goalId: 'goal_hud_test',
      metricIds: ['reels_posted'],
      sourceTargets: { 'metric:reels_posted': 1 },
      progressMode: 'average_completion'
    })
    database.logObservation({
      id: 'reels_hud_test',
      metricId: 'reels_posted',
      date: '2026-08-20',
      numericValue: 5,
      booleanValue: null,
      source: 'test'
    })

    const snapshot = hud.getSnapshot()
    expect(snapshot.goals.map((item) => item.id)).toEqual(['input_hud_test'])
    const inputGoal = snapshot.goals[0]!
    expect(inputGoal.title).toBe('Reels produced')
    expect(inputGoal.inputCompletion).toBe(50)
    expect(hud.getUniversalTargetCompletion('input_goal', 'input_hud_test')).toBe(inputGoal.inputCompletion)
    hud.invalidate()
    expect(hud.getUniversalTargetCompletion('input_goal', 'input_hud_test')).toBe(inputGoal.inputCompletion)
    expect(hud.getUniversalTargetCompletion('daily_kpi', 'reels_posted')).toBe(
      snapshot.availableKpis.find((item) => item.metricId === 'reels_posted' && item.cadence === 'daily')?.completion
    )
    expect(inputGoal.outcomeCompletion).toBeNull()
    expect(inputGoal.inputSummary).toContain('5/10')
    expect(inputGoal.drivers).toEqual(expect.arrayContaining([
      expect.objectContaining({ id: 'reels_posted', current: 5, target: 10 })
    ]))
    expect(inputGoal).toMatchObject({ deadline: '2026-08-30', daysLeft: 10 })
    expect(snapshot.universalGodMode).toEqual({ active: false, nonFocusLabelIds: [] })
    expect(snapshot.goals.some((item) => item.id === 'goal_hud_test')).toBe(false)
    database.close()
  })

  it('does not surface an outcome goal when no active Input Goals exist', () => {
    const { database, hud } = setup()
    database.saveWorkspaceRecord('db_goals', {
      id: 'outcome_only',
      title: 'Outcome only',
      status: 'Active',
      target: 100,
      metricId: 'reels_posted',
      completionCriteria: 'Reach the configured outcome'
    })

    expect(hud.getSnapshot().goals).toEqual([])
    database.close()
  })

  it('persists ordered Input Goal pins and caps, deduplicates, and sanitizes them', () => {
    const { database, hud } = setup()
    seedInputGoals(database)

    const initial = hud.getSnapshot()
    expect(initial.preferences.pinnedInputGoalIds).toEqual(initial.goals.slice(0, 5).map((goal) => goal.id))

    const updated = hud.setPreferences({
      pinnedInputGoalIds: [
        'input_pin_4',
        'input_pin_2',
        'input_pin_4',
        'unknown_input',
        'input_pin_1',
        'input_pin_3',
        'input_pin_5',
        'input_pin_6',
        'input_pin_7'
      ]
    })
    expect(updated.preferences.pinnedInputGoalIds).toEqual([
      'input_pin_4',
      'input_pin_2',
      'input_pin_1',
      'input_pin_3',
      'input_pin_5'
    ])
    expect(updated.goals.map((goal) => goal.id)).toEqual([
      'input_pin_6',
      'input_pin_5',
      'input_pin_4',
      'input_pin_3',
      'input_pin_2',
      'input_pin_1'
    ])

    const stored = JSON.parse(database.getSetting('hud_preferences_v1') ?? '{}') as { pinnedInputGoalIds?: string[] }
    expect(stored.pinnedInputGoalIds).toEqual(updated.preferences.pinnedInputGoalIds)
    const restored = new HudService(database, { now: () => fixedNow }).getSnapshot()
    expect(restored.preferences.pinnedInputGoalIds).toEqual(updated.preferences.pinnedInputGoalIds)

    database.saveWorkspaceRecord('db_input_goals', {
      ...database.getWorkspaceRecord('db_input_goals', 'input_pin_2')!,
      status: 'Paused'
    })
    hud.invalidate() // The production IPC broadcasts this invalidation after edits.
    const sanitized = hud.getSnapshot()
    expect(sanitized.preferences.pinnedInputGoalIds).toEqual(['input_pin_4', 'input_pin_1', 'input_pin_3', 'input_pin_5'])
    expect(sanitized.goals.some((goal) => goal.id === 'input_pin_6')).toBe(true)
    database.close()
  })

  it('loads legacy preferences with default display scales', () => {
    const { database, hud } = setup()
    database.setSetting('hud_preferences_v1', JSON.stringify({
      mode: 'compact',
      pinnedDailyMetricIds: [],
      pinnedWeeklyMetricIds: [],
      pinnedInputGoalIds: [],
      timerMode: 'production'
    }))

    expect(hud.getSnapshot().preferences).toMatchObject({
      mode: 'compact',
      timerMode: 'production',
      trackerMetricIds: expect.arrayContaining(['reels_posted']),
      workTodayMetricId: expect.any(String),
      resistanceIdentityVoteId: PRODUCTIVITY_IDENTITY_ID,
      showGoalWarnings: true,
      showGoalMetrics: true,
      rewardSoundsEnabled: true,
      dayStartTime: '06:00',
      dayEndTime: '23:00',
      fontScale: 1,
      windowScale: 1
    })
    database.close()
  })

  it('persists independent goal warning and metric visibility settings', () => {
    const { database, hud } = setup()

    const updated = hud.setPreferences({ showGoalWarnings: false, showGoalMetrics: false })
    expect(updated.preferences).toMatchObject({ showGoalWarnings: false, showGoalMetrics: false })

    const restored = new HudService(database, { now: () => fixedNow }).getSnapshot()
    expect(restored.preferences).toMatchObject({ showGoalWarnings: false, showGoalMetrics: false })
    database.close()
  })

  it('persists the combined XP and Coin reward sound preference', () => {
    const { database, hud } = setup()

    const updated = hud.setPreferences({ rewardSoundsEnabled: false })
    expect(updated.preferences.rewardSoundsEnabled).toBe(false)

    const restored = new HudService(database, { now: () => fixedNow }).getSnapshot()
    expect(restored.preferences.rewardSoundsEnabled).toBe(false)
    database.close()
  })

  it('keeps dashboard Output KPIs independent from Tracker selections', () => {
    const { database, hud } = setup()
    database.saveWorkspaceRecord('db_metrics', { id: 'reels_posted', showInTodayOutput: true })
    database.saveWorkspaceRecord('db_metrics', { id: 'chats_checked', showInTodayOutput: false })
    hud.setPreferences({ trackerMetricIds: ['chats_checked'] })

    const snapshot = hud.getSnapshot()
    expect(snapshot.dailyKpis.map((kpi) => kpi.metricId)).toContain('reels_posted')
    expect(snapshot.dailyKpis.map((kpi) => kpi.metricId)).not.toContain('chats_checked')
    expect(snapshot.preferences.trackerMetricIds).toEqual(['chats_checked'])
    database.close()
  })

  it('mirrors dashboard Today and Weekly Output exactly when one metric has both cadences', () => {
    const { database, hud } = setup()
    database.setSetting(EXECUTION_WEEK_ANCHOR_SETTING, '2026-08-18')
    database.saveWorkspaceRecord('db_metrics', { id: 'calorie_deficit', showInTodayOutput: true, aggregation: 'sum' })
    database.saveWorkspaceRecord('db_metrics', { id: 'workout_done', showInTodayOutput: true })
    const floorTemplate = database.exportPreset().floors.find((floor) => floor.id === 'floor_reels')!
    database.upsert('floors', {
      ...floorTemplate,
      id: 'calorie_deficit_weekly_sync',
      metricId: 'calorie_deficit',
      metricIds: ['calorie_deficit'],
      habitIds: [],
      name: 'Weekly calorie deficit',
      cadence: 'weekly',
      trackFrom: '2026-08-18',
      // Historical floor-training bounds must not suppress a still-active live Output KPI.
      trackUntil: '2026-08-01',
      desiredFloor: 6_000,
      confirmedFloor: 6_000,
      stages: [{ floor: 6_000, roof: 6_000 }],
      activeStage: 0,
      active: true
    })
    database.upsert('floors', {
      ...floorTemplate,
      id: 'workout_weekly_sync',
      metricId: 'workout_done',
      metricIds: ['workout_done'],
      habitIds: [],
      name: 'Workout',
      cadence: 'weekly',
      trackFrom: '2026-07-01',
      trackUntil: '2026-08-01',
      desiredFloor: 5,
      confirmedFloor: 5,
      stages: [{ floor: 5, roof: 5 }],
      activeStage: 0,
      active: true
    })
    database.logObservation({ id: 'deficit_aug_18', metricId: 'calorie_deficit', date: '2026-08-18', numericValue: 487.5, booleanValue: null, textValue: null, source: 'test' })
    database.logObservation({ id: 'deficit_aug_19', metricId: 'calorie_deficit', date: '2026-08-19', numericValue: 12.5, booleanValue: null, textValue: null, source: 'test' })
    database.logObservation({ id: 'workout_aug_20', metricId: 'workout_done', date: '2026-08-20', numericValue: null, booleanValue: true, textValue: null, source: 'test' })

    const dashboard = database.getCommandCenterSummary('2026-08-20')
    const snapshot = hud.getSnapshot()
    expect(snapshot.dailyKpis.map((kpi) => ({ id: kpi.sourceId, name: kpi.name, current: kpi.periodValue, target: kpi.target, completion: kpi.completion })))
      .toEqual(dashboard.todayOutput.map((item) => ({ id: item.id, name: item.name, current: item.current, target: item.target, completion: item.completion })))
    expect(snapshot.weeklyKpis.map((kpi) => ({ id: kpi.sourceId, name: kpi.name, current: kpi.periodValue, target: kpi.target, completion: kpi.completion })))
      .toEqual(dashboard.weeklyOutput.map((item) => ({ id: item.id, name: item.name, current: item.current, target: item.target, completion: item.completion })))
    expect(snapshot.weeklyKpis.find((kpi) => kpi.sourceId === 'calorie_deficit_weekly_sync')).toMatchObject({ periodValue: 500, target: 6_000 })
    expect(snapshot.weeklyKpis.find((kpi) => kpi.sourceId === 'workout_weekly_sync')).toMatchObject({ periodValue: 1, target: 5 })
    expect(snapshot.scores).toEqual({ today: dashboard.scores.todayOutputCompletion, week: dashboard.scores.weeklyOutputCompletion })
    database.close()
  })

  it('keeps Tracker selection independent from Today and Weekly Output pins', () => {
    const { database, hud } = setup()
    const updated = hud.setPreferences({
      pinnedDailyMetricIds: ['reels_posted'],
      pinnedWeeklyMetricIds: [],
      trackerMetricIds: ['chats_checked', 'calorie_deficit', 'chats_checked']
    })

    expect(updated.preferences.pinnedDailyMetricIds).toEqual(['reels_posted'])
    expect(updated.preferences.pinnedWeeklyMetricIds).toEqual([])
    expect(updated.preferences.trackerMetricIds).toEqual(['chats_checked'])
    database.close()
  })

  it('persists every selected Tracker KPI without a ten-item cap', () => {
    const { database, hud } = setup()
    const selectableIds = hud.getSnapshot().preferences.trackerMetricIds
    expect(selectableIds.length).toBeGreaterThan(10)

    const reordered = [...selectableIds].reverse()
    const updated = hud.setPreferences({ trackerMetricIds: reordered })
    expect(updated.preferences.trackerMetricIds).toEqual(reordered)

    const restored = new HudService(database, { now: () => fixedNow }).getSnapshot()
    expect(restored.preferences.trackerMetricIds).toEqual(reordered)
    database.close()
  })

  it('persists canonical start and end times and restores them independently', () => {
    const { database, hud } = setup()

    const updated = hud.setPreferences({ dayStartTime: '07:30', dayEndTime: '22:15' })
    expect(updated.preferences).toMatchObject({ dayStartTime: '07:30', dayEndTime: '22:15' })

    const stored = JSON.parse(database.getSetting('hud_preferences_v1') ?? '{}') as Record<string, unknown>
    expect(stored).toMatchObject({ dayStartTime: '07:30', dayEndTime: '22:15' })

    const restored = new HudService(database, { now: () => fixedNow }).getSnapshot()
    expect(restored.preferences).toMatchObject({ dayStartTime: '07:30', dayEndTime: '22:15' })

    const invalidPatch = hud.setPreferences({ dayStartTime: '7:30', dayEndTime: '24:00' })
    expect(invalidPatch.preferences).toMatchObject({ dayStartTime: '07:30', dayEndTime: '22:15' })

    database.setSetting('hud_preferences_v1', JSON.stringify({
      ...stored,
      dayStartTime: 'not-a-time',
      dayEndTime: '99:99'
    }))
    const sanitized = new HudService(database, { now: () => fixedNow }).getSnapshot()
    expect(sanitized.preferences).toMatchObject({ dayStartTime: '06:00', dayEndTime: '23:00' })
    database.close()
  })

  it('persists four-mode HUD preferences with clamped 0.05 display scales', () => {
    const { database, hud } = setup()

    const rounded = hud.setPreferences({ mode: 'goals', fontScale: 1.23, windowScale: 1.32 })
    expect(rounded.preferences).toMatchObject({ mode: 'goals', fontScale: 1.25, windowScale: 1.3 })

    const clamped = hud.setPreferences({ mode: 'kpis', fontScale: 0.2, windowScale: 2 })
    expect(clamped.preferences).toMatchObject({ mode: 'kpis', fontScale: 0.8, windowScale: 1.35 })

    const invalid = hud.setPreferences({ fontScale: Number.NaN, windowScale: Number.POSITIVE_INFINITY })
    expect(invalid.preferences).toMatchObject({ mode: 'kpis', fontScale: 0.8, windowScale: 1.35 })

    const stored = JSON.parse(database.getSetting('hud_preferences_v1') ?? '{}') as Record<string, unknown>
    expect(stored).toMatchObject({ mode: 'kpis', fontScale: 0.8, windowScale: 1.35 })
    const restored = new HudService(database, { now: () => fixedNow }).getSnapshot()
    expect(restored.preferences).toMatchObject({ mode: 'kpis', fontScale: 0.8, windowScale: 1.35 })
    database.close()
  })

  it('exposes the active Drive Vacuum and converts a failed resistance encounter into one idempotent victory', () => {
    const { database, hud } = setup()
    seedInputGoals(database)
    database.saveWorkspaceRecord('db_metrics', {
      id: 'resistance_metric',
      title: 'Resistance reps',
      status: 'Active',
      unit: 'reps',
      valueType: 'number',
      direction: 'higher_better',
      aggregation: 'sum',
      inputGoalIds: ['input_pin_1']
    })
    database.saveWorkspaceRecord('db_drive_vacuum', {
      id: 'drive_hud_test',
      title: 'Freedom, family, impact',
      status: 'Active',
      whyChain: 'Build freedom\nProtect my family',
      painIfUnchanged: 'Another year of drift',
      identityAtStake: 'I am the operator who ships',
      nextProof: 'Start the resisted work'
    })

    expect(hud.getSnapshot().resistance).toEqual({
      driveVacuum: {
        id: 'drive_hud_test',
        title: 'Freedom, family, impact',
        whyLines: ['Build freedom', 'Protect my family'],
        painIfUnchanged: 'Another year of drift',
        identityAtStake: 'I am the operator who ships',
        nextProof: 'Start the resisted work'
      },
      defeatedToday: 0,
      analytics: {
        loggedToday: 0,
        loggedWeek: 0,
        loggedMonth: 0,
        loggedTotal: 0,
        overcameToday: 0,
        overcameWeek: 0,
        overcameMonth: 0,
        overcameTotal: 0,
        failedToday: 0,
        failedWeek: 0,
        failedMonth: 0,
        failedTotal: 0,
        overcomeRate: 0,
        averageWorkAfterResistanceSeconds: 0,
        workAfterResistanceSamples: 0
      }
    })

    const first = hud.defeatResistance({
      thought: 'I want to research instead of ship.',
      resistanceType: 'research',
      whatNeedsDone: 'Ship the first usable draft.',
      inputGoalId: 'input_pin_1',
      metricIds: ['resistance_metric'],
      twoMinuteAction: 'Open the draft and write the first line.',
      startOptions: { targetMinutes: 5, mode: 'focus' },
      mutationId: 'resistance-victory-1'
    })
    const sessionId = first.focusSessionId
    expect(first.snapshot.focus.active).toMatchObject({ id: sessionId, status: 'running', targetMinutes: 5 })
    expect(first.snapshot.resistance.analytics).toMatchObject({ loggedToday: 1, failedToday: 1, overcameToday: 0, overcomeRate: 0 })
    expect(database.listWorkspaceRecords('db_resistance')).toEqual(expect.arrayContaining([
      expect.objectContaining({
        status: 'Failed',
        resistanceType: 'research',
        defeated: false,
        failed: true,
        exactThought: 'I want to research instead of ship.',
        whatNeedsDone: 'Ship the first usable draft.',
        inputGoalId: 'input_pin_1',
        metricIds: ['resistance_metric'],
        twoMinuteAction: 'Open the draft and write the first line.',
        focusSessionId: sessionId,
        mutationId: 'resistance-victory-1'
      })
    ]))

    const duplicate = hud.defeatResistance({
      thought: 'This duplicate must not create another victory.',
      resistanceType: 'doubt',
      whatNeedsDone: 'Do not duplicate.',
      inputGoalId: 'input_pin_1',
      metricIds: ['resistance_metric'],
      twoMinuteAction: 'Keep the original rep.',
      mutationId: 'resistance-victory-1'
    })
    expect(duplicate.resistanceId).toBe(first.resistanceId)
    expect(database.listWorkspaceRecords('db_resistance')).toHaveLength(1)

    expect(() => hud.defeatResistance({
      thought: 'I will fake the metric link.',
      resistanceType: 'uncertainty',
      whatNeedsDone: 'Validate metric ownership.',
      inputGoalId: 'input_pin_1',
      metricIds: ['calorie_deficit'],
      twoMinuteAction: 'Try the invalid metric.',
      mutationId: 'resistance-invalid-metric'
    })).toThrow('Choose metrics linked to the selected Input Goal')

    const won = hud.continueResistance({ resistanceId: first.resistanceId, mutationId: 'resistance-victory-done-1' })
    expect(won.focus.active).toMatchObject({ id: sessionId, status: 'running' })
    expect(won.resistance.analytics).toMatchObject({ loggedToday: 1, failedToday: 0, overcameToday: 1, overcomeRate: 100 })
    expect(database.getWorkspaceRecord('db_resistance', first.resistanceId)).toMatchObject({ status: 'Resolved', failed: false, defeated: true, resolved: true })
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === PRODUCTIVITY_IDENTITY_ID)).toHaveLength(1)

    expect(() => hud.defeatResistance({
      thought: '   ',
      resistanceType: 'uncertainty',
      whatNeedsDone: 'Something',
      inputGoalId: 'input_pin_1',
      metricIds: [],
      twoMinuteAction: 'Start it',
      mutationId: 'resistance-invalid'
    })).toThrow('Name the exact resistance thought')
    expect(database.listWorkspaceRecords('db_resistance')).toHaveLength(1)
    database.archiveWorkspaceRecord('db_resistance', first.resistanceId)
    hud.invalidate()
    expect(hud.getSnapshot().resistance.analytics).toMatchObject({ loggedToday: 0, failedToday: 0, overcameToday: 0, overcomeRate: 0 })
    expect(database.listWorkspaceRecords('db_resistance')).toHaveLength(0)
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === PRODUCTIVITY_IDENTITY_ID && log.completed === true)).toHaveLength(0)
    database.close()
  })

  it('switches an existing Work session to a Fitness stopwatch when resistance serves a Fitness goal', () => {
    const { database, hud } = setup()
    database.saveWorkspaceRecord('db_goals', { id: 'goal_fitness', title: 'Build an athletic body', status: 'Active', areaId: 'area_fitness', target: 1, completionCriteria: 'Complete the fitness input goal' })
    database.saveWorkspaceRecord('db_metrics', { id: 'metric_fitness_reps', title: 'Training reps', status: 'Active', unit: 'reps', valueType: 'number', direction: 'higher_better', aggregation: 'sum' })
    database.saveWorkspaceRecord('db_input_goals', {
      id: 'input_fitness',
      title: 'Train consistently',
      status: 'Active',
      goalId: 'goal_fitness',
      metricIds: ['metric_fitness_reps'],
      progressMode: 'average_completion'
    })
    const work = database.startFocusSession({ title: 'Existing Work timer', areaId: 'area_work', mode: 'focus' })
    const workSessionId = String(work.active?.id)

    const result = hud.defeatResistance({
      thought: 'I do not feel like training.',
      resistanceType: 'procrastination',
      whatNeedsDone: 'Start the first set.',
      inputGoalId: 'input_fitness',
      metricIds: ['metric_fitness_reps'],
      twoMinuteAction: 'Do the warm-up set.',
      startOptions: { targetMinutes: 50, mode: 'focus', timerStyle: 'countdown' },
      mutationId: 'fitness-resistance-switch'
    })

    expect(database.get('focusSessions', workSessionId)).toMatchObject({ status: 'stopped', areaId: 'area_work' })
    expect(result.snapshot.focus.active).toMatchObject({ id: result.focusSessionId, status: 'running', areaId: 'area_fitness', timerStyle: 'countdown', targetMinutes: 50 })
    expect(database.getWorkspaceRecord('db_resistance', result.resistanceId)).toMatchObject({ areaId: 'area_fitness' })
    database.close()
  })

  it('logs mid-session resistance before resolving it and casts exactly one Productivity Identity rep on continue', () => {
    const { database, hud } = setup()
    database.saveWorkspaceRecord('db_drive_vacuum', {
      id: 'drive_mid_session',
      title: 'Why I fight',
      status: 'Active',
      whyChain: 'Freedom\nFamily\nImpact'
    })
    const running = database.startFocusSession({ title: 'Execute the plan', targetMinutes: 50, mode: 'focus' })
    const focusSessionId = String(running.active?.id)

    const felt = hud.feelResistance({ mutationId: 'mid-session-felt-1' })
    expect(felt.snapshot.focus.active).toMatchObject({ id: focusSessionId, status: 'running' })
    expect(felt.snapshot.resistance.analytics).toMatchObject({ loggedToday: 1, failedToday: 1, overcameToday: 0 })
    expect(database.getWorkspaceRecord('db_resistance', felt.resistanceId)).toMatchObject({
      status: 'Failed',
      defeated: false,
      resolved: false,
      failed: true,
      focusSessionId,
      source: 'hud_mid_session'
    })
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === PRODUCTIVITY_IDENTITY_ID)).toHaveLength(0)

    const continued = hud.continueResistance({ resistanceId: felt.resistanceId, mutationId: 'mid-session-continue-1' })
    expect(continued.focus.active).toMatchObject({ id: focusSessionId, status: 'running' })
    expect(continued.resistance.analytics).toMatchObject({ loggedToday: 1, failedToday: 0, overcameToday: 1 })
    expect(database.getWorkspaceRecord('db_resistance', felt.resistanceId)).toMatchObject({
      status: 'Resolved',
      defeated: true,
      resolved: true,
      failed: false,
      continueMutationId: 'mid-session-continue-1'
    })
    expect(continued.identities).toEqual(expect.arrayContaining([
      expect.objectContaining({ id: PRODUCTIVITY_IDENTITY_ID, statement: PRODUCTIVITY_IDENTITY_STATEMENT, reps: 1, todayReps: 1 })
    ]))

    hud.continueResistance({ resistanceId: felt.resistanceId, mutationId: 'mid-session-continue-2' })
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === PRODUCTIVITY_IDENTITY_ID)).toHaveLength(1)
    expect(hud.feelResistance({ mutationId: 'mid-session-felt-1' }).resistanceId).toBe(felt.resistanceId)
    const gaveUp = hud.feelResistance({ mutationId: 'mid-session-felt-2' })
    const failed = hud.failResistance({ resistanceId: gaveUp.resistanceId, mutationId: 'mid-session-give-up-1' })
    expect(database.getWorkspaceRecord('db_resistance', gaveUp.resistanceId)).toMatchObject({ status: 'Failed', failed: true, defeated: false, resolved: false, giveUpMutationId: 'mid-session-give-up-1' })
    expect(failed.resistance.analytics).toMatchObject({ loggedToday: 2, overcameToday: 1, failedToday: 1, overcomeRate: 50 })
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === PRODUCTIVITY_IDENTITY_ID)).toHaveLength(1)
    expect(database.listWorkspaceRecords('db_resistance')).toHaveLength(2)
    database.close()
  })

  it('computes resistance analytics from deduplicated canonical and legacy evidence using the custom execution week', () => {
    const { database, hud } = setup()
    database.setSetting('timezone', 'UTC')
    database.setSetting(EXECUTION_WEEK_ANCHOR_SETTING, '2026-08-18')
    database.upsert('focusSessions', {
      id: 'resistance_analytics_session',
      date: '2026-08-20',
      title: 'Ship after resistance',
      status: 'stopped',
      elapsedSeconds: 10_800,
      endedAt: '2026-08-20T05:00:00.000Z',
      checkpointAt: '2026-08-20T05:00:00.000Z'
    })
    database.upsert('focusSegments', {
      id: 'resistance_segment_1',
      sessionId: 'resistance_analytics_session',
      startedAt: '2026-08-20T01:00:00.000Z',
      endedAt: '2026-08-20T02:00:00.000Z'
    })
    database.upsert('focusSegments', {
      id: 'resistance_segment_2',
      sessionId: 'resistance_analytics_session',
      startedAt: '2026-08-20T03:00:00.000Z',
      endedAt: '2026-08-20T05:00:00.000Z'
    })
    database.saveWorkspaceRecord('db_resistance', {
      id: 'resistance_analytics_today',
      title: 'Doubt',
      status: 'Resolved',
      date: '2026-08-20',
      defeated: true,
      defeatedAt: '2026-08-20T01:30:00.000Z',
      focusSessionId: 'resistance_analytics_session'
    })
    // The canonical row above is mirrored into legacy storage; this explicit
    // update proves both copies still count as one event.
    database.upsert('resistanceLogs', {
      id: 'resistance_analytics_today',
      date: '2026-08-20',
      resolved: true,
      resolvedAt: '2026-08-20T01:30:00.000Z'
    })
    database.saveWorkspaceRecord('db_resistance', {
      id: 'resistance_analytics_week',
      title: 'Failed comfort rep',
      status: 'Failed',
      failed: true,
      failedAt: '2026-08-19T09:00:00.000Z',
      date: '2026-08-19'
    })
    database.upsert('resistanceLogs', {
      id: 'resistance_analytics_month_legacy',
      title: 'Legacy victory',
      status: 'Resolved',
      date: '2026-08-01',
      resolved: true,
      resolvedAt: '2026-08-01T09:00:00.000Z'
    })
    database.saveWorkspaceRecord('db_resistance', {
      id: 'resistance_analytics_previous_month',
      title: 'Old observation',
      status: 'Observed',
      date: '2026-07-31'
    })

    const analytics = database.getResistanceAnalytics('2026-08-20', new Date('2026-08-20T06:00:00.000Z'))
    expect(analytics).toEqual({
      loggedToday: 1,
      loggedWeek: 2,
      loggedMonth: 3,
      loggedTotal: 4,
      overcameToday: 1,
      overcameWeek: 1,
      overcameMonth: 2,
      overcameTotal: 2,
      failedToday: 0,
      failedWeek: 1,
      failedMonth: 1,
      failedTotal: 1,
      overcomeRate: 50,
      averageWorkAfterResistanceSeconds: 9_000,
      workAfterResistanceSamples: 1
    })
    expect(hud.getSnapshot().resistance.analytics).toEqual(analytics)
    expect(database.getCommandCenterSummary('2026-08-20').resistanceStats).toMatchObject({
      loggedToday: 1,
      loggedWeek: 2,
      averageWorkAfterResistanceSeconds: 9_000,
      workAfterResistanceSamples: 1
    })

    // Archiving the authoritative workspace record must not allow its mirrored
    // legacy row to resurrect it in the dashboard or HUD analytics.
    expect(database.list('resistanceLogs').some((record) => record.id === 'resistance_analytics_today')).toBe(true)
    database.archiveWorkspaceRecord('db_resistance', 'resistance_analytics_today')
    expect(database.getResistanceAnalytics('2026-08-20', new Date('2026-08-20T06:00:00.000Z'))).toEqual({
      loggedToday: 0,
      loggedWeek: 1,
      loggedMonth: 2,
      loggedTotal: 3,
      overcameToday: 0,
      overcameWeek: 0,
      overcameMonth: 1,
      overcameTotal: 1,
      failedToday: 0,
      failedWeek: 1,
      failedMonth: 1,
      failedTotal: 1,
      overcomeRate: 33.3,
      averageWorkAfterResistanceSeconds: 0,
      workAfterResistanceSamples: 0
    })
    expect(database.list('resistanceLogs').find((record) => record.id === 'resistance_analytics_today')).toMatchObject({ active: false, archived: true })
    expect(database.getCommandCenterSummary('2026-08-20').resistanceStats.loggedToday).toBe(0)
    database.close()
  })

  it('exposes identity adoption progress and persists unlimited sanitized HUD pins', () => {
    const { database, hud } = setup()
    for (let index = 1; index <= 4; index += 1) {
      database.saveWorkspaceRecord('db_identity_votes', {
        id: `identity_hud_${index}`,
        title: `Identity ${index}`,
        status: index === 4 ? 'Paused' : 'Active',
        category: 'keystone',
        adoptionThreshold: index === 1 ? 2 : 100,
        repCorrection: index === 1 ? 3 : 0,
        trackFrom: index === 1 ? '2026-08-19' : undefined,
        trackUntil: index === 1 ? '2026-08-20' : undefined
      })
    }
    database.upsert('identityVoteLogs', { id: 'identity_hud_log_before', definitionId: 'identity_hud_1', date: '2026-08-18', completed: true })
    database.upsert('identityVoteLogs', { id: 'identity_hud_log_1', definitionId: 'identity_hud_1', date: '2026-08-20', completed: true })
    database.upsert('identityVoteLogs', { id: 'identity_hud_log_2', definitionId: 'identity_hud_1', date: '2026-08-19', completed: true })
    database.upsert('identityVoteLogs', { id: 'identity_hud_log_future', definitionId: 'identity_hud_1', date: '2026-08-21', completed: true })

    const updated = hud.setPreferences({
      pinnedIdentityVoteIds: ['identity_hud_3', 'identity_hud_1', 'identity_hud_3', 'missing_identity', 'identity_hud_4', 'identity_hud_2']
    })
    expect(updated.preferences.pinnedIdentityVoteIds).toEqual(['identity_hud_3', 'identity_hud_1', 'identity_hud_2'])
    expect(updated.identities).toEqual(expect.arrayContaining([
      expect.objectContaining({ id: 'identity_hud_1', reps: 5, todayReps: 1, target: 2, completion: 100, adopted: true, trackFrom: '2026-08-19', trackUntil: '2026-08-20', daysLeft: 0 }),
      expect.objectContaining({ id: 'identity_hud_2', reps: 0, todayReps: 0, target: 100, completion: 0, adopted: false })
    ]))
    expect(updated.identities.some((identity) => identity.id === 'identity_hud_4')).toBe(false)

    const restored = new HudService(database, { now: () => fixedNow }).getSnapshot()
    expect(restored.preferences.pinnedIdentityVoteIds).toEqual(['identity_hud_3', 'identity_hud_1', 'identity_hud_2'])
    database.close()
  })

  it('maps Work Today to a user-selected local metric and can disable the mapping', () => {
    const { database, hud } = setup()
    database.saveWorkspaceRecord('db_metrics', {
      id: 'my_custom_work_hours',
      title: 'My actual work',
      status: 'Active',
      unit: 'hours',
      valueType: 'number',
      direction: 'higher_better',
      aggregation: 'sum',
      inputFrequency: 'daily'
    })
    expect(hud.setPreferences({ workTodayMetricId: 'my_custom_work_hours' }).preferences.workTodayMetricId).toBe('my_custom_work_hours')
    database.saveWorkspaceRecord('db_identity_votes', {
      id: 'mapped_work_identity',
      title: 'I work with intensity',
      status: 'Active',
      category: 'productivity',
      metricIds: ['my_custom_work_hours'],
      evidenceRules: {
        'metric:my_custom_work_hours': { mode: 'threshold', threshold: 50, dailyCap: 6, thresholdUnit: 'minutes' }
      }
    })
    database.saveManualTimeEntry({
      id: 'mapped_work_entry',
      title: 'Mapped work',
      startedAt: '2026-08-20T02:00:00.000Z',
      endedAt: '2026-08-20T03:30:00.000Z'
    })
    expect(database.list('observations').find((item) => item.id === 'focus_sessions_2026-08-20')).toMatchObject({
      metricId: 'my_custom_work_hours',
      numericValue: 1.5,
      source: 'time_tracking'
    })
    hud.invalidate()
    expect(hud.getSnapshot().identities).toEqual(expect.arrayContaining([
      expect.objectContaining({ id: 'mapped_work_identity', todayReps: 1, nextRepCurrent: 40, nextRepRemaining: 10, nextRepProgress: 80, todayRepCap: 6, nextRepUnit: 'min' })
    ]))
    expect(hud.setPreferences({ workTodayMetricId: '' }).preferences.workTodayMetricId).toBe('')
    database.close()
  })

  it('maps each resistance victory directly to the selected identity or to none', () => {
    const { database, hud } = setup()
    database.saveWorkspaceRecord('db_identity_votes', {
      id: 'custom_resistance_identity',
      title: 'I return to the work',
      status: 'Active',
      category: 'productivity',
      trackFrom: '2026-08-20',
      trackUntil: '2026-08-25'
    })
    hud.setPreferences({ resistanceIdentityVoteId: 'custom_resistance_identity' })
    database.saveWorkspaceRecord('db_resistance', {
      id: 'mapped_resistance_victory',
      title: 'Uncertainty',
      status: 'Resolved',
      date: '2026-08-20',
      defeated: true,
      resolved: true
    })
    expect(database.getWorkspaceRecord('db_resistance', 'mapped_resistance_victory')).toMatchObject({ identityVoteId: 'custom_resistance_identity' })
    expect(database.list('identityVoteLogs').filter((log) => log.definitionId === 'custom_resistance_identity')).toHaveLength(1)

    hud.setPreferences({ resistanceIdentityVoteId: '' })
    database.saveWorkspaceRecord('db_resistance', {
      id: 'unmapped_resistance_victory',
      title: 'Procrastination',
      status: 'Resolved',
      date: '2026-08-20',
      defeated: true,
      resolved: true
    })
    expect(database.getWorkspaceRecord('db_resistance', 'unmapped_resistance_victory')).toMatchObject({ identityVoteId: '' })
    expect(database.list('identityVoteLogs').filter((log) => log.sourceId === 'unmapped_resistance_victory')).toHaveLength(0)
    database.close()
  })
})
