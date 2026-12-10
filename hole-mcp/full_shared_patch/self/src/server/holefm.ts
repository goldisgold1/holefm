import { addDateKeyDays, localDateKey } from '../shared/dates.js'
import { moveTaskToDate } from '../shared/planning-period.js'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { planningDay } from '../shared/planning-rows.js'
import type { EntityRecord } from '../shared/contracts.js'
import type { BusinessTest, ConquerProduction } from '../shared/business-tests.js'
import { isFunnelData, type FunnelData } from '../shared/funnel.js'
import { COMPANY_BOOK_ID } from '../main/accounting-service.js'
import { companyAssignees } from '../shared/company.js'
import { isHoleFmWarMapTask } from '../main/planning-service.js'
import { OrganizationError } from './organizations.js'
import { createSecretCipher, deriveKey } from './secret-box.js'
import type { ServerStore } from './store.js'
import type { WorkspaceRuntime } from './workspace.js'
import { GAME_MONEY_SINCE_KEY } from './game-events.js'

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
  done_checks?: Array<{ text: string; done: boolean }>; done_evidence?: string; calendar_policy?: 'war_map_only' | 'native_calendar' | null }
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

/** One task list (owner 2026-10-21): Marketing's cheap sync answer, polled every few seconds. */
export type BusinessOwner = { id: string; label: string; title: string; login: string }
export type BusinessSync = { stamp: string; plan: NonNullable<BusinessView['plan']>; tasks: BusinessTask[]; owners: BusinessOwner[]; at?: string
  /** Empire HUD feed (hole.fm core/game_events.py): events, objective, read_at, feed_stale. Applied by game-events.ts. */
  game?: unknown
  /** Nov 18: per-person HUD feeds ({ Elle: { title: 'coo', ... } }); applied to the member with that title, money off. */
  game_people?: unknown }
export type SyncPerson = { owner: boolean; username?: string; title?: string }

const PLAN_OPEN = new Set(['planned', 'in_progress', 'blocked'])
const sha = (text: string): string => createHash('sha256').update(text).digest('hex')
/** The workday Self shows for a Weekly work copy (War map-only and company War map items use the deadline). */
const selfPlanDay = (task: EntityRecord): string | null => planningDay((task.companyScope === 'company' && !task.parentCompanyId && task.holefmPlanCalendarPolicy === 'war_map_only') || isHoleFmWarMapTask(task) ? task.deadline : task.scheduledStart) ?? null
/** Marketing's id for a Weekly work task Self created from one Self company task (work_planning._source_id("manual:" + request_id)). */
export const companyRequestId = (taskId: string): string => `self-co-${sha(taskId).slice(0, 40)}`
export const companyPlanId = (taskId: string): string => `wp_${sha(`manual:${companyRequestId(taskId)}`).slice(0, 24)}`

const TOKEN = /^hfm_[A-Za-z0-9_-]{20,80}$/
const LINKED_DATABASES = ['db_goals', 'db_input_goals', 'db_metrics', 'db_projects', 'db_tasks'] as const

export class HoleFmBridge {
  private readonly cache = new Map<string, { at: number; view: BusinessView }>()
  private readonly syncs = new Map<string, BusinessSync>()

  constructor(private readonly store: ServerStore, private readonly masterKey: Buffer | undefined, private readonly baseUrl: string,
    private readonly fetchImpl: typeof fetch = fetch,
    /** Empire HUD: file holding the Self-only token hole.fm wants (X-Hud-Token) on reply / seen / wait. Read per call, never logged. */
    private readonly hudTokenFile?: string) {}

  private hudToken(): string | undefined {
    if (!this.hudTokenFile) return undefined
    try { return readFileSync(this.hudTokenFile, 'utf8').trim() || undefined } catch { return undefined }
  }

  /** False when the HUD token file is missing or empty: the HUD shows replies as off instead of failing on send. */
  hudTokenAvailable(): boolean { return Boolean(this.hudToken()) }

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
    if (response.status === 401) throw new OrganizationError('hole.fm refused the token. Make a new one in Marketing → Settings → Codex access.', 400)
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

