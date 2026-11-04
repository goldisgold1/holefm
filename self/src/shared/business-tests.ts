export type BusinessTest = {
  id: string
  handle: string
  stage: string
  evidence_domain?: string | null
  phase: string
  phase_source?: 'automatic' | 'manual' | null
  phase_workflow_status?: string | null
  phase_reason?: string | null
  gate_status?: string | null
  gate_reason?: string | null
  gate_missing?: string[] | null
  day?: number | null
  combined_reach?: number | null
  reach_target?: number | null
  usr?: number | null
  usr_target?: number | null
  pvr?: number | null
  pvr_target?: number | null
  planned_start?: string | null
  first_published_at?: string | null
  read_v1_at?: string | null
  decide_at?: string | null
  published?: number | null
  total?: number | null
  assigned?: number | null
  read72?: number | null
  next_action_label?: string | null
  validation?: { tracking_valid?: boolean | null; account_healthy?: boolean | null; fixed_conditions_valid?: boolean | null }
}

/** Marketing's Production health (core/production_health.py → business view conquer.production): one row per account ×
 * Strategy Cluster × Format of ongoing Production. Read-only; missing values stay null and unscored KPIs say so. */
export type ProductionStatus = 'within' | 'below' | 'waiting' | 'unscored' | 'not_configured'
export type ProductionGroup = {
  key: string
  handle: string
  cluster: string
  format: string
  status: ProductionStatus
  status_label: string
  why?: string | null
  next_action?: string | null
  counts: { mature: number; waiting: number; planned: number; excluded: number; awaiting_readings: number }
  queue: { scheduled: number; produced_unpublished: number }
  lift?: { baseline_avg_views: number | null; baseline_basis?: string | null; reels: number; production_avg_views: number | null; extra_views: number | null; uplift_pct: number | null } | null
  totals?: { published: number; views: number | null; views_reels: number; reach?: number | null; reach_reels?: number; profile_visits: number | null; profile_visits_reels: number } | null
  evidence_at?: string | null
  basis: string
  usr?: number | null
  usr_unscored?: boolean
  pvr?: number | null
  pvr_unscored?: boolean
  usr_target: number
  pvr_target: number
  views_ratio?: number | null
  reach_ratio?: number | null
  baseline: { configured?: boolean; version?: string | null; observation_age_hours?: number | null; problems?: string[] | null }
  review_task_id?: string | null
  production_test_ids: string[]
}
export type ConquerProduction = {
  policy?: string | null
  window_reels?: number | null
  attention_target?: number | null
  attention_kpi?: 'views' | 'reach' | 'either' | null
  policy_reason?: string | null
  evidence_at?: string | null
  summary?: Partial<Record<ProductionStatus, number>>
  groups: ProductionGroup[]
  accounts?: Array<{ profile_id: string; handle: string; groups: string[]; worst: ProductionStatus; production_clusters: number; slots_used: number; slot_limit: number }>
  error?: string
}

export const PRODUCTION_STATUS: Record<ProductionStatus, { short: string; tone: '' | 'passed' | 'invalid' | 'warn' }> = {
  below: { short: 'Below', tone: 'invalid' },
  unscored: { short: 'Unscored', tone: 'warn' },
  not_configured: { short: 'Setup', tone: '' },
  waiting: { short: 'Maturing', tone: '' },
  within: { short: 'On target', tone: 'passed' }
}
const PRODUCTION_ORDER: ProductionStatus[] = ['below', 'unscored', 'not_configured', 'waiting', 'within']

/** Worst first, the same order as the Marketing Today card. */
export function sortProduction(groups: ProductionGroup[]): ProductionGroup[] {
  return [...groups].sort((a, b) => PRODUCTION_ORDER.indexOf(a.status) - PRODUCTION_ORDER.indexOf(b.status))
}

/** Production shows on the All and Production stage tiles only; Qualifying / Stage A / Failed are about tests. */
export function showsProduction(stage: ConquerStageFilter): boolean {
  return stage === 'all' || stage === 'production'
}

