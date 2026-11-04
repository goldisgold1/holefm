import { describe, expect, it } from 'vitest'
import { conquerGroups, conquerLift, conquerSeries, funnelBarWidth, seriesLabel, type ConquerGroup, type ProductionDay } from '../src/shared/conquer.js'
import type { ConquerProduction } from '../src/shared/business-tests.js'
import { accountView, checkValueOrZero, funnelTop, funnelWidths, kpiTone, preProductionLine, stepRate, transitionCheck } from '../src/shared/conquer.js'
import type { FunnelAccount, FunnelCheck, FunnelStep } from '../src/shared/funnel.js'

const day = (date: string, extra: Partial<ProductionDay> = {}): ProductionDay =>
  ({ date, reels: 1, read: 1, waiting: 0, unread: 0, views_sum: 1200, views_avg: 1200, baseline_sum: 1000, ...extra })
const group = (key: string, profile: string, lift: ConquerGroup['lift'], daily: ProductionDay[] = []): ConquerGroup => ({
  key, profile_id: profile, handle: '@' + profile, cluster: key, format: 'TH', status: 'within', status_label: 'Within', basis: 'Window 1',
  counts: { mature: 9, waiting: 0, planned: 0, excluded: 0, awaiting_readings: 0 }, queue: { scheduled: 0, produced_unpublished: 0 },
  usr_target: 30, pvr_target: 2.5, baseline: { configured: true }, production_test_ids: [], lift, daily })

describe('Conquer bento helpers', () => {
  it('sums extra views per cluster and reel-weights the per-Reel averages', () => {
    const lift = conquerLift([
      group('a', 'p1', { baseline_avg_views: 1000, reels: 2, production_avg_views: 1200, extra_views: 400, uplift_pct: 20 }),
      group('b', 'p2', { baseline_avg_views: 3000, reels: 1, production_avg_views: 2700, extra_views: -300, uplift_pct: -10 })])!
    expect(lift.extra).toBe(100)
    expect(lift.reels).toBe(3)
    expect(lift.base).toBeCloseTo(5000 / 3)
    expect(lift.now).toBeCloseTo(5100 / 3)
  })
  it('has no lift without a baseline or a comparable reading, never a zero', () => {
    expect(conquerLift([])).toBeNull()
    expect(conquerLift([group('a', 'p1', { baseline_avg_views: null, reels: 0, production_avg_views: null, extra_views: null, uplift_pct: null })])).toBeNull()
    expect(conquerLift([group('a', 'p1', { baseline_avg_views: 1000, reels: 0, production_avg_views: null, extra_views: null, uplift_pct: null })])).toBeNull()
  })
  it('filters by account through profile_id or the account list', () => {
    const production = { groups: [group('a', 'p1', null), { ...group('b', 'p2', null), profile_id: undefined }],
      accounts: [{ profile_id: 'p2', handle: '@p2', groups: ['b'], worst: 'within', production_clusters: 1, slots_used: 1, slot_limit: 3 }] } as ConquerProduction
    expect(conquerGroups(production, 'all').map(g => g.key)).toEqual(['a', 'b'])
    expect(conquerGroups(production, 'p1').map(g => g.key)).toEqual(['a'])
    expect(conquerGroups(production, 'p2').map(g => g.key)).toEqual(['b'])
    expect(conquerGroups(undefined, 'all')).toEqual([])
  })
  it('one cluster: absolute views per Reel against its baseline, maturing days hatched, gaps empty', () => {
    const g = group('a', 'p1', { baseline_avg_views: 1000, reels: 2, production_avg_views: 1100, extra_views: 200, uplift_pct: 10 },
      [day('2026-10-10', { views_sum: 2400, read: 2, reels: 2 }), day('2026-10-12', { read: 0, waiting: 1, views_sum: null, views_avg: null, baseline_sum: null })])
    const s = conquerSeries([g], '2026-10-13')!
    expect(s.mode).toBe('views')
    expect(s.bars.map(b => [b.date, b.state, b.value])).toEqual([['2026-10-10', 'latest', 1200], ['2026-10-11', 'none', null], ['2026-10-12', 'wait', null], ['2026-10-13', 'none', null]])
    expect(s.baseline).toBe(1000)
    expect(s.average).toBe(1200)
    expect(s.max).toBeGreaterThan(1200)
  })
  it('several clusters: views ÷ their own baselines, never pooled raw views', () => {
    const a = group('a', 'p1', null, [day('2026-10-10', { views_sum: 2000, baseline_sum: 1000 })])
    const b = group('b', 'p2', null, [day('2026-10-10', { views_sum: 30000, baseline_sum: 30000 }), day('2026-10-11', { views_sum: 500, baseline_sum: null })])
    const s = conquerSeries([a, b], '2026-10-11')!
    expect(s.mode).toBe('ratio')
    expect(s.bars[0]!.value).toBeCloseTo(32000 / 31000)
    expect(s.bars[1]!.value).toBeNull()
    expect(s.bars[1]!.state).toBe('wait')
    expect(s.baseline).toBe(1)
    expect(seriesLabel(s, 1.234)).toBe('1.23×')
    expect(seriesLabel(s, null)).toBe('Not read')
  })
  it('keeps at most the last 28 days and returns nothing without published Reels', () => {
    const g = group('a', 'p1', { baseline_avg_views: 1000, reels: 1, production_avg_views: 1200, extra_views: 200, uplift_pct: 20 }, [day('2026-08-01')])
    expect(conquerSeries([g], '2026-10-16')!.bars).toHaveLength(28)
    expect(conquerSeries([group('a', 'p1', null)], '2026-10-16')).toBeNull()
  })
  it('draws no funnel bar for an unknown or zero step', () => {
    expect(funnelBarWidth(null, 100)).toBe(0)
    expect(funnelBarWidth(0, 100)).toBe(0)
    expect(funnelBarWidth(100, 100)).toBe(100)
    expect(funnelBarWidth(1, 1_000_000)).toBeGreaterThanOrEqual(3)
  })
})

