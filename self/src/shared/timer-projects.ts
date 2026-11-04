import type { EntityRecord } from './contracts.js'
import { orderedPlanningRecords } from './planning-order.js'

export type TimerProjectGroup = {
  id: string
  title: string
  project?: EntityRecord
  tasks: EntityRecord[]
  doneCount: number
}

export function timerTaskDone(task: EntityRecord): boolean {
  return ['done', 'completed'].includes(String(task.status ?? '').toLowerCase())
}

function projectIds(task: EntityRecord): string[] {
  return Array.isArray(task.projectId) ? task.projectId.map(String) : task.projectId ? [String(task.projectId)] : []
}

export function timerProjectGroups(projects: EntityRecord[], tasks: EntityRecord[]): TimerProjectGroup[] {
  const visibleProjects = orderedPlanningRecords(projects.filter((project) => !['archived', 'cancelled'].includes(String(project.status ?? '').toLowerCase())), 'projects')
  const visibleTasks = tasks.filter((task) => !['archived', 'cancelled'].includes(String(task.status ?? '').toLowerCase()))
  const sortedTasks = (items: EntityRecord[]) => [...items].sort((left, right) =>
    Number(timerTaskDone(left)) - Number(timerTaskDone(right)) || String(left.title ?? '').localeCompare(String(right.title ?? '')))
  const groups: TimerProjectGroup[] = visibleProjects.map((project) => {
    const linked = orderedPlanningRecords(sortedTasks(visibleTasks.filter((task) => projectIds(task).includes(project.id))), `project:${project.id}`)
    return { id: project.id, title: String(project.title ?? 'Untitled project'), project, tasks: linked, doneCount: linked.filter(timerTaskDone).length }
  })
  const visibleIds = new Set(visibleProjects.map((project) => project.id))
  const unassigned = sortedTasks(visibleTasks.filter((task) => !projectIds(task).some((id) => visibleIds.has(id))))
  if (unassigned.length) groups.push({ id: 'unassigned', title: 'Other tasks', tasks: unassigned, doneCount: unassigned.filter(timerTaskDone).length })
  return groups
}
