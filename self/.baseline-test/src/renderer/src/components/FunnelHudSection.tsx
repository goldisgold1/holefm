import { FUNNEL_PERIODS, funnelRate, funnelValue, funnelStatus, funnelCheckValue, funnelTarget, funnelKpiBar, funnelPhaseStatus,
  FUNNEL_PHASES, productionScope, type FunnelData, type FunnelBlock } from '../../../shared/funnel'
import { day, useFunnelPeriod, type FunnelPeriodState } from './use-funnel-period'

const money = (value: number | null | undefined) => value == null ? 'Not read' : '$' + value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

function FunnelKpiPath({ block, individual }: { block: FunnelBlock; individual: boolean }) {
  const phases = FUNNEL_PHASES.map(([macro, label]) => {
    const checks = block.checks.filter(check => check.macro === macro)
    return { macro, label, checks, status: funnelPhaseStatus(checks, block.applicable) }
  })
  const current = individual && block.applicable ? phases.find(phase => phase.status !== 'pass') : undefined
  return <aside className="hud-funnel-path" aria-label="Production KPI path">
    <div className="hud-funnel-path-head"><h4>KPI path</h4><span>Macros 6–10</span></div>
    <p className="hud-funnel-note">{!block.applicable ? 'KPI verdicts start after this account enters Production.' :
      !individual ? 'Select an account to see its own first unfinished KPI step.' : 'Each result uses its declared sample and read window. Open a KPI for its sample and evidence.'}</p>
    <ol className="hud-funnel-phases">{phases.map((phase, index) =>
      <li key={phase.macro} className={'hud-funnel-phase is-' + phase.status + (phase === current ? ' is-current' : '')}>
        <header><span className="hud-funnel-phase-number" aria-hidden="true">{index + 1}</span>
          <div><h5>{phase.label}</h5><small>Macro {phase.macro}{phase === current ? ' · Current step' : ''}</small></div>
          <span className="hud-funnel-phase-status">{!block.applicable ? 'Starts in Production' : funnelStatus(phase.status)}</span>
        </header>
        <div className="hud-funnel-phase-checks">{phase.checks.map(check => {
          const bar = funnelKpiBar(check)
          return <details className={'hud-funnel-check is-' + check.status} key={check.key}>
            <summary><span>{check.label}<small>Target {funnelTarget(check)}</small></span>
              <strong>{funnelCheckValue(check)}</strong>
              <span className={'hud-funnel-kpi-bar is-' + bar.state} role="img"
                aria-label={`${check.label}: ${funnelCheckValue(check)}; target ${funnelTarget(check)}; ${funnelStatus(check.status)}`}>
                <i style={{ width: bar.fill + '%' }} /><b style={{ left: bar.tick + '%' }} />
              </span>
              <span className="hud-funnel-check-status">{funnelStatus(check.status)}</span></summary>
            <p>{check.reason}{check.validation ? ' Yield confirmation: ' + funnelStatus(check.validation.status.toLowerCase()) + '.' : ''}</p>
          </details>})}</div>
      </li>)}</ol>
    <p className="hud-funnel-note">The tick marks the target. Neutral bars still need their sample or maturity checks. Repair the earliest failed step once the earlier evidence is complete.</p>
  </aside>
}

/** Period buttons, account select and the custom range form. */
export function FunnelControls({ f, accountLabel = 'Funnel account' }: { f: FunnelPeriodState; accountLabel?: string }) {
  return <>
    <div className="hud-funnel-periods" role="group" aria-label="Funnel period">{FUNNEL_PERIODS.map(([key, label]) =>
      <button key={key} type="button" aria-pressed={f.period === key} onClick={() => f.setPeriod(key)}>{label}</button>)}</div>
    {f.data && <label className="hud-funnel-account"><select value={f.account} onChange={e => f.setAccount(e.target.value)} aria-label={accountLabel}>
      <option value="all">All accounts</option>{f.data.accounts.map(a => <option key={a.profile_id} value={a.profile_id}>{a.handle} · {a.stage.label}</option>)}</select></label>}
  </>
}

export function FunnelRange({ f }: { f: FunnelPeriodState }) {
  if (f.period !== 'custom') return null
  return <form className="hud-funnel-range" onSubmit={e => { e.preventDefault(); if (!f.rangeError) void f.loadCustom() }}>
    <label>From<input type="date" value={f.from} max={f.to} onChange={e => f.setFrom(e.target.value)} /></label>
    <label>To<input type="date" value={f.to} max={day()} onChange={e => f.setTo(e.target.value)} /></label>
    <button type="submit" disabled={f.loading || !!f.rangeError}>{f.loading ? 'Reading…' : 'Show'}</button>
    {f.rangeError && <span className="hud-funnel-error" role="alert">{f.rangeError}</span>}
  </form>
}

