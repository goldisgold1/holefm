import { describe, expect, it } from 'vitest'
import { timerProjectGroups, timerTaskDone } from '../src/shared/timer-projects.js'

describe('timer projects', () => {
  it('keeps completed tasks in their project and counts them', () => {
    const groups = timerProjectGroups(
      [{ id: 'launch', title: 'Launch', companyScope: 'company', status: 'Active' }],
      [
        { id: 'finished', title: 'Publish', projectId: 'launch', status: 'Done', companyScope: 'company' },
        { id: 'open', title: 'Review', projectId: 'launch', status: 'Scheduled', companyScope: 'company' }
      ]
    )
    expect(groups).toHaveLength(1)
    expect(groups[0]).toMatchObject({ id: 'launch', doneCount: 1 })
    expect(groups[0]!.tasks.map((task) => task.id)).toEqual(['open', 'finished'])
    expect(timerTaskDone(groups[0]!.tasks[1]!)).toBe(true)
  })

  it('shows unassigned tasks but excludes archived and cancelled work', () => {
    const groups = timerProjectGroups(
      [{ id: 'retired', title: 'Retired', status: 'Archived' }],
      [
        { id: 'personal', title: 'Personal', status: 'Completed' },
        { id: 'orphan', title: 'Orphan', projectId: 'retired', status: 'Backlog' },
        { id: 'hidden', title: 'Hidden', status: 'Cancelled' }
      ]
    )
    expect(groups).toHaveLength(1)
    expect(groups[0]).toMatchObject({ id: 'unassigned', doneCount: 1 })
    expect(groups[0]!.tasks.map((task) => task.id)).toEqual(['orphan', 'personal'])
  })
})
