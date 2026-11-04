import { describe, expect, it } from 'vitest'
import { productionAction, productionAttention, productionBar, productionKpi, productionRatio, productionSegments, productionSummary, productionTotals, productionLift, productionAccounts, showsProduction, sortProduction, type ProductionGroup } from '../src/shared/business-tests.js'
import { businessTestPhase, conquerStageStatus, matchesConquerStage, matchesConquerTestStatus, type BusinessTest, type ConquerStageFilter, type ConquerTestFilter } from '../src/shared/business-tests.js'

const tests: BusinessTest[] = [
  { id: 'qualified', handle: '@one', stage: 'account_qualification', phase: 'in_progress', gate_status: 'PASS' },
  { id: 'a-pass', handle: '@two', stage: 'stage_a', phase: 'in_progress', gate_status: 'PASS' },
  { id: 'preparing', handle: '@three', stage: 'stage_a', phase: 'planned', gate_status: 'INVALID' },
  { id: 'running', handle: '@four', stage: 'account_qualification', phase: 'in_progress', gate_status: 'WAIT' },
  { id: 'failed', handle: '@five', stage: 'stage_a', phase: 'failed', gate_status: 'INVALID' }
]

describe('Conquer status selection', () => {
  it('exposes Ready for launch and keeps manual workflow separate from saved KPI PASS', () => {
    const ready: BusinessTest = {id:'ready',handle:'@ready',stage:'stage_a',phase:'ready',phase_source:'manual',gate_status:'INVALID'}
    expect(businessTestPhase(ready)).toBe('Ready for launch')
    expect(matchesConquerTestStatus(ready,'ready')).toBe(true)
    expect(matchesConquerTestStatus(ready,'open')).toBe(true)
    const manual: BusinessTest = {...ready,phase:'planned',gate_status:'PASS'}
    expect(businessTestPhase(manual)).toBe('Preparing')
    expect(matchesConquerTestStatus(manual,'planned')).toBe(true)
    expect(matchesConquerTestStatus(manual,'passed')).toBe(false)
    expect(manual.gate_status).toBe('PASS')
  })

  it('shows the automatic launch transition after a manually ready test publishes', () => {
    const launched: BusinessTest = {id:'launched',handle:'@launched',stage:'stage_a',phase:'in_progress',phase_source:'automatic',phase_workflow_status:'ready_for_launch',gate_status:'WAIT'}
    expect(businessTestPhase(launched)).toBe('In progress')
    expect(matchesConquerTestStatus(launched,'in_progress')).toBe(true)
    expect(matchesConquerTestStatus(launched,'ready')).toBe(false)
  })
  it.each<[ConquerTestFilter, string[]]>([
    ['all', ['qualified', 'a-pass', 'preparing', 'running', 'failed']],
    ['open', ['preparing', 'running']], ['passed', ['qualified', 'a-pass']],
    ['planned', ['preparing']], ['in_progress', ['running']], ['invalid', ['preparing']], ['failed', ['failed']]
  ])('%s keeps the selected history available', (filter, ids) => {
    expect(tests.filter(test => matchesConquerTestStatus(test, filter)).map(test => test.id)).toEqual(ids)
    expect(tests).toHaveLength(5)
  })

  it('separates preparation from the invalid setup flag and preserves passed results', () => {
    expect(businessTestPhase(tests[0]!)).toBe('Passed')
    expect(businessTestPhase(tests[2]!)).toBe('Preparing')
    expect(tests[2]!.gate_status).toBe('INVALID')
    expect(businessTestPhase(tests[4]!)).toBe('Failed')
  })

  it.each<[ConquerStageFilter, string[]]>([
    ['all', ['running']], ['qualifying', ['running']], ['qualified', ['qualified']],
    ['stage_a', ['preparing']], ['production', ['a-pass']], ['failed', ['failed']]
  ])('the %s tile selects its stage and matching status in one click', (stage, ids) => {
    const status = conquerStageStatus(stage)
    expect(tests.filter(test => matchesConquerStage(test, stage) && matchesConquerTestStatus(test, status)).map(test => test.id)).toEqual(ids)
  })
})

