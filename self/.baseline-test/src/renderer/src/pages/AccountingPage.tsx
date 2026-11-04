import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowDownLeft, ArrowLeftRight, ArrowUpRight, Banknote, Building2, CheckCircle2,
  Download, FileJson, Landmark, Pencil, PiggyBank, Plus, RefreshCw, Settings2, ShieldCheck, Trash2, WalletCards
} from 'lucide-react'
import type {
  AccountingAccountInput, AccountingBudgetFundingAction, AccountingBudgetGoal, AccountingBudgetGoalInput, AccountingBudgetInput, AccountingCategoryInput, AccountingDashboard,
  AccountingFxQuote, AccountingMetricMapping, AccountingSyncStatus, AccountingTransactionInput, JournalEntry, MoneyAccount, MonthlyBudget
} from '@shared/contracts'
import { usePreset } from '../hooks'
import { Button, Card, Empty, ErrorNotice, Field, Modal, PageHeader, StatusBadge } from '../components/ui'

const scales: Record<string, number> = { USD: 2, VND: 0, USDT: 6 }
type DisplayCurrency = 'USD' | 'VND'
const DISPLAY_CURRENCY_KEY = 'transcendence-accounting-display-currency-v1'

function localInputDate(date = new Date()): string {
  const offset = date.getTimezoneOffset() * 60_000
  return new Date(date.getTime() - offset).toISOString().slice(0, 16)
}

function monthKey(): string {
  return localInputDate().slice(0, 7)
}

function mondayKey(): string {
  const date = new Date()
  date.setDate(date.getDate() - ((date.getDay() + 6) % 7))
  return localInputDate(date).slice(0, 10)
}

function money(minor: number, currency: string): string {
  const scale = scales[currency] ?? 2
  return new Intl.NumberFormat(currency === 'VND' ? 'vi-VN' : 'en-US', {
    style: 'currency', currency: currency === 'USDT' ? 'USD' : currency,
    minimumFractionDigits: scale, maximumFractionDigits: scale
  }).format(minor / 10 ** scale).replace('$', currency === 'USDT' ? 'USDT ' : '$')
}

function readDisplayCurrencies(): Record<string, DisplayCurrency> {
  try { return JSON.parse(localStorage.getItem(DISPLAY_CURRENCY_KEY) ?? '{}') as Record<string, DisplayCurrency> }
  catch { return {} }
}

function convertBookMinor(minor: number, bookCurrency: string, displayCurrency: DisplayCurrency, quote?: AccountingFxQuote): number | null {
  if (bookCurrency === displayCurrency) return minor
  const rate = Number(quote?.rate)
  if (!Number.isFinite(rate) || rate <= 0) return null
  const major = minor / 10 ** (scales[bookCurrency] ?? 2)
  return displayCurrency === 'VND' ? Math.round(major * rate) : Math.round(major / rate * 100)
}

function entryBookAmount(entry: JournalEntry): number {
  return Math.max(0, ...entry.lines.filter((line) => line.accountId).map((line) => Math.abs(line.debitBase - line.creditBase)))
}

function entryAccountLabel(entry: JournalEntry, accounts: MoneyAccount[]): string {
  const lines = entry.lines.filter((line) => line.accountId)
  const name = (line: JournalEntry['lines'][number]): string => line.accountName ?? accounts.find((account) => account.id === line.accountId)?.name ?? 'Archived account'
  const unique = (values: string[]): string[] => [...new Set(values)]
  const sources = unique(lines.filter((line) => line.nativeAmount < 0).map(name))
  const destinations = unique(lines.filter((line) => line.nativeAmount > 0).map(name))
  if (sources.length && destinations.length) return `${sources.join(' + ')} → ${destinations.join(' + ')}`
  return unique(lines.map(name)).join(' + ') || '—'
}

type TransactionKind = 'income' | 'expense' | 'transfer' | 'exchange' | 'opening' | 'refund'

const transactionTitles: Record<TransactionKind, string> = {
  income: 'Record income', expense: 'Record expense', transfer: 'Transfer money', exchange: 'Exchange currency', opening: 'Opening balance', refund: 'Record refund'
}

