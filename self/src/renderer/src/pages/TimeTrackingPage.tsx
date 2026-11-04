import './time-holeai.css'
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import {
  Activity,
  BarChart3,
  CalendarDays,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleDot,
  Clock3,
  Edit3,
  Focus,
  Globe2,
  Laptop2,
  ListFilter,
  MoreHorizontal,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Square,
  Tag,
  Trash2,
  X
} from 'lucide-react'
import type {
  ActivityEvidence,
  ActivityRule,
  ActivityRuleInput,
  FocusStartOptions,
  HudCalendarEvent,
  HudSnapshot,
  RecentActivityItem,
  TimeEntry,
  TimeEntryInput,
  TimeFocusClass,
  TimeLabel,
  TimeLabelInput,
  TimePlan,
  TimePlanInput,
  TimeTrackingDashboard,
  TimeTrackingReport,
  TimeTrackingSettings,
  UniversalGodModeState,
  UniversalGodModeTarget
} from '@shared/contracts'
import { Button, ErrorNotice, Modal } from '../components/ui'
import { generateGodModePassword, godModeExitChallenge, godModeExitReady, godModeReflectionSentenceCount } from '../god-mode-challenge'
import { godModeEnforcerAvailable } from '../platform/web-transport'

type TrackingTab = 'today' | 'activity' | 'sessions' | 'entries' | 'reports' | 'labels'

type PlanDraft = {
  id?: string
  title: string
  description: string
  labelId: string
  taskId: string
  scheduledStart: string
  scheduledEnd: string
  status: TimePlan['status']
}

type EntryDraft = {
  id?: string
  title: string
  description: string
  labelId: string
  taskId: string
  plannedSessionId: string
  mode: TimeEntry['mode']
  startedAt: string
  endedAt: string
}

type EntryCorrectionDraft = {
  labelId: string
  startedAt: string
  endedAt: string
}

type LabelDraft = {
  id?: string
  title: string
  description: string
  color: string
  focusClass: TimeFocusClass
}

type RuleDraft = {
  id?: string
  title: string
  target: ActivityRule['target']
  match: ActivityRule['match']
  pattern: string
  labelId: string
  priority: string
  source: 'recent' | 'website' | 'app'
  evidenceId: string
  titleKeyword: string
}

type PendingFocusStart = {
  title: string
  options: FocusStartOptions
  godMode: boolean
}

const tabs: Array<{ id: TrackingTab; label: string; icon: typeof Clock3 }> = [
  { id: 'today', label: 'Today', icon: CalendarDays },
  { id: 'activity', label: 'Activity', icon: Activity },
  { id: 'sessions', label: 'Sessions', icon: Clock3 },
  { id: 'entries', label: 'Time entries', icon: ListFilter },
  { id: 'reports', label: 'Reports', icon: BarChart3 },
  { id: 'labels', label: 'Labels & rules', icon: Tag }
]

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

function localDateKey(value = new Date()): string {
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`
}

function moveDate(date: string, days: number): string {
  const value = new Date(`${date}T12:00:00`)
  value.setDate(value.getDate() + days)
  return localDateKey(value)
}

function weekRange(date: string): { start: string; end: string; endExclusive: string } {
  const value = new Date(`${date}T12:00:00`)
  const mondayOffset = (value.getDay() + 6) % 7
  value.setDate(value.getDate() - mondayOffset)
  const start = localDateKey(value)
  value.setDate(value.getDate() + 6)
  const end = localDateKey(value)
  return { start, end, endExclusive: moveDate(end, 1) }
}

function dateTitle(date: string): string {
  return new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }).format(new Date(`${date}T12:00:00`))
}

function shortDate(date: string): string {
  return new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'short', day: 'numeric' }).format(new Date(`${date}T12:00:00`))
}

function timeLabel(value?: string): string {
  if (!value) return '—'
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return '—'
  return new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(date)
}

function duration(seconds: number): string {
  const totalMinutes = Math.max(0, Math.round((Number(seconds) || 0) / 60))
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  if (hours && minutes) return `${hours}h ${minutes}m`
  if (hours) return `${hours}h`
  return `${minutes}m`
}

function timerDuration(seconds: number): string {
  const value = Math.max(0, Math.round(Number(seconds) || 0))
  return `${Math.floor(value / 60)}:${pad(value % 60)}`
}

function LiveTrackingState({
  className,
  label,
  trackingState,
  detectionSeconds,
  thresholdSeconds
}: {
  className: string
  label: string
  trackingState: TimeTrackingDashboard['trackingStatus']['state']
  detectionSeconds: number
  thresholdSeconds: number
}) {
  const [liveSeconds, setLiveSeconds] = useState(detectionSeconds)
  useEffect(() => {
    let cancelled = false
    let nextSeconds = Math.max(0, detectionSeconds)
    const maximum = thresholdSeconds > 0 ? thresholdSeconds : Number.MAX_SAFE_INTEGER
    queueMicrotask(() => {
      if (!cancelled) setLiveSeconds(Math.min(maximum, nextSeconds))
    })
    if (trackingState !== 'detecting') return () => { cancelled = true }
    const timer = window.setInterval(() => {
      nextSeconds = Math.min(maximum, nextSeconds + 1)
      setLiveSeconds(nextSeconds)
    }, 1_000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [detectionSeconds, thresholdSeconds, trackingState])
  const liveLabel = trackingState === 'detecting'
    ? `Detecting ${timerDuration(liveSeconds)} / ${timerDuration(thresholdSeconds)}`
    : label
  return <div className={className} data-testid="tracking-state"><i /><span>{liveLabel}</span></div>
}

function toLocalInput(value?: string): string {
  if (!value) return ''
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return ''
  return `${localDateKey(date)}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function fromLocalInput(value: string): string {
  return new Date(value).toISOString()
}

function defaultStart(date: string): string {
  const now = new Date()
  const minutes = Math.ceil(now.getMinutes() / 15) * 15
  const hour = date === localDateKey() ? now.getHours() + Math.floor(minutes / 60) : 9
  const minute = date === localDateKey() ? minutes % 60 : 0
  return `${date}T${pad(Math.min(hour, 23))}:${pad(minute)}`
}

function addMinutes(localValue: string, minutes: number): string {
  const value = new Date(localValue)
  value.setMinutes(value.getMinutes() + minutes)
  return toLocalInput(value.toISOString())
}

function labelColor(labels: TimeLabel[], labelId?: string): string {
  return labels.find((label) => label.id === labelId)?.color || '#7d70bd'
}

function labelTitle(labels: TimeLabel[], labelId?: string): string {
  return labels.find((label) => label.id === labelId)?.title || 'Unclassified'
}

function isNonWorkEntry(entry: TimeEntry): boolean {
  return entry.areaId !== 'area_work'
}

function entryColor(labels: TimeLabel[], entry: TimeEntry): string {
  return isNonWorkEntry(entry) ? entry.areaColor : labelColor(labels, entry.labelId)
}

function labelSource(entry: TimeEntry): string {
  if (isNonWorkEntry(entry)) return 'Area timer'
  const source = entry.labelSource === 'rule'
    ? 'Auto rule'
    : entry.labelSource === 'plan'
      ? 'Plan'
      : entry.labelSource === 'task'
        ? 'Task'
        : entry.labelSource === 'manual'
          ? 'Manual'
          : 'Default'
  return entry.labelLocked ? `${source} · locked` : source
}

function eventDateKey(event: HudCalendarEvent): string {
  return localDateKey(new Date(event.start))
}

function classCopy(value: TimeFocusClass): string {
  if (value === 'focus') return 'Focused'
  if (value === 'distracting') return 'Distracting'
  return 'Neutral'
}

type EntryActivityView = 'titles' | 'apps'

type EntryActivityGroup = {
  key: string
  title: string
  subtitle: string
  seconds: number
}

function groupEntryActivity(evidence: ActivityEvidence[], view: EntryActivityView): EntryActivityGroup[] {
  const groups = new Map<string, EntryActivityGroup>()
  for (const item of evidence) {
    const title = view === 'titles'
      ? item.windowTitle || item.siteHost || item.app || 'Unknown activity'
      : item.siteHost || item.app || 'Unknown app'
    const subtitle = view === 'titles'
      ? item.siteHost || item.app || 'Foreground activity'
      : item.app || 'Foreground activity'
    const key = `${title.toLocaleLowerCase()}\u0000${subtitle.toLocaleLowerCase()}`
    const existing = groups.get(key)
    if (existing) existing.seconds += item.elapsedSeconds
    else groups.set(key, { key, title, subtitle, seconds: item.elapsedSeconds })
  }
  return [...groups.values()].sort((left, right) => right.seconds - left.seconds || left.title.localeCompare(right.title))
}

function FieldLabel({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <span className={`tt-field-label ${className}`}>{children}</span>
}

function TimelineBlock({
  start,
  end,
  rangeStart,
  rangeEnd,
  color,
  className = '',
  children,
  onActivate,
  onTimeChange,
  editable = false,
  ariaLabel,
  testId
}: {
  start: string
  end?: string
  rangeStart: Date
  rangeEnd: Date
  color: string
  className?: string
  children: ReactNode
  onActivate?: () => void
  onTimeChange?: (start: string, end: string) => void
  editable?: boolean
  ariaLabel?: string
  testId?: string
}) {
  const [preview, setPreview] = useState({ start, end: end || new Date(new Date(start).getTime() + 30 * 60_000).toISOString() })
  const [isDragging, setIsDragging] = useState(false)
  const drag = useRef<{
    kind: 'move' | 'resize'
    originY: number
    startMs: number
    endMs: number
    currentStartMs: number
    currentEndMs: number
    laneHeight: number
    moved: boolean
  } | undefined>(undefined)
  const suppressActivation = useRef(false)

  useEffect(() => {
    if (!drag.current) setPreview({ start, end: end || new Date(new Date(start).getTime() + 30 * 60_000).toISOString() })
  }, [end, start])

  const startMs = Math.max(rangeStart.getTime(), new Date(preview.start).getTime())
  const fallbackEnd = new Date(startMs + 30 * 60_000).getTime()
  const endMs = Math.min(rangeEnd.getTime(), preview.end ? new Date(preview.end).getTime() : fallbackEnd)
  const total = Math.max(1, rangeEnd.getTime() - rangeStart.getTime())
  const top = Math.max(0, (startMs - rangeStart.getTime()) / total * 100)
  const height = Math.max(1.5, (Math.max(startMs + 10 * 60_000, endMs) - startMs) / total * 100)

  function beginDrag(event: React.PointerEvent<HTMLElement>, kind: 'move' | 'resize'): void {
    if (!editable || !onTimeChange || event.button !== 0) return
    const lane = event.currentTarget.closest<HTMLElement>('.tt-timeline-lane')
    if (!lane) return
    event.preventDefault()
    event.stopPropagation()
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = {
      kind,
      originY: event.clientY,
      startMs: new Date(preview.start).getTime(),
      endMs: new Date(preview.end).getTime(),
      currentStartMs: new Date(preview.start).getTime(),
      currentEndMs: new Date(preview.end).getTime(),
      laneHeight: Math.max(1, lane.getBoundingClientRect().height),
      moved: false
    }
    setIsDragging(true)
  }

  function updateDrag(event: React.PointerEvent<HTMLElement>): void {
    const current = drag.current
    if (!current) return
    const rawDeltaMinutes = (event.clientY - current.originY) / current.laneHeight * total / 60_000
    const deltaMs = Math.round(rawDeltaMinutes / 15) * 15 * 60_000
    let nextStart = current.startMs
    let nextEnd = current.endMs
    if (current.kind === 'move') {
      const length = Math.max(15 * 60_000, current.endMs - current.startMs)
      nextStart = Math.max(rangeStart.getTime(), Math.min(rangeEnd.getTime() - length, current.startMs + deltaMs))
      nextEnd = nextStart + length
    } else {
      nextEnd = Math.max(current.startMs + 15 * 60_000, Math.min(rangeEnd.getTime(), current.endMs + deltaMs))
    }
    current.moved ||= nextStart !== current.startMs || nextEnd !== current.endMs
    current.currentStartMs = nextStart
    current.currentEndMs = nextEnd
    suppressActivation.current = current.moved
    setPreview({ start: new Date(nextStart).toISOString(), end: new Date(nextEnd).toISOString() })
  }

  function finishDrag(event: React.PointerEvent<HTMLElement>): void {
    const current = drag.current
    if (!current) return
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId)
    drag.current = undefined
    setIsDragging(false)
    if (current.moved) onTimeChange?.(new Date(current.currentStartMs).toISOString(), new Date(current.currentEndMs).toISOString())
    window.setTimeout(() => { suppressActivation.current = false }, 0)
  }

  return <article
    className={`tt-timeline-block ${className}${editable ? ' is-editable' : ''}${isDragging ? ' is-dragging' : ''}`}
    style={{ '--tt-block-top': `${top}%`, '--tt-block-height': `${height}%`, '--tt-block-color': color } as CSSProperties}
    onClick={() => { if (!suppressActivation.current) onActivate?.() }}
    onKeyDown={(event) => { if (onActivate && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); onActivate() } }}
    onPointerDown={(event) => beginDrag(event, 'move')}
    onPointerMove={updateDrag}
    onPointerUp={finishDrag}
    onPointerCancel={finishDrag}
    role={onActivate ? 'button' : undefined}
    tabIndex={onActivate ? 0 : undefined}
    aria-label={ariaLabel}
    data-testid={testId}
  >{children}{editable && <button type="button" className="tt-resize-handle" aria-label="Resize session" title="Drag to resize" onPointerDown={(event) => beginDrag(event, 'resize')} />}</article>
}

