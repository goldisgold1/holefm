import { createHash, randomUUID } from 'node:crypto'
import type { EntityRecord, GoogleCalendarHudState, GoogleCalendarTaskPriority, PlanningSnapshot, PlanningWeekTasks, RewardEvent } from '../shared/contracts.js'
import { addDateKeyDays, dateValueKey, EXECUTION_WEEK_ANCHOR_SETTING, executionWeekBounds, localDateKey } from '../shared/dates.js'
import { CALENDAR_TASK_IMPORT_FROM_SETTING, DEFAULT_PLANNING_YEAR_START_DATE, moveTaskToDate, planningYearStartDate, PLANNING_YEAR_START_DATE_SETTING, validPlanningDate } from '../shared/planning-period.js'
import type { AppDatabase } from './database.js'
import type { GoogleHudCalendarEvent } from './google-calendar.js'
import { companyAssignees } from '../shared/company.js'
import { matchesCalendarEventLink, timedCompanyEventReplacements } from '../shared/company-calendar-replacements.js'
import { selectCurrentWeekTasks, taskDoneForMember } from '../shared/current-week-tasks.js'
import { planningDay } from '../shared/planning-rows.js'
import { mergePlanningOrder, orderedPlanningRecords, planningOrder } from '../shared/planning-order.js'

type CalendarFields = {
  title: string
  start: string
  end: string
  allDay: boolean
  priority: GoogleCalendarTaskPriority
  done: boolean
}

export type PlannerCalendar = {
  state: () => Promise<GoogleCalendarHudState>
  listPlannerEvents: (start: string, end: string) => Promise<GoogleHudCalendarEvent[]>
  getPlannerEvent: (calendarId: string, eventId: string) => Promise<GoogleHudCalendarEvent | undefined>
  savePlannerEvent: (input: { calendarId?: string; eventId?: string; etag?: string; changes: CalendarFields }) => Promise<GoogleHudCalendarEvent>
  deletePlannerEvent: (calendarId: string, eventId: string, etag?: string) => Promise<void>
}

const priorityByColor: Record<string, GoogleCalendarTaskPriority> = { '11': 'mit', '4': 'mit', '6': 'secondary', '5': 'delegate' }
const calendarFieldNames: Array<keyof CalendarFields> = ['title', 'start', 'end', 'allDay', 'priority', 'done']

function fieldValue(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function dateFromTask(task: EntityRecord): string | undefined {
  return planningDay(task.scheduledStart)
}

function calendarFields(task: EntityRecord): CalendarFields {
  const start = fieldValue(task.scheduledStart)
  const allDay = !start.includes('T')
  return {
    title: fieldValue(task.title).trim().replace(/\s+\(done\)\s*$/i, ''),
    start,
    end: fieldValue(task.scheduledEnd) || (!start ? '' : allDay ? addDateKeyDays(start.slice(0, 10), 1) : new Date(new Date(start).getTime() + 30 * 60_000).toISOString()),
    allDay,
    priority: ['mit', 'secondary', 'delegate'].includes(fieldValue(task.priority)) ? task.priority as GoogleCalendarTaskPriority : 'secondary',
    done: task.status === 'Done'
  }
}

function eventFields(event: GoogleHudCalendarEvent): CalendarFields {
  return {
    title: event.title.replace(/\s+\(done\)\s*$/i, '').trim(),
    start: event.start,
    end: event.end,
    allDay: event.allDay === true,
    priority: priorityByColor[event.colorId ?? ''] ?? 'secondary',
    done: /\s+\(done\)\s*$/i.test(event.title)
  }
}

function baseFields(value: unknown): CalendarFields | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined
  const record = value as Record<string, unknown>
  if (!record.title || !record.start) return undefined
  return {
    title: fieldValue(record.title), start: fieldValue(record.start), end: fieldValue(record.end),
    allDay: record.allDay === true,
    priority: priorityByColor[fieldValue(record.priority)] ?? (['mit', 'secondary', 'delegate'].includes(fieldValue(record.priority)) ? record.priority as GoogleCalendarTaskPriority : 'secondary'),
    done: record.done === true
  }
}

function changedFields(left: CalendarFields, right: CalendarFields): Set<keyof CalendarFields> {
  return new Set(calendarFieldNames.filter((field) => left[field] !== right[field]))
}


// MCP Marketing work stays local to War Map, including an old linked Calendar
// record. The bridge preserves that link; it never edits/deletes its event.
export function isHoleFmWarMapTask(task: EntityRecord | undefined): boolean {
  return task?.holefmPlanCalendarPolicy === "war_map_only" && String(task.holefmRef ?? "").startsWith("plan:")
    && task.companyScope !== "company" && !task.parentCompanyId;
}

export class PlanningService {
  private companyCalendarSyncInFlight?: Promise<void>
  private companyCalendarSyncRequested = false
  private readonly taskCalendarWrites = new Map<string, Promise<void>>()
  private readonly workBlockCalendarWrites = new Map<string, Promise<void>>()

  private queueCalendarWrite(writes: Map<string, Promise<void>>, id: string, operation: () => Promise<void>): Promise<void> {
    const run = (writes.get(id) ?? Promise.resolve()).catch(() => undefined).then(operation)
    writes.set(id, run)
    const clear = () => { if (writes.get(id) === run) writes.delete(id) }
    void run.then(clear, clear)
    return run
  }

  private taskCalendarError(id: string, error: unknown): void {
    const current = this.database.getWorkspaceRecord('db_tasks', id)
    if (current) this.database.saveWorkspaceRecord('db_tasks', { ...current,
      calendarSyncError: error instanceof Error ? error.message : 'Calendar sync failed.' })
  }

  private workBlockCalendarError(id: string, error: unknown): void {
    const current = this.database.getCompanyWorkBlock(id)
    if (current) this.database.saveCompanyWorkBlock({ ...current, calendarSyncStatus: 'pending',
      calendarSyncError: error instanceof Error ? error.message : 'Calendar sync failed.' })
  }

  constructor(private readonly database: AppDatabase, private readonly calendar?: PlannerCalendar, private readonly changed?: () => void) {
    if (!validPlanningDate(this.database.getSetting(CALENDAR_TASK_IMPORT_FROM_SETTING) ?? '')) {
      const firstDay = executionWeekBounds(localDateKey(), this.database.getSetting(EXECUTION_WEEK_ANCHOR_SETTING)).startDate
      this.database.setSetting(CALENDAR_TASK_IMPORT_FROM_SETTING, firstDay)
    }
  }

  private importFrom(): string {
    return this.database.getSetting(CALENDAR_TASK_IMPORT_FROM_SETTING) ?? localDateKey()
  }

  private visibleTask(task: EntityRecord): boolean {
    // Legacy imports predate calendarImportSource; their deterministic IDs identify them.
    if (task.calendarImportSource !== 'google' && !String(task.id).startsWith('calendar_')) return true
    const day = dateFromTask(task)
    return !day || day >= this.importFrom()
  }

  private records(databaseId: string): EntityRecord[] {
    return this.database.listWorkspaceRecords(databaseId)
  }

