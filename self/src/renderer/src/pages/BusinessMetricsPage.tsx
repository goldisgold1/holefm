import { useMemo, useState } from 'react'
import { ArrowLeft, ArrowRight, ArrowUp, ArrowDown, Calculator, FlaskConical, GitBranch, Plus, Table2, Trash2 } from 'lucide-react'
import type { EntityRecord, MetricObservation } from '@shared/contracts'
import { columnName, evaluateBusinessFormula, expandRange } from '@shared/business-metrics'
import { useEntities, useWorkspaceRecords } from '../hooks'
import { Button, Card, Empty, Field, PageHeader, StatusBadge } from '../components/ui'

type BusinessColumnType = 'metric' | 'formula' | 'manual'
type SummaryAggregate = 'sum' | 'average' | 'min' | 'max' | 'count'
type StageMode = 'sum' | 'average' | 'last'
type StageStatus = 'No data' | 'Sample' | 'Latency' | 'Weak' | 'Good' | 'Great'
type LeverStatus = 'planned' | 'running' | 'invalid' | 'winner' | 'loser'

type BusinessColumn = {
  id: string
  title: string
  type: BusinessColumnType
  metricId?: string
  formula?: string
  unit?: string
}

type BusinessSummary = {
  id: string
  title: string
  range: string
  aggregate: SummaryAggregate
}

type FunnelStage = {
  id: string
  title: string
  metricIds: string[]
  mode: StageMode
  unit?: string
  previousStageId?: string
  minSample?: number
  goodMin?: number
  greatMin?: number
  latencyDays?: number
  fix?: string
  color?: string
}

type FunnelCost = {
  id: string
  title: string
  spendMetricId?: string
  denominatorStageId?: string
}

type LeverTest = {
  id: string
  title: string
  stageId?: string
  hypothesis?: string
  variableChanged?: string
  constants?: string
  sampleTarget?: number
  latencyDays?: number
  startDate?: string
  endDate?: string
  status: LeverStatus
  result?: string
  decision?: string
}

type ManualCells = Record<string, Record<string, string>>

const STAGE_COLORS = ['#38bdf8', '#a78bfa', '#34d399', '#22d3ee', '#f59e0b', '#fb7185']
const LEVER_STATUSES: LeverStatus[] = ['planned', 'running', 'invalid', 'winner', 'loser']

