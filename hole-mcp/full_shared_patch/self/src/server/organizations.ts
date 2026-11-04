import type { AccountingPairingCode, AccountingSyncStatus } from '../shared/contracts.js'
import type { CompanyEvent } from '../shared/company.js'
import type { AccountingSyncEvent } from '../main/accounting-service.js'
import type { CompanyController } from '../main/ipc.js'
import type { Account, OrgInvite, OrgMember, OrgRole, Organization, ServerStore } from './store.js'
import type { WorkspaceRuntime } from './workspace.js'

// Organizations replace Wi-Fi pairing on the server. Every member keeps a
// private workspace; items they mark "Company" travel through the
// organization's event hub using the same event format, merge rules and
// conflict handling as the desktop's Company sync.

export const COMPANY_STREAM = 'company'
/** The organization's shared Company accounting book (the Business book); see AccountingService.companyEventsAfter. */
export const ACCOUNTING_STREAM = 'accounting'

/** Who an organization belongs to when the server signs in with HoleAI: one organization per HoleAI agency account. */
export type ManagedMembership = { workspaceKey: string; orgName: string; role: OrgRole; money: boolean }

export class OrganizationError extends Error {
  constructor(message: string, readonly status = 400) { super(message) }
}

export type OrganizationSummary = {
  org: Organization
  role: OrgRole
  members: OrgMember[]
  invites: OrgInvite[]
  sharedEvents: number
  canManage: boolean
}

export type InvitePreview = { orgName: string; role: OrgRole; invitedBy?: string; expiresAt: string; emailBound: boolean }

type WorkspaceSource = {
  get(accountId: string): WorkspaceRuntime
  peek(accountId: string): WorkspaceRuntime | undefined
  loaded(): WorkspaceRuntime[]
}

const ROLE_RANK: Record<OrgRole, number> = { member: 0, admin: 1, owner: 2 }

export function cleanOrganizationName(name: unknown): string {
  const clean = String(name ?? '').trim().replace(/\s+/g, ' ')
  if (!clean || clean.length > 60 || /\p{Cc}/u.test(clean)) throw new OrganizationError('Choose an organization name from 1 to 60 characters.')
  return clean
}

function memberLabel(name: string): string {
  const clean = name.trim().replace(/\s+/g, ' ').replace(/\p{Cc}/gu, '').slice(0, 40)
  return clean || 'Member'
}

export class Organizations {
  private readonly scheduled = new Map<string, ReturnType<typeof setTimeout>>()
  private workspaces?: WorkspaceSource

  constructor(private readonly store: ServerStore) {}

  attachWorkspaces(source: WorkspaceSource): void { this.workspaces = source }

  private get source(): WorkspaceSource {
    if (!this.workspaces) throw new Error('Workspaces are not ready.')
    return this.workspaces
  }

  private account(accountId: string): Account {
    const account = this.store.getAccount(accountId)
    if (!account) throw new OrganizationError('Account not found.', 404)
    return account
  }

  private requireMembership(accountId: string, minimum: OrgRole = 'member'): { org: Organization; role: OrgRole } {
    const membership = this.store.membershipFor(accountId)
    if (!membership) throw new OrganizationError('You are not in an organization yet.', 404)
    if (ROLE_RANK[membership.role] < ROLE_RANK[minimum]) {
      throw new OrganizationError(minimum === 'owner' ? 'Only an owner can do that.' : 'Only an organization admin can do that.', 403)
    }
    return membership
  }

  summary(accountId: string): OrganizationSummary | null {
    const membership = this.store.membershipFor(accountId)
    if (!membership) return null
    const canManage = ROLE_RANK[membership.role] >= ROLE_RANK.admin
    return {
      org: membership.org,
      role: membership.role,
      members: this.store.listMembers(membership.org.id),
      invites: canManage ? this.store.listInvites(membership.org.id) : [],
      sharedEvents: this.store.syncEventCount(membership.org.id, COMPANY_STREAM),
      canManage
    }
  }

