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

const KEY = 'test-sso-key-0123456789abcdef'
let base = ''
let shutdown: () => void = () => undefined

beforeAll(async () => {
  const dataDir = mkdtempSync(join(tmpdir(), 'tos-server-sso-'))
  const config: ServerConfig = {
    host: '127.0.0.1', port: 0, dataDir, appRoot: resolve('.'), webRoot: join(dataDir, 'no-web-build'), version: 'test',
    trustProxy: false, cookieSecure: false, allowSignup: true, lanSync: false, ssoKey: KEY, holefmUrl: 'http://holefm.test'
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

/** A browser behind Caddy: HoleAI's identity headers on every request (or none / a wrong key). */
type Identity = { user: string; name?: string; role?: string; key?: string; workspace?: string; title?: string; money?: boolean }
function browser(identity?: Identity) {
  let cookie = ''
  let csrf = ''
  const headers = (): Record<string, string> => ({
    Origin: base,
    ...(identity ? { 'X-Holeai-Self-Key': identity.key ?? KEY, 'X-Holeai-User': identity.user, 'X-Holeai-Name': encodeURIComponent(identity.name ?? 'Person'),
      'X-Holeai-Role': identity.role ?? 'member', 'X-Holeai-Workspace-Name': encodeURIComponent(identity.workspace ?? 'hole.fm'),
      'X-Holeai-Title': identity.title ?? '', 'X-Holeai-Money': identity.money === false ? '0' : '1' } : {}),
    ...(cookie ? { Cookie: cookie } : {}), ...(csrf ? { 'X-CSRF-Token': csrf } : {})
  })
  return {
    setIdentity: (next: typeof identity) => { identity = next },
    async status() {
      const response = await fetch(`${base}/api/auth/status`, { headers: headers() })
      const set = response.headers.get('set-cookie')
      if (set) cookie = set.split(';')[0]!
      const payload = await response.json() as Record<string, any>
      if (typeof payload.csrf === 'string') csrf = payload.csrf
      return payload
    },
    async post(path: string, body: unknown) {
      return (await fetch(base + path, { method: 'POST', body: JSON.stringify(body), headers: { ...headers(), 'Content-Type': 'application/json' } })).status
    },
    async rpc<T = unknown>(channel: string, args: unknown[] = []) {
      const response = await fetch(`${base}/api/rpc/${channel}`, { method: 'POST', body: encodeWire({ args }), headers: { ...headers(), 'Content-Type': 'application/json' } })
      return { status: response.status, payload: decodeWire<{ ok: boolean; result?: T; error?: string }>(await response.text()) }
    },
    async get(path: string) {
      const response = await fetch(base + path, { headers: headers() })
      return { status: response.status, payload: await response.json().catch(() => null) as any }
    }
  }
}

describe('HoleAI sign-in', () => {
  it('creates one private account per HoleAI person on first visit and signs them in', async () => {
    const owner = browser({ user: 'main.11111111-aaaa', name: 'Owner', role: 'owner' })
    const first = await owner.status()
    expect(first).toMatchObject({ authenticated: true, account: { name: 'Owner', role: 'admin' } })
    expect((await owner.rpc('app:bootstrap')).payload.ok).toBe(true)
    const again = await owner.status()
    expect(again.account.id).toBe(first.account.id)

    const partner = browser({ user: 'main.22222222-bbbb', name: 'Partner' })
    const theirs = await partner.status()
    expect(theirs).toMatchObject({ authenticated: true, account: { role: 'user' } })
    expect(theirs.account.id).not.toBe(first.account.id)
  })

  it('refuses requests without the proxy key, with a wrong key or a malformed user', async () => {
    expect(await browser().status()).toMatchObject({ authenticated: false })
    expect(await browser({ user: 'main.33333333-cccc', key: 'wrong-key' }).status()).toMatchObject({ authenticated: false })
    expect(await browser({ user: 'not a user id' }).status()).toMatchObject({ authenticated: false })
  })

  it('drops a session once HoleAI names someone else, and closes password sign-in', async () => {
    const shared = browser({ user: 'main.44444444-dddd', name: 'First' })
    const first = await shared.status()
    shared.setIdentity(undefined)
    expect((await shared.rpc('app:bootstrap')).status).toBe(401)
    shared.setIdentity({ user: 'main.55555555-eeee', name: 'Second' })
    expect((await shared.rpc('app:bootstrap')).status).toBe(401)
    const second = await shared.status()
    expect(second.account.id).not.toBe(first.account.id)

    expect(await shared.post('/api/auth/login', { email: 'x@example.test', password: 'correct horse battery staple' })).toBe(403)
    expect(await shared.post('/api/auth/register', { name: 'X', email: 'x@example.test', password: 'correct horse battery staple' })).toBe(403)
    expect(await shared.post('/api/auth/setup', { name: 'X', email: 'x@example.test', password: 'correct horse battery staple' })).toBe(403)
  })
})

type Dashboard = { books: Array<{ id: string; baseCurrency: string }>; accounts: Array<{ id: string; bookId: string; currency: string }>; categories: Array<{ id: string; bookId: string; kind: string }>; entries: Array<{ description: string }> }

describe('Organizations are HoleAI agency accounts, with a shared Company book', () => {
  it('builds one organization per agency account with HoleAI roles, and locks team changes here', async () => {
    const owner = browser({ user: 'main.aaaaaaaa-0001', name: 'Owner', role: 'owner' })
    const status = await owner.status()
    expect(status).toMatchObject({ organization: { name: 'hole.fm', role: 'owner' }, sso: { signOutUrl: '/__holeai/logout' } })
    const coo = browser({ user: 'main.aaaaaaaa-0002', name: 'Partner', title: 'coo' })
    expect((await coo.status()).organization).toMatchObject({ name: 'hole.fm', role: 'admin' })
    const chatter = browser({ user: 'main.aaaaaaaa-0003', name: 'Chatter', title: 'chatter', money: false })
    expect((await chatter.status()).organization).toMatchObject({ name: 'hole.fm', role: 'member' })

    const agency = browser({ user: 'abcd1234.bbbbbbbb-0001', name: 'Agency owner', role: 'owner', workspace: "Lily's agency" })
    const theirs = await agency.status()
    expect(theirs.organization).toMatchObject({ name: "Lily's agency", role: 'owner' })
    expect(theirs.organization.id).not.toBe(status.organization.id)
    expect(theirs.account.role).toBe('user') // only the hole.fm owner is server admin

    const names = ((await owner.get('/api/org')).payload.members as Array<{ name: string }>).map((member) => member.name)
    expect(names).toEqual(expect.arrayContaining(['Owner', 'Partner', 'Chatter']))
    expect(names).not.toContain('Agency owner')
    expect(await coo.post('/api/org/leave', {})).toBe(403)
    expect(await owner.post('/api/org/invites', {})).toBe(403)
  })

  it('shares the Business book with roles that see money, never the Personal book', async () => {
    const owner = browser({ user: 'main.aaaaaaaa-0001', name: 'Owner', role: 'owner' })
    const coo = browser({ user: 'main.aaaaaaaa-0002', name: 'Partner', title: 'coo' })
    const chatter = browser({ user: 'main.aaaaaaaa-0003', name: 'Chatter', title: 'chatter', money: false })
    for (const person of [owner, coo, chatter]) await person.status()
    const post = async (bookId: string, description: string) => {
      const dashboard = (await owner.rpc<Dashboard>('accounting:dashboard', [bookId])).payload.result!
      const base = dashboard.books.find((item) => item.id === bookId)!.baseCurrency
      const account = dashboard.accounts.find((item) => item.bookId === bookId && item.currency === base)!
      const category = dashboard.categories.find((item) => item.bookId === bookId && item.kind === 'income')!
      const posted = await owner.rpc('accounting:post', [{ kind: 'income', bookId, occurredAt: new Date().toISOString(), description, accountId: account.id, categoryId: category.id, amount: '100' }])
      expect(posted.payload.error ?? 'ok').toBe('ok')
    }
    await post('accounting_book_business', 'Agency revenue')
    await post('accounting_book_personal', 'Private household income')

    await new Promise((done) => setTimeout(done, 400)) // the owner's push runs just after each change
    const seen = async (person: ReturnType<typeof browser>, bookId: string) => {
      await person.rpc('accounting:sync-open')
      return ((await person.rpc<Dashboard>('accounting:dashboard', [bookId])).payload.result?.entries ?? []).map((entry) => entry.description)
    }
    expect(await seen(coo, 'accounting_book_business')).toContain('Agency revenue')
    expect(await seen(coo, 'accounting_book_personal')).not.toContain('Private household income')
    expect(await seen(chatter, 'accounting_book_business')).not.toContain('Agency revenue')
    const agency = browser({ user: 'abcd1234.bbbbbbbb-0001', name: 'Agency owner', role: 'owner', workspace: "Lily's agency" })
    await agency.status()
    expect(await seen(agency, 'accounting_book_business')).not.toContain('Agency revenue')
  })
})
