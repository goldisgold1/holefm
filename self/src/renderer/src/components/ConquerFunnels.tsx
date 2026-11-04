import type { CSSProperties } from 'react'
import { Filter, Target } from 'lucide-react'
import { FUNNEL_PHASES, funnelPhaseStatus, funnelStatus, funnelTarget, type FunnelAccount, type FunnelData, type FunnelStep } from '../../../shared/funnel'
import { accountView, checkValueOrZero, funnelTop, funnelWidths, kpiTone, PRE_PRODUCTION_NOTE, preProductionLine, stepRate, transitionCheck, UNSCORED_ZERO, type FunnelView } from '../../../shared/conquer'

/** Funnel shapes for Conquer (owner 2026-10-16): every account's funnel in the All accounts view (aligned rows when wide, cards
 * when compact), a narrowing funnel card for one account, and the account × Macro map. Width = the step's own count on a log
 * scale shared by every account; an unread step stays dashed at the previous width and shows 0 (tagged unscored).
 * Pre-Production accounts draw their activity greyed with a "not counted" disclosure; their KPIs are never scored. */
const SHORT: Record<string, string> = { views: 'Views', reach: 'Reach', profile_visits: 'Profile visits', link_taps: 'Bio link taps', bridge_visits: 'Bridge visits',
  bridge_clicks: 'Bridge clicks', stacked_visitors: 'Platform visitors', subscribers: 'Subscribers', first_buyers: 'First buyers', repeat_buyers: 'Repeat buyers' }
const compact = (value: number) => value.toLocaleString('en-US', { notation: 'compact', maximumFractionDigits: 1 })
const label = (step: FunnelStep) => SHORT[step.key] ?? step.label
const valueText = (step: FunnelStep) => step.value == null ? UNSCORED_ZERO : compact(step.value)
const checkValue = checkValueOrZero
const describe = (view: FunnelView) => `${view.handle}${view.isPreview ? ' (pre-Production, not counted)' : ''}: ${view.steps.map(step => `${step.label} ${step.value == null ? '0, unscored' : compact(step.value)}`).join(', ')}`

function Dot({ view, step, cx, cy }: { view: FunnelView; step: FunnelStep; cx: number; cy: number }) {
  const check = transitionCheck(view, step)
  if (!check) return null
  const tone = view.isPreview ? 'none' : kpiTone(check.status)
  return <circle className={'fx-dot is-' + tone} cx={cx} cy={cy} r={4}>
    <title>{`${check.label} (${view.isPreview ? 'not applicable before Production' : 'saved KPI check'}): ${check.value == null ? '0 · unscored' : checkValue(check)} · target ${funnelTarget(check)} · ${view.isPreview ? 'Not applicable' : funnelStatus(check.status)}`}</title></circle>
}

export function FunnelShapeV({ view, top }: { view: FunnelView; top: number }) {
  const steps = view.steps, n = steps.length, W = 360, bh = 30, H = n * bh + 2, L = 104, R = 64, max = W - L - R, cx = L + max / 2
  const sizes = funnelWidths(steps, top, max)
  return <svg className={'fx' + (view.isPreview ? ' is-preview' : '')} viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={describe(view)}>
    {steps.map((step, i) => {
      const y = i * bh, wt = sizes[i]!.size, wb = i < n - 1 ? sizes[i + 1]!.size : wt * 0.82, unread = sizes[i]!.unread
      const c = step.coverage, cov = step.partial && c?.eligible ? `${c.known}/${c.eligible} ${c.unit}` : unread ? 'unscored' : ''
      const rate = i > 0 ? stepRate(step, steps) : null
      return <g key={step.key}>
        <path className={'fx-band' + (unread ? ' is-na' : '')} style={{ '--i': i } as CSSProperties} d={`M${cx - wt / 2},${y + 1} L${cx + wt / 2},${y + 1} L${cx + wb / 2},${y + bh - 1} L${cx - wb / 2},${y + bh - 1} Z`} />
        <text className={'fx-val' + (unread ? ' is-na' : '')} x={cx} y={y + bh / 2 + 4} textAnchor="middle">{valueText(step)}</text>
        <text className="fx-lbl" x={L - 8} y={y + bh / 2 + (cov ? 0 : 4)} textAnchor="end">{label(step)}</text>
        {cov && <text className="fx-sub" x={L - 8} y={y + bh / 2 + 12} textAnchor="end">{cov}</text>}
        {i > 0 && <><Dot view={view} step={step} cx={W - R + 8} cy={y + 5} /><text className={'fx-rate' + (rate ? '' : ' is-na')} x={W - R + 16} y={y + 9}>{rate ?? '—'}</text></>}
      </g>
    })}
  </svg>
}

