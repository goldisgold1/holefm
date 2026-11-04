import type { EntityRecord } from './contracts.js'
import { localDateKey } from './dates.js'

type CalendarEvent = {
  id: string
  calendarId: string
  title: string
  start: string
  allDay?: boolean
  remoteId?: string
}

function titleKey(value: unknown): string {
  return String(value ?? '').replace(/\s+\(done\)\s*$/i, '').trim().replace(/\s+/g, ' ').toLocaleLowerCase()
}

export function matchesCalendarEventLink(event: CalendarEvent, calendarId: unknown, eventId: unknown): boolean {
  if (!calendarId || !eventId || event.calendarId !== calendarId) return false
  return event.remoteId === eventId || event.id === eventId || event.id === `${encodeURIComponent(String(calendarId))}:${eventId}`
}

/** Match only an unambiguous timed event to an app-created all-day assignment. */
export function timedCompanyEventReplacements<T extends CalendarEvent>(
  events: T[], workBlocks: EntityRecord[], tasks: EntityRecord[], assigneeDeviceId: string
): Array<{ block: EntityRecord; event: T }> {
  if (!assigneeDeviceId) return []
  const taskById = new Map(tasks.map((task) => [task.id, task]))
  const automatic = workBlocks.filter((block) => block.assigneeDeviceId === assigneeDeviceId
    && block.autoAllDay === true && block.calendarId && block.calendarEventId
    && block.calendarSyncStatus !== 'pending_delete' && taskById.has(String(block.taskId)))
  const candidates = new Map<string, T[]>()
  for (const block of automatic) {
    const task = taskById.get(String(block.taskId))!
    const day = String(block.start).slice(0, 10)
    const title = titleKey(task.title)
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !title) continue
    const matching = events.filter((event) => {
      if (event.calendarId !== block.calendarId || event.allDay || !event.start.includes('T') || titleKey(event.title) !== title) return false
      const start = new Date(event.start)
      if (Number.isNaN(start.getTime()) || localDateKey(start) !== day) return false
      if (workBlocks.some((linked) => matchesCalendarEventLink(event, linked.calendarId, linked.calendarEventId))) return false
      // An event owned by a different planner-authored task is not a replacement.
      return !tasks.some((linked) => linked.calendarImportSource !== 'google' && !String(linked.id).startsWith('calendar_')
        && matchesCalendarEventLink(event, linked.calendarId, linked.calendarEventId))
    })
    if (matching.length === 1) candidates.set(block.id, matching)
  }
  return automatic.flatMap((block) => {
    const event = candidates.get(block.id)?.[0]
    if (!event || automatic.some((other) => other.id !== block.id && candidates.get(other.id)?.includes(event))) return []
    return [{ block, event }]
  })
}
