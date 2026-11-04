import { hostname } from 'node:os'
import { randomUUID } from 'node:crypto'
import { DatabaseSync } from 'node:sqlite'
import type {
  AccountingAccountInput,
  AccountingBook,
  AccountingBudgetInput,
  AccountingBudgetFundingAction,
  AccountingBudgetFundingInput,
  AccountingBudgetGoal,
  AccountingBudgetGoalAllocationResult,
  AccountingBudgetBucketEntry,
  AccountingBudgetBucketTransferInput,
  AccountingBudgetGoalInput,
  AccountingCategory,
  AccountingCategoryInput,
  AccountingConflict,
  AccountingDashboard,
  AccountingFxQuote,
  AccountingMetricMapping,
  AccountingMotivationSummary,
  AccountingSyncStatus,
  AccountingTransactionInput,
  AccountingWeeklyCloseInput,
  ExchangeRate,
  JournalEntry,
  JournalLine,
  MoneyAccount,
  MonthlyBudget
} from '../shared/contracts.js'
import type { AppDatabase } from './database.js'

type SqlRow = Record<string, unknown>
export type AccountingSyncEvent = {
  id: string
  originDeviceId: string
  deviceSequence: number
  lamport: number
  entityType: string
  entityId: string
  action: string
  payload: Record<string, unknown>
  createdAt: string
}

const CURRENCY_SCALE: Record<string, number> = { USD: 2, VND: 0, USDT: 6 }
const BUSINESS_BOOK_ID = 'accounting_book_business'
const PERSONAL_BOOK_ID = 'accounting_book_personal'
/** On a server, the Business book is the organization's shared Company book; Personal / Household never leaves its owner. */
export const COMPANY_BOOK_ID = BUSINESS_BOOK_ID
const BUSINESS_ACCOUNTING_METRICS = [
  { id: 'accounting_business_income', title: 'Accounting · Business income', source: 'grossIncome', direction: 'higher_better' },
  { id: 'accounting_business_expenses', title: 'Accounting · Business expenses', source: 'expenses', direction: 'lower_better' },
  { id: 'accounting_business_net_profit', title: 'Accounting · Business net profit', source: 'netProfit', direction: 'higher_better' },
  { id: 'accounting_business_cash_received', title: 'Accounting · Business cash received', source: 'cashReceived', direction: 'higher_better' }
] as const

function now(): string {
  return new Date().toISOString()
}

function boolean(value: unknown): boolean {
  return Number(value) === 1
}

function currencyScale(currency: string): number {
  return CURRENCY_SCALE[currency.toUpperCase()] ?? 2
}

function parseNonNegativeAmount(value: string, currency: string): number {
  const normalized = value.trim().replaceAll(',', '')
  if (!normalized) return 0
  if (!/^\d+(?:\.\d+)?$/.test(normalized)) throw new Error(`Enter a valid ${currency} amount.`)
  const scale = currencyScale(currency)
  const [whole = '0', rawFraction = ''] = normalized.split('.')
  if (rawFraction.length > scale) throw new Error(`${currency} supports at most ${scale} decimal places.`)
  const minor = BigInt(whole) * 10n ** BigInt(scale) + BigInt(rawFraction.padEnd(scale, '0') || '0')
  if (minor > BigInt(Number.MAX_SAFE_INTEGER)) throw new Error('Amount is too large.')
  return Number(minor)
}

function decimalRatio(value: string): { numerator: bigint; denominator: bigint } {
  const normalized = value.trim()
  if (!/^\d+(?:\.\d+)?$/.test(normalized)) throw new Error('Exchange rate must be a positive decimal number.')
  const [whole, fraction = ''] = normalized.split('.')
  const denominator = 10n ** BigInt(fraction.length)
  const numerator = BigInt(`${whole}${fraction}`)
  if (numerator <= 0n) throw new Error('Exchange rate must be greater than zero.')
  return { numerator, denominator }
}

function divideRounded(numerator: bigint, denominator: bigint): bigint {
  return (numerator + denominator / 2n) / denominator
}

export function parseAccountingAmount(value: string, currency: string): number {
  const normalized = value.trim().replaceAll(',', '')
  if (!/^\d+(?:\.\d+)?$/.test(normalized)) throw new Error(`Enter a valid ${currency} amount.`)
  const scale = currencyScale(currency)
  const [whole = '0', rawFraction = ''] = normalized.split('.')
  if (rawFraction.length > scale) throw new Error(`${currency} supports at most ${scale} decimal places.`)
  const minor = BigInt(whole) * 10n ** BigInt(scale) + BigInt(rawFraction.padEnd(scale, '0') || '0')
  if (minor <= 0n || minor > BigInt(Number.MAX_SAFE_INTEGER)) throw new Error('Amount must be greater than zero and within the supported range.')
  return Number(minor)
}

export function formatAccountingAmount(minor: number, currency: string): string {
  const scale = currencyScale(currency)
  const sign = minor < 0 ? '-' : ''
  const absolute = Math.abs(Math.trunc(minor))
  if (!scale) return `${sign}${absolute}`
  const base = 10 ** scale
  return `${sign}${Math.floor(absolute / base)}.${String(absolute % base).padStart(scale, '0')}`
}

function baseFromNative(minor: number, currency: string, baseCurrency: string, rate?: string): number {
  if (currency === baseCurrency) return minor
  if (!rate) throw new Error(`Add the ${currency} to ${baseCurrency} exchange rate.`)
  const ratio = decimalRatio(rate)
  const sign = minor < 0 ? -1 : 1
  const numerator = BigInt(Math.abs(minor)) * ratio.numerator * 10n ** BigInt(currencyScale(baseCurrency))
  const denominator = ratio.denominator * 10n ** BigInt(currencyScale(currency))
  const result = divideRounded(numerator, denominator)
  if (result > BigInt(Number.MAX_SAFE_INTEGER)) throw new Error('Converted amount is too large.')
  return Number(result) * sign
}

