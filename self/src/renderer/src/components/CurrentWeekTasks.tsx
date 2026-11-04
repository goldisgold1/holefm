import { useEffect, useMemo, useRef, useState } from 'react'
import type { DragEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Circle, GripVertical, ListChecks } from 'lucide-react'
import type { EntityRecord, PlanningWeekTasks } from '@shared/contracts'
import { companyAssignees } from '@shared/company'
import { addDateKeyDays, localDateKey } from '@shared/dates'
import { optimisticTaskCompletion, taskDoneForMember } from '@shared/current-week-tasks'
import { companyTaskDayRows, planningDay } from '@shared/planning-rows'
import { moveTaskToDate } from '@shared/planning-period'
import { moveBefore, orderedPlanningRecords } from '@shared/planning-order'
import './current-week-tasks.css'

type View = 'everyone' | 'me' | string
type Member = { deviceId: string; deviceName: string; role: string }

function weekRows(snapshot: PlanningWeekTasks, view: View, me: string) {
  const projects = new Map(snapshot.projects.map((project) => [project.id, project]))
  const member = view === 'everyone' ? undefined : view === 'me' ? me : view
  const visible = snapshot.tasks.filter((task) => {
    if (task.companyScope !== 'company') return view !== 'everyone' && view !== 'me' ? false : true
    return !member || companyAssignees(task, projects.get(String(task.projectId ?? ''))).includes(member)
  })
  const company = companyTaskDayRows(visible.filter((task) => task.companyScope === 'company'), snapshot.workBlocks,
    member, snapshot.weekStart, snapshot.weekEnd)
  const personal: EntityRecord[] = visible.filter((task) => task.companyScope !== 'company').flatMap((task) => {
    const scheduled = planningDay(task.scheduledStart)
    const due = planningDay(task.deadline)
    const day = scheduled && scheduled >= snapshot.weekStart && scheduled <= snapshot.weekEnd ? scheduled
      : due && due >= snapshot.weekStart && due <= snapshot.weekEnd ? due : undefined
    return day ? [{ ...task, plannerDisplayDay: day }] : []
  })
  return [...company, ...personal]
}

function memberName(id: string, members: Member[], me: string): string {
  return id === me ? 'Me' : members.find((member) => member.deviceId === id)?.deviceName ?? 'Teammate'
}

