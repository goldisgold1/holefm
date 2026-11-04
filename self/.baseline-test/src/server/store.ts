import { createHash, randomBytes, randomUUID } from 'node:crypto'
import { mkdirSync } from 'node:fs'
import { dirname } from 'node:path'
import { DatabaseSync } from 'node:sqlite'

// The server's own records: who can sign in, which organization they belong
// to, and the organization's shared sync log. Each account's workspace lives
// in its own AppDatabase file; nothing personal is stored here.

export type AccountRole = 'admin' | 'user'
export type AccountStatus = 'active' | 'disabled'
export type OrgRole = 'owner' | 'admin' | 'member'

export type Account = {
  id: string
  email: string
  name: string
  role: AccountRole
  status: AccountStatus
  createdAt: string
  lastLoginAt?: string
  passwordChangedAt: string
}

export type Organization = {
  id: string
  name: string
  companySpaceId: string
  ownerDeviceId?: string
  createdBy?: string
  createdAt: string
}

export type OrgMember = {
  accountId: string
  name: string
  email: string
  role: OrgRole
  status: AccountStatus
  joinedAt: string
  lastLoginAt?: string
  deviceId?: string
}

export type OrgInvite = {
  id: string
  orgId: string
  role: OrgRole
  email?: string
  codeHint: string
  createdBy?: string
  createdByName?: string
  createdAt: string
  expiresAt: string
  maxUses: number
  uses: number
  revokedAt?: string
}

export type SessionRecord = {
  id: string
  accountId: string
  csrf: string
  createdAt: string
  lastSeenAt: string
  expiresAt: string
  userAgent?: string
  ip?: string
}

export type SyncEvent = { id: string; originDeviceId: string; sequence: number }

const SESSION_DAYS = 30
const CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'

const now = (): string => new Date().toISOString()
export const hashToken = (token: string): string => createHash('sha256').update(token).digest('hex')
export const normalizeInviteCode = (code: string): string => code.replace(/[^A-Z0-9]/gi, '').toUpperCase()

function inviteCode(): string {
  return Array.from(randomBytes(20), (byte) => CODE_ALPHABET[byte % CODE_ALPHABET.length]).join('')
}

type Row = Record<string, string | number | null>

function account(row: Row): Account {
  return {
    id: String(row.id), email: String(row.email), name: String(row.name),
    role: row.role === 'admin' ? 'admin' : 'user', status: row.status === 'disabled' ? 'disabled' : 'active',
    createdAt: String(row.created_at), lastLoginAt: row.last_login_at ? String(row.last_login_at) : undefined,
    passwordChangedAt: String(row.password_changed_at)
  }
}

function organization(row: Row): Organization {
  return {
    id: String(row.id), name: String(row.name), companySpaceId: String(row.company_space_id),
    ownerDeviceId: row.owner_device_id ? String(row.owner_device_id) : undefined,
    createdBy: row.created_by ? String(row.created_by) : undefined, createdAt: String(row.created_at)
  }
}

function invite(row: Row): OrgInvite {
  return {
    id: String(row.id), orgId: String(row.org_id), role: row.role as OrgRole, email: row.email ? String(row.email) : undefined,
    codeHint: String(row.code_hint), createdBy: row.created_by ? String(row.created_by) : undefined,
    createdByName: row.created_by_name ? String(row.created_by_name) : undefined, createdAt: String(row.created_at),
    expiresAt: String(row.expires_at), maxUses: Number(row.max_uses), uses: Number(row.uses),
    revokedAt: row.revoked_at ? String(row.revoked_at) : undefined
  }
}

export class ServerStore {
  private readonly db: DatabaseSync

  constructor(readonly path: string) {
    mkdirSync(dirname(path), { recursive: true })
    this.db = new DatabaseSync(path)
    this.db.exec('PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;')
    this.migrate()
  }

  close(): void { this.db.close() }

