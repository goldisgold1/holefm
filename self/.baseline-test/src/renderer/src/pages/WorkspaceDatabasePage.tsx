import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, CalendarDays, ChevronDown, ChevronRight, Columns3, GalleryVerticalEnd, GripVertical, List, Pencil, Plus, Search, SlidersHorizontal, SquareCheckBig, Table2, Trash2 } from 'lucide-react'
import type { EntityRecord, PropertyDefinition, SavedView, WorkspaceDatabase } from '@shared/contracts'
import { COMPANY_DATABASE_IDS, companyViewRecords, type CompanyDatabaseId } from '@shared/company'
import { assigneeNames } from '../company-assignees'
import { useEntities, useWorkspace, useWorkspaceRecords } from '../hooks'
import { Button, Card, Empty, ErrorNotice, Field, Modal, StatusBadge } from '../components/ui'
import { GoalInputManager, InputGoalCard } from '../components/InputGoalPlanner'
import { GoalPeriodPicker } from '../components/GoalPeriodPicker'
import { outcomeMetricWindow } from '@shared/outcome-metric'
import { IdentityEvidenceCard, IdentityEvidenceDatabase } from '../components/IdentityEvidencePlanner'
import { DatabaseIcon, DatabaseTable } from '../components/DatabaseTable'
import { BusinessPanel } from '../components/BusinessPanel'
import './database.css'
import './record-editors.css'

function ValueInput({ property, value, setValue }: { property: PropertyDefinition; value: unknown; setValue: (value: unknown) => void }) {
  const related = useWorkspaceRecords(property.type === 'relation' ? property.relationDatabaseId : undefined)
  const [relationSearch, setRelationSearch] = useState('')
  if (property.type === 'boolean') return <input type="checkbox" checked={Boolean(value)} onChange={(event) => setValue(event.target.checked)} />
  if (['number', 'currency', 'duration', 'progress'].includes(property.type)) return <input type="number" step="any" value={String(value ?? '')} onChange={(event) => setValue(event.target.value === '' ? undefined : Number(event.target.value))} />
  if (property.type === 'select' || property.type === 'status') return <select value={String(value ?? property.options[0] ?? '')} onChange={(event) => setValue(event.target.value)}>{property.options.map((option) => <option key={option}>{option}</option>)}</select>
  if (property.type === 'multi_select' || property.type === 'tags') return <input value={Array.isArray(value) ? value.join(', ') : String(value ?? '')} onChange={(event) => setValue(event.target.value.split(',').map((item) => item.trim()).filter(Boolean))} />
  if (property.type === 'relation') {
    const multiple = property.config.multiple !== false
    const selected = Array.isArray(value) ? value.map(String) : value ? [String(value)] : []
    const toggle = (id: string): void => {
      if (!multiple) return setValue(selected[0] === id ? undefined : id)
      setValue(selected.includes(id) ? selected.filter((current) => current !== id) : [...selected, id])
    }
    return <div className="relation-chip-picker"><div className="relation-selected">{selected.map((id) => {
      const record = related.records.find((item) => item.id === id)
      return <button type="button" key={id} onClick={() => toggle(id)}>{String(record?.title ?? id)} <b>×</b></button>
    })}{!selected.length && <span>No linked records</span>}</div><input placeholder={`Search ${property.name.toLowerCase()}...`} value={relationSearch} onChange={(event) => setRelationSearch(event.target.value)} /><div className="relation-options">{related.records.filter((record) => String(record.title ?? '').toLowerCase().includes(relationSearch.toLowerCase())).slice(0, 12).map((record) => <button type="button" className={selected.includes(record.id) ? 'selected' : ''} key={record.id} onClick={() => toggle(record.id)}>{selected.includes(record.id) ? <SquareCheckBig size={11} /> : <Plus size={11} />}{String(record.title ?? record.id)}</button>)}</div></div>
  }
  if (property.type === 'rollup' || property.type === 'formula') return <output>{Array.isArray(value) ? value.join(', ') : String(value ?? '')}</output>
  if (property.type === 'date' || property.type === 'date_range') {
    const timed = property.type === 'date_range' || property.config.semanticRole === 'scheduled_start' || property.config.semanticRole === 'scheduled_end' || property.id === 'scheduledStart' || property.id === 'scheduledEnd'
    return <input type={timed ? 'datetime-local' : 'date'} value={String(value ?? '').slice(0, timed ? 16 : 10)} onChange={(event) => setValue(timed && event.target.value ? new Date(event.target.value).toISOString() : event.target.value)} />
  }
  if (property.type === 'rich_text') return <textarea rows={4} value={String(value ?? '')} onChange={(event) => setValue(event.target.value)} />
  return <input value={String(value ?? '')} onChange={(event) => setValue(event.target.value)} />
}

function FloorStageEditor({ values, setValues }: { values: EntityRecord; setValues: (values: EntityRecord) => void }) {
  const activeStage = Math.max(0, Math.min(4, Number(values.activeStage ?? 0)))
  return <section className="floor-stage-editor">
    <header><div><span>OSCILLATION LADDER</span><h3>Design each Floor and Roof</h3><p>The Roof is the threshold you train toward. Once confirmed, the next band becomes active.</p></div><StatusBadge>Stage {activeStage + 1}</StatusBadge></header>
    <div className="floor-stage-grid">{Array.from({ length: 5 }, (_, index) => {
      const floorKey = `floor${index + 1}`
      const roofKey = `roof${index + 1}`
      const active = index === activeStage
      return <article className={active ? 'active' : ''} key={floorKey}>
        <button onClick={() => setValues({ ...values, activeStage: index })}><span>STAGE {index + 1}</span>{active && <b>Current</b>}</button>
        <label><span>Floor</span><input type="number" step="any" value={String(values[floorKey] ?? '')} placeholder={index === 0 ? String(values.confirmedFloor ?? 0) : 'New baseline'} onChange={(event) => setValues({ ...values, [floorKey]: event.target.value === '' ? undefined : Number(event.target.value) })} /></label>
        <div className="stage-wave"><svg viewBox="0 0 140 42" preserveAspectRatio="none"><path d="M0 31 C14 31 14 9 30 9 S46 32 62 32 S78 10 94 10 S110 31 126 31 L140 31" /></svg></div>
        <label><span>Roof</span><input type="number" step="any" value={String(values[roofKey] ?? '')} placeholder={index === 0 ? String(values.desiredFloor ?? 1) : 'Next threshold'} onChange={(event) => setValues({ ...values, [roofKey]: event.target.value === '' ? undefined : Number(event.target.value) })} /></label>
      </article>
    })}</div>
  </section>
}

function MetricHistoryManager({ metric }: { metric: EntityRecord }) {
  const observations = useEntities('observations')
  const queryClient = useQueryClient()
  const [contributors, setContributors] = useState<Record<string, string>>({})
  useEffect(() => {
    if (metric.companyScope !== 'company') return
    void Promise.all([window.transcendence.company.members(), window.transcendence.company.status()]).then(([members, status]) => {
      setContributors(Object.fromEntries(members.map((member) => [member.deviceId, member.deviceId === status.deviceId ? 'You' : member.deviceName])))
    })
  }, [metric.companyScope])
  const history = observations.records.filter((record) => record.metricId === metric.id).sort((a, b) => String(b.date).localeCompare(String(a.date)))
  const latest = history[0]
  const canonicalTeam = new Map<string, EntityRecord>()
  if (metric.companyScope === 'company') for (const record of history) {
    const key = `${String(record.date)}:${String(record.contributorDeviceId ?? 'legacy')}`
    if (!canonicalTeam.has(key) || String(record.updatedAt ?? '') > String(canonicalTeam.get(key)?.updatedAt ?? '')) canonicalTeam.set(key, record)
  }
  const current = metric.companyScope === 'company' && metric.aggregation === 'sum'
    ? [...canonicalTeam.values()].reduce((sum, record) => sum + Number(record.numericValue ?? (record.booleanValue ? 1 : 0)), 0)
    : latest?.numericValue ?? latest?.booleanValue ?? latest?.textValue ?? 'No data'
  async function update(record: EntityRecord, changes: Partial<EntityRecord>): Promise<void> {
    await observations.save({ ...record, ...changes })
    await queryClient.invalidateQueries()
  }
  async function remove(id: string): Promise<void> {
    await observations.remove(id)
    await queryClient.invalidateQueries()
  }
  return <section className="metric-history-manager"><header><div><span>METRIC HISTORY</span><h3>{metric.companyScope === 'company' && metric.aggregation === 'sum' ? 'Team total' : 'Current'}: {String(current)} {String(metric.unit ?? '')}</h3><p>Edit or delete observations here. Connected floors, goals, and dashboards recalculate immediately.</p></div><StatusBadge>{history.length} logs</StatusBadge></header><div className="metric-history-list">{history.map((record) => <div key={record.id}><input type="date" value={String(record.date).slice(0, 10)} onChange={(event) => void update(record, { date: event.target.value })} />{metric.valueType === 'boolean' ? <select value={String(record.booleanValue ?? false)} onChange={(event) => void update(record, { booleanValue: event.target.value === 'true' })}><option value="true">Done</option><option value="false">Missed</option></select> : metric.valueType === 'text' ? <input value={String(record.textValue ?? '')} onChange={(event) => void update(record, { textValue: event.target.value })} /> : <input type="number" step="any" value={String(record.numericValue ?? '')} onChange={(event) => void update(record, { numericValue: Number(event.target.value) })} />}<span>{String(metric.unit ?? '')}</span>{metric.companyScope === 'company' && <small>{contributors[String(record.contributorDeviceId ?? '')] ?? 'Original member'}</small>}<button aria-label={`Delete log ${String(record.date)}`} onClick={() => void remove(record.id)}><Trash2 size={13} /></button></div>)}{!history.length && <Empty>No observations logged for this metric.</Empty>}</div></section>
}

