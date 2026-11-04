import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import type { EntityRecord } from '../src/shared/contracts.js'
import type { IpcCallContext } from '../src/main/ipc-host.js'
import { Organizations } from '../src/server/organizations.js'
import { ServerStore } from '../src/server/store.js'
import type { WorkspaceRuntime } from '../src/server/workspace.js'
import { WorkspaceManager } from '../src/server/workspaces.js'

const call: IpcCallContext = {
  senderId: 0,
  send: () => undefined,
  saveFile: async () => null,
  openFiles: async () => [],
  getZoomFactor: () => 1,
  setZoomFactor: () => undefined
}

const cleanups: Array<() => void> = []
afterEach(() => { for (const cleanup of cleanups.splice(0)) cleanup() })

function server() {
  const directory = mkdtempSync(join(tmpdir(), 'tos-server-orgs-'))
  const store = new ServerStore(join(directory, 'server.sqlite'))
  const organizations = new Organizations(store)
  const workspaces = new WorkspaceManager({ dataDir: directory, appRoot: resolve('.'), version: 'test', masterKey: Buffer.alloc(32, 9) }, organizations)
  cleanups.push(() => {
    workspaces.closeAll()
    store.close()
    // Each workspace starts a rolling backup on open; Windows keeps that file locked briefly.
    try { rmSync(directory, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 }) } catch { /* Temp folder; the OS cleans it up. */ }
  })
  const account = (name: string) => store.createAccount({ email: `${name.toLowerCase()}@example.test`, name, passwordHash: 'unused', role: 'user' })
  return { store, organizations, workspaces, account }
}

const tasks = async (workspace: WorkspaceRuntime): Promise<EntityRecord[]> =>
  await workspace.invoke('workspace:list-records', call, ['db_tasks']) as EntityRecord[]

describe('organizations on the server', () => {
  it('shares Company tasks with members, syncs edits back, and keeps personal work private', async () => {
    const { organizations, workspaces, account } = server()
    const owner = account('Owner')
    const mate = account('Mate')
    organizations.create(owner.id, 'Acme Labs')
    const { code } = organizations.createInvite(owner.id, { role: 'member' })
    organizations.join(mate.id, code)

    const ownerSpace = workspaces.get(owner.id)
    const mateSpace = workspaces.get(mate.id)
    const shared = await ownerSpace.invoke('planning:save-task', call, [{ title: 'Ship landing page', status: 'Backlog' }]) as EntityRecord
    await ownerSpace.invoke('planning:save-task', call, [{ title: 'Private journal', status: 'Backlog' }])
    await ownerSpace.invoke('company:share', call, ['db_tasks', shared.id])
    organizations.syncNow(ownerSpace)
    organizations.syncNow(mateSpace)

    const received = (await tasks(mateSpace)).find((task) => task.title === 'Ship landing page')
    expect(received?.companyScope).toBe('company')
    expect((await tasks(mateSpace)).some((task) => task.title === 'Private journal')).toBe(false)

    await mateSpace.invoke('planning:save-task', call, [{ ...received, title: 'Ship landing page today' }])
    organizations.syncNow(mateSpace)
    organizations.syncNow(ownerSpace)
    expect((await tasks(ownerSpace)).some((task) => task.title === 'Ship landing page today')).toBe(true)

    const members = await mateSpace.invoke('company:members', call, []) as Array<{ deviceName: string }>
    expect(members.map((member) => member.deviceName).sort()).toEqual(['Mate', 'Owner'])
    const status = await mateSpace.invoke('company:status', call, []) as { paired: boolean; peerName?: string }
    expect(status).toMatchObject({ paired: true, peerName: 'Acme Labs' })

    organizations.leave(mate.id)
    const kept = (await tasks(mateSpace)).find((task) => task.title === 'Ship landing page today')
    expect(kept).toBeDefined()
    expect(kept?.companyScope).not.toBe('company')
  }, 120_000)

  it('enforces owner, admin and member permissions', () => {
    const { organizations, account } = server()
    const owner = account('Owner')
    const admin = account('Admin')
    const member = account('Member')
    organizations.create(owner.id, 'Acme')
    organizations.join(admin.id, organizations.createInvite(owner.id, { role: 'admin' }).code)
    organizations.join(member.id, organizations.createInvite(admin.id, { role: 'member' }).code)

    expect(() => organizations.createInvite(member.id, {})).toThrow(/admin/)
    expect(() => organizations.createInvite(admin.id, { role: 'owner' })).toThrow(/owner/)
    expect(() => organizations.removeMember(admin.id, owner.id)).toThrow(/higher role/)
    expect(() => organizations.setRole(owner.id, owner.id, 'member')).toThrow(/at least one owner/)
    expect(() => organizations.leave(owner.id)).toThrow(/someone else an owner/)

    organizations.setRole(owner.id, admin.id, 'owner')
    organizations.leave(owner.id)
    expect(organizations.summary(admin.id)?.members.map((item) => item.name).sort()).toEqual(['Admin', 'Member'])
    expect(organizations.summary(owner.id)).toBeNull()
  }, 60_000)

  it('rejects invites sent to another email and invites that are used up', () => {
    const { organizations, account } = server()
    const owner = account('Owner')
    const first = account('First')
    const second = account('Second')
    organizations.create(owner.id, 'Acme')
    const addressed = organizations.createInvite(owner.id, { email: 'someone@example.test' })
    expect(() => organizations.join(first.id, addressed.code)).toThrow(/different email/)
    const single = organizations.createInvite(owner.id, { maxUses: 1 })
    organizations.join(first.id, single.code)
    expect(() => organizations.join(second.id, single.code)).toThrow(/not valid|used|expired/)
  }, 60_000)
})