  private migrate(): void {
    const version = Number((this.db.prepare('PRAGMA user_version').get() as Row).user_version ?? 0)
    if (version < 1) {
      this.db.exec(`
        CREATE TABLE accounts (
          id TEXT PRIMARY KEY,
          email TEXT NOT NULL UNIQUE COLLATE NOCASE,
          name TEXT NOT NULL,
          password_hash TEXT NOT NULL,
          role TEXT NOT NULL DEFAULT 'user',
          status TEXT NOT NULL DEFAULT 'active',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          last_login_at TEXT,
          password_changed_at TEXT NOT NULL
        );
        CREATE TABLE sessions (
          token_hash TEXT PRIMARY KEY,
          id TEXT NOT NULL UNIQUE,
          account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
          csrf TEXT NOT NULL,
          created_at TEXT NOT NULL,
          last_seen_at TEXT NOT NULL,
          expires_at TEXT NOT NULL,
          user_agent TEXT,
          ip TEXT
        );
        CREATE INDEX idx_sessions_account ON sessions(account_id);
        CREATE TABLE organizations (
          id TEXT PRIMARY KEY,
          name TEXT NOT NULL,
          company_space_id TEXT NOT NULL UNIQUE,
          owner_device_id TEXT,
          created_by TEXT REFERENCES accounts(id) ON DELETE SET NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE memberships (
          org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
          account_id TEXT NOT NULL UNIQUE REFERENCES accounts(id) ON DELETE CASCADE,
          role TEXT NOT NULL,
          joined_at TEXT NOT NULL,
          PRIMARY KEY (org_id, account_id)
        );
        CREATE TABLE invites (
          id TEXT PRIMARY KEY,
          org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
          code_hash TEXT NOT NULL UNIQUE,
          code_hint TEXT NOT NULL,
          role TEXT NOT NULL,
          email TEXT COLLATE NOCASE,
          created_by TEXT REFERENCES accounts(id) ON DELETE SET NULL,
          created_at TEXT NOT NULL,
          expires_at TEXT NOT NULL,
          max_uses INTEGER NOT NULL DEFAULT 1,
          uses INTEGER NOT NULL DEFAULT 0,
          revoked_at TEXT
        );
        CREATE INDEX idx_invites_org ON invites(org_id);
        CREATE TABLE org_events (
          seq INTEGER PRIMARY KEY AUTOINCREMENT,
          org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
          stream TEXT NOT NULL,
          event_id TEXT NOT NULL,
          origin_device_id TEXT NOT NULL,
          sequence INTEGER NOT NULL,
          payload_json TEXT NOT NULL,
          received_at TEXT NOT NULL,
          UNIQUE (org_id, stream, event_id)
        );
        CREATE INDEX idx_org_events_origin ON org_events(org_id, stream, origin_device_id, sequence);
        CREATE TABLE org_devices (
          org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
          device_id TEXT NOT NULL,
          account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL,
          kind TEXT NOT NULL,
          label TEXT NOT NULL,
          last_seen_at TEXT NOT NULL,
          PRIMARY KEY (org_id, device_id)
        );
        CREATE TABLE api_tokens (
          id TEXT PRIMARY KEY,
          token_hash TEXT NOT NULL UNIQUE,
          account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
          label TEXT NOT NULL,
          created_at TEXT NOT NULL,
          last_used_at TEXT,
          revoked_at TEXT
        );
        CREATE TABLE audit_log (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          at TEXT NOT NULL,
          account_id TEXT,
          org_id TEXT,
          action TEXT NOT NULL,
          detail_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE server_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        PRAGMA user_version = 1;
      `)
    }
  }

