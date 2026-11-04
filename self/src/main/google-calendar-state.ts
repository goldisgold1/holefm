import type { GoogleCalendarHudState, HudCalendarEvent } from '../shared/contracts.js'
import type { GoogleCalendarHudState as ServiceCalendarState, GoogleHudCalendarEvent } from './google-calendar.js'

export function emptyGoogleCalendarState(): GoogleCalendarHudState {
  return {
    status: 'not_configured',
    current: null,
    next: null,
    agenda: [],
    overlapCount: 0,
    stale: false,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    calendars: []
  }
}

function adaptCalendarEvent(event: GoogleHudCalendarEvent | null): HudCalendarEvent | null {
  return event ? {
    id: event.id,
    calendarId: event.calendarId,
    title: event.title,
    calendarTitle: event.calendarName,
    colorId: event.colorId,
    etag: event.etag,
    start: event.start,
    end: event.end,
    allDay: event.allDay,
    eventType: event.eventType,
    transparency: event.transparency
  } : null
}

export function adaptGoogleCalendarState(state: ServiceCalendarState): GoogleCalendarHudState {
  const selected = new Set(state.selectedCalendarIds)
  return {
    status: state.status,
    current: adaptCalendarEvent(state.current),
    next: adaptCalendarEvent(state.next),
    agenda: state.agenda.map((event) => adaptCalendarEvent(event)!),
    priorities: (state.priorities ?? state.agenda).map((event) => adaptCalendarEvent(event)!),
    overlapCount: state.overlapCount,
    lastSyncedAt: state.lastSyncedAt,
    stale: state.stale,
    timezone: state.timezone,
    message: state.message,
    calendars: state.calendars.map((calendar) => ({
      id: calendar.id,
      summary: calendar.name,
      primary: calendar.primary,
      selected: selected.has(calendar.id),
      color: calendar.color
    }))
  }
}
