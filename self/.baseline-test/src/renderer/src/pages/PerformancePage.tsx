import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarRange, ChevronRight, Clock3, Crosshair, Fingerprint, Gauge, ShieldCheck, Trash2, TrendingDown, TrendingUp } from 'lucide-react'
import type { PerformanceKpiSnapshot, PerformanceWeekSnapshot } from '@shared/contracts'
import { addDateKeyDays, localDateKey } from '@shared/dates'
import { Button, Card, Empty, ErrorNotice } from '../components/ui'

type RangeMode = 'weekly' | 'monthly' | 'yearly' | 'custom'

function dateLabel(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function monthStart(date: string): string { return `${date.slice(0, 7)}-01` }

function monthEnd(date: string): string {
  const value = new Date(`${monthStart(date)}T00:00:00Z`)
  value.setUTCMonth(value.getUTCMonth() + 1)
  value.setUTCDate(0)
  return value.toISOString().slice(0, 10)
}

function yearStart(date: string): string { return `${date.slice(0, 4)}-01-01` }
function yearEnd(date: string): string { return `${date.slice(0, 4)}-12-31` }

function daysBetween(start: string, end: string): number {
  return Math.max(1, Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86_400_000) + 1)
}

function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  const hours = Math.floor(minutes / 60)
  return hours ? `${hours}h ${minutes % 60}m` : `${minutes}m`
}

function percent(value: number): string { return `${Math.round(value)}%` }

function average(values: number[]): number {
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0
}

function deltaLabel(value: number, suffix = '%'): string {
  const rounded = Math.round(value * 10) / 10
  return `${rounded > 0 ? '+' : ''}${rounded}${suffix}`
}

function weekOverlaps(week: PerformanceWeekSnapshot, start: string, end: string): boolean {
  return week.startDate <= end && week.endDate >= start
}

function aggregateKpis(weeks: PerformanceWeekSnapshot[]): PerformanceKpiSnapshot[] {
  const totals = new Map<string, PerformanceKpiSnapshot>()
  for (const week of weeks) for (const kpi of week.kpis) {
    const current = totals.get(kpi.id)
    totals.set(kpi.id, current
      ? { ...current, current: current.current + kpi.current, target: current.target + kpi.target, completion: 0 }
      : { ...kpi })
  }
  return [...totals.values()].map((kpi) => ({ ...kpi, completion: kpi.target ? Math.min(100, kpi.current / kpi.target * 100) : 0 }))
}

function ScoreDelta({ value, label }: { value: number | undefined; label: string }) {
  if (value === undefined) return <span className="performance-delta is-neutral">{label}: no data</span>
  const up = value >= 0
  return <span className={`performance-delta ${up ? 'is-up' : 'is-down'}`}>{up ? <TrendingUp size={12} /> : <TrendingDown size={12} />}{label} {deltaLabel(value)}</span>
}

function TrendChart({ weeks }: { weeks: PerformanceWeekSnapshot[] }) {
  const ordered = [...weeks].sort((left, right) => left.startDate.localeCompare(right.startDate))
  if (ordered.length < 2) return <Empty>Two completed cycles are needed for a trend.</Empty>
  const points = ordered.map((week, index) => `${index * (100 / Math.max(1, ordered.length - 1))},${100 - Math.max(0, Math.min(100, week.outputScore))}`).join(' ')
  return <div className="performance-trend-chart"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-label="Weekly output trend"><path d="M0 100H100" /><path d="M0 75H100" /><path d="M0 50H100" /><path d="M0 25H100" /><polyline points={points} /></svg><div>{ordered.map((week) => <span key={week.id}>{dateLabel(week.startDate)}</span>)}</div></div>
}

