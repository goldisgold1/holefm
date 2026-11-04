import type { EntityRecord } from './contracts.js'
import { dateValueKey, localDateKey } from './dates.js'

export function planningDay(value: unknown): string | undefined {
  if (!value) return undefined
  const text = String(value)
  if (!text.includes('T')) return dateValueKey(text)
  const date = new Date(text)
  return Number.isNaN(date.getTime()) ? undefined : localDateKey(date)
}

// A shared task is one planner item. Work blocks are the selected person's
// schedule within that item, not extra copies of the task.
export function companyTaskDayRows(tasks: EntityRecord[], blocks: EntityRecord[], assigneeDeviceId: string | undefined,
  rangeStart: string, rangeEnd: string): EntityRecord[] {
  const sessionsByTask = new Map<string, EntityRecord[]>()
  const seenSlots = new Set<string>()
  for (const block of blocks) {
    if (assigneeDeviceId && block.assigneeDeviceId !== assigneeDeviceId || block.calendarSyncStatus === 'pending_delete') continue
    const day = planningDay(block.start)
    if (!day || day < rangeStart || day > rangeEnd) continue
    const slot = `${block.taskId}:${block.assigneeDeviceId}:${block.start}:${block.end}`
    if (seenSlots.has(slot)) continue
    seenSlots.add(slot)
    const id = String(block.taskId)
    const sessions = sessionsByTask.get(id) ?? []
    sessions.push(block)
    sessionsByTask.set(id, sessions)
  }
  const inRange = (day: string | undefined): day is string => Boolean(day && day >= rangeStart && day <= rangeEnd)
  return tasks.flatMap((task) => {
    const sessions = (sessionsByTask.get(task.id) ?? []).sort((left, right) => String(left.start).localeCompare(String(right.start)))
    const firstSession = sessions[0]
    const dueDay = inRange(planningDay(task.deadline)) ? planningDay(task.deadline) : undefined
    const sessionDay = planningDay(firstSession?.start)
    const day = (assigneeDeviceId ? sessionDay ?? dueDay : dueDay ?? sessionDay)
      ?? (inRange(planningDay(task.scheduledStart)) ? planningDay(task.scheduledStart) : undefined)
    if (!day) return []
    return [{ ...task, plannerDisplayDay: day, plannerSessions: sessions,
      workBlockId: assigneeDeviceId && firstSession?.autoAllDay !== true ? firstSession?.id : undefined }]
  })
}
