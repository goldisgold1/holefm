import { describe, expect, it } from 'vitest'
import { customRangeError, funnelBlock, funnelQuery, funnelRate, funnelValue, funnelStatus, funnelCheckValue,
  isFunnelData, productionScope, funnelPhaseStatus, funnelTarget, funnelKpiBar, type FunnelData, type FunnelStep, type FunnelAccount, type FunnelCheck } from '../src/shared/funnel.js'

const step = (key: string, label: string, value: number | null, extra: Partial<FunnelStep> = {}): FunnelStep =>
  ({ key, label, value, rate: null, rate_from: null, partial: false, applicable: true, coverage: { known: 1, eligible: 1, unit: 'accounts' }, ...extra })
const steps = [step('views', 'Production views', 12000), step('profile_visits', 'Profile visits', null, { partial: true, coverage: { known: 0, eligible: 9, unit: 'Reels' } }),
  step('link_taps', 'Bio link taps', 40), step('bridge_visits', 'Bridge visits', 100), step('bridge_clicks', 'Bridge link clicks', 90, { rate: 90, rate_from: 'bridge_visits' })]
const account: FunnelAccount = { profile_id: 'a1', handle: '@one', gaps: [], applicable: false, current_step: 'Stage A',
  stage: { key: 'stage_a', label: 'Stage A', next: 'Finish Stage A', test_id: 'a-test' },
  production: { eligible: false, started_at: null, state: 'not_started', from: null, to: '2026-10-16', activity_from: null, test_ids: [], clusters: [] },
  steps: [], checks: [] }
const data: FunnelData = { schema_version: 'funnel-period.v2', period: { key: '7', from: '2026-10-10', to: '2026-10-16', days: 7, label: 'Last 7 days' },
  summary: { accounts: 1, production: 0, counting: 0, pre_production: 1, stages: { stage_a: 1 } }, generated_at: '', total: { steps, checks: [], applicable: false }, accounts: [account] }
const check: FunnelCheck = { key: 'bio_link', label: 'Bio-link conversion', macro: 7, value: 32, target: 30, unit: '%',
  status: 'waiting', reason: '72 hours have not passed', source_test_id: null }

