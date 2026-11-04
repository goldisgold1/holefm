import { useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from 'recharts'
import { useEntities } from '../hooks'
import {
  Archive,
  ArrowRight,
  CalendarClock,
  Check,
  ChevronDown,
  ChevronUp,
  Database,
  GripVertical,
  LayoutDashboard,
  Plus,
  Settings2,
  Sparkles,
  Target
} from 'lucide-react'
import type {
  Dashboard,
  DashboardWidget,
  EntityRecord,
  FormulaNode,
  PropertyDefinition,
  WorkspaceDatabase
} from '@shared/contracts'
import { localDateKey } from '@shared/dates'
import { usePreset, useWorkspace, useWorkspaceRecords } from '../hooks'
import { Button, Card, Empty, ErrorNotice, Field, Metric, Modal, PageHeader, StatusBadge, TextArea } from '../components/ui'

function today(): string {
  return localDateKey()
}

function propertyInput(property: PropertyDefinition, value: unknown, onChange: (value: unknown) => void) {
  if (property.type === 'boolean') {
    return <input type="checkbox" checked={Boolean(value)} onChange={(event) => onChange(event.target.checked)} />
  }
  if (['number', 'currency', 'duration', 'progress'].includes(property.type)) {
    return <input type="number" step="any" value={String(value ?? '')} onChange={(event) => onChange(event.target.value === '' ? undefined : Number(event.target.value))} />
  }
  if (property.type === 'select' || property.type === 'status') {
    return (
      <select value={String(value ?? property.options[0] ?? '')} onChange={(event) => onChange(event.target.value)}>
        {property.options.map((option) => <option key={option}>{option}</option>)}
      </select>
    )
  }
  if (property.type === 'multi_select' || property.type === 'tags') {
    return <input value={Array.isArray(value) ? value.join(', ') : String(value ?? '')} onChange={(event) => onChange(event.target.value.split(',').map((item) => item.trim()).filter(Boolean))} />
  }
  if (property.type === 'date' || property.type === 'date_range') {
    return <input type={property.type === 'date' ? 'date' : 'datetime-local'} value={String(value ?? '')} onChange={(event) => onChange(event.target.value)} />
  }
  if (property.type === 'rich_text') {
    return <textarea rows={3} value={String(value ?? '')} onChange={(event) => onChange(event.target.value)} />
  }
  return <input value={String(value ?? '')} onChange={(event) => onChange(event.target.value)} />
}

function RecordEditor({
  database,
  record,
  onSave,
  onClose
}: {
  database: WorkspaceDatabase
  record?: EntityRecord
  onSave: (record: EntityRecord) => Promise<unknown>
  onClose: () => void
}) {
  const [values, setValues] = useState<Record<string, unknown>>(record ?? {})
  const [error, setError] = useState<unknown>()

  async function submit(): Promise<void> {
    try {
      await onSave({ ...values, id: String(values.id ?? record?.id ?? crypto.randomUUID()) })
      onClose()
    } catch (cause) {
      setError(cause)
    }
  }

  return (
    <>
      <div className="builder-form">
        {database.properties.filter((property) => !property.protected || property.id === 'title').map((property) => (
          <label className="field" key={property.id}>
            <span>{property.name}{property.required ? ' *' : ''}</span>
            {propertyInput(property, values[property.id], (value) => setValues((current) => ({ ...current, [property.id]: value })))}
          </label>
        ))}
      </div>
      <ErrorNotice error={error} />
      <div className="dialog-actions">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={() => void submit()}>Save record</Button>
      </div>
    </>
  )
}

export function SetupPage() {
  const workspace = useWorkspace()
  const goals = useWorkspaceRecords('db_goals')
  const projects = useWorkspaceRecords('db_projects')
  const tasks = useWorkspaceRecords('db_tasks')
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [step, setStep] = useState(0)
  const [templateId, setTemplateId] = useState('template_general')
  const [goal, setGoal] = useState({ title: '', target: '1', completionCriteria: '', whyChain: '' })
  const [project, setProject] = useState({ title: '', outcome: '' })
  const [task, setTask] = useState({ title: '', successCondition: '', estimateMinutes: '60' })
  const steps = ['Choose template', 'Define goal', 'Create project', 'Choose key action', 'Finish']
  const templates: Array<[string, string, string]> = [
    ['template_general', 'General', 'A balanced goal, execution, identity, and recovery system.'],
    ['template_business', 'Business', 'Output, pipeline, conversion, and revenue floors.'],
    ['template_study', 'Study', 'Learning output, retention, and assignment floors.'],
    ['template_fitness', 'Fitness', 'Training progression with protected recovery.'],
    ['template_creative', 'Creative', 'A reliable creation and shipping cadence.'],
    ['template_ai_ofm', 'AI OFM', 'Content, outreach, conversion, and delivery output.']
  ]

  async function continueSetup(): Promise<void> {
    if (step === 0) {
      await window.transcendence.workspace.installTemplate(templateId)
      await queryClient.invalidateQueries()
    }
    setStep((value) => value + 1)
  }

  async function finish(): Promise<void> {
    await goals.save({
      id: 'goal_primary',
      title: goal.title || 'My 90-day goal',
      status: 'Active',
      baseline: 0,
      target: Number(goal.target),
      completionCriteria: goal.completionCriteria,
      whyChain: goal.whyChain
    })
    await projects.save({
      id: 'project_primary',
      title: project.title || 'Primary project',
      goalId: 'goal_primary',
      outcome: project.outcome,
      priority: 'Primary',
      status: 'Active',
      progress: 0
    })
    await tasks.save({
      id: 'task_first_action',
      title: task.title || 'First key action',
      projectId: 'project_primary',
      successCondition: task.successCondition,
      estimateMinutes: Number(task.estimateMinutes),
      taskType: 'Deep Work',
      keyAction: true,
      status: 'Ready'
    })
    const current = workspace.data?.workspace
    if (current) await window.transcendence.entities.upsert('workspaces', { ...current, setupComplete: true })
    navigate('/')
  }

  return (
    <>
      <PageHeader eyebrow="GUIDED WORKSPACE SETUP" title="Build an OS you understand" description="Start with a working structure, then modify every goal, database, floor, habit, view, and dashboard." />
      <div className="setup-progress">
        {steps.map((label, index) => <div className={index <= step ? 'active' : ''} key={label}><span>{index + 1}</span>{label}</div>)}
      </div>
      <Card className="setup-card">
        {step === 0 && <div className="template-choices">
          {templates.map(([id, name, description]) => <button className={templateId === id ? 'active' : ''} key={id} onClick={() => setTemplateId(id)}><strong>{name}</strong><span>{description}</span></button>)}
        </div>}
        {step === 1 && <div className="stack-form">
          <Field label="Measurable goal" value={goal.title} onChange={(event) => setGoal({ ...goal, title: event.target.value })} />
          <Field label="Target value" type="number" value={goal.target} onChange={(event) => setGoal({ ...goal, target: event.target.value })} />
          <TextArea label="Completion evidence" rows={3} value={goal.completionCriteria} onChange={(event) => setGoal({ ...goal, completionCriteria: event.target.value })} />
          <TextArea label="Why this matters" rows={3} value={goal.whyChain} onChange={(event) => setGoal({ ...goal, whyChain: event.target.value })} />
        </div>}
        {step === 2 && <div className="stack-form">
          <Field label="Primary project" value={project.title} onChange={(event) => setProject({ ...project, title: event.target.value })} />
          <TextArea label="Project outcome" rows={3} value={project.outcome} onChange={(event) => setProject({ ...project, outcome: event.target.value })} />
        </div>}
        {step === 3 && <div className="stack-form">
          <Field label="First key action" value={task.title} onChange={(event) => setTask({ ...task, title: event.target.value })} />
          <TextArea label="Success condition" rows={3} value={task.successCondition} onChange={(event) => setTask({ ...task, successCondition: event.target.value })} />
          <Field label="Estimated minutes" type="number" value={task.estimateMinutes} onChange={(event) => setTask({ ...task, estimateMinutes: event.target.value })} />
        </div>}
        {step === 4 && <>
          <Sparkles size={30} />
          <h2>Your workspace is ready</h2>
          <p>The next screen will show your editable Today dashboard. Add metrics and a floor to activate the Oscillation Map.</p>
        </>}
        <div className="setup-actions">
          <Button variant="secondary" disabled={step === 0} onClick={() => setStep((value) => Math.max(0, value - 1))}>Back</Button>
          {step < 4 ? <Button onClick={() => void continueSetup()}>Continue <ArrowRight size={16} /></Button> : <Button onClick={() => void finish()}>Enter workspace</Button>}
        </div>
      </Card>
    </>
  )
}

function OscillationWidget({ metricId }: { metricId?: string }) {
  const preset = usePreset()
  const defaultMetricId = metricId ?? preset.data?.floors.find((floor) => floor.active)?.metricId
  const analysis = useQuery({
    queryKey: ['oscillation', defaultMetricId],
    queryFn: () => window.transcendence.metrics.analyzeOscillation(defaultMetricId!, 90),
    enabled: Boolean(defaultMetricId)
  })
  if (!defaultMetricId) return <Empty>Create a metric and floor to generate an Oscillation Map.</Empty>
  if (!analysis.data) return <div className="loading compact">Calculating oscillation…</div>
  const data = analysis.data
  return (
    <div>
      <div className="oscillation-summary">
        <StatusBadge tone={['collapse', 'declining', 'unstable_peak'].includes(data.phase) ? 'bad' : data.phase === 'established' ? 'good' : 'warning'}>{data.phase}</StatusBadge>
        <strong>{data.prescription.replaceAll('_', ' ')}</strong>
        <span>{data.evidenceRemaining} qualifying days remaining</span>
      </div>
      <ResponsiveContainer width="100%" height={300}>
        <ComposedChart data={data.points}>
          <CartesianGrid stroke="#1f2937" vertical={false} />
          <XAxis dataKey="date" tickFormatter={(value) => String(value).slice(5)} stroke="#64748b" fontSize={10} minTickGap={24} />
          <YAxis stroke="#64748b" fontSize={10} />
          <Tooltip contentStyle={{ background: '#0b1119', border: '1px solid #2a394b' }} />
          <ReferenceArea y1={0} y2={data.currentFloor ?? 0} fill="#7f1d2d" fillOpacity={0.08} />
          <Area type="monotone" dataKey="ceiling" fill="#f59e0b" fillOpacity={0.05} stroke="#a16207" strokeDasharray="4 4" dot={false} />
          <Line type="monotone" dataKey="floor" stroke="#34d399" strokeWidth={2} dot={false} connectNulls />
          <Line type="monotone" dataKey="average" stroke="#60a5fa" strokeWidth={2} dot={false} connectNulls />
          <Line type="monotone" dataKey="value" stroke="#e2e8f0" strokeWidth={1} dot={{ r: 2 }} connectNulls />
          <ReferenceLine y={data.desiredFloor} stroke="#a78bfa" strokeDasharray="6 4" label="next floor" />
        </ComposedChart>
      </ResponsiveContainer>
      <ul className="trace-list">{data.explanation.map((line) => <li key={line}>{line}</li>)}</ul>
    </div>
  )
}

function WidgetContent({ widget }: { widget: DashboardWidget }) {
  const goals = useWorkspaceRecords('db_goals')
  const projects = useWorkspaceRecords('db_projects')
  const tasks = useWorkspaceRecords('db_tasks')
  const habits = useWorkspaceRecords('db_habits')
  const preset = usePreset()
  const floors = useQuery({ queryKey: ['floors', 'sandbox'], queryFn: () => window.transcendence.metrics.calculateFloors() })

  if (widget.type === 'oscillation') return <OscillationWidget metricId={String(widget.config.metricId ?? '') || undefined} />
  if (widget.type === 'goal_progress') {
    const goal = goals.records.find((item) => item.status === 'Active') ?? goals.records[0]
    const baseline = Number(goal?.baseline ?? 0)
    const target = Number(goal?.target ?? 1)
    const current = Number(goal?.currentValue ?? baseline)
    const progress = target === baseline ? 0 : Math.max(0, Math.min(1, (current - baseline) / (target - baseline)))
    return goal ? <><h2>{String(goal.title)}</h2><Metric label="Progress" value={`${Math.round(progress * 100)}%`} detail={String(goal.completionCriteria ?? '')} /><div className="progress-track"><div style={{ width: `${progress * 100}%` }} /></div></> : <Empty>Add an active goal.</Empty>
  }
  if (widget.type === 'project_progress') {
    const project = projects.records.find((item) => item.priority === 'Primary') ?? projects.records[0]
    return project ? <><h2>{String(project.title)}</h2><Metric label="Progress" value={`${Number(project.progress ?? 0)}%`} detail={String(project.outcome ?? '')} /></> : <Empty>Add a project.</Empty>
  }
  if (widget.type === 'task_list') {
    const keyOnly = widget.config.keyActionsOnly === true
    const visible = tasks.records.filter((item) => item.status !== 'Done' && (!keyOnly || item.keyAction === true)).slice(0, 6)
    return <div className="stack-list">{visible.map((task) => <div className="list-row" key={task.id}><Target size={16} /><div><strong>{String(task.title)}</strong><span>{String(task.status)} · {String(task.estimateMinutes ?? 0)} min</span></div></div>)}{!visible.length && <Empty>No open key actions.</Empty>}</div>
  }
  if (widget.type === 'habit_grid') return <HabitGrid compact records={habits.records} />
  if (widget.type === 'floor') {
    const floor = floors.data?.[0]
    const definition = preset.data?.floors.find((item) => item.id === floor?.floorId)
    return floor ? <div className="floor-values compact"><Metric label={definition?.name ?? 'Current floor'} value={floor.currentFloor?.toFixed(1) ?? '-'} /><Metric label="Average" value={floor.averageState?.toFixed(1) ?? '-'} /><Metric label="Ceiling" value={floor.currentCeiling?.toFixed(1) ?? '-'} /><Metric label="Next" value={floor.desiredFloor} /></div> : <Empty>Add a floor.</Empty>
  }
  if (widget.type === 'text') return <p>{String(widget.config.content ?? 'Add instructions in Builder Mode.')}</p>
  return <Empty>Configure this {widget.type.replaceAll('_', ' ')} widget.</Empty>
}

export function WorkspaceDashboardPage() {
  const workspace = useWorkspace()
  const queryClient = useQueryClient()
  const dashboard = workspace.data?.dashboards.find((item) => item.isDefault) ?? workspace.data?.dashboards[0]
  const [editing, setEditing] = useState(false)
  const [local, setLocal] = useState<Dashboard>()
  const active = local ?? dashboard

  async function save(): Promise<void> {
    if (!active) return
    await window.transcendence.workspace.saveDashboard(active)
    await queryClient.invalidateQueries({ queryKey: ['workspace'] })
    setEditing(false)
    setLocal(undefined)
  }

  function move(widgetId: string, direction: -1 | 1): void {
    if (!active) return
    const widgets = [...active.widgets]
    const index = widgets.findIndex((item) => item.id === widgetId)
    const target = Math.max(0, Math.min(widgets.length - 1, index + direction))
    ;[widgets[index], widgets[target]] = [widgets[target]!, widgets[index]!]
    setLocal({ ...active, widgets })
  }

  function dropWidget(draggedId: string, targetId: string): void {
    if (!active || draggedId === targetId) return
    const widgets = [...active.widgets]
    const from = widgets.findIndex((item) => item.id === draggedId)
    const to = widgets.findIndex((item) => item.id === targetId)
    if (from < 0 || to < 0) return
    const [dragged] = widgets.splice(from, 1)
    widgets.splice(to, 0, dragged!)
    setLocal({ ...active, widgets })
  }

  function resize(widgetId: string, delta: number): void {
    if (!active) return
    setLocal({
      ...active,
      widgets: active.widgets.map((item) => item.id === widgetId ? { ...item, w: Math.max(3, Math.min(12, item.w + delta)) } : item)
    })
  }

  const setupComplete = workspace.data?.workspace.setupComplete === true
  return (
    <>
      <PageHeader
        eyebrow="CUSTOM WORKSPACE"
        title={String(workspace.data?.workspace.name ?? 'TranscendenceOS')}
        description="Your goals, projects, tasks, habits, floors, and evidence in one editable operating system."
        actions={<>
          {!setupComplete && <Button onClick={() => location.hash = '#/setup'}><Sparkles size={16} /> Guided setup</Button>}
          <Button variant="secondary" onClick={() => setEditing((value) => !value)}><LayoutDashboard size={16} /> {editing ? 'Exit builder' : 'Edit dashboard'}</Button>
          {editing && <Button onClick={() => void save()}>Save layout</Button>}
        </>}
      />
      {active ? (
        <div className="sandbox-dashboard">
          {active.widgets.map((widget) => (
            <Card key={widget.id} className={`sandbox-widget ${editing ? 'editing' : ''}`} draggable={editing} onDragStart={(event) => event.dataTransfer.setData('dashboard-widget', widget.id)} onDragOver={(event) => { if (editing) event.preventDefault() }} onDrop={(event) => dropWidget(event.dataTransfer.getData('dashboard-widget'), widget.id)} style={{ gridColumn: `span ${widget.w}` } as React.CSSProperties}>
              <div className="widget-heading">
                <div><span className="eyebrow">{widget.type.replaceAll('_', ' ')}</span><h2>{widget.title}</h2></div>
                {editing && <div className="widget-controls"><GripVertical size={16} /><button onClick={() => move(widget.id, -1)}><ChevronUp size={14} /></button><button onClick={() => move(widget.id, 1)}><ChevronDown size={14} /></button><button onClick={() => resize(widget.id, -1)}>-</button><button onClick={() => resize(widget.id, 1)}>+</button></div>}
              </div>
              <WidgetContent widget={widget} />
            </Card>
          ))}
        </div>
      ) : <Empty>No dashboard is installed.</Empty>}
    </>
  )
}

export function DatabasePage() {
  const { databaseId } = useParams()
  const workspace = useWorkspace()
  const records = useWorkspaceRecords(databaseId)
  const database = workspace.data?.databases.find((item) => item.id === databaseId)
  const views = workspace.data?.views.filter((item) => item.databaseId === databaseId) ?? []
  const [viewId, setViewId] = useState('')
  const [editing, setEditing] = useState<EntityRecord | undefined>()
  const [open, setOpen] = useState(false)
  const view = views.find((item) => item.id === viewId) ?? views[0]
  if (!database) return <Empty>Database not found.</Empty>

  function edit(record?: EntityRecord): void {
    setEditing(record)
    setOpen(true)
  }

  return (
    <>
      <PageHeader eyebrow="WORKSPACE DATABASE" title={database.name} description={`${records.records.length} active records · ${database.properties.length} properties`} actions={<><select value={view?.id ?? ''} onChange={(event) => setViewId(event.target.value)}>{views.map((item) => <option value={item.id} key={item.id}>{item.name} · {item.type}</option>)}</select><Button onClick={() => edit()}><Plus size={16} /> New</Button></>} />
      {view?.type === 'board' ? (
        <div className="board-view">
          {(database.properties.find((property) => property.id === view.groupBy)?.options ?? ['Active']).map((group) => (
            <div className="board-column" key={group}><h3>{group}</h3>{records.records.filter((record) => record[view.groupBy ?? 'status'] === group).map((record) => <Card key={record.id}><button className="card-select" onClick={() => edit(record)}><strong>{String(record.title)}</strong></button><p>{String(record.outcome ?? record.successCondition ?? record.notes ?? '')}</p></Card>)}</div>
          ))}
        </div>
      ) : (
        <div className="database-table-wrap">
          <table className="database-table">
            <thead><tr>{database.properties.filter((property) => !view?.visibleProperties.length || view.visibleProperties.includes(property.id) || property.id === 'title').map((property) => <th key={property.id}>{property.name}</th>)}<th /></tr></thead>
            <tbody>{records.records.map((record) => <tr key={record.id} onDoubleClick={() => edit(record)}>{database.properties.filter((property) => !view?.visibleProperties.length || view.visibleProperties.includes(property.id) || property.id === 'title').map((property) => <td key={property.id}>{Array.isArray(record[property.id]) ? (record[property.id] as unknown[]).join(', ') : String(record[property.id] ?? '')}</td>)}<td><Button variant="ghost" onClick={() => void records.archive(record.id)}><Archive size={14} /></Button></td></tr>)}</tbody>
          </table>
          {!records.records.length && <Empty>Create the first record.</Empty>}
        </div>
      )}
      <Modal open={open} onOpenChange={setOpen} title={editing ? `Edit ${database.name}` : `New ${database.name}`} description="Properties are defined in Builder Mode.">
        <RecordEditor database={database} record={editing} onSave={records.save} onClose={() => setOpen(false)} />
      </Modal>
    </>
  )
}

function HabitGrid({ compact = false, records }: { compact?: boolean; records: EntityRecord[] }) {
  const queryClient = useQueryClient()
  const logs = useEntities('habitLogs')
  async function log(record: EntityRecord): Promise<void> {
    const existing = logs.records.find((item) => item.habitId === record.id && item.date === today() && item.skipped !== true)
    await window.transcendence.habits.log(record.id, today(), record.valueType === 'boolean' ? existing?.value !== true : existing ? 0 : Number(record.target ?? 1))
    await queryClient.invalidateQueries()
  }
  return <div className={`habit-grid ${compact ? 'compact' : ''}`}>{records.filter((item) => item.status !== 'Paused').map((habit) => { const entry = logs.records.find((item) => item.habitId === habit.id && item.date === today() && item.skipped !== true); const done = entry?.value === true || Number(entry?.value ?? 0) >= Number(habit.minimum ?? habit.target ?? 1); return <button key={habit.id} className={`habit-cell ${done ? 'done' : ''}`} onClick={() => void log(habit)}><Check size={16} /><span>{String(habit.title)}</span><small>{done ? 'Done · click to undo' : `${String(habit.target ?? 'Tick')} target`}</small></button> })}{!records.length && <Empty>Add habits in the Habits database.</Empty>}</div>
}

export function HabitsPage() {
  const workspace = useWorkspace()
  const records = useWorkspaceRecords('db_habits')
  const database = workspace.data?.databases.find((item) => item.id === 'db_habits')
  const [open, setOpen] = useState(false)
  return <>
    <PageHeader eyebrow="HABIT SYSTEM" title="Track routines without confusing them with output" description="Habits may feed metrics and floors only when you explicitly configure them as meaningful lead measures." actions={<Button onClick={() => setOpen(true)}><Plus size={16} /> New habit</Button>} />
    <HabitGrid records={records.records} />
    {database && <Modal open={open} onOpenChange={setOpen} title="New habit"><RecordEditor database={database} onSave={records.save} onClose={() => setOpen(false)} /></Modal>}
  </>
}

export function OscillationPage() {
  const preset = usePreset()
  const floorMetrics = useMemo(() => (preset.data?.floors ?? []).filter((item) => item.active).map((floor) => preset.data?.metrics.find((metric) => metric.id === floor.metricId)).filter(Boolean), [preset.data])
  const [metricId, setMetricId] = useState(floorMetrics[0]?.id ?? '')
  return <>
    <PageHeader eyebrow="OSCILLATION MAP" title="See whether the floor is rising or a peak is about to collapse" description="The map separates repeatable minimum performance from temporary ceilings and overlays recovery and resistance evidence." actions={<select value={metricId} onChange={(event) => setMetricId(event.target.value)}>{floorMetrics.map((metric) => <option key={metric!.id} value={metric!.id}>{metric!.name}</option>)}</select>} />
    <Card className="oscillation-card"><OscillationWidget metricId={metricId} /></Card>
  </>
}

export function CalendarSandboxPage() {
  const tasks = useWorkspaceRecords('db_tasks')
  const [editing, setEditing] = useState<EntityRecord>()
  const unscheduled = tasks.records.filter((item) => !item.scheduledStart && item.status !== 'Done')
  const scheduled = tasks.records.filter((item) => item.scheduledStart && item.status !== 'Done').sort((a, b) => String(a.scheduledStart).localeCompare(String(b.scheduledStart)))
  async function schedule(task: EntityRecord, value: string): Promise<void> {
    const start = new Date(value)
    const end = new Date(start.getTime() + Number(task.estimateMinutes ?? 30) * 60_000)
    await tasks.save({ ...task, scheduledStart: start.toISOString(), scheduledEnd: end.toISOString(), status: 'Scheduled' })
  }
  return <>
    <PageHeader eyebrow="NATIVE CALENDAR" title="A task becomes a commitment when it has time" description="Schedule key actions and detect overload using authoritative local records." />
    <div className="calendar-layout">
      <Card><h2>Scheduling inbox</h2>{unscheduled.map((task) => <div className="list-row" key={task.id}><Target size={17} /><div><strong>{String(task.title)}</strong><span>{String(task.estimateMinutes)} minutes</span></div><input className="compact-input" type="datetime-local" onChange={(event) => void schedule(task, event.target.value)} /></div>)}{!unscheduled.length && <Empty>All open tasks are scheduled.</Empty>}</Card>
      <Card><h2>Committed blocks</h2>{scheduled.map((task) => <button className="calendar-block" key={task.id} onClick={() => setEditing(task)}><CalendarClock size={17} /><div><strong>{String(task.title)}</strong><span>{new Date(String(task.scheduledStart)).toLocaleString()} · {String(task.estimateMinutes)} min</span></div></button>)}{!scheduled.length && <Empty>No scheduled work.</Empty>}</Card>
    </div>
    <Modal open={Boolean(editing)} onOpenChange={() => setEditing(undefined)} title="Reschedule commitment"><Field label="New start" type="datetime-local" onChange={(event) => editing && void schedule(editing, event.target.value)} /></Modal>
  </>
}

const propertyTypes: PropertyDefinition['type'][] = ['text', 'rich_text', 'number', 'currency', 'boolean', 'select', 'multi_select', 'date', 'date_range', 'duration', 'status', 'url', 'relation', 'rollup', 'formula', 'progress', 'metric_reference', 'tags']

function PropertyConfigEditor({
  database,
  property,
  databases,
  update
}: {
  database: WorkspaceDatabase
  property: PropertyDefinition
  databases: WorkspaceDatabase[]
  update: (changes: Partial<PropertyDefinition>) => void
}) {
  const relation = database.properties.find((candidate) => candidate.id === String(property.config.relationPropertyId ?? ''))
  const targetDatabase = databases.find((candidate) => candidate.id === relation?.relationDatabaseId)
  const formulaFields = database.properties.filter((candidate) => candidate.id !== property.id && ['number', 'currency', 'duration', 'progress', 'formula', 'rollup'].includes(candidate.type))
  function updateFormula(changes: Record<string, unknown>): void {
    const config = { ...property.config, ...changes }
    const leftField = String(config.leftField ?? formulaFields[0]?.id ?? '')
    const operator = String(config.operator ?? '+') as '+' | '-' | '*' | '/' | '>' | '>=' | '<' | '<=' | '=='
    const rightField = String(config.rightField ?? '')
    const rightValue = Number(config.rightValue ?? 0)
    const ast: FormulaNode = {
      kind: 'binary',
      operator,
      left: { kind: 'field', field: leftField },
      right: rightField ? { kind: 'field', field: rightField } : { kind: 'literal', value: rightValue }
    }
    update({ config: { ...config, ast } })
  }
  if (property.type === 'relation') return <div className="property-config-panel"><label><input type="checkbox" checked={property.config.multiple !== false} onChange={(event) => update({ config: { ...property.config, multiple: event.target.checked } })} /> Allow multiple</label><label><input type="checkbox" checked={property.config.reciprocal === true} onChange={(event) => update({ config: { ...property.config, reciprocal: event.target.checked, reciprocalPropertyId: property.config.reciprocalPropertyId ?? `${database.id}_relation` } })} /> Two-way relation</label>{property.config.reciprocal === true && <input placeholder="Reciprocal property ID" value={String(property.config.reciprocalPropertyId ?? '')} onChange={(event) => update({ config: { ...property.config, reciprocalPropertyId: event.target.value } })} />}</div>
  if (property.type === 'rollup') return <div className="property-config-panel"><select value={String(property.config.relationPropertyId ?? '')} onChange={(event) => update({ config: { ...property.config, relationPropertyId: event.target.value } })}><option value="">Relation property</option>{database.properties.filter((candidate) => candidate.type === 'relation').map((candidate) => <option key={candidate.id} value={candidate.id}>{candidate.name}</option>)}</select><select value={property.rollupPropertyId ?? ''} onChange={(event) => update({ rollupPropertyId: event.target.value })}><option value="">Target property</option>{targetDatabase?.properties.map((candidate) => <option key={candidate.id} value={candidate.id}>{candidate.name}</option>)}</select><select value={String(property.config.aggregation ?? 'show')} onChange={(event) => update({ config: { ...property.config, aggregation: event.target.value } })}>{['show', 'count', 'sum', 'average', 'min', 'max'].map((aggregation) => <option key={aggregation}>{aggregation}</option>)}</select></div>
  if (property.type === 'formula') return <div className="property-config-panel formula-config"><select value={String(property.config.leftField ?? formulaFields[0]?.id ?? '')} onChange={(event) => updateFormula({ leftField: event.target.value })}>{formulaFields.map((candidate) => <option key={candidate.id} value={candidate.id}>{candidate.name}</option>)}</select><select value={String(property.config.operator ?? '+')} onChange={(event) => updateFormula({ operator: event.target.value })}>{['+', '-', '*', '/', '>', '>=', '<', '<=', '=='].map((operator) => <option key={operator}>{operator}</option>)}</select><select value={String(property.config.rightField ?? '')} onChange={(event) => updateFormula({ rightField: event.target.value })}><option value="">Constant</option>{formulaFields.map((candidate) => <option key={candidate.id} value={candidate.id}>{candidate.name}</option>)}</select>{!property.config.rightField && <input type="number" value={String(property.config.rightValue ?? 0)} onChange={(event) => updateFormula({ rightValue: Number(event.target.value) })} />}</div>
  if (property.type === 'status') return <div className="property-config-panel"><label>Completed status<select value={String(property.config.completedOption ?? '')} onChange={(event) => update({ config: { ...property.config, completedOption: event.target.value, semanticOptions: Object.fromEntries(property.options.map((option) => [option, option === event.target.value ? 'completed' : 'open'])) } })}><option value="">Not bound</option>{property.options.map((option) => <option key={option}>{option}</option>)}</select></label></div>
  return null
}

export function BuilderPage() {
  const workspace = useWorkspace()
  const queryClient = useQueryClient()
  const [selectedId, setSelectedId] = useState('')
  const selected = workspace.data?.databases.find((item) => item.id === selectedId) ?? workspace.data?.databases[0]
  const [name, setName] = useState('')
  const [propertyName, setPropertyName] = useState('')
  const [propertyType, setPropertyType] = useState<PropertyDefinition['type']>('text')

  async function createDatabase(): Promise<void> {
    if (!name.trim() || !workspace.data) return
    const id = `db_${crypto.randomUUID()}`
    await window.transcendence.workspace.saveDatabase({
      id,
      workspaceId: String(workspace.data.workspace.id),
      name,
      icon: 'database',
      color: '#60a5fa',
      properties: [{ id: 'title', name: 'Name', type: 'title', required: true, protected: true, options: [], config: {} }],
      archived: false,
      sortOrder: workspace.data.databases.length + 1
    })
    setName('')
    setSelectedId(id)
    await queryClient.invalidateQueries({ queryKey: ['workspace'] })
  }

  async function addProperty(): Promise<void> {
    if (!selected || !propertyName.trim()) return
    const property: PropertyDefinition = {
      id: propertyName.toLowerCase().replace(/[^a-z0-9]+/g, '_'),
      name: propertyName,
      type: propertyType,
      required: false,
      protected: false,
      options: propertyType === 'status' ? ['Backlog', 'Active', 'Done'] : [],
      config: {}
    }
    await window.transcendence.workspace.saveDatabase({ ...selected, properties: [...selected.properties, property] })
    setPropertyName('')
    await queryClient.invalidateQueries({ queryKey: ['workspace'] })
  }

  async function updateDatabase(changes: Partial<WorkspaceDatabase>): Promise<void> {
    if (!selected) return
    await window.transcendence.workspace.saveDatabase({ ...selected, ...changes })
    await queryClient.invalidateQueries({ queryKey: ['workspace'] })
  }

  async function updateProperty(propertyId: string, changes: Partial<PropertyDefinition>): Promise<void> {
    if (!selected) return
    await window.transcendence.workspace.saveDatabase({
      ...selected,
      properties: selected.properties.map((property) => property.id === propertyId ? { ...property, ...changes } : property)
    })
    await queryClient.invalidateQueries({ queryKey: ['workspace'] })
  }

  async function removeProperty(propertyId: string): Promise<void> {
    if (!selected || selected.properties.find((property) => property.id === propertyId)?.protected) return
    await window.transcendence.workspace.saveDatabase({ ...selected, properties: selected.properties.filter((property) => property.id !== propertyId) })
    await queryClient.invalidateQueries({ queryKey: ['workspace'] })
  }

  return <>
    <PageHeader eyebrow="BUILDER MODE" title="Shape the operating system around your goal" description="Create databases, properties, relations, saved views, and dashboards without editing JSON." />
    <div className="builder-layout">
      <Card>
        <h2>Databases</h2>
        <div className="stack-list">{workspace.data?.databases.map((database) => <button className={`builder-item ${database.id === selected?.id ? 'active' : ''}`} key={database.id} onClick={() => setSelectedId(database.id)}><Database size={16} /><span>{database.name}</span><small>{database.properties.length}</small></button>)}</div>
        <div className="inline-add"><input placeholder="New database" value={name} onChange={(event) => setName(event.target.value)} /><Button onClick={() => void createDatabase()}><Plus size={15} /></Button></div>
      </Card>
      <Card>
        {selected ? <>
          <div className="card-heading"><div><span className="eyebrow">SCHEMA</span><h2>{selected.name}</h2></div><StatusBadge>{selected.systemType ?? 'custom'}</StatusBadge></div>
          <div className="schema-meta-grid"><Field label="Database name" defaultValue={selected.name} key={`${selected.id}:name`} onBlur={(event) => void updateDatabase({ name: event.target.value })} /><Field label="Color" type="color" value={selected.color} onChange={(event) => void updateDatabase({ color: event.target.value })} /></div>
          <div className="property-list dynamic">{selected.properties.map((property) => <div key={property.id}><Settings2 size={15} /><input defaultValue={property.name} disabled={property.protected} onBlur={(event) => void updateProperty(property.id, { name: event.target.value })} /><select value={property.type} disabled={property.protected} onChange={(event) => void updateProperty(property.id, { type: event.target.value as PropertyDefinition['type'] })}>{['title', ...propertyTypes].map((type) => <option key={type}>{type}</option>)}</select><label><input type="checkbox" checked={property.required} disabled={property.protected} onChange={(event) => void updateProperty(property.id, { required: event.target.checked })} /> Required</label>{['select', 'multi_select', 'status', 'tags'].includes(property.type) && <input placeholder="Options, comma separated" defaultValue={property.options.join(', ')} onBlur={(event) => void updateProperty(property.id, { options: event.target.value.split(',').map((item) => item.trim()).filter(Boolean) })} />}{property.type === 'relation' && <select value={property.relationDatabaseId ?? ''} onChange={(event) => void updateProperty(property.id, { relationDatabaseId: event.target.value })}><option value="">Related database</option>{workspace.data?.databases.filter((item) => item.id !== selected.id).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>}<PropertyConfigEditor database={selected} property={property} databases={workspace.data?.databases ?? []} update={(changes) => void updateProperty(property.id, changes)} />{property.protected ? <StatusBadge tone="warning">protected</StatusBadge> : <Button variant="ghost" onClick={() => void removeProperty(property.id)}>Remove</Button>}</div>)}</div>
          <div className="property-add"><input placeholder="Property name" value={propertyName} onChange={(event) => setPropertyName(event.target.value)} /><select value={propertyType} onChange={(event) => setPropertyType(event.target.value as PropertyDefinition['type'])}>{propertyTypes.map((type) => <option key={type}>{type}</option>)}</select><Button onClick={() => void addProperty()}>Add property</Button></div>
        </> : <Empty>Select a database.</Empty>}
      </Card>
    </div>
  </>
}
