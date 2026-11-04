import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { RefreshCw, Swords, X } from 'lucide-react'
import { BusinessKpiOverview, BusinessOneThing, BusinessPanel, type Business } from './BusinessPanel'
import { useBusiness } from './use-business'
import { serverRequest } from '../platform/server-api'
import { businessTestPhase, conquerStageStatus, CONQUER_TEST_FILTERS, matchesConquerStage, matchesConquerTestStatus, showsProduction, type BusinessTest, type ConquerStageFilter, type ConquerTestFilter } from '../../../shared/business-tests'
import { ConquerBento } from './ConquerBento'
import './conquer-hud.css'

const STAGES: Record<Exclude<ConquerStageFilter, 'all'>, string> = { qualifying: 'Qualifying', qualified: 'Qualified', stage_a: 'Stage A', production: 'Production', failed: 'Failed' }
const TEST_STAGES: Record<string, string> = { account_qualification: 'Qualification', stage_a: 'Stage A', usr_repair: 'USR repair', pvr_repair: 'PVR repair', stage_b: 'Stage B', c1: 'C1', c2: 'C2', production: 'Production' }

const number = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString(undefined, { notation: 'compact', maximumFractionDigits: 1 })
const date = (value: string | null | undefined) => value ? new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : 'Not set'

function TestMetric({ label, value, target, percent = false }: { label: string; value?: number | null; target?: number | null; percent?: boolean }) {
  return <div className="hud-test-metric"><span>{label}</span><strong>{number(value)}{value != null && percent ? '%' : ''}{target != null && <small> / {number(target)}{percent ? '%' : ''}</small>}</strong>{value != null && target != null && target > 0 && <progress aria-label={`${label} progress`} value={Math.max(0, Math.min(value, target))} max={target} />}</div>
}

export function TestWidget({ test }: { test: BusinessTest }) {
  const qualification = test.stage === 'account_qualification'
  const reels = !test.evidence_domain || test.evidence_domain === 'reel'
  const phase = businessTestPhase(test)
  const stageLabel = TEST_STAGES[test.stage] ?? test.stage.replaceAll('_', ' ').replace(/^./, letter => letter.toUpperCase())
  const checks = test.validation ?? {}
  const manual = test.phase_source === 'manual'
  const tone = test.phase === 'failed' ? 'invalid' : test.phase === 'ready' || phase === 'Passed' ? 'passed' : !manual && test.gate_status === 'INVALID' ? 'invalid' : ''
  const summaryStatus = test.phase === 'failed' ? 'Failed' : phase === 'Ready for launch' ? 'Ready' : manual ? phase === 'Preparing' ? 'Prep' : 'Running' : test.gate_status === 'INVALID' ? 'Invalid' : phase === 'Preparing' ? 'Prep' : phase === 'Passed' ? 'Passed' : 'Running'
  return <article className={`hud-test-widget ${tone}`} aria-label={`${stageLabel} test ${test.id}`}>
    <div className="hud-test-title"><div><strong title={test.handle}>{test.handle || test.id}</strong><span title={stageLabel}>{stageLabel}{manual ? ' · Manual' : ''}</span></div><span className="hud-test-gate" title={`${phase} · ${manual ? 'Manual' : 'Automatic'} workflow; KPI ${test.gate_status || 'not read'}`}>{summaryStatus}</span></div>
    {reels && <div className="hud-test-metrics">
      <TestMetric label="Reach" value={test.combined_reach} target={test.reach_target} />
      {!qualification && <TestMetric label="72h read" value={test.read72} target={test.total} />}
      <TestMetric label="US" value={test.usr} target={test.usr_target} percent />
      {!qualification && <TestMetric label="PVR" value={test.pvr} target={test.pvr_target} percent />}
    </div>}
    {qualification && <div className="hud-test-clock" aria-label={test.day ? `Qualification day ${test.day} of 7` : 'Qualification has not started'}>{[1, 2, 3, 4, 5, 6, 7].map(day => <span key={day} className={`${day <= (test.day ?? 0) ? 'on' : ''}${day === 5 || day === 7 ? ' checkpoint' : ''}`} title={`Day ${day}${day === 5 ? ' · V1 read' : day === 7 ? ' · Final decision' : ''}`} />)}</div>}
    {!reels && <p className="hud-test-next">{test.next_action_label || phase}</p>}
    <details className="hud-test-details"><summary><span>{qualification && test.day ? `Day ${test.day} · ` : ''}{reels ? `${test.published ?? '—'}/${test.total ?? '—'} published` : phase}</span><b>Details</b></summary><p className="hud-test-next hud-test-workflow">{phase} · {manual ? 'Manual' : 'Automatic'}<span> · KPI: {test.gate_status || 'Not read'}</span></p><p className="hud-test-next">{test.phase === 'failed' ? test.phase_reason || 'Marked failed' : test.next_action_label}</p>{test.gate_reason && <p className="hud-test-reason">{test.gate_reason}</p>}<dl><div><dt>Test</dt><dd>{test.id}</dd></div><div><dt>First published</dt><dd>{date(test.first_published_at)}</dd></div>{qualification && <><div><dt>V1 read</dt><dd>{date(test.read_v1_at)}</dd></div><div><dt>Final decision</dt><dd>{date(test.decide_at)}</dd></div></>}<div><dt>Assigned Reels</dt><dd>{number(test.assigned)}</dd></div></dl><ul>{([['tracking_valid', 'Tracking'], ['account_healthy', 'Account health'], ['fixed_conditions_valid', 'Fixed conditions']] as const).map(([key, label]) => <li key={key}><span>{label}</span><strong>{checks[key] === true ? 'Confirmed' : checks[key] === false ? 'Not valid' : 'Not confirmed'}</strong></li>)}</ul></details>
  </article>
}