  create(accountId: string, name: unknown): Organization {
    const cleanName = cleanOrganizationName(name)
    if (this.store.membershipFor(accountId)) throw new OrganizationError('Leave your current organization before creating another.')
    const workspace = this.source.get(accountId)
    const existingSpace = workspace.database.companySpaceId()
    const reuseSpace = existingSpace && !this.store.organizationBySpace(existingSpace) ? existingSpace : undefined
    const org = this.store.createOrganization({ name: cleanName, createdBy: accountId, companySpaceId: reuseSpace, ownerDeviceId: workspace.deviceId })
    this.store.audit('org.created', { accountId, orgId: org.id, name: cleanName })
    this.reconcile(workspace)
    return org
  }

  rename(accountId: string, name: unknown): Organization {
    const { org } = this.requireMembership(accountId, 'admin')
    const renamed = this.store.renameOrganization(org.id, cleanOrganizationName(name))
    this.store.audit('org.renamed', { accountId, orgId: org.id, name: renamed.name })
    this.notifyMembers(org.id)
    return renamed
  }

  delete(accountId: string): void {
    const { org } = this.requireMembership(accountId, 'owner')
    const members = this.store.listMembers(org.id)
    this.store.audit('org.deleted', { accountId, orgId: org.id, name: org.name })
    this.store.deleteOrganization(org.id)
    for (const member of members) this.refreshMember(member.accountId)
  }

  createInvite(accountId: string, input: { role?: unknown; email?: unknown; expiresInDays?: unknown; maxUses?: unknown }): { code: string; invite: OrgInvite } {
    const { org, role: actorRole } = this.requireMembership(accountId, 'admin')
    const role: OrgRole = input.role === 'admin' || input.role === 'owner' ? input.role : 'member'
    if (role === 'owner' && actorRole !== 'owner') throw new OrganizationError('Only an owner can invite another owner.', 403)
    const email = typeof input.email === 'string' && input.email.trim() ? input.email.trim().toLowerCase() : undefined
    if (email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) throw new OrganizationError('Enter a valid email address or leave it blank.')
    const expiresInDays = Math.min(30, Math.max(1, Math.round(Number(input.expiresInDays ?? 7)) || 7))
    const maxUses = Math.min(100, Math.max(1, Math.round(Number(input.maxUses ?? 1)) || 1))
    const created = this.store.createInvite({ orgId: org.id, role, email, createdBy: accountId, expiresInDays, maxUses })
    this.store.audit('org.invite_created', { accountId, orgId: org.id, role, email, maxUses })
    return created
  }

  revokeInvite(accountId: string, inviteId: string): void {
    const { org } = this.requireMembership(accountId, 'admin')
    if (!this.store.revokeInvite(org.id, inviteId)) throw new OrganizationError('That invite is no longer active.', 404)
    this.store.audit('org.invite_revoked', { accountId, orgId: org.id, inviteId })
  }

  previewInvite(code: string): InvitePreview | null {
    const invite = this.store.findUsableInvite(code)
    if (!invite) return null
    const org = this.store.getOrganization(invite.orgId)
    if (!org) return null
    return { orgName: org.name, role: invite.role, invitedBy: invite.createdByName, expiresAt: invite.expiresAt, emailBound: Boolean(invite.email) }
  }

  /** Validates an invite for this email without redeeming it (used before creating an account). */
  checkInvite(code: string, email: string): OrgInvite {
    const invite = this.store.findUsableInvite(code)
    if (!invite) throw new OrganizationError('This invite code is not valid, has been used, or has expired.')
    if (invite.email && invite.email.toLowerCase() !== email.trim().toLowerCase()) {
      throw new OrganizationError('This invite was sent to a different email address.', 403)
    }
    return invite
  }

  join(accountId: string, code: string): Organization {
    const account = this.account(accountId)
    const invite = this.checkInvite(code, account.email)
    if (this.store.membershipFor(accountId)) throw new OrganizationError('Leave your current organization before joining another.')
    this.store.transaction(() => {
      this.store.addMember(invite.orgId, accountId, invite.role)
      this.store.consumeInvite(invite.id)
    })
    this.store.audit('org.member_joined', { accountId, orgId: invite.orgId, role: invite.role, inviteId: invite.id })
    this.refreshMember(accountId)
    this.notifyMembers(invite.orgId)
    return this.store.getOrganization(invite.orgId)!
  }

