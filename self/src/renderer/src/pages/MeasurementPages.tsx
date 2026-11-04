import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight, Calculator, Check, Database, Plus, Trash2 } from 'lucide-react'
import type { EntityRecord, MetricDefinition } from '@shared/contracts'
import { useEntities, usePreset, useWorkspaceRecords } from '../hooks'
import { Button, Card, Empty, Field, Metric, PageHeader, StatusBadge, TextArea } from '../components/ui'
import { CurrentWeekTasks } from '../components/CurrentWeekTasks'
import { BusinessPanel } from '../components/BusinessPanel'

type MetricsViewMode = 'cards' | 'table'
type MetricsRangePreset = 'week' | 'month' | 'year' | 'custom'

function dateKey(value = new Date()): string {
  if (!(value instanceof Date)) return String(value).slice(0, 10)
  const year = value.getFullYear()
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function addDays(value: string, days: number): string {
  const [year, month, day] = value.split('-').map(Number)
  const date = new Date(Date.UTC(year ?? 1970, (month ?? 1) - 1, day ?? 1))
  date.setUTCDate(date.getUTCDate() + days)
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}-${String(date.getUTCDate()).padStart(2, '0')}`
}

function rangeForPreset(preset: MetricsRangePreset, anchor: string, customStart: string, customEnd: string): { start: string; end: string } {
  if (preset === 'custom') return { start: customStart || anchor, end: customEnd || anchor }
  const date = new Date(`${anchor}T00:00:00`)
  if (preset === 'week') {
    const day = (date.getDay() + 6) % 7
    const start = addDays(anchor, -day)
    return { start, end: addDays(start, 6) }
  }
  if (preset === 'month') {
    const start = new Date(date.getFullYear(), date.getMonth(), 1)
    const end = new Date(date.getFullYear(), date.getMonth() + 1, 0)
    return { start: dateKey(start), end: dateKey(end) }
  }
  return { start: `${date.getFullYear()}-01-01`, end: `${date.getFullYear()}-12-31` }
}

function datesInRange(start: string, end: string): string[] {
  const dates: string[] = []
  let cursor = start <= end ? start : end
  const limit = start <= end ? end : start
  while (cursor <= limit && dates.length < 370) {
    dates.push(cursor)
    cursor = addDays(cursor, 1)
  }
  return dates.reverse()
}

function workspaceMetricToDefinition(record: EntityRecord, fallback?: MetricDefinition): MetricDefinition {
  return {
    id: record.id,
    domainId: String(record.domainId ?? fallback?.domainId ?? 'business'),
    name: String(record.title ?? record.name ?? fallback?.name ?? record.id),
    description: String(record.description ?? fallback?.description ?? ''),
    unit: String(record.unit ?? fallback?.unit ?? ''),
    valueType: (record.valueType ?? fallback?.valueType ?? 'number') as MetricDefinition['valueType'],
    direction: (record.direction ?? fallback?.direction ?? 'higher_better') as MetricDefinition['direction'],
    aggregation: (record.aggregation ?? fallback?.aggregation ?? 'sum') as MetricDefinition['aggregation'],
    inputFrequency: (record.inputFrequency ?? fallback?.inputFrequency ?? 'daily') as MetricDefinition['inputFrequency'],
    requiredForDayClose: Boolean(record.requiredForDayClose ?? fallback?.requiredForDayClose ?? false),
    showInTodayOutput: typeof record.showInTodayOutput === 'boolean' ? record.showInTodayOutput : fallback?.showInTodayOutput,
    showInDailyScorecard: typeof record.showInDailyScorecard === 'boolean' ? record.showInDailyScorecard : fallback?.showInDailyScorecard,
    targetMin: record.targetMin === undefined ? fallback?.targetMin : Number(record.targetMin),
    targetMax: record.targetMax === undefined ? fallback?.targetMax : Number(record.targetMax),
    energyMode: (record.energyMode ?? fallback?.energyMode) as MetricDefinition['energyMode'],
    energyCostPerUnit: record.energyCostPerUnit === undefined ? fallback?.energyCostPerUnit : Number(record.energyCostPerUnit),
    intensityZone: record.intensityZone === undefined ? fallback?.intensityZone : Number(record.intensityZone),
    active: record.status !== 'Paused' && record.archived !== true && Boolean(record.active ?? fallback?.active ?? true)
  }
}

export function MetricsPage() {
  const preset = usePreset()
  const queryClient = useQueryClient()
  const today = dateKey()
  const observations = useEntities('observations')
  const workspaceMetrics = useWorkspaceRecords('db_metrics')
  const [date, setDate] = useState(today)
  const [viewMode, setViewMode] = useState<MetricsViewMode>('cards')
  const [rangePreset, setRangePreset] = useState<MetricsRangePreset>('week')
  const [customStart, setCustomStart] = useState(addDays(today, -6))
  const [customEnd, setCustomEnd] = useState(today)
  const [values, setValues] = useState<Record<string, string | boolean>>({})
  const metrics = useMemo(() => {
    const presetMetrics = preset.data?.metrics ?? []
    const presetById = new Map(presetMetrics.map((metric) => [metric.id, metric]))
    const workspaceById = new Map(workspaceMetrics.records.map((record) => [record.id, workspaceMetricToDefinition(record, presetById.get(record.id))]))
    for (const metric of presetMetrics) if (!workspaceById.has(metric.id)) workspaceById.set(metric.id, metric)
    return [...workspaceById.values()]
      .filter((metric) => metric.active && (metric.inputFrequency === 'daily' || metric.showInDailyScorecard === true))
      .sort((a, b) => {
        const aTrackable = a.showInDailyScorecard === true ? 0 : 1
        const bTrackable = b.showInDailyScorecard === true ? 0 : 1
        return aTrackable - bTrackable || a.name.localeCompare(b.name)
      })
  }, [preset.data?.metrics, workspaceMetrics.records])
  const existing = observations.records.filter((record) => record.date === date)
  const activeRange = rangeForPreset(rangePreset, date, customStart, customEnd)
  const tableDates = useMemo(() => datesInRange(activeRange.start, activeRange.end), [activeRange.start, activeRange.end])
  const observationByMetricDate = useMemo(() => {
    const map = new Map<string, EntityRecord>()
    for (const observation of observations.records) map.set(`${observation.metricId}::${observation.date}`, observation)
    return map
  }, [observations.records])

  function displayedValue(metric: MetricDefinition, targetDate: string): string {
    const logged = observationByMetricDate.get(`${metric.id}::${targetDate}`)
    if (!logged) return ''
    if (metric.valueType === 'boolean') return logged.booleanValue === true ? 'yes' : logged.booleanValue === false ? 'no' : ''
    if (metric.valueType === 'text') return String(logged.textValue ?? '')
    return logged.numericValue === null || logged.numericValue === undefined ? '' : String(logged.numericValue)
  }

  async function saveMetric(metric: MetricDefinition, input: string | boolean, targetDate = date): Promise<void> {
    const logged = observationByMetricDate.get(`${metric.id}::${targetDate}`)
    if (input === '') {
      if (logged) await observations.remove(logged.id)
      return
    }
    await window.transcendence.metrics.log({
      id: `observation_${metric.id}_${targetDate}`,
      metricId: metric.id,
      date: targetDate,
      numericValue: metric.valueType === 'boolean' || metric.valueType === 'text' ? null : Number(input),
      booleanValue: metric.valueType === 'boolean' ? Boolean(input) : null,
      textValue: metric.valueType === 'text' ? String(input) : null,
      source: 'manual'
    })
    await queryClient.invalidateQueries()
  }

  return (
    <>
      <PageHeader
        eyebrow="DYNAMIC DAILY INPUT"
        title="KPIs & metrics"
        description="Metrics judge reality. Log today's inputs; required fields gate day close."
        actions={<div className="metrics-page-actions"><Link className="button button-secondary" to="/database/db_metrics"><Database size={15} /> Configure metrics</Link><div className="metrics-view-tabs"><button className={viewMode === 'cards' ? 'active' : ''} onClick={() => setViewMode('cards')}>Daily cards</button><button className={viewMode === 'table' ? 'active' : ''} onClick={() => setViewMode('table')}>Table history</button></div><Field label="Observation date" type="date" value={date} onChange={(event) => setDate(event.target.value)} /></div>}
      />
      <BusinessPanel sections={['kpis']} adds={['metric', 'goal']} title="Business KPIs" />
      <CurrentWeekTasks />
      {viewMode === 'cards' ? <div className="metric-input-grid">
          {metrics.map((metric) => {
            const logged = existing.find((record) => record.metricId === metric.id)
            return (
              <Card key={metric.id}>
                <div className="metric-input-title">
                  <div>
                    <strong>{metric.name}</strong>
                    <span>{metric.unit}</span>
                  </div>
                  {metric.requiredForDayClose && <StatusBadge tone={logged ? 'good' : 'warning'}>REQUIRED</StatusBadge>}
                </div>
                {metric.valueType === 'boolean' ? (
                  <div className="boolean-metric-input" role="group" aria-label={`${metric.name} yes or no`}>
                    <button className={(values[metric.id] ?? logged?.booleanValue) === true ? 'selected yes' : ''} onClick={() => { setValues((current) => ({ ...current, [metric.id]: true })); void saveMetric(metric, true) }}>Yes</button>
                    <button className={(values[metric.id] ?? logged?.booleanValue) === false && Boolean(logged || metric.id in values) ? 'selected no' : ''} onClick={() => { setValues((current) => ({ ...current, [metric.id]: false })); void saveMetric(metric, false) }}>No</button>
                    <small>Floor calculation: percent of logged days marked Yes.</small>
                  </div>
                ) : metric.valueType === 'text' ? (
                  <textarea
                    value={String(values[metric.id] ?? logged?.textValue ?? '')}
                    onChange={(event) => setValues((current) => ({ ...current, [metric.id]: event.target.value }))}
                    onBlur={(event) => void saveMetric(metric, event.target.value)}
                  />
                ) : (
                  <input
                    type="number"
                    step="any"
                    value={String(values[metric.id] ?? logged?.numericValue ?? '')}
                    onChange={(event) => setValues((current) => ({ ...current, [metric.id]: event.target.value }))}
                    onBlur={(event) => void saveMetric(metric, event.target.value)}
                    onKeyDown={(event) => { if (event.key === 'Enter') void saveMetric(metric, event.currentTarget.value) }}
                  />
                )}
                {logged && (
                  <small className="logged-marker">
                    <Check size={13} /> Logged
                  </small>
                )}
              </Card>
            )
          })}
        </div>
        : <Card className="metric-table-card">
          <div className="metric-table-controls">
            <div>
              <span>Observation table</span>
              <strong>{activeRange.start} to {activeRange.end}</strong>
              <small>{tableDates.length} rows loaded for this range. Change the filter to load a different slice.</small>
            </div>
            <div className="metric-range-buttons">
              {(['week', 'month', 'year', 'custom'] as MetricsRangePreset[]).map((presetName) => <button key={presetName} className={rangePreset === presetName ? 'active' : ''} onClick={() => setRangePreset(presetName)}>{presetName === 'week' ? 'This week' : presetName === 'month' ? 'This month' : presetName === 'year' ? 'This year' : 'Custom'}</button>)}
            </div>
            {rangePreset === 'custom' && <div className="metric-custom-range"><Field label="From" type="date" value={customStart} onChange={(event) => setCustomStart(event.target.value)} /><Field label="To" type="date" value={customEnd} onChange={(event) => setCustomEnd(event.target.value)} /></div>}
          </div>
          <div className="metric-observation-table-wrap">
            <table className="metric-observation-table">
              <thead><tr><th>Date</th>{metrics.map((metric) => <th key={metric.id}>{metric.name}<small>{metric.unit}</small></th>)}<th /></tr></thead>
              <tbody>
                {tableDates.map((rowDate) => <tr key={rowDate}>
                  <th>{rowDate}</th>
                  {metrics.map((metric) => {
                    const logged = observationByMetricDate.get(`${metric.id}::${rowDate}`)
                    return <td key={metric.id}>{metric.valueType === 'boolean'
                      ? <select className="metric-cell-input" value={displayedValue(metric, rowDate)} onChange={(event) => void saveMetric(metric, event.target.value === 'yes' ? true : event.target.value === 'no' ? false : '', rowDate)}><option value="">Not logged</option><option value="yes">Yes</option><option value="no">No</option></select>
                      : <input className="metric-cell-input" type={metric.valueType === 'text' ? 'text' : 'number'} step="any" defaultValue={displayedValue(metric, rowDate)} onBlur={(event) => void saveMetric(metric, event.target.value, rowDate)} onKeyDown={(event) => { if (event.key === 'Enter') event.currentTarget.blur() }} />}
                      {logged && <small className="metric-cell-logged">logged</small>}</td>
                  })}
                  <td><button className="metric-row-clear" title={`Clear ${rowDate}`} onClick={async () => { const rows = observations.records.filter((observation) => observation.date === rowDate); await Promise.all(rows.map((observation) => observations.remove(observation.id))); await queryClient.invalidateQueries() }}><Trash2 size={14} /></button></td>
                </tr>)}
              </tbody>
            </table>
          </div>
        </Card>}
      <div className="autosave-indicator"><Check size={13} /> Inputs autosave and recalculate the workspace.</div>
    </>
  )
}

export function FloorMapperPage() {
  const preset = usePreset()
  const result = useQuery({
    queryKey: ['floors', 'mapper'],
    queryFn: () => window.transcendence.metrics.calculateFloors()
  })
  const floors = result.data ?? []

  return (
    <>
      <PageHeader
        eyebrow="FLOOR ENGINE"
        title="Floors"
        description="Map the lowest behavior you actually tolerate. Missing days are excluded from statistics but block a flip when evidence is thin."
        actions={<div className="metrics-page-actions">
          <Link className="button button-secondary" to="/database/db_floors"><Database size={15} /> Configure floors</Link>
          <Button variant="secondary" onClick={() => void result.refetch()}><Calculator size={16} /> Recalculate</Button>
        </div>}
      />
      <div className="floor-grid">
        {floors.map((floor) => {
          const definition = preset.data?.floors.find((item) => item.id === floor.floorId)
          const metric = preset.data?.metrics.find((item) => item.id === definition?.metricId)
          return (
            <Card key={floor.floorId} tone={floor.flipped ? 'success' : floor.status === 'below_floor' ? 'danger' : 'default'}>
              <div className="card-heading">
                <div>
                  <span className="eyebrow">{metric?.name}</span>
                  <h2>{definition?.name}</h2>
                </div>
                <StatusBadge tone={floor.flipped ? 'good' : floor.status === 'below_floor' ? 'bad' : 'neutral'}>
                  {floor.status.replaceAll('_', ' ')}
                </StatusBadge>
              </div>
              <div className="floor-values">
                <Metric label="Current floor" value={floor.currentFloor?.toFixed(1) ?? '—'} />
                <Metric label="Average" value={floor.averageState?.toFixed(1) ?? '—'} />
                <Metric label="Ceiling" value={floor.currentCeiling?.toFixed(1) ?? '—'} />
                <Metric label="Next floor" value={floor.desiredFloor} />
              </div>
              <div className="progress-track">
                <div style={{ width: `${Math.min(100, floor.coverage * 100)}%` }} />
              </div>
              <small>
                {floor.qualifyingDays} qualifying days · {floor.consecutiveDays} consecutive · {Math.round(floor.coverage * 100)}% coverage
              </small>
              <ul className="trace-list">
                {floor.explanation.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </Card>
          )
        })}
        {!floors.length && <Empty>No active floors configured.</Empty>}
      </div>
    </>
  )
}

export function LevelEnginePage() {
  const preset = usePreset()
  const evaluation = useQuery({
    queryKey: ['level', 'engine'],
    queryFn: () => window.transcendence.metrics.evaluateLevel()
  })
  const current = evaluation.data?.currentLevel ?? 0

  return (
    <>
      <PageHeader
        eyebrow="LEVEL ENGINE"
        title={`Level ${current}: ${evaluation.data?.currentTitle ?? 'Evaluating'}`}
        description="The highest level with complete behavioral evidence is the current operating level."
      />
      <div className="level-track">
        {(preset.data?.levels ?? []).map((level) => {
          const unlocked = level.levelNumber <= current
          const conditions = evaluation.data?.conditions.filter((condition) => condition.levelId === level.id) ?? []
          return (
            <Card key={level.id} className={unlocked ? 'level-unlocked' : 'level-locked'}>
              <div className="level-number">{level.levelNumber}</div>
              <h2>{level.title}</h2>
              <p>{level.description}</p>
              <StatusBadge tone={unlocked ? 'good' : 'neutral'}>{unlocked ? 'UNLOCKED' : 'LOCKED'}</StatusBadge>
              <div className="condition-list">
                {level.requiredConditions.map((condition, index) => {
                  const result = conditions[index]
                  const metric = preset.data?.metrics.find((item) => item.id === condition.metricId)
                  return (
                    <div key={`${level.id}_${index}`} className="condition-row">
                      <span>{metric?.name ?? condition.metricId}</span>
                      <strong>
                        {result?.actual?.toFixed(1) ?? '—'} {condition.operator} {condition.value}
                      </strong>
                    </div>
                  )
                })}
              </div>
            </Card>
          )
        })}
      </div>
    </>
  )
}

export function StandardsPage() {
  const standards = useEntities('standards')
  const domains = useEntities('domains')
  const [showForm, setShowForm] = useState(false)
  const defaultDomain = String(domains.records[0]?.id ?? 'custom')

  async function add(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    await standards.save({
      id: `standard_${crypto.randomUUID()}`,
      domainId: String(data.get('domainId')),
      title: String(data.get('title')),
      minimumBehavior: String(data.get('minimumBehavior')),
      breachCondition: String(data.get('breachCondition')),
      breachPenalty: String(data.get('breachPenalty')),
      active: true
    })
    event.currentTarget.reset()
    setShowForm(false)
  }

  return (
    <>
      <PageHeader
        eyebrow="STANDARDS SYSTEM"
        title="Define what you no longer tolerate"
        description="Standards describe minimum behavior, objective breach evidence, and a corrective action."
        actions={
          <Button onClick={() => setShowForm((value) => !value)}>
            <Plus size={16} /> New standard
          </Button>
        }
      />
      {showForm && (
        <Card className="section-card">
          <form className="form-grid compact" onSubmit={(event) => void add(event)}>
            <label className="field">
              <span>Domain</span>
              <select name="domainId" defaultValue={defaultDomain}>
                {domains.records.map((domain) => (
                  <option key={domain.id} value={domain.id}>
                    {String(domain.name)}
                  </option>
                ))}
              </select>
            </label>
            <Field label="Title" name="title" required />
            <TextArea label="Minimum behavior" name="minimumBehavior" rows={3} required />
            <TextArea label="Objective breach condition" name="breachCondition" rows={3} required />
            <TextArea label="Corrective action" name="breachPenalty" rows={3} required />
            <Button type="submit">Save standard</Button>
          </form>
        </Card>
      )}
      <div className="standard-list">
        {standards.records.map((standard) => (
          <Card key={standard.id}>
            <div className="card-heading">
              <div>
                <span className="eyebrow">{String(standard.domainId)}</span>
                <h2>{String(standard.title)}</h2>
              </div>
              <ArrowUpRight size={18} />
            </div>
            <dl className="definition-list">
              <dt>Minimum</dt>
              <dd>{String(standard.minimumBehavior)}</dd>
              <dt>Breach</dt>
              <dd>{String(standard.breachCondition)}</dd>
              <dt>Correction</dt>
              <dd>{String(standard.breachPenalty)}</dd>
            </dl>
          </Card>
        ))}
      </div>
    </>
  )
}

export function DomainLayerPage({ domainId, title }: { domainId: string; title: string }) {
  const preset = usePreset()
  const observations = useEntities('observations')
  const metrics = useMemo(
    () => preset.data?.metrics.filter((metric) => metric.domainId === domainId && metric.active) ?? [],
    [preset.data, domainId]
  )
  const latestByMetric = useMemo(
    () =>
      Object.fromEntries(
        metrics.map((metric) => [
          metric.id,
          observations.records
            .filter((record) => record.metricId === metric.id)
            .sort((a, b) => String(b.date).localeCompare(String(a.date)))[0]
        ])
      ),
    [metrics, observations.records]
  )

  return (
    <>
      <PageHeader
        eyebrow="PRESET-DRIVEN DOMAIN LAYER"
        title={title}
        description="This view is generated from domain and metric definitions, not hardcoded business logic."
      />
      <div className="metric-input-grid">
        {metrics.map((metric: MetricDefinition) => {
          const latest = latestByMetric[metric.id]
          const value = latest?.numericValue ?? latest?.booleanValue ?? latest?.textValue ?? '—'
          return (
            <Card key={metric.id}>
              <Metric label={metric.name} value={String(value)} detail={`${metric.unit} · ${metric.aggregation}`} />
            </Card>
          )
        })}
        {!metrics.length && <Empty>Add active metrics to this domain in Config Studio.</Empty>}
      </div>
    </>
  )
}
