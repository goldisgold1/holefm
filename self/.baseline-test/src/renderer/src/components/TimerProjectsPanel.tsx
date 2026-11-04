import { useMemo, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, ChevronDown, Circle, FolderKanban, Plus, X } from 'lucide-react'
import type { EntityRecord, PlanningSnapshot } from '@shared/contracts'
import { timerProjectGroups, timerTaskDone, type TimerProjectGroup } from '@shared/timer-projects'
import { projectStage, projectStatusValue } from '@shared/project-workflow'
import { assigneeNames } from '../company-assignees'
import { moveBefore } from '@shared/planning-order'

type Member = { deviceId: string; deviceName: string }

function taskDoneForDevice(task: EntityRecord, localDeviceId?: string): boolean {
  return timerTaskDone(task) || task.companyScope === 'company' && task.completionMode === 'everyone'
    && Boolean(localDeviceId) && Array.isArray(task.completedByDeviceIds) && task.completedByDeviceIds.includes(localDeviceId)
}

function TaskRow({ task, project, members, localDeviceId, selected, busy, onToggle, onSelect, onOpen, onReorder }: {
  task: EntityRecord; project?: EntityRecord; members?: Member[]; localDeviceId?: string; selected: boolean; busy: boolean
  onToggle: () => void; onSelect: () => void; onOpen: () => void; onReorder: (id: string) => void
}) {
  const done = taskDoneForDevice(task, localDeviceId)
  return <article className={`hud-timer-project-task${done ? ' is-done' : ''}${selected ? ' is-selected' : ''}${task.companyScope === 'company' ? ' is-company' : ''}`} draggable={!busy} title="Drag to reorder tasks" onDragStart={(event) => { event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData(`application/x-project-${project?.id}`, task.id) }} onDragOver={(event) => { if (event.dataTransfer.types.includes(`application/x-project-${project?.id}`)) event.preventDefault() }} onDrop={(event) => { const id = event.dataTransfer.getData(`application/x-project-${project?.id}`); if (id && id !== task.id) { event.preventDefault(); event.stopPropagation(); onReorder(id) } }}>
    <button type="button" className="hud-timer-project-check" aria-label={`${done ? 'Reopen' : 'Complete'} ${String(task.title)}`} disabled={busy} onClick={onToggle}>{done ? <Check size={12} /> : <Circle size={12} />}</button>
    <button type="button" className="hud-timer-project-task-copy" onClick={onOpen} title={`Edit ${String(task.title)}`}><strong>{String(task.title ?? 'Untitled task')}</strong><small>{task.companyScope === 'company' ? 'Company · ' : ''}{done ? 'Completed' : String(task.status ?? 'Open')}{task.companyScope === 'company' ? ` · ${assigneeNames(task, project, members, localDeviceId)}` : ''}</small></button>
    <button type="button" className="hud-timer-project-work" disabled={busy} aria-label={`Work on ${String(task.title)}`} onClick={onSelect}>{selected ? 'Working' : 'Work on this'}</button>
  </article>
}