function HabitSetupEditor({ database, values, setValues }: { database: WorkspaceDatabase; values: EntityRecord; setValues: (values: EntityRecord) => void }) {
  const property = (id: string): PropertyDefinition | undefined => database.properties.find((item) => item.id === id)
  const set = (id: string, value: unknown): void => setValues({ ...values, [id]: value })
  const valueType = String(values.valueType ?? 'boolean')
  const schedule = String(values.scheduleType ?? 'daily')
  const targetLabel = valueType === 'boolean' ? 'One check completes it' : valueType === 'duration' ? 'Minutes to complete' : 'Amount to complete'
  return <section className="habit-setup-editor">
    <header><div><span>HABIT SETUP</span><h3>Define the repeatable action</h3><p>Tick it on the dashboard when complete. Click it again to undo today.</p></div><select aria-label="Habit status" value={String(values.status ?? 'Active')} onChange={(event) => set('status', event.target.value)}><option value="Active">Active</option><option value="Paused">Paused</option><option value="Done">Archived</option></select></header>
    <div className="habit-choice-grid">
      <label><span>Tracking style</span><select value={valueType} onChange={(event) => set('valueType', event.target.value)}><option value="boolean">Simple check</option><option value="count">Count repetitions</option><option value="duration">Track minutes</option><option value="quantity">Track a quantity</option><option value="range">Stay inside a range</option></select><small>{valueType === 'boolean' ? 'Best for yes/no routines such as reading or sleeping early.' : 'The dashboard completes it when the minimum is reached.'}</small></label>
      <label><span>When it repeats</span><select value={schedule} onChange={(event) => set('scheduleType', event.target.value)}><option value="daily">Every day</option><option value="weekdays">Weekdays</option><option value="weekly_quota">Weekly quota</option><option value="interval">Repeating interval</option><option value="custom">Custom schedule</option></select><small>Only due habits should count toward your consistency.</small></label>
      {valueType !== 'boolean' && <label><span>Minimum</span><input type="number" step="any" value={String(values.minimum ?? '')} placeholder="Minimum that counts" onChange={(event) => set('minimum', event.target.value === '' ? undefined : Number(event.target.value))} /><small>{targetLabel}</small></label>}
      {valueType !== 'boolean' && <label><span>Target</span><input type="number" step="any" value={String(values.target ?? '')} placeholder="Ideal target" onChange={(event) => set('target', event.target.value === '' ? undefined : Number(event.target.value))} /><small>Optional stretch target shown on dashboards.</small></label>}
    </div>
    <div className="habit-connections">
      <div><span>CONNECTIONS</span><p>Connect this habit to a goal or metric only when it genuinely produces evidence.</p></div>
      {property('goalId') && <label><span>Goal</span><ValueInput property={property('goalId')!} value={values.goalId} setValue={(value) => set('goalId', value)} /></label>}
      {property('metricId') && <label><span>Metric</span><ValueInput property={property('metricId')!} value={values.metricId} setValue={(value) => set('metricId', value)} /></label>}
      <label className="habit-toggle-row"><input type="checkbox" checked={Boolean(values.contributesToFloor)} onChange={(event) => set('contributesToFloor', event.target.checked)} /><span><b>Feed its linked metric and floors</b><small>When enabled, today’s habit value becomes metric evidence.</small></span></label>
    </div>
    <div className="habit-energy-row">
      <label><span>Energy effect</span><select value={String(values.energyEffect ?? 'neutral')} onChange={(event) => set('energyEffect', event.target.value)}><option value="neutral">Neutral</option><option value="drain">Drains battery</option><option value="recovery">Restores battery</option></select></label>
      <label><span>Points per completion</span><input type="number" min="0" step="any" value={String(values.energyPoints ?? 0)} onChange={(event) => set('energyPoints', Number(event.target.value))} /></label>
    </div>
  </section>
}

function MetricEnergyEditor({ values, setValues }: { values: EntityRecord; setValues: (values: EntityRecord) => void }) {
  const effect = String(values.energyEffect ?? 'neutral')
  const set = (id: string, value: unknown): void => setValues({ ...values, [id]: value })
  return <section className="metric-energy-editor">
    <header><div><span>ENERGY & DASHBOARD</span><h3>Decide what this trackable changes</h3><p>The logged value can drain or restore Daily Battery. Neutral evidence never changes energy.</p></div></header>
    <div className="metric-energy-grid">
      <label className="habit-toggle-row"><input type="checkbox" checked={Boolean(values.showInDailyScorecard)} onChange={(event) => set('showInDailyScorecard', event.target.checked)} /><span><b>Show in Daily Scorecard</b><small>Track this value directly from the dashboard.</small></span></label>
      <label className="habit-toggle-row"><input type="checkbox" checked={Boolean(values.showInTodayOutput)} onChange={(event) => set('showInTodayOutput', event.target.checked)} /><span><b>Show in Today's Output</b><small>Use this as a visible attack/output target.</small></span></label>
      <label><span>Energy effect</span><select value={effect} onChange={(event) => set('energyEffect', event.target.value)}><option value="neutral">Neutral evidence</option><option value="drain">Drains energy</option><option value="recovery">Restores energy</option></select><small>{effect === 'drain' ? 'Each logged unit reduces Daily Battery.' : effect === 'recovery' ? 'Each logged unit recharges Daily Battery.' : 'Logging this metric does not change energy.'}</small></label>
      <label><span>Energy points per unit</span><input type="number" min="0" step="any" disabled={effect === 'neutral'} value={String(values.energyPointsPerUnit ?? values.energyCostPerUnit ?? 0)} onChange={(event) => set('energyPointsPerUnit', Number(event.target.value))} /><small>Example: 0.1 per deep-work minute, or 5 per completed recovery.</small></label>
    </div>
  </section>
}

function RecoveryMethodEditor({ values, setValues }: { values: EntityRecord; setValues: (values: EntityRecord) => void }) {
  const set = (id: string, value: unknown): void => setValues({ ...values, [id]: value })
  return <section className="metric-energy-editor">
    <header><div><span>RECOVERY METHOD</span><h3>Configure the recovery contract</h3><p>Completing it restores reserves. Scheduling it and failing to complete it applies the missed penalty.</p></div></header>
    <div className="metric-energy-grid">
      <label><span>Duration</span><input type="number" min="1" value={String(values.durationMinutes ?? 30)} onChange={(event) => set('durationMinutes', Number(event.target.value))} /><small>Expected minutes reserved for this method.</small></label>
      <label><span>Daily Battery recharge</span><input type="number" min="0" value={String(values.dailyRechargePoints ?? 6)} onChange={(event) => set('dailyRechargePoints', Number(event.target.value))} /><small>Immediate capacity restored today, capped across all recovery.</small></label>
      <label><span>Long-Term reserve recovery</span><input type="number" min="0" value={String(values.reserveRecoveryPoints ?? 4)} onChange={(event) => set('reserveRecoveryPoints', Number(event.target.value))} /><small>Reduces accumulated fatigue debt; does not directly refill today twice.</small></label>
      <label><span>Missed recovery penalty</span><input type="number" min="0" value={String(values.missedPenalty ?? 5)} onChange={(event) => set('missedPenalty', Number(event.target.value))} /><small>Additional recovery debt when the commitment expires.</small></label>
      <label><span>Offer when risk is</span><select value={String(values.minimumRisk ?? 'rising')} onChange={(event) => set('minimumRisk', event.target.value)}><option value="rising">Rising</option><option value="high">High</option><option value="critical">Critical</option></select><small>Minimum crash-risk state before recommending it.</small></label>
    </div>
  </section>
}