  transaction<T>(work: () => T): T {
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

  // ── Settings & audit ────────────────────────────────────────────────────

  getSetting(key: string): string | undefined {
    const row = this.db.prepare('SELECT value FROM server_settings WHERE key=?').get(key) as Row | undefined
    return row ? String(row.value) : undefined
  }

  setSetting(key: string, value: string): void {
    this.db.prepare('INSERT INTO server_settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value').run(key, value)
  }

  audit(action: string, detail: { accountId?: string; orgId?: string } & Record<string, unknown> = {}): void {
    const { accountId, orgId, ...rest } = detail
    this.db.prepare('INSERT INTO audit_log(at,account_id,org_id,action,detail_json) VALUES (?,?,?,?,?)')
      .run(now(), accountId ?? null, orgId ?? null, action, JSON.stringify(rest))
  }

  recentAudit(orgId: string, limit = 50): Array<{ at: string; accountId?: string; action: string; detail: Record<string, unknown> }> {
    return (this.db.prepare('SELECT at,account_id,action,detail_json FROM audit_log WHERE org_id=? ORDER BY id DESC LIMIT ?').all(orgId, limit) as Row[])
      .map((row) => ({ at: String(row.at), accountId: row.account_id ? String(row.account_id) : undefined, action: String(row.action), detail: JSON.parse(String(row.detail_json)) as Record<string, unknown> }))
  }

  // ── Accounts ────────────────────────────────────────────────────────────

  accountCount(): number {
    return Number((this.db.prepare('SELECT COUNT(*) AS count FROM accounts').get() as Row).count)
  }

  createAccount(input: { email: string; name: string; passwordHash: string; role: AccountRole }): Account {
    const id = randomUUID()
    const at = now()
    try {
      this.db.prepare(`INSERT INTO accounts(id,email,name,password_hash,role,status,created_at,updated_at,password_changed_at)
        VALUES (?,?,?,?,?,'active',?,?,?)`).run(id, input.email, input.name, input.passwordHash, input.role, at, at, at)
    } catch (error) {
      if (String(error).includes('UNIQUE')) throw new Error('An account with that email already exists.')
      throw error
    }
    return this.getAccount(id)!
  }

  getAccount(id: string): Account | undefined {
    const row = this.db.prepare('SELECT * FROM accounts WHERE id=?').get(id) as Row | undefined
    return row ? account(row) : undefined
  }

  getAccountByEmail(email: string): (Account & { passwordHash: string }) | undefined {
    const row = this.db.prepare('SELECT * FROM accounts WHERE email=?').get(email) as Row | undefined
    return row ? { ...account(row), passwordHash: String(row.password_hash) } : undefined
  }

  passwordHash(id: string): string | undefined {
    const row = this.db.prepare('SELECT password_hash FROM accounts WHERE id=?').get(id) as Row | undefined
    return row ? String(row.password_hash) : undefined
  }

  listAccounts(): Account[] {
    return (this.db.prepare('SELECT * FROM accounts ORDER BY created_at').all() as Row[]).map(account)
  }

  updateAccount(id: string, patch: Partial<Pick<Account, 'email' | 'name' | 'role' | 'status'>>): Account {
    const current = this.getAccount(id)
    if (!current) throw new Error('Account not found.')
    const next = { ...current, ...patch }
    try {
      this.db.prepare('UPDATE accounts SET email=?,name=?,role=?,status=?,updated_at=? WHERE id=?')
        .run(next.email, next.name, next.role, next.status, now(), id)
    } catch (error) {
      if (String(error).includes('UNIQUE')) throw new Error('An account with that email already exists.')
      throw error
    }
    return this.getAccount(id)!
  }

  setPasswordHash(id: string, passwordHash: string): void {
    const at = now()
    this.db.prepare('UPDATE accounts SET password_hash=?,password_changed_at=?,updated_at=? WHERE id=?').run(passwordHash, at, at, id)
  }

  markLogin(id: string): void {
    this.db.prepare('UPDATE accounts SET last_login_at=? WHERE id=?').run(now(), id)
  }

  adminCount(): number {
    return Number((this.db.prepare("SELECT COUNT(*) AS count FROM accounts WHERE role='admin' AND status='active'").get() as Row).count)
  }

  // ── Sessions ────────────────────────────────────────────────────────────

  createSession(accountId: string, meta: { userAgent?: string; ip?: string }): { token: string; session: SessionRecord } {
    const token = randomBytes(32).toString('base64url')
    const at = new Date()
    const expires = new Date(at.getTime() + SESSION_DAYS * 86_400_000)
    const session: SessionRecord = {
      id: randomUUID(), accountId, csrf: randomBytes(24).toString('base64url'), createdAt: at.toISOString(),
      lastSeenAt: at.toISOString(), expiresAt: expires.toISOString(),
      userAgent: meta.userAgent?.slice(0, 300), ip: meta.ip?.slice(0, 80)
    }
    this.db.prepare('INSERT INTO sessions(token_hash,id,account_id,csrf,created_at,last_seen_at,expires_at,user_agent,ip) VALUES (?,?,?,?,?,?,?,?,?)')
      .run(hashToken(token), session.id, accountId, session.csrf, session.createdAt, session.lastSeenAt, session.expiresAt, session.userAgent ?? null, session.ip ?? null)
    return { token, session }
  }

  /** Resolves a cookie token, sliding its expiry at most once an hour. */
  touchSession(token: string): SessionRecord | undefined {
    const tokenHash = hashToken(token)
    const row = this.db.prepare('SELECT * FROM sessions WHERE token_hash=?').get(tokenHash) as Row | undefined
    if (!row) return undefined
    const at = Date.now()
    if (Date.parse(String(row.expires_at)) <= at) {
      this.db.prepare('DELETE FROM sessions WHERE token_hash=?').run(tokenHash)
      return undefined
    }
    if (at - Date.parse(String(row.last_seen_at)) > 3_600_000) {
      row.last_seen_at = new Date(at).toISOString()
      row.expires_at = new Date(at + SESSION_DAYS * 86_400_000).toISOString()
      this.db.prepare('UPDATE sessions SET last_seen_at=?,expires_at=? WHERE token_hash=?').run(row.last_seen_at, row.expires_at, tokenHash)
    }
    return {
      id: String(row.id), accountId: String(row.account_id), csrf: String(row.csrf), createdAt: String(row.created_at),
      lastSeenAt: String(row.last_seen_at), expiresAt: String(row.expires_at),
      userAgent: row.user_agent ? String(row.user_agent) : undefined, ip: row.ip ? String(row.ip) : undefined
    }
  }

  deleteSessionByToken(token: string): void {
    this.db.prepare('DELETE FROM sessions WHERE token_hash=?').run(hashToken(token))
  }

  deleteSession(accountId: string, id: string): boolean {
    return Number(this.db.prepare('DELETE FROM sessions WHERE account_id=? AND id=?').run(accountId, id).changes) > 0
  }

  deleteOtherSessions(accountId: string, keepId?: string): number {
    return Number(this.db.prepare('DELETE FROM sessions WHERE account_id=? AND id<>?').run(accountId, keepId ?? '').changes)
  }

  listSessions(accountId: string): SessionRecord[] {
    return (this.db.prepare('SELECT * FROM sessions WHERE account_id=? ORDER BY last_seen_at DESC').all(accountId) as Row[]).map((row) => ({
      id: String(row.id), accountId: String(row.account_id), csrf: '', createdAt: String(row.created_at),
      lastSeenAt: String(row.last_seen_at), expiresAt: String(row.expires_at),
      userAgent: row.user_agent ? String(row.user_agent) : undefined, ip: row.ip ? String(row.ip) : undefined
    }))
  }

  pruneExpiredSessions(): void {
    this.db.prepare('DELETE FROM sessions WHERE expires_at<=?').run(now())
  }

  // ── API tokens (desktop apps syncing an organization) ───────────────────

  createApiToken(accountId: string, label: string): { id: string; token: string } {
    const id = randomUUID()
    const token = `tos_${randomBytes(32).toString('base64url')}`
    this.db.prepare('INSERT INTO api_tokens(id,token_hash,account_id,label,created_at) VALUES (?,?,?,?,?)')
      .run(id, hashToken(token), accountId, label.slice(0, 80), now())
    return { id, token }
  }

  resolveApiToken(token: string): { id: string; accountId: string } | undefined {
    const row = this.db.prepare('SELECT id,account_id FROM api_tokens WHERE token_hash=? AND revoked_at IS NULL').get(hashToken(token)) as Row | undefined
    if (!row) return undefined
    this.db.prepare('UPDATE api_tokens SET last_used_at=? WHERE id=?').run(now(), String(row.id))
    return { id: String(row.id), accountId: String(row.account_id) }
  }

  listApiTokens(accountId: string): Array<{ id: string; label: string; createdAt: string; lastUsedAt?: string }> {
    return (this.db.prepare('SELECT * FROM api_tokens WHERE account_id=? AND revoked_at IS NULL ORDER BY created_at DESC').all(accountId) as Row[])
      .map((row) => ({ id: String(row.id), label: String(row.label), createdAt: String(row.created_at), lastUsedAt: row.last_used_at ? String(row.last_used_at) : undefined }))
  }

  revokeApiToken(accountId: string, id: string): boolean {
    return Number(this.db.prepare('UPDATE api_tokens SET revoked_at=? WHERE account_id=? AND id=? AND revoked_at IS NULL').run(now(), accountId, id).changes) > 0
  }

  // ── Organizations ───────────────────────────────────────────────────────

  createOrganization(input: { name: string; createdBy: string; companySpaceId?: string; ownerDeviceId?: string }): Organization {
    const id = randomUUID()
    this.transaction(() => {
      this.db.prepare('INSERT INTO organizations(id,name,company_space_id,owner_device_id,created_by,created_at) VALUES (?,?,?,?,?,?)')
        .run(id, input.name, input.companySpaceId ?? randomUUID(), input.ownerDeviceId ?? null, input.createdBy, now())
      this.db.prepare('INSERT INTO memberships(org_id,account_id,role,joined_at) VALUES (?,?,?,?)').run(id, input.createdBy, 'owner', now())
    })
    return this.getOrganization(id)!
  }

  getOrganization(id: string): Organization | undefined {
    const row = this.db.prepare('SELECT * FROM organizations WHERE id=?').get(id) as Row | undefined
    return row ? organization(row) : undefined
  }

  organizationBySpace(companySpaceId: string): Organization | undefined {
    const row = this.db.prepare('SELECT * FROM organizations WHERE company_space_id=?').get(companySpaceId) as Row | undefined
    return row ? organization(row) : undefined
  }

  setOrganizationOwnerDevice(id: string, deviceId: string): void {
    this.db.prepare('UPDATE organizations SET owner_device_id=? WHERE id=? AND owner_device_id IS NULL').run(deviceId, id)
  }

  renameOrganization(id: string, name: string): Organization {
    this.db.prepare('UPDATE organizations SET name=? WHERE id=?').run(name, id)
    return this.getOrganization(id)!
  }

  deleteOrganization(id: string): void {
    this.db.prepare('DELETE FROM organizations WHERE id=?').run(id)
  }

  membershipFor(accountId: string): { org: Organization; role: OrgRole; joinedAt: string } | undefined {
    const row = this.db.prepare(`SELECT o.*, m.role AS member_role, m.joined_at AS member_joined_at
      FROM memberships m JOIN organizations o ON o.id=m.org_id WHERE m.account_id=?`).get(accountId) as Row | undefined
    return row ? { org: organization(row), role: row.member_role as OrgRole, joinedAt: String(row.member_joined_at) } : undefined
  }

  addMember(orgId: string, accountId: string, role: OrgRole): void {
    try {
      this.db.prepare('INSERT INTO memberships(org_id,account_id,role,joined_at) VALUES (?,?,?,?)').run(orgId, accountId, role, now())
    } catch (error) {
      if (String(error).includes('UNIQUE')) throw new Error('This account already belongs to an organization. Leave it first.')
      throw error
    }
  }

  setMemberRole(orgId: string, accountId: string, role: OrgRole): void {
    const changes = Number(this.db.prepare('UPDATE memberships SET role=? WHERE org_id=? AND account_id=?').run(role, orgId, accountId).changes)
    if (!changes) throw new Error('That person is not a member of this organization.')
  }

  removeMember(orgId: string, accountId: string): void {
    this.db.prepare('DELETE FROM memberships WHERE org_id=? AND account_id=?').run(orgId, accountId)
  }

  ownerCount(orgId: string): number {
    return Number((this.db.prepare("SELECT COUNT(*) AS count FROM memberships WHERE org_id=? AND role='owner'").get(orgId) as Row).count)
  }

  listMembers(orgId: string): OrgMember[] {
    return (this.db.prepare(`SELECT a.id,a.name,a.email,a.status,a.last_login_at,m.role,m.joined_at,
        (SELECT d.device_id FROM org_devices d WHERE d.org_id=m.org_id AND d.account_id=a.id AND d.kind='workspace' LIMIT 1) AS device_id
      FROM memberships m JOIN accounts a ON a.id=m.account_id WHERE m.org_id=?
      ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 ELSE 2 END, a.name COLLATE NOCASE`).all(orgId) as Row[])
      .map((row) => ({
        accountId: String(row.id), name: String(row.name), email: String(row.email), role: row.role as OrgRole,
        status: row.status === 'disabled' ? 'disabled' : 'active', joinedAt: String(row.joined_at),
        lastLoginAt: row.last_login_at ? String(row.last_login_at) : undefined, deviceId: row.device_id ? String(row.device_id) : undefined
      }))
  }

  // ── Invites ─────────────────────────────────────────────────────────────

  createInvite(input: { orgId: string; role: OrgRole; email?: string; createdBy: string; expiresInDays: number; maxUses: number }): { code: string; invite: OrgInvite } {
    const code = inviteCode()
    const id = randomUUID()
    const expiresAt = new Date(Date.now() + input.expiresInDays * 86_400_000).toISOString()
    this.db.prepare(`INSERT INTO invites(id,org_id,code_hash,code_hint,role,email,created_by,created_at,expires_at,max_uses)
      VALUES (?,?,?,?,?,?,?,?,?,?)`).run(id, input.orgId, hashToken(code), code.slice(-4), input.role, input.email ?? null,
      input.createdBy, now(), expiresAt, input.maxUses)
    return { code: code.match(/.{1,5}/g)!.join('-'), invite: this.getInvite(id)! }
  }

  getInvite(id: string): OrgInvite | undefined {
    const row = this.db.prepare('SELECT i.*, a.name AS created_by_name FROM invites i LEFT JOIN accounts a ON a.id=i.created_by WHERE i.id=?').get(id) as Row | undefined
    return row ? invite(row) : undefined
  }

  /** A redeemable invite for this code, or undefined when unknown, used up, revoked or expired. */
  findUsableInvite(code: string): OrgInvite | undefined {
    const normalized = normalizeInviteCode(code)
    if (normalized.length !== 20) return undefined
    const row = this.db.prepare(`SELECT i.*, a.name AS created_by_name FROM invites i LEFT JOIN accounts a ON a.id=i.created_by
      WHERE i.code_hash=? AND i.revoked_at IS NULL AND i.uses < i.max_uses AND i.expires_at > ?`).get(hashToken(normalized), now()) as Row | undefined
    return row ? invite(row) : undefined
  }

  consumeInvite(id: string): void {
    this.db.prepare('UPDATE invites SET uses=uses+1 WHERE id=?').run(id)
  }

  listInvites(orgId: string): OrgInvite[] {
    return (this.db.prepare(`SELECT i.*, a.name AS created_by_name FROM invites i LEFT JOIN accounts a ON a.id=i.created_by
      WHERE i.org_id=? AND i.revoked_at IS NULL AND i.uses < i.max_uses AND i.expires_at > ? ORDER BY i.created_at DESC`).all(orgId, now()) as Row[]).map(invite)
  }

  revokeInvite(orgId: string, id: string): boolean {
    return Number(this.db.prepare('UPDATE invites SET revoked_at=? WHERE org_id=? AND id=? AND revoked_at IS NULL').run(now(), orgId, id).changes) > 0
  }

  // ── Organization sync hub ───────────────────────────────────────────────

  registerDevice(orgId: string, deviceId: string, accountId: string | undefined, kind: 'workspace' | 'desktop', label: string): void {
    this.db.prepare(`INSERT INTO org_devices(org_id,device_id,account_id,kind,label,last_seen_at) VALUES (?,?,?,?,?,?)
      ON CONFLICT(org_id,device_id) DO UPDATE SET account_id=excluded.account_id,kind=excluded.kind,label=excluded.label,last_seen_at=excluded.last_seen_at`)
      .run(orgId, deviceId, accountId ?? null, kind, label.slice(0, 80), now())
  }

  listDevices(orgId: string): Array<{ deviceId: string; accountId?: string; kind: string; label: string; lastSeenAt: string }> {
    return (this.db.prepare('SELECT * FROM org_devices WHERE org_id=? ORDER BY last_seen_at DESC').all(orgId) as Row[])
      .map((row) => ({ deviceId: String(row.device_id), accountId: row.account_id ? String(row.account_id) : undefined, kind: String(row.kind), label: String(row.label), lastSeenAt: String(row.last_seen_at) }))
  }

  deviceAccount(orgId: string, deviceId: string): string | undefined {
    const row = this.db.prepare('SELECT account_id FROM org_devices WHERE org_id=? AND device_id=?').get(orgId, deviceId) as Row | undefined
    return row?.account_id ? String(row.account_id) : undefined
  }

  syncCursors(orgId: string, stream: string): Record<string, number> {
    const rows = this.db.prepare('SELECT origin_device_id, MAX(sequence) AS sequence FROM org_events WHERE org_id=? AND stream=? GROUP BY origin_device_id').all(orgId, stream) as Row[]
    return Object.fromEntries(rows.map((row) => [String(row.origin_device_id), Number(row.sequence)]))
  }

  /** Stores events the hub has not seen; returns how many were new. */
  appendSyncEvents(orgId: string, stream: string, events: SyncEvent[]): number {
    if (!events.length) return 0
    const insert = this.db.prepare(`INSERT OR IGNORE INTO org_events(org_id,stream,event_id,origin_device_id,sequence,payload_json,received_at)
      VALUES (?,?,?,?,?,?,?)`)
    const at = now()
    return this.transaction(() => events.reduce((count, event) => count + Number(insert.run(orgId, stream, event.id, event.originDeviceId,
      event.sequence, JSON.stringify(event), at).changes), 0))
  }

  syncEventsAfter<E>(orgId: string, stream: string, cursors: Record<string, number>, limit = 2000): E[] {
    const origins = Object.keys(this.syncCursors(orgId, stream))
    const query = this.db.prepare(`SELECT seq, payload_json FROM org_events WHERE org_id=? AND stream=? AND origin_device_id=? AND sequence>?
      ORDER BY sequence LIMIT ?`)
    const rows = origins.flatMap((origin) => query.all(orgId, stream, origin, cursors[origin] ?? 0, limit) as Row[])
    return rows.sort((a, b) => Number(a.seq) - Number(b.seq)).slice(0, limit).map((row) => JSON.parse(String(row.payload_json)) as E)
  }

  syncEventCount(orgId: string, stream: string): number {
    return Number((this.db.prepare('SELECT COUNT(*) AS count FROM org_events WHERE org_id=? AND stream=?').get(orgId, stream) as Row).count)
  }
}
