import { createCipheriv, createDecipheriv, createHmac, hkdfSync, randomBytes, randomUUID, scryptSync, timingSafeEqual } from 'node:crypto'
import dgram, { type RemoteInfo, type Socket as UdpSocket } from 'node:dgram'
import net, { type Server, type Socket } from 'node:net'
import type { AccountingPairingCode, AccountingSyncStatus } from '../shared/contracts.js'
import type { AccountingSyncEvent } from './accounting-service.js'

const DISCOVERY_PORT = 49567
const DISCOVERY_ADDRESS = '239.255.49.57'
const SYNC_SCHEMA_VERSION = 1
const SYNC_WINDOW_MS = 15_000
const PAIR_WINDOW_MS = 10 * 60_000
const CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'

type Advert = {
  type: string
  deviceId: string
  deviceName: string
  spaceId: string
  appVersion: string
  schemaVersion: number
  tcpPort: number
  nonce: string
  pairSalt: string
  pairing: boolean
  cursors?: Record<string, number>
  proof: string
}

type Hello = {
  type: 'hello'
  deviceId: string
  deviceName: string
  spaceId: string
  appVersion: string
  schemaVersion: number
  nonce: string
  pairing?: boolean
  proof: string
}

type HelloAck = {
  type: 'hello_ack'
  deviceId: string
  deviceName: string
  nonce: string
  cursors: Record<string, number>
  proof: string
}

type EncryptedFrame = { type: 'encrypted'; iv: string; tag: string; body: string }
type SyncPayload<E> = { type: 'sync'; cursors: Record<string, number>; events: E[]; groupSecret?: string; members?: Array<{ id: string; name: string }> }

export type SyncStore<E> = {
  deviceId: string
  deviceName: string
  getStateValue: (key: string) => string | undefined
  setStateValue: (key: string, value: string) => void
  getSyncStatus: () => AccountingSyncStatus
  setSyncStatus: (patch: Partial<AccountingSyncStatus>) => AccountingSyncStatus
  eventCursors: () => Record<string, number>
  eventsAfter: (cursors: Record<string, number>) => E[]
  applyEvents: (events: E[]) => number
  recordPeer: (id: string, name: string) => void
  knownPeers?: () => Array<{ id: string; name: string }>
  revokePeers: () => void
  isTrustedDevice?: (id: string) => boolean
}

export type SyncTransportOptions = { port?: number; address?: string; protocol?: string; sessionInfo?: string }

function canonical(value: object): string {
  const record = value as Record<string, unknown>
  return Object.keys(record).filter((key) => key !== 'proof').sort().map((key) => `${key}=${typeof record[key] === 'object' ? JSON.stringify(record[key]) : String(record[key])}`).join('&')
}

function proof(secret: Buffer, value: object): string {
  return createHmac('sha256', secret).update(canonical(value)).digest('base64url')
}

function validProof(secret: Buffer, value: { proof: string } & object): boolean {
  const expected = Buffer.from(proof(secret, value), 'base64url')
  const received = Buffer.from(value.proof, 'base64url')
  return expected.length === received.length && timingSafeEqual(expected, received)
}

function derivePairSecret(code: string, salt: string): Buffer {
  return scryptSync(code.replace(/[^A-Z0-9]/gi, '').toUpperCase(), Buffer.from(salt, 'base64url'), 32)
}

function sessionKey(secret: Buffer, clientNonce: string, serverNonce: string, info: string): Buffer {
  return Buffer.from(hkdfSync('sha256', secret, Buffer.from(`${clientNonce}:${serverNonce}`), Buffer.from(info), 32))
}

function encrypt<E>(key: Buffer, payload: SyncPayload<E>): EncryptedFrame {
  const iv = randomBytes(12)
  const cipher = createCipheriv('aes-256-gcm', key, iv)
  const body = Buffer.concat([cipher.update(JSON.stringify(payload), 'utf8'), cipher.final()])
  return { type: 'encrypted', iv: iv.toString('base64url'), tag: cipher.getAuthTag().toString('base64url'), body: body.toString('base64url') }
}

function decrypt<E>(key: Buffer, frame: EncryptedFrame): SyncPayload<E> {
  const decipher = createDecipheriv('aes-256-gcm', key, Buffer.from(frame.iv, 'base64url'))
  decipher.setAuthTag(Buffer.from(frame.tag, 'base64url'))
  const body = Buffer.concat([decipher.update(Buffer.from(frame.body, 'base64url')), decipher.final()]).toString('utf8')
  const parsed = JSON.parse(body) as SyncPayload<E>
  if (parsed.type !== 'sync' || !Array.isArray(parsed.events) || typeof parsed.cursors !== 'object') throw new Error('Invalid encrypted sync payload.')
  return parsed
}

