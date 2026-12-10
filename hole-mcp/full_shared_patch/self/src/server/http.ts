import { createHash, randomBytes, randomUUID, timingSafeEqual } from 'node:crypto'
import { createReadStream, existsSync, mkdirSync, readFileSync, renameSync, rmSync, statSync, createWriteStream, writeFileSync } from 'node:fs'
import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http'
import { basename, extname, join, normalize, resolve, sep } from 'node:path'
import { pipeline } from 'node:stream/promises'
import { brotliCompressSync, constants as zlibConstants, gzipSync } from 'node:zlib'
import { decodeWire, encodeWire } from '../shared/wire-codec.js'
import type { IpcCallContext, OpenFilesOptions, SaveFileOptions } from '../main/ipc-host.js'
import type { ServerConfig } from './config.js'
import { OrganizationError, type Organizations } from './organizations.js'
import { hashPassword, passwordProblem, verifyAgainstDummy, verifyPassword } from './passwords.js'
import type { Account, ServerStore, SessionRecord } from './store.js'
import { DESKTOP_ONLY_MESSAGE, type WorkspaceRuntime } from './workspace.js'
import type { WorkspaceManager } from './workspaces.js'
import { HoleFmBridge } from './holefm.js'
import { applyGameEvents, recordTextReply } from './game-events.js'
import { findDayStep, markDayStep } from '../main/game-state.js'
import { GameLongPoll } from './game-longpoll.js'

const SESSION_COOKIE = 'tos_session'
const JSON_LIMIT = 2 * 1024 * 1024
const RPC_LIMIT = 25 * 1024 * 1024
const UPLOAD_LIMIT = 512 * 1024 * 1024
const CLIENT_ID = /^[A-Za-z0-9_-]{8,64}$/
const CHANNEL = /^[a-z0-9-]+(?::[a-z0-9-]+)+$/

/** Channels that drive Electron windows or local OS integration and have no browser equivalent. */
const DESKTOP_ONLY_CHANNELS = new Set([
  'browser:show', 'browser:navigate', 'embed:show', 'embed:navigate',
  'google-calendar:import-credentials', 'google-calendar:connect',
  'time-tracking:start-universal-god-mode'
])

class HttpError extends Error {
  constructor(readonly status: number, message: string) { super(message) }
}

type AuthContext = { account: Account; session: SessionRecord; token: string }

type Upload = { id: string; accountId: string; dir: string; path: string; name: string; createdAt: number }
type Download = { accountId: string; dir: string; path: string; filename: string; expiresAt: number }

export type HttpDependencies = {
  config: ServerConfig
  store: ServerStore
  workspaces: WorkspaceManager
  organizations: Organizations
  /** Encrypts per-organization connection keys (the hole.fm Marketing token). */
  masterKey?: Buffer
  holefm?: HoleFmBridge
}

// ── Small helpers ──────────────────────────────────────────────────────────

function parseCookies(header: string | undefined): Record<string, string> {
  const cookies: Record<string, string> = {}
  for (const part of (header ?? '').split(';')) {
    const index = part.indexOf('=')
    if (index < 0) continue
    const key = part.slice(0, index).trim()
    if (key) cookies[key] = decodeURIComponent(part.slice(index + 1).trim())
  }
  return cookies
}

function cleanEmail(value: unknown): string {
  const email = String(value ?? '').trim().toLowerCase()
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) || email.length > 200) throw new HttpError(400, 'Enter a valid email address.')
  return email
}

function cleanName(value: unknown): string {
  const name = String(value ?? '').trim().replace(/\s+/g, ' ')
  if (!name || name.length > 60 || /\p{Cc}/u.test(name)) throw new HttpError(400, 'Enter your name (up to 60 characters).')
  return name
}

function requirePassword(value: unknown): string {
  const problem = passwordProblem(value)
  if (problem) throw new HttpError(400, problem)
  return value as string
}

function safeFileName(name: string): string {
  const cleaned = basename(name).replace(/[^\w.\- ()[\]]+/g, '_').replace(/^\.+/, '').slice(0, 120)
  return cleaned || 'file'
}

function publicAccount(account: Account): Pick<Account, 'id' | 'name' | 'email' | 'role' | 'createdAt'> {
  return { id: account.id, name: account.name, email: account.email, role: account.role, createdAt: account.createdAt }
}

class RateLimiter {
  private readonly hits = new Map<string, number[]>()
  constructor(private readonly limit: number, private readonly windowMs: number) {}
  check(key: string): void {
    const now = Date.now()
    const recent = (this.hits.get(key) ?? []).filter((at) => now - at < this.windowMs)
    if (recent.length >= this.limit) {
      this.hits.set(key, recent)
      throw new HttpError(429, 'Too many attempts. Wait a few minutes and try again.')
    }
    recent.push(now)
    this.hits.set(key, recent)
  }
  reset(key: string): void { this.hits.delete(key) }
  prune(): void {
    const now = Date.now()
    for (const [key, hits] of this.hits) if (hits.every((at) => now - at >= this.windowMs)) this.hits.delete(key)
  }
}

const MIME: Record<string, string> = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.webmanifest': 'application/manifest+json; charset=utf-8',
  '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif',
  '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.mp3': 'audio/mpeg', '.wasm': 'application/wasm',
  '.txt': 'text/plain; charset=utf-8', '.map': 'application/json; charset=utf-8', '.mjs.map': 'application/json; charset=utf-8'
}
const COMPRESSIBLE = new Set(['.html', '.js', '.mjs', '.css', '.json', '.webmanifest', '.svg', '.txt', '.map', '.ico'])

// ── Server ─────────────────────────────────────────────────────────────────

