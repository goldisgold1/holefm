import { describe, expect, it } from 'vitest'
import { projectStage, projectStatusValue, projectVisibleInMonth } from '../src/shared/project-workflow.js'

describe('project workflow', () => {
  it('places legacy and current statuses into the project views', () => {
    expect(projectStage({ id: 'one', status: 'Doing' })).toBe('active')
    expect(projectStage({ id: 'two', status: 'Active' })).toBe('active')
    expect(projectStage({ id: 'three', status: 'Scheduled' })).toBe('scheduled')
    expect(projectStage({ id: 'four', status: 'Backlog' })).toBe('inbox')
    expect(projectStage({ id: 'five', status: 'Paused' })).toBe('paused')
    expect(projectStage({ id: 'six', status: 'Done' })).toBe('completed')
    expect(projectStatusValue({ id: 'seven', status: 'Doing' })).toBe('Active')
  })

  it('includes active and scheduled projects in the shared page and HUD Map Month strip', () => {
    expect(projectVisibleInMonth({ id: 'active', status: 'Active' })).toBe(true)
    expect(projectVisibleInMonth({ id: 'scheduled', status: 'Scheduled' })).toBe(true)
    for (const status of ['Backlog', 'Paused', 'Done', 'Archived', 'Cancelled']) {
      expect(projectVisibleInMonth({ id: status, status })).toBe(false)
    }
  })
})
