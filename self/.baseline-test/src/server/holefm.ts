import { addDateKeyDays, localDateKey } from '../shared/dates.js'
import { moveTaskToDate } from '../shared/planning-period.js'
import { createHash } from 'node:crypto'
import { planningDay } from '../shared/planning-rows.js'
import type { EntityRecord } from '../shared/contracts.js'
import type { BusinessTest, ConquerProduction } from '../shared/business-tests.js'
import { isFunnelData, type FunnelData } from '../shared/funnel.js'
import { COMPANY_BOOK_ID } from '../main/accounting-service.js'
import { OrganizationError } from './organizations.js'
import { createSecretCipher, deriveKey } from './secret-box.js'
import type { ServerStore } from './store.js'
import type { WorkspaceRuntime } from './workspace.js'

// hole.fm Marketing in Self (owner 2026-10-15: "in the War map, the Goals page or any configuration page it automatically shows
// what the business did, with an optional button to add this goal / metric / task / project"). Marketing decides and measures;
// Self shows it read-only and lets a person add an item to their own plan. Each organization (an agency account) connects its
// own Marketing once with a Marketing API token; the token is stored encrypted for that organization only.
//
// What a person added keeps following Marketing: a metric gets the period-to-date reading each day, a goal keeps Marketing's
// target, and an added task is marked Done when Marketing clears it (Marketing's tasks clear themselves when the data is fixed).
// Items carry `holefmRef` ("kpi:<id>", "objective:<id>", "task:<id>", "macro:<n>") so they are updated, never duplicated.

export type BusinessKpi = { id: string; label: string; group?: string; period: 'week' | 'month'; start?: string; end?: string
  target: number | null; actual: number | null; status?: string; unit?: string; objective_id?: string }
export type BusinessTask = { id: string; title: string; detail: string; kind?: string; owner: string; owner_label: string; login: string; owner_title?: string; can_close: boolean }
export type PlanTask = { id: string; title: string; details: string; scheduled_date: string | null; status: string; kind?: string
  owner: string; owner_label: string; login: string; owner_title?: string; source_eligible?: boolean
  done_checks?: Array<{ text: string; done: boolean }>; done_evidence?: string }
export type PolarisRow = { key: string; label: string; macro?: string; value: number | null; target: number | null; status: string; basis?: string; maturity?: string | null; unit?: string }
export type BusinessView = {
  generated_at: string
  macro: { n?: string; name?: string; status?: string; exit?: string; phase?: string }
  one_thing: { title?: string; why?: string; steps: string[] }
  week: { label?: string; start?: string; end?: string }
  month: { key?: string; label?: string; start?: string; end?: string }
  kpis: BusinessKpi[]
  objectives: Array<{ id: string; title: string; macro?: string; start?: string; end?: string; kpi_ids: string[] }>
  tasks: BusinessTask[]
  /** Marketing's Weekly work planner: people's work this week and unscheduled work (closed by hand, so done syncs both ways). */
  plan?: { revision: string | null; week_start: string | null; tasks: PlanTask[] }
  conquer?: { accounts: Array<{ id: string; handle: string; column: string }>; tests: BusinessTest[]; production?: ConquerProduction | null; funnel?: Partial<Record<'7' | '30' | 'all', FunnelData>> }
  /** Subscribers / first buyers / NET per 1M views: a projection, Maturing until the sample is big enough. */
  polaris?: { window?: string; computed_at?: string; rows: PolarisRow[] } | null
  /** Real money per finished day (NET after fees) through the tracking links Marketing runs; Self posts it when the owner switches that on. */
  revenue?: { source: string; through: string | null; days: Array<{ date: string; usd: number }> } | null
  /** Hours worked this week per person, sent from Self (shown in Marketing; kept here for the panel). */
  hours?: { week_start: string | null; people: Array<{ id: string; label: string; title: string; hours: number }>; total: number }
}

const PLAN_OPEN = new Set(['planned', 'in_progress', 'blocked'])

