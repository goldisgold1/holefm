import { mkdtempSync, rmSync } from 'node:fs'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type { EntityRecord, PlanningSnapshot } from '../src/shared/contracts.js'
import { decodeWire, encodeWire } from '../src/shared/wire-codec.js'
import type { ServerConfig } from '../src/server/config.js'
import { HoleFmBridge, type BusinessView, type PlanTask } from '../src/server/holefm.js'
import { createHttpServer } from '../src/server/http.js'
import { Organizations } from '../src/server/organizations.js'
import { ServerStore } from '../src/server/store.js'
import { WorkspaceManager } from '../src/server/workspaces.js'

const KEY = 'fixture-self-archive-sso-key-012345'
const TOKEN = `hfm_${'x'.repeat(32)}`
let base = ''
let shutdown = () => {}
let store: ServerStore
let workspaces: WorkspaceManager
let bridge: HoleFmBridge
let planTasks: PlanTask[] = []
let planReply: (() => Promise<Response>) | undefined
let offline = false
const posts: unknown[] = []
const view = (): BusinessView => ({
  generated_at: new Date().toISOString(), macro: {}, one_thing: { steps: [] },
  week: {}, month: {}, kpis: [], objectives: [], tasks: [],
  plan: { revision: 'a'.repeat(64), week_start: '2026-10-12', tasks: planTasks }
})

function person(user: string, role: 'owner' | 'coo', username: string) {
  let cookie = '', csrf = ''
  const headers = () => ({ Origin: base, 'X-Holeai-Self-Key': KEY, 'X-Holeai-User': user,
    'X-Holeai-Name': username, 'X-Holeai-Role': role === 'owner' ? 'owner' : 'member',
    'X-Holeai-Title': role, 'X-Holeai-Username': username, 'X-Holeai-Modes': 'marketing,self',
    Cookie: cookie, 'X-CSRF-Token': csrf, 'Content-Type': 'application/json' })
  return {
    get runtime() { return workspaces.get(store.getAccountByEmail(`${user}@holeai.sso`)!.id) },
    async signIn() {
      const response = await fetch(`${base}/api/auth/status`, { headers: headers() })
      cookie = response.headers.get('set-cookie')!.split(';')[0]!
      csrf = (await response.json() as { csrf: string }).csrf
    },
    async connect() {
      return (await fetch(`${base}/api/business/connection`, { method: 'POST', headers: headers(), body: JSON.stringify({ token: TOKEN }) })).status
    },
    async business() { return (await fetch(`${base}/api/business?fresh=1`, { headers: headers() })).status },
    async rpc<T = unknown>(channel: string, args: unknown[] = []) {
      const response = await fetch(`${base}/api/rpc/${channel}`, { method: 'POST', headers: headers(), body: encodeWire({ args }) })
      return decodeWire<{ ok: boolean; result?: T; error?: string }>(await response.text())
    },
    async tasks() { return (await this.rpc<EntityRecord[]>('workspace:list-records', ['db_tasks'])).result! }
  }
}

const owner = person('main.aaaaaaaa-1001', 'owner', 'vincent-fixture')
const eleanor = person('main.aaaaaaaa-1002', 'coo', 'eleanor-fixture')
const agency = person('agency.aaaaaaaa-1003', 'owner', 'other-tenant-fixture')
function assigned(id: string, date: string | null = null): PlanTask {
  return { id, title: `Fixture ${id}`, details: 'Preserve this history', status: 'planned',
    scheduled_date: date, owner: 'coo', owner_label: 'COO', owner_title: 'COO', login: 'eleanor-fixture' }
}

