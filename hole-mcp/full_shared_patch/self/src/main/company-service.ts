import type { AccountingPairingCode, AccountingSyncStatus, EntityRecord, WorkspaceDatabase } from '../shared/contracts.js'
import { COMPANY_DATABASE_IDS, type CompanyDatabaseId, type CompanyEvent } from '../shared/company.js'
import { AccountingSyncService, type SyncStore } from './accounting-sync.js'
import type { AppDatabase } from './database.js'

const COMPANY_PORT = 49568
const COMPANY_ADDRESS = '239.255.49.58'

export class CompanyService implements SyncStore<CompanyEvent> {
  private syncStatus: AccountingSyncStatus
  private transport: AccountingSyncService<CompanyEvent>
  private backgroundStartTimer?: NodeJS.Timeout

  constructor(private readonly database: AppDatabase, appVersion: string,
    secrets: { get: () => string | undefined; set: (value: string) => void; clear: () => void },
    private readonly changed: () => void,
    private readonly statusChanged: () => void,
    private readonly paired?: () => void) {
    this.syncStatus = { state: 'idle', active: false, paired: Boolean(database.companySpaceId()),
      deviceId: database.companyDeviceId(), deviceName: database.companyDeviceName(),
      lastSyncAt: database.getSetting('company_last_sync_at_v1') }
    this.transport = new AccountingSyncService<CompanyEvent>(this, appVersion, secrets,
      { port: COMPANY_PORT, address: COMPANY_ADDRESS, protocol: 'transcendence-company', sessionInfo: 'transcendence-company-sync-v1' })
  }

  get deviceId(): string { return this.database.companyDeviceId() }
  get deviceName(): string { return this.database.companyDeviceName() }

  getStateValue(key: string): string | undefined {
    return this.database.getSetting(`company_sync_${key}_v1`)
  }

  setStateValue(key: string, value: string): void {
    this.database.setSetting(`company_sync_${key}_v1`, value)
  }

  getSyncStatus(): AccountingSyncStatus {
    return { ...this.syncStatus, paired: Boolean(this.getStateValue('sync_space_id')),
      lastSyncAt: this.database.getSetting('company_last_sync_at_v1') }
  }

  setSyncStatus(patch: Partial<AccountingSyncStatus>): AccountingSyncStatus {
    this.syncStatus = { ...this.syncStatus, ...patch, deviceId: this.deviceId, deviceName: this.deviceName }
    if (patch.lastSyncAt) this.database.setSetting('company_last_sync_at_v1', patch.lastSyncAt)
    this.statusChanged()
    return this.getSyncStatus()
  }

  eventCursors(): Record<string, number> { return this.database.companyEventCursors() }
  eventsAfter(cursors: Record<string, number>): CompanyEvent[] { return this.database.companyEventsAfter(cursors) }
  applyEvents(events: CompanyEvent[]): number {
    const count = this.database.applyCompanyEvents(events)
    if (count) { this.changed(); this.setSyncStatus({}) }
    return count
  }
  recordPeer(id: string, name: string): void {
    if (!this.database.companyOwnerId()) this.database.setCompanySpace(this.getStateValue('sync_space_id')!, id)
    this.database.recordCompanyMember(id, name)
    this.paired?.()
    this.statusChanged()
    // Pairing completes inside the current socket callback. Switch to the
    // lightweight always-on Company listener after that handshake finishes.
    if (this.database.companyMembers().length > 1 && !this.backgroundStartTimer) {
      this.backgroundStartTimer = setTimeout(() => {
        this.backgroundStartTimer = undefined
        if (this.database.companyMembers().length > 1) void this.openLive().catch((error) => this.setSyncStatus({ state: 'error', active: false, message: String(error) }))
      }, 1_000)
    }
  }
  knownPeers(): Array<{ id: string; name: string }> { return this.database.companyMembers().map((member) => ({ id: member.deviceId, name: member.deviceName })) }
  revokePeers(): void {
    if (this.backgroundStartTimer) clearTimeout(this.backgroundStartTimer)
    this.backgroundStartTimer = undefined
    this.database.resetCompanySharing()
    for (const key of ['sync_space_id', 'pair_salt']) this.database.deleteSetting(`company_sync_${key}_v1`)
    this.database.deleteSetting('company_space_id_v1')
    this.database.deleteSetting('company_owner_id_v1')
    this.paired?.()
    this.setSyncStatus({ state: 'idle', paired: false, active: false, peerName: undefined })
  }

  status(): AccountingSyncStatus { return this.transport.status() }
  resourceState() { return this.transport.resourceState() }
  async createPairingCode(): Promise<AccountingPairingCode> {
    const result = await this.transport.createPairingCode()
    if (!this.database.companySpaceId()) this.database.setCompanySpace(this.getStateValue('sync_space_id')!, this.deviceId)
    return result
  }
  joinPairing(code: string): Promise<AccountingSyncStatus> { return this.transport.joinPairing(code) }
  openLive(): Promise<AccountingSyncStatus> { return this.transport.openLive() }
  stop(): AccountingSyncStatus {
    if (this.backgroundStartTimer) clearTimeout(this.backgroundStartTimer)
    this.backgroundStartTimer = undefined
    return this.transport.stop()
  }
  revoke(): AccountingSyncStatus { return this.transport.revoke() }
  members() { return this.database.companyMembers() }
  renameMember(deviceId: string, name: string) {
    this.database.renameCompanyMember(deviceId, name)
    this.changed()
    this.setSyncStatus({})
    return this.members()
  }
  conflicts() { return this.database.companyConflicts() }
  resolveConflict(id: string, choice: 'local' | 'incoming'): void { this.database.resolveCompanyConflict(id, choice); this.changed() }

