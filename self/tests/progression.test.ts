import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import {
  XP_DIFFICULTY_PRESETS,
  type ProgressionSource,
  type RewardEvent,
  type WeekGameResult
} from '../src/shared/contracts.js'
import { localDateKey } from '../src/shared/dates.js'

type ReconcileRate = {
  quantity: number
  xpPerUnit: number
  coinsPerUnit: number
  limit?: number
}

type ProgressionInternals = {
  appendProgressionEvent(input: Omit<RewardEvent, 'occurredAt'> & { occurredAt?: string }): RewardEvent
  reconcileProgressionSource(
    sourceId: string,
    source: ProgressionSource | 'system',
    desiredXp: number,
    desiredCoins: number,
    date: string,
    note: string,
    weekStart?: string,
    rate?: ReconcileRate
  ): RewardEvent | undefined
  desiredIdentityDebt(
    weekStart: string,
    weekEnd: string
  ): Array<{ identityId: string; adjustment: number; metricIds: string[] }>
  progressionWeekScore(startDate: string, endDate: string): { score: number; eligible: boolean }
  processWeekGameResult(
    snapshot: {
      startDate: string
      endDate: string
      goals: Array<{ id: string; progressDelta: number; metrics?: Array<Record<string, unknown>> }>
    },
    apply: boolean
  ): WeekGameResult
  syncFocusedWork(date: string): void
  applyDailyCompletionRewards(date: string): void
}

type DatabaseFixture = {
  database: AppDatabase
  directory: string
  path: string
}

const directories: string[] = []
const openDatabases = new Set<AppDatabase>()

function createDatabase(seed = true): DatabaseFixture {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-progression-'))
  const path = join(directory, 'test.sqlite')
  directories.push(directory)
  const database = new AppDatabase(path)
  openDatabases.add(database)
  if (seed) database.seed(join(directory, 'missing-doctrine'))
  return { database, directory, path }
}

function reopenDatabase(path: string): AppDatabase {
  const database = new AppDatabase(path)
  openDatabases.add(database)
  return database
}

function closeDatabase(database: AppDatabase): void {
  if (!openDatabases.delete(database)) return
  database.close()
}

function internals(database: AppDatabase): ProgressionInternals {
  return database as unknown as ProgressionInternals
}

function sourceEvents(database: AppDatabase, sourceId: string): RewardEvent[] {
  return (database.list('rewardEvents') as unknown as RewardEvent[]).filter((event) => event.sourceId === sourceId)
}

afterEach(() => {
  for (const database of openDatabases) database.close()
  openDatabases.clear()
  for (const directory of directories.splice(0)) rmSync(directory, { recursive: true, force: true })
})

