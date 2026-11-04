import { describe, expect, it } from 'vitest'
import type { EntityRecord } from '../src/shared/contracts.js'
import {
  buildHudGoalProgress,
  buildHudKpi,
  buildHudScores,
  buildHudTaskScopes,
  calculateConfiguredOutcomeProgress,
  calculateHudKpiCompletion,
  groupHudKpisByInputGoal,
  hudDateKey,
  hudWeekBounds,
  normalizeGoogleCalendarEvent,
  resolveHudKpiCadence,
  resolveHudKpiEdit,
  selectHudCalendarState,
  weightedActiveInputGoalProgress,
  type HudCalendarEvent
} from '../src/shared/hud.js'

const bangkok = 'Asia/Bangkok'

describe('HUD time boundaries', () => {
  it('changes Monday weeks at Bangkok midnight rather than UTC midnight', () => {
    const sunday = '2026-08-23T16:59:59.000Z'
    const monday = '2026-08-23T17:00:00.000Z'

    expect(hudDateKey(sunday, bangkok)).toBe('2026-08-23')
    expect(hudWeekBounds(sunday, bangkok)).toEqual({ startDate: '2026-08-17', endDate: '2026-08-23' })
    expect(hudDateKey(monday, bangkok)).toBe('2026-08-24')
    expect(hudWeekBounds(monday, bangkok)).toEqual({ startDate: '2026-08-24', endDate: '2026-08-30' })
  })

  it('rolls a chosen execution-week anchor forward in exact seven-day windows', () => {
    expect(hudWeekBounds('2026-08-24', bangkok, '2026-08-21')).toEqual({ startDate: '2026-08-21', endDate: '2026-08-27' })
    expect(hudWeekBounds('2026-08-28', bangkok, '2026-08-21')).toEqual({ startDate: '2026-08-28', endDate: '2026-09-03' })
  })
})

