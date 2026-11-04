import { join } from 'node:path'
import { loadConfig } from './config.js'
import { createHttpServer } from './http.js'
import { Organizations } from './organizations.js'
import { resetPasswordCommand } from './reset-password.js'
import { loadMasterKey } from './secret-box.js'
import { ServerStore } from './store.js'
import { WorkspaceManager } from './workspaces.js'

const config = loadConfig()

if (process.argv[2] === 'reset-password') {
  process.exit(await resetPasswordCommand(process.argv.slice(3), config))
}

const store = new ServerStore(join(config.dataDir, 'server.sqlite'))
const masterKey = loadMasterKey(config.dataDir, config.secretKey)
const organizations = new Organizations(store)
const workspaces = new WorkspaceManager({ dataDir: config.dataDir, appRoot: config.appRoot, version: config.version, masterKey }, organizations)
const server = createHttpServer({ config, store, workspaces, organizations, masterKey })

server.listen(config.port, config.host, () => {
  const shown = config.host === '0.0.0.0' || config.host === '::' ? 'localhost' : config.host
  console.log(`TranscendenceOS server ${config.version} listening on http://${shown}:${config.port}`)
  console.log(`Data directory: ${config.dataDir}`)
  if (store.accountCount() === 0) console.log('No accounts yet: open the address above to create the first (admin) account.')
})

let stopping = false
function shutdown(signal: string): void {
  if (stopping) return
  stopping = true
  console.log(`${signal} received, closing workspaces…`)
  server.close()
  server.closeAllConnections()
  workspaces.closeAll()
  store.close()
  process.exit(0)
}
process.on('SIGINT', () => shutdown('SIGINT'))
process.on('SIGTERM', () => shutdown('SIGTERM'))
