import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { decodeWire, encodeWire } from '../src/shared/wire-codec.js'
import { hashPassword, passwordProblem, verifyPassword } from '../src/server/passwords.js'
import { createSecretCipher, deriveKey } from '../src/server/secret-box.js'
import { ServerStore } from '../src/server/store.js'

const directories: string[] = []
function store(): ServerStore {
  const directory = mkdtempSync(join(tmpdir(), 'tos-server-store-'))
  directories.push(directory)
  return new ServerStore(join(directory, 'server.sqlite'))
}

afterEach(() => {
  for (const directory of directories.splice(0)) rmSync(directory, { recursive: true, force: true })
})

describe('HTTP wire codec', () => {
  it('keeps the values Electron IPC preserved but plain JSON loses', () => {
    const payload = { args: ['2026-10-11', undefined, true], nested: { when: new Date('2026-10-11T05:00:00.000Z'), missing: undefined }, bytes: new Uint8Array([1, 2, 255]), infinite: Number.POSITIVE_INFINITY }
    const decoded = decodeWire<typeof payload>(encodeWire(payload))
    expect(decoded.args).toHaveLength(3)
    expect(decoded.args[1]).toBeUndefined()
    expect(decoded.nested.when).toBeInstanceOf(Date)
    expect(decoded.nested.when.toISOString()).toBe('2026-10-11T05:00:00.000Z')
    expect('missing' in decoded.nested).toBe(false)
    expect([...decoded.bytes]).toEqual([1, 2, 255])
    expect(decoded.infinite).toBe(Number.POSITIVE_INFINITY)
  })
})

describe('server passwords and secrets', () => {
  it('hashes with scrypt and rejects short or wrong passwords', async () => {
    expect(passwordProblem('short')).toMatch(/12 characters/)
    const hash = await hashPassword('a perfectly long passphrase')
    expect(hash.startsWith('scrypt$')).toBe(true)
    await expect(verifyPassword('a perfectly long passphrase', hash)).resolves.toBe(true)
    await expect(verifyPassword('a perfectly long passphrasE', hash)).resolves.toBe(false)
  })

  it('encrypts secrets per account so one workspace cannot read another', () => {
    const master = Buffer.alloc(32, 7)
    const alice = createSecretCipher(deriveKey(master, 'transcendence-workspace-secrets', 'alice'))
    const bob = createSecretCipher(deriveKey(master, 'transcendence-workspace-secrets', 'bob'))
    const sealed = alice.encrypt('sk-test-123')
    expect(alice.decrypt(sealed)).toBe('sk-test-123')
    expect(() => bob.decrypt(sealed)).toThrow()
    expect(() => alice.decrypt(Buffer.from('desktop-dpapi-blob'))).toThrow(/another device/)
  })
})

describe('ServerStore accounts, sessions and invites', () => {
  it('creates accounts with unique emails and resolves sessions by token', () => {
    const db = store()
    const account = db.createAccount({ email: 'owner@example.test', name: 'Owner', passwordHash: 'x', role: 'admin' })
    expect(() => db.createAccount({ email: 'OWNER@example.test', name: 'Copy', passwordHash: 'x', role: 'user' })).toThrow(/already exists/)
    const { token, session } = db.createSession(account.id, { userAgent: 'test', ip: '127.0.0.1' })
    expect(db.touchSession(token)?.accountId).toBe(account.id)
    expect(db.touchSession(token)?.csrf).toBe(session.csrf)
    expect(db.touchSession('not-a-token')).toBeUndefined()
    db.deleteSessionByToken(token)
    expect(db.touchSession(token)).toBeUndefined()
    db.close()
  })

  it('redeems single-use invites once and enforces one organization per account', () => {
    const db = store()
    const owner = db.createAccount({ email: 'owner@example.test', name: 'Owner', passwordHash: 'x', role: 'admin' })
    const mate = db.createAccount({ email: 'mate@example.test', name: 'Mate', passwordHash: 'x', role: 'user' })
    const org = db.createOrganization({ name: 'Acme', createdBy: owner.id })
    expect(db.membershipFor(owner.id)?.role).toBe('owner')
    const { code, invite } = db.createInvite({ orgId: org.id, role: 'member', createdBy: owner.id, expiresInDays: 7, maxUses: 1 })
    expect(code).toMatch(/^[A-Z0-9]{5}(-[A-Z0-9]{5}){3}$/)
    expect(db.findUsableInvite(code.toLowerCase())?.id).toBe(invite.id)
    db.addMember(org.id, mate.id, 'member')
    db.consumeInvite(invite.id)
    expect(db.findUsableInvite(code)).toBeUndefined()
    const second = db.createOrganization({ name: 'Other', createdBy: db.createAccount({ email: 'x@example.test', name: 'X', passwordHash: 'x', role: 'user' }).id })
    expect(() => db.addMember(second.id, mate.id, 'member')).toThrow(/already belongs/)
    expect(db.listMembers(org.id).map((member) => member.name)).toEqual(['Owner', 'Mate'])
    db.close()
  })

  it('relays sync events by per-device cursor without duplicates', () => {
    const db = store()
    const owner = db.createAccount({ email: 'owner@example.test', name: 'Owner', passwordHash: 'x', role: 'admin' })
    const org = db.createOrganization({ name: 'Acme', createdBy: owner.id })
    const events = [1, 2, 3].map((sequence) => ({ id: `a-${sequence}`, originDeviceId: 'device-a', sequence }))
    expect(db.appendSyncEvents(org.id, 'company', events)).toBe(3)
    expect(db.appendSyncEvents(org.id, 'company', events)).toBe(0)
    expect(db.appendSyncEvents(org.id, 'company', [{ id: 'b-1', originDeviceId: 'device-b', sequence: 1 }])).toBe(1)
    expect(db.syncCursors(org.id, 'company')).toEqual({ 'device-a': 3, 'device-b': 1 })
    expect(db.syncEventsAfter<{ id: string }>(org.id, 'company', { 'device-a': 2 }).map((event) => event.id)).toEqual(['a-3', 'b-1'])
    db.close()
  })
})
