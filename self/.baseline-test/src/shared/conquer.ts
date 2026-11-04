import type { ConquerProduction, ProductionGroup } from './business-tests.js'
import { funnelCheckValue, type FunnelAccount, type FunnelBlock, type FunnelCheck, type FunnelData, type FunnelStep } from './funnel.js'

/** Conquer bento (owner 2026-10-16: "make it look like the chatting dashboard"). Pure helpers shared by the HUD and its
 * tests; the Marketing Today card (hf-views.js cq*) follows the same rules. Missing readings never become 0. */

export type ProductionDay = { date: string; reels: number; read: number; waiting: number; unread: number;
  views_sum: number | null; views_avg: number | null; baseline_sum: number | null }
export type ConquerGroup = ProductionGroup & { profile_id?: string; daily?: ProductionDay[] }

/** Groups for one account ('all' = every Production cluster). Uses the account list when a group has no profile_id. */
export function conquerGroups(production: ConquerProduction | undefined, account: string): ConquerGroup[] {
  const groups = (production?.groups ?? []) as ConquerGroup[]
  if (account === 'all') return groups
  const keys = new Set(production?.accounts?.find(a => a.profile_id === account)?.groups ?? [])
  return groups.filter(group => group.profile_id ? group.profile_id === account : keys.has(group.key))
}

export type ConquerLift = { extra: number; reels: number; base: number; now: number; pct: number | null }
/** Extra views over each cluster's own frozen baseline, summed (never pooled raw views); per-Reel averages are reel-weighted. */
export function conquerLift(groups: ConquerGroup[]): ConquerLift | null {
  const lifts = groups.map(group => group.lift).filter((l): l is NonNullable<ProductionGroup['lift']> =>
    !!l && l.extra_views != null && l.reels > 0 && l.baseline_avg_views != null && l.production_avg_views != null)
  if (!lifts.length) return null
  const reels = lifts.reduce((sum, l) => sum + l.reels, 0)
  const base = lifts.reduce((sum, l) => sum + l.baseline_avg_views! * l.reels, 0)
  const now = lifts.reduce((sum, l) => sum + l.production_avg_views! * l.reels, 0)
  return { extra: lifts.reduce((sum, l) => sum + l.extra_views!, 0), reels, base: base / reels, now: now / reels, pct: base ? (now / base - 1) * 100 : null }
}

export type ConquerBar = { date: string; value: number | null; state: 'read' | 'latest' | 'wait' | 'none'; reels: number; waiting: number; unread: number }
export type ConquerSeries = { mode: 'views' | 'ratio'; bars: ConquerBar[]; baseline: number | null; average: number | null; best: number | null; max: number }

const nextDay = (date: string) => new Date(Date.parse(date + 'T00:00:00Z') + 86_400_000).toISOString().slice(0, 10)

/** Views per Reel by publish day. One cluster: absolute views against its baseline average. Several: each day's views ÷ the
 * same Reels' own baseline averages (×), so accounts with different baselines are never averaged together. */
export function conquerSeries(groups: ConquerGroup[], today: string, days = 28): ConquerSeries | null {
  const single = groups.length === 1
  const byDay = new Map<string, { reels: number; read: number; waiting: number; unread: number; vs: number; vb: number; bs: number }>()
  for (const group of groups) for (const d of group.daily ?? []) {
    const row = byDay.get(d.date) ?? { reels: 0, read: 0, waiting: 0, unread: 0, vs: 0, vb: 0, bs: 0 }
    row.reels += d.reels; row.read += d.read; row.waiting += d.waiting; row.unread += d.unread
    if (d.views_sum != null) { row.vs += d.views_sum; if (d.baseline_sum != null) { row.vb += d.views_sum; row.bs += d.baseline_sum } }
    byDay.set(d.date, row)
  }
  const keys = [...byDay.keys()].sort()
  if (!keys.length) return null
  const all: string[] = []
  for (let d = keys[0]!; d <= today && all.length < 4000; d = nextDay(d)) all.push(d)
  const shown = all.slice(-days)
  const value = (date: string) => {
    const d = byDay.get(date)
    if (!d || !d.read) return null
    return single ? d.vs / d.read : d.bs ? d.vb / d.bs : null
  }
  const values = shown.map(value)
  const known = values.filter((v): v is number => v != null)
  const baseline = single ? groups[0]!.lift?.baseline_avg_views ?? null : 1
  const latest = [...shown].reverse().find(date => value(date) != null)
  const bars: ConquerBar[] = shown.map((date, i) => {
    const d = byDay.get(date), v = values[i] ?? null
    return { date, value: v, reels: d?.reels ?? 0, waiting: d?.waiting ?? 0, unread: d?.unread ?? 0,
      state: v != null ? (date === latest ? 'latest' : 'read') : d ? 'wait' : 'none' }
  })
  return { mode: single ? 'views' : 'ratio', bars, baseline, average: known.length ? known.reduce((a, b) => a + b, 0) / known.length : null,
    best: known.length ? Math.max(...known) : null, max: Math.max(...known, baseline ?? 0, single ? 1 : 1.2) * 1.15 }
}