const TOKEN = /^hfm_[A-Za-z0-9_-]{20,80}$/
const LINKED_DATABASES = ['db_goals', 'db_input_goals', 'db_metrics', 'db_projects', 'db_tasks'] as const

export class HoleFmBridge {
  private readonly cache = new Map<string, { at: number; view: BusinessView }>()

  constructor(private readonly store: ServerStore, private readonly masterKey: Buffer | undefined, private readonly baseUrl: string,
    private readonly fetchImpl: typeof fetch = fetch) {}

  private key(orgId: string): string { return `holefm_token:${orgId}` }

  private cipher(orgId: string) {
    if (!this.masterKey) throw new OrganizationError('This server cannot store connection keys.', 500)
    return createSecretCipher(deriveKey(this.masterKey, 'holefm-marketing-token', orgId))
  }

  connected(orgId: string): boolean { return Boolean(this.store.getSetting(this.key(orgId))) }

  private token(orgId: string): string | undefined {
    const stored = this.store.getSetting(this.key(orgId))
    return stored ? this.cipher(orgId).decrypt(Buffer.from(stored, 'base64')) : undefined
  }

  private async fetchView(token: string): Promise<BusinessView> {
    let response: Response
    try {
      response = await this.fetchImpl(`${this.baseUrl}/api/business-view`, { headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' }, signal: AbortSignal.timeout(30_000) })
    } catch {
      throw new OrganizationError('hole.fm Marketing did not answer. Try again in a minute.', 502)
    }
    if (response.status === 401) throw new OrganizationError('hole.fm refused the token. Make a new one in Marketing â†’ Settings â†’ Codex access.', 400)
    const body = await response.json().catch(() => null) as (BusinessView & { error?: string }) | null
    if (!response.ok || !body || !Array.isArray(body.kpis)) throw new OrganizationError(body?.error ?? 'hole.fm Marketing answered without its business view.', 502)
    return body
  }

  async connect(orgId: string, token: unknown): Promise<BusinessView> {
    const clean = String(token ?? '').trim()
    if (!TOKEN.test(clean)) throw new OrganizationError('Paste a Marketing API token (it starts with hfm_).')
    const view = await this.fetchView(clean)
    this.store.setSetting(this.key(orgId), this.cipher(orgId).encrypt(clean).toString('base64'))
    this.cache.set(orgId, { at: Date.now(), view })
    return view
  }

  disconnect(orgId: string): void {
    this.store.setSetting(this.key(orgId), '')
    this.cache.delete(orgId)
  }

  /** Marketing's funnel for a period (7 / 30 / all, or custom fromâ€“to). A custom range is computed there live (~20 s). */
  async funnel(orgId: string, period: string, from?: string | null, to?: string | null): Promise<FunnelData | undefined> {
    const token = this.token(orgId)
    if (!token) return undefined
    if (!['7', '30', 'all', 'custom'].includes(period)) throw new OrganizationError('Choose 7 days, 30 days, all time or a custom period.')
    const day = /^\d{4}-\d{2}-\d{2}$/
    if (period === 'custom' && !(day.test(String(from)) && day.test(String(to)))) throw new OrganizationError('A custom period needs a start and an end date.')
    const query = new URLSearchParams({ period, ...(period === 'custom' ? { from: String(from), to: String(to) } : {}) })
    let response: Response
    try {
      response = await this.fetchImpl(`${this.baseUrl}/api/funnel-period?${query}`, { headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' }, signal: AbortSignal.timeout(120_000) })
    } catch {
      throw new OrganizationError('hole.fm Marketing did not answer. Try again in a minute.', 502)
    }
    const body = await response.json().catch(() => null) as (FunnelData & { error?: string }) | null
    if (!response.ok || !isFunnelData(body)) throw new OrganizationError(body?.error ?? 'hole.fm Marketing needs the current Production funnel update.', response.status === 400 ? 400 : 502)
    return body
  }

  async view(orgId: string, fresh = false): Promise<BusinessView | undefined> {
    const hit = this.cache.get(orgId)
    if (hit && !fresh && Date.now() - hit.at < 60_000) return hit.view
    const token = this.token(orgId)
    if (!token) return undefined
    const view = await this.fetchView(token)
    this.cache.set(orgId, { at: Date.now(), view })
    return view
  }

  /**
   * Marketing's weekly posting numbers as the person's own weekly metrics (owner 2026-10-15: "Business KPIs in the HUD and the week
   * score"): pinned, with Marketing's weekly target and a daily reading, so the HUD KPI strip and the week score show them without
   * anyone adding them. Created once per KPI (a person who deletes one never gets it back); their target follows Marketing.
   */
  ensureAutoMetrics(workspace: WorkspaceRuntime, view: BusinessView): number {
    const database = workspace.database
    let changed = 0
    for (const kpi of view.kpis) {
      if (kpi.period !== 'week' || typeof kpi.target !== 'number' || !(kpi.target > 0)) continue
      const ref = `kpi:${kpi.id}`
      const existing = database.listWorkspaceRecords('db_metrics').find((metric) => metric.holefmRef === ref)
      if (existing) {
        if (existing.holefmAuto === true && existing.target !== kpi.target) {
          database.saveWorkspaceRecord('db_metrics', { ...existing, target: kpi.target, targetMin: kpi.target })
          changed += 1
        }
        continue
      }
      const flag = `holefm_auto_metric:${kpi.id}`
      if (database.getSetting(flag)) continue
      database.saveWorkspaceRecord('db_metrics', {
        id: `holefm-${kpi.id.replace(/[^A-Za-z0-9]+/g, '-')}`, title: kpi.label, status: 'Active', unit: '', valueType: 'number',
        direction: 'higher_better', aggregation: 'last', inputFrequency: 'weekly', showInTodayOutput: true,
        target: kpi.target, targetMin: kpi.target, holefmRef: ref, holefmAuto: true,
        notes: 'From hole.fm Marketing: this week so far. The reading and the weekly target update by themselves.'
      })
      database.setSetting(flag, '1')
      changed += 1
    }
    return changed
  }

  private revenueKey(orgId: string): string { return `holefm_revenue:${orgId}` }
  revenueOn(orgId: string): boolean { return this.store.getSetting(this.revenueKey(orgId)) === '1' }
  setRevenue(orgId: string, on: boolean): void { this.store.setSetting(this.revenueKey(orgId), on ? '1' : '0') }

  /**
   * Real revenue â†’ the shared Business book (owner 2026-10-15), only when the owner has switched it on and only from the owner's
   * own workspace: one income entry per finished day, with a fixed id per day, so a day is never posted twice and the rest of the
   * organization gets it through the Company book. Needs a USD account in the Business book; the owner can recategorize it later.
   */
  postRevenue(workspace: WorkspaceRuntime, view: BusinessView): { posted: number; note?: string } {
    const days = (view.revenue?.days ?? []).filter((day) => day.usd > 0)
    if (!days.length) return { posted: 0 }
    const dashboard = workspace.accounting.dashboard(COMPANY_BOOK_ID)
    const account = dashboard.accounts.find((item) => item.bookId === COMPANY_BOOK_ID && item.currency === 'USD' && !item.archived)
    const category = dashboard.categories.find((item) => item.bookId === COMPANY_BOOK_ID && item.kind === 'income' && item.systemKey === 'income_default')
      ?? dashboard.categories.find((item) => item.bookId === COMPANY_BOOK_ID && item.kind === 'income' && !item.archived)
    if (!account || !category) return { posted: 0, note: 'Add a USD account to the Business book first.' }
    let posted = 0
    for (const day of days) {
      try {
        workspace.accounting.post({ id: `holefm-net-${day.date}`, kind: 'income', bookId: COMPANY_BOOK_ID, occurredAt: `${day.date}T12:00:00.000Z`,
          description: `hole.fm Reels NET revenue ${day.date}`, accountId: account.id, categoryId: category.id, amount: day.usd.toFixed(2), status: 'posted' })
        posted += 1
      } catch { /* that day is already in the book (or is not postable): leave it */ }
    }
    return { posted }
  }

  private lastHoursPush = new Map<string, number>()

  /** This person's work hours this week â†’ Marketing (shown there under Team hours). At most every 10 minutes; failures are silent. */
  async pushHours(orgId: string, workspace: WorkspaceRuntime, who: { title: string; username: string }, view: BusinessView): Promise<void> {
    const token = this.token(orgId)
    const week = view.week
    if (!token || !week.start || !week.end) return
    const key = `${orgId}:${workspace.accountId}`
    if (Date.now() - (this.lastHoursPush.get(key) ?? 0) < 600_000) return
    this.lastHoursPush.set(key, Date.now())
    const report = workspace.database.getTimeTrackingReport({ start: week.start, end: week.end })
    const hours = Math.round(report.totalSeconds / 36) / 100
    await this.fetchImpl(`${this.baseUrl}/api/team-hours`, {
      method: 'POST', signal: AbortSignal.timeout(20_000),
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ week_start: week.start, title: who.title, username: who.username, hours,
        by_label: report.byLabel.filter((row) => row.totalSeconds > 0).slice(0, 8).map((row) => ({ label: row.labelTitle, hours: Math.round(row.totalSeconds / 36) / 100 })) })
    }).catch(() => undefined)
  }

  /** Assigned work appears in the person's own task system without a second manual import. */
  ensureAssignedPlanTasks(workspace: WorkspaceRuntime, view: BusinessView, mine: (task: PlanTask) => boolean): number {
    // An archived wrapper is the person's decision to hide this item. Active-only
    // readers omit it; importing that reference again would unarchive the same ID.
    const existing = new Set(workspace.database.listWorkspaceRecordWrappers('db_tasks')
      .map((wrapper) => String((wrapper.values as EntityRecord | undefined)?.holefmRef ?? '')))
    let added = 0
    for (const task of view.plan?.tasks ?? []) {
      const ref = `plan:${task.id}`
      if (!mine(task) || task.source_eligible === false || (!PLAN_OPEN.has(task.status) && task.status !== 'waiting') || existing.has(ref)) continue
      workspace.database.saveWorkspaceRecord('db_tasks', {
        id: `holefm-plan-${createHash('sha256').update(task.id).digest('hex').slice(0, 24)}`,
        title: task.title, status: task.scheduled_date ? 'Scheduled' : 'Backlog', scheduledStart: task.scheduled_date ?? undefined,
        scheduledEnd: task.scheduled_date ? addDateKeyDays(task.scheduled_date, 1) : undefined,
        calendarSyncStatus: task.scheduled_date ? 'pending' : 'local_only',
        taskType: 'Output', successCondition: task.details || 'Complete this work in hole.fm Marketing.',
        holefmRef: ref, holefmAuto: true, holefmPlanDate: task.scheduled_date,
        notes: 'Assigned to you in hole.fm Marketing. Workday and completion sync with its Weekly work planner.'
      })
      existing.add(ref)
      added += 1
    }
    if (added) for (const channel of ['planning:changed', 'hud:changed']) workspace.emit(channel, [])
    return added
  }

  /** Push completion and workday changes, only while Marketing still matches the last shared date. */
  async pushPlanChanges(orgId: string, workspace: WorkspaceRuntime): Promise<number> {
    const view = await this.view(orgId)
    const token = this.token(orgId)
    if (!view?.plan || !token) return 0
    const open = new Map(view.plan.tasks.filter((task) => PLAN_OPEN.has(task.status) || task.status === 'waiting').map((task) => [`plan:${task.id}`, task]))
    const due = workspace.database.listWorkspaceRecords('db_tasks').filter((task) => {
      const planned = open.get(String(task.holefmRef ?? ''))
      if (!planned || task.archived === true) return false
      return task.status === 'Done' ? task.holefmPlanSynced !== true
        : (task.holefmPlanDate ?? null) === (planned.scheduled_date ?? null) && (planningDay(task.scheduledStart) ?? null) !== (planned.scheduled_date ?? null)
    })
    let sent = 0
    let revision = view.plan.revision
    for (const task of due) {
      const planned = open.get(String(task.holefmRef))!
      // A tick in Self is completion evidence, but never claims unchecked source requirements were verified.
      const patch = task.status === 'Done' ? { status: 'done', done_evidence: String(task.completionEvidence || planned.done_evidence || 'Marked complete by the assignee in Self Transcendence.') }
        : { scheduled_date: planningDay(task.scheduledStart) ?? null }
      for (let attempt = 0; attempt < 2; attempt += 1) {
        if (!workspace.database.listWorkspaceRecords('db_tasks').some((record) => record.id === task.id)) break
        const requestId = `self-${createHash('sha256').update(`${planned.id}:${revision}:${JSON.stringify(patch)}`).digest('hex').slice(0, 48)}`
        const response = await this.fetchImpl(`${this.baseUrl}/api/work-planning`, {
          method: 'POST', signal: AbortSignal.timeout(30_000),
          headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ action: task.status === 'Done' ? 'status' : 'update', task_id: planned.id, patch, expected_revision: revision,
            request_id: requestId, reason: task.status === 'Done' ? 'Marked done in Self Transcendence' : 'Scheduled in Self Transcendence' })
        }).catch(() => undefined)
        const body = await response?.json().catch(() => null) as { ok?: boolean; revision?: string; code?: string; error?: string } | null
        if (response?.ok && body?.ok) {
          // The user may archive while the request is in flight. Never revive a
          // missing active record with the stale pre-request task, even on error.
          const current = workspace.database.listWorkspaceRecords('db_tasks').find((record) => record.id === task.id)
          if (!current) break
          workspace.database.saveWorkspaceRecord('db_tasks', { ...current, holefmPlanSyncError: undefined,
            ...(task.status === 'Done' ? { holefmPlanSynced: true } : { holefmPlanDate: patch.scheduled_date }) })
          revision = body.revision ?? revision
          sent += 1
          break
        }
        if (body?.code !== 'revision_conflict') {
          const current = workspace.database.listWorkspaceRecords('db_tasks').find((record) => record.id === task.id)
          if (!current) break
          workspace.database.saveWorkspaceRecord('db_tasks', { ...current, holefmPlanSyncError: String(body?.error || 'Marketing sync is pending. Refresh to retry.').slice(0, 240) })
          workspace.emit('planning:changed', [])
          break
        }
        const fresh = (await this.view(orgId, true))?.plan
        const current = fresh?.tasks.find((row) => row.id === planned.id)
        if (!current || (!PLAN_OPEN.has(current.status) && current.status !== 'waiting')) break
        // A competing date edit wins; the next feed will pull it into Self.
        if (task.status !== 'Done' && (current.scheduled_date ?? null) !== (planned.scheduled_date ?? null)) break
        revision = fresh?.revision ?? revision
      }
    }
    if (sent) this.cache.delete(orgId)
    return sent
  }

