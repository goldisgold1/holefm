import { describe, expect, it } from 'vitest'
import type { EntityRecord } from '../src/shared/contracts.js'
import { companyTaskDayRows } from '../src/shared/planning-rows.js'

const tasks: EntityRecord[] = [
  { id: 'shared', title: 'Prepare launch', companyScope: 'company', deadline: '2026-09-30' },
  { id: 'undated', title: 'Clean accounts', companyScope: 'company' }
]
const blocks: EntityRecord[] = [
  { id: 'ceo_first', taskId: 'shared', assigneeDeviceId: 'ceo', start: '2026-09-29', end: '2026-09-30', autoAllDay: true },
  { id: 'cmo_first', taskId: 'shared', assigneeDeviceId: 'cmo', start: '2026-09-30', end: '2026-10-01', autoAllDay: true },
  { id: 'cmo_copy', taskId: 'shared', assigneeDeviceId: 'cmo', start: '2026-09-30', end: '2026-10-01', autoAllDay: true },
  { id: 'cmo_undated', taskId: 'undated', assigneeDeviceId: 'cmo', start: '2026-09-29', end: '2026-09-30', autoAllDay: true }
]

describe('Company task calendar rows', () => {
  it('shows one task card with everyone’s unique sessions instead of a card per block', () => {
    const rows = companyTaskDayRows(tasks, blocks, undefined, '2026-09-01', '2026-09-30')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toMatchObject({ id: 'shared', plannerDisplayDay: '2026-09-30' })
    expect(rows[0]?.plannerSessions).toHaveLength(2)
    expect(rows[0]?.workBlockId).toBeUndefined()
    expect(rows[1]).toMatchObject({ id: 'undated', plannerDisplayDay: '2026-09-29' })
  })

  it('keeps all dated tasks visible while showing only the chosen teammate’s times', () => {
    const mine = companyTaskDayRows(tasks, blocks, 'ceo', '2026-09-01', '2026-09-30')
    expect(mine).toHaveLength(1)
    expect(mine[0]).toMatchObject({ id: 'shared', plannerDisplayDay: '2026-09-29' })
    expect(mine[0]?.plannerSessions).toHaveLength(1)
    const teammate = companyTaskDayRows(tasks, blocks, 'cmo', '2026-09-01', '2026-09-30')
    expect(teammate).toHaveLength(2)
    expect(teammate[0]).toMatchObject({ id: 'shared', plannerDisplayDay: '2026-09-30' })
    expect(teammate[0]?.plannerSessions).toHaveLength(1)
  })
})