describe('Production health in Conquer', () => {
  const group = (key: string, status: ProductionGroup['status']): ProductionGroup => ({ key, handle: '@' + key, cluster: 'C2', format: 'Talking Head', status,
    status_label: status, counts: { mature: 9, waiting: 0, planned: 0, excluded: 0, awaiting_readings: 0 }, queue: { scheduled: 0, produced_unpublished: 0 },
    basis: 'Window 1', usr_target: 30, pvr_target: 2.5, baseline: { configured: true }, production_test_ids: ['camp_P'] })

  it('lists the worst first, like the Marketing card', () => {
    expect(sortProduction([group('a', 'within'), group('b', 'waiting'), group('c', 'below'), group('d', 'unscored'), group('e', 'not_configured')]).map(g => g.key))
      .toEqual(['c', 'd', 'e', 'b', 'a'])
  })

  it('never shows missing or unscored readings as zero', () => {
    expect(productionKpi(null)).toBe('—')
    expect(productionKpi(undefined)).toBe('—')
    expect(productionKpi(0, true)).toBe('Unscored')
    expect(productionKpi(27.5)).toBe('27.5%')
    expect(productionKpi(0)).toBe('0%')
    expect(productionRatio(null)).toBe('—')
    expect(productionRatio(0.876)).toBe('×0.88')
  })

  it('shows on the All and Production tiles only', () => {
    expect((['all', 'qualifying', 'qualified', 'stage_a', 'production', 'failed'] as const).filter(showsProduction)).toEqual(['all', 'production'])
  })

  it('shows accumulated views and profile visits without turning missing into zero', () => {
    expect(productionTotals({ ...group('t', 'within'), totals: { published: 9, views: 12400, views_reels: 9, profile_visits: 380, profile_visits_reels: 7 } }))
      .toBe('12.4K views · 380 profile visits (7 of 9 Reels)')
    expect(productionTotals({ ...group('n', 'waiting'), totals: { published: 2, views: null, views_reels: 0, profile_visits: null, profile_visits_reels: 0 } }))
      .toBe('Views not read · Profile visits not read')
    expect(productionTotals(group('e', 'waiting'))).toBe('No published Reels yet')
  })

  it('shows the lift: baseline views per Reel, Production views per Reel, extra views', () => {
    const lift = (extra: number, avg: number, pct: number) => ({ ...group('l', 'within'), lift: { baseline_avg_views: 1000, reels: 9, production_avg_views: avg, extra_views: extra, uplift_pct: pct } })
    expect(productionLift(lift(1800, 1200, 20))).toEqual({ line: '1K → 1.2K views/Reel', extra: '+1.8K extra views (+20%)', tone: 'up' })
    expect(productionLift(lift(-900, 900, -10))).toEqual({ line: '1K → 900 views/Reel', extra: '−900 extra views (-10%)', tone: 'down' })
    expect(productionLift({ ...group('n', 'waiting'), lift: { baseline_avg_views: null, reels: 0, production_avg_views: null, extra_views: null, uplift_pct: null } }).line).toBe('No baseline')
  })

  it('groups up to three clusters under each account, worst account first', () => {
    const a = { ...group('a1', 'within'), handle: '@a' }, b = { ...group('a2', 'below'), handle: '@a' }, c = { ...group('b1', 'waiting'), handle: '@b' }
    const accounts = productionAccounts({ groups: [a, b, c], accounts: [
      { profile_id: 'b', handle: '@b', groups: ['b1'], worst: 'waiting', production_clusters: 1, slots_used: 1, slot_limit: 3 },
      { profile_id: 'a', handle: '@a', groups: ['a1', 'a2'], worst: 'below', production_clusters: 2, slots_used: 2, slot_limit: 3 }] })
    expect(accounts.map(x => [x.handle, x.slots, x.groups.map(g => g.key)])).toEqual([['@a', '2 of 3 cluster slots', ['a2', 'a1']], ['@b', '1 of 3 cluster slots', ['b1']]])
  })

  it('draws bars against the target and never fills an unscored one', () => {
    expect(productionBar(24, 30)).toEqual({ state: 'miss', fill: 50, tick: 62.5 })
    expect(productionBar(30, 30).state).toBe('met')
    expect(productionBar(200, 30).fill).toBe(100)
    expect(productionBar(null, 30, true)).toEqual({ state: 'unscored', fill: 0, tick: 62.5 })
    expect(productionBar(null, 30).state).toBe('none')
  })

  it('reads attention by the policy rule and needs a baseline', () => {
    const g = { ...group('a', 'below'), views_ratio: 0.88, reach_ratio: 0.95 }
    expect(productionAttention(g, 'either')).toBe(0.95)
    expect(productionAttention(g, 'views')).toBe(0.88)
    expect(productionAttention({ ...g, baseline: { configured: false } }, 'either')).toBeNull()
  })

  it('summarises the strip worst first and gives one short action per pair', () => {
    const all = [group('a', 'within'), group('b', 'below'), group('c', 'waiting'), group('d', 'waiting')]
    expect(productionSegments(all).map(s => [s.status, s.count])).toEqual([['below', 1], ['waiting', 2], ['within', 1]])
    expect(productionSummary(all)).toBe('1 below, 2 maturing, 1 on target')
    expect(productionSummary([])).toBe('No eligible Production yet')
    expect(productionAction({ ...group('u', 'unscored'), counts: { mature: 9, waiting: 0, planned: 0, excluded: 0, awaiting_readings: 2 } })).toBe('Enter 2 Insights readings')
    expect(productionAction({ ...group('w', 'waiting'), counts: { mature: 4, waiting: 3, planned: 0, excluded: 0, awaiting_readings: 0 } }, 9)).toBe('4 of 9 mature for the next window')
    expect(productionAction({ ...group('s', 'not_configured'), baseline: { configured: false } })).toBe('No baseline frozen for this pair')
  })
})
