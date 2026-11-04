// Built into hole.fm's desktop package. This headless child owns Google OAuth;
// the web server receives event data only. The old SQLite vault is read-only.
import { app, safeStorage, shell } from 'electron'
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { CodeChallengeMethod, OAuth2Client } from 'google-auth-library'
import { GoogleCalendarService, GOOGLE_CALENDAR_STORAGE_KEYS, type GoogleAuthAdapter } from './google-calendar.js'

const legacyDir = join(app.getPath('appData'), 'transcendence-os')
const legacyFile = join(legacyDir, 'transcendence-os.sqlite')
// Electron's safeStorage needs the original application's encryption key to
// read its existing connection. Keep it in place; never copy it to the server.
if (existsSync(legacyFile)) app.setPath('userData', legacyDir)
const vaultDir = join(app.getPath('appData'), 'hole.fm')
const vaultFile = join(vaultDir, 'calendar-vault.bin')
type Vault = { version: 1; settings: Record<string, string>; secrets: Record<string, string> }
let service: GoogleCalendarService

const authAdapter: GoogleAuthAdapter = {
  async createClient(credentials, redirectUri) {
    const client = new OAuth2Client(credentials.clientId, credentials.clientSecret, redirectUri)
    let lastRefreshToken: string | undefined
    return {
      async generateCodeVerifier() {
        const verifier = await client.generateCodeVerifierAsync()
        if (!verifier.codeChallenge) throw new Error('Google could not create an authorization challenge.')
        return { codeVerifier: verifier.codeVerifier, codeChallenge: verifier.codeChallenge }
      },
      generateAuthorizationUrl: (options) => client.generateAuthUrl({
        access_type: options.accessType, scope: [...options.scope], prompt: options.prompt,
        include_granted_scopes: options.includeGrantedScopes, state: options.state,
        code_challenge: options.codeChallenge, code_challenge_method: CodeChallengeMethod.S256
      }),
      async exchangeCode(code, codeVerifier) {
        const { tokens } = await client.getToken({ code, codeVerifier })
        client.setCredentials(tokens)
        lastRefreshToken = tokens.refresh_token ?? undefined
        return { accessToken: tokens.access_token ?? undefined, refreshToken: tokens.refresh_token ?? undefined, expiryDate: tokens.expiry_date ?? undefined }
      },
      async getAccessToken(refreshToken, force = false) {
        if (lastRefreshToken !== refreshToken || force) {
          client.setCredentials({ refresh_token: refreshToken })
          lastRefreshToken = refreshToken
        }
        const { token } = await client.getAccessToken()
        if (!token) throw new Error('Google Calendar authorization expired. Reconnect Calendar.')
        return token
      },
      async revokeToken(token) { await client.revokeToken(token) }
    }
  }
}

const ready = app.whenReady().then(async () => {
  if (!safeStorage.isEncryptionAvailable()) throw new Error('Windows credential encryption is unavailable.')
  let vault: Vault = { version: 1, settings: {}, secrets: {} }
  const save = (): void => {
    mkdirSync(vaultDir, { recursive: true })
    writeFileSync(vaultFile + '.tmp', safeStorage.encryptString(JSON.stringify(vault)))
    renameSync(vaultFile + '.tmp', vaultFile)
  }
  if (existsSync(vaultFile)) {
    // A failed decryption must not silently re-enable a disconnected connection.
    vault = JSON.parse(safeStorage.decryptString(readFileSync(vaultFile))) as Vault
    if (vault.version !== 1 || !vault.settings || !vault.secrets) throw new Error('The Calendar vault is invalid.')
  } else if (existsSync(legacyFile)) {
    const db = new DatabaseSync(legacyFile, { readOnly: true })
    try {
      for (const key of [GOOGLE_CALENDAR_STORAGE_KEYS.credentials, GOOGLE_CALENDAR_STORAGE_KEYS.refreshToken]) {
        const row = db.prepare('SELECT encrypted_value FROM integration_secrets WHERE key = ?').get(key)
        if (row?.encrypted_value) vault.secrets[key] = safeStorage.decryptString(Buffer.from(row.encrypted_value as Uint8Array))
      }
      for (const key of [GOOGLE_CALENDAR_STORAGE_KEYS.config, GOOGLE_CALENDAR_STORAGE_KEYS.cache, GOOGLE_CALENDAR_STORAGE_KEYS.authState]) {
        const row = db.prepare('SELECT value FROM app_settings WHERE key = ?').get(key)
        if (typeof row?.value === 'string') vault.settings[key] = row.value
      }
    } finally { db.close() }
    save()
  }
  service = new GoogleCalendarService({
    store: {
      getSetting: (key) => vault.settings[key],
      setSetting: (key, value) => { vault.settings[key] = value; save() },
      deleteSetting: (key) => { delete vault.settings[key]; save() },
      getSecret: (key) => vault.secrets[key],
      setSecret: (key, value) => { vault.secrets[key] = value; save() },
      deleteSecret: (key) => { delete vault.secrets[key]; save() }
    },
    authAdapter,
    browser: { openExternal: (url) => shell.openExternal(url) },
    onChanged: (state) => { process.send?.({ type: 'state', state }) }
  })
  await service.start()
})

const methods = new Set(['getState', 'refresh', 'connect', 'disconnect', 'importCredentials', 'setSelectedCalendars',
  'setEventDone', 'setEventPriority', 'createPriorityTask', 'listPlannerEvents', 'getPlannerEvent', 'savePlannerEvent', 'deletePlannerEvent'])
process.on('message', (message: unknown) => {
  const input = message as { id?: string; method?: string; args?: unknown[] }
  if (!input || typeof input.id !== 'string' || !methods.has(input.method ?? '') || !Array.isArray(input.args)) return
  void ready.then(async () => {
    const method = input.method!
    let result: unknown
    if (method === 'importCredentials') { await service.importCredentials(input.args![0]); result = await service.getState() }
    else if (method === 'disconnect') result = await service.disconnect(false)
    else {
      const call = service[method as keyof GoogleCalendarService] as (...args: unknown[]) => Promise<unknown>
      result = await call.apply(service, input.args!)
    }
    process.send?.({ id: input.id, result })
  }).catch(() => {
    // Provider error objects can contain request headers and tokens. Only send a
    // fixed message across IPC; service states already carry sanitized guidance.
    process.send?.({ id: input.id, error: 'Calendar could not finish this action. Refresh or reconnect Google Calendar.' })
  })
})
process.on('disconnect', () => { service?.stop(); app.quit() })
app.on('window-all-closed', () => {})
void ready.catch(() => undefined)