export function AccountingPage() {
  const navigate = useNavigate()
  const preset = usePreset()
  const [dashboard, setDashboard] = useState<AccountingDashboard>()
  const [bookId, setBookId] = useState<string>()
  const [month, setMonth] = useState(monthKey())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const [notice, setNotice] = useState('')
  const [transactionKind, setTransactionKind] = useState<TransactionKind>()
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [budgetGoalEditorOpen, setBudgetGoalEditorOpen] = useState(false)
  const [editingBudgetGoal, setEditingBudgetGoal] = useState<AccountingBudgetGoal>()
  const [bucketLedgerOpen, setBucketLedgerOpen] = useState(false)
  const [fundingAction, setFundingAction] = useState<AccountingBudgetFundingAction>()
  const [editingBudget, setEditingBudget] = useState<MonthlyBudget>()
  const [kpiSettingsOpen, setKpiSettingsOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [fxQuote, setFxQuote] = useState<AccountingFxQuote>()
  const [fxError, setFxError] = useState<unknown>()
  const [displayCurrencies, setDisplayCurrencies] = useState<Record<string, DisplayCurrency>>(readDisplayCurrencies)
  const [usdAmount, setUsdAmount] = useState('1')
  const [vndAmount, setVndAmount] = useState('')
  const [lastFxInput, setLastFxInput] = useState<DisplayCurrency>('USD')

  const load = useCallback(async (nextBookId = bookId, nextMonth = month) => {
    const next = await window.transcendence.accounting.dashboard(nextBookId, nextMonth)
    setDashboard(next)
    setBookId(next.selectedBookId)
    return next
  }, [bookId, month])
  const loadRef = useRef(load)
  const syncPollRef = useRef<ReturnType<typeof setInterval> | undefined>(undefined)
  const syncMonitorGenerationRef = useRef(0)
  useEffect(() => { loadRef.current = load }, [load])

  const stopSyncMonitor = useCallback((): void => {
    syncMonitorGenerationRef.current += 1
    if (syncPollRef.current) clearInterval(syncPollRef.current)
    syncPollRef.current = undefined
  }, [])

  const monitorSync = useCallback((initial: AccountingSyncStatus): void => {
    stopSyncMonitor()
    const generation = syncMonitorGenerationRef.current
    setDashboard((current) => current ? { ...current, sync: initial } : current)
    if (!initial.active) {
      if (initial.state === 'synced') void loadRef.current().catch(setError)
      return
    }
    let checking = false
    syncPollRef.current = setInterval(() => {
      if (checking || generation !== syncMonitorGenerationRef.current) return
      checking = true
      void window.transcendence.accounting.syncStatus().then((status) => {
        if (generation !== syncMonitorGenerationRef.current) return
        setDashboard((current) => current ? { ...current, sync: status } : current)
        if (!status.active) {
          stopSyncMonitor()
          if (status.state === 'synced') {
            void loadRef.current().catch(setError)
          }
        }
      }).catch(setError).finally(() => { checking = false })
    }, 1_500)
  }, [stopSyncMonitor])

  useEffect(() => {
    let disposed = false
    void (async () => {
      try {
        await loadRef.current()
        const status = await window.transcendence.accounting.openSyncWindow()
        if (disposed) return
        monitorSync(status)
      } catch (caught) {
        if (!disposed) setError(caught)
      }
    })()
    return () => {
      disposed = true
      stopSyncMonitor()
      void window.transcendence.accounting.stopSync()
    }
  }, [monitorSync, stopSyncMonitor]) // One page-scoped sync window; never a background subscription.

  // On a server the Business book is shared through the organization: reload when a teammate's entries arrive.
  useEffect(() => window.transcendence.runtime.kind === 'web'
    ? window.transcendence.company.onDataChanged(() => { void loadRef.current() })
    : undefined, [])

  const loadFxQuote = useCallback(async (refresh = false): Promise<void> => {
    setFxError(undefined)
    try {
      const quote = await window.transcendence.accounting.latestUsdVnd(refresh)
      setFxQuote(quote)
      const rate = Number(quote.rate)
      if (lastFxInput === 'USD') setVndAmount(Number.isFinite(Number(usdAmount)) ? String(Math.round(Number(usdAmount) * rate)) : '')
      else setUsdAmount(Number.isFinite(Number(vndAmount)) ? String(Number((Number(vndAmount) / rate).toFixed(2))) : '')
    } catch (caught) { setFxError(caught) }
  }, [lastFxInput, usdAmount, vndAmount])

  useEffect(() => {
    void window.transcendence.accounting.latestUsdVnd(true).then((quote) => {
      setFxQuote(quote)
      setVndAmount(String(Math.round(Number(quote.rate))))
    }).catch(setFxError)
  }, []) // Latest reference quote only while Accounting is open.

  const book = dashboard?.books.find((item) => item.id === dashboard.selectedBookId)
  const baseCurrency = String(book?.baseCurrency ?? 'USD')
  const displayCurrency: DisplayCurrency = displayCurrencies[dashboard?.selectedBookId ?? ''] ?? (baseCurrency === 'VND' ? 'VND' : 'USD')
  const displayBookMoney = (minor: number): string => {
    const converted = convertBookMinor(minor, baseCurrency, displayCurrency, fxQuote)
    return converted == null ? money(minor, baseCurrency) : money(converted, displayCurrency)
  }
  const filteredEntries = useMemo(() => dashboard?.entries.filter((entry) => `${entry.description} ${entry.kind}`.toLowerCase().includes(search.toLowerCase())) ?? [], [dashboard?.entries, search])
  const pendingFundingActions = dashboard?.budgetFundingActions.filter((action) => action.status === 'pending') ?? []

  async function act(work: () => Promise<unknown>, message: string): Promise<void> {
    setBusy(true)
    setError(undefined)
    setNotice('')
    try {
      await work()
      await load()
      setNotice(message)
    } catch (caught) {
      setError(caught)
    } finally {
      setBusy(false)
    }
  }

  async function changeBook(next: string): Promise<void> {
    setBookId(next)
    setError(undefined)
    try { await load(next, month) } catch (caught) { setError(caught) }
  }

  async function changeMonth(next: string): Promise<void> {
    setMonth(next)
    try { await load(bookId, next) } catch (caught) { setError(caught) }
  }

  function changeDisplayCurrency(next: DisplayCurrency): void {
    if (!dashboard) return
    const updated = { ...displayCurrencies, [dashboard.selectedBookId]: next }
    setDisplayCurrencies(updated)
    localStorage.setItem(DISPLAY_CURRENCY_KEY, JSON.stringify(updated))
  }

  function changeFxAmount(currency: DisplayCurrency, value: string): void {
    const rate = Number(fxQuote?.rate)
    const numeric = Number(value.replaceAll(',', ''))
    setLastFxInput(currency)
    if (currency === 'USD') {
      setUsdAmount(value)
      setVndAmount(Number.isFinite(numeric) && Number.isFinite(rate) ? String(Math.round(numeric * rate)) : '')
    } else {
      setVndAmount(value)
      setUsdAmount(Number.isFinite(numeric) && Number.isFinite(rate) ? String(Number((numeric / rate).toFixed(2))) : '')
    }
  }

  async function syncNow(): Promise<void> {
    setBusy(true)
    setError(undefined)
    setNotice('')
    try {
      monitorSync(await window.transcendence.accounting.syncNow())
      setNotice('One-shot Wi-Fi sync started. It stops automatically after 15 seconds.')
    } catch (caught) { setError(caught) }
    finally { setBusy(false) }
  }

  if (!dashboard || !book) {
    return <div className="accounting-page"><PageHeader eyebrow="Money system" title="Accounting" description="Loading your local books…" /><ErrorNotice error={error} /></div>
  }

  return (
    <div className="accounting-page">
      <PageHeader title="Accounting" description={window.transcendence.runtime.kind === 'web'
        ? 'Know what came in, where it moved, and what is safe to spend.'
        : 'Know what came in, where it moved, and what is safe to spend. Your books stay local; Wi-Fi sync runs only when this page opens or you press Sync now.'}
        actions={<>
          <select aria-label="Accounting book" value={dashboard.selectedBookId} onChange={(event) => void changeBook(event.target.value)}>{dashboard.books.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
          <select aria-label="Display currency" value={displayCurrency} onChange={(event) => changeDisplayCurrency(event.target.value as DisplayCurrency)}><option value="USD">View in USD</option><option value="VND">View in VND</option></select>
          <input aria-label="Accounting month" type="month" value={month} onChange={(event) => void changeMonth(event.target.value)} />
          {window.transcendence.runtime.kind === 'desktop' && <Button variant="secondary" disabled={busy} onClick={() => void syncNow()}><RefreshCw size={14} /> Sync now</Button>}
          <Button variant="secondary" onClick={() => setSettingsOpen(true)}><Settings2 size={14} /> Setup</Button>
        </>} />

      {window.transcendence.runtime.kind === 'desktop' && <div className="accounting-sync-strip">
        <StatusBadge tone={dashboard.sync.state === 'synced' ? 'good' : dashboard.sync.state === 'error' ? 'bad' : 'neutral'}>{dashboard.sync.state.replace('_', ' ')}</StatusBadge>
        <span>{dashboard.sync.message ?? (dashboard.sync.paired ? 'Ready for one-shot Wi-Fi sync.' : 'Local only until you pair the second PC.')}</span>
        <small>{dashboard.sync.lastSyncAt ? `Last sync ${new Date(dashboard.sync.lastSyncAt).toLocaleString()}` : 'Never synced'}</small>
        <button type="button" onClick={() => navigate('/settings')}>Team &amp; Sync</button>
      </div>}
      {window.transcendence.runtime.kind === 'web' && dashboard.sync.message && <div className="accounting-sync-strip">
        <StatusBadge tone="neutral">{book.id === 'accounting_book_business' ? 'shared' : 'private'}</StatusBadge>
        <span>{dashboard.sync.message}</span>
      </div>}
      {notice && <div className="notice notice-success">{notice}</div>}
      <ErrorNotice error={error} />

      <section className="accounting-summary-grid">
        <Summary label="Starting balance" value={displayBookMoney(dashboard.summary.startingBalanceBase)} icon={<Landmark size={16} />} />
        <Summary label="Total cash" value={displayBookMoney(dashboard.summary.cashBase)} icon={<WalletCards size={16} />} />
        <Summary label="Income" value={displayBookMoney(dashboard.summary.incomeBase)} icon={<ArrowDownLeft size={16} />} tone="good" />
        <Summary label="Expenses" value={displayBookMoney(dashboard.summary.expensesBase)} icon={<ArrowUpRight size={16} />} tone="bad" />
        <Summary label="Net profit" value={displayBookMoney(dashboard.summary.profitBase)} icon={<Banknote size={16} />} tone={dashboard.summary.profitBase >= 0 ? 'good' : 'bad'} />
        <Summary label="Cash received" value={displayBookMoney(dashboard.summary.cashReceivedBase)} icon={<ArrowDownLeft size={16} />} />
        <Summary label="Budget left" value={displayBookMoney(dashboard.summary.budgetRemainingBase)} icon={<ShieldCheck size={16} />} />
      </section>

      <div className="accounting-action-bar">
        <Button onClick={() => setTransactionKind('income')}><ArrowDownLeft size={15} /> Income</Button>
        <Button variant="secondary" onClick={() => setTransactionKind('expense')}><ArrowUpRight size={15} /> Expense</Button>
        <Button variant="secondary" onClick={() => setTransactionKind('transfer')}><ArrowLeftRight size={15} /> Transfer / exchange</Button>
        <Button variant="secondary" onClick={() => setTransactionKind('refund')}>Refund</Button>
        <Button variant="ghost" onClick={() => setTransactionKind('opening')}>Opening balance</Button>
        <span />
        <Button variant="secondary" onClick={() => setKpiSettingsOpen(true)}><Settings2 size={15} /> KPI settings</Button>
        <Button variant="secondary" disabled={busy} onClick={() => void act(() => window.transcendence.accounting.closeWeek({ bookId: dashboard.selectedBookId, weekStart: mondayKey() }), 'Week closed and mapped KPIs recalculated.') }><CheckCircle2 size={15} /> Close / update week</Button>
      </div>

      <Card className="accounting-section accounting-budget-goals">
        <div className="accounting-section-heading">
          <div><span>Money system</span><h2>Budget Goals</h2><small>Virtual buckets divide profit without changing your real account balances.</small></div>
          <div className="accounting-budget-goal-actions">
            <Button variant="ghost" onClick={() => setBucketLedgerOpen(true)}>Bucket ledger</Button>
            <Button variant="secondary" onClick={() => { setEditingBudgetGoal(undefined); setBudgetGoalEditorOpen(true) }}><Plus size={14} /> Add bucket</Button>
            <Button disabled={busy || month >= monthKey()} onClick={() => void act(() => window.transcendence.accounting.allocateBudgetGoals(month), `${month} profit allocated across Budget Goals.`)}><PiggyBank size={14} /> Allocate closed month</Button>
          </div>
        </div>
        <div className="accounting-budget-pool">
          <div><span>{month} profit pool</span><strong>{money(dashboard.budgetGoalPool.profitPoolMinor, dashboard.budgetGoalPool.sourceCurrency)}</strong></div>
          <div><span>Already allocated</span><strong>{money(dashboard.budgetGoalPool.allocatedMinor, dashboard.budgetGoalPool.sourceCurrency)}</strong></div>
          <div><span>Still unallocated</span><strong>{money(dashboard.budgetGoalPool.remainingMinor, dashboard.budgetGoalPool.sourceCurrency)}</strong></div>
          <small>{month >= monthKey() ? 'Allocation unlocks after this month closes.' : 'Ready for one idempotent month-end allocation.'}</small>
        </div>
        <section className={`accounting-funding-due${pendingFundingActions.length ? ' has-actions' : ''}`}>
          <header><div><span>Month-end actions</span><strong>{pendingFundingActions.length ? `${pendingFundingActions.length} funding transfer${pendingFundingActions.length === 1 ? '' : 's'} due` : 'Nothing waiting'}</strong></div><small>{month >= monthKey() ? `The ${month} list is created after the month closes.` : 'Allocated money stays pending until you confirm where it was moved.'}</small></header>
          {pendingFundingActions.length > 0 && <div>{pendingFundingActions.map((action) => {
            const goal = dashboard.budgetGoals.find((item) => item.id === action.budgetGoalId)
            const destination = dashboard.availableAccounts.find((account) => account.id === action.destinationAccountId)
            return <article key={action.id}>
              <div><span>{action.month}</span><strong>{goal?.name ?? 'Budget Goal'}</strong><small>{destination ? `Move to ${destination.name} · ${destination.currency}` : 'Destination account required'}</small></div>
              <b>{money(action.amountMinor, action.currency)}</b>
              {destination
                ? <Button variant="secondary" onClick={() => setFundingAction(action)}>Fund</Button>
                : <Button variant="secondary" onClick={() => { if (goal) { setEditingBudgetGoal(goal); setBudgetGoalEditorOpen(true) } }}>Assign account</Button>}
            </article>
          })}</div>}
        </section>
        <div className="accounting-budget-goal-grid">{dashboard.budgetGoals.map((goal) => {
          const target = goal.mode === 'refill' ? goal.targetMinor : goal.capMinor
          const percent = target ? Math.max(0, Math.min(100, goal.balanceMinor / target * 100)) : 0
          const prerequisite = dashboard.budgetGoals.find((item) => item.id === goal.prerequisiteGoalId)
          const rule = goal.mode === 'refill'
            ? `Refill to ${money(goal.targetMinor, goal.currency)}`
            : goal.allocationType === 'percent'
              ? `Accumulate ${(goal.percentBasisPoints / 100).toLocaleString()}% of profit`
              : goal.allocationType === 'fixed'
                ? `Accumulate ${money(goal.targetMinor, goal.currency)} / month`
                : 'Accumulate remaining profit'
          return <article className={!goal.enabled ? 'is-disabled' : ''} key={goal.id}>
            <header><div><span>{goal.mode}</span><h3>{goal.name}</h3></div><button type="button" aria-label={`Edit ${goal.name}`} onClick={() => { setEditingBudgetGoal(goal); setBudgetGoalEditorOpen(true) }}><Pencil size={13} /></button></header>
            <strong>{money(goal.balanceMinor, goal.currency)}</strong>
            <small>{rule}{goal.capMinor !== undefined ? ` · cap ${money(goal.capMinor, goal.currency)}` : ''}</small>
            {target ? <div className="accounting-progress"><i style={{ width: `${percent}%` }} /></div> : null}
            <footer><span>Priority {goal.priority}</span><span>{dashboard.availableAccounts.find((account) => account.id === goal.destinationAccountId)?.name ?? 'No destination account'}</span>{prerequisite && <span>After {prerequisite.name} is full</span>}{goal.lastAllocationMonth && <span>Last: {goal.lastAllocationMonth}</span>}</footer>
          </article>
        })}</div>
      </Card>

      <section className="accounting-layout">
        <div className="accounting-main">
          <Card className="accounting-section">
            <div className="accounting-section-heading"><div><span>Accounts</span><h2>Where the money lives</h2></div><Button variant="ghost" onClick={() => setSettingsOpen(true)}><Plus size={14} /> Add</Button></div>
            <div className="accounting-account-grid">
              {dashboard.accounts.map((account) => <article key={account.id} className="accounting-account-card"><div><AccountIcon account={account} /><span>{account.kind}</span></div><h3>{account.name}</h3><strong>{displayBookMoney(account.baseBalanceMinor ?? 0)}</strong>{account.currency !== displayCurrency && <small>{money(account.balanceMinor ?? 0, account.currency)} native balance</small>}</article>)}
              {!dashboard.accounts.length && <Empty>Add your first bank, cash, crypto, or platform account.</Empty>}
            </div>
          </Card>

          <Card className="accounting-section">
            <div className="accounting-section-heading"><div><span>Ledger</span><h2>Transactions</h2></div><Field aria-label="Search transactions" label="Search" value={search} onChange={(event) => setSearch(event.target.value)} /></div>
            {filteredEntries.length ? <div className="accounting-table-wrap"><table className="accounting-table"><thead><tr><th>Date</th><th>Description</th><th>Account</th><th>Type</th><th>Amount</th><th>Status</th><th /></tr></thead><tbody>{filteredEntries.map((entry) => <EntryRow key={entry.id} entry={entry} account={entryAccountLabel(entry, dashboard.availableAccounts)} amount={displayBookMoney(entryBookAmount(entry))} onPost={() => void act(() => window.transcendence.accounting.postDraft(entry.id), 'Draft posted.')} onReverse={() => void act(() => window.transcendence.accounting.reverse(entry.id, `Correction: ${entry.description}`), 'Transaction reversed. You can now delete the neutralized pair.')} onDelete={() => { if (window.confirm('Delete this neutralized transaction and its reversal from both PCs?')) void act(() => window.transcendence.accounting.deleteEntry(entry.id), 'Reversed transaction deleted.') }} />)}</tbody></table></div> : <Empty>No transactions in this book yet.</Empty>}
          </Card>
        </div>

        <aside className="accounting-side">
          <Card className="accounting-section">
            <div className="accounting-section-heading"><div><span>{month}</span><h2>Budgets</h2></div><Button variant="ghost" onClick={() => setSettingsOpen(true)}><Plus size={14} /></Button></div>
            <div className="accounting-budget-list">{dashboard.budgets.map((budget) => {
              const category = dashboard.categories.find((item) => item.id === budget.categoryId)
              const percent = budget.limitBase ? Math.max(0, Math.min(100, budget.spentBase / budget.limitBase * 100)) : 0
              return <article key={budget.id} className={budget.remainingBase < 0 ? 'is-over-budget' : ''}><div><strong>{category?.name ?? 'Category'}</strong><span>{displayBookMoney(budget.spentBase)} / {displayBookMoney(budget.limitBase)}</span><div className="accounting-budget-row-actions"><button type="button" aria-label={`Edit ${category?.name ?? 'budget'}`} onClick={() => setEditingBudget(budget)}><Pencil size={11} /></button><button type="button" aria-label={`Delete ${category?.name ?? 'budget'}`} onClick={() => { if (window.confirm(`Delete the ${category?.name ?? 'category'} limit for ${budget.month}? Transactions and the category will stay intact.`)) void act(() => window.transcendence.accounting.deleteBudget(budget.id), 'Monthly budget deleted.') }}><Trash2 size={11} /></button></div></div><div className="accounting-progress"><i style={{ width: `${percent}%` }} /></div><small>{budget.remainingBase < 0 ? `${displayBookMoney(Math.abs(budget.remainingBase))} over budget` : `${displayBookMoney(budget.remainingBase)} left`} · pace {displayBookMoney(budget.paceBase)}</small></article>
            })}{!dashboard.budgets.length && <Empty>No budget limits for this month.</Empty>}</div>
          </Card>
          <Card className="accounting-section accounting-fx-card">
            <div className="accounting-section-heading"><div><span>Latest reference rate</span><h2>USD ↔ VND converter</h2></div><Button variant="ghost" disabled={busy} aria-label="Refresh USD VND rate" onClick={() => void loadFxQuote(true)}><RefreshCw size={14} /></Button></div>
            <div className="accounting-fx-inputs"><Field label="USD" inputMode="decimal" value={usdAmount} onChange={(event) => changeFxAmount('USD', event.target.value)} /><span>⇄</span><Field label="VND" inputMode="decimal" value={vndAmount} onChange={(event) => changeFxAmount('VND', event.target.value)} /></div>
            {fxQuote && <small>1 USD = {Number(fxQuote.rate).toLocaleString('vi-VN', { maximumFractionDigits: 2 })} VND · {fxQuote.rateDate}{fxQuote.stale ? ' · cached/offline' : ''} · Frankfurter reference</small>}
            <ErrorNotice error={fxError} />
          </Card>
          <Card className="accounting-section">
            <div className="accounting-section-heading"><div><span>Exports</span><h2>Reports</h2></div><Download size={16} /></div>
            <div className="accounting-export-grid">{(['transactions', 'ledger', 'balances', 'budgets', 'cashflow'] as const).map((kind) => <Button key={kind} variant="secondary" onClick={() => void act(() => window.transcendence.accounting.exportCsv(kind, dashboard.selectedBookId), `${kind} CSV exported.`)}>{kind}</Button>)}</div>
            <Button className="full-button" variant="ghost" onClick={() => void act(() => window.transcendence.accounting.exportJson(), 'Accounting JSON exported.')}><FileJson size={14} /> Accounting JSON</Button>
          </Card>
          {dashboard.conflicts.length > 0 && <Card className="accounting-section" tone="warning"><div className="accounting-section-heading"><div><span>Needs review</span><h2>Sync conflicts</h2></div></div>{dashboard.conflicts.map((conflict) => <article className="accounting-conflict" key={conflict.id}><strong>{conflict.entityType}</strong><small>Both PCs edited this at the same revision.</small><div><Button variant="secondary" onClick={() => void act(() => window.transcendence.accounting.resolveConflict(conflict.id, 'local'), 'Kept this PC version.')}>Keep this PC</Button><Button variant="secondary" onClick={() => void act(() => window.transcendence.accounting.resolveConflict(conflict.id, 'incoming'), 'Used incoming version.')}>Use incoming</Button></div></article>)}</Card>}
        </aside>
      </section>

      <TransactionModal key={transactionKind ?? 'closed'} kind={transactionKind} dashboard={dashboard} fxQuote={fxQuote} onClose={() => setTransactionKind(undefined)} onSaved={async () => { setTransactionKind(undefined); await load() }} />
      <SetupModal key={dashboard.selectedBookId} open={settingsOpen} onClose={() => setSettingsOpen(false)} dashboard={dashboard} metrics={preset.data?.metrics ?? []} onSaved={async () => { await load() }} />
      <BudgetGoalModal key={editingBudgetGoal?.id ?? 'new-budget-goal'} open={budgetGoalEditorOpen} goal={editingBudgetGoal} goals={dashboard.budgetGoals} accounts={dashboard.availableAccounts} onClose={() => setBudgetGoalEditorOpen(false)} onSaved={async () => { setBudgetGoalEditorOpen(false); await load() }} />
      <BucketLedgerModal open={bucketLedgerOpen} dashboard={dashboard} onClose={() => setBucketLedgerOpen(false)} onSaved={async () => { await load() }} />
      <BudgetFundingModal key={fundingAction?.id ?? 'closed-funding'} action={fundingAction} dashboard={dashboard} fxQuote={fxQuote} onClose={() => setFundingAction(undefined)} onSaved={async () => { setFundingAction(undefined); await load() }} />
      <MonthlyBudgetModal key={editingBudget?.id ?? 'closed-budget'} budget={editingBudget} dashboard={dashboard} onClose={() => setEditingBudget(undefined)} onSaved={async () => { setEditingBudget(undefined); await load() }} />
      <KpiSettingsModal key={`kpi-${dashboard.selectedBookId}`} open={kpiSettingsOpen} onClose={() => setKpiSettingsOpen(false)} dashboard={dashboard} metrics={preset.data?.metrics ?? []} onSaved={async () => { await load() }} />
    </div>
  )
}

function Summary({ label, value, icon, tone = 'neutral' }: { label: string; value: string; icon: React.ReactNode; tone?: 'neutral' | 'good' | 'bad' }) {
  return <Card className={`accounting-summary accounting-${tone}`}><div>{icon}<span>{label}</span></div><strong>{value}</strong></Card>
}

function AccountIcon({ account }: { account: MoneyAccount }) {
  if (account.kind === 'bank') return <Landmark size={15} />
  if (account.kind === 'platform') return <Building2 size={15} />
  return <WalletCards size={15} />
}

function EntryRow({ entry, account, amount, onPost, onReverse, onDelete }: { entry: JournalEntry; account: string; amount: string; onPost: () => void; onReverse: () => void; onDelete: () => void }) {
  const canDelete = entry.status === 'reversed' || entry.kind === 'reversal'
  return <tr><td>{new Date(entry.occurredAt).toLocaleDateString()}</td><td><strong>{entry.description}</strong><small>{entry.id.slice(0, 8)}</small></td><td><strong>{account}</strong></td><td>{entry.kind.replace('_', ' ')}</td><td>{amount}</td><td><StatusBadge tone={entry.status === 'posted' ? 'good' : entry.status === 'draft' ? 'warning' : 'neutral'}>{entry.status}</StatusBadge></td><td>{entry.status === 'draft' ? <Button variant="ghost" onClick={onPost}>Post</Button> : entry.status === 'posted' && entry.kind !== 'reversal' ? <Button variant="ghost" onClick={onReverse}>Reverse</Button> : canDelete ? <Button variant="danger" aria-label={`Delete ${entry.description}`} onClick={onDelete}><Trash2 size={12} /> Delete</Button> : null}</td></tr>
}

function budgetGoalAmount(minor: number | undefined, currency: string): string {
  return minor && minor > 0 ? String(minor / 10 ** (scales[currency] ?? 2)) : ''
}

function BudgetGoalModal({ open, goal, goals, accounts, onClose, onSaved }: { open: boolean; goal?: AccountingBudgetGoal; goals: AccountingBudgetGoal[]; accounts: MoneyAccount[]; onClose: () => void; onSaved: () => Promise<void> }) {
  const [draft, setDraft] = useState<AccountingBudgetGoalInput>(() => ({
    id: goal?.id,
    name: goal?.name ?? '',
    mode: goal?.mode ?? 'accumulate',
    allocationType: goal?.allocationType ?? 'fixed',
    currency: goal?.currency ?? 'VND',
    target: budgetGoalAmount(goal?.targetMinor, goal?.currency ?? 'VND'),
    percent: (goal?.percentBasisPoints ?? 0) / 100,
    cap: budgetGoalAmount(goal?.capMinor, goal?.currency ?? 'VND'),
    priority: goal?.priority ?? (goals.length + 1) * 10,
    prerequisiteGoalId: goal?.prerequisiteGoalId,
    destinationAccountId: goal?.destinationAccountId,
    enabled: goal?.enabled ?? true
  }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const fixed = draft.mode === 'refill' || draft.allocationType === 'fixed'

  async function save(): Promise<void> {
    setBusy(true); setError(undefined)
    try { await window.transcendence.accounting.saveBudgetGoal(draft); await onSaved() }
    catch (caught) { setError(caught) }
    finally { setBusy(false) }
  }

  async function archive(): Promise<void> {
    if (!goal || !window.confirm(`Archive ${goal.name}? Move any remaining balance through Bucket Ledger first.`)) return
    setBusy(true); setError(undefined)
    try { await window.transcendence.accounting.archiveBudgetGoal(goal.id); await onSaved() }
    catch (caught) { setError(caught) }
    finally { setBusy(false) }
  }

  return <Modal open={open} onOpenChange={(value) => !value && onClose()} title={goal ? `Edit ${goal.name}` : 'Add Budget Goal'} description="Choose how month-end profit enters this virtual bucket. Real account balances stay unchanged.">
    <div className="stack-form">
      <Field required label="Bucket name" value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} />
      <div className="two-column">
        <label className="field"><span>Behavior</span><select value={draft.mode} onChange={(event) => setDraft({ ...draft, mode: event.target.value as AccountingBudgetGoal['mode'], allocationType: event.target.value === 'refill' ? 'fixed' : draft.allocationType })}><option value="refill">Refill to target</option><option value="accumulate">Accumulate</option></select></label>
        <label className="field"><span>Allocation</span><select disabled={draft.mode === 'refill'} value={draft.mode === 'refill' ? 'fixed' : draft.allocationType} onChange={(event) => setDraft({ ...draft, allocationType: event.target.value as AccountingBudgetGoal['allocationType'] })}><option value="fixed">Fixed each month</option><option value="percent">Percent of profit</option><option value="remainder">Remaining profit</option></select></label>
      </div>
      <div className="two-column">
        <label className="field"><span>Currency</span><select value={draft.currency} onChange={(event) => setDraft({ ...draft, currency: event.target.value as AccountingBudgetGoal['currency'], target: '', cap: '' })}><option value="VND">VND</option><option value="USD">USD</option></select></label>
        <Field required label="Priority" type="number" min="1" value={draft.priority} onChange={(event) => setDraft({ ...draft, priority: Math.max(1, Number(event.target.value) || 1) })} />
      </div>
      {fixed && <Field required label={draft.mode === 'refill' ? 'Refill target' : 'Fixed amount each month'} inputMode="decimal" value={draft.target} onChange={(event) => setDraft({ ...draft, target: event.target.value })} />}
      {draft.mode === 'accumulate' && draft.allocationType === 'percent' && <Field required label="Percent of monthly profit" type="number" min="0.01" max="100" step="0.01" value={draft.percent} onChange={(event) => setDraft({ ...draft, percent: Math.max(0, Number(event.target.value) || 0) })} />}
      <Field label="Maximum balance" hint="Leave blank for no cap." inputMode="decimal" value={draft.cap} onChange={(event) => setDraft({ ...draft, cap: event.target.value })} />
      <label className="field"><span>Wait until another bucket is full</span><select value={draft.prerequisiteGoalId ?? ''} onChange={(event) => setDraft({ ...draft, prerequisiteGoalId: event.target.value || undefined })}><option value="">No prerequisite</option>{goals.filter((item) => item.id !== goal?.id && item.capMinor !== undefined).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label className="field"><span>Destination account</span><select value={draft.destinationAccountId ?? ''} onChange={(event) => setDraft({ ...draft, destinationAccountId: event.target.value || undefined })}><option value="">Choose later</option>{accounts.map((account) => <option key={account.id} value={account.id}>{account.name} · {account.currency}</option>)}</select><small>Where this money should physically live. Shared accounts can hold several virtual buckets.</small></label>
      <label className="check-row"><input type="checkbox" checked={draft.enabled} onChange={(event) => setDraft({ ...draft, enabled: event.target.checked })} /> Include at month-end</label>
      {goal && <div className="accounting-bucket-balance-note"><span>Current bucket balance</span><strong>{money(goal.balanceMinor, goal.currency)}</strong><small>Move this balance through Bucket Ledger so every adjustment has an equal destination.</small></div>}
      <ErrorNotice error={error} />
      <div className="accounting-modal-actions">{goal && <Button variant="danger" disabled={busy} onClick={() => void archive()}><Trash2 size={13} /> Archive</Button>}<span /><Button variant="ghost" onClick={onClose}>Cancel</Button><Button disabled={busy || !draft.name.trim()} onClick={() => void save()}>{busy ? 'Saving…' : 'Save Budget Goal'}</Button></div>
    </div>
  </Modal>
}

function BucketLedgerModal({ open, dashboard, onClose, onSaved }: { open: boolean; dashboard: AccountingDashboard; onClose: () => void; onSaved: () => Promise<void> }) {
  const [sourceGoalId, setSourceGoalId] = useState('')
  const [destinationGoalId, setDestinationGoalId] = useState('')
  const [amount, setAmount] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const source = dashboard.budgetGoals.find((goal) => goal.id === sourceGoalId)
  const destinationOptions = dashboard.budgetGoals.filter((goal) => goal.id !== sourceGoalId && (!source || goal.currency === source.currency))
  const name = (id?: string): string => dashboard.budgetGoals.find((goal) => goal.id === id)?.name ?? 'Monthly profit pool'

  async function move(): Promise<void> {
    setBusy(true); setError(undefined)
    try {
      await window.transcendence.accounting.moveBudgetGoalFunds({ sourceGoalId, destinationGoalId, amount, note })
      setAmount(''); setNote('')
      await onSaved()
    } catch (caught) { setError(caught) }
    finally { setBusy(false) }
  }

  return <Modal open={open} onOpenChange={(value) => !value && onClose()} title="Bucket Ledger" description="Reallocate saved bucket money without changing total cash, revenue, profit, or bank balances.">
    <div className="stack-form">
      <div className="two-column"><label className="field"><span>Move from</span><select value={sourceGoalId} onChange={(event) => { setSourceGoalId(event.target.value); setDestinationGoalId('') }}><option value="">Select bucket</option>{dashboard.budgetGoals.filter((goal) => goal.balanceMinor > 0).map((goal) => <option key={goal.id} value={goal.id}>{goal.name} · {money(goal.balanceMinor, goal.currency)}</option>)}</select></label><label className="field"><span>Move to</span><select disabled={!sourceGoalId} value={destinationGoalId} onChange={(event) => setDestinationGoalId(event.target.value)}><option value="">Select destination</option>{destinationOptions.map((goal) => <option key={goal.id} value={goal.id}>{goal.name}</option>)}</select></label></div>
      <Field label={`Amount${source ? ` (${source.currency})` : ''}`} inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} />
      <Field label="Note" value={note} onChange={(event) => setNote(event.target.value)} placeholder="Why you moved this money" />
      <ErrorNotice error={error} />
      <Button disabled={busy || !sourceGoalId || !destinationGoalId || !amount} onClick={() => void move()}>{busy ? 'Moving…' : 'Move bucket funds'}</Button>
      <div className="accounting-bucket-ledger-list">{dashboard.budgetBucketLedger.map((entry) => <article key={entry.id}><div><strong>{entry.kind === 'month_end_allocation' ? `Profit pool → ${name(entry.destinationGoalId)}` : `${name(entry.sourceGoalId)} → ${name(entry.destinationGoalId)}`}</strong><span>{money(entry.amountMinor, entry.currency)}</span></div><small>{entry.month} · {entry.note}</small></article>)}{!dashboard.budgetBucketLedger.length && <Empty>No bucket movements yet.</Empty>}</div>
    </div>
  </Modal>
}

function fundingAmount(action: AccountingBudgetFundingAction | undefined, account: MoneyAccount | undefined, fxQuote?: AccountingFxQuote): string {
  if (!action || !account) return ''
  if (account.currency === action.currency) return String(action.amountMinor / 10 ** (scales[action.currency] ?? 2))
  if (account.currency === 'USD') return String(action.sourceBaseMinor / 100)
  if (account.currency === 'USDT') return String(action.sourceBaseMinor / 100)
  const rate = Number(fxQuote?.rate)
  if (account.currency === 'VND' && action.currency === 'USD' && Number.isFinite(rate)) return String(Math.round(action.amountMinor / 100 * rate))
  return ''
}

function accountRateToBook(account: MoneyAccount | undefined, dashboard: AccountingDashboard, fxQuote?: AccountingFxQuote): string {
  if (!account) return ''
  const base = dashboard.books.find((book) => book.id === account.bookId)?.baseCurrency
  if (!base || base === account.currency) return ''
  const rate = Number(fxQuote?.rate)
  if (account.currency === 'USDT' && base === 'USD') return '1'
  if ((account.currency === 'USD' || account.currency === 'USDT') && base === 'VND' && Number.isFinite(rate)) return String(rate)
  if (account.currency === 'VND' && base === 'USD' && Number.isFinite(rate) && rate > 0) return String(1 / rate)
  return ''
}

function BudgetFundingModal({ action, dashboard, fxQuote, onClose, onSaved }: { action?: AccountingBudgetFundingAction; dashboard: AccountingDashboard; fxQuote?: AccountingFxQuote; onClose: () => void; onSaved: () => Promise<void> }) {
  const destination = dashboard.availableAccounts.find((account) => account.id === action?.destinationAccountId)
  const goal = dashboard.budgetGoals.find((item) => item.id === action?.budgetGoalId)
  const [form, setForm] = useState(() => ({ sourceAccountId: '', sourceAmount: '', destinationAmount: fundingAmount(action, destination, fxQuote), feeAmount: '', sourceRateToBase: '', destinationRateToBase: accountRateToBook(destination, dashboard, fxQuote), occurredAt: localInputDate() }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const source = dashboard.availableAccounts.find((account) => account.id === form.sourceAccountId)
  const sameAccount = Boolean(source && destination && source.id === destination.id)
  const sourceBook = dashboard.books.find((book) => book.id === source?.bookId)
  const destinationBook = dashboard.books.find((book) => book.id === destination?.bookId)
  if (!action) return null
  const actionId = action.id

  function selectSource(sourceAccountId: string): void {
    const nextSource = dashboard.availableAccounts.find((account) => account.id === sourceAccountId)
    setForm((current) => ({
      ...current,
      sourceAccountId,
      sourceAmount: fundingAmount(action, nextSource, fxQuote),
      destinationAmount: fundingAmount(action, destination, fxQuote),
      sourceRateToBase: accountRateToBook(nextSource, dashboard, fxQuote),
      destinationRateToBase: accountRateToBook(destination, dashboard, fxQuote)
    }))
  }

  async function submit(event: FormEvent): Promise<void> {
    event.preventDefault()
    setBusy(true); setError(undefined)
    try {
      await window.transcendence.accounting.fundBudgetGoal({ id: actionId, ...form })
      await onSaved()
    } catch (caught) { setError(caught) }
    finally { setBusy(false) }
  }

  return <Modal open onOpenChange={(open) => !open && onClose()} title={`Fund ${goal?.name ?? 'Budget Goal'}`} description={`${money(action.amountMinor, action.currency)} was reserved from ${action.month}. Confirm where the real money now lives.`}>
    <form className="stack-form" onSubmit={(event) => void submit(event)}>
      <div className="accounting-funding-destination"><span>Destination</span><strong>{destination?.name ?? 'Assign an account first'}</strong><small>{destination ? `${destination.currency} · ${destinationBook?.name ?? ''}` : ''}</small></div>
      <label className="field"><span>Fund from</span><select required value={form.sourceAccountId} onChange={(event) => selectSource(event.target.value)}><option value="">Select source account</option>{dashboard.availableAccounts.map((account) => <option key={account.id} value={account.id}>{account.name} · {account.currency} · {dashboard.books.find((book) => book.id === account.bookId)?.name}</option>)}</select></label>
      {sameAccount
        ? <div className="accounting-bucket-balance-note"><span>Virtual reservation</span><strong>No bank transfer needed</strong><small>The allocation is already held in {destination?.name}. Confirming only clears this pending action.</small></div>
        : <>
          <div className="two-column"><Field required label={`Actually sent${source ? ` (${source.currency})` : ''}`} inputMode="decimal" value={form.sourceAmount} onChange={(event) => setForm({ ...form, sourceAmount: event.target.value })} /><Field required label={`Actually received${destination ? ` (${destination.currency})` : ''}`} inputMode="decimal" value={form.destinationAmount} onChange={(event) => setForm({ ...form, destinationAmount: event.target.value })} /></div>
          <Field label={`Fee${source ? ` (${source.currency})` : ''}`} inputMode="decimal" placeholder="0" value={form.feeAmount} onChange={(event) => setForm({ ...form, feeAmount: event.target.value })} />
          {source && sourceBook?.baseCurrency !== source.currency && <Field required label={`${source.currency} → ${sourceBook?.baseCurrency} rate`} inputMode="decimal" value={form.sourceRateToBase} onChange={(event) => setForm({ ...form, sourceRateToBase: event.target.value })} />}
          {destination && destinationBook?.baseCurrency !== destination.currency && <Field required label={`${destination.currency} → ${destinationBook?.baseCurrency} rate`} inputMode="decimal" value={form.destinationRateToBase} onChange={(event) => setForm({ ...form, destinationRateToBase: event.target.value })} />}
        </>}
      <Field required label="Transfer date" type="datetime-local" value={form.occurredAt} onChange={(event) => setForm({ ...form, occurredAt: event.target.value })} />
      <ErrorNotice error={error} />
      <div className="accounting-modal-actions"><Button variant="ghost" type="button" onClick={onClose}>Cancel</Button><Button disabled={busy || !form.sourceAccountId || (!sameAccount && (!form.sourceAmount || !form.destinationAmount))} type="submit">{busy ? 'Posting…' : sameAccount ? 'Confirm reserved' : 'Post funding transfer'}</Button></div>
    </form>
  </Modal>
}

function MonthlyBudgetModal({ budget, dashboard, onClose, onSaved }: { budget?: MonthlyBudget; dashboard: AccountingDashboard; onClose: () => void; onSaved: () => Promise<void> }) {
  const book = dashboard.books.find((item) => item.id === dashboard.selectedBookId)
  const [draft, setDraft] = useState<AccountingBudgetInput>(() => ({ id: budget?.id, bookId: budget?.bookId ?? dashboard.selectedBookId, categoryId: budget?.categoryId ?? '', month: budget?.month ?? dashboard.month, limit: budget ? String(budget.limitBase / 10 ** (scales[book?.baseCurrency ?? 'USD'] ?? 2)) : '' }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  if (!budget) return null
  const budgetId = budget.id
  const categories = dashboard.categories.filter((category) => category.kind === 'expense')

  async function save(event: FormEvent): Promise<void> {
    event.preventDefault(); setBusy(true); setError(undefined)
    try { await window.transcendence.accounting.saveBudget(draft); await onSaved() }
    catch (caught) { setError(caught) }
    finally { setBusy(false) }
  }

  async function remove(): Promise<void> {
    if (!window.confirm('Delete this monthly limit? Transactions and its category will stay intact.')) return
    setBusy(true); setError(undefined)
    try { await window.transcendence.accounting.deleteBudget(budgetId); await onSaved() }
    catch (caught) { setError(caught) }
    finally { setBusy(false) }
  }

  return <Modal open onOpenChange={(open) => !open && onClose()} title="Edit monthly budget" description="Change this month’s category limit or delete it without touching any transactions.">
    <form className="stack-form" onSubmit={(event) => void save(event)}>
      <label className="field"><span>Expense category</span><select required value={draft.categoryId} onChange={(event) => setDraft({ ...draft, categoryId: event.target.value })}>{categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label>
      <div className="two-column"><Field required type="month" label="Month" value={draft.month} onChange={(event) => setDraft({ ...draft, month: event.target.value })} /><Field required label={`Limit (${book?.baseCurrency ?? 'USD'})`} inputMode="decimal" value={draft.limit} onChange={(event) => setDraft({ ...draft, limit: event.target.value })} /></div>
      <ErrorNotice error={error} />
      <div className="accounting-modal-actions"><Button variant="danger" type="button" disabled={busy} onClick={() => void remove()}><Trash2 size={12} /> Delete</Button><span /><Button variant="ghost" type="button" onClick={onClose}>Cancel</Button><Button disabled={busy} type="submit">{busy ? 'Saving…' : 'Save changes'}</Button></div>
    </form>
  </Modal>
}

function TransactionModal({ kind, dashboard, fxQuote, onClose, onSaved }: { kind?: TransactionKind; dashboard: AccountingDashboard; fxQuote?: AccountingFxQuote; onClose: () => void; onSaved: () => Promise<void> }) {
  const [form, setForm] = useState({ description: '', amount: '', destinationAmount: '', feeAmount: '', accountId: '', sourceAccountId: '', destinationAccountId: '', categoryId: '', sourceRateToBase: '', destinationRateToBase: '', occurredAt: localInputDate(), status: 'posted' as 'posted' | 'draft' })
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  if (!kind) return null
  const selectedBook = dashboard.books.find((book) => book.id === dashboard.selectedBookId)!
  const activeAccounts = dashboard.accounts
  const availableAccounts = dashboard.availableAccounts
  const categoryKind = kind === 'income' ? 'income' : 'expense'
  const categories = dashboard.categories.filter((category) => category.kind === categoryKind && !category.systemKey)
  const fallbackCategories = categories.length ? categories : dashboard.categories.filter((category) => category.kind === categoryKind)
  const selectedAccount = availableAccounts.find((account) => account.id === (form.accountId || form.sourceAccountId))
  const selectedDestination = availableAccounts.find((account) => account.id === form.destinationAccountId)
  const needsSourceRate = selectedAccount && selectedAccount.currency !== selectedBook.baseCurrency
  const transfer = kind === 'transfer' || kind === 'exchange'
  const autoConvertible = Boolean(fxQuote && selectedAccount && selectedDestination && new Set([selectedAccount.currency, selectedDestination.currency]).size === 2 && [selectedAccount.currency, selectedDestination.currency].every((currency) => currency === 'USD' || currency === 'VND'))

  function updateTransferAmount(side: 'source' | 'destination', value: string): void {
    setForm((current) => {
      const next = { ...current, [side === 'source' ? 'amount' : 'destinationAmount']: value }
      const source = availableAccounts.find((account) => account.id === current.sourceAccountId)
      const destination = availableAccounts.find((account) => account.id === current.destinationAccountId)
      const rate = Number(fxQuote?.rate)
      const numeric = Number(value.replaceAll(',', ''))
      if (!source || !destination || !Number.isFinite(rate) || !Number.isFinite(numeric) || numeric < 0) return next
      const pair = `${source.currency}:${destination.currency}`
      if (side === 'source' && pair === 'USD:VND') next.destinationAmount = String(Math.round(numeric * rate))
      if (side === 'source' && pair === 'VND:USD') next.destinationAmount = String(Number((numeric / rate).toFixed(2)))
      if (side === 'destination' && pair === 'USD:VND') next.amount = String(Number((numeric / rate).toFixed(2)))
      if (side === 'destination' && pair === 'VND:USD') next.amount = String(Math.round(numeric * rate))
      return next
    })
  }

  function updateTransferAccount(side: 'source' | 'destination', accountId: string): void {
    setForm((current) => {
      const next = { ...current, [side === 'source' ? 'sourceAccountId' : 'destinationAccountId']: accountId }
      const sourceId = side === 'source' ? accountId : current.sourceAccountId
      const destinationId = side === 'destination' ? accountId : current.destinationAccountId
      const source = availableAccounts.find((account) => account.id === sourceId)
      const destination = availableAccounts.find((account) => account.id === destinationId)
      const sourceAmount = Number(current.amount.replaceAll(',', ''))
      const rate = Number(fxQuote?.rate)
      if (!source || !destination || !Number.isFinite(sourceAmount) || sourceAmount < 0) return next
      if (source.currency === destination.currency) next.destinationAmount = current.amount
      if (Number.isFinite(rate) && source.currency === 'USD' && destination.currency === 'VND') next.destinationAmount = String(Math.round(sourceAmount * rate))
      if (Number.isFinite(rate) && source.currency === 'VND' && destination.currency === 'USD') next.destinationAmount = String(Number((sourceAmount / rate).toFixed(2)))
      return next
    })
  }
  async function submit(event: FormEvent): Promise<void> {
    event.preventDefault()
    setBusy(true); setError(undefined)
    try {
      const input: AccountingTransactionInput = {
        kind: transfer ? (kind === 'exchange' ? 'exchange' : 'transfer') : kind as TransactionKind,
        bookId: dashboard.selectedBookId, occurredAt: new Date(form.occurredAt).toISOString(), description: form.description,
        status: form.status, accountId: form.accountId || undefined, sourceAccountId: form.sourceAccountId || undefined,
        destinationAccountId: form.destinationAccountId || undefined, categoryId: form.categoryId || undefined,
        amount: form.amount, destinationAmount: form.destinationAmount || undefined, feeAmount: form.feeAmount || undefined,
        sourceRateToBase: form.sourceRateToBase || undefined, destinationRateToBase: form.destinationRateToBase || undefined,
        rateAsOf: new Date(form.occurredAt).toISOString()
      }
      await window.transcendence.accounting.post(input)
      await onSaved()
    } catch (caught) { setError(caught) } finally { setBusy(false) }
  }
  const field = (name: keyof typeof form) => ({ value: form[name], onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm((current) => ({ ...current, [name]: event.target.value })) })
  return <Modal open onOpenChange={(open) => !open && onClose()} title={transactionTitles[kind]} description="Amounts are stored in each account's native currency; the ledger balances in the book currency."><form className="stack-form" onSubmit={(event) => void submit(event)}><div className="two-column"><Field required label="Description" {...field('description')} /><Field required label="Date and time" type="datetime-local" {...field('occurredAt')} /></div>{transfer ? <><label className="field"><span>From</span><select required value={form.sourceAccountId} onChange={(event) => updateTransferAccount('source', event.target.value)}><option value="">Select account</option>{activeAccounts.map((account) => <option key={account.id} value={account.id}>{account.name} · {account.currency}</option>)}</select></label><label className="field"><span>To</span><select required value={form.destinationAccountId} onChange={(event) => updateTransferAccount('destination', event.target.value)}><option value="">Select destination</option>{availableAccounts.filter((account) => account.id !== form.sourceAccountId).map((account) => <option key={account.id} value={account.id}>{account.name} · {account.currency} · {dashboard.books.find((book) => book.id === account.bookId)?.name}</option>)}</select></label><div className="two-column"><Field required label={`Amount sent${selectedAccount ? ` (${selectedAccount.currency})` : ''}`} inputMode="decimal" value={form.amount} onChange={(event) => updateTransferAmount('source', event.target.value)} /><Field required label={`Amount received${selectedDestination ? ` (${selectedDestination.currency})` : ''}`} inputMode="decimal" value={form.destinationAmount} onChange={(event) => updateTransferAmount('destination', event.target.value)} /></div>{autoConvertible && <small className="accounting-auto-rate">Auto-converted at 1 USD = {Number(fxQuote?.rate).toLocaleString('vi-VN')} VND. Replace the received amount with the actual settlement amount if it differs.</small>}</> : <><label className="field"><span>Account</span><select required {...field('accountId')}><option value="">Select account</option>{activeAccounts.map((account) => <option key={account.id} value={account.id}>{account.name} · {account.currency}</option>)}</select></label>{kind !== 'opening' && <label className="field"><span>{categoryKind} category</span><select required {...field('categoryId')}><option value="">Select category</option>{fallbackCategories.map((category) => { const budget = dashboard.budgets.find((item) => item.categoryId === category.id); return <option key={category.id} value={category.id}>{category.name}{budget ? ` · ${money(budget.remainingBase, selectedBook.baseCurrency)} left` : ''}</option> })}</select></label>}<Field required label="Amount" inputMode="decimal" {...field('amount')} /></>}{(kind === 'income' || transfer) && <Field label="Fee deducted" inputMode="decimal" placeholder="0" {...field('feeAmount')} />}{needsSourceRate && <Field required label={`${selectedAccount.currency} → ${selectedBook.baseCurrency} rate`} hint={`Book currency received for 1 ${selectedAccount.currency}`} inputMode="decimal" {...field('sourceRateToBase')} />}{transfer && <Field label="Destination rate to its book currency" hint="Required when the destination account is not in its book currency." inputMode="decimal" {...field('destinationRateToBase')} />}<label className="check-row"><input type="checkbox" checked={form.status === 'draft'} onChange={(event) => setForm((current) => ({ ...current, status: event.target.checked ? 'draft' : 'posted' }))} /> Save as draft</label><ErrorNotice error={error} /><Button disabled={busy} type="submit">{form.status === 'draft' ? 'Save draft' : 'Post transaction'}</Button></form></Modal>
}

function SetupModal({ open, onClose, dashboard, metrics, onSaved }: { open: boolean; onClose: () => void; dashboard: AccountingDashboard; metrics: Array<{ id: string; name: string }>; onSaved: () => Promise<void> }) {
  const [account, setAccount] = useState<AccountingAccountInput>({ bookId: dashboard.selectedBookId, name: '', kind: 'bank', currency: dashboard.books.find((book) => book.id === dashboard.selectedBookId)?.baseCurrency ?? 'USD' })
  const [category, setCategory] = useState<AccountingCategoryInput>({ bookId: dashboard.selectedBookId, name: '', kind: 'expense' })
  const [budget, setBudget] = useState<AccountingBudgetInput>({ bookId: dashboard.selectedBookId, categoryId: '', month: dashboard.month, limit: '' })
  const [mapping, setMapping] = useState<AccountingMetricMapping>({ id: 'new', bookId: dashboard.selectedBookId, metricId: '', source: 'net_profit', enabled: true })
  const [error, setError] = useState<unknown>()
  async function save(work: () => Promise<unknown>): Promise<void> { setError(undefined); try { await work(); await onSaved() } catch (caught) { setError(caught) } }
  const expenses = dashboard.categories.filter((item) => item.kind === 'expense')
  return <Modal open={open} onOpenChange={(value) => !value && onClose()} title="Accounting setup" description="Add only the accounts and categories you actually use."><div className="accounting-setup-grid"><form className="stack-form" onSubmit={(event) => { event.preventDefault(); void save(() => window.transcendence.accounting.saveAccount(account)) }}><h3>Add account</h3><Field required label="Name" value={account.name} onChange={(event) => setAccount({ ...account, name: event.target.value })} /><div className="two-column"><label className="field"><span>Kind</span><select value={account.kind} onChange={(event) => setAccount({ ...account, kind: event.target.value as AccountingAccountInput['kind'] })}><option value="bank">Bank</option><option value="cash">Cash</option><option value="crypto">Crypto</option><option value="platform">Platform balance</option></select></label><Field required label="Currency" value={account.currency} onChange={(event) => setAccount({ ...account, currency: event.target.value.toUpperCase() })} /></div><Button type="submit">Add account</Button></form><form className="stack-form" onSubmit={(event) => { event.preventDefault(); void save(() => window.transcendence.accounting.saveCategory(category)) }}><h3>Add category</h3><Field required label="Name" value={category.name} onChange={(event) => setCategory({ ...category, name: event.target.value })} /><label className="field"><span>Type</span><select value={category.kind} onChange={(event) => setCategory({ ...category, kind: event.target.value as AccountingCategoryInput['kind'] })}><option value="expense">Expense</option><option value="income">Income</option></select></label><Button type="submit">Add category</Button></form><form className="stack-form" onSubmit={(event) => { event.preventDefault(); void save(() => window.transcendence.accounting.saveBudget(budget)) }}><h3>Monthly budget</h3><label className="field"><span>Expense category</span><select required value={budget.categoryId} onChange={(event) => setBudget({ ...budget, categoryId: event.target.value })}><option value="">Select category</option>{expenses.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><div className="two-column"><Field required type="month" label="Month" value={budget.month} onChange={(event) => setBudget({ ...budget, month: event.target.value })} /><Field required label="Limit" inputMode="decimal" value={budget.limit} onChange={(event) => setBudget({ ...budget, limit: event.target.value })} /></div><Button type="submit">Save budget</Button></form><form className="stack-form" onSubmit={(event) => { event.preventDefault(); void save(() => window.transcendence.accounting.saveMetricMapping({ ...mapping, id: crypto.randomUUID() })) }}><h3>Weekly KPI mapping</h3><label className="field"><span>Accounting total</span><select value={mapping.source} onChange={(event) => setMapping({ ...mapping, source: event.target.value as AccountingMetricMapping['source'] })}><option value="net_profit">Net profit</option><option value="gross_income">Gross income</option><option value="cash_received">Cash received</option></select></label><label className="field"><span>KPI</span><select required value={mapping.metricId} onChange={(event) => setMapping({ ...mapping, metricId: event.target.value })}><option value="">Select KPI</option>{metrics.map((metric) => <option key={metric.id} value={metric.id}>{metric.name}</option>)}</select></label><Button type="submit">Save mapping</Button></form></div><ErrorNotice error={error} /><div className="accounting-existing"><h3>Current accounts</h3>{dashboard.accounts.map((item) => <div key={item.id}><span>{item.name} · {item.currency}</span><Button variant="ghost" onClick={() => void save(() => window.transcendence.accounting.archiveAccount(item.id))}>Archive</Button></div>)}<h3>Custom categories</h3>{dashboard.categories.filter((item) => !item.systemKey).map((item) => <div key={item.id}><span>{item.name} · {item.kind}</span><Button variant="ghost" onClick={() => void save(() => window.transcendence.accounting.archiveCategory(item.id))}>Archive</Button></div>)}<h3>Weekly KPI mappings</h3>{dashboard.metricMappings.map((item) => <div key={item.id}><span>{item.source.replace('_', ' ')} → {metrics.find((metric) => metric.id === item.metricId)?.name ?? item.metricId}</span><Button variant="ghost" onClick={() => void save(() => window.transcendence.accounting.saveMetricMapping({ ...item, enabled: !item.enabled }))}>{item.enabled ? 'Disable' : 'Enable'}</Button></div>)}</div><div className="accounting-import-row"><Button variant="secondary" onClick={() => void save(() => window.transcendence.accounting.importJson())}>Import Accounting JSON</Button><small>Imports Accounting only. Existing goals, XP, HUDs, and timers are untouched.</small></div></Modal>
}

function KpiSettingsModal({ open, onClose, dashboard, metrics, onSaved }: { open: boolean; onClose: () => void; dashboard: AccountingDashboard; metrics: Array<{ id: string; name: string }>; onSaved: () => Promise<void> }) {
  const [source, setSource] = useState<AccountingMetricMapping['source']>('net_profit')
  const current = dashboard.metricMappings.find((item) => item.source === source)
  const [metricId, setMetricId] = useState(current?.metricId ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()

  function changeSource(next: AccountingMetricMapping['source']): void {
    setSource(next)
    setMetricId(dashboard.metricMappings.find((item) => item.source === next)?.metricId ?? '')
  }

  async function save(): Promise<void> {
    setBusy(true); setError(undefined)
    try {
      await window.transcendence.accounting.saveMetricMapping({ id: current?.id ?? crypto.randomUUID(), bookId: dashboard.selectedBookId, metricId, source, enabled: true })
      await onSaved()
    } catch (caught) { setError(caught) } finally { setBusy(false) }
  }

  async function toggle(item: AccountingMetricMapping): Promise<void> {
    setBusy(true); setError(undefined)
    try { await window.transcendence.accounting.saveMetricMapping({ ...item, enabled: !item.enabled }); await onSaved() }
    catch (caught) { setError(caught) } finally { setBusy(false) }
  }

  return <Modal open={open} onOpenChange={(value) => !value && onClose()} title="Accounting KPI settings" description="Choose which weekly Accounting totals update your existing metrics when you press Close / update week."><div className="stack-form"><label className="field"><span>Accounting total</span><select value={source} onChange={(event) => changeSource(event.target.value as AccountingMetricMapping['source'])}><option value="gross_income">Gross income</option><option value="net_profit">Net profit</option><option value="cash_received">Cash received</option></select></label><label className="field"><span>Update this metric</span><select required value={metricId} onChange={(event) => setMetricId(event.target.value)}><option value="">Select KPI / metric</option>{metrics.map((metric) => <option key={metric.id} value={metric.id}>{metric.name}</option>)}</select></label><Button disabled={busy || !metricId} onClick={() => void save()}>{current ? 'Update mapping' : 'Add mapping'}</Button><ErrorNotice error={error} /><div className="accounting-kpi-mappings"><h3>Current mappings</h3>{dashboard.metricMappings.map((item) => <article key={item.id}><div><strong>{item.source.replaceAll('_', ' ')}</strong><span>{metrics.find((metric) => metric.id === item.metricId)?.name ?? item.metricId}</span></div><Button variant="ghost" disabled={busy} onClick={() => void toggle(item)}>{item.enabled ? 'Disable' : 'Enable'}</Button></article>)}{!dashboard.metricMappings.length && <Empty>No Accounting metrics mapped yet.</Empty>}</div><small>Syncing never awards XP. The selected metrics are upserted and safely recalculated only at Weekly Close.</small></div></Modal>
}

export default AccountingPage