describe('HUD KPI model', () => {
  it('uses floor cadence first and routes standalone weekly metrics correctly', () => {
    expect(resolveHudKpiCadence({ inputFrequency: 'daily' }, { cadence: 'weekly' })).toBe('weekly')
    expect(resolveHudKpiCadence({ inputFrequency: 'weekly' })).toBe('weekly')
    expect(resolveHudKpiCadence({ inputFrequency: 'monthly' })).toBeNull()
  })

  it('builds a Monday-bounded weekly KPI and overlays the live today value', () => {
    const kpi = buildHudKpi({
      metric: { id: 'reels', name: 'Reels', unit: 'reels', valueType: 'number', aggregation: 'sum', inputFrequency: 'weekly', targetMax: 20 },
      observations: [
        { metricId: 'reels', date: '2026-08-23', numericValue: 9, booleanValue: null, createdAt: '2026-08-23T10:00:00Z', updatedAt: '2026-08-23T10:00:00Z' },
        { metricId: 'reels', date: '2026-08-24', numericValue: 2, booleanValue: null, createdAt: '2026-08-24T01:00:00Z', updatedAt: '2026-08-24T01:00:00Z' }
      ],
      now: '2026-08-24T01:00:00+07:00',
      timeZone: bangkok,
      liveTodayValue: 5
    })

    expect(kpi).toMatchObject({ cadence: 'weekly', todayValue: 5, periodValue: 5, target: 20, completion: 25 })
  })

  it('excludes observations before a custom execution-week start', () => {
    const kpi = buildHudKpi({
      metric: { id: 'reels', name: 'Reels', valueType: 'number', aggregation: 'sum', inputFrequency: 'weekly', targetMax: 20 },
      observations: [
        { metricId: 'reels', date: '2026-08-20', numericValue: 9, booleanValue: null, createdAt: '2026-08-20T10:00:00Z', updatedAt: '2026-08-20T10:00:00Z' },
        { metricId: 'reels', date: '2026-08-21', numericValue: 4, booleanValue: null, createdAt: '2026-08-21T10:00:00Z', updatedAt: '2026-08-21T10:00:00Z' }
      ],
      now: '2026-08-21',
      timeZone: bangkok,
      weekAnchorStart: '2026-08-21'
    })
    expect(kpi).toMatchObject({ periodValue: 4, completion: 20 })
  })

  it('adds daily calorie deficits across the custom execution week', () => {
    const kpi = buildHudKpi({
      metric: { id: 'calorie_deficit', name: 'Calorie deficit', unit: 'kcal', valueType: 'number', aggregation: 'sum', inputFrequency: 'daily' },
      floor: { cadence: 'weekly', desiredFloor: 6_000 },
      observations: [
        { metricId: 'calorie_deficit', date: '2026-08-23', numericValue: 487.5, booleanValue: null, createdAt: '2026-08-23T13:12:11Z', updatedAt: '2026-08-23T13:12:11Z' },
        { metricId: 'calorie_deficit', date: '2026-08-24', numericValue: 12.5, booleanValue: null, createdAt: '2026-08-25T08:39:41Z', updatedAt: '2026-08-25T08:39:41Z' }
      ],
      now: '2026-08-25T17:00:00+07:00',
      timeZone: bangkok,
      weekAnchorStart: '2026-08-23'
    })

    expect(kpi).toMatchObject({ cadence: 'weekly', todayValue: null, periodValue: 500, target: 6_000 })
  })

  it('scores lower-better and target-range KPI values without exceeding 100', () => {
    expect(calculateHudKpiCompletion({ current: 8, target: 5, direction: 'lower_better' })).toBe(62.5)
    expect(calculateHudKpiCompletion({ current: 4, target: 5, direction: 'lower_better' })).toBe(100)
    expect(calculateHudKpiCompletion({ current: 8, target: 7, targetMin: 7, targetMax: 9, direction: 'target_range' })).toBe(100)
    expect(calculateHudKpiCompletion({ current: 6, target: 7, targetMin: 7, targetMax: 9, direction: 'target_range' })).toBeCloseTo(85.714, 2)
  })

  it('creates safe numeric and boolean edit values', () => {
    expect(resolveHudKpiEdit({ metricId: 'reels', valueType: 'number', date: '2026-08-24', mode: 'increment', currentTodayValue: 2, delta: -3, minimum: 0 })).toMatchObject({ numericValue: 0, booleanValue: null })
    expect(resolveHudKpiEdit({ metricId: 'workout', valueType: 'boolean', date: '2026-08-24', mode: 'toggle', currentTodayValue: false })).toMatchObject({ numericValue: null, booleanValue: true })
    expect(() => resolveHudKpiEdit({ metricId: 'workout', valueType: 'boolean', date: '2026-08-24', mode: 'increment', currentTodayValue: false })).toThrow(/cannot be incremented/i)
  })

  it('averages daily and weekly score inputs independently', () => {
    const base = { metricId: 'a', name: 'A', unit: '', valueType: 'number' as const, aggregation: 'sum' as const, todayValue: 0, periodValue: 0, target: 1, step: 1, editable: true }
    expect(buildHudScores([
      { ...base, cadence: 'daily', completion: 50 },
      { ...base, metricId: 'b', cadence: 'daily', completion: 100 },
      { ...base, metricId: 'c', cadence: 'weekly', completion: 40 }
    ])).toEqual({ today: 75, week: 40 })
  })
})