  leave(accountId: string): void {
    const { org, role } = this.requireMembership(accountId)
    const members = this.store.listMembers(org.id)
    if (role === 'owner' && this.store.ownerCount(org.id) === 1 && members.length > 1) {
      throw new OrganizationError('Make someone else an owner before you leave, or delete the organization.')
    }
    if (members.length === 1) {
      this.delete(accountId)
      return
    }
    this.store.removeMember(org.id, accountId)
    this.store.audit('org.member_left', { accountId, orgId: org.id })
    this.refreshMember(accountId)
    this.notifyMembers(org.id)
  }

  setRole(actorId: string, targetId: string, role: unknown): void {
    if (role !== 'owner' && role !== 'admin' && role !== 'member') throw new OrganizationError('Choose owner, admin or member.')
    const { org, role: actorRole } = this.requireMembership(actorId, 'admin')
    const target = this.store.listMembers(org.id).find((member) => member.accountId === targetId)
    if (!target) throw new OrganizationError('That person is not in this organization.', 404)
    if (actorRole !== 'owner' && (target.role === 'owner' || role === 'owner')) throw new OrganizationError('Only an owner can change owners.', 403)
    if (target.role === 'owner' && role !== 'owner' && this.store.ownerCount(org.id) === 1) {
      throw new OrganizationError('An organization needs at least one owner.')
    }
    this.store.setMemberRole(org.id, targetId, role)
    this.store.audit('org.role_changed', { accountId: actorId, orgId: org.id, targetId, role })
    this.notifyMembers(org.id)
  }

  removeMember(actorId: string, targetId: string): void {
    if (actorId === targetId) return this.leave(actorId)
    const { org, role: actorRole } = this.requireMembership(actorId, 'admin')
    const target = this.store.listMembers(org.id).find((member) => member.accountId === targetId)
    if (!target) throw new OrganizationError('That person is not in this organization.', 404)
    if (ROLE_RANK[target.role] > ROLE_RANK[actorRole]) throw new OrganizationError('You cannot remove someone with a higher role.', 403)
    this.store.removeMember(org.id, targetId)
    this.store.audit('org.member_removed', { accountId: actorId, orgId: org.id, targetId })
    this.refreshMember(targetId)
    this.notifyMembers(org.id)
  }

  /**
   * HoleAI sign-in (owner 2026-10-15): the person's agency account is their organization. The first person to open Self
   * creates it; everyone after joins it with the role HoleAI gives them (owner, COO = admin, others member). Roles follow
   * HoleAI on every sign-in, but an organization always keeps one owner. Money access decides whether the shared Company
   * book reaches them.
   */
  adoptManaged(accountId: string, managed: ManagedMembership): void {
    const key = `holeai_org:${managed.workspaceKey}`
    this.store.setSetting(`money:${accountId}`, managed.money ? '1' : '0')
    let org = this.store.getSetting(key) ? this.store.getOrganization(this.store.getSetting(key)!) : undefined
    let membership = this.store.membershipFor(accountId)
    if (!org) {
      org = membership?.org ?? this.create(accountId, cleanOrganizationName(managed.orgName))
      this.store.setSetting(key, org.id)
      this.store.audit('org.managed', { accountId, orgId: org.id, workspace: managed.workspaceKey })
      membership = this.store.membershipFor(accountId)
    }
    if (membership && membership.org.id !== org.id) return // signed in elsewhere before: never moved silently
    if (!membership) {
      this.store.addMember(org.id, accountId, managed.role)
      this.store.audit('org.member_joined', { accountId, orgId: org.id, role: managed.role, via: 'holeai' })
      this.refreshMember(accountId)
      this.notifyMembers(org.id)
    } else if (membership.role !== managed.role && !(membership.role === 'owner' && this.store.ownerCount(org.id) === 1)) {
      this.store.setMemberRole(org.id, accountId, managed.role)
      this.store.audit('org.role_changed', { accountId, orgId: org.id, targetId: accountId, role: managed.role, via: 'holeai' })
      this.notifyMembers(org.id)
    }
    const name = cleanOrganizationName(managed.orgName)
    if (org.name !== name) { this.store.renameOrganization(org.id, name); this.notifyMembers(org.id) }
    const workspace = this.source.peek(accountId)
    if (workspace) this.schedule(workspace, 0)
  }

  /** May the shared Company book reach this account (HoleAI money access; open when the server has no such rule). */
  private seesMoney(accountId: string): boolean {
    return this.store.getSetting(`money:${accountId}`) !== '0'
  }

