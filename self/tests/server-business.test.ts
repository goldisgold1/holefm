import { createHash } from 'node:crypto'
import { mkdtempSync, rmSync } from 'node:fs'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { decodeWire, encodeWire } from '../src/shared/wire-codec.js'
import type { ServerConfig } from '../src/server/config.js'
import { HoleFmBridge, type BusinessView } from '../src/server/holefm.js'
import { createHttpServer } from '../src/server/http.js'
import { Organizations } from '../src/server/organizations.js'
import { ServerStore } from '../src/server/store.js'
import { WorkspaceManager } from '../src/server/workspaces.js'

// hole.fm Marketing in Self: a fake Marketing answers the business view; Self shows it, adds items to a person's plan, and keeps
// what was added in step (readings, targets, tasks cleared by Marketing).

const KEY = 'test-sso-key-0123456789abcdef'
const TOKEN = 'hfm_' + 'x'.repeat(32)
let base = ''
let shutdown: () => void = () => undefined
let tasks: BusinessView['tasks'] = []
let storiesActual = 12
let plan: NonNullable<BusinessView['plan']> = { revision: 'a'.repeat(64), week_start: '2026-10-12', tasks: [] }
const planPosts: Array<Record<string, unknown>> = []
const closures = new Map<string, string>()
const hoursPosts: Array<Record<string, unknown>> = []
const funnelReads: Array<{ query: string; method: string }> = []
const funnelFixture = { schema_version: 'funnel-period.v2', generated_at: '2026-10-16T12:00:00Z',
  period: { key: 'custom', from: '2026-10-01', to: '2026-10-07', days: 7, label: 'Custom period' },
  summary: { accounts: 0, production: 0, counting: 0, pre_production: 0, stages: {} },
  total: { applicable: false, steps: [], checks: [] }, accounts: [] }
let funnelReply: unknown = funnelFixture

const view = (): BusinessView => ({
  generated_at: new Date().toISOString(),
  macro: { n: '3', name: 'Account creation + qualification', status: 'WAIT', exit: 'At least 3 qualified accounts' },
  one_thing: { title: '2 of 3 accounts qualified', steps: [] },
  week: { label: 'This week', start: '2026-10-12', end: '2026-10-18' },
  month: { key: '2026-10', label: 'October 2026', start: '2026-10-01', end: '2026-10-31' },
  kpis: [{ id: 'week:stories', label: 'Stories posted', period: 'week', target: 42, actual: storiesActual, status: 'behind' }],
  objectives: [{ id: 'o1', title: 'Get 3 accounts qualified', kpi_ids: ['kr:k1'] }],
  tasks,
  plan,
  polaris: { window: 'Last 30 days', rows: [{ key: 'subs_per_1m', label: 'Subscribers per 1M views', value: 0, target: 400, status: 'MATURING', maturity: '0 of 250,000 attributable views' }] },
  hours: { week_start: '2026-10-12', people: [], total: 0 },
  revenue: { source: 'hole.fm tracking links (NET)', through: '2026-10-14', days: [{ date: '2026-10-13', usd: 120.5 }, { date: '2026-10-14', usd: 0 }] }
})