export function ConquerHudPanel({ onClose }: { onClose: () => void }) {
  const business = useBusiness()
  const queryClient = useQueryClient()
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [testFilter, setTestFilter] = useState<ConquerTestFilter>('in_progress')
  const [stageFilter, setStageFilter] = useState<ConquerStageFilter>('all')
  const chooseStage = (stage: ConquerStageFilter) => {
    const next = stageFilter === stage ? 'all' : stage
    setStageFilter(next)
    setTestFilter(conquerStageStatus(next))
  }
  const refresh = async () => {
    setRefreshing(true); setError('')
    try {
      queryClient.setQueryData(['business'], await serverRequest<Business>('GET', '/business?fresh=1'))
      await queryClient.invalidateQueries({ queryKey: ['business-funnel'] })
    }
    catch { setError('Marketing could not be refreshed. Try again.') }
    finally { setRefreshing(false) }
  }
  const view = business.data?.state === 'ok' ? business.data.view : undefined
  const accounts = view?.conquer?.accounts ?? []
  const allTests = view?.conquer?.tests ?? []
  const tests = allTests.filter((test) => matchesConquerStage(test, stageFilter) && matchesConquerTestStatus(test, testFilter))
  const production = view?.conquer?.production
  return <section className="hud-conquer-panel" aria-label="Conquer from Marketing">
    <header><div><Swords size={14} /><strong>Conquer</strong><span>Macro {view?.macro.n ?? '—'} · Marketing</span></div><button type="button" aria-label="Refresh Conquer" disabled={business.isFetching || refreshing} onClick={() => void refresh()}><RefreshCw size={14} /></button><button type="button" aria-label="Close Conquer" onClick={onClose}><X size={14} /></button></header>
    <div className="hud-conquer-body">
      {error && <p className="h-error" role="alert">{error}</p>}
      {allTests.length > 0 && <section className="hud-conquer-stages" aria-label="Accounts by stage">{Object.entries(STAGES).map(([stage, label]) => <button key={stage} type="button" aria-label={`Show ${label} tests`} aria-pressed={stageFilter === stage} onClick={() => chooseStage(stage as ConquerStageFilter)}><span>{label}</span><strong>{accounts.filter((account) => account.column === stage).length}</strong></button>)}</section>}
      {allTests.length > 0 && <section className="hud-conquer-tests" aria-label="Marketing test widgets"><div className="hud-test-filter"><h3>Tests · {stageFilter === 'all' ? 'All stages' : STAGES[stageFilter]} <small>{tests.length}/{allTests.length}</small></h3>{stageFilter !== 'all' && <button className="hud-stage-reset" type="button" onClick={() => chooseStage('all')}>All stages</button>}<label>Status <select aria-label="Conquer test status" value={testFilter} onChange={event => setTestFilter(event.target.value as ConquerTestFilter)}>{CONQUER_TEST_FILTERS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label></div><div className="hud-test-grid">{tests.length ? tests.map(test => <TestWidget key={test.id} test={test} />) : <p className="hud-conquer-empty" role="status">No tests match this status.</p>}</div></section>}
      {view?.conquer && <ConquerBento production={showsProduction(stageFilter) ? production ?? undefined : undefined} cached={view.conquer.funnel} />}
      {view?.kpis.length ? <BusinessKpiOverview kpis={view.kpis} /> : null}
      <details className="hud-conquer-extra"><summary>Business details & work</summary><BusinessOneThing compact /><BusinessPanel compact sections={['kpis', 'plan', 'tasks']} adds={['task']} title="Business KPIs & work" /></details>
      {!view && <p className="hud-conquer-empty">{business.isLoading ? 'Loading Marketing…' : business.isError ? 'Marketing could not be loaded. Use Refresh to try again.' : 'Connect your organization to Marketing in Self → Organization to see Conquer here.'}</p>}
    </div>
  </section>
}