describe('canonical progression economy', () => {
  it('converts legacy Gems to Coins once without deleting or rewriting legacy history', () => {
    const fixture = createDatabase()
    fixture.database.upsert('rewards', {
      id: 'legacy_reward_with_gems',
      date: '2026-08-01',
      source: 'legacy_test',
      xp: 25,
      coins: 7,
      gems: 3,
      note: 'Preserve this legacy row'
    })

    const first = fixture.database.getProgressionSummary()
    expect(first).toMatchObject({ lifetimeXp: 25, coins: 37 })
    expect(fixture.database.get('rewards', 'legacy_reward_with_gems')).toMatchObject({
      xp: 25,
      coins: 7,
      gems: 3,
      note: 'Preserve this legacy row'
    })
    expect(sourceEvents(fixture.database, 'migration:gems_to_coins:v1')).toHaveLength(1)
    expect(sourceEvents(fixture.database, 'migration:gems_to_coins:v1')[0]).toMatchObject({
      kind: 'migration',
      xp: 0,
      coins: 30,
      metadata: { gems: 3, rate: 10 }
    })

    closeDatabase(fixture.database)
    const reopened = reopenDatabase(fixture.path)
    expect(reopened.getProgressionSummary()).toMatchObject({ lifetimeXp: 25, coins: 37 })
    expect(sourceEvents(reopened, 'migration:gems_to_coins:v1')).toHaveLength(1)
    expect(reopened.get('rewards', 'legacy_reward_with_gems')?.gems).toBe(3)
  })

  it('preserves both the achieved legacy level and its in-level XP during migration', () => {
    const { database } = createDatabase()
    database.upsert('rewards', {
      id: 'legacy_level_progress', date: '2026-08-01', source: 'legacy_test', xp: 150, coins: 0, gems: 0
    })

    expect(database.getProgressionSummary()).toMatchObject({ level: 2, currentLevelXp: 5 })
    expect(database.get('levelEpochs', 'epoch_migration_v1')).toMatchObject({ startsAtLevel: 2, startsAtXp: 145 })
  })

  it('uses the fixed difficulty presets and canonical source defaults, preserving zero as unlimited', () => {
    const { database } = createDatabase()
    const defaults = database.getProgressionSettings()

    expect(defaults).toMatchObject({ difficulty: 'balanced', xpPerLevel: 700 })
    expect(defaults.sources.resistance).toMatchObject({ xp: 15, coins: 2, limit: 3, unitMinutes: 3 })
    expect(defaults.sources.god_mode).toMatchObject({ xp: 50, coins: 5, limit: 1 })
    expect(defaults.sources.week_pass).toMatchObject({ xp: 50, coins: 10, limit: 1 })
    expect(defaults.sources.input_goal_milestone).toMatchObject({ xp: 50, coins: 5, limit: 3 })
    expect(defaults.sources.input_goal_completion).toMatchObject({ xp: 200, coins: 20, limit: 1 })
    expect(defaults.sources.floor_promotion).toMatchObject({ xp: 150, coins: 15 })
    expect(defaults.sources.level_up).toMatchObject({ xp: 0, coins: 15 })
    expect(defaults.sources.calendar_task_mit).toMatchObject({ xp: 10, coins: 3, limit: 5 })
    expect(defaults.sources.calendar_task_secondary).toMatchObject({ xp: 6, coins: 1, limit: 5 })
    expect(defaults.sources.calendar_task_delegate).toMatchObject({ xp: 2, coins: 0, limit: 5 })

    for (const [difficulty, xpPerLevel] of Object.entries(XP_DIFFICULTY_PRESETS)) {
      expect(database.updateProgressionSettings({ difficulty: difficulty as keyof typeof XP_DIFFICULTY_PRESETS }).xpPerLevel)
        .toBe(xpPerLevel)
    }

    database.updateProgressionSettings({
      sources: { focus: { label: 'My deep work', xp: 33, coins: 7, limit: 4 } }
    })
    const partialPatch = database.updateProgressionSettings({ sources: { focus: { xp: 44 } } })
    expect(partialPatch.sources.focus).toMatchObject({ label: 'My deep work', xp: 44, coins: 7, limit: 4 })

    const unlimited = database.updateProgressionSettings({ sources: { focus: { limit: 0 } } })
    expect(unlimited.sources.focus.limit).toBe(0)
    internals(database).reconcileProgressionSource(
      'focus:unlimited', 'focus', 120, 12, '2026-08-02', 'Twelve verified blocks', undefined,
      { quantity: 12, xpPerUnit: 10, coinsPerUnit: 1, limit: 0 }
    )
    expect(sourceEvents(database, 'focus:unlimited').reduce((sum, event) => sum + event.xp, 0)).toBe(120)
    expect(sourceEvents(database, 'focus:unlimited').reduce((sum, event) => sum + event.coins, 0)).toBe(12)
  })

  it('awards a resistance victory after three verified minutes without interrupting the active timer', () => {
    const { database } = createDatabase()
    const running = database.startFocusSession({ title: 'Return to the work', mode: 'focus' })
    const session = running.active!
    const segment = database.list('focusSegments').find((candidate) => candidate.sessionId === session.id && !candidate.endedAt)!
    const defeatedAt = new Date(Date.parse(String(segment.startedAt)) + 1_000)
    const date = String(session.date)
    database.saveWorkspaceRecord('db_resistance', {
      id: 'active_resistance_reward',
      title: 'Keep shipping',
      date,
      status: 'Resolved',
      defeated: true,
      resolved: true,
      failed: false,
      defeatedAt: defeatedAt.toISOString(),
      resolvedAt: defeatedAt.toISOString(),
      focusSessionId: session.id
    })

    const beforeThreshold = new Date(defeatedAt.getTime() + 179_000)
    database.checkpointFocusSession(beforeThreshold)
    expect(database.reconcileActiveResistanceRewards(beforeThreshold)).toBeUndefined()
    expect(sourceEvents(database, `resistance:${date}`)).toHaveLength(0)

    const threshold = new Date(defeatedAt.getTime() + 180_000)
    database.checkpointFocusSession(threshold)
    expect(database.reconcileActiveResistanceRewards(threshold)).toMatchObject({ source: 'resistance', xp: 15, coins: 2 })
    expect(sourceEvents(database, `resistance:${date}`)).toEqual([
      expect.objectContaining({ source: 'resistance', xp: 15, coins: 2 })
    ])
    expect(database.reconcileActiveResistanceRewards(new Date(threshold.getTime() + 15_000))).toBeUndefined()
    expect(sourceEvents(database, `resistance:${date}`)).toHaveLength(1)
    expect(database.getFocusState(date).active).toMatchObject({ id: session.id, status: 'running' })
  })

  it('applies changed rates only to future evidence while preserving rewards already earned', () => {
    const { database } = createDatabase()
    database.getProgressionSummary()
    const internal = internals(database)

    internal.reconcileProgressionSource(
      'focus:2026-08-03', 'focus', 10, 1, '2026-08-03', 'First block', undefined,
      { quantity: 1, xpPerUnit: 10, coinsPerUnit: 1, limit: 6 }
    )
    database.updateProgressionSettings({ sources: { focus: { xp: 99, coins: 9, limit: 0 } } })
    internal.reconcileProgressionSource(
      'focus:2026-08-03', 'focus', 198, 18, '2026-08-03', 'Second block', undefined,
      { quantity: 2, xpPerUnit: 99, coinsPerUnit: 9, limit: 0 }
    )

    const repriced = sourceEvents(database, 'focus:2026-08-03')
    expect(repriced.reduce((sum, event) => sum + event.xp, 0)).toBe(109)
    expect(repriced.reduce((sum, event) => sum + event.coins, 0)).toBe(10)
    expect(repriced.find((event) => event.xp === 10 && event.coins === 1)?.metadata).toMatchObject({
      frozenXpPerUnit: 10,
      frozenCoinsPerUnit: 1,
      frozenEarningMultiplier: 1
    })
    expect(repriced.find((event) => event.xp === 99 && event.coins === 9)?.metadata).toMatchObject({
      frozenXpPerUnit: 99,
      frozenCoinsPerUnit: 9,
      quantity: 2
    })

    internal.reconcileProgressionSource(
      'focus:2026-08-04', 'focus', 99, 9, '2026-08-04', 'New-rate block', undefined,
      { quantity: 1, xpPerUnit: 99, coinsPerUnit: 9, limit: 0 }
    )
    expect(sourceEvents(database, 'focus:2026-08-04')).toEqual([
      expect.objectContaining({ xp: 99, coins: 9 })
    ])
  })

  it('rewards priority tiers independently and allows a completed task to be unchecked and earned again', () => {
    const { database } = createDatabase()
    database.updateProgressionSettings({
      sources: {
        calendar_task_mit: { xp: 10, coins: 3, limit: 0 },
        calendar_task_secondary: { xp: 6, coins: 1, limit: 0 },
        calendar_task_delegate: { xp: 2, coins: 0, limit: 0 }
      }
    })

    const task = { calendarId: 'calendar', eventId: 'event', date: '2026-08-03' }
    expect(database.setCalendarTaskCompletionReward({ ...task, done: true, priority: 'mit' })).toMatchObject({ xp: 10, coins: 3 })
    expect(database.setCalendarTaskCompletionReward({ ...task, done: false, priority: 'mit' })).toMatchObject({ xp: -10, coins: -3 })
    expect(database.setCalendarTaskCompletionReward({ ...task, done: true, priority: 'mit' })).toMatchObject({ xp: 10, coins: 3 })

    expect(database.setCalendarTaskCompletionReward({ calendarId: 'calendar', eventId: 'secondary', date: '2026-08-03', done: true, priority: 'secondary' })).toMatchObject({ xp: 6, coins: 1 })
    expect(database.setCalendarTaskCompletionReward({ calendarId: 'calendar', eventId: 'delegate', date: '2026-08-03', done: true, priority: 'delegate' })).toMatchObject({ xp: 2, coins: 0 })
  })

  it('claims a reward exactly once per mutation and protects dead-character revival', () => {
    const { database } = createDatabase()
    database.getProgressionSummary()
    internals(database).reconcileProgressionSource(
      'test:wallet', 'system', 0, 100, localDateKey(), 'Test wallet'
    )
    database.saveProgressionReward({
      id: 'movie-night',
      title: 'Movie night',
      costCoins: 40,
      repeatable: false,
      active: true
    })

    const first = database.claimProgressionReward({ rewardId: 'movie-night', mutationId: 'claim-once' })
    const retry = database.claimProgressionReward({ rewardId: 'movie-night', mutationId: 'claim-once' })
    expect(retry.event.id).toBe(first.event.id)
    expect(sourceEvents(database, 'claim:movie-night')).toHaveLength(1)
    expect(database.getProgressionSummary().coins).toBe(60)
    expect(() => database.claimProgressionReward({ rewardId: 'movie-night', mutationId: 'second-claim' }))
      .toThrow(/already been claimed/i)

    database.saveProgressionReward({
      id: 'health-potion',
      title: 'Health potion',
      costCoins: 0,
      restoreHp: 25,
      repeatable: true,
      active: true
    })
    database.upsert('characterStates', {
      id: 'primary',
      health: 0,
      maxHealth: 100,
      earningMultiplier: 0.5,
      alive: false,
      deathCount: 1,
      pendingSafeConsequence: 'Complete a safe reset.',
      updatedAt: new Date().toISOString()
    })
    expect(() => database.claimProgressionReward({ rewardId: 'health-potion', mutationId: 'dead-potion' }))
      .toThrow(/safe consequence/i)
    expect(database.get('rewardEvents', 'claim_dead-potion')).toBeUndefined()
    expect(database.getProgressionSummary()).toMatchObject({ health: 0, alive: false, earningMultiplier: 0.5 })

    const revived = database.confirmSafeConsequence({ mutationId: 'revive-once' })
    const retryRevive = database.confirmSafeConsequence({ mutationId: 'revive-once' })
    expect(retryRevive.event.id).toBe(revived.event.id)
    expect(sourceEvents(database, 'safe_consequence:confirmed')).toHaveLength(1)
    expect(database.getProgressionSummary()).toMatchObject({ health: 50, alive: true, earningMultiplier: 0.5 })
    expect(() => database.confirmSafeConsequence({ mutationId: 'revive-twice' })).toThrow(/no pending/i)
  })

  it('enforces the monthly Reward Market cap until a designated Outcome Goal unlocks it', () => {
    const { database } = createDatabase()
    database.getProgressionSummary()
    database.updateProgressionSettings({ monthlyRewardSpendCap: 50 })
    internals(database).reconcileProgressionSource(
      'test:market-wallet', 'system', 0, 500, localDateKey(), 'Test market wallet'
    )
    database.saveProgressionReward({
      id: 'market-first', title: 'First purchase', costCoins: 40, repeatable: false, active: true
    })
    database.saveProgressionReward({
      id: 'market-second', title: 'Second purchase', costCoins: 20, repeatable: false, active: true
    })

    database.claimProgressionReward({ rewardId: 'market-first', mutationId: 'market-first-claim' })
    expect(database.getProgressionSummary().rewardMarket).toMatchObject({
      monthlyCap: 50, spentThisMonth: 40, remainingThisMonth: 10, unlimited: false
    })
    expect(() => database.claimProgressionReward({ rewardId: 'market-second', mutationId: 'market-blocked' }))
      .toThrow(/monthly market lock/i)

    database.saveWorkspaceRecord('db_goals', {
      id: 'outcome-market-unlock',
      title: 'Reach the revenue goal',
      status: 'Done',
      target: 1,
      completionCriteria: 'Revenue goal reached.',
      unlocksUnlimitedRewardMarket: true,
      rewardMarketUnlockedMonth: localDateKey().slice(0, 7)
    })
    expect(database.getProgressionSummary().rewardMarket).toMatchObject({
      unlimited: true,
      unlockedByGoal: { id: 'outcome-market-unlock', title: 'Reach the revenue goal' }
    })
    expect(database.claimProgressionReward({ rewardId: 'market-second', mutationId: 'market-unlocked' }).claimed).toBe(true)
    expect(database.getProgressionSummary().rewardMarket.spentThisMonth).toBe(60)
  })

  it('uses the shared reward engine for ordered milestones and Goal locks', () => {
    const { database } = createDatabase()
    database.getProgressionSummary()
    internals(database).reconcileProgressionSource(
      'test:milestone-wallet', 'system', 0, 500, localDateKey(), 'Test milestone wallet'
    )
    database.saveWorkspaceRecord('db_goals', {
      id: 'outcome-for-input', title: 'Launch the campaign', status: 'Active', target: 1,
      completionCriteria: 'Campaign is live.'
    })
    database.saveWorkspaceRecord('db_input_goals', {
      id: 'input-milestone-lock', title: 'Publish the campaign', status: 'Active',
      goalId: 'outcome-for-input', progressMode: 'average_completion'
    })
    database.saveProgressionReward({
      id: 'milestone-two',
      title: 'Weekend away',
      kind: 'milestone',
      milestoneOrder: 2,
      costCoins: 100,
      requiredGoalType: 'input_goal',
      requiredGoalId: 'input-milestone-lock',
      repeatable: false,
      active: true
    })
    database.saveProgressionReward({
      id: 'milestone-one', title: 'Dinner out', kind: 'milestone', milestoneOrder: 1,
      costCoins: 50, repeatable: false, active: true
    })

    const milestones = database.listProgressionRewards().filter((reward) => reward.kind === 'milestone')
    expect(milestones.map((reward) => reward.id)).toEqual(['milestone-one', 'milestone-two'])
    expect(milestones[1]?.goalRequirement).toMatchObject({
      type: 'input_goal', id: 'input-milestone-lock', title: 'Publish the campaign', completed: false
    })
    expect(() => database.claimProgressionReward({ rewardId: 'milestone-two', mutationId: 'milestone-locked' }))
      .toThrow(/complete publish the campaign/i)

    database.saveWorkspaceRecord('db_input_goals', {
      id: 'input-milestone-lock', title: 'Publish the campaign', status: 'Done',
      goalId: 'outcome-for-input', progressMode: 'average_completion'
    })
    expect(database.listProgressionRewards().find((reward) => reward.id === 'milestone-two')?.goalRequirement?.completed).toBe(true)
    expect(database.claimProgressionReward({ rewardId: 'milestone-two', mutationId: 'milestone-cleared' }).claimed).toBe(true)
  })

  it('keeps legacy milestone rewards available when their active field is missing', () => {
    const { database } = createDatabase()
    database.upsert('rewardCatalog', {
      id: 'legacy-milestone-without-active',
      title: 'Legacy milestone',
      kind: 'milestone',
      milestoneOrder: 1,
      costCoins: 25,
      repeatable: false
    })

    expect(database.listProgressionRewards()).toContainEqual(expect.objectContaining({
      id: 'legacy-milestone-without-active',
      kind: 'milestone',
      active: true
    }))
  })

  it('never lowers an achieved level when a source is corrected back down', () => {
    const { database } = createDatabase()
    database.getProgressionSummary()
    const internal = internals(database)

    internal.reconcileProgressionSource('test:level', 'system', 800, 0, '2026-08-05', 'Cross a level')
    const achieved = database.getProgressionSummary()
    expect(achieved.level).toBeGreaterThanOrEqual(2)
    expect(database.list('rewardEvents')).toContainEqual(expect.objectContaining({ kind: 'level_up' }))

    internal.reconcileProgressionSource('test:level', 'system', 0, 0, '2026-08-05', 'Evidence correction')
    const corrected = database.getProgressionSummary()
    expect(corrected.level).toBe(achieved.level)
    expect(corrected.currentLevelXp).toBeGreaterThanOrEqual(0)
  })

  it('keeps an empty neutral week free of coin, health, XP, and identity penalties', () => {
    const { database } = createDatabase()
    const before = database.getProgressionSummary()
    const result = internals(database).processWeekGameResult({
      startDate: '2026-08-03',
      endDate: '2026-08-09',
      goals: []
    }, true)
    const after = database.getProgressionSummary()

    expect(result).toMatchObject({
      eligible: false,
      passed: true,
      coinsEarned: 0,
      coinPenalty: 0,
      healthDamage: 0,
      identityDebt: 0
    })
    expect(after).toMatchObject({
      lifetimeXp: before.lifetimeXp,
      coins: before.coins,
      health: before.health,
      alive: before.alive
    })
    expect((database.list('rewardEvents') as unknown as RewardEvent[])
      .filter((event) => event.xp < 0 || event.coins < 0)).toHaveLength(0)
  })

  it('freezes a disabled week so later correction cannot add rewards or consequences', () => {
    const { database } = createDatabase()
    database.getProgressionSummary()
    const internal = internals(database)
    internal.progressionWeekScore = () => ({ score: 0, eligible: true })
    internal.reconcileProgressionSource('test:disabled-wallet', 'system', 50, 80, '2026-08-03', 'Existing balance')
    database.upsert('characterStates', {
      ...database.get('characterStates', 'primary')!,
      health: 15,
      updatedAt: new Date().toISOString()
    })
    database.updateProgressionSettings({ enabled: false })
    const snapshot = {
      startDate: '2026-08-03', endDate: '2026-08-09',
      goals: [{ id: 'stalled-disabled', progressDelta: 0, metrics: [{ id: 'metric-disabled' }] }]
    }

    const disabled = internal.processWeekGameResult(snapshot, true)
    expect(disabled).toMatchObject({
      progressionEnabledAtClose: false,
      eligible: true,
      passed: false,
      coinPenalty: 0,
      healthDamage: 0,
      identityDebt: 0
    })
    expect(database.getProgressionSummary()).toMatchObject({ coins: 80, health: 15, alive: true })

    database.updateProgressionSettings({ enabled: true })
    const corrected = internal.processWeekGameResult(snapshot, true)
    expect(corrected).toMatchObject({ progressionEnabledAtClose: false, coinPenalty: 0, healthDamage: 0, identityDebt: 0 })
    expect(database.getProgressionSummary()).toMatchObject({ coins: 80, health: 15, alive: true })
    expect(sourceEvents(database, 'week_pass:2026-08-03')).toHaveLength(0)
  })

  it('charges identity debt as 5 plus 1 per extra inactive metric, capped at 10 weekly and 20 outstanding', () => {
    const { database } = createDatabase()
    const metricIds = Array.from({ length: 6 }, (_, index) => `debt_metric_${index + 1}`)
    for (const metricId of metricIds) {
      database.upsert('metrics', {
        id: metricId,
        domainId: 'business',
        name: metricId,
        description: '',
        unit: 'count',
        valueType: 'number',
        direction: 'higher_better',
        aggregation: 'sum',
        inputFrequency: 'daily',
        requiredForDayClose: false,
        active: true
      })
      database.logObservation({
        id: `${metricId}_before`, metricId, date: '2026-08-02', numericValue: 10,
        booleanValue: null, textValue: null, source: 'test'
      })
      database.logObservation({
        id: `${metricId}_end`, metricId, date: '2026-08-09', numericValue: 5,
        booleanValue: null, textValue: null, source: 'test'
      })
    }
    database.upsert('identityVotes', {
      id: 'debt_identity',
      domainId: 'business',
      title: 'I improve the linked metrics',
      category: 'custom',
      metricIds,
      floorIds: [],
      projectIds: [],
      taskIds: [],
      habitIds: [],
      recoveryMethodIds: [],
      workflowStepIds: [],
      evidenceRules: {},
      required: false,
      weight: 1,
      active: true
    })
    for (let index = 0; index < 20; index += 1) {
      database.upsert('identityVoteLogs', {
        id: `debt_identity_rep_${index}`,
        definitionId: 'debt_identity',
        date: '2026-08-01',
        completed: true
      })
    }

    const raw = internals(database).desiredIdentityDebt('2026-08-03', '2026-08-09')
      .find((entry) => entry.identityId === 'debt_identity')
    expect(raw).toMatchObject({ adjustment: -10, metricIds })

    database.upsert('identityRepDebt', {
      id: 'identity_debt_existing',
      identityId: 'debt_identity',
      weekStart: '2026-07-27',
      adjustment: -17,
      reason: 'Existing debt',
      metricIds: [],
      occurredAt: '2026-08-02T00:00:00.000Z'
    })
    const capped = internals(database).desiredIdentityDebt('2026-08-03', '2026-08-09')
      .find((entry) => entry.identityId === 'debt_identity')
    expect(capped?.adjustment).toBe(-3)

    database.upsert('metrics', {
      id: 'missing_identity_metric', domainId: 'business', name: 'Missing identity metric', description: '', unit: 'count',
      valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false, active: true
    })
    database.upsert('identityVotes', {
      id: 'missing_identity', domainId: 'business', title: 'I show up', category: 'custom',
      metricIds: ['missing_identity_metric'], floorIds: [], projectIds: [], taskIds: [], habitIds: [], recoveryMethodIds: [], workflowStepIds: [],
      evidenceRules: {}, required: false, weight: 1, active: true
    })
    expect(internals(database).desiredIdentityDebt('2026-08-03', '2026-08-09')
      .find((entry) => entry.identityId === 'missing_identity')).toMatchObject({ adjustment: -5, metricIds: ['missing_identity_metric'] })
  })

  it('restores Tasks and Projects while keeping unrelated retired schemas absent', () => {
    const { database } = createDatabase()
    for (const id of ['db_projects', 'db_tasks']) {
      expect(database.get('workspaceDatabases', id)).toBeDefined()
      expect(database.listWorkspaceRecords(id)).toEqual([])
    }
    for (const id of ['db_habits', 'db_workflow', 'db_missions', 'db_game_rules']) {
      expect(database.get('workspaceDatabases', id)).toBeUndefined()
      expect(database.listWorkspaceRecords(id)).toEqual([])
    }
    const run = database.getWorkflowRun('2026-08-20')
    expect(run).toMatchObject({ templateId: 'workflow_retired', steps: [], closed: true })
    expect(database.get('workflowRuns', 'workflow_run_2026-08-20')).toBeUndefined()
    expect((database.get('workspaceDatabases', 'db_time_sessions')?.properties as Array<{ id: string }>).some((property) => property.id === 'taskId')).toBe(false)
  })

  it('applies death penalties to the active bar and stacks only the death-based earning debuff', () => {
    const { database } = createDatabase()
    database.getProgressionSummary()
    const internal = internals(database)
    internal.progressionWeekScore = () => ({ score: 0, eligible: true })
    internal.reconcileProgressionSource('test:death-wallet', 'system', 101, 80, '2026-08-10', 'Death test balance')
    database.upsert('characterStates', {
      id: 'primary',
      health: 15,
      maxHealth: 100,
      earningMultiplier: 1,
      alive: true,
      deathCount: 0,
      updatedAt: new Date().toISOString()
    })

    const first = internal.processWeekGameResult({
      startDate: '2026-08-10', endDate: '2026-08-16',
      goals: [{ id: 'stalled-1', progressDelta: 0, metrics: [{ id: 'metric-1' }] }]
    }, true)
    expect(first.healthDamage).toBe(15)
    expect(database.getProgressionSummary()).toMatchObject({
      lifetimeXp: 90,
      coins: 0,
      health: 0,
      alive: false,
      earningMultiplier: 0.5
    })
    expect(database.getProgressionSummary().safeConsequence).toBeTruthy()

    database.confirmSafeConsequence({ mutationId: 'first-death-reset' })
    database.upsert('characterStates', {
      ...database.get('characterStates', 'primary')!,
      health: 15,
      earningMultiplier: 0.5,
      alive: true,
      pendingSafeConsequence: undefined,
      updatedAt: new Date().toISOString()
    })
    internal.processWeekGameResult({
      startDate: '2026-08-17', endDate: '2026-08-23',
      goals: [{ id: 'stalled-2', progressDelta: 0, metrics: [{ id: 'metric-2' }] }]
    }, true)
    expect(database.getProgressionSummary()).toMatchObject({ health: 0, alive: false, earningMultiplier: 0.25 })
  })

  it('reconciles automatic Work Hours from total session time instead of incrementing twice', () => {
    const { database } = createDatabase()
    const date = localDateKey()
    const workMetric = database.getWorkspaceRecord('db_metrics', 'focused_work_minutes')!
    database.saveWorkspaceRecord('db_metrics', { ...workMetric, showInTodayOutput: true })
    const start = new Date(`${date}T09:00:00`).getTime()
    for (let index = 0; index < 2; index += 1) {
      const sessionId = `automatic_focus_${index}`
      const segmentStart = new Date(start + index * 30 * 60_000)
      const segmentEnd = new Date(segmentStart.getTime() + 25 * 60_000)
      database.upsert('focusSessions', {
        id: sessionId,
        date,
        title: `Automatic focus ${index}`,
        taskTitle: `Automatic focus ${index}`,
        mode: 'focus',
        status: 'stopped',
        automatic: true,
        elapsedSeconds: 25 * 60,
        sessionStartedAt: segmentStart.toISOString(),
        startedAt: null,
        endedAt: segmentEnd.toISOString(),
        checkpointAt: segmentEnd.toISOString()
      })
      database.upsert('focusSegments', {
        id: `${sessionId}_segment`,
        sessionId,
        startedAt: segmentStart.toISOString(),
        endedAt: segmentEnd.toISOString(),
        elapsedSeconds: 25 * 60
      })
    }

    internals(database).syncFocusedWork(date)
    internals(database).syncFocusedWork(date)
    const rows = database.list('observations').filter((row) => row.id === `focus_sessions_${date}`)
    expect(rows).toHaveLength(1)
    expect(rows[0]).toMatchObject({ metricId: 'focused_work_minutes', numericValue: 50, source: 'time_tracking' })
    expect(database.getOutputSummary(date).todayOutput.find((item) => item.id === 'floor_focus')?.current).toBe(50)
    expect(database.getOutputSummary(date, true).todayOutput.find((item) => item.id === 'floor_focus')?.current).toBe(0)

    internals(database).applyDailyCompletionRewards(date)
    expect(database.list('rewardEvents').filter((event) => event.source === 'daily_kpi')).toHaveLength(0)
  })

  it('backs up committed WAL writes into a complete standalone SQLite file', async () => {
    const fixture = createDatabase()
    fixture.database.upsert('profiles', { id: 'wal_probe', name: 'Present only in the live WAL' })
    const destination = join(fixture.directory, 'backup.sqlite')

    await fixture.database.backup(destination)

    expect(existsSync(destination)).toBe(true)
    const backup = new DatabaseSync(destination, { readOnly: true })
    try {
      const row = backup.prepare('SELECT data_json FROM self_profiles WHERE id = ?').get('wal_probe') as { data_json: string } | undefined
      expect(row).toBeDefined()
      expect(JSON.parse(row!.data_json)).toMatchObject({ id: 'wal_probe', name: 'Present only in the live WAL' })
    } finally {
      backup.close()
    }
  })
})