describe('HUD goal progress', () => {
  const observations = [
    { id: 'metric_a', metricId: 'reels', date: '2026-08-24', numericValue: 5, booleanValue: null, createdAt: '2026-08-24T01:00:00Z', updatedAt: '2026-08-24T01:00:00Z' }
  ]
  const inputGoals: EntityRecord[] = [
    { id: 'input_metric', title: 'Produce', goalId: 'goal', status: 'Active', metricIds: ['reels'], sourceTargets: { 'metric:reels': 10 }, progressMode: 'average_completion', weight: 3, endDate: '2026-09-03' },
    { id: 'input_task', title: 'Ship', goalId: 'goal', status: 'Active', taskIds: ['task_done'], sourceTargets: { 'task:task_done': 1 }, progressMode: 'average_completion', weight: 1 },
    { id: 'input_paused', title: 'Ignored', goalId: 'goal', status: 'Paused', metricIds: ['reels'], sourceTargets: { 'metric:reels': 1 }, weight: 100 }
  ]
  const context = {
    observations,
    floors: [],
    metrics: [{ id: 'reels', title: 'Reels', target: 10, unit: 'reels' }],
    projects: [],
    tasks: [{ id: 'task_done', title: 'Done', status: 'Done', completedAt: '2026-08-24T02:00:00Z' }],
    habits: [],
    habitLogs: [],
    workflowSteps: [],
    timeZone: bangkok,
    now: '2026-08-24'
  }

  it('weights only active linked input goals', () => {
    expect(weightedActiveInputGoalProgress('goal', inputGoals, context)).toMatchObject({ completion: 62.5 })
  })

  it('calculates configured outcomes in either direction', () => {
    expect(calculateConfiguredOutcomeProgress(0, 10_000, 2_500)).toBe(25)
    expect(calculateConfiguredOutcomeProgress(20, 10, 15)).toBe(50)
  })

  it('builds active Input Goal cards with direct progress and evidence', () => {
    const goals = buildHudGoalProgress(inputGoals, context)

    expect(goals.map((goal) => goal.id)).toEqual(['input_metric', 'input_task'])
    expect(goals[0]).toMatchObject({
      id: 'input_metric',
      title: 'Produce',
      inputCompletion: 50,
      outcomeCompletion: null,
      inputSummary: 'Reels 5/10 reels',
      deadline: '2026-09-03',
      daysLeft: 10
    })
    expect(goals[1]).toMatchObject({
      id: 'input_task',
      inputCompletion: 100,
      inputSummary: 'Done 1/1 done'
    })
    expect(goals.some((goal) => goal.id === 'goal' || goal.id === 'input_paused')).toBe(false)
  })
})

describe('HUD KPI goal grouping', () => {
  const kpi = (metricId: string, cadence: 'daily' | 'weekly' = 'daily') => ({
    metricId,
    name: metricId,
    unit: 'count',
    valueType: 'number' as const,
    cadence,
    aggregation: 'sum' as const,
    todayValue: 0,
    periodValue: 0,
    target: 10,
    completion: 0,
    step: 1,
    editable: true
  })
  const goal = (id: string, title: string, metricIds: string[], inputCompletion: number) => ({
    id,
    title,
    priority: 'High',
    inputCompletion,
    outcomeCompletion: null,
    inputSummary: '',
    drivers: metricIds.map((metricId) => ({ kind: 'metric' as const, id: metricId, name: metricId, current: 0, target: 10, unit: 'count', completion: 0 })),
    todayProgressDelta: 0,
    progressStreak: 0,
    inactiveDays: 0,
    momentumState: 'neutral' as const,
    momentumWarning: false,
    momentumMessage: ''
  })

  it('puts each KPI under its highest-priority linked input goal and retains unlinked KPIs', () => {
    const halfDone = { ...kpi('deepwork'), completion: 50 }
    const groups = groupHudKpisByInputGoal(
      [kpi('reels'), kpi('workout'), halfDone],
      [goal('growth', 'Build the content engine', ['reels', 'deepwork'], 42), goal('health', 'Reach the fitness floor', ['workout', 'deepwork'], 25)]
    )

    expect(groups.map((group) => ({ title: group.title, metrics: group.kpis.map((item) => item.metricId) }))).toEqual([
      { title: 'Build the content engine', metrics: ['reels', 'deepwork'] },
      { title: 'Reach the fitness floor', metrics: ['workout'] }
    ])
    expect(groups[0]?.periodCompletion).toBe(25)

    const withOther = groupHudKpisByInputGoal([kpi('reels'), kpi('sleep')], [goal('growth', 'Build the content engine', ['reels'], 42)])
    expect(withOther.at(-1)).toMatchObject({ title: 'Other KPIs', unassigned: true })
    expect(withOther.at(-1)?.kpis.map((item) => item.metricId)).toEqual(['sleep'])
  })
})

