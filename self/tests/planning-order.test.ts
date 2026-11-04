import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { PlanningService } from '../src/main/planning-service.js'
import { mergePlanningOrder, moveBefore, orderedPlanningRecords } from '../src/shared/planning-order.js'

const opened: AppDatabase[] = []
afterEach(() => opened.splice(0).forEach((database) => database.close()))
function setup() {
  const database = new AppDatabase(':memory:')
  opened.push(database)
  database.seed('nonexistent-test-doctrine')
  return { database, planning: new PlanningService(database) }
}

describe('universal planning order', () => {
  it('moves before a row or to the end without creating copies, and retains filtered-out slots', () => {
    expect(moveBefore(['a', 'b', 'c'], 'c', 'a')).toEqual(['c', 'a', 'b'])
    expect(moveBefore(['a', 'b', 'c'], 'a')).toEqual(['b', 'c', 'a'])
    expect(mergePlanningOrder(['a', 'hidden', 'b', 'c'], ['c', 'a', 'b'])).toEqual(['c', 'hidden', 'a', 'b'])
  })

  it('persists mixed personal/Company ordering, preserves dates and hidden items, and syncs only Company records', async () => {
    const alice = setup(), bob = setup()
    const day = '2026-09-30', group = `day:${day}`
    await alice.planning.saveTask({ id: 'personal', title: 'Personal', scheduledStart: `${day}T08:00:00Z`, scheduledEnd: `${day}T09:00:00Z`, companyScope: 'personal' })
    for (const id of ['shared', 'hidden']) await alice.planning.saveTask({ id, title: id, deadline: day, companyScope: 'company', assigneeDeviceIds: [alice.database.companyDeviceId()] })
    alice.planning.reorderRecords('db_tasks', group, ['personal', 'hidden', 'shared'])
    alice.planning.reorderRecords('db_tasks', group, ['shared', 'personal'])
    const tasks = alice.database.listWorkspaceRecords('db_tasks')
    expect(orderedPlanningRecords(tasks, group).map((task) => task.id)).toEqual(['shared', 'hidden', 'personal'])
    expect(tasks).toHaveLength(3)
    expect(tasks.find((task) => task.id === 'personal')).toMatchObject({ scheduledStart: `${day}T08:00:00Z`, scheduledEnd: `${day}T09:00:00Z` })
    expect(tasks.find((task) => task.id === 'shared')?.deadline).toBe(day)
    bob.database.applyCompanyEvents(alice.database.companyEventsAfter({}))
    expect(bob.database.getWorkspaceRecord('db_tasks', 'personal')).toBeUndefined()
    expect(orderedPlanningRecords(bob.database.listWorkspaceRecords('db_tasks'), group).map((task) => task.id)).toEqual(['shared', 'hidden'])
    alice.database.upsert('calendarSources', { id: 'tasks_test', workspaceId: String(alice.database.workspaceBundle().workspace.id),
      databaseId: 'db_tasks', name: 'Tasks', startPropertyId: 'scheduledStart', color: '#777', active: true })
    const item = alice.database.calendarItems(day, '2026-10-01').find((entry) => entry.recordId === 'personal')
    expect(item?.planningOrder).toBe(3)
    expect(() => alice.planning.reorderRecords('db_tasks', group, ['shared', 'shared'])).toThrow()
    expect(() => alice.planning.reorderRecords('db_tasks', group, ['missing'])).toThrow()
  })
})
