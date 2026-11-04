import { existsSync, lstatSync, mkdirSync, readdirSync, renameSync, statSync, unlinkSync, utimesSync } from 'node:fs'
import { basename, dirname, join, resolve } from 'node:path'

const ROLLING_BACKUP_PATTERN = /^transcendence-os-rolling-\d{8}T\d{6}\.sqlite$/
const ONE_DAY_MS = 24 * 60 * 60 * 1_000
const SEVEN_DAYS_MS = 7 * ONE_DAY_MS

type BackupDatabase = { backup(destination: string): Promise<void> }

export type RollingBackupResult = {
  created?: string
  retained: string[]
  removed: string[]
  removedMigrationBackup: boolean
}

function safeBackupFile(root: string, path: string): boolean {
  const resolvedRoot = resolve(root)
  const resolvedPath = resolve(path)
  if (dirname(resolvedPath) !== resolvedRoot) return false
  const name = basename(resolvedPath)
  return ROLLING_BACKUP_PATTERN.test(name) || /^\.rolling-\d+-\d+\.tmp$/.test(name)
}

function timestampName(at: Date): string {
  return `transcendence-os-rolling-${at.toISOString().replace(/[-:]/g, '').slice(0, 15)}.sqlite`
}

/**
 * Create at most one automatic backup per day and retain exactly the newest
 * three. All deletion targets are validated regular files inside the dedicated
 * backup directory; migration backup expiry targets the exact database path.
 */
export async function maintainRollingBackups(input: {
  database: BackupDatabase
  databasePath: string
  userDataPath: string
  now?: Date
}): Promise<RollingBackupResult> {
  const at = input.now ?? new Date()
  const nowMs = at.getTime()
  const root = join(input.userDataPath, 'backups')
  mkdirSync(root, { recursive: true })

  const listBackups = (): string[] => readdirSync(root)
    .filter((name) => ROLLING_BACKUP_PATTERN.test(name))
    .map((name) => join(root, name))
    .filter((path) => {
      const details = lstatSync(path)
      return details.isFile() && !details.isSymbolicLink() && safeBackupFile(root, path)
    })
    .sort((left, right) => statSync(right).mtimeMs - statSync(left).mtimeMs)

  let backups = listBackups()
  let created: string | undefined
  const newestAge = backups[0] ? nowMs - statSync(backups[0]).mtimeMs : Number.POSITIVE_INFINITY
  if (existsSync(input.databasePath) && newestAge >= ONE_DAY_MS) {
    const destination = join(root, timestampName(at))
    const temporary = join(root, `.rolling-${process.pid}-${nowMs}.tmp`)
    if (!safeBackupFile(root, destination) || !safeBackupFile(root, temporary)) {
      throw new Error('Automatic backup path validation failed.')
    }
    try {
      await input.database.backup(temporary)
      renameSync(temporary, destination)
      utimesSync(destination, at, at)
      created = destination
    } catch (error) {
      if (existsSync(temporary)) {
        const details = lstatSync(temporary)
        if (details.isFile() && !details.isSymbolicLink() && safeBackupFile(root, temporary)) unlinkSync(temporary)
      }
      throw error
    }
    backups = listBackups()
  }

  const removed: string[] = []
  for (const path of backups.slice(3)) {
    const details = lstatSync(path)
    if (!details.isFile() || details.isSymbolicLink() || !safeBackupFile(root, path)) continue
    unlinkSync(path)
    removed.push(path)
  }
  backups = listBackups()

  const migrationBackup = `${input.databasePath}.pre-migration.bak`
  let removedMigrationBackup = false
  if (existsSync(migrationBackup) && resolve(dirname(migrationBackup)) === resolve(dirname(input.databasePath))) {
    const details = lstatSync(migrationBackup)
    if (details.isFile() && !details.isSymbolicLink() && nowMs - details.mtimeMs >= SEVEN_DAYS_MS) {
      unlinkSync(migrationBackup)
      removedMigrationBackup = true
    }
  }

  return { ...(created ? { created } : {}), retained: backups, removed, removedMigrationBackup }
}
