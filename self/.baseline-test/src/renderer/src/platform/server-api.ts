// Typed client for the server's account, organization and admin endpoints.
// Only used when the app runs in a browser against a TranscendenceOS server.

import { setCsrfToken } from './web-transport'

export type OrgRole = 'owner' | 'admin' | 'member'

export type ServerAccount = { id: string; name: string; email: string; role: 'admin' | 'user'; createdAt: string }

export type ServerStatus = {
  authenticated: boolean
  setupRequired: boolean
  allowSignup: boolean
  version: string
  account?: ServerAccount
  csrf?: string
  organization?: { id: string; name: string; role: OrgRole }
  /** Present when the server signs in with HoleAI: the team is managed there and there are no passwords here. */
  sso?: { signInUrl?: string; signOutUrl: string }
}

export type OrgMember = {
  accountId: string
  name: string
  email: string
  role: OrgRole
  status: 'active' | 'disabled'
  joinedAt: string
  lastLoginAt?: string
  deviceId?: string
}

export type OrgInvite = {
  id: string
  role: OrgRole
  email?: string
  codeHint: string
  createdByName?: string
  createdAt: string
  expiresAt: string
  maxUses: number
  uses: number
}

export type OrganizationSummary = {
  org: { id: string; name: string; createdAt: string }
  role: OrgRole
  members: OrgMember[]
  invites: OrgInvite[]
  sharedEvents: number
  canManage: boolean
  inviteBase: string
}

export type InvitePreview = { orgName: string; role: OrgRole; invitedBy?: string; expiresAt: string; emailBound: boolean }

export type AccountSession = {
  id: string
  createdAt: string
  lastSeenAt: string
  expiresAt: string
  userAgent?: string
  ip?: string
  current: boolean
}

export type AdminAccount = ServerAccount & { status: 'active' | 'disabled'; lastLoginAt?: string; organization?: string }

export class ServerRequestError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

let csrf = ''

export async function serverRequest<T>(method: 'GET' | 'POST' | 'PATCH' | 'DELETE', path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    credentials: 'same-origin',
    headers: {
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(csrf ? { 'X-CSRF-Token': csrf } : {})
    },
    body: body === undefined ? undefined : JSON.stringify(body)
  })
  const text = await response.text()
  const payload = text ? JSON.parse(text) as unknown : null
  if (!response.ok) {
    const message = payload && typeof payload === 'object' && 'error' in payload ? String((payload as { error: unknown }).error) : `Request failed (${response.status}).`
    throw new ServerRequestError(message, response.status)
  }
  if (payload && typeof payload === 'object' && 'csrf' in payload && typeof (payload as { csrf: unknown }).csrf === 'string') {
    rememberCsrf((payload as { csrf: string }).csrf)
  }
  return payload as T
}

export function rememberCsrf(token: string): void {
  csrf = token
  setCsrfToken(token)
}

export const serverApi = {
  status: () => serverRequest<ServerStatus>('GET', '/auth/status'),
  setup: (input: { name: string; email: string; password: string }) => serverRequest<ServerStatus>('POST', '/auth/setup', input),
  login: (input: { email: string; password: string }) => serverRequest<ServerStatus>('POST', '/auth/login', input),
  register: (input: { name: string; email: string; password: string; inviteCode?: string }) => serverRequest<ServerStatus>('POST', '/auth/register', input),
  logout: () => serverRequest<{ ok: boolean }>('POST', '/auth/logout', {}),
  invite: (code: string) => serverRequest<InvitePreview>('GET', `/invites/${encodeURIComponent(code)}`),

  account: () => serverRequest<{ account: ServerAccount; sessions: AccountSession[] }>('GET', '/account'),
  updateAccount: (input: { name?: string; email?: string; currentPassword?: string }) => serverRequest<{ account: ServerAccount }>('PATCH', '/account', input),
  changePassword: (input: { currentPassword: string; newPassword: string }) => serverRequest<{ ok: boolean; signedOutSessions: number }>('POST', '/account/password', input),
  endSession: (id: string) => serverRequest<{ ok: boolean }>('DELETE', `/account/sessions/${encodeURIComponent(id)}`),
  endOtherSessions: () => serverRequest<{ signedOut: number }>('POST', '/account/sessions/revoke-others', {}),

  organization: () => serverRequest<OrganizationSummary | null>('GET', '/org'),
  createOrganization: (name: string) => serverRequest<OrganizationSummary>('POST', '/org', { name }),
  renameOrganization: (name: string) => serverRequest<OrganizationSummary>('PATCH', '/org', { name }),
  deleteOrganization: () => serverRequest<null>('DELETE', '/org'),
  joinOrganization: (code: string) => serverRequest<OrganizationSummary>('POST', '/org/join', { code }),
  leaveOrganization: () => serverRequest<null>('POST', '/org/leave', {}),
  syncOrganization: () => serverRequest<{ sent: number; received: number }>('POST', '/org/sync', {}),
  createInvite: (input: { role: OrgRole; email?: string; expiresInDays?: number; maxUses?: number }) =>
    serverRequest<{ code: string; link: string; invite: OrgInvite }>('POST', '/org/invites', input),
  revokeInvite: (id: string) => serverRequest<OrganizationSummary>('DELETE', `/org/invites/${encodeURIComponent(id)}`),
  setMemberRole: (accountId: string, role: OrgRole) => serverRequest<OrganizationSummary>('PATCH', `/org/members/${encodeURIComponent(accountId)}`, { role }),
  removeMember: (accountId: string) => serverRequest<OrganizationSummary>('DELETE', `/org/members/${encodeURIComponent(accountId)}`),

  adminAccounts: () => serverRequest<AdminAccount[]>('GET', '/admin/accounts'),
  adminCreateAccount: (input: { name: string; email: string; password: string; role: 'admin' | 'user' }) => serverRequest<ServerAccount>('POST', '/admin/accounts', input),
  adminUpdateAccount: (id: string, input: { role?: 'admin' | 'user'; status?: 'active' | 'disabled' }) => serverRequest<AdminAccount>('PATCH', `/admin/accounts/${encodeURIComponent(id)}`, input),
  adminSettings: () => serverRequest<{ allowSignup: boolean; version: string; dataDir: string }>('GET', '/admin/settings'),
  adminUpdateSettings: (input: { allowSignup: boolean }) => serverRequest<{ allowSignup: boolean; version: string; dataDir: string }>('PATCH', '/admin/settings', input)
}