export function FunnelShapeH({ view, top }: { view: FunnelView; top: number }) {
  const steps = view.steps, n = steps.length, W = 900, H = 56, cw = W / n, mid = H / 2
  const sizes = funnelWidths(steps, top, H, 18)
  return <svg className={'fx' + (view.isPreview ? ' is-preview' : '')} viewBox={`0 0 ${W} ${H + 20}`} width="100%" role="img" aria-label={describe(view)}>
    {steps.map((step, i) => {
      const x = i * cw, x2 = x + cw - 1, h1 = sizes[i]!.size, h2 = i < n - 1 ? sizes[i + 1]!.size : h1 * 0.82, unread = sizes[i]!.unread
      const rate = i > 0 ? stepRate(step, steps) : null
      return <g key={step.key}>
        <path className={'fx-band' + (unread ? ' is-na' : '')} style={{ '--i': i } as CSSProperties} d={`M${x},${mid - h1 / 2} L${x2},${mid - h2 / 2} L${x2},${mid + h2 / 2} L${x},${mid + h1 / 2} Z`} />
        <text className={'fx-val' + (unread ? ' is-na' : '')} x={x + cw / 2} y={mid + 4} textAnchor="middle">{valueText(step)}</text>
        {i > 0 && <><Dot view={view} step={step} cx={x - 12} cy={H + 11} /><text className={'fx-rate' + (rate ? '' : ' is-na')} x={x - 4} y={H + 15}>{rate ?? '—'}</text></>}
      </g>
    })}
  </svg>
}

function phases(account: FunnelAccount) {
  return FUNNEL_PHASES.map(([macro, name]) => ({ macro, name, status: funnelPhaseStatus(account.checks.filter(check => check.macro === macro), account.applicable) }))
}
function Macros({ account }: { account: FunnelAccount }) {
  const list = phases(account), current = account.applicable ? list.find(p => p.status !== 'pass') : undefined
  return <span className={'hud-cq-macs' + (account.applicable ? '' : ' is-preview')}>{list.map(p => <span key={p.macro} className={'hud-cq-mac is-' + kpiTone(p.status) + (p === current ? ' is-cur' : '')}
    title={`M${p.macro} ${p.name}: ${account.applicable ? funnelStatus(p.status) : 'Not applicable until Production'}`}>M{p.macro}</span>)}</span>
}
const Legend = () => <p className="hud-cq-legend"><span><i className="is-within" />KPI within target</span><span><i className="is-below" />Below target</span>
  <span><i className="is-waiting" />Sample pending</span><span><i className="is-unscored" />Not read · shown as 0</span><span><i className="is-pre" />Pre-Production · not counted</span>
  <span>% = period rate between two complete steps</span></p>

function Who({ account, onOpen, line }: { account: FunnelAccount; onOpen: (id: string) => void; line: string }) {
  return <button type="button" className="hud-cq-who" onClick={() => onOpen(account.profile_id)} aria-label={'Open the funnel for ' + account.handle}><b>{account.handle}</b><span>{line}</span></button>
}
function Shape({ account, top, kind }: { account: FunnelAccount; top: number; kind: 'h' | 'v' }) {
  const view = accountView(account)
  if (!view.steps.length) return <p className="hud-cq-preline">{preProductionLine(account)}</p>
  return <>{view.isPreview && <p className="hud-cq-disc">{PRE_PRODUCTION_NOTE}{view.from ? ` · since ${view.from}` : ''}</p>}
    {kind === 'h' ? <FunnelShapeH view={view} top={top} /> : <FunnelShapeV view={view} top={top} />}</>
}

