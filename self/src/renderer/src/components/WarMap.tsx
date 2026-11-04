/* eslint-disable react-refresh/only-export-components */
import { useMemo, useState } from 'react'
import type { EntityRecord, PlanningSnapshot } from '@shared/contracts'
import { dateValueKey, localDateKey } from '@shared/dates'
import { calculateHudInputGoalCompletion, calculateProjectProgress, inputGoalMetricProgress } from '@shared/hud'
import { calculateOutcomeMetricProgress, formatOutcomeMetricAmount, formatOutcomeMetricPercent, type OutcomeMetricProgress } from '@shared/outcome-metric'
import { goalOverlaps, goalRange, periodMonthInPlanningYear, planningYearForDate, planningYearLabel, quarterInPlanningYear } from '@shared/planning-period'
import { assigneeNames, type CompanyMemberName } from '../company-assignees'

type GoalKind = 'outcome' | 'input'
type WarMapItemKind = GoalKind | 'project'
type WarMapProps = {
  snapshot: PlanningSnapshot
  progressSnapshot?: PlanningSnapshot
  year: number
  startMonth: number
  startDay: number
  today: string
  quarterView: 'all' | 'current'
  onQuarterViewChange: (view: 'all' | 'current') => void
  onOpenGoal: (kind: GoalKind, record: EntityRecord) => void
  onOpenProject: (record: EntityRecord) => void
  onSchedule: (kind: WarMapItemKind, record: EntityRecord, start: string, end: string, period: 'month' | 'quarter', periodIndex: number) => Promise<void>
  noteScope: 'personal' | 'company'
  onSaveNote: (record: EntityRecord) => Promise<void>
  members?: CompanyMemberName[]
  localDeviceId?: string
}

function ids(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : value ? [String(value)] : []
}

function visible(record: EntityRecord): boolean {
  return !['Archived', 'Cancelled'].includes(String(record.status ?? ''))
}

function projectStart(project: EntityRecord, snapshot: PlanningSnapshot): string | undefined {
  const explicit = dateValueKey(project.startDate)
  if (explicit) return explicit
  const taskDates = snapshot.tasks.filter((task) => ids(task.projectId).includes(project.id))
    .map((task) => dateValueKey(task.scheduledStart ?? task.deadline))
    .filter((date): date is string => Boolean(date))
  const linkedInputDates = snapshot.inputGoals.filter((input) => ids(project.inputGoalIds).includes(input.id))
    .map((input) => goalRange(input).start ?? goalRange(input).end)
    .filter((date): date is string => Boolean(date))
  return [...taskDates, ...linkedInputDates].sort()[0] ?? dateValueKey(project.deadline ?? project.completedAt)
}

function scopeClass(record: EntityRecord): string { return record.companyScope === 'company' ? 'is-company' : 'is-mine' }
function ScopeTag({ record }: { record: EntityRecord }) {
  return <span className={`war-scope-tag ${scopeClass(record)}`}>{record.companyScope === 'company' ? 'Company' : 'Mine'}</span>
}

function CompanyAssignees({ record, members, localDeviceId }: { record: EntityRecord; members?: CompanyMemberName[]; localDeviceId?: string }) {
  return record.companyScope === 'company' ? <small className="war-assignees">Assigned: {assigneeNames(record, undefined, members, localDeviceId)}</small> : null
}

function GoalProgress({ value, label }: { value: number; label?: string }) {
  return <div className="war-goal-progress"><span><i style={{ width: `${Math.max(0, Math.min(100, value))}%` }} /></span><small>{label ? `${label} · ` : ''}{formatOutcomeMetricPercent(value)}</small></div>
}

function OutputMetricDisplay({ goal, progress }: { goal: EntityRecord; progress?: OutcomeMetricProgress }) {
  if (!ids(goal.metricId).length) return null
  if (!progress) return <small className="war-output-metric-unavailable">Linked metric unavailable. Choose a Company metric for a Company goal.</small>
  const windowLabel = progress.window === 'current_month' ? 'This month' : progress.window === 'goal_period' ? 'Goal period' : 'Latest reading'
  const start = dateValueKey(goal.startDate)
  const beforeGoal = progress.current === null && start && start > localDateKey()
  const emptyLabel = beforeGoal
    ? `Goal starts ${new Date(`${start}T00:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}; earlier entries don't count`
    : 'No readings in this goal period'
  return <div className="war-output-metric"><small>{progress.metricName} · {windowLabel}</small><strong>{progress.current === null ? emptyLabel : formatOutcomeMetricAmount(progress.current, progress)}{progress.current !== null && progress.target !== null ? ` / ${formatOutcomeMetricAmount(progress.target, progress)}` : ''}</strong><GoalProgress value={progress.completion ?? 0} label={progress.completion === null ? beforeGoal ? 'Not started' : 'Waiting for in-period data' : undefined} /></div>
}

