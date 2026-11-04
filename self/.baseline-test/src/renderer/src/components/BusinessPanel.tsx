import { useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Check, ChevronDown, ChevronRight, Plus, RefreshCw } from 'lucide-react'
import { serverRequest } from '../platform/server-api'
import { useBusiness } from './use-business'
import type { BusinessTest, ConquerProduction } from '../../../shared/business-tests'
import type { FunnelData } from '../../../shared/funnel'
import './business-panel.css'

// hole.fm Marketing, shown inside Self (owner 2026-10-15): "it automatically shows what the business did, with an optional
// button to add this goal / metric / task / project". The business decides and measures; nothing here can change it. "Add"
// copies one item into the person's own plan, and the server keeps that copy in step (readings, targets, cleared tasks).
// Browser (server) mode only: the desktop app has no organization to read from.

type Kpi = { id: string; label: string; group?: string; period: 'week' | 'month'; start?: string; end?: string
  target: number | null; actual: number | null; status?: string; unit?: string }
type Task = { id: string; title: string; detail: string; owner_label: string; mine: boolean; can_close: boolean }
type PlanTask = { id: string; title: string; details: string; scheduled_date: string | null; status: string; owner_label: string; mine: boolean; source_eligible?: boolean }
type Objective = { id: string; title: string; macro?: string; start?: string; end?: string; kpi_ids: string[] }
type View = {
  generated_at: string
  macro: { n?: string; name?: string; status?: string; exit?: string }
  one_thing: { title?: string; why?: string }
  week: { label?: string }
  month: { label?: string; start?: string; end?: string }
  kpis: Kpi[]
  objectives: Objective[]
  tasks: Task[]
  plan?: { week_start: string | null; tasks: PlanTask[] }
  polaris?: { window?: string; rows: PolarisRow[] } | null
  hours?: { total: number; people: Array<{ id: string; label: string; title: string; hours: number }> }
  revenue?: { through: string | null; days: Array<{ date: string; usd: number }> } | null
  conquer?: { accounts: Array<{ id: string; handle: string; column: string }>; tests: BusinessTest[]; production?: ConquerProduction | null; funnel?: Partial<Record<'7' | '30' | 'all', FunnelData>> }
}
type PolarisRow = { key: string; label: string; macro?: string; value: number | null; target: number | null; status: string; basis?: string; maturity?: string | null; unit?: string }
type Added = Record<string, Array<{ databaseId: string; id: string; title: string; status?: string; syncError?: string }>>
export type Business = { state: 'ok'; canConnect: boolean; org: string; view: View; added: Added; revenueOn?: boolean }
  | { state: 'not_connected'; canConnect: boolean; org?: string } | { state: 'no_access' } | { state: 'no_org' }

export type BusinessSection = 'macro' | 'kpis' | 'objectives' | 'tasks' | 'plan'
export type BusinessAdd = 'metric' | 'goal' | 'project' | 'task'

const STATUS: Record<string, { label: string; tone: string }> = {
  done: { label: 'Done', tone: 'is-good' }, on_pace: { label: 'On pace', tone: 'is-good' }, behind: { label: 'Behind', tone: 'is-danger' },
  no_target: { label: 'No target', tone: '' }, unknown: { label: 'No data', tone: '' }
}
const COLLAPSED = 'tos-business-panel-collapsed'
const number = (value: number | null | undefined, unit?: string) => value === null || value === undefined ? '—'
  : `${unit === '$' ? '$' : ''}${value.toLocaleString(undefined, { maximumFractionDigits: 1 })}`
const newId = () => crypto.randomUUID()

