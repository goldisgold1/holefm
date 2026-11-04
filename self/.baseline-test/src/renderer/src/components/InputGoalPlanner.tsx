/* eslint-disable react-refresh/only-export-components */
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, Pencil, Plus, SquareCheckBig, Trash2 } from 'lucide-react'
import type { EntityRecord } from '@shared/contracts'
import { daysLeftLabel, localDateKey } from '@shared/dates'
import { calculateHudInputGoalCompletion, calculateProjectProgress } from '@shared/hud'
import { connectedInputGoalRecords } from '@shared/input-goal-relations'
import { useEntities, useWorkspaceRecords } from '../hooks'
import { Empty, StatusBadge } from './ui'
import { GoalPeriodPicker } from './GoalPeriodPicker'
import './input-goal-planner.css'

type SourceKind = 'metric' | 'floor' | 'project'
type SourceTargets = Record<string, number>
const statusOptions = ['Backlog', 'Active', 'Scheduled', 'Doing', 'Done', 'Paused']

type ProgressContext = {
  observations: EntityRecord[]
  floors: Array<{ floorId: string; currentFloor: number | null }>
  metrics: EntityRecord[]
  projects: EntityRecord[]
  tasks: EntityRecord[]
}

const relationProperty: Record<SourceKind, string> = {
  metric: 'metricIds',
  floor: 'floorIds',
  project: 'projectIds'
}


function ids(record: EntityRecord, property: string): string[] {
  return Array.isArray(record[property]) ? record[property].map(String) : []
}

function targets(input: EntityRecord): SourceTargets {
  if (!input.sourceTargets || typeof input.sourceTargets !== 'object') return {}
  return Object.fromEntries(
    Object.entries(input.sourceTargets as SourceTargets).filter(([key]) => ['metric:', 'floor:', 'project:', 'task:', 'habit:', 'workflow:'].some((prefix) => key.startsWith(prefix)))
  )
}

function canonicalInputGoal(input: EntityRecord, changes: Partial<EntityRecord> = {}): EntityRecord {
  const record: EntityRecord = {
    ...input,
    ...changes,
    sourceTargets: changes.sourceTargets ?? targets(input)
  }
  return record
}

function sourceKey(kind: SourceKind, id: string): string {
  return `${kind}:${id}`
}

function isBooleanUnit(unit: unknown): boolean {
  const normalized = String(unit ?? '').trim().toLowerCase()
  return normalized === 'yes/no' || normalized === 'yes / no'
}

function formatNumber(value: number): string {
  return Number.isInteger(value) ? value.toLocaleString() : value.toFixed(1)
}

function sourceUnitLabel(record: EntityRecord): string {
  if (Array.isArray(record.metricIds) && record.inputGoalIds !== undefined) return 'Tasks + KPIs'
  if (isBooleanUnit(record.unit)) return 'Yes / No evidence'
  return String(record.unit ?? record.status ?? 'Ready')
}

function sourceCurrentLabel(value: number, record: EntityRecord): string {
  if (Array.isArray(record.metricIds) && record.inputGoalIds !== undefined) return `${formatNumber(value)}% complete`
  if (isBooleanUnit(record.unit)) return `${formatNumber(value)} yes logs`
  return `${formatNumber(value)} current`
}

function dateKey(value: unknown): string | undefined {
  if (!value) return undefined
  const parsed = new Date(String(value))
  if (Number.isNaN(parsed.getTime())) return String(value).slice(0, 10)
  return localDateKey(parsed)
}

function inputWindow(input: EntityRecord): { start?: string; end?: string } {
  return {
    start: dateKey(input.startDate ?? (typeof input.createdAt === 'string' ? input.createdAt : undefined)),
    end: dateKey(input.endDate ?? input.deadline)
  }
}

function withinInputWindow(date: unknown, input: EntityRecord): boolean {
  const key = dateKey(date)
  const window = inputWindow(input)
  if (!key) return !window.start && !window.end
  if (window.start && key < window.start) return false
  if (window.end && key > window.end) return false
  return true
}

function evidenceDate(record: EntityRecord): unknown {
  return record.date ?? record.observedAt ?? record.completedAt ?? record.createdAt ?? record.updatedAt
}

