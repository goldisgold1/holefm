import type { EntityRecord } from './contracts.js'
import { companyAssignees } from './company.js'
import { planningDay } from './planning-rows.js'

export function selectCurrentWeekTasks(tasks: EntityRecord[], blocks: EntityRecord[], start: string, end: string): EntityRecord[] {
  const hasBlock = new Set(blocks.filter((block) => {
    const day = planningDay(block.start)
    return block.calendarSyncStatus !== 'pending_delete' && Boolean(day && day >= start && day <= end)
  }).map((block) => String(block.taskId)))
  return tasks.filter((task) => {
    const scheduled = planningDay(task.scheduledStart)
    const due = planningDay(task.deadline)
    return hasBlock.has(task.id)
      || Boolean(scheduled && scheduled >= start && scheduled <= end)
      || Boolean(due && due >= start && due <= end)
  })
}

export function taskDoneForMember(task: EntityRecord, deviceId: string): boolean {
  if (task.companyScope !== 'company' || task.completionMode !== 'everyone') return task.status === 'Done'
  return Array.isArray(task.completedByDeviceIds) && task.completedByDeviceIds.includes(deviceId)
}

export function optimisticTaskCompletion(task: EntityRecord, deviceId: string, project?: EntityRecord): EntityRecord {
  const done = !taskDoneForMember(task, deviceId)
  if (task.companyScope === 'company' && task.completionMode === 'everyone') {
    const completed = new Set(Array.isArray(task.completedByDeviceIds) ? task.completedByDeviceIds.map(String) : [])
    if (done) completed.add(deviceId)
    else completed.delete(deviceId)
    const assignees = companyAssignees(task, project)
    return { ...task, completedByDeviceIds: [...completed],
      status: assignees.length && assignees.every((id) => completed.has(id)) ? 'Done' : completed.size ? 'Doing' : 'Scheduled' }
  }
  return { ...task, status: done ? 'Done' : 'Scheduled',
    companyCompletedByDeviceId: task.companyScope === 'company' && done ? deviceId : undefined }
}