describe('Production funnel contracts', () => {
  it('validates real dates and the server 400-day cap', () => {
    expect(customRangeError('2026-10-01', '2026-10-07', '2026-10-16')).toBeNull()
    expect(customRangeError('2026-10-08', '2026-10-07', '2026-10-16')).toBe('The start is after the end')
    expect(customRangeError('2026-10-01', '2026-10-20', '2026-10-16')).toBe('The end is in the future')
    for (const from of ['', '2026-02-30', '20261001']) expect(customRangeError(from, '2026-10-07', '2026-10-16')).toBe('Choose valid start and end dates')
    expect(customRangeError('2025-01-01', '2026-10-07', '2026-10-16')).toBe('Choose 400 days or fewer')
    expect(funnelQuery('custom', '2026-10-01', '2026-10-07')).toBe('period=custom&from=2026-10-01&to=2026-10-07')
    expect(funnelQuery('30')).toBe('period=30')
  })
  it('distinguishes not-applicable, unread, partial, and a measured zero', () => {
    expect(funnelValue(step('x', 'X', null, { applicable: false }))).toBe('Not applicable')
    expect(funnelValue(step('x', 'X', 0))).toBe('0')
    expect(funnelValue(steps[0]!)).toBe('12K')
    expect(funnelValue(steps[1]!)).toBe('Not read · 0/9 Reels')
    expect(funnelValue(step('profile_visits', 'Profile visits', 120, { partial: true, coverage: { known: 7, eligible: 9, unit: 'Reels' } }))).toBe('120 · 7/9 Reels')
    expect(funnelValue(step('bridge_visits', 'Bridge visits', 120, { partial: true, coverage: { known: 1, eligible: 2, unit: 'accounts' } }))).toBe('120 · 1/2 accounts complete')
  })
  it('never manufactures a rate over a missing or partial denominator', () => {
    expect(funnelRate(steps[2]!, steps)).toBeNull()
    expect(funnelRate(steps[4]!, steps)).toBe('90% of bridge visits')
    expect(funnelRate({ ...steps[2]!, rate: 10, rate_from: 'profile_visits' }, steps)).toBeNull()
    expect(funnelRate({ ...steps[4]!, partial: true }, steps)).toBeNull()
    expect(funnelRate({ ...steps[4]!, applicable: false }, steps)).toBeNull()
  })
  it('keeps all accounts selectable and never silently falls back to totals', () => {
    expect(funnelBlock(data, 'all')).toBe(data.total)
    expect(funnelBlock(data, 'a1')).toBe(account)
    expect(funnelBlock(data, 'deleted')).toBeUndefined()
    expect(productionScope(account)).toBe('Counting has not started')
    expect(productionScope({ ...account, production: { ...account.production, eligible: true, state: 'outside_period' } })).toBe('Production starts after this period')
  })
  it('rejects old mixed-stage caches and non-funnel API responses', () => {
    expect(isFunnelData(data)).toBe(true)
    for (const bad of [null, { state: 'no_org' }, { ...data, schema_version: 'funnel-period.v1' }, { ...data, summary: null }, { ...data, accounts: [{}] }]) expect(isFunnelData(bad)).toBe(false)
  })
  it('shows sample and maturity states without turning a good provisional rate into PASS', () => {
    expect(funnelStatus(check.status)).toBe('Waiting for sample')
    expect(funnelCheckValue(check)).toBe('32%')
    expect(funnelStatus('maturing')).toBe('Maturing')
    expect(funnelStatus('unscored')).toBe('Not read')
    expect(funnelCheckValue({ ...check, value: null })).toBe('—')
    expect(funnelCheckValue({ ...check, status: 'not_applicable' })).toBe('Not applicable')
  })
  it('reports account verdicts rather than pooling incompatible cohort outcomes', () => {
    expect(funnelCheckValue({ ...check, status: 'by_account', account_statuses: { pass: 1, unscored: 2 } })).toBe('1 within target · 2 not read')
  })
  it('keeps phase statuses bound to saved evidence and Production eligibility', () => {
    const pass = { ...check, status: 'pass' }
    expect(funnelPhaseStatus([pass], false)).toBe('not_applicable')
    expect(funnelPhaseStatus([pass], true)).toBe('pass')
    expect(funnelPhaseStatus([pass, check], true)).toBe('waiting')
    expect(funnelPhaseStatus([{ ...check, value: 10, status: 'directional' }], true)).toBe('directional')
    expect(funnelPhaseStatus([{ ...check, status: 'maturing' }], true)).toBe('maturing')
    expect(funnelPhaseStatus([{ ...check, status: 'below_target' }, pass], true)).toBe('below_target')
    expect(funnelPhaseStatus([], true)).toBe('unscored')
  })
  it('never turns all-account phases into a pooled pass or failure', () => {
    expect(funnelPhaseStatus([{ ...check, status: 'by_account', account_statuses: { pass: 1, below_target: 1 } }], true)).toBe('by_account')
  })
  it('labels the approved attention ratio separately from owner economics limits', () => {
    const attention: FunnelCheck = { ...check, key: 'attention', unit: '×', value: 1.3, target: 1 }
    expect(funnelCheckValue(attention)).toBe('1.3×')
    expect(funnelTarget(attention)).toBe('≥1× baseline')
    expect(funnelTarget({ ...attention, target: null })).toBe('Approved policy floor')
  })
  it('uses the same target marker as Production health while preserving the saved verdict', () => {
    const pending = funnelKpiBar(check)
    const passed = funnelKpiBar({ ...check, status: 'pass' })
    expect(pending.tick).toBe(62.5)
    expect(pending.fill).toBeGreaterThan(pending.tick)
    expect(pending.state).toBe('pending')
    expect(passed.fill).toBe(pending.fill)
    expect(passed.state).toBe('met')
    const missed = funnelKpiBar({ ...check, value: 85, target: 90, status: 'below_target' })
    expect(missed.fill).toBeLessThan(missed.tick)
    expect(missed.state).toBe('miss')
  })
  it('keeps unknown readings distinct from a measured zero on KPI bars', () => {
    expect(funnelKpiBar({ ...check, value: null }).state).toBe('none')
    expect(funnelKpiBar({ ...check, value: 0, status: 'below_target' })).toEqual({ state: 'miss', fill: 0, tick: 62.5 })
    for (const target of [null, 0, NaN]) expect(funnelKpiBar({ ...check, target }).state).toBe('none')
    expect(funnelKpiBar({ ...check, value: Infinity }).state).toBe('none')
  })
  it('never fills an inactive, pooled or invalid KPI bar even when a rate is present', () => {
    for (const status of ['not_applicable', 'by_account', 'invalid', 'locked', 'unscored']) {
      expect(funnelKpiBar({ ...check, value: 999, status })).toEqual({ state: 'none', fill: 0, tick: 62.5 })
    }
  })
  it('caps unusually high values without removing the target marker', () => {
    expect(funnelKpiBar({ ...check, value: 999, status: 'pass' })).toEqual({ state: 'met', fill: 100, tick: 62.5 })
  })
})