// Several sources can write the same metric/date (manual entry, fitness formula,
// AI meal estimate). The newest row is the canonical day value — mirror the main
// process dailyMetricValue rule instead of summing duplicates.
export function metricWindowTotal(metricId: string, observations: EntityRecord[], input: EntityRecord): number {
  const byDate = new Map<string, { value: number; updatedAt: string }>()
  for (const item of observations) {
    if (item.metricId !== metricId || !withinInputWindow(evidenceDate(item), input)) continue
    const key = dateKey(evidenceDate(item)) ?? ''
    const value = Number(item.numericValue ?? Number(item.booleanValue ?? false))
    if (!Number.isFinite(value)) continue
    const updatedAt = String(item.updatedAt ?? item.createdAt ?? '')
    const existing = byDate.get(key)
    if (!existing || updatedAt.localeCompare(existing.updatedAt) > 0) byDate.set(key, { value, updatedAt })
  }
  let total = 0
  for (const entry of byDate.values()) total += entry.value
  return total
}

function sourceCurrent(kind: SourceKind, id: string, context: ProgressContext, input: EntityRecord): number {
  if (kind === 'metric') {
    return metricWindowTotal(id, context.observations, input)
  }
  if (kind === 'project') {
    const project = context.projects.find((record) => record.id === id)
    return project ? calculateProjectProgress(project, { ...context, habitLogs: [], workflowSteps: [] }).completion : 0
  }
  return Number(context.floors.find((item) => item.floorId === id)?.currentFloor ?? 0)
}

export function calculateInputGoalProgress(input: EntityRecord, context: ProgressContext): number {
  return calculateHudInputGoalCompletion(canonicalInputGoal(input), {
    ...context,
    habitLogs: [],
    workflowSteps: []
  })
}

function defaultTarget(kind: SourceKind, record: EntityRecord): number {
  if (kind === 'project') return 100
  if (kind === 'floor') return Number(record.desiredFloor ?? record.confirmedFloor ?? 1)
  return Number(record.target ?? 1)
}