  sharePreview(databaseId: CompanyDatabaseId, id: string): Array<{ databaseId: CompanyDatabaseId; record: EntityRecord }> {
    if (!COMPANY_DATABASE_IDS.includes(databaseId)) throw new Error('This item type cannot be shared.')
    const record = this.database.getWorkspaceRecord(databaseId, id)
    return record ? [{ databaseId, record }] : []
  }

  private shareableRecord(databaseId: CompanyDatabaseId, record: EntityRecord): EntityRecord {
    const definition = this.database.get('workspaceDatabases', databaseId) as WorkspaceDatabase | undefined
    const shared = { ...record }
    // Sharing one item must never pull personal goals, metrics, projects or tasks
    // into the team. Disconnect private relations before writing the shared item.
    for (const property of definition?.properties ?? []) {
      if (property.type !== 'relation' || !COMPANY_DATABASE_IDS.includes(property.relationDatabaseId as CompanyDatabaseId)) continue
      const target = property.relationDatabaseId!
      const value = shared[property.id]
      const visible = (id: unknown): boolean => typeof id === 'string'
        && this.database.getWorkspaceRecord(target, id)?.companyScope === 'company'
      shared[property.id] = Array.isArray(value) ? value.filter(visible) : visible(value) ? value : undefined
    }
    return shared
  }

  share(databaseId: CompanyDatabaseId, id: string): Array<{ databaseId: CompanyDatabaseId; record: EntityRecord }> {
    const preview = this.sharePreview(databaseId, id)
    if (!preview.length) throw new Error('The item is no longer available.')
    const ownerDeviceId = this.deviceId
    const rewardedSources = new Set(this.database.list('rewardEvents').map((event) => String(event.sourceId ?? '')))
    this.database.runWorkspaceTransaction(() => {
      for (const item of preview) this.database.saveWorkspaceRecord(item.databaseId, {
        ...this.shareableRecord(item.databaseId, item.record), companyScope: 'company', companyOwnerDeviceId: item.record.companyOwnerDeviceId ?? ownerDeviceId,
        ...(['db_goals', 'db_input_goals'].includes(item.databaseId) ? {
          companyBaselineRewardSources: [...rewardedSources].filter((sourceId) => sourceId.startsWith(`${item.databaseId === 'db_goals' ? 'outcome_goal' : 'input_goal'}:${item.record.id}:`)),
          companyCompletionBaselineAwarded: item.record.companyCompletionBaselineAwarded === true || item.record.status === 'Done'
            || rewardedSources.has(`${item.databaseId === 'db_goals' ? 'outcome_goal' : 'input_goal'}:${item.record.id}:completion`)
        } : {}),
        ...(item.databaseId === 'db_tasks' && item.record.status === 'Done' ? { companyCompletedByDeviceId: item.record.companyCompletedByDeviceId ?? ownerDeviceId } : {}),
        ...(item.databaseId === 'db_tasks' && item.record.calendarEventId ? { companyCalendarOwnerDeviceId: ownerDeviceId } : {})
      })
    })
    this.database.reconcileCompanyGoalRewards()
    this.changed()
    return preview
  }

  unshare(databaseId: CompanyDatabaseId, id: string): void {
    if (!['db_goals', 'db_input_goals', 'db_metrics'].includes(databaseId)) throw new Error('Only a Goal or Metric can be moved back to My items here.')
    const record = this.database.getWorkspaceRecord(databaseId, id)
    if (!record || record.companyScope !== 'company') throw new Error('This Company item is no longer available.')
    this.database.runWorkspaceTransaction(() => {
      for (const kind of COMPANY_DATABASE_IDS) {
        const definition = this.database.get('workspaceDatabases', kind) as WorkspaceDatabase | undefined
        for (const candidate of this.database.listWorkspaceRecords(kind).filter((item) => item.companyScope === 'company' && !(kind === databaseId && item.id === id))) {
          const cleaned = { ...candidate }
          let changed = false
          for (const property of definition?.properties ?? []) {
            if (property.type !== 'relation' || property.relationDatabaseId !== databaseId) continue
            const value = cleaned[property.id]
            if (Array.isArray(value) && value.includes(id)) { cleaned[property.id] = value.filter((linked) => linked !== id); changed = true }
            else if (value === id) { cleaned[property.id] = undefined; changed = true }
          }
          if (changed) this.database.saveWorkspaceRecord(kind, cleaned)
        }
      }
      const personal: EntityRecord = { ...record, companyScope: 'personal' }
      const definition = this.database.get('workspaceDatabases', databaseId) as WorkspaceDatabase | undefined
      for (const property of definition?.properties ?? []) {
        if (property.type !== 'relation' || !COMPANY_DATABASE_IDS.includes(property.relationDatabaseId as CompanyDatabaseId)) continue
        const value = personal[property.id]
        const staysPersonal = (linkedId: unknown): boolean => typeof linkedId === 'string'
          && this.database.getWorkspaceRecord(property.relationDatabaseId!, linkedId)?.companyScope !== 'company'
        personal[property.id] = Array.isArray(value) ? value.filter(staysPersonal) : staysPersonal(value) ? value : undefined
      }
      this.database.saveWorkspaceRecord(databaseId, personal)
    })
    this.database.reconcileCompanyGoalRewards()
    this.changed()
  }
}