  /** Items this person added from hole.fm, by reference. */
  added(workspace: WorkspaceRuntime): Record<string, Array<{ databaseId: string; id: string; title: string; status?: string; syncError?: string }>> {
    const out: Record<string, Array<{ databaseId: string; id: string; title: string; status?: string; syncError?: string }>> = {}
    for (const databaseId of LINKED_DATABASES) {
      for (const record of workspace.database.listWorkspaceRecords(databaseId)) {
        const ref = typeof record.holefmRef === 'string' ? record.holefmRef : ''
        if (!ref || record.archived === true) continue
        ;(out[ref] ??= []).push({ databaseId, id: record.id, title: String(record.title ?? ''), status: typeof record.status === 'string' ? record.status : undefined,
          syncError: typeof record.holefmPlanSyncError === 'string' ? record.holefmPlanSyncError : undefined })
      }
    }
    return out
  }

  /** Keeps what this person added in step with Marketing. Returns how many items changed. */
  feed(workspace: WorkspaceRuntime, view: BusinessView, today = localDateKey()): number {
    const database = workspace.database
    const kpis = new Map(view.kpis.map((kpi) => [`kpi:${kpi.id}`, kpi]))
    const liveTasks = new Set(view.tasks.map((task) => `task:${task.id}`))
    let changed = 0
    for (const metric of database.listWorkspaceRecords('db_metrics')) {
      const kpi = kpis.get(String(metric.holefmRef ?? ''))
      if (!kpi || typeof kpi.actual !== 'number' || !Number.isFinite(kpi.actual)) continue
      const id = `holefm:${metric.id}:${today}`
      if ((database.get('observations', id) as EntityRecord | undefined)?.numericValue === kpi.actual) continue
      database.logObservation({ id, metricId: metric.id, date: today, numericValue: kpi.actual, source: 'hole.fm' })
      changed += 1
    }
    for (const goal of database.listWorkspaceRecords('db_goals')) {
      const kpi = kpis.get(String(goal.holefmRef ?? ''))
      if (!kpi || typeof kpi.target !== 'number' || Number(goal.target) === kpi.target) continue
      database.saveWorkspaceRecord('db_goals', { ...goal, target: kpi.target })
      changed += 1
    }
    for (const task of database.listWorkspaceRecords('db_tasks')) {
      const ref = String(task.holefmRef ?? '')
      if (!ref.startsWith('task:') || liveTasks.has(ref) || task.status === 'Done' || task.archived === true) continue
      database.saveWorkspaceRecord('db_tasks', { ...task, status: 'Done', completionEvidence: 'Cleared in hole.fm Marketing.' })
      changed += 1
    }
    // Weekly work: done or cancelled in Marketing closes the copy here; a new day in Marketing moves it (until it is done).
    const plan = new Map((view.plan?.tasks ?? []).map((task) => [`plan:${task.id}`, task]))
    for (const task of database.listWorkspaceRecords('db_tasks')) {
      const planned = plan.get(String(task.holefmRef ?? ''))
      if (!planned || task.archived === true) continue
      if (!PLAN_OPEN.has(planned.status) && planned.status !== 'waiting' && task.status !== 'Done') {
        database.saveWorkspaceRecord('db_tasks', { ...task, status: 'Done', holefmPlanSynced: true,
          ...(task.calendarEventId ? { calendarSyncStatus: 'pending', calendarSyncError: undefined } : {}),
          completionEvidence: planned.status === 'cancelled' ? 'Cancelled in hole.fm Weekly work.' : 'Done in hole.fm Weekly work.' })
        changed += 1
      } else if (task.status !== 'Done' && (task.holefmPlanDate ?? null) !== (planned.scheduled_date ?? null)) {
        const moved = planned.scheduled_date ? moveTaskToDate(task, planned.scheduled_date)
          : { ...task, scheduledStart: undefined, scheduledEnd: undefined, plannedWeekStart: undefined }
        database.saveWorkspaceRecord('db_tasks', { ...moved, holefmPlanDate: planned.scheduled_date,
          calendarSyncStatus: planned.scheduled_date ? 'pending' : task.calendarId && task.calendarEventId ? 'pending_delete' : 'local_only',
          calendarSyncError: undefined,
          ...(['Scheduled', 'Backlog'].includes(String(task.status)) ? { status: planned.scheduled_date ? 'Scheduled' : 'Backlog' } : {}) })
        changed += 1
      } else if (task.status !== 'Done' && task.scheduledStart && !task.calendarSyncStatus && !task.calendarEventId) {
        database.saveWorkspaceRecord('db_tasks', { ...task, calendarSyncStatus: 'pending' })
        changed += 1
      }
    }
    if (changed) for (const channel of ['planning:changed', 'hud:changed', 'company:data-changed']) workspace.emit(channel, [])
    return changed
  }
}