function GameRulesEditor({ values, setValues }: { values: EntityRecord; setValues: (values: EntityRecord) => void }) {
  const set = (id: string, value: unknown): void => setValues({ ...values, [id]: value })
  const number = (id: string, label: string, help: string, fallback: number) => <label><span>{label}</span><input type="number" min="0" step="any" value={String(values[id] ?? fallback)} onChange={(event) => set(id, Number(event.target.value))} /><small>{help}</small></label>
  return <section className="metric-energy-editor"><header><div><span>GAME ECONOMY</span><h3>Design the evidence loop</h3><p>Reward proof, difficult action, identity, and floor growth. Recovery safety can still reduce currency efficiency.</p></div></header><div className="metric-energy-grid">
    {number('baseXpRequirement', 'Base XP requirement', 'Starting XP cost used when a level has no explicit requirement.', 100)}
    {number('levelCurveMultiplier', 'Global level curve', 'Multiplies the XP requirement for each later level.', 1.45)}
    {number('coinPerXp', 'Coins per XP', 'Common spendable currency earned from verified XP.', 0.2)}
    {number('gemChancePercent', 'Bonus gem chance %', 'Rare deterministic bonus chance on evidence rewards.', 2)}
    {number('keyActionMultiplier', 'Key-action multiplier', 'Extra reward for actions marked as strategically important.', 1.5)}
    {number('identityMultiplier', 'Identity-proof multiplier', 'Extra reward for evidence that reinforces an identity.', 1.25)}
    {number('floorPromotionMultiplier', 'Floor-growth multiplier', 'Extra reward for next-floor reps and promotions.', 2)}
    {number('streakBonusPercent', 'Streak bonus % / day', 'Optional escalating consistency reward.', 2)}
    {number('maxStreakBonusPercent', 'Maximum streak bonus %', 'Caps streak rewards so the economy remains meaningful.', 20)}
    <label className="habit-toggle-row"><input type="checkbox" checked={values.fatigueRewardsEnabled !== false} onChange={(event) => set('fatigueRewardsEnabled', event.target.checked)} /><span><b>Fatigue affects currency rewards</b><small>Low energy reduces XP, coins, and gems, while real goal and floor progress remains credited.</small></span></label>
  </div></section>
}

function LevelEconomyEditor({ values, setValues }: { values: EntityRecord; setValues: (values: EntityRecord) => void }) {
  const set = (id: string, value: unknown): void => setValues({ ...values, [id]: value })
  return <section className="metric-energy-editor"><header><div><span>LEVEL CONTRACT</span><h3>Define the promotion threshold</h3><p>Levels can require both XP and behavioral evidence. Explicit XP overrides the global curve.</p></div></header><div className="metric-energy-grid">
    <label><span>XP required</span><input type="number" min="0" value={String(values.requiredXp ?? 0)} onChange={(event) => set('requiredXp', Number(event.target.value))} /><small>Total verified XP required to reach this level.</small></label>
    <label><span>Next-level XP multiplier</span><input type="number" min="1" step="any" value={String(values.xpRequirementMultiplier ?? 1.45)} onChange={(event) => set('xpRequirementMultiplier', Number(event.target.value))} /><small>Design hint for the next level's requirement.</small></label>
    <label><span>Earned reward multiplier</span><input type="number" min="0" step="any" value={String(values.rewardMultiplier ?? 1)} onChange={(event) => set('rewardMultiplier', Number(event.target.value))} /><small>Currency efficiency unlocked at this level.</small></label>
    <label><span>Promotion coins</span><input type="number" min="0" value={String(values.promotionCoins ?? 0)} onChange={(event) => set('promotionCoins', Number(event.target.value))} /><small>Coins granted by a future promotion-claim workflow.</small></label>
    <label><span>Promotion gems</span><input type="number" min="0" value={String(values.promotionGems ?? 0)} onChange={(event) => set('promotionGems', Number(event.target.value))} /><small>Rare currency assigned to this promotion.</small></label>
  </div></section>
}

