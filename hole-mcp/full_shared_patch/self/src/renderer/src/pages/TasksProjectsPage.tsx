/* eslint-disable react-refresh/only-export-components */
import { memo, useCallback, useEffect, useMemo, useState, type DragEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, ChevronDown, ChevronLeft, ChevronRight, Circle, FolderKanban, GripVertical, ListTodo, Plus, RefreshCw, Trash2, X } from 'lucide-react'
import type { AccountingSyncStatus, EntityRecord, PlanningSnapshot } from '@shared/contracts'
import { companyAssignees, companyViewRecords } from '@shared/company'
import type { CompanyConflict } from '@shared/company'
import { addDateKeyDays, dateValueKey, localDateKey } from '@shared/dates'
import { calculateProjectProgress } from '@shared/hud'
import { companyTaskDayRows, planningDay } from '@shared/planning-rows'
import { planningHistoryRows } from '@shared/planning-history'
import { monthInPlanningYear, moveTaskToDate, planningYearForDate, planningYearLabel, planningYearStartDate, PLANNING_YEAR_START_DATE_SETTING } from '@shared/planning-period'
import { projectStage, projectStatusValue, projectVisibleInMonth } from '@shared/project-workflow'
import type { PlannerTab, ProjectView } from '@shared/planner-view'
import { WarMap, MonthGoalStrip } from '../components/WarMap'
import { BusinessPanel } from '../components/BusinessPanel'
import { useWorkspace, useWorkspaceRecords } from '../hooks'
import { Modal } from '../components/ui'
import { RecordPanel } from './WorkspaceDatabasePage'
import { PriorityHistoryPage } from './PriorityHistoryPage'
import { assigneeNames } from '../company-assignees'
import { usePlannerView } from '../planner-view-store'
import '../tasks-projects.css'
import './war-map.css'

type Editor = { kind: 'task' | 'project'; record: EntityRecord }
const projectViews: Array<{ id: ProjectView; label: string }> = [
  { id: 'active', label: 'Active' }, { id: 'scheduled', label: 'Scheduled' },
  { id: 'inbox', label: 'Inbox' }, { id: 'paused', label: 'On hold' },
  { id: 'completed', label: 'Completed' }, { id: 'all', label: 'All open' }
]
function listIds(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : value ? [String(value)] : []
}

function taskDate(task: EntityRecord): string | undefined {
  if (task.plannerDisplayDay) return dateValueKey(task.plannerDisplayDay)
  const value = String(task.scheduledStart ?? '')
  if (!value) return task.companyScope === 'company' ? dateValueKey(task.deadline) : undefined
  return value.includes('T') ? localDateKey(new Date(value)) : dateValueKey(value)
}