function DayTimeline({
  dashboard,
  calendar,
  dayStart,
  dayEnd,
  selectedDate,
  onNewPlanAt,
  onNewEntryAt,
  onEditPlan,
  onChangePlan,
  onOpenEntry,
  onChangeEntry,
  onStartPlan,
  onStartCalendar,
  locked = false
}: {
  dashboard: TimeTrackingDashboard
  calendar?: HudSnapshot['calendar']
  dayStart: string
  dayEnd: string
  selectedDate: string
  onNewPlanAt: (start: string, end?: string) => void
  onNewEntryAt: (start: string, end: string) => void
  onEditPlan: (plan: TimePlan) => void
  onChangePlan: (plan: TimePlan, start: string, end: string) => void
  onOpenEntry: (entry: TimeEntry) => void
  onChangeEntry: (entry: TimeEntry, start: string, end: string) => void
  onStartPlan: (plan: TimePlan) => void
  onStartCalendar: (event: HudCalendarEvent) => void
  locked?: boolean
}) {
  const [now, setNow] = useState(() => Date.now())
  const [timelineSelection, setTimelineSelection] = useState<{ lane: 'entries' | 'plans'; startMs: number; endMs: number }>()
  const timelineSelectionDrag = useRef<{
    pointerId: number
    lane: 'entries' | 'plans'
    originMs: number
    startMs: number
    endMs: number
  } | undefined>(undefined)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 30_000)
    return () => window.clearInterval(timer)
  }, [])
  const rangeStart = new Date(`${selectedDate}T${dayStart}:00`)
  const rangeEnd = new Date(`${selectedDate}T${dayEnd}:00`)
  if (rangeEnd <= rangeStart) rangeEnd.setDate(rangeEnd.getDate() + 1)
  const hours = Math.max(1, Math.ceil((rangeEnd.getTime() - rangeStart.getTime()) / 3_600_000))
  const rows = Array.from({ length: hours + 1 }, (_, index) => {
    const value = new Date(rangeStart)
    value.setHours(value.getHours() + index)
    return value
  })
  const calendarEvents = calendar?.agenda.filter((event) => eventDateKey(event) === selectedDate && !event.allDay) ?? []
  const nowTop = selectedDate === localDateKey() && now >= rangeStart.getTime() && now <= rangeEnd.getTime()
    ? (now - rangeStart.getTime()) / Math.max(1, rangeEnd.getTime() - rangeStart.getTime()) * 100
    : undefined

  function pointerTime(event: React.PointerEvent<HTMLDivElement>): number {
    const bounds = event.currentTarget.getBoundingClientRect()
    const ratio = Math.max(0, Math.min(1, (event.clientY - bounds.top) / Math.max(1, bounds.height)))
    const durationMinutes = (rangeEnd.getTime() - rangeStart.getTime()) / 60_000
    const snappedMinutes = Math.round((ratio * durationMinutes) / 15) * 15
    return rangeStart.getTime() + Math.max(0, Math.min(durationMinutes, snappedMinutes)) * 60_000
  }

  function updateTimelineSelection(originMs: number, pointerMs: number): { startMs: number; endMs: number } {
    const minimumDuration = 15 * 60_000
    let startMs = Math.min(originMs, pointerMs)
    let endMs = Math.max(originMs, pointerMs)
    if (startMs === endMs) endMs = startMs + minimumDuration
    if (endMs > rangeEnd.getTime()) {
      endMs = rangeEnd.getTime()
      startMs = Math.min(startMs, endMs - minimumDuration)
    }
    startMs = Math.max(rangeStart.getTime(), startMs)
    return { startMs, endMs }
  }

  function beginTimelineSelection(event: React.PointerEvent<HTMLDivElement>, lane: 'entries' | 'plans'): void {
    if (locked || event.button !== 0 || event.target !== event.currentTarget) return
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    const pointerMs = pointerTime(event)
    const originMs = Math.min(pointerMs, rangeEnd.getTime() - 15 * 60_000)
    const selection = updateTimelineSelection(originMs, originMs)
    timelineSelectionDrag.current = { pointerId: event.pointerId, lane, originMs, ...selection }
    setTimelineSelection({ lane, ...selection })
  }

  function moveTimelineSelection(event: React.PointerEvent<HTMLDivElement>): void {
    const drag = timelineSelectionDrag.current
    if (!drag || drag.pointerId !== event.pointerId) return
    event.preventDefault()
    const selection = updateTimelineSelection(drag.originMs, pointerTime(event))
    drag.startMs = selection.startMs
    drag.endMs = selection.endMs
    setTimelineSelection({ lane: drag.lane, ...selection })
  }

  function finishTimelineSelection(event: React.PointerEvent<HTMLDivElement>): void {
    const drag = timelineSelectionDrag.current
    if (!drag || drag.pointerId !== event.pointerId) return
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId)
    timelineSelectionDrag.current = undefined
    setTimelineSelection(undefined)
    const start = new Date(drag.startMs).toISOString()
    const end = new Date(drag.endMs).toISOString()
    if (drag.lane === 'entries') onNewEntryAt(start, end)
    else onNewPlanAt(start, end)
  }

  function cancelTimelineSelection(event: React.PointerEvent<HTMLDivElement>): void {
    if (timelineSelectionDrag.current?.pointerId !== event.pointerId) return
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId)
    timelineSelectionDrag.current = undefined
    setTimelineSelection(undefined)
  }

  return <section className="tt-dayboard" aria-label="Plan versus actual day timeline" data-testid="time-day-timeline">
    <header className="tt-dayboard-head">
      <span aria-hidden="true" />
      <div><ListFilter size={13} /><strong>Time entries</strong><small>{locked ? `${dashboard.entries.length} entries` : 'Drag empty time to backfill'}</small></div>
      <div><Focus size={13} /><strong>Focus sessions</strong><small>{dashboard.segments.length} timer segments</small></div>
      <div><Clock3 size={13} /><strong>Plans</strong><small>{locked ? `${dashboard.plans.length} plans` : 'Drag empty time to create'}</small></div>
      <div><CalendarDays size={13} /><strong>Google Calendar</strong><small>{calendarEvents.length} events</small></div>
    </header>
    <div className="tt-dayboard-body" style={{ '--tt-timeline-hours': hours } as CSSProperties}>
      <div className="tt-time-axis">{rows.map((hour, index) => <time key={hour.toISOString()} style={{ top: `${index / hours * 100}%` }}>{timeLabel(hour.toISOString())}</time>)}</div>
      {(['entries', 'focus', 'plans', 'calendar'] as const).map((lane) => <div
        className={`tt-timeline-lane is-${lane}`}
        key={lane}
        onPointerDown={lane === 'entries' || lane === 'plans' ? (event) => beginTimelineSelection(event, lane) : undefined}
        onPointerMove={lane === 'entries' || lane === 'plans' ? moveTimelineSelection : undefined}
        onPointerUp={lane === 'entries' || lane === 'plans' ? finishTimelineSelection : undefined}
        onPointerCancel={lane === 'entries' || lane === 'plans' ? cancelTimelineSelection : undefined}
        data-testid={lane === 'entries' ? 'entries-timeline-lane' : lane === 'plans' ? 'plans-timeline-lane' : undefined}
      >
        {rows.map((hour, index) => <i className="tt-hour-line" key={hour.toISOString()} style={{ top: `${index / hours * 100}%` }} />)}
        {nowTop !== undefined && <i className="tt-now-line" style={{ top: `${nowTop}%` }} />}
        {lane === 'entries' && dashboard.entries.filter((entry) => entry.startedAt).map((entry) => {
          const active = ['running', 'paused'].includes(entry.status.toLowerCase())
          return <TimelineBlock key={entry.id} start={entry.startedAt!} end={entry.endedAt} rangeStart={rangeStart} rangeEnd={rangeEnd} color={entryColor(dashboard.labels, entry)} className="is-time-entry" onActivate={() => onOpenEntry(entry)} onTimeChange={locked || active || !entry.endedAt ? undefined : (start, end) => onChangeEntry(entry, start, end)} editable={!locked && !active && Boolean(entry.endedAt)} ariaLabel={`Open time entry ${entry.title}`} testId="time-entry-block">
            <span>{entry.title}</span>
            <small>{timeLabel(entry.startedAt)}–{entry.endedAt ? timeLabel(entry.endedAt) : 'Now'}{isNonWorkEntry(entry) ? '' : ` · ${labelTitle(dashboard.labels, entry.labelId)}`}</small>
          </TimelineBlock>
        })}
        {lane === 'focus' && dashboard.segments.map((segment) => {
          const entry = dashboard.entries.find((item) => item.id === segment.sessionId)
          const nonWork = entry ? isNonWorkEntry(entry) : false
          return <TimelineBlock key={segment.id} start={segment.startedAt} end={segment.endedAt} rangeStart={rangeStart} rangeEnd={rangeEnd} color={entry && nonWork ? entry.areaColor : '#5f82d5'} className="is-focus-session" onActivate={entry ? () => onOpenEntry(entry) : undefined} ariaLabel={entry ? `View timer session ${entry.title}` : undefined} testId="actual-focus-segment">
            <span>{entry && nonWork ? entry.areaTitle : 'Focus'}</span>
            <small>{timeLabel(segment.startedAt)}–{segment.endedAt ? timeLabel(segment.endedAt) : 'Now'}{entry && !nonWork ? ` · ${entry.title}` : ''}</small>
          </TimelineBlock>
        })}
        {lane === 'plans' && dashboard.plans.map((plan) => <TimelineBlock key={plan.id} start={plan.scheduledStart} end={plan.scheduledEnd} rangeStart={rangeStart} rangeEnd={rangeEnd} color={labelColor(dashboard.labels, plan.labelId)} className={`is-plan is-${plan.status.toLowerCase()}`} onActivate={locked ? undefined : () => onEditPlan(plan)} onTimeChange={locked || plan.status !== 'Planned' ? undefined : (start, end) => onChangePlan(plan, start, end)} editable={!locked && plan.status === 'Planned'} ariaLabel={locked ? undefined : `Edit ${plan.title}`} testId="planned-session-block">
          <span>{plan.title}</span>
          <small>{timeLabel(plan.scheduledStart)}–{timeLabel(plan.scheduledEnd)}</small>
          {plan.status === 'Planned' && <button type="button" className="tt-block-start" onPointerDown={(event) => event.stopPropagation()} onClick={(event) => { event.stopPropagation(); onStartPlan(plan) }}><Play size={9} /> Start</button>}
        </TimelineBlock>)}
        {(lane === 'entries' || lane === 'plans') && timelineSelection?.lane === lane && <div
          className={`tt-timeline-selection is-${lane}`}
          data-testid={lane === 'entries' ? 'entry-time-selection' : 'plan-time-selection'}
          style={{
            '--tt-selection-top': `${(timelineSelection.startMs - rangeStart.getTime()) / Math.max(1, rangeEnd.getTime() - rangeStart.getTime()) * 100}%`,
            '--tt-selection-height': `${(timelineSelection.endMs - timelineSelection.startMs) / Math.max(1, rangeEnd.getTime() - rangeStart.getTime()) * 100}%`
          } as CSSProperties}
        ><Plus size={11} /><span>{timeLabel(new Date(timelineSelection.startMs).toISOString())}–{timeLabel(new Date(timelineSelection.endMs).toISOString())}</span></div>}
        {lane === 'calendar' && calendarEvents.map((event) => <TimelineBlock key={`${event.calendarId}:${event.id}`} start={event.start} end={event.end} rangeStart={rangeStart} rangeEnd={rangeEnd} color={calendar?.calendars.find((item) => item.id === event.calendarId)?.color || '#6f737d'} className="is-calendar" onActivate={locked ? undefined : () => onStartCalendar(event)} ariaLabel={locked ? undefined : `Start focus for ${event.title}`} testId="google-calendar-block">
          <span>{event.title}</span>
          <small>{timeLabel(event.start)}–{timeLabel(event.end)} · {event.calendarTitle || 'Calendar'}</small>
          <i><Play size={9} /> Start</i>
        </TimelineBlock>)}
        {lane === 'entries' && dashboard.entries.length === 0 && <div className="tt-lane-empty"><Plus size={12} /> Drag to add forgotten work</div>}
        {lane === 'focus' && dashboard.segments.length === 0 && <div className="tt-lane-empty">Start focus to build real timer segments.</div>}
        {lane === 'plans' && dashboard.plans.length === 0 && <div className="tt-lane-empty tt-lane-empty-button"><Plus size={12} /> Click or drag any time range</div>}
        {lane === 'calendar' && calendarEvents.length === 0 && <div className="tt-lane-empty">{selectedDate === localDateKey() ? 'No Google events in this day window.' : 'Google agenda is available for today.'}</div>}
      </div>)}
    </div>
  </section>
}