export function CurrentWeekTasks({ compact = false }: { compact?: boolean }) {
  const today = localDateKey()
  const queryClient = useQueryClient()
  const [view, setView] = useState<View>('everyone')
  const pendingIds = useRef(new Set<string>())
  const [savingIds, setSavingIds] = useState<Set<string>>(() => new Set())
  const [error, setError] = useState('')
  const [draggedId, setDraggedId] = useState('')
  const [dropDay, setDropDay] = useState('')
  const week = useQuery({ queryKey: ['planning', 'week-tasks', today], queryFn: () => window.transcendence.planning.weekTasks(today), staleTime: 30_000 })
  const status = useQuery({ queryKey: ['company', 'status'], queryFn: () => window.transcendence.company.status(), staleTime: 60_000 })
  const members = useQuery({ queryKey: ['company', 'members'], queryFn: () => window.transcendence.company.members(), staleTime: 60_000 })
  const me = status.data?.deviceId ?? ''
  const people = members.data ?? []
  const rows = useMemo(() => week.data ? weekRows(week.data, view, me) : [], [week.data, view, me])
  const byDay = useMemo(() => {
    const days = new Map<string, EntityRecord[]>()
    if (!week.data) return days
    for (let index = 0; index < 7; index++) days.set(addDateKeyDays(week.data.weekStart, index), [])
    for (const task of rows) {
      const day = planningDay(task.plannerDisplayDay)
      if (day && day >= week.data.weekStart && day <= week.data.weekEnd) {
        const group = days.get(day) ?? []
        group.push(task)
        days.set(day, group)
      }
    }
    return new Map([...days].map(([day, tasks]) => [day, orderedPlanningRecords(tasks, `day:${day}`)]))
  }, [rows, week.data])
  const doneCount = rows.filter((task) => view === 'everyone' ? task.status === 'Done'
    : taskDoneForMember(task, view === 'me' ? me : view)).length
  const projects = useMemo(() => new Map((week.data?.projects ?? []).map((project) => [project.id, project])), [week.data?.projects])

  useEffect(() => {
    const refresh = () => { void queryClient.invalidateQueries({ queryKey: ['planning', 'week-tasks'] }) }
    const offPlanning = window.transcendence.planning.onChanged(refresh)
    const offCompany = window.transcendence.company.onDataChanged(refresh)
    const offMembers = window.transcendence.company.onChanged(() => {
      void queryClient.invalidateQueries({ queryKey: ['company', 'members'] })
      void queryClient.invalidateQueries({ queryKey: ['company', 'status'] })
    })
    return () => { offPlanning(); offCompany(); offMembers() }
  }, [queryClient])

  async function toggle(task: EntityRecord): Promise<void> {
    const project = projects.get(String(task.projectId ?? ''))
    if (task.companyScope === 'company' && (!me || !companyAssignees(task, project).includes(me))) return
    if (pendingIds.current.has(task.id)) return
    const original = week.data?.tasks.find((item) => item.id === task.id)
    if (!original) return
    const queryKey = ['planning', 'week-tasks', today]
    const before = queryClient.getQueryData<PlanningWeekTasks>(queryKey)
    const completedHere = taskDoneForMember(original, me)
    pendingIds.current.add(task.id)
    setSavingIds(new Set(pendingIds.current))
    setError('')
    queryClient.setQueryData<PlanningWeekTasks>(queryKey, (current) => current && {
      ...current, tasks: current.tasks.map((item) => item.id === task.id ? optimisticTaskCompletion(item, me, project) : item)
    })
    try {
      const saved = await window.transcendence.planning.saveTask({ id: original.id, status: completedHere ? 'Scheduled' : 'Done' })
      queryClient.setQueryData<PlanningWeekTasks>(queryKey, (current) => current && {
        ...current, tasks: current.tasks.map((item) => item.id === saved.id ? saved : item)
      })
      await queryClient.invalidateQueries({ queryKey: ['planning', 'week-tasks'] })
    } catch (caught) {
      const previousTask = before?.tasks.find((item) => item.id === task.id)
      if (previousTask) queryClient.setQueryData<PlanningWeekTasks>(queryKey, (current) => current && {
        ...current, tasks: current.tasks.map((item) => item.id === task.id ? previousTask : item)
      })
      setError(caught instanceof Error ? caught.message : 'Could not update task.')
    } finally {
      pendingIds.current.delete(task.id)
      setSavingIds(new Set(pendingIds.current))
    }
  }

  async function reorderDay(id: string, day: string, targetId?: string): Promise<void> {
    const tasks = byDay.get(day) ?? []
    if (id === targetId) return
    const ids = moveBefore(tasks.map((task) => task.id), id, targetId)
    if (ids.join() === tasks.map((task) => task.id).join()) return
    pendingIds.current.add(id)
    setSavingIds(new Set(pendingIds.current))
    setError('')
    try {
      await window.transcendence.planning.reorder('db_tasks', `day:${day}`, ids)
      await queryClient.invalidateQueries({ queryKey: ['planning'] })
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not reorder tasks.')
    } finally {
      pendingIds.current.delete(id)
      setSavingIds(new Set(pendingIds.current))
    }
  }

  async function moveTask(event: DragEvent, day: string, targetId?: string): Promise<void> {
    event.preventDefault()
    const id = event.dataTransfer.getData('application/x-current-week-task') || event.dataTransfer.getData('text/plain')
    setDraggedId('')
    setDropDay('')
    const row = rows.find((task) => task.id === id)
    const original = week.data?.tasks.find((task) => task.id === id)
    if (!row || !original || pendingIds.current.has(id)) return
    if (planningDay(row.plannerDisplayDay) === day) { await reorderDay(id, day, targetId); return }
    const queryKey = ['planning', 'week-tasks', today]
    const block = row.workBlockId ? week.data?.workBlocks.find((item) => item.id === row.workBlockId) : undefined
    const moved = block ? moveTaskToDate({ id: block.id, scheduledStart: block.start, scheduledEnd: block.end }, day) : undefined
    const movedTask = original.companyScope === 'company' ? { ...original, deadline: day } : moveTaskToDate(original, day)
    const originalBlocks = week.data?.workBlocks.filter((item) => item.taskId === id) ?? []
    pendingIds.current.add(id)
    setSavingIds(new Set(pendingIds.current))
    setError('')
    queryClient.setQueryData<PlanningWeekTasks>(queryKey, (current) => current && {
      ...current,
      tasks: block ? current.tasks : current.tasks.map((item) => item.id === id ? movedTask : item),
      workBlocks: current.workBlocks.map((item) => block && item.id === block.id
        ? { ...item, start: moved!.scheduledStart, end: moved!.scheduledEnd }
        : !block && item.taskId === id && item.autoAllDay === true
          ? { ...item, start: day, end: addDateKeyDays(day, 1) } : item)
    })
    try {
      if (block) await window.transcendence.planning.saveWorkBlock({ ...block, start: moved!.scheduledStart, end: moved!.scheduledEnd })
      else await window.transcendence.planning.batchUpdateTasks({ ids: [id], date: day })
      const ids = moveBefore((byDay.get(day) ?? []).map((task) => task.id), id, targetId)
      await window.transcendence.planning.reorder('db_tasks', `day:${day}`, ids)
      await queryClient.invalidateQueries({ queryKey: ['planning'] })
    } catch (caught) {
      queryClient.setQueryData<PlanningWeekTasks>(queryKey, (current) => current && {
        ...current, tasks: current.tasks.map((item) => item.id === id ? original : item),
        workBlocks: current.workBlocks.map((item) => originalBlocks.find((before) => before.id === item.id) ?? item)
      })
      setError(caught instanceof Error ? caught.message : 'Could not move task.')
    } finally {
      pendingIds.current.delete(id)
      setSavingIds(new Set(pendingIds.current))
    }
  }

  function taskCard(task: EntityRecord) {
    const project = projects.get(String(task.projectId ?? ''))
    const assignees = task.companyScope === 'company' ? companyAssignees(task, project) : []
    const selectedMember = view === 'everyone' || view === 'me' ? me : view
    const canComplete = (view === 'everyone' || view === 'me' || view === me)
      && (task.companyScope !== 'company' || Boolean(me && assignees.includes(me)))
    const displayedDone = taskDoneForMember(task, selectedMember)
    const sessions = (Array.isArray(task.plannerSessions) ? task.plannerSessions as EntityRecord[] :
      week.data?.workBlocks.filter((block) => block.taskId === task.id && (!view || view === 'everyone' || block.assigneeDeviceId === (view === 'me' ? me : view))) ?? [])
      .filter((block) => { const day = planningDay(block.start); return Boolean(day && week.data && day >= week.data.weekStart && day <= week.data.weekEnd) })
    const completion = task.companyScope !== 'company' ? null : task.completionMode === 'everyone'
      ? <span className="current-week-people">{assignees.map((id) => <span key={id} className={taskDoneForMember(task, id) ? 'is-done' : ''}>{memberName(id, people, me)} {taskDoneForMember(task, id) ? '✓' : '○'}</span>)}</span>
      : <span className="current-week-people">{task.status === 'Done'
          ? `Done${task.companyCompletedByDeviceId ? ` by ${memberName(String(task.companyCompletedByDeviceId), people, me)}` : ''}`
          : `Assigned: ${assignees.map((id) => memberName(id, people, me)).join(', ') || 'Unassigned'}`}</span>
    return <article className={`current-week-task${displayedDone ? ' is-done' : ''}${task.companyScope === 'company' ? ' is-company' : ''}${draggedId === task.id ? ' is-dragging' : ''}`} key={task.id} data-task-id={task.id}
      draggable={!savingIds.has(task.id)} onDragStart={(event) => {
        event.dataTransfer.effectAllowed = 'move'
        event.dataTransfer.setData('application/x-current-week-task', task.id)
        event.dataTransfer.setData('text/plain', task.id)
        setDraggedId(task.id)
      }} onDragEnd={() => { setDraggedId(''); setDropDay('') }}
      onDragOver={(event) => { if (event.dataTransfer.types.includes('application/x-current-week-task')) event.preventDefault() }}
      onDrop={(event) => { if (event.dataTransfer.types.includes('application/x-current-week-task')) { event.stopPropagation(); void moveTask(event, String(task.plannerDisplayDay), task.id) } }}>
      <button type="button" className="current-week-check" draggable={false} disabled={!canComplete || savingIds.has(task.id)} aria-pressed={displayedDone} aria-label={`${displayedDone ? 'Reopen' : 'Complete'} ${String(task.title)}`} title={canComplete ? 'Mark your completion' : 'Teammate completion is read-only'} onClick={() => void toggle(task)}>{displayedDone ? <Check size={13} /> : <Circle size={13} />}</button>
      <div className="current-week-task-copy"><strong title={String(task.title ?? '')}>{String(task.title ?? 'Untitled task')}</strong><small title={project ? String(project.title) : undefined}><span className={task.companyScope === 'company' ? 'is-company' : 'is-mine'}>{task.companyScope === 'company' ? 'Company' : 'Mine'}</span>{project ? ` · ${String(project.title)}` : ''}</small>{completion}{sessions.length > 0 && <span className="current-week-sessions">{sessions.slice(0, 2).map((block) => <span key={block.id}>{memberName(String(block.assigneeDeviceId), people, me)} · {block.autoAllDay === true ? 'All day' : new Date(String(block.start)).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}</span>)}{sessions.length > 2 && <span>+{sessions.length - 2} sessions</span>}</span>}<span className={`current-week-priority is-${String(task.priority ?? 'secondary')}`}>{String(task.priority ?? 'secondary')}</span></div>
      <GripVertical className="current-week-drag-handle" size={10} aria-hidden="true" />
    </article>
  }

  const teammateChoices = people.filter((person) => person.deviceId !== me)
  return <section className={`current-week-panel${compact ? ' is-compact' : ''}`} aria-label="Current week tasks">
    <header className="current-week-header"><div><ListChecks size={compact ? 12 : 16} /><strong>This week's tasks</strong><small>{week.data ? `${doneCount}/${rows.length} done` : 'Loading'}</small></div><div className="current-week-views" role="group" aria-label="Whose tasks to show"><button type="button" aria-pressed={view === 'everyone'} onClick={() => setView('everyone')}>Everyone</button><button type="button" aria-pressed={view === 'me'} onClick={() => setView('me')}>Me</button>{teammateChoices.map((person) => <button type="button" key={person.deviceId} aria-pressed={view === person.deviceId} onClick={() => setView(person.deviceId)}>{person.deviceName}</button>)}</div></header>
    {error && <p className="current-week-error" role="alert">{error}</p>}
    {week.isError && <p className="current-week-error" role="alert">Could not load this week's tasks.</p>}
    {week.data && <div className="current-week-days">{[...byDay].map(([day, tasks]) => <section className={`current-week-day${day === today ? ' is-today' : ''}${dropDay === day ? ' is-drop-target' : ''}`} key={day} data-date={day}
      onDragOver={(event) => { if (event.dataTransfer.types.includes('application/x-current-week-task') || event.dataTransfer.types.includes('text/plain')) { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; if (dropDay !== day) setDropDay(day) } }}
      onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDropDay('') }} onDrop={(event) => void moveTask(event, day)}>
      <header><strong>{new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}</strong><small>{tasks.length}</small></header>
      <div className="current-week-day-tasks">{tasks.map(taskCard)}{!tasks.length && <p className="current-week-empty">No tasks</p>}</div>
    </section>)}</div>}
  </section>
}