describe('HUD task scopes', () => {
  it('builds deterministic Today, Inbox, and Monday-based This Week lists', () => {
    const scopes = buildHudTaskScopes([
      { id: 'monday', title: 'Monday work', status: 'Scheduled', scheduledStart: '2026-08-24T09:00:00+07:00', priority: 'Low' },
      { id: 'focused', title: 'Focused work', status: 'Doing', keyAction: true, scheduledStart: '2026-08-24T10:00:00+07:00' },
      { id: 'overdue', title: 'Sunday carryover', status: 'Active', scheduledStart: '2026-08-23T23:00:00+07:00', priority: 'High' },
      { id: 'inbox', title: 'Unscheduled', status: 'Backlog' },
      { id: 'sunday', title: 'End of week', status: 'Scheduled', scheduledStart: '2026-08-30T09:00:00+07:00' },
      { id: 'done', title: 'Hidden', status: 'Done', scheduledStart: '2026-08-24T08:00:00+07:00' }
    ], {
      now: '2026-08-23T17:30:00.000Z',
      timeZone: bangkok,
      activeFocusTaskId: 'focused'
    })

    expect(scopes.today.map((task) => task.id)).toEqual(['focused', 'overdue', 'monday'])
    expect(scopes.inbox.map((task) => task.id)).toEqual(['inbox'])
    expect(scopes.thisWeek.map((task) => task.id)).toEqual(['focused', 'monday', 'sunday'])
    expect(scopes.today[0]).toMatchObject({ focused: true, keyAction: true, priority: 'Medium' })
  })
})

describe('HUD Google Calendar selection', () => {
  function google(id: string, summary: string, start: string, end: string, status = 'confirmed') {
    return normalizeGoogleCalendarEvent({ id, summary, status, start: { dateTime: start }, end: { dateTime: end } }, { calendarId: 'primary' })!
  }

  it('selects the current and next event and reports extra overlaps', () => {
    const events = [
      google('break', 'Break', '2026-08-24T14:00:00+07:00', '2026-08-24T15:00:00+07:00'),
      google('overlap', 'Overlapping call', '2026-08-24T14:30:00+07:00', '2026-08-24T15:30:00+07:00'),
      google('next', 'Deep work', '2026-08-24T16:00:00+07:00', '2026-08-24T17:00:00+07:00'),
      google('cancelled', 'Cancelled', '2026-08-24T13:00:00+07:00', '2026-08-24T16:00:00+07:00', 'cancelled')
    ].filter(Boolean)

    const state = selectHudCalendarState(events, {
      now: '2026-08-24T14:45:00+07:00',
      timeZone: bangkok,
      status: 'connected',
      lastSyncedAt: '2026-08-24T14:44:00+07:00'
    })

    expect(state.current?.title).toBe('Overlapping call')
    expect(state.next?.title).toBe('Deep work')
    expect(state.overlapCount).toBe(1)
    expect(state.stale).toBe(false)
  })

  it('handles Google all-day exclusive end dates at Bangkok midnight', () => {
    const allDay = normalizeGoogleCalendarEvent({
      id: 'holiday',
      summary: 'Holiday',
      start: { date: '2026-08-24' },
      end: { date: '2026-08-25' }
    }, { calendarId: 'primary' })!
    const local: HudCalendarEvent = {
      id: 'local-next',
      calendarId: 'local',
      title: 'Tomorrow',
      start: '2026-08-25T09:00:00+07:00',
      end: '2026-08-25T10:00:00+07:00'
    }

    expect(selectHudCalendarState([allDay, local], { now: '2026-08-24T00:00:00+07:00', timeZone: bangkok }).current?.title).toBe('Holiday')
    expect(selectHudCalendarState([allDay, local], { now: '2026-08-25T00:00:00+07:00', timeZone: bangkok }).current).toBeNull()
  })
})