  /** What the Accounting page says about sharing on the server. */
  accountingMessage(workspace: WorkspaceRuntime): string {
    const membership = this.store.membershipFor(workspace.accountId)
    if (!membership) return 'Your books live on this server, so every device you sign in from already sees them.'
    if (!this.seesMoney(workspace.accountId)) return `${membership.org.name}'s Business book is not shared with your role. Personal / Household stays private to you.`
    return `The Business book is shared with ${membership.org.name}. Personal / Household stays private to you.`
  }

  /** Re-applies an account's membership to its workspace if that workspace is open. */
  private refreshMember(accountId: string): void {
    const workspace = this.source.peek(accountId)
    if (workspace) this.reconcile(workspace)
  }

  private notifyMembers(orgId: string): void {
    for (const workspace of this.source.loaded()) {
      if (this.store.membershipFor(workspace.accountId)?.org.id === orgId) workspace.emit('company:changed', [])
    }
  }

  /**
   * Brings a workspace's Company space in line with the account's membership.
   * Leaving keeps a personal copy of shared items, exactly like un-pairing a PC.
   */
  reconcile(workspace: WorkspaceRuntime): void {
    const membership = this.store.membershipFor(workspace.accountId)
    const space = workspace.database.companySpaceId()
    if (!membership) {
      // Removed from an organization, or it was deleted. A Wi-Fi team space
      // that never belonged to an organization is left untouched.
      if (space && (this.store.organizationBySpace(space) || this.wasOrganizationSpace(workspace))) {
        workspace.company.revokePeers()
        workspace.database.deleteSetting('company_org_space_v1')
      }
      workspace.emit('company:changed', [])
      return
    }
    const { org } = membership
    if (space !== org.companySpaceId) {
      if (space) workspace.company.revokePeers()
      workspace.database.setCompanySpace(org.companySpaceId, org.ownerDeviceId ?? workspace.deviceId)
    }
    workspace.database.setSetting('company_org_space_v1', org.companySpaceId)
    if (!org.ownerDeviceId && membership.role === 'owner') this.store.setOrganizationOwnerDevice(org.id, workspace.deviceId)
    const account = this.account(workspace.accountId)
    this.store.registerDevice(org.id, workspace.deviceId, account.id, 'workspace', account.name)
    this.ensureMemberName(workspace, account.name)
    workspace.lastPushedCursors = ''
    this.syncNow(workspace)
    workspace.emit('company:changed', [])
  }

  /** True when this workspace's current space came from an organization that has since been deleted. */
  private wasOrganizationSpace(workspace: WorkspaceRuntime): boolean {
    const remembered = workspace.database.getSetting('company_org_space_v1')
    return Boolean(remembered && remembered === workspace.database.companySpaceId())
  }

  ensureMemberName(workspace: WorkspaceRuntime, name: string): void {
    const label = memberLabel(name)
    const self = workspace.database.companyMembers().find((member) => member.deviceId === workspace.deviceId)
    if (self && self.deviceName !== label) {
      try { workspace.company.renameMember(workspace.deviceId, label) } catch { /* A later sync retries the rename. */ }
    }
  }

  accountRenamed(accountId: string, name: string): void {
    const workspace = this.source.peek(accountId)
    const membership = this.store.membershipFor(accountId)
    if (!workspace || !membership) return
    this.store.registerDevice(membership.org.id, workspace.deviceId, accountId, 'workspace', name)
    this.ensureMemberName(workspace, name)
  }

  schedule(workspace: WorkspaceRuntime, delay = 150): void {
    if (this.scheduled.has(workspace.accountId)) return
    const timer = setTimeout(() => {
      this.scheduled.delete(workspace.accountId)
      try { this.syncNow(workspace) } catch { /* The next change or interval retries. */ }
    }, delay)
    timer.unref?.()
    this.scheduled.set(workspace.accountId, timer)
  }

