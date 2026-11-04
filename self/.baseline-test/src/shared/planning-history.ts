import type { EntityRecord, PriorityDayLog } from './contracts.js'

// Calendar IDs in history are encoded composite keys; work blocks store the raw
// remote ID. Compare the same identity, never just a task's title.
function eventKey(calendarId: unknown, eventId: unknown): string | undefined {
  if (!calendarId || !eventId) return undefined
  const calendar = String(calendarId)
  let event = String(eventId)
  for (const prefix of [`${encodeURIComponent(calendar)}:`, `${calendar}:`]) {
    if (event.startsWith(prefix)) { event = event.slice(prefix.length); break }
  }
  return JSON.stringify([calendar, event])
}

export function planningHistoryRows(history: PriorityDayLog[], tasks: EntityRecord[], blocks: EntityRecord[]): EntityRecord[] {
  const represented = new Set<string>()
  const legacySlots = new Set<string>()
  for (const item of [...tasks, ...blocks]) {
    for (const id of [item.calendarEventId, item.calendarEventKey]) {
      const key = eventKey(item.calendarId, id)
      if (key) represented.add(key)
    }
    if (item.calendarId && item.title && item.scheduledStart) {
      legacySlots.add(JSON.stringify([item.calendarId, item.title, item.scheduledStart]))
    }
  }
  const seen = new Set<string>()
  return history.flatMap((day) => day.tasks.flatMap((item) => {
    const key = eventKey(item.calendarId, item.eventId)!
    if (!item.done || represented.has(key) || seen.has(key)
      || legacySlots.has(JSON.stringify([item.calendarId, item.title, item.start]))) return []
    seen.add(key)
    return [{ id: `history:${item.id}`, title: item.title, status: 'Done', priority: item.priority,
      scheduledStart: item.start, scheduledEnd: item.end, historical: true }]
  }))
}