/** A KPI value for display: UNSCORED stays UNSCORED, missing stays a dash, never 0. */
export function productionKpi(value: number | null | undefined, unscored?: boolean): string {
  if (unscored) return 'Unscored'
  return value == null ? '—' : `${Math.round(value * 10) / 10}%`
}

/** Attention as one number, by the policy's rule: views, reach, or the better of the two ("either"). Null without a baseline. */
export function productionAttention(group: ProductionGroup, kpi: ConquerProduction['attention_kpi']): number | null {
  if (!group.baseline.configured) return null
  const views = group.views_ratio ?? null, reach = group.reach_ratio ?? null
  if (kpi === 'views') return views
  if (kpi === 'reach') return reach
  const both = [views, reach].filter((value): value is number => value != null)
  return both.length ? Math.max(...both) : null
}

export type ProductionBar = { state: 'met' | 'miss' | 'unscored' | 'none'; fill: number; tick: number }
/** A bar against its target: fill and tick as 0–100 on a scale of 1.6 × target (so the target sits at 62.5%). */
export function productionBar(value: number | null | undefined, target: number | null | undefined, unscored = false): ProductionBar {
  if (unscored) return { state: 'unscored', fill: 0, tick: 62.5 }
  if (value == null || target == null || target <= 0) return { state: 'none', fill: 0, tick: 62.5 }
  const max = target * 1.6
  return { state: value >= target ? 'met' : 'miss', fill: Math.max(0, Math.min(100, value / max * 100)), tick: 62.5 }
}

const STATUS_WORD: Record<ProductionStatus, string> = { below: 'below', unscored: 'unscored', not_configured: 'setup', waiting: 'maturing', within: 'on target' }
/** Strip segments, worst first, only statuses that occur. */
export function productionSegments(groups: ProductionGroup[]): Array<{ status: ProductionStatus; count: number; word: string }> {
  return PRODUCTION_ORDER.map(status => ({ status, count: groups.filter(group => group.status === status).length, word: STATUS_WORD[status] })).filter(segment => segment.count > 0)
}

/** One sentence for screen readers and the legend: "1 below, 1 unscored, 1 setup, 1 maturing, 1 on target". */
export function productionSummary(groups: ProductionGroup[]): string {
  const parts = productionSegments(groups).map(segment => `${segment.count} ${segment.word}`)
  return parts.length ? parts.join(', ') : 'No eligible Production yet'
}

/** The one short action line under a pair. */
export function productionAction(group: ProductionGroup, windowReels?: number | null): string {
  const c = group.counts
  if (group.status === 'below') return group.next_action || 'Below target'
  if (group.status === 'unscored') return c.awaiting_readings ? `Enter ${c.awaiting_readings} Insights reading${c.awaiting_readings === 1 ? '' : 's'}` : 'Readings missing'
  if (group.status === 'not_configured') return group.baseline.configured ? 'Approve a monitoring policy' : 'No baseline frozen for this pair'
  if (group.status === 'waiting') return windowReels ? `${c.mature % windowReels} of ${windowReels} mature for the next window` : 'Waiting for Reels to mature'
  return 'On target'
}

const compact = (value: number) => value.toLocaleString('en-US', { notation: 'compact', maximumFractionDigits: 1 })
/** Accumulated views and profile visits to date. Only Reels with a number count; "(7 of 9 Reels)" when some are missing. */
export function productionTotals(group: ProductionGroup): string {
  const t = group.totals
  if (!t || !t.published) return 'No published Reels yet'
  const part = (count: number) => count < t.published ? ` (${count} of ${t.published} Reels)` : ''
  return [t.views == null ? 'Views not read' : `${compact(t.views)} views${part(t.views_reels)}`,
    t.profile_visits == null ? 'Profile visits not read' : `${compact(t.profile_visits)} profile visits${part(t.profile_visits_reels)}`].join(' · ')
}

