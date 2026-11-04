import type { EntityRecord } from './contracts.js'

export type ProjectStage = 'active' | 'scheduled' | 'inbox' | 'paused' | 'completed'

export function projectStage(project: EntityRecord): ProjectStage {
  const status = String(project.status ?? 'Active').toLowerCase()
  if (status === 'done' || status === 'completed') return 'completed'
  if (status === 'scheduled') return 'scheduled'
  if (status === 'backlog' || status === 'inbox') return 'inbox'
  if (status === 'paused' || status === 'on hold') return 'paused'
  return 'active'
}

export function projectStatusValue(project: EntityRecord): string {
  return ({ active: 'Active', scheduled: 'Scheduled', inbox: 'Backlog', paused: 'Paused', completed: 'Done' } as const)[projectStage(project)]
}

export function projectVisibleInMonth(project: EntityRecord): boolean {
  if (['Archived', 'Cancelled'].includes(String(project.status ?? ''))) return false
  const stage = projectStage(project)
  return stage === 'active' || stage === 'scheduled'
}