beforeAll(async () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'self-archive-fixture-'))
  const config: ServerConfig = { host: '127.0.0.1', port: 0, dataDir, appRoot: resolve('.'),
    webRoot: join(dataDir, 'no-web'), version: 'fixture', trustProxy: false, cookieSecure: false,
    allowSignup: false, lanSync: false, ssoKey: KEY, holefmUrl: 'http://fixture.invalid' }
  store = new ServerStore(join(dataDir, 'server.sqlite'))
  const organizations = new Organizations(store), masterKey = Buffer.alloc(32, 7)
  workspaces = new WorkspaceManager({ dataDir, appRoot: config.appRoot, version: 'fixture', masterKey }, organizations)
  const fakeFetch = (async (url: string, init?: RequestInit) => {
    if (offline) throw new Error('Fixture Marketing offline')
    if (url.endsWith('/api/work-planning') && init?.method === 'POST') {
      posts.push(JSON.parse(String(init.body)))
      return planReply ? planReply() : new Response('{"ok":true}', { status: 200 })
    }
    return new Response(JSON.stringify(view()), { status: 200 })
  }) as typeof fetch
  bridge = new HoleFmBridge(store, masterKey, config.holefmUrl, fakeFetch)
  const server = createHttpServer({ config, store, workspaces, organizations, masterKey, holefm: bridge })
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done))
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`
  for (const p of [owner, eleanor, agency]) await p.signIn()
  expect(await owner.connect()).toBe(200)
  expect(await agency.connect()).toBe(200)
  shutdown = () => {
    server.closeAllConnections(); server.close(); workspaces.closeAll(); store.close()
    rmSync(dataDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 })
  }
}, 30_000)
afterAll(() => shutdown())

describe('recoverable task Archive with Marketing sync', () => {
  it('archives only Eleanor\'s assigned task and keeps it hidden after business refresh and workspace reopen', async () => {
    const source = assigned('archive-reload', '2026-10-16')
    planTasks = [source]
    for (const p of [owner, eleanor, agency]) expect(await p.business()).toBe(200)
    expect((await owner.tasks()).some(t => t.holefmRef === `plan:${source.id}`)).toBe(false)
    expect((await agency.tasks()).some(t => t.holefmRef === `plan:${source.id}`)).toBe(false)
    const task = (await eleanor.tasks()).find(t => t.holefmRef === `plan:${source.id}`)!
    expect(task).toBeDefined()
    const before = posts.length
    expect((await eleanor.rpc('planning:archive-task', [task.id, false])).ok).toBe(true)
    expect((await eleanor.tasks()).some(t => t.id === task.id)).toBe(false)
    expect(await eleanor.business()).toBe(200)
    expect((await eleanor.tasks()).some(t => t.id === task.id)).toBe(false)
    const snapshot = (await eleanor.rpc<PlanningSnapshot>('planning:list', ['2026-10-16', false, 'week'])).result!
    expect(snapshot.tasks.some(t => t.id === task.id)).toBe(false)
    const id = eleanor.runtime.accountId
    workspaces.reload(id)
    await new Promise<void>(done => setImmediate(done))
    expect(await eleanor.business()).toBe(200)
    expect((await eleanor.tasks()).some(t => t.id === task.id)).toBe(false)
    expect(eleanor.runtime.database.get('workspaceRecords', `db_tasks:${task.id}`)?.archived).toBe(true)
    expect(eleanor.runtime.database.listTrash().find(t => t.entityId === task.id)?.snapshot).toMatchObject({ title: source.title, holefmRef: `plan:${source.id}` })
    expect(posts.length).toBe(before)
    expect(source.status).toBe('planned')
  })

  it('treats repeat Archive as a no-op and allows an explicit history restore', async () => {
    const source = assigned('archive-repeat')
    planTasks = [source]; await eleanor.business()
    const task = (await eleanor.tasks()).find(t => t.holefmRef === `plan:${source.id}`)!
    expect((await eleanor.rpc('planning:archive-task', [task.id, false])).ok).toBe(true)
    const entry = eleanor.runtime.database.listTrash().find(t => t.entityId === task.id)!
    await new Promise(done => setTimeout(done, 5))
    expect((await eleanor.rpc('planning:archive-task', [task.id, false])).ok).toBe(true)
    expect(eleanor.runtime.database.listTrash().filter(t => t.entityId === task.id)).toEqual([entry])
    eleanor.runtime.database.restoreTrash(entry.id)
    await eleanor.business()
    expect((await eleanor.tasks()).filter(t => t.id === task.id)).toHaveLength(1)
  })

  it.each([true, false])('an in-flight Marketing sync response (success=%s) cannot unarchive a task', async success => {
    const source = assigned(`archive-race-${success}`)
    planTasks = [source]; await eleanor.business()
    const workspace = eleanor.runtime
    const task = workspace.database.listWorkspaceRecords('db_tasks').find(t => t.holefmRef === `plan:${source.id}`)!
    workspace.database.saveWorkspaceRecord('db_tasks', { ...task, status: 'Done' })
    let release!: () => void, started!: () => void
    const pending = new Promise<void>(done => { started = done })
    planReply = async () => { started(); await new Promise<void>(done => { release = done }); return new Response(JSON.stringify(success ? { ok: true } : { error: 'Fixture failure' }), { status: success ? 200 : 502 }) }
    const orgId = store.membershipFor(workspace.accountId)!.org.id
    const push = bridge.pushPlanChanges(orgId, workspace)
    await pending
    await workspace.planning.archiveTask(task.id, false)
    release(); await push; planReply = undefined
    expect(workspace.database.get('workspaceRecords', `db_tasks:${task.id}`)?.archived).toBe(true)
    expect(workspace.database.listWorkspaceRecords('db_tasks').some(t => t.id === task.id)).toBe(false)
  })

  it('keeps archive local even when Marketing is unavailable, then does not reimport on retry', async () => {
    const source = assigned('archive-offline')
    planTasks = [source]; await eleanor.business()
    const task = (await eleanor.tasks()).find(t => t.holefmRef === `plan:${source.id}`)!
    offline = true
    try {
      expect((await eleanor.rpc('planning:archive-task', [task.id, false])).ok).toBe(true)
      expect((await eleanor.tasks()).some(t => t.id === task.id)).toBe(false)
    } finally { offline = false }
    await eleanor.business()
    expect((await eleanor.tasks()).some(t => t.id === task.id)).toBe(false)
  })
})
