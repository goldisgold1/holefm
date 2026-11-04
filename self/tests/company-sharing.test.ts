import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { CompanyService } from '../src/main/company-service.js'
import { calculateHudInputGoalCompletion } from '../src/shared/hud.js'

const opened: AppDatabase[] = []
afterEach(() => { for (const database of opened.splice(0)) database.close() })

function profile() {
  const database = new AppDatabase(':memory:')
  opened.push(database)
  database.seed('nonexistent-test-doctrine')
  let secret: string | undefined
  const company = new CompanyService(database, 'test', {
    get: () => secret, set: (value) => { secret = value }, clear: () => { secret = undefined }
  }, () => {}, () => {})
  return { database, company }
}

describe('Company sharing', () => {
  it('syncs renamed team members in either direction without edit conflicts', () => {
    const alice = profile()
    const bob = profile()
    const aliceId = alice.database.companyDeviceId()
    const bobId = bob.database.companyDeviceId()
    for (const member of [alice, bob]) {
      member.database.recordCompanyMember(aliceId, 'LAPTOP-ALICE')
      member.database.recordCompanyMember(bobId, 'LAPTOP-BOB')
    }
    bob.company.renameMember(aliceId, 'Alice')
    alice.database.applyCompanyEvents(bob.database.companyEventsAfter({}))
    expect(alice.company.members().find((member) => member.deviceId === aliceId)?.deviceName).toBe('Alice')
    expect(alice.company.deviceName).toBe('Alice')
    alice.company.renameMember(bobId, 'Bob')
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter(bob.database.companyEventCursors()))
    expect(bob.company.members().find((member) => member.deviceId === bobId)?.deviceName).toBe('Bob')
    expect(bob.database.companyConflicts()).toEqual([])
  })

  it('keeps a personal built-in metric when a different Company metric uses the same ID', () => {
    const alice = profile()
    const bob = profile()
    bob.database.saveWorkspaceRecord('db_metrics', { id: 'reels_posted', title: 'Personal reels', status: 'Active', valueType: 'number' })
    bob.database.logObservation({ id: 'personal_reels', metricId: 'reels_posted', date: '2026-09-28', numericValue: 2, source: 'manual' })
    alice.database.saveWorkspaceRecord('db_metrics', { id: 'reels_posted', title: 'Company reels', status: 'Active', valueType: 'number' })
    alice.company.share('db_metrics', 'reels_posted')
    alice.database.saveWorkspaceRecord('db_goals', { id: 'company_goal', title: 'Ship content', status: 'Active', target: 1, completionCriteria: 'Published' })
    alice.company.share('db_goals', 'company_goal')
    alice.database.saveWorkspaceRecord('db_input_goals', {
      id: 'company_output', title: 'Publish together', status: 'Active', goalId: 'company_goal', progressMode: 'average_completion',
      metricIds: ['reels_posted'], sourceTargets: { 'metric:reels_posted': 10 }
    })
    alice.company.share('db_input_goals', 'company_output')
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    expect(bob.database.companyConflicts()).toEqual([])
    expect(bob.database.getWorkspaceRecord('db_metrics', 'reels_posted')?.title).toBe('Personal reels')
    const companyMetric = bob.database.listWorkspaceRecords('db_metrics').find((metric) => metric.title === 'Company reels')!
    expect(companyMetric.id).not.toBe('reels_posted')
    expect(bob.database.getWorkspaceRecord('db_input_goals', 'company_output')?.metricIds).toEqual([companyMetric.id])
    expect(bob.database.list('observations').find((item) => item.id === 'personal_reels')?.metricId).toBe('reels_posted')
    bob.database.saveWorkspaceRecord('db_metrics', { ...companyMetric, title: 'Company reels updated' })
    alice.database.applyCompanyEvents(bob.database.companyEventsAfter(alice.database.companyEventCursors()))
    expect(alice.database.companyConflicts()).toEqual([])
    expect(alice.database.getWorkspaceRecord('db_metrics', 'reels_posted')?.title).toBe('Company reels updated')
  })

  it('promotes an existing matching personal metric and keeps both members\' daily logs', () => {
    const alice = profile()
    const bob = profile()
    for (const member of [alice, bob]) member.database.saveWorkspaceRecord('db_metrics', {
      id: 'focus_minutes', title: 'Focus minutes', status: 'Active', valueType: 'number', aggregation: 'sum'
    })
    alice.database.logObservation({ id: 'focus_sessions_2026-09-28', metricId: 'focus_minutes', date: '2026-09-28', numericValue: 45, source: 'time_tracking' })
    bob.database.logObservation({ id: 'focus_sessions_2026-09-28', metricId: 'focus_minutes', date: '2026-09-28', numericValue: 30, source: 'time_tracking' })
    alice.company.share('db_metrics', 'focus_minutes')
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    expect(bob.database.companyConflicts()).toEqual([])
    expect(bob.database.getWorkspaceRecord('db_metrics', 'focus_minutes')?.companyScope).toBe('company')
    expect(bob.database.list('observations').filter((item) => item.metricId === 'focus_minutes').map((item) => Number(item.numericValue)).sort()).toEqual([30, 45])
    alice.database.applyCompanyEvents(bob.database.companyEventsAfter(alice.database.companyEventCursors()))
    expect(alice.database.companyConflicts()).toEqual([])
    expect(alice.database.list('observations').filter((item) => item.metricId === 'focus_minutes')).toHaveLength(2)
  })

  it('repairs a queued first-share conflict once the same personal metric is recognized', () => {
    const alice = profile()
    const bob = profile()
    alice.database.saveWorkspaceRecord('db_metrics', { id: 'new_subs', title: 'New subs', status: 'Active', valueType: 'number', aggregation: 'sum' })
    bob.database.saveWorkspaceRecord('db_metrics', { id: 'new_subs', title: 'Old name', status: 'Active', valueType: 'number', aggregation: 'sum' })
    alice.company.share('db_metrics', 'new_subs')
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    expect(bob.database.companyConflicts()).toHaveLength(1)
    bob.database.saveWorkspaceRecord('db_metrics', { id: 'new_subs', title: 'New subs' })
    expect(bob.database.companyConflicts()).toEqual([])
    expect(bob.database.getWorkspaceRecord('db_metrics', 'new_subs')?.companyScope).toBe('company')
  })

  it('syncs only explicitly shared standalone metrics and their contributor-attributed logs', () => {
    const alice = profile()
    const bob = profile()
    alice.database.saveWorkspaceRecord('db_metrics', { id: 'company_calls', title: 'Company calls', status: 'Active', valueType: 'number', aggregation: 'sum' })
    alice.database.saveWorkspaceRecord('db_metrics', { id: 'private_calories', title: 'Private calories', status: 'Active', valueType: 'number', aggregation: 'sum' })
    alice.company.share('db_metrics', 'company_calls')
    alice.database.logObservation({ id: 'calls_monday', metricId: 'company_calls', date: '2026-09-28', numericValue: 4, source: 'manual' })
    const events = alice.database.companyEventsAfter({})
    expect(events.map((event) => event.recordId)).not.toContain('private_calories')
    expect(bob.database.applyCompanyEvents(events)).toBe(events.length)
    expect(bob.database.getWorkspaceRecord('db_metrics', 'company_calls')?.companyScope).toBe('company')
    expect(bob.database.getWorkspaceRecord('db_metrics', 'private_calories')).toBeUndefined()
    const observation = bob.database.list('observations').find((item) => item.metricId === 'company_calls')
    expect(observation?.numericValue).toBe(4)
    expect(observation?.contributorDeviceId).toBe(alice.database.companyDeviceId())
    expect(bob.database.applyCompanyEvents(events)).toBe(0)
  })

  it('settles concurrent record edits by itself: both sides end on the same newer edit, with no conflict to pick (owner 2026-10-21)', () => {
    const alice = profile()
    const bob = profile()
    alice.database.saveWorkspaceRecord('db_metrics', { id: 'shared_metric', title: 'Calls', status: 'Active', valueType: 'number', aggregation: 'sum' })
    alice.company.share('db_metrics', 'shared_metric')
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    const base = alice.database.companyEventCursors()
    alice.database.saveWorkspaceRecord('db_metrics', { id: 'shared_metric', title: 'Calls A', companyScope: 'company' })
    bob.database.saveWorkspaceRecord('db_metrics', { id: 'shared_metric', title: 'Calls B', companyScope: 'company' })
    alice.database.applyCompanyEvents(bob.database.companyEventsAfter(base))
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter(base))
    const a = alice.database.getWorkspaceRecord('db_metrics', 'shared_metric')?.title
    expect(['Calls A', 'Calls B']).toContain(a)
    expect(bob.database.getWorkspaceRecord('db_metrics', 'shared_metric')?.title).toBe(a)
    expect(alice.database.companyConflicts()).toHaveLength(0)
    expect(bob.database.companyConflicts()).toHaveLength(0)
    // identical edits made at once are simply the same: no conflict either
    alice.database.saveWorkspaceRecord('db_metrics', { id: 'shared_metric', title: 'Calls C', companyScope: 'company' })
    bob.database.saveWorkspaceRecord('db_metrics', { id: 'shared_metric', title: 'Calls C', companyScope: 'company' })
    const all = { [alice.database.companyDeviceId()]: 0, [bob.database.companyDeviceId()]: 0 }
    alice.database.applyCompanyEvents(bob.database.companyEventsAfter(all))
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter(all))
    expect(alice.database.getWorkspaceRecord('db_metrics', 'shared_metric')?.title).toBe('Calls C')
    expect(bob.database.getWorkspaceRecord('db_metrics', 'shared_metric')?.title).toBe('Calls C')
    expect(alice.database.companyConflicts()).toHaveLength(0)
  })

  it('combines two members on the same metric day without duplicating one member\'s edited value', () => {
    const alice = profile()
    const bob = profile()
    alice.database.saveWorkspaceRecord('db_metrics', { id: 'calls', title: 'Calls', status: 'Active', valueType: 'number', aggregation: 'sum' })
    alice.company.share('db_metrics', 'calls')
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    alice.database.logObservation({ id: 'a_calls', metricId: 'calls', date: '2026-09-28', numericValue: 2, source: 'manual' })
    bob.database.logObservation({ id: 'b_calls', metricId: 'calls', date: '2026-09-28', numericValue: 3, source: 'manual' })
    alice.database.applyCompanyEvents(bob.database.companyEventsAfter(alice.database.companyEventCursors()))
    const goal = { id: 'goal', title: 'Team calls', status: 'Active', metricIds: ['calls'], sourceTargets: { 'metric:calls': 10 }, startDate: '2026-09-28' }
    const completion = calculateHudInputGoalCompletion(goal, { observations: alice.database.list('observations'), metrics: alice.database.listWorkspaceRecords('db_metrics'), projects: [], tasks: [], habitLogs: [], workflowSteps: [], floors: [], timeZone: 'Asia/Bangkok' })
    expect(completion).toBe(50)
  })

  it('splits a shared outcome bonus by attributed work without syncing personal reward ledgers', () => {
    const alice = profile()
    const bob = profile()
    alice.database.saveWorkspaceRecord('db_metrics', { id: 'ship_count', title: 'Shipped', status: 'Active', valueType: 'number', aggregation: 'sum', target: 5 })
    alice.database.saveWorkspaceRecord('db_goals', { id: 'ship_outcome', title: 'Launch', status: 'Active', target: 1, completionCriteria: 'Launch is live', xpReward: 101, coinReward: 11 })
    alice.database.saveWorkspaceRecord('db_input_goals', { id: 'ship_input', title: 'Ship five', status: 'Active', progressMode: 'average_completion', metricIds: ['ship_count'], goalId: 'ship_outcome', sourceTargets: { 'metric:ship_count': 5 } })
    expect(alice.company.sharePreview('db_goals', 'ship_outcome').map((item) => item.databaseId)).toEqual(['db_goals'])
    alice.company.share('db_metrics', 'ship_count')
    alice.company.share('db_goals', 'ship_outcome')
    alice.company.share('db_input_goals', 'ship_input')
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    expect(bob.database.companyConflicts()).toEqual([])
    expect(bob.database.getWorkspaceRecord('db_metrics', 'ship_count')?.companyScope).toBe('company')
    alice.database.logObservation({ id: 'alice_ship', metricId: 'ship_count', date: '2026-09-28', numericValue: 2, source: 'manual' })
    bob.database.logObservation({ id: 'bob_ship', metricId: 'ship_count', date: '2026-09-28', numericValue: 3, source: 'manual' })
    expect(bob.database.companyEventsAfter(alice.database.companyEventCursors()).some((event) => event.kind === 'observation')).toBe(true)
    alice.database.applyCompanyEvents(bob.database.companyEventsAfter(alice.database.companyEventCursors()))
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter(bob.database.companyEventCursors()))
    expect(alice.database.list('observations').filter((item) => item.metricId === 'ship_count')).toHaveLength(2)
    const sourceTotal = (database: AppDatabase, sourceId: string, field: 'xp' | 'coins') =>
      database.list('rewardEvents').filter((event) => event.sourceId === sourceId).reduce((sum, event) => sum + Number(event[field]), 0)
    const inputBonus = alice.database.getProgressionSettings().sources.input_goal_completion
    expect(sourceTotal(alice.database, 'input_goal:ship_input:completion', 'coins')
      + sourceTotal(bob.database, 'input_goal:ship_input:completion', 'coins')).toBe(inputBonus.coins)
    alice.database.completeOutcomeGoal({ goalId: 'ship_outcome', mutationId: 'company-outcome-test' })
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter(bob.database.companyEventCursors()))
    expect(sourceTotal(alice.database, 'outcome_goal:ship_outcome:completion', 'xp')).toBe(40)
    expect(sourceTotal(bob.database, 'outcome_goal:ship_outcome:completion', 'xp')).toBe(61)
    expect(sourceTotal(alice.database, 'outcome_goal:ship_outcome:completion', 'coins')).toBe(4)
    expect(sourceTotal(bob.database, 'outcome_goal:ship_outcome:completion', 'coins')).toBe(7)
    expect(alice.database.companyEventsAfter({}).some((event) => event.databaseId === 'rewardEvents')).toBe(false)
  })
})
