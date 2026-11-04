import { productionBar } from './business-tests.js'

/** Marketing is the authority: production activity and declared-cohort KPI checks. */
export type FunnelPeriodKey = '7' | '30' | 'all' | 'custom'
export type FunnelCoverage = { known: number; eligible: number; unit: 'Reels' | 'accounts' }
export type FunnelStep = { key: string; label: string; value: number | null; rate: number | null; rate_from: string | null
  partial: boolean; applicable: boolean; coverage: FunnelCoverage; source?: string }
export type FunnelCheck = { key: string; label: string; macro: number; value: number | null; target: number | null
  unit: '%' | '/1M' | '$' | '×'; status: string; reason: string; source_test_id: string | null; cohort_id?: string
  sample?: { value: number | null; required: number | null }; account_statuses?: Record<string, number>
  validation?: { status: string; method?: string | null } }
export type FunnelBlock = { applicable: boolean; steps: FunnelStep[]; checks: FunnelCheck[]
  coverage?: Record<string, FunnelCoverage>; net?: number | null; reach?: number | null; posts?: number | null
  profile_visits_coverage?: { reels_read: number; reels_published: number; value?: number | null } | null }
export type FunnelAccount = FunnelBlock & { profile_id: string; handle: string; gaps: string[]; current_step: string
  stage: { key: string; label: string; next: string; test_id: string | null }
  production: { eligible: boolean; started_at: string | null; state: string; from: string | null; to: string
    activity_from: string | null; test_ids: string[]; clusters: Array<{ cluster: string; format: string }> }
  /** Greyed pre-Production activity (owner 2026-10-16): context only, never counted; every check is not_applicable. */
  preview?: (FunnelBlock & { label: string; from: string | null; to: string }) | null }
export type FunnelData = {
  schema_version: 'funnel-period.v2'
  period: { key: FunnelPeriodKey; from: string | null; to: string; days: number | null; label: string }
  generated_at: string
  summary: { accounts: number; production: number; counting: number; pre_production: number; stages: Record<string, number> }
  total: FunnelBlock
  accounts: FunnelAccount[]
  errors?: Record<string, string>
  notes?: string[]
}
export const FUNNEL_PERIODS: Array<[FunnelPeriodKey, string]> = [['7', '7 days'], ['30', '30 days'], ['all', 'All time'], ['custom', 'Custom']]
const DATE = /^\d{4}-\d{2}-\d{2}$/
const dateValue = (s: string) => DATE.test(s) && !Number.isNaN(Date.parse(s)) && new Date(s).toISOString().slice(0, 10) === s

export function customRangeError(from: string, to: string, today: string): string | null {
  if (!dateValue(from) || !dateValue(to)) return 'Choose valid start and end dates'
  if (from > to) return 'The start is after the end'
  if (to > today) return 'The end is in the future'
  if ((Date.parse(to) - Date.parse(from)) / 86_400_000 + 1 > 400) return 'Choose 400 days or fewer'
  return null
}
export function funnelQuery(period: FunnelPeriodKey, from?: string, to?: string): string {
  return period === 'custom' ? `period=custom&from=${encodeURIComponent(from ?? '')}&to=${encodeURIComponent(to ?? '')}` : `period=${period}`
}

/** Reject older mixed-stage caches and non-funnel API responses. */
export function isFunnelData(value: unknown): value is FunnelData {
  const d = value as Partial<FunnelData> | null
  return !!d && d.schema_version === 'funnel-period.v2' && !!d.period && !!d.summary &&
    Array.isArray(d.total?.steps) && Array.isArray(d.total?.checks) && Array.isArray(d.accounts) &&
    d.accounts.every(a => !!a.stage && !!a.production && Array.isArray(a.steps) && Array.isArray(a.checks))
}
const compact = (value: number) => value.toLocaleString('en-US', { notation: 'compact', maximumFractionDigits: 1 })

