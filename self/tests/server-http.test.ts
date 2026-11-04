import { mkdtempSync, rmSync } from 'node:fs'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { decodeWire, encodeWire } from '../src/shared/wire-codec.js'
import type { ServerConfig } from '../src/server/config.js'
import { createHttpServer } from '../src/server/http.js'
import { Organizations } from '../src/server/organizations.js'
import { ServerStore } from '../src/server/store.js'
import { WorkspaceManager } from '../src/server/workspaces.js'

let base = ''
let shutdown: () => void = () => undefined

beforeAll(async () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'tos-server-http-'))
  const config: ServerConfig = {
    host: '127.0.0.1', port: 0, dataDir, appRoot: resolve('.'), webRoot: join(dataDir, 'no-web-build'), version: 'test',
    trustProxy: false, cookieSecure: false, allowSignup: false, lanSync: false, holefmUrl: 'http://holefm.test'
  }
  const store = new ServerStore(join(dataDir, 'server.sqlite'))
  const organizations = new Organizations(store)
  const workspaces = new WorkspaceManager({ dataDir, appRoot: config.appRoot, version: 'test', masterKey: Buffer.alloc(32, 3) }, organizations)
  const server = createHttpServer({ config, store, workspaces, organizations })
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done))
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`
  shutdown = () => {
    server.closeAllConnections()
    server.close()
    workspaces.closeAll()
    store.close()
    try { rmSync(dataDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 }) } catch { /* Temp folder. */ }
  }
})

afterAll(() => shutdown())

function client() {
  let cookie = ''
  let csrf = ''
  async function request(path: string, init: { method?: string; body?: BodyInit; headers?: Record<string, string>; origin?: string } = {}) {
    const response = await fetch(base + path, {
      method: init.method ?? 'GET',
      body: init.body,
      headers: { Origin: init.origin ?? base, ...(cookie ? { Cookie: cookie } : {}), ...(csrf ? { 'X-CSRF-Token': csrf } : {}), ...init.headers }
    })
    const setCookie = response.headers.get('set-cookie')
    if (setCookie) cookie = setCookie.split(';')[0]!
    return response
  }
  async function json(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST') {
    const response = await request(path, { method, body: body === undefined ? undefined : JSON.stringify(body), headers: body === undefined ? {} : { 'Content-Type': 'application/json' } })
    const payload = await response.json().catch(() => null) as Record<string, unknown> | null
    if (payload && typeof payload.csrf === 'string') csrf = payload.csrf
    return { status: response.status, payload }
  }
  async function rpc(channel: string, args: unknown[] = [], uploads: string[] = []) {
    const response = await request(`/api/rpc/${channel}`, { method: 'POST', body: encodeWire({ args, uploads }), headers: { 'Content-Type': 'application/json' } })
    return { status: response.status, payload: decodeWire<{ ok: boolean; result?: unknown; error?: string; downloads?: Array<{ url: string; filename: string }> }>(await response.text()) }
  }
  return { request, json, rpc, dropCsrf: () => { csrf = '' } }
}

describe('TranscendenceOS HTTP server', () => {
  it('runs first-time setup, then requires a session and a CSRF token for RPC', async () => {
    const anonymous = client()
    expect((await anonymous.json('/api/auth/status')).payload).toMatchObject({ authenticated: false, setupRequired: true })
    expect((await anonymous.rpc('app:bootstrap')).status).toBe(401)

    const owner = client()
    const setup = await owner.json('/api/auth/setup', { name: 'Owner', email: 'owner@example.test', password: 'correct horse battery staple' })
    expect(setup.status).toBe(200)
    expect(setup.payload).toMatchObject({ authenticated: true, account: { role: 'admin' } })
    expect((await owner.json('/api/auth/setup', { name: 'Again', email: 'again@example.test', password: 'correct horse battery staple' })).status).toBe(409)

    const boot = await owner.rpc('app:bootstrap')
    expect(boot.payload.ok).toBe(true)
    expect((await owner.rpc('no:such-channel')).status).toBe(404)
    owner.dropCsrf()
    expect((await owner.rpc('app:bootstrap')).status).toBe(403)
  }, 60_000)

  it('blocks cross-site logins, wrong passwords, and closed sign-ups', async () => {
    const visitor = client()
    const crossSite = await visitor.request('/api/auth/login', { method: 'POST', origin: 'https://evil.example', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email: 'owner@example.test', password: 'correct horse battery staple' }) })
    expect(crossSite.status).toBe(403)
    expect((await visitor.json('/api/auth/login', { email: 'owner@example.test', password: 'wrong password entirely' })).status).toBe(401)
    expect((await visitor.json('/api/auth/register', { name: 'Stranger', email: 'stranger@example.test', password: 'correct horse battery staple' })).status).toBe(403)
  }, 60_000)

  it('downloads a backup and restores it through an upload', async () => {
    const owner = client()
    expect((await owner.json('/api/auth/login', { email: 'owner@example.test', password: 'correct horse battery staple' })).status).toBe(200)
    await owner.rpc('planning:save-task', [{ title: 'Before backup', status: 'Backlog' }])

    const backup = await owner.rpc('data:backup')
    expect(backup.payload.ok).toBe(true)
    const download = backup.payload.downloads?.[0]
    expect(download?.filename).toMatch(/\.sqlite$/)
    const file = await owner.request(download!.url)
    expect(file.status).toBe(200)
    const bytes = new Uint8Array(await file.arrayBuffer())
    expect(new TextDecoder().decode(bytes.slice(0, 15))).toBe('SQLite format 3')

    await owner.rpc('planning:save-task', [{ title: 'After backup', status: 'Backlog' }])
    const upload = await owner.request('/api/uploads', { method: 'POST', body: bytes, headers: { 'Content-Type': 'application/octet-stream', 'X-File-Name': encodeURIComponent('restore.sqlite') } })
    const { id } = await upload.json() as { id: string }
    const restored = await owner.rpc('data:restore', [], [id])
    expect(restored.payload).toMatchObject({ ok: true, result: true })

    await new Promise((done) => setTimeout(done, 100))
    const titles = ((await owner.rpc('workspace:list-records', ['db_tasks'])).payload.result as Array<{ title: string }>).map((task) => task.title)
    expect(titles).toContain('Before backup')
    expect(titles).not.toContain('After backup')
  }, 120_000)
})
