import { useState, type ReactNode } from 'react'
import { BarChart3, Filter, LayoutGrid, Target } from 'lucide-react'
import { PRODUCTION_STATUS, productionAction, productionAttention, productionKpi, productionRatio, productionSegments, productionSummary, sortProduction,
  type ConquerProduction, type ProductionGroup } from '../../../shared/business-tests'
import { funnelCheckValue, funnelKpiBar, funnelStatus, funnelTarget, funnelValue, type FunnelBlock, type FunnelCheck, type FunnelData } from '../../../shared/funnel'
import { accountView, checkValueOrZero, conquerGroups, conquerLift, conquerSeries, funnelBarWidth, PRE_PRODUCTION_NOTE, seriesLabel, UNSCORED_ZERO, type ConquerGroup, type FunnelView } from '../../../shared/conquer'
import { FunnelControls, FunnelEvidence, FunnelRange } from './FunnelHudSection'
import { useFunnelPeriod } from './use-funnel-period'
import { FunnelByAccount, FunnelOne, KpiMap } from './ConquerFunnels'

/** Conquer in the chatting dashboard's style (owner 2026-10-16): hero, stat grid, views-by-day bars, funnel bars, cluster slots,
 * KPI path. Same Marketing data and rules as before: missing stays dashed "Not read", never 0 or a pooled PASS. */