function csvCell(value: unknown): string {
  const text = String(value ?? '')
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

export class AccountingService {
  readonly deviceId: string
  readonly deviceName: string
  private readonly db: DatabaseSync
  private syncStatus: AccountingSyncStatus
  private motivationCache?: { expiresAt: number; value: AccountingMotivationSummary }
  private closed = false

  constructor(
    path: string,
    private readonly appDatabase: AppDatabase,
    private readonly companyMetricChanged?: () => void
  ) {
    this.db = new DatabaseSync(path)
    this.db.exec('PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000; PRAGMA journal_mode = WAL;')
    this.deviceId = this.stateValue('device_id') ?? randomUUID()
    this.deviceName = this.stateValue('device_name') ?? hostname()
    this.setStateValue('device_id', this.deviceId)
    this.setStateValue('device_name', this.deviceName)
    this.syncStatus = {
      state: 'idle', paired: false, active: false, deviceId: this.deviceId, deviceName: this.deviceName,
      lastSyncAt: this.stateValue('last_sync_at')
    }
    this.seedDefaults()
  }

  close(): void {
    if (this.closed) return
    this.closed = true
    this.db.close()
  }

  private transaction<T>(work: () => T): T {
    this.db.exec('BEGIN IMMEDIATE')
    try {
      const result = work()
      this.db.exec('COMMIT')
      return result
    } catch (error) {
      this.db.exec('ROLLBACK')
      throw error
    }
  }

  private stateValue(key: string): string | undefined {
    const row = this.db.prepare('SELECT value FROM accounting_sync_state WHERE key = ?').get(key) as { value?: string } | undefined
    return row?.value
  }

  setStateValue(key: string, value: string): void {
    this.db.prepare(`INSERT INTO accounting_sync_state(key, value, updated_at) VALUES (?, ?, ?)
      ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at`).run(key, value, now())
  }

  getStateValue(key: string): string | undefined {
    return this.stateValue(key)
  }

  deleteStateValue(key: string): void {
    this.db.prepare('DELETE FROM accounting_sync_state WHERE key = ?').run(key)
  }

  recordPeer(id: string, name: string): void {
    const timestamp = now()
    this.db.prepare(`INSERT INTO accounting_sync_devices(id,name,revoked,last_seen_at,created_at,updated_at) VALUES (?,?,0,?,?,?)
      ON CONFLICT(id) DO UPDATE SET name=excluded.name,revoked=0,last_seen_at=excluded.last_seen_at,updated_at=excluded.updated_at`)
      .run(id, name, timestamp, timestamp, timestamp)
  }

  revokePeers(): void {
    this.db.prepare('UPDATE accounting_sync_devices SET revoked=1,updated_at=?').run(now())
    this.deleteStateValue('sync_space_id')
    this.deleteStateValue('pair_salt')
    this.deleteStateValue('last_sync_at')
    this.setSyncStatus({ state: 'idle', active: false, paired: false, peerName: undefined, lastSyncAt: undefined, message: 'Pairing removed.' })
  }

  private seedDefaults(): void {
    const timestamp = now()
    const seedBook = this.db.prepare(`INSERT OR IGNORE INTO accounting_books
      (id, name, base_currency, archived, revision, origin_device_id, created_at, updated_at)
      VALUES (?, ?, ?, 0, 1, ?, ?, ?)`)
    seedBook.run(BUSINESS_BOOK_ID, 'Business', 'USD', this.deviceId, timestamp, timestamp)
    seedBook.run(PERSONAL_BOOK_ID, 'Personal / Household', 'VND', this.deviceId, timestamp, timestamp)
    const categories = [
      [BUSINESS_BOOK_ID, 'Revenue', 'income', 'income_default'],
      [BUSINESS_BOOK_ID, 'Operating expenses', 'expense', 'expense_default'],
      [BUSINESS_BOOK_ID, 'Transfer fees', 'expense', 'transfer_fee'],
      [BUSINESS_BOOK_ID, 'Opening balance', 'equity', 'opening_equity'],
      [BUSINESS_BOOK_ID, 'Owner distribution', 'equity', 'owner_distribution'],
      [BUSINESS_BOOK_ID, 'Owner contribution', 'equity', 'owner_contribution'],
      [BUSINESS_BOOK_ID, 'FX gain / loss', 'fx', 'fx_gain_loss'],
      [PERSONAL_BOOK_ID, 'Personal income', 'income', 'income_default'],
      [PERSONAL_BOOK_ID, 'Living expenses', 'expense', 'expense_default'],
      [PERSONAL_BOOK_ID, 'Transfer fees', 'expense', 'transfer_fee'],
      [PERSONAL_BOOK_ID, 'Opening balance', 'equity', 'opening_equity'],
      [PERSONAL_BOOK_ID, 'Owner distribution', 'equity', 'owner_distribution'],
      [PERSONAL_BOOK_ID, 'Owner contribution', 'equity', 'owner_contribution'],
      [PERSONAL_BOOK_ID, 'FX gain / loss', 'fx', 'fx_gain_loss']
    ] as const
    const seedCategory = this.db.prepare(`INSERT OR IGNORE INTO accounting_categories
      (id, book_id, name, kind, system_key, archived, revision, origin_device_id, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, 0, 1, ?, ?, ?)`)
    for (const [bookId, name, kind, systemKey] of categories) {
      seedCategory.run(`category_${bookId}_${systemKey}`, bookId, name, kind, systemKey, this.deviceId, timestamp, timestamp)
    }
    const accounts = [
      ['account_dropfans_usd', BUSINESS_BOOK_ID, 'Dropfans Balance', 'platform', 'USD'],
      ['account_crypto_usdt', BUSINESS_BOOK_ID, 'Crypto USDT', 'crypto', 'USDT'],
      ['account_vietnam_bank', PERSONAL_BOOK_ID, 'Vietnamese Bank', 'bank', 'VND'],
      ['account_cash_vnd', PERSONAL_BOOK_ID, 'Cash', 'cash', 'VND']
    ] as const
    const seedAccount = this.db.prepare(`INSERT OR IGNORE INTO accounting_accounts
      (id, book_id, name, kind, currency, archived, revision, origin_device_id, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, 0, 1, ?, ?, ?)`)
    for (const account of accounts) seedAccount.run(...account, this.deviceId, timestamp, timestamp)
    const budgetGoals = [
      ['budget_goal_business_operating', 'Business Operating', 'refill', 'fixed', 'VND', 15_000_000, 0, null, 10, null],
      ['budget_goal_business_reinvestment', 'Business Reinvestment', 'refill', 'fixed', 'VND', 20_000_000, 0, null, 20, null],
      ['budget_goal_living', 'Living', 'refill', 'fixed', 'VND', 20_000_000, 0, null, 30, null],
      ['budget_goal_reward', 'Reward / Fun', 'accumulate', 'percent', 'VND', 0, 500, null, 40, null],
      ['budget_goal_emergency', 'Emergency Fund', 'accumulate', 'remainder', 'VND', 0, 0, 240_000_000, 50, null],
      ['budget_goal_big_goals', 'Big Goals', 'accumulate', 'remainder', 'VND', 0, 0, null, 60, 'budget_goal_emergency']
    ] as const
    const seedBudgetGoal = this.db.prepare(`INSERT OR IGNORE INTO accounting_budget_goals
      (id,name,mode,allocation_type,currency,target_minor,percent_basis_points,cap_minor,balance_minor,priority,prerequisite_goal_id,enabled,archived,last_allocation_month,last_allocation_minor,last_allocation_source_base_minor,revision,origin_device_id,created_at,updated_at)
      VALUES (?,?,?,?,?,?,?,?,0,?,?,1,0,NULL,0,0,1,?,?,?)`)
    for (const goal of budgetGoals) seedBudgetGoal.run(...goal, this.deviceId, timestamp, timestamp)
  }

  private book(id: string): AccountingBook {
    const row = this.db.prepare('SELECT * FROM accounting_books WHERE id = ?').get(id) as SqlRow | undefined
    if (!row) throw new Error('Accounting book not found.')
    return this.mapBook(row)
  }

  private account(id?: string): MoneyAccount {
    if (!id) throw new Error('Select an account.')
    const row = this.db.prepare('SELECT * FROM accounting_accounts WHERE id = ? AND archived = 0').get(id) as SqlRow | undefined
    if (!row) throw new Error('Account not found or archived.')
    return this.mapAccount(row)
  }

  private category(id?: string): AccountingCategory {
    if (!id) throw new Error('Select a category.')
    const row = this.db.prepare('SELECT * FROM accounting_categories WHERE id = ? AND archived = 0').get(id) as SqlRow | undefined
    if (!row) throw new Error('Category not found or archived.')
    return this.mapCategory(row)
  }

  private systemCategory(bookId: string, key: string): AccountingCategory {
    const row = this.db.prepare('SELECT * FROM accounting_categories WHERE book_id = ? AND system_key = ?').get(bookId, key) as SqlRow | undefined
    if (!row) throw new Error(`Missing accounting system category: ${key}.`)
    return this.mapCategory(row)
  }

  private mapBook(row: SqlRow): AccountingBook {
    return { id: String(row.id), name: String(row.name), baseCurrency: String(row.base_currency), archived: boolean(row.archived), revision: Number(row.revision), createdAt: String(row.created_at), updatedAt: String(row.updated_at) }
  }

  private mapAccount(row: SqlRow): MoneyAccount {
    return { id: String(row.id), bookId: String(row.book_id), name: String(row.name), kind: String(row.kind) as MoneyAccount['kind'], currency: String(row.currency), archived: boolean(row.archived), revision: Number(row.revision), createdAt: String(row.created_at), updatedAt: String(row.updated_at) }
  }

  private mapCategory(row: SqlRow): AccountingCategory {
    return { id: String(row.id), bookId: String(row.book_id), name: String(row.name), kind: String(row.kind) as AccountingCategory['kind'], systemKey: row.system_key ? String(row.system_key) : undefined, archived: boolean(row.archived), revision: Number(row.revision), createdAt: String(row.created_at), updatedAt: String(row.updated_at) }
  }

  private mapLine(row: SqlRow): JournalLine {
    return { id: String(row.id), entryId: String(row.entry_id), accountId: row.account_id ? String(row.account_id) : undefined, accountName: row.account_name ? String(row.account_name) : undefined, categoryId: row.category_id ? String(row.category_id) : undefined, currency: String(row.currency), nativeAmount: Number(row.native_amount), debitBase: Number(row.debit_base), creditBase: Number(row.credit_base), rateToBase: row.rate_to_base ? String(row.rate_to_base) : undefined }
  }

  private mapEntry(row: SqlRow, preloadedLines?: JournalLine[]): JournalEntry {
    const lines = preloadedLines ?? (this.db.prepare(`SELECT l.*, a.name AS account_name
      FROM accounting_lines l LEFT JOIN accounting_accounts a ON a.id=l.account_id
      WHERE l.entry_id = ? ORDER BY l.rowid`).all(String(row.id)) as SqlRow[]).map((line) => this.mapLine(line))
    const display = lines.find((line) => line.accountId)
    return {
      id: String(row.id), bookId: String(row.book_id), kind: String(row.kind) as JournalEntry['kind'], occurredAt: String(row.occurred_at), description: String(row.description), status: String(row.status) as JournalEntry['status'], linkId: row.link_id ? String(row.link_id) : undefined, reversedEntryId: row.reversed_entry_id ? String(row.reversed_entry_id) : undefined, rateAsOf: row.rate_as_of ? String(row.rate_as_of) : undefined, revision: Number(row.revision), createdAt: String(row.created_at), updatedAt: String(row.updated_at), lines,
      displayAmountMinor: display ? Math.abs(display.nativeAmount) : undefined,
      displayCurrency: display?.currency
    }
  }

  private mapBudget(row: SqlRow, spentBase = 0, paceBase = 0): MonthlyBudget {
    const limitBase = Number(row.limit_base)
    return { id: String(row.id), bookId: String(row.book_id), categoryId: String(row.category_id), month: String(row.month), limitBase, spentBase, remainingBase: limitBase - spentBase, paceBase, revision: Number(row.revision), createdAt: String(row.created_at), updatedAt: String(row.updated_at) }
  }

  private mapBudgetGoal(row: SqlRow): AccountingBudgetGoal {
    return {
      id: String(row.id),
      name: String(row.name),
      mode: String(row.mode) as AccountingBudgetGoal['mode'],
      allocationType: String(row.allocation_type) as AccountingBudgetGoal['allocationType'],
      currency: String(row.currency) as AccountingBudgetGoal['currency'],
      targetMinor: Number(row.target_minor),
      percentBasisPoints: Number(row.percent_basis_points),
      capMinor: row.cap_minor === null || row.cap_minor === undefined ? undefined : Number(row.cap_minor),
      balanceMinor: Number(row.balance_minor),
      priority: Number(row.priority),
      prerequisiteGoalId: row.prerequisite_goal_id ? String(row.prerequisite_goal_id) : undefined,
      destinationAccountId: row.destination_account_id ? String(row.destination_account_id) : undefined,
      enabled: boolean(row.enabled),
      archived: boolean(row.archived),
      lastAllocationMonth: row.last_allocation_month ? String(row.last_allocation_month) : undefined,
      lastAllocationMinor: Number(row.last_allocation_minor),
      lastAllocationSourceBaseMinor: Number(row.last_allocation_source_base_minor),
      revision: Number(row.revision),
      createdAt: String(row.created_at),
      updatedAt: String(row.updated_at)
    }
  }

  private mapBudgetFundingAction(row: SqlRow): AccountingBudgetFundingAction {
    return {
      id: String(row.id),
      month: String(row.month),
      budgetGoalId: String(row.budget_goal_id),
      destinationAccountId: row.destination_account_id ? String(row.destination_account_id) : undefined,
      amountMinor: Number(row.amount_minor),
      currency: String(row.currency) as AccountingBudgetFundingAction['currency'],
      sourceBaseMinor: Number(row.source_base_minor),
      status: String(row.status) as AccountingBudgetFundingAction['status'],
      journalEntryId: row.journal_entry_id ? String(row.journal_entry_id) : undefined,
      fundedAt: row.funded_at ? String(row.funded_at) : undefined,
      revision: Number(row.revision),
      createdAt: String(row.created_at),
      updatedAt: String(row.updated_at)
    }
  }

  private mapBudgetBucketEntry(row: SqlRow): AccountingBudgetBucketEntry {
    return {
      id: String(row.id),
      month: String(row.month),
      kind: String(row.kind) as AccountingBudgetBucketEntry['kind'],
      sourceGoalId: row.source_goal_id ? String(row.source_goal_id) : undefined,
      destinationGoalId: row.destination_goal_id ? String(row.destination_goal_id) : undefined,
      amountMinor: Number(row.amount_minor),
      currency: String(row.currency) as AccountingBudgetBucketEntry['currency'],
      sourceBaseMinor: Number(row.source_base_minor),
      note: String(row.note ?? ''),
      createdAt: String(row.created_at)
    }
  }

  private mapConflict(row: SqlRow): AccountingConflict {
    return { id: String(row.id), entityType: String(row.entity_type), entityId: String(row.entity_id), local: JSON.parse(String(row.local_json)) as Record<string, unknown>, incoming: JSON.parse(String(row.incoming_json)) as Record<string, unknown>, status: String(row.status) as AccountingConflict['status'], createdAt: String(row.created_at), resolvedAt: row.resolved_at ? String(row.resolved_at) : undefined }
  }

  private insertEntry(entry: JournalEntry): void {
    const debit = entry.lines.reduce((sum, line) => sum + line.debitBase, 0)
    const credit = entry.lines.reduce((sum, line) => sum + line.creditBase, 0)
    if (debit !== credit || debit <= 0) throw new Error(`Journal entry is not balanced (${debit} debit / ${credit} credit).`)
    this.db.prepare(`INSERT INTO accounting_entries
      (id, book_id, kind, occurred_at, description, status, link_id, reversed_entry_id, rate_as_of, origin_device_id, revision, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`)
      .run(entry.id, entry.bookId, entry.kind, entry.occurredAt, entry.description, entry.status, entry.linkId ?? null, entry.reversedEntryId ?? null, entry.rateAsOf ?? null, this.deviceId, entry.revision, entry.createdAt, entry.updatedAt)
    const statement = this.db.prepare(`INSERT INTO accounting_lines
      (id, entry_id, account_id, category_id, currency, native_amount, debit_base, credit_base, rate_to_base)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`)
    for (const line of entry.lines) statement.run(line.id, entry.id, line.accountId ?? null, line.categoryId ?? null, line.currency, line.nativeAmount, line.debitBase, line.creditBase, line.rateToBase ?? null)
  }

  private line(entryId: string, input: Omit<JournalLine, 'id' | 'entryId'>): JournalLine {
    return { id: randomUUID(), entryId, ...input }
  }

  private makeEntry(input: Omit<JournalEntry, 'id' | 'createdAt' | 'updatedAt' | 'revision' | 'lines'> & { id?: string; lines: Array<Omit<JournalLine, 'id' | 'entryId'>> }): JournalEntry {
    const timestamp = now()
    const id = input.id ?? randomUUID()
    return { ...input, id, createdAt: timestamp, updatedAt: timestamp, revision: 1, lines: input.lines.map((line) => this.line(id, line)) }
  }

  private emit(entityType: string, entityId: string, action: string, payload: Record<string, unknown>): void {
    const sequence = Number(this.stateValue('local_sequence') ?? 0) + 1
    const lamport = Math.max(sequence, Number(this.stateValue('lamport') ?? 0) + 1)
    const timestamp = now()
    this.setStateValue('local_sequence', String(sequence))
    this.setStateValue('lamport', String(lamport))
    this.db.prepare(`INSERT INTO accounting_sync_events
      (id, origin_device_id, device_sequence, lamport, entity_type, entity_id, action, payload_json, created_at)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`)
      .run(randomUUID(), this.deviceId, sequence, lamport, entityType, entityId, action, JSON.stringify(payload), timestamp)
    this.db.prepare(`INSERT INTO accounting_sync_cursors(device_id, last_sequence, updated_at) VALUES (?, ?, ?)
      ON CONFLICT(device_id) DO UPDATE SET last_sequence = MAX(last_sequence, excluded.last_sequence), updated_at = excluded.updated_at`)
      .run(this.deviceId, sequence, timestamp)
  }

  private saveRate(bookId: string, currency: string, rate: string | undefined, asOf: string | undefined): void {
    const book = this.book(bookId)
    if (!rate || currency === book.baseCurrency) return
    decimalRatio(rate)
    const timestamp = asOf && Number.isFinite(Date.parse(asOf)) ? new Date(asOf).toISOString() : now()
    const id = `${bookId}:${currency}:${timestamp}`
    this.db.prepare(`INSERT OR IGNORE INTO accounting_exchange_rates(id,book_id,currency,rate_to_base,as_of,created_at) VALUES (?,?,?,?,?,?)`)
      .run(id, bookId, currency, rate, timestamp, now())
    this.emit('exchange_rate', id, 'create', { id, bookId, currency, rateToBase: rate, asOf: timestamp, createdAt: now() })
  }

  post(input: AccountingTransactionInput): JournalEntry | JournalEntry[] {
    if (!input.description.trim()) throw new Error('Add a transaction description.')
    const occurredAt = new Date(input.occurredAt)
    if (!Number.isFinite(occurredAt.getTime())) throw new Error('Choose a valid transaction date.')
    const status = input.status ?? 'posted'
    if (['transfer', 'exchange', 'owner_transfer'].includes(input.kind)) return this.postTransfer(input, status)
    const account = this.account(input.accountId)
    if (account.bookId !== input.bookId) throw new Error('The account belongs to a different book.')
    const book = this.book(input.bookId)
    const amount = parseAccountingAmount(input.amount, account.currency)
    const baseAmount = baseFromNative(amount, account.currency, book.baseCurrency, input.sourceRateToBase)
    const fee = input.feeAmount?.trim() ? parseAccountingAmount(input.feeAmount, account.currency) : 0
    if (fee > amount && input.kind === 'income') throw new Error('The fee cannot exceed the income amount.')
    const feeBase = fee ? baseFromNative(fee, account.currency, book.baseCurrency, input.sourceRateToBase) : 0
    let category: AccountingCategory
    const lines: Array<Omit<JournalLine, 'id' | 'entryId'>> = []
    if (input.kind === 'income') {
      category = this.category(input.categoryId)
      if (category.kind !== 'income' || category.bookId !== book.id) throw new Error('Select an income category from this book.')
      lines.push({ accountId: account.id, currency: account.currency, nativeAmount: amount - fee, debitBase: baseAmount - feeBase, creditBase: 0, rateToBase: input.sourceRateToBase })
      lines.push({ categoryId: category.id, currency: book.baseCurrency, nativeAmount: 0, debitBase: 0, creditBase: baseAmount })
      if (feeBase) lines.push({ categoryId: this.systemCategory(book.id, 'transfer_fee').id, currency: book.baseCurrency, nativeAmount: 0, debitBase: feeBase, creditBase: 0 })
    } else if (input.kind === 'expense') {
      category = this.category(input.categoryId)
      if (category.kind !== 'expense' || category.bookId !== book.id) throw new Error('Select an expense category from this book.')
      lines.push({ categoryId: category.id, currency: book.baseCurrency, nativeAmount: 0, debitBase: baseAmount, creditBase: 0 })
      lines.push({ accountId: account.id, currency: account.currency, nativeAmount: -amount, debitBase: 0, creditBase: baseAmount, rateToBase: input.sourceRateToBase })
    } else if (input.kind === 'refund') {
      category = this.category(input.categoryId)
      if (category.kind !== 'expense' || category.bookId !== book.id) throw new Error('Select the refunded expense category.')
      lines.push({ accountId: account.id, currency: account.currency, nativeAmount: amount, debitBase: baseAmount, creditBase: 0, rateToBase: input.sourceRateToBase })
      lines.push({ categoryId: category.id, currency: book.baseCurrency, nativeAmount: 0, debitBase: 0, creditBase: baseAmount })
    } else if (input.kind === 'opening') {
      category = this.systemCategory(book.id, 'opening_equity')
      lines.push({ accountId: account.id, currency: account.currency, nativeAmount: amount, debitBase: baseAmount, creditBase: 0, rateToBase: input.sourceRateToBase })
      lines.push({ categoryId: category.id, currency: book.baseCurrency, nativeAmount: 0, debitBase: 0, creditBase: baseAmount })
    } else {
      throw new Error('Unsupported transaction type.')
    }
    const entry = this.makeEntry({ id: input.id, bookId: book.id, kind: input.kind, occurredAt: occurredAt.toISOString(), description: input.description.trim(), status, rateAsOf: input.rateAsOf, lines })
    return this.transaction(() => {
      this.insertEntry(entry)
      this.saveRate(book.id, account.currency, input.sourceRateToBase, input.rateAsOf)
      this.emit('entry', entry.id, 'create', entry as unknown as Record<string, unknown>)
      return entry
    })
  }

  private postTransfer(input: AccountingTransactionInput, status: 'draft' | 'posted'): JournalEntry | JournalEntry[] {
    const source = this.account(input.sourceAccountId)
    const destination = this.account(input.destinationAccountId)
    if (source.id === destination.id) throw new Error('Source and destination accounts must be different.')
    const sourceBook = this.book(source.bookId)
    const destinationBook = this.book(destination.bookId)
    const sourceAmount = parseAccountingAmount(input.amount, source.currency)
    const destinationAmount = parseAccountingAmount(input.destinationAmount?.trim() || input.amount, destination.currency)
    const feeAmount = input.feeAmount?.trim() ? parseAccountingAmount(input.feeAmount, source.currency) : 0
    const sourceBase = baseFromNative(sourceAmount, source.currency, sourceBook.baseCurrency, input.sourceRateToBase)
    const sourceFeeBase = feeAmount ? baseFromNative(feeAmount, source.currency, sourceBook.baseCurrency, input.sourceRateToBase) : 0
    const destinationBase = baseFromNative(destinationAmount, destination.currency, destinationBook.baseCurrency, input.destinationRateToBase)
    const linkId = randomUUID()
    const occurredAt = new Date(input.occurredAt).toISOString()
    const description = input.description.trim()
    if (source.bookId !== destination.bookId) {
      const sourceEntry = this.makeEntry({ id: input.id ? `${input.id}:source` : undefined, bookId: sourceBook.id, kind: 'owner_transfer', occurredAt, description, status, linkId, rateAsOf: input.rateAsOf, lines: [
        { accountId: source.id, currency: source.currency, nativeAmount: -(sourceAmount + feeAmount), debitBase: 0, creditBase: sourceBase + sourceFeeBase, rateToBase: input.sourceRateToBase },
        { categoryId: this.systemCategory(sourceBook.id, 'owner_distribution').id, currency: sourceBook.baseCurrency, nativeAmount: 0, debitBase: sourceBase, creditBase: 0 },
        ...(sourceFeeBase ? [{ categoryId: this.systemCategory(sourceBook.id, 'transfer_fee').id, currency: sourceBook.baseCurrency, nativeAmount: 0, debitBase: sourceFeeBase, creditBase: 0 }] : [])
      ] })
      const destinationEntry = this.makeEntry({ id: input.id ? `${input.id}:destination` : undefined, bookId: destinationBook.id, kind: 'owner_transfer', occurredAt, description, status, linkId, rateAsOf: input.rateAsOf, lines: [
        { accountId: destination.id, currency: destination.currency, nativeAmount: destinationAmount, debitBase: destinationBase, creditBase: 0, rateToBase: input.destinationRateToBase },
        { categoryId: this.systemCategory(destinationBook.id, 'owner_contribution').id, currency: destinationBook.baseCurrency, nativeAmount: 0, debitBase: 0, creditBase: destinationBase }
      ] })
      return this.transaction(() => {
        for (const entry of [sourceEntry, destinationEntry]) {
          this.insertEntry(entry)
          this.emit('entry', entry.id, 'create', entry as unknown as Record<string, unknown>)
        }
        this.saveRate(sourceBook.id, source.currency, input.sourceRateToBase, input.rateAsOf)
        this.saveRate(destinationBook.id, destination.currency, input.destinationRateToBase, input.rateAsOf)
        return [sourceEntry, destinationEntry]
      })
    }
    const debitWithoutFx = destinationBase + sourceFeeBase
    const credit = sourceBase + sourceFeeBase
    const difference = credit - debitWithoutFx
    const lines: Array<Omit<JournalLine, 'id' | 'entryId'>> = [
      { accountId: source.id, currency: source.currency, nativeAmount: -(sourceAmount + feeAmount), debitBase: 0, creditBase: credit, rateToBase: input.sourceRateToBase },
      { accountId: destination.id, currency: destination.currency, nativeAmount: destinationAmount, debitBase: destinationBase, creditBase: 0, rateToBase: input.destinationRateToBase }
    ]
    if (sourceFeeBase) lines.push({ categoryId: this.systemCategory(sourceBook.id, 'transfer_fee').id, currency: sourceBook.baseCurrency, nativeAmount: 0, debitBase: sourceFeeBase, creditBase: 0 })
    if (difference !== 0) lines.push({ categoryId: this.systemCategory(sourceBook.id, 'fx_gain_loss').id, currency: sourceBook.baseCurrency, nativeAmount: 0, debitBase: Math.max(0, difference), creditBase: Math.max(0, -difference) })
    const entry = this.makeEntry({ id: input.id, bookId: sourceBook.id, kind: source.currency === destination.currency ? 'transfer' : 'exchange', occurredAt, description, status, linkId, rateAsOf: input.rateAsOf, lines })
    return this.transaction(() => {
      this.insertEntry(entry)
      this.saveRate(sourceBook.id, source.currency, input.sourceRateToBase, input.rateAsOf)
      this.saveRate(destinationBook.id, destination.currency, input.destinationRateToBase, input.rateAsOf)
      this.emit('entry', entry.id, 'create', entry as unknown as Record<string, unknown>)
      return entry
    })
  }

  postDraft(id: string): JournalEntry {
    return this.transaction(() => {
      const row = this.db.prepare("SELECT * FROM accounting_entries WHERE id = ? AND status = 'draft'").get(id) as SqlRow | undefined
      if (!row) throw new Error('Draft not found.')
      this.db.prepare("UPDATE accounting_entries SET status = 'posted', revision = revision + 1, updated_at = ? WHERE id = ?").run(now(), id)
      const entry = this.mapEntry(this.db.prepare('SELECT * FROM accounting_entries WHERE id = ?').get(id) as SqlRow)
      this.emit('entry', id, 'update', entry as unknown as Record<string, unknown>)
      return entry
    })
  }

  reverse(id: string, reason: string): JournalEntry {
    return this.transaction(() => {
      const row = this.db.prepare("SELECT * FROM accounting_entries WHERE id = ? AND status = 'posted'").get(id) as SqlRow | undefined
      if (!row) throw new Error('Only a posted transaction can be reversed.')
      const original = this.mapEntry(row)
      const reversal = this.makeEntry({ bookId: original.bookId, kind: 'reversal', occurredAt: now(), description: reason.trim() || `Reverse: ${original.description}`, status: 'posted', linkId: original.linkId, reversedEntryId: original.id, lines: original.lines.map((line) => ({ accountId: line.accountId, categoryId: line.categoryId, currency: line.currency, nativeAmount: -line.nativeAmount, debitBase: line.creditBase, creditBase: line.debitBase, rateToBase: line.rateToBase })) })
      this.db.prepare("UPDATE accounting_entries SET status = 'reversed', revision = revision + 1, updated_at = ? WHERE id = ?").run(now(), original.id)
      this.insertEntry(reversal)
      const updatedOriginal = this.mapEntry(this.db.prepare('SELECT * FROM accounting_entries WHERE id = ?').get(original.id) as SqlRow)
      this.emit('entry', original.id, 'update', updatedOriginal as unknown as Record<string, unknown>)
      this.emit('entry', reversal.id, 'create', reversal as unknown as Record<string, unknown>)
      return reversal
    })
  }

  deleteEntry(id: string): void {
    this.transaction(() => {
      const row = this.db.prepare('SELECT * FROM accounting_entries WHERE id = ?').get(id) as SqlRow | undefined
      if (!row) throw new Error('Transaction not found.')
      const entry = this.mapEntry(row)
      const entries = entry.status === 'draft'
        ? [entry]
        : entry.status === 'reversed'
          ? [
              ...(this.db.prepare('SELECT * FROM accounting_entries WHERE reversed_entry_id = ? ORDER BY created_at DESC').all(entry.id) as SqlRow[]).map((item) => this.mapEntry(item)),
              entry
            ]
          : entry.kind === 'reversal' && entry.reversedEntryId
            ? [entry, this.mapEntry(this.db.prepare("SELECT * FROM accounting_entries WHERE id = ? AND status = 'reversed'").get(entry.reversedEntryId) as SqlRow)]
            : []
      if (!entries.length) throw new Error('Reverse a posted transaction before deleting it.')
      for (const target of entries) {
        const deletedAt = now()
        const revision = target.revision + 1
        this.db.prepare('DELETE FROM accounting_lines WHERE entry_id = ?').run(target.id)
        this.db.prepare('DELETE FROM accounting_entries WHERE id = ?').run(target.id)
        this.db.prepare(`INSERT INTO accounting_entry_tombstones(id, revision, deleted_at) VALUES (?, ?, ?)
          ON CONFLICT(id) DO UPDATE SET revision=MAX(revision, excluded.revision), deleted_at=excluded.deleted_at`).run(target.id, revision, deletedAt)
        this.emit('entry', target.id, 'delete', { id: target.id, revision, deletedAt })
      }
    })
  }

  async latestUsdVnd(refresh = false): Promise<AccountingFxQuote> {
    const cached = this.db.prepare("SELECT * FROM accounting_fx_quotes WHERE base_currency='USD' AND quote_currency='VND'").get() as SqlRow | undefined
    const cachedQuote = cached ? {
      baseCurrency: 'USD' as const,
      quoteCurrency: 'VND' as const,
      rate: String(cached.rate),
      rateDate: String(cached.rate_date),
      fetchedAt: String(cached.fetched_at),
      source: 'Frankfurter' as const,
      stale: Date.now() - Date.parse(String(cached.fetched_at)) > 24 * 60 * 60_000
    } : undefined
    if (!refresh && cachedQuote) return cachedQuote

    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 6_000)
    try {
      const response = await fetch('https://api.frankfurter.dev/v2/rate/USD/VND', { signal: controller.signal })
      if (!response.ok) throw new Error(`Exchange-rate service returned ${response.status}.`)
      const payload = await response.json() as { date?: string; base?: string; quote?: string; rate?: number }
      const rate = Number(payload.rate)
      if (payload.base !== 'USD' || payload.quote !== 'VND' || !Number.isFinite(rate) || rate <= 0) throw new Error('Exchange-rate service returned an invalid USD/VND quote.')
      const fetchedAt = now()
      const rateDate = String(payload.date ?? fetchedAt.slice(0, 10))
      this.db.prepare(`INSERT INTO accounting_fx_quotes(base_currency, quote_currency, rate, rate_date, fetched_at) VALUES ('USD','VND',?,?,?)
        ON CONFLICT(base_currency,quote_currency) DO UPDATE SET rate=excluded.rate, rate_date=excluded.rate_date, fetched_at=excluded.fetched_at`).run(String(rate), rateDate, fetchedAt)
      return { baseCurrency: 'USD', quoteCurrency: 'VND', rate: String(rate), rateDate, fetchedAt, source: 'Frankfurter', stale: false }
    } catch (error) {
      if (cachedQuote) return { ...cachedQuote, stale: true }
      throw new Error(`Could not load the latest USD/VND reference rate: ${error instanceof Error ? error.message : 'network unavailable'}`)
    } finally {
      clearTimeout(timeout)
    }
  }

  saveAccount(input: AccountingAccountInput): MoneyAccount {
    if (!input.name.trim()) throw new Error('Account name is required.')
    this.book(input.bookId)
    const currency = input.currency.trim().toUpperCase()
    if (!/^[A-Z0-9]{2,10}$/.test(currency)) throw new Error('Use a valid currency code.')
    const existing = input.id ? this.db.prepare('SELECT * FROM accounting_accounts WHERE id = ?').get(input.id) as SqlRow | undefined : undefined
    const timestamp = now()
    const account: MoneyAccount = { id: input.id ?? randomUUID(), bookId: input.bookId, name: input.name.trim(), kind: input.kind, currency, archived: existing ? boolean(existing.archived) : false, revision: Number(existing?.revision ?? 0) + 1, createdAt: String(existing?.created_at ?? timestamp), updatedAt: timestamp }
    return this.transaction(() => {
      this.db.prepare(`INSERT INTO accounting_accounts(id, book_id, name, kind, currency, archived, revision, origin_device_id, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET book_id=excluded.book_id, name=excluded.name, kind=excluded.kind, currency=excluded.currency, archived=excluded.archived, revision=excluded.revision, origin_device_id=excluded.origin_device_id, updated_at=excluded.updated_at`)
        .run(account.id, account.bookId, account.name, account.kind, account.currency, account.archived ? 1 : 0, account.revision, this.deviceId, account.createdAt, account.updatedAt)
      this.emit('account', account.id, existing ? 'update' : 'create', account as unknown as Record<string, unknown>)
      return account
    })
  }

  archiveAccount(id: string): void {
    const account = this.account(id)
    this.transaction(() => {
      const timestamp = now()
      this.db.prepare('UPDATE accounting_accounts SET archived = 1, revision = revision + 1, origin_device_id = ?, updated_at = ? WHERE id = ?').run(this.deviceId, timestamp, id)
      this.emit('account', id, 'archive', { ...account, archived: true, revision: account.revision + 1, updatedAt: timestamp })
    })
  }

  saveCategory(input: AccountingCategoryInput): AccountingCategory {
    if (!input.name.trim()) throw new Error('Category name is required.')
    this.book(input.bookId)
    if (!['income', 'expense'].includes(input.kind)) throw new Error('Custom categories must be income or expense categories.')
    const existing = input.id ? this.db.prepare('SELECT * FROM accounting_categories WHERE id = ?').get(input.id) as SqlRow | undefined : undefined
    if (existing?.system_key) throw new Error('System categories cannot be edited.')
    const timestamp = now()
    const category: AccountingCategory = { id: input.id ?? randomUUID(), bookId: input.bookId, name: input.name.trim(), kind: input.kind, archived: existing ? boolean(existing.archived) : false, revision: Number(existing?.revision ?? 0) + 1, createdAt: String(existing?.created_at ?? timestamp), updatedAt: timestamp }
    return this.transaction(() => {
      this.db.prepare(`INSERT INTO accounting_categories(id, book_id, name, kind, system_key, archived, revision, origin_device_id, created_at, updated_at)
        VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET book_id=excluded.book_id, name=excluded.name, kind=excluded.kind, archived=excluded.archived, revision=excluded.revision, origin_device_id=excluded.origin_device_id, updated_at=excluded.updated_at`)
        .run(category.id, category.bookId, category.name, category.kind, category.archived ? 1 : 0, category.revision, this.deviceId, category.createdAt, category.updatedAt)
      this.emit('category', category.id, existing ? 'update' : 'create', category as unknown as Record<string, unknown>)
      return category
    })
  }

  archiveCategory(id: string): void {
    const category = this.category(id)
    if (category.systemKey) throw new Error('System categories cannot be archived.')
    this.transaction(() => {
      const timestamp = now()
      this.db.prepare('UPDATE accounting_categories SET archived = 1, revision = revision + 1, origin_device_id = ?, updated_at = ? WHERE id = ?').run(this.deviceId, timestamp, id)
      this.emit('category', id, 'archive', { ...category, archived: true, revision: category.revision + 1, updatedAt: timestamp })
    })
  }

  saveBudget(input: AccountingBudgetInput): MonthlyBudget {
    if (!/^\d{4}-\d{2}$/.test(input.month)) throw new Error('Budget month must use YYYY-MM.')
    const book = this.book(input.bookId)
    const category = this.category(input.categoryId)
    if (category.bookId !== book.id || category.kind !== 'expense') throw new Error('Choose an expense category from this book.')
    const limitBase = parseAccountingAmount(input.limit, book.baseCurrency)
    const existingById = input.id ? this.db.prepare('SELECT * FROM accounting_budgets WHERE id=?').get(input.id) as SqlRow | undefined : undefined
    if (input.id && !existingById) throw new Error('Monthly budget not found.')
    const duplicate = this.db.prepare('SELECT * FROM accounting_budgets WHERE book_id=? AND category_id=? AND month=? AND id!=?').get(book.id, category.id, input.month, input.id ?? '') as SqlRow | undefined
    if (duplicate) throw new Error('That category already has a budget for this month.')
    const existing = existingById ?? this.db.prepare('SELECT * FROM accounting_budgets WHERE book_id = ? AND category_id = ? AND month = ?').get(book.id, category.id, input.month) as SqlRow | undefined
    const timestamp = now()
    const id = input.id ?? String(existing?.id ?? randomUUID())
    this.transaction(() => {
      if (existingById) {
        this.db.prepare('UPDATE accounting_budgets SET book_id=?,category_id=?,month=?,limit_base=?,revision=?,origin_device_id=?,updated_at=? WHERE id=?')
          .run(book.id, category.id, input.month, limitBase, Number(existingById.revision ?? 0) + 1, this.deviceId, timestamp, id)
      } else {
        this.db.prepare(`INSERT INTO accounting_budgets(id, book_id, category_id, month, limit_base, revision, origin_device_id, created_at, updated_at)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
          ON CONFLICT(book_id, category_id, month) DO UPDATE SET limit_base=excluded.limit_base, revision=excluded.revision, origin_device_id=excluded.origin_device_id, updated_at=excluded.updated_at`)
          .run(id, book.id, category.id, input.month, limitBase, Number(existing?.revision ?? 0) + 1, this.deviceId, String(existing?.created_at ?? timestamp), timestamp)
      }
      const row = this.db.prepare('SELECT * FROM accounting_budgets WHERE book_id = ? AND category_id = ? AND month = ?').get(book.id, category.id, input.month) as SqlRow
      this.emit('budget', String(row.id), existing ? 'update' : 'create', this.mapBudget(row) as unknown as Record<string, unknown>)
    })
    return this.dashboard(book.id, input.month).budgets.find((item) => item.categoryId === category.id)!
  }

  deleteBudget(id: string): void {
    const row = this.db.prepare('SELECT * FROM accounting_budgets WHERE id=?').get(id) as SqlRow | undefined
    if (!row) throw new Error('Monthly budget not found.')
    this.transaction(() => {
      this.db.prepare('DELETE FROM accounting_budgets WHERE id=?').run(id)
      this.emit('budget', id, 'delete', { id, revision: Number(row.revision ?? 1) + 1, deletedAt: now() })
    })
  }

  private budgetGoals(includeArchived = false): AccountingBudgetGoal[] {
    const rows = this.db.prepare(`SELECT * FROM accounting_budget_goals ${includeArchived ? '' : 'WHERE archived=0'} ORDER BY priority,name`).all() as SqlRow[]
    return rows.map((row) => this.mapBudgetGoal(row))
  }

  private budgetGoalProfitPool(month: string): number {
    const start = new Date(`${month}-01T00:00:00+07:00`)
    if (!Number.isFinite(start.getTime())) throw new Error('Budget Goal month must use YYYY-MM.')
    const end = new Date(start)
    end.setUTCMonth(end.getUTCMonth() + 1)
    return Math.max(0, this.periodTotals(BUSINESS_BOOK_ID, start.toISOString(), end.toISOString()).netProfit)
  }

  private cachedUsdVndRate(): number | undefined {
    const row = this.db.prepare("SELECT rate FROM accounting_fx_quotes WHERE base_currency='USD' AND quote_currency='VND'").get() as { rate?: string } | undefined
    const rate = Number(row?.rate)
    return Number.isFinite(rate) && rate > 0 ? rate : undefined
  }

  private budgetGoalFromSourceBase(sourceMinor: number, currency: AccountingBudgetGoal['currency']): number {
    if (currency === 'USD') return Math.max(0, Math.round(sourceMinor))
    const rate = this.cachedUsdVndRate()
    if (!rate) throw new Error('Load the USD/VND rate before allocating VND Budget Goals.')
    return Math.max(0, Math.round(sourceMinor / 100 * rate))
  }

  private budgetGoalToSourceBase(goalMinor: number, currency: AccountingBudgetGoal['currency']): number {
    if (currency === 'USD') return Math.max(0, Math.round(goalMinor))
    const rate = this.cachedUsdVndRate()
    if (!rate) throw new Error('Load the USD/VND rate before allocating VND Budget Goals.')
    return Math.max(0, Math.round(goalMinor / rate * 100))
  }

  private budgetGoalPool(month: string): AccountingDashboard['budgetGoalPool'] {
    const profitPoolMinor = this.budgetGoalProfitPool(month)
    const allocatedMinor = this.budgetGoals(true)
      .filter((goal) => goal.lastAllocationMonth === month)
      .reduce((sum, goal) => sum + goal.lastAllocationSourceBaseMinor, 0)
    return { sourceCurrency: 'USD', profitPoolMinor, allocatedMinor, remainingMinor: Math.max(0, profitPoolMinor - allocatedMinor) }
  }

  saveBudgetGoal(input: AccountingBudgetGoalInput): AccountingBudgetGoal {
    const name = input.name.trim()
    if (!name) throw new Error('Budget Goal name is required.')
    if (!['refill', 'accumulate'].includes(input.mode)) throw new Error('Choose Refill or Accumulate.')
    if (!['fixed', 'percent', 'remainder'].includes(input.allocationType)) throw new Error('Choose a valid allocation rule.')
    const currency = input.currency === 'USD' ? 'USD' : 'VND'
    const targetMinor = parseNonNegativeAmount(input.target, currency)
    const percentBasisPoints = Math.max(0, Math.min(10_000, Math.round(Number(input.percent || 0) * 100)))
    const capValue = parseNonNegativeAmount(input.cap, currency)
    const capMinor = capValue > 0 ? capValue : undefined
    const allocationType = input.mode === 'refill' ? 'fixed' : input.allocationType
    if ((input.mode === 'refill' || allocationType === 'fixed') && targetMinor <= 0) throw new Error('Add a refill target or fixed monthly amount.')
    if (allocationType === 'percent' && percentBasisPoints <= 0) throw new Error('Add a profit percentage greater than zero.')
    const id = input.id ?? randomUUID()
    const prerequisiteGoalId = String(input.prerequisiteGoalId ?? '').trim() || undefined
    if (prerequisiteGoalId === id) throw new Error('A Budget Goal cannot depend on itself.')
    if (prerequisiteGoalId && !this.db.prepare('SELECT 1 FROM accounting_budget_goals WHERE id=? AND archived=0').get(prerequisiteGoalId)) throw new Error('Choose an active prerequisite Budget Goal.')
    const destinationAccountId = String(input.destinationAccountId ?? '').trim() || undefined
    if (destinationAccountId) this.account(destinationAccountId)
    const existing = this.db.prepare('SELECT * FROM accounting_budget_goals WHERE id=?').get(id) as SqlRow | undefined
    if (existing && Number(existing.balance_minor ?? 0) > 0 && String(existing.currency) !== currency) throw new Error('Move this bucket balance to another bucket before changing its currency.')
    const timestamp = now()
    this.transaction(() => {
      this.db.prepare(`INSERT INTO accounting_budget_goals
        (id,name,mode,allocation_type,currency,target_minor,percent_basis_points,cap_minor,balance_minor,priority,prerequisite_goal_id,destination_account_id,enabled,archived,last_allocation_month,last_allocation_minor,last_allocation_source_base_minor,revision,origin_device_id,created_at,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET name=excluded.name,mode=excluded.mode,allocation_type=excluded.allocation_type,currency=excluded.currency,target_minor=excluded.target_minor,percent_basis_points=excluded.percent_basis_points,cap_minor=excluded.cap_minor,priority=excluded.priority,prerequisite_goal_id=excluded.prerequisite_goal_id,destination_account_id=excluded.destination_account_id,enabled=excluded.enabled,archived=0,revision=excluded.revision,origin_device_id=excluded.origin_device_id,updated_at=excluded.updated_at`)
        .run(id, name, input.mode, allocationType, currency, targetMinor, percentBasisPoints, capMinor ?? null, Number(existing?.balance_minor ?? 0), Math.max(1, Math.round(Number(input.priority) || 100)), prerequisiteGoalId ?? null, destinationAccountId ?? null, input.enabled ? 1 : 0, 0, existing?.last_allocation_month ? String(existing.last_allocation_month) : null, Number(existing?.last_allocation_minor ?? 0), Number(existing?.last_allocation_source_base_minor ?? 0), Number(existing?.revision ?? 0) + 1, this.deviceId, String(existing?.created_at ?? timestamp), timestamp)
      this.db.prepare("UPDATE accounting_budget_funding_actions SET destination_account_id=?,revision=revision+1,origin_device_id=?,updated_at=? WHERE budget_goal_id=? AND status='pending'")
        .run(destinationAccountId ?? null, this.deviceId, timestamp, id)
      const saved = this.mapBudgetGoal(this.db.prepare('SELECT * FROM accounting_budget_goals WHERE id=?').get(id) as SqlRow)
      this.emit('budget_goal', id, existing ? 'update' : 'create', saved as unknown as Record<string, unknown>)
    })
    return this.mapBudgetGoal(this.db.prepare('SELECT * FROM accounting_budget_goals WHERE id=?').get(id) as SqlRow)
  }

  archiveBudgetGoal(id: string): void {
    const row = this.db.prepare('SELECT * FROM accounting_budget_goals WHERE id=? AND archived=0').get(id) as SqlRow | undefined
    if (!row) throw new Error('Budget Goal not found.')
    const current = this.mapBudgetGoal(row)
    if (current.balanceMinor > 0) throw new Error('Move this bucket balance elsewhere in Bucket Ledger before archiving it.')
    const timestamp = now()
    this.transaction(() => {
      this.db.prepare('UPDATE accounting_budget_goals SET archived=1,enabled=0,revision=revision+1,origin_device_id=?,updated_at=? WHERE id=?').run(this.deviceId, timestamp, id)
      this.emit('budget_goal', id, 'archive', { ...current, archived: true, enabled: false, revision: current.revision + 1, updatedAt: timestamp })
    })
  }

  allocateBudgetGoals(month: string): AccountingBudgetGoalAllocationResult {
    if (!/^\d{4}-\d{2}$/.test(month)) throw new Error('Budget Goal month must use YYYY-MM.')
    const currentMonth = new Date(Date.now() + 7 * 60 * 60_000).toISOString().slice(0, 7)
    if (month >= currentMonth) throw new Error('Budget Goals allocate only after the month has closed.')
    const pool = this.budgetGoalPool(month)
    let availableSource = pool.remainingMinor
    let newlyAllocatedMinor = 0
    this.transaction(() => {
      const goals = this.budgetGoals().filter((goal) => goal.enabled)
      const goalById = new Map(goals.map((goal) => [goal.id, goal]))
      for (const goal of goals) {
        if (availableSource <= 0) break
        const prerequisite = goal.prerequisiteGoalId ? goalById.get(goal.prerequisiteGoalId) : undefined
        if (goal.prerequisiteGoalId && (!prerequisite || prerequisite.capMinor === undefined || prerequisite.balanceMinor < prerequisite.capMinor)) continue
        const priorGoalAllocation = goal.lastAllocationMonth === month ? goal.lastAllocationMinor : 0
        let desiredMinor = 0
        if (goal.mode === 'refill') desiredMinor = Math.max(0, goal.targetMinor - goal.balanceMinor)
        else if (goal.allocationType === 'fixed') desiredMinor = Math.max(0, goal.targetMinor - priorGoalAllocation)
        else if (goal.allocationType === 'percent') {
          const profitInGoalCurrency = this.budgetGoalFromSourceBase(pool.profitPoolMinor, goal.currency)
          desiredMinor = Math.max(0, Math.round(profitInGoalCurrency * goal.percentBasisPoints / 10_000) - priorGoalAllocation)
        } else desiredMinor = this.budgetGoalFromSourceBase(availableSource, goal.currency)
        if (goal.capMinor !== undefined) desiredMinor = Math.min(desiredMinor, Math.max(0, goal.capMinor - goal.balanceMinor))
        if (desiredMinor <= 0) continue
        const desiredSource = this.budgetGoalToSourceBase(desiredMinor, goal.currency)
        const sourceBaseMinor = Math.min(availableSource, desiredSource)
        const amountMinor = Math.min(desiredMinor, this.budgetGoalFromSourceBase(sourceBaseMinor, goal.currency))
        if (amountMinor <= 0 || sourceBaseMinor <= 0) continue
        const timestamp = now()
        const updated: AccountingBudgetGoal = {
          ...goal,
          balanceMinor: goal.balanceMinor + amountMinor,
          lastAllocationMonth: month,
          lastAllocationMinor: priorGoalAllocation + amountMinor,
          lastAllocationSourceBaseMinor: (goal.lastAllocationMonth === month ? goal.lastAllocationSourceBaseMinor : 0) + sourceBaseMinor,
          revision: goal.revision + 1,
          updatedAt: timestamp
        }
        this.db.prepare(`UPDATE accounting_budget_goals SET balance_minor=?,last_allocation_month=?,last_allocation_minor=?,last_allocation_source_base_minor=?,revision=?,origin_device_id=?,updated_at=? WHERE id=?`)
          .run(updated.balanceMinor, month, updated.lastAllocationMinor, updated.lastAllocationSourceBaseMinor, updated.revision, this.deviceId, timestamp, goal.id)
        goalById.set(goal.id, updated)
        const entry: AccountingBudgetBucketEntry = { id: randomUUID(), month, kind: 'month_end_allocation', destinationGoalId: goal.id, amountMinor, currency: goal.currency, sourceBaseMinor, note: `${month} profit allocation`, createdAt: timestamp }
        this.db.prepare(`INSERT INTO accounting_budget_bucket_ledger(id,month,kind,source_goal_id,destination_goal_id,amount_minor,currency,source_base_minor,note,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)`)
          .run(entry.id, entry.month, entry.kind, null, goal.id, entry.amountMinor, entry.currency, entry.sourceBaseMinor, entry.note, entry.createdAt)
        const fundingAction: AccountingBudgetFundingAction = {
          id: randomUUID(),
          month,
          budgetGoalId: goal.id,
          destinationAccountId: goal.destinationAccountId,
          amountMinor,
          currency: goal.currency,
          sourceBaseMinor,
          status: 'pending',
          revision: 1,
          createdAt: timestamp,
          updatedAt: timestamp
        }
        this.db.prepare(`INSERT INTO accounting_budget_funding_actions(id,month,budget_goal_id,destination_account_id,amount_minor,currency,source_base_minor,status,journal_entry_id,funded_at,revision,origin_device_id,created_at,updated_at)
          VALUES (?,?,?,?,?,?,?,'pending',NULL,NULL,1,?,?,?)`)
          .run(fundingAction.id, fundingAction.month, fundingAction.budgetGoalId, fundingAction.destinationAccountId ?? null, fundingAction.amountMinor, fundingAction.currency, fundingAction.sourceBaseMinor, this.deviceId, fundingAction.createdAt, fundingAction.updatedAt)
        this.emit('budget_goal', goal.id, 'allocate', updated as unknown as Record<string, unknown>)
        this.emit('budget_bucket_entry', entry.id, 'create', entry as unknown as Record<string, unknown>)
        this.emit('budget_funding_action', fundingAction.id, 'create', fundingAction as unknown as Record<string, unknown>)
        availableSource -= sourceBaseMinor
        newlyAllocatedMinor += sourceBaseMinor
      }
    })
    return {
      month,
      sourceCurrency: 'USD',
      profitPoolMinor: pool.profitPoolMinor,
      alreadyAllocatedMinor: pool.allocatedMinor,
      newlyAllocatedMinor,
      remainingMinor: Math.max(0, availableSource),
      goals: this.budgetGoals()
    }
  }

  moveBudgetGoalFunds(input: AccountingBudgetBucketTransferInput): AccountingBudgetBucketEntry {
    if (input.sourceGoalId === input.destinationGoalId) throw new Error('Choose two different buckets.')
    const sourceRow = this.db.prepare('SELECT * FROM accounting_budget_goals WHERE id=? AND archived=0').get(input.sourceGoalId) as SqlRow | undefined
    const destinationRow = this.db.prepare('SELECT * FROM accounting_budget_goals WHERE id=? AND archived=0').get(input.destinationGoalId) as SqlRow | undefined
    if (!sourceRow || !destinationRow) throw new Error('Choose two active buckets.')
    const source = this.mapBudgetGoal(sourceRow)
    const destination = this.mapBudgetGoal(destinationRow)
    if (source.currency !== destination.currency) throw new Error('Move funds between buckets using the same currency.')
    const amountMinor = parseAccountingAmount(input.amount, source.currency)
    if (amountMinor > source.balanceMinor) throw new Error('The source bucket does not have enough funds.')
    if (destination.capMinor !== undefined && destination.balanceMinor + amountMinor > destination.capMinor) throw new Error(`${destination.name} would exceed its cap.`)
    const timestamp = now()
    const month = new Date(Date.now() + 7 * 60 * 60_000).toISOString().slice(0, 7)
    const entry: AccountingBudgetBucketEntry = { id: randomUUID(), month, kind: 'transfer', sourceGoalId: source.id, destinationGoalId: destination.id, amountMinor, currency: source.currency, sourceBaseMinor: this.budgetGoalToSourceBase(amountMinor, source.currency), note: input.note?.trim() || `Moved from ${source.name} to ${destination.name}`, createdAt: timestamp }
    this.transaction(() => {
      for (const [goal, balance] of [[source, source.balanceMinor - amountMinor], [destination, destination.balanceMinor + amountMinor]] as const) {
        const updated = { ...goal, balanceMinor: balance, revision: goal.revision + 1, updatedAt: timestamp }
        this.db.prepare('UPDATE accounting_budget_goals SET balance_minor=?,revision=?,origin_device_id=?,updated_at=? WHERE id=?').run(balance, updated.revision, this.deviceId, timestamp, goal.id)
        this.emit('budget_goal', goal.id, 'transfer', updated as unknown as Record<string, unknown>)
      }
      this.db.prepare(`INSERT INTO accounting_budget_bucket_ledger(id,month,kind,source_goal_id,destination_goal_id,amount_minor,currency,source_base_minor,note,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)`)
        .run(entry.id, entry.month, entry.kind, entry.sourceGoalId ?? null, entry.destinationGoalId ?? null, entry.amountMinor, entry.currency, entry.sourceBaseMinor, entry.note, entry.createdAt)
      this.emit('budget_bucket_entry', entry.id, 'create', entry as unknown as Record<string, unknown>)
    })
    return entry
  }

  fundBudgetGoal(input: AccountingBudgetFundingInput): AccountingBudgetFundingAction {
    const row = this.db.prepare("SELECT * FROM accounting_budget_funding_actions WHERE id=? AND status='pending'").get(input.id) as SqlRow | undefined
    if (!row) throw new Error('That funding action is no longer pending.')
    const action = this.mapBudgetFundingAction(row)
    const goalRow = this.db.prepare('SELECT * FROM accounting_budget_goals WHERE id=? AND archived=0').get(action.budgetGoalId) as SqlRow | undefined
    if (!goalRow) throw new Error('Budget Goal not found.')
    const goal = this.mapBudgetGoal(goalRow)
    const destination = this.account(action.destinationAccountId)
    const source = this.account(input.sourceAccountId)
    const occurredAt = new Date(input.occurredAt)
    if (!Number.isFinite(occurredAt.getTime())) throw new Error('Choose a valid funding date.')
    let journalEntryId: string | undefined
    if (source.id !== destination.id) {
      if (!input.sourceAmount?.trim() || !input.destinationAmount?.trim()) throw new Error('Enter the actual sent and received amounts.')
      const transactionId = `budget_funding_${action.id}`
      const posted = this.post({
        id: transactionId,
        kind: 'transfer',
        bookId: source.bookId,
        occurredAt: occurredAt.toISOString(),
        description: `Fund ${goal.name} · ${action.month}`,
        status: 'posted',
        sourceAccountId: source.id,
        destinationAccountId: destination.id,
        amount: input.sourceAmount,
        destinationAmount: input.destinationAmount,
        feeAmount: input.feeAmount,
        sourceRateToBase: input.sourceRateToBase,
        destinationRateToBase: input.destinationRateToBase,
        rateAsOf: occurredAt.toISOString()
      })
      journalEntryId = Array.isArray(posted) ? posted[0]?.id : posted.id
    }
    const timestamp = now()
    const updated = { ...action, status: 'funded' as const, journalEntryId, fundedAt: timestamp, revision: action.revision + 1, updatedAt: timestamp }
    this.transaction(() => {
      this.db.prepare("UPDATE accounting_budget_funding_actions SET status='funded',journal_entry_id=?,funded_at=?,revision=?,origin_device_id=?,updated_at=? WHERE id=?")
        .run(journalEntryId ?? null, timestamp, updated.revision, this.deviceId, timestamp, action.id)
      this.emit('budget_funding_action', action.id, 'fund', updated as unknown as Record<string, unknown>)
    })
    return updated
  }

  saveMetricMapping(input: AccountingMetricMapping): AccountingMetricMapping {
    if (!this.appDatabase.get('metrics', input.metricId)) throw new Error('The selected KPI no longer exists.')
    this.book(input.bookId)
    const timestamp = now()
    const existing = this.db.prepare('SELECT * FROM accounting_metric_mappings WHERE id = ?').get(input.id) as SqlRow | undefined
    this.transaction(() => {
      this.db.prepare(`INSERT INTO accounting_metric_mappings(id, book_id, metric_id, source, enabled, revision, origin_device_id, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET book_id=excluded.book_id, metric_id=excluded.metric_id, source=excluded.source, enabled=excluded.enabled, revision=excluded.revision, origin_device_id=excluded.origin_device_id, updated_at=excluded.updated_at`)
        .run(input.id, input.bookId, input.metricId, input.source, input.enabled ? 1 : 0, Number(existing?.revision ?? 0) + 1, this.deviceId, String(existing?.created_at ?? timestamp), timestamp)
      const saved = this.db.prepare('SELECT * FROM accounting_metric_mappings WHERE id=?').get(input.id) as SqlRow
      this.emit('metric_mapping', input.id, existing ? 'update' : 'create', {
        ...input, revision: Number(saved.revision), createdAt: String(saved.created_at), updatedAt: String(saved.updated_at)
      })
    })
    return input
  }

  private periodTotals(bookId: string, start: string, end: string): { grossIncome: number; expenses: number; netProfit: number; cashReceived: number } {
    const rows = this.db.prepare(`SELECT c.kind, c.system_key, e.kind AS entry_kind, l.debit_base, l.credit_base, l.account_id
      FROM accounting_lines l JOIN accounting_entries e ON e.id=l.entry_id
      LEFT JOIN accounting_categories c ON c.id=l.category_id
      WHERE e.book_id=? AND e.status!='draft' AND e.occurred_at>=? AND e.occurred_at<?`).all(bookId, start, end) as SqlRow[]
    const grossIncome = rows.filter((row) => row.kind === 'income').reduce((sum, row) => sum + Number(row.credit_base) - Number(row.debit_base), 0)
    const operatingExpenses = rows.filter((row) => row.kind === 'expense').reduce((sum, row) => sum + Number(row.debit_base) - Number(row.credit_base), 0)
    const fxNet = rows.filter((row) => row.kind === 'fx').reduce((sum, row) => sum + Number(row.credit_base) - Number(row.debit_base), 0)
    const expenses = operatingExpenses + Math.max(0, -fxNet)
    const cashReceived = rows.filter((row) => row.account_id && row.entry_kind === 'income').reduce((sum, row) => sum + Math.max(0, Number(row.debit_base) - Number(row.credit_base)), 0)
    return { grossIncome, expenses, netProfit: grossIncome - operatingExpenses + fxNet, cashReceived }
  }

  private businessDailyTotals(): Map<string, { grossIncome: number; expenses: number; netProfit: number; cashReceived: number }> {
    const rows = this.db.prepare(`SELECT strftime('%Y-%m-%d', e.occurred_at, '+7 hours') AS day,
      c.kind, e.kind AS entry_kind, l.debit_base, l.credit_base, l.account_id
      FROM accounting_lines l JOIN accounting_entries e ON e.id=l.entry_id
      LEFT JOIN accounting_categories c ON c.id=l.category_id
      WHERE e.book_id=? AND e.status!='draft'`).all(BUSINESS_BOOK_ID) as SqlRow[]
    const byDay = new Map<string, { grossIncome: number; operatingExpenses: number; fxNet: number; cashReceived: number }>()
    for (const row of rows) {
      if (row.kind !== 'income' && row.kind !== 'expense' && row.kind !== 'fx' && row.entry_kind !== 'income') continue
      const day = String(row.day ?? '')
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) continue
      const totals = byDay.get(day) ?? { grossIncome: 0, operatingExpenses: 0, fxNet: 0, cashReceived: 0 }
      const credit = Number(row.credit_base) - Number(row.debit_base)
      if (row.kind === 'income') totals.grossIncome += credit
      if (row.kind === 'expense') totals.operatingExpenses -= credit
      if (row.kind === 'fx') totals.fxNet += credit
      if (row.account_id && row.entry_kind === 'income') totals.cashReceived += Math.max(0, -credit)
      byDay.set(day, totals)
    }
    return new Map([...byDay].map(([day, totals]) => [day, {
      grossIncome: totals.grossIncome,
      expenses: totals.operatingExpenses + Math.max(0, -totals.fxNet),
      netProfit: totals.grossIncome - totals.operatingExpenses + totals.fxNet,
      cashReceived: totals.cashReceived
    }]))
  }

  invalidateMotivation(): void {
    this.motivationCache = undefined
  }

  motivationSummary(refresh = false): AccountingMotivationSummary {
    const timestamp = Date.now()
    if (!refresh && this.motivationCache && this.motivationCache.expiresAt > timestamp) return this.motivationCache.value
    const book = this.book(BUSINESS_BOOK_ID)
    const accounts = this.db.prepare('SELECT id, currency FROM accounting_accounts WHERE book_id=? AND archived=0').all(book.id) as SqlRow[]
    const currentBalanceMinor = accounts.reduce((sum, account) => {
      const balance = this.db.prepare(`SELECT COALESCE(SUM(l.native_amount),0) AS native, COALESCE(SUM(l.debit_base-l.credit_base),0) AS base
        FROM accounting_lines l JOIN accounting_entries e ON e.id=l.entry_id
        WHERE l.account_id=? AND e.status!='draft'`).get(String(account.id)) as { native: number; base: number }
      if (String(account.currency) === book.baseCurrency) return sum + Number(balance.native)
      const rate = this.db.prepare('SELECT rate_to_base FROM accounting_exchange_rates WHERE book_id=? AND currency=? ORDER BY as_of DESC LIMIT 1')
        .get(book.id, String(account.currency)) as { rate_to_base?: string } | undefined
      return sum + (rate?.rate_to_base
        ? baseFromNative(Number(balance.native), String(account.currency), book.baseCurrency, rate.rate_to_base)
        : Number(balance.base))
    }, 0)
    const monthlyRows = this.db.prepare(`SELECT strftime('%Y-%m', datetime(e.occurred_at, '+7 hours')) AS month,
      SUM(CASE WHEN c.kind='income' THEN l.credit_base-l.debit_base ELSE 0 END) AS revenue,
      SUM(CASE
        WHEN c.kind='income' THEN l.credit_base-l.debit_base
        WHEN c.kind='expense' THEN l.credit_base-l.debit_base
        WHEN c.kind='fx' THEN l.credit_base-l.debit_base
        ELSE 0 END) AS net_profit
      FROM accounting_lines l
      JOIN accounting_entries e ON e.id=l.entry_id
      LEFT JOIN accounting_categories c ON c.id=l.category_id
      WHERE e.book_id=? AND e.status!='draft'
      GROUP BY strftime('%Y-%m', datetime(e.occurred_at, '+7 hours'))
      HAVING SUM(CASE WHEN c.kind IN ('income','expense','fx') THEN 1 ELSE 0 END) > 0
      ORDER BY month`).all(book.id) as Array<{ month: string; revenue: number; net_profit: number }>
    const opening = this.db.prepare(`SELECT COALESCE(SUM(l.credit_base-l.debit_base),0) AS total
      FROM accounting_lines l
      JOIN accounting_entries e ON e.id=l.entry_id
      JOIN accounting_categories c ON c.id=l.category_id
      WHERE e.book_id=? AND e.status!='draft' AND c.system_key='opening_equity'`).get(book.id) as { total: number }
    const currentMonth = new Date(timestamp + 7 * 60 * 60 * 1000).toISOString().slice(0, 7)
    const cumulativeNetProfitMinor = monthlyRows.reduce((sum, row) => sum + Number(row.net_profit), 0)
    const currentMonthRevenueMinor = Number(monthlyRows.find((row) => row.month === currentMonth)?.revenue ?? 0)
    const currentMonthNetProfitMinor = Number(monthlyRows.find((row) => row.month === currentMonth)?.net_profit ?? 0)
    const averageMonthlyRevenueMinor = monthlyRows.length
      ? Math.round(monthlyRows.reduce((sum, row) => sum + Number(row.revenue), 0) / monthlyRows.length)
      : 0
    const value: AccountingMotivationSummary = {
      bookId: book.id,
      bookName: book.name,
      currency: book.baseCurrency,
      startingBalanceMinor: Number(opening.total),
      currentBalanceMinor,
      cumulativeNetProfitMinor,
      currentMonthRevenueMinor,
      currentMonthNetProfitMinor,
      averageMonthlyRevenueMinor,
      rewardAllowanceMinor: Math.max(0, Math.round(cumulativeNetProfitMinor * 0.05)),
      recordedMonths: monthlyRows.length,
      monthlyRevenue: monthlyRows.map((row) => ({ month: row.month, revenueMinor: Number(row.revenue) })),
      generatedAt: new Date(timestamp).toISOString()
    }
    this.motivationCache = { expiresAt: timestamp + 30_000, value }
    return value
  }

  closeWeek(input: AccountingWeeklyCloseInput): void {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(input.weekStart)) throw new Error('Week start must use YYYY-MM-DD.')
    const book = this.book(input.bookId)
    const startDate = new Date(`${input.weekStart}T00:00:00+07:00`)
    const endDate = new Date(startDate)
    endDate.setDate(endDate.getDate() + 7)
    const totals = this.periodTotals(book.id, startDate.toISOString(), endDate.toISOString())
    const weekEnd = new Date(endDate.getTime() - 1).toISOString().slice(0, 10)
    const id = `accounting_close:${book.id}:${input.weekStart}`
    const timestamp = now()
    this.transaction(() => {
      const existing = this.db.prepare('SELECT revision FROM accounting_weekly_closes WHERE id = ?').get(id) as { revision?: number } | undefined
      this.db.prepare(`INSERT INTO accounting_weekly_closes(id, book_id, week_start, week_end, totals_json, closed_at, origin_device_id, revision)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET week_end=excluded.week_end, totals_json=excluded.totals_json, closed_at=excluded.closed_at, origin_device_id=excluded.origin_device_id, revision=excluded.revision`)
        .run(id, book.id, input.weekStart, weekEnd, JSON.stringify(totals), timestamp, this.deviceId, Number(existing?.revision ?? 0) + 1)
      this.emit('weekly_close', id, existing ? 'update' : 'create', { id, bookId: book.id, weekStart: input.weekStart, weekEnd, totals, closedAt: timestamp, revision: Number(existing?.revision ?? 0) + 1 })
    })
    const mappings = this.db.prepare('SELECT * FROM accounting_metric_mappings WHERE book_id = ? AND enabled = 1').all(book.id) as SqlRow[]
    for (const mapping of mappings) {
      const source = String(mapping.source)
      const minor = source === 'gross_income' ? totals.grossIncome : source === 'cash_received' ? totals.cashReceived : totals.netProfit
      this.appDatabase.logObservation({ id: `accounting:${String(mapping.id)}:${input.weekStart}`, metricId: String(mapping.metric_id), date: weekEnd, numericValue: minor / 10 ** currencyScale(book.baseCurrency), booleanValue: null, source: 'accounting_weekly_close' })
    }
  }

  dashboard(bookId?: string, month = new Date().toISOString().slice(0, 7)): AccountingDashboard {
    const books = (this.db.prepare('SELECT * FROM accounting_books WHERE archived=0 ORDER BY name').all() as SqlRow[]).map((row) => this.mapBook(row))
    const selectedBookId = books.some((book) => book.id === bookId) ? bookId! : books[0]?.id ?? BUSINESS_BOOK_ID
    const periodStart = new Date(`${month}-01T00:00:00+07:00`)
    if (!Number.isFinite(periodStart.getTime())) throw new Error('Invalid accounting month.')
    const periodEnd = new Date(periodStart)
    periodEnd.setMonth(periodEnd.getMonth() + 1)
    const start = periodStart.toISOString()
    const end = periodEnd.toISOString()
    const availableAccounts = (this.db.prepare('SELECT * FROM accounting_accounts WHERE archived=0 ORDER BY book_id,name').all() as SqlRow[]).map((row) => this.mapAccount(row))
    const accounts = (this.db.prepare('SELECT * FROM accounting_accounts WHERE book_id=? AND archived=0 ORDER BY name').all(selectedBookId) as SqlRow[]).map((row) => {
      const account = this.mapAccount(row)
      const balance = this.db.prepare(`SELECT COALESCE(SUM(l.native_amount),0) AS native, COALESCE(SUM(l.debit_base-l.credit_base),0) AS base
        FROM accounting_lines l JOIN accounting_entries e ON e.id=l.entry_id WHERE l.account_id=? AND e.status!='draft'`).get(account.id) as { native: number; base: number }
      const latestRate = account.currency === this.book(account.bookId).baseCurrency ? undefined : this.db.prepare('SELECT rate_to_base FROM accounting_exchange_rates WHERE book_id=? AND currency=? ORDER BY as_of DESC LIMIT 1').get(account.bookId, account.currency) as { rate_to_base?: string } | undefined
      const valuedBase = latestRate?.rate_to_base ? baseFromNative(Number(balance.native), account.currency, this.book(account.bookId).baseCurrency, latestRate.rate_to_base) : Number(balance.base)
      return { ...account, balanceMinor: Number(balance.native), baseBalanceMinor: valuedBase }
    })
    const categories = (this.db.prepare('SELECT * FROM accounting_categories WHERE book_id=? AND archived=0 ORDER BY kind,name').all(selectedBookId) as SqlRow[]).map((row) => this.mapCategory(row))
    const entryRows = this.db.prepare('SELECT * FROM accounting_entries WHERE book_id=? ORDER BY occurred_at DESC, created_at DESC LIMIT 300').all(selectedBookId) as SqlRow[]
    const entryIds = entryRows.map((row) => String(row.id))
    const linesByEntry = new Map<string, JournalLine[]>()
    if (entryIds.length) {
      const placeholders = entryIds.map(() => '?').join(',')
      const lineRows = this.db.prepare(`SELECT l.*, a.name AS account_name
        FROM accounting_lines l LEFT JOIN accounting_accounts a ON a.id=l.account_id
        WHERE l.entry_id IN (${placeholders}) ORDER BY l.rowid`).all(...entryIds) as SqlRow[]
      for (const row of lineRows) {
        const line = this.mapLine(row)
        const current = linesByEntry.get(line.entryId) ?? []
        current.push(line)
        linesByEntry.set(line.entryId, current)
      }
    }
    const entries = entryRows.map((row) => this.mapEntry(row, linesByEntry.get(String(row.id)) ?? []))
    const totals = this.periodTotals(selectedBookId, start, end)
    const day = Math.min(new Date().getDate(), new Date(periodEnd.getTime() - 1).getDate())
    const daysInMonth = new Date(periodEnd.getTime() - 1).getDate()
    const budgetRows = this.db.prepare('SELECT * FROM accounting_budgets WHERE book_id=? AND month=? ORDER BY updated_at DESC').all(selectedBookId, month) as SqlRow[]
    const budgets = budgetRows.map((row) => {
      const spent = this.db.prepare(`SELECT COALESCE(SUM(l.debit_base-l.credit_base),0) AS spent
        FROM accounting_lines l JOIN accounting_entries e ON e.id=l.entry_id
        WHERE l.category_id=? AND e.status!='draft' AND e.occurred_at>=? AND e.occurred_at<?`).get(String(row.category_id), start, end) as { spent: number }
      return this.mapBudget(row, Number(spent.spent), Math.round(Number(row.limit_base) * day / daysInMonth))
    })
    const cashBase = accounts.reduce((sum, account) => sum + Number(account.baseBalanceMinor ?? 0), 0)
    const opening = this.db.prepare(`SELECT COALESCE(SUM(l.credit_base-l.debit_base),0) AS total
      FROM accounting_lines l
      JOIN accounting_entries e ON e.id=l.entry_id
      JOIN accounting_categories c ON c.id=l.category_id
      WHERE e.book_id=? AND e.status!='draft' AND c.system_key='opening_equity'`).get(selectedBookId) as { total: number }
    const budgetRemainingBase = budgets.reduce((sum, budget) => sum + budget.remainingBase, 0)
    const budgetGoals = this.budgetGoals()
    const budgetGoalPool = this.budgetGoalPool(month)
    const budgetBucketLedger = (this.db.prepare('SELECT * FROM accounting_budget_bucket_ledger ORDER BY created_at DESC LIMIT 200').all() as SqlRow[]).map((row) => this.mapBudgetBucketEntry(row))
    const budgetFundingActions = (this.db.prepare("SELECT * FROM accounting_budget_funding_actions ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, month DESC, created_at DESC LIMIT 200").all() as SqlRow[]).map((row) => this.mapBudgetFundingAction(row))
    return {
      month, selectedBookId, books, accounts, availableAccounts, categories, entries, budgets, budgetGoals, budgetBucketLedger, budgetFundingActions, budgetGoalPool, metricMappings: this.listMetricMappings(selectedBookId),
      conflicts: (this.db.prepare("SELECT * FROM accounting_conflicts WHERE status='open' ORDER BY created_at DESC").all() as SqlRow[]).map((row) => this.mapConflict(row)),
      summary: { startingBalanceBase: Number(opening.total), cashBase, incomeBase: totals.grossIncome, expensesBase: totals.expenses, profitBase: totals.netProfit, cashReceivedBase: totals.cashReceived, budgetRemainingBase },
      sync: this.getSyncStatus()
    }
  }

  listMetricMappings(bookId: string): AccountingMetricMapping[] {
    return (this.db.prepare('SELECT * FROM accounting_metric_mappings WHERE book_id=?').all(bookId) as SqlRow[]).map((row) => ({ id: String(row.id), bookId: String(row.book_id), metricId: String(row.metric_id), source: String(row.source) as AccountingMetricMapping['source'], enabled: boolean(row.enabled) }))
  }

  /** The shared Business ledger has one writer for its derived Company metrics. */
  refreshCompanyMetrics(): void {
    if (this.appDatabase.companyOwnerId() !== this.appDatabase.companyDeviceId()
      || this.appDatabase.companyMembers().length < 2
      || !this.appDatabase.get('workspaceDatabases', 'db_metrics')) return
    const currency = this.book(BUSINESS_BOOK_ID).baseCurrency
    let changed = false
    for (const definition of BUSINESS_ACCOUNTING_METRICS) {
      if (this.appDatabase.getWorkspaceRecord('db_metrics', definition.id)) continue
      this.appDatabase.saveWorkspaceRecord('db_metrics', {
        id: definition.id, title: definition.title, status: 'Active', companyScope: 'company',
        accountingBookId: BUSINESS_BOOK_ID, accountingSource: definition.source,
        unit: currency, valueType: 'currency', direction: definition.direction,
        aggregation: 'last', inputFrequency: 'monthly', requiredForDayClose: false,
        showInTodayOutput: false, showInDailyScorecard: false
      })
      changed = true
    }
    const metricIds = new Set<string>(BUSINESS_ACCOUNTING_METRICS.map((definition) => definition.id))
    const months = new Set<string>([
      new Date(Date.now() + 7 * 3_600_000).toISOString().slice(0, 7),
      ...(this.db.prepare(`SELECT DISTINCT strftime('%Y-%m',occurred_at,'+7 hours') AS month FROM accounting_entries
        WHERE book_id=? AND status!='draft'`).all(BUSINESS_BOOK_ID) as Array<{ month: string | null }>).map((row) => row.month ?? ''),
      ...this.appDatabase.list('observations').filter((item) => item.source === 'accounting_monthly'
        && metricIds.has(String(item.metricId)) && item.contributorDeviceId === this.appDatabase.companyDeviceId())
        .map((item) => String(item.date).slice(0, 7))
    ])
    for (const month of months) {
      if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) continue
      const year = Number(month.slice(0, 4))
      const monthNumber = Number(month.slice(5, 7))
      const nextMonth = monthNumber === 12 ? `${year + 1}-01` : `${year}-${String(monthNumber + 1).padStart(2, '0')}`
      const totals = this.periodTotals(BUSINESS_BOOK_ID, new Date(`${month}-01T00:00:00+07:00`).toISOString(), new Date(`${nextMonth}-01T00:00:00+07:00`).toISOString())
      for (const definition of BUSINESS_ACCOUNTING_METRICS) {
        const metric = this.appDatabase.getWorkspaceRecord('db_metrics', definition.id)
        if (metric?.companyScope !== 'company') continue
        const id = `company_${this.appDatabase.companyDeviceId()}_${definition.id}_${month}`
        const value = totals[definition.source] / 10 ** currencyScale(currency)
        const previous = this.appDatabase.get('observations', id)
        if (previous?.numericValue === value) continue
        this.appDatabase.upsert('observations', { id, metricId: definition.id, date: `${month}-01`,
          numericValue: value, booleanValue: null, textValue: null, source: 'accounting_monthly' })
        changed = true
      }
    }
    const dailyTotals = this.businessDailyTotals()
    const previousDays = this.appDatabase.list('observations').filter((item) => item.source === 'accounting_daily'
      && metricIds.has(String(item.metricId)) && item.contributorDeviceId === this.appDatabase.companyDeviceId())
      .map((item) => String(item.date))
    for (const day of new Set([...dailyTotals.keys(), ...previousDays])) {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) continue
      const totals = dailyTotals.get(day) ?? { grossIncome: 0, expenses: 0, netProfit: 0, cashReceived: 0 }
      for (const definition of BUSINESS_ACCOUNTING_METRICS) {
        const metric = this.appDatabase.getWorkspaceRecord('db_metrics', definition.id)
        if (metric?.companyScope !== 'company') continue
        const id = `company_${this.appDatabase.companyDeviceId()}_${definition.id}_${day}`
        const value = totals[definition.source] / 10 ** currencyScale(currency)
        const previous = this.appDatabase.get('observations', id)
        if (previous?.numericValue === value && previous.source === 'accounting_daily') continue
        this.appDatabase.upsert('observations', { id, metricId: definition.id, date: day,
          numericValue: value, booleanValue: null, textValue: null, source: 'accounting_daily' })
        changed = true
      }
    }
    if (changed) this.companyMetricChanged?.()
  }

  csv(kind: 'transactions' | 'ledger' | 'balances' | 'budgets' | 'cashflow', bookId?: string): string {
    const dashboard = this.dashboard(bookId)
    let rows: unknown[][]
    if (kind === 'transactions') {
      rows = [['Date', 'Description', 'Type', 'Status', 'Amount', 'Currency'], ...dashboard.entries.map((entry) => [entry.occurredAt, entry.description, entry.kind, entry.status, entry.displayAmountMinor === undefined ? '' : formatAccountingAmount(entry.displayAmountMinor, String(entry.displayCurrency)), entry.displayCurrency ?? ''])]
    } else if (kind === 'ledger') {
      rows = [['Entry ID', 'Date', 'Description', 'Account/Category', 'Currency', 'Native amount', 'Debit base', 'Credit base'], ...dashboard.entries.flatMap((entry) => entry.lines.map((line) => [entry.id, entry.occurredAt, entry.description, line.accountId ?? line.categoryId, line.currency, line.nativeAmount, line.debitBase, line.creditBase]))]
    } else if (kind === 'balances') {
      rows = [['Account', 'Kind', 'Currency', 'Native balance', `Balance (${this.book(dashboard.selectedBookId).baseCurrency})`], ...dashboard.accounts.map((account) => [account.name, account.kind, account.currency, formatAccountingAmount(account.balanceMinor ?? 0, account.currency), formatAccountingAmount(account.baseBalanceMinor ?? 0, this.book(account.bookId).baseCurrency)])]
    } else if (kind === 'budgets') {
      rows = [['Month', 'Category', 'Limit base', 'Spent base', 'Remaining base', 'Pace base'], ...dashboard.budgets.map((budget) => [budget.month, dashboard.categories.find((category) => category.id === budget.categoryId)?.name ?? budget.categoryId, budget.limitBase, budget.spentBase, budget.remainingBase, budget.paceBase])]
    } else {
      rows = [['Date', 'Description', 'Account', 'Inflow native', 'Outflow native', 'Currency'], ...dashboard.entries.flatMap((entry) => entry.lines.filter((line) => line.accountId).map((line) => [entry.occurredAt, entry.description, dashboard.availableAccounts.find((account) => account.id === line.accountId)?.name ?? line.accountId, Math.max(0, line.nativeAmount), Math.max(0, -line.nativeAmount), line.currency]))]
    }
    return rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
  }

  exportSnapshot(): Record<string, unknown> {
    return {
      version: 1,
      exportedAt: now(),
      books: (this.db.prepare('SELECT * FROM accounting_books').all() as SqlRow[]).map((row) => this.mapBook(row)),
      accounts: (this.db.prepare('SELECT * FROM accounting_accounts').all() as SqlRow[]).map((row) => this.mapAccount(row)),
      categories: (this.db.prepare('SELECT * FROM accounting_categories').all() as SqlRow[]).map((row) => this.mapCategory(row)),
      entries: (this.db.prepare('SELECT * FROM accounting_entries').all() as SqlRow[]).map((row) => this.mapEntry(row)),
      budgets: (this.db.prepare('SELECT * FROM accounting_budgets').all() as SqlRow[]).map((row) => this.mapBudget(row)),
      budgetGoals: this.budgetGoals(true),
      budgetBucketLedger: (this.db.prepare('SELECT * FROM accounting_budget_bucket_ledger ORDER BY created_at').all() as SqlRow[]).map((row) => this.mapBudgetBucketEntry(row)),
      budgetFundingActions: (this.db.prepare('SELECT * FROM accounting_budget_funding_actions ORDER BY created_at').all() as SqlRow[]).map((row) => this.mapBudgetFundingAction(row)),
      rates: (this.db.prepare('SELECT * FROM accounting_exchange_rates').all() as SqlRow[]).map((row): ExchangeRate => ({ id: String(row.id), bookId: String(row.book_id), currency: String(row.currency), rateToBase: String(row.rate_to_base), asOf: String(row.as_of), createdAt: String(row.created_at) })),
      mappings: [...this.listMetricMappings(BUSINESS_BOOK_ID), ...this.listMetricMappings(PERSONAL_BOOK_ID)]
    }
  }

  importSnapshot(input: Record<string, unknown>): void {
    if (Number(input.version) !== 1) throw new Error('Unsupported accounting export version.')
    const accounts = Array.isArray(input.accounts) ? input.accounts as MoneyAccount[] : []
    const categories = Array.isArray(input.categories) ? input.categories as AccountingCategory[] : []
    const entries = Array.isArray(input.entries) ? input.entries as JournalEntry[] : []
    const budgets = Array.isArray(input.budgets) ? input.budgets as MonthlyBudget[] : []
    const budgetGoals = Array.isArray(input.budgetGoals) ? input.budgetGoals as AccountingBudgetGoal[] : []
    const budgetBucketLedger = Array.isArray(input.budgetBucketLedger) ? input.budgetBucketLedger as AccountingBudgetBucketEntry[] : []
    const budgetFundingActions = Array.isArray(input.budgetFundingActions) ? input.budgetFundingActions as AccountingBudgetFundingAction[] : []
    const rates = Array.isArray(input.rates) ? input.rates as ExchangeRate[] : []
    this.transaction(() => {
      for (const category of categories.filter((item) => !item.systemKey)) this.upsertSyncedMaster('category', category as unknown as Record<string, unknown>, true)
      for (const account of accounts) this.upsertSyncedMaster('account', account as unknown as Record<string, unknown>, true)
      for (const budget of budgets) this.upsertSyncedMaster('budget', budget as unknown as Record<string, unknown>, true)
      for (const goal of budgetGoals) this.upsertSyncedMaster('budget_goal', goal as unknown as Record<string, unknown>, true)
      for (const entry of budgetBucketLedger) this.upsertSyncedBudgetBucketEntry(entry as unknown as Record<string, unknown>)
      for (const action of budgetFundingActions) this.upsertSyncedBudgetFundingAction(action as unknown as Record<string, unknown>)
      for (const rate of rates) this.upsertSyncedRate(rate as unknown as Record<string, unknown>)
      for (const entry of entries) this.upsertSyncedEntry(entry)
      for (const category of categories.filter((item) => !item.systemKey)) this.emit('category', category.id, 'import', category as unknown as Record<string, unknown>)
      for (const account of accounts) this.emit('account', account.id, 'import', account as unknown as Record<string, unknown>)
      for (const budget of budgets) this.emit('budget', budget.id, 'import', budget as unknown as Record<string, unknown>)
      for (const goal of budgetGoals) this.emit('budget_goal', goal.id, 'import', goal as unknown as Record<string, unknown>)
      for (const entry of budgetBucketLedger) this.emit('budget_bucket_entry', entry.id, 'import', entry as unknown as Record<string, unknown>)
      for (const action of budgetFundingActions) this.emit('budget_funding_action', action.id, 'import', action as unknown as Record<string, unknown>)
      for (const rate of rates) this.emit('exchange_rate', rate.id, 'import', rate as unknown as Record<string, unknown>)
      for (const entry of entries) this.emit('entry', entry.id, 'import', entry as unknown as Record<string, unknown>)
    })
  }

  getSyncStatus(): AccountingSyncStatus {
    return { ...this.syncStatus, paired: Boolean(this.stateValue('sync_space_id')) }
  }

  setSyncStatus(patch: Partial<AccountingSyncStatus>): AccountingSyncStatus {
    this.syncStatus = { ...this.syncStatus, ...patch, deviceId: this.deviceId, deviceName: this.deviceName, paired: Boolean(this.stateValue('sync_space_id')) }
    if (patch.lastSyncAt) this.setStateValue('last_sync_at', patch.lastSyncAt)
    return this.getSyncStatus()
  }

  eventCursors(): Record<string, number> {
    const rows = this.db.prepare('SELECT origin_device_id, MAX(device_sequence) AS sequence FROM accounting_sync_events GROUP BY origin_device_id').all() as SqlRow[]
    return Object.fromEntries(rows.map((row) => [String(row.origin_device_id), Number(row.sequence)]))
  }

  eventsAfter(cursors: Record<string, number>): AccountingSyncEvent[] {
    const rows = this.db.prepare('SELECT * FROM accounting_sync_events ORDER BY lamport, origin_device_id, device_sequence').all() as SqlRow[]
    return rows.filter((row) => Number(row.device_sequence) > Number(cursors[String(row.origin_device_id)] ?? 0)).map((row) => ({ id: String(row.id), originDeviceId: String(row.origin_device_id), deviceSequence: Number(row.device_sequence), lamport: Number(row.lamport), entityType: String(row.entity_type), entityId: String(row.entity_id), action: String(row.action), payload: JSON.parse(String(row.payload_json)) as Record<string, unknown>, createdAt: String(row.created_at) }))
  }

  applyEvents(events: AccountingSyncEvent[]): number {
    let applied = 0
    this.transaction(() => {
      for (const event of events.sort((left, right) => left.lamport - right.lamport || left.originDeviceId.localeCompare(right.originDeviceId))) {
        if (this.db.prepare('SELECT 1 FROM accounting_sync_events WHERE id=?').get(event.id)) continue
        if (event.entityType === 'entry' && event.action === 'delete') this.deleteSyncedEntry(event.payload)
        else if (event.entityType === 'entry') this.upsertSyncedEntry(event.payload as unknown as JournalEntry)
        else if (event.entityType === 'exchange_rate') this.upsertSyncedRate(event.payload)
        else if (event.entityType === 'budget' && event.action === 'delete') this.db.prepare('DELETE FROM accounting_budgets WHERE id=?').run(String(event.payload.id ?? event.entityId))
        else if (['account', 'category', 'budget', 'budget_goal', 'metric_mapping'].includes(event.entityType)) this.upsertSyncedMaster(event.entityType, event.payload)
        else if (event.entityType === 'budget_bucket_entry') this.upsertSyncedBudgetBucketEntry(event.payload)
        else if (event.entityType === 'budget_funding_action') this.upsertSyncedBudgetFundingAction(event.payload)
        else if (event.entityType === 'weekly_close') this.upsertSyncedClose(event.payload)
        this.db.prepare(`INSERT INTO accounting_sync_events(id, origin_device_id, device_sequence, lamport, entity_type, entity_id, action, payload_json, created_at)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`)
          .run(event.id, event.originDeviceId, event.deviceSequence, event.lamport, event.entityType, event.entityId, event.action, JSON.stringify(event.payload), event.createdAt)
        this.db.prepare(`INSERT INTO accounting_sync_cursors(device_id,last_sequence,updated_at) VALUES (?,?,?)
          ON CONFLICT(device_id) DO UPDATE SET last_sequence=MAX(last_sequence,excluded.last_sequence),updated_at=excluded.updated_at`).run(event.originDeviceId, event.deviceSequence, now())
        this.setStateValue('lamport', String(Math.max(Number(this.stateValue('lamport') ?? 0), event.lamport) + 1))
        applied += 1
      }
    })
    if (applied) this.refreshCompanyMetrics()
    return applied
  }

  /**
   * The book each event belongs to. Most events name it; an entry deletion names only the entry, so its book comes from
   * the entry's earlier events (in this batch or already stored) or the entry itself. Budget goals and their buckets name
   * no book: they stay with their owner.
   */
  private eventBooks(events: AccountingSyncEvent[]): Map<string, string | undefined> {
    const entryBook = new Map<string, string>()
    for (const event of events) {
      if (event.entityType === 'entry' && typeof event.payload.bookId === 'string') entryBook.set(event.entityId, event.payload.bookId)
    }
    const stored = this.db.prepare(`SELECT payload_json FROM accounting_sync_events WHERE entity_type='entry' AND entity_id=? AND action<>'delete' LIMIT 1`)
    const entry = this.db.prepare('SELECT book_id FROM accounting_entries WHERE id=?')
    const books = new Map<string, string | undefined>()
    for (const event of events) {
      if (typeof event.payload.bookId === 'string') { books.set(event.id, event.payload.bookId); continue }
      if (event.entityType !== 'entry') { books.set(event.id, undefined); continue }
      let book = entryBook.get(event.entityId)
      if (!book) {
        const row = stored.get(event.entityId) as SqlRow | undefined
        const payload = row ? JSON.parse(String(row.payload_json)) as Record<string, unknown> : undefined
        book = typeof payload?.bookId === 'string' ? payload.bookId : undefined
      }
      if (!book) {
        const row = entry.get(event.entityId) as SqlRow | undefined
        book = row ? String(row.book_id) : undefined
      }
      books.set(event.id, book)
    }
    return books
  }

  /** This workspace's events for the organization's shared Company book only. */
  companyEventsAfter(cursors: Record<string, number>): AccountingSyncEvent[] {
    const events = this.eventsAfter(cursors)
    const books = this.eventBooks(events)
    return events.filter((event) => books.get(event.id) === COMPANY_BOOK_ID)
  }

  /** Applies organization events, never anything outside the Company book. */
  applyCompanyEvents(events: AccountingSyncEvent[]): number {
    const books = this.eventBooks(events)
    return this.applyEvents(events.filter((event) => books.get(event.id) === COMPANY_BOOK_ID))
  }

  private upsertSyncedEntry(entry: JournalEntry): void {
    const tombstone = this.db.prepare('SELECT revision FROM accounting_entry_tombstones WHERE id=?').get(entry.id) as { revision?: number } | undefined
    if (Number(tombstone?.revision ?? 0) >= entry.revision) return
    const existing = this.db.prepare('SELECT status, revision FROM accounting_entries WHERE id=?').get(entry.id) as SqlRow | undefined
    if (existing && Number(existing.revision) >= entry.revision) return
    if (existing) {
      this.db.prepare('DELETE FROM accounting_lines WHERE entry_id=?').run(entry.id)
      this.db.prepare(`UPDATE accounting_entries SET kind=?,occurred_at=?,description=?,status=?,link_id=?,reversed_entry_id=?,rate_as_of=?,revision=?,updated_at=? WHERE id=?`)
        .run(entry.kind, entry.occurredAt, entry.description, entry.status, entry.linkId ?? null, entry.reversedEntryId ?? null, entry.rateAsOf ?? null, entry.revision, entry.updatedAt, entry.id)
      const lineStatement = this.db.prepare(`INSERT INTO accounting_lines(id,entry_id,account_id,category_id,currency,native_amount,debit_base,credit_base,rate_to_base) VALUES (?,?,?,?,?,?,?,?,?)`)
      for (const line of entry.lines) lineStatement.run(line.id, entry.id, line.accountId ?? null, line.categoryId ?? null, line.currency, line.nativeAmount, line.debitBase, line.creditBase, line.rateToBase ?? null)
    } else this.insertEntry(entry)
  }

  private deleteSyncedEntry(payload: Record<string, unknown>): void {
    const id = String(payload.id ?? '')
    const revision = Number(payload.revision ?? 1)
    if (!id) return
    const tombstone = this.db.prepare('SELECT revision FROM accounting_entry_tombstones WHERE id=?').get(id) as { revision?: number } | undefined
    if (Number(tombstone?.revision ?? 0) >= revision) return
    this.db.prepare('DELETE FROM accounting_lines WHERE entry_id=?').run(id)
    this.db.prepare('DELETE FROM accounting_entries WHERE id=?').run(id)
    this.db.prepare(`INSERT INTO accounting_entry_tombstones(id,revision,deleted_at) VALUES (?,?,?)
      ON CONFLICT(id) DO UPDATE SET revision=MAX(revision,excluded.revision),deleted_at=excluded.deleted_at`).run(id, revision, String(payload.deletedAt ?? now()))
  }

  private upsertSyncedMaster(entityType: string, payload: Record<string, unknown>, force = false): void {
    const id = String(payload.id)
    const table = entityType === 'account'
      ? 'accounting_accounts'
      : entityType === 'category'
        ? 'accounting_categories'
        : entityType === 'budget'
          ? 'accounting_budgets'
          : entityType === 'budget_goal'
            ? 'accounting_budget_goals'
            : 'accounting_metric_mappings'
    const existing = this.db.prepare(`SELECT * FROM ${table} WHERE id=?`).get(id) as SqlRow | undefined
    const incomingRevision = Number(payload.revision ?? 1)
    const localPayload = existing ? this.masterPayload(entityType, existing) : undefined
    if (!force && existing && Number(existing.revision) === incomingRevision && JSON.stringify(localPayload) !== JSON.stringify(payload)) {
      this.db.prepare(`INSERT OR IGNORE INTO accounting_conflicts(id,entity_type,entity_id,local_json,incoming_json,status,created_at) VALUES (?,?,?,?,?,'open',?)`)
        .run(randomUUID(), entityType, id, JSON.stringify(localPayload), JSON.stringify(payload), now())
      return
    }
    if (!force && existing && Number(existing.revision) > incomingRevision) return
    if (entityType === 'account') {
      this.db.prepare(`INSERT INTO accounting_accounts(id,book_id,name,kind,currency,archived,revision,origin_device_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET book_id=excluded.book_id,name=excluded.name,kind=excluded.kind,currency=excluded.currency,archived=excluded.archived,revision=excluded.revision,origin_device_id=excluded.origin_device_id,updated_at=excluded.updated_at`)
        .run(id, String(payload.bookId), String(payload.name), String(payload.kind), String(payload.currency), payload.archived ? 1 : 0, incomingRevision, String(payload.originDeviceId ?? this.deviceId), String(payload.createdAt), String(payload.updatedAt))
    } else if (entityType === 'category') {
      this.db.prepare(`INSERT INTO accounting_categories(id,book_id,name,kind,system_key,archived,revision,origin_device_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET book_id=excluded.book_id,name=excluded.name,kind=excluded.kind,archived=excluded.archived,revision=excluded.revision,origin_device_id=excluded.origin_device_id,updated_at=excluded.updated_at`)
        .run(id, String(payload.bookId), String(payload.name), String(payload.kind), payload.systemKey ? String(payload.systemKey) : null, payload.archived ? 1 : 0, incomingRevision, String(payload.originDeviceId ?? this.deviceId), String(payload.createdAt), String(payload.updatedAt))
    } else if (entityType === 'budget') {
      this.db.prepare(`INSERT INTO accounting_budgets(id,book_id,category_id,month,limit_base,revision,origin_device_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET book_id=excluded.book_id,category_id=excluded.category_id,month=excluded.month,limit_base=excluded.limit_base,revision=excluded.revision,origin_device_id=excluded.origin_device_id,updated_at=excluded.updated_at`)
        .run(id, String(payload.bookId), String(payload.categoryId), String(payload.month), Number(payload.limitBase), incomingRevision, String(payload.originDeviceId ?? this.deviceId), String(payload.createdAt), String(payload.updatedAt))
    } else if (entityType === 'budget_goal') {
      this.db.prepare(`INSERT INTO accounting_budget_goals(id,name,mode,allocation_type,currency,target_minor,percent_basis_points,cap_minor,balance_minor,priority,prerequisite_goal_id,destination_account_id,enabled,archived,last_allocation_month,last_allocation_minor,last_allocation_source_base_minor,revision,origin_device_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET name=excluded.name,mode=excluded.mode,allocation_type=excluded.allocation_type,currency=excluded.currency,target_minor=excluded.target_minor,percent_basis_points=excluded.percent_basis_points,cap_minor=excluded.cap_minor,balance_minor=excluded.balance_minor,priority=excluded.priority,prerequisite_goal_id=excluded.prerequisite_goal_id,destination_account_id=excluded.destination_account_id,enabled=excluded.enabled,archived=excluded.archived,last_allocation_month=excluded.last_allocation_month,last_allocation_minor=excluded.last_allocation_minor,last_allocation_source_base_minor=excluded.last_allocation_source_base_minor,revision=excluded.revision,origin_device_id=excluded.origin_device_id,updated_at=excluded.updated_at`)
        .run(id, String(payload.name), String(payload.mode), String(payload.allocationType), String(payload.currency), Number(payload.targetMinor ?? 0), Number(payload.percentBasisPoints ?? 0), payload.capMinor === undefined ? null : Number(payload.capMinor), Number(payload.balanceMinor ?? 0), Number(payload.priority ?? 100), payload.prerequisiteGoalId ? String(payload.prerequisiteGoalId) : null, payload.destinationAccountId ? String(payload.destinationAccountId) : null, payload.enabled ? 1 : 0, payload.archived ? 1 : 0, payload.lastAllocationMonth ? String(payload.lastAllocationMonth) : null, Number(payload.lastAllocationMinor ?? 0), Number(payload.lastAllocationSourceBaseMinor ?? 0), incomingRevision, String(payload.originDeviceId ?? this.deviceId), String(payload.createdAt ?? now()), String(payload.updatedAt ?? now()))
      this.db.prepare(`UPDATE accounting_budget_funding_actions
        SET destination_account_id=?, updated_at=?
        WHERE budget_goal_id=? AND status='pending'`)
        .run(payload.destinationAccountId ? String(payload.destinationAccountId) : null, String(payload.updatedAt ?? now()), id)
    } else {
      this.db.prepare(`INSERT INTO accounting_metric_mappings(id,book_id,metric_id,source,enabled,revision,origin_device_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET book_id=excluded.book_id,metric_id=excluded.metric_id,source=excluded.source,enabled=excluded.enabled,revision=excluded.revision,origin_device_id=excluded.origin_device_id,updated_at=excluded.updated_at`)
        .run(id, String(payload.bookId), String(payload.metricId), String(payload.source), payload.enabled ? 1 : 0, incomingRevision, String(payload.originDeviceId ?? this.deviceId), String(payload.createdAt ?? now()), String(payload.updatedAt ?? now()))
    }
  }

  private masterPayload(entityType: string, row: SqlRow): Record<string, unknown> {
    if (entityType === 'account') return this.mapAccount(row) as unknown as Record<string, unknown>
    if (entityType === 'category') return this.mapCategory(row) as unknown as Record<string, unknown>
    if (entityType === 'budget') return this.mapBudget(row) as unknown as Record<string, unknown>
    if (entityType === 'budget_goal') return this.mapBudgetGoal(row) as unknown as Record<string, unknown>
    return { id: String(row.id), bookId: String(row.book_id), metricId: String(row.metric_id), source: String(row.source), enabled: boolean(row.enabled), revision: Number(row.revision), createdAt: String(row.created_at), updatedAt: String(row.updated_at) }
  }

  private upsertSyncedBudgetBucketEntry(payload: Record<string, unknown>): void {
    this.db.prepare(`INSERT OR IGNORE INTO accounting_budget_bucket_ledger(id,month,kind,source_goal_id,destination_goal_id,amount_minor,currency,source_base_minor,note,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)`)
      .run(String(payload.id), String(payload.month), String(payload.kind), payload.sourceGoalId ? String(payload.sourceGoalId) : null, payload.destinationGoalId ? String(payload.destinationGoalId) : null, Number(payload.amountMinor), String(payload.currency), Number(payload.sourceBaseMinor ?? 0), String(payload.note ?? ''), String(payload.createdAt ?? now()))
  }

  private upsertSyncedBudgetFundingAction(payload: Record<string, unknown>): void {
    const id = String(payload.id)
    const existing = this.db.prepare('SELECT revision FROM accounting_budget_funding_actions WHERE id=?').get(id) as { revision?: number } | undefined
    const revision = Number(payload.revision ?? 1)
    if (Number(existing?.revision ?? 0) > revision) return
    this.db.prepare(`INSERT INTO accounting_budget_funding_actions(id,month,budget_goal_id,destination_account_id,amount_minor,currency,source_base_minor,status,journal_entry_id,funded_at,revision,origin_device_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET destination_account_id=excluded.destination_account_id,status=excluded.status,journal_entry_id=excluded.journal_entry_id,funded_at=excluded.funded_at,revision=excluded.revision,origin_device_id=excluded.origin_device_id,updated_at=excluded.updated_at`)
      .run(id, String(payload.month), String(payload.budgetGoalId), payload.destinationAccountId ? String(payload.destinationAccountId) : null, Number(payload.amountMinor), String(payload.currency), Number(payload.sourceBaseMinor ?? 0), String(payload.status ?? 'pending'), payload.journalEntryId ? String(payload.journalEntryId) : null, payload.fundedAt ? String(payload.fundedAt) : null, revision, String(payload.originDeviceId ?? this.deviceId), String(payload.createdAt ?? now()), String(payload.updatedAt ?? now()))
  }

  private upsertSyncedRate(payload: Record<string, unknown>): void {
    this.db.prepare(`INSERT OR IGNORE INTO accounting_exchange_rates(id,book_id,currency,rate_to_base,as_of,created_at) VALUES (?,?,?,?,?,?)`)
      .run(String(payload.id), String(payload.bookId), String(payload.currency), String(payload.rateToBase), String(payload.asOf), String(payload.createdAt))
  }

  private upsertSyncedClose(payload: Record<string, unknown>): void {
    this.db.prepare(`INSERT INTO accounting_weekly_closes(id,book_id,week_start,week_end,totals_json,closed_at,origin_device_id,revision) VALUES (?,?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET week_end=excluded.week_end,totals_json=excluded.totals_json,closed_at=excluded.closed_at,origin_device_id=excluded.origin_device_id,revision=MAX(revision,excluded.revision)`)
      .run(String(payload.id), String(payload.bookId), String(payload.weekStart), String(payload.weekEnd), JSON.stringify(payload.totals ?? {}), String(payload.closedAt), String(payload.originDeviceId ?? this.deviceId), Number(payload.revision ?? 1))
  }

  resolveConflict(id: string, choice: 'local' | 'incoming'): void {
    this.transaction(() => {
      const row = this.db.prepare("SELECT * FROM accounting_conflicts WHERE id=? AND status='open'").get(id) as SqlRow | undefined
      if (!row) throw new Error('Conflict not found.')
      const entityType = String(row.entity_type)
      const local = JSON.parse(String(row.local_json)) as Record<string, unknown>
      const incoming = JSON.parse(String(row.incoming_json)) as Record<string, unknown>
      const chosen = choice === 'incoming' ? incoming : local
      const resolved = { ...chosen, revision: Math.max(Number(local.revision ?? 1), Number(incoming.revision ?? 1)) + 1, updatedAt: now(), originDeviceId: this.deviceId }
      this.upsertSyncedMaster(entityType, resolved, true)
      this.emit(entityType, String(row.entity_id), 'resolve', resolved)
      this.db.prepare("UPDATE accounting_conflicts SET status='resolved',resolved_at=? WHERE id=?").run(now(), id)
    })
  }
}