export function BusinessPanel({ sections, adds, title = 'Business', compact = false, planRange }: { sections: BusinessSection[]; adds: BusinessAdd[]; title?: string; compact?: boolean; planRange?: { start: string; end: string } }) {
  const business = useBusiness()
  const queryClient = useQueryClient()
  const [collapsed, setCollapsed] = useState(() => { if (compact) return false; try { return localStorage.getItem(COLLAPSED) === '1' } catch { return false } })
  const [taskScope, setTaskScope] = useState<'mine' | 'all'>('mine')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  if (window.transcendence.runtime.kind !== 'web' || !business.data) return null
  const data = business.data
  if (data.state === 'no_access' || data.state === 'no_org') return null
  if (data.state === 'not_connected') return data.canConnect ? <ConnectCard org={data.org} onDone={() => void business.refetch()} /> : null

  const { view, added } = data
  const toggle = () => { const next = !collapsed; setCollapsed(next); if (!compact) try { localStorage.setItem(COLLAPSED, next ? '1' : '0') } catch { /* per-viewer only */ } }
  const run = async (key: string, work: () => Promise<unknown>) => {
    setBusy(key); setError('')
    try {
      await work()
      await queryClient.invalidateQueries()
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not add that.') } finally { setBusy('') }
  }
  const inPlan = (ref: string, databaseId?: string) => (added[ref] ?? []).find((item) => !databaseId || item.databaseId === databaseId)

  const addMetric = async (kpi: Kpi): Promise<string> => {
    const existing = inPlan(`kpi:${kpi.id}`, 'db_metrics')
    if (existing) return existing.id
    const id = newId()
    await window.transcendence.workspace.saveRecord('db_metrics', {
      id, title: `${kpi.label} (${kpi.period === 'week' ? 'week' : 'month'} to date)`, status: 'Active', unit: kpi.unit ?? '',
      valueType: kpi.unit === '$' ? 'currency' : 'number', direction: 'higher_better', aggregation: 'last',
      holefmRef: `kpi:${kpi.id}`, notes: 'From hole.fm Marketing. Its reading updates by itself every day.'
    })
    return id
  }
  const addKpiGoal = async (kpi: Kpi) => {
    const metricId = await addMetric(kpi)
    await window.transcendence.workspace.saveRecord('db_goals', {
      id: newId(), title: `${kpi.label} · ${kpi.period === 'week' ? view.week.label ?? 'this week' : view.month.label ?? 'this month'}`, status: 'Active',
      baseline: 0, target: kpi.target ?? undefined, metricId, goalMetricWindow: 'latest', goalMetricDirection: 'higher_better',
      startDate: kpi.start, deadline: kpi.end, holefmRef: `kpi:${kpi.id}`, notes: 'From hole.fm Marketing: the target follows Marketing.'
    })
  }
  const addObjectiveGoal = async (objective: Objective) => {
    const krs = objective.kpi_ids.map((id) => view.kpis.find((kpi) => kpi.id === id)).filter(Boolean) as Kpi[]
    await window.transcendence.workspace.saveRecord('db_goals', {
      id: newId(), title: objective.title, status: 'Active', startDate: objective.start, deadline: objective.end,
      completionCriteria: krs.map((kpi) => `${kpi.label}: ${number(kpi.target, kpi.unit)}`).join(' · '),
      holefmRef: `objective:${objective.id}`, notes: 'From hole.fm Marketing (this month\'s objective).'
    })
  }
  const addMacroProject = async () => {
    await window.transcendence.planning.saveProject({
      id: newId(), title: `Macro ${view.macro.n} · ${view.macro.name}`, status: 'Active', priority: 'Primary', outcome: view.macro.exit ?? '',
      bottleneck: view.one_thing.title ?? '', deadline: view.month.end, holefmRef: `macro:${view.macro.n}`
    })
  }
  const addTask = async (task: Task) => {
    await window.transcendence.planning.saveTask({
      id: newId(), title: task.title, status: 'Backlog', successCondition: task.detail || 'Clears in hole.fm when its data is fixed.', taskType: 'Output',
      holefmRef: `task:${task.id}`, notes: `From hole.fm Marketing${task.owner_label ? ` (${task.owner_label})` : ''}. It is marked Done by itself when Marketing clears it.`
    })
  }

  const addPlanTask = async (task: PlanTask) => {
    await window.transcendence.planning.saveTask({
      id: newId(), title: task.title, status: task.scheduled_date ? 'Scheduled' : 'Backlog', scheduledStart: task.scheduled_date ?? undefined,
      successCondition: task.details || 'Done in hole.fm Weekly work.', taskType: 'Output', holefmRef: `plan:${task.id}`,
      holefmPlanDate: task.scheduled_date ?? undefined,
      notes: `From hole.fm Weekly work${task.owner_label ? ` (${task.owner_label})` : ''}. Ticking it done here marks it done in Marketing too.`
    })
  }
  const planTasks = (view.plan?.tasks ?? []).filter((task) => (taskScope === 'all' || task.mine)
    && (task.source_eligible !== false || task.status === 'done' || task.status === 'cancelled')
    && (!planRange || !task.scheduled_date || (task.scheduled_date >= planRange.start && task.scheduled_date <= planRange.end)))
  const planDays = [...new Set(planTasks.map((task) => task.scheduled_date ?? ''))].sort((a, b) => (a || '9999').localeCompare(b || '9999'))
  const dayLabel = (day: string) => day ? new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' }) : 'Unscheduled'
  const PLAN_STATUS: Record<string, string> = { planned: 'Planned', in_progress: 'In progress', blocked: 'Blocked', waiting: 'Waiting', done: 'Done', cancelled: 'Cancelled' }
  const tasks = view.tasks.filter((task) => taskScope === 'all' || task.mine)
  const kpis = view.kpis
  return (
    <section className="hfm-panel" aria-label="hole.fm business">
      <header className="hfm-head">
        <button type="button" className="hfm-toggle" onClick={toggle} aria-expanded={!collapsed}>
          {collapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
          <span className="hfm-mark">hole.fm</span><b>{title}</b>
        </button>
        <span className="hfm-sub">Macro {view.macro.n} · {view.macro.name}</span>
        <span className="h-badge is-caps" title="Set by hole.fm Marketing. Add an item to put it in your own plan.">Automatic</span>
        <button type="button" className="h-btn is-ghost is-sm hfm-refresh" aria-label="Refresh from hole.fm" disabled={business.isFetching}
          onClick={() => void serverRequest<Business>('GET', '/business?fresh=1').then((next) => queryClient.setQueryData(['business'], next))}><RefreshCw size={13} /></button>
      </header>
      {!collapsed && <>
        {sections.includes('macro') && <div className="hfm-macro">
          <div><b>{view.one_thing.title}</b>{view.one_thing.why && <p>{view.one_thing.why}</p>}</div>
          {adds.includes('project') && <AddButton done={inPlan(`macro:${view.macro.n}`)} busy={busy === 'macro'} label="Project" onAdd={() => void run('macro', addMacroProject)} />}
        </div>}
        {sections.includes('kpis') && kpis.length > 0 && <div className="hfm-kpis">{kpis.map((kpi) => {
          const pct = kpi.target ? Math.min(100, Math.round(((kpi.actual ?? 0) / kpi.target) * 100)) : 0
          const status = STATUS[kpi.status ?? 'unknown'] ?? STATUS.unknown!
          return <div className="hfm-kpi" key={kpi.id}>
            <div className="hfm-kpi-top"><span>{kpi.label}</span><span className={`h-badge ${status.tone}`}>{status.label}</span></div>
            <div className="hfm-kpi-value"><b>{number(kpi.actual, kpi.unit)}</b><small>/ {number(kpi.target, kpi.unit)} {kpi.period === 'week' ? 'this week' : 'this month'}</small></div>
            <div className="hfm-bar" aria-hidden="true"><span style={{ width: `${pct}%` }} /></div>
            <div className="hfm-adds">
              {adds.includes('metric') && <AddButton done={inPlan(`kpi:${kpi.id}`, 'db_metrics')} busy={busy === `m:${kpi.id}`} label="Metric" onAdd={() => void run(`m:${kpi.id}`, () => addMetric(kpi))} />}
              {adds.includes('goal') && <AddButton done={inPlan(`kpi:${kpi.id}`, 'db_goals')} busy={busy === `g:${kpi.id}`} label="Goal" onAdd={() => void run(`g:${kpi.id}`, () => addKpiGoal(kpi))} />}
            </div>
          </div>
        })}</div>}
        {sections.includes('objectives') && view.objectives.length > 0 && <ul className="hfm-list">{view.objectives.map((objective) =>
          <li key={objective.id}>
            <span><b>{objective.title}</b><small>{view.month.label} · {objective.kpi_ids.length} key result{objective.kpi_ids.length === 1 ? '' : 's'}</small></span>
            {adds.includes('goal') && <AddButton done={inPlan(`objective:${objective.id}`)} busy={busy === `o:${objective.id}`} label="Goal" onAdd={() => void run(`o:${objective.id}`, () => addObjectiveGoal(objective))} />}
          </li>)}</ul>}
        {sections.includes('plan') && view.plan && <div className="hfm-tasks">
          <div className="hfm-tasks-head"><b>Planned work</b>
            <div className="h-segmented" role="tablist" aria-label="Whose work">
              <button type="button" role="tab" className="h-seg" aria-selected={taskScope === 'mine'} onClick={() => setTaskScope('mine')}>Mine</button>
              <button type="button" role="tab" className="h-seg" aria-selected={taskScope === 'all'} onClick={() => setTaskScope('all')}>Everyone</button>
            </div>
          </div>
          {planTasks.length === 0 ? <p className="hfm-empty">{taskScope === 'mine' ? 'No Marketing work planned for you in this view.' : 'No Marketing work planned in this view.'}</p>
            : planDays.map((day) => <div key={day || 'none'} className="hfm-plan-day"><small className="hfm-plan-date">{dayLabel(day)}</small>
              <ul className="hfm-list">{planTasks.filter((task) => (task.scheduled_date ?? '') === day).map((task) => <li key={task.id}>
                <span><b>{task.title}</b>{task.details && <small>{task.details}</small>}</span>
                <span className={`h-badge ${task.status === 'done' ? 'is-good' : task.status === 'blocked' ? 'is-danger' : ''}`}>{PLAN_STATUS[task.status] ?? task.status}</span>
                {task.owner_label && <span className="h-badge">{task.owner_label}</span>}
                {adds.includes('task') && task.status !== 'done' && task.status !== 'cancelled' && <AddButton done={inPlan(`plan:${task.id}`)} busy={busy === `p:${task.id}`} label="Add to my task list" onAdd={() => void run(`p:${task.id}`, () => addPlanTask(task))} />}
              </li>)}</ul></div>)}
        </div>}
        {sections.includes('tasks') && <div className="hfm-tasks">
          <div className="hfm-tasks-head"><b>Business tasks</b>
            <div className="h-segmented" role="tablist" aria-label="Whose tasks">
              <button type="button" role="tab" className="h-seg" aria-selected={taskScope === 'mine'} onClick={() => setTaskScope('mine')}>Mine</button>
              <button type="button" role="tab" className="h-seg" aria-selected={taskScope === 'all'} onClick={() => setTaskScope('all')}>Everyone</button>
            </div>
          </div>
          {tasks.length === 0 ? <p className="hfm-empty">{taskScope === 'mine' ? 'Nothing from the business for you right now.' : 'No business tasks right now.'}</p>
            : <ul className="hfm-list">{tasks.map((task) => <li key={task.id}>
              <span><b>{task.title}</b>{task.detail && <small>{task.detail}</small>}</span>
              {task.owner_label && <span className="h-badge">{task.owner_label}</span>}
              {adds.includes('task') && <AddButton done={inPlan(`task:${task.id}`)} busy={busy === `t:${task.id}`} label="Add to my task list" onAdd={() => void run(`t:${task.id}`, () => addTask(task))} />}
            </li>)}</ul>}
        </div>}
        {error && <p className="h-error" role="alert">{error}</p>}
        <p className="hfm-foot">Set by hole.fm Marketing · updated {new Date(view.generated_at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}. Added items follow it by themselves.</p>
      </>}
    </section>
  )
}

function AddButton({ done, busy, label, onAdd }: { done?: { status?: string; syncError?: string }; busy: boolean; label: string; onAdd: () => void }) {
  if (done) return <span className={`hfm-added${done.syncError ? ' has-sync-error' : ''}`} title={done.syncError}><Check size={13} /> {done.syncError ? 'Check Marketing sync' : done.status === 'Done' ? 'Done' : 'In your plan'}{done.syncError && <small>{done.syncError}</small>}</span>
  return <button type="button" className="h-btn is-sm" disabled={busy} onClick={onAdd}><Plus size={13} /> {label}</button>
}

/** An organization owner or admin connects their own hole.fm Marketing once (Marketing → Settings → Codex access → token). */
export function ConnectCard({ org, onDone }: { org?: string; onDone: () => void }) {
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError('')
    try { await serverRequest('POST', '/business/connection', { token: token.trim() }); setToken(''); onDone() }
    catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not connect.') } finally { setBusy(false) }
  }
  return (
    <form className="hfm-panel hfm-connect" onSubmit={(event) => void submit(event)}>
      <div><span className="hfm-mark">hole.fm</span> <b>Show {org ? `${org}'s` : 'your'} business here</b>
        <p>Paste a Marketing API token from hole.fm Marketing → Settings → Codex access. Everyone in your organization with Marketing access then sees the business on their War map, Goals, Metrics and Tasks.</p></div>
      <div className="hfm-connect-row">
        <input className="h-input" type="password" value={token} onChange={(event) => setToken(event.target.value)} placeholder="hfm_…" autoComplete="off" spellCheck={false} aria-label="Marketing API token" />
        <button className="h-btn is-primary" type="submit" disabled={busy || !token.trim()}>{busy ? 'Connecting…' : 'Connect'}</button>
      </div>
      {error && <p className="h-error" role="alert">{error}</p>}
    </form>
  )
}

/** HUD KPI cards keep readings, targets and progress bars visible in a dense grid. */
export function BusinessKpiOverview({ kpis }: { kpis: Kpi[] }) {
  const compactNumber = (value: number | null, unit?: string) => value == null ? '—' : `${unit === '$' ? '$' : ''}${value.toLocaleString(undefined, { notation: 'compact', maximumFractionDigits: 1 })}`
  return <div className="hfm-kpi-overview" aria-label="Business KPI overview">{kpis.map(kpi => {
    const status = STATUS[kpi.status ?? 'unknown'] ?? STATUS.unknown!
    const progress = kpi.target && kpi.actual != null ? Math.max(0, Math.min(100, (kpi.actual / kpi.target) * 100)) : 0
    return <div className={`hfm-kpi-mini ${status.tone}`} key={kpi.id} title={`${kpi.label}: ${number(kpi.actual, kpi.unit)} / ${number(kpi.target, kpi.unit)} · ${kpi.period === 'week' ? 'This week' : 'This month'} · ${status.label}`}>
      <span className="hfm-mini-label">{kpi.label}</span><span className="hfm-mini-value"><b>{compactNumber(kpi.actual, kpi.unit)}</b><small>/ {compactNumber(kpi.target, kpi.unit)}</small><em>{kpi.period === 'week' ? 'wk' : 'mo'}</em><i aria-label={status.label}>{kpi.status === 'behind' ? '↓' : kpi.status === 'done' || kpi.status === 'on_pace' ? '✓' : '?'}</i></span><span className="hfm-mini-bar" aria-hidden="true"><i style={{ width: `${progress}%` }} /></span>
    </div>
  })}</div>
}

/** One line: where the business is and the one thing blocking it. Always visible; the dashboard and the HUD show it (owner 2026-10-15). */
export function BusinessOneThing({ compact = false, showKpis = false }: { compact?: boolean; showKpis?: boolean }) {
  const business = useBusiness()
  if (window.transcendence.runtime.kind !== 'web' || business.data?.state !== 'ok') return null
  const { view } = business.data
  if (!view.one_thing.title) return null
  const summary = (
    <div className={`hfm-one${compact ? ' is-compact' : ''}`} role="status" title={view.one_thing.why ?? undefined}>
      <span className="hfm-mark">hole.fm</span>
      <span className="hfm-one-macro">Macro {view.macro.n}</span>
      <b>{view.one_thing.title}</b>
    </div>
  )
  if (!showKpis) return summary
  return <section className="hfm-hud-business" aria-label="hole.fm business KPIs">
    {summary}
    {compact && view.kpis.length > 0 ? <BusinessKpiOverview kpis={view.kpis} /> : view.kpis.length > 0 && <div className="hfm-kpis hfm-hud-kpis">{view.kpis.map((kpi) => {
      const status = STATUS[kpi.status ?? 'unknown'] ?? STATUS.unknown!
      const progress = kpi.target && kpi.actual != null ? Math.max(0, Math.min(100, (kpi.actual / kpi.target) * 100)) : 0
      return <div className="hfm-kpi" key={kpi.id}>
        <div className="hfm-kpi-top"><span>{kpi.label}</span><span className={`h-badge ${status.tone}`}>{status.label}</span></div>
        <div className="hfm-kpi-value"><b>{number(kpi.actual, kpi.unit)}</b><small>/ {number(kpi.target, kpi.unit)} {kpi.period === 'week' ? 'this week' : 'this month'}</small></div>
        <div className="hfm-bar" aria-hidden="true"><span style={{ width: `${progress}%` }} /></div>
      </div>
    })}</div>}
  </section>
}

/** Production-only Polaris: declared samples keep their own attribution and maturity. */
export function BusinessPolaris() {
  const business = useBusiness()
  if (window.transcendence.runtime.kind !== 'web' || business.data?.state !== 'ok') return null
  const polaris = business.data.view.polaris
  const hours = business.data.view.hours
  if (!polaris?.rows?.length && !hours?.people?.length) return null
  const value = (row: PolarisRow) => row.value === null || row.value === undefined ? '—'
    : `${row.unit === '$' ? '$' : ''}${row.value.toLocaleString(undefined, { maximumFractionDigits: 1 })}`
  return (
    <div className="hfm-panel hfm-polaris">
      <header className="hfm-head"><span className="hfm-mark">hole.fm</span><b>Production results</b>
        <span className="hfm-sub">{polaris?.window ?? ''}</span><span className="h-badge is-caps">Automatic</span></header>
      {polaris?.rows?.length ? <div className="hfm-kpis">{polaris.rows.map((row) => <div className="hfm-kpi" key={row.key} title={row.basis ?? undefined}>
        <div className="hfm-kpi-top"><span>{row.label}</span>
          <span className={`h-badge ${row.status === 'PASS' ? 'is-good' : row.status === 'BELOW_TARGET' ? 'is-danger' : ''}`}>{row.status === 'NOT_APPLICABLE' ? 'Not applicable' : row.status === 'BY_ACCOUNT' ? 'Per account' : row.status === 'MATURING' ? 'Maturing' : row.status === 'PASS' ? 'On target' : row.status === 'BELOW_TARGET' ? 'Below target' : ['WAIT','WAITING'].includes(row.status) ? 'Waiting for sample' : row.status === 'DIRECTIONAL' ? 'Directional' : 'Not read'}</span></div>
        <div className="hfm-kpi-value"><b>{value(row)}</b>{row.target ? <small>/ {row.target.toLocaleString()} target</small> : null}</div>
        {row.maturity && <small className="hfm-maturity">{row.maturity}</small>}
      </div>)}</div> : null}
      {hours?.people?.length ? <p className="hfm-foot">Team hours this week: {hours.people.map((person) => `${person.label} ${person.hours}h`).join(' · ')}</p> : null}
    </div>
  )
}