function code(): string {
  const bytes = randomBytes(20)
  return Array.from(bytes, (byte) => CODE_ALPHABET[byte % CODE_ALPHABET.length]).join('')
}

function lineReader(socket: Socket, onLine: (value: unknown) => void): void {
  let buffer = ''
  socket.setEncoding('utf8')
  socket.on('data', (chunk: string) => {
    buffer += chunk
    if (buffer.length > 25_000_000) {
      socket.destroy(new Error('Sync message exceeded the safety limit.'))
      return
    }
    let newline = buffer.indexOf('\n')
    while (newline >= 0) {
      const line = buffer.slice(0, newline)
      buffer = buffer.slice(newline + 1)
      if (line) {
        let value: unknown
        try { value = JSON.parse(line) as unknown } catch { socket.destroy(new Error('Invalid sync message.')); return }
        try { onLine(value) } catch (error) { socket.destroy(error instanceof Error ? error : new Error(String(error))); return }
      }
      newline = buffer.indexOf('\n')
    }
  })
}

function send(socket: Socket, value: unknown): void {
  socket.write(`${JSON.stringify(value)}\n`)
}

export class AccountingSyncService<E = AccountingSyncEvent> {
  private udp?: UdpSocket
  private server?: Server
  private sockets = new Set<Socket>()
  private advertiseTimer?: NodeJS.Timeout
  private stopTimer?: NodeJS.Timeout
  private tcpPort = 0
  private pairingCode?: string
  private inviteSecret?: Buffer
  private pairingExpiresAt?: number
  private joiningCode?: string
  private connected = false
  private hadSync = false
  private syncedPeers = new Set<string>()
  private live = false

  constructor(
    private readonly accounting: SyncStore<E>,
    private readonly appVersion: string,
    private readonly secrets: { get: () => string | undefined; set: (value: string) => void; clear: () => void },
    private readonly options: SyncTransportOptions = {}
  ) {}

  private get port(): number { return this.options.port ?? DISCOVERY_PORT }
  private get address(): string { return this.options.address ?? DISCOVERY_ADDRESS }
  private get protocol(): string { return this.options.protocol ?? 'transcendence-accounting' }
  private get sessionInfo(): string { return this.options.sessionInfo ?? 'transcendence-accounting-sync-v1' }

  status(): AccountingSyncStatus {
    return this.accounting.getSyncStatus()
  }

  async createPairingCode(): Promise<AccountingPairingCode> {
    this.stop('idle')
    this.pairingCode = code()
    this.pairingExpiresAt = Date.now() + PAIR_WINDOW_MS
    const pairSalt = randomBytes(16).toString('base64url')
    this.inviteSecret = derivePairSecret(this.pairingCode, pairSalt)
    if (!this.accounting.getStateValue('sync_space_id')) this.accounting.setStateValue('sync_space_id', randomUUID())
    this.accounting.setStateValue('pair_salt', pairSalt)
    if (!this.secret()) this.secrets.set(this.inviteSecret.toString('base64'))
    await this.start(PAIR_WINDOW_MS, 'pairing')
    return { code: this.pairingCode.match(/.{1,5}/g)?.join('-') ?? this.pairingCode, expiresAt: new Date(this.pairingExpiresAt).toISOString() }
  }

  resourceState(): { udp: boolean; server: boolean; sockets: number; timers: number } {
    return { udp: Boolean(this.udp), server: Boolean(this.server), sockets: this.sockets.size, timers: Number(Boolean(this.advertiseTimer)) + Number(Boolean(this.stopTimer)) }
  }

  async joinPairing(input: string): Promise<AccountingSyncStatus> {
    const normalized = input.replace(/[^A-Z0-9]/gi, '').toUpperCase()
    if (normalized.length !== 20) throw new Error('Pairing code must contain 20 characters.')
    this.stop('idle')
    this.joiningCode = normalized
    return this.start(SYNC_WINDOW_MS, 'pairing')
  }

  openWindow(): Promise<AccountingSyncStatus> {
    this.live = false
    return this.start(SYNC_WINDOW_MS, 'discovering')
  }

  syncNow(): Promise<AccountingSyncStatus> {
    this.live = false
    return this.start(SYNC_WINDOW_MS, 'discovering')
  }