function QuarterTimeline({ start, end, today }: { start: string; end: string; today: string }) {
  const day = 86_400_000
  const startMs = Date.parse(`${start}T12:00:00Z`)
  const endMs = Date.parse(`${end}T12:00:00Z`)
  const todayMs = Date.parse(`${today}T12:00:00Z`)
  if (todayMs < startMs) return null
  if (todayMs > endMs) return <div className="war-quarter-past">Past</div>
  const totalDays = Math.round((endMs - startMs) / day) + 1
  const elapsedDays = Math.max(0, Math.min(totalDays, Math.round((todayMs - startMs) / day) + 1))
  const daysLeft = Math.max(0, Math.round((endMs - todayMs) / day) + 1)
  const label = daysLeft === 1 ? 'Ends today' : `${daysLeft} days left`
  const endLabel = new Date(`${end}T12:00:00Z`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' })
  const percent = totalDays ? Math.round(elapsedDays / totalDays * 100) : 0
  return <div className="war-quarter-timeline"><div><strong>{label}</strong><small>Ends {endLabel} · {percent}% through</small></div><span role="progressbar" aria-label={`Quarter progress, ends ${endLabel}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}><i style={{ width: `${percent}%` }} /></span></div>
}

function periodLabel(goal: EntityRecord): string {
  const range = goalRange(goal)
  const dates = [range.start, range.end].filter(Boolean).join(' – ')
  const kind = goal.planningPeriodKind === 'quarter' ? 'Quarter' : goal.planningPeriodKind === 'month' ? 'Month' : 'Dates'
  return dates ? `${kind} · ${dates}` : 'Choose a date'
}

export function useWarMapGoals(snapshot: PlanningSnapshot, withProjects = false, withInputMetrics = withProjects) {
  return useMemo(() => {
    const context = { observations: snapshot.observations, floors: [], metrics: snapshot.metrics, projects: snapshot.projects, tasks: snapshot.tasks, habitLogs: [], workflowSteps: [] }
    const inputProgress = new Map(snapshot.inputGoals.map((input) => [input.id, input.status === 'Done' ? 100 : calculateHudInputGoalCompletion(input, context)]))
    const projectProgress = withProjects ? new Map(snapshot.projects.map((project) => [project.id, calculateProjectProgress(project, context)])) : new Map<string, ReturnType<typeof calculateProjectProgress>>()
    const inputMetrics = withInputMetrics ? new Map(snapshot.inputGoals.map((input) => [input.id, inputGoalMetricProgress(input, context)])) : new Map<string, ReturnType<typeof inputGoalMetricProgress>>()
    const outputMetrics = new Map(snapshot.outcomeGoals.flatMap((goal) => {
      const metric = snapshot.metrics.find((item) => item.id === ids(goal.metricId)[0])
      return metric && (goal.companyScope !== 'company' || metric.companyScope === 'company')
        ? [[goal.id, calculateOutcomeMetricProgress(goal, metric, snapshot.observations)] as const] : []
    }))
    return { inputProgress, projectProgress, inputMetrics, outputMetrics }
  }, [snapshot, withProjects, withInputMetrics])
}

export function MonthGoalStrip({ snapshot, progressSnapshot, start, end, onOpenGoal, members, localDeviceId }: Pick<WarMapProps, 'snapshot' | 'progressSnapshot' | 'onOpenGoal' | 'members' | 'localDeviceId'> & { start: string; end: string }) {
  const progress = useWarMapGoals(progressSnapshot ?? snapshot, false, true)
  const outputs = snapshot.outcomeGoals.filter((goal) => visible(goal) && goal.planningPeriodKind !== 'quarter' && goalOverlaps(goal, start, end))
  const inputs = snapshot.inputGoals.filter((goal) => visible(goal) && goalOverlaps(goal, start, end))
  return <section className="war-month-strip"><header><strong>Goals in this month</strong><small>{outputs.length} Output · {inputs.length} Input</small></header>
    <div>{outputs.map((goal) => <button type="button" key={goal.id} className={`war-month-goal ${scopeClass(goal)}${goal.status === 'Done' ? ' is-done' : ''}`} onClick={() => onOpenGoal('outcome', goal)}><small><ScopeTag record={goal} /> OUTPUT · {periodLabel(goal)}</small><strong>{String(goal.title)}</strong><CompanyAssignees record={goal} members={members} localDeviceId={localDeviceId} /><OutputMetricDisplay goal={goal} progress={progress.outputMetrics.get(goal.id)} /></button>)}
    {inputs.map((goal) => <button type="button" key={goal.id} className={`war-month-goal ${scopeClass(goal)}${goal.status === 'Done' ? ' is-done' : ''}`} onClick={() => onOpenGoal('input', goal)}><small><ScopeTag record={goal} /> INPUT · {periodLabel(goal)}</small><strong>{String(goal.title)}</strong><CompanyAssignees record={goal} members={members} localDeviceId={localDeviceId} />{!!progress.inputMetrics.get(goal.id)?.length && <span className="war-metric-targets">{progress.inputMetrics.get(goal.id)?.map((metric) => <span key={metric.id}>{metric.title} <b>{metric.current.toLocaleString(undefined, { maximumFractionDigits: 2 })}/{metric.target.toLocaleString(undefined, { maximumFractionDigits: 2 })}{metric.unit ? ` ${metric.unit}` : ''}</b></span>)}</span>}<GoalProgress value={progress.inputProgress.get(goal.id) ?? 0} /></button>)}
    {!outputs.length && !inputs.length && <p className="planner-muted">No goals dated for this month yet.</p>}</div>
  </section>
}

function WarMapNote({ note, title, periodType, periodKey, scope, onSave }: {
  note?: EntityRecord
  title: string
  periodType: 'quarter' | 'month'
  periodKey: string
  scope: 'personal' | 'company'
  onSave: (record: EntityRecord) => Promise<void>
}) {
  const [draft, setDraft] = useState<{ source: string; text: string } | null>(null)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const source = String(note?.text ?? '')
  const text = dirty || draft?.source === source ? draft?.text ?? source : source
  async function save(): Promise<void> {
    if (!dirty || saving) return
    setSaving(true)
    setError('')
    try {
      await onSave({ ...note, id: `war-note:${scope}:${periodType}:${periodKey}`, title, text, periodType, periodKey, companyScope: scope, status: 'Active' })
      setDirty(false)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not save note.') }
    finally { setSaving(false) }
  }
  return <label className={`war-note is-${periodType}`}><span>{periodType === 'quarter' ? 'Quarter strategy notes' : `${title} goals · notes`}<small>{saving ? 'Saving…' : dirty ? 'Unsaved' : scope === 'company' ? 'Company' : 'Private'}</small></span>
    <textarea value={text} maxLength={4000} placeholder={periodType === 'quarter' ? 'What must this quarter achieve? Write the strategy here…' : 'What should happen this month? Add goals in your own words…'} onChange={(event) => { setDraft({ source, text: event.target.value }); setDirty(true) }} onBlur={() => void save()} onKeyDown={(event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.currentTarget.blur() } }} />
    {error && <small className="war-note-error" role="alert">{error}</small>}
  </label>
}

export function WarMap({ snapshot, progressSnapshot, year, startMonth, startDay, today, quarterView, onQuarterViewChange: setQuarterView, onOpenGoal, onOpenProject, onSchedule, noteScope, onSaveNote, members, localDeviceId }: WarMapProps) {
  const activeYear = quarterView === 'current' ? planningYearForDate(today, startMonth, startDay) : year
  const currentQuarter = [1, 2, 3, 4].find((quarter) => {
    const bounds = quarterInPlanningYear(activeYear, quarter, startMonth, startDay)
    return today >= bounds.start && today <= bounds.end
  }) ?? 1
  const visibleQuarters = quarterView === 'current' ? [currentQuarter] : [1, 2, 3, 4]
  const [dragged, setDragged] = useState<{ kind: WarMapItemKind; record: EntityRecord } | null>(null)
  const [dropTarget, setDropTarget] = useState('')
  const [schedulingId, setSchedulingId] = useState('')
  const [scheduleError, setScheduleError] = useState('')
  function beginDrag(event: React.DragEvent, kind: WarMapItemKind, record: EntityRecord): void {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', record.id)
    setDragged({ kind, record })
    setScheduleError('')
  }
  function allowDrop(event: React.DragEvent, target: string, outcomeOnly = false): void {
    if (!dragged || (outcomeOnly && dragged.kind !== 'outcome')) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'move'
    setDropTarget(target)
  }
  async function dropItem(event: React.DragEvent, start: string, end: string, period: 'month' | 'quarter', periodIndex: number, outcomeOnly = false): Promise<void> {
    if (!dragged || (outcomeOnly && dragged.kind !== 'outcome')) return
    event.preventDefault()
    event.stopPropagation()
    const item = dragged
    setDragged(null)
    setDropTarget('')
    setSchedulingId(item.record.id)
    try {
      await onSchedule(item.kind, item.record, start, end, period, periodIndex)
      setScheduleError('')
    } catch (caught) {
      setScheduleError(caught instanceof Error ? caught.message : 'Could not schedule this item.')
    } finally { setSchedulingId('') }
  }
  const progress = useWarMapGoals(progressSnapshot ?? snapshot, true)
  const notes = (snapshot.warMapNotes ?? []).filter((note) => note.companyScope === noteScope)
  const noteFor = (type: 'quarter' | 'month', key: string) => notes.find((note) => note.id === `war-note:${noteScope}:${type}:${key}`)
    ?? notes.find((note) => note.periodType === type && note.periodKey === key)
  const undatedOutputs = snapshot.outcomeGoals.filter((goal) => goal.status === 'Active' && !goalRange(goal).start && !goalRange(goal).end)
  const undatedInputs = snapshot.inputGoals.filter((goal) => goal.status === 'Active' && !goalRange(goal).start && !goalRange(goal).end)
  const projects = snapshot.projects.filter(visible).map((project) => ({ project, start: projectStart(project, snapshot) }))
  const undatedProjects = projects.filter(({ start }) => !start)
  return <div className="war-map">
    <header className="war-map-heading"><div><h2>War Map</h2><span className="war-map-period">{planningYearLabel(activeYear, startMonth, startDay)}</span></div><div className="war-quarter-view" aria-label="War Map quarter view"><button type="button" className={quarterView === 'all' ? 'is-active' : ''} onClick={() => setQuarterView('all')}>All quarters</button><button type="button" className={quarterView === 'current' ? 'is-active' : ''} onClick={() => setQuarterView('current')}>This quarter</button></div></header>
    {scheduleError && <p className="war-schedule-error" role="alert">{scheduleError}</p>}
    <div className={`war-quarter-grid${quarterView === 'current' ? ' is-current-only' : ''}`}>{visibleQuarters.map((quarter) => {
      const bounds = quarterInPlanningYear(activeYear, quarter, startMonth, startDay)
      const months = Array.from({ length: 3 }, (_, offset) => periodMonthInPlanningYear(activeYear, (quarter - 1) * 3 + offset, startMonth, startDay))
      const quarterGoals = snapshot.outcomeGoals.filter((goal) => {
        const range = goalRange(goal)
        const anchor = range.start ?? range.end
        return visible(goal) && goal.planningPeriodKind === 'quarter' && Boolean(anchor && anchor >= bounds.start && anchor <= bounds.end)
      })
      const outcomes = snapshot.outcomeGoals.filter((goal) => visible(goal) && goal.planningPeriodKind !== 'quarter' && goalOverlaps(goal, bounds.start, bounds.end))
      const monthInputs = months.map((month) => snapshot.inputGoals.filter((goal) => {
        const start = goalRange(goal).start ?? goalRange(goal).end
        return visible(goal) && Boolean(start && start >= month.start && start <= month.end)
      }))
      const monthProjects = months.map((month) => projects.filter(({ start }) => start && start >= month.start && start <= month.end))
      return <section className="war-quarter" key={quarter}>
        <header><div><small>QUARTER {quarter}</small><h3>{bounds.label}</h3></div><span>{quarterGoals.length} quarter goals · {outcomes.length} outputs · {monthProjects.reduce((total, items) => total + items.length, 0)} projects · {monthInputs.reduce((total, items) => total + items.length, 0)} inputs</span></header>
        <QuarterTimeline start={bounds.start} end={bounds.end} today={today} />
        <WarMapNote key={`${noteScope}:quarter:${bounds.start}`} note={noteFor('quarter', bounds.start)} title={bounds.label} periodType="quarter" periodKey={bounds.start} scope={noteScope} onSave={onSaveNote} />
        {quarterGoals.length > 0 && <div className="war-quarter-goal-section"><strong>Quarter goals <small>{quarterGoals.length}</small></strong><div>{quarterGoals.map((goal) => {
          const metric = progress.outputMetrics.get(goal.id)
           return <button type="button" className={`war-quarter-goal ${scopeClass(goal)}`} key={goal.id} onClick={() => onOpenGoal('outcome', goal)} draggable onDragStart={(event) => beginDrag(event, 'outcome', goal)} onDragEnd={() => { setDragged(null); setDropTarget('') }}><span><ScopeTag record={goal} /><strong>{String(goal.title)}</strong></span><CompanyAssignees record={goal} members={members} localDeviceId={localDeviceId} /><OutputMetricDisplay goal={goal} progress={metric} /></button>
        })}</div></div>}
        <div className="war-quarter-output-heading"><strong>Output goals</strong><small>Drop an output goal here to schedule this quarter</small></div>
        <div className={`war-quarter-output-grid war-drop-zone${dropTarget === `quarter:${quarter}` ? ' is-drop-target' : ''}`} onDragOver={(event) => allowDrop(event, `quarter:${quarter}`, true)} onDragLeave={() => setDropTarget('')} onDrop={(event) => void dropItem(event, bounds.start, bounds.end, 'quarter', quarter, true)}>{outcomes.map((goal) => {
          const range = goalRange(goal)
          const startsAt = range.start ?? range.end ?? bounds.start
          const endsAt = range.end ?? bounds.end
          const first = Math.max(0, months.findIndex((month) => startsAt <= month.end))
          const last = Math.max(first, Math.min(2, months.findIndex((month) => endsAt <= month.end) < 0 ? 2 : months.findIndex((month) => endsAt <= month.end)))
          return <article className={`war-output ${scopeClass(goal)}${goal.status === 'Done' ? ' is-done' : ''}`} key={goal.id} style={{ gridColumn: `${first + 1} / ${last + 2}` }} draggable onDragStart={(event) => beginDrag(event, 'outcome', goal)} onDragEnd={() => { setDragged(null); setDropTarget('') }}>
            <button type="button" className="war-goal-link" onClick={() => onOpenGoal('outcome', goal)}><small><ScopeTag record={goal} /> OUTPUT · {periodLabel(goal)} · {String(goal.status ?? 'Active')}</small><strong>{String(goal.title)}</strong><CompanyAssignees record={goal} members={members} localDeviceId={localDeviceId} /><OutputMetricDisplay goal={goal} progress={progress.outputMetrics.get(goal.id)} /></button>
          </article>
        })}{!outcomes.length && <p className="planner-muted">No output goals dated this quarter.</p>}</div>
        <div className="war-quarter-month-grid">{months.map((month, index) => <section className={`war-month-column war-drop-zone${today >= month.start && today <= month.end ? ' is-current' : ''}${dropTarget === `month:${month.start}` ? ' is-drop-target' : ''}`} key={month.start} onDragOver={(event) => allowDrop(event, `month:${month.start}`)} onDragLeave={() => setDropTarget('')} onDrop={(event) => void dropItem(event, month.start, month.end, 'month', (quarter - 1) * 3 + index)}>
          <header><strong>{month.label}</strong><small>{month.year}{today >= month.start && today <= month.end ? ' · Now' : ''}</small></header>
          <WarMapNote key={`${noteScope}:month:${month.start}`} note={noteFor('month', month.start)} title={month.label} periodType="month" periodKey={month.start} scope={noteScope} onSave={onSaveNote} />
          <div className="war-month-projects"><strong>Projects <small>{(monthProjects[index] ?? []).length}</small></strong>{(monthProjects[index] ?? []).map(({ project, start }) => {
            const projectProgress = progress.projectProgress.get(project.id)
            const end = dateValueKey(project.deadline ?? project.completedAt)
            const tasks = snapshot.tasks.filter((task) => ids(task.projectId).includes(project.id) && visible(task))
            return <article className={`war-project-card ${scopeClass(project)}`} key={project.id} draggable onDragStart={(event) => beginDrag(event, 'project', project)} onDragEnd={() => { setDragged(null); setDropTarget('') }}>
              <button type="button" className="war-project-card-main" onClick={() => onOpenProject(project)}>
                <small><ScopeTag record={project} /> {start}{end && end !== start ? ` – ${end}` : ''}</small>
                <strong>{String(project.title)}</strong>
                <CompanyAssignees record={project} members={members} localDeviceId={localDeviceId} />
                <GoalProgress value={projectProgress?.completion ?? 0} />
              </button>
              {!!projectProgress?.kpis.length && <div className="war-metric-targets">{projectProgress.kpis.map((kpi) => <span key={kpi.id}>{String(snapshot.metrics.find((metric) => metric.id === kpi.id)?.title ?? kpi.id)} <b>{kpi.current.toLocaleString(undefined, { maximumFractionDigits: 2 })}/{kpi.target.toLocaleString(undefined, { maximumFractionDigits: 2 })}</b></span>)}</div>}
              <details className="war-project-tasks"><summary>{projectProgress?.tasksDone ?? 0}/{projectProgress?.tasksTotal ?? 0} tasks finished <span>▾</span></summary><div>{tasks.map((task) => <div className={['Done', 'Completed'].includes(String(task.status)) ? 'is-done' : ''} key={task.id}><span>{['Done', 'Completed'].includes(String(task.status)) ? '✓' : '○'}</span><span>{String(task.title)}<CompanyAssignees record={task} members={members} localDeviceId={localDeviceId} /></span></div>)}{!tasks.length && <small>No tasks in this project yet.</small>}</div></details>
            </article>
          })}{!(monthProjects[index] ?? []).length && <p className="planner-muted">No projects starting here.</p>}</div>
          <div className="war-month-inputs"><strong>Input goals</strong>{(monthInputs[index] ?? []).map((input) => <article className={`war-input ${scopeClass(input)}`} key={input.id} draggable onDragStart={(event) => beginDrag(event, 'input', input)} onDragEnd={() => { setDragged(null); setDropTarget('') }}>
            <button type="button" className="war-goal-link" onClick={() => onOpenGoal('input', input)}><small><ScopeTag record={input} /> INPUT · {periodLabel(input)} · {String(input.status ?? 'Active')}</small><strong>{String(input.title)}</strong><CompanyAssignees record={input} members={members} localDeviceId={localDeviceId} /><GoalProgress value={progress.inputProgress.get(input.id) ?? 0} /></button>
            {!!progress.inputMetrics.get(input.id)?.length && <div className="war-metric-targets">{progress.inputMetrics.get(input.id)?.map((metric) => <span key={metric.id}>{metric.title} <b>{metric.current.toLocaleString(undefined, { maximumFractionDigits: 2 })}/{metric.target.toLocaleString(undefined, { maximumFractionDigits: 2 })}{metric.unit ? ` ${metric.unit}` : ''}</b></span>)}</div>}
          </article>)}{!(monthInputs[index] ?? []).length && <p className="planner-muted">No input goals starting here.</p>}</div>
        </section>)}</div>
      </section>
    })}</div>
    {(undatedOutputs.length > 0 || undatedInputs.length > 0 || undatedProjects.length > 0) && <section className="war-undated"><header><strong>Unscheduled goals & projects</strong><small>Drag onto a month, or drag an output goal onto a quarter · click to edit</small></header><div>{undatedOutputs.map((goal) => <button type="button" className={scopeClass(goal)} key={goal.id} onClick={() => onOpenGoal('outcome', goal)} draggable disabled={schedulingId === goal.id} onDragStart={(event) => beginDrag(event, 'outcome', goal)} onDragEnd={() => { setDragged(null); setDropTarget('') }}><small><ScopeTag record={goal} /> OUTPUT</small>{String(goal.title)}<CompanyAssignees record={goal} members={members} localDeviceId={localDeviceId} /></button>)}{undatedInputs.map((goal) => <button type="button" className={scopeClass(goal)} key={goal.id} onClick={() => onOpenGoal('input', goal)} draggable disabled={schedulingId === goal.id} onDragStart={(event) => beginDrag(event, 'input', goal)} onDragEnd={() => { setDragged(null); setDropTarget('') }}><small><ScopeTag record={goal} /> INPUT</small>{String(goal.title)}<CompanyAssignees record={goal} members={members} localDeviceId={localDeviceId} /></button>)}{undatedProjects.map(({ project }) => <button type="button" className={scopeClass(project)} key={project.id} onClick={() => onOpenProject(project)} draggable disabled={schedulingId === project.id} onDragStart={(event) => beginDrag(event, 'project', project)} onDragEnd={() => { setDragged(null); setDropTarget('') }}><small><ScopeTag record={project} /> PROJECT</small>{String(project.title)}<CompanyAssignees record={project} members={members} localDeviceId={localDeviceId} /></button>)}</div></section>}
  </div>
}