export function ProjectTaskManager({ project }: { project: EntityRecord }) {
  const tasks = useWorkspaceRecords('db_tasks')
  const [title, setTitle] = useState('')
  const [newTaskStatus, setNewTaskStatus] = useState('Backlog')
  const [openGroups, setOpenGroups] = useState<Set<string>>(new Set(['Backlog', 'Active', 'Scheduled', 'Doing', 'Done', 'Paused']))
  const statuses = ['Backlog', 'Active', 'Scheduled', 'Doing', 'Done', 'Paused']
  const related = tasks.records.filter((task) => Array.isArray(task.projectId) ? task.projectId.includes(project.id) : task.projectId === project.id)
  const completed = related.filter((task) => task.status === 'Done').length
  const progress = related.length ? Math.round(completed / related.length * 100) : 0
  async function createTask(status = newTaskStatus): Promise<void> {
    const clean = title.trim()
    if (!clean) return
    await tasks.save({ id: crypto.randomUUID(), title: clean, status, projectId: project.id, successCondition: clean, estimateMinutes: 30, taskType: 'Output', difficulty: 'Standard' })
    setTitle('')
  }
  function toggleGroup(status: string): void {
    setOpenGroups((current) => {
      const next = new Set(current)
      if (next.has(status)) next.delete(status)
      else next.add(status)
      return next
    })
  }
  async function moveTask(taskId: string, status: string): Promise<void> {
    const task = related.find((item) => item.id === taskId)
    if (task) await tasks.save({ ...task, status })
  }
  return <section className="project-record-task-manager">
    <header><div><span>PROJECT DATABASE</span><h3>Task Manager</h3><p>Create and run the work without leaving this project.</p></div><div className="project-task-summary"><strong>{progress}%</strong><span>{completed} of {related.length} complete</span></div></header>
    <div className="project-task-progress-bar"><div style={{ width: `${progress}%` }} /></div>
    <div className="project-task-tabs"><button className="active"><SquareCheckBig size={13} /> Tasks <b>{related.length}</b></button><button>Grouped by status</button></div>
    <label className="project-task-quick-add"><Plus size={14} /><input aria-label={`Create task inside ${String(project.title)}`} placeholder="Add a task to this project..." value={title} onChange={(event) => setTitle(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') void createTask() }} /><select aria-label="New task status" value={newTaskStatus} onChange={(event) => setNewTaskStatus(event.target.value)}>{statuses.map((status) => <option key={status}>{status}</option>)}</select><button onClick={() => void createTask()}>New</button></label>
    <div className="project-task-groups">{statuses.map((status) => {
      const group = related.filter((task) => task.status === status)
      const open = openGroups.has(status)
      return <section key={status} onDragOver={(event) => event.preventDefault()} onDrop={(event) => void moveTask(event.dataTransfer.getData('project-task'), status)}><button className="project-task-group-title" onClick={() => toggleGroup(status)}>{open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}<span>{status}</span><b>{group.length}</b><small>Drop tasks here</small></button>{open && <div>{group.map((task) => <div className="project-record-task" draggable onDragStart={(event) => event.dataTransfer.setData('project-task', task.id)} key={task.id}><GripVertical className="task-drag-handle" size={13} /><button aria-label={`Complete ${String(task.title)}`} className={task.status === 'Done' ? 'done' : ''} onClick={() => void tasks.save({ ...task, status: task.status === 'Done' ? 'Backlog' : 'Done' })}><SquareCheckBig size={13} /></button><input aria-label={`Task title ${String(task.title)}`} value={String(task.title)} onChange={(event) => void tasks.save({ ...task, title: event.target.value })} /><select aria-label={`Task status ${String(task.title)}`} value={String(task.status)} onChange={(event) => void tasks.save({ ...task, status: event.target.value })}>{statuses.map((option) => <option key={option}>{option}</option>)}</select><input className="project-task-date" aria-label={`Schedule ${String(task.title)}`} type="datetime-local" value={String(task.scheduledStart ?? '').slice(0, 16)} onChange={(event) => void tasks.save({ ...task, scheduledStart: event.target.value ? new Date(event.target.value).toISOString() : undefined })} /><button className="project-task-archive" aria-label={`Archive ${String(task.title)}`} onClick={() => void tasks.archive(task.id)}><Trash2 size={12} /></button></div>)}</div>}</section>
    })}</div>
  </section>
}

function OutcomeGoalRewardEditor({ values, setValues }: { values: EntityRecord; setValues: (values: EntityRecord) => void }) {
  return <section className="outcome-goal-reward-editor">
    <header><div><span>COMPLETION REWARD</span><h3>Make the outcome worth breaching</h3><p>Paid once when you use Mark done on the Active Goal card.</p></div><StatusBadge>One-time</StatusBadge></header>
    <div>
      <label><span>XP</span><input type="number" min="0" step="1" value={String(values.xpReward ?? 0)} onChange={(event) => setValues({ ...values, xpReward: Math.max(0, Math.round(Number(event.target.value) || 0)) })} /><small>Added to level progress.</small></label>
      <label><span>Coins</span><input type="number" min="0" step="1" value={String(values.coinReward ?? 0)} onChange={(event) => setValues({ ...values, coinReward: Math.max(0, Math.round(Number(event.target.value) || 0)) })} /><small>Added to your reward wallet.</small></label>
    </div>
    <label className="outcome-goal-market-unlock"><input type="checkbox" checked={values.unlocksUnlimitedRewardMarket === true} onChange={(event) => setValues({ ...values, unlocksUnlimitedRewardMarket: event.target.checked })} /><span><b>Unlock unlimited Reward Market spending</b><small>When this Output Goal is marked Done, the 1,000-Coin monthly Market cap is removed for that completion month.</small></span></label>
  </section>
}

function OutcomeGoalMetricEditor({ values, setValues, metrics }: { values: EntityRecord; setValues: (values: EntityRecord) => void; metrics: EntityRecord[] }) {
  const selectedId = Array.isArray(values.metricId) ? String(values.metricId[0] ?? '') : String(values.metricId ?? '')
  const available = metrics.filter((metric) => metric.valueType !== 'text' && (values.companyScope !== 'company' || metric.companyScope === 'company'))
  const selected = available.find((metric) => metric.id === selectedId)
  const window = selected ? outcomeMetricWindow(values, selected) : 'current_month'
  const direction = values.goalMetricDirection === 'lower_better' || values.goalMetricDirection === 'higher_better'
    ? values.goalMetricDirection : selected?.direction === 'lower_better' ? 'lower_better' : 'higher_better'
  return <section className="outcome-metric-editor">
    <header><strong>Result metric</strong><small>Only a linked metric drives this Output Goal’s progress bar.</small></header>
    <label>Track metric<select value={selectedId} onChange={(event) => {
      const metric = available.find((item) => item.id === event.target.value)
      const metricTarget = Number(metric?.target ?? metric?.targetMax ?? metric?.targetMin)
      setValues({ ...values, metricId: metric?.id, goalMetricWindow: metric ? outcomeMetricWindow({ id: values.id }, metric) : undefined,
        target: metric && Number(values.target ?? 1) === 1 && Number.isFinite(metricTarget) ? metricTarget : values.target,
        goalMetricDirection: metric?.direction === 'lower_better' ? 'lower_better' : 'higher_better' })
    }}><option value="">No metric · no progress bar</option>{selectedId && !selected && <option value={selectedId} disabled>Linked metric unavailable here</option>}{available.map((metric) => <option key={metric.id} value={metric.id}>{String(metric.title ?? metric.name ?? metric.id)}{metric.companyScope === 'company' ? ' · Company' : ' · Mine'}</option>)}</select></label>
    {selected && <><div className="outcome-metric-fields">
      <label>Target ({String(selected.unit ?? 'units')})<input type="number" step="any" value={String(values.target ?? '')} onChange={(event) => setValues({ ...values, target: event.target.value === '' ? undefined : Number(event.target.value) })} /></label>
      <label>Baseline (optional)<input type="number" step="any" value={String(values.baseline ?? '')} placeholder={direction === 'lower_better' ? 'First reading' : '0'} onChange={(event) => setValues({ ...values, baseline: event.target.value === '' ? undefined : Number(event.target.value) })} /></label>
      <label>Direction<select value={direction} onChange={(event) => setValues({ ...values, goalMetricDirection: event.target.value })}><option value="higher_better">Increase toward target</option><option value="lower_better">Decrease toward target</option></select></label>
      <label>Use readings from<select value={window} onChange={(event) => setValues({ ...values, goalMetricWindow: event.target.value })}><option value="current_month">Current month</option><option value="goal_period">Whole goal period</option><option value="latest">Latest reading</option></select></label>
    </div><small>For monthly profit, use Current month. For body-fat %, use Latest reading and Decrease toward target.</small></>}
    {values.companyScope === 'company' && !available.length && <small>Create or share a Company metric first; private metrics cannot be attached to a Company goal.</small>}
    {selectedId && !selected && <small className="outcome-metric-warning">This metric is missing or private. Choose an available metric to track this goal.</small>}
  </section>
}

export function RecordPanel({ database, record, save, close, initialScope = 'personal' }: { database: WorkspaceDatabase; record?: EntityRecord; save: (record: EntityRecord) => Promise<unknown>; close: () => void; initialScope?: 'personal' | 'company' }) {
  const metricRecords = useWorkspaceRecords('db_metrics')
  const companyStatus = useQuery({ queryKey: ['company', 'status'], queryFn: () => window.transcendence.company.status(), staleTime: 10_000 })
  const companyMembers = useQuery({ queryKey: ['company', 'members'], queryFn: () => window.transcendence.company.members(), staleTime: 10_000 })
  const defaults: EntityRecord = database.id === 'db_tasks'
    ? { id: crypto.randomUUID(), status: 'Backlog', successCondition: 'Complete the task.', estimateMinutes: 30, taskType: 'Output', difficulty: 'Standard' }
    : database.id === 'db_projects'
      ? { id: crypto.randomUUID(), status: 'Active', outcome: 'Define the intended outcome.', priority: 'Primary', progress: 0 }
      : database.id === 'db_goals'
        ? { id: crypto.randomUUID(), status: 'Active', target: 1, completionCriteria: 'Define the completed outcome.', xpReward: 200, coinReward: 20 }
      : database.id === 'db_input_goals'
        ? { id: crypto.randomUUID(), status: 'Active', metricIds: [], floorIds: [], projectIds: [], taskIds: [], habitIds: [], workflowStepIds: [], sourceTargets: {}, progressMode: 'average_completion', weight: 1 }
      : database.id === 'db_identity_votes'
        ? { id: crypto.randomUUID(), status: 'Active', domainId: 'discipline', category: 'custom', required: false, weight: 1, adoptionThreshold: 100, metricIds: [], floorIds: [], projectIds: [], taskIds: [], habitIds: [], recoveryMethodIds: [], workflowStepIds: [], evidenceRules: {} }
      : database.id === 'db_habits'
        ? { id: crypto.randomUUID(), status: 'Active', valueType: 'boolean', scheduleType: 'daily', minimum: 1, target: 1, contributesToFloor: false, energyEffect: 'neutral', energyPoints: 0 }
      : database.id === 'db_metrics'
        ? { id: crypto.randomUUID(), status: 'Active', valueType: 'number', direction: 'higher_better', aggregation: 'sum', showInDailyScorecard: false, showInTodayOutput: false, energyEffect: 'neutral', energyPointsPerUnit: 0 }
      : database.id === 'db_recovery_methods'
        ? { id: crypto.randomUUID(), status: 'Active', durationMinutes: 30, dailyRechargePoints: 6, reserveRecoveryPoints: 4, missedPenalty: 5, minimumRisk: 'rising' }
      : { id: crypto.randomUUID() }
  const [values, setValues] = useState<EntityRecord>(record ?? {
    ...defaults, companyScope: initialScope,
    ...(initialScope === 'company' && companyStatus.data?.deviceId ? { assigneeDeviceIds: [companyStatus.data.deviceId] } : {})
  })
  const [showAll, setShowAll] = useState((Boolean(record) && database.id !== 'db_habits') || !['db_tasks', 'db_projects', 'db_habits'].includes(database.id))
  const [error, setError] = useState<unknown>()
  useEffect(() => {
    if (!record) return
    const timer = window.setTimeout(() => { void save(values).catch(setError) }, 500)
    return () => window.clearTimeout(timer)
  // The save callback is supplied by the stable workspace-record hook.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [values, record])
  async function submit() {
    try {
      const candidate = values.companyScope === 'company' && !record && !Array.isArray(values.assigneeDeviceIds)
        ? { ...values, assigneeDeviceIds: companyStatus.data?.deviceId ? [companyStatus.data.deviceId] : [] }
        : values
      if (!record && candidate.companyScope === 'company' && COMPANY_DATABASE_IDS.includes(database.id as CompanyDatabaseId)) {
        await save({ ...candidate, companyScope: 'personal' })
        await window.transcendence.company.share(database.id as CompanyDatabaseId, candidate.id)
        close()
        return
      }
      await save(candidate)
      close()
    } catch (cause) {
      setError(cause)
    }
  }
  async function shareWithCompany(): Promise<void> {
    if (!record || !COMPANY_DATABASE_IDS.includes(database.id as CompanyDatabaseId)) return
    try {
      await save(values)
      await window.transcendence.company.share(database.id as CompanyDatabaseId, record.id)
      setValues((current) => ({ ...current, companyScope: 'company' }))
    } catch (cause) { setError(cause) }
  }
  async function moveToMy(): Promise<void> {
    if (!record || !COMPANY_DATABASE_IDS.includes(database.id as CompanyDatabaseId)) return
    try {
      await window.transcendence.company.unshare(database.id as CompanyDatabaseId, record.id)
      close()
    } catch (cause) { setError(cause) }
  }
  const properties = database.properties.filter((property) => property.id !== 'title' && !property.protected)
  const basicIds = database.id === 'db_tasks' ? ['status', 'projectId', 'scheduledStart'] : ['status', 'priority', 'deadline']
  const habitGuidedIds = ['status', 'valueType', 'scheduleType', 'minimum', 'target', 'metricId', 'goalId', 'contributesToFloor', 'energyEffect', 'energyPoints']
  const metricGuidedIds = ['showInTodayOutput', 'showInDailyScorecard', 'energyMode', 'energyCostPerUnit', 'energyEffect', 'energyPointsPerUnit']
  const recoveryGuidedIds = ['durationMinutes', 'dailyRechargePoints', 'reserveRecoveryPoints', 'missedPenalty', 'minimumRisk']
  const levelGuidedIds = ['requiredXp', 'xpRequirementMultiplier', 'rewardMultiplier', 'promotionCoins', 'promotionGems']
  const gameGuidedIds = ['baseXpRequirement', 'levelCurveMultiplier', 'coinPerXp', 'gemChancePercent', 'keyActionMultiplier', 'identityMultiplier', 'floorPromotionMultiplier', 'streakBonusPercent', 'maxStreakBonusPercent', 'fatigueRewardsEnabled']
  const visibleProperties = database.id === 'db_habits'
    ? showAll ? properties.filter((property) => !habitGuidedIds.includes(property.id)) : []
    : database.id === 'db_metrics'
      ? properties.filter((property) => !metricGuidedIds.includes(property.id))
      : database.id === 'db_recovery_methods'
        ? properties.filter((property) => !recoveryGuidedIds.includes(property.id))
      : database.id === 'db_levels'
        ? properties.filter((property) => !levelGuidedIds.includes(property.id))
      : database.id === 'db_game_rules'
        ? properties.filter((property) => !gameGuidedIds.includes(property.id))
    : showAll ? properties.filter((property) => database.id !== 'db_goals' || !['xpReward', 'coinReward', 'progressPercent', 'metricId', 'goalMetricWindow', 'goalMetricDirection', 'baseline', 'target', 'currentValue'].includes(property.id)) : properties.filter((property) => basicIds.includes(property.id))
  const enhanced = ['db_projects', 'db_goals', 'db_input_goals', 'db_identity_votes', 'db_metrics', 'db_habits', 'db_recovery_methods', 'db_levels', 'db_game_rules'].includes(database.id)
  const stageProperty = (id: string): boolean => id === 'activeStage' || /^floor[1-5]$|^roof[1-5]$/.test(id)
  const plannerProperty = (id: string): boolean => ['metricIds', 'floorIds', 'projectIds', 'taskIds', 'habitIds', 'recoveryMethodIds', 'workflowStepIds', 'evidenceType', 'evidenceSourceId', 'evidenceRules'].includes(id)
  function updateProperty(property: PropertyDefinition, value: unknown): void {
    const next = { ...values, [property.id]: value }
    if (database.id === 'db_metrics' && property.id === 'valueType' && value === 'boolean') {
      Object.assign(next, { aggregation: 'percent_true', unit: 'Yes / No', direction: 'higher_better' })
    }
    if (database.id === 'db_floors' && property.id === 'metricIds') {
      const selected = Array.isArray(value) ? value.map(String) : value ? [String(value)] : []
      const selectedMetrics = metricRecords.records.filter((metric) => selected.includes(metric.id))
      const allBoolean = selectedMetrics.length > 0 && selectedMetrics.every((metric) => metric.valueType === 'boolean')
      Object.assign(next, {
        metricId: selected[0] ?? next.metricId,
        method: selected.length > 1 ? 'rolling_average' : allBoolean ? 'compliance_rate' : next.method,
        currentFloorMethod: selected.length > 1 ? 'rolling_average' : allBoolean ? 'compliance_rate' : next.currentFloorMethod,
        desiredFloor: selected.length > 1 || allBoolean ? Number(next.desiredFloor ?? 80) : next.desiredFloor,
        confirmedFloor: selected.length > 1 || allBoolean ? Number(next.confirmedFloor ?? 0) : next.confirmedFloor
      })
    }
    if (database.id === 'db_floors' && property.id === 'habitIds') {
      Object.assign(next, {
        method: 'rolling_average',
        currentFloorMethod: 'rolling_average',
        desiredFloor: Number(next.desiredFloor ?? 80),
        confirmedFloor: Number(next.confirmedFloor ?? 0)
      })
    }
    setValues(next)
  }
  const actionBar = <div className={`dialog-actions record-editor-actions${record ? '' : ' record-editor-floating-actions'}`}>
    {record
      ? <><span className="autosave-indicator">Changes autosave</span><Button variant="secondary" onClick={() => void submit()}>Save & close</Button></>
      : <><Button variant="secondary" onClick={close}>Cancel</Button><Button onClick={() => void submit()}>{database.id === 'db_habits' ? 'Create habit' : 'Create record'}</Button></>}
  </div>
  return <div className={`${enhanced || database.id === 'db_floors' ? 'project-record-panel' : ''}${record ? '' : ' record-panel-new'}`}>
    <div className="workspace-record-editor">
      <div className="record-editor-icon"><DatabaseIcon database={database} size={20} /></div>
      <input className="record-title-input" placeholder="Untitled" value={String(values.title ?? '')} onChange={(event) => setValues({ ...values, title: event.target.value })} />
      {!record && COMPANY_DATABASE_IDS.includes(database.id as CompanyDatabaseId) && <label className="workspace-property-row"><span><b>Workspace</b><small>Choose where this item belongs</small></span><select value={values.companyScope === 'company' ? 'company' : 'personal'} onChange={(event) => setValues({ ...values, companyScope: event.target.value, assigneeDeviceIds: event.target.value === 'company' && companyStatus.data?.deviceId ? [companyStatus.data.deviceId] : [] })}><option value="personal">My</option><option value="company">Company</option></select></label>}
      {values.companyScope === 'company' && COMPANY_DATABASE_IDS.includes(database.id as CompanyDatabaseId) && <div className="record-setup-note"><strong>Assigned to</strong><span>{(companyMembers.data ?? []).map((member) => <label key={member.deviceId} style={{ marginRight: 12 }}><input type="checkbox" checked={Array.isArray(values.assigneeDeviceIds) && values.assigneeDeviceIds.includes(member.deviceId)} onChange={(event) => { const next = new Set(Array.isArray(values.assigneeDeviceIds) ? values.assigneeDeviceIds.map(String) : []); if (event.target.checked) next.add(member.deviceId); else next.delete(member.deviceId); setValues({ ...values, assigneeDeviceIds: [...next] }) }} /> {member.deviceId === companyStatus.data?.deviceId ? 'Me' : member.deviceName}</label>)}</span></div>}
      {record && COMPANY_DATABASE_IDS.includes(database.id as CompanyDatabaseId) && <div className="record-setup-note"><strong>{values.companyScope === 'company' ? 'Company' : 'Personal'}</strong><span>{values.companyScope === 'company'
        ? window.transcendence.runtime.kind === 'web' ? 'Visible to everyone in your organization.' : 'Visible to paired Company members.'
        : window.transcendence.runtime.kind === 'web' ? 'Private to you until shared. Sharing disconnects personal-only links.' : 'Only on this PC until shared. Sharing disconnects personal-only links.'}</span>{values.companyScope !== 'company' ? <Button variant="secondary" onClick={() => void shareWithCompany()}>Share with Company</Button> : ['db_goals', 'db_input_goals', 'db_metrics'].includes(database.id) ? <Button variant="secondary" onClick={() => void moveToMy()}>Move to My</Button> : null}</div>}
      {database.id === 'db_metrics' && <><div className="record-setup-note"><strong>Metric setup</strong><span>Use Yes / No for binary evidence. It automatically aggregates as Percent true.</span></div><MetricEnergyEditor values={values} setValues={setValues} /></>}
      {database.id === 'db_habits' && <HabitSetupEditor database={database} values={values} setValues={setValues} />}
      {database.id === 'db_recovery_methods' && <RecoveryMethodEditor values={values} setValues={setValues} />}
      {database.id === 'db_goals' && <GoalPeriodPicker values={values} setValues={setValues} kind="outcome" />}
      {database.id === 'db_goals' && <OutcomeGoalMetricEditor values={values} setValues={setValues} metrics={metricRecords.records} />}
      {database.id === 'db_goals' && <OutcomeGoalRewardEditor values={values} setValues={setValues} />}
      {database.id === 'db_input_goals' && !record && <GoalPeriodPicker values={values} setValues={setValues} kind="input" />}
      {database.id === 'db_levels' && <LevelEconomyEditor values={values} setValues={setValues} />}
      {database.id === 'db_game_rules' && <GameRulesEditor values={values} setValues={setValues} />}
      {database.id === 'db_floors' && <div className="record-setup-note"><strong>Composite evidence</strong><span>Select any combination of metrics and habits. Average rewards balance; Minimum requires every selected source to hold.</span></div>}
      {visibleProperties.filter((property) => (database.id !== 'db_floors' || !stageProperty(property.id)) && (database.id !== 'db_identity_votes' || !plannerProperty(property.id))).map((property) => <label className="workspace-property-row" key={property.id}><span><b>{property.name}</b>{property.id === 'aggregation' && values.valueType === 'boolean' ? <small>Percent of Yes logs</small> : property.id === 'energyEffect' ? <small>Neutral, drain, or recovery</small> : property.id === 'energyPoints' ? <small>Battery points when completed</small> : null}</span><ValueInput property={property} value={values[property.id]} setValue={(value) => updateProperty(property, value)} /></label>)}
      {!showAll && <button className="show-more-properties" onClick={() => setShowAll(true)}>{database.id === 'db_habits' ? 'Advanced properties' : 'Show all properties'}</button>}
    </div>
    {database.id === 'db_floors' && <FloorStageEditor values={values} setValues={setValues} />}
    {database.id === 'db_projects' && record && <ProjectTaskManager project={values} />}
    {database.id === 'db_goals' && record && <GoalInputManager goal={values} />}
    {database.id === 'db_input_goals' && record && <div className="standalone-input-goal-editor"><InputGoalCard input={values} /></div>}
    {database.id === 'db_identity_votes' && record && <div className="standalone-input-goal-editor"><IdentityEvidenceCard identity={values} onChange={(changes) => setValues((current) => ({ ...current, ...changes }))} /></div>}
    {database.id === 'db_metrics' && record && <MetricHistoryManager metric={values} />}
    {enhanced && !record && <div className="project-task-save-hint">Create this record once, then every edit autosaves.</div>}
    <ErrorNotice error={error} />
    {actionBar}
  </div>
}

function viewIcon(type: SavedView['type']) {
  if (type === 'board') return <Columns3 size={13} />
  if (type === 'calendar') return <CalendarDays size={13} />
  if (type === 'gallery') return <GalleryVerticalEnd size={13} />
  if (type === 'list') return <List size={13} />
  return <Table2 size={13} />
}

function RecordActions({ record, edit, archive, compact = false }: { record: EntityRecord; edit: () => void; archive: () => void; compact?: boolean }) {
  const title = String(record.title ?? 'Untitled')
  return <div className={`workspace-record-actions${compact ? ' compact' : ''}`}>
    <button type="button" aria-label={`Edit ${title}`} title="Open full editor" onClick={(event) => { event.stopPropagation(); edit() }}><Pencil size={13} /><span>Edit</span></button>
    <button type="button" className="archive" aria-label={`Archive ${title}`} title="Archive" onClick={(event) => { event.stopPropagation(); archive() }}><Archive size={13} /><span>Archive</span></button>
  </div>
}

function ScopeBadge({ record }: { record: EntityRecord }) {
  return <b className={`workspace-scope-badge ${record.companyScope === 'company' ? 'is-company' : 'is-mine'}`}>{record.companyScope === 'company' ? 'Company' : 'Mine'}</b>
}

const INITIAL_RECORD_LIMIT = 50

export function WorkspaceDatabasePage() {
  const { databaseId } = useParams()
  const [editingDatabaseId, setEditingDatabaseId] = useState(databaseId ?? '')
  const workspace = useWorkspace()
  const records = useWorkspaceRecords(databaseId)
  const editorRecords = useWorkspaceRecords(editingDatabaseId || databaseId)
  const taskRecords = useWorkspaceRecords('db_tasks')
  const queryClient = useQueryClient()
  const database = workspace.data?.databases.find((item) => item.id === databaseId)
  const views = workspace.data?.views.filter((item) => item.databaseId === databaseId) ?? []
  const [viewId, setViewId] = useState('')
  const [search, setSearch] = useState('')
  const [workspaceScope, setWorkspaceScope] = useState<'mine' | 'company'>('mine')
  const companyStatus = useQuery({ queryKey: ['company', 'status'], queryFn: () => window.transcendence.company.status(), staleTime: 10_000 })
  const companyMembers = useQuery({ queryKey: ['company', 'members'], queryFn: () => window.transcendence.company.members(), enabled: COMPANY_DATABASE_IDS.includes(databaseId as CompanyDatabaseId), staleTime: 10_000 })
  const [editing, setEditing] = useState<EntityRecord>()
  const [recordOpen, setRecordOpen] = useState(false)
  const [viewOpen, setViewOpen] = useState(false)
  const [quickTitle, setQuickTitle] = useState('')
  const [projectTaskTitles, setProjectTaskTitles] = useState<Record<string, string>>({})
  const [expandedProjects, setExpandedProjects] = useState<Set<string>>(new Set())
  const [recordLimit, setRecordLimit] = useState({ key: '', count: INITIAL_RECORD_LIMIT })
  const view = views.find((item) => item.id === viewId) ?? views[0]
  const [draft, setDraft] = useState<SavedView>()
  const editorDatabase = workspace.data?.databases.find((item) => item.id === editingDatabaseId) ?? database
  if (!database) return <Empty>Database not found.</Empty>
  const activeDatabase = database
  const scopeCapable = COMPANY_DATABASE_IDS.includes(databaseId as CompanyDatabaseId)
  const assigned = (record: EntityRecord, project?: EntityRecord) => record.companyScope === 'company'
    ? assigneeNames(record, project, companyMembers.data, companyStatus.data?.deviceId) : ''

  const scopedRecords = COMPANY_DATABASE_IDS.includes(databaseId as CompanyDatabaseId) && ['db_goals', 'db_input_goals', 'db_metrics'].includes(databaseId ?? '')
    ? companyViewRecords(records.records, workspaceScope, companyStatus.data?.deviceId)
    : records.records
  const filtered = scopedRecords
    .filter((record) => !search || Object.values(record).some((value) => String(value).toLowerCase().includes(search.toLowerCase())))
    .filter((record) => (view?.filters ?? []).every((filter) => {
      const actual = record[String(filter.property ?? '')]
      const expected = filter.value
      const operator = String(filter.operator ?? 'equals')
      const actualDate = actual ? new Date(String(actual)) : undefined
      const today = new Date()
      const dayKey = (value: Date): string => `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(value.getDate()).padStart(2, '0')}`
      const weekStart = new Date(today)
      weekStart.setDate(today.getDate() - ((today.getDay() + 6) % 7))
      weekStart.setHours(0, 0, 0, 0)
      const weekEnd = new Date(weekStart)
      weekEnd.setDate(weekStart.getDate() + 7)
      if (operator === 'date_is_today') return Boolean(actualDate && dayKey(actualDate) === dayKey(today))
      if (operator === 'date_this_week') return Boolean(actualDate && actualDate >= weekStart && actualDate < weekEnd)
      if (operator === 'equals') return String(actual ?? '') === String(expected ?? '')
      if (operator === 'not_equals') return String(actual ?? '') !== String(expected ?? '')
      if (operator === 'contains') return String(actual ?? '').toLowerCase().includes(String(expected ?? '').toLowerCase())
      if (operator === 'is_empty') return actual === undefined || actual === null || actual === ''
      if (operator === 'is_not_empty') return actual !== undefined && actual !== null && actual !== ''
      return true
    }))
    .sort((a, b) => {
      const sort = view?.sorts[0]
      if (!sort) return Number(a.sortOrder ?? 0) - Number(b.sortOrder ?? 0)
      const result = String(a[String(sort.property)] ?? '').localeCompare(String(b[String(sort.property)] ?? ''), undefined, { numeric: true })
      return sort.direction === 'desc' ? -result : result
    })
  const visible = database.properties.filter((property) => property.id === 'title' || !view?.visibleProperties.length || view.visibleProperties.includes(property.id))
  const recordLimitKey = `${databaseId ?? ''}:${view?.id ?? 'default'}:${search}`
  const visibleCount = recordLimit.key === recordLimitKey ? recordLimit.count : INITIAL_RECORD_LIMIT
  const displayed = filtered.slice(0, visibleCount)

  function openRecord(record?: EntityRecord, targetDatabaseId = databaseId ?? '') {
    setEditingDatabaseId(targetDatabaseId)
    setEditing(record)
    setRecordOpen(true)
  }
  function configureView(newView = false) {
    setDraft(!newView && view ? structuredClone(view) : { id: `view_${crypto.randomUUID()}`, workspaceId: activeDatabase.workspaceId, databaseId: activeDatabase.id, name: 'New view', type: 'table', filters: [], sorts: [], visibleProperties: activeDatabase.properties.map((property) => property.id), config: {}, sortOrder: views.length + 1 })
    setViewOpen(true)
  }
  async function saveView() {
    if (!draft) return
    await window.transcendence.workspace.saveView(draft)
    setViewId(draft.id)
    setViewOpen(false)
    await queryClient.invalidateQueries({ queryKey: ['workspace'] })
  }
  async function moveBoardRecord(record: EntityRecord, propertyId: string, value: string): Promise<void> {
    await records.save({ ...record, [propertyId]: value })
  }
  async function quickCreate(title: string, projectId?: string): Promise<void> {
    const clean = title.trim()
    if (!clean) return
    if (projectId || databaseId === 'db_tasks') {
      await taskRecords.save({
        id: crypto.randomUUID(),
        title: clean,
        status: 'Backlog',
        projectId,
        successCondition: clean,
        estimateMinutes: 30,
        taskType: 'Output',
        difficulty: 'Standard',
        companyScope: workspaceScope === 'company' ? 'company' : 'personal',
        assigneeDeviceIds: workspaceScope === 'company' && companyStatus.data?.deviceId ? [companyStatus.data.deviceId] : []
      })
    } else if (databaseId === 'db_projects') {
      await records.save({ id: crypto.randomUUID(), title: clean, status: 'Active', outcome: clean, priority: 'Primary', progress: 0, companyScope: workspaceScope === 'company' ? 'company' : 'personal', assigneeDeviceIds: workspaceScope === 'company' && companyStatus.data?.deviceId ? [companyStatus.data.deviceId] : [] })
    }
    setQuickTitle('')
  }
  async function toggleTask(task: EntityRecord): Promise<void> {
    await taskRecords.save({ ...task, status: task.status === 'Done' ? 'Backlog' : 'Done' })
  }
  async function reorderProject(draggedId: string, targetId: string): Promise<void> {
    if (draggedId === targetId) return
    const dragged = records.records.find((record) => record.id === draggedId)
    const target = records.records.find((record) => record.id === targetId)
    if (!dragged || !target) return
    const draggedOrder = Number(dragged.sortOrder ?? records.records.indexOf(dragged))
    const targetOrder = Number(target.sortOrder ?? records.records.indexOf(target))
    await records.save({ ...dragged, sortOrder: targetOrder })
    await records.save({ ...target, sortOrder: draggedOrder })
  }
  function toggleProject(id: string): void {
    setExpandedProjects((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const viewRules = (view?.filters.length ?? 0) + (view?.sorts.length ?? 0)
  const narrowed = filtered.length !== scopedRecords.length
  return <div className="workspace-database-page dbx-page">
    <header className="h-page-head dbx-head">
      <div className="dbx-head-title">
        <DatabaseIcon database={database} size={18} />
        <div>
          <h1>{database.name}</h1>
          <p>{narrowed ? `${filtered.length} of ${scopedRecords.length}` : scopedRecords.length} record{scopedRecords.length === 1 ? '' : 's'} · {database.properties.length} properties</p>
        </div>
      </div>
      <div className="h-page-actions">
        <button type="button" className="h-btn is-primary" onClick={() => openRecord()}><Plus /> New{workspaceScope === 'company' ? ' Company' : ''}</button>
      </div>
    </header>
    {databaseId === 'db_goals' && <BusinessPanel sections={['kpis', 'objectives']} adds={['goal']} title="Business goals" />}
    {databaseId === 'db_input_goals' && <BusinessPanel sections={['kpis']} adds={['metric', 'goal']} title="Business KPIs" />}
    {databaseId === 'db_metrics' && <BusinessPanel sections={['kpis']} adds={['metric']} title="Business KPIs" />}
    {databaseId === 'db_projects' && <BusinessPanel sections={['macro', 'objectives']} adds={['project']} title="Business" />}
    {databaseId === 'db_tasks' && <BusinessPanel sections={['plan', 'tasks']} adds={['task']} title="Business work" />}
    <div className="dbx-toolbar">
      <div className="dbx-toolbar-group">
        {['db_goals', 'db_input_goals', 'db_metrics'].includes(databaseId ?? '') && <div className="h-segmented" role="tablist" aria-label="Whose records">
          <button type="button" role="tab" className="h-seg" aria-selected={workspaceScope === 'mine'} onClick={() => setWorkspaceScope('mine')}>Mine</button>
          <button type="button" role="tab" className="h-seg" aria-selected={workspaceScope === 'company'} onClick={() => setWorkspaceScope('company')}>Company</button>
        </div>}
        {views.length > 0 && <div className="h-segmented" role="tablist" aria-label="Views">
          {views.map((item) => <button type="button" role="tab" className="h-seg" aria-selected={item.id === view?.id} key={item.id} onClick={() => setViewId(item.id)}>{viewIcon(item.type)}{item.name}</button>)}
        </div>}
        <button type="button" className="h-btn is-ghost is-sm" onClick={() => configureView(true)}><Plus /> View</button>
      </div>
      <div className="dbx-toolbar-group">
        <label className="dbx-search"><Search size={14} /><input placeholder={`Search ${database.name.toLowerCase()}`} value={search} onChange={(event) => setSearch(event.target.value)} aria-label={`Search ${database.name}`} /></label>
        <button type="button" className="h-btn is-sm" onClick={() => configureView()}><SlidersHorizontal /> View options{viewRules ? <span className="h-seg-count">{viewRules}</span> : null}</button>
      </div>
    </div>
    {(databaseId === 'db_tasks' || databaseId === 'db_projects') && <div className="notion-quick-add"><Plus size={14} /><input aria-label={`Quick add ${database.name}`} placeholder={databaseId === 'db_tasks' ? 'New task...' : 'New project...'} value={quickTitle} onChange={(event) => setQuickTitle(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') void quickCreate(quickTitle) }} /><button onClick={() => void quickCreate(quickTitle)}>Add</button><span>Enter to create. Open only when details matter.</span></div>}
    {databaseId === 'db_input_goals' ? <div className="input-goal-database-grid">{displayed.map((input) => <InputGoalCard compact key={input.id} input={input} assignees={input.companyScope === 'company' ? assigned(input) : undefined} onEdit={() => openRecord(input)} onArchive={() => void records.archive(input.id)} />)}{!filtered.length && <Empty>Create an Input Goal and connect the variables that produce it.</Empty>}</div>
      : databaseId === 'db_identity_votes' ? <IdentityEvidenceDatabase records={displayed} edit={(identity) => openRecord(identity)} archive={records.archive} />
      : databaseId === 'db_projects' ? <div className="notion-project-list">{displayed.map((project) => {
      const related = taskRecords.records.filter((task) => Array.isArray(task.projectId) ? task.projectId.includes(project.id) : task.projectId === project.id)
      const done = related.filter((task) => task.status === 'Done').length
      const expanded = expandedProjects.has(project.id)
      return <section key={project.id} draggable onDragStart={(event) => event.dataTransfer.setData('workspace-project', project.id)} onDragOver={(event) => event.preventDefault()} onDrop={(event) => void reorderProject(event.dataTransfer.getData('workspace-project'), project.id)} className={expanded ? 'expanded' : ''}>
        <div className={`notion-project-row ${project.companyScope === 'company' ? 'is-company' : 'is-mine'}`}><button onClick={() => toggleProject(project.id)}>{expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</button><button className="project-name" onClick={() => openRecord(project)}><strong>{String(project.title)} <ScopeBadge record={project} /></strong><span>{project.companyScope === 'company' ? `Assigned: ${assigned(project)}` : ''}{project.outcome ? `${project.companyScope === 'company' ? ' · ' : ''}${String(project.outcome)}` : ''}</span></button><StatusBadge>{String(project.status ?? 'Active')}</StatusBadge><div className="project-task-progress"><span>{done}/{related.length}</span><div className="progress-track"><div style={{ width: `${related.length ? done / related.length * 100 : 0}%` }} /></div></div><RecordActions compact record={project} edit={() => openRecord(project)} archive={() => void records.archive(project.id)} /></div>
        {expanded && <div className="notion-project-tasks">{related.map((task) => <div key={task.id}><button className={task.status === 'Done' ? 'done' : ''} onClick={() => void toggleTask(task)}><SquareCheckBig size={14} /></button><button className="inline-task-title" onClick={() => openRecord(task, 'db_tasks')}>{String(task.title)}{task.companyScope === 'company' ? ` · ${assigned(task, project)}` : ''}</button><select value={String(task.status ?? 'Backlog')} onChange={(event) => void taskRecords.save({ ...task, status: event.target.value })}>{['Backlog', 'Active', 'Scheduled', 'Doing', 'Done', 'Paused'].map((status) => <option key={status}>{status}</option>)}</select><input className="inline-task-date" type="datetime-local" value={String(task.scheduledStart ?? '').slice(0, 16)} onChange={(event) => void taskRecords.save({ ...task, scheduledStart: event.target.value ? new Date(event.target.value).toISOString() : undefined })} /><RecordActions compact record={task} edit={() => openRecord(task, 'db_tasks')} archive={() => void taskRecords.archive(task.id)} /></div>)}<label><Plus size={13} /><input aria-label={`Add task to ${String(project.title)}`} placeholder="Add a task..." value={projectTaskTitles[project.id] ?? ''} onChange={(event) => setProjectTaskTitles({ ...projectTaskTitles, [project.id]: event.target.value })} onKeyDown={(event) => { if (event.key === 'Enter') { void quickCreate(projectTaskTitles[project.id] ?? '', project.id); setProjectTaskTitles({ ...projectTaskTitles, [project.id]: '' }) } }} /></label></div>}
      </section>
    })}{!filtered.length && <Empty>Add the first project above.</Empty>}</div>
      : view?.type === 'board' ? <div className="board-view">{(database.properties.find((property) => property.id === view.groupBy)?.options ?? ['Active']).map((group) => <div className="board-column" key={group} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { const record = records.records.find((candidate) => candidate.id === event.dataTransfer.getData('workspace-record')); if (record) void moveBoardRecord(record, view.groupBy ?? 'status', group) }}><h3>{group}<small>{filtered.filter((record) => record[view.groupBy ?? 'status'] === group).length}</small></h3>{displayed.filter((record) => record[view.groupBy ?? 'status'] === group).map((record) => <Card draggable onDragStart={(event) => event.dataTransfer.setData('workspace-record', record.id)} key={record.id} className={`workspace-scope-card ${record.companyScope === 'company' ? 'is-company' : 'is-mine'}`}><div className="workspace-board-card-head"><button className="card-select" onClick={() => openRecord(record)}><div><strong>{String(record.title)} {scopeCapable && <ScopeBadge record={record} />}</strong>{scopeCapable && <small className="workspace-assignees">Assigned: {assigned(record)}</small>}<span>{String(record.notes ?? record.outcome ?? record.successCondition ?? '')}</span></div></button><RecordActions compact record={record} edit={() => openRecord(record)} archive={() => void records.archive(record.id)} /></div></Card>)}</div>)}</div>
      : view?.type === 'calendar' ? <div className="workspace-calendar-view">{displayed.filter((record) => record[String(view.config.dateProperty ?? 'scheduledStart')]).map((record) => <article className={`workspace-calendar-item workspace-scope-card ${record.companyScope === 'company' ? 'is-company' : 'is-mine'}`} key={record.id}><button onClick={() => openRecord(record)}><time>{new Date(String(record[String(view.config.dateProperty ?? 'scheduledStart')])).toLocaleDateString()}</time><strong>{String(record.title)} {scopeCapable && <ScopeBadge record={record} />}</strong><span>{String(record.status ?? '')}</span></button><RecordActions compact record={record} edit={() => openRecord(record)} archive={() => void records.archive(record.id)} /></article>)}</div>
      : view?.type === 'gallery' ? <div className="workspace-gallery-view">{displayed.map((record) => <Card key={record.id} className={`workspace-scope-card ${record.companyScope === 'company' ? 'is-company' : 'is-mine'}`}><div className="workspace-gallery-card-head"><button className="card-select" onClick={() => openRecord(record)}><div><strong>{String(record.title)} {scopeCapable && <ScopeBadge record={record} />}</strong><span>{String(record.status ?? '')}</span>{scopeCapable && <small className="workspace-assignees">Assigned: {assigned(record)}</small>}</div></button><RecordActions compact record={record} edit={() => openRecord(record)} archive={() => void records.archive(record.id)} /></div><p>{String(record.notes ?? record.outcome ?? record.successCondition ?? '')}</p></Card>)}</div>
      : view?.type === 'list' ? <div className="workspace-list-view">{displayed.map((record) => <article key={record.id} className={`workspace-scope-card ${record.companyScope === 'company' ? 'is-company' : 'is-mine'}`}><button className="workspace-list-main" onClick={() => openRecord(record)}><strong>{String(record.title)} {scopeCapable && <ScopeBadge record={record} />}</strong><span>{String(record.status ?? '')}</span>{scopeCapable && <small className="workspace-assignees">Assigned: {assigned(record)}</small>}<small>{String(record.notes ?? record.outcome ?? record.successCondition ?? '')}</small></button><RecordActions compact record={record} edit={() => openRecord(record)} archive={() => void records.archive(record.id)} /></article>)}</div>
      : <DatabaseTable properties={visible} records={displayed} scopeCapable={scopeCapable} assigned={(record) => assigned(record)}
          onOpen={(record) => openRecord(record)} onArchive={(record) => void records.archive(record.id)}
          emptyText={search || viewRules ? 'No records match this view.' : `No ${database.name.toLowerCase()} yet. Create the first one with New.`} />}
    {displayed.length < filtered.length && <div className="workspace-record-pagination"><span>Showing {displayed.length} of {filtered.length}</span><Button variant="ghost" onClick={() => setRecordLimit({ key: recordLimitKey, count: visibleCount + INITIAL_RECORD_LIMIT })}>Load {Math.min(INITIAL_RECORD_LIMIT, filtered.length - displayed.length)} more</Button></div>}
    {editorDatabase && <Modal open={recordOpen} onOpenChange={setRecordOpen} title={editing ? `Edit ${editorDatabase.name}` : `New ${editorDatabase.name}`}><RecordPanel key={`${editorDatabase.id}:${editing?.id ?? 'new'}:${workspaceScope}`} database={editorDatabase} record={editing} save={editorRecords.save} close={() => setRecordOpen(false)} initialScope={workspaceScope === 'company' ? 'company' : 'personal'} /></Modal>}
    <Modal open={viewOpen} onOpenChange={setViewOpen} title="Configure saved view" description="Save reusable layouts, filters, sorting, grouping, and property visibility.">{draft && <div className="view-builder-form"><Field label="View name" value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} /><label className="field"><span>Layout</span><select value={draft.type} onChange={(event) => setDraft({ ...draft, type: event.target.value as SavedView['type'] })}>{['table', 'board', 'list', 'calendar', 'gallery'].map((type) => <option key={type}>{type}</option>)}</select></label>{draft.type === 'board' && <label className="field"><span>Group by</span><select value={draft.groupBy ?? ''} onChange={(event) => setDraft({ ...draft, groupBy: event.target.value })}><option value="">Select property</option>{database.properties.filter((property) => ['status', 'select'].includes(property.type)).map((property) => <option key={property.id} value={property.id}>{property.name}</option>)}</select></label>}{draft.type === 'calendar' && <label className="field"><span>Date property</span><select value={String(draft.config.dateProperty ?? '')} onChange={(event) => setDraft({ ...draft, config: { ...draft.config, dateProperty: event.target.value } })}><option value="">Select property</option>{database.properties.filter((property) => ['date', 'date_range'].includes(property.type)).map((property) => <option key={property.id} value={property.id}>{property.name}</option>)}</select></label>}<div className="view-rule-grid"><label className="field"><span>Filter property</span><select value={String(draft.filters[0]?.property ?? '')} onChange={(event) => setDraft({ ...draft, filters: event.target.value ? [{ property: event.target.value, operator: draft.filters[0]?.operator ?? 'equals', value: draft.filters[0]?.value ?? '' }] : [] })}><option value="">No filter</option>{database.properties.map((property) => <option key={property.id} value={property.id}>{property.name}</option>)}</select></label><label className="field"><span>Operator</span><select value={String(draft.filters[0]?.operator ?? 'equals')} onChange={(event) => setDraft({ ...draft, filters: draft.filters.length ? [{ ...draft.filters[0], operator: event.target.value }] : [] })}>{['equals', 'not_equals', 'contains', 'is_empty', 'is_not_empty', 'date_is_today', 'date_this_week'].map((operator) => <option key={operator}>{operator}</option>)}</select></label><Field label="Value" value={String(draft.filters[0]?.value ?? '')} onChange={(event) => setDraft({ ...draft, filters: draft.filters.length ? [{ ...draft.filters[0], value: event.target.value }] : [] })} /></div><div className="view-rule-grid"><label className="field"><span>Sort property</span><select value={String(draft.sorts[0]?.property ?? '')} onChange={(event) => setDraft({ ...draft, sorts: event.target.value ? [{ property: event.target.value, direction: draft.sorts[0]?.direction ?? 'asc' }] : [] })}><option value="">No sort</option>{database.properties.map((property) => <option key={property.id} value={property.id}>{property.name}</option>)}</select></label><label className="field"><span>Direction</span><select value={String(draft.sorts[0]?.direction ?? 'asc')} onChange={(event) => setDraft({ ...draft, sorts: draft.sorts.length ? [{ ...draft.sorts[0], direction: event.target.value }] : [] })}><option value="asc">Ascending</option><option value="desc">Descending</option></select></label></div><div><span className="field-label">Visible properties</span><div className="property-toggle-grid">{database.properties.map((property) => <label key={property.id}><input type="checkbox" checked={draft.visibleProperties.includes(property.id) || property.id === 'title'} disabled={property.id === 'title'} onChange={(event) => setDraft({ ...draft, visibleProperties: event.target.checked ? [...draft.visibleProperties, property.id] : draft.visibleProperties.filter((id) => id !== property.id) })} />{property.name}</label>)}</div></div><Button onClick={() => void saveView()}>Save view</Button></div>}</Modal>
  </div>
}