function ProjectRow({ group, expanded, completedOpen, adding, draft, busy, selectedTaskId, members, localDeviceId, onToggle, onToggleCompleted, onStartAdd, onDraft, onAdd, onCancelAdd, onToggleTask, onSelectTask, onOpenTask, onStatusChange, onReorder }: {
  group: TimerProjectGroup; expanded: boolean; completedOpen: boolean; adding: boolean; draft: string; busy: boolean; selectedTaskId?: string
  members?: Member[]; localDeviceId?: string; onToggle: () => void; onToggleCompleted: () => void; onStartAdd: () => void
  onDraft: (value: string) => void; onAdd: (event: FormEvent<HTMLFormElement>) => void; onCancelAdd: () => void
  onToggleTask: (task: EntityRecord) => void; onSelectTask: (task: EntityRecord) => void; onOpenTask: (task: EntityRecord) => void; onStatusChange: (status: string) => void
  onReorder: (id: string, target: string) => void
}) {
  const company = group.project?.companyScope === 'company'
  const open = group.tasks.filter((task) => !taskDoneForDevice(task, localDeviceId))
  const completed = group.tasks.filter((task) => taskDoneForDevice(task, localDeviceId))
  const row = (task: EntityRecord) => <TaskRow key={task.id} task={task} project={group.project} members={members} localDeviceId={localDeviceId} selected={selectedTaskId === task.id} busy={busy} onToggle={() => onToggleTask(task)} onSelect={() => onSelectTask(task)} onOpen={() => onOpenTask(task)} onReorder={(id) => onReorder(id, task.id)} />
  return <section className={`hud-timer-project-group${company ? ' is-company' : ''}`}>
    <button type="button" className="hud-timer-project-toggle" aria-expanded={expanded} onClick={onToggle}>
      <FolderKanban size={13} /><span><strong>{group.title}</strong><small>{company ? 'Company · ' : ''}{completed.length}/{group.tasks.length} tasks done{company ? ` · ${assigneeNames(group.project!, undefined, members, localDeviceId)}` : ''}</small></span><ChevronDown size={12} />
    </button>
    {expanded && <div className="hud-timer-project-task-list">
      <label className="hud-timer-project-status">Status <select aria-label={`Status for ${group.title}`} value={projectStatusValue(group.project!)} disabled={busy} onChange={(event) => onStatusChange(event.target.value)}><option value="Active">Active</option><option value="Scheduled">Scheduled</option><option value="Backlog">Inbox</option><option value="Paused">On hold</option><option value="Done">Completed</option></select></label>
      {open.map(row)}
      {completed.length > 0 && <><button type="button" className="hud-timer-project-completed" aria-expanded={completedOpen} onClick={onToggleCompleted}><ChevronDown size={11} /> Completed ({completed.length})</button>{completedOpen && completed.map(row)}</>}
      {!group.tasks.length && <p>No tasks here yet.</p>}
      {adding ? <form className="hud-timer-project-add" onSubmit={onAdd}><input autoFocus aria-label={`New task in ${group.title}`} placeholder="Task name" value={draft} maxLength={200} onChange={(event) => onDraft(event.target.value)} /><button type="submit" disabled={busy || !draft.trim()}>Add</button><button type="button" aria-label="Cancel new task" onClick={onCancelAdd}><X size={11} /></button></form>
        : <button type="button" className="hud-timer-project-add-trigger" onClick={onStartAdd}><Plus size={11} /> Add task</button>}
    </div>}
  </section>
}