  /** Push this workspace's new Company events to the hub, then pull everyone else's. */
  syncNow(workspace: WorkspaceRuntime): { sent: number; received: number } {
    const membership = this.store.membershipFor(workspace.accountId)
    if (!membership || workspace.database.companySpaceId() !== membership.org.companySpaceId) return { sent: 0, received: 0 }
    const orgId = membership.org.id
    let sent = 0
    const localCursors = JSON.stringify(workspace.database.companyEventCursors())
    if (localCursors !== workspace.lastPushedCursors) {
      const outgoing = workspace.database.companyEventsAfter(this.store.syncCursors(orgId, COMPANY_STREAM))
      sent = this.store.appendSyncEvents(orgId, COMPANY_STREAM, outgoing)
      workspace.lastPushedCursors = localCursors
    }
    let received = 0
    for (let round = 0; round < 10; round += 1) {
      const incoming = this.store.syncEventsAfter<CompanyEvent>(orgId, COMPANY_STREAM, workspace.database.companyEventCursors(), 2000)
      if (!incoming.length) break
      received += workspace.company.applyEvents(incoming)
      if (incoming.length < 2000) break
    }
    if (this.seesMoney(workspace.accountId)) {
      const book = this.syncCompanyBook(workspace, orgId)
      sent += book.sent
      received += book.received
    }
    workspace.lastSyncAt = new Date().toISOString()
    if (sent) {
      for (const other of this.source.loaded()) {
        if (other !== workspace && this.store.membershipFor(other.accountId)?.org.id === orgId) this.schedule(other, 50)
      }
    }
    return { sent, received }
  }

  /** The shared Company book: push this workspace's Business-book events, then pull everyone else's (the same events Wi-Fi pairing used). */
  private syncCompanyBook(workspace: WorkspaceRuntime, orgId: string): { sent: number; received: number } {
    const accounting = workspace.accounting
    const outgoing = accounting.companyEventsAfter(this.store.syncCursors(orgId, ACCOUNTING_STREAM))
      .map((event) => ({ ...event, sequence: event.deviceSequence }))
    const sent = this.store.appendSyncEvents(orgId, ACCOUNTING_STREAM, outgoing)
    let received = 0
    for (let round = 0; round < 10; round += 1) {
      const incoming = this.store.syncEventsAfter<AccountingSyncEvent>(orgId, ACCOUNTING_STREAM, accounting.eventCursors(), 2000)
      if (!incoming.length) break
      const applied = accounting.applyCompanyEvents(incoming)
      received += applied
      if (incoming.length < 2000 || !applied) break
    }
    if (received) workspace.emit('company:data-changed', [])
    return { sent, received }
  }

  /** Company controller for the IPC handlers: pairing codes become organization invites. */
  controllerFor(workspace: WorkspaceRuntime): CompanyController {
    const service = workspace.company
    const status = (): AccountingSyncStatus => {
      const account = this.store.getAccount(workspace.accountId)
      const membership = this.store.membershipFor(workspace.accountId)
      const base = { deviceId: workspace.deviceId, deviceName: account?.name ?? workspace.database.companyDeviceName() }
      if (!membership) {
        return { ...base, state: 'idle', paired: false, active: false, message: 'Create or join an organization to share Company work with your team.' }
      }
      return { ...base, state: 'synced', paired: true, active: true, peerName: membership.org.name, lastSyncAt: workspace.lastSyncAt,
        message: `Company work syncs through ${membership.org.name}.` }
    }
    return {
      status,
      members: () => service.members(),
      renameMember: (deviceId, name) => service.renameMember(deviceId, name),
      conflicts: () => service.conflicts(),
      resolveConflict: (id, choice) => service.resolveConflict(id, choice),
      sharePreview: (databaseId, id) => service.sharePreview(databaseId, id),
      share: (databaseId, id) => service.share(databaseId, id),
      unshare: (databaseId, id) => service.unshare(databaseId, id),
      createPairingCode: async (): Promise<AccountingPairingCode> => {
        if (!this.store.membershipFor(workspace.accountId)) {
          const account = this.account(workspace.accountId)
          this.create(workspace.accountId, `${account.name.split(' ')[0] || account.name}'s organization`)
        }
        const { code, invite } = this.createInvite(workspace.accountId, { role: 'member', expiresInDays: 7, maxUses: 1 })
        return { code, expiresAt: invite.expiresAt }
      },
      joinPairing: async (code) => {
        this.join(workspace.accountId, code)
        return status()
      },
      revoke: () => {
        this.leave(workspace.accountId)
        return status()
      },
      openLive: async () => {
        this.syncNow(workspace)
        return status()
      }
    }
  }
}