  private removeMissingCalendarEvent(task: EntityRecord): void {
    // An imported Calendar event owns its planner task. Keep a recoverable trash
    // snapshot, but stop showing the deleted event as an overdue task.
    if (task.calendarImportSource === 'google' || String(task.id).startsWith('calendar_')) {
      this.database.archiveWorkspaceRecord('db_tasks', task.id)
      return
    }
    // Tasks created in the planner own their content. Removing the Calendar
    // event simply returns them to the unscheduled backlog.
    this.database.saveWorkspaceRecord('db_tasks', {
      ...task, scheduledStart: undefined, scheduledEnd: undefined,
      plannedWeekStart: undefined, calendarId: undefined, calendarEventId: undefined,
      calendarEventKey: undefined, calendarEtag: undefined, calendarBase: undefined,
      calendarSyncStatus: 'local_only', calendarSyncError: undefined,
      status: task.status === 'Scheduled' ? 'Backlog' : task.status
    })
  }

  private reward(task: EntityRecord, done: boolean): void {
    let calendarId = fieldValue(task.rewardCalendarId) || fieldValue(task.calendarId) || 'local'
    let eventId = fieldValue(task.rewardEventId) || fieldValue(task.calendarEventKey) || task.id
    // Older HUDs awarded the Calendar session while leaving its Company task
    // open. Reuse that local reward identity during repair and subsequent
    // unchecks; never grant both a session reward and a task reward.
    const aliasKey = `planning_task_reward_alias_v1:${task.id}`
    const storedAlias = this.database.getSetting(aliasKey)
    if (storedAlias) {
      try {
        const alias = JSON.parse(storedAlias) as { calendarId?: string; eventId?: string }
        if (alias.calendarId && alias.eventId) { calendarId = alias.calendarId; eventId = alias.eventId }
      } catch { /* Ignore a malformed local alias. */ }
    } else if (task.companyScope === 'company') {
      const rewards = this.database.list('rewardEvents') as unknown as RewardEvent[]
      if (!rewards.some((event) => event.source?.startsWith('calendar_task_')
        && event.metadata?.calendarId === calendarId && event.metadata?.eventId === eventId)) {
        const blocks = this.database.listCompanyWorkBlocks().filter((block) => block.taskId === task.id
          && block.assigneeDeviceId === this.database.companyDeviceId())
        const prior = rewards.find((event) => event.source?.startsWith('calendar_task_') && blocks.some((block) =>
          matchesCalendarEventLink({ id: String(event.metadata?.eventId ?? ''), calendarId: String(event.metadata?.calendarId ?? ''),
            title: '', start: '' }, block.calendarId, block.calendarEventId)))
        if (prior?.metadata?.calendarId && prior.metadata.eventId) {
          calendarId = String(prior.metadata.calendarId)
          eventId = String(prior.metadata.eventId)
          this.database.setSetting(aliasKey, JSON.stringify({ calendarId, eventId }))
        }
      }
    }
    this.database.setCalendarTaskCompletionReward({
      calendarId, eventId,
      done,
      date: localDateKey(),
      priority: calendarFields(task).priority,
      areaId: this.database.resolveAreaId('db_tasks', task.id)
    })
  }