const fstep = (key: string, value: number | null, extra: Partial<FunnelStep> = {}): FunnelStep =>
  ({ key, label: key, value, rate: null, rate_from: null, partial: false, applicable: true, coverage: { known: 1, eligible: 1, unit: 'accounts' }, ...extra })

describe('Funnel shapes', () => {
  it('narrows by each step on a shared log scale and never narrows on an unread step', () => {
    const w = funnelWidths([fstep('views', 100000), fstep('reach', 50000), fstep('profile_visits', null, { partial: true }), fstep('link_taps', 100)], 100000, 100)
    expect(w[0]!.size).toBeCloseTo(100)
    expect(w[1]!.size).toBeLessThan(w[0]!.size)
    expect(w[2]).toEqual({ size: w[1]!.size, unread: true })
    expect(w[3]!.size).toBeLessThan(w[1]!.size)
    expect(funnelWidths([fstep('first_buyers', 0)], 100000, 100)[0]!.size).toBe(9)
  })
  it('shows a rate only between two complete steps', () => {
    const steps = [fstep('bridge_visits', 1000), fstep('bridge_clicks', 850, { rate: 85, rate_from: 'bridge_visits' }), fstep('link_taps', 40, { rate: 4, rate_from: 'profile_visits' })]
    expect(stepRate(steps[1]!, steps)).toBe('85%')
    expect(stepRate(steps[2]!, steps)).toBeNull()
    expect(stepRate({ ...steps[1]!, partial: true }, steps)).toBeNull()
    expect(stepRate(fstep('subscribers', 9, { rate: 11.25, rate_from: 'bridge_clicks' }), steps)).toBe('11%')
  })
  it('maps saved statuses to four marks without upgrading a pending sample', () => {
    expect(['pass', 'below_target', 'invalid', 'waiting', 'directional', 'maturing', 'unscored', 'not_applicable', 'by_account'].map(kpiTone))
      .toEqual(['met', 'miss', 'miss', 'pend', 'pend', 'pend', 'none', 'none', 'none'])
  })
  it('pairs a transition with its own saved check and scales by the largest Production account', () => {
    const acc = { profile_id: 'a', handle: '@a', applicable: true, steps: [fstep('views', 5000)], gaps: [], current_step: '', checks: [{ key: 'platform_card', label: 'Bridge-card', macro: 7, value: 85, target: 90, unit: '%', status: 'below_target', reason: '', source_test_id: null }],
      stage: { key: 'production', label: 'Production', next: '', test_id: null }, production: { eligible: true, started_at: null, state: 'counting', from: null, to: '2026-10-16', activity_from: null, test_ids: [], clusters: [] } } as unknown as FunnelAccount
    expect(transitionCheck(acc, fstep('bridge_clicks', 1))?.status).toBe('below_target')
    expect(transitionCheck(acc, fstep('reach', 1))).toBeUndefined()
    const pre = { ...acc, profile_id: 'b', applicable: false, steps: [fstep('views', null, { applicable: false })] }
    expect(funnelTop({ accounts: [acc, pre] } as never)).toBe(5000)
    expect(preProductionLine({ ...pre, production: { ...pre.production, state: 'outside_period' } })).toBe('Production starts after this period')
  })
})

describe('Pre-Production preview and unscored zero (owner 2026-10-16)', () => {
  const base = { profile_id: 'p', handle: '@p', gaps: [], current_step: 'Setup', checks: [], stage: { key: 'setup', label: 'Setup', next: '', test_id: null },
    production: { eligible: false, started_at: null, state: 'not_started', from: null, to: '2026-10-16', activity_from: null, test_ids: [], clusters: [] } }
  const check: FunnelCheck = { key: 'pvr', label: 'Profile curiosity', macro: 6, value: null, target: 2.5, unit: '%', status: 'not_applicable', reason: '', source_test_id: null }
  it('draws the greyed preview for a pre-Production account and the counted block otherwise', () => {
    const pre = { ...base, applicable: false, steps: [fstep('views', null, { applicable: false })],
      preview: { applicable: false, label: 'Pre-Production activity · not counted', from: '2026-10-10', to: '2026-10-16', checks: [check], steps: [fstep('views', 30411, { applicable: false })] } } as unknown as FunnelAccount
    const v = accountView(pre)
    expect(v.isPreview).toBe(true)
    expect(v.steps[0]!.value).toBe(30411)
    expect(v.applicable).toBe(false)
    expect(accountView({ ...pre, applicable: true, preview: null }).isPreview).toBe(false)
    expect(funnelTop({ accounts: [pre] } as never)).toBe(30411)
  })
  it('shows an unread value as 0 but never changes the stored value or its status', () => {
    expect(checkValueOrZero(check)).toBe('0')
    expect(check.value).toBeNull()
    expect(checkValueOrZero({ ...check, value: 3.04 })).toBe('3%')
    const w = funnelWidths([fstep('views', 1000, { applicable: false }), fstep('reach', null, { applicable: false })], 1000, 100)
    expect(w.map(x => x.unread)).toEqual([false, true])
  })
})
