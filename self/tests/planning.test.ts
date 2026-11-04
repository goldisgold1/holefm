import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { PlanningService, type PlannerCalendar } from '../src/main/planning-service.js'
import type { GoogleHudCalendarEvent } from '../src/main/google-calendar.js'
import { calculateHudInputGoalCompletion, calculateProjectProgress } from '../src/shared/hud.js'
import { localDateKey } from '../src/shared/dates.js'
import { CALENDAR_TASK_IMPORT_FROM_SETTING } from '../src/shared/planning-period.js'

const opened: AppDatabase[] = []
afterEach(() => { for (const database of opened.splice(0)) database.close() })

function setup(calendar?: PlannerCalendar) {
  const database = new AppDatabase(':memory:')
  opened.push(database)
  database.seed('nonexistent-test-doctrine')
  return { database, planning: new PlanningService(database, calendar) }
}

describe('Tasks and Projects planner', () => {
  it('puts an assigned dated Company task on the assignee calendar as one movable all-day event', async () => {
    const alice = setup()
    const events = new Map<string, GoogleHudCalendarEvent>()
    const calendar: PlannerCalendar = {
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async () => [...events.values()],
      getPlannerEvent: async (_calendarId, eventId) => events.get(eventId),
      savePlannerEvent: async ({ eventId, changes }) => {
        const remoteId = eventId ?? `event_${events.size + 1}`
        const event: GoogleHudCalendarEvent = { id: `primary:${remoteId}`, remoteId, calendarId: 'primary', calendarName: 'Main',
          title: changes.title, start: changes.start, end: changes.end, allDay: changes.allDay,
          colorId: changes.priority === 'mit' ? '11' : '6', etag: `v${events.size + 1}` }
        events.set(remoteId, event)
        return event
      },
      deletePlannerEvent: async (_calendarId, eventId) => { events.delete(eventId) }
    }
    const bob = setup(calendar)
    const bobId = bob.database.companyDeviceId()
    await alice.planning.saveTask({ id: 'assigned_day', title: 'Prepare launch', status: 'Scheduled',
      companyScope: 'company', assigneeDeviceIds: [bobId] })
    expect(alice.database.listCompanyWorkBlocks()).toHaveLength(0)
    expect(events.size).toBe(0)
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    await bob.planning.syncAssignedCompanyCalendar()
    expect(bob.database.listCompanyWorkBlocks()).toHaveLength(0)
    expect(events.size).toBe(0)
    await alice.planning.saveTask({ ...alice.database.getWorkspaceRecord('db_tasks', 'assigned_day')!, deadline: '2026-10-04' })
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter(bob.database.companyEventCursors()))
    await bob.planning.syncAssignedCompanyCalendar()
    expect([...events.values()][0]).toMatchObject({ title: 'Prepare launch', start: '2026-10-04', end: '2026-10-05', allDay: true })
    const originalBlock = bob.database.listCompanyWorkBlocks()[0]!
    expect(originalBlock).toMatchObject({ assigneeDeviceId: bobId, autoAllDay: true, calendarSyncStatus: 'synced' })
    await bob.planning.saveTask({ ...bob.database.getWorkspaceRecord('db_tasks', 'assigned_day')!, title: 'Prepare launch kit' })
    expect(bob.database.listCompanyWorkBlocks()[0]).toMatchObject({ id: originalBlock.id, autoAllDay: true })
    expect([...events.values()][0]?.title).toBe('Prepare launch kit')
    await bob.planning.saveWorkBlock({ id: 'new_session', taskId: 'assigned_day', assigneeDeviceId: bobId,
      start: '2026-10-04T09:00:00.000Z', end: '2026-10-04T10:00:00.000Z' })
    expect(bob.database.listCompanyWorkBlocks()).toHaveLength(1)
    expect(bob.database.listCompanyWorkBlocks()[0]).toMatchObject({ id: originalBlock.id, autoAllDay: false })
    expect([...events.values()][0]).toMatchObject({ start: '2026-10-04T09:00:00.000Z', allDay: false })
    await bob.planning.saveWorkBlock({ id: 'same_session_again', taskId: 'assigned_day', assigneeDeviceId: bobId,
      start: '2026-10-04T09:00:00.000Z', end: '2026-10-04T10:00:00.000Z' })
    expect(bob.database.listCompanyWorkBlocks()).toHaveLength(1)
  })

  it('adopts an unambiguous timed Calendar event and removes its all-day assignment placeholder', async () => {
    const events = new Map<string, GoogleHudCalendarEvent>()
    const calendar: PlannerCalendar = {
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async () => [...events.values()],
      getPlannerEvent: async (_calendarId, eventId) => events.get(eventId),
      savePlannerEvent: async ({ eventId, changes }) => {
        const remoteId = eventId ?? `event_${events.size + 1}`
        const event: GoogleHudCalendarEvent = { id: `primary:${remoteId}`, remoteId, calendarId: 'primary', calendarName: 'Main',
          title: changes.title, start: changes.start, end: changes.end, allDay: changes.allDay, colorId: '6', etag: 'v1' }
        events.set(remoteId, event)
        return event
      },
      deletePlannerEvent: async (_calendarId, eventId) => { events.delete(eventId) }
    }
    const { database, planning } = setup(calendar)
    database.setSetting(CALENDAR_TASK_IMPORT_FROM_SETTING, '2026-09-29')
    const me = database.companyDeviceId()
    await planning.saveTask({ id: 'assigned_task', title: 'Launch tests', status: 'Scheduled',
      companyScope: 'company', assigneeDeviceIds: [me], deadline: '2026-09-29' })
    const automatic = database.listCompanyWorkBlocks()[0]!
    expect(events.size).toBe(1)
    events.set('timed', { id: 'primary:timed', remoteId: 'timed', calendarId: 'primary', calendarName: 'Main',
      title: 'Launch tests', start: '2026-09-29T06:30:00.000Z', end: '2026-09-29T09:15:00.000Z',
      allDay: false, colorId: '6', etag: 'v2' })
    database.saveWorkspaceRecord('db_tasks', { id: 'calendar_import', title: 'Launch tests', status: 'Scheduled',
      calendarImportSource: 'google', calendarId: 'primary', calendarEventId: 'timed',
      scheduledStart: '2026-09-29T06:30:00.000Z' })

    await planning.list('2026-09-29', true)

    expect([...events.keys()]).toEqual(['timed'])
    expect(database.listCompanyWorkBlocks()).toHaveLength(1)
    expect(database.listCompanyWorkBlocks()[0]).toMatchObject({ id: automatic.id, taskId: 'assigned_task',
      start: '2026-09-29T06:30:00.000Z', end: '2026-09-29T09:15:00.000Z',
      autoAllDay: false, calendarEventId: 'timed', calendarSyncStatus: 'synced' })
    expect(database.listWorkspaceRecords('db_tasks').some((task) => task.id === 'calendar_import')).toBe(false)
    expect(database.getWorkspaceRecord('db_tasks', 'assigned_task')).toBeTruthy()
    await planning.list('2026-09-29', true)
    expect(database.listCompanyWorkBlocks()).toHaveLength(1)
    expect([...events.keys()]).toEqual(['timed'])
  })

  it('keeps each assignee calendar placement independent and syncs Company task and project order', async () => {
    const aliceEvents: GoogleHudCalendarEvent[] = []
    const bobEvents: GoogleHudCalendarEvent[] = []
    const calendarFor = (events: GoogleHudCalendarEvent[]): PlannerCalendar => ({
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async () => events,
      getPlannerEvent: async (_calendarId, eventId) => events.find((event) => event.remoteId === eventId),
      savePlannerEvent: async ({ eventId, changes }) => {
        const remoteId = eventId ?? `event_${events.length + 1}`
        const event: GoogleHudCalendarEvent = { id: `primary:${remoteId}`, remoteId, calendarId: 'primary', calendarName: 'Main',
          title: changes.title, start: changes.start, end: changes.end, allDay: changes.allDay, colorId: '6', etag: 'v1' }
        const index = events.findIndex((item) => item.remoteId === remoteId)
        if (index < 0) events.push(event)
        else events[index] = event
        return event
      },
      deletePlannerEvent: async (_calendarId, eventId) => { const index = events.findIndex((event) => event.remoteId === eventId); if (index >= 0) events.splice(index, 1) }
    })
    const alice = setup(calendarFor(aliceEvents))
    const bob = setup(calendarFor(bobEvents))
    const aliceId = alice.database.companyDeviceId()
    const bobId = bob.database.companyDeviceId()
    await alice.planning.saveProject({ id: 'company_project_a', title: 'First', companyScope: 'company', assigneeDeviceIds: [aliceId, bobId] })
    await alice.planning.saveProject({ id: 'company_project_b', title: 'Second', companyScope: 'company', assigneeDeviceIds: [aliceId, bobId] })
    await alice.planning.saveTask({ id: 'company_task_a', title: 'Shared', companyScope: 'company', status: 'Scheduled',
      assigneeDeviceIds: [aliceId, bobId], deadline: '2026-10-04' })
    await alice.planning.saveTask({ id: 'company_task_b', title: 'Undated', companyScope: 'company', status: 'Backlog',
      assigneeDeviceIds: [aliceId, bobId] })
    await alice.planning.saveTask({ id: 'company_task_c', title: 'Also undated', companyScope: 'company', status: 'Backlog',
      assigneeDeviceIds: [aliceId, bobId] })
    alice.planning.reorderCompanyRecords('db_tasks', 'backlog', ['company_task_c', 'company_task_b'])
    alice.planning.reorderCompanyRecords('db_tasks', 'month:unscheduled', ['company_task_b', 'company_task_c'])
    alice.planning.reorderCompanyRecords('db_projects', 'projects', ['company_project_b', 'company_project_a'])
    expect(aliceEvents).toHaveLength(1)
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    await bob.planning.syncAssignedCompanyCalendar()
    expect(bobEvents).toHaveLength(1)
    expect(bob.database.listCompanyWorkBlocks().filter((block) => block.assigneeDeviceId === bobId)).toHaveLength(1)
    expect(bob.database.getWorkspaceRecord('db_projects', 'company_project_b')?.companyOrderByGroup).toMatchObject({ projects: 1 })
    expect(bob.database.getWorkspaceRecord('db_projects', 'company_project_a')?.companyOrderByGroup).toMatchObject({ projects: 2 })
    expect(bob.database.getWorkspaceRecord('db_tasks', 'company_task_c')?.companyOrderByGroup).toMatchObject({ backlog: 1 })
    expect(bob.database.getWorkspaceRecord('db_tasks', 'company_task_b')?.companyOrderByGroup).toMatchObject({ backlog: 2 })
    expect(bob.database.getWorkspaceRecord('db_tasks', 'company_task_b')?.companyOrderByGroup).toMatchObject({ 'month:unscheduled': 1 })
    await bob.planning.saveWorkBlock({ id: 'bob_session', taskId: 'company_task_a', assigneeDeviceId: bobId,
      start: '2026-10-04T13:00:00.000Z', end: '2026-10-04T14:00:00.000Z' })
    expect(bobEvents[0]?.allDay).toBe(false)
    expect(aliceEvents[0]?.allDay).toBe(true)
    expect(alice.database.listCompanyWorkBlocks().filter((block) => block.assigneeDeviceId === aliceId)[0]?.autoAllDay).toBe(true)
  })
  it('removes only exact duplicate work blocks and the redundant assignee calendar event', async () => {
    const events = new Map<string, GoogleHudCalendarEvent>()
    const calendar: PlannerCalendar = {
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async () => [...events.values()],
      getPlannerEvent: async (_calendarId, eventId) => events.get(eventId),
      savePlannerEvent: async () => { throw new Error('unexpected write') },
      deletePlannerEvent: async (_calendarId, eventId) => { events.delete(eventId) }
    }
    const { database, planning } = setup(calendar)
    const me = database.companyDeviceId()
    await planning.saveTask({ id: 'one_task', title: 'Clean the accounts up', companyScope: 'company', assigneeDeviceIds: [me] })
    for (const id of ['a', 'b']) {
      events.set(id, { id: `primary:${id}`, remoteId: id, calendarId: 'primary', calendarName: 'Main',
        title: 'Clean the accounts up', start: '2026-09-30T09:00:00.000Z', end: '2026-09-30T09:30:00.000Z',
        allDay: false, colorId: '6', etag: 'v1' })
      database.saveCompanyWorkBlock({ id, taskId: 'one_task', assigneeDeviceId: me,
        start: '2026-09-30T09:00:00.000Z', end: '2026-09-30T09:30:00.000Z',
        calendarId: 'primary', calendarEventId: id, calendarSyncStatus: 'synced' })
    }
    await planning.syncAssignedCompanyCalendar()
    expect(database.listCompanyWorkBlocks()).toHaveLength(1)
    expect(events.size).toBe(1)
    expect(database.getWorkspaceRecord('db_tasks', 'one_task')).toBeTruthy()
    database.saveCompanyWorkBlock({ ...database.listCompanyWorkBlocks()[0]!, id: 'same_event_copy' })
    await planning.syncAssignedCompanyCalendar()
    expect(database.listCompanyWorkBlocks()).toHaveLength(1)
    expect(events.size).toBe(1)
  })
  it('loads an older completed Calendar month including legacy MIT color without awarding fresh XP', async () => {
    const start = '2024-11-20'
    const events: GoogleHudCalendarEvent[] = [{
      id: 'calendar_1:old_1', remoteId: 'old_1', calendarId: 'calendar_1', calendarName: 'Main',
      title: 'Finished task (done)', start, end: '2024-11-21', allDay: true, colorId: '4', etag: 'version_1'
    }]
    let fetchedRange: [string, string] | undefined
    const calendar: PlannerCalendar = {
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async (from, until) => { fetchedRange = [from, until]; return events },
      getPlannerEvent: async () => events[0],
      savePlannerEvent: async () => { throw new Error('unexpected write') },
      deletePlannerEvent: async () => { throw new Error('unexpected delete') }
    }
    const { database, planning } = setup(calendar)
    database.setSetting(CALENDAR_TASK_IMPORT_FROM_SETTING, '2024-11-01')
    const before = database.list('rewardEvents').length
    const snapshot = await planning.list('2024-11-01', true, 'month')
    expect(fetchedRange).toEqual(['2024-11-01', '2024-11-30'])
    expect(snapshot.tasks).toHaveLength(1)
    expect(snapshot.tasks[0]).toMatchObject({ title: 'Finished task', status: 'Done', priority: 'mit' })
    expect(database.list('rewardEvents')).toHaveLength(before)
  })

  it('hides old imported Calendar tasks without deleting history and lets the cutoff reveal them again', async () => {
    const { database, planning } = setup()
    database.setSetting(CALENDAR_TASK_IMPORT_FROM_SETTING, '2026-09-28')
    database.saveWorkspaceRecord('db_tasks', { id: 'calendar_old', title: 'Old Calendar task', status: 'Done', scheduledStart: '2026-08-01', calendarImportSource: 'google' })
    database.saveWorkspaceRecord('db_tasks', { id: 'personal_old', title: 'Personal old task', status: 'Done', scheduledStart: '2026-08-01' })
    expect((await planning.list('2026-08-01')).tasks.map((task) => task.id)).toEqual(['personal_old'])
    expect(database.getWorkspaceRecord('db_tasks', 'calendar_old')).toBeTruthy()
    database.setSetting(CALENDAR_TASK_IMPORT_FROM_SETTING, '2026-08-01')
    expect((await planning.list('2026-08-01')).tasks.map((task) => task.id)).toEqual(expect.arrayContaining(['calendar_old', 'personal_old']))
  })

  it('moves selected tasks and assigns a Project in one local transaction without changing completion rewards', async () => {
    const { database, planning } = setup()
    const project = await planning.saveProject({ id: 'project_plan', title: 'Plan', status: 'Active', metricIds: [] })
    const start = new Date('2026-09-20T09:15:00')
    const task = await planning.saveTask({ id: 'task_plan', title: 'Build', status: 'Done', priority: 'mit', scheduledStart: start.toISOString(), scheduledEnd: new Date(start.getTime() + 90 * 60_000).toISOString() })
    const before = database.list('rewardEvents').length
    const moved = (await planning.batchUpdateTasks({ ids: [task.id], projectId: project.id, date: '2026-09-27' }))[0]!
    expect(moved).toMatchObject({ id: task.id, projectId: project.id, status: 'Done' })
    expect(new Date(String(moved.scheduledStart)).getHours()).toBe(9)
    expect(Date.parse(String(moved.scheduledEnd)) - Date.parse(String(moved.scheduledStart))).toBe(90 * 60_000)
    expect(database.list('rewardEvents')).toHaveLength(before)
  })

  it('moves a Company task day without creating duplicate timed work sessions', async () => {
    const { database, planning } = setup()
    const me = database.companyDeviceId()
    const task = await planning.saveTask({ id: 'shared_task', title: 'Team launch', status: 'Backlog',
      priority: 'mit', companyScope: 'company', assigneeDeviceIds: [me] })
    await planning.batchUpdateTasks({ ids: [task.id], date: '2026-09-28' })
    await planning.batchUpdateTasks({ ids: [task.id], date: '2026-09-29' })
    const shared = database.getWorkspaceRecord('db_tasks', task.id)!
    expect(shared.scheduledStart).toBeUndefined()
    expect(shared.deadline).toBe('2026-09-29')
    const blocks = database.listCompanyWorkBlocks()
    expect(blocks).toHaveLength(1)
    expect(blocks.every((block) => block.assigneeDeviceId === me)).toBe(true)
    expect(blocks[0]).toMatchObject({ start: '2026-09-29', end: '2026-09-30', autoAllDay: true })
  })

  it('persists a standalone Project and Task, then rewards a completion only once in its Area', async () => {
    const { database, planning } = setup()
    const project = await planning.saveProject({ id: 'project_fitness', title: 'Learn JKD', status: 'Active', areaId: 'area_fitness', metricIds: [] })
    expect(project.title).toBe('Learn JKD')
    const task = await planning.saveTask({ id: 'task_jkd', title: 'Practice footwork', projectId: project.id, status: 'Backlog', priority: 'mit' })
    expect(database.resolveAreaId('db_tasks', task.id)).toBe('area_fitness')
    await planning.saveTask({ ...task, status: 'Done' })
    const rewardCount = database.list('rewardEvents').length
    await planning.saveTask({ ...task, status: 'Done' })
    expect(database.list('rewardEvents')).toHaveLength(rewardCount)
    const progress = calculateProjectProgress(project, {
      observations: [], floors: [], metrics: [], projects: [project], tasks: database.listWorkspaceRecords('db_tasks'), habitLogs: [], workflowSteps: []
    })
    expect(progress).toMatchObject({ completion: 100, tasksDone: 1, tasksTotal: 1 })
  })

  it('rolls a Project into its parent Input Goal without counting its KPI twice', async () => {
    const { database, planning } = setup()
    database.saveWorkspaceRecord('db_goals', { id: 'goal_work', title: 'Business', status: 'Active', target: 1, completionCriteria: 'Profitable' })
    database.saveWorkspaceRecord('db_metrics', { id: 'metric_sales', title: 'Sales', status: 'Active', unit: 'count', valueType: 'number', aggregation: 'sum' })
    database.saveWorkspaceRecord('db_input_goals', {
      id: 'input_sales', title: 'Sales engine', status: 'Active', goalId: 'goal_work', progressMode: 'average_completion',
      metricIds: ['metric_sales'], sourceTargets: { 'metric:metric_sales': 10 }, startDate: localDateKey()
    })
    const project = await planning.saveProject({ id: 'project_sales', title: 'Outbound', status: 'Active', inputGoalIds: ['input_sales'], metricIds: ['metric_sales'], sourceTargets: { 'metric:metric_sales': 10 }, startDate: localDateKey() })
    await planning.saveTask({ id: 'task_sales', title: 'Send outreach', status: 'Done', projectId: project.id, priority: 'secondary' })
    database.logObservation({ id: 'observation_sales', metricId: 'metric_sales', date: localDateKey(), numericValue: 5, source: 'manual' })
    const input = database.getWorkspaceRecord('db_input_goals', 'input_sales')!
    const context = {
      observations: database.list('observations'), floors: [], metrics: database.listWorkspaceRecords('db_metrics'),
      projects: database.listWorkspaceRecords('db_projects'), tasks: database.listWorkspaceRecords('db_tasks'), habitLogs: [], workflowSteps: []
    }
    expect(calculateProjectProgress(project, context).completion).toBe(75)
    expect(calculateHudInputGoalCompletion(input, context)).toBe(75)
  })

  it('keeps one stable task for a Calendar event and archives it when removed', async () => {
    const events = new Map<string, GoogleHudCalendarEvent>()
    const day = localDateKey()
    events.set('remote_1', {
      id: 'calendar_1:remote_1', remoteId: 'remote_1', calendarId: 'calendar_1', calendarName: 'Main',
      title: 'MIT task', start: day, end: new Date(Date.parse(`${day}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10),
      allDay: true, colorId: '11', etag: 'version_1'
    })
    const calendar: PlannerCalendar = {
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async () => [...events.values()],
      getPlannerEvent: async (_calendarId, eventId) => events.get(eventId),
      savePlannerEvent: async () => { throw new Error('unexpected write') },
      deletePlannerEvent: async () => { throw new Error('unexpected delete') }
    }
    const { database, planning } = setup(calendar)
    await planning.syncWeek(day)
    await planning.syncWeek(day)
    expect(database.listWorkspaceRecords('db_tasks')).toHaveLength(1)
    events.delete('remote_1')
    await planning.syncWeek(day)
    expect(database.listWorkspaceRecords('db_tasks')).toHaveLength(0)
    expect(database.listWorkspaceRecordWrappers('db_tasks').some((entry) => entry.archived === true)).toBe(true)
  })

  it('removes deleted overdue Calendar imports even when syncing a later week', async () => {
    const today = localDateKey()
    const oldDay = new Date(Date.parse(`${today}T00:00:00Z`) - 14 * 86_400_000).toISOString().slice(0, 10)
    const events = new Map<string, GoogleHudCalendarEvent>([['old', {
      id: 'calendar_1:old', remoteId: 'old', calendarId: 'calendar_1', calendarName: 'Main',
      title: 'Old recurring occurrence', start: oldDay, end: oldDay, allDay: true, colorId: '11', etag: 'first'
    }]])
    const calendar: PlannerCalendar = {
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async () => [],
      getPlannerEvent: async (_calendarId, eventId) => events.get(eventId),
      savePlannerEvent: async () => { throw new Error('unexpected write') },
      deletePlannerEvent: async () => { throw new Error('unexpected delete') }
    }
    const { database, planning } = setup(calendar)
    database.setSetting(CALENDAR_TASK_IMPORT_FROM_SETTING, oldDay)
    database.saveWorkspaceRecord('db_tasks', { id: 'calendar_old_occurrence', title: 'Old recurring occurrence', status: 'Scheduled',
      scheduledStart: oldDay, calendarImportSource: 'google', calendarId: 'calendar_1', calendarEventId: 'old', calendarSyncStatus: 'synced' })
    events.clear()
    await planning.syncWeek(today)
    expect(database.listWorkspaceRecords('db_tasks').some((task) => task.id === 'calendar_old_occurrence')).toBe(false)
  })

  it('clears a deleted recurring series even when an occurrence needed color attention', async () => {
    const today = localDateKey()
    const calendar: PlannerCalendar = {
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async () => [],
      getPlannerEvent: async () => undefined,
      savePlannerEvent: async () => { throw new Error('unexpected write') },
      deletePlannerEvent: async () => { throw new Error('unexpected delete') }
    }
    const { database, planning } = setup(calendar)
    database.setSetting(CALENDAR_TASK_IMPORT_FROM_SETTING, today)
    for (const [index, day] of [today, new Date(Date.parse(`${today}T00:00:00Z`) + 7 * 86_400_000).toISOString().slice(0, 10)].entries()) {
      database.saveWorkspaceRecord('db_tasks', { id: `calendar_campaign_${index}`, title: 'Weekly Campaign Setup', status: 'Scheduled',
        scheduledStart: day, calendarImportSource: 'google', calendarId: 'calendar_1',
        calendarEventId: `series_2026092${index}T070000Z`, calendarSyncStatus: index === 0 ? 'needs_attention' : 'synced' })
    }
    await planning.syncWeek(today)
    expect(database.listWorkspaceRecords('db_tasks')).toHaveLength(0)
  })

  it('removes a Calendar import when its task color is cleared and allows local archive after deletion', async () => {
    const day = localDateKey()
    const event: GoogleHudCalendarEvent = { id: 'calendar_1:changed', remoteId: 'changed', calendarId: 'calendar_1', calendarName: 'Main',
      title: 'No longer a task', start: day, end: day, allDay: true, colorId: '1', etag: 'uncolored' }
    const calendar: PlannerCalendar = {
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async () => [],
      getPlannerEvent: async (_calendarId, eventId) => eventId === 'changed' ? event : undefined,
      savePlannerEvent: async () => { throw new Error('unexpected write') },
      deletePlannerEvent: async () => { throw new Error('unexpected delete') }
    }
    const { database, planning } = setup(calendar)
    database.setSetting(CALENDAR_TASK_IMPORT_FROM_SETTING, day)
    database.saveWorkspaceRecord('db_tasks', { id: 'calendar_changed', title: event.title, status: 'Scheduled', scheduledStart: day,
      calendarImportSource: 'google', calendarId: 'calendar_1', calendarEventId: 'changed', calendarSyncStatus: 'needs_attention' })
    await planning.syncWeek(day)
    expect(database.listWorkspaceRecords('db_tasks').some((task) => task.id === 'calendar_changed')).toBe(false)
    database.saveWorkspaceRecord('db_tasks', { id: 'calendar_deleted', title: 'Deleted event', status: 'Scheduled', scheduledStart: day,
      calendarImportSource: 'google', calendarId: 'calendar_1', calendarEventId: 'deleted', calendarSyncStatus: 'synced' })
    await planning.archiveTask('calendar_deleted', true)
    expect(database.listWorkspaceRecords('db_tasks').some((task) => task.id === 'calendar_deleted')).toBe(false)
  })

  it('syncs a task rename both ways; a concurrent Calendar rename wins with no conflict, and a done tick still syncs (owner 2026-10-22)', async () => {
    const day = localDateKey()
    let lastChanges: { done?: boolean } | undefined
    let version = 1
    let event: GoogleHudCalendarEvent = {
      id: 'calendar_1:remote_2', remoteId: 'remote_2', calendarId: 'calendar_1', calendarName: 'Main',
      title: 'Original', start: day, end: new Date(Date.parse(`${day}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10),
      allDay: true, colorId: '11', etag: 'version_1'
    }
    const calendar: PlannerCalendar = {
      state: async () => ({ status: 'connected' } as Awaited<ReturnType<PlannerCalendar['state']>>),
      listPlannerEvents: async () => [event],
      getPlannerEvent: async () => event,
      savePlannerEvent: async ({ changes }) => {
        version += 1
        lastChanges = changes
        event = { ...event, title: changes.title, start: changes.start, end: changes.end, etag: `version_${version}` }
        return event
      },
      deletePlannerEvent: async () => { throw new Error('unexpected delete') }
    }
    const { database, planning } = setup(calendar)
    await planning.syncWeek(day)
    const original = database.listWorkspaceRecords('db_tasks')[0]!
    await planning.saveTask({ ...original, title: 'My rename' })
    expect(event.title).toBe('My rename')
    const saved = database.getWorkspaceRecord('db_tasks', original.id)!
    event = { ...event, title: 'Calendar rename', etag: 'version_3' }
    await planning.saveTask({ ...saved, title: 'Concurrent rename' })
    expect(database.getWorkspaceRecord('db_tasks', original.id)?.calendarSyncStatus).toBe('synced')
    expect(database.getWorkspaceRecord('db_tasks', original.id)?.title).toBe('Calendar rename')
    expect(event.title).toBe('Calendar rename')
    // a done tick in Self after Calendar moved the event: Calendar keeps its title, the event gets marked done
    event = { ...event, title: 'Calendar rename 2', etag: 'version_9' }
    const current = database.getWorkspaceRecord('db_tasks', original.id)!
    await planning.saveTask({ ...current, title: 'Self rename 2', status: 'Done' })
    const after = database.getWorkspaceRecord('db_tasks', original.id)!
    expect(after.calendarSyncStatus).toBe('synced')
    expect(after.status).toBe('Done')
    expect(after.title).toBe('Calendar rename 2')
    expect(lastChanges?.done).toBe(true)
  })
})
