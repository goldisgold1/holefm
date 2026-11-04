import { describe, expect, it } from 'vitest'
import type { EntityRecord } from '../src/shared/contracts.js'
import { connectedInputGoalRecords } from '../src/shared/input-goal-relations.js'

describe('Input Goal connected drivers', () => {
  it('does not render a floor as a driver unless the Input Goal assigns it', () => {
    const floor: EntityRecord = {
      id: 'floor_unassigned',
      title: 'Unassigned floor',
      inputGoalIds: ['input_goal']
    }
    const input: EntityRecord = {
      id: 'input_goal',
      title: 'Input goal',
      floorIds: []
    }

    expect(connectedInputGoalRecords(input, 'floorIds', [floor])).toEqual([])
    expect(connectedInputGoalRecords({ ...input, floorIds: [floor.id] }, 'floorIds', [floor])).toEqual([floor])
  })
})
