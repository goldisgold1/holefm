import { describe, expect, it } from 'vitest'
import { calculateOutcomeMetricProgress, formatOutcomeMetricAmount, formatOutcomeMetricPercent } from '../src/shared/outcome-metric.js'

describe('Output Goal metric progress', () => {
  it('uses this month for a cumulative profit metric', () => {
    const result = calculateOutcomeMetricProgress(
      { id: 'profit-goal', metricId: 'profits', startDate: '2026-09-01', endDate: '2026-12-31', target: 1000 },
      { id: 'profits', title: 'Profits made', aggregation: 'sum', valueType: 'currency', direction: 'higher_better', unit: 'USD' },
      [
        { id: 'earlier', metricId: 'profits', date: '2026-09-30', numericValue: 500 },
        { id: 'one', metricId: 'profits', date: '2026-10-01', numericValue: 100 },
        { id: 'two', metricId: 'profits', date: '2026-10-02', numericValue: 300 }
      ],
      '2026-10-02'
    )
    expect(result).toMatchObject({ window: 'current_month', current: 400, target: 1000, completion: 40 })
  })

  it('uses the latest reading and baseline for a decreasing body-fat metric', () => {
    const result = calculateOutcomeMetricProgress(
      { id: 'body-goal', metricId: 'body-fat', startDate: '2026-09-01', endDate: '2026-12-31', target: 20 },
      { id: 'body-fat', title: 'Body fat', aggregation: 'last', valueType: 'number', direction: 'lower_better', unit: '%' },
      [
        { id: 'first', metricId: 'body-fat', date: '2026-09-01', numericValue: 25 },
        { id: 'latest', metricId: 'body-fat', date: '2026-10-02', numericValue: 23 }
      ],
      '2026-10-02'
    )
    expect(result).toMatchObject({ window: 'latest', current: 23, baseline: 25, target: 20, completion: 40 })
  })

  it('does not invent progress before the metric has readings', () => {
    const result = calculateOutcomeMetricProgress(
      { id: 'goal', metricId: 'metric', target: 10 },
      { id: 'metric', aggregation: 'sum', valueType: 'number' },
      [],
      '2026-10-02'
    )
    expect(result).toMatchObject({ current: null, completion: null })
  })

  it('counts only accounting days inside a mid-month goal period', () => {
    const result = calculateOutcomeMetricProgress(
      { id: 'goal', metricId: 'accounting_business_net_profit', startDate: '2026-09-28', endDate: '2026-11-30', target: 1000, goalMetricWindow: 'goal_period' },
      { id: 'accounting_business_net_profit', title: 'Accounting · Business net profit', aggregation: 'last',
        valueType: 'currency', accountingBookId: 'accounting_book_business', accountingSource: 'netProfit' },
      [
        { id: 'monthly', metricId: 'accounting_business_net_profit', date: '2026-09-01', numericValue: 752.5, source: 'accounting_monthly' },
        { id: 'before', metricId: 'accounting_business_net_profit', date: '2026-09-27', numericValue: 700, source: 'accounting_daily' },
        { id: 'first', metricId: 'accounting_business_net_profit', date: '2026-09-28', numericValue: 45, source: 'accounting_daily' },
        { id: 'next', metricId: 'accounting_business_net_profit', date: '2026-09-29', numericValue: 7.5, source: 'accounting_daily' }
      ],
      '2026-09-29'
    )
    expect(result).toMatchObject({ current: 52.5, completion: 5.25 })
  })

  it('excludes an accounting month before the Output Goal begins', () => {
    const result = calculateOutcomeMetricProgress(
      { id: 'goal', metricId: 'accounting_business_net_profit', startDate: '2026-10-01', endDate: '2026-12-31', target: 10000 },
      { id: 'accounting_business_net_profit', title: 'Accounting · Business net profit', aggregation: 'last',
        valueType: 'currency', accountingBookId: 'accounting_book_business', accountingSource: 'netProfit' },
      [{ id: 'september', metricId: 'accounting_business_net_profit', date: '2026-09-01', numericValue: 45, source: 'accounting_monthly' }],
      '2026-09-28'
    )
    expect(result).toMatchObject({ current: null, completion: null })
  })

  it('does not substitute a whole-month accounting total when daily readings are unavailable', () => {
    const result = calculateOutcomeMetricProgress(
      { id: 'goal', metricId: 'accounting_business_income', startDate: '2026-09-28', endDate: '2026-12-27', target: 10000, goalMetricWindow: 'goal_period' },
      { id: 'accounting_business_income', aggregation: 'last', valueType: 'currency', accountingBookId: 'accounting_book_business', accountingSource: 'grossIncome' },
      [{ id: 'monthly', metricId: 'accounting_business_income', date: '2026-09-01', numericValue: 752.5, source: 'accounting_monthly' }],
      '2026-09-28'
    )
    expect(result).toMatchObject({ current: null, completion: null })
  })

  it('shows small earned amounts and fractional progress instead of zero percent', () => {
    const result = calculateOutcomeMetricProgress(
      { id: 'goal', metricId: 'accounting_business_income', startDate: '2026-09-28', endDate: '2026-12-27', target: 30000, goalMetricWindow: 'goal_period' },
      { id: 'accounting_business_income', title: 'Accounting · Business income', unit: 'USD', valueType: 'currency', aggregation: 'last', accountingBookId: 'accounting_book_business', accountingSource: 'grossIncome' },
      [{ id: 'earned', metricId: 'accounting_business_income', date: '2026-09-28', numericValue: 45, source: 'accounting_daily' }],
      '2026-09-29'
    )
    expect(result).toMatchObject({ current: 45, target: 30000, completion: 0.15 })
    expect(formatOutcomeMetricAmount(result.current!, result)).toBe('$45')
    expect(formatOutcomeMetricAmount(result.target!, result)).toBe('$30,000')
    expect(formatOutcomeMetricPercent(result.completion)).toBe('0.15%')
  })
})