/** All accounts: aligned rows on a wide HUD, one card per account on the compact HUD (container query). */
export function FunnelByAccount({ data, onOpen }: { data: FunnelData; onOpen: (id: string) => void }) {
  const top = funnelTop(data)
  const first = data.accounts.find(a => a.applicable) ?? data.accounts[0]
  const columns = first ? accountView(first).steps : []
  const line = (a: FunnelAccount) => {
    const v = accountView(a), get = (key: string) => { const x = v.steps.find(s => s.key === key)?.value; return x == null ? UNSCORED_ZERO : compact(x) }
    return a.applicable ? `${get('views')} views → ${get('first_buyers')} buyers` : `${a.stage.label}${v.isPreview ? ' · not counted' : ''}`
  }
  return <div className="hud-cq-card hud-cq-wide" aria-label="Funnel by account">
    <h4><span className="hud-cq-ic" aria-hidden="true"><Filter size={12} /></span>Funnel by account<span className="hud-cq-r">{data.period.label} · log scale · select an account</span></h4>
    {!data.accounts.length ? <p className="hud-cq-empty">No active account.</p> : <>
      <div className="hud-cq-rows">
        <div className="hud-cq-colhead" aria-hidden="true"><span>Account</span><span className="hud-cq-cols">{columns.map(step => <span key={step.key}>{label(step)}</span>)}</span><span>Macros 6–10</span></div>
        {data.accounts.map(a => <div key={a.profile_id} className={'hud-cq-frow2' + (a.applicable ? '' : ' is-pre')}>
          <Who account={a} onOpen={onOpen} line={line(a)} /><div className="hud-cq-shape"><Shape account={a} top={top} kind="h" /></div><Macros account={a} /></div>)}
      </div>
      <div className="hud-cq-cards">{data.accounts.map(a => <div key={a.profile_id} className={'hud-cq-fcard' + (a.applicable ? '' : ' is-pre')}>
        <Who account={a} onOpen={onOpen} line={a.stage.label + (a.applicable ? ' · ' + a.current_step : '')} /><Shape account={a} top={top} kind="v" /><Macros account={a} /></div>)}</div>
      <Legend /></>}
  </div>
}

/** One row per account, one column per Macro: each account keeps its own verdicts; the current step is outlined.
 * Pre-Production rows are greyed: N/A plus that account's activity values for context, never a verdict. */
export function KpiMap({ data, onOpen }: { data: FunnelData; onOpen: (id: string) => void }) {
  return <div className="hud-cq-card hud-cq-wide" aria-label="KPI path by account">
    <h4><span className="hud-cq-ic" aria-hidden="true"><Target size={12} /></span>KPI path by account<span className="hud-cq-r">Macros 6–10 · own verdicts</span></h4>
    <div className="hud-cq-mxwrap"><table className="hud-cq-mx"><thead><tr><th scope="col">Account</th>{FUNNEL_PHASES.map(([m, n]) => <th key={m} scope="col">M{m} {n}</th>)}<th scope="col">Current step</th></tr></thead>
      <tbody>{data.accounts.map(a => {
        const list = phases(a), current = a.applicable ? list.find(p => p.status !== 'pass') : undefined, view = accountView(a)
        return <tr key={a.profile_id} className={a.applicable ? undefined : 'is-preview'}><th scope="row"><Who account={a} onOpen={onOpen} line={a.stage.label} /></th>
          {a.applicable ? <>{list.map(p => <td key={p.macro} className={p === current ? 'is-cur' : undefined}><span className={'hud-cq-pill is-' + kpiTone(p.status)}><i />{funnelStatus(p.status)}</span></td>)}
            <td>{current ? `M${current.macro} ${current.name}` : 'All passed'}</td></>
            : <>{list.map(p => { const checks = view.checks.filter(c => c.macro === p.macro)
              return <td key={p.macro}><span className="hud-cq-pill is-none">N/A</span><small className="hud-cq-pv">{checks.length ? checks.map(checkValue).join(' · ') : '—'}</small></td> })}
              <td>Not applicable · {a.stage.label}</td></>}</tr>
      })}</tbody></table></div>
    <p className="hud-cq-sub">The outlined cell is each account's first unfinished step. Greyed rows are pre-Production: activity for context, marked N/A, never a verdict. 0 means not read.</p>
  </div>
}

/** One account: its own narrowing funnel (greyed preview before Production). */
export function FunnelOne({ data, account, loading, error }: { data?: FunnelData; account: string; loading: boolean; error: string }) {
  const head = <h4><span className="hud-cq-ic" aria-hidden="true"><Filter size={12} /></span>Funnel<span className="hud-cq-r">{data?.period.label ?? ''}</span></h4>
  const a = data?.accounts.find(x => x.profile_id === account)
  if (!data) return <div className="hud-cq-card hud-cq-funnel">{head}<p className="hud-cq-empty" role="status">{error || (loading ? 'Reading Marketing…' : 'Choose a period.')}</p></div>
  if (!a) return <div className="hud-cq-card hud-cq-funnel">{head}<p className="hud-cq-empty">This account is no longer active. Select another account.</p></div>
  return <div className="hud-cq-card hud-cq-funnel">{head}<Shape account={a} top={funnelTop(data)} kind="v" /><Macros account={a} /><Legend /></div>
}
