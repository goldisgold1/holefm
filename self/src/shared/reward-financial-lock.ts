import type { AccountingMotivationSummary, RewardCatalogItem } from './contracts.js'

export type RewardFinancialLockKind = 'balance' | 'current_month_income' | 'average_monthly_income'

export type RewardFinancialLockCheck = {
  kind: RewardFinancialLockKind
  label: string
  requiredMinor: number
  currentMinor: number
  gapMinor: number
  completed: boolean
}

export type RewardFinancialLockState = {
  configured: boolean
  available: boolean
  ready: boolean
  currency: string
  checks: RewardFinancialLockCheck[]
}

function threshold(value: unknown): number {
  const numeric = Number(value)
  return Number.isFinite(numeric) ? Math.max(0, Math.round(numeric)) : 0
}

/** Compare a reward's locks with the cached Business Accounting summary. */
export function rewardFinancialLockState(
  reward: RewardCatalogItem,
  financials?: AccountingMotivationSummary
): RewardFinancialLockState {
  const requirements: Array<[RewardFinancialLockKind, string, number, number]> = [
    ['balance', 'Balance', threshold(reward.requiredBalanceMinor), Number(financials?.currentBalanceMinor ?? 0)],
    ['current_month_income', 'Income this month', threshold(reward.requiredCurrentMonthRevenueMinor), Number(financials?.currentMonthRevenueMinor ?? 0)],
    ['average_monthly_income', 'Average income / month', threshold(reward.requiredAverageMonthlyRevenueMinor), Number(financials?.averageMonthlyRevenueMinor ?? 0)]
  ]
  const checks = requirements
    .filter(([, , requiredMinor]) => requiredMinor > 0)
    .map(([kind, label, requiredMinor, rawCurrent]): RewardFinancialLockCheck => {
      const currentMinor = Number.isFinite(rawCurrent) ? rawCurrent : 0
      return {
        kind,
        label,
        requiredMinor,
        currentMinor,
        gapMinor: Math.max(0, requiredMinor - currentMinor),
        completed: Boolean(financials) && currentMinor >= requiredMinor
      }
    })
  return {
    configured: checks.length > 0,
    available: Boolean(financials),
    ready: checks.every((check) => check.completed),
    currency: String(financials?.currency ?? 'USD'),
    checks
  }
}