/** Accounts, stages, period activity and every KPI check with its evidence. */
export function FunnelEvidence({ f }: { f: FunnelPeriodState }) {
  const { data, block, focused, account, setAccount, loading, error, period } = f
  return <>
    <p className="hud-funnel-note">Each account starts counting when it has a protected Production cluster.</p>
    {error && <p className="hud-funnel-error" role="alert">{error}</p>}
    {loading && !data && <p className="hud-funnel-note" role="status">Reading Marketing…</p>}
    {!loading && !data && !error && period === 'custom' && <p className="hud-funnel-note">Choose dates and press Show.</p>}
    {data && <>
      <div className="hud-funnel-summary"><strong>{data.summary.production} of {data.summary.accounts} accounts in Production</strong>
        <span>{data.summary.pre_production} before Production · {data.summary.counting} counting in this period</span></div>
      {account === 'all' && <div className="hud-funnel-accounts" aria-label="Accounts and funnel stages">
        {data.accounts.map(a => <button key={a.profile_id} type="button" onClick={() => setAccount(a.profile_id)} aria-label={'Open funnel for ' + a.handle}>
          <strong>{a.handle}</strong><span className={'hud-funnel-stage ' + (a.production.eligible ? 'is-production' : '')}>{a.stage.label}</span>
          <span>{a.applicable ? a.current_step : a.production.state === 'start_missing' ? 'Start needs evidence' : a.production.state === 'outside_period' ? 'Before Production in this period' : 'Downstream KPIs not applicable'}</span>
        </button>)}</div>}
      {focused && <div className="hud-funnel-focus"><strong>{focused.handle} · {focused.stage.label}</strong>
        <span>{productionScope(focused)}</span><span>{focused.applicable ? 'Current check: ' + focused.current_step : focused.stage.next}</span>
        <button type="button" onClick={() => setAccount('all')}>All accounts</button></div>}
      {!block && <p className="hud-funnel-note" role="status">This account is no longer in the active account list. Select another account.</p>}
      {block && <>
        <div className="hud-funnel-layout"><div className="hud-funnel-activity">
        {!block.applicable && <p className="hud-funnel-empty" role="status">{focused ? focused.gaps[0] : 'No account has entered Production in this period. Downstream KPIs are not applicable yet.'}</p>}
        {block.applicable && <>
          <p className="hud-funnel-note">{data.period.label}{data.period.from ? ' · ' + data.period.from + ' – ' + data.period.to : ' · through ' + data.period.to}
            {block.posts != null ? ' · ' + block.posts + ' recorded Production Reels' : ''}</p>
          <h4 className="hud-funnel-subtitle">Production activity <small>Period ratios are directional</small></h4>
          <ol className="hud-funnel-steps">{block.steps.map(step => {
            const rate = funnelRate(step, block.steps)
            return <li key={step.key} className={step.value == null ? 'is-empty' : step.partial ? 'is-partial' : ''}>
              <span className="hud-funnel-label">{step.label}<small>{step.source}</small></span>
              <strong className="hud-funnel-value">{funnelValue(step)}</strong>
              <span className="hud-funnel-rate">{rate && <><i aria-hidden="true"><b style={{ width: Math.max(0, Math.min(100, step.rate ?? 0)) + '%' }} /></i>{rate}</>}</span>
            </li>
          })}</ol>
          <p className="hud-funnel-net"><span>NET activity in the period <small>Not mature cohort NET</small></span><strong>{money(block.net)}{block.coverage?.net && block.coverage.net.known < block.coverage.net.eligible ? ' · ' + block.coverage.net.known + '/' + block.coverage.net.eligible + ' accounts complete' : ''}</strong></p>
        </>}
        </div><FunnelKpiPath block={block} individual={!!focused} /></div>
        {focused && focused.gaps.length > 0 && <details className="hud-funnel-sources"><summary>Coverage & source notes</summary><ul>{focused.gaps.map(g => <li key={g}>{g}</li>)}</ul></details>}
      </>}
      {data.errors && Object.keys(data.errors).length > 0 && <p className="hud-funnel-error" role="alert">Some sources failed: {Object.values(data.errors).join(' · ')}</p>}
      <details className="hud-funnel-sources"><summary>How counting works · updated {new Date(data.generated_at).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</summary>
        <ul>{data.notes?.map(note => <li key={note}>{note}</li>)}</ul></details>
    </>}
  </>
}

/** Every account stays visible; only protected Production contributes activity. */
export function FunnelHudSection({ cached }: { cached?: Partial<Record<'7' | '30' | 'all', FunnelData>> }) {
  const f = useFunnelPeriod(cached)
  return <section className="hud-funnel" aria-label="Production funnel">
    <header className="hud-funnel-head"><h3>Production funnel</h3><FunnelControls f={f} /></header>
    <FunnelRange f={f} />
    <FunnelEvidence f={f} />
  </section>
}