export function TimeTrackingPage() {
  const loadInFlightRef = useRef<Promise<void> | null>(null)
  const [tab, setTab] = useState<TrackingTab>('today')
  const [activityNow, setActivityNow] = useState(() => Date.now())
  const [selectedDate, setSelectedDate] = useState(localDateKey)
  const [dashboard, setDashboard] = useState<TimeTrackingDashboard>()
  const [report, setReport] = useState<TimeTrackingReport>()
  const [settings, setSettings] = useState<TimeTrackingSettings>()
  const [universalGodMode, setUniversalGodMode] = useState<UniversalGodModeState>()
  const [universalGodModeTarget, setUniversalGodModeTarget] = useState('')
  const [universalGodModeOpen, setUniversalGodModeOpen] = useState(false)
  const [universalGodModeGiveUpOpen, setUniversalGodModeGiveUpOpen] = useState(false)
  const [universalGodModeGiveUpText, setUniversalGodModeGiveUpText] = useState('')
  const [universalGodModeReflection, setUniversalGodModeReflection] = useState('')
  const [universalGodModeExitPassword, setUniversalGodModeExitPassword] = useState('')
  const [universalGodModeActivationPassword, setUniversalGodModeActivationPassword] = useState('')
  const [universalGodModePasswordWrittenDown, setUniversalGodModePasswordWrittenDown] = useState(false)
  const [launchOnStartup, setLaunchOnStartup] = useState(true)
  const [hud, setHud] = useState<HudSnapshot>()
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState<unknown>()
  const [planDraft, setPlanDraft] = useState<PlanDraft>()
  const [entryDraft, setEntryDraft] = useState<EntryDraft>()
  const [labelDraft, setLabelDraft] = useState<LabelDraft>()
  const [ruleDraft, setRuleDraft] = useState<RuleDraft>()
  const [pendingFocusStart, setPendingFocusStart] = useState<PendingFocusStart>()
  const [selectedEntryId, setSelectedEntryId] = useState<string>()
  const [entryActivity, setEntryActivity] = useState<ActivityEvidence[]>([])
  const [entryActivityView, setEntryActivityView] = useState<EntryActivityView>('titles')
  const [entryActivityLoading, setEntryActivityLoading] = useState(false)
  const [entryCorrection, setEntryCorrection] = useState<EntryCorrectionDraft>()
  const range = useMemo(() => weekRange(selectedDate), [selectedDate])

  const load = useCallback((silent = false): Promise<void> => {
    if (loadInFlightRef.current) return loadInFlightRef.current
    if (!silent) setLoading(true)
    setError(undefined)
    const request = (async () => {
      try {
        const [nextDashboard, nextSettings, nextHud, nextReport, nextUniversalGodMode, nextLaunchOnStartup] = await Promise.all([
          window.transcendence.timeTracking.dashboard(selectedDate),
          window.transcendence.timeTracking.getSettings(),
          window.transcendence.hud.getSnapshot(),
          window.transcendence.timeTracking.report({ start: `${range.start}T00:00:00`, end: `${range.endExclusive}T00:00:00` }),
          window.transcendence.timeTracking.getUniversalGodMode(),
          window.transcendence.timeTracking.getLaunchOnStartup()
        ])
        setDashboard(nextDashboard)
        setSettings(nextSettings)
        setHud(nextHud)
        setReport(nextReport)
        setUniversalGodMode(nextUniversalGodMode)
        setLaunchOnStartup(nextLaunchOnStartup)
        setActivityNow(Date.now())
      } catch (caught) {
        setError(caught)
      } finally {
        if (!silent) setLoading(false)
      }
    })()
    loadInFlightRef.current = request
    void request.finally(() => { if (loadInFlightRef.current === request) loadInFlightRef.current = null })
    return request
  }, [range.endExclusive, range.start, selectedDate])

  useEffect(() => {
    const timer = window.setTimeout(() => { void load(false) }, 0)
    return () => window.clearTimeout(timer)
  }, [load])
  useEffect(() => window.transcendence.focus.onChanged(() => { void load(true) }), [load])
  useEffect(() => window.transcendence.timeTracking.onChanged(() => { void load(true) }), [load])
  useEffect(() => window.transcendence.googleCalendar.onChanged(() => { void load(true) }), [load])
  useEffect(() => {
    const focusIsRunning = dashboard?.entries.some((entry) => entry.status.toLowerCase() === 'running' || (!entry.manual && Boolean(entry.startedAt) && !entry.endedAt))
    if (selectedDate !== localDateKey() || !settings?.watcherEnabled || settings.trackingPaused || (tab !== 'activity' && !focusIsRunning && !settings.automaticTrackingEnabled)) return
    const timer = window.setInterval(() => { void load(true) }, 30_000)
    return () => window.clearInterval(timer)
  }, [dashboard?.entries, load, selectedDate, settings?.automaticTrackingEnabled, settings?.trackingPaused, settings?.watcherEnabled, tab])

  async function mutate(key: string, action: () => Promise<unknown>): Promise<void> {
    if (busy) return
    setBusy(key)
    setError(undefined)
    try {
      await action()
      await load()
    } catch (caught) {
      setError(caught)
    } finally {
      setBusy('')
    }
  }

  function openNewPlan(event?: HudCalendarEvent): void {
    const start = event ? toLocalInput(event.start) : defaultStart(selectedDate)
    setPlanDraft({
      title: event?.title || '',
      description: event ? `Planned from ${event.calendarTitle || 'Google Calendar'}` : '',
      labelId: '',
      taskId: '',
      scheduledStart: start,
      scheduledEnd: event ? toLocalInput(event.end) : addMinutes(start, 50),
      status: 'Planned'
    })
  }

  function openNewPlanAt(startedAt: string, endedAt?: string): void {
    const start = toLocalInput(startedAt)
    setPlanDraft({
      title: '',
      description: '',
      labelId: '',
      taskId: '',
      scheduledStart: start,
      scheduledEnd: endedAt ? toLocalInput(endedAt) : addMinutes(start, 50),
      status: 'Planned'
    })
  }

  function openPlan(plan: TimePlan): void {
    setPlanDraft({
      id: plan.id,
      title: plan.title,
      description: plan.description || '',
      labelId: plan.labelId || '',
      taskId: plan.taskId || '',
      scheduledStart: toLocalInput(plan.scheduledStart),
      scheduledEnd: toLocalInput(plan.scheduledEnd),
      status: plan.status
    })
  }

  function savePlan(): void {
    if (!planDraft?.title.trim() || !planDraft.scheduledStart || !planDraft.scheduledEnd) return
    const input: TimePlanInput = {
      id: planDraft.id,
      title: planDraft.title.trim(),
      description: planDraft.description.trim() || undefined,
      labelId: planDraft.labelId || undefined,
      taskId: planDraft.taskId || undefined,
      scheduledStart: fromLocalInput(planDraft.scheduledStart),
      scheduledEnd: fromLocalInput(planDraft.scheduledEnd),
      status: planDraft.status,
      targetMinutes: Math.max(1, Math.round((new Date(planDraft.scheduledEnd).getTime() - new Date(planDraft.scheduledStart).getTime()) / 60_000))
    }
    void mutate('plan', async () => { await window.transcendence.timeTracking.savePlan(input); setPlanDraft(undefined) })
  }

  function changePlanTime(plan: TimePlan, scheduledStart: string, scheduledEnd: string): void {
    void mutate(`move-plan:${plan.id}`, () => window.transcendence.timeTracking.savePlan({
      id: plan.id,
      title: plan.title,
      description: plan.description,
      labelId: plan.labelId,
      taskId: plan.taskId,
      scheduledStart,
      scheduledEnd,
      status: plan.status,
      targetMinutes: Math.max(1, Math.round((Date.parse(scheduledEnd) - Date.parse(scheduledStart)) / 60_000))
    }))
  }

  function startPlan(plan: TimePlan): void {
    const options: FocusStartOptions = {
      taskId: plan.taskId,
      plannedSessionId: plan.id,
      targetMinutes: plan.targetMinutes,
      title: plan.title,
      description: plan.description,
      mode: 'focus'
    }
    setPendingFocusStart({ title: plan.title, options, godMode: false })
  }

  function startCalendar(event: HudCalendarEvent): void {
    const options: FocusStartOptions = {
      title: event.title,
      description: `Started from ${event.calendarTitle || 'Google Calendar'}`,
      targetMinutes: Math.max(1, Math.round((new Date(event.end).getTime() - new Date(event.start).getTime()) / 60_000)),
      mode: 'focus'
    }
    setPendingFocusStart({ title: event.title, options, godMode: false })
  }

  function confirmFocusStart(): void {
    if (!pendingFocusStart) return
    if (pendingFocusStart.godMode && (!settings?.watcherEnabled || settings.nonFocusLabelIds.length === 0)) {
      setError(new Error('God Mode needs foreground activity tracking and at least one Non-Focus Category.'))
      return
    }
    if (pendingFocusStart.godMode && !window.confirm('Start GOD MODE? Every Non-Focus Category is blocked immediately. There is no pause, snooze, or allow; only Stop or Complete ends it.')) return
    const options: FocusStartOptions = { ...pendingFocusStart.options, godMode: pendingFocusStart.godMode }
    void mutate('start-focus', async () => { await window.transcendence.focus.start(options); setPendingFocusStart(undefined) })
  }

  function startUniversalGodMode(): void {
    if (!settings?.watcherEnabled || !settings.nonFocusLabelIds.length) {
      setError(new Error('Universal God Mode needs foreground activity tracking and at least one Non-Focus Category.'))
      return
    }
    const [kindToken, id] = universalGodModeTarget.split(':', 2)
    if (!id) {
      setError(new Error('Choose an Input Goal or today KPI before switching on GOD MODE.'))
      return
    }
    const target: UniversalGodModeTarget | undefined = kindToken === 'input_goal'
      ? hud?.goals.find((goal) => goal.id === id) && { kind: 'input_goal', id, title: hud.goals.find((goal) => goal.id === id)!.title }
      : kindToken === 'daily_kpi'
        ? hud?.availableKpis.find((kpi) => kpi.metricId === id && kpi.cadence === 'daily') && { kind: 'daily_kpi', id, title: hud.availableKpis.find((kpi) => kpi.metricId === id)!.name }
        : undefined
    if (!target) {
      setError(new Error('Choose an Input Goal or today KPI before switching on GOD MODE.'))
      return
    }
    if (!window.confirm(`Switch on universal GOD MODE until “${target.title}” reaches 100%? Every Non-Focus app and site will be blocked while TranscendenceOS is running.`)) return
    void mutate('universal-god-mode-start', async () => {
      setUniversalGodMode(await window.transcendence.timeTracking.startUniversalGodMode({ target, exitPassword: settings.godModeExitDifficulty === 3 ? universalGodModeActivationPassword : undefined }))
      setUniversalGodModeOpen(false)
      setUniversalGodModeActivationPassword('')
      setUniversalGodModePasswordWrittenDown(false)
    })
  }

  function endUniversalGodMode(): void {
    const difficulty = universalGodMode?.exitDifficulty ?? 1
    if (!godModeExitReady(difficulty, universalGodModeGiveUpText, universalGodModeReflection, universalGodModeExitPassword)) return
    void mutate('universal-god-mode-end', async () => {
      setUniversalGodMode(await window.transcendence.timeTracking.endUniversalGodMode(godModeExitChallenge(difficulty, universalGodModeGiveUpText, universalGodModeReflection, universalGodModeExitPassword)))
      setUniversalGodModeGiveUpOpen(false)
      setUniversalGodModeGiveUpText('')
      setUniversalGodModeReflection('')
      setUniversalGodModeExitPassword('')
    })
  }

  function openUniversalGodModeSetup(): void {
    setUniversalGodModeActivationPassword(settings?.godModeExitDifficulty === 3 ? generateGodModePassword() : '')
    setUniversalGodModePasswordWrittenDown(false)
    setUniversalGodModeOpen(true)
  }

  function openUniversalGodModeGiveUp(): void {
    setUniversalGodModeGiveUpText('')
    setUniversalGodModeReflection('')
    setUniversalGodModeExitPassword('')
    setUniversalGodModeGiveUpOpen(true)
  }

  function changeLaunchOnStartup(enabled: boolean): void {
    setLaunchOnStartup(enabled)
    void window.transcendence.timeTracking.setLaunchOnStartup(enabled).catch((caught: unknown) => {
      setLaunchOnStartup(!enabled)
      setError(caught)
    })
  }

  function openNewEntry(): void {
    const start = defaultStart(selectedDate)
    setEntryDraft({ title: '', description: '', labelId: '', taskId: '', plannedSessionId: '', mode: 'focus', startedAt: start, endedAt: addMinutes(start, 30) })
  }

  function openNewEntryAt(startedAt: string, endedAt: string): void {
    setEntryDraft({
      title: '',
      description: '',
      labelId: '',
      taskId: '',
      plannedSessionId: '',
      mode: 'focus',
      startedAt: toLocalInput(startedAt),
      endedAt: toLocalInput(endedAt)
    })
  }

  function openEntry(entry: TimeEntry): void {
    setEntryDraft({
      id: entry.id,
      title: entry.title,
      description: entry.description || '',
      labelId: entry.labelId || '',
      taskId: entry.taskId || '',
      plannedSessionId: entry.plannedSessionId || '',
      mode: entry.mode,
      startedAt: toLocalInput(entry.startedAt),
      endedAt: toLocalInput(entry.endedAt || (entry.startedAt ? new Date(new Date(entry.startedAt).getTime() + entry.elapsedSeconds * 1000).toISOString() : undefined))
    })
  }

  function saveEntry(): void {
    if (!entryDraft?.title.trim() || !entryDraft.startedAt || !entryDraft.endedAt) return
    const input: TimeEntryInput = {
      id: entryDraft.id,
      title: entryDraft.title.trim(),
      description: entryDraft.description.trim() || undefined,
      labelId: entryDraft.labelId || undefined,
      taskId: entryDraft.taskId || undefined,
      plannedSessionId: entryDraft.plannedSessionId || undefined,
      mode: entryDraft.mode,
      startedAt: fromLocalInput(entryDraft.startedAt),
      endedAt: fromLocalInput(entryDraft.endedAt)
    }
    void mutate('entry', async () => { await window.transcendence.timeTracking.saveManualEntry(input); setEntryDraft(undefined) })
  }

  function openEntryDetails(entry: TimeEntry): void {
    setSelectedEntryId(entry.id)
    setEntryCorrection({
      labelId: entry.labelId || '',
      startedAt: toLocalInput(entry.startedAt),
      endedAt: toLocalInput(entry.endedAt)
    })
    setEntryActivity([])
    setEntryActivityView('titles')
    setEntryActivityLoading(true)
    void window.transcendence.timeTracking.entryActivity(entry.id)
      .then((activity) => setEntryActivity(activity))
      .catch((caught: unknown) => setError(caught))
      .finally(() => setEntryActivityLoading(false))
  }

  function changeEntryTime(entry: TimeEntry, startedAt: string, endedAt: string): void {
    void mutate(`move-entry:${entry.id}`, () => window.transcendence.timeTracking.updateEntry({ id: entry.id, startedAt, endedAt }))
  }

  function saveEntryCorrection(): void {
    if (!selectedEntry || !entryCorrection?.startedAt || !entryCorrection.endedAt) return
    void mutate(`correct-entry:${selectedEntry.id}`, async () => {
      await window.transcendence.timeTracking.updateEntry({
        id: selectedEntry.id,
        ...(!isNonWorkEntry(selectedEntry) ? { labelId: entryCorrection.labelId || null } : {}),
        startedAt: fromLocalInput(entryCorrection.startedAt),
        endedAt: fromLocalInput(entryCorrection.endedAt)
      })
    })
  }

  function deleteEntry(entry: TimeEntry): void {
    if (['running', 'paused'].includes(entry.status.toLowerCase())) {
      setError(new Error('Stop the active focus session before deleting it.'))
      return
    }
    if (!window.confirm(`Delete time entry “${entry.title}” and its captured activity? This cannot be undone.`)) return
    void mutate(`delete-entry:${entry.id}`, async () => {
      await window.transcendence.timeTracking.deleteEntry(entry.id)
      if (selectedEntryId === entry.id) setSelectedEntryId(undefined)
    })
  }

  function openNewLabel(): void {
    setLabelDraft({ title: '', description: '', color: '#7d70bd', focusClass: 'focus' })
  }

  function openLabel(label: TimeLabel): void {
    setLabelDraft({ id: label.id, title: label.title, description: label.description, color: label.color, focusClass: label.focusClass === 'neutral' ? 'neutral' : 'focus' })
  }

  function saveLabel(): void {
    if (!labelDraft?.title.trim()) return
    const input: TimeLabelInput = { ...labelDraft, title: labelDraft.title.trim(), description: labelDraft.description.trim() }
    void mutate('label', async () => { await window.transcendence.timeTracking.saveLabel(input); setLabelDraft(undefined) })
  }

  function openNewRule(evidence?: RecentActivityItem): void {
    const selectedEvidence = evidence || dashboard?.recentActivity[0]
    const target: ActivityRule['target'] = selectedEvidence?.siteHost ? 'site' : 'app'
    const pattern = selectedEvidence?.siteHost || selectedEvidence?.app || ''
    setRuleDraft({
      title: pattern ? `Classify ${pattern}` : '',
      target,
      match: 'contains',
      pattern,
      labelId: '',
      priority: '100',
      source: selectedEvidence ? 'recent' : 'website',
      evidenceId: selectedEvidence?.id || '',
      titleKeyword: ''
    })
  }

  function openRule(rule: ActivityRule): void {
    setRuleDraft({ id: rule.id, title: rule.title, target: rule.target, match: rule.match, pattern: rule.pattern, labelId: rule.labelId || '', priority: String(rule.priority), source: rule.target === 'site' ? 'website' : rule.target === 'app' && !rule.titlePattern ? 'app' : 'recent', evidenceId: '', titleKeyword: rule.titlePattern || (rule.target === 'title' ? rule.pattern : '') })
  }

  function saveRule(): void {
    if (!ruleDraft?.title.trim() || !ruleDraft.pattern.trim()) return
    const input: ActivityRuleInput = {
      id: ruleDraft.id,
      title: ruleDraft.title.trim(),
      target: ruleDraft.source === 'website' ? 'site' : ruleDraft.source === 'app' ? 'app' : ruleDraft.target,
      match: ruleDraft.match,
      pattern: ruleDraft.pattern.trim(),
      titlePattern: ruleDraft.source === 'recent' ? ruleDraft.titleKeyword.trim() || undefined : undefined,
      titleMatch: ruleDraft.source === 'recent' && ruleDraft.titleKeyword.trim() ? 'contains' : undefined,
      labelId: ruleDraft.labelId || undefined,
      focusClass: settings?.nonFocusLabelIds.includes(ruleDraft.labelId) ? 'distracting' : 'focus',
      priority: Number(ruleDraft.priority) || 100
    }
    void mutate('rule', async () => { await window.transcendence.timeTracking.saveRule(input); setRuleDraft(undefined) })
  }

  function updateSettings(patch: Partial<TimeTrackingSettings>): void {
    if (!settings) return
    setSettings({ ...settings, ...patch })
    void window.transcendence.timeTracking.setSettings(patch).catch((caught: unknown) => {
      setError(caught)
      void load(true)
    })
  }

  function toggleCategorySetting(key: 'nonFocusLabelIds' | 'distractionLabelIds', labelId: string, checked: boolean): void {
    if (!settings) return
    const values = checked ? [...new Set([...settings[key], labelId])] : settings[key].filter((id) => id !== labelId)
    if (key === 'distractionLabelIds' && checked && !settings.nonFocusLabelIds.includes(labelId)) {
      updateSettings({ distractionLabelIds: values, nonFocusLabelIds: [...settings.nonFocusLabelIds, labelId] })
      return
    }
    if (key === 'nonFocusLabelIds' && !checked && settings.distractionLabelIds.includes(labelId)) {
      updateSettings({ nonFocusLabelIds: values, distractionLabelIds: settings.distractionLabelIds.filter((id) => id !== labelId) })
      return
    }
    updateSettings({ [key]: values })
  }

  const dayStart = hud?.preferences.dayStartTime || '06:00'
  const dayEnd = hud?.preferences.dayEndTime || '23:00'
  const labels = dashboard?.labels.filter((label) => label.active) ?? []
  const selectedEntry = dashboard?.entries.find((entry) => entry.id === selectedEntryId)
  const entryActivityGroups = useMemo(() => groupEntryActivity(entryActivity, entryActivityView), [entryActivity, entryActivityView])
  const entryActivitySeconds = entryActivityGroups.reduce((sum, group) => sum + group.seconds, 0)
  const entryQuality = useMemo(() => {
    let focusSeconds = 0
    let nonFocusSeconds = 0
    let neutralSeconds = 0
    let unclassifiedSeconds = 0
    for (const item of entryActivity) {
      const label = dashboard?.labels.find((candidate) => candidate.id === item.labelId)
      if (!item.labelId || !label) unclassifiedSeconds += item.elapsedSeconds
      else if (settings?.nonFocusLabelIds.includes(item.labelId) || settings?.distractionLabelIds.includes(item.labelId) || item.focusClass === 'distracting') nonFocusSeconds += item.elapsedSeconds
      else if (label.focusClass === 'neutral' || item.focusClass === 'neutral') neutralSeconds += item.elapsedSeconds
      else focusSeconds += item.elapsedSeconds
    }
    const scoredSeconds = focusSeconds + nonFocusSeconds
    return {
      focusSeconds,
      nonFocusSeconds,
      neutralSeconds,
      unclassifiedSeconds,
      focusPercent: scoredSeconds ? Math.round(focusSeconds / scoredSeconds * 100) : undefined
    }
  }, [dashboard?.labels, entryActivity, settings?.distractionLabelIds, settings?.nonFocusLabelIds])
  const focusEvidence = dashboard?.focusEvidence
  const observed = focusEvidence?.observedSeconds ?? 0
  const activeEntry = dashboard?.entries.find((entry) => ['running', 'paused'].includes(entry.status.toLowerCase()))
  const activeManualEntry = activeEntry && !activeEntry.automatic ? activeEntry : undefined
  const hasActiveManualFocus = activeManualEntry != null || (hud?.focus.active != null && hud.focus.active.automatic !== true)
  const manualFocusPaused = activeManualEntry?.status.toLowerCase() === 'paused' || hud?.focus.active?.status === 'paused'
  const activeGodMode = activeManualEntry?.godMode === true || hud?.focus.active?.godMode === true
  const universalGodModeActive = universalGodMode?.active === true
  const godModeEnforced = activeGodMode || universalGodModeActive
  const trackingState = dashboard?.trackingStatus.state || (settings?.trackingPaused ? 'paused' : 'waiting')
  const trackingStateLabel = universalGodModeActive
    ? settings?.trackingPaused ? 'GOD · RECORDING PAUSED' : `GOD → ${universalGodMode?.targetTitle || 'Assigned target'}`
    : activeGodMode
    ? 'GOD MODE'
    : trackingState === 'auto_tracking'
    ? 'Auto tracking'
    : trackingState === 'detecting'
      ? `Detecting ${timerDuration(dashboard?.trackingStatus.detectionSeconds || 0)} / ${timerDuration(dashboard?.trackingStatus.thresholdSeconds || settings?.autoStartThresholdSeconds || 180)}`
      : trackingState === 'manual'
        ? 'Manual'
        : trackingState === 'paused'
          ? 'Paused'
          : 'Waiting'
  const activityForSelectedDate = useMemo(() => (dashboard?.recentActivity ?? [])
    .filter((item) => localDateKey(new Date(item.lastSeenAt)) === selectedDate)
    .sort((left, right) => right.lastSeenAt.localeCompare(left.lastSeenAt)), [dashboard?.recentActivity, selectedDate])
  const latestActivity = useMemo(() => [...(dashboard?.recentActivity ?? [])]
    .sort((left, right) => right.lastSeenAt.localeCompare(left.lastSeenAt))[0], [dashboard?.recentActivity])
  const activityApps = useMemo(() => {
    const groups = new Map<string, { key: string; title: string; app: string; count: number; lastSeenAt: string; labelId?: string; focusClass: RecentActivityItem['focusClass'] }>()
    for (const item of activityForSelectedDate) {
      const title = item.siteHost || item.app || 'Unknown activity'
      const key = `${item.siteHost ? 'site' : 'app'}:${title.toLocaleLowerCase()}`
      const current = groups.get(key)
      if (current) current.count += 1
      else groups.set(key, { key, title, app: item.app, count: 1, lastSeenAt: item.lastSeenAt, labelId: item.labelId, focusClass: item.focusClass })
    }
    return [...groups.values()].sort((left, right) => right.lastSeenAt.localeCompare(left.lastSeenAt))
  }, [activityForSelectedDate])
  const activityTimelineStart = new Date(`${selectedDate}T${dayStart}:00`)
  const activityTimelineEnd = new Date(`${selectedDate}T${dayEnd}:00`)
  if (activityTimelineEnd <= activityTimelineStart) activityTimelineEnd.setDate(activityTimelineEnd.getDate() + 1)
  const activityTimelineLength = Math.max(1, activityTimelineEnd.getTime() - activityTimelineStart.getTime())
  const activityTimelineHours = Array.from({ length: Math.max(2, Math.ceil(activityTimelineLength / 3_600_000 / 2) + 1) }, (_, index) => {
    const value = new Date(activityTimelineStart)
    value.setHours(value.getHours() + index * 2)
    return value
  })
  const latestActivityAgeSeconds = latestActivity ? Math.max(0, Math.floor((activityNow - Date.parse(latestActivity.lastSeenAt)) / 1000)) : undefined
  const activityLive = selectedDate === localDateKey() && settings?.watcherEnabled === true && settings.trackingPaused !== true && latestActivityAgeSeconds !== undefined && latestActivityAgeSeconds <= 15
  const activityStatus = !settings?.watcherEnabled
    ? { className: 'off', title: 'Watcher is off', detail: 'Enable foreground activity tracking in Labels & rules.' }
    : settings.trackingPaused && universalGodModeActive
      ? { className: 'paused', title: 'Recording paused · God Mode guard live', detail: 'Foreground activity is classified in memory for blocking only; no activity, work hours, or timers are recorded.' }
      : settings.trackingPaused
      ? { className: 'paused', title: 'Tracking is paused', detail: 'Resume tracking to receive app and website samples.' }
      : activityLive
        ? { className: 'live', title: 'Receiving activity now', detail: `Last sample ${latestActivityAgeSeconds}s ago.` }
        : latestActivity
          ? { className: 'stale', title: 'Watcher on · no fresh sample', detail: `Last captured ${timeLabel(latestActivity.lastSeenAt)} from ${latestActivity.siteHost || latestActivity.app}.` }
          : { className: 'stale', title: 'Watcher on · waiting for first sample', detail: 'Use an app or browser window, then return here.' }

  // The activity watcher and God Mode enforcement live in the desktop app; the browser tracks manually.
  const desktop = godModeEnforcerAvailable()
  return <div className="tt-page" data-testid="time-tracking-page">
    <header className="tt-page-header">
      <div>
        <h1>Time tracking</h1>
        <p>Make the work visible: plan sessions, run the focus timer, and classify the time your computer actually observed.</p>
      </div>
      <div className="tt-header-controls">
        {!desktop && <span className="h-status" title="App and website tracking runs in the TranscendenceOS desktop app">Manual tracking</span>}
        {desktop && <LiveTrackingState className={`tt-tracking-state is-${godModeEnforced ? 'god-mode' : trackingState}`} label={trackingStateLabel} trackingState={trackingState} detectionSeconds={dashboard?.trackingStatus.detectionSeconds || 0} thresholdSeconds={dashboard?.trackingStatus.thresholdSeconds || settings?.autoStartThresholdSeconds || 180} />}
        {desktop && <button type="button" className={`tt-universal-god-toggle${universalGodModeActive ? ' is-active' : ''}`} data-testid="universal-god-mode-toggle" onClick={() => universalGodModeActive ? openUniversalGodModeGiveUp() : openUniversalGodModeSetup()}><ShieldAlert size={12} />{universalGodModeActive ? `GIVE UP · L${universalGodMode?.exitDifficulty ?? 1}` : `God Mode · L${settings?.godModeExitDifficulty ?? 1}`}</button>}
        {(desktop || hasActiveManualFocus) && <button type="button" className={`tt-tracking-pause${activeGodMode ? ' is-god-mode' : ''}`} data-testid="tracking-pause-toggle" aria-label={activeGodMode ? 'End session GOD MODE first' : manualFocusPaused ? 'Resume manual focus' : hasActiveManualFocus ? 'Pause manual focus' : settings?.trackingPaused ? 'Resume recording' : 'Pause recording'} title={activeGodMode ? 'Session GOD MODE cannot be paused' : universalGodModeActive ? 'God Mode enforcement remains active while recording is paused' : undefined} disabled={!settings || activeGodMode} onClick={() => hasActiveManualFocus ? void mutate('focus-pause', () => manualFocusPaused ? window.transcendence.focus.resume() : window.transcendence.focus.pause()) : updateSettings({ trackingPaused: !settings?.trackingPaused })}>{activeGodMode ? <ShieldAlert size={12} /> : manualFocusPaused || (!hasActiveManualFocus && settings?.trackingPaused) ? <Play size={12} /> : <Pause size={12} />}{activeGodMode ? 'Locked' : manualFocusPaused ? 'Resume focus' : hasActiveManualFocus ? 'Pause focus' : settings?.trackingPaused ? 'Resume recording' : 'Pause recording'}</button>}
        {hasActiveManualFocus && <div className="tt-active-focus-actions"><button type="button" aria-label="Stop active focus" onClick={() => void mutate('focus-stop', () => window.transcendence.focus.stop(false))}><Square size={11} /> Stop</button><button type="button" aria-label="Complete active focus" onClick={() => void mutate('focus-complete', () => window.transcendence.focus.stop(true))}><Check size={11} /> Complete</button></div>}
        <div className="tt-date-nav" aria-label="Selected date">
          <button type="button" aria-label="Previous day" onClick={() => setSelectedDate(moveDate(selectedDate, -1))}><ChevronLeft size={16} /></button>
          <button type="button" className="tt-date-value" onClick={() => setSelectedDate(localDateKey())}><span>{dateTitle(selectedDate)}</span><small>{selectedDate === localDateKey() ? 'Today' : 'Return to today'}</small></button>
          <button type="button" aria-label="Next day" onClick={() => setSelectedDate(moveDate(selectedDate, 1))}><ChevronRight size={16} /></button>
          <button type="button" aria-label="Refresh time tracking" disabled={loading} onClick={() => void load()}><RefreshCw className={loading ? 'is-spinning' : ''} size={14} /></button>
        </div>
      </div>
    </header>

    <nav className="tt-tabs" aria-label="Time tracking views">{tabs.map(({ id, label, icon: Icon }) => <button type="button" key={id} className={tab === id ? 'is-active' : ''} aria-current={tab === id ? 'page' : undefined} onClick={() => setTab(id)}><Icon size={13} />{label}</button>)}</nav>
    <ErrorNotice error={error} />

    {loading && !dashboard && <div className="tt-loading"><Clock3 size={18} /> Loading time data…</div>}

    {dashboard && tab === 'today' && <>
      <section className="tt-summary-strip" aria-label="Today time summary">
        <div><span>Work Hours</span><strong>{duration(dashboard.totalSeconds)}</strong><small>{dashboard.entries.length} time entries</small></div>
        <div className="tt-focus-score"><span>Real focus percent</span><strong>{settings?.watcherEnabled && (focusEvidence?.scoredSeconds || 0) > 0 ? `${Math.round(focusEvidence?.focusPercent || 0)}%` : '—'}</strong><small>{settings?.watcherEnabled && (focusEvidence?.scoredSeconds || 0) > 0 ? 'Activity evidence + manual absolutes' : 'Not enough evidence'}</small><div><i style={{ width: `${settings?.watcherEnabled && (focusEvidence?.scoredSeconds || 0) > 0 ? Math.max(0, Math.min(100, focusEvidence?.focusPercent || 0)) : 0}%` }} /></div></div>
        <div><span>Observed activity</span><strong>{duration(observed)}</strong><small>{settings?.watcherEnabled ? 'Activity watcher on' : 'Activity watcher off'}</small></div>
        <div><span>Unclassified</span><strong>{duration(focusEvidence?.uncategorizedSeconds || 0)}</strong><small>{dashboard.recentUnclassified.length} recent samples</small></div>
        <div className="tt-summary-actions"><Button variant="secondary" disabled={activeGodMode} onClick={() => setPendingFocusStart({ title: 'Manual focus', options: { title: 'Manual focus', mode: 'focus' }, godMode: false })}><Play size={13} /> Start focus</Button><Button className="tt-primary-action" disabled={activeGodMode} onClick={() => openNewPlan()}><Plus size={14} /> Plan session</Button></div>
      </section>
      <DayTimeline dashboard={dashboard} calendar={selectedDate === localDateKey() ? hud?.calendar : undefined} dayStart={dayStart} dayEnd={dayEnd} selectedDate={selectedDate} onNewPlanAt={openNewPlanAt} onNewEntryAt={openNewEntryAt} onEditPlan={openPlan} onChangePlan={changePlanTime} onOpenEntry={openEntryDetails} onChangeEntry={changeEntryTime} onStartPlan={startPlan} onStartCalendar={startCalendar} locked={activeGodMode} />
      <section className="tt-breakdown-row">
        <div className="tt-card tt-focus-breakdown">
          <header><div><CircleDot size={13} /><strong>Observed classification</strong></div><small>Only captured foreground activity counts</small></header>
          <div className="tt-stacked-bar" aria-label="Focus classification breakdown">
            {observed > 0 && <>
              <i className="is-focus" style={{ width: `${(focusEvidence?.focusSeconds || 0) / observed * 100}%` }} />
              <i className="is-neutral" style={{ width: `${(focusEvidence?.neutralSeconds || 0) / observed * 100}%` }} />
              <i className="is-nonfocus" style={{ width: `${(focusEvidence?.nonFocusSeconds || 0) / observed * 100}%` }} />
              <i className="is-distracting" style={{ width: `${(focusEvidence?.distractingSeconds || 0) / observed * 100}%` }} />
              <i className="is-unclassified" style={{ width: `${(focusEvidence?.uncategorizedSeconds || 0) / observed * 100}%` }} />
            </>}
          </div>
          <div className="tt-breakdown-legend"><span className="is-focus">Focus <b>{duration(focusEvidence?.focusSeconds || 0)}</b></span><span className="is-neutral">Neutral <b>{duration(focusEvidence?.neutralSeconds || 0)}</b></span><span className="is-nonfocus">Non-focus <b>{duration(focusEvidence?.nonFocusSeconds || 0)}</b></span><span className="is-distracting">Blocked drift <b>{duration(focusEvidence?.distractingSeconds || 0)}</b></span><span className="is-unclassified">Unclassified <b>{duration(focusEvidence?.uncategorizedSeconds || 0)}</b></span></div>
        </div>
        <div className="tt-card tt-label-mini-list">
          <header><div><Tag size={13} /><strong>Time by label</strong></div><button type="button" onClick={() => setTab('labels')}>Manage</button></header>
          {dashboard.byLabel.slice(0, 5).map((item) => <div key={item.labelId || item.labelTitle}><i style={{ background: item.color }} /><span>{item.labelTitle}</span><div><i style={{ width: `${item.percent}%`, background: item.color }} /></div><strong>{duration(item.totalSeconds)}</strong></div>)}
          {dashboard.byLabel.length === 0 && <p>No labeled time yet.</p>}
        </div>
      </section>
    </>}

    {dashboard && tab === 'activity' && <section className="tt-activity-page" data-testid="activity-page">
      <section className="tt-card tt-activity-live-card">
        <div className={`tt-activity-live-indicator is-${activityStatus.className}`}><i /><Activity size={16} /></div>
        <div><span>Activity watcher</span><strong>{activityStatus.title}</strong><small>{activityStatus.detail}</small></div>
        <div className="tt-activity-live-stats"><span><small>Captured today</small><strong>{activityForSelectedDate.length}</strong></span><span><small>Apps & sites</small><strong>{activityApps.length}</strong></span><span><small>Unclassified</small><strong>{activityForSelectedDate.filter((item) => !item.labelId).length}</strong></span></div>
        <Button variant="secondary" onClick={() => void load()}><RefreshCw size={12} /> Check now</Button>
      </section>

      <section className="tt-card tt-activity-timeline" aria-label="Captured activity timeline">
        <header className="tt-section-header"><div><span>Capture timeline</span><strong>When the watcher saw foreground activity.</strong><small>Each pulse is a locally captured app, window, or supported website context. The page refreshes every five seconds while open.</small></div><CircleDot size={17} /></header>
        <div className="tt-activity-track">
          <div>{activityTimelineHours.map((hour) => <i key={hour.toISOString()} style={{ left: `${Math.max(0, Math.min(100, (hour.getTime() - activityTimelineStart.getTime()) / activityTimelineLength * 100))}%` }}><span>{timeLabel(hour.toISOString())}</span></i>)}</div>
          {activityForSelectedDate.map((item, index) => {
            const position = Math.max(0, Math.min(100, (Date.parse(item.lastSeenAt) - activityTimelineStart.getTime()) / activityTimelineLength * 100))
            return <button type="button" key={item.id} className={`is-${item.focusClass}`} style={{ left: `${position}%`, '--tt-activity-row': index % 3 } as CSSProperties} title={`${item.windowTitle || item.siteHost || item.app} · ${timeLabel(item.lastSeenAt)}`} onClick={() => !item.labelId && openNewRule(item)} aria-label={`${item.siteHost || item.app} captured at ${timeLabel(item.lastSeenAt)}`}><i style={{ background: labelColor(labels, item.labelId) }} /></button>
          })}
          {activityForSelectedDate.length === 0 && <p>No activity captures for {shortDate(selectedDate)}.</p>}
        </div>
      </section>

      <div className="tt-activity-grid">
        <section className="tt-card tt-activity-log">
          <header className="tt-section-header"><div><span>Event log</span><strong>Latest captured contexts</strong><small>Newest sample first.</small></div><ListFilter size={17} /></header>
          <div>
            {activityForSelectedDate.map((item) => <article key={item.id} data-testid="activity-event-row"><div className="tt-activity-icon">{item.siteHost ? <Globe2 size={14} /> : <Laptop2 size={14} />}</div><div><strong>{item.windowTitle || item.siteHost || item.app || 'Unknown activity'}</strong><span>{item.siteHost || item.app}{item.siteHost ? ` · ${item.app}` : ''}</span><small>{timeLabel(item.firstSeenAt)}–{timeLabel(item.lastSeenAt)}{item.url ? ` · ${item.url}` : ''}</small></div><span className={`tt-activity-class is-${item.focusClass}`}><i style={{ background: labelColor(labels, item.labelId) }} />{item.labelId ? labelTitle(labels, item.labelId) : 'Unclassified'}</span>{!item.labelId && <button type="button" onClick={() => openNewRule(item)}><Tag size={11} /> Make rule</button>}</article>)}
            {activityForSelectedDate.length === 0 && <div className="tt-table-empty">No captured activity on this date. If this is today, check the live watcher status above.</div>}
          </div>
        </section>
        <section className="tt-card tt-activity-apps">
          <header className="tt-section-header"><div><span>Apps & websites</span><strong>What the watcher recognizes</strong><small>Distinct foreground contexts captured on this date.</small></div><Globe2 size={17} /></header>
          <div>{activityApps.map((item) => <article key={item.key}><i style={{ background: labelColor(labels, item.labelId) }} /><div><strong>{item.title}</strong><span>{item.app}</span></div><small>{item.count} context{item.count === 1 ? '' : 's'}</small><time>{timeLabel(item.lastSeenAt)}</time></article>)}{activityApps.length === 0 && <div className="tt-table-empty">Apps and websites will appear as the local watcher captures them.</div>}</div>
        </section>
      </div>
    </section>}

    {dashboard && tab === 'sessions' && <section className="tt-workspace-grid" inert={activeGodMode}>
      <div className="tt-card tt-table-card">
        <header className="tt-section-header"><div><span>Planned sessions</span><strong>Give focus a start and an end.</strong></div><Button onClick={() => openNewPlan()}><Plus size={13} /> New session</Button></header>
        <div className="tt-table" role="table" aria-label="Planned focus sessions">
          <div className="tt-table-row tt-table-head" role="row"><span>Session</span><span>When</span><span>Label</span><span>Status</span><span>Actions</span></div>
          {dashboard.plans.map((plan) => <div className="tt-table-row" role="row" key={plan.id} data-testid="planned-session-row">
            <div><strong>{plan.title}</strong><small>{plan.description || `${plan.targetMinutes} minute target`}</small></div>
            <div><span>{timeLabel(plan.scheduledStart)}–{timeLabel(plan.scheduledEnd)}</span><small>{shortDate(localDateKey(new Date(plan.scheduledStart)))}</small></div>
            <span className="tt-label-pill"><i style={{ background: labelColor(labels, plan.labelId) }} />{labelTitle(labels, plan.labelId)}</span>
            <span className={`tt-status is-${plan.status.toLowerCase()}`}>{plan.status}</span>
            <div className="tt-row-actions">{plan.status === 'Planned' && <button type="button" aria-label={`Start ${plan.title}`} onClick={() => startPlan(plan)}><Play size={12} /> Start</button>}<button type="button" aria-label={`Edit ${plan.title}`} onClick={() => openPlan(plan)}><Edit3 size={12} /></button><button type="button" className="is-danger" aria-label={`Delete ${plan.title}`} onClick={() => { if (window.confirm(`Delete planned session “${plan.title}”?`)) void mutate(`delete-plan:${plan.id}`, () => window.transcendence.timeTracking.archivePlan(plan.id)) }}><Trash2 size={12} /></button></div>
          </div>)}
          {dashboard.plans.length === 0 && <div className="tt-table-empty">No sessions planned for {shortDate(selectedDate)}.</div>}
        </div>
      </div>
      <aside className="tt-card tt-calendar-mirror">
        <header><CalendarDays size={14} /><strong>Calendar mirror</strong></header>
        <p>Your connected Google events stay separate from actual tracked time. Turn one into a planned session when it needs focus.</p>
        {(selectedDate === localDateKey() ? hud?.calendar.agenda : [])?.filter((event) => !event.allDay).map((event) => <article key={`${event.calendarId}:${event.id}`}><i style={{ background: hud?.calendar.calendars.find((item) => item.id === event.calendarId)?.color }} /><div><strong>{event.title}</strong><span>{timeLabel(event.start)}–{timeLabel(event.end)}</span></div><button type="button" aria-label={`Plan ${event.title}`} onClick={() => openNewPlan(event)}><Plus size={12} /></button></article>)}
        {selectedDate !== localDateKey() && <small>Google agenda mirroring is currently available on Today.</small>}
      </aside>
    </section>}

    {dashboard && tab === 'entries' && <section className="tt-card tt-table-card" inert={activeGodMode}>
      <header className="tt-section-header"><div><span>Time entries</span><strong>The auditable record of what happened.</strong><small>Automatic entries come from focus sessions. Manual edits are marked and locked from auto-relabeling.</small></div><Button onClick={openNewEntry}><Plus size={13} /> Manual entry</Button></header>
      <div className="tt-entry-summary"><span><b>{duration(dashboard.totalSeconds)}</b> Work tracked</span><span><b>{dashboard.entries.filter((entry) => entry.manual).length}</b> manual</span><span><b>{dashboard.entries.filter((entry) => !isNonWorkEntry(entry) && !entry.labelId).length}</b> unclassified Work</span></div>
      <div className="tt-table" role="table" aria-label="Time entries">
        <div className="tt-table-row tt-entry-row tt-table-head" role="row"><span>Entry</span><span>Time</span><span>Category</span><span>Source</span><span>Duration</span><span>Actions</span></div>
        {dashboard.entries.map((entry) => <div className="tt-table-row tt-entry-row" role="row" tabIndex={0} key={entry.id} data-testid="time-entry-row" onClick={() => openEntryDetails(entry)} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openEntryDetails(entry) } }}>
          <div><strong>{entry.title}</strong><small>{entry.description || entry.mode}</small></div>
          <span>{timeLabel(entry.startedAt)}–{timeLabel(entry.endedAt)}</span>
          {isNonWorkEntry(entry)
            ? <span className="tt-label-pill"><i style={{ background: entry.areaColor }} />{entry.areaTitle}</span>
            : <span className="tt-label-pill"><i style={{ background: labelColor(labels, entry.labelId) }} />{labelTitle(labels, entry.labelId)}</span>}
          <span className={`tt-source is-${entry.labelSource}`}>{labelSource(entry)}</span>
          <strong>{duration(entry.elapsedSeconds)}</strong>
          <div className="tt-row-actions"><button type="button" aria-label={`View activity for ${entry.title}`} onClick={(event) => { event.stopPropagation(); openEntryDetails(entry) }}><Activity size={12} /> Activity</button>{entry.manual && <button type="button" aria-label={`Edit ${entry.title}`} onClick={(event) => { event.stopPropagation(); openEntry(entry) }}><Edit3 size={12} /></button>}<button type="button" className="is-danger" aria-label={`Delete ${entry.title}`} disabled={['running', 'paused'].includes(entry.status.toLowerCase())} onClick={(event) => { event.stopPropagation(); deleteEntry(entry) }}><Trash2 size={12} /></button></div>
        </div>)}
        {dashboard.entries.length === 0 && <div className="tt-table-empty">No tracked or manual entries for this date.</div>}
      </div>
    </section>}

    {dashboard && report && tab === 'reports' && <section className="tt-reports">
      <header className="tt-report-period"><div><span>Weekly report</span><strong>{shortDate(range.start)} – {shortDate(range.end)}</strong></div><div><button type="button" aria-label="Previous week" onClick={() => setSelectedDate(moveDate(selectedDate, -7))}><ChevronLeft size={15} /></button><button type="button" aria-label="Next week" onClick={() => setSelectedDate(moveDate(selectedDate, 7))}><ChevronRight size={15} /></button></div></header>
      <div className="tt-report-kpis"><div><span>Total Work Hours</span><strong>{duration(report.totalSeconds)}</strong></div><div><span>Real focus percent</span><strong>{report.focusEvidence.scoredSeconds > 0 ? `${Math.round(report.focusEvidence.focusPercent)}%` : '—'}</strong><small>{report.focusEvidence.scoredSeconds > 0 ? 'Evidence + authoritative manual entries' : 'Not enough evidence'}</small></div><div><span>Focused work</span><strong>{duration(report.focusEvidence.focusSeconds)}</strong><small>Manual entries count in full</small></div><div><span>Non-focus work</span><strong>{duration(report.focusEvidence.nonFocusSeconds + report.focusEvidence.distractingSeconds)}</strong></div></div>
      <div className="tt-report-grid">
        <section className="tt-card tt-week-chart">
          <header><div><BarChart3 size={13} /><strong>Work Hours per day</strong></div><small>{duration(report.totalSeconds)} total</small></header>
          <div className="tt-bars" aria-label="Daily focus time chart">{report.dailyTotals.map((day) => {
            const max = Math.max(1, ...report.dailyTotals.map((item) => item.totalSeconds))
            return <div key={day.date}><span>{duration(day.totalSeconds)}</span><i><b style={{ height: `${Math.max(2, day.totalSeconds / max * 100)}%` }} /></i><strong>{new Intl.DateTimeFormat(undefined, { weekday: 'short' }).format(new Date(`${day.date}T12:00:00`))}</strong><small>{day.scoredSeconds > 0 ? `${Math.round(day.focusPercent)}%` : '—'}</small></div>
          })}</div>
        </section>
        <section className="tt-card tt-report-labels">
          <header><div><Tag size={13} /><strong>Time by label</strong></div><small>Tracked sessions</small></header>
          {report.byLabel.map((item) => <div key={item.labelId || item.labelTitle}><div><span><i style={{ background: item.color }} />{item.labelTitle}</span><strong>{duration(item.totalSeconds)}</strong></div><div><i style={{ width: `${item.percent}%`, background: item.color }} /></div><small>{Math.round(item.percent)}%</small></div>)}
          {report.byLabel.length === 0 && <p>No labeled time in this period.</p>}
        </section>
      </div>
    </section>}

    {dashboard && tab === 'labels' && <section className="tt-rules-workspace">
      {activeGodMode && <div className="tt-god-settings-lock"><ShieldAlert size={14} /><span><strong>Settings locked during GOD MODE</strong><small>Stop or Complete the session before changing automatic detection, labels, or categorization rules.</small></span></div>}
      <div className="tt-rules-settings-stack" inert={godModeEnforced}>
      <section className="tt-card tt-automatic-settings" data-testid="automatic-focus-settings">
        <header className="tt-section-header"><div><span>Focus / Automatic detection</span><strong>Let focused activity start the clock.</strong><small>Categories are focus by default. Neutral labels are excluded; selected Non-Focus Categories count against focus and never auto-start work.</small></div><Focus size={18} /></header>
        <div className="tt-automatic-grid">
          <label className="tt-master-toggle"><input data-testid="automatic-focus-detection" aria-label="Automatic Focus Detection" type="checkbox" checked={settings?.automaticTrackingEnabled || false} onChange={(event) => updateSettings({ automaticTrackingEnabled: event.target.checked })} /><span><strong>Automatic Focus Detection</strong><small>Start a count-up entry after continuous categorized focus activity—even while switching between work apps, websites, or labels.</small></span><b>{settings?.automaticTrackingEnabled ? 'On' : 'Off'}</b></label>
          <label><FieldLabel>Auto-start delay</FieldLabel><div className="tt-number-suffix"><input aria-label="Automatic focus start delay minutes" type="number" min="1" max="30" value={Math.max(1, Math.round((settings?.autoStartThresholdSeconds || 180) / 60))} onChange={(event) => setSettings((current) => current ? { ...current, autoStartThresholdSeconds: Number(event.target.value) * 60 } : current)} onBlur={(event) => updateSettings({ autoStartThresholdSeconds: Math.max(60, Number(event.target.value) * 60 || 180) })} /><span>min</span></div><small>Default 3 minutes</small></label>
          <label><FieldLabel>Non-focus auto-stop grace</FieldLabel><div className="tt-number-suffix"><input aria-label="Non-focus auto-stop grace minutes" type="number" min="0" max="30" value={Math.max(0, Math.round((settings?.autoStopGraceSeconds || 300) / 60))} onChange={(event) => setSettings((current) => current ? { ...current, autoStopGraceSeconds: Number(event.target.value) * 60 } : current)} onBlur={(event) => updateSettings({ autoStopGraceSeconds: Math.max(0, Number(event.target.value) * 60 || 0) })} /><span>min</span></div><small>Stops automatic entries, never manual ones</small></label>
          <fieldset className="tt-category-checklist" data-testid="non-focus-categories"><legend>Non-Focus Categories</legend><p>These categories lower Focus Score and do not qualify for automatic start.</p><div>{labels.map((label) => <label key={label.id}><input type="checkbox" aria-label={`Non-focus category ${label.title}`} checked={settings?.nonFocusLabelIds.includes(label.id) || false} onChange={(event) => toggleCategorySetting('nonFocusLabelIds', label.id, event.target.checked)} /><i style={{ background: label.color }} /><span>{label.title}</span>{label.focusClass === 'neutral' && <small>Neutral</small>}</label>)}</div></fieldset>
        </div>
      </section>

      <section className="tt-card tt-blocker-settings" data-testid="distraction-blocker-settings">
        <header className="tt-section-header"><div><span>Distraction blocker</span><strong>Interrupt category drift during active work.</strong><small>Separate from Non-Focus scoring. A selected blocker category is automatically marked Non-Focus, but not every Non-Focus category must be blocked.</small></div><ShieldAlert size={18} /></header>
        <div className="tt-blocker-grid">
          <label><FieldLabel>Blocker mode</FieldLabel><select aria-label="Distraction blocker mode" value={settings?.distractionBlockerMode || 'off'} onChange={(event) => updateSettings({ distractionBlockerMode: event.target.value as TimeTrackingSettings['distractionBlockerMode'] })}><option value="off">Off</option><option value="popup">Pop-up window (recommended)</option><option value="notification">Windows notification</option></select></label>
          <label><FieldLabel>Trigger after</FieldLabel><div className="tt-number-suffix"><input aria-label="Distraction blocker threshold seconds" type="number" min="5" max="600" step="5" value={settings?.distractionThresholdSeconds || 30} onChange={(event) => setSettings((current) => current ? { ...current, distractionThresholdSeconds: Number(event.target.value) } : current)} onBlur={(event) => updateSettings({ distractionThresholdSeconds: Math.max(5, Number(event.target.value) || 30) })} /><span>sec</span></div><small>Default 30 seconds</small></label>
          <fieldset className="tt-category-checklist" data-testid="distraction-categories"><legend>Distraction Categories</legend><p>During active work, these categories trigger the selected blocker after the threshold.</p><div>{labels.map((label) => <label key={label.id}><input type="checkbox" aria-label={`Distraction category ${label.title}`} checked={settings?.distractionLabelIds.includes(label.id) || false} onChange={(event) => toggleCategorySetting('distractionLabelIds', label.id, event.target.checked)} /><i style={{ background: label.color }} /><span>{label.title}</span>{settings?.distractionLabelIds.includes(label.id) && <small>Also Non-Focus</small>}</label>)}</div></fieldset>
          <div className="tt-godmode-note"><ShieldAlert size={14} /><span><strong>Two ways to use God Mode.</strong><small>A focus session can enforce it until that session ends. Universal God Mode is started from the top bar for any duration and blocks Non-Focus apps even without a focus timer.</small></span></div>
        </div>
      </section>

      <section className="tt-card tt-tracking-settings">
        <header className="tt-section-header"><div><span>Activity tracking</span><strong>Automatic local focus evidence.</strong><small>Foreground app, title, and website evidence is stored locally and classified by your rules. No AI, keystrokes, or screenshots.</small></div><ShieldCheck size={18} /></header>
        <div className="tt-setting-list">
          <label><input type="checkbox" checked={settings?.watcherEnabled || false} onChange={(event) => updateSettings({ watcherEnabled: event.target.checked })} /><span><strong>Track foreground activity</strong><small>Capture the active Windows app and supported browser host while tracking is available.</small></span><b>{settings?.watcherEnabled ? 'On' : 'Off'}</b></label>
          <label><input type="checkbox" checked={settings?.persistWindowTitles || false} onChange={(event) => updateSettings({ persistWindowTitles: event.target.checked })} /><span><strong>Store window titles</strong><small>Keep detailed local evidence so title rules can classify the exact work context.</small></span><b>{settings?.persistWindowTitles ? 'Detailed' : 'App only'}</b></label>
          <label><input type="checkbox" checked={settings?.persistFullUrls || false} onChange={(event) => updateSettings({ persistFullUrls: event.target.checked })} /><span><strong>Store full website URLs</strong><small>Keep local page-level evidence for precise domain or URL rules and maximum focus accuracy.</small></span><b>{settings?.persistFullUrls ? 'Full URL' : 'Domain only'}</b></label>
          <label><span><strong>Idle threshold</strong><small>Stop counting activity after this much input inactivity.</small></span><input aria-label="Idle threshold seconds" type="number" min="30" max="3600" step="30" value={settings?.idleThresholdSeconds || 300} onChange={(event) => setSettings((current) => current ? { ...current, idleThresholdSeconds: Number(event.target.value) } : current)} onBlur={(event) => updateSettings({ idleThresholdSeconds: Math.max(30, Number(event.target.value) || 300) })} /><b>seconds</b></label>
          <label><input aria-label="Launch TranscendenceOS with Windows" type="checkbox" checked={launchOnStartup} onChange={(event) => changeLaunchOnStartup(event.target.checked)} /><span><strong>Launch with Windows</strong><small>Starts hidden in the tray so automatic tracking and Universal God Mode can stay available without opening the dashboard.</small></span><b>{launchOnStartup ? 'On' : 'Off'}</b></label>
        </div>
      </section>

      <section className="tt-card tt-label-manager">
        <header className="tt-section-header"><div><span>Labels</span><strong>What kind of time was it?</strong><small>New labels count as Focus. Use Neutral for meetings/breaks, or mark negative categories in Non-Focus above.</small></div><Button onClick={openNewLabel}><Plus size={13} /> New label</Button></header>
        <div className="tt-label-grid">{dashboard.labels.map((label) => {
          const effectiveClass = settings?.nonFocusLabelIds.includes(label.id) ? 'nonfocus' : label.focusClass === 'neutral' ? 'neutral' : 'focus'
          return <button type="button" key={label.id} className={!label.active ? 'is-archived' : ''} onClick={() => openLabel(label)} data-testid="time-label-card"><i style={{ background: label.color }} /><span><strong>{label.title}</strong><small>{label.description || 'No description'}</small></span><b className={`is-${effectiveClass}`}>{effectiveClass === 'nonfocus' ? 'Non-Focus' : effectiveClass === 'neutral' ? 'Neutral' : 'Focus'}</b><MoreHorizontal size={14} /></button>
        })}</div>
      </section>

      <section className="tt-card tt-rule-manager">
        <header className="tt-section-header"><div><span>Categorization rules</span><strong>Apps and sites → labels.</strong><small>Higher priority wins. Exact, contains, and regex matching are evaluated locally.</small></div><Button onClick={() => openNewRule()}><Plus size={13} /> New rule</Button></header>
        <div className="tt-table" role="table" aria-label="Activity categorization rules">
          <div className="tt-table-row tt-rule-row tt-table-head" role="row"><span>Rule</span><span>Target</span><span>Match</span><span>Label</span><span>Category</span><span>Priority</span><span>Actions</span></div>
          {dashboard.rules.map((rule) => {
            const assigned = labels.find((label) => label.id === rule.labelId)
            const effectiveClass = rule.labelId && settings?.nonFocusLabelIds.includes(rule.labelId) ? 'nonfocus' : assigned?.focusClass === 'neutral' ? 'neutral' : 'focus'
            return <div className={`tt-table-row tt-rule-row${rule.active ? '' : ' is-muted'}`} role="row" key={rule.id} data-testid="activity-rule-row"><div><strong>{rule.title}</strong><small>{rule.pattern}{rule.titlePattern ? ` + title “${rule.titlePattern}”` : ''}</small></div><span>{rule.target === 'app' ? <Laptop2 size={12} /> : rule.target === 'site' ? <Globe2 size={12} /> : <Activity size={12} />}{rule.target}</span><code>{rule.match}</code><span className="tt-label-pill"><i style={{ background: labelColor(labels, rule.labelId) }} />{labelTitle(labels, rule.labelId)}</span><span className={`tt-class-badge is-${effectiveClass}`}>{effectiveClass === 'nonfocus' ? 'non-focus' : effectiveClass}</span><strong>{rule.priority}</strong><div className="tt-row-actions"><button type="button" aria-label={`Edit ${rule.title}`} onClick={() => openRule(rule)}><Edit3 size={12} /></button><button type="button" className="is-danger" aria-label={`Delete ${rule.title}`} onClick={() => { if (window.confirm(`Delete rule “${rule.title}”?`)) void mutate(`delete-rule:${rule.id}`, () => window.transcendence.timeTracking.archiveRule(rule.id)) }}><Trash2 size={12} /></button></div></div>
          })}
          {dashboard.rules.length === 0 && <div className="tt-table-empty">No rules yet. Unclassified activity stays visible until you decide what it means.</div>}
        </div>
      </section>

      <section className="tt-card tt-unclassified">
        <header className="tt-section-header"><div><span>Needs a rule</span><strong>Recent unclassified activity</strong><small>Create a reusable app or site rule. Past observations remain in the breakdown.</small></div></header>
        <div>{dashboard.recentUnclassified.map((sample) => <article key={sample.id}><div className="tt-activity-icon">{sample.siteHost ? <Globe2 size={14} /> : <Laptop2 size={14} />}</div><div><strong>{sample.siteHost || sample.app || 'Unknown activity'}</strong><span>{sample.windowTitle || sample.url || sample.app}</span><small>{sample.url ? `${sample.url} · ` : ''}Last seen {timeLabel(sample.lastSeenAt)}</small></div><Button variant="secondary" onClick={() => openNewRule(sample)}><Tag size={12} /> Use this next time</Button></article>)}{dashboard.recentUnclassified.length === 0 && <div className="tt-table-empty"><ShieldCheck size={16} /> Nothing waiting for classification.</div>}</div>
      </section>
      </div>
    </section>}

    {selectedEntry && <div className="tt-entry-detail-backdrop" role="presentation" onMouseDown={() => setSelectedEntryId(undefined)}>
      <aside className="tt-entry-detail" role="dialog" aria-modal="true" aria-label={`Activity for ${selectedEntry.title}`} data-testid="time-entry-detail" onMouseDown={(event) => event.stopPropagation()}>
        <header>
          <div><span>Time entry</span><strong>{selectedEntry.title}</strong><small>{timeLabel(selectedEntry.startedAt)}–{timeLabel(selectedEntry.endedAt)} · {duration(selectedEntry.elapsedSeconds)}</small></div>
          <div><button type="button" className="is-danger" aria-label={`Delete ${selectedEntry.title}`} disabled={['running', 'paused'].includes(selectedEntry.status.toLowerCase())} onClick={() => deleteEntry(selectedEntry)}><Trash2 size={13} /></button><button type="button" aria-label="Close activity details" onClick={() => setSelectedEntryId(undefined)}><X size={15} /></button></div>
        </header>
        <section className="tt-entry-detail-meta">
          {isNonWorkEntry(selectedEntry)
            ? <div><span>Area</span><strong><i style={{ background: selectedEntry.areaColor }} />{selectedEntry.areaTitle}</strong></div>
            : <div><span>Label</span><strong><i style={{ background: labelColor(labels, selectedEntry.labelId) }} />{labelTitle(labels, selectedEntry.labelId)}</strong></div>}
          <div><span>Source</span><strong>{labelSource(selectedEntry)}</strong></div>
          <div><span>Mode</span><strong>{selectedEntry.mode}</strong></div>
        </section>
        {entryCorrection && <section className="tt-entry-correction">
          {!isNonWorkEntry(selectedEntry) && <label><span>Label</span><select aria-label="Time entry label" disabled={['running', 'paused'].includes(selectedEntry.status.toLowerCase())} value={entryCorrection.labelId} onChange={(event) => setEntryCorrection({ ...entryCorrection, labelId: event.target.value })}><option value="">Unclassified</option>{labels.map((label) => <option value={label.id} key={label.id}>{label.title}</option>)}</select></label>}
          <label><span>Starts</span><input aria-label="Time entry starts" type="datetime-local" disabled={['running', 'paused'].includes(selectedEntry.status.toLowerCase())} value={entryCorrection.startedAt} onChange={(event) => setEntryCorrection({ ...entryCorrection, startedAt: event.target.value })} /></label>
          <label><span>Ends</span><input aria-label="Time entry ends" type="datetime-local" disabled={['running', 'paused'].includes(selectedEntry.status.toLowerCase())} value={entryCorrection.endedAt} onChange={(event) => setEntryCorrection({ ...entryCorrection, endedAt: event.target.value })} /></label>
          <Button disabled={Boolean(busy) || ['running', 'paused'].includes(selectedEntry.status.toLowerCase()) || !entryCorrection.startedAt || !entryCorrection.endedAt} onClick={saveEntryCorrection}>{busy === `correct-entry:${selectedEntry.id}` ? 'Saving…' : 'Save label & time'}</Button>
          <small>{['running', 'paused'].includes(selectedEntry.status.toLowerCase()) ? 'Stop the active session before correcting it.' : 'You can also drag or resize this entry directly in the Time Entries lane.'}</small>
        </section>}
        <section className="tt-entry-quality">
          <div style={{ '--tt-entry-focus-percent': `${entryQuality.focusPercent ?? 0}%` } as CSSProperties}><strong>{entryQuality.focusPercent == null ? '—' : `${entryQuality.focusPercent}%`}</strong><span>Focus score</span></div>
          <dl><div><dt>Focused activity</dt><dd>{duration(entryQuality.focusSeconds)}</dd></div><div><dt>Non-focus activity</dt><dd>{duration(entryQuality.nonFocusSeconds)}</dd></div><div><dt>Neutral / unclassified</dt><dd>{duration(entryQuality.neutralSeconds + entryQuality.unclassifiedSeconds)}</dd></div></dl>
          <small>The blue Focus Sessions lane follows real timer start, pause, resume, and stop segments. This score separately checks the apps and sites used inside those segments.</small>
        </section>
        {selectedEntry.description && <p className="tt-entry-detail-note">{selectedEntry.description}</p>}
        <nav className="tt-entry-activity-tabs" aria-label="Activity grouping">
          <button type="button" className={entryActivityView === 'titles' ? 'is-active' : ''} onClick={() => setEntryActivityView('titles')}>Titles</button>
          <button type="button" className={entryActivityView === 'apps' ? 'is-active' : ''} onClick={() => setEntryActivityView('apps')}>Apps & sites</button>
          <span>{duration(entryActivitySeconds)} observed</span>
        </nav>
        <div className="tt-entry-activity-list">
          {entryActivityLoading && <div className="tt-entry-activity-empty"><RefreshCw className="is-spinning" size={15} /> Loading captured activity…</div>}
          {!entryActivityLoading && entryActivityGroups.map((group) => <article key={group.key}>
            <div><strong>{group.title}</strong><small>{group.subtitle}</small></div>
            <span>{duration(group.seconds)}</span>
            <div><i style={{ width: `${entryActivitySeconds ? Math.max(2, group.seconds / entryActivitySeconds * 100) : 0}%` }} /></div>
          </article>)}
          {!entryActivityLoading && entryActivityGroups.length === 0 && <div className="tt-entry-activity-empty"><Activity size={17} /><strong>No captured app activity</strong><span>Manual entries and sessions created before activity tracking was enabled may only have the time log.</span></div>}
        </div>
        <footer><small>{entryActivity.length} foreground segment{entryActivity.length === 1 ? '' : 's'} stored locally</small>{selectedEntry.manual && <Button variant="secondary" onClick={() => { setSelectedEntryId(undefined); openEntry(selectedEntry) }}><Edit3 size={12} /> Edit manual entry</Button>}</footer>
      </aside>
    </div>}

    <Modal open={universalGodModeOpen} onOpenChange={setUniversalGodModeOpen} title="Switch on universal God Mode" description={`Bind the commitment to one Input Goal or today KPI. Level ${settings?.godModeExitDifficulty ?? 1} surrender rules will be locked in.`}>
      <div className="tt-universal-god-form" data-testid="universal-god-mode-form">
        <label><FieldLabel>Unlock condition</FieldLabel><select aria-label="Universal God Mode target" value={universalGodModeTarget} onChange={(event) => setUniversalGodModeTarget(event.target.value)}><option value="">Choose the goal that earns your freedom…</option><optgroup label="Input Goals">{hud?.goals.filter((goal) => goal.inputCompletion != null && goal.inputCompletion < 100).map((goal) => <option key={goal.id} value={`input_goal:${goal.id}`}>{goal.title} · {Math.round(goal.inputCompletion ?? 0)}%</option>)}</optgroup><optgroup label="Today KPIs">{hud?.availableKpis.filter((kpi) => kpi.cadence === 'daily' && kpi.completion < 100).map((kpi) => <option key={kpi.metricId} value={`daily_kpi:${kpi.metricId}`}>{kpi.name} · {Math.round(kpi.completion)}%</option>)}</optgroup></select></label>
        <div className="tt-god-warning"><ShieldAlert size={15} /><span><strong>Commitment switch</strong><small>Your Non-Focus list is snapshotted. Reaching the selected target switches God Mode off automatically. Giving up requires the explicit red escape.</small></span></div>
        {settings?.godModeExitDifficulty === 3 && <div className="god-mode-password-setup"><span>ONE-TIME EXIT PASSWORD · WRITE THIS DOWN</span><code onCopy={(event) => event.preventDefault()} onContextMenu={(event) => event.preventDefault()}>{universalGodModeActivationPassword}</code><small>This is shown only before activation. Write it physically and hide it; copy is disabled.</small><label><input type="checkbox" checked={universalGodModePasswordWrittenDown} onChange={(event) => setUniversalGodModePasswordWrittenDown(event.target.checked)} /><b>I wrote the 20 characters down exactly.</b></label></div>}
        <div className="tt-form-actions"><span /><Button variant="secondary" onClick={() => setUniversalGodModeOpen(false)}>Cancel</Button><Button disabled={Boolean(busy) || !universalGodModeTarget || !settings?.watcherEnabled || (settings?.nonFocusLabelIds.length ?? 0) === 0 || (settings?.godModeExitDifficulty === 3 && (!universalGodModePasswordWrittenDown || universalGodModeActivationPassword.length !== 20))} onClick={startUniversalGodMode}>{busy === 'universal-god-mode-start' ? 'Switching on…' : 'Switch on God Mode'}</Button></div>
      </div>
    </Modal>

    <Modal open={universalGodModeGiveUpOpen} onOpenChange={setUniversalGodModeGiveUpOpen} title={`GIVE UP? · LEVEL ${universalGodMode?.exitDifficulty ?? 1}`} description={`God Mode is waiting for “${universalGodMode?.targetTitle || 'your assigned target'}”. Reaching it switches the block off automatically.`}>
      <div className="tt-give-up-form"><ErrorNotice error={error} />{(universalGodMode?.exitDifficulty ?? 1) === 1 ? <><p>Manually type <strong>GIVE UP</strong> to abandon the commitment and unblock your Non-Focus apps.</p><input autoFocus aria-label="Type GIVE UP to end God Mode" value={universalGodModeGiveUpText} onPaste={(event) => event.preventDefault()} onDrop={(event) => event.preventDefault()} onChange={(event) => setUniversalGodModeGiveUpText(event.target.value)} placeholder="GIVE UP" /></> : <><p>Manually write ten complete sentences about <strong>{universalGodMode?.targetTitle || 'your assigned goal'}</strong> and why you should achieve it. Paste and drop are disabled.</p><textarea autoFocus aria-label="God Mode ten sentence reflection" rows={9} value={universalGodModeReflection} onPaste={(event) => event.preventDefault()} onDrop={(event) => event.preventDefault()} onChange={(event) => setUniversalGodModeReflection(event.target.value)} placeholder="Write the full reflection here…" /><small className={godModeReflectionSentenceCount(universalGodModeReflection) >= 10 ? 'is-ready' : ''}>{godModeReflectionSentenceCount(universalGodModeReflection)} / 10 complete sentences</small>{(universalGodMode?.exitDifficulty ?? 1) === 3 && <label><FieldLabel>Manually type the password you wrote down</FieldLabel><input aria-label="God Mode Level 3 password" value={universalGodModeExitPassword} maxLength={20} onPaste={(event) => event.preventDefault()} onDrop={(event) => event.preventDefault()} onChange={(event) => setUniversalGodModeExitPassword(event.target.value)} placeholder="20-character password" /><small>{universalGodModeExitPassword.length} / 20 characters</small></label>}</>}<div className="tt-form-actions"><span /><Button variant="secondary" onClick={() => setUniversalGodModeGiveUpOpen(false)}>Keep going</Button><button type="button" className="tt-give-up-button" disabled={!godModeExitReady(universalGodMode?.exitDifficulty ?? 1, universalGodModeGiveUpText, universalGodModeReflection, universalGodModeExitPassword) || Boolean(busy)} onClick={endUniversalGodMode}>GIVE UP</button></div></div>
    </Modal>

    <Modal open={Boolean(pendingFocusStart)} onOpenChange={(open) => !open && setPendingFocusStart(undefined)} title={`Start ${pendingFocusStart?.title || 'focus'}`} description="This starts a manual count-up focus entry. Choose the label first, then decide whether this session needs God Mode.">
      {pendingFocusStart && <div className="tt-focus-start-confirm" data-testid="manual-focus-start-confirmation">
        <label className="tt-focus-start-label"><Tag size={15} /><span><strong>Session label</strong><small>Choose a manual override, or leave blank to inherit a planned session label.</small><select aria-label="Manual focus label" value={pendingFocusStart.options.labelId || ''} onChange={(event) => setPendingFocusStart({ ...pendingFocusStart, options: { ...pendingFocusStart.options, labelId: event.target.value || undefined } })}><option value="">No manual override</option>{labels.map((label) => <option value={label.id} key={label.id}>{label.title}</option>)}</select></span></label>
        <label><input aria-label="God Mode" data-testid="god-mode-toggle" type="checkbox" disabled={universalGodModeActive || !settings?.watcherEnabled || (settings?.nonFocusLabelIds.length ?? 0) === 0} checked={pendingFocusStart.godMode} onChange={(event) => setPendingFocusStart({ ...pendingFocusStart, godMode: event.target.checked })} /><span><strong>GOD MODE</strong><small>{universalGodModeActive ? 'Universal God Mode is already enforcing your Non-Focus list.' : !settings?.watcherEnabled || (settings?.nonFocusLabelIds.length ?? 0) === 0 ? 'Enable activity tracking and choose at least one Non-Focus Category first.' : 'Immediately block every category under Non-Focus. No pause, snooze, or temporary allow; only Stop or Complete ends the session.'}</small></span></label>
        {pendingFocusStart.godMode && <div className="tt-god-warning"><ShieldAlert size={15} /><span><strong>Hard commitment</strong><small>You will get one final system confirmation before this starts.</small></span></div>}
        <div className="tt-form-actions"><span /><Button variant="secondary" onClick={() => setPendingFocusStart(undefined)}>Cancel</Button><Button onClick={confirmFocusStart}>{pendingFocusStart.godMode ? 'Confirm God Mode start' : 'Start focus'}</Button></div>
      </div>}
    </Modal>

    <Modal open={Boolean(planDraft)} onOpenChange={(open) => !open && setPlanDraft(undefined)} title={planDraft?.id ? 'Edit planned session' : 'Plan a focus session'} description="Planning reserves the intent. Time is only counted when you actually run focus.">
      {planDraft && <div className="tt-form" data-testid="plan-session-form">
        <label className="is-wide"><FieldLabel>Session name</FieldLabel><input autoFocus value={planDraft.title} onChange={(event) => setPlanDraft({ ...planDraft, title: event.target.value })} /></label>
        <label><FieldLabel>Starts</FieldLabel><input type="datetime-local" value={planDraft.scheduledStart} onChange={(event) => setPlanDraft({ ...planDraft, scheduledStart: event.target.value })} /></label>
        <label><FieldLabel>Ends</FieldLabel><input type="datetime-local" value={planDraft.scheduledEnd} onChange={(event) => setPlanDraft({ ...planDraft, scheduledEnd: event.target.value })} /></label>
        <label><FieldLabel>Label</FieldLabel><select value={planDraft.labelId} onChange={(event) => setPlanDraft({ ...planDraft, labelId: event.target.value })}><option value="">Unclassified</option>{labels.map((label) => <option value={label.id} key={label.id}>{label.title}</option>)}</select></label>
        <label><FieldLabel>Status</FieldLabel><select value={planDraft.status} onChange={(event) => setPlanDraft({ ...planDraft, status: event.target.value as TimePlan['status'] })}><option>Planned</option><option>Completed</option><option>Cancelled</option></select></label>
        <label className="is-wide"><FieldLabel>Note</FieldLabel><textarea rows={3} value={planDraft.description} onChange={(event) => setPlanDraft({ ...planDraft, description: event.target.value })} /></label>
        <div className="tt-form-actions is-wide">{planDraft.id && <Button variant="danger" disabled={Boolean(busy)} onClick={() => { if (window.confirm(`Delete planned session “${planDraft.title}”?`)) void mutate('delete-plan', async () => { await window.transcendence.timeTracking.archivePlan(planDraft.id!); setPlanDraft(undefined) }) }}><Trash2 size={13} /> Delete</Button>}<span /><Button variant="secondary" onClick={() => setPlanDraft(undefined)}>Cancel</Button><Button disabled={Boolean(busy) || !planDraft.title.trim() || !planDraft.scheduledStart || !planDraft.scheduledEnd} onClick={savePlan}>{busy === 'plan' ? 'Saving…' : 'Save session'}</Button></div>
      </div>}
    </Modal>

    <Modal open={Boolean(entryDraft)} onOpenChange={(open) => !open && setEntryDraft(undefined)} title={entryDraft?.id ? 'Edit time entry' : 'Add manual time'} description="A manual save is explicit evidence and its label overrides automatic rules.">
      {entryDraft && <div className="tt-form" data-testid="manual-entry-form">
        <label className="is-wide"><FieldLabel>Entry title</FieldLabel><input autoFocus value={entryDraft.title} onChange={(event) => setEntryDraft({ ...entryDraft, title: event.target.value })} /></label>
        <label><FieldLabel>Starts</FieldLabel><input type="datetime-local" value={entryDraft.startedAt} onChange={(event) => setEntryDraft({ ...entryDraft, startedAt: event.target.value })} /></label>
        <label><FieldLabel>Ends</FieldLabel><input type="datetime-local" value={entryDraft.endedAt} onChange={(event) => setEntryDraft({ ...entryDraft, endedAt: event.target.value })} /></label>
        <label><FieldLabel>Label</FieldLabel><select value={entryDraft.labelId} onChange={(event) => setEntryDraft({ ...entryDraft, labelId: event.target.value })}><option value="">Unclassified</option>{labels.map((label) => <option value={label.id} key={label.id}>{label.title}</option>)}</select></label>
        <label><FieldLabel>Mode</FieldLabel><select value={entryDraft.mode} onChange={(event) => setEntryDraft({ ...entryDraft, mode: event.target.value as TimeEntry['mode'] })}><option value="focus">Focus</option><option value="production">Production</option></select></label>
        <label className="is-wide"><FieldLabel>Note</FieldLabel><textarea rows={3} value={entryDraft.description} onChange={(event) => setEntryDraft({ ...entryDraft, description: event.target.value })} /></label>
        <div className="tt-form-note is-wide"><ShieldCheck size={13} /> Manual label · locked from automatic relabeling</div>
        <div className="tt-form-actions is-wide"><span /><Button variant="secondary" onClick={() => setEntryDraft(undefined)}>Cancel</Button><Button disabled={Boolean(busy) || !entryDraft.title.trim() || !entryDraft.startedAt || !entryDraft.endedAt} onClick={saveEntry}>{busy === 'entry' ? 'Saving…' : 'Save entry'}</Button></div>
      </div>}
    </Modal>

    <Modal open={Boolean(labelDraft)} onOpenChange={(open) => !open && setLabelDraft(undefined)} title={labelDraft?.id ? 'Edit label' : 'Create label'} description="Labels make time meaningful; classification makes focus percent honest.">
      {labelDraft && <div className="tt-form tt-label-form" data-testid="label-form">
        <label className="is-wide"><FieldLabel>Label name</FieldLabel><input autoFocus value={labelDraft.title} onChange={(event) => setLabelDraft({ ...labelDraft, title: event.target.value })} /></label>
        <label><FieldLabel>Color</FieldLabel><div className="tt-color-field"><input type="color" value={labelDraft.color} onChange={(event) => setLabelDraft({ ...labelDraft, color: event.target.value })} /><input value={labelDraft.color} onChange={(event) => setLabelDraft({ ...labelDraft, color: event.target.value })} /></div></label>
        <fieldset><legend>Base classification</legend>{(['focus', 'neutral'] as TimeFocusClass[]).map((value) => <label key={value} className={`is-${value}`}><input type="radio" name="label-focus-class" checked={labelDraft.focusClass === value} onChange={() => setLabelDraft({ ...labelDraft, focusClass: value })} /><span><strong>{classCopy(value)}</strong><small>{value === 'focus' ? 'Counts as focus unless selected under Non-Focus Categories.' : 'Excluded from Focus Score, for meetings and breaks.'}</small></span></label>)}</fieldset>
        <label className="is-wide"><FieldLabel>Description</FieldLabel><textarea rows={3} value={labelDraft.description} onChange={(event) => setLabelDraft({ ...labelDraft, description: event.target.value })} /></label>
        <div className="tt-form-actions is-wide">{labelDraft.id && <Button variant="danger" disabled={Boolean(busy)} onClick={() => { if (window.confirm(`Archive label “${labelDraft.title}”? Existing time entries keep their history.`)) void mutate('archive-label', async () => { await window.transcendence.timeTracking.archiveLabel(labelDraft.id!); setLabelDraft(undefined) }) }}><Trash2 size={13} /> Archive</Button>}<span /><Button variant="secondary" onClick={() => setLabelDraft(undefined)}>Cancel</Button><Button disabled={Boolean(busy) || !labelDraft.title.trim()} onClick={saveLabel}>{busy === 'label' ? 'Saving…' : 'Save label'}</Button></div>
      </div>}
    </Modal>

    <Modal open={Boolean(ruleDraft)} onOpenChange={(open) => !open && setRuleDraft(undefined)} title={ruleDraft?.id ? 'Edit categorization rule' : 'Create categorization rule'} description="Rules run locally. Higher priorities are evaluated first.">
      {ruleDraft && <div className="tt-form" data-testid="activity-rule-form">
        <label className="is-wide"><FieldLabel>Rule name</FieldLabel><input autoFocus value={ruleDraft.title} onChange={(event) => setRuleDraft({ ...ruleDraft, title: event.target.value })} /></label>
        <fieldset className="tt-rule-source is-wide"><legend>Match source</legend><div>
          <label><input data-testid="rule-source-recent" type="radio" name="rule-source" checked={ruleDraft.source === 'recent'} disabled={(dashboard?.recentActivity.length ?? 0) === 0 && !ruleDraft.evidenceId} onChange={() => { const sample = dashboard?.recentActivity[0]; if (sample) setRuleDraft({ ...ruleDraft, source: 'recent', evidenceId: sample.id, target: sample.siteHost ? 'site' : 'app', pattern: sample.siteHost || sample.app, titleKeyword: '' }) }} /><span><Activity size={13} /><strong>From recent activity</strong><small>Pick an observed app or site.</small></span></label>
          <label><input data-testid="rule-source-website" type="radio" name="rule-source" checked={ruleDraft.source === 'website'} onChange={() => setRuleDraft({ ...ruleDraft, source: 'website', target: 'site', pattern: ruleDraft.source === 'website' ? ruleDraft.pattern : '', titleKeyword: '' })} /><span><Globe2 size={13} /><strong>Custom website</strong><small>Match a local browser domain or full URL.</small></span></label>
          <label><input data-testid="rule-source-app" type="radio" name="rule-source" checked={ruleDraft.source === 'app'} onChange={() => setRuleDraft({ ...ruleDraft, source: 'app', target: 'app', pattern: ruleDraft.source === 'app' ? ruleDraft.pattern : '', titleKeyword: '' })} /><span><Laptop2 size={13} /><strong>App name</strong><small>Match a Windows executable.</small></span></label>
        </div></fieldset>
        {ruleDraft.source === 'recent' && <label className="is-wide"><FieldLabel>Observed activity</FieldLabel><select aria-label="Recent observed activity" value={ruleDraft.evidenceId} onChange={(event) => { const sample = dashboard?.recentActivity.find((item) => item.id === event.target.value); if (sample) setRuleDraft({ ...ruleDraft, evidenceId: sample.id, target: sample.siteHost ? 'site' : 'app', pattern: sample.siteHost || sample.app, titleKeyword: '' }) }}>{dashboard?.recentActivity.map((sample) => <option key={sample.id} value={sample.id}>{sample.siteHost || sample.app} · {sample.windowTitle || sample.url || 'Observed activity'}</option>)}</select></label>}
        {ruleDraft.source === 'recent' && <label className="is-wide"><FieldLabel>Optional title keyword</FieldLabel><input aria-label="Optional title keyword" value={ruleDraft.titleKeyword} placeholder="Use only when the window title contains…" onChange={(event) => setRuleDraft({ ...ruleDraft, titleKeyword: event.target.value })} /><small>If set, this rule matches that local window-title keyword instead of every visit to the app/site.</small></label>}
        <label><FieldLabel>Match</FieldLabel><select value={ruleDraft.match} onChange={(event) => setRuleDraft({ ...ruleDraft, match: event.target.value as ActivityRule['match'] })}><option value="exact">Exact</option><option value="contains">Contains</option><option value="regex">Regular expression</option></select></label>
        {ruleDraft.source !== 'recent' && <label className="is-wide"><FieldLabel>{ruleDraft.source === 'website' ? 'Website domain or URL' : 'Application name'}</FieldLabel><input value={ruleDraft.pattern} placeholder={ruleDraft.source === 'website' ? 'youtube.com or youtube.com/watch' : 'Code.exe'} onChange={(event) => setRuleDraft({ ...ruleDraft, pattern: event.target.value })} /></label>}
        <label><FieldLabel>Assign label / category</FieldLabel><select value={ruleDraft.labelId} onChange={(event) => setRuleDraft({ ...ruleDraft, labelId: event.target.value })}><option value="">No label</option>{labels.map((label) => <option value={label.id} key={label.id}>{label.title}</option>)}</select></label>
        <label><FieldLabel>Priority</FieldLabel><input type="number" min="0" max="10000" value={ruleDraft.priority} onChange={(event) => setRuleDraft({ ...ruleDraft, priority: event.target.value })} /></label>
        <div className="tt-rule-explainer"><Settings2 size={14} /><span><strong>{ruleDraft.target} {ruleDraft.match} “{ruleDraft.pattern || '…'}”{ruleDraft.source === 'recent' && ruleDraft.titleKeyword ? ` AND title contains “${ruleDraft.titleKeyword}”` : ''}</strong><small>→ {labelTitle(labels, ruleDraft.labelId)} · matched locally</small></span></div>
        <div className="tt-form-actions is-wide"><span /><Button variant="secondary" onClick={() => setRuleDraft(undefined)}>Cancel</Button><Button disabled={Boolean(busy) || !ruleDraft.title.trim() || !ruleDraft.pattern.trim()} onClick={saveRule}>{busy === 'rule' ? 'Saving…' : 'Use this next time'}</Button></div>
      </div>}
    </Modal>
  </div>
}
