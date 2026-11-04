import { existsSync, mkdtempSync, rmSync, utimesSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { maintainRollingBackups } from '../src/main/rolling-backup.js'

const directories: string[] = []

function fixture(): { directory: string; databasePath: string } {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-backup-'))
  directories.push(directory)
  const databasePath = join(directory, 'transcendence-os.sqlite')
  writeFileSync(databasePath, 'live')
  return { directory, databasePath }
}

afterEach(() => {
  for (const directory of directories.splice(0)) rmSync(directory, { recursive: true, force: true })
})

describe('automatic backup retention', () => {
  it('creates daily backups and keeps only the newest three', async () => {
    const { directory, databasePath } = fixture()
    const database = { backup: async (destination: string) => { writeFileSync(destination, 'backup') } }
    for (let day = 1; day <= 4; day += 1) {
      await maintainRollingBackups({ database, databasePath, userDataPath: directory, now: new Date(`2026-08-0${day}T10:00:00.000Z`) })
    }
    const result = await maintainRollingBackups({ database, databasePath, userDataPath: directory, now: new Date('2026-08-04T12:00:00.000Z') })
    expect(result.created).toBeUndefined()
    expect(result.retained).toHaveLength(3)
    expect(result.retained.map((path) => path.split(/[\\/]/).at(-1))).toEqual([
      'transcendence-os-rolling-20260804T100000.sqlite',
      'transcendence-os-rolling-20260803T100000.sqlite',
      'transcendence-os-rolling-20260802T100000.sqlite'
    ])
  })

  it('expires only the exact seven-day migration backup', async () => {
    const { directory, databasePath } = fixture()
    const migration = `${databasePath}.pre-migration.bak`
    writeFileSync(migration, 'migration')
    utimesSync(migration, new Date('2026-08-01T00:00:00.000Z'), new Date('2026-08-01T00:00:00.000Z'))
    const result = await maintainRollingBackups({
      database: { backup: async (destination: string) => { writeFileSync(destination, 'backup') } },
      databasePath,
      userDataPath: directory,
      now: new Date('2026-08-09T00:00:00.000Z')
    })
    expect(result.removedMigrationBackup).toBe(true)
    expect(existsSync(migration)).toBe(false)
  })
})
