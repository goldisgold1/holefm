import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import type { ServerConfig } from './config.js'
import { hashPassword, passwordProblem } from './passwords.js'
import { ServerStore } from './store.js'

// Recovery for a forgotten password, run on the server machine:
//   npm run reset-password -- you@example.com [--data-dir=…]
// The new password is typed at a hidden prompt (or piped on stdin), never passed
// as an argument, so it stays out of shell history and process listings.

/** Reads one line without echoing it. Falls back to a plain line read when stdin is not a terminal. */
function askHidden(question: string): Promise<string> {
  const input = process.stdin
  if (!input.isTTY) {
    return new Promise((resolve, reject) => {
      const reader = createInterface({ input })
      reader.once('line', (line) => { resolve(line); reader.close() })
      reader.once('close', () => reject(new Error('No password was provided on stdin.')))
    })
  }
  return new Promise((resolve, reject) => {
    process.stdout.write(question)
    let value = ''
    const finish = (error?: Error): void => {
      input.off('data', onData)
      input.setRawMode(false)
      input.pause()
      process.stdout.write('\n')
      if (error) reject(error)
      else resolve(value)
    }
    const onData = (chunk: string): void => {
      for (const character of chunk) {
        // Windows terminals can send Enter as \r\n; the stray \n would otherwise
        // submit the next prompt empty. A password is never empty, so skip it.
        if (character === '\r' || character === '\n') {
          if (value) return finish()
          continue
        }
        if (character === '\u0003') return finish(new Error('Cancelled.'))
        if (character === '\u007f' || character === '\b') value = value.slice(0, -1)
        else if (character >= ' ') value += character
      }
    }
    input.setRawMode(true)
    input.setEncoding('utf8')
    input.resume()
    input.on('data', onData)
  })
}

export async function resetPasswordCommand(args: string[], config: ServerConfig): Promise<number> {
  const email = args.find((argument) => !argument.startsWith('--'))?.trim().toLowerCase()
  if (!email) {
    console.error('Usage: npm run reset-password -- <email> [--data-dir=<folder>]')
    return 1
  }
  const databasePath = join(config.dataDir, 'server.sqlite')
  if (!existsSync(databasePath)) {
    console.error(`No server data in ${config.dataDir}. Pass --data-dir=<folder> or set TRANSCENDENCE_DATA_DIR.`)
    return 1
  }
  const store = new ServerStore(databasePath)
  try {
    const account = store.getAccountByEmail(email)
    if (!account) {
      console.error(`No account uses ${email} on this server (${config.dataDir}).`)
      return 1
    }
    const password = await askHidden(`New password for ${account.email}: `)
    const problem = passwordProblem(password)
    if (problem) {
      console.error(problem)
      return 1
    }
    if (process.stdin.isTTY && await askHidden('Type it again: ') !== password) {
      console.error('The passwords did not match. Nothing was changed.')
      return 1
    }
    store.setPasswordHash(account.id, await hashPassword(password))
    const signedOut = store.deleteOtherSessions(account.id)
    store.audit('account.password-reset', { accountId: account.id, via: 'cli' })
    console.log(`Password updated for ${account.email}.${signedOut ? ` Signed out ${signedOut} session${signedOut === 1 ? '' : 's'}.` : ''}`)
    if (account.status !== 'active') console.log('This account is disabled; an admin can re-enable it on the Server page.')
    return 0
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error))
    return 1
  } finally {
    store.close()
  }
}