export function TimerProjectsPanel({ snapshot, loading, selectedTaskId, onSelectTask, onOpenTask, onClose }: {
  snapshot?: PlanningSnapshot; loading: boolean; selectedTaskId?: string
  onSelectTask: (task: EntityRecord) => void; onOpenTask: (task: EntityRecord) => void; onClose: () => void
}) {
  const groups = useMemo(() => snapshot ? timerProjectGroups(snapshot.projects, snapshot.tasks).filter((group) => group.project && projectStage(group.project) === 'active') : [], [snapshot])
  const [expandedId, setExpandedId] = useState(() => { try { return localStorage.getItem('timer-projects-expanded-v1') ?? '' } catch { return '' } })
  const [completedIds, setCompletedIds] = useState<Set<string>>(() => new Set())
  const [addingId, setAddingId] = useState('')
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const queryClient = useQueryClient()
  const activeId = groups.some((group) => group.id === expandedId) ? expandedId : expandedId === 'none' ? '' : groups[0]?.id ?? ''
  const hasCompany = groups.some((group) => group.project?.companyScope === 'company' || group.tasks.some((task) => task.companyScope === 'company'))
  const members = useQuery({ queryKey: ['company', 'members'], queryFn: () => window.transcendence.company.members(), enabled: hasCompany, staleTime: 60_000 })
  const status = useQuery({ queryKey: ['company', 'status'], queryFn: () => window.transcendence.company.status(), enabled: hasCompany, staleTime: 60_000 })
  function toggleGroup(id: string): void {
    const next = activeId === id ? 'none' : id
    setExpandedId(next)
    try { localStorage.setItem('timer-projects-expanded-v1', next) } catch { /* Keep the current view usable. */ }
  }
  async function toggleTask(task: EntityRecord): Promise<void> {
    if (busy) return
    const completedHere = task.companyScope === 'company' && task.completionMode === 'everyone'
      && Array.isArray(task.completedByDeviceIds) && task.completedByDeviceIds.includes(status.data?.deviceId)
    setBusy(true)
    setError('')
    try {
      await window.transcendence.planning.saveTask({ id: task.id, status: completedHere || timerTaskDone(task) ? 'Scheduled' : 'Done' })
      await queryClient.invalidateQueries({ queryKey: ['planning'] })
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not update task.') }
    finally { setBusy(false) }
  }
  async function reorderTasks(group: TimerProjectGroup, id: string, target: string): Promise<void> {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await window.transcendence.planning.reorder('db_tasks', `project:${group.id}`, moveBefore(group.tasks.map((task) => task.id), id, target))
      await queryClient.invalidateQueries({ queryKey: ['planning'] })
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not reorder tasks.') }
    finally { setBusy(false) }
  }
  async function changeProjectStatus(project: EntityRecord, status: string): Promise<void> {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await window.transcendence.planning.saveProject({ ...project, status })
      await queryClient.invalidateQueries({ queryKey: ['planning'] })
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not update project status.') }
    finally { setBusy(false) }
  }
  async function addTask(event: FormEvent<HTMLFormElement>, group: TimerProjectGroup): Promise<void> {
    event.preventDefault()
    const title = draft.trim()
    if (!title || busy) return
    setBusy(true)
    setError('')
    try {
      const id = crypto.randomUUID()
      const company = group.project?.companyScope === 'company'
      await window.transcendence.planning.saveTask({ id, title, projectId: group.project?.id, status: 'Backlog', priority: 'secondary', companyScope: 'personal', ...(company ? { assigneeMode: 'inherit', assigneeDeviceIds: [], completionMode: 'shared' } : {}) })
      if (company) await window.transcendence.company.share('db_tasks', id)
      setAddingId('')
      setDraft('')
      await queryClient.invalidateQueries({ queryKey: ['planning'] })
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not add task.') }
    finally { setBusy(false) }
  }
  return <section className="hud-timer-projects-panel" role="dialog" aria-label="Projects and tasks">
    <header><div><FolderKanban size={13} /><strong>Projects & tasks</strong></div><small>{groups.length} projects</small><button type="button" aria-label="Close projects" onClick={onClose}><X size={11} /></button></header>
    {error && <p className="hud-timer-project-error" role="alert">{error}</p>}
    <div className="hud-timer-projects-list">
      {groups.map((group) => <ProjectRow key={group.id} group={group} expanded={activeId === group.id} completedOpen={completedIds.has(group.id)} adding={addingId === group.id} draft={draft} busy={busy} selectedTaskId={selectedTaskId} members={members.data} localDeviceId={status.data?.deviceId} onToggle={() => toggleGroup(group.id)} onToggleCompleted={() => setCompletedIds((current) => { const next = new Set(current); if (next.has(group.id)) next.delete(group.id); else next.add(group.id); return next })} onStartAdd={() => { setAddingId(group.id); setDraft('') }} onDraft={setDraft} onAdd={(event) => void addTask(event, group)} onCancelAdd={() => setAddingId('')} onToggleTask={(task) => void toggleTask(task)} onSelectTask={onSelectTask} onOpenTask={onOpenTask} onStatusChange={(nextStatus) => void changeProjectStatus(group.project!, nextStatus)} onReorder={(id, target) => void reorderTasks(group, id, target)} />)}
      {!groups.length && <p className="hud-timer-projects-empty">{loading ? 'Loading projects…' : 'No active projects.'}</p>}
    </div>
  </section>
}
