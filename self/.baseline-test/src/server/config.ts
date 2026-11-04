import { existsSync, readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export type ServerConfig = {
  host: string
  port: number
  dataDir: string
  appRoot: string
  webRoot: string
  version: string
  /** Honour X-Forwarded-* headers from a reverse proxy (Caddy, nginx, Cloudflare Tunnel). */
  trustProxy: boolean
  cookieSecure: 'auto' | boolean
  /** Anyone may create an account. Invited people can always register. */
  allowSignup: boolean
  /** Public origin used in invite links, e.g. https://os.example.com */
  publicUrl?: string
  secretKey?: string
  /** Let server-hosted workspaces use the legacy Wi-Fi Company pairing too. */
  lanSync: boolean
  /** HoleAI sign-in: the proxy proves itself with this key and names the signed-in person; passwords are not used. */
  ssoKey?: string
  /** Where a signed-out person goes to sign in with HoleAI. */
  ssoSignInUrl?: string
  /** hole.fm Marketing's address for the business view. */
  holefmUrl: string
}

function findAppRoot(start: string): string {
  let current = start
  for (let depth = 0; depth < 6; depth += 1) {
    if (existsSync(join(current, 'package.json')) && existsSync(join(current, 'resources'))) return current
    const parent = dirname(current)
    if (parent === current) break
    current = parent
  }
  return process.cwd()
}

function flag(value: string | undefined, fallback = false): boolean {
  if (value === undefined || value === '') return fallback
  return ['1', 'true', 'yes', 'on'].includes(value.trim().toLowerCase())
}

/** `--data-dir=…`, `--port=…` and `--host=…` override the matching environment variables. */
function argumentOverrides(argv: string[]): NodeJS.ProcessEnv {
  const names: Record<string, string> = { 'data-dir': 'TRANSCENDENCE_DATA_DIR', port: 'TRANSCENDENCE_PORT', host: 'TRANSCENDENCE_HOST', 'public-url': 'TRANSCENDENCE_PUBLIC_URL' }
  const overrides: NodeJS.ProcessEnv = {}
  for (const argument of argv) {
    const match = /^--([a-z-]+)=(.*)$/.exec(argument)
    const name = match ? names[match[1]!] : undefined
    if (name) overrides[name] = match![2]
  }
  return overrides
}

export function loadConfig(baseEnv: NodeJS.ProcessEnv = process.env, argv: string[] = process.argv.slice(2)): ServerConfig {
  const env = { ...baseEnv, ...argumentOverrides(argv) }
  const appRoot = findAppRoot(dirname(fileURLToPath(import.meta.url)))
  const pkg = JSON.parse(readFileSync(join(appRoot, 'package.json'), 'utf8')) as { version?: string }
  const webCandidates = [env.TRANSCENDENCE_WEB_ROOT, join(appRoot, 'out', 'web'), join(appRoot, 'out', 'renderer')]
    .filter((candidate): candidate is string => Boolean(candidate))
  const webRoot = webCandidates.find((candidate) => existsSync(join(candidate, 'index.html'))) ?? join(appRoot, 'out', 'web')
  const port = Number(env.TRANSCENDENCE_PORT ?? env.PORT ?? 8790)
  const secure = env.TRANSCENDENCE_COOKIE_SECURE?.trim().toLowerCase()
  return {
    host: env.TRANSCENDENCE_HOST?.trim() || '127.0.0.1',
    port: Number.isInteger(port) && port > 0 && port < 65536 ? port : 8790,
    dataDir: resolve(env.TRANSCENDENCE_DATA_DIR?.trim() || join(appRoot, 'server-data')),
    appRoot,
    webRoot,
    version: pkg.version ?? '0.0.0',
    trustProxy: flag(env.TRANSCENDENCE_TRUST_PROXY),
    cookieSecure: secure === undefined || secure === '' || secure === 'auto' ? 'auto' : flag(secure),
    allowSignup: flag(env.TRANSCENDENCE_ALLOW_SIGNUP),
    publicUrl: env.TRANSCENDENCE_PUBLIC_URL?.trim().replace(/\/+$/, '') || undefined,
    secretKey: env.TRANSCENDENCE_SECRET_KEY?.trim() || undefined,
    lanSync: flag(env.TRANSCENDENCE_LAN_SYNC),
    ssoKey: env.TRANSCENDENCE_SSO_KEY?.trim() || undefined,
    ssoSignInUrl: env.TRANSCENDENCE_SSO_SIGNIN_URL?.trim() || undefined,
    holefmUrl: (env.TRANSCENDENCE_HOLEFM_URL?.trim() || 'https://dashboard.holeacquisition.com').replace(/\/+$/, '')
  }
}