function dateKey(value = new Date()): string {
  const year = value.getFullYear()
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function addDays(value: string, days: number): string {
  const [year, month, day] = value.split('-').map(Number)
  const date = new Date(year ?? 1970, (month ?? 1) - 1, day ?? 1)
  date.setDate(date.getDate() + days)
  return dateKey(date)
}

function daysBetween(from: string, until: string): number {
  const start = new Date(`${from}T00:00:00`)
  const end = new Date(`${until}T00:00:00`)
  return Math.max(0, Math.round((end.getTime() - start.getTime()) / 86_400_000))
}

function datesInRange(from: string, until: string): string[] {
  const dates: string[] = []
  let cursor = from <= until ? from : until
  const end = from <= until ? until : from
  while (cursor <= end && dates.length < 370) {
    dates.push(cursor)
    cursor = addDays(cursor, 1)
  }
  return dates
}

function readArray<T>(value: unknown, fallback: T[]): T[] {
  return Array.isArray(value) ? value as T[] : fallback
}

function readObject<T extends object>(value: unknown, fallback: T): T {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as T : fallback
}

function formatNumber(value: number | null, unit = ''): string {
  if (value === null || !Number.isFinite(value)) return 'No data'
  const formatted = Math.abs(value) >= 100 ? value.toFixed(0) : Number.isInteger(value) ? String(value) : value.toFixed(1)
  if (unit === '$') return `$${formatted}`
  if (unit === '%') return `${formatted}%`
  return unit ? `${formatted} ${unit}` : formatted
}

function observationValue(observation: MetricObservation | undefined): number | null {
  if (!observation) return null
  if (typeof observation.numericValue === 'number') return observation.numericValue
  if (typeof observation.booleanValue === 'boolean') return observation.booleanValue ? 1 : 0
  return null
}

function defaultFunnelStages(): FunnelStage[] {
  return [
    { id: 'stage_reach', title: 'Reach / views', metricIds: ['views', 'organic_views'], mode: 'sum', unit: 'views', color: STAGE_COLORS[0], minSample: 5000, goodMin: 5000, latencyDays: 1, fix: 'Push enough reach before judging conversion. Isolate creative, hook, format, tone, loop, and source quality.' },
    { id: 'stage_profile', title: 'Profile visits', metricIds: ['profile_visits'], mode: 'sum', unit: 'visits', previousStageId: 'stage_reach', color: STAGE_COLORS[1], minSample: 100, goodMin: 8, greatMin: 21, latencyDays: 1, fix: 'Fix creative-to-profile match, hook, thumbnail/opening frame, persona, outfit, and profile promise.' },
    { id: 'stage_bio', title: 'Bio link clicks', metricIds: ['bio_link_clicks', 'blc'], mode: 'sum', unit: 'clicks', previousStageId: 'stage_profile', color: STAGE_COLORS[2], minSample: 100, goodMin: 16, greatMin: 26, latencyDays: 1, fix: 'Fix bio CTA, highlights, pinned posts, trust, and profile-to-link promise.' },
    { id: 'stage_telegram', title: 'Telegram subscribers', metricIds: ['telegram_subs'], mode: 'sum', unit: 'subs', previousStageId: 'stage_bio', color: STAGE_COLORS[3], minSample: 50, goodMin: 25, greatMin: 45, latencyDays: 2, fix: 'Fix Link.bio/GAML CTA, hop count, load speed, trust wording, and group promise.' },
    { id: 'stage_fanvue', title: 'Fanvue opens', metricIds: ['fanvue_clicks', 'fanvue_opens'], mode: 'sum', unit: 'opens', previousStageId: 'stage_telegram', color: STAGE_COLORS[4], minSample: 50, goodMin: 41, greatMin: 66, latencyDays: 2, fix: 'Fix Fanvue CTA, profile picture, wallpaper, background, and reduce scammy wording.' },
    { id: 'stage_subs', title: 'Paid subs', metricIds: ['subs', 'new_subs'], mode: 'sum', unit: 'subs', previousStageId: 'stage_fanvue', color: STAGE_COLORS[5], minSample: 30, goodMin: 3, greatMin: 7, latencyDays: 3, fix: 'Fix Fanvue profile, wallpaper, offer, price, free trials, feed volume, and audience match.' }
  ]
}

function defaultConstants(): string[] {
  return [
    '3 stories per day; last story includes CTA.',
    'At least $15 adspend or the configured minimum sample before judging.',
    'Keep persona, outfit type, model, source, funnel, and offer constant while one lever test runs.'
  ]
}

function defaultCosts(): FunnelCost[] {
  return [
    { id: 'cost_ppv', title: 'CPPV', spendMetricId: '', denominatorStageId: 'stage_profile' },
    { id: 'cost_cpb', title: 'CPB', spendMetricId: '', denominatorStageId: 'stage_bio' },
    { id: 'cost_cpfo', title: 'CPFO', spendMetricId: '', denominatorStageId: 'stage_fanvue' },
    { id: 'cost_cps', title: 'CPS', spendMetricId: '', denominatorStageId: 'stage_subs' }
  ]
}

function metricTitle(metric: EntityRecord | undefined, fallback = 'Select metric'): string {
  return String(metric?.title ?? metric?.name ?? metric?.id ?? fallback)
}

function badgeTone(status: StageStatus): 'neutral' | 'good' | 'bad' | 'warning' {
  if (status === 'Weak') return 'bad'
  if (status === 'Sample' || status === 'Latency') return 'warning'
  if (status === 'Good' || status === 'Great') return 'good'
  return 'neutral'
}

export function BusinessMetricsPage() {
  const today = dateKey()
  const sheets = useWorkspaceRecords('db_business_metrics')
  const metrics = useWorkspaceRecords('db_metrics')
  const observations = useEntities('observations')
  const [selectedSheetId, setSelectedSheetId] = useState<string>()
  const [selectedColumnId, setSelectedColumnId] = useState<string>()
  const [selectedSummaryId, setSelectedSummaryId] = useState<string>()
  const [selectedStageId, setSelectedStageId] = useState<string>()
  const [selectedTestId, setSelectedTestId] = useState<string>()
  const [showTable, setShowTable] = useState(false)

  const activeSheet = useMemo(() => {
    if (!sheets.records.length) return undefined
    return sheets.records.find((record) => record.id === selectedSheetId) ?? sheets.records[0]
  }, [selectedSheetId, sheets.records])
  const columns = readArray<BusinessColumn>(activeSheet?.columns, [])
  const summaries = readArray<BusinessSummary>(activeSheet?.summaries, [])
  const manualCells = readObject<ManualCells>(activeSheet?.manualCells, {})
  const stages = readArray<FunnelStage>(activeSheet?.funnelStages, defaultFunnelStages())
  const constants = readArray<string>(activeSheet?.funnelConstants, defaultConstants())
  const costs = readArray<FunnelCost>(activeSheet?.funnelCosts, defaultCosts())
  const leverTests = readArray<LeverTest>(activeSheet?.leverTests, [])
  const rangeStart = String(activeSheet?.rangeStart ?? addDays(today, -6))
  const rangeEnd = String(activeSheet?.rangeEnd ?? today)
  const spendMetricId = String(activeSheet?.spendMetricId ?? '')
  const dates = useMemo(() => datesInRange(rangeStart, rangeEnd), [rangeEnd, rangeStart])
  const selectedColumn = selectedColumnId ? columns.find((column) => column.id === selectedColumnId) : undefined
  const selectedSummary = selectedSummaryId ? summaries.find((summary) => summary.id === selectedSummaryId) : undefined
  const selectedStage = selectedStageId ? stages.find((stage) => stage.id === selectedStageId) : undefined
  const selectedTest = selectedTestId ? leverTests.find((test) => test.id === selectedTestId) : undefined
  const metricById = useMemo(() => new Map(metrics.records.map((metric) => [String(metric.id), metric])), [metrics.records])
  const observationByMetricDate = useMemo(() => {
    const map = new Map<string, MetricObservation>()
    for (const observation of observations.records as MetricObservation[]) map.set(`${observation.metricId}:${observation.date}`, observation)
    return map
  }, [observations.records])

  function metricValues(metricId: string): number[] {
    return dates.map((date) => observationValue(observationByMetricDate.get(`${metricId}:${date}`))).filter((value): value is number => value !== null)
  }

  function aggregateMetric(metricId: string, mode: StageMode): number | null {
    const values = metricValues(metricId)
    if (!values.length) return null
    if (mode === 'last') return values.at(-1) ?? null
    if (mode === 'average') return values.reduce((sum, value) => sum + value, 0) / values.length
    return values.reduce((sum, value) => sum + value, 0)
  }

  function stageValue(stage: FunnelStage): number | null {
    const values = stage.metricIds.map((metricId) => aggregateMetric(metricId, stage.mode)).filter((value): value is number => value !== null)
    return values.length ? values.reduce((sum, value) => sum + value, 0) : null
  }

  function stageRate(stage: FunnelStage): number | null {
    const previous = stages.find((candidate) => candidate.id === stage.previousStageId)
    const numerator = stageValue(stage)
    const denominator = previous ? stageValue(previous) : null
    if (numerator === null || !denominator) return null
    return (numerator / denominator) * 100
  }

  function stageSample(stage: FunnelStage): number | null {
    const previous = stages.find((candidate) => candidate.id === stage.previousStageId)
    return previous ? stageValue(previous) : stageValue(stage)
  }

  function stageStatus(stage: FunnelStage): StageStatus {
    const value = stageValue(stage)
    const rate = stageRate(stage)
    const basis = stage.previousStageId ? rate : value
    const sample = stageSample(stage)
    if (basis === null) return 'No data'
    if (stage.minSample && (sample === null || sample < stage.minSample)) return 'Sample'
    if (stage.latencyDays && daysBetween(rangeStart, rangeEnd) < stage.latencyDays) return 'Latency'
    if (stage.greatMin && basis >= stage.greatMin) return 'Great'
    if (stage.goodMin && basis >= stage.goodMin) return 'Good'
    return 'Weak'
  }

  function stageDiagnosis(stage: FunnelStage): string {
    const status = stageStatus(stage)
    if (status === 'Sample') return `Collect ${stage.minSample ?? 0} ${stage.previousStageId ? 'previous-stage events' : stage.unit ?? 'events'} before judging.`
    if (status === 'Latency') return `Wait ${stage.latencyDays ?? 0} day latency before selecting a winner.`
    if (status === 'Weak') return stage.fix ?? 'Pick one variable, change it, and run a controlled test.'
    if (status === 'No data') return 'Bind metrics to this stage or log evidence in Metrics Judge Reality.'
    return 'In KPI. Keep constants stable or move pressure to the next bottleneck.'
  }

  function bottleneck(): FunnelStage | undefined {
    return stages.find((stage) => ['Weak', 'Sample', 'Latency', 'No data'].includes(stageStatus(stage)))
  }

  function columnLetter(column: BusinessColumn): string {
    return columnName(columns.findIndex((candidate) => candidate.id === column.id))
  }

  function numericValueFor(date: string, column: BusinessColumn, stack = new Set<string>()): number | null {
    if (stack.has(`${date}:${column.id}`)) return null
    stack.add(`${date}:${column.id}`)
    if (column.type === 'metric' && column.metricId) return observationValue(observationByMetricDate.get(`${column.metricId}:${date}`))
    if (column.type === 'manual') {
      const numeric = Number(manualCells[date]?.[column.id])
      return Number.isFinite(numeric) ? numeric : null
    }
    if (column.type === 'formula' && column.formula) {
      const currentRowValues = new Map(columns.map((candidate) => [columnLetter(candidate), numericValueFor(date, candidate, new Set(stack))]))
      return evaluateBusinessFormula(column.formula, (key) => currentRowValues.get(key.replace(/\d+/g, '').toUpperCase()) ?? null)
    }
    return null
  }

  function displayValueFor(date: string, column: BusinessColumn): string {
    if (column.type === 'manual') return manualCells[date]?.[column.id] ?? ''
    const metric = column.metricId ? metricById.get(column.metricId) : undefined
    return formatNumber(numericValueFor(date, column), column.unit || String(metric?.unit ?? ''))
  }

  function inputValueFor(date: string, column: BusinessColumn): string {
    if (column.type === 'manual') return manualCells[date]?.[column.id] ?? ''
    if (column.type !== 'metric' || !column.metricId) return displayValueFor(date, column)
    const observation = observationByMetricDate.get(`${column.metricId}:${date}`)
    const metric = metricById.get(column.metricId)
    if (metric?.valueType === 'boolean') return observation?.booleanValue === true ? 'yes' : observation?.booleanValue === false ? 'no' : ''
    const value = observationValue(observation)
    return value === null ? '' : String(value)
  }

  function numericByTableCell(key: string): number | null {
    const match = /^([A-Z]+)(\d+)$/i.exec(key)
    if (!match) return null
    const columnIndex = match[1]!.toUpperCase().split('').reduce((sum, letter) => sum * 26 + letter.charCodeAt(0) - 64, 0) - 1
    const rowIndex = Number(match[2]) - 1
    const column = columns[columnIndex]
    const date = dates[rowIndex]
    return column && date ? numericValueFor(date, column) : null
  }

  function summaryValue(summary: BusinessSummary): number | null {
    const values = expandRange(summary.range).map(numericByTableCell).filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
    if (!values.length) return null
    if (summary.aggregate === 'sum') return values.reduce((sum, value) => sum + value, 0)
    if (summary.aggregate === 'average') return values.reduce((sum, value) => sum + value, 0) / values.length
    if (summary.aggregate === 'min') return Math.min(...values)
    if (summary.aggregate === 'max') return Math.max(...values)
    return values.length
  }

  async function saveSheet(patch: Partial<EntityRecord>): Promise<void> {
    if (activeSheet) await sheets.save({ ...activeSheet, ...patch })
  }

  async function createSheet(): Promise<void> {
    const id = `business_sheet_${crypto.randomUUID()}`
    await sheets.save({
      id,
      title: 'Stage 3 Funnel',
      status: 'Active',
      rangeStart: addDays(today, -6),
      rangeEnd: today,
      columns: [],
      summaries: [],
      manualCells: {},
      spendMetricId: '',
      funnelStages: defaultFunnelStages(),
      funnelConstants: defaultConstants(),
      funnelCosts: defaultCosts(),
      leverTests: []
    })
    setSelectedSheetId(id)
  }

  async function saveStages(nextStages: FunnelStage[]): Promise<void> {
    await saveSheet({ funnelStages: nextStages })
  }

  async function updateStage(id: string, patch: Partial<FunnelStage>): Promise<void> {
    await saveStages(stages.map((stage) => stage.id === id ? { ...stage, ...patch } : stage))
  }

  async function toggleStageMetric(stage: FunnelStage, metricId: string): Promise<void> {
    const current = new Set(stage.metricIds)
    if (current.has(metricId)) current.delete(metricId)
    else current.add(metricId)
    await updateStage(stage.id, { metricIds: [...current] })
  }

  async function addStage(): Promise<void> {
    const stage: FunnelStage = { id: `stage_${crypto.randomUUID()}`, title: 'New funnel step', metricIds: [], mode: 'sum', previousStageId: stages.at(-1)?.id, color: STAGE_COLORS[stages.length % STAGE_COLORS.length], latencyDays: 1 }
    await saveStages([...stages, stage])
    setSelectedStageId(stage.id)
  }

  async function moveStage(id: string, direction: -1 | 1): Promise<void> {
    const index = stages.findIndex((stage) => stage.id === id)
    const target = index + direction
    if (index < 0 || target < 0 || target >= stages.length) return
    const next = [...stages]
    const [removed] = next.splice(index, 1)
    next.splice(target, 0, removed!)
    await saveStages(next)
  }

  async function deleteStage(id: string): Promise<void> {
    await saveStages(stages.filter((stage) => stage.id !== id).map((stage) => stage.previousStageId === id ? { ...stage, previousStageId: undefined } : stage))
    if (selectedStageId === id) setSelectedStageId(undefined)
  }

  async function saveCosts(nextCosts: FunnelCost[]): Promise<void> {
    await saveSheet({ funnelCosts: nextCosts })
  }

  async function updateCost(id: string, patch: Partial<FunnelCost>): Promise<void> {
    await saveCosts(costs.map((cost) => cost.id === id ? { ...cost, ...patch } : cost))
  }

  async function addCost(): Promise<void> {
    await saveCosts([...costs, { id: `cost_${crypto.randomUUID()}`, title: 'New cost', spendMetricId: '', denominatorStageId: stages[0]?.id }])
  }

  async function saveTests(nextTests: LeverTest[]): Promise<void> {
    await saveSheet({ leverTests: nextTests })
  }

  async function updateTest(id: string, patch: Partial<LeverTest>): Promise<void> {
    await saveTests(leverTests.map((test) => test.id === id ? { ...test, ...patch } : test))
  }

  async function addLeverTest(stageId?: string): Promise<void> {
    const test: LeverTest = {
      id: `lever_${crypto.randomUUID()}`,
      title: 'New lever test',
      stageId,
      hypothesis: '',
      variableChanged: '',
      constants: constants.join('\n'),
      sampleTarget: stageId ? stages.find((stage) => stage.id === stageId)?.minSample : undefined,
      latencyDays: stageId ? stages.find((stage) => stage.id === stageId)?.latencyDays : 1,
      startDate: today,
      endDate: addDays(today, 7),
      status: 'planned',
      result: '',
      decision: ''
    }
    await saveTests([...leverTests, test])
    setSelectedTestId(test.id)
    setSelectedStageId(undefined)
    setSelectedColumnId(undefined)
    setSelectedSummaryId(undefined)
  }

  async function saveColumns(nextColumns: BusinessColumn[]): Promise<void> {
    await saveSheet({ columns: nextColumns })
  }

  async function saveSummaries(nextSummaries: BusinessSummary[]): Promise<void> {
    await saveSheet({ summaries: nextSummaries })
  }

  async function updateColumn(id: string, patch: Partial<BusinessColumn>): Promise<void> {
    await saveColumns(columns.map((column) => column.id === id ? { ...column, ...patch } : column))
  }

  async function updateSummary(id: string, patch: Partial<BusinessSummary>): Promise<void> {
    await saveSummaries(summaries.map((summary) => summary.id === id ? { ...summary, ...patch } : summary))
  }

  async function addColumn(type: BusinessColumnType): Promise<void> {
    const metric = metrics.records.find((item) => item.status !== 'Paused')
    const column: BusinessColumn = {
      id: `column_${crypto.randomUUID()}`,
      title: type === 'metric' ? metricTitle(metric, 'Metric') : type === 'formula' ? 'Formula' : 'Manual',
      type,
      metricId: type === 'metric' ? String(metric?.id ?? '') : undefined,
      formula: type === 'formula' ? '=A1' : undefined
    }
    await saveColumns([...columns, column])
    setSelectedColumnId(column.id)
    setSelectedStageId(undefined)
    setSelectedSummaryId(undefined)
    setSelectedTestId(undefined)
  }

  async function addSummary(): Promise<void> {
    const summary: BusinessSummary = { id: `summary_${crypto.randomUUID()}`, title: 'Summary', range: 'A1:A7', aggregate: 'sum' }
    await saveSummaries([...summaries, summary])
    setSelectedSummaryId(summary.id)
    setSelectedStageId(undefined)
    setSelectedColumnId(undefined)
    setSelectedTestId(undefined)
  }

  async function moveColumn(id: string, direction: -1 | 1): Promise<void> {
    const index = columns.findIndex((column) => column.id === id)
    const target = index + direction
    if (index < 0 || target < 0 || target >= columns.length) return
    const next = [...columns]
    const [removed] = next.splice(index, 1)
    next.splice(target, 0, removed!)
    await saveColumns(next)
  }

  async function saveManualCell(date: string, columnId: string, value: string): Promise<void> {
    await saveSheet({ manualCells: { ...manualCells, [date]: { ...(manualCells[date] ?? {}), [columnId]: value } } })
  }

  async function saveMetricCell(date: string, column: BusinessColumn, value: string): Promise<void> {
    if (!column.metricId) return
    if (value === '') {
      const existing = observationByMetricDate.get(`${column.metricId}:${date}`)
      if (existing) await observations.remove(existing.id)
      return
    }
    const metric = metricById.get(column.metricId)
    await window.transcendence.metrics.log({
      id: `business_${column.metricId}_${date}`,
      metricId: column.metricId,
      date,
      numericValue: metric?.valueType === 'boolean' ? null : Number(value),
      booleanValue: metric?.valueType === 'boolean' ? value === 'yes' : null,
      textValue: null,
      source: 'business_metrics'
    })
  }

  const activeBottleneck = bottleneck()
  const spend = spendMetricId ? aggregateMetric(spendMetricId, 'sum') : null

  return (
    <>
      <PageHeader
        eyebrow="Business Funnel OS"
        title="Business Metrics"
        description="Build your own funnel, bind each step to Metrics DB, then diagnose bottlenecks with sample-size and latency gates."
        actions={<div className="business-sheet-actions">
          <select value={activeSheet?.id ?? ''} onChange={(event) => setSelectedSheetId(event.target.value)}>
            {sheets.records.map((sheet) => <option key={sheet.id} value={sheet.id}>{String(sheet.title ?? sheet.id)}</option>)}
          </select>
          <Button onClick={() => void createSheet()}><Plus size={16} /> New funnel</Button>
        </div>}
      />
      {!activeSheet ? (
        <Empty><Button onClick={() => void createSheet()}><Plus size={16} /> Create Business Funnel</Button></Empty>
      ) : (
        <div className="business-funnel-layout">
          <section className="business-funnel-main">
            <Card className="business-funnel-card">
              <div className="business-funnel-toolbar">
                <div><GitBranch size={17} /><strong>{String(activeSheet.title ?? 'Business Funnel')}</strong><span>{rangeStart} to {rangeEnd}</span></div>
                <div><Button variant="secondary" onClick={() => void addStage()}><Plus size={15} /> Add stage</Button><Button variant="secondary" onClick={() => setShowTable((value) => !value)}><Table2 size={15} /> {showTable ? 'Hide table' : 'Daily table'}</Button></div>
              </div>
              <div className="business-range-bar">
                <Field label="From" type="date" value={rangeStart} onChange={(event) => void saveSheet({ rangeStart: event.target.value })} />
                <Field label="Until" type="date" value={rangeEnd} onChange={(event) => void saveSheet({ rangeEnd: event.target.value })} />
                <label className="field"><span>Default spend metric</span><select value={spendMetricId} onChange={(event) => void saveSheet({ spendMetricId: event.target.value })}><option value="">No spend metric</option>{metrics.records.map((metric) => <option key={metric.id} value={String(metric.id)}>{metricTitle(metric)}</option>)}</select></label>
                <button onClick={() => void saveSheet({ rangeStart: addDays(today, -6), rangeEnd: today })}>This week</button>
                <button onClick={() => void saveSheet({ rangeStart: `${today.slice(0, 8)}01`, rangeEnd: today })}>This month</button>
              </div>
              <div className="business-funnel-canvas">
                {stages.map((stage, index) => {
                  const value = stageValue(stage)
                  const rate = stageRate(stage)
                  const status = stageStatus(stage)
                  const previous = stages.find((candidate) => candidate.id === stage.previousStageId)
                  return (
                    <button
                      className={`funnel-stage-card status-${status.toLowerCase().replace(/\s+/g, '-')}`}
                      key={stage.id}
                      onClick={() => {
                        setSelectedStageId(stage.id)
                        setSelectedColumnId(undefined)
                        setSelectedSummaryId(undefined)
                        setSelectedTestId(undefined)
                      }}
                    >
                      <span className="funnel-stage-color" style={{ background: stage.color ?? STAGE_COLORS[index % STAGE_COLORS.length] }} />
                      <small>{index === 0 ? 'Input pool' : `${previous?.title ?? 'Previous'} ->`}</small>
                      <strong>{stage.title}</strong>
                      <b>{formatNumber(value, stage.unit)}</b>
                      <em>{stage.previousStageId ? `${formatNumber(rate, '%')} conversion` : `${stage.metricIds.length} metric source${stage.metricIds.length === 1 ? '' : 's'}`}</em>
                      <StatusBadge tone={badgeTone(status)}>{status}</StatusBadge>
                    </button>
                  )
                })}
              </div>
              <div className="business-diagnosis-grid">
                <Card className="business-diagnosis-card" tone={activeBottleneck ? 'warning' : 'success'}>
                  <span className="eyebrow">Bottleneck diagnosis</span>
                  <h3>{activeBottleneck ? activeBottleneck.title : 'No active bottleneck detected'}</h3>
                  <p>{activeBottleneck ? stageDiagnosis(activeBottleneck) : 'All configured stages are in KPI for this date window. Raise standards or increase volume.'}</p>
                  {activeBottleneck && <Button variant="secondary" onClick={() => void addLeverTest(activeBottleneck.id)}><FlaskConical size={15} /> Start lever test</Button>}
                </Card>
                <Card className="business-constants-card">
                  <span className="eyebrow">Constants while testing</span>
                  <div className="business-constant-list">
                    {constants.map((constant, index) => <input key={index} value={constant} onChange={(event) => {
                      const next = [...constants]
                      next[index] = event.target.value
                      void saveSheet({ funnelConstants: next })
                    }} />)}
                    <button onClick={() => void saveSheet({ funnelConstants: [...constants, 'New constant'] })}>+ Add constant</button>
                  </div>
                </Card>
              </div>
              <div className="business-cost-grid">
                {costs.map((cost) => {
                  const denominator = stages.find((stage) => stage.id === cost.denominatorStageId)
                  const denominatorValue = denominator ? stageValue(denominator) : null
                  const costSpend = cost.spendMetricId ? aggregateMetric(cost.spendMetricId, 'sum') : spend
                  const value = costSpend !== null && denominatorValue ? costSpend / denominatorValue : null
                  return (
                    <article key={cost.id}>
                      <input value={cost.title} onChange={(event) => void updateCost(cost.id, { title: event.target.value })} />
                      <strong>{formatNumber(value, '$')}</strong>
                      <select value={cost.spendMetricId ?? ''} onChange={(event) => void updateCost(cost.id, { spendMetricId: event.target.value })}><option value="">Default spend</option>{metrics.records.map((metric) => <option key={metric.id} value={String(metric.id)}>{metricTitle(metric)}</option>)}</select>
                      <select value={cost.denominatorStageId ?? ''} onChange={(event) => void updateCost(cost.id, { denominatorStageId: event.target.value })}><option value="">Select denominator</option>{stages.map((stage) => <option key={stage.id} value={stage.id}>{stage.title}</option>)}</select>
                    </article>
                  )
                })}
                <article className="business-add-card"><button onClick={() => void addCost()}>+ Add cost metric</button></article>
              </div>
            </Card>

            <Card className="business-lever-card">
              <div className="business-sheet-toolbar">
                <div><FlaskConical size={16} /><strong>Lever tests</strong><span>One variable changes at a time. Constants stay locked until the sample and latency gates finish.</span></div>
                <button onClick={() => void addLeverTest(activeBottleneck?.id)}>+ New test</button>
              </div>
              <div className="business-lever-grid">
                {leverTests.length ? leverTests.map((test) => {
                  const stage = stages.find((candidate) => candidate.id === test.stageId)
                  return (
                    <button key={test.id} className={`business-lever-test status-${test.status}`} onClick={() => {
                      setSelectedTestId(test.id)
                      setSelectedStageId(undefined)
                      setSelectedColumnId(undefined)
                      setSelectedSummaryId(undefined)
                    }}>
                      <StatusBadge tone={test.status === 'winner' ? 'good' : test.status === 'loser' || test.status === 'invalid' ? 'bad' : test.status === 'running' ? 'warning' : 'neutral'}>{test.status}</StatusBadge>
                      <strong>{test.title}</strong>
                      <span>{stage?.title ?? 'No stage selected'}</span>
                      <small>{test.variableChanged || 'Define the one variable changed.'}</small>
                    </button>
                  )
                }) : <Empty>No lever tests yet. Start one from the active bottleneck.</Empty>}
              </div>
            </Card>

            {showTable && <Card className="business-sheet-card">
              <div className="business-sheet-toolbar">
                <div><Table2 size={16} /><strong>Daily metric table</strong><span>{dates.length} date rows - {columns.length} columns - synced with Metrics DB</span></div>
                <div><button onClick={() => void addColumn('metric')}>+ Metric column</button><button onClick={() => void addColumn('formula')}>+ Formula</button><button onClick={() => void addColumn('manual')}>+ Manual</button></div>
              </div>
              <div className="business-sheet-grid-wrap">
                <table className="business-sheet-grid">
                  <thead><tr><th>Date</th>{columns.map((column, index) => <th key={column.id}><button className={selectedColumn?.id === column.id ? 'selected-column' : ''} onClick={() => { setSelectedColumnId(column.id); setSelectedStageId(undefined); setSelectedSummaryId(undefined); setSelectedTestId(undefined) }}><span>{columnName(index)}</span>{column.title}</button></th>)}</tr></thead>
                  <tbody>{dates.map((date) => <tr key={date}><th>{date}</th>{columns.map((column) => <td key={column.id}>{column.type === 'formula' ? <span className="business-readonly-cell">{displayValueFor(date, column)}</span> : column.type === 'metric' && metricById.get(String(column.metricId))?.valueType === 'boolean' ? <select className="business-cell-input" value={inputValueFor(date, column)} onChange={(event) => void saveMetricCell(date, column, event.target.value)}><option value="">Missing</option><option value="yes">Yes</option><option value="no">No</option></select> : <input className="business-cell-input" defaultValue={inputValueFor(date, column)} onBlur={(event) => column.type === 'metric' ? void saveMetricCell(date, column, event.target.value) : void saveManualCell(date, column.id, event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') event.currentTarget.blur() }} />}</td>)}</tr>)}</tbody>
                </table>
              </div>
              <div className="business-summary-strip">
                <div className="business-summary-header"><strong>Summary cells</strong><button onClick={() => void addSummary()}><Plus size={13} /> Add summary</button></div>
                <div className="business-summary-grid">{summaries.map((summary) => <button key={summary.id} className={`business-summary-card ${selectedSummary?.id === summary.id ? 'active' : ''}`} onClick={() => { setSelectedSummaryId(summary.id); setSelectedStageId(undefined); setSelectedColumnId(undefined); setSelectedTestId(undefined) }}><span>{summary.title}</span><strong>{formatNumber(summaryValue(summary))}</strong><small>{summary.aggregate} - {summary.range}</small></button>)}</div>
              </div>
            </Card>}
          </section>

          <Card className="business-cell-editor">
            {selectedStage ? <>
              <div className="business-cell-editor-title"><div><span>Funnel step</span><strong>{selectedStage.title}</strong></div><StatusBadge tone={badgeTone(stageStatus(selectedStage))}>{stageStatus(selectedStage)}</StatusBadge></div>
              <Field label="Stage name" value={selectedStage.title} onChange={(event) => void updateStage(selectedStage.id, { title: event.target.value })} />
              <label className="field"><span>Previous step</span><select value={selectedStage.previousStageId ?? ''} onChange={(event) => void updateStage(selectedStage.id, { previousStageId: event.target.value || undefined })}><option value="">No previous step</option>{stages.filter((stage) => stage.id !== selectedStage.id).map((stage) => <option key={stage.id} value={stage.id}>{stage.title}</option>)}</select></label>
              <label className="field"><span>Aggregation</span><select value={selectedStage.mode} onChange={(event) => void updateStage(selectedStage.id, { mode: event.target.value as StageMode })}><option value="sum">Sum in window</option><option value="average">Average in window</option><option value="last">Latest value</option></select></label>
              <Field label="Unit" value={selectedStage.unit ?? ''} onChange={(event) => void updateStage(selectedStage.id, { unit: event.target.value })} />
              <div className="business-stage-thresholds">
                <Field label="Minimum sample" type="number" value={String(selectedStage.minSample ?? '')} onChange={(event) => void updateStage(selectedStage.id, { minSample: Number(event.target.value) || undefined })} />
                <Field label="Good threshold" type="number" value={String(selectedStage.goodMin ?? '')} onChange={(event) => void updateStage(selectedStage.id, { goodMin: Number(event.target.value) || undefined })} />
                <Field label="Great threshold" type="number" value={String(selectedStage.greatMin ?? '')} onChange={(event) => void updateStage(selectedStage.id, { greatMin: Number(event.target.value) || undefined })} />
                <Field label="Latency days" type="number" value={String(selectedStage.latencyDays ?? '')} onChange={(event) => void updateStage(selectedStage.id, { latencyDays: Number(event.target.value) || undefined })} />
              </div>
              <label className="field"><span>Bottleneck fix</span><textarea value={selectedStage.fix ?? ''} onChange={(event) => void updateStage(selectedStage.id, { fix: event.target.value })} /></label>
              <div className="business-metric-picker">
                <span className="eyebrow">Metrics feeding this step</span>
                {metrics.records.filter((metric) => metric.archived !== true && metric.status !== 'Paused').map((metric) => {
                  const id = String(metric.id)
                  return <button key={id} className={selectedStage.metricIds.includes(id) ? 'active' : ''} onClick={() => void toggleStageMetric(selectedStage, id)}>{metricTitle(metric)}</button>
                })}
              </div>
              <div className="business-column-controls">
                <Button variant="secondary" onClick={() => void moveStage(selectedStage.id, -1)}><ArrowUp size={15} /> Up</Button>
                <Button variant="secondary" onClick={() => void moveStage(selectedStage.id, 1)}><ArrowDown size={15} /> Down</Button>
                <Button variant="danger" onClick={() => void deleteStage(selectedStage.id)}><Trash2 size={15} /> Delete</Button>
              </div>
            </> : selectedTest ? <>
              <div className="business-cell-editor-title"><div><span>Lever test</span><strong>{selectedTest.title}</strong></div><StatusBadge>{selectedTest.status}</StatusBadge></div>
              <Field label="Test name" value={selectedTest.title} onChange={(event) => void updateTest(selectedTest.id, { title: event.target.value })} />
              <label className="field"><span>Funnel stage</span><select value={selectedTest.stageId ?? ''} onChange={(event) => void updateTest(selectedTest.id, { stageId: event.target.value })}><option value="">Select stage</option>{stages.map((stage) => <option key={stage.id} value={stage.id}>{stage.title}</option>)}</select></label>
              <label className="field"><span>Status</span><select value={selectedTest.status} onChange={(event) => void updateTest(selectedTest.id, { status: event.target.value as LeverStatus })}>{LEVER_STATUSES.map((status) => <option key={status} value={status}>{status}</option>)}</select></label>
              <label className="field"><span>Hypothesis</span><textarea value={selectedTest.hypothesis ?? ''} onChange={(event) => void updateTest(selectedTest.id, { hypothesis: event.target.value })} /></label>
              <Field label="One variable changed" value={selectedTest.variableChanged ?? ''} onChange={(event) => void updateTest(selectedTest.id, { variableChanged: event.target.value })} />
              <label className="field"><span>Constants locked</span><textarea value={selectedTest.constants ?? ''} onChange={(event) => void updateTest(selectedTest.id, { constants: event.target.value })} /></label>
              <div className="business-stage-thresholds">
                <Field label="Sample target" type="number" value={String(selectedTest.sampleTarget ?? '')} onChange={(event) => void updateTest(selectedTest.id, { sampleTarget: Number(event.target.value) || undefined })} />
                <Field label="Latency days" type="number" value={String(selectedTest.latencyDays ?? '')} onChange={(event) => void updateTest(selectedTest.id, { latencyDays: Number(event.target.value) || undefined })} />
                <Field label="Start" type="date" value={selectedTest.startDate ?? ''} onChange={(event) => void updateTest(selectedTest.id, { startDate: event.target.value })} />
                <Field label="End" type="date" value={selectedTest.endDate ?? ''} onChange={(event) => void updateTest(selectedTest.id, { endDate: event.target.value })} />
              </div>
              <label className="field"><span>Result</span><textarea value={selectedTest.result ?? ''} onChange={(event) => void updateTest(selectedTest.id, { result: event.target.value })} /></label>
              <label className="field"><span>Winner / loser decision</span><textarea value={selectedTest.decision ?? ''} onChange={(event) => void updateTest(selectedTest.id, { decision: event.target.value })} /></label>
              <Button variant="danger" onClick={() => void saveTests(leverTests.filter((test) => test.id !== selectedTest.id))}><Trash2 size={15} /> Delete test</Button>
            </> : selectedSummary ? <>
              <div className="business-cell-editor-title"><div><span>Summary cell</span><strong>{selectedSummary.title}</strong></div><StatusBadge tone="warning">Range</StatusBadge></div>
              <div className="business-cell-preview"><Calculator size={16} /><div><span>Current value</span><strong>{formatNumber(summaryValue(selectedSummary))}</strong></div></div>
              <Field label="Name" value={selectedSummary.title} onChange={(event) => void updateSummary(selectedSummary.id, { title: event.target.value })} />
              <Field label="Range" value={selectedSummary.range} placeholder="C4:H20" onChange={(event) => void updateSummary(selectedSummary.id, { range: event.target.value.toUpperCase() })} />
              <label className="field"><span>Aggregation</span><select value={selectedSummary.aggregate} onChange={(event) => void updateSummary(selectedSummary.id, { aggregate: event.target.value as SummaryAggregate })}><option value="sum">sum</option><option value="average">average</option><option value="min">min</option><option value="max">max</option><option value="count">count</option></select></label>
              <Button variant="danger" onClick={() => void saveSummaries(summaries.filter((summary) => summary.id !== selectedSummary.id))}><Trash2 size={15} /> Delete summary</Button>
            </> : selectedColumn ? <>
              <div className="business-cell-editor-title"><div><span>Column {columnLetter(selectedColumn)}</span><strong>{selectedColumn.title}</strong></div><StatusBadge>{selectedColumn.type}</StatusBadge></div>
              <Field label="Column name" value={selectedColumn.title} onChange={(event) => void updateColumn(selectedColumn.id, { title: event.target.value })} />
              <label className="field"><span>Column type</span><select value={selectedColumn.type} onChange={(event) => void updateColumn(selectedColumn.id, { type: event.target.value as BusinessColumnType })}><option value="metric">Metric sync</option><option value="formula">Formula</option><option value="manual">Manual input</option></select></label>
              {selectedColumn.type === 'metric' && <label className="field"><span>Metric source</span><select value={selectedColumn.metricId ?? ''} onChange={(event) => void updateColumn(selectedColumn.id, { metricId: event.target.value })}><option value="">Select metric</option>{metrics.records.filter((metric) => metric.archived !== true && metric.status !== 'Paused').map((metric) => <option key={metric.id} value={String(metric.id)}>{metricTitle(metric)}</option>)}</select></label>}
              {selectedColumn.type === 'formula' && <label className="field"><span>Formula</span><input value={selectedColumn.formula ?? ''} placeholder="=A1+B1 or =A1/B1" onChange={(event) => void updateColumn(selectedColumn.id, { formula: event.target.value })} /></label>}
              <div className="business-column-controls"><Button variant="secondary" onClick={() => void moveColumn(selectedColumn.id, -1)}><ArrowLeft size={15} /> Move left</Button><Button variant="secondary" onClick={() => void moveColumn(selectedColumn.id, 1)}>Move right <ArrowRight size={15} /></Button><Button variant="danger" onClick={() => void saveColumns(columns.filter((column) => column.id !== selectedColumn.id))}><Trash2 size={15} /> Delete</Button></div>
            </> : <Empty>Select a funnel stage, lever test, table column, or summary.</Empty>}
          </Card>
        </div>
      )}
    </>
  )
}