  /** Marketing's funnel for a period (7 / 30 / all, or custom from–to). A custom range is computed there live (~20 s). */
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
    if (fresh) await this.syncState(orgId).catch(() => undefined)
    const view = this.withSync(orgId, await this.fetchView(token))
    this.cache.set(orgId, { at: Date.now(), view })
    return view
  }

  private withSync(orgId: string, view: BusinessView): BusinessView {
    const sync = this.syncs.get(orgId)
    if (!sync?.at || !view.generated_at || sync.at <= view.generated_at) return view
    return { ...view, plan: sync.plan, tasks: sync.tasks }
  }

  /**
   * One task list (owner 2026-10-21): Marketing's stamp, Weekly work and people's automatic tasks, cheap enough to poll every
   * few seconds. A cached business view takes the new plan and tasks at once, so every Self screen shows them within seconds.
   */
  async syncState(orgId: string): Promise<BusinessSync | undefined> {
    const token = this.token(orgId)
    if (!token) return undefined
    const response = await this.fetchImpl(`${this.baseUrl}/api/business-sync`, { headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' }, signal: AbortSignal.timeout(20_000) }).catch(() => undefined)
    const body = await response?.json().catch(() => null) as BusinessSync | null
    if (!response?.ok || !body || typeof body.stamp !== 'string' || !body.plan || !Array.isArray(body.tasks)) return undefined
    this.syncs.set(orgId, body)
    const hit = this.cache.get(orgId)
    if (hit) this.cache.set(orgId, { at: hit.at, view: { ...hit.view, plan: body.plan, tasks: body.tasks } })
    return body
  }

  /** Empire HUD: the last `game` feed hole.fm sent on /api/business-sync for this organization (events, objective, read_at). */
  game(orgId: string): unknown { return this.syncs.get(orgId)?.game }
  /** Nov 18: the per-person feeds from the same sync (Elle's HUD). */
  gamePeople(orgId: string): Array<Record<string, unknown>> {
    const people = this.syncs.get(orgId)?.game_people
    return people && typeof people === 'object' ? Object.values(people as Record<string, unknown>).filter((p): p is Record<string, unknown> => Boolean(p) && typeof p === 'object') : []
  }

  private readonly repliesSent = new Map<string, { ok: boolean; routed?: string }>()

  /**
   * A reply to a bot text, typed by the person or one of the text's own options (never an invented answer). hole.fm routes it
   * (decision answer, COS relay or the bot's wake) and is idempotent on mutationId; Self also sends each mutationId once.
   */
  async sendReply(orgId: string, input: { id: string; text?: string; option?: string; mutationId: string }): Promise<{ ok: boolean; routed?: string; error?: string }> {
    const token = this.token(orgId)
    if (!token) throw new OrganizationError('Connect your organization to Marketing first.', 409)
    const hud = this.hudToken()
    if (!hud) throw new OrganizationError('Replies are off: this Self has no HUD token yet.', 503)
    const key = `${orgId}:${input.mutationId}`
    const done = this.repliesSent.get(key)
    if (done) return done
    const body = { id: input.id, ...(input.text ? { text: input.text } : {}), ...(input.option ? { option: input.option } : {}), mutationId: input.mutationId }
    let response: Response
    try {
      response = await this.fetchImpl(`${this.baseUrl}/api/business-sync/reply`, {
        method: 'POST', signal: AbortSignal.timeout(20_000),
        headers: { Authorization: `Bearer ${token}`, 'X-Hud-Token': hud, 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(body)
      })
    } catch {
      throw new OrganizationError('hole.fm did not answer. Your reply was not sent; try again.', 502)
    }
    const answer = await response.json().catch(() => null) as { ok?: boolean; routed?: string; error?: string } | null
    if (response.status === 501) throw new OrganizationError(answer?.error ?? 'hole.fm cannot route that reply yet.', 501)
    if (!response.ok || !answer?.ok) throw new OrganizationError(answer?.error ?? 'hole.fm could not deliver that reply.', response.status === 400 ? 400 : 502)
    const result = { ok: true, ...(answer.routed ? { routed: answer.routed } : {}) }
    this.repliesSent.set(key, result)
    if (this.repliesSent.size > 500) this.repliesSent.delete(this.repliesSent.keys().next().value as string)
    return result
  }

  /** Texts opened in Self: hole.fm marks them seen too (best effort; Self's own seen state is already saved). */
  async sendSeen(orgId: string, ids: string[]): Promise<void> {
    const token = this.token(orgId)
    const hud = this.hudToken()
    if (!token || !hud || !ids.length) return
    await this.fetchImpl(`${this.baseUrl}/api/business-sync/seen`, {
      method: 'POST', signal: AbortSignal.timeout(20_000),
      headers: { Authorization: `Bearer ${token}`, 'X-Hud-Token': hud, 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ ids: ids.slice(0, 100) })
    }).catch(() => undefined)
  }

  /** Empire HUD long-poll: hole.fm answers when something changed (or after `timeout` s). Throws on 404 / any error. */
  async waitForChange(orgId: string, cursor: string, timeoutS = 25): Promise<{ cursor: string; changed: boolean }> {
    const token = this.token(orgId)
    if (!token) throw new Error('Not connected to Marketing.')
    const hud = this.hudToken()
    if (!hud) throw Object.assign(new Error('No HUD token: the 10 s poll carries on.'), { retryAfterMs: 60_000 })
    const query = new URLSearchParams({ since: cursor, timeout: String(timeoutS) })
    const response = await this.fetchImpl(`${this.baseUrl}/api/business-sync/wait?${query}`, {
      headers: { Authorization: `Bearer ${token}`, 'X-Hud-Token': hud, Accept: 'application/json' }, signal: AbortSignal.timeout((timeoutS + 10) * 1000)
    })
    if (response.status === 429) {
      const body = await response.json().catch(() => null) as { retry_after?: unknown } | null
      const seconds = Number(body?.retry_after ?? response.headers.get('retry-after'))
      throw Object.assign(new Error('hole.fm wait answered 429'), { retryAfterMs: Number.isFinite(seconds) && seconds > 0 ? Math.min(300, seconds) * 1000 : 30_000 })
    }
    if (!response.ok) throw new Error(`hole.fm wait answered ${response.status}`)
    const body = await response.json().catch(() => null) as { cursor?: unknown; changed?: unknown } | null
    if (!body || typeof body.changed !== 'boolean') throw new Error('hole.fm wait answered without `changed`.')
    return { cursor: String(body.cursor ?? cursor), changed: body.changed }
  }

  /** The Marketing owner (Weekly work "owner") this Self person is: their HoleAI login, else their role title, else the owner is the CEO. */
  ownerOf(orgId: string, person: SyncPerson): string | undefined {
    const owners = this.syncs.get(orgId)?.owners
    if (!owners?.length) return undefined // Marketing's people are not known yet: never guess an owner
    const login = person.username ? owners.find((row) => row.login && row.login === person.username) : undefined
    if (login) return login.id
    const title = String(person.title ?? '').trim().toLowerCase()
    const byTitle = title ? owners.find((row) => row.id !== 'you' && row.title.trim().toLowerCase() === title) : undefined
    if (byTitle) return byTitle.id
    if (!person.owner) return undefined
    return owners.find((row) => row.id !== 'you' && ['ceo', 'owner'].includes(row.title.trim().toLowerCase()))?.id ?? 'you'
  }

  /**
   * Marketing's automatic tasks for this person (setup checklist, test moves, decisions…) appear in their own task list on their
   * own (owner 2026-10-21), on today, and roll to the next day while open. Marketing closes them when their data is fixed.
   */
  ensureAssignedTodayTasks(workspace: WorkspaceRuntime, view: BusinessView, mine: (task: BusinessTask) => boolean, today = localDateKey()): number {
    const existing = new Set(workspace.database.listWorkspaceRecordWrappers('db_tasks')
      .map((wrapper) => String((wrapper.values as EntityRecord | undefined)?.holefmRef ?? '')))
    let added = 0
    for (const task of view.tasks ?? []) {
      const ref = `task:${task.id}`
      if (!mine(task) || existing.has(ref)) continue
      workspace.database.saveWorkspaceRecord('db_tasks', {
        id: `holefm-task-${sha(task.id).slice(0, 24)}`, title: task.title, status: 'Scheduled',
        scheduledStart: today, scheduledEnd: addDateKeyDays(today, 1), calendarSyncStatus: 'local_only',
        taskType: 'Output', successCondition: task.detail || 'Marketing closes this by itself when it is done.',
        holefmRef: ref, holefmAuto: true, holefmKind: 'auto',
        notes: 'Automatic task from hole.fm Marketing. It closes by itself when Marketing sees it done. Ticking it here closes it for today; it comes back tomorrow if Marketing still sees it open.'
      })
      existing.add(ref)
      added += 1
    }
    if (added) for (const channel of ['planning:changed', 'hud:changed']) workspace.emit(channel, [])
    return added
  }

  /** An automatic task ticked here closes in Marketing too ("closed by <person>"; derived ones only for today). */
  async pushTaskClosures(orgId: string, workspace: WorkspaceRuntime, person: SyncPerson, view: BusinessView, today = localDateKey()): Promise<number> {
    const token = this.token(orgId)
    if (!token) return 0
    const live = new Set((view.tasks ?? []).map((task) => `task:${task.id}`))
    let sent = 0
    for (const task of workspace.database.listWorkspaceRecords('db_tasks')) {
      const ref = String(task.holefmRef ?? '')
      if (!ref.startsWith('task:') || task.status !== 'Done' || task.holefmClosedSynced === true || task.archived === true || !live.has(ref)) continue
      const response = await this.fetchImpl(`${this.baseUrl}/api/business-sync/close`, {
        method: 'POST', signal: AbortSignal.timeout(20_000),
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ task_id: ref.slice(5), by: person.owner && !person.title ? 'CEO' : String(person.title || person.username || 'Self').toUpperCase() })
      }).catch(() => undefined)
      if (!response?.ok) continue
      const current = workspace.database.listWorkspaceRecords('db_tasks').find((record) => record.id === task.id)
      if (!current) continue
      workspace.database.saveWorkspaceRecord('db_tasks', { ...current, holefmClosedSynced: true, holefmClosedDay: today })
      sent += 1
    }
    if (sent) { this.cache.delete(orgId); this.syncs.delete(orgId) }
    return sent
  }

  /** A Self company task Marketing already has (made by this or another member's Self) gets its Weekly work reference. No network. */
  linkCompanyTasks(workspace: WorkspaceRuntime, view: BusinessView): number {
    const plan = new Map((view.plan?.tasks ?? []).map((task) => [task.id, task]))
    let linked = 0
    for (const task of workspace.database.listWorkspaceRecords('db_tasks')) {
      if (task.companyScope !== 'company' || task.parentCompanyId || task.holefmRef || task.archived === true) continue
      const planned = plan.get(companyPlanId(task.id))
      if (!planned) continue
      workspace.database.saveWorkspaceRecord('db_tasks', { ...task, holefmRef: `plan:${planned.id}`, holefmPlanDate: planned.scheduled_date ?? null, holefmPlanTitle: planned.title })
      linked += 1
    }
    if (linked) workspace.emit('planning:changed', [])
    return linked
  }

  /**
   * A company task made in Self (or on the War map) becomes a Weekly work task in Marketing (owner 2026-10-21: "we can add task and
   * plan war map if we want to"), owned by its first assignee (or the agency owner when unassigned), so the COO and Dot see it.
   * The request id comes from the Self task id: two members' Selfs never make it twice. Personal tasks never leave Self.
   */
  async pushCompanyTasks(orgId: string, workspace: WorkspaceRuntime, person: SyncPerson, view: BusinessView): Promise<number> {
    const token = this.token(orgId)
    const ownerId = this.ownerOf(orgId, person)
    if (!token || !view.plan?.revision || !ownerId) return 0
    const me = workspace.database.companyDeviceId()
    const projects = new Map(workspace.database.listWorkspaceRecords('db_projects').map((project) => [project.id, project]))
    let revision: string = view.plan.revision
    let made = 0
    const unlinked = (task: EntityRecord) => task.companyScope === 'company' && !task.parentCompanyId && !task.holefmRef && task.archived !== true && task.status !== 'Done'
    // Company tasks that were already here when the one task list started stay in Self (owner 2026-10-21: old leftovers are not
    // sent); everything made from then on goes to Weekly work.
    const BASELINE = 'holefm_company_baseline_v1'
    if (!workspace.database.getSetting(BASELINE))
      workspace.database.setSetting(BASELINE, JSON.stringify(workspace.database.listWorkspaceRecords('db_tasks').filter(unlinked).map((task) => task.id)))
    const before = new Set(JSON.parse(String(workspace.database.getSetting(BASELINE) ?? '[]')) as string[])
    for (const task of workspace.database.listWorkspaceRecords('db_tasks')) {
      if (!unlinked(task) || before.has(task.id)) continue
      const title = String(task.title ?? '').trim().slice(0, 200)
      if (!title) continue
      const assignees = companyAssignees(task, projects.get(String(task.projectId ?? '')))
      if (assignees.length ? assignees[0] !== me : !person.owner) continue
      const day = planningDay(task.scheduledStart ?? task.deadline) ?? null
      const patch = { kind: 'custom', title, owner: ownerId, details: String(task.successCondition ?? '').slice(0, 1500), ...(day ? { scheduled_date: day } : {}) }
      for (let attempt = 0; attempt < 2; attempt += 1) {
        const response = await this.fetchImpl(`${this.baseUrl}/api/work-planning`, {
          method: 'POST', signal: AbortSignal.timeout(30_000),
          headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ action: 'create', patch, expected_revision: revision, request_id: companyRequestId(task.id), reason: 'Made in Self Transcendence' })
        }).catch(() => undefined)
        const body = await response?.json().catch(() => null) as { ok?: boolean; revision?: string; code?: string; task?: { id?: string } } | null
        if ((response?.ok && body?.ok) || body?.code === 'request_conflict') {
          const current = workspace.database.listWorkspaceRecords('db_tasks').find((record) => record.id === task.id)
          if (current && !current.holefmRef) workspace.database.saveWorkspaceRecord('db_tasks', { ...current, holefmRef: `plan:${body?.task?.id || companyPlanId(task.id)}`, holefmPlanDate: day, holefmPlanTitle: title })
          if (body?.revision) revision = body.revision
          made += 1
          break
        }
        if (body?.code !== 'revision_conflict') break
        const fresh = await this.syncState(orgId)
        if (!fresh?.plan.revision) break
        revision = fresh.plan.revision
      }
    }
    if (made) { this.cache.delete(orgId); workspace.emit('planning:changed', []) }
    return made
  }

  /** Everything that keeps one person's Self and Marketing on one task list, in the safe order (link before import). */
  async syncPerson(orgId: string, workspace: WorkspaceRuntime, person: SyncPerson, mine: (task: { login?: string; owner_title?: string }) => boolean): Promise<void> {
    if (!this.syncs.has(orgId)) await this.syncState(orgId).catch(() => undefined)
    const view = await this.view(orgId)
    if (!view) return
    this.linkCompanyTasks(workspace, view)
    await this.pushCompanyTasks(orgId, workspace, person, view).catch(() => 0)
    const current = (await this.view(orgId)) ?? view
    this.linkCompanyTasks(workspace, current)
    this.ensureAssignedPlanTasks(workspace, current, mine)
    this.ensureAssignedTodayTasks(workspace, current, mine)
    this.feed(workspace, current)
    await this.pushPlanChanges(orgId, workspace).catch(() => 0)
    await this.pushTaskClosures(orgId, workspace, person, current).catch(() => 0)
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
   * Real revenue → the shared Business book (owner 2026-10-15), only when the owner has switched it on and only from the owner's
   * own workspace: one income entry per finished day, with a fixed id per day, so a day is never posted twice and the rest of the
   * organization gets it through the Company book. Needs a USD account in the Business book; the owner can recategorize it later.
   */
  postRevenue(workspace: WorkspaceRuntime, view: BusinessView): { posted: number; note?: string } {
    // From the first hole.fm game sale on, each sale is in the book on its own (game-events.ts): never post those days twice.
    const gameSince = workspace.database.getSetting(GAME_MONEY_SINCE_KEY)
    const days = (view.revenue?.days ?? []).filter((day) => day.usd > 0 && (!gameSince || day.date < gameSince))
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

  /** This person's work hours this week → Marketing (shown there under Team hours). At most every 10 minutes; failures are silent. */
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
        title: task.title, status: task.calendar_policy === 'war_map_only' ? 'Backlog' : task.scheduled_date ? 'Scheduled' : 'Backlog',
        ...(task.calendar_policy === 'war_map_only' ? {
          deadline: task.scheduled_date ?? undefined, holefmPlanCalendarPolicy: 'war_map_only'
        } : {
          scheduledStart: task.scheduled_date ?? undefined,
          scheduledEnd: task.scheduled_date ? addDateKeyDays(task.scheduled_date, 1) : undefined,
          calendarSyncStatus: task.scheduled_date ? 'pending' : 'local_only'
        }),
        taskType: 'Output', successCondition: task.details || 'Complete this work in hole.fm Marketing.',
        holefmRef: ref, holefmAuto: true, holefmPlanDate: task.scheduled_date, holefmPlanTitle: task.title,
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
    const dateDue = (task: EntityRecord, planned: PlanTask) => (task.holefmPlanDate ?? null) === (planned.scheduled_date ?? null) && selfPlanDay(task) !== (planned.scheduled_date ?? null)
    // A rename here goes to Marketing when Marketing still has the title both last agreed on (owner 2026-10-21: one task list).
    const titleDue = (task: EntityRecord, planned: PlanTask) => typeof task.holefmPlanTitle === 'string' && task.holefmPlanTitle === planned.title
      && typeof task.title === 'string' && task.title.trim() !== '' && task.title.trim().slice(0, 200) !== planned.title
    const due = workspace.database.listWorkspaceRecords('db_tasks').filter((task) => {
      const planned = open.get(String(task.holefmRef ?? ''))
      if (!planned || task.archived === true) return false
      return task.status === 'Done' ? task.holefmPlanSynced !== true : dateDue(task, planned) || titleDue(task, planned)
    })
    let sent = 0
    let revision = view.plan.revision
    for (const task of due) {
      const planned = open.get(String(task.holefmRef))!
      // A tick in Self is completion evidence, but never claims unchecked source requirements were verified.
      const patch: { status?: string; done_evidence?: string; scheduled_date?: string | null; title?: string } = task.status === 'Done'
        ? { status: 'done', done_evidence: String(task.completionEvidence || planned.done_evidence || 'Marked complete by the assignee in Self Transcendence.') }
        : { ...(dateDue(task, planned) ? { scheduled_date: selfPlanDay(task) } : {}), ...(titleDue(task, planned) ? { title: String(task.title).trim().slice(0, 200) } : {}) }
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
            ...(task.status === 'Done' ? { holefmPlanSynced: true } : { ...('scheduled_date' in patch ? { holefmPlanDate: patch.scheduled_date } : {}), ...(patch.title ? { holefmPlanTitle: patch.title } : {}) }) })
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
        if (task.status !== 'Done' && 'scheduled_date' in patch && (current.scheduled_date ?? null) !== (planned.scheduled_date ?? null)) break
        if (patch.title && current.title !== planned.title) break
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
      if (!ref.startsWith('task:') || task.archived === true) continue
      if (!liveTasks.has(ref)) {
        if (task.status === 'Done') continue
        database.saveWorkspaceRecord('db_tasks', { ...task, status: 'Done', holefmClosedSynced: true, completionEvidence: 'Cleared in hole.fm Marketing.' })
        changed += 1
      } else if (task.status === 'Done' && task.holefmClosedSynced === true && String(task.holefmClosedDay ?? '') < today) {
        // Closed here (or cleared there) but Marketing still sees it open on a later day: it comes back (owner 2026-10-21).
        database.saveWorkspaceRecord('db_tasks', { ...task, status: 'Scheduled', scheduledStart: today, scheduledEnd: addDateKeyDays(today, 1),
          holefmClosedSynced: undefined, holefmClosedDay: undefined, completionEvidence: undefined,
          ...(task.calendarEventId ? {} : { calendarSyncStatus: 'local_only' }),
          notes: 'Back from hole.fm Marketing: it still sees this open. ' + String(task.notes ?? '').replace(/^Back from hole\.fm Marketing: it still sees this open\. /, '') })
        changed += 1
      } else if (task.status !== 'Done' && task.holefmKind === 'auto' && task.scheduledStart && String(task.scheduledStart).slice(0, 10) < today) {
        database.saveWorkspaceRecord('db_tasks', { ...task, scheduledStart: today, scheduledEnd: addDateKeyDays(today, 1) })
        changed += 1
      }
    }
    // Weekly work: done or cancelled in Marketing closes the copy here; a new day in Marketing moves it (until it is done).
    const plan = new Map((view.plan?.tasks ?? []).map((task) => [`plan:${task.id}`, task]))
    for (const task of database.listWorkspaceRecords('db_tasks')) {
      const planned = plan.get(String(task.holefmRef ?? ''))
      if (!planned || task.archived === true) continue
      if (planned.calendar_policy === 'war_map_only' || isHoleFmWarMapTask(task) && planned.calendar_policy !== 'native_calendar') {
        if (task.companyScope === 'company' || task.parentCompanyId) continue
        const local: EntityRecord = { ...task, holefmPlanCalendarPolicy: 'war_map_only',
          holefmPlanDate: planned.scheduled_date ?? null, deadline: planned.scheduled_date ?? undefined }
        if (!PLAN_OPEN.has(planned.status) && planned.status !== 'waiting' && task.status !== 'Done') {
          local.status = 'Done'; local.holefmPlanSynced = true
          local.completionEvidence = planned.status === 'cancelled' ? 'Cancelled in hole.fm Weekly work.' : 'Done in hole.fm Weekly work.'
        }
        if (JSON.stringify(local) !== JSON.stringify(task)) {
          database.saveWorkspaceRecord('db_tasks', local); changed += 1
        }
        continue
      }
      // Titles: an older copy adopts its own title as the last agreed one; Marketing's rename wins unless renamed here since.
      const titlePatch = typeof task.holefmPlanTitle !== 'string' ? { holefmPlanTitle: String(task.title ?? '') }
        : planned.title !== task.holefmPlanTitle && task.title === task.holefmPlanTitle && task.status !== 'Done' ? { title: planned.title, holefmPlanTitle: planned.title } : undefined
      if (titlePatch) { Object.assign(task, titlePatch); database.saveWorkspaceRecord('db_tasks', task); changed += 1 }
      // A later ordinary Marketing date/status/owner edit restores native policy.
      if (task.holefmPlanCalendarPolicy === 'war_map_only' && planned.calendar_policy === 'native_calendar') {
        task.holefmPlanCalendarPolicy = undefined
        database.saveWorkspaceRecord('db_tasks', task); changed += 1
      }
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
