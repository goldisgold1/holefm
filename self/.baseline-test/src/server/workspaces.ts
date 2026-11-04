import { createSecretCipher, deriveKey } from './secret-box.js'
import type { Organizations } from './organizations.js'
import { WorkspaceRuntime } from './workspace.js'

export class WorkspaceManager {
  private readonly runtimes = new Map<string, WorkspaceRuntime>()

  constructor(
    private readonly options: { dataDir: string; appRoot: string; version: string; masterKey: Buffer },
    private readonly organizations: Organizations
  ) {
    organizations.attachWorkspaces(this)
  }

  /** Opens (or returns) an account's workspace. Opening is synchronous: node:sqlite is synchronous. */
  get(accountId: string): WorkspaceRuntime {
    const existing = this.runtimes.get(accountId)
    if (existing) return existing
    const runtime = new WorkspaceRuntime({
      accountId,
      dataDir: this.options.dataDir,
      appRoot: this.options.appRoot,
      version: this.options.version,
      cipher: createSecretCipher(deriveKey(this.options.masterKey, 'transcendence-workspace-secrets', accountId)),
      companyController: (workspace) => this.organizations.controllerFor(workspace),
      onCompanyChanged: (workspace) => this.organizations.schedule(workspace),
      onReloadRequested: (workspace) => this.reload(workspace.accountId),
      accountingMessage: (workspace) => this.organizations.accountingMessage(workspace),
      syncOrganization: (workspace) => { this.organizations.syncNow(workspace) }
    })
    this.runtimes.set(accountId, runtime)
    try {
      this.organizations.reconcile(runtime)
    } catch {
      // Organization sync retries on the next change; the workspace stays usable.
    }
    return runtime
  }

  peek(accountId: string): WorkspaceRuntime | undefined { return this.runtimes.get(accountId) }

  loaded(): WorkspaceRuntime[] { return [...this.runtimes.values()] }

  /** Closes an account's workspace (after a restore, or when the account is disabled). The next request reopens it. */
  reload(accountId: string): void {
    const runtime = this.runtimes.get(accountId)
    if (!runtime) return
    this.runtimes.delete(accountId)
    setImmediate(() => runtime.close())
  }

  /** Close workspaces nobody has used for a while, to keep memory flat on small servers. */
  closeIdle(maxIdleMs: number): void {
    const cutoff = Date.now() - maxIdleMs
    for (const runtime of this.runtimes.values()) {
      if (runtime.connectedClients > 0 || runtime.lastActiveAt >= cutoff) continue
      // A running timer keeps its workspace open so the server can finish it on time.
      if (runtime.database.getActiveFocusSession(false)?.status === 'running') continue
      this.reload(runtime.accountId)
    }
  }

  closeAll(): void {
    for (const runtime of this.runtimes.values()) runtime.close()
    this.runtimes.clear()
  }
}