export function PerformancePage() {
  const queryClient = useQueryClient()
  const overview = useQuery({ queryKey: ['performance'], queryFn: () => window.transcendence.performance.overview() })
  const [mode, setMode] = useState<RangeMode>('weekly')
  const [customStart, setCustomStart] = useState(addDateKeyDays(localDateKey(), -27))
  const [customEnd, setCustomEnd] = useState(localDateKey())
  const [selectedWeekId, setSelectedWeekId] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()

  const data = overview.data
  const archivedCurrent = data?.weeks.find((week) => week.id === data.current.id)
  const allWeeks = data ? [archivedCurrent ?? data.current, ...data.weeks.filter((week) => week.id !== data.current.id)] : []
  const selectedWeek = allWeeks.find((week) => week.id === selectedWeekId) ?? allWeeks[0]
  const range = (() => {
    const today = localDateKey()
    if (mode === 'weekly' && selectedWeek) return { start: selectedWeek.startDate, end: selectedWeek.endDate }
    if (mode === 'monthly') return { start: monthStart(today), end: monthEnd(today) }
    if (mode === 'yearly') return { start: yearStart(today), end: yearEnd(today) }
    return { start: customStart, end: customEnd }
  })()
  const selected = allWeeks.filter((week) => weekOverlaps(week, range.start, range.end))
  const rangeDays = daysBetween(range.start, range.end)
  const previousRange = { start: addDateKeyDays(range.start, -rangeDays), end: addDateKeyDays(range.start, -1) }
  const previous = allWeeks.filter((week) => weekOverlaps(week, previousRange.start, previousRange.end))
  const lastYear = allWeeks.filter((week) => weekOverlaps(week, `${Number(range.start.slice(0, 4)) - 1}${range.start.slice(4)}`, `${Number(range.end.slice(0, 4)) - 1}${range.end.slice(4)}`))
  const workSeconds = selected.reduce((sum, week) => sum + week.workSeconds, 0)
  const focusedSeconds = selected.reduce((sum, week) => sum + week.focusedSeconds, 0)
  const outputScore = average(selected.map((week) => week.outputScore))
  const floorScore = average(selected.map((week) => week.floorScore))
  const previousOutput = previous.length ? average(previous.map((week) => week.outputScore)) : undefined
  const previousWork = previous.length ? previous.reduce((sum, week) => sum + week.workSeconds, 0) : undefined
  const lastYearOutput = lastYear.length ? average(lastYear.map((week) => week.outputScore)) : undefined
  const kpis = aggregateKpis(selected)
  const resistance = new Map<string, { label: string; logged: number; overcame: number; failed: number }>()
  const identities = new Map<string, { title: string; reps: number }>()
  for (const week of selected) {
    for (const item of week.resistance) {
      const current = resistance.get(item.type) ?? { label: item.label, logged: 0, overcame: 0, failed: 0 }
      current.logged += item.logged; current.overcame += item.overcame; current.failed += item.failed
      resistance.set(item.type, current)
    }
    for (const item of week.identities) {
      const current = identities.get(item.id) ?? { title: item.title, reps: 0 }
      current.reps += item.reps
      identities.set(item.id, current)
    }
  }
  const latest = [...selected].sort((left, right) => right.endDate.localeCompare(left.endDate))[0]
  const goalProgress = latest?.goals ?? []
  const floorReport = latest?.floors ?? []

  async function endWeek(): Promise<void> {
    if (!window.confirm('End and freeze this execution week now? The current report will be saved even below 100%.')) return
    setBusy(true); setError(undefined)
    try {
      await window.transcendence.performance.endWeek()
      await queryClient.invalidateQueries()
    } catch (reason) { setError(reason) } finally { setBusy(false) }
  }

  async function deleteWeek(id: string): Promise<void> {
    if (!window.confirm('Delete this archived performance report? Your underlying metrics and logs will remain untouched.')) return
    setBusy(true); setError(undefined)
    try {
      await window.transcendence.performance.deleteWeek(id)
      if (selectedWeekId === id) setSelectedWeekId(undefined)
      await queryClient.invalidateQueries({ queryKey: ['performance'] })
    } catch (reason) { setError(reason) } finally { setBusy(false) }
  }

  if (overview.isLoading) return <div className="loading">Building Performance report…</div>
  if (!data) return <ErrorNotice error={overview.error ?? new Error('Performance data is unavailable.')} />

  return <div className="performance-page">
    <header className="performance-hero">
      <div><h1>Performance</h1><p>Execution, measured honestly: frozen seven-day records of output, focus, floors, resistance, and identity evidence. Tasks and projects are intentionally excluded.</p></div>
      <Button variant="secondary" disabled={busy || Boolean(archivedCurrent)} onClick={() => void endWeek()}>{archivedCurrent ? 'Week archived' : 'End week'}</Button>
    </header>
    {Boolean(error) && <ErrorNotice error={error} />}

    <div className="performance-range-bar">
      <div>{(['weekly', 'monthly', 'yearly', 'custom'] as RangeMode[]).map((item) => <button key={item} className={mode === item ? 'active' : ''} onClick={() => setMode(item)}>{item}</button>)}</div>
      {mode === 'weekly' && <select aria-label="Performance week" value={selectedWeek?.id ?? ''} onChange={(event) => setSelectedWeekId(event.target.value)}>{allWeeks.map((week) => <option key={week.id} value={week.id}>{dateLabel(week.startDate)} – {dateLabel(week.endDate)}{week.status === 'active' ? ' · live' : ''}</option>)}</select>}
      {mode === 'custom' && <label><CalendarRange size={14} /><input type="date" value={customStart} onChange={(event) => setCustomStart(event.target.value)} /><ChevronRight size={12} /><input type="date" min={customStart} value={customEnd} onChange={(event) => setCustomEnd(event.target.value)} /></label>}
      <small>{dateLabel(range.start)} – {dateLabel(range.end)} · {selected.length} cycle{selected.length === 1 ? '' : 's'}</small>
    </div>

    <section className="performance-score-grid">
      <Card><span><Gauge size={13} /> Output score</span><strong>{percent(outputScore)}</strong><ScoreDelta value={previousOutput === undefined ? undefined : outputScore - previousOutput} label="vs prior" /><ScoreDelta value={lastYearOutput === undefined ? undefined : outputScore - lastYearOutput} label="vs last year" /></Card>
      <Card><span><Clock3 size={13} /> Work logged</span><strong>{duration(workSeconds)}</strong><span className="performance-delta is-neutral">{previousWork === undefined ? 'Prior: no data' : `${deltaLabel((workSeconds - previousWork) / 3600, 'h')} vs prior`}</span></Card>
      <Card><span><Crosshair size={13} /> Focused work</span><strong>{duration(focusedSeconds)}</strong><span className="performance-delta is-neutral">{workSeconds ? percent(focusedSeconds / workSeconds * 100) : '0%'} of logged work</span></Card>
      <Card><span><ShieldCheck size={13} /> Floor score</span><strong>{percent(floorScore)}</strong><span className="performance-delta is-neutral">Latest evidence-backed floor state</span></Card>
    </section>

    <section className="performance-main-grid">
      <Card className="performance-chart-card"><header><div><span>OUTPUT TREND</span><h2>Weekly execution score</h2></div><small>Frozen at close</small></header><TrendChart weeks={allWeeks.filter((week) => week.status === 'closed')} /></Card>
      <Card className="performance-kpi-card"><header><div><span>KPI DELIVERY</span><h2>Metrics moved in this period</h2></div><strong>{kpis.length}</strong></header><div>{kpis.map((kpi) => <article key={kpi.id}><div><strong>{kpi.name}</strong><span>{kpi.current.toLocaleString()} / {kpi.target.toLocaleString()} {kpi.unit}</span></div><div><i style={{ width: `${Math.min(100, kpi.completion)}%` }} /></div></article>)}{!kpis.length && <Empty>No KPI evidence in this period.</Empty>}</div></Card>
    </section>

    <section className="performance-detail-grid">
      <Card><header><div><span>GOAL STRIVING</span><h2>Input-goal movement</h2></div></header>{goalProgress.map((goal) => <article className="performance-goal-row" key={goal.id}><div><strong>{goal.title}</strong><span className={goal.progressDelta < 0 ? 'is-negative' : goal.progressDelta > 0 ? 'is-positive' : ''}>{deltaLabel(goal.progressDelta)} this cycle</span></div><small>{percent(goal.progress)} total · {goal.metrics.map((metric) => metric.name).join(' · ') || 'No metric drivers configured'}</small></article>)}{!goalProgress.length && <Empty>No active Input Goals.</Empty>}</Card>
      <Card><header><div><span>IDENTITY EVIDENCE</span><h2>Repetitions cast</h2></div><Fingerprint size={17} /></header>{[...identities.entries()].sort((a, b) => b[1].reps - a[1].reps).map(([id, item]) => <article className="performance-simple-row" key={id}><strong>{item.title}</strong><span>{item.reps} rep{item.reps === 1 ? '' : 's'}</span></article>)}{!identities.size && <Empty>No identity repetitions in this period.</Empty>}</Card>
      <Card><header><div><span>RESISTANCE</span><h2>Friction converted to work</h2></div><ShieldCheck size={17} /></header>{[...resistance.entries()].sort((a, b) => b[1].logged - a[1].logged).map(([type, item]) => <article className="performance-simple-row" key={type}><div><strong>{item.label}</strong><small>{item.logged} felt · {item.failed} failed</small></div><span>{item.overcame} overcame</span></article>)}{!resistance.size && <Empty>No resistance logged in this period.</Empty>}</Card>
      <Card><header><div><span>FLOOR REPORT</span><h2>Reliability at period close</h2></div></header>{floorReport.map((floor) => <article className="performance-simple-row" key={floor.id}><div><strong>{floor.name}</strong><small>{floor.current ?? '—'} / {floor.desired} {floor.unit}</small></div><span>{percent(floor.completion)}</span></article>)}{!floorReport.length && <Empty>No floor evidence available.</Empty>}</Card>
    </section>

    <Card className="performance-archive"><header><div><span>WEEKLY ARCHIVE</span><h2>Completed execution cycles</h2></div><small>{data.weeks.length} saved</small></header><div>{data.weeks.map((week) => <article key={week.id}><button onClick={() => { setMode('weekly'); setSelectedWeekId(week.id) }}><div><strong>{dateLabel(week.startDate)} – {dateLabel(week.endDate)}</strong><span>{week.closeReason?.replaceAll('_', ' ')} · {percent(week.outputScore)} output · {duration(week.workSeconds)} work</span></div><ChevronRight size={15} /></button><button className="danger" aria-label={`Delete week starting ${week.startDate}`} disabled={busy} onClick={() => void deleteWeek(week.id)}><Trash2 size={14} /></button></article>)}{!data.weeks.length && <Empty>Your first report will save automatically after day 7, or when you press End week.</Empty>}</div></Card>
  </div>
}
