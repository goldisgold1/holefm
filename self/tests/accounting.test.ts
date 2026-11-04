import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AccountingService, formatAccountingAmount, parseAccountingAmount } from '../src/main/accounting-service.js'
import { AccountingSyncService } from '../src/main/accounting-sync.js'
import { AppDatabase } from '../src/main/database.js'

type Resource = { directory: string; database: AppDatabase; accounting: AccountingService }
const resources: Resource[] = []

function createAccounting(onCompanyMetricChanged?: () => void): Resource {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-accounting-'))
  const path = join(directory, 'test.sqlite')
  const database = new AppDatabase(path)
  const accounting = new AccountingService(path, database, onCompanyMetricChanged)
  const resource = { directory, database, accounting }
  resources.push(resource)
  return resource
}

afterEach(() => {
  vi.unstubAllGlobals()
  for (const resource of resources.splice(0)) {
    try { resource.accounting.close() } catch { /* already closed */ }
    try { resource.database.close() } catch { /* already closed */ }
    rmSync(resource.directory, { recursive: true, force: true })
  }
})

describe('AccountingService', () => {
  it('publishes Business ledger totals as Company metrics from the paired owner only', () => {
    const onCompanyMetricChanged = vi.fn()
    const { accounting, database } = createAccounting(onCompanyMetricChanged)
    database.seed('nonexistent-test-doctrine')
    accounting.refreshCompanyMetrics()
    expect(database.getWorkspaceRecord('db_metrics', 'accounting_business_net_profit')).toBeUndefined()
    expect(onCompanyMetricChanged).not.toHaveBeenCalled()
    database.setCompanySpace('test-company', database.companyDeviceId())
    database.recordCompanyMember('other-device', 'Teammate')
    accounting.refreshCompanyMetrics()
    expect(database.getWorkspaceRecord('db_metrics', 'accounting_business_net_profit')).toMatchObject({
      companyScope: 'company', title: 'Accounting · Business net profit', aggregation: 'last', unit: 'USD'
    })
    expect(onCompanyMetricChanged).toHaveBeenCalledTimes(1)
    const business = accounting.dashboard().books.find((book) => book.name === 'Business')!
    const view = accounting.dashboard(business.id, '2026-09')
    accounting.post({ kind: 'income', bookId: business.id, accountId: view.accounts.find((account) => account.currency === 'USD')!.id,
      categoryId: view.categories.find((category) => category.systemKey === 'income_default')!.id,
      amount: '500', occurredAt: '2026-09-07T10:00:00+07:00', description: 'Company sale' })
    accounting.refreshCompanyMetrics()
    const observationId = `company_${database.companyDeviceId()}_accounting_business_net_profit_2026-09`
    expect(database.get('observations', observationId)).toMatchObject({ numericValue: 500, source: 'accounting_monthly' })
    const dailyId = `company_${database.companyDeviceId()}_accounting_business_net_profit_2026-09-07`
    expect(database.get('observations', dailyId)).toMatchObject({ numericValue: 500, source: 'accounting_daily' })
    expect(onCompanyMetricChanged).toHaveBeenCalledTimes(2)
    const eventCount = database.companyEventsAfter({}).length
    accounting.refreshCompanyMetrics()
    expect(database.companyEventsAfter({})).toHaveLength(eventCount)
    expect(onCompanyMetricChanged).toHaveBeenCalledTimes(2)
  })

  it('loads and caches the latest USD/VND reference quote without a background poller', async () => {
    const { accounting } = createAccounting()
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ date: '2026-09-09', base: 'USD', quote: 'VND', rate: 25_937 }) })
    vi.stubGlobal('fetch', fetchMock)
    const live = await accounting.latestUsdVnd(true)
    expect(live).toMatchObject({ rate: '25937', rateDate: '2026-09-09', stale: false })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    const cached = await accounting.latestUsdVnd(true)
    expect(cached).toMatchObject({ rate: '25937', stale: true })
  })

  it('stores currency amounts in exact integer minor units', () => {
    expect(parseAccountingAmount('5,000.25', 'USD')).toBe(500_025)
    expect(parseAccountingAmount('125000000', 'VND')).toBe(125_000_000)
    expect(parseAccountingAmount('0.000001', 'USDT')).toBe(1)
    expect(formatAccountingAmount(4_980_000_000, 'USDT')).toBe('4980.000000')
    expect(() => parseAccountingAmount('1.001', 'USD')).toThrow(/at most 2/)
    expect(() => parseAccountingAmount('-1', 'USD')).toThrow(/valid/)
  })

  it('posts a balanced Dropfans to USDT to VND flow without counting transfers as income', () => {
    const { accounting } = createAccounting()
    const business = accounting.dashboard().books.find((book) => book.name === 'Business')!
    const businessView = accounting.dashboard(business.id, '2026-09')
    const dropfans = businessView.accounts.find((account) => account.name === 'Dropfans Balance')!
    const usdt = businessView.accounts.find((account) => account.name === 'Crypto USDT')!
    const revenue = businessView.categories.find((category) => category.systemKey === 'income_default')!

    accounting.post({ kind: 'income', bookId: business.id, accountId: dropfans.id, categoryId: revenue.id, amount: '5000', occurredAt: '2026-09-07T10:00:00+07:00', description: 'Dropfans weekly gross' })
    accounting.post({ kind: 'exchange', bookId: business.id, sourceAccountId: dropfans.id, destinationAccountId: usdt.id, amount: '4990', destinationAmount: '4980', feeAmount: '10', destinationRateToBase: '1', occurredAt: '2026-09-07T11:00:00+07:00', description: 'Withdraw to USDT' })

    const personal = businessView.books.find((book) => book.name.startsWith('Personal'))!
    const personalAccount = accounting.dashboard(personal.id, '2026-09').accounts.find((account) => account.currency === 'VND')!
    accounting.post({ kind: 'transfer', bookId: business.id, sourceAccountId: usdt.id, destinationAccountId: personalAccount.id, amount: '4980', destinationAmount: '125000000', sourceRateToBase: '1', occurredAt: '2026-09-07T12:00:00+07:00', description: 'Owner payout to Vietnam' })

    const afterBusiness = accounting.dashboard(business.id, '2026-09')
    const afterPersonal = accounting.dashboard(personal.id, '2026-09')
    expect(afterBusiness.summary.incomeBase).toBe(500_000)
    expect(afterBusiness.summary.expensesBase).toBe(2_000)
    expect(afterBusiness.accounts.find((account) => account.id === dropfans.id)?.balanceMinor).toBe(0)
    expect(afterBusiness.accounts.find((account) => account.id === usdt.id)?.balanceMinor).toBe(0)
    expect(afterPersonal.summary.incomeBase).toBe(0)
    expect(afterPersonal.accounts.find((account) => account.id === personalAccount.id)?.balanceMinor).toBe(125_000_000)
    for (const entry of [...afterBusiness.entries, ...afterPersonal.entries]) {
      expect(entry.lines.reduce((sum, line) => sum + line.debitBase, 0)).toBe(entry.lines.reduce((sum, line) => sum + line.creditBase, 0))
    }
  })

  it('tracks budget spend, refunds, drafts, and immutable reversals', () => {
    const { accounting } = createAccounting()
    const view = accounting.dashboard(undefined, '2026-09')
    const book = view.books.find((item) => item.name === 'Business')!
    const account = view.accounts.find((item) => item.currency === 'USD')!
    const category = accounting.saveCategory({ bookId: book.id, name: 'Software', kind: 'expense' })
    accounting.saveBudget({ bookId: book.id, categoryId: category.id, month: '2026-09', limit: '1000' })
    const expense = accounting.post({ kind: 'expense', bookId: book.id, accountId: account.id, categoryId: category.id, amount: '100', occurredAt: '2026-09-08T10:00:00+07:00', description: 'Tool' }) as { id: string }
    accounting.post({ kind: 'refund', bookId: book.id, accountId: account.id, categoryId: category.id, amount: '20', occurredAt: '2026-09-08T11:00:00+07:00', description: 'Refund' })
    const draft = accounting.post({ kind: 'expense', bookId: book.id, accountId: account.id, categoryId: category.id, amount: '50', occurredAt: '2026-09-08T12:00:00+07:00', description: 'Draft', status: 'draft' }) as { id: string }
    expect(accounting.dashboard(book.id, '2026-09').budgets[0]?.spentBase).toBe(8_000)
    accounting.postDraft(draft.id)
    expect(accounting.dashboard(book.id, '2026-09').budgets[0]?.spentBase).toBe(13_000)
    accounting.reverse(expense.id, 'Wrong charge')
    expect(accounting.dashboard(book.id, '2026-09').budgets[0]?.spentBase).toBe(3_000)
    expect(() => accounting.reverse(expense.id, 'Again')).toThrow(/Only a posted/)
    accounting.deleteEntry(expense.id)
    expect(accounting.dashboard(book.id, '2026-09').entries.some((entry) => entry.description === 'Tool' || entry.description === 'Wrong charge')).toBe(false)
    expect(accounting.dashboard(book.id, '2026-09').budgets[0]?.spentBase).toBe(3_000)
  })

  it('syncs only missing immutable events and ignores duplicate delivery', () => {
    const first = createAccounting().accounting
    const second = createAccounting().accounting
    const firstView = first.dashboard()
    const book = firstView.books.find((item) => item.name === 'Business')!
    const account = first.saveAccount({ bookId: book.id, name: 'Test bank', kind: 'bank', currency: 'USD' })
    const category = first.saveCategory({ bookId: book.id, name: 'Consulting', kind: 'income' })
    const invoice = first.post({ kind: 'income', bookId: book.id, accountId: account.id, categoryId: category.id, amount: '123.45', occurredAt: '2026-09-09T10:00:00+07:00', description: 'Invoice' }) as { id: string }
    const events = first.eventsAfter({})
    expect(events).toHaveLength(3)
    expect(second.applyEvents(events)).toBe(3)
    expect(second.applyEvents(events)).toBe(0)
    const synced = second.dashboard(book.id, '2026-09')
    expect(synced.accounts.find((item) => item.id === account.id)?.balanceMinor).toBe(12_345)
    expect(second.eventsAfter(first.eventCursors())).toHaveLength(0)
    first.reverse(invoice.id, 'Remove invoice')
    first.deleteEntry(invoice.id)
    const deletionEvents = first.eventsAfter(second.eventCursors())
    expect(deletionEvents.some((event) => event.action === 'delete')).toBe(true)
    second.applyEvents(deletionEvents)
    expect(second.dashboard(book.id, '2026-09').entries.some((entry) => entry.description.includes('Invoice'))).toBe(false)
    expect(second.dashboard(book.id, '2026-09').accounts.find((item) => item.id === account.id)?.balanceMinor).toBe(0)
  })

  it('owns no sockets or timers until a page-scoped sync is explicitly opened', async () => {
    const { accounting } = createAccounting()
    let secret: string | undefined
    const sync = new AccountingSyncService(accounting, 'test', { get: () => secret, set: (value) => { secret = value }, clear: () => { secret = undefined } })
    expect(sync.resourceState()).toEqual({ udp: false, server: false, sockets: 0, timers: 0 })
    const unpaired = await sync.openWindow()
    expect(unpaired.active).toBe(false)
    expect(sync.resourceState()).toEqual({ udp: false, server: false, sockets: 0, timers: 0 })
    const pairing = await sync.createPairingCode()
    expect(pairing.code.replaceAll('-', '')).toHaveLength(20)
    expect(sync.resourceState()).toMatchObject({ udp: true, server: true, sockets: 0, timers: 2 })
    sync.stop()
    expect(sync.resourceState()).toEqual({ udp: false, server: false, sockets: 0, timers: 0 })
  })

  it('pairs two local profiles and exchanges encrypted deltas during the bounded window', async () => {
    const first = createAccounting().accounting
    const second = createAccounting().accounting
    const business = first.dashboard().books.find((book) => book.name === 'Business')!
    const account = first.saveAccount({ bookId: business.id, name: 'LAN test bank', kind: 'bank', currency: 'USD' })
    const category = first.saveCategory({ bookId: business.id, name: 'LAN revenue', kind: 'income' })
    first.post({ kind: 'income', bookId: business.id, accountId: account.id, categoryId: category.id, amount: '88', occurredAt: '2026-09-09T14:00:00+07:00', description: 'LAN invoice' })
    let firstSecret: string | undefined
    let secondSecret: string | undefined
    const firstSync = new AccountingSyncService(first, 'test', { get: () => firstSecret, set: (value) => { firstSecret = value }, clear: () => { firstSecret = undefined } })
    const secondSync = new AccountingSyncService(second, 'test', { get: () => secondSecret, set: (value) => { secondSecret = value }, clear: () => { secondSecret = undefined } })
    try {
      const pairing = await firstSync.createPairingCode()
      await secondSync.joinPairing(pairing.code)
      const deadline = Date.now() + 8_000
      while (Date.now() < deadline && (firstSync.status().state !== 'synced' || secondSync.status().state !== 'synced')) {
        await new Promise((resolve) => setTimeout(resolve, 100))
      }
      expect(firstSync.status().state).toBe('synced')
      expect(secondSync.status().state).toBe('synced')
      expect(second.dashboard(business.id, '2026-09').accounts.find((item) => item.id === account.id)?.balanceMinor).toBe(8_800)
      expect(firstSync.resourceState()).toMatchObject({ udp: false, server: false, timers: 0 })
      expect(secondSync.resourceState()).toMatchObject({ udp: false, server: false, timers: 0 })
    } finally {
      firstSync.stop()
      secondSync.stop()
    }
  }, 15_000)
})