export function InputGoalCard({
  input,
  compact = false,
  assignees,
  onEdit,
  onArchive
}: {
  input: EntityRecord
  compact?: boolean
  assignees?: string
  onEdit?: () => void
  onArchive?: () => void
}) {
  const inputs = useWorkspaceRecords('db_input_goals')
  const metrics = useWorkspaceRecords('db_metrics')
  const projects = useWorkspaceRecords('db_projects')
  const tasks = useWorkspaceRecords('db_tasks')
  const floors = useWorkspaceRecords('db_floors')
  const observations = useEntities('observations')
  const calculatedFloors = useQuery({ queryKey: ['floors', 'input-goal-card'], queryFn: () => window.transcendence.metrics.calculateFloors() })
  const [expanded, setExpanded] = useState(!compact)
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [sourceSearches, setSourceSearches] = useState<Record<string, string>>({})

  const context: ProgressContext = {
    observations: observations.records,
    floors: calculatedFloors.data ?? [],
    metrics: metrics.records,
    projects: projects.records,
    tasks: tasks.records
  }
  const progress = calculateInputGoalProgress(input, context)
  const remainingLabel = daysLeftLabel(input.endDate ?? input.deadline)

  async function save(changes: Partial<EntityRecord>): Promise<void> {
    await inputs.save(canonicalInputGoal(input, changes))
  }

  async function toggle(kind: SourceKind, record: EntityRecord): Promise<void> {
    const property = relationProperty[kind]
    const selected = new Set(ids(input, property))
    const wasSelected = selected.has(record.id)
    if (wasSelected) selected.delete(record.id)
    else selected.add(record.id)
    const nextTargets = { ...targets(input) }
    if (wasSelected) delete nextTargets[sourceKey(kind, record.id)]
    else nextTargets[sourceKey(kind, record.id)] = defaultTarget(kind, record)
    await inputs.save(canonicalInputGoal(input, { [property]: [...selected], sourceTargets: nextTargets }))
  }

  async function createSource(kind: SourceKind): Promise<void> {
    const title = (drafts[kind] ?? '').trim()
    if (!title) return
    const goalId = Array.isArray(input.goalId) ? input.goalId[0] : input.goalId
    let record: EntityRecord
    if (kind === 'metric') record = await metrics.save({ id: crypto.randomUUID(), title, status: 'Active', goalId, domainId: 'custom', unit: 'count', valueType: 'number', direction: 'higher_better', aggregation: 'sum', inputFrequency: 'daily', requiredForDayClose: false })
    else if (kind === 'project') record = await projects.save({ id: crypto.randomUUID(), title, status: 'Active', inputGoalIds: [input.id], metricIds: [], sourceTargets: {}, startDate: localDateKey() })
    else if (kind === 'floor') {
      const metricId = ids(input, 'metricIds')[0] ?? metrics.records[0]?.id
      if (!metricId) return
      record = await floors.save({ id: crypto.randomUUID(), title, status: 'Active', goalId, metricId, currentFloorMethod: 'rolling_average', desiredFloor: 1, promotionEvidenceReps: 5, promotionStep: 0.5, sampleWindowDays: 7, minimumCoverage: 0.8 })
    } else return
    setDrafts((current) => ({ ...current, [kind]: '' }))
    await toggle(kind, record)
  }

  function setSourceTarget(kind: SourceKind, id: string, value: number): void {
    void save({ sourceTargets: { ...targets(input), [sourceKey(kind, id)]: value } })
  }

  function sourceSection(kind: SourceKind, label: string, records: EntityRecord[]) {
    const property = relationProperty[kind]
    const selected = new Set(ids(input, property))
    const connected = connectedInputGoalRecords(input, property, records)
    const available = records.filter((record) => !selected.has(record.id) && (kind !== 'project' || !ids(record, 'inputGoalIds').length))
    const search = sourceSearches[kind] ?? ''
    const matchingAvailable = available.filter((record) => String(record.title ?? '').toLowerCase().includes(search.toLowerCase()))
    return <section className="input-source-section">
      <header>
        <div><strong>{label}</strong><span>{connected.length} connected</span></div>
        {available.length > 0 && <details className="input-source-connect-menu"><summary><Plus size={12} /> Assign existing <b>{available.length}</b></summary><div className="input-source-connect-panel"><input aria-label={`Search existing ${kind}`} placeholder={`Search ${label.toLowerCase()}...`} value={search} onChange={(event) => setSourceSearches((current) => ({ ...current, [kind]: event.target.value }))} /><div>{matchingAvailable.slice(0, 40).map((record) => <button type="button" key={record.id} onClick={() => void toggle(kind, record)}><Plus size={11} /><span>{String(record.title ?? record.id)}</span><small>{String(record.status ?? record.unit ?? 'Available')}</small></button>)}{!matchingAvailable.length && <span className="input-source-connect-empty">No matching records.</span>}</div></div></details>}
      </header>
      <div className="input-source-card-grid">
        {connected.map((record) => {
          const current = sourceCurrent(kind, record.id, context, input)
          const target = Number(targets(input)[sourceKey(kind, record.id)] ?? defaultTarget(kind, record))
          return <article className="connected" key={record.id}>
            <button className="input-source-card-select" title={`Disconnect ${String(record.title)}`} onClick={() => void toggle(kind, record)}><SquareCheckBig size={14} /></button>
            <div className="input-source-card-copy">
              <input value={String(record.title)} onChange={(event) => {
                const title = event.target.value
                if (kind === 'metric') void metrics.save({ ...record, title })
                if (kind === 'floor') void floors.save({ ...record, title })
                if (kind === 'project') void projects.save({ ...record, title })
              }} />
              <span>{sourceUnitLabel(record)}</span>
            </div>
            <label className="input-source-target"><span>Target</span><input type="number" step="any" value={target} disabled={kind === 'project'} onChange={(event) => setSourceTarget(kind, record.id, Number(event.target.value))} /><small>{kind === 'project' ? `${Math.round(current)}% project progress` : sourceCurrentLabel(current, record)}</small></label>
            <div className="input-source-progress"><div style={{ width: `${Math.min(100, current / Math.max(0.0001, target) * 100)}%` }} /></div>
          </article>
        })}
        <article className="input-source-create-card">
          <Plus size={15} />
          <input placeholder={`New ${kind}...`} value={drafts[kind] ?? ''} onChange={(event) => setDrafts((current) => ({ ...current, [kind]: event.target.value }))} onKeyDown={(event) => { if (event.key === 'Enter') void createSource(kind) }} />
          <button onClick={() => void createSource(kind)}>Create and connect</button>
        </article>
      </div>
    </section>
  }

  return <article className={`input-goal-card ${input.companyScope === 'company' ? 'is-company' : 'is-mine'}`}>
    <header className="input-goal-card-header">
      <button type="button" className="input-goal-expand" aria-label={`${expanded ? 'Collapse' : 'Expand'} ${String(input.title)}`} aria-expanded={expanded} onClick={() => setExpanded((value) => !value)}>{expanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button>
      <div><input value={String(input.title)} onChange={(event) => void save({ title: event.target.value })} /><span><b className={`workspace-scope-badge ${input.companyScope === 'company' ? 'is-company' : 'is-mine'}`}>{input.companyScope === 'company' ? 'Company' : 'Mine'}</b> {ids(input, 'metricIds').length + ids(input, 'floorIds').length + ids(input, 'projectIds').length} connected drivers{remainingLabel ? ` · ${remainingLabel}` : ''}{assignees ? ` · Assigned: ${assignees}` : ''}</span></div>
      <select className="input-goal-status-select" value={String(input.status ?? 'Backlog')} onChange={(event) => void save({ status: event.target.value })}>{statusOptions.map((status) => <option key={status}>{status}</option>)}</select>
      <strong>{Math.round(progress)}%</strong>
      <select value={String(input.progressMode ?? 'average_completion')} onChange={(event) => void save({ progressMode: event.target.value })}><option value="average_completion">Average completion</option><option value="sum_completion">Combined target progress</option><option value="lowest_completion">Weakest link</option></select>
      {(onEdit || onArchive) && <div className="input-goal-item-actions">{onEdit && <button className="input-goal-edit" title="Open full editor" aria-label={`Edit ${String(input.title)}`} onClick={onEdit}><Pencil size={13} /><span>Edit</span></button>}{onArchive && <button className="input-goal-delete" title="Archive input goal" aria-label={`Archive ${String(input.title)}`} onClick={onArchive}><Trash2 size={13} /></button>}</div>}
    </header>
    <div className="input-goal-progress" role="progressbar" aria-label={`${String(input.title)} progress`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress)}><div style={{ width: `${progress}%` }} /></div>
    {expanded && <div className="input-goal-source-canvas">
      <GoalPeriodPicker values={input} setValues={(next) => { void inputs.save(canonicalInputGoal(input, next)) }} kind="input" />
      {sourceSection('metric', 'Metrics and KPIs', metrics.records)}
      {sourceSection('floor', 'Floors to raise', floors.records)}
      {sourceSection('project', 'Projects', projects.records)}
    </div>}
  </article>
}