  private snapshot(date = localDateKey(), status: PlanningSnapshot['calendarStatus'] = 'local_only', message?: string, view: 'week' | 'month' = 'week'): PlanningSnapshot {
    const week = executionWeekBounds(date, this.database.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    const planningYearStartDateValue = this.database.getSetting(PLANNING_YEAR_START_DATE_SETTING) ?? DEFAULT_PLANNING_YEAR_START_DATE
    const startMonth = planningYearStartDate(planningYearStartDateValue).month
    const monthStart = `${date.slice(0, 7)}-01`
    const nextMonth = new Date(Date.UTC(Number(monthStart.slice(0, 4)), Number(monthStart.slice(5, 7)), 1)).toISOString().slice(0, 10)
    const historyStart = view === 'month' ? monthStart : week.startDate
    const historyEnd = view === 'month' ? addDateKeyDays(nextMonth, -1) : week.endDate
    const archivedCalendarKeys = new Set(this.database.list('trashEntries')
      .filter((entry) => entry.entityType === 'workspaceRecord' && entry.databaseId === 'db_tasks')
      .flatMap((entry) => {
        const task = entry.snapshot as Record<string, unknown> | undefined
        return [task?.calendarEventKey, task?.rewardEventId].filter((key): key is string => typeof key === 'string' && Boolean(key))
      }))
    return {
      weekStart: week.startDate,
      weekEnd: week.endDate,
      tasks: this.records('db_tasks').filter((task) => this.visibleTask(task)),
      workBlocks: this.database.listCompanyWorkBlocks(),
      projects: this.records('db_projects'),
      outcomeGoals: this.records('db_goals'),
      inputGoals: this.records('db_input_goals'),
      warMapNotes: this.records('db_war_notes'),
      areas: this.records('db_areas'),
      metrics: this.records('db_metrics'),
      observations: this.database.list('observations'),
      priorityHistory: (this.database.list('priorityDayLogs') as PlanningSnapshot['priorityHistory'])
        .filter((item) => item.date >= historyStart && item.date <= historyEnd)
        .map((item) => ({ ...item, tasks: item.tasks.filter((task) => !archivedCalendarKeys.has(task.eventId)) })),
      planningYearStartMonth: startMonth,
      planningYearStartDate: planningYearStartDateValue,
      calendarStatus: status,
      calendarMessage: message
    }
  }

  async list(date = localDateKey(), syncCalendar = false, view: 'week' | 'month' = 'week'): Promise<PlanningSnapshot> {
    this.migrateCompanyCalendarLinks()
    let message: string | undefined
    const state = await this.calendar?.state().catch(() => undefined)
    if (syncCalendar && state?.status === 'connected') {
      try {
        if (view === 'month') {
          const first = `${date.slice(0, 7)}-01`
          const next = new Date(Date.UTC(Number(first.slice(0, 4)), Number(first.slice(5, 7)), 1)).toISOString().slice(0, 10)
          await this.syncRange(first, addDateKeyDays(next, -1))
        } else await this.syncWeek(date)
      }
      catch (error) { message = error instanceof Error ? error.message : 'Calendar sync failed.' }
    }
    const tasks = this.records('db_tasks')
    const conflicts = tasks.some((task) => task.calendarSyncStatus === 'conflict' || task.calendarSyncStatus === 'needs_attention')
    return this.snapshot(date, conflicts || message ? 'needs_attention' : state?.status === 'connected' ? 'synced' : 'local_only', message ?? state?.message, view)
  }

  weekTasks(date = localDateKey()): PlanningWeekTasks {
    const week = executionWeekBounds(date, this.database.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    const blocks = this.database.listCompanyWorkBlocks().filter((block) => {
      const day = planningDay(block.start)
      return block.calendarSyncStatus !== 'pending_delete' && Boolean(day && day >= week.startDate && day <= week.endDate)
    })
    const tasks = selectCurrentWeekTasks(this.records('db_tasks').filter((task) => this.visibleTask(task)), blocks, week.startDate, week.endDate)
    const taskIds = new Set(tasks.map((task) => task.id))
    const projectIds = new Set(tasks.map((task) => String(task.projectId ?? '')).filter(Boolean))
    return {
      weekStart: week.startDate, weekEnd: week.endDate, tasks,
      workBlocks: blocks.filter((block) => taskIds.has(String(block.taskId))),
      projects: this.records('db_projects').filter((project) => projectIds.has(project.id))
    }
  }

  private migrateCompanyCalendarLinks(): void {
    const me = this.database.companyDeviceId()
    for (const task of this.records('db_tasks')) {
      if (task.companyScope !== 'company' || !task.calendarEventId || !task.scheduledStart
        || task.companyCalendarOwnerDeviceId !== me) continue
      const blockId = `legacy_${task.id}_${me}`
      if (!this.database.getCompanyWorkBlock(blockId)) this.database.saveCompanyWorkBlock({
        id: blockId, taskId: task.id, assigneeDeviceId: me, start: task.scheduledStart, end: task.scheduledEnd,
        calendarId: task.calendarId, calendarEventId: task.calendarEventId, calendarEtag: task.calendarEtag,
        calendarBase: task.calendarBase, calendarSyncStatus: task.calendarSyncStatus, companyScope: 'company'
      })
      this.database.saveWorkspaceRecord('db_tasks', {
        ...task, scheduledStart: undefined, scheduledEnd: undefined, calendarId: undefined,
        calendarEventId: undefined, calendarEventKey: undefined, calendarEtag: undefined,
        calendarBase: undefined, calendarSyncStatus: 'local_only'
      })
    }
  }

  async saveWorkBlock(record: EntityRecord): Promise<EntityRecord> {
    const task = this.database.getWorkspaceRecord('db_tasks', String(record.taskId ?? ''))
    if (!task || task.companyScope !== 'company') throw new Error('Choose a Company task for this work block.')
    const me = this.database.companyDeviceId()
    const requested = record.id ? this.database.getCompanyWorkBlock(record.id) : undefined
    const project = task.projectId ? this.database.getWorkspaceRecord('db_projects', String(task.projectId)) : undefined
    const assignees = companyAssignees(task, project)
    const assigneeDeviceId = requested?.assigneeDeviceId ?? record.assigneeDeviceId
      ?? (assignees.includes(me) ? me : assignees[0])
    if (!assigneeDeviceId || !assignees.includes(String(assigneeDeviceId))) throw new Error('Assign this task to a teammate before scheduling it.')
    const existing = requested ?? this.database.listCompanyWorkBlocks().find((block) => block.taskId === task.id
      && block.assigneeDeviceId === assigneeDeviceId && block.calendarSyncStatus !== 'pending_delete'
      && (block.autoAllDay === true || block.start === record.start && block.end === record.end))
    if (existing && record.assigneeDeviceId && record.assigneeDeviceId !== existing.assigneeDeviceId) throw new Error('A work session cannot be moved to another assignee.')
    if (assigneeDeviceId !== me && record.completed !== existing?.completed && record.completed !== undefined) throw new Error('Only the assignee can complete their work session.')
    const start = fieldValue(record.start)
    const end = fieldValue(record.end)
    if (!start || !end || Number.isNaN(Date.parse(start)) || Number.isNaN(Date.parse(end)) || Date.parse(end) <= Date.parse(start)) throw new Error('Choose a valid work time range.')
    const candidate = this.database.saveCompanyWorkBlock({ ...existing, ...record, id: existing?.id ?? record.id ?? randomUUID(),
      taskId: task.id, assigneeDeviceId, start, end, autoAllDay: false, companyScope: 'company', calendarSyncStatus: 'pending' })
    this.changed?.()
    await this.flushWorkBlock(candidate).catch((error) => {
      this.workBlockCalendarError(candidate.id, error)
    })
    this.changed?.()
    return this.database.getCompanyWorkBlock(candidate.id) ?? candidate
  }

  async archiveWorkBlock(id: string): Promise<void> {
    const block = this.database.getCompanyWorkBlock(id)
    if (!block) return
    if (block.assigneeDeviceId !== this.database.companyDeviceId()) throw new Error('Only the assignee can remove this work block.')
    if (block.calendarId && block.calendarEventId) {
      if (!this.calendar) throw new Error('Calendar is unavailable. Try again when connected.')
      const remote = await this.calendar.getPlannerEvent(String(block.calendarId), String(block.calendarEventId))
      if (remote && priorityByColor[remote.colorId ?? '']) {
        await this.calendar.deletePlannerEvent(String(block.calendarId), String(block.calendarEventId), remote.etag)
      }
    }
    this.database.archiveCompanyWorkBlock(id)
    await this.syncAssignedCompanyCalendar()
    this.changed?.()
  }

  private flushWorkBlock(block: EntityRecord): Promise<void> {
    return this.queueCalendarWrite(this.workBlockCalendarWrites, block.id, async () => {
      const current = this.database.getCompanyWorkBlock(block.id)
      const task = current && this.database.getWorkspaceRecord('db_tasks', String(current.taskId))
      if (current && task) await this.flushWorkBlockOnce(current, task)
    })
  }

  private async flushWorkBlockOnce(block: EntityRecord, task: EntityRecord): Promise<void> {
    if (!this.calendar || block.assigneeDeviceId !== this.database.companyDeviceId()) return
    const event = await this.calendar.savePlannerEvent({
      calendarId: fieldValue(block.calendarId) || undefined,
      eventId: fieldValue(block.calendarEventId) || undefined,
      etag: fieldValue(block.calendarEtag) || undefined,
      changes: { title: fieldValue(task.title), start: fieldValue(block.start), end: fieldValue(block.end),
        allDay: !fieldValue(block.start).includes('T'), priority: calendarFields(task).priority, done: block.completed === true }
    })
    const current = this.database.getCompanyWorkBlock(block.id)
    if (!current) return
    const currentTask = this.database.getWorkspaceRecord('db_tasks', task.id) ?? task
    const editedWhileSaving = current.start !== block.start || current.end !== block.end || current.completed !== block.completed
      || calendarFields(currentTask).title !== calendarFields(task).title || currentTask.priority !== task.priority
    this.database.saveCompanyWorkBlock({ ...current,
      ...(editedWhileSaving ? {} : { start: event.start, end: event.end }),
      calendarId: event.calendarId, calendarEventId: event.remoteId, calendarEtag: event.etag,
      calendarBase: eventFields(event), calendarSyncStatus: editedWhileSaving ? 'pending' : 'synced', calendarSyncError: undefined })
  }

  private async removeAutomaticBlock(block: EntityRecord): Promise<void> {
    if (block.assigneeDeviceId !== this.database.companyDeviceId()) return
    if (block.calendarId && block.calendarEventId) {
      if (!this.calendar || (await this.calendar.state().catch(() => undefined))?.status !== 'connected') {
        this.database.saveCompanyWorkBlock({ ...block, calendarSyncStatus: 'pending_delete' })
        return
      }
      try {
        const remote = await this.calendar.getPlannerEvent(String(block.calendarId), String(block.calendarEventId))
        if (remote && priorityByColor[remote.colorId ?? '']) {
          await this.calendar.deletePlannerEvent(String(block.calendarId), String(block.calendarEventId), remote.etag)
        }
      } catch (error) {
        this.database.saveCompanyWorkBlock({ ...block, calendarSyncStatus: 'pending_delete',
          calendarSyncError: error instanceof Error ? error.message : 'Calendar removal failed.' })
        return
      }
    }
    this.database.archiveCompanyWorkBlock(block.id)
  }

  syncAssignedCompanyCalendar(): Promise<void> {
    if (this.companyCalendarSyncInFlight) {
      this.companyCalendarSyncRequested = true
      return this.companyCalendarSyncInFlight
    }
    const run = (async () => {
      do {
        this.companyCalendarSyncRequested = false
        await this.syncAssignedCompanyCalendarOnce()
      } while (this.companyCalendarSyncRequested)
    })()
    this.companyCalendarSyncInFlight = run
    void run.then(() => { if (this.companyCalendarSyncInFlight === run) this.companyCalendarSyncInFlight = undefined },
      () => { if (this.companyCalendarSyncInFlight === run) this.companyCalendarSyncInFlight = undefined })
    return run
  }

  private async syncAssignedCompanyCalendarOnce(): Promise<void> {
    let changed = false
    const me = this.database.companyDeviceId()
    const tasks = this.records('db_tasks').filter((task) => task.companyScope === 'company')
    const assigned = new Map(tasks.filter((task) => {
      const project = task.projectId ? this.database.getWorkspaceRecord('db_projects', String(task.projectId)) : undefined
      return companyAssignees(task, project).includes(me)
    }).map((task) => [task.id, task]))
    let ownBlocks = this.database.listCompanyWorkBlocks().filter((block) => block.assigneeDeviceId === me)
    const bySlot = new Map<string, EntityRecord>()
    for (const block of ownBlocks.filter((item) => item.calendarSyncStatus !== 'pending_delete')) {
      const key = `${block.taskId}:${block.start}:${block.end}`
      const previous = bySlot.get(key)
      if (!previous) { bySlot.set(key, block); continue }
      // Two copies of the same assignee's exact session are not two pieces of work.
      // Keep the linked event when possible and remove only the redundant copy.
      const score = (item: EntityRecord) => Number(Boolean(item.calendarEventId)) * 2 + Number(item.calendarSyncStatus === 'synced')
      const keep = score(block) > score(previous) ? block : previous
      const duplicate = keep === block ? previous : block
      bySlot.set(key, keep)
      if (duplicate.calendarId && duplicate.calendarEventId
        && duplicate.calendarId === keep.calendarId && duplicate.calendarEventId === keep.calendarEventId) {
        this.database.archiveCompanyWorkBlock(duplicate.id)
      } else await this.removeAutomaticBlock(duplicate)
      changed = true
    }
    if (changed) ownBlocks = this.database.listCompanyWorkBlocks().filter((block) => block.assigneeDeviceId === me
      && block.calendarSyncStatus !== 'pending_delete')
    const blocksByTask = new Map<string, EntityRecord[]>()
    for (const block of ownBlocks) {
      const taskId = String(block.taskId)
      const list = blocksByTask.get(taskId) ?? []
      list.push(block)
      blocksByTask.set(taskId, list)
    }
    for (const task of assigned.values()) {
      const blocks = blocksByTask.get(task.id) ?? []
      const automatic = blocks.find((block) => block.autoAllDay === true)
      const hasManualSession = blocks.some((block) => block.autoAllDay !== true && block.calendarSyncStatus !== 'pending_delete')
      const day = dateValueKey(task.deadline)
      if (day && validPlanningDate(day) && !hasManualSession && !['Archived', 'Cancelled'].includes(String(task.status ?? ''))) {
        if (!automatic) {
          this.database.saveCompanyWorkBlock({ id: `company_day_${task.id}_${me}`, taskId: task.id,
            assigneeDeviceId: me, start: day, end: addDateKeyDays(day, 1), autoAllDay: true,
            completed: taskDoneForMember(task, me), taskCompletionBase: taskDoneForMember(task, me),
            calendarSyncStatus: 'pending' })
          changed = true
        } else if (automatic.calendarSyncStatus !== 'pending_delete' && automatic.start !== day) {
          this.database.saveCompanyWorkBlock({ ...automatic, start: day, end: addDateKeyDays(day, 1),
            calendarSyncStatus: 'pending' })
          changed = true
        }
      } else if (automatic && automatic.calendarSyncStatus !== 'pending_delete') {
        await this.removeAutomaticBlock(automatic)
        changed = true
      }
    }
    for (const block of ownBlocks.filter((item) => item.autoAllDay === true && !assigned.has(String(item.taskId)))) {
      if (block.calendarSyncStatus !== 'pending_delete') { await this.removeAutomaticBlock(block); changed = true }
    }
    if (!this.calendar || (await this.calendar.state().catch(() => undefined))?.status !== 'connected') {
      if (changed) this.changed?.()
      return
    }
    for (let block of this.database.listCompanyWorkBlocks().filter((item) => item.assigneeDeviceId === me
      && ['pending', 'pending_delete', 'synced'].includes(String(item.calendarSyncStatus)))) {
      if (block.calendarSyncStatus === 'pending_delete') { await this.removeAutomaticBlock(block); changed = true }
      else {
        const task = assigned.get(String(block.taskId))
        const completed = task && taskDoneForMember(task, me)
        // The last acknowledged task completion distinguishes a Company edit
        // from an external Calendar edit. Legacy completed sessions are read
        // back before changing them, so upgrading cannot silently reopen them.
        if (task && (typeof block.taskCompletionBase === 'boolean' && block.taskCompletionBase !== completed
          || block.taskCompletionBase === undefined && completed)) {
          block = this.database.saveCompanyWorkBlock({ ...block, completed, taskCompletionBase: completed,
            calendarSyncStatus: 'pending' })
        }
        const base = baseFields(block.calendarBase)
        const detailsChanged = base && task && (base.title !== calendarFields(task).title || base.priority !== calendarFields(task).priority || base.done !== (block.completed === true))
        if (task && (block.calendarSyncStatus === 'pending' || detailsChanged)) {
          await this.flushWorkBlock(block).catch((error) => {
            this.workBlockCalendarError(block.id, error)
          })
          changed = true
        }
      }
    }
    if (changed) this.changed?.()
  }

  async saveProject(record: EntityRecord): Promise<EntityRecord> {
    const parentIds = Array.isArray(record.inputGoalIds) ? record.inputGoalIds.map(String) : record.inputGoalIds ? [String(record.inputGoalIds)] : []
    if (parentIds.length > 1) throw new Error('Choose one parent Input Goal for this Project.')
    const metricIds = Array.isArray(record.metricIds) ? record.metricIds.map(String) : []
    if (parentIds[0] && metricIds.length) {
      const sibling = this.records('db_projects').find((project) => project.id !== record.id
        && Array.isArray(project.inputGoalIds) && project.inputGoalIds.includes(parentIds[0])
        && Array.isArray(project.metricIds) && project.metricIds.some((id) => metricIds.includes(String(id))))
      if (sibling) throw new Error(`This Project shares a KPI with ${String(sibling.title)} under the same Input Goal. Keep the KPI in only one contributing Project.`)
    }
    const saved = this.database.saveWorkspaceRecord('db_projects', {
      ...record, id: record.id || randomUUID(), title: fieldValue(record.title).trim(), status: record.status ?? 'Active',
      inputGoalIds: parentIds, metricIds,
      assigneeDeviceIds: record.companyScope === 'company' && !Array.isArray(record.assigneeDeviceIds)
        ? [this.database.companyDeviceId()] : record.assigneeDeviceIds,
      startDate: record.startDate ?? localDateKey()
    })
    if (saved.companyScope === 'company') await this.syncAssignedCompanyCalendar()
    this.changed?.()
    return saved
  }

  reorderCompanyRecords(databaseId: 'db_tasks' | 'db_projects', groupKey: string, orderedIds: string[]): void {
    if (orderedIds.some((id) => this.database.getWorkspaceRecord(databaseId, id)?.companyScope !== 'company')) throw new Error('Only Company items can be reordered here.')
    this.reorderRecords(databaseId, groupKey, orderedIds)
  }

  reorderRecords(databaseId: 'db_tasks' | 'db_projects', groupKey: string, orderedIds: string[]): void {
    if (databaseId !== 'db_tasks' && databaseId !== 'db_projects') throw new Error('Invalid planning database.')
    if (!/^(backlog|month:unscheduled|week:[0-9-]{10}|day:[0-9-]{10}|project:[\w-]+|projects)$/.test(groupKey)) throw new Error('Invalid planning list.')
    const ids = [...new Set(orderedIds)]
    if (!ids.length || ids.length !== orderedIds.length || ids.length > 500) throw new Error('Invalid planning order.')
    if (ids.some((id) => !this.database.getWorkspaceRecord(databaseId, id))) throw new Error('A planning item is unavailable.')
    const blocks = groupKey.startsWith('day:') ? this.database.listCompanyWorkBlocks() : []
    const records = this.records(databaseId).filter((record) => {
      if (ids.includes(record.id) || planningOrder(record, groupKey)) return true
      if (groupKey === 'projects') return true
      if (groupKey.startsWith('day:')) {
        const day = groupKey.slice(4)
        return planningDay(record.scheduledStart) === day || planningDay(record.deadline) === day
          || blocks.some((block) => block.taskId === record.id && planningDay(block.start) === day)
      }
      if (groupKey.startsWith('project:')) return record.projectId === groupKey.slice(8)
      if (groupKey.startsWith('week:')) return record.plannedWeekStart === groupKey.slice(5)
      return false
    })
    const byId = new Map(records.map((record) => [record.id, record]))
    const merged = mergePlanningOrder(orderedPlanningRecords(records, groupKey).map((record) => record.id), ids)
    this.database.runWorkspaceTransaction(() => {
      for (const [index, id] of merged.entries()) {
        const current = byId.get(id)!
        const order = current.companyOrderByGroup && typeof current.companyOrderByGroup === 'object'
          && !Array.isArray(current.companyOrderByGroup) ? current.companyOrderByGroup as Record<string, number> : {}
        if (order[groupKey] === index + 1) continue
        this.database.saveWorkspaceRecord(databaseId, { ...current,
          companyOrderByGroup: { ...order, [groupKey]: index + 1 } })
      }
    })
    this.changed?.()
  }

  async saveTask(record: EntityRecord): Promise<EntityRecord> {
    if (record.historical === true) throw new Error('Saved Calendar history is read-only.')
    const id = record.id || randomUUID()
    const before = this.database.getWorkspaceRecord('db_tasks', id)
    const candidate: EntityRecord = {
      ...(before ?? {}), ...record, id, title: fieldValue(record.title ?? before?.title).trim(),
      status: record.status ?? before?.status ?? 'Backlog',
      priority: record.priority ?? before?.priority ?? 'secondary',
      projectId: Object.prototype.hasOwnProperty.call(record, 'projectId')
        ? Array.isArray(record.projectId) ? record.projectId[0] : record.projectId || undefined
        : before?.projectId,
      createdAt: before?.createdAt ?? new Date().toISOString(),
      rewardCalendarId: before?.rewardCalendarId ?? before?.calendarId ?? 'local',
      rewardEventId: before?.rewardEventId ?? before?.calendarEventKey ?? id,
      companyCalendarOwnerDeviceId: record.companyScope === 'company' && (record.calendarEventId || before?.calendarEventId)
        ? before?.companyCalendarOwnerDeviceId ?? this.database.companyDeviceId() : before?.companyCalendarOwnerDeviceId
    }
    // Day rows are projections of a task, not fields to persist or sync.
    delete candidate.plannerDisplayDay
    delete candidate.plannerSessions
    delete candidate.workBlockId
    delete candidate.historical
    if (!candidate.title) throw new Error('Enter a task name.')
    if (candidate.companyScope === 'company') {
      const project = candidate.projectId ? this.database.getWorkspaceRecord('db_projects', String(candidate.projectId)) : undefined
      if (!before && !Array.isArray(candidate.assigneeDeviceIds) && candidate.assigneeMode !== 'inherit') {
        candidate.assigneeDeviceIds = [this.database.companyDeviceId()]
      }
      if (candidate.completionMode === 'everyone') {
        const me = this.database.companyDeviceId()
        const assignees = companyAssignees(candidate, project)
        const previousCompleted = before?.completedByDeviceIds ?? candidate.completedByDeviceIds
        const completed = new Set(Array.isArray(previousCompleted) ? previousCompleted.map(String) : [])
        if (record.status === 'Done') completed.add(me)
        else if (record.status === 'Scheduled') completed.delete(me)
        candidate.completedByDeviceIds = [...completed]
        candidate.status = assignees.length && assignees.every((id) => completed.has(id)) ? 'Done' : completed.size ? 'Doing' : 'Scheduled'
      }
    }
    if (candidate.status === 'Done' && before?.status !== 'Done') candidate.completedAt = new Date().toISOString()
    if (candidate.status !== 'Done' && before?.status === 'Done') candidate.completedAt = undefined
    if (candidate.companyScope === 'company' && candidate.status === 'Done' && before?.status !== 'Done') candidate.companyCompletedByDeviceId = this.database.companyDeviceId()
    if (candidate.status !== 'Done' && before?.status === 'Done') candidate.companyCompletedByDeviceId = undefined
    const calendarChanged = !isHoleFmWarMapTask(candidate) && (!before
      ? Boolean(dateFromTask(candidate))
      : JSON.stringify(calendarFields(before)) !== JSON.stringify(calendarFields(candidate)))
    if (calendarChanged && dateFromTask(candidate)) candidate.calendarSyncStatus = 'pending'
    if (calendarChanged && !dateFromTask(candidate) && before?.calendarEventId) candidate.calendarSyncStatus = 'pending_delete'
    const saved = this.database.saveWorkspaceRecord('db_tasks', candidate)
    const me = this.database.companyDeviceId()
    const wasCompletedHere = before ? taskDoneForMember(before, me) : false
    const completedHere = taskDoneForMember(saved, me)
    if (wasCompletedHere !== completedHere) this.reward(saved, completedHere)
    if (saved.companyScope === 'company' && (record.status === 'Done' || record.status === 'Scheduled')) {
      for (const block of this.database.listCompanyWorkBlocks().filter((item) => item.taskId === id
        && item.assigneeDeviceId === me && item.calendarSyncStatus !== 'pending_delete')) {
        if (block.completed !== completedHere || block.taskCompletionBase === undefined) {
          this.database.saveCompanyWorkBlock({ ...block, completed: completedHere, taskCompletionBase: completedHere,
            calendarSyncStatus: 'pending' })
        }
      }
    }
    this.changed?.()
    if (calendarChanged && (dateFromTask(saved) || saved.calendarSyncStatus === 'pending_delete')) {
      await this.flushTask(saved).catch((error) => {
        this.taskCalendarError(saved.id, error)
      })
    }
    if (saved.companyScope === 'company' || before?.companyScope === 'company') await this.syncAssignedCompanyCalendar()
    this.changed?.()
    return this.database.getWorkspaceRecord('db_tasks', id) ?? saved
  }

  // Used by Calendar checkboxes and remote edits. A session's event belongs to
  // its original task; it must not become a second personal task on completion.
  async reconcileCalendarCompletion(calendarId: string, eventId: string, done: boolean): Promise<EntityRecord | undefined> {
    const event = { id: eventId, calendarId, title: '', start: '' }
    const block = this.database.listCompanyWorkBlocks().find((item) => item.assigneeDeviceId === this.database.companyDeviceId()
      && item.calendarSyncStatus !== 'pending_delete' && matchesCalendarEventLink(event, item.calendarId, item.calendarEventId))
    const task = block ? this.database.getWorkspaceRecord('db_tasks', String(block.taskId))
      : this.records('db_tasks').find((item) => matchesCalendarEventLink(event, item.calendarId, item.calendarEventId)
        || item.calendarId === calendarId && item.calendarEventKey === eventId)
    if (!task || isHoleFmWarMapTask(task)) return undefined
    if (block) {
      if (block.completed !== done || block.taskCompletionBase !== done) {
        this.database.saveCompanyWorkBlock({ ...block, completed: done, taskCompletionBase: done,
          calendarBase: { ...(baseFields(block.calendarBase) ?? {}), done } })
      }
    } else {
      this.database.saveWorkspaceRecord('db_tasks', { ...task,
        calendarBase: { ...(baseFields(task.calendarBase) ?? {}), done } })
    }
    if (taskDoneForMember(task, this.database.companyDeviceId()) !== done) {
      return this.saveTask({ id: task.id, status: done ? 'Done' : 'Scheduled' })
    }
    this.changed?.()
    return this.database.getWorkspaceRecord('db_tasks', task.id) ?? task
  }

  async batchUpdateTasks(input: { ids: string[]; projectId?: string | null; date?: string }): Promise<EntityRecord[]> {
    const ids = [...new Set(input.ids)]
    if (!ids.length || ids.length > 200) throw new Error('Select between 1 and 200 tasks.')
    if (input.date && !validPlanningDate(input.date)) throw new Error('Choose a valid date.')
    if (input.projectId && !this.database.getWorkspaceRecord('db_projects', input.projectId)) throw new Error('Project was not found.')
    if (input.projectId === undefined && !input.date) throw new Error('Choose a Project or date.')
    const tasks = ids.map((id) => this.database.getWorkspaceRecord('db_tasks', id))
    if (tasks.some((task) => !task)) throw new Error('One selected task is unavailable. Refresh the planner.')
    if (input.date) for (const task of tasks as EntityRecord[]) {
      if (task.companyScope !== 'company') continue
      const effectiveProjectId = input.projectId === undefined ? task.projectId : input.projectId
      const project = effectiveProjectId ? this.database.getWorkspaceRecord('db_projects', String(effectiveProjectId)) : undefined
      if (!companyAssignees(task, project).length) throw new Error(`Assign ${String(task.title)} to a teammate before scheduling it.`)
    }
    const calendarChangedIds: string[] = []
    const saved = this.database.runWorkspaceTransaction(() => (tasks as EntityRecord[]).map((task) => {
      const changes = input.date
        ? task.companyScope === 'company' || isHoleFmWarMapTask(task) ? { ...task, deadline: input.date } : moveTaskToDate(task, input.date)
        : { ...task }
      if (input.projectId !== undefined) changes.projectId = input.projectId || undefined
      if (input.date && !isHoleFmWarMapTask(task) && JSON.stringify(calendarFields(task)) !== JSON.stringify(calendarFields(changes))) {
        changes.calendarSyncStatus = 'pending'
        changes.calendarSyncError = undefined
        calendarChangedIds.push(task.id)
      }
      return this.database.saveWorkspaceRecord('db_tasks', changes)
    }))
    this.changed?.()
    for (const task of saved.filter((item) => calendarChangedIds.includes(item.id))) {
      await this.flushTask(task).catch((error) => {
        this.taskCalendarError(task.id, error)
      })
    }
    if (saved.some((task) => task.companyScope === 'company')) await this.syncAssignedCompanyCalendar()
    this.changed?.()
    return ids.map((id) => this.database.getWorkspaceRecord('db_tasks', id)!).filter(Boolean)
  }

  private flushTask(task: EntityRecord): Promise<void> {
    return this.queueCalendarWrite(this.taskCalendarWrites, task.id, async () => {
      const current = this.database.getWorkspaceRecord('db_tasks', task.id)
      if (current) await this.flushTaskOnce(current)
    })
  }

  private async flushTaskOnce(task: EntityRecord): Promise<void> {
    if (!this.calendar || isHoleFmWarMapTask(task)) return
    // Only the original Calendar owner's PC may publish edits from the shared Company planner.
    if (task.companyScope === 'company' && task.companyCalendarOwnerDeviceId && task.companyCalendarOwnerDeviceId !== this.database.companyDeviceId()) return
    if (task.calendarSyncStatus === 'pending_delete' && task.calendarId && task.calendarEventId) {
      const remote = await this.calendar.getPlannerEvent(String(task.calendarId), String(task.calendarEventId))
      if (remote && priorityByColor[remote.colorId ?? '']) {
        await this.calendar.deletePlannerEvent(String(task.calendarId), String(task.calendarEventId), remote.etag)
      }
      this.database.saveWorkspaceRecord('db_tasks', {
        ...task, calendarId: undefined, calendarEventId: undefined, calendarEventKey: undefined,
        calendarEtag: undefined, calendarBase: undefined, calendarSyncStatus: 'local_only', calendarSyncError: undefined
      })
      this.changed?.()
      return
    }
    if (!dateFromTask(task)) return
    const desired = calendarFields(task)
    const calendarId = fieldValue(task.calendarId)
    const eventId = fieldValue(task.calendarEventId)
    let merged = desired
    let etag = fieldValue(task.calendarEtag)
    if (calendarId && eventId) {
      const remote = await this.calendar.getPlannerEvent(calendarId, eventId)
      if (!remote) {
        this.removeMissingCalendarEvent(task)
        this.changed?.()
        return
      }
      const remoteValues = eventFields(remote)
      const base = baseFields(task.calendarBase) ?? remoteValues
      const localChanges = changedFields(base, desired)
      const remoteChanges = changedFields(base, remoteValues)
      const conflicts = [...localChanges].filter((field) => remoteChanges.has(field) && desired[field] !== remoteValues[field])
      // owner 2026-10-22: no calendar edit conflicts. What both sides changed: Google Calendar wins (title, time, priority),
      // except "done", where the tick in Self wins. Nothing waits for a person to pick a side.
      const calendarWins = conflicts.filter((field) => field !== 'done')
      merged = { ...remoteValues }
      for (const field of localChanges) (merged as unknown as Record<string, unknown>)[field] = desired[field]
      for (const field of calendarWins) (merged as unknown as Record<string, unknown>)[field] = remoteValues[field]
      etag = remote.etag ?? etag
      if (!changedFields(remoteValues, merged).size) {
        const current = this.database.getWorkspaceRecord('db_tasks', task.id)
        if (!current) return
        if (changedFields(desired, calendarFields(current)).size) {
          this.database.saveWorkspaceRecord('db_tasks', { ...current, calendarEtag: etag,
            calendarBase: remoteValues, calendarSyncStatus: 'pending' })
          return
        }
        const updated = this.database.saveWorkspaceRecord('db_tasks', {
          ...task, title: remoteValues.title, scheduledStart: remote.start, scheduledEnd: remote.end,
          priority: remoteValues.priority, status: remoteValues.done ? 'Done' : task.status === 'Done' ? 'Scheduled' : task.status,
          calendarEtag: etag, calendarBase: remoteValues, calendarSyncStatus: 'synced', calendarSyncError: undefined
        })
        if ((task.status === 'Done') !== remoteValues.done) this.reward(updated, remoteValues.done)
        this.changed?.()
        return
      }
    }
    const event = await this.calendar.savePlannerEvent({ calendarId: calendarId || undefined, eventId: eventId || undefined, etag: etag || undefined, changes: merged })
    const current = this.database.getWorkspaceRecord('db_tasks', task.id)
    if (!current) return
    const editedWhileSaving = changedFields(desired, calendarFields(current)).size > 0
    const updated = this.database.saveWorkspaceRecord('db_tasks', {
      ...current,
      ...(editedWhileSaving ? {} : { title: merged.title, scheduledStart: event.start, scheduledEnd: event.end, priority: merged.priority,
        status: merged.done ? 'Done' : current.status === 'Done' ? 'Scheduled' : current.status }),
      calendarId: event.calendarId, calendarEventId: event.remoteId, calendarEventKey: event.id,
      calendarEtag: event.etag, calendarBase: eventFields(event), calendarSyncStatus: editedWhileSaving ? 'pending' : 'synced',
      calendarSyncError: undefined, calendarConflictRemote: undefined
    })
    if (!editedWhileSaving && (current.status === 'Done') !== merged.done) this.reward(updated, merged.done)
    this.changed?.()
  }

  async syncWeek(date = localDateKey()): Promise<void> {
    const week = executionWeekBounds(date, this.database.getSetting(EXECUTION_WEEK_ANCHOR_SETTING))
    await this.syncRange(week.startDate, week.endDate)
  }

  private async syncRange(startDate: string, endDate: string): Promise<void> {
    await this.syncAssignedCompanyCalendar()
    if (!this.calendar) return
    const state = await this.calendar.state()
    if (state.status !== 'connected') return
    for (const block of this.database.listCompanyWorkBlocks().filter((item) => item.assigneeDeviceId === this.database.companyDeviceId())) {
      const day = planningDay(block.start)
      if (!day || (day < startDate || day > endDate) && block.calendarSyncStatus !== 'pending') continue
      const task = this.database.getWorkspaceRecord('db_tasks', String(block.taskId))
      if (!task) continue
      if (block.calendarSyncStatus === 'pending_delete') {
        await this.removeAutomaticBlock(block)
      } else if (block.calendarSyncStatus === 'pending') {
        await this.flushWorkBlock(block).catch((error) => this.workBlockCalendarError(block.id, error))
      } else if (block.calendarId && block.calendarEventId) {
        const remote = await this.calendar.getPlannerEvent(String(block.calendarId), String(block.calendarEventId))
        if (!remote || !priorityByColor[remote.colorId ?? '']) {
          if (block.autoAllDay === true) this.database.saveCompanyWorkBlock({ ...block,
            autoAllDay: false, calendarId: undefined, calendarEventId: undefined, calendarSyncStatus: 'local_only' })
          else this.database.archiveCompanyWorkBlock(block.id)
        }
        else if (remote.etag !== block.calendarEtag) {
          const remoteValues = eventFields(remote)
          this.database.saveCompanyWorkBlock({ ...block, start: remote.start, end: remote.end, completed: remoteValues.done,
            autoAllDay: block.autoAllDay === true && block.start === remote.start && block.end === remote.end,
            calendarEtag: remote.etag, calendarBase: remoteValues, calendarSyncStatus: 'synced', calendarSyncError: undefined })
          if (remoteValues.title !== String(task.title)) await this.saveTask({ id: task.id, title: remoteValues.title })
        }
        if (remote && priorityByColor[remote.colorId ?? '']
          && (block.taskCompletionBase === undefined || block.taskCompletionBase !== eventFields(remote).done)) {
          await this.reconcileCalendarCompletion(remote.calendarId, remote.id, eventFields(remote).done)
        }
      }
    }
    for (const task of this.records('db_tasks').filter((candidate) => !isHoleFmWarMapTask(candidate) && (candidate.calendarSyncStatus === 'pending_delete' || candidate.calendarSyncStatus === 'pending' && dateFromTask(candidate))).slice(0, 40)) {
      await this.flushTask(task).catch((error) => {
        this.taskCalendarError(task.id, error)
      })
    }
    const rangeStart = startDate < this.importFrom() ? this.importFrom() : startDate
    let remoteEvents = rangeStart > endDate ? [] : await this.calendar.listPlannerEvents(rangeStart, endDate)
    // Archived links also suppress re-import of an intentionally hidden record.
    const warMapLinks = this.database.listWorkspaceRecordWrappers('db_tasks')
      .map((wrapper) => wrapper.values as EntityRecord).filter(isHoleFmWarMapTask)
    remoteEvents = remoteEvents.filter((event) => !warMapLinks.some((task) =>
      matchesCalendarEventLink(event, task.calendarId, task.calendarEventId)
      || task.calendarId === event.calendarId && task.calendarEventKey === event.id))
    const removedAutomaticEvents = new Set<string>()
    let adoptedSession = false
    for (const { block, event } of timedCompanyEventReplacements(remoteEvents, this.database.listCompanyWorkBlocks(),
      this.records('db_tasks'), this.database.companyDeviceId())) {
      const remote = await this.calendar.getPlannerEvent(String(block.calendarId), String(block.calendarEventId))
      // Only remove the unchanged app-owned placeholder. A manually edited event
      // might be independent work, even if another event has the same title.
      if (remote && (!remote.allDay || remote.start !== block.start || remote.end !== block.end
        || eventFields(remote).title !== eventFields(event).title || !priorityByColor[remote.colorId ?? ''])) continue
      if (remote) {
        try { await this.calendar.deletePlannerEvent(String(block.calendarId), String(block.calendarEventId), remote.etag) }
        catch { continue }
      }
      removedAutomaticEvents.add(`${block.calendarId}:${block.calendarEventId}`)
      this.database.saveCompanyWorkBlock({ ...block, start: event.start, end: event.end, autoAllDay: false,
        calendarId: event.calendarId, calendarEventId: event.remoteId, calendarEtag: event.etag,
        completed: eventFields(event).done, calendarBase: eventFields(event), calendarSyncStatus: 'synced', calendarSyncError: undefined })
      await this.reconcileCalendarCompletion(event.calendarId, event.id, eventFields(event).done)
      for (const task of this.records('db_tasks').filter((candidate) => (candidate.calendarImportSource === 'google'
        || String(candidate.id).startsWith('calendar_'))
        && matchesCalendarEventLink(event, candidate.calendarId, candidate.calendarEventId))) {
        this.database.archiveWorkspaceRecord('db_tasks', task.id)
      }
      adoptedSession = true
    }
    if (adoptedSession) this.changed?.()
    remoteEvents = remoteEvents.filter((event) => !removedAutomaticEvents.has(`${event.calendarId}:${event.remoteId}`))
    const workBlockKeys = new Set(this.database.listCompanyWorkBlocks().filter((block) => block.calendarId && block.calendarEventId)
      .map((block) => `${block.calendarId}:${block.calendarEventId}`))
    const remoteKeys = new Set(remoteEvents.map((event) => `${event.calendarId}:${event.remoteId}`))
    const known = new Map(this.records('db_tasks').filter((task) => !isHoleFmWarMapTask(task) && task.calendarId && task.calendarEventId)
      .map((task) => [`${task.calendarId}:${task.calendarEventId}`, task]))
    for (const event of remoteEvents) {
      const eventDay = event.start.includes('T') ? localDateKey(new Date(event.start)) : dateValueKey(event.start)
      if (eventDay && eventDay < this.importFrom()) continue
      const key = `${event.calendarId}:${event.remoteId}`
      if (workBlockKeys.has(key)) continue
      const previous = known.get(key)
      if (previous?.calendarSyncStatus === 'pending' || previous?.calendarSyncStatus === 'conflict') continue
      const remote = eventFields(event)
      if (previous && previous.calendarEtag === event.etag) continue
      const id = previous?.id ?? `calendar_${createHash('sha256').update(key).digest('hex').slice(0, 32)}`
      const saved = this.database.saveWorkspaceRecord('db_tasks', {
        ...(previous ?? {}), id, calendarImportSource: previous?.calendarImportSource ?? 'google', title: remote.title, status: remote.done ? 'Done' : previous?.status === 'Doing' ? 'Doing' : 'Scheduled',
        priority: remote.priority, scheduledStart: remote.start, scheduledEnd: remote.end,
        createdAt: previous?.createdAt ?? new Date().toISOString(),
        calendarId: event.calendarId, calendarEventId: event.remoteId, calendarEventKey: event.id,
        calendarEtag: event.etag, calendarBase: remote, calendarSyncStatus: 'synced', calendarSyncError: undefined,
        rewardCalendarId: previous?.rewardCalendarId ?? event.calendarId,
        rewardEventId: previous?.rewardEventId ?? event.id
      })
      if (previous?.status === 'Done' && !remote.done) this.reward(saved, false)
      else if (remote.done && previous?.status !== 'Done' && eventDay === localDateKey()) this.reward(saved, true)
      known.set(key, saved)
    }
    let checkedMissing = 0
    for (const [key, task] of known) {
      const day = task.scheduledStart && String(task.scheduledStart).includes('T')
        ? localDateKey(new Date(String(task.scheduledStart))) : dateValueKey(task.scheduledStart)
      if (!day || day < this.importFrom() || day > endDate || remoteKeys.has(key)
        || ['pending', 'pending_delete', 'conflict'].includes(String(task.calendarSyncStatus ?? ''))) continue
      // The overdue lane includes earlier weeks. Check those links too so a deleted
      // Calendar occurrence cannot linger there indefinitely; cap remote lookups.
      if (checkedMissing++ >= 100) break
      const remote = await this.calendar.getPlannerEvent(String(task.calendarId), String(task.calendarEventId))
      if (!remote) {
        const calendarId = String(task.calendarId)
        const eventId = String(task.calendarEventId)
        const masterId = eventId.match(/^(.+)_\d{8}T\d{6}Z$/)?.[1]
        if (masterId && !await this.calendar.getPlannerEvent(calendarId, masterId)) {
          // Deleting a recurring series removes every imported occurrence. One
          // missing instance is enough to clear its local copies in one pass;
          // otherwise hundreds of stale tasks linger behind the lookup cap.
          for (const candidate of this.records('db_tasks')) {
            const imported = candidate.calendarImportSource === 'google' || String(candidate.id).startsWith('calendar_')
            const linkedOccurrence = String(candidate.calendarId) === calendarId
              && String(candidate.calendarEventId ?? '').startsWith(`${masterId}_`)
            const detachedCompanyCopy = candidate.companyScope === 'company'
              && !candidate.calendarEventId && String(candidate.rewardEventId ?? '').includes(`${masterId}_`)
            if (imported && (linkedOccurrence || detachedCompanyCopy)
              && !remoteKeys.has(`${calendarId}:${String(candidate.calendarEventId)}`)) {
              this.database.archiveWorkspaceRecord('db_tasks', candidate.id)
              known.delete(`${calendarId}:${String(candidate.calendarEventId)}`)
            }
          }
          continue
        }
        this.removeMissingCalendarEvent(task)
        continue
      }
      if (!priorityByColor[remote.colorId ?? '']) {
        // Removing the priority color removes an imported Calendar task from
        // the planner. A planner-authored task keeps its content in Backlog.
        this.removeMissingCalendarEvent(task)
        continue
      }
      const values = eventFields(remote)
      const updated = this.database.saveWorkspaceRecord('db_tasks', {
        ...task, title: values.title, status: values.done ? 'Done' : task.status === 'Doing' ? 'Doing' : 'Scheduled',
        priority: values.priority, scheduledStart: values.start, scheduledEnd: values.end,
        calendarEtag: remote.etag, calendarBase: values, calendarSyncStatus: 'synced', calendarSyncError: undefined
      })
      if (task.status === 'Done' && !values.done) this.reward(updated, false)
      else if (task.status !== 'Done' && values.done && day === localDateKey()) this.reward(updated, true)
    }
    this.changed?.()
  }

  async archiveTask(id: string, removeCalendar: boolean): Promise<void> {
    // Repeated clicks/retries must preserve the original archive snapshot and
    // must not repeat Calendar deletion for a task already archived here.
    if (this.database.get('workspaceRecords', `db_tasks:${id}`)?.archived === true) return
    const task = this.database.getWorkspaceRecord('db_tasks', id)
    if (!task) return
    if (task.calendarId && task.calendarEventId) {
      if (!removeCalendar) throw new Error('This task is linked to Calendar. Confirm removal from Calendar to archive it.')
      if (!this.calendar) throw new Error('Calendar is unavailable. Try again when connected.')
      const remote = await this.calendar.getPlannerEvent(String(task.calendarId), String(task.calendarEventId))
      if (remote && priorityByColor[remote.colorId ?? '']) {
        await this.calendar.deletePlannerEvent(String(task.calendarId), String(task.calendarEventId), remote.etag)
      }
    }
    this.database.archiveWorkspaceRecord('db_tasks', id)
    if (task.companyScope === 'company') await this.syncAssignedCompanyCalendar()
    this.changed?.()
  }

  async completeFromFocus(id: string): Promise<void> {
    const task = this.database.getWorkspaceRecord('db_tasks', id)
    if (!task) return
    if (task.companyScope === 'company') {
      const saved = await this.saveTask({ id: task.id, status: 'Done' })
      this.reward(saved, true)
      return
    }
    if (task.status !== 'Done') return
    this.reward(task, true)
    if (dateFromTask(task) && !isHoleFmWarMapTask(task)) {
      const pending = this.database.saveWorkspaceRecord('db_tasks', { ...task, calendarSyncStatus: 'pending' })
      await this.flushTask(pending).catch((error) => {
        this.taskCalendarError(pending.id, error)
      })
    }
    this.changed?.()
  }

  async archiveProject(id: string): Promise<void> {
    const project = this.database.getWorkspaceRecord('db_projects', id)
    if (!project) return
    for (const task of this.records('db_tasks').filter((candidate) => candidate.projectId === id)) {
      this.database.saveWorkspaceRecord('db_tasks', { ...task, projectId: undefined })
    }
    this.database.saveWorkspaceRecord('db_projects', { ...project, inputGoalIds: [] })
    this.database.archiveWorkspaceRecord('db_projects', id)
    this.changed?.()
  }

  async resolveConflict(id: string, choice: 'local' | 'calendar'): Promise<EntityRecord> {
    const task = this.database.getWorkspaceRecord('db_tasks', id)
    if (!task || task.calendarSyncStatus !== 'conflict') throw new Error('No Calendar conflict is waiting for this task.')
    const remote = baseFields(task.calendarConflictRemote)
    if (!remote) throw new Error('Refresh Calendar before resolving this conflict.')
    if (choice === 'calendar') {
      const saved = this.database.saveWorkspaceRecord('db_tasks', {
        ...task, title: remote.title, scheduledStart: remote.start, scheduledEnd: remote.end,
        priority: remote.priority, status: remote.done ? 'Done' : 'Scheduled',
        calendarBase: remote, calendarEtag: task.calendarConflictEtag,
        calendarSyncStatus: 'synced', calendarSyncError: undefined, calendarConflictRemote: undefined
      })
      if ((task.status === 'Done') !== remote.done) this.reward(saved, remote.done)
      this.changed?.()
      return saved
    }
    const pending = this.database.saveWorkspaceRecord('db_tasks', {
      ...task, calendarBase: remote, calendarEtag: task.calendarConflictEtag,
      calendarSyncStatus: 'pending', calendarSyncError: undefined, calendarConflictRemote: undefined
    })
    await this.flushTask(pending)
    return this.database.getWorkspaceRecord('db_tasks', id) ?? pending
  }
}