  openLive(): Promise<AccountingSyncStatus> {
    if (this.server && this.live) { this.advertise(); return Promise.resolve(this.status()) }
    this.live = true
    return this.start(0, 'discovering')
  }

  stop(finalState?: AccountingSyncStatus['state']): AccountingSyncStatus {
    this.live = false
    const previous = this.accounting.getSyncStatus()
    const resolvedState = finalState ?? (['discovering', 'syncing', 'pairing'].includes(previous.state) ? 'local_only' : previous.state)
    if (this.advertiseTimer) clearInterval(this.advertiseTimer)
    if (this.stopTimer) clearTimeout(this.stopTimer)
    this.advertiseTimer = undefined
    this.stopTimer = undefined
    for (const socket of this.sockets) socket.destroy()
    this.sockets.clear()
    this.server?.close()
    this.server = undefined
    this.udp?.close()
    this.udp = undefined
    this.tcpPort = 0
    this.connected = false
    if (resolvedState !== 'pairing') {
      this.pairingCode = undefined
      this.inviteSecret = undefined
      this.pairingExpiresAt = undefined
      this.joiningCode = undefined
    }
    return this.accounting.setSyncStatus({ state: resolvedState, active: false, message: resolvedState === 'local_only' ? 'Peer not found. Local data is ready.' : previous.message })
  }

  revoke(): AccountingSyncStatus {
    this.stop('idle')
    this.secrets.clear()
    this.accounting.revokePeers()
    return this.accounting.getSyncStatus()
  }

  private secret(): Buffer | undefined {
    const encoded = this.secrets.get()
    if (!encoded) return undefined
    try {
      const value = Buffer.from(encoded, 'base64')
      return value.length === 32 ? value : undefined
    } catch {
      return undefined
    }
  }

  private async start(duration: number, state: 'discovering' | 'pairing'): Promise<AccountingSyncStatus> {
    const shouldLive = this.live
    this.stop(state)
    this.hadSync = false
    this.syncedPeers.clear()
    this.live = shouldLive
    const pairedSecret = this.secret()
    if (!pairedSecret && !this.joiningCode) {
      const paired = Boolean(this.accounting.getStateValue('sync_space_id'))
      return this.accounting.setSyncStatus({ state: paired ? 'error' : 'local_only', active: false, paired, message: paired ? 'Secure pairing key is unavailable. Remove pairing and pair again.' : 'Not paired. Use Pair device to connect the other PC.' })
    }
    this.accounting.setSyncStatus({ state, active: true, message: state === 'pairing' ? 'Waiting for the other PC on this Wi-Fi…' : 'Looking for the paired PC…', receivedEvents: 0, sentEvents: 0 })
    this.server = net.createServer((socket) => this.accept(socket))
    this.server.on('error', (error) => this.fail(error))
    await new Promise<void>((resolve, reject) => {
      this.server!.once('error', reject)
      this.server!.listen(0, '0.0.0.0', () => {
        this.server!.removeListener('error', reject)
        const address = this.server!.address()
        this.tcpPort = typeof address === 'object' && address ? address.port : 0
        resolve()
      })
    })
    this.udp = dgram.createSocket({ type: 'udp4', reuseAddr: true })
    this.udp.on('message', (message, remote) => this.onAdvert(message, remote))
    this.udp.on('error', (error) => this.fail(error))
    await new Promise<void>((resolve, reject) => {
      this.udp!.once('error', reject)
      this.udp!.bind(this.port, () => {
        this.udp!.removeListener('error', reject)
        try { this.udp!.addMembership(this.address) } catch { /* broadcast still works on constrained networks */ }
        this.udp!.setBroadcast(true)
        resolve()
      })
    })
    this.advertise()
    this.advertiseTimer = setInterval(() => this.advertise(), this.live ? 5_000 : 1_000)
    if (duration > 0) this.stopTimer = setTimeout(() => {
      if (!this.hadSync) this.stop('local_only')
      else this.stop('synced')
    }, duration)
    return this.accounting.getSyncStatus()
  }

  private advert(secret: Buffer): Advert {
    const value: Advert = {
      type: this.protocol, deviceId: this.accounting.deviceId, deviceName: this.accounting.deviceName,
      spaceId: this.accounting.getStateValue('sync_space_id') ?? '', appVersion: this.appVersion,
      schemaVersion: SYNC_SCHEMA_VERSION, tcpPort: this.tcpPort, nonce: randomBytes(12).toString('base64url'),
      pairSalt: this.accounting.getStateValue('pair_salt') ?? '', pairing: Boolean(this.pairingCode && this.pairingExpiresAt && this.pairingExpiresAt > Date.now()),
      ...(this.live ? { cursors: this.accounting.eventCursors() } : {}), proof: ''
    }
    value.proof = proof(secret, value)
    return value
  }