/** Views per Reel: the account's frozen baseline average → Production's Reels at the same age, and the extra views gained. */
export function productionLift(group: ProductionGroup): { line: string; extra: string | null; tone: '' | 'up' | 'down' } {
  const l = group.lift
  if (!l || l.baseline_avg_views == null) return { line: 'No baseline', extra: null, tone: '' }
  const base = compact(l.baseline_avg_views)
  if (l.production_avg_views == null || l.extra_views == null) return { line: `${base} → not read at 72 h yet`, extra: null, tone: '' }
  const up = l.extra_views >= 0
  return { line: `${base} → ${compact(l.production_avg_views)} views/Reel`, tone: up ? 'up' : 'down',
    extra: `${up ? '+' : '−'}${compact(Math.abs(l.extra_views))} extra views${l.uplift_pct != null ? ` (${up ? '+' : ''}${l.uplift_pct}%)` : ''}` }
}

/** Accounts in display order (worst first), each with its clusters; falls back to one account per group for older feeds. */
export function productionAccounts(production: ConquerProduction): Array<{ handle: string; slots: string | null; groups: ProductionGroup[] }> {
  const groups = sortProduction(production.groups ?? [])
  const byKey = new Map(groups.map(group => [group.key, group]))
  if (production.accounts?.length) {
    return production.accounts.map(account => ({ handle: account.handle, slots: `${account.slots_used} of ${account.slot_limit} cluster slots`,
      groups: sortProduction(account.groups.map(key => byKey.get(key)).filter((group): group is ProductionGroup => !!group)) }))
      .sort((a, b) => groups.indexOf(a.groups[0]!) - groups.indexOf(b.groups[0]!))
  }
  return groups.map(group => ({ handle: group.handle, slots: null, groups: [group] }))
}

export function productionRatio(value: number | null | undefined): string {
  return value == null ? '—' : `×${value.toFixed(2)}`
}

export const CONQUER_TEST_FILTERS = [
  ['open', 'Open tests'], ['all', 'All tests'], ['in_progress', 'In progress'], ['planned', 'Preparing'], ['ready', 'Ready for launch'],
  ['passed', 'Passed'], ['invalid', 'Invalid'], ['failed', 'Failed']
] as const
export type ConquerTestFilter = typeof CONQUER_TEST_FILTERS[number][0]
export type ConquerStageFilter = 'all' | 'qualifying' | 'qualified' | 'stage_a' | 'production' | 'failed'

export function conquerStageStatus(stage: ConquerStageFilter): ConquerTestFilter {
  return stage === 'all' ? 'in_progress' : stage === 'qualified' ? 'passed' : stage === 'failed' ? 'failed' : stage === 'production' ? 'all' : 'open'
}

export function matchesConquerStage(test: BusinessTest, stage: ConquerStageFilter): boolean {
  if (stage === 'all') return true
  if (stage === 'failed') return test.phase === 'failed'
  if (stage === 'qualifying' || stage === 'qualified') return test.stage === 'account_qualification'
  const stageA = ['stage_a', 'usr_repair', 'pvr_repair'].includes(test.stage)
  if (stage === 'stage_a') return stageA
  return test.phase !== 'failed' && test.stage !== 'account_qualification' && (!stageA || test.gate_status?.toUpperCase() === 'PASS')
}

export function matchesConquerTestStatus(test: BusinessTest, filter: ConquerTestFilter): boolean {
  const passed = test.gate_status?.toUpperCase() === 'PASS' && test.phase_source !== 'manual'
  const failed = test.phase === 'failed'
  if (filter === 'all') return true
  if (filter === 'failed') return failed
  if (filter === 'passed') return passed && !failed
  if (failed || passed) return false
  if (filter === 'invalid') return test.gate_status?.toUpperCase() === 'INVALID'
  return filter === 'open' ? ['in_progress', 'planned', 'ready'].includes(test.phase) : test.phase === filter
}

export function businessTestPhase(test: BusinessTest): string {
  if (test.phase === 'failed') return 'Failed'
  if (test.phase === 'ready') return 'Ready for launch'
  if (test.phase_source === 'manual') return test.phase === 'planned' ? 'Preparing' : 'In progress'
  if (test.gate_status?.toUpperCase() === 'PASS') return 'Passed'
  return test.phase === 'planned' ? 'Preparing' : 'In progress'
}
