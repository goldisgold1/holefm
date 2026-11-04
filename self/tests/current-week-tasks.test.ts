import { describe, expect, it } from 'vitest'
import type { EntityRecord } from '../src/shared/contracts.js'
import { optimisticTaskCompletion, selectCurrentWeekTasks, taskDoneForMember } from '../src/shared/current-week-tasks.js'

const task = (id: string, extra: Partial<EntityRecord> = {}): EntityRecord => ({ id, title: id, ...extra })

describe('current week task selection', () => {
  const start = '2026-09-25'
  const end = '2026-10-01'

  it('includes only dated and work-block tasks once while excluding unscheduled tasks', () => {
    const tasks = [
      task('due', { deadline: '2026-09-30' }),
      task('scheduled', { scheduledStart: '2026-09-29T10:00:00Z' }),
      task('planned', { plannedWeekStart: start }),
      task('session'),
      task('later', { deadline: '2026-10-09' })
    ]
    const blocks = [task('block-1', { taskId: 'session', start: '2026-09-30T09:00:00Z' }),
      task('block-2', { taskId: 'session', start: '2026-09-30T13:00:00Z' })]
    expect(selectCurrentWeekTasks(tasks, blocks, start, end).map((item) => item.id)).toEqual(['due', 'scheduled', 'session'])
  })

  it('ignores pending-delete work blocks', () => {
    expect(selectCurrentWeekTasks([task('gone')], [task('block', { taskId: 'gone', start: '2026-09-30', calendarSyncStatus: 'pending_delete' })], start, end)).toEqual([])
  })

  it('uses per-person completion only when every assignee must finish', () => {
    const everyone = task('one', { companyScope: 'company', completionMode: 'everyone', status: 'Doing', completedByDeviceIds: ['ceo'] })
    expect(taskDoneForMember(everyone, 'ceo')).toBe(true)
    expect(taskDoneForMember(everyone, 'cmo')).toBe(false)
    const shared = task('two', { companyScope: 'company', completionMode: 'shared', status: 'Done', companyCompletedByDeviceId: 'cmo' })
    expect(taskDoneForMember(shared, 'ceo')).toBe(true)
  })

  it('optimistically checks only the local person on an everyone task', () => {
    const shared = task('shared', { companyScope: 'company', completionMode: 'everyone',
      assigneeDeviceIds: ['ceo', 'cmo'], status: 'Scheduled' })
    const afterCeo = optimisticTaskCompletion(shared, 'ceo')
    expect(afterCeo.status).toBe('Doing')
    expect(taskDoneForMember(afterCeo, 'ceo')).toBe(true)
    expect(taskDoneForMember(afterCeo, 'cmo')).toBe(false)
    expect(optimisticTaskCompletion(afterCeo, 'cmo').status).toBe('Done')
  })
})