function taskTime(task: EntityRecord): string {
  const value = String(task.scheduledStart ?? '')
  if (!value.includes('T')) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

function displayDate(date: string): string {
  return new Date(`${date}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
}

function localDateTimeInput(value: unknown): string {
  const date = new Date(String(value ?? ''))
  if (Number.isNaN(date.getTime())) return ''
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}

function workBlockTimeInput(block: EntityRecord, end = false): string {
  if (block.autoAllDay === true) return `${dateValueKey(block.start) ?? localDateKey()}T${end ? '09:30' : '09:00'}`
  return localDateTimeInput(end ? block.end : block.start)
}

function WorkBlockEditorRow({ block, memberName, owner, onChanged, onError }: {
  block: EntityRecord; memberName: string; owner: boolean; onChanged: () => void; onError: (message: string) => void
}) {
  const [start, setStart] = useState(() => workBlockTimeInput(block))
  const [end, setEnd] = useState(() => workBlockTimeInput(block, true))
  const [busy, setBusy] = useState(false)
  async function update(patch: Partial<EntityRecord>): Promise<void> {
    setBusy(true)
    try { const saved = await window.transcendence.planning.saveWorkBlock({ ...block, ...patch }); setStart(workBlockTimeInput(saved)); setEnd(workBlockTimeInput(saved, true)); onChanged() }
    catch (error) { onError(error instanceof Error ? error.message : String(error)) }
    finally { setBusy(false) }
  }
  return <div className="planner-work-block-row"><strong>{memberName}{block.autoAllDay === true ? ' · All day' : ''}</strong><input aria-label={`${memberName} session start`} type="datetime-local" value={start} disabled={busy} onChange={(event) => setStart(event.target.value)} /><input aria-label={`${memberName} session end`} type="datetime-local" value={end} disabled={busy} onChange={(event) => setEnd(event.target.value)} /><button type="button" disabled={busy || !start || !end} onClick={() => void update({ start: new Date(start).toISOString(), end: new Date(end).toISOString() })}>{block.autoAllDay === true ? 'Choose time' : 'Save time'}</button>{owner && block.autoAllDay !== true && <><label><input type="checkbox" checked={block.completed === true} disabled={busy} onChange={(event) => void update({ completed: event.target.checked })} /> Session done</label><button type="button" disabled={busy} onClick={() => void window.transcendence.planning.archiveWorkBlock(block.id).then(onChanged).catch((error) => onError(String(error)))}>Remove</button></>}</div>
}

function activeTasks(snapshot: PlanningSnapshot): EntityRecord[] {
  return snapshot.tasks.filter((task) => !['Cancelled', 'Archived'].includes(String(task.status ?? '')))
}

function CompanyWorkspaceBar({ source, view, onViewChange, onRefresh }: {
  source?: PlanningSnapshot
  view: 'mine' | 'company' | 'all'
  onViewChange: (value: 'mine' | 'company' | 'all') => void
  onRefresh: () => void
}) {
  const [status, setStatus] = useState<AccountingSyncStatus>()
  const [conflicts, setConflicts] = useState<CompanyConflict[]>([])
  const [notice, setNotice] = useState('')
  void source
  useEffect(() => {
    let mounted = true
    const update = () => { void Promise.all([window.transcendence.company.status(), window.transcendence.company.conflicts()]).then(([next, pending]) => { if (mounted) { setStatus(next); setConflicts(pending) } }) }
    update()
    const unsubscribe = window.transcendence.company.onChanged(update)
    return () => { mounted = false; unsubscribe() }
  }, [])
  useEffect(() => {
    let mounted = true
    // The paired listener normally starts with the app. Opening another Map
    // window should not force a fresh network advertisement and sync pass.
    void window.transcendence.company.status().then((current) => {
      if (!mounted || !current.paired || current.active) return
      return window.transcendence.company.openSync().then((next) => { if (mounted) setStatus(next) })
    }).catch((error) => { if (mounted) setNotice(String(error)) })
    return () => { mounted = false }
  }, [])

  return <section className="planner-company-bar" aria-label="Company workspace">
    <div className="planner-company-row"><strong>Workspace</strong><div className="planner-company-views">{(['mine', 'company', 'all'] as const).map((item) => <button type="button" key={item} className={view === item ? 'active' : ''} onClick={() => onViewChange(item)}>{item === 'mine' ? 'My Work' : item === 'company' ? 'Company' : 'All'}</button>)}</div><small>{status?.paired ? `${status.peerName ?? 'Paired'} · ${status.active ? 'Live' : 'Not listening'}${status.lastSyncAt ? ` · exchanged ${new Date(status.lastSyncAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}` : ''}` : (window.transcendence.runtime.kind === 'web' ? 'Create or join an organization to share Company work' : 'Company is local until paired')}</small></div>
    {status?.paired && window.transcendence.runtime.kind !== 'web' && <div className="planner-company-row"><button type="button" onClick={() => void window.transcendence.company.openSync().then((next) => { setStatus(next); onRefresh() }).catch((error) => setNotice(String(error)))}>Sync Company now</button><small>Pairing and sharing controls are in Settings → Team & Sync.</small></div>}
    {conflicts.length > 0 && <div className="planner-company-conflicts"><strong>{conflicts.length} edit conflict{conflicts.length === 1 ? '' : 's'} need a choice</strong>{conflicts.map((conflict) => <div key={conflict.id}><span>{String(conflict.local?.title ?? conflict.incoming.record?.title ?? conflict.recordId)}</span><button type="button" onClick={() => void window.transcendence.company.resolveConflict(conflict.id, 'local').then(() => { setConflicts((current) => current.filter((item) => item.id !== conflict.id)); onRefresh() }).catch((error) => setNotice(String(error)))}>Keep mine</button><button type="button" onClick={() => void window.transcendence.company.resolveConflict(conflict.id, 'incoming').then(() => { setConflicts((current) => current.filter((item) => item.id !== conflict.id)); onRefresh() }).catch((error) => setNotice(String(error)))}>Use theirs</button></div>)}</div>}
    {notice && <p className="planner-muted" role="status">{notice}</p>}
  </section>
}

export function usePlanningSnapshot(date = localDateKey(), enabled = true, syncOnOpen = true, view: 'week' | 'month' = 'week') {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['planning', date, view],
    queryFn: () => window.transcendence.planning.list(date, false, view),
    enabled,
    staleTime: 5_000
  })
  useEffect(() => {
    if (!enabled) return
    return window.transcendence.planning.onChanged(() => {
      void queryClient.invalidateQueries({ queryKey: ['planning'] })
    })
  }, [enabled, queryClient])
  useEffect(() => {
    if (!enabled || !syncOnOpen) return
    let cancelled = false
    void window.transcendence.planning.list(date, true, view).then((snapshot) => {
      if (!cancelled) queryClient.setQueryData(['planning', date, view], snapshot)
    }).catch(() => { /* The local snapshot remains available when Calendar is offline. */ })
    return () => { cancelled = true }
  }, [date, enabled, queryClient, syncOnOpen, view])
  return query
}

export function ProjectQuickList({ snapshot, onOpenTask }: { snapshot: PlanningSnapshot; onOpenTask?: (task: EntityRecord) => void }) {
  const [expandedId, setExpandedId] = useState('')
  const [busyProjectId, setBusyProjectId] = useState('')
  const [statusError, setStatusError] = useState('')
  const queryClient = useQueryClient()
  const hasCompanyTasks = snapshot.tasks.some((task) => task.companyScope === 'company') || snapshot.projects.some((project) => project.companyScope === 'company')
  const members = useQuery({ queryKey: ['company', 'members'], queryFn: () => window.transcendence.company.members(), enabled: hasCompanyTasks, staleTime: 60_000 })
  const status = useQuery({ queryKey: ['company', 'status'], queryFn: () => window.transcendence.company.status(), enabled: hasCompanyTasks, staleTime: 60_000 })
  const rows = useMemo(() => {
    const progressContext = {
      observations: snapshot.observations, floors: [], metrics: snapshot.metrics,
      projects: snapshot.projects, tasks: snapshot.tasks, habitLogs: [], workflowSteps: []
    }
    return orderedPlanningRecords(snapshot.projects.filter((project) => projectStage(project) === 'active' && !['Archived', 'Cancelled'].includes(String(project.status ?? ''))), 'projects').map((project) => ({
      project,
      progress: calculateProjectProgress(project, progressContext),
      tasks: orderedPlanningRecords(activeTasks(snapshot).filter((task) => listIds(task.projectId).includes(project.id)), `project:${project.id}`)
    }))
  }, [snapshot])
  async function changeStatus(project: EntityRecord, nextStatus: string): Promise<void> {
    setBusyProjectId(project.id)
    setStatusError('')
    try {
      await window.transcendence.planning.saveProject({ ...project, status: nextStatus })
      await queryClient.invalidateQueries({ queryKey: ['planning'] })
    } catch (caught) { setStatusError(caught instanceof Error ? caught.message : 'Could not update project status.') }
    finally { setBusyProjectId('') }
  }
  async function reorderQuickTasks(project: EntityRecord, tasks: EntityRecord[], id: string, target: string): Promise<void> {
    setStatusError('')
    try {
      await window.transcendence.planning.reorder('db_tasks', `project:${project.id}`, moveBefore(tasks.map((task) => task.id), id, target))
      await queryClient.invalidateQueries({ queryKey: ['planning'] })
    } catch (caught) { setStatusError(caught instanceof Error ? caught.message : 'Could not reorder tasks.') }
  }
  return <div className="planner-project-quick-list">
    {statusError && <p className="planner-error" role="alert">{statusError}</p>}
    {rows.map(({ project, progress, tasks }) => {
      return <article className={`planner-project-quick ${project.companyScope === 'company' ? 'is-company' : 'is-mine'}`} key={project.id}>
        <button type="button" className="planner-project-quick-toggle" aria-expanded={expandedId === project.id} onClick={() => setExpandedId(expandedId === project.id ? '' : project.id)}>
          <FolderKanban size={12} /><strong>{String(project.title)}</strong><small className={`hud-scope-tag ${project.companyScope === 'company' ? 'is-company' : 'is-mine'}`}>{project.companyScope === 'company' ? 'Company' : 'Mine'}</small><small>{progress.tasksDone}/{progress.tasksTotal} tasks</small><b>{Math.round(progress.completion)}%</b><ChevronDown size={12} />
        </button>
        {project.companyScope === 'company' && <small className="planner-project-assignees">Assigned: {assigneeNames(project, undefined, members.data, status.data?.deviceId)}</small>}
        <div className="planner-progress-track"><i style={{ width: `${progress.completion}%` }} /></div>
        {expandedId === project.id && <div className="planner-project-quick-detail">
          <label className="planner-project-quick-status">Status <select aria-label={`Status for ${String(project.title)}`} value={projectStatusValue(project)} disabled={busyProjectId === project.id} onChange={(event) => void changeStatus(project, event.target.value)}><option value="Active">Active</option><option value="Scheduled">Scheduled</option><option value="Backlog">Inbox</option><option value="Paused">On hold</option><option value="Done">Completed</option></select></label>
          {tasks.map((task) => <button type="button" key={task.id} onClick={() => onOpenTask?.(task)} draggable title="Drag to reorder tasks" onDragStart={(event) => { event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData(`application/x-project-${project.id}`, task.id) }} onDragOver={(event) => { if (event.dataTransfer.types.includes(`application/x-project-${project.id}`)) event.preventDefault() }} onDrop={(event) => { const id = event.dataTransfer.getData(`application/x-project-${project.id}`); if (id && id !== task.id) { event.preventDefault(); void reorderQuickTasks(project, tasks, id, task.id) } }}><span>{task.status === 'Done' ? '✓' : '○'}</span><span className="planner-project-quick-copy"><strong>{String(task.title)}</strong>{task.companyScope === 'company' && <small>Assigned: {assigneeNames(task, project, members.data, status.data?.deviceId)}</small>}</span></button>)}
          {progress.kpis.map((kpi) => <span key={kpi.id}>{String(snapshot.metrics.find((metric) => metric.id === kpi.id)?.title ?? 'KPI')} · {kpi.current.toLocaleString()}/{kpi.target.toLocaleString()}</span>)}
          {!tasks.length && !progress.kpis.length && <small>No tasks or KPIs yet.</small>}
        </div>}
      </article>
    })}
    {!rows.length && <p className="planner-muted">No active projects.</p>}
  </div>
}

export const TasksProjectsPlanner = memo(function TasksProjectsPlanner({ overlay = false }: { overlay?: boolean }) {
  const [viewState, updateView] = usePlannerView()
  const { tab, weekDate, monthDate, planningYearOverride, taskFilter, taskSearch, projectView, expandedProjectId, workspaceView, calendarMember, quarterView } = viewState
  const setTab = (tab: PlannerTab) => updateView({ tab })
  const setWeekDate = (weekDate: string) => updateView({ weekDate })
  const setMonthDate = (monthDate: string) => updateView({ monthDate })
  const setPlanningYearOverride = (planningYearOverride: number | undefined) => updateView({ planningYearOverride })
  const setTaskFilter = (taskFilter: typeof viewState.taskFilter) => updateView({ taskFilter })
  const setTaskSearch = (taskSearch: string) => updateView({ taskSearch })
  const setProjectView = (projectView: ProjectView) => updateView({ projectView })
  const setExpandedProjectId = (expandedProjectId: string) => updateView({ expandedProjectId })
  const setCalendarMember = (calendarMember: string) => updateView({ calendarMember })
  const [today, setToday] = useState(localDateKey)
  const view = tab === 'month' ? 'month' : 'week'
  const date = tab === 'month' ? monthDate : weekDate
  const planner = usePlanningSnapshot(date, true, tab === 'week' || tab === 'month', view)
  const queryClient = useQueryClient()
  const refreshCompany = useCallback(() => { void queryClient.invalidateQueries({ queryKey: ['planning'] }) }, [queryClient])
  const [editor, setEditor] = useState<Editor | null>(null)
  const [goalEditor, setGoalEditor] = useState<{ kind: 'outcome' | 'input'; record: EntityRecord } | null>(null)
  const workspace = useWorkspace()
  const goalRecords = useWorkspaceRecords(goalEditor?.kind === 'outcome' ? 'db_goals' : goalEditor?.kind === 'input' ? 'db_input_goals' : undefined)
  const [selectMode, setSelectMode] = useState(false)
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set())
  const [bulkProjectId, setBulkProjectId] = useState('')
  const [bulkDate, setBulkDate] = useState('')
  const [completedProjectIds, setCompletedProjectIds] = useState<Set<string>>(() => new Set())
  const [expandedMonthProjectIds, setExpandedMonthProjectIds] = useState<Set<string>>(() => new Set())
  const [requestedMapTaskId, setRequestedMapTaskId] = useState('')
  const [workBlockStart, setWorkBlockStart] = useState('')
  const [workBlockEnd, setWorkBlockEnd] = useState('')
  const [workBlockAssigneeId, setWorkBlockAssigneeId] = useState('')
  const companyStatus = useQuery({ queryKey: ['company', 'status'], queryFn: () => window.transcendence.company.status(), staleTime: 5_000 })
  const companyMembers = useQuery({ queryKey: ['company', 'members'], queryFn: () => window.transcendence.company.members(), staleTime: 5_000 })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [archiving, setArchiving] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [metricSearch, setMetricSearch] = useState('')
  useEffect(() => {
    if (!overlay) return
    const readRequest = () => {
      try {
        const request = JSON.parse(localStorage.getItem('hud-map-open-task-v1') ?? 'null') as { id?: string; at?: number } | null
        if (request?.id && Date.now() - Number(request.at) < 30_000) setRequestedMapTaskId(request.id)
      } catch { /* Ignore an invalid or expired navigation request. */ }
    }
    const onStorage = (event: StorageEvent) => { if (event.key === 'hud-map-open-task-v1') readRequest() }
    readRequest()
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [overlay])
  const snapshot = useMemo(() => {
    if (!planner.data || workspaceView === 'all') return planner.data
    const source = planner.data
    const localId = companyStatus.data?.deviceId
    const tasks = companyViewRecords(source.tasks, workspaceView, localId, source.projects)
    const projects = companyViewRecords(source.projects, workspaceView, localId)
    const outcomeGoals = companyViewRecords(source.outcomeGoals, workspaceView, localId)
    const inputGoals = companyViewRecords(source.inputGoals, workspaceView, localId)
    const metrics = companyViewRecords(source.metrics, workspaceView, localId)
    const metricIds = new Set(metrics.map((metric) => metric.id))
    return { ...source, tasks, projects, outcomeGoals, inputGoals, metrics,
      observations: source.observations.filter((observation) => metricIds.has(String(observation.metricId))) }
  }, [planner.data, workspaceView, companyStatus.data?.deviceId])
  useEffect(() => {
    if (!overlay || !requestedMapTaskId || !planner.data) return
    const task = planner.data.tasks.find((item) => item.id === requestedMapTaskId)
    if (!task) return
    // A Map navigation request arrives from the separate timer window.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setEditor({ kind: 'task', record: task })
    setRequestedMapTaskId('')
    try { localStorage.removeItem('hud-map-open-task-v1') } catch { /* The editor still opened. */ }
  }, [overlay, planner.data, requestedMapTaskId])
  const { month: startMonth, day: startDay } = planningYearStartDate(snapshot?.planningYearStartDate)
  const planningYear = planningYearOverride ?? planningYearForDate(localDateKey(), startMonth, startDay)
  const months = Array.from({ length: 12 }, (_, index) => monthInPlanningYear(planningYear, index, startMonth))
  const month = months.find((item) => item.start.slice(0, 7) === monthDate.slice(0, 7)) ?? monthInPlanningYear(planningYear, 0, startMonth)
  const monthStart = month.start
  const monthEnd = month.end

  useEffect(() => {
    const refreshToday = () => setToday(localDateKey())
    const scheduleMidnight = () => {
      const now = new Date()
      return window.setTimeout(() => { refreshToday(); timeout = scheduleMidnight() }, new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1).getTime() - now.getTime() + 100)
    }
    let timeout = scheduleMidnight()
    window.addEventListener('focus', refreshToday)
    document.addEventListener('visibilitychange', refreshToday)
    return () => { window.clearTimeout(timeout); window.removeEventListener('focus', refreshToday); document.removeEventListener('visibilitychange', refreshToday) }
  }, [])

  async function refresh(syncCalendar = false): Promise<void> {
    if (syncCalendar) setSyncing(true)
    try {
      const updated = await window.transcendence.planning.list(date, syncCalendar, view)
      queryClient.setQueryData(['planning', date, view], updated)
      setError('')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Planner could not refresh.')
    } finally { setSyncing(false) }
  }

  function openMonth(index: number): void {
    setMonthDate((months[index] ?? months[0] ?? monthInPlanningYear(planningYear, 0, startMonth)).start)
    setTab('month')
  }

  function changeYear(year: number): void {
    const index = Math.max(0, months.findIndex((item) => item.start.slice(0, 7) === monthDate.slice(0, 7)))
    setPlanningYearOverride(year)
    if (tab === 'month') setMonthDate(monthInPlanningYear(year, index, startMonth).start)
  }

  async function changeStartDate(month: number, day: number): Promise<void> {
    const maxDay = new Date(Date.UTC(2024, month, 0)).getUTCDate()
    const value = `${String(month).padStart(2, '0')}-${String(Math.min(day, maxDay)).padStart(2, '0')}`
    const chosen = planningYearStartDate(value)
    await window.transcendence.settings.set(PLANNING_YEAR_START_DATE_SETTING, value)
    setPlanningYearOverride(planningYearForDate(today, chosen.month, chosen.day))
    await queryClient.invalidateQueries({ queryKey: ['planning'] })
    await queryClient.invalidateQueries({ queryKey: ['settings', 'planning-year'] })
  }

  async function applyBulk(input: { projectId?: string | null; date?: string }): Promise<void> {
    if (!selectedIds.size || busy) return
    setBusy(true)
    try {
      await window.transcendence.planning.batchUpdateTasks({ ids: [...selectedIds], ...input })
      setSelectedIds(new Set())
      await refresh()
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not update selected tasks.') }
    finally { setBusy(false) }
  }

  async function deleteSelectedTasks(): Promise<void> {
    if (busy || !snapshot) return
    const selected = snapshot.tasks.filter((task) => selectedIds.has(task.id) && task.historical !== true)
    if (!selected.length) return
    const linkedCount = selected.filter((task) => task.calendarId && task.calendarEventId).length
    const message = `Delete ${selected.length} selected task${selected.length === 1 ? '' : 's'} from War Map?${linkedCount ? ` ${linkedCount} linked Google Calendar event${linkedCount === 1 ? '' : 's'} will also be removed.` : ''}`
    if (!window.confirm(message)) return
    setBusy(true)
    setError('')
    const deleted: string[] = []
    try {
      for (const task of selected) {
        await window.transcendence.planning.archiveTask(task.id, Boolean(task.calendarId && task.calendarEventId))
        deleted.push(task.id)
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not delete all selected tasks.')
    } finally {
      if (deleted.length) setSelectedIds((current) => new Set([...current].filter((id) => !deleted.includes(id))))
      await refresh()
      setBusy(false)
    }
  }

  async function saveWarMapNote(record: EntityRecord): Promise<void> {
    await window.transcendence.workspace.saveRecord('db_war_notes', record)
    await planner.refetch()
  }

  async function scheduleWarMapItem(kind: 'outcome' | 'input' | 'project', record: EntityRecord, start: string, end: string, period: 'month' | 'quarter', periodIndex: number): Promise<void> {
    const databaseId = kind === 'outcome' ? 'db_goals' : kind === 'input' ? 'db_input_goals' : 'db_projects'
    const dated: EntityRecord = { ...record, startDate: start, deadline: end,
      ...(kind === 'project' ? {} : { endDate: end, planningPeriodKind: period, planningPeriodYear: planningYearForDate(start, startMonth, startDay), planningPeriodIndex: periodIndex, planningPeriodCustomized: false }) }
    await window.transcendence.workspace.saveRecord(databaseId, dated)
    await Promise.all([
      planner.refetch(),
      queryClient.invalidateQueries({ queryKey: ['workspace-records', databaseId] })
    ])
  }

  function closeGoalEditor(): void {
    setGoalEditor(null)
    void planner.refetch()
  }

  async function dropTask(event: DragEvent, day: string): Promise<void> {
    event.preventDefault()
    const blockId = event.dataTransfer.getData('work-block')
    const id = event.dataTransfer.getData('text/plain')
    if (!id || busy || !snapshot?.tasks.some((task) => task.id === id)) return
    setBusy(true)
    try {
      const task = snapshot.tasks.find((item) => item.id === id)!
      const orderPayload = event.dataTransfer.getData('application/x-planning-order')
      if (orderPayload) {
        const dragged = JSON.parse(orderPayload) as { kind: string; groupKey: string }
        if (dragged.kind === 'task' && dragged.groupKey === `day:${day}`) {
          await window.transcendence.planning.reorder('db_tasks', `day:${day}`, moveBefore((tasksByDay.get(day) ?? []).map((item) => item.id), id))
          await refresh()
          return
        }
      }
      if (blockId) {
        const block = snapshot.workBlocks.find((item) => item.id === blockId)
        if (!block) throw new Error('This work session is unavailable. Refresh the planner.')
        const moved = moveTaskToDate({ id: block.id, scheduledStart: block.start, scheduledEnd: block.end }, day)
        await window.transcendence.planning.saveWorkBlock({ ...block, start: moved.scheduledStart, end: moved.scheduledEnd })
      } else if (task.companyScope === 'company') {
        await window.transcendence.planning.saveTask({ ...task, deadline: day })
      } else await window.transcendence.planning.batchUpdateTasks({ ids: [id], date: day })
      await refresh()
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not move task.') }
    finally { setBusy(false) }
  }

  function newTask(projectId = '', scheduledDate = ''): void {
    if (!snapshot) return
    setWorkBlockAssigneeId('')
    const project = snapshot.projects.find((item) => item.id === projectId)
    const company = project?.companyScope === 'company' || workspaceView === 'company'
    setEditor({ kind: 'task', record: {
      id: crypto.randomUUID(), title: '', status: 'Backlog', priority: 'secondary', companyScope: company ? 'company' : 'personal',
      assigneeMode: project?.companyScope === 'company' ? 'inherit' : 'override',
      assigneeDeviceIds: company && companyStatus.data?.deviceId ? [companyStatus.data.deviceId] : [],
      completionMode: 'shared',
      projectId: projectId || undefined,
      scheduledStart: !company ? scheduledDate || undefined : undefined,
      scheduledEnd: !company && scheduledDate ? addDateKeyDays(scheduledDate, 1) : undefined,
      deadline: company ? scheduledDate || undefined : undefined,
      plannedWeekStart: scheduledDate ? undefined : snapshot.weekStart
    } })
  }

  function newProject(): void {
    setEditor({ kind: 'project', record: { id: crypto.randomUUID(), title: '', status: 'Active', companyScope: workspaceView === 'company' ? 'company' : 'personal', assigneeDeviceIds: workspaceView === 'company' && companyStatus.data?.deviceId ? [companyStatus.data.deviceId] : [], inputGoalIds: [], metricIds: [], sourceTargets: {}, startDate: localDateKey() } })
  }

  async function saveEditor(): Promise<void> {
    if (!editor || saving || archiving || !String(editor.record.title ?? '').trim()) return
    setSaving(true)
    setError('')
    try {
      const databaseId = editor.kind === 'project' ? 'db_projects' : 'db_tasks'
      const original = (editor.kind === 'project' ? planner.data?.projects : planner.data?.tasks)?.find((item) => item.id === editor.record.id)
      const newlyShared = editor.record.companyScope === 'company' && original?.companyScope !== 'company'
      if (original?.companyScope === 'company' && editor.record.companyScope !== 'company' && !window.confirm('Remove this item from Company sharing? Linked Company items will remain shared.')) return
      const candidate = newlyShared ? { ...editor.record, companyScope: 'personal' } : editor.record
      if (editor.kind === 'project') await window.transcendence.planning.saveProject(candidate)
      else await window.transcendence.planning.saveTask(candidate)
      if (newlyShared) {
        await window.transcendence.company.share(databaseId, editor.record.id)
      }
      setEditor(null)
      await refresh()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save.')
    } finally { setSaving(false) }
  }

  async function changeProjectStatus(project: EntityRecord, status: string): Promise<void> {
    setBusy(true)
    setError('')
    try {
      await window.transcendence.planning.saveProject({ ...project, status })
      await refresh()
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not update project status.') }
    finally { setBusy(false) }
  }

  async function toggleTask(task: EntityRecord): Promise<void> {
    try {
      const completedHere = task.companyScope === 'company' && task.completionMode === 'everyone'
        && Array.isArray(task.completedByDeviceIds) && task.completedByDeviceIds.includes(companyStatus.data?.deviceId)
      await window.transcendence.planning.saveTask({ id: task.id, status: completedHere || task.status === 'Done' ? 'Scheduled' : 'Done' })
      await refresh()
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not update task.') }
  }

  async function archive(): Promise<void> {
    if (!editor || saving || archiving) return
    setArchiving(true)
    setError('')
    try {
      if (editor.kind === 'project') {
        if (!window.confirm('Archive this Project? Its tasks will remain in your planner.')) return
        await window.transcendence.planning.archiveProject(editor.record.id)
      } else {
        const linked = Boolean(editor.record.calendarId && editor.record.calendarEventId)
        if (linked && !window.confirm('Archive this task and remove its linked Google Calendar event?')) return
        await window.transcendence.planning.archiveTask(editor.record.id, linked)
      }
      setEditor(null)
      await refresh()
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not archive. Try again.') }
    finally { setArchiving(false) }
  }

  async function reorderRecords(kind: 'task' | 'project', groupKey: string, items: EntityRecord[], draggedId: string, targetId: string): Promise<void> {
    const currentIds = [...new Set(items.map((item) => item.id))]
    if (!currentIds.includes(draggedId) || !currentIds.includes(targetId) || draggedId === targetId) return
    const ids = moveBefore(currentIds, draggedId, targetId)
    try {
      await window.transcendence.planning.reorder(kind === 'task' ? 'db_tasks' : 'db_projects', groupKey, ids)
      await refresh()
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not save order.') }
  }

  function taskRow(task: EntityRecord, orderGroup?: { key: string; items: EntityRecord[] }) {
    const historical = task.historical === true
    const canReorder = !historical && !selectMode && Boolean(orderGroup)
    const project = snapshot?.projects.find((candidate) => candidate.id === String(task.projectId ?? ''))
    const effectiveAssignees = !historical ? assigneeNames(task, project, companyMembers.data, companyStatus.data?.deviceId) : ''
    const sessions = Array.isArray(task.plannerSessions) ? task.plannerSessions as EntityRecord[] : []
    const checked = task.status === 'Done' || task.companyScope === 'company' && task.completionMode === 'everyone'
      && Array.isArray(task.completedByDeviceIds) && task.completedByDeviceIds.includes(companyStatus.data?.deviceId)
    return <div className={`planner-task-row ${task.companyScope === 'company' ? 'is-company' : 'is-mine'}${task.status === 'Done' ? ' is-done' : ''}${historical ? ' is-history' : ''}`} key={`${task.id}:${String(task.workBlockId ?? '')}`} draggable={!historical && !selectMode} onDragStart={(event) => { event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('text/plain', task.id); if (canReorder && orderGroup) event.dataTransfer.setData('application/x-planning-order', JSON.stringify({ kind: 'task', groupKey: orderGroup.key, id: task.id })); if (task.workBlockId) event.dataTransfer.setData('work-block', String(task.workBlockId)) }} onDragOver={(event) => { if (canReorder && event.dataTransfer.types.includes('application/x-planning-order')) event.preventDefault() }} onDrop={(event) => { const value = event.dataTransfer.getData('application/x-planning-order'); if (!canReorder || !value || !orderGroup) return; try { const dragged = JSON.parse(value) as { kind: string; groupKey: string; id: string }; if (dragged.kind === 'task' && dragged.groupKey === orderGroup.key) { event.preventDefault(); event.stopPropagation(); void reorderRecords('task', orderGroup.key, orderGroup.items, dragged.id, task.id) } } catch { /* Ignore unrelated drags. */ } }}>
      {canReorder && <span className="planner-order-handle" draggable title="Drag to reorder tasks" aria-label={`Reorder ${String(task.title)}`} onDragStart={(event) => { event.stopPropagation(); event.dataTransfer.setData('text/plain', task.id); if (task.workBlockId) event.dataTransfer.setData('work-block', String(task.workBlockId)); event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('application/x-planning-order', JSON.stringify({ kind: 'task', groupKey: orderGroup!.key, id: task.id })) }}><GripVertical size={14} /></span>}
      {selectMode && !historical && <input type="checkbox" className="planner-select-check" aria-label={`Select ${String(task.title)}`} checked={selectedIds.has(task.id)} onChange={(event) => setSelectedIds((current) => { const next = new Set(current); if (event.target.checked) next.add(task.id); else next.delete(task.id); return next })} />}
      {!selectMode && <button type="button" className="planner-task-check" disabled={historical || busy} aria-label={`${checked ? 'Uncheck' : 'Complete'} ${String(task.title)}`} onClick={() => void toggleTask(task)}>{checked ? <Check size={15} /> : <Circle size={15} />}</button>}
      <button type="button" className="planner-task-title" title={String(task.title)} onClick={() => { if (selectMode && !historical) setSelectedIds((current) => { const next = new Set(current); if (next.has(task.id)) next.delete(task.id); else next.add(task.id); return next }); else if (!historical) setEditor({ kind: 'task', record: snapshot?.tasks.find((item) => item.id === task.id) ?? task }) }}><strong>{String(task.title)}<span className={`planner-company-task-badge ${task.companyScope === 'company' ? 'is-company' : 'is-mine'}`}> {task.companyScope === 'company' ? 'Company' : 'Mine'}</span></strong><small>{historical ? 'Saved history · read-only' : project ? String(project.title) : 'No project'}{task.companyScope === 'company' && task.deadline ? ` · Due ${displayDate(String(task.deadline))}` : ''}{!sessions.length && taskTime(task) ? ` · ${taskTime(task)}` : ''}</small>{!historical && task.companyScope === 'company' && <small className={`planner-task-assignees is-company${effectiveAssignees === 'Unassigned' ? ' is-unassigned' : ''}`}>Assigned: {effectiveAssignees}</small>}{sessions.length > 0 && <span className="planner-task-sessions">{sessions.slice(0, 3).map((block) => { const member = block.assigneeDeviceId === companyStatus.data?.deviceId ? 'You' : companyMembers.data?.find((item) => item.deviceId === block.assigneeDeviceId)?.deviceName ?? 'Teammate'; const day = planningDay(block.start); const dateLabel = day ? new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : ''; const time = String(block.start).includes('T') ? taskTime({ id: block.id, scheduledStart: block.start }) : 'All day'; return <span key={block.id}>{member} · {dateLabel} {time}</span> })}{sessions.length > 3 && <span>+{sessions.length - 3} more</span>}</span>}</button>
      <span className={`planner-priority is-${String(task.priority ?? 'secondary')}`}>{String(task.priority ?? 'secondary')}</span>
      {task.calendarSyncStatus === 'pending' && <span className="planner-sync-state">Pending sync</span>}
      {task.calendarSyncStatus === 'conflict' && <span className="planner-sync-state is-warning">Conflict</span>}
    </div>
  }

  function projectTaskSections(items: EntityRecord[], groupId: string) {
    const groupKey = `project:${groupId}`
    const open = orderedPlanningRecords(items.filter((task) => task.status !== 'Done'), groupKey)
    const completed = items.filter((task) => task.status === 'Done')
    const showCompleted = taskFilter === 'done' || completedProjectIds.has(groupId)
    return <>
      {open.map((task) => taskRow(task, { key: groupKey, items: open }))}
      {completed.length > 0 && <>
        <button type="button" className="planner-completed-toggle" aria-expanded={showCompleted} onClick={() => setCompletedProjectIds((current) => { const next = new Set(current); if (next.has(groupId)) next.delete(groupId); else next.add(groupId); return next })}><ChevronDown size={13} /> Completed ({completed.length})</button>
        {showCompleted && completed.map((task) => taskRow(task))}
      </>}
      {!items.length && <p className="planner-muted">No tasks here yet.</p>}
    </>
  }

  const tasks = useMemo(() => snapshot ? activeTasks(snapshot) : [], [snapshot])
  // Priority-day history is a personal Calendar snapshot, not a Company task.
  // It has no Company scope/assignee metadata and must not leak into Company views.
  const historyOnly = useMemo(() => snapshot && workspaceView !== 'company'
    ? planningHistoryRows(snapshot.priorityHistory, snapshot.tasks, snapshot.workBlocks) : [], [snapshot, workspaceView])
  const search = tab === 'month' ? '' : taskSearch.trim().toLocaleLowerCase()
  const filteredTasks = [...tasks, ...historyOnly].filter((task) => {
    if (taskFilter !== 'all' && (taskFilter === 'done') !== (task.status === 'Done')) return false
    if (!search) return true
    const project = snapshot?.projects.find((item) => listIds(task.projectId).includes(item.id))
    return String(task.title ?? '').toLocaleLowerCase().includes(search) || String(project?.title ?? '').toLocaleLowerCase().includes(search)
  })
  const otherTasks = filteredTasks.filter((task) => task.historical !== true && !snapshot?.projects.some((project) => listIds(task.projectId).includes(project.id) && !['Archived', 'Cancelled'].includes(String(project.status ?? ''))))
  const selectedSessionMember = calendarMember === 'everyone' ? undefined : calendarMember === 'me' ? companyStatus.data?.deviceId : calendarMember
  const visibleBlocks = (snapshot?.workBlocks ?? []).filter((block) => block.calendarSyncStatus !== 'pending_delete'
    && (calendarMember === 'everyone' || block.assigneeDeviceId === selectedSessionMember))
  const calendarRangeStart = tab === 'month' ? monthStart : snapshot?.weekStart ?? ''
  const calendarRangeEnd = tab === 'month' ? monthEnd : snapshot?.weekEnd ?? ''
  const calendarTasks: EntityRecord[] = [
    ...filteredTasks.filter((task) => task.companyScope !== 'company'),
    ...companyTaskDayRows(filteredTasks.filter((task) => task.companyScope === 'company'), snapshot?.workBlocks ?? [],
      selectedSessionMember, calendarRangeStart, calendarRangeEnd)
  ]
  const tasksByDay = new Map<string, EntityRecord[]>()
  for (const task of calendarTasks) {
    const day = taskDate(task)
    if (!day) continue
    const rows = tasksByDay.get(day) ?? []
    rows.push(task)
    tasksByDay.set(day, rows)
  }
  for (const [day, rows] of tasksByDay) {
    rows.sort((left, right) => String(left.scheduledStart ?? '').localeCompare(String(right.scheduledStart ?? '')) || String(left.title).localeCompare(String(right.title)))
    tasksByDay.set(day, orderedPlanningRecords(rows, `day:${day}`))
  }
  const weekDays = snapshot ? Array.from({ length: 7 }, (_, index) => addDateKeyDays(snapshot.weekStart, index)) : []
  const weekOnly = snapshot ? orderedPlanningRecords(filteredTasks.filter((task) => {
    if (taskDate(task)) return false
    if (task.companyScope !== 'company') return String(task.plannedWeekStart ?? '') === snapshot.weekStart
    return !visibleBlocks.some((block) => { const day = planningDay(block.start); return block.taskId === task.id && Boolean(day && day >= snapshot.weekStart && day <= snapshot.weekEnd) })
  }), `week:${snapshot.weekStart}`) : []
  const backlog = orderedPlanningRecords(filteredTasks.filter((task) => !taskDate(task) && !task.plannedWeekStart), 'backlog')
  const overdue = snapshot ? filteredTasks.filter((task) => task.status !== 'Done' && taskDate(task) && taskDate(task)! < snapshot.weekStart) : []
  const weekStartDay = snapshot ? new Date(`${snapshot.weekStart}T00:00:00Z`).getUTCDay() : 1
  const monthFirstDay = new Date(`${month.start}T00:00:00Z`).getUTCDay()
  const monthGridStart = addDateKeyDays(month.start, -((monthFirstDay - weekStartDay + 7) % 7))
  const monthGridDays = Math.ceil((Math.round((Date.parse(`${month.end}T00:00:00Z`) - Date.parse(`${monthGridStart}T00:00:00Z`)) / 86_400_000) + 1) / 7) * 7
  const calendarDays = Array.from({ length: monthGridDays }, (_, index) => addDateKeyDays(monthGridStart, index))
  const monthProjects = useMemo(() => {
    // War Map and the weekly board do not render this list. Calculating every
    // project's KPI progress while opening or scrolling Map wastes a full pass
    // over task and observation evidence.
    if (tab !== 'month' || !snapshot) return []
    const context = { observations: snapshot.observations, floors: [], metrics: snapshot.metrics,
      projects: snapshot.projects, tasks: snapshot.tasks, habitLogs: [], workflowSteps: [] }
    return orderedPlanningRecords(snapshot.projects.filter((project) => {
      if (!projectVisibleInMonth(project)) return false
      const start = dateValueKey(project.startDate)
      const end = dateValueKey(project.deadline ?? project.completedAt)
      return (!start || start <= monthEnd) && (!end || end >= monthStart)
        || tasks.some((task) => listIds(task.projectId).includes(project.id) && taskDate(task) && taskDate(task)! >= monthStart && taskDate(task)! <= monthEnd)
    }), 'projects').map((project) => ({ project, progress: calculateProjectProgress(project, context) }))
  }, [snapshot, tab, monthStart, monthEnd, tasks])
  const monthProjectIds = new Set(monthProjects.map(({ project }) => project.id))
  const monthUnscheduled = snapshot ? orderedPlanningRecords(filteredTasks.filter((task) => {
    if (task.historical === true || taskDate(task)) return false
    if (task.companyScope === 'company') {
      if (visibleBlocks.some((block) => { const day = planningDay(block.start); return block.taskId === task.id && Boolean(day && day >= monthStart && day <= monthEnd) })) return false
    }
    const plannedWeek = dateValueKey(task.plannedWeekStart)
    if (plannedWeek) return plannedWeek <= monthEnd && addDateKeyDays(plannedWeek, 6) >= monthStart
    if (listIds(task.projectId).some((id) => monthProjectIds.has(id))) return true
    return monthStart <= today && today <= monthEnd
  }), 'month:unscheduled') : []
  const projectsForViews = snapshot?.projects.filter((project) => !['Archived', 'Cancelled'].includes(String(project.status ?? ''))) ?? []
  const orderedProjects = orderedPlanningRecords(projectsForViews, 'projects')
  const projectsInView = orderedProjects.filter((project) => (projectView === 'all' ? projectStage(project) !== 'completed' : projectStage(project) === projectView)
    && (!search || String(project.title).toLocaleLowerCase().includes(search) || filteredTasks.some((task) => listIds(task.projectId).includes(project.id))))
  const canReorderProjects = !selectMode
  const editorSnapshot = planner.data
  const editorAssignees = editor?.kind === 'task' && editor.record.companyScope === 'company'
    ? companyAssignees(editor.record, editorSnapshot?.projects.find((project) => project.id === editor.record.projectId)) : []
  const selectedWorkAssigneeId = editorAssignees.includes(workBlockAssigneeId) ? workBlockAssigneeId
    : editorAssignees.includes(companyStatus.data?.deviceId ?? '') ? companyStatus.data!.deviceId : editorAssignees[0] ?? ''

  return <section className="tasks-projects-planner">
    <header className="planner-header">
      <div><small>EXECUTION PLANNER</small><h1>War Map</h1><p>Plan your week and months, then see how each project and input moves your outcomes.</p></div>
      <div className="planner-header-actions">
        <button type="button" onClick={() => newTask()}><Plus size={14} /> Task</button>
        <button type="button" onClick={newProject}><Plus size={14} /> Project</button>
        <button type="button" title={`Sync this ${view} with Google Calendar`} disabled={syncing} onClick={() => void refresh(true)}><RefreshCw size={14} />{syncing ? 'Syncing Calendar' : 'Sync Calendar'}</button>
      </div>
    </header>
    <div className="planner-toolbar">
      <nav aria-label="Planner views">{(['week', 'month', 'war-map', 'backlog', 'projects', 'history'] as PlannerTab[]).map((item) => <button type="button" key={item} className={tab === item ? 'active' : ''} onClick={() => setTab(item)}>{item === 'week' ? 'This week' : item === 'month' ? 'Month' : item === 'war-map' ? 'Quarters' : item === 'backlog' ? 'Backlog' : item === 'projects' ? 'Projects' : 'MIT history'}</button>)}</nav>
      {tab === 'week' && <div className="planner-week-nav"><button aria-label="Previous week" onClick={() => setWeekDate(addDateKeyDays(snapshot?.weekStart ?? weekDate, -7))}><ChevronLeft size={14} /></button><strong>{snapshot ? `${displayDate(snapshot.weekStart)} – ${displayDate(snapshot.weekEnd)}` : 'This week'}</strong><button aria-label="Next week" onClick={() => setWeekDate(addDateKeyDays(snapshot?.weekEnd ?? weekDate, 1))}><ChevronRight size={14} /></button></div>}
    </div>
    {tab === 'month' && <div className="planner-month-tabs"><div className="planner-planning-year"><button type="button" aria-label="Previous planning year" onClick={() => changeYear(planningYear - 1)}><ChevronLeft size={13} /></button><strong>{planningYearLabel(planningYear, startMonth)}</strong><button type="button" aria-label="Next planning year" onClick={() => changeYear(planningYear + 1)}><ChevronRight size={13} /></button></div><button type="button" onClick={() => { setPlanningYearOverride(undefined); setMonthDate(today.slice(0, 7) + '-01'); setTab('month') }}>This month</button><nav aria-label="Planning months">{months.map((item, index) => <button type="button" key={item.start} className={`${month.start === item.start ? 'active ' : ''}${item.start.slice(0, 7) === today.slice(0, 7) ? 'is-current' : ''}`} aria-current={item.start.slice(0, 7) === today.slice(0, 7) ? 'date' : undefined} onClick={() => openMonth(index)}>{item.label}<small>{item.year}</small></button>)}</nav></div>}
    {tab === 'war-map' && <div className="planner-year-setting"><div className="planner-planning-year"><button type="button" aria-label="Previous planning year" onClick={() => changeYear(planningYear - 1)}><ChevronLeft size={13} /></button><strong>{planningYearLabel(planningYear, startMonth, startDay)}</strong><button type="button" aria-label="Next planning year" onClick={() => changeYear(planningYear + 1)}><ChevronRight size={13} /></button></div><details className="planner-quarter-settings"><summary>Quarter settings</summary><div><label>Q1 starts <select aria-label="Quarter start month" value={startMonth} onChange={(event) => void changeStartDate(Number(event.target.value), startDay)}>{Array.from({ length: 12 }, (_, index) => <option key={index + 1} value={index + 1}>{new Date(Date.UTC(2026, index, 1)).toLocaleString('en-US', { month: 'long', timeZone: 'UTC' })}</option>)}</select><select aria-label="Quarter start day" value={startDay} onChange={(event) => void changeStartDate(startMonth, Number(event.target.value))}>{Array.from({ length: new Date(Date.UTC(2024, startMonth, 0)).getUTCDate() }, (_, index) => <option key={index + 1} value={index + 1}>{index + 1}</option>)}</select></label><small>Repeats yearly; existing goal dates stay the same.</small></div></details></div>}
    <div className="planner-controls"><CompanyWorkspaceBar source={planner.data} view={workspaceView} onViewChange={(value) => updateView({ workspaceView: value, calendarMember: value === 'mine' ? 'me' : 'everyone' })} onRefresh={refreshCompany} />
    {['week', 'month', 'backlog', 'projects'].includes(tab) && <div className="planner-actions">{tab !== 'month' && <label className="planner-search"><span>Find</span><input type="search" aria-label="Find tasks or projects" placeholder="Tasks or projects" value={taskSearch} onChange={(event) => setTaskSearch(event.target.value)} /></label>}<div className="planner-filter" aria-label="Task status filter">{(['all', 'open', 'done'] as const).map((filter) => <button type="button" key={filter} className={taskFilter === filter ? 'active' : ''} onClick={() => setTaskFilter(filter)}>{filter === 'all' ? 'All' : filter === 'open' ? 'Open' : 'Done'}</button>)}</div>{!selectMode && <button type="button" onClick={() => { setSelectMode(true); setSelectedIds(new Set()) }}>Select tasks</button>}</div>}
    {['week', 'month'].includes(tab) && Boolean(snapshot?.workBlocks.length) && (companyMembers.data?.length ?? 0) > 1 && <div className="planner-session-filter"><label>Session times <select aria-label="Session times" value={calendarMember} onChange={(event) => setCalendarMember(event.target.value)}><option value="me">Mine</option><option value="everyone">Everyone</option>{(companyMembers.data ?? []).filter((member) => member.deviceId !== companyStatus.data?.deviceId).map((member) => <option key={member.deviceId} value={member.deviceId}>{member.deviceName}</option>)}</select></label><small>Tasks stay visible; only the shown work times change.</small></div>}
    </div>
    {selectMode && ['week', 'month', 'backlog', 'projects'].includes(tab) && <div className="planner-bulk-bar"><strong>{selectedIds.size} selected</strong><label>Project <select value={bulkProjectId} onChange={(event) => setBulkProjectId(event.target.value)}><option value="">Choose Project</option>{snapshot?.projects.map((project) => <option key={project.id} value={project.id}>{String(project.title)}</option>)}</select></label><button type="button" disabled={!selectedIds.size || !bulkProjectId || busy} onClick={() => void applyBulk({ projectId: bulkProjectId })}>Assign</button><button type="button" disabled={!selectedIds.size || busy} onClick={() => void applyBulk({ projectId: null })}>Remove Project</button><label>Date <input type="date" value={bulkDate} onChange={(event) => setBulkDate(event.target.value)} /></label><button type="button" disabled={!selectedIds.size || !bulkDate || busy} onClick={() => void applyBulk({ date: bulkDate })}>Move to date</button><button type="button" className="planner-bulk-delete" disabled={!selectedIds.size || busy} onClick={() => void deleteSelectedTasks()}>Delete selected</button><button type="button" onClick={() => { setSelectMode(false); setSelectedIds(new Set()) }}>Done selecting</button></div>}
    {error && <div className="planner-error" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError('')}><X size={12} /></button></div>}
    {!snapshot && <p className="planner-muted">Loading your planner…</p>}
    {snapshot && tab === 'week' && <div className="planner-week-content">
      {overdue.length > 0 && <section className="planner-task-group is-overdue"><header><strong>Overdue</strong><small>{overdue.length}</small></header>{overdue.map((task) => taskRow(task))}</section>}
      <section className="planner-task-group is-unscheduled"><header><strong>This week · unscheduled</strong><small>{weekOnly.length}</small><button onClick={() => newTask()}><Plus size={13} /> Add</button></header>{weekOnly.map((task) => taskRow(task, { key: `week:${snapshot.weekStart}`, items: weekOnly }))}{!weekOnly.length && <p className="planner-muted">Put tasks here before choosing a day.</p>}</section>
      <div className="planner-days">{weekDays.map((day) => {
        const items = tasksByDay.get(day) ?? []
        return <section key={day} className={`planner-task-group${day === localDateKey() ? ' is-today' : ''}`} onDragOver={(event) => event.preventDefault()} onDrop={(event) => void dropTask(event, day)}><header><strong>{displayDate(day)}</strong><small>{items.filter((task) => task.status === 'Done').length}/{items.length}</small><button aria-label={`Add task on ${displayDate(day)}`} onClick={() => newTask('', day)}><Plus size={13} /></button></header>{items.map((task) => taskRow(task, { key: `day:${day}`, items }))}{!items.length && <p className="planner-muted">No tasks</p>}</section>
      })}</div>
    </div>}
    {snapshot && tab === 'month' && <div className="planner-month-content">
      <MonthGoalStrip snapshot={snapshot} progressSnapshot={planner.data} start={month.start} end={month.end} onOpenGoal={(kind, record) => setGoalEditor({ kind, record })} members={companyMembers.data} localDeviceId={companyStatus.data?.deviceId} />
      {monthProjects.length > 0 && <section className="planner-month-projects"><header><strong>Projects this month</strong><small>{monthProjects.length} active or scheduled</small></header><div>{monthProjects.map(({ project, progress }) => {
        const expanded = expandedMonthProjectIds.has(project.id)
        const projectTasks = tasks.filter((task) => listIds(task.projectId).includes(project.id))
        const openTasks = orderedPlanningRecords(projectTasks.filter((task) => task.status !== 'Done'), `project:${project.id}`)
        const finishedTasks = projectTasks.filter((task) => task.status === 'Done')
        return <article key={project.id} className={`planner-month-project ${project.companyScope === 'company' ? 'is-company' : 'is-mine'}${expanded ? ' is-expanded' : ''}`}>
          <div className="planner-month-project-head"><button type="button" className="planner-month-project-toggle" aria-expanded={expanded} aria-label={`${expanded ? 'Hide' : 'Show'} tasks for ${String(project.title)}`} onClick={() => setExpandedMonthProjectIds((current) => { const next = new Set(current); if (expanded) next.delete(project.id); else next.add(project.id); return next })}><ChevronDown size={14} /><FolderKanban size={13} /><strong>{String(project.title)}</strong></button><button type="button" className="planner-month-project-edit" onClick={() => setEditor({ kind: 'project', record: project })}>Edit</button></div>
          <small className={`war-scope-tag ${project.companyScope === 'company' ? 'is-company' : 'is-mine'}`}>{project.companyScope === 'company' ? 'Company' : 'Mine'}</small>
          {project.companyScope === 'company' && <small className="planner-project-assignees">Assigned: {assigneeNames(project, undefined, companyMembers.data, companyStatus.data?.deviceId)}</small>}
          <small>{progress.tasksDone}/{progress.tasksTotal} tasks · {progress.kpis.length} KPIs · {Math.round(progress.completion)}%</small><span className="planner-progress-track"><i style={{ width: `${progress.completion}%` }} /></span>
          {expanded && <div className="planner-month-project-tasks"><header><strong>Tasks</strong><button type="button" onClick={() => newTask(project.id)}><Plus size={12} /> Add task</button></header>{openTasks.map((task) => taskRow(task, { key: `project:${project.id}`, items: openTasks }))}{!openTasks.length && <p className="planner-muted">No open tasks.</p>}{finishedTasks.length > 0 && <><small className="planner-month-project-finished">Finished ({finishedTasks.length})</small>{finishedTasks.map((task) => taskRow(task))}</>}</div>}
        </article>
      })}</div></section>}
      <div className="planner-month-grid">{calendarDays.map((day) => {
      const items = tasksByDay.get(day) ?? []
      return <section key={day} className={`planner-month-day${day < month.start || day > month.end ? ' is-outside' : ''}${day === localDateKey() ? ' is-today' : ''}`} onDragOver={(event) => event.preventDefault()} onDrop={(event) => void dropTask(event, day)}><header><strong>{displayDate(day)}</strong><small>{items.filter((task) => task.status === 'Done').length}/{items.length}</small><button type="button" aria-label={`Add task on ${displayDate(day)}`} onClick={() => newTask('', day)}><Plus size={12} /></button></header><div>{items.map((task) => taskRow(task, { key: `day:${day}`, items }))}</div></section>
    })}</div>
      {monthUnscheduled.length > 0 && <section className="planner-task-group planner-month-unscheduled"><header><strong>Unscheduled tasks</strong><small>{monthUnscheduled.length}</small></header>{monthUnscheduled.map((task) => taskRow(task, { key: 'month:unscheduled', items: monthUnscheduled }))}</section>}
    </div>}
    {tab === 'war-map' && <BusinessPanel sections={['macro', 'kpis', 'objectives', 'plan', 'tasks']} adds={['metric', 'goal', 'project', 'task']} />}
    {(['week', 'month', 'backlog'] as PlannerTab[]).includes(tab) && <BusinessPanel sections={['plan', 'tasks']} adds={['task']} title="Business work"
      planRange={tab === 'month' ? { start: monthStart, end: monthEnd } : tab === 'week' && snapshot ? { start: snapshot.weekStart, end: snapshot.weekEnd } : undefined} />}
    {tab === 'projects' && <BusinessPanel sections={['macro', 'objectives']} adds={['project', 'goal']} />}
    {snapshot && tab === 'war-map' && <WarMap snapshot={snapshot} progressSnapshot={planner.data} year={planningYear} startMonth={startMonth} startDay={startDay} today={today} quarterView={quarterView} onQuarterViewChange={(quarterView) => updateView({ quarterView })} onOpenGoal={(kind, record) => setGoalEditor({ kind, record })} onOpenProject={(project) => setEditor({ kind: 'project', record: project })} onSchedule={scheduleWarMapItem} noteScope={workspaceView === 'mine' ? 'personal' : 'company'} onSaveNote={saveWarMapNote} members={companyMembers.data} localDeviceId={companyStatus.data?.deviceId} />}
    {snapshot && tab === 'backlog' && <div className="planner-backlog"><section className="planner-task-group"><header><strong>Backlog</strong><small>{backlog.length}</small><button onClick={() => { newTask(); setEditor((current) => current ? { ...current, record: { ...current.record, plannedWeekStart: undefined } } : current) }}><Plus size={13} /> Add</button></header>{backlog.map((task) => taskRow(task, { key: 'backlog', items: backlog }))}{!backlog.length && <p className="planner-muted">No unscheduled backlog tasks.</p>}</section></div>}
    {snapshot && tab === 'projects' && <><nav className="planner-project-views" aria-label="Project status views">{projectViews.map(({ id, label }) => { const count = projectsForViews.filter((project) => id === 'all' ? projectStage(project) !== 'completed' : projectStage(project) === id).length; return <button type="button" key={id} className={projectView === id ? 'is-active' : ''} aria-current={projectView === id ? 'page' : undefined} onClick={() => setProjectView(id)}>{label}<small>{count}</small></button> })}</nav><div className="planner-projects-grid">{projectsInView.map((project) => {
      const progress = calculateProjectProgress(project, { observations: snapshot.observations, floors: [], metrics: snapshot.metrics, projects: snapshot.projects, tasks: snapshot.tasks, habitLogs: [], workflowSteps: [] })
      const parent = snapshot.inputGoals.find((goal) => goal.id === listIds(project.inputGoalIds)[0])
      const projectTasks = filteredTasks.filter((task) => task.historical !== true && listIds(task.projectId).includes(project.id))
      const expanded = expandedProjectId === project.id
      return <article className={`planner-project-card ${project.companyScope === 'company' ? 'is-company' : 'is-mine'}`} key={project.id} onDragOver={(event) => { if (canReorderProjects && event.dataTransfer.types.includes('application/x-planning-order')) event.preventDefault() }} onDrop={(event) => { const value = event.dataTransfer.getData('application/x-planning-order'); if (!canReorderProjects || !value) return; event.preventDefault(); event.stopPropagation(); try { const dragged = JSON.parse(value) as { kind: string; groupKey: string; id: string }; if (dragged.kind === 'project' && dragged.groupKey === 'projects') void reorderRecords('project', 'projects', orderedProjects, dragged.id, project.id) } catch { /* Ignore unrelated drags. */ } }}>
        <header>{canReorderProjects && <span className="planner-order-handle" draggable title="Drag to reorder projects" aria-label={`Reorder ${String(project.title)}`} onDragStart={(event) => { event.stopPropagation(); event.dataTransfer.setData('text/plain', project.id); event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('application/x-planning-order', JSON.stringify({ kind: 'project', groupKey: 'projects', id: project.id })) }}><GripVertical size={15} /></span>}<button type="button" className="planner-project-expand" aria-expanded={expanded} onClick={() => setExpandedProjectId(expanded ? '' : project.id)}><FolderKanban size={17} /><span><small><span className={`war-scope-tag ${project.companyScope === 'company' ? 'is-company' : 'is-mine'}`}>{project.companyScope === 'company' ? 'Company' : 'Mine'}</span>{parent ? String(parent.title) : 'Standalone project'}</small><strong>{String(project.title)}</strong>{project.companyScope === 'company' && <small className="planner-project-assignees">Assigned: {assigneeNames(project, undefined, companyMembers.data, companyStatus.data?.deviceId)}</small>}</span><span className="planner-project-summary">{progress.tasksDone}/{progress.tasksTotal} tasks<br />{progress.kpis.length} KPIs</span><ChevronDown size={15} /></button><select className="planner-project-status" aria-label={`Status for ${String(project.title)}`} value={projectStatusValue(project)} disabled={busy} onChange={(event) => void changeProjectStatus(project, event.target.value)}><option value="Active">Active</option><option value="Scheduled">Scheduled</option><option value="Backlog">Inbox</option><option value="Paused">On hold</option><option value="Done">Completed</option></select><button type="button" className="planner-project-edit" aria-label={`Edit ${String(project.title)}`} onClick={() => setEditor({ kind: 'project', record: project })}>Edit</button></header>
        <div className="planner-progress-track"><i style={{ width: `${progress.completion}%` }} /></div>
        {expanded && <div className="planner-project-detail">
          <div className="planner-project-detail-head"><span>{Math.round(progress.completion)}% complete</span><button className="planner-add-under-project" onClick={() => newTask(project.id)}><Plus size={12} /> Add task</button></div>
          <div className="planner-project-tasks">{projectTaskSections(projectTasks, project.id)}</div>
          {progress.kpis.length > 0 && <details className="planner-project-kpis"><summary>KPIs ({progress.kpis.length})</summary>{progress.kpis.map((kpi) => <div className="planner-kpi-row" key={kpi.id}><span>{String(snapshot.metrics.find((metric) => metric.id === kpi.id)?.title ?? 'KPI')}</span><b>{kpi.current.toLocaleString()}/{kpi.target.toLocaleString()}</b><div className="planner-progress-track"><i style={{ width: `${kpi.completion}%` }} /></div></div>)}</details>}
        </div>}
      </article>
    })}{projectView === 'all' && otherTasks.length > 0 && <article className="planner-other-tasks"><button type="button" className="planner-other-expand" aria-expanded={expandedProjectId === 'unassigned'} onClick={() => setExpandedProjectId(expandedProjectId === 'unassigned' ? '' : 'unassigned')}><ListTodo size={16} /><span><strong>Other tasks</strong><small>{otherTasks.filter((task) => task.status !== 'Done').length} open · Not in a project</small></span><ChevronDown size={15} /></button>{expandedProjectId === 'unassigned' && <div className="planner-project-detail"><div className="planner-project-tasks">{projectTaskSections(otherTasks, 'unassigned')}</div><button className="planner-add-under-project" onClick={() => newTask()}><Plus size={12} /> Add task</button></div>}</article>}{!projectsInView.length && !(projectView === 'all' && otherTasks.length) && <p className="planner-muted">No {projectViews.find((view) => view.id === projectView)?.label.toLowerCase()} projects.</p>}</div></>}
    {tab === 'history' && <PriorityHistoryPage />}
    {editor && editorSnapshot && <div className="planner-editor-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setEditor(null) }}><form className="planner-editor" role="dialog" aria-modal="true" aria-label={editor.kind === 'task' ? 'Task details' : 'Project details'} onKeyDown={(event) => { if (event.key === 'Escape') setEditor(null) }} onSubmit={(event) => { event.preventDefault(); void saveEditor() }}>
      <header><div><small>{editor.kind === 'task' ? 'TASK DETAILS' : 'PROJECT DETAILS'}</small><h2>{String(editor.record.title ?? '').trim() || (editor.kind === 'task' ? 'New task' : 'New project')}</h2></div><button type="button" aria-label="Close editor" onClick={() => setEditor(null)}><X size={16} /></button></header>
      <div className="planner-editor-body">
      {error && <p className="planner-error" role="alert">{error}</p>}
      <h3>Basics</h3>
      <label><span>Name</span><input autoFocus value={String(editor.record.title ?? '')} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, title: event.target.value } })} /></label>
      <h3>Ownership</h3>
      <label><span>Workspace</span><select value={editor.record.companyScope === 'company' ? 'company' : 'personal'} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, companyScope: event.target.value } })}><option value="personal">Personal</option><option value="company">Company</option></select></label>
      {editor.record.companyScope === 'company' && <div className="planner-editor-assignees"><strong>Assignees</strong>{editor.kind === 'task' && Boolean(editor.record.projectId) && <label><input type="checkbox" checked={editor.record.assigneeMode !== 'override'} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, assigneeMode: event.target.checked ? 'inherit' : 'override', assigneeDeviceIds: event.target.checked ? [] : companyAssignees(editor.record, editorSnapshot.projects.find((project) => project.id === editor.record.projectId)) } })} /> Inherit from project</label>}{(editor.kind === 'project' || editor.record.assigneeMode === 'override' || !editor.record.projectId) && <div>{(companyMembers.data ?? []).map((member) => <label key={member.deviceId}><input type="checkbox" checked={companyAssignees(editor.record).includes(member.deviceId)} onChange={(event) => { const ids = new Set(companyAssignees(editor.record)); if (event.target.checked) ids.add(member.deviceId); else ids.delete(member.deviceId); setEditor({ ...editor, record: { ...editor.record, assigneeDeviceIds: [...ids], assigneeMode: 'override' } }) }} /> {member.deviceId === companyStatus.data?.deviceId ? 'Me' : member.deviceName}</label>)}</div>}</div>}
      <h3>Planning</h3>
      {editor.kind === 'task' ? <>
        <div className="planner-editor-pair"><label><span>Project</span><select value={String(editor.record.projectId ?? '')} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, projectId: event.target.value || undefined } })}><option value="">No project</option>{editorSnapshot.projects.map((project) => <option key={project.id} value={project.id}>{String(project.title)}</option>)}</select></label><label><span>Priority</span><select value={String(editor.record.priority ?? 'secondary')} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, priority: event.target.value } })}><option value="mit">MIT</option><option value="secondary">Secondary</option><option value="delegate">Delegate / Delay</option></select></label></div>
        {editor.record.companyScope !== 'company' && <div className="planner-editor-pair"><label><span>Plan</span><select value={taskDate(editor.record) ? 'date' : editor.record.plannedWeekStart ? 'week' : 'backlog'} onChange={(event) => {
          const mode = event.target.value
          setEditor({ ...editor, record: { ...editor.record,
            plannedWeekStart: mode === 'week' ? editorSnapshot.weekStart : undefined,
            scheduledStart: mode === 'date' ? localDateKey() : undefined,
            scheduledEnd: mode === 'date' ? addDateKeyDays(localDateKey(), 1) : undefined
          } })
        }}><option value="week">This week, unscheduled</option><option value="date">Choose day</option><option value="backlog">Backlog</option></select></label><label><span>Status</span><select value={String(editor.record.status ?? 'Backlog')} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, status: event.target.value } })}><option>Backlog</option><option>Scheduled</option><option>Doing</option><option>Done</option><option>Paused</option></select></label></div>}
        {editor.record.companyScope === 'company' && <div className="planner-editor-pair"><label><span>Due date</span><input type="date" value={dateValueKey(editor.record.deadline) ?? ''} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, deadline: event.target.value || undefined } })} /></label><label><span>Status</span><select value={String(editor.record.status ?? 'Backlog')} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, status: event.target.value } })}><option>Backlog</option><option>Scheduled</option><option>Doing</option><option>Done</option><option>Paused</option></select></label></div>}
        {editor.record.companyScope !== 'company' && taskDate(editor.record) && <div className="planner-editor-pair"><label><span>Day</span><input type="date" value={taskDate(editor.record) ?? ''} onChange={(event) => {
          const day = event.target.value
          if (!day) return
          setEditor({ ...editor, record: moveTaskToDate(editor.record, day) })
        }} /></label><label><span>Time (optional)</span><input type="time" value={taskTime(editor.record)} onChange={(event) => {
          const time = event.target.value
          const day = taskDate(editor.record) ?? localDateKey()
          const start = time ? new Date(`${day}T${time}:00`).toISOString() : day
          setEditor({ ...editor, record: { ...editor.record, scheduledStart: start, scheduledEnd: time ? new Date(new Date(start).getTime() + 30 * 60_000).toISOString() : addDateKeyDays(day, 1) } })
        }} /></label></div>}
        {editor.record.companyScope === 'company' && <details className="planner-editor-advanced"><summary>Schedule work time</summary><div className="planner-editor-assignees">
          <small>Each person can have a separate work session. The task deadline and completion remain shared.</small>
          {editorSnapshot.workBlocks.filter((block) => block.taskId === editor.record.id).map((block) => <WorkBlockEditorRow key={`${block.id}:${String(block.start)}:${String(block.end)}`} block={block} memberName={companyMembers.data?.find((member) => member.deviceId === block.assigneeDeviceId)?.deviceName ?? 'Teammate'} owner={block.assigneeDeviceId === companyStatus.data?.deviceId} onChanged={() => void refresh()} onError={setError} />)}
          {editorSnapshot.tasks.some((task) => task.id === editor.record.id) && editorAssignees.length > 0 && <div className="planner-editor-pair"><label><span>Schedule for</span><select value={selectedWorkAssigneeId} onChange={(event) => setWorkBlockAssigneeId(event.target.value)}>{editorAssignees.map((id) => <option key={id} value={id}>{id === companyStatus.data?.deviceId ? 'Me' : companyMembers.data?.find((member) => member.deviceId === id)?.deviceName ?? 'Teammate'}</option>)}</select></label><label><span>Start</span><input type="datetime-local" value={workBlockStart} onChange={(event) => setWorkBlockStart(event.target.value)} /></label><label><span>End</span><input type="datetime-local" value={workBlockEnd} onChange={(event) => setWorkBlockEnd(event.target.value)} /></label><button type="button" disabled={!workBlockStart || !workBlockEnd} onClick={() => void window.transcendence.planning.saveWorkBlock({ id: crypto.randomUUID(), taskId: editor.record.id, assigneeDeviceId: selectedWorkAssigneeId, start: new Date(workBlockStart).toISOString(), end: new Date(workBlockEnd).toISOString() }).then((saved) => { setWorkBlockStart(''); setWorkBlockEnd(''); if (saved.assigneeDeviceId !== companyStatus.data?.deviceId) setCalendarMember('everyone'); void refresh() }).catch((caught) => setError(String(caught)))}>Add session</button></div>}
        </div></details>}
        {editor.record.companyScope === 'company' && <details className="planner-editor-advanced"><summary>Completion rules</summary><label><span>Who must finish?</span><select value={String(editor.record.completionMode ?? 'shared')} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, completionMode: event.target.value } })}><option value="shared">One shared result</option><option value="everyone">Everyone must finish</option></select></label></details>}
        {editor.record.calendarSyncStatus === 'conflict' && <div className="planner-conflict"><strong>{String(editor.record.calendarSyncError ?? 'Calendar changed')}</strong><button type="button" onClick={async () => { await window.transcendence.planning.resolveConflict(editor.record.id, 'local'); setEditor(null); await refresh() }}>Keep mine</button><button type="button" onClick={async () => { await window.transcendence.planning.resolveConflict(editor.record.id, 'calendar'); setEditor(null); await refresh() }}>Use Calendar</button></div>}
        {editor.record.calendarSyncError && editor.record.calendarSyncStatus !== 'conflict' && <p className="planner-muted">{String(editor.record.calendarSyncError)}</p>}
      </> : <>
        <div className="planner-editor-pair"><label><span>Status</span><select value={projectStatusValue(editor.record)} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, status: event.target.value } })}><option value="Active">Active</option><option value="Scheduled">Scheduled</option><option value="Backlog">Inbox</option><option value="Paused">On hold</option><option value="Done">Completed</option></select></label><label><span>Deadline</span><input type="date" value={dateValueKey(editor.record.deadline) ?? ''} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, deadline: event.target.value || undefined } })} /></label></div>
        <label><span>Parent Input Goal</span><select value={listIds(editor.record.inputGoalIds)[0] ?? ''} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, inputGoalIds: event.target.value ? [event.target.value] : [] } })}><option value="">Standalone</option>{editorSnapshot.inputGoals.map((goal) => <option key={goal.id} value={goal.id}>{String(goal.title)}</option>)}</select></label>
        <label><span>Area (optional; inherits from the Input Goal when blank)</span><select value={String(editor.record.areaId ?? '')} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, areaId: event.target.value || undefined } })}><option value="">Inherit from Input Goal</option>{editorSnapshot.areas.filter((area) => area.active !== false && area.status !== 'Archived').map((area) => <option key={area.id} value={area.id}>{String(area.title)}</option>)}</select></label>
        <label><span>KPI targets</span><input placeholder="Find metrics…" value={metricSearch} onChange={(event) => setMetricSearch(event.target.value)} /></label>
        <div className="planner-metric-options">{editorSnapshot.metrics.filter((metric) => String(metric.title ?? '').toLowerCase().includes(metricSearch.toLowerCase())).slice(0, 60).map((metric) => {
          const checked = listIds(editor.record.metricIds).includes(metric.id)
          const targets = editor.record.sourceTargets && typeof editor.record.sourceTargets === 'object' ? editor.record.sourceTargets as Record<string, number> : {}
          return <div key={metric.id}><label><input type="checkbox" checked={checked} onChange={(event) => {
            const ids = new Set(listIds(editor.record.metricIds))
            if (event.target.checked) ids.add(metric.id); else ids.delete(metric.id)
            setEditor({ ...editor, record: { ...editor.record, metricIds: [...ids], sourceTargets: { ...targets, [`metric:${metric.id}`]: Number(targets[`metric:${metric.id}`] ?? metric.target ?? 1) } } })
          }} />{String(metric.title)}</label>{checked && <input type="number" min="0.0001" step="any" aria-label={`${String(metric.title)} project target`} value={targets[`metric:${metric.id}`] ?? Number(metric.target ?? 1)} onChange={(event) => setEditor({ ...editor, record: { ...editor.record, sourceTargets: { ...targets, [`metric:${metric.id}`]: Number(event.target.value) } } })} />}</div>
        })}</div>
      </>}
      </div>
      <footer>{editorSnapshot.tasks.some((task) => task.id === editor.record.id) || editorSnapshot.projects.some((project) => project.id === editor.record.id) ? <button type="button" className="is-danger" disabled={saving || archiving} onClick={() => void archive()}><Trash2 size={13} /> {archiving ? 'Archiving…' : 'Archive'}</button> : <span />}<button type="button" onClick={() => setEditor(null)}>Cancel</button><button type="submit" className="is-primary" disabled={saving || archiving || !String(editor.record.title ?? '').trim()}>{saving ? 'Saving…' : 'Save'}</button></footer>
    </form></div>}
    {goalEditor && workspace.data?.databases.find((item) => item.id === (goalEditor.kind === 'outcome' ? 'db_goals' : 'db_input_goals')) && <Modal open onOpenChange={(open) => { if (!open) closeGoalEditor() }} title={`Edit ${String(goalEditor.record.title)}`}><RecordPanel key={`${goalEditor.kind}:${goalEditor.record.id}`} database={workspace.data.databases.find((item) => item.id === (goalEditor.kind === 'outcome' ? 'db_goals' : 'db_input_goals'))!} record={goalEditor.record} save={goalRecords.save} close={closeGoalEditor} /></Modal>}
  </section>
})

export default function TasksProjectsPage() {
  return <TasksProjectsPlanner />
}
import { orderedPlanningRecords, moveBefore } from '@shared/planning-order'