export function GoalInputManager({ goal }: { goal: EntityRecord }) {
  const inputs = useWorkspaceRecords('db_input_goals')
  const [title, setTitle] = useState('')
  const related = inputs.records.filter((input) => Array.isArray(input.goalId) ? input.goalId.includes(goal.id) : input.goalId === goal.id)

  async function create(): Promise<void> {
    if (!title.trim()) return
    await inputs.save({
      id: crypto.randomUUID(),
      title: title.trim(),
      goalId: goal.id,
      status: 'Active',
      metricIds: [],
      floorIds: [],
      sourceTargets: {},
      startDate: localDateKey(),
      progressMode: 'average_completion',
      weight: 1
    })
    setTitle('')
  }

  return <section className="goal-input-manager">
    <header><div><span>INPUT GOALS</span><h3>Build the system that produces the outcome</h3><p>Connect only the measurable KPIs and verified floors that directly drive this goal.</p></div><StatusBadge>{related.length} input goals</StatusBadge></header>
    <div className="goal-input-create"><input aria-label={`Create input goal inside ${String(goal.title)}`} placeholder="New input goal, e.g. Publish enough content to produce 3K/month..." value={title} onChange={(event) => setTitle(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') void create() }} /><button onClick={() => void create()}><Plus size={13} /> Create input goal</button></div>
    <div className="goal-input-plans">{related.map((input) => <InputGoalCard key={input.id} input={input} onArchive={() => void inputs.archive(input.id)} />)}{!related.length && <Empty>Create the first measurable input goal above.</Empty>}</div>
  </section>
}