beforeAll(async () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'tos-server-business-'))
  const config: ServerConfig = {
    host: '127.0.0.1', port: 0, dataDir, appRoot: resolve('.'), webRoot: join(dataDir, 'no-web-build'), version: 'test',
    trustProxy: false, cookieSecure: false, allowSignup: false, lanSync: false, ssoKey: KEY, holefmUrl: 'http://holefm.test'
  }
  const store = new ServerStore(join(dataDir, 'server.sqlite'))
  const organizations = new Organizations(store)
  const masterKey = Buffer.alloc(32, 7)
  const workspaces = new WorkspaceManager({ dataDir, appRoot: config.appRoot, version: 'test', masterKey }, organizations)
  const fakeFetch = (async (url: string, init?: RequestInit) => {
    const auth = new Headers(init?.headers).get('authorization')
    if (auth !== `Bearer ${TOKEN}`) return new Response('{"error":"no"}', { status: 401 })
    if (String(url).includes('/api/funnel-period?')) {
      funnelReads.push({ query: new URL(url).search, method: init?.method ?? 'GET' })
      return new Response(JSON.stringify(funnelReply), { status: 200 })
    }
    if (String(url).endsWith('/api/team-hours') && init?.method === 'POST') {
      hoursPosts.push(JSON.parse(String(init.body)) as Record<string, unknown>)
      return new Response('{"ok":true}', { status: 200 })
    }
    if (String(url).endsWith('/api/business-sync')) {
      const live = tasks.filter((task) => !closures.has(task.id))
      return new Response(JSON.stringify({ stamp: createHash('sha256').update(JSON.stringify([plan, live])).digest('hex'), plan, tasks: live, at: new Date().toISOString(),
        owners: [{ id: 'you', label: 'You', title: 'CEO', login: '' }, { id: 'ceo', label: 'CEO', title: 'CEO', login: 'boss' }, { id: 'coo', label: 'COO', title: 'COO', login: 'gf' }] }), { status: 200 })
    }
    if (String(url).endsWith('/api/business-sync/close') && init?.method === 'POST') {
      const body = JSON.parse(String(init.body)) as { task_id: string; by: string }
      closures.set(body.task_id, body.by)
      return new Response(JSON.stringify({ ok: true, task_id: body.task_id }), { status: 200 })
    }
    if (String(url).endsWith('/api/work-planning') && init?.method === 'POST') {
      // Marketing's Weekly work planner: a status change with the current revision.
      const body = JSON.parse(String(init.body)) as { action?: string; request_id?: string; task_id: string; patch: { status?: string; scheduled_date?: string | null; title?: string; owner?: string }; expected_revision: string }
      planPosts.push(body)
      if (body.expected_revision !== plan.revision) return new Response('{"error":"changed","code":"revision_conflict"}', { status: 409 })
      if (body.action === 'create') {
        const id = 'wp_' + createHash('sha256').update('manual:' + body.request_id).digest('hex').slice(0, 24)
        if (plan.tasks.some((task) => task.id === id)) return new Response('{"error":"exists","code":"request_conflict"}', { status: 409 })
        plan = { ...plan, revision: createHash('sha256').update(plan.revision + id).digest('hex'), tasks: [...plan.tasks,
          { id, title: body.patch.title!, details: '', scheduled_date: body.patch.scheduled_date ?? null, status: 'planned', owner: body.patch.owner!, owner_label: body.patch.owner!, login: body.patch.owner === 'coo' ? 'gf' : '', owner_title: body.patch.owner === 'coo' ? 'COO' : 'CEO' }] }
        return new Response(JSON.stringify({ ok: true, revision: plan.revision, task: { id } }), { status: 200 })
      }
      if (body.patch.status === 'done' && plan.tasks.find((task) => task.id === body.task_id)?.done_checks?.some((check) => !check.done))
        return new Response('{"error":"Complete the defined checks in Marketing first"}', { status: 400 })
      plan = { ...plan, revision: 'b'.repeat(64), tasks: plan.tasks.map((task) => task.id === body.task_id ? { ...task, ...body.patch } : task) }
      return new Response(JSON.stringify({ ok: true, revision: plan.revision }), { status: 200 })
    }
    return new Response(JSON.stringify(view()), { status: 200 })
  }) as typeof fetch
  const holefm = new HoleFmBridge(store, masterKey, config.holefmUrl, fakeFetch)
  const server = createHttpServer({ config, store, workspaces, organizations, masterKey, holefm })
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done))
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`
  shutdown = () => {
    server.closeAllConnections(); server.close(); workspaces.closeAll(); store.close()
    try { rmSync(dataDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 }) } catch { /* Temp folder. */ }
  }
})
afterAll(() => shutdown())

function person(user: string, extra: Record<string, string>) {
  let cookie = ''
  let csrf = ''
  const headers = (): Record<string, string> => ({ Origin: base, 'X-Holeai-Self-Key': KEY, 'X-Holeai-User': user, 'X-Holeai-Workspace-Name': 'hole.fm',
    ...extra, ...(cookie ? { Cookie: cookie } : {}), ...(csrf ? { 'X-CSRF-Token': csrf } : {}) })
  return {
    async signIn() {
      const response = await fetch(`${base}/api/auth/status`, { headers: headers() })
      cookie = response.headers.get('set-cookie')!.split(';')[0]!
      csrf = (await response.json() as { csrf: string }).csrf
    },
    async business(fresh = false) { return await (await fetch(`${base}/api/business${fresh ? '?fresh=1' : ''}`, { headers: headers() })).json() as any },
    async funnel(query: string) {
      const response = await fetch(`${base}/api/business/funnel?${query}`, { headers: headers() })
      return { status: response.status, body: await response.json() as Record<string, unknown> }
    },
    async setRevenue(on: boolean) {
      return (await fetch(`${base}/api/business/revenue`, { method: 'POST', body: JSON.stringify({ on }), headers: { ...headers(), 'Content-Type': 'application/json' } })).status
    },
    async connect(token: string) {
      return (await fetch(`${base}/api/business/connection`, { method: 'POST', body: JSON.stringify({ token }), headers: { ...headers(), 'Content-Type': 'application/json' } })).status
    },
    async rpc<T = unknown>(channel: string, args: unknown[] = []) {
      const response = await fetch(`${base}/api/rpc/${channel}`, { method: 'POST', body: encodeWire({ args }), headers: { ...headers(), 'Content-Type': 'application/json' } })
      return decodeWire<{ ok: boolean; result?: T; error?: string }>(await response.text())
    }
  }
}

describe('hole.fm Marketing in Self', () => {
  const owner = person('main.aaaaaaaa-0001', { 'X-Holeai-Name': 'Owner', 'X-Holeai-Role': 'owner', 'X-Holeai-Username': 'boss', 'X-Holeai-Modes': 'chatting,marketing,generate,self', 'X-Holeai-Money': '1' })
  const coo = person('main.aaaaaaaa-0002', { 'X-Holeai-Name': 'Partner', 'X-Holeai-Title': 'coo', 'X-Holeai-Username': 'gf', 'X-Holeai-Modes': 'marketing,self', 'X-Holeai-Money': '1' })
  const chatter = person('main.aaaaaaaa-0003', { 'X-Holeai-Name': 'Chatter', 'X-Holeai-Title': 'chatter', 'X-Holeai-Username': 'cara', 'X-Holeai-Modes': 'chatting,self', 'X-Holeai-Money': '0' })

  it('connects once per organization and shows the business only to people with Marketing', async () => {
    for (const p of [owner, coo, chatter]) await p.signIn()
    expect(await owner.business()).toMatchObject({ state: 'not_connected', canConnect: true })
    expect(await chatter.business()).toMatchObject({ state: 'no_access' })
    expect(await coo.connect('not-a-token')).toBe(400)
    expect(await owner.connect('hfm_' + 'y'.repeat(32))).toBe(400) // Marketing refuses it
    expect(await owner.connect(TOKEN)).toBe(200)
    tasks = [
      { id: 'decide:camp_1', title: 'Decide camp_1', detail: '', owner: 'ceo', owner_label: 'CEO', login: '', can_close: false },
      { id: 'goal:stories', title: 'Behind on Stories', detail: '', owner: 'coo', owner_label: 'COO', login: 'gf', can_close: false }
    ]
    const mine = (await owner.business(true)).view.tasks.filter((task: { mine: boolean }) => task.mine).map((task: { id: string }) => task.id)
    expect(mine).toEqual(['decide:camp_1'])
    const hers = await coo.business(true)
    expect(hers.state).toBe('ok')
    expect(hers.view.tasks.filter((task: { mine: boolean }) => task.mine).map((task: { id: string }) => task.id)).toEqual(['goal:stories'])
    expect(hers.view.kpis[0]).toMatchObject({ id: 'week:stories', actual: 12, target: 42 })
  })

  it('keeps added items in step: readings, and tasks Marketing cleared', async () => {
    expect((await owner.rpc('workspace:save-record', ['db_metrics', { id: 'm-stories', title: 'Stories posted (week to date)', status: 'Active',
      valueType: 'number', aggregation: 'last', direction: 'higher_better', holefmRef: 'kpi:week:stories' }])).ok).toBe(true)
    expect((await owner.rpc('planning:save-task', [{ id: 't-decide', title: 'Decide camp_1', holefmRef: 'task:decide:camp_1' }])).ok).toBe(true)
    const first = await owner.business(true)
    expect(Object.keys(first.added)).toEqual(expect.arrayContaining(['kpi:week:stories', 'task:decide:camp_1']))
    const readings = async () => ((await owner.rpc<Array<{ metricId: string; numericValue: number; source: string }>>('entity:list', ['observations'])).result ?? [])
      .filter((reading) => reading.metricId === 'm-stories')
    expect((await readings()).map((reading) => [reading.numericValue, reading.source])).toEqual([[12, 'hole.fm']])

    storiesActual = 15
    tasks = tasks.filter((task) => task.id !== 'decide:camp_1') // Marketing cleared it (the test was decided)
    const after = await owner.business(true)
    expect((await readings()).map((reading) => reading.numericValue)).toEqual([15]) // same day: one reading, updated
    expect(after.added['task:decide:camp_1'][0].status).toBe('Done')
  })
})

describe('Production funnel read permissions and proxy', () => {
  const viewer = person('main.aaaaaaaa-0001', { 'X-Holeai-Name': 'Owner', 'X-Holeai-Role': 'owner', 'X-Holeai-Modes': 'marketing,self' })
  const noMarketing = person('main.aaaaaaaa-0099', { 'X-Holeai-Name': 'Self only', 'X-Holeai-Role': 'chatter', 'X-Holeai-Modes': 'self' })
  it('uses the organization token and preserves the inclusive custom dates over a read-only request', async () => {
    await viewer.signIn()
    const response = await viewer.funnel('period=custom&from=2026-10-01&to=2026-10-07')
    expect(response.status).toBe(200)
    expect(response.body).toMatchObject({ schema_version: 'funnel-period.v2', total: { applicable: false } })
    expect(funnelReads.at(-1)).toEqual({ query: '?period=custom&from=2026-10-01&to=2026-10-07', method: 'GET' })
  })
  it('refuses accounts without Marketing and invalid periods before contacting Marketing', async () => {
    await noMarketing.signIn()
    const count = funnelReads.length
    expect((await noMarketing.funnel('period=7')).status).toBe(403)
    expect((await viewer.funnel('period=bogus')).status).toBe(400)
    expect(funnelReads).toHaveLength(count)
  })
  it('rejects older mixed-stage payloads rather than showing misleading totals', async () => {
    funnelReply = { period: { key: '7' }, total: { views: 999999 } }
    try { expect((await viewer.funnel('period=7')).status).toBe(502) }
    finally { funnelReply = funnelFixture }
  })
})

describe('Weekly work and CEO / COO in Self', () => {
  const ceo = person('main.aaaaaaaa-0001', { 'X-Holeai-Name': 'Owner', 'X-Holeai-Role': 'owner', 'X-Holeai-Username': 'boss', 'X-Holeai-Modes': 'chatting,marketing,generate,self', 'X-Holeai-Money': '1' })
  const coo = person('main.aaaaaaaa-0002', { 'X-Holeai-Name': 'Partner', 'X-Holeai-Title': 'coo', 'X-Holeai-Username': 'gf', 'X-Holeai-Modes': 'marketing,self', 'X-Holeai-Money': '1' })

  it('gives CEO work to the owner and COO work to the COO, with no logins typed anywhere', async () => {
    tasks = [
      { id: 'decide:camp_2', title: 'Decide camp_2', detail: '', owner: 'ceo', owner_label: 'CEO', owner_title: 'CEO', login: '', can_close: false },
      { id: 'goal:carousels', title: 'Behind on Carousels', detail: '', owner: 'coo', owner_label: 'COO', owner_title: 'COO', login: '', can_close: false }
    ]
    plan = { ...plan, tasks: [
      { id: 'manual:p1', title: 'Film 3 Reels', details: '', scheduled_date: '2026-10-16', status: 'planned', owner: 'you', owner_label: 'You', owner_title: 'CEO', login: '' },
      { id: 'manual:p2', title: 'Post Stories', details: '', scheduled_date: '2026-10-17', status: 'planned', owner: 'coo', owner_label: 'COO', owner_title: 'COO', login: '' }
    ] }
    for (const p of [ceo, coo]) await p.signIn()
    const mineOf = (data: any, list: 'tasks' | 'plan') => (list === 'tasks' ? data.view.tasks : data.view.plan.tasks).filter((t: { mine: boolean }) => t.mine).map((t: { id: string }) => t.id)
    const mineCeo = await ceo.business(true)
    expect(mineOf(mineCeo, 'tasks')).toEqual(['decide:camp_2'])
    expect(mineOf(mineCeo, 'plan')).toEqual(['manual:p1'])
    const mineCoo = await coo.business(true)
    expect(mineOf(mineCoo, 'tasks')).toEqual(['goal:carousels'])
    expect(mineOf(mineCoo, 'plan')).toEqual(['manual:p2'])
    const personalTasks = async (p: ReturnType<typeof person>) => (await p.rpc<Array<Record<string, unknown>>>('workspace:list-records', ['db_tasks'])).result!
    expect((await personalTasks(ceo)).filter((task) => task.holefmRef === 'plan:manual:p1')).toHaveLength(1)
    expect((await personalTasks(ceo)).some((task) => task.holefmRef === 'plan:manual:p2')).toBe(false)
    await ceo.business(true)
    expect((await personalTasks(ceo)).filter((task) => task.holefmRef === 'plan:manual:p1')).toHaveLength(1)
  })

  it('imports unscheduled assigned work once, pulls changed/cleared dates, and sends a Self workday back', async () => {
    const id = 'manual:schedule-roundtrip'
    plan.tasks.push({ id, title: 'Set up the account', details: '', scheduled_date: null, status: 'planned', owner: 'you', owner_label: 'You', login: '', owner_title: 'CEO' })
    const own = async () => (await ceo.rpc<Array<Record<string, unknown>>>('workspace:list-records', ['db_tasks'])).result!.filter((task) => task.holefmRef === `plan:${id}`)
    await ceo.business(true)
    expect(await own()).toHaveLength(1)
    expect((await own())[0]).toMatchObject({ status: 'Backlog' })
    plan.tasks = plan.tasks.map((task) => task.id === id ? { ...task, scheduled_date: '2026-11-04' } : task)
    await ceo.business(true)
    expect((await own())[0]).toMatchObject({ status: 'Scheduled', scheduledStart: '2026-11-04', scheduledEnd: '2026-11-05', calendarSyncStatus: 'pending' })
    plan.tasks = plan.tasks.map((task) => task.id === id ? { ...task, scheduled_date: '2026-11-06' } : task)
    await ceo.business(true)
    expect((await own())[0]).toMatchObject({ scheduledStart: '2026-11-06', scheduledEnd: '2026-11-07', calendarSyncStatus: 'pending' })
    plan.tasks = plan.tasks.map((task) => task.id === id ? { ...task, scheduled_date: null } : task)
    await ceo.business(true)
    expect((await own())[0]).toMatchObject({ status: 'Backlog' })
    expect((await own())[0]!.scheduledStart).toBeUndefined()
    expect((await own())[0]!.scheduledEnd).toBeUndefined()
    const taskId = (await own())[0]!.id
    expect((await ceo.rpc('planning:save-task', [{ id: taskId, status: 'Scheduled', scheduledStart: '2026-11-09' }])).ok).toBe(true)
    await new Promise((done) => setTimeout(done, 400))
    expect(plan.tasks.find((task) => task.id === id)!.scheduled_date).toBe('2026-11-09')
    expect(planPosts.some((post) => post.task_id === id && (post.patch as { scheduled_date?: string }).scheduled_date === '2026-11-09')).toBe(true)
    expect(await own()).toHaveLength(1)
  })

  it('shows a sync error when source checks are unfinished, and retries after they are verified', async () => {
    const id = 'manual:source-checks'
    plan.tasks.push({ id, title: 'Verify the source checklist', details: '', scheduled_date: null, status: 'planned', owner: 'you', owner_label: 'You', login: '', owner_title: 'CEO', done_checks: [{ text: 'Inspect the source evidence', done: false }] })
    const initial = await ceo.business(true)
    const taskId = initial.added[`plan:${id}`][0].id
    await ceo.rpc('planning:save-task', [{ id: taskId, status: 'Done' }])
    await new Promise((done) => setTimeout(done, 400))
    expect((await ceo.business(true)).added[`plan:${id}`][0].syncError).toContain('Complete the defined checks')
    expect(plan.tasks.find((task) => task.id === id)!.status).toBe('planned')
    plan.tasks = plan.tasks.map((task) => task.id === id ? { ...task, done_checks: [{ text: 'Inspect the source evidence', done: true }] } : task)
    await ceo.business(true)
    await ceo.rpc('planning:save-task', [{ id: taskId, status: 'Done' }])
    await new Promise((done) => setTimeout(done, 400))
    expect(plan.tasks.find((task) => task.id === id)!.status).toBe('done')
    expect((await ceo.business(true)).added[`plan:${id}`][0].syncError).toBeUndefined()
  })

  it('syncs Weekly work: Marketing done closes it here; done here marks it done in Marketing', async () => {
    expect((await ceo.rpc('planning:save-task', [{ id: 'self-p1', title: 'Film 3 Reels', status: 'Scheduled', scheduledStart: '2026-10-16', holefmRef: 'plan:manual:p1' }])).ok).toBe(true)
    expect((await coo.rpc('planning:save-task', [{ id: 'self-p2', title: 'Post Stories', status: 'Scheduled', scheduledStart: '2026-10-17', holefmRef: 'plan:manual:p2' }])).ok).toBe(true)
    // Marketing moves p2 to another day, then marks it done there.
    plan = { ...plan, tasks: plan.tasks.map((t) => t.id === 'manual:p2' ? { ...t, scheduled_date: '2026-10-18' } : t) }
    expect((await coo.business(true)).added['plan:manual:p2'][0].status).toBe('Scheduled')
    const moved = (await coo.rpc<Array<{ id: string; scheduledStart: string }>>('workspace:list-records', ['db_tasks'])).result!.find((t) => t.id === 'self-p2')!
    expect(moved.scheduledStart).toBe('2026-10-18')
    plan = { ...plan, tasks: plan.tasks.map((t) => t.id === 'manual:p2' ? { ...t, status: 'done' } : t) }
    expect((await coo.business(true)).added['plan:manual:p2'][0].status).toBe('Done')
    // The CEO ticks p1 done in Self: Marketing's planner gets it.
    expect((await ceo.rpc('planning:save-task', [{ id: 'self-p1', status: 'Done' }])).ok).toBe(true)
    await new Promise((done) => setTimeout(done, 400))
    expect(planPosts.some((post) => post.task_id === 'manual:p1' && (post.patch as { status: string }).status === 'done')).toBe(true)
    expect(plan.tasks.find((t) => t.id === 'manual:p1')!.status).toBe('done')
    expect(planPosts.filter((post) => post.task_id === 'manual:p2')).toHaveLength(0) // done in Marketing first: never sent back
  })
})

describe('Automatic weekly KPIs, Polaris and hours', () => {
  const ceo = person('main.aaaaaaaa-0001', { 'X-Holeai-Name': 'Owner', 'X-Holeai-Role': 'owner', 'X-Holeai-Username': 'boss', 'X-Holeai-Modes': 'chatting,marketing,generate,self', 'X-Holeai-Money': '1' })

  it("puts Marketing's weekly posting KPIs in the person's own metrics, pinned with a target and a daily reading", async () => {
    await ceo.signIn()
    const data = await ceo.business(true)
    expect(data.view.polaris.rows[0]).toMatchObject({ key: 'subs_per_1m', status: 'MATURING' })
    const metrics = (await ceo.rpc<Array<Record<string, unknown>>>('workspace:list-records', ['db_metrics'])).result!
    const auto = metrics.find((metric) => metric.holefmRef === 'kpi:week:stories' && metric.holefmAuto === true)!
    expect(auto).toMatchObject({ inputFrequency: 'weekly', aggregation: 'last', showInTodayOutput: true, target: 42 })
    // The reading is logged on the next fetch once the metric exists; a second fetch never duplicates the metric.
    await ceo.business(true)
    const again = (await ceo.rpc<Array<Record<string, unknown>>>('workspace:list-records', ['db_metrics'])).result!
    expect(again.filter((metric) => metric.holefmRef === 'kpi:week:stories' && metric.holefmAuto === true)).toHaveLength(1)
    const readings = (await ceo.rpc<Array<{ metricId: string; numericValue: number; source: string }>>('entity:list', ['observations'])).result!.filter((r) => r.metricId === auto.id)
    expect(readings.map((reading) => [reading.numericValue, reading.source])).toEqual([[storiesActual, 'hole.fm']])
  })

  it("sends this person's hours to Marketing as the CEO, once every few minutes", async () => {
    await ceo.business(true)
    await new Promise((done) => setTimeout(done, 300))
    expect(hoursPosts.length).toBeGreaterThanOrEqual(1)
    expect(hoursPosts[0]).toMatchObject({ title: 'ceo', username: 'boss', week_start: '2026-10-12' })
    expect(typeof hoursPosts[0]!.hours).toBe('number')
    const sent = hoursPosts.length
    await ceo.business(true)
    await new Promise((done) => setTimeout(done, 300))
    expect(hoursPosts.length).toBe(sent) // throttled
  })
})

describe('Real revenue into the Business book', () => {
  const ceo = person('main.aaaaaaaa-0001', { 'X-Holeai-Name': 'Owner', 'X-Holeai-Role': 'owner', 'X-Holeai-Username': 'boss', 'X-Holeai-Modes': 'chatting,marketing,generate,self', 'X-Holeai-Money': '1' })
  const coo = person('main.aaaaaaaa-0002', { 'X-Holeai-Name': 'Partner', 'X-Holeai-Title': 'coo', 'X-Holeai-Username': 'gf', 'X-Holeai-Modes': 'marketing,self', 'X-Holeai-Money': '1' })
  type Dash = { books: Array<{ id: string }>; entries: Array<{ id: string; description: string }> }
  const entriesOf = async (p: ReturnType<typeof person>) => {
    await p.rpc('accounting:sync-open')
    return ((await p.rpc<Dash>('accounting:dashboard', ['accounting_book_business', '2026-10'])).result?.entries ?? []).filter((entry) => entry.id.startsWith('holefm-net-'))
  }

  it('posts nothing until the owner switches it on, then once per finished day, never twice, and only the owner can switch it', async () => {
    for (const p of [ceo, coo]) await p.signIn()
    await ceo.business(true)
    expect(await entriesOf(ceo)).toHaveLength(0)
    // Switch on through the owner's session, using the page's own request.
    expect((await ceo.setRevenue(true))).toBe(200)
    expect((await coo.setRevenue(true))).toBe(403)
    await ceo.business(true)
    await ceo.business(true)
    const mine = await entriesOf(ceo)
    expect(mine.map((entry) => entry.description)).toEqual(['hole.fm Reels NET revenue 2026-10-13'])
    await new Promise((done) => setTimeout(done, 1500))
    expect((await entriesOf(coo)).map((entry) => entry.id)).toEqual(['holefm-net-2026-10-13'])
  })
})

describe('One task list: Marketing hands out the work, each Self does it (owner 2026-10-21)', () => {
  const ceo = person('main.aaaaaaaa-0001', { 'X-Holeai-Name': 'Owner', 'X-Holeai-Role': 'owner', 'X-Holeai-Username': 'boss', 'X-Holeai-Modes': 'chatting,marketing,generate,self', 'X-Holeai-Money': '1' })
  const coo = person('main.aaaaaaaa-0002', { 'X-Holeai-Name': 'Partner', 'X-Holeai-Title': 'coo', 'X-Holeai-Username': 'gf', 'X-Holeai-Modes': 'marketing,self', 'X-Holeai-Money': '1' })
  const list = async (p: ReturnType<typeof person>) => (await p.rpc<Array<Record<string, any>>>('workspace:list-records', ['db_tasks'])).result!
  const settle = () => new Promise((done) => setTimeout(done, 1500))

  it("puts each person's automatic tasks in their own list, closes them in Marketing when ticked, and brings them back on a later day", async () => {
    for (const p of [ceo, coo]) await p.signIn()
    tasks = [
      { id: 'setup:ig11', title: 'Finish the IG11 setup checklist', detail: 'Bio link, highlights', owner: 'coo', owner_label: 'COO', owner_title: 'COO', login: 'gf', can_close: false },
      { id: 'decide:camp_9', title: 'Decide camp_9', detail: '', owner: 'ceo', owner_label: 'CEO', owner_title: 'CEO', login: 'boss', can_close: false }
    ]
    await coo.business(true)
    await ceo.business(true)
    const mine = (await list(coo)).filter((task) => task.holefmRef === 'task:setup:ig11')
    expect(mine).toHaveLength(1)
    expect(mine[0]).toMatchObject({ status: 'Scheduled', holefmKind: 'auto', calendarSyncStatus: 'local_only' })
    expect((await list(coo)).some((task) => task.holefmRef === 'task:decide:camp_9')).toBe(false)
    expect((await list(ceo)).filter((task) => task.holefmRef === 'task:decide:camp_9')).toHaveLength(1)
    // The COO ticks it in Self: Marketing gets "closed by COO".
    expect((await coo.rpc('planning:save-task', [{ id: mine[0]!.id, status: 'Done' }])).ok).toBe(true)
    await settle()
    expect(closures.get('setup:ig11')).toBe('COO')
    await coo.business(true)
    expect((await list(coo)).find((task) => task.id === mine[0]!.id)).toMatchObject({ status: 'Done', holefmClosedSynced: true })
    // A later day: Marketing still sees it open, so it comes back once (never a second copy).
    closures.delete('setup:ig11')
    const done = (await list(coo)).find((task) => task.id === mine[0]!.id)!
    await coo.rpc('workspace:save-record', ['db_tasks', { ...done, holefmClosedDay: '2000-01-01' }])
    await coo.business(true)
    const back = (await list(coo)).filter((task) => task.holefmRef === 'task:setup:ig11')
    expect(back).toHaveLength(1)
    expect(back[0]!.status).toBe('Scheduled')
    expect(String(back[0]!.notes)).toContain('still sees this open')
  })

  it('sends a company task made in Self to Weekly work once, then renames sync both ways', async () => {
    const before = plan.tasks.length
    expect((await ceo.rpc('planning:save-task', [{ id: 'co-film', title: 'Film the IG12 intro', status: 'Scheduled', scheduledStart: '2026-10-23', companyScope: 'company' }])).ok).toBe(true)
    await settle()
    await ceo.business(true)
    await settle()
    const made = plan.tasks.filter((task) => task.title === 'Film the IG12 intro')
    expect(made).toHaveLength(1)
    expect(plan.tasks.length).toBe(before + 1)
    expect(made[0]).toMatchObject({ owner: 'ceo', scheduled_date: '2026-10-23' })
    const self = (await list(ceo)).find((task) => task.id === 'co-film')!
    expect(self.holefmRef).toBe(`plan:${made[0]!.id}`)
    // Renamed in Self: Marketing gets the new title.
    expect((await ceo.rpc('planning:save-task', [{ id: 'co-film', title: 'Film the IG12 intro (2 takes)' }])).ok).toBe(true)
    await settle()
    expect(plan.tasks.find((task) => task.id === made[0]!.id)!.title).toBe('Film the IG12 intro (2 takes)')
    // Renamed in Marketing: Self follows.
    plan = { ...plan, tasks: plan.tasks.map((task) => task.id === made[0]!.id ? { ...task, title: 'Film the IG12 intro today' } : task) }
    await ceo.business(true)
    expect((await list(ceo)).find((task) => task.id === 'co-film')!.title).toBe('Film the IG12 intro today')
    expect(plan.tasks.filter((task) => task.title.startsWith('Film the IG12 intro'))).toHaveLength(1)
  })

  it('keeps personal tasks in Self only', async () => {
    const before = planPosts.length
    expect((await ceo.rpc('planning:save-task', [{ id: 'gym', title: 'Gym', status: 'Scheduled', scheduledStart: '2026-10-23' }])).ok).toBe(true)
    await settle()
    await ceo.business(true)
    await settle()
    expect(plan.tasks.some((task) => task.title === 'Gym')).toBe(false)
    expect(planPosts.slice(before).some((post) => (post.patch as { title?: string })?.title === 'Gym')).toBe(false)
  })
})