export function seriesLabel(series: ConquerSeries, value: number | null): string {
  if (value == null) return 'Not read'
  return series.mode === 'ratio' ? `${Math.round(value * 100) / 100}×` : value.toLocaleString('en-US', { notation: 'compact', maximumFractionDigits: 1 })
}

/** Log-scaled funnel bar width (0–100) relative to the largest step; unknown or zero draws nothing. */
export function funnelBarWidth(value: number | null | undefined, top: number): number {
  if (value == null || value <= 0) return 0
  return Math.max(3, Math.log10(value + 1) / Math.log10(Math.max(1, top) + 1) * 100)
}

// ── Funnel shapes (owner 2026-10-16: every account's funnel path in the All accounts view, narrowing step by step) ──
export type KpiTone = 'met' | 'miss' | 'pend' | 'none'
/** A saved check or phase status as one of four marks. Pending samples never read as met. */
export function kpiTone(status: string): KpiTone {
  if (status === 'pass') return 'met'
  if (status === 'below_target' || status === 'invalid') return 'miss'
  if (['waiting', 'wait', 'maturing', 'directional'].includes(status)) return 'pend'
  return 'none'
}
/** Which saved KPI check judges the transition into a step. */
export const FUNNEL_CHECK_OF: Record<string, string> = { profile_visits: 'pvr', link_taps: 'bio_link', bridge_clicks: 'platform_card',
  stacked_visitors: 'platform_arrival', subscribers: 'subscriber_cvr', first_buyers: 'first_buyer_cvr', repeat_buyers: 'repeat_buyer_cvr' }
export function transitionCheck(block: FunnelBlock, step: FunnelStep): FunnelCheck | undefined {
  const key = FUNNEL_CHECK_OF[step.key]
  return key ? block.checks.find(check => check.key === key) : undefined
}
/** Band sizes on a log scale shared by every account (so accounts compare). An unread step keeps the previous size and is
 * marked, so a missing reading never narrows the funnel. */
export function funnelWidths(steps: FunnelStep[], top: number, max: number, min = max * 0.09): Array<{ size: number; unread: boolean }> {
  let prev = max
  return steps.map(step => {
    const unread = step.value == null
    const size = unread ? prev : Math.max(min, Math.log10(step.value! + 1) / Math.log10(Math.max(1, top) + 1) * max)
    prev = size
    return { size, unread }
  })
}
/** The period rate into a step, only between two complete steps from the same source chain. */
export function stepRate(step: FunnelStep, steps: FunnelStep[]): string | null {
  const from = steps.find(s => s.key === step.rate_from)
  if (step.rate == null || step.partial || !from || from.partial || from.value == null || from.value <= 0) return null
  return (step.rate >= 10 ? Math.round(step.rate) : Math.round(step.rate * 10) / 10) + '%'
}
/** What an account's funnel draws: its counted block in Production, otherwise its greyed pre-Production preview. */
export type FunnelView = FunnelBlock & { handle: string; profile_id: string; isPreview: boolean; from?: string | null }
export function accountView(account: FunnelAccount): FunnelView {
  if (!account.applicable && account.preview) return { ...account.preview, handle: account.handle, profile_id: account.profile_id, applicable: false, isPreview: true }
  return { ...account, isPreview: false }
}
/** Largest views drawn by any account in the period (counted or preview): the shared scale. */
export function funnelTop(data: FunnelData): number {
  return Math.max(1, ...data.accounts.map(a => accountView(a).steps.find(s => s.key === 'views')?.value ?? 0))
}
/** Owner 2026-10-16: an unscored value displays as 0, always tagged so it never reads as a measured zero. */
export const UNSCORED_ZERO = '0'
export const PRE_PRODUCTION_NOTE = 'Pre-Production activity · not counted · KPIs not applicable'
export function preProductionLine(account: FunnelAccount): string {
  if (account.production.state === 'start_missing') return 'Production start needs evidence'
  if (account.production.state === 'outside_period') return 'Production starts after this period'
  return 'Not in Production yet · counting starts at its first protected Production cluster'
}
/** A check's value for display: unit-formatted, or 0 when nothing is read (shown with an Unscored tag). */
export function checkValueOrZero(check: FunnelCheck): string {
  return check.value == null ? UNSCORED_ZERO : funnelCheckValue({ ...check, status: 'directional' })
}