export function funnelValue(step: FunnelStep): string {
  if (!step.applicable) return 'Not applicable'
  const c = step.coverage
  const coverage = c?.eligible ? `${c.known}/${c.eligible} ${c.unit}${c.unit === 'accounts' ? ' complete' : ''}` : ''
  if (step.value == null) return coverage ? `Not read · ${coverage}` : 'Not read'
  return `${compact(step.value)}${step.partial && coverage ? ` · ${coverage}` : ''}`
}
export function funnelRate(step: FunnelStep, steps: FunnelStep[]): string | null {
  if (!step.applicable || step.partial || step.rate == null || !step.rate_from) return null
  const from = steps.find(s => s.key === step.rate_from)
  if (!from || !from.applicable || from.partial || from.value == null || from.value <= 0) return null
  const pct = step.rate >= 10 ? Math.round(step.rate) : Math.round(step.rate * 10) / 10
  return `${pct}% of ${from.label.toLowerCase()}`
}
export function funnelBlock(data: FunnelData, account: string): FunnelBlock | undefined {
  return account === 'all' ? data.total : data.accounts.find(a => a.profile_id === account)
}
export function funnelStatus(status: string): string {
  return ({ not_applicable: 'Not applicable', pass: 'Within target', below_target: 'Below target',
    unscored: 'Not read', wait: 'Waiting for sample', waiting: 'Waiting for sample',
    maturing: 'Maturing', directional: 'Directional', invalid: 'Invalid tracking',
    locked: 'Waiting for earlier gate', by_account: 'Per account' } as Record<string, string>)[status] ?? 'Not read'
}
export function funnelCheckValue(check: FunnelCheck): string {
  if (check.status === 'not_applicable') return 'Not applicable'
  if (check.status === 'by_account') return Object.entries(check.account_statuses ?? {}).map(([s, n]) => `${n} ${funnelStatus(s).toLowerCase()}`).join(' · ')
  if (check.value == null) return '—'
  return check.unit === '%' ? `${check.value.toLocaleString('en-US', { maximumFractionDigits: 1 })}%` : `${check.unit === '$' ? '$' : ''}${compact(check.value)}${check.unit === '/1M' ? ' / 1M' : check.unit === '×' ? '×' : ''}`
}
export function funnelTarget(check: FunnelCheck): string {
  if (check.target == null) return check.key === 'attention' ? 'Approved policy floor' : 'Owner margin & cost limits'
  return `≥${check.target.toLocaleString('en-US')}${check.unit === '%' ? '%' : check.unit === '/1M' ? ' / 1M' : check.unit === '×' ? '× baseline' : ''}`
}
/** Match Production health's target marker without awarding a new verdict. */
export function funnelKpiBar(check: FunnelCheck): { state: 'met' | 'miss' | 'pending' | 'none'; fill: number; tick: number } {
  const known = typeof check.value === 'number' && Number.isFinite(check.value) && check.value >= 0 &&
    typeof check.target === 'number' && Number.isFinite(check.target) && check.target > 0
  if (!known || !['pass', 'below_target', 'directional', 'waiting', 'wait', 'maturing'].includes(check.status)) {
    return { ...productionBar(null, null), state: 'none' }
  }
  return { ...productionBar(check.value, check.target), state: check.status === 'pass' ? 'met' : check.status === 'below_target' ? 'miss' : 'pending' }
}
export const FUNNEL_PHASES = [[6, 'Content quality'], [7, 'Link path'], [8, 'Subscriptions'],
  [9, 'First & repeat buyers'], [10, 'Mature economics']] as const

/** Aggregate saved verdicts, never score a target using the activity date range. */
export function funnelPhaseStatus(checks: FunnelCheck[], applicable: boolean): string {
  if (!applicable) return 'not_applicable'
  if (!checks.length) return 'unscored'
  if (checks.some(c => c.status === 'by_account')) return 'by_account'
  for (const status of ['invalid', 'below_target', 'unscored', 'waiting', 'wait', 'maturing', 'locked', 'directional']) {
    if (checks.some(c => c.status === status)) return status
  }
  return checks.some(c => c.status === 'pass') && checks.every(c => ['pass', 'not_applicable'].includes(c.status)) ? 'pass' : 'unscored'
}
export function productionScope(account: FunnelAccount): string {
  const p = account.production
  if (!p.eligible) return 'Counting has not started'
  if (p.state === 'start_missing') return 'Start date needs evidence'
  if (p.state === 'outside_period') return 'Production starts after this period'
  return `Counting from ${p.from ?? '—'} · day-based activity from ${p.activity_from ?? '—'}`
}