  private advertise(): void {
    const secret = this.inviteSecret ?? this.secret()
    if (!this.udp || !secret || !this.tcpPort) return
    const payload = Buffer.from(JSON.stringify(this.advert(secret)))
    this.udp.send(payload, this.port, this.address)
    this.udp.send(payload, this.port, '255.255.255.255')
  }

  private onAdvert(message: Buffer, remote: RemoteInfo): void {
    if (this.connected) return
    let advert: Advert
    try { advert = JSON.parse(message.toString('utf8')) as Advert } catch { return }
    if (advert.type !== this.protocol || advert.deviceId === this.accounting.deviceId || !advert.tcpPort) return
    if (!this.live && this.syncedPeers.has(advert.deviceId)) return
    let secret = this.secret()
    if (this.joiningCode && advert.pairing && advert.pairSalt) secret = derivePairSecret(this.joiningCode, advert.pairSalt)
    if (!secret || !validProof(secret, advert)) return
    const localSpace = this.accounting.getStateValue('sync_space_id')
    if (!this.joiningCode && advert.spaceId !== localSpace) return
    if (!this.joiningCode && !this.pairingCode && this.accounting.isTrustedDevice && !this.accounting.isTrustedDevice(advert.deviceId)) return
    if (!this.joiningCode && this.accounting.deviceId.localeCompare(advert.deviceId) > 0) return
    if (advert.appVersion !== this.appVersion || advert.schemaVersion !== SYNC_SCHEMA_VERSION) {
      this.accounting.setSyncStatus({ state: 'error', active: true, message: 'Both PCs must run the same compatible app version.' })
      return
    }
    if (this.live && advert.cursors && !this.joiningCode && !advert.pairing) {
      const ours = this.accounting.eventCursors()
      const ids = new Set([...Object.keys(ours), ...Object.keys(advert.cursors)])
      if ([...ids].every((id) => (ours[id] ?? 0) === (advert.cursors?.[id] ?? 0))) return
    }
    if (this.joiningCode) {
      this.accounting.setStateValue('sync_space_id', advert.spaceId)
      this.accounting.setStateValue('pair_salt', advert.pairSalt)
      this.secrets.set(secret.toString('base64'))
    }
    this.connected = true
    this.accounting.setSyncStatus({ state: 'syncing', active: true, peerName: advert.deviceName, message: 'Exchanging latest changes…' })
    this.connect(remote.address, advert.tcpPort, advert, secret)
  }

  private connect(host: string, port: number, advert: Advert, secret: Buffer): void {
    const socket = net.createConnection({ host, port })
    this.sockets.add(socket)
    socket.setTimeout(12_000)
    const clientNonce = randomBytes(18).toString('base64url')
    const hello: Hello = { type: 'hello', deviceId: this.accounting.deviceId, deviceName: this.accounting.deviceName, spaceId: advert.spaceId, appVersion: this.appVersion, schemaVersion: SYNC_SCHEMA_VERSION, nonce: clientNonce, pairing: Boolean(this.joiningCode), proof: '' }
    hello.proof = proof(secret, hello)
    let stage: 'ack' | 'sync' = 'ack'
    let key: Buffer | undefined
    socket.on('connect', () => send(socket, hello))
    lineReader(socket, (value) => {
      if (stage === 'ack') {
        const ack = value as HelloAck
        if (ack.type !== 'hello_ack' || !validProof(secret, ack)) return socket.destroy(new Error('Peer authentication failed.'))
        key = sessionKey(secret, clientNonce, ack.nonce, this.sessionInfo)
        const events = this.accounting.eventsAfter(ack.cursors)
        stage = 'sync'
        this.accounting.setSyncStatus({ sentEvents: events.length })
        send(socket, encrypt(key, { type: 'sync', cursors: this.accounting.eventCursors(), events,
          members: this.accounting.knownPeers?.() }))
      } else {
        const payload = decrypt<E>(key!, value as EncryptedFrame)
        if (this.joiningCode && payload.groupSecret) this.secrets.set(payload.groupSecret)
        const received = this.accounting.applyEvents(payload.events)
        this.accounting.recordPeer(advert.deviceId, advert.deviceName)
        for (const member of payload.members ?? []) if (member.id && member.name && member.id !== this.accounting.deviceId) this.accounting.recordPeer(member.id, member.name)
        this.syncedPeers.add(advert.deviceId)
        this.finish(advert.deviceName, received)
        socket.end()
      }
    })
    socket.on('timeout', () => socket.destroy(new Error('Sync timed out.')))
    socket.on('error', (error) => this.fail(error))
    socket.on('close', () => this.sockets.delete(socket))
  }