export function createHttpServer({ config, store, workspaces, organizations, masterKey, holefm: bridge }: HttpDependencies): Server {
  const holefm = bridge ?? new HoleFmBridge(store, masterKey, config.holefmUrl, fetch, process.env.TOS_HUD_TOKEN_FILE || '/opt/transcendence/hud-reply.token')
  const loginLimiter = new RateLimiter(10, 15 * 60_000)
  const signupLimiter = new RateLimiter(10, 60 * 60_000)
  const inviteLimiter = new RateLimiter(60, 15 * 60_000)
  const uploads = new Map<string, Upload>()
  const downloads = new Map<string, Download>()
  const staticCache = new Map<string, { body: Buffer; encoding?: string; type: string; etag: string }>()
  const uploadRoot = join(config.dataDir, 'tmp', 'uploads')
  const downloadRoot = join(config.dataDir, 'tmp', 'downloads')
  rmSync(join(config.dataDir, 'tmp'), { recursive: true, force: true })
  mkdirSync(uploadRoot, { recursive: true })
  mkdirSync(downloadRoot, { recursive: true })

  const housekeeping = setInterval(() => {
    const now = Date.now()
    for (const [id, upload] of uploads) if (now - upload.createdAt > 3_600_000) { uploads.delete(id); rmSync(upload.dir, { recursive: true, force: true }) }
    for (const [token, download] of downloads) if (download.expiresAt < now) { downloads.delete(token); rmSync(download.dir, { recursive: true, force: true }) }
    loginLimiter.prune(); signupLimiter.prune(); inviteLimiter.prune()
    store.pruneExpiredSessions()
    workspaces.closeIdle(6 * 3_600_000)
  }, 60_000)
  housekeeping.unref()

  const allowSignup = (): boolean => {
    const stored = store.getSetting('allow_signup')
    return stored === undefined ? config.allowSignup : stored === '1'
  }

  const clientIp = (req: IncomingMessage): string => {
    const forwarded = config.trustProxy ? String(req.headers['x-forwarded-for'] ?? '').split(',')[0]?.trim() : ''
    return forwarded || req.socket.remoteAddress || 'unknown'
  }

  const isSecure = (req: IncomingMessage): boolean => {
    if (config.cookieSecure !== 'auto') return config.cookieSecure
    if ((req.socket as { encrypted?: boolean }).encrypted) return true
    if (config.trustProxy && String(req.headers['x-forwarded-proto'] ?? '').split(',')[0]?.trim() === 'https') return true
    return Boolean(config.publicUrl?.startsWith('https://'))
  }

  const expectedOrigin = (req: IncomingMessage): string => {
    const host = (config.trustProxy ? String(req.headers['x-forwarded-host'] ?? '') : '') || String(req.headers.host ?? '')
    return `${isSecure(req) ? 'https' : 'http'}://${host}`
  }

  const publicBase = (req: IncomingMessage): string => config.publicUrl ?? expectedOrigin(req)

  const assertSameOrigin = (req: IncomingMessage): void => {
    const origin = req.headers.origin
    if (!origin) return
    const allowed = new Set([expectedOrigin(req), config.publicUrl].filter(Boolean))
    if (!allowed.has(origin)) throw new HttpError(403, 'Cross-site request blocked.')
  }

  const setSessionCookie = (req: IncomingMessage, res: ServerResponse, token: string, maxAgeSeconds: number): void => {
    const parts = [`${SESSION_COOKIE}=${token}`, 'Path=/', 'HttpOnly', 'SameSite=Lax', `Max-Age=${maxAgeSeconds}`]
    if (isSecure(req)) parts.push('Secure')
    res.setHeader('Set-Cookie', parts.join('; '))
  }

  // HoleAI sign-in (TRANSCENDENCE_SSO_KEY): Caddy asks HoleAI who is signed in, drops any client copy of these headers and
  // adds them with the shared key. Each HoleAI person maps to one account here (created on first visit), so their workspace
  // stays private; a session only counts while HoleAI still names the same person.
  const keyDigest = config.ssoKey ? createHash('sha256').update(config.ssoKey).digest() : undefined
  type SsoIdentity = { email: string; name: string; admin: boolean; username: string; modes: string[]
    workspaceKey: string; workspaceName: string; orgRole: 'owner' | 'admin' | 'member'; money: boolean; title: string }
  const header = (req: IncomingMessage, name: string): string => {
    try { return decodeURIComponent(String(req.headers[name] ?? '')).trim().replace(/\s+/g, ' ') } catch { return '' }
  }
  const ssoIdentity = (req: IncomingMessage): SsoIdentity | undefined => {
    if (!keyDigest) return undefined
    const given = String(req.headers['x-holeai-self-key'] ?? '')
    if (!given || !timingSafeEqual(createHash('sha256').update(given).digest(), keyDigest)) return undefined
    const user = String(req.headers['x-holeai-user'] ?? '')
    if (!/^[a-z0-9_-]{1,64}\.[A-Za-z0-9-]{8,64}$/.test(user)) return undefined
    let name = ''
    try { name = decodeURIComponent(String(req.headers['x-holeai-name'] ?? '')).trim().replace(/\s+/g, ' ').slice(0, 60) } catch { /* default below */ }
    const owner = req.headers['x-holeai-role'] === 'owner'
    const workspaceKey = user.split('.')[0]!
    const workspaceName = header(req, 'x-holeai-workspace-name').replace(/\p{Cc}/gu, '').slice(0, 60) || workspaceKey
    return { email: `${user.toLowerCase()}@holeai.sso`, name: name && !/\p{Cc}/u.test(name) ? name : 'HoleAI', admin: owner && workspaceKey === 'main',
      username: String(req.headers['x-holeai-username'] ?? '').slice(0, 40), modes: String(req.headers['x-holeai-modes'] ?? '').split(',').filter(Boolean),
      workspaceKey, workspaceName, orgRole: owner ? 'owner' : req.headers['x-holeai-title'] === 'coo' ? 'admin' : 'member',
      money: owner || req.headers['x-holeai-money'] === '1', title: String(req.headers['x-holeai-title'] ?? '').toLowerCase() }
  }

  // Owner 2026-10-20: Marketing task days, done states and owners reach every member's Self (War Map / Calendar) by
  // themselves, not only when that person opens the Business page. The identity each member last used is remembered
  // (data dir, business-identities.json) so the 5-minute sync applies the same "mine" rules as the page.
  type KnownIdentity = { title: string; username: string; orgRole?: string; modes: string[] }
  const identityFile = join(config.dataDir, 'business-identities.json')
  const knownIdentities = new Map<string, KnownIdentity | null>()
  try {
    for (const [id, v] of Object.entries(JSON.parse(readFileSync(identityFile, 'utf8')) as Record<string, KnownIdentity | null>)) knownIdentities.set(id, v)
  } catch { /* first run */ }
  const rememberIdentity = (accountId: string, identity: SsoIdentity | undefined): void => {
    const next: KnownIdentity | null = identity ? { title: identity.title, username: identity.username, orgRole: identity.orgRole, modes: identity.modes } : null
    if (knownIdentities.has(accountId) && JSON.stringify(knownIdentities.get(accountId)) === JSON.stringify(next)) return
    knownIdentities.set(accountId, next)
    try { const tmp = identityFile + '.tmp'; writeFileSync(tmp, JSON.stringify(Object.fromEntries(knownIdentities))); renameSync(tmp, identityFile) } catch { /* best effort */ }
  }
  // "Mine" (owner 2026-10-15): a HoleAI login set in Marketing wins; otherwise CEO/owner tasks go to the agency owner and
  // any other title to the person holding that role.
  const mineFor = (owner: boolean, identity: { title?: string; username?: string } | null | undefined) =>
    (task: { login?: string; owner_title?: string }): boolean => {
      if (task.login) return task.login === identity?.username
      const title = String(task.owner_title ?? '').trim().toLowerCase()
      if (!title || title === 'ceo' || title === 'owner') return owner
      return Boolean(identity?.title) && identity!.title === title
    }
  // Empire HUD (plan 2026-11-17): the owner's Self is the save file. Each hole.fm game event id is applied once (game-events.ts);
  // only the agency owner's workspace (Vincent) gets money, RP and texts.
  const gameOwners = (orgId: string): string[] => [...knownIdentities].filter(([accountId, identity]) => {
    const membership = store.membershipFor(accountId)
    if (!membership || membership.org.id !== orgId) return false
    if (config.ssoKey && !identity?.modes.includes('marketing')) return false
    return identity?.orgRole ? identity.orgRole === 'owner' : membership.role === 'owner'
  }).map(([accountId]) => accountId)
  // Loop v2 (plan 2026-11-18 Task 3): judge closed floor days (drain / refill / streaks) at most every 5 minutes per person.
  const floorDaysAt = new Map<string, number>()
  const floorDays = (accountId: string, workspace: { database: { reconcileFloorDays(now?: Date): number } }): number => {
    const last = floorDaysAt.get(accountId) ?? 0
    if (Date.now() - last < 300_000) return 0
    floorDaysAt.set(accountId, Date.now())
    return workspace.database.reconcileFloorDays(new Date())
  }
  const applyGame = (orgId: string): void => {
    const game = holefm.game(orgId)
    for (const accountId of gameOwners(orgId)) {
      try {
        const workspace = workspaces.get(accountId)
        const applied = game ? applyGameEvents(workspace, game, { replyEnabled: holefm.hudTokenAvailable() }) : { money: 0, rp: 0, texts: 0 }
        const body = workspace.database.reconcileSeasonRewards() + floorDays(accountId, workspace)
        if (applied.money || applied.rp || applied.texts || body) { workspace.hud.invalidate(); workspace.emit('hud:changed', []) }
        if (applied.money) organizations.schedule(workspace)
      } catch (error) {
        console.error(`[${new Date().toISOString()}] game events for ${accountId}:`, error instanceof Error ? error.message : error)
      }
    }
    // Nov 18 (Elle's HUD): each person feed goes to the org member whose title matches it; never the owner, never money.
    const feeds = holefm.gamePeople(orgId)
    if (!feeds.length) return
    const owners = new Set(gameOwners(orgId))
    for (const [accountId, identity] of knownIdentities) {
      const title = String(identity?.title ?? '').trim().toLowerCase()
      if (!title || owners.has(accountId)) continue
      const membership = store.membershipFor(accountId)
      if (!membership || membership.org.id !== orgId) continue
      const feed = feeds.find((f) => String(f.title ?? '').trim().toLowerCase() === title)
      if (!feed) continue
      try {
        const workspace = workspaces.get(accountId)
        const applied = applyGameEvents(workspace, feed, { replyEnabled: false, money: false })
        const body = workspace.database.reconcileSeasonRewards() + floorDays(accountId, workspace)
        if (applied.rp || applied.texts || body) { workspace.hud.invalidate(); workspace.emit('hud:changed', []) }
      } catch (error) {
        console.error(`[${new Date().toISOString()}] person game feed for ${accountId}:`, error instanceof Error ? error.message : error)
      }
    }
  }
  // Instant updates (Vincent 2026-11-17): one long-poll per org; the 10 s interval below stays as the fallback.
  const gamePoll = new GameLongPoll({
    wait: (orgId, cursor) => holefm.waitForChange(orgId, cursor),
    onChange: async (orgId) => { await holefm.syncState(orgId).catch(() => undefined); applyGame(orgId) }
  })
  let businessSyncRunning = false
  let lastFullSync = 0
  const lastStamp = new Map<string, string>()
  const syncBusiness = async (): Promise<void> => {
    if (businessSyncRunning) return
    businessSyncRunning = true
    const full = Date.now() - lastFullSync > 5 * 60_000
    if (full) lastFullSync = Date.now()
    const stamps = new Map<string, string | undefined>()
    try {
      for (const [accountId, identity] of knownIdentities) {
        try {
          const membership = store.membershipFor(accountId)
          if (!membership || !holefm.connected(membership.org.id)) continue
          if (config.ssoKey && !identity?.modes.includes('marketing')) continue
          // One task list (owner 2026-10-21): Marketing's cheap stamp every few seconds; a person syncs when it changed, and
          // everyone at least every 5 minutes.
          const orgId = membership.org.id
          if (!stamps.has(orgId)) {
            stamps.set(orgId, (await holefm.syncState(orgId).catch(() => undefined))?.stamp)
            applyGame(orgId)
            gamePoll.ensure(orgId)
          }
          if (!full && stamps.get(orgId) === lastStamp.get(orgId)) continue
          const workspace = workspaces.get(accountId)
          const owner = identity?.orgRole ? identity.orgRole === 'owner' : membership.role === 'owner'
          await holefm.syncPerson(orgId, workspace, { owner, username: identity?.username, title: identity?.title }, mineFor(owner, identity))
        } catch { /* one member's failure never stops the others */ }
      }
      for (const [orgId, stamp] of stamps) if (stamp) lastStamp.set(orgId, stamp)
    } finally { businessSyncRunning = false }
  }
  /** Right after a person's own edit in Self: send it to Marketing and pull what changed, without waiting for the next tick. */
  const personSyncs = new Map<string, Promise<void>>()
  const syncOne = (accountId: string, workspace: WorkspaceRuntime): void => {
    const membership = store.membershipFor(accountId)
    if (!membership || !holefm.connected(membership.org.id)) return
    const identity = knownIdentities.get(accountId)
    const owner = identity?.orgRole ? identity.orgRole === 'owner' : membership.role === 'owner'
    // One at a time per person: quick edits queue instead of racing each other to Marketing.
    const next = (personSyncs.get(accountId) ?? Promise.resolve()).then(() => holefm.syncPerson(membership.org.id, workspace,
      { owner, username: identity?.username, title: identity?.title }, mineFor(owner, identity))).catch(() => undefined)
    personSyncs.set(accountId, next)
    void next.finally(() => { if (personSyncs.get(accountId) === next) personSyncs.delete(accountId) })
  }
  const businessSync = setInterval(() => { void syncBusiness() }, 10_000)
  businessSync.unref()
  /** Keeps the person's organization (their HoleAI agency account) and role in step with HoleAI. */
  const adoptOrganization = (req: IncomingMessage, account: Account): void => {
    const identity = ssoIdentity(req)
    if (!identity) return
    try {
      organizations.adoptManaged(account.id, { workspaceKey: identity.workspaceKey, orgName: identity.workspaceName, role: identity.orgRole, money: identity.money })
    } catch (error) {
      console.error(`[${new Date().toISOString()}] organization for ${account.id}:`, error)
    }
  }
  /** With HoleAI sign-in, the team (organization, members, roles) is managed in HoleAI, not here. */
  const teamManagedElsewhere = (): void => {
    if (config.ssoKey) throw new HttpError(403, 'Your team is managed in HoleAI (Settings → Team).')
  }

  const authenticate = (req: IncomingMessage): AuthContext | undefined => {
    const token = parseCookies(req.headers.cookie)[SESSION_COOKIE]
    if (!token || token.length > 200) return undefined
    const identity = config.ssoKey ? ssoIdentity(req) : undefined
    if (config.ssoKey && !identity) return undefined
    const session = store.touchSession(token)
    if (!session) return undefined
    const account = store.getAccount(session.accountId)
    if (!account || account.status !== 'active') return undefined
    if (identity && account.email !== identity.email) return undefined
    return { account, session, token }
  }

  /** With HoleAI sign-in: the account for the person HoleAI names, created on their first visit. */
  const ssoAccount = async (req: IncomingMessage): Promise<Account | undefined> => {
    const identity = ssoIdentity(req)
    if (!identity) return undefined
    const existing = store.getAccountByEmail(identity.email)
    if (existing) {
      if (existing.status !== 'active') throw new HttpError(403, 'This account is disabled. Ask the server admin.')
      return existing
    }
    const account = store.createAccount({ email: identity.email, name: identity.name, role: identity.admin ? 'admin' : 'user',
      passwordHash: await hashPassword(randomBytes(32).toString('base64url')) })
    store.audit('account.created', { accountId: account.id, via: 'holeai' })
    return account
  }
  const passwordsClosed = (): void => {
    if (config.ssoKey) throw new HttpError(403, 'Sign in through HoleAI.')
  }

  const requireAuth = (req: IncomingMessage): AuthContext => {
    const auth = authenticate(req)
    if (!auth) throw new HttpError(401, 'Sign in to continue.')
    if (req.method !== 'GET' && req.method !== 'HEAD') {
      assertSameOrigin(req)
      if (req.headers['x-csrf-token'] !== auth.session.csrf) throw new HttpError(403, 'Your session expired. Reload the page.')
    }
    return auth
  }

  const readBody = async (req: IncomingMessage, limit: number): Promise<Buffer> => {
    const declared = Number(req.headers['content-length'] ?? 0)
    if (declared > limit) throw new HttpError(413, 'That request is too large.')
    const chunks: Buffer[] = []
    let size = 0
    for await (const chunk of req) {
      size += (chunk as Buffer).length
      if (size > limit) throw new HttpError(413, 'That request is too large.')
      chunks.push(chunk as Buffer)
    }
    return Buffer.concat(chunks)
  }

  const readJson = async <T = Record<string, unknown>>(req: IncomingMessage, limit = JSON_LIMIT): Promise<T> => {
    const type = String(req.headers['content-type'] ?? '')
    if (!type.includes('application/json')) throw new HttpError(415, 'Send JSON.')
    const body = await readBody(req, limit)
    try {
      return (body.length ? JSON.parse(body.toString('utf8')) : {}) as T
    } catch {
      throw new HttpError(400, 'The request body is not valid JSON.')
    }
  }

  const send = (res: ServerResponse, status: number, body: unknown): void => {
    const payload = JSON.stringify(body ?? null)
    res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
    res.end(payload)
  }

  const securityHeaders = (req: IncomingMessage, res: ServerResponse): void => {
    res.setHeader('X-Content-Type-Options', 'nosniff')
    res.setHeader('Referrer-Policy', 'same-origin')
    res.setHeader('X-Frame-Options', 'DENY')
    res.setHeader('Cross-Origin-Opener-Policy', 'same-origin')
    res.setHeader('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=()')
    if (isSecure(req)) res.setHeader('Strict-Transport-Security', 'max-age=31536000')
  }

  const startSession = (req: IncomingMessage, res: ServerResponse, account: Account): { csrf: string } => {
    const { token, session } = store.createSession(account.id, { userAgent: String(req.headers['user-agent'] ?? ''), ip: clientIp(req) })
    store.markLogin(account.id)
    setSessionCookie(req, res, token, 30 * 86_400)
    return { csrf: session.csrf }
  }

  const statusPayload = (auth: AuthContext | undefined) => {
    const membership = auth ? store.membershipFor(auth.account.id) : undefined
    return {
      authenticated: Boolean(auth),
      setupRequired: store.accountCount() === 0,
      allowSignup: allowSignup(),
      version: config.version,
      account: auth ? publicAccount(auth.account) : undefined,
      csrf: auth?.session.csrf,
      organization: membership ? { id: membership.org.id, name: membership.org.name, role: membership.role } : undefined,
      sso: config.ssoKey ? { signInUrl: config.ssoSignInUrl, signOutUrl: '/__holeai/logout' } : undefined
    }
  }

  // ── RPC call context ─────────────────────────────────────────────────────

  const callContext = (workspace: WorkspaceRuntime, clientId: string | undefined, uploaded: Upload[], persistDir?: string) => {
    const pendingDownloads: Array<{ url: string; filename: string }> = []
    const context: IpcCallContext = {
      senderId: 0,
      send: (channel, ...args) => { if (clientId) workspace.sendTo(clientId, channel, args) },
      saveFile: async (options: SaveFileOptions, write) => {
        const filename = safeFileName(options.defaultPath)
        const dir = join(downloadRoot, randomUUID())
        mkdirSync(dir, { recursive: true })
        const path = join(dir, filename)
        await write(path)
        const token = randomBytes(24).toString('base64url')
        downloads.set(token, { accountId: workspace.accountId, dir, path, filename, expiresAt: Date.now() + 15 * 60_000 })
        pendingDownloads.push({ url: `/api/downloads/${token}`, filename })
        return filename
      },
      openFiles: async (options: OpenFilesOptions) => {
        const extensions = new Set((options.filters ?? []).flatMap((filter) => filter.extensions.map((extension) => `.${extension.toLowerCase()}`)))
        const matching = uploaded.filter((file) => !extensions.size || extensions.has(extname(file.name).toLowerCase()))
        const selected = options.multiple ? matching : matching.slice(0, 1)
        if (!persistDir) return selected.map((file) => file.path)
        return selected.map((file) => {
          const dir = join(persistDir, randomUUID())
          mkdirSync(dir, { recursive: true })
          const destination = join(dir, file.name)
          renameSync(file.path, destination)
          return destination
        })
      },
      getZoomFactor: () => {
        const stored = Number(workspace.database.getSetting('ui_zoom') || 1)
        return Number.isFinite(stored) && stored >= 0.75 && stored <= 1.5 ? stored : 1
      },
      setZoomFactor: () => { /* The browser applies zoom itself; the handler persists the value. */ }
    }
    return { context, pendingDownloads }
  }

  // ── Route handlers ───────────────────────────────────────────────────────

  async function handleRpc(req: IncomingMessage, res: ServerResponse, channel: string): Promise<void> {
    const auth = requireAuth(req)
    if (!CHANNEL.test(channel)) throw new HttpError(404, 'Unknown action.')
    const workspace = workspaces.get(auth.account.id)
    // Universal God Mode needs a local enforcer: the hole.fm desktop app's heartbeat (owner 2026-10-21).
    if (DESKTOP_ONLY_CHANNELS.has(channel) && !(channel === 'time-tracking:start-universal-god-mode' && workspace.enforcerAlive())) {
      throw new HttpError(400, DESKTOP_ONLY_MESSAGE)
    }
    if (!workspace.hasChannel(channel)) throw new HttpError(404, 'Unknown action.')
    if (channel === 'hud:game-reply') return handleGameReply(req, res, auth.account.id, workspace)
    const body = await readBody(req, RPC_LIMIT)
    const payload = decodeWire<{ args?: unknown[]; uploads?: string[] }>(body.toString('utf8') || '{}') ?? {}
    const args = Array.isArray(payload.args) ? payload.args : []
    const uploaded = (Array.isArray(payload.uploads) ? payload.uploads : []).map((id) => {
      const upload = uploads.get(String(id))
      if (!upload || upload.accountId !== auth.account.id) throw new HttpError(400, 'An uploaded file expired. Choose it again.')
      uploads.delete(upload.id)
      return upload
    })
    const clientId = String(req.headers['x-client-id'] ?? '')
    const persistDir = channel === 'soundtrack:import' ? join(workspace.dir, 'soundtracks') : undefined
    const { context, pendingDownloads } = callContext(workspace, CLIENT_ID.test(clientId) ? clientId : undefined, uploaded, persistDir)
    try {
      const result = await workspace.invoke(channel, context, args)
      // Ticking, moving, renaming or adding a task here reaches Marketing at once (one task list, owner 2026-10-21).
      if (channel.startsWith('planning:') || channel.startsWith('workspace:save') || channel.startsWith('workspace:batch')) syncOne(auth.account.id, workspace)
      if (channel === 'hud:game-seen') {
        const membership = store.membershipFor(auth.account.id)
        const ids = Array.isArray(args[0]) ? (args[0] as unknown[]).map(String).slice(0, 100) : []
        if (membership && holefm.connected(membership.org.id)) void holefm.sendSeen(membership.org.id, ids).catch(() => undefined)
      }
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
      res.end(encodeWire({ ok: true, result, downloads: pendingDownloads.length ? pendingDownloads : undefined }))
    } finally {
      for (const upload of uploaded) rmSync(upload.dir, { recursive: true, force: true })
      organizations.schedule(workspace)
    }
  }

  /** A reply to a bot text (Empire HUD 5b): the person's typed words or one of the text's own options, sent to hole.fm at once. */
  async function handleGameReply(req: IncomingMessage, res: ServerResponse, accountId: string, workspace: WorkspaceRuntime): Promise<void> {
    const body = await readBody(req, JSON_LIMIT)
    const payload = decodeWire<{ args?: unknown[] }>(body.toString('utf8') || '{}') ?? {}
    const input = (Array.isArray(payload.args) ? payload.args[0] : undefined) as { id?: unknown; text?: unknown; option?: unknown; mutationId?: unknown } | undefined
    const id = String(input?.id ?? '').slice(0, 200)
    const text = String(input?.text ?? '').trim().slice(0, 2000)
    const option = String(input?.option ?? '').trim().slice(0, 200)
    const mutationId = String(input?.mutationId ?? '').trim()
    if (!id || !/^[A-Za-z0-9_-]{8,80}$/.test(mutationId) || (!text && !option)) throw new HttpError(400, 'A reply needs the text, your words or an option, and a mutationId.')
    // Nov 19: a Daily Planner step ("plan:<id>", done / undo) or a heist setup ("step:<task>", done) ticked on the HUD.
    if (/^(plan:[\w:.-]{2,80}|step:[a-z0-9]{6,12}|pick:M\d+:[\w.-]{2,60}:[A-Z]{1,3}\d{1,4})$/.test(id)) {
      const ok = id.startsWith('plan:') ? ['done', 'undo'].includes(option) : id.startsWith('pick:') ? option === 'pick' : option === 'done'
      if (!ok) throw new HttpError(400, 'A day step is ticked done or undone.')
      const member = store.membershipFor(accountId)
      if (!member || !holefm.connected(member.org.id)) throw new HttpError(409, 'Connect your organization to Marketing first.')
      if (!findDayStep(workspace.database, id)) throw new HttpError(404, 'That step is no longer on your HUD.')
      let sent: { ok: boolean; routed?: string }
      try {
        sent = await holefm.sendReply(member.org.id, { id, option, mutationId })
      } catch (error) {
        throw new HttpError(error instanceof OrganizationError ? error.status : 502, error instanceof Error ? error.message : 'Not saved.')
      }
      markDayStep(workspace.database, id, option === 'done' || option === 'pick')
      workspace.hud.invalidate()
      workspace.emit('hud:changed', [])
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
      res.end(encodeWire({ ok: true, result: sent }))
      return
    }
    const membership = store.membershipFor(accountId)
    if (!membership || !holefm.connected(membership.org.id)) throw new HttpError(409, 'Connect your organization to Marketing first.')
    const known = workspace.database.getSetting('holefm_game_state_v1') ? (JSON.parse(String(workspace.database.getSetting('holefm_game_state_v1'))) as { texts?: Array<{ id: string; from?: string; options?: string[] }> }).texts?.find((row) => row.id === id) : undefined
    if (!known) throw new HttpError(404, 'That text is no longer on your phone.')
    if (option && !(known.options ?? []).includes(option)) throw new HttpError(400, 'Pick one of the answers the text offers.')
    let result: { ok: boolean; routed?: string }
    try {
      result = await holefm.sendReply(membership.org.id, { id, ...(text ? { text } : {}), ...(option ? { option } : {}), mutationId })
    } catch (error) {
      if (error instanceof OrganizationError && error.status === 501) throw new HttpError(501, `Can't reply to ${known.from || 'this bot'} from the HUD yet`)
      throw new HttpError(error instanceof OrganizationError ? error.status : 502, error instanceof Error ? error.message : 'Not sent.')
    }
    recordTextReply(workspace.database, id, { text, option })
    workspace.hud.invalidate()
    workspace.emit('hud:changed', [])
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
    res.end(encodeWire({ ok: true, result }))
  }

  async function handleUpload(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const auth = requireAuth(req)
    const rawName = decodeURIComponent(String(req.headers['x-file-name'] ?? 'file'))
    const name = safeFileName(rawName)
    const declared = Number(req.headers['content-length'] ?? 0)
    if (declared > UPLOAD_LIMIT) throw new HttpError(413, 'That file is too large (512 MB maximum).')
    const id = randomUUID()
    const dir = join(uploadRoot, id)
    mkdirSync(dir, { recursive: true })
    const path = join(dir, name)
    let size = 0
    req.on('data', (chunk: Buffer) => {
      size += chunk.length
      if (size > UPLOAD_LIMIT) req.destroy(new HttpError(413, 'That file is too large (512 MB maximum).'))
    })
    try {
      await pipeline(req, createWriteStream(path))
    } catch (error) {
      rmSync(dir, { recursive: true, force: true })
      throw error instanceof HttpError ? error : new HttpError(400, 'The upload did not finish. Try again.')
    }
    uploads.set(id, { id, accountId: auth.account.id, dir, path, name, createdAt: Date.now() })
    send(res, 200, { id, name, size })
  }

  function handleDownload(req: IncomingMessage, res: ServerResponse, token: string): void {
    const auth = requireAuth(req)
    const download = downloads.get(token)
    if (!download || download.accountId !== auth.account.id || !existsSync(download.path)) throw new HttpError(404, 'That download expired.')
    const stats = statSync(download.path)
    res.writeHead(200, {
      'Content-Type': MIME[extname(download.filename).toLowerCase()] ?? 'application/octet-stream',
      'Content-Length': stats.size,
      'Content-Disposition': `attachment; filename="${download.filename.replace(/"/g, '')}"; filename*=UTF-8''${encodeURIComponent(download.filename)}`,
      'Cache-Control': 'no-store'
    })
    createReadStream(download.path).pipe(res)
  }

  function handleEvents(req: IncomingMessage, res: ServerResponse, url: URL): void {
    const auth = requireAuth(req)
    const clientId = url.searchParams.get('client') ?? ''
    if (!CLIENT_ID.test(clientId)) throw new HttpError(400, 'Missing client id.')
    const workspace = workspaces.get(auth.account.id)
    res.writeHead(200, {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-store, no-transform',
      Connection: 'keep-alive',
      'X-Accel-Buffering': 'no'
    })
    res.write('retry: 3000\n: connected\n\n')
    const sink = { clientId, write: (chunk: string) => { res.write(chunk) }, close: () => res.end() }
    workspace.addSink(sink)
    const heartbeat = setInterval(() => res.write(': ping\n\n'), 25_000)
    req.on('close', () => {
      clearInterval(heartbeat)
      workspace.removeSink(clientId, sink)
    })
  }

  function handleMedia(req: IncomingMessage, res: ServerResponse, trackId: string): void {
    const auth = requireAuth(req)
    const workspace = workspaces.get(auth.account.id)
    const mediaPath = workspace.soundtrack.mediaPath(trackId)
    const inside = mediaPath && resolve(mediaPath).startsWith(resolve(workspace.dir) + sep)
    if (!mediaPath || !inside || !existsSync(mediaPath)) throw new HttpError(404, 'Soundtrack not found.')
    const size = statSync(mediaPath).size
    const range = /^bytes=(\d*)-(\d*)$/.exec(String(req.headers.range ?? ''))
    if (range && (range[1] || range[2])) {
      const start = range[1] ? Number(range[1]) : Math.max(0, size - Number(range[2]))
      const end = range[1] && range[2] ? Math.min(size - 1, Number(range[2])) : size - 1
      if (start > end || start >= size) {
        res.writeHead(416, { 'Content-Range': `bytes */${size}` })
        res.end()
        return
      }
      res.writeHead(206, { 'Content-Type': 'audio/mpeg', 'Content-Length': end - start + 1, 'Content-Range': `bytes ${start}-${end}/${size}`, 'Accept-Ranges': 'bytes', 'Cache-Control': 'private, max-age=3600' })
      createReadStream(mediaPath, { start, end }).pipe(res)
      return
    }
    res.writeHead(200, { 'Content-Type': 'audio/mpeg', 'Content-Length': size, 'Accept-Ranges': 'bytes', 'Cache-Control': 'private, max-age=3600' })
    createReadStream(mediaPath).pipe(res)
  }

  function serveStatic(req: IncomingMessage, res: ServerResponse, url: URL): void {
    if (req.method !== 'GET' && req.method !== 'HEAD') throw new HttpError(405, 'Method not allowed.')
    let pathname: string
    try { pathname = decodeURIComponent(url.pathname) } catch { throw new HttpError(400, 'Bad path.') }
    const root = resolve(config.webRoot)
    let file = resolve(join(root, normalize(pathname)))
    if (!file.startsWith(root + sep) && file !== root) throw new HttpError(404, 'Not found.')
    const isFile = (candidate: string): boolean => { try { return statSync(candidate).isFile() } catch { return false } }
    if (!isFile(file)) {
      if (extname(pathname)) throw new HttpError(404, 'Not found.')
      file = join(root, 'index.html')
      if (!isFile(file)) throw new HttpError(503, 'The web app has not been built yet. Run npm run build:server.')
    }
    const extension = extname(file).toLowerCase()
    const type = MIME[extension] ?? 'application/octet-stream'
    const accept = String(req.headers['accept-encoding'] ?? '')
    const encoding = COMPRESSIBLE.has(extension) ? accept.includes('br') ? 'br' : accept.includes('gzip') ? 'gzip' : undefined : undefined
    const stats = statSync(file)
    const cacheKey = `${file}|${encoding ?? ''}|${stats.mtimeMs}`
    let cached = staticCache.get(cacheKey)
    if (!cached) {
      const raw = readFileSync(file)
      const body = encoding === 'br'
        ? brotliCompressSync(raw, { params: { [zlibConstants.BROTLI_PARAM_QUALITY]: 6 } })
        : encoding === 'gzip' ? gzipSync(raw, { level: 6 }) : raw
      cached = { body, encoding, type, etag: `"${stats.size.toString(36)}-${Math.round(stats.mtimeMs).toString(36)}${encoding ? `-${encoding}` : ''}"` }
      if (stats.size < 8 * 1024 * 1024) staticCache.set(cacheKey, cached)
    }
    const relative = file.slice(root.length + 1).replace(/\\/g, '/')
    const immutable = relative.startsWith('assets/')
    const headers: Record<string, string | number> = {
      'Content-Type': type,
      'Cache-Control': immutable ? 'public, max-age=31536000, immutable' : 'no-cache',
      ETag: cached.etag,
      Vary: 'Accept-Encoding'
    }
    if (cached.encoding) headers['Content-Encoding'] = cached.encoding
    if (extension === '.html') {
      headers['Content-Security-Policy'] = [
        "default-src 'self'", "script-src 'self'", "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob: https:",
        "media-src 'self' blob:", "font-src 'self' data:", "connect-src 'self'", 'frame-src https:', "worker-src 'self'",
        "manifest-src 'self'", "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'"
      ].join('; ')
    }
    if (req.headers['if-none-match'] === cached.etag) {
      res.writeHead(304, headers)
      res.end()
      return
    }
    headers['Content-Length'] = cached.body.length
    res.writeHead(200, headers)
    res.end(req.method === 'HEAD' ? undefined : cached.body)
  }

  async function api(req: IncomingMessage, res: ServerResponse, url: URL): Promise<void> {
    const path = url.pathname
    const method = req.method ?? 'GET'
    const segments = path.split('/').filter(Boolean).slice(1)
    const route = `${method} /${segments.join('/')}`

    if (route === 'GET /health') return send(res, 200, { ok: true, version: config.version })

    // ── Authentication ──
    if (route === 'GET /auth/status') {
      const auth = authenticate(req)
      const account = !auth && config.ssoKey ? await ssoAccount(req) : undefined
      if (account) {
        store.audit('account.login', { accountId: account.id, via: 'holeai' })
        adoptOrganization(req, account)
        const { csrf } = startSession(req, res, account)
        return send(res, 200, statusPayload({ account, session: { csrf } as SessionRecord, token: '' }))
      }
      if (auth && config.ssoKey) adoptOrganization(req, auth.account)
      return send(res, 200, statusPayload(auth))
    }

    if (route === 'POST /auth/setup') {
      passwordsClosed()
      assertSameOrigin(req)
      signupLimiter.check(`setup:${clientIp(req)}`)
      const body = await readJson(req)
      if (store.accountCount() > 0) throw new HttpError(409, 'This server is already set up. Sign in instead.')
      const name = cleanName(body.name)
      const email = cleanEmail(body.email)
      const password = requirePassword(body.password)
      const account = store.createAccount({ email, name, passwordHash: await hashPassword(password), role: 'admin' })
      store.audit('account.created', { accountId: account.id, via: 'setup' })
      const { csrf } = startSession(req, res, account)
      return send(res, 200, { ...statusPayload(undefined), authenticated: true, setupRequired: false, account: publicAccount(account), csrf })
    }

    if (route === 'POST /auth/login') {
      passwordsClosed()
      assertSameOrigin(req)
      const body = await readJson(req)
      const email = String(body.email ?? '').trim().toLowerCase()
      const password = String(body.password ?? '')
      loginLimiter.check(`ip:${clientIp(req)}`)
      loginLimiter.check(`email:${email}`)
      const account = store.getAccountByEmail(email)
      const valid = account ? await verifyPassword(password, account.passwordHash) : await verifyAgainstDummy(password)
      if (!account || !valid) throw new HttpError(401, 'That email and password do not match.')
      if (account.status !== 'active') throw new HttpError(403, 'This account is disabled. Ask the server admin.')
      loginLimiter.reset(`email:${email}`)
      store.audit('account.login', { accountId: account.id, ip: clientIp(req) })
      const { csrf } = startSession(req, res, account)
      const session = { account, session: { csrf } as SessionRecord, token: '' }
      return send(res, 200, statusPayload(session))
    }

    if (route === 'POST /auth/register') {
      passwordsClosed()
      assertSameOrigin(req)
      signupLimiter.check(`register:${clientIp(req)}`)
      const body = await readJson(req)
      const name = cleanName(body.name)
      const email = cleanEmail(body.email)
      const password = requirePassword(body.password)
      const inviteCode = typeof body.inviteCode === 'string' ? body.inviteCode : ''
      if (inviteCode) organizations.checkInvite(inviteCode, email)
      else if (!allowSignup()) throw new HttpError(403, 'Sign-ups are closed. Ask your organization for an invite link.')
      const account = store.createAccount({ email, name, passwordHash: await hashPassword(password), role: 'user' })
      store.audit('account.created', { accountId: account.id, via: inviteCode ? 'invite' : 'signup' })
      if (inviteCode) organizations.join(account.id, inviteCode)
      const { csrf } = startSession(req, res, account)
      const session = { account, session: { csrf } as SessionRecord, token: '' }
      return send(res, 200, statusPayload(session))
    }

    if (route === 'POST /auth/logout') {
      const auth = authenticate(req)
      if (auth) {
        assertSameOrigin(req)
        store.deleteSessionByToken(auth.token)
      }
      setSessionCookie(req, res, '', 0)
      return send(res, 200, { ok: true })
    }

    if (method === 'GET' && segments[0] === 'invites' && segments[1]) {
      inviteLimiter.check(`invite:${clientIp(req)}`)
      const preview = organizations.previewInvite(segments[1])
      if (!preview) throw new HttpError(404, 'This invite link is not valid, has been used, or has expired.')
      return send(res, 200, preview)
    }

    // ── Everything below requires a signed-in account ──
    if (segments[0] === 'rpc' && segments[1] && method === 'POST') return handleRpc(req, res, segments[1])
    if (route === 'POST /uploads') return handleUpload(req, res)
    if (method === 'GET' && segments[0] === 'downloads' && segments[1]) return handleDownload(req, res, segments[1])
    if (route === 'GET /events') return handleEvents(req, res, url)

    const auth = requireAuth(req)
    const me = auth.account

    // This account's desktop is the Calendar provider. Credentials never enter
    // these endpoints; the server stores only the validated public event cache.
    if (method === 'POST' && segments[0] === 'calendar' && segments[1] === 'bridge') {
      const calendar = workspaces.get(me.id).calendar
      const body = await readJson(req)
      const action = segments[2]
      try {
        if (action === 'register') return send(res, 200, calendar.register(body.client))
        if (action === 'state') { calendar.publish(body.lease, body.state); return send(res, 200, { ok: true }) }
        if (action === 'result') { calendar.respond(body.lease, body); return send(res, 200, { ok: true }) }
        if (action === 'disconnect') { calendar.unregister(body.lease); return send(res, 200, { ok: true }) }
        if (action === 'poll') {
          const abort = new AbortController()
          const closed = (): void => abort.abort()
          res.once('close', closed)
          try { return send(res, 200, await calendar.poll(body.lease, abort.signal)) }
          finally { res.off('close', closed) }
        }
      } catch (error) {
        throw new HttpError(409, error instanceof Error && error.name !== 'ZodError' ? error.message : 'Invalid calendar data.')
      }
      throw new HttpError(404, 'Unknown calendar action.')
    }

    if (route === 'GET /account') {
      return send(res, 200, { account: publicAccount(me), sessions: store.listSessions(me.id).map((session) => ({ ...session, current: session.id === auth.session.id })) })
    }

    if (route === 'PATCH /account') {
      const body = await readJson(req)
      const patch: Partial<Pick<Account, 'name' | 'email'>> = {}
      if (body.name !== undefined) patch.name = cleanName(body.name)
      if (body.email !== undefined && String(body.email).trim().toLowerCase() !== me.email) {
        passwordsClosed()
        const hash = store.passwordHash(me.id)
        if (!hash || !await verifyPassword(String(body.currentPassword ?? ''), hash)) throw new HttpError(403, 'Enter your current password to change your email.')
        patch.email = cleanEmail(body.email)
      }
      const updated = store.updateAccount(me.id, patch)
      if (patch.name) organizations.accountRenamed(me.id, patch.name)
      store.audit('account.updated', { accountId: me.id, fields: Object.keys(patch) })
      return send(res, 200, { account: publicAccount(updated) })
    }

    if (route === 'POST /account/password') {
      passwordsClosed()
      const body = await readJson(req)
      loginLimiter.check(`password:${me.id}`)
      const hash = store.passwordHash(me.id)
      if (!hash || !await verifyPassword(String(body.currentPassword ?? ''), hash)) throw new HttpError(403, 'Your current password is not correct.')
      store.setPasswordHash(me.id, await hashPassword(requirePassword(body.newPassword)))
      const signedOut = store.deleteOtherSessions(me.id, auth.session.id)
      store.audit('account.password_changed', { accountId: me.id, signedOut })
      return send(res, 200, { ok: true, signedOutSessions: signedOut })
    }

    if (method === 'DELETE' && segments[0] === 'account' && segments[1] === 'sessions' && segments[2]) {
      if (!store.deleteSession(me.id, segments[2])) throw new HttpError(404, 'That session already ended.')
      return send(res, 200, { ok: true })
    }

    if (route === 'POST /account/sessions/revoke-others') {
      return send(res, 200, { signedOut: store.deleteOtherSessions(me.id, auth.session.id) })
    }

    // ── hole.fm Marketing: the business, read-only, with "add to my plan" (src/server/holefm.ts) ──
    // Funnel for a period (Conquer HUD): same access as GET /business; a custom range is computed by Marketing.
    if (route === 'GET /business/funnel') {
      const membership = store.membershipFor(me.id)
      if (!membership) return send(res, 200, { state: 'no_org' })
      const identity = ssoIdentity(req)
      if (config.ssoKey && !identity?.modes.includes('marketing')) return send(res, 403, { error: 'This account has no Marketing access.' })
      if (!holefm.connected(membership.org.id)) return send(res, 409, { error: 'Connect your organization to Marketing first.' })
      try {
        const data = await holefm.funnel(membership.org.id, url.searchParams.get('period') ?? '30', url.searchParams.get('from'), url.searchParams.get('to'))
        return send(res, 200, data ?? { error: 'Marketing is not connected.' })
      } catch (error) {
        const status = error instanceof OrganizationError ? error.status : 502
        return send(res, status, { error: error instanceof Error ? error.message : 'Funnel unavailable' })
      }
    }

    if (route === 'GET /business') {
      const membership = store.membershipFor(me.id)
      if (!membership) return send(res, 200, { state: 'no_org' })
      const identity = ssoIdentity(req)
      const canConnect = membership.role !== 'member'
      if (config.ssoKey && !identity?.modes.includes('marketing')) return send(res, 200, { state: 'no_access' })
      const view = holefm.connected(membership.org.id) ? await holefm.view(membership.org.id, url.searchParams.get('fresh') === '1') : undefined
      if (!view) return send(res, 200, { state: 'not_connected', canConnect, org: membership.org.name })
      const workspace = workspaces.get(me.id)
      rememberIdentity(me.id, identity)
      // Real revenue: from the owner's workspace only, and only when the owner has switched it on (Organization page).
      const revenueOn = holefm.revenueOn(membership.org.id)
      if (revenueOn && membership.role === 'owner' && holefm.postRevenue(workspace, view).posted) organizations.schedule(workspace)
      holefm.ensureAutoMetrics(workspace, view)
      // "Mine": tasks for the team member whose HoleAI login is yours; without a login, tasks go to the agency owner.
      const owner = identity ? identity.orgRole === 'owner' : membership.role === 'owner'
      // Marketing shows each person's hours worked: send this person's week so far (the person's role title; the owner is the CEO).
      void holefm.pushHours(membership.org.id, workspace, { title: owner ? 'ceo' : identity?.title ?? '', username: identity?.username ?? '' }, view).catch(() => undefined)
      // "Mine" (owner 2026-10-15: "COO and me CEO, this applies to all of this"): a HoleAI login set in Marketing wins; otherwise
      // the role title matches the person: CEO (and the planner's "You") is the agency owner, COO is whoever holds the COO role in
      // HoleAI, any other title the person with that role. Without a title, the agency owner takes it.
      const mine = mineFor(owner, identity)
      const tasks = view.tasks.map((task) => ({ ...task, mine: mine(task) }))
      const plan = view.plan ? { ...view.plan, tasks: view.plan.tasks.map((task) => ({ ...task, mine: mine(task) })) } : undefined
      holefm.linkCompanyTasks(workspace, view)
      holefm.ensureAssignedPlanTasks(workspace, view, mine)
      holefm.ensureAssignedTodayTasks(workspace, view, mine)
      holefm.feed(workspace, view)
      void holefm.syncPerson(membership.org.id, workspace, { owner, username: identity?.username, title: identity?.title }, mine).catch(() => undefined)
      return send(res, 200, { state: 'ok', canConnect, org: membership.org.name, view: { ...view, tasks, plan }, added: holefm.added(workspace), revenueOn })
    }
    if (route === 'POST /business/revenue') {
      const membership = store.membershipFor(me.id)
      if (!membership || membership.role !== 'owner') throw new HttpError(403, 'Only the organization owner decides whether hole.fm revenue is posted into the Business book.')
      const body = await readJson(req)
      holefm.setRevenue(membership.org.id, body.on === true)
      store.audit('org.holefm_revenue', { accountId: me.id, orgId: membership.org.id, on: body.on === true })
      return send(res, 200, { revenueOn: body.on === true })
    }
    if (route === 'POST /business/connection' || route === 'DELETE /business/connection') {
      const membership = store.membershipFor(me.id)
      if (!membership || membership.role === 'member') throw new HttpError(403, 'Only an organization owner or admin connects hole.fm.')
      if (method === 'DELETE') {
        holefm.disconnect(membership.org.id)
        store.audit('org.holefm_disconnected', { accountId: me.id, orgId: membership.org.id })
        return send(res, 200, { state: 'not_connected', canConnect: true })
      }
      const body = await readJson(req)
      await holefm.connect(membership.org.id, body.token)
      store.audit('org.holefm_connected', { accountId: me.id, orgId: membership.org.id })
      return send(res, 200, { ok: true })
    }

    // ── Organization ──
    if (route === 'GET /org') {
      const summary = organizations.summary(me.id)
      return send(res, 200, summary ? { ...summary, inviteBase: `${publicBase(req)}/#/join/` } : null)
    }
    if (route === 'POST /org') {
      teamManagedElsewhere()
      const body = await readJson(req)
      organizations.create(me.id, body.name)
      return send(res, 200, organizations.summary(me.id))
    }
    if (route === 'PATCH /org') {
      teamManagedElsewhere()
      const body = await readJson(req)
      organizations.rename(me.id, body.name)
      return send(res, 200, organizations.summary(me.id))
    }
    if (route === 'DELETE /org') {
      teamManagedElsewhere()
      organizations.delete(me.id)
      return send(res, 200, null)
    }
    if (route === 'POST /org/join') {
      teamManagedElsewhere()
      const body = await readJson(req)
      organizations.join(me.id, String(body.code ?? ''))
      return send(res, 200, organizations.summary(me.id))
    }
    if (route === 'POST /org/leave') {
      teamManagedElsewhere()
      organizations.leave(me.id)
      return send(res, 200, null)
    }
    if (route === 'POST /org/sync') {
      return send(res, 200, organizations.syncNow(workspaces.get(me.id)))
    }
    if (route === 'POST /org/invites') {
      teamManagedElsewhere()
      const body = await readJson(req)
      const { code, invite } = organizations.createInvite(me.id, body)
      return send(res, 200, { code, link: `${publicBase(req)}/#/join/${code}`, invite })
    }
    if (method === 'DELETE' && segments[0] === 'org' && segments[1] === 'invites' && segments[2]) {
      teamManagedElsewhere()
      organizations.revokeInvite(me.id, segments[2])
      return send(res, 200, organizations.summary(me.id))
    }
    if (segments[0] === 'org' && segments[1] === 'members' && segments[2]) {
      teamManagedElsewhere()
      if (method === 'PATCH') {
        const body = await readJson(req)
        organizations.setRole(me.id, segments[2], body.role)
        return send(res, 200, organizations.summary(me.id))
      }
      if (method === 'DELETE') {
        organizations.removeMember(me.id, segments[2])
        return send(res, 200, organizations.summary(me.id))
      }
    }

    // ── Server administration ──
    if (segments[0] === 'admin') {
      if (me.role !== 'admin') throw new HttpError(403, 'Only a server admin can do that.')
      if (route === 'GET /admin/accounts') {
        return send(res, 200, store.listAccounts().map((account) => ({
          ...publicAccount(account), status: account.status, lastLoginAt: account.lastLoginAt,
          organization: store.membershipFor(account.id)?.org.name
        })))
      }
      if (route === 'POST /admin/accounts') {
        passwordsClosed()
        const body = await readJson(req)
        const account = store.createAccount({
          name: cleanName(body.name), email: cleanEmail(body.email),
          passwordHash: await hashPassword(requirePassword(body.password)), role: body.role === 'admin' ? 'admin' : 'user'
        })
        store.audit('account.created', { accountId: me.id, targetId: account.id, via: 'admin' })
        return send(res, 200, publicAccount(account))
      }
      if (method === 'PATCH' && segments[1] === 'accounts' && segments[2]) {
        const body = await readJson(req)
        const target = store.getAccount(segments[2])
        if (!target) throw new HttpError(404, 'Account not found.')
        const patch: Partial<Pick<Account, 'role' | 'status'>> = {}
        if (body.role === 'admin' || body.role === 'user') patch.role = body.role
        if (body.status === 'active' || body.status === 'disabled') patch.status = body.status
        const demotesLastAdmin = target.role === 'admin' && target.status === 'active'
          && (patch.role === 'user' || patch.status === 'disabled') && store.adminCount() <= 1
        if (demotesLastAdmin) throw new HttpError(400, 'Keep at least one active server admin.')
        const updated = store.updateAccount(target.id, patch)
        if (patch.status === 'disabled') {
          store.deleteOtherSessions(target.id)
          workspaces.reload(target.id)
        }
        store.audit('account.admin_updated', { accountId: me.id, targetId: target.id, ...patch })
        return send(res, 200, { ...publicAccount(updated), status: updated.status })
      }
      if (route === 'GET /admin/settings') return send(res, 200, { allowSignup: allowSignup(), version: config.version, dataDir: config.dataDir })
      if (route === 'PATCH /admin/settings') {
        const body = await readJson(req)
        if (typeof body.allowSignup === 'boolean') store.setSetting('allow_signup', body.allowSignup ? '1' : '0')
        store.audit('server.settings_updated', { accountId: me.id, allowSignup: body.allowSignup })
        return send(res, 200, { allowSignup: allowSignup(), version: config.version, dataDir: config.dataDir })
      }
    }

    throw new HttpError(404, 'Not found.')
  }

  const server = createServer((req, res) => {
    securityHeaders(req, res)
    const url = new URL(req.url ?? '/', 'http://localhost')
    const work = (async () => {
      if (url.pathname.startsWith('/api/')) return api(req, res, url)
      if (url.pathname.startsWith('/media/track/')) return handleMedia(req, res, decodeURIComponent(url.pathname.slice('/media/track/'.length)))
      return serveStatic(req, res, url)
    })()
    work.catch((error: unknown) => {
      const expected = error instanceof HttpError || error instanceof OrganizationError
      const status = expected ? error.status : 400
      const message = error instanceof Error ? error.message : 'Something went wrong.'
      if (!expected && !url.pathname.startsWith('/api/rpc/')) {
        console.error(`[${new Date().toISOString()}] ${req.method} ${url.pathname}:`, error)
      }
      if (res.headersSent) {
        res.end()
        return
      }
      if (url.pathname.startsWith('/api/rpc/')) {
        res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
        res.end(encodeWire({ ok: false, error: message }))
        return
      }
      send(res, status, { error: message })
    })
  })
  server.on('close', () => { clearInterval(housekeeping); clearInterval(businessSync); gamePoll.stop() })
  server.requestTimeout = 15 * 60_000
  server.headersTimeout = 60_000
  return server
}