const compact = (value: number) => value.toLocaleString('en-US', { notation: 'compact', maximumFractionDigits: 1 })
const whole = (value: number) => Math.round(value).toLocaleString('en-US')
const stamp = (value: string | null | undefined) => value ? new Date(value).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '—'
const md = (date: string) => new Date(date + 'T00:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
const bangkokToday = () => new Date(Date.now() + 7 * 3_600_000).toISOString().slice(0, 10)

function Hero({ groups }: { groups: ConquerGroup[] }) {
  const lift = conquerLift(groups)
  const head = <div><h4>Extra views from Production</h4><p className="hud-cq-sub">Production Reels vs each cluster's own frozen baseline, at the same age. To date.</p></div>
  if (!groups.length || !lift) return <div className="hud-cq-card hud-cq-hero">{head}<div><strong className="hud-cq-big is-na">{groups.length ? 'Not read' : '—'}</strong>
    <p className="hud-cq-sub">{groups.length ? 'No Production Reel has a reading at the baseline\'s age yet, or the baseline is missing.' : 'No eligible Production yet. It starts with a Stage A pass.'}</p></div></div>
  const up = lift.extra >= 0, scale = Math.max(lift.base, lift.now) * 1.15
  return <div className="hud-cq-card hud-cq-hero">{head}<div>
    <strong className="hud-cq-big">{up ? '+' : '−'}{whole(Math.abs(lift.extra))}<small> views</small></strong>
    <p className="hud-cq-row">{lift.pct != null && <span className={'hud-cq-chip ' + (up ? 'is-good' : 'is-bad')}>{up ? '↑ +' : '↓ '}{Math.round(lift.pct * 10) / 10}%</span>} per Reel over baseline · {lift.reels} comparable Reel{lift.reels === 1 ? '' : 's'}</p>
    <div className="hud-cq-vs" role="img" aria-label={`Average views per Reel: baseline ${whole(lift.base)}, Production ${whole(lift.now)}`}>
      <span>Base {compact(lift.base)}</span><span className="hud-cq-track"><i style={{ width: lift.now / scale * 100 + '%' }} /><u style={{ left: lift.base / scale * 100 + '%' }} /></span><span><b>Now</b> {compact(lift.now)} / Reel</span></div>
  </div></div>
}

const STAT_STEPS: Array<[string, string]> = [['views', 'Production views'], ['reach', 'Reach'], ['profile_visits', 'Profile visits'], ['link_taps', 'Bio link taps'], ['subscribers', 'Subscribers']]
/** Owner 2026-10-16: unscored shows 0 with a tag (the data stays empty, so it never reads as a measured zero). */
const Zero = () => <>{UNSCORED_ZERO}<small className="hud-cq-unsc">Unscored</small></>
const money = (value: number) => '$' + value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
type StatCell = { label: string; value: ReactNode; sub: string; na: boolean; chip?: boolean }
function Stats({ block, loading }: { block?: FunnelView | FunnelBlock; loading: boolean }) {
  const pre = !!block && 'isPreview' in block && block.isPreview
  const cells: StatCell[] = STAT_STEPS.map(([key, label]) => {
    if (!block) return { label, value: loading ? '…' : '—', sub: '', na: !loading }
    if (!block.applicable && !pre) return { label, value: <Zero />, sub: 'Not applicable', na: true, chip: true }
    const step = block.steps.find(s => s.key === key)
    if (!step) return { label, value: <Zero />, sub: '', na: true }
    const from = block.steps.find(s => s.key === step.rate_from)
    const rated = step.rate != null && !step.partial && from && !from.partial && (from.value ?? 0) > 0
    const c = step.coverage, rate = rated ? `${Math.round(step.rate! * 10) / 10}% of ${from!.label.toLowerCase()}` : ''
    if (step.value == null || step.partial) return { label, value: step.value == null ? <Zero /> : compact(step.value), na: step.value == null, chip: true,
      sub: (c?.eligible ? `${c.known} of ${c.eligible} ${c.unit}` : 'Partial') + (pre ? ' · not counted' : '') }
    return { label, value: compact(step.value), na: false, chip: pre, sub: pre ? (rate ? rate + ' · ' : '') + 'Not counted' : rate || step.source || '' }
  })
  const net: StatCell = !block ? { label: 'NET', value: loading ? '…' : '—', na: !loading, sub: '' }
    : !block.applicable && !pre ? { label: 'NET', value: <Zero />, na: true, sub: 'Not applicable', chip: true }
    : { label: 'NET', value: block.net == null ? <Zero /> : money(block.net), na: block.net == null, sub: pre ? 'Not counted' : 'Activity, not mature NET', chip: pre }
  return <div className={'hud-cq-card hud-cq-stats' + (pre ? ' is-preview' : '')} aria-label="Period totals">
    {pre && <p className="hud-cq-disc">{PRE_PRODUCTION_NOTE}</p>}
    {[...cells, net].map(cell => <div key={cell.label} className="hud-cq-stat"><span>{cell.label}</span>
      <strong className={cell.na ? 'is-na' : ''}>{cell.value}</strong>
      <small>{cell.chip && cell.sub ? <em className="hud-cq-chip is-na">{cell.sub}</em> : cell.sub}</small></div>)}
  </div>
}

function Chart({ groups, readAge }: { groups: ConquerGroup[]; readAge: number }) {
  const series = conquerSeries(groups, bangkokToday())
  const title = groups.length === 1 ? 'Views per Reel, by publish day' : 'Views vs baseline, by publish day'
  const head = <h4><span className="hud-cq-ic" aria-hidden="true"><BarChart3 size={12} /></span>{title}<span className="hud-cq-r">read at {readAge} h</span></h4>
  if (!series) return <div className="hud-cq-card hud-cq-chart-card">{head}<p className="hud-cq-empty">{groups.length && groups.every(group => group.daily === undefined)
    ? 'The per-day series needs the current Marketing update.' : 'No published Production Reels yet.'}</p></div>
  const label = (v: number | null) => seriesLabel(series, v)
  const mid = series.bars[Math.floor(series.bars.length / 2)]!
  return <div className="hud-cq-card hud-cq-chart-card">{head}
    <div className="hud-cq-kv"><div>{series.mode === 'views' ? 'Production avg' : 'Production vs baseline'}<b className={series.average == null ? 'is-na' : ''}>{label(series.average)}</b></div>
      <div>{series.mode === 'views' ? 'Baseline avg' : 'Baseline'}<b className={series.baseline == null ? 'is-na' : 'is-warn'}>{series.baseline == null ? 'No baseline' : label(series.baseline)}</b></div>
      <div>Best day<b>{series.best == null ? '—' : label(series.best)}</b></div></div>
    <div className="hud-cq-chart"><div className="hud-cq-yax" aria-hidden="true"><span>{label(series.max)}</span><span>{label(series.max / 2)}</span><span>0</span></div>
      <div className="hud-cq-bars" role="img" aria-label={`${title}: ${series.bars.filter(b => b.value != null).length} days read${series.average == null ? '' : ', average ' + label(series.average)}${series.baseline == null ? '' : ', baseline ' + label(series.baseline)}`}>
        {series.bars.map(bar => <i key={bar.date} className={'hud-cq-b is-' + bar.state} style={bar.value != null ? { height: bar.value / series.max * 100 + '%' } : undefined}
          title={`${bar.date}: ${bar.reels ? `${bar.reels} Reel${bar.reels === 1 ? '' : 's'}${bar.value != null ? ' · ' + label(bar.value) : ''}${bar.waiting ? ` · ${bar.waiting} maturing` : ''}${bar.unread ? ` · ${bar.unread} not read at the declared age` : ''}` : 'no Production Reel'}`} />)}
        {series.baseline != null && <div className="hud-cq-base" style={{ bottom: series.baseline / series.max * 100 + '%' }}><span>baseline {label(series.baseline)}</span></div>}
      </div>
      <div className="hud-cq-xax" aria-hidden="true"><span>{md(series.bars[0]!.date)}</span><span>{md(mid.date)}</span><span>{md(series.bars[series.bars.length - 1]!.date)}</span></div></div>
    <p className="hud-cq-legend"><span><i className="is-read" />Read</span><span><i className="is-latest" />Latest</span><span><i className="is-wait" />Maturing or not read</span>{series.baseline != null && <span><i className="is-base" />Frozen baseline</span>}</p>
    {series.mode === 'ratio' && <p className="hud-cq-sub">Several clusters: each day is its Reels' views ÷ their own clusters' baseline averages.</p>}
  </div>
}

function FunnelBars({ block, data, loading, error }: { block?: FunnelBlock; data?: FunnelData; loading: boolean; error: string }) {
  const head = <h4><span className="hud-cq-ic" aria-hidden="true"><Filter size={12} /></span>Funnel<span className="hud-cq-r">{data?.period.label ?? ''}</span></h4>
  if (!data) return <div className="hud-cq-card hud-cq-funnel">{head}<p className="hud-cq-empty" role="status">{error || (loading ? 'Reading Marketing…' : 'Choose a period.')}</p></div>
  if (!block || !block.applicable) return <div className="hud-cq-card hud-cq-funnel">{head}<p className="hud-cq-empty">No account has entered Production in this period. Downstream steps are not applicable yet.</p></div>
  const top = Math.max(1, ...block.steps.map(step => step.value ?? 0))
  return <div className="hud-cq-card hud-cq-funnel">{head}{block.steps.map(step => {
    const from = block.steps.find(s => s.key === step.rate_from)
    const rated = step.rate != null && !step.partial && from && !from.partial && (from.value ?? 0) > 0
    return <div key={step.key} className="hud-cq-frow" title={`${step.label} · ${funnelValue(step)} · source: ${step.source ?? '—'}`}><span>{step.label}</span>
      <span className={'hud-cq-t' + (step.value == null ? ' is-na' : '')}><i style={{ width: funnelBarWidth(step.value, top) + '%' }} /></span>
      <b className={step.value == null ? 'is-na' : ''}>{step.value == null ? 'Not read' : compact(step.value)}</b><em>{rated ? `${Math.round(step.rate! * 10) / 10}%` : '—'}</em></div>
  })}<p className="hud-cq-sub">Bars are log-scaled. A rate shows only between two complete steps.</p></div>
}

function ClusterDetail({ group, production }: { group: ProductionGroup; production: ConquerProduction }) {
  const base = group.baseline
  return <dl className="hud-prod-detail hud-cq-detail">
    <div className="is-wide"><dt>{group.handle} · {group.cluster} × {group.format}</dt><dd>{group.status_label}{group.why ? ' — ' + group.why : ''}</dd></div>
    <div><dt>Attention</dt><dd>{base.configured ? productionRatio(productionAttention(group, production.attention_kpi)) : 'No baseline'}</dd></div>
    <div><dt>USR · PVR</dt><dd>{productionKpi(group.usr, group.usr_unscored)} · {productionKpi(group.pvr, group.pvr_unscored)}</dd></div>
    <div><dt>Mature Reels</dt><dd>{group.counts.mature}{production.window_reels ? ` · window of ${production.window_reels}` : ''}</dd></div>
    <div><dt>To read · maturing</dt><dd>{group.counts.awaiting_readings} · {group.counts.waiting}</dd></div>
    <div><dt>Queue</dt><dd>{group.queue.scheduled} scheduled · {group.queue.produced_unpublished} produced</dd></div>
    <div><dt>Evidence</dt><dd>{stamp(group.evidence_at)}</dd></div>
    <div className="is-wide"><dt>Baseline</dt><dd>{base.configured ? `${base.version ?? '—'} · at ${base.observation_age_hours ?? '—'} h` : (base.problems ?? [])[0] ?? 'Not configured'}</dd></div>
    <div className="is-wide"><dt>Next</dt><dd>{productionAction(group, production.window_reels)}{group.review_task_id ? ' · review task waiting in Business work' : ''}</dd></div>
  </dl>
}

function Clusters({ production, groups }: { production: ConquerProduction; groups: ConquerGroup[] }) {
  const [open, setOpen] = useState<string | null>(null)
  const head = <h4><span className="hud-cq-ic" aria-hidden="true"><LayoutGrid size={12} /></span>Production clusters<span className="hud-cq-r">up to 3 per account</span></h4>
  const keys = new Set(groups.map(group => group.key))
  const accounts = (production.accounts ?? []).filter(account => account.groups.some(key => keys.has(key)))
  if (!groups.length) return <div className="hud-cq-card hud-cq-clusters">{head}<p className="hud-cq-empty">No Production cluster yet.</p></div>
  const byKey = new Map(groups.map(group => [group.key, group]))
  const segments = productionSegments(groups)
  const chosen = open ? byKey.get(open) : undefined
  const rows = accounts.length ? accounts : sortProduction(groups).map(group => ({ profile_id: group.key, handle: group.handle, groups: [group.key], slots_used: 1, slot_limit: 3 }))
  return <div className="hud-cq-card hud-cq-clusters">{head}
    <div className="hud-cq-strip" role="img" aria-label={'Production: ' + productionSummary(groups)}>{segments.map(s => <i key={s.status} className={'is-' + s.status} style={{ flexGrow: s.count }} />)}</div>
    <p className="hud-cq-legend">{segments.map(s => <span key={s.status}><i className={'is-' + s.status} />{s.count} {s.word}</span>)}</p>
    {rows.map(account => {
      const own = account.groups.map(key => byKey.get(key)).filter((group): group is ConquerGroup => !!group)
      const empty = Math.max(0, (account.slot_limit || 3) - Math.max(own.length, account.slots_used || 0))
      return <div key={account.profile_id} className="hud-cq-acct"><p className="hud-cq-acct-top"><strong>{account.handle}</strong><span>{account.slots_used} of {account.slot_limit} slots</span></p>
        <div className="hud-cq-slots">{own.map(group => {
          const attention = productionAttention(group, production.attention_kpi)
          return <button key={group.key} type="button" className={'hud-cq-slot is-' + group.status} aria-expanded={open === group.key} onClick={() => setOpen(open === group.key ? null : group.key)}
            aria-label={`${group.cluster} × ${group.format}: ${group.status_label}. Show details`}>
            <b>{group.cluster}</b><span>{group.format}</span><span>{PRODUCTION_STATUS[group.status]?.short ?? group.status_label}</span>
            <span>{group.baseline.configured ? productionRatio(attention) : '× —'} · USR {productionKpi(group.usr, group.usr_unscored)} · PVR {productionKpi(group.pvr, group.pvr_unscored)}</span></button>
        })}{Array.from({ length: empty }, (_, i) => <span key={'empty' + i} className="hud-cq-slot is-empty">Open slot</span>)}</div></div>
    })}
    {chosen && <ClusterDetail group={chosen} production={production} />}
  </div>
}

function KpiPath({ block, loading }: { block?: FunnelView | FunnelBlock; loading: boolean }) {
  const head = <h4><span className="hud-cq-ic" aria-hidden="true"><Target size={12} /></span>KPI path<span className="hud-cq-r">Macros 6–10</span></h4>
  const pre = !!block && 'isPreview' in block && block.isPreview
  if (!block?.checks.length) return <div className="hud-cq-card hud-cq-wide">{head}<p className="hud-cq-empty">{loading ? 'Reading…' : 'KPI verdicts start after an account enters Production.'}</p></div>
  return <div className={'hud-cq-card hud-cq-wide' + (pre ? ' is-preview' : '')}>{head}
    {pre ? <p className="hud-cq-disc">Not applicable: this account is not in Production. Values are its activity for context only; nothing here is counted or scored.</p>
      : !block.applicable && <p className="hud-cq-sub">Not applicable until an account enters Production.</p>}
    <div className="hud-cq-kpis">{block.checks.map(check => {
      const bar = pre ? greyBar(check) : funnelKpiBar(check), status = pre ? 'Not applicable' : funnelStatus(check.status)
      const shown = check.status === 'by_account' ? funnelCheckValue(check) : checkValueOrZero(check)
      return <div key={check.key} className={'hud-cq-kpi is-' + check.status}><span className="hud-cq-av" aria-hidden="true">{check.macro}</span>
        <span className="hud-cq-n">{check.label}<small>{funnelTarget(check)} · {status}</small></span>
        <span className={'hud-funnel-kpi-bar is-' + bar.state} role="img" aria-label={`${check.label}: ${check.value == null ? '0, unscored' : shown}; target ${funnelTarget(check)}; ${status}`}><i style={{ width: bar.fill + '%' }} /><b style={{ left: bar.tick + '%' }} /></span>
        <b>{shown}{check.value == null && check.status !== 'by_account' && <small className="hud-cq-unsc">Unscored</small>}</b></div>
    })}</div>
    <p className="hud-cq-sub">The tick marks the target. Teal = within, coral = below, blue = sample pending, dashed = not read (0) or not applicable, grey = pre-Production context.</p></div>
}
/** Pre-Production bars: the value against its target tick, in grey, never a verdict colour. */
function greyBar(check: FunnelCheck): { state: string; fill: number; tick: number } {
  const ok = check.value != null && Number.isFinite(check.value) && check.target != null && check.target > 0
  return { state: 'preview', fill: ok ? Math.max(0, Math.min(100, check.value! / (check.target! * 1.6) * 100)) : 0, tick: 62.5 }
}

export function ConquerBento({ production, cached }: { production?: ConquerProduction; cached?: Partial<Record<'7' | '30' | 'all', FunnelData>> }) {
  const f = useFunnelPeriod(cached)
  const groups = conquerGroups(production, f.account)
  const chosen = f.account === 'all' ? undefined : f.data?.accounts.find(a => a.profile_id === f.account)
  const view: FunnelView | FunnelBlock | undefined = chosen ? accountView(chosen) : f.block
  const summary = production?.summary ?? {}
  const accounts = new Set(groups.map(group => group.profile_id ?? group.handle)).size
  return <section className="hud-cq" aria-label="Production and funnel">
    <header className="hud-cq-hd">
      <div><h3>Production <small>{f.data ? f.data.period.label + (f.data.period.from ? ` · ${f.data.period.from} – ${f.data.period.to}` : ` · through ${f.data.period.to}`) : ''}</small></h3>
        <p className="hud-cq-meta"><span className={'hud-cq-dot' + (groups.length ? '' : ' is-off')} aria-hidden="true" />{accounts} account{accounts === 1 ? '' : 's'} · {groups.length} cluster{groups.length === 1 ? '' : 's'}
          {!!summary.below && <span className="hud-cq-chip is-bad">{summary.below} below</span>}
          {!!summary.unscored && <span className="hud-cq-chip is-na">{summary.unscored} not read</span>}
          {!!summary.waiting && <span className="hud-cq-chip is-wait">{summary.waiting} maturing</span>}
          <span>· {production?.policy ? `policy ${production.policy}` : 'policy not configured'} · evidence {stamp(production?.evidence_at)}</span></p></div>
      <div className="hud-cq-ctrls"><FunnelControls f={f} accountLabel="Conquer account" /></div>
    </header>
    <FunnelRange f={f} />
    {production?.error && <p className="h-error" role="alert">Production health is unavailable in Marketing.</p>}
    <div className="hud-cq-grid">
      <Hero groups={groups} />
      <Stats block={view} loading={f.loading} />
      <Chart groups={groups} readAge={72} />
      {f.account === 'all'
        ? f.data ? <><FunnelByAccount data={f.data} onOpen={f.setAccount} /><KpiMap data={f.data} onOpen={f.setAccount} /></> : <FunnelBars block={f.block} data={f.data} loading={f.loading} error={f.error} />
        : <FunnelOne data={f.data} account={f.account} loading={f.loading} error={f.error} />}
      {production && <Clusters production={production} groups={groups} />}
      {f.account !== 'all' && <KpiPath block={view} loading={f.loading} />}
    </div>
    <details className="hud-cq-more"><summary>Full evidence · accounts, stages and every KPI check</summary><div className="hud-funnel"><FunnelEvidence f={f} /></div></details>
  </section>
}