  private accept(socket: Socket): void {
    this.sockets.add(socket)
    socket.setTimeout(12_000)
    let key: Buffer | undefined
    let peer: Hello | undefined
    let stage: 'hello' | 'sync' = 'hello'
    lineReader(socket, (value) => {
      if (stage === 'hello') {
        const hello = value as Hello
        const secret = hello.pairing && this.pairingCode ? this.inviteSecret : this.secret()
        if (!secret || hello.type !== 'hello' || hello.spaceId !== this.accounting.getStateValue('sync_space_id') || hello.appVersion !== this.appVersion || hello.schemaVersion !== SYNC_SCHEMA_VERSION || !validProof(secret, hello)
          || (this.accounting.isTrustedDevice && !this.pairingCode && !this.accounting.isTrustedDevice(hello.deviceId))) return socket.destroy(new Error('Peer authentication failed.'))
        peer = hello
        const serverNonce = randomBytes(18).toString('base64url')
        key = sessionKey(secret, hello.nonce, serverNonce, this.sessionInfo)
        const ack: HelloAck = { type: 'hello_ack', deviceId: this.accounting.deviceId, deviceName: this.accounting.deviceName, nonce: serverNonce, cursors: this.accounting.eventCursors(), proof: '' }
        ack.proof = proof(secret, ack)
        stage = 'sync'
        send(socket, ack)
      } else {
        const payload = decrypt<E>(key!, value as EncryptedFrame)
        const received = this.accounting.applyEvents(payload.events)
        const events = this.accounting.eventsAfter(payload.cursors)
        send(socket, encrypt(key!, { type: 'sync', cursors: this.accounting.eventCursors(), events,
          members: this.accounting.knownPeers?.(),
          ...(peer!.pairing && this.pairingCode && this.secret() ? { groupSecret: this.secret()!.toString('base64') } : {}) }))
        this.accounting.recordPeer(peer!.deviceId, peer!.deviceName)
        for (const member of payload.members ?? []) if (member.id && member.name && member.id !== this.accounting.deviceId) this.accounting.recordPeer(member.id, member.name)
        this.syncedPeers.add(peer!.deviceId)
        this.accounting.setSyncStatus({ sentEvents: events.length })
        this.finish(peer!.deviceName, received)
        socket.end()
      }
    })
    socket.on('timeout', () => socket.destroy(new Error('Sync timed out.')))
    socket.on('error', (error) => this.fail(error))
    socket.on('close', () => this.sockets.delete(socket))
  }

  private finish(peerName: string, received: number): void {
    const timestamp = new Date().toISOString()
    const wasPairing = Boolean(this.pairingCode || this.joiningCode)
    this.pairingCode = undefined
    this.pairingExpiresAt = undefined
    this.inviteSecret = undefined
    this.joiningCode = undefined
    this.accounting.setSyncStatus({ state: 'synced', active: this.live || !wasPairing, paired: true, peerName, lastSyncAt: timestamp, receivedEvents: received, message: received ? `Synced ${received} new change${received === 1 ? '' : 's'}.` : 'Already up to date.' })
    this.connected = false
    this.hadSync = true
    if (this.live || !wasPairing) return
    if (this.advertiseTimer) clearInterval(this.advertiseTimer)
    if (this.stopTimer) clearTimeout(this.stopTimer)
    this.advertiseTimer = undefined
    this.stopTimer = undefined
    this.server?.close()
    this.server = undefined
    this.udp?.close()
    this.udp = undefined
    this.tcpPort = 0
  }

  private stopResources(): void {
    if (this.advertiseTimer) clearInterval(this.advertiseTimer)
    if (this.stopTimer) clearTimeout(this.stopTimer)
    this.advertiseTimer = undefined
    this.stopTimer = undefined
    for (const socket of this.sockets) socket.destroy()
    this.sockets.clear()
    this.server?.close()
    this.server = undefined
    this.udp?.close()
    this.udp = undefined
    this.tcpPort = 0
  }

  private fail(error: unknown): void {
    const message = error instanceof Error ? error.message : String(error)
    this.accounting.setSyncStatus({ state: 'error', active: false, message })
    this.stopResources()
  }
}
