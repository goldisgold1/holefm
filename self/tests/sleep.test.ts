import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { HudService } from '../src/main/hud-service.js'

const directories: string[] = []

function setup(): AppDatabase {
  const directory = mkdtempSync(join(tmpdir(), 'transcendence-sleep-'))
  directories.push(directory)
  const database = new AppDatabase(join(directory, 'test.sqlite'))
  database.seed(join(directory, 'missing-doctrine'))
  return database
}

afterEach(() => {
  for (const directory of directories.splice(0)) rmSync(directory, { recursive: true, force: true })
})

describe('Sleep tracker', () => {
  it('calculates overnight sleep and updates the canonical Sleep KPI without duplicates', () => {
    const database = setup()
    const first = database.saveSleepLog({
      date: '2026-09-09',
      bedtime: '2026-09-08T20:00:00+07:00',
      wakeTime: '2026-09-09T04:00:00+07:00',
      awakeMinutes: 30,
      sleepScore: 86,
      remMinutes: 100,
      deepMinutes: 80,
      awakenings: 2,
      notes: 'Cool room'
    })

    expect(first.current).toMatchObject({ timeInBedMinutes: 480, sleepMinutes: 450, awakeMinutes: 30, sleepScore: 86 })
    expect(database.list('observations').find((item) => item.metricId === 'sleep_hours' && item.date === '2026-09-09')).toMatchObject({ numericValue: 7.5, source: 'sleep_tracker' })

    database.saveSleepLog({
      date: '2026-09-09',
      bedtime: '2026-09-08T20:00:00+07:00',
      wakeTime: '2026-09-09T04:30:00+07:00',
      awakeMinutes: 30,
      sleepScore: 90,
      remMinutes: 105,
      deepMinutes: 85
    })
    expect(database.getSleepOverview('2026-09-09').current).toMatchObject({ sleepMinutes: 480, sleepScore: 90 })
    expect(database.list('observations').filter((item) => item.metricId === 'sleep_hours' && item.date === '2026-09-09')).toHaveLength(1)
    database.close()
  })

  it('shows sleep in the HUD snapshot and removes only its linked tracker observation', () => {
    const database = setup()
    const overview = database.saveSleepLog({
      date: '2026-09-09',
      bedtime: '2026-09-08T22:00:00+07:00',
      wakeTime: '2026-09-09T06:00:00+07:00',
      sleepScore: 82,
      remMinutes: 90,
      deepMinutes: 75
    })
    const hud = new HudService(database, { now: () => new Date('2026-09-08T23:00:00.000Z') })
    expect(hud.getSnapshot().sleep.current).toMatchObject({ date: '2026-09-09', sleepMinutes: 480, sleepScore: 82 })

    database.removeSleepLog(overview.current!.id)
    expect(database.getSleepOverview('2026-09-09').current).toBeNull()
    expect(database.list('observations').find((item) => item.source === 'sleep_tracker')).toBeUndefined()
    database.close()
  })

  it('rejects impossible sleep stage totals', () => {
    const database = setup()
    expect(() => database.saveSleepLog({
      date: '2026-09-09',
      bedtime: '2026-09-08T23:00:00+07:00',
      wakeTime: '2026-09-09T05:00:00+07:00',
      remMinutes: 240,
      deepMinutes: 180
    })).toThrow('cannot exceed total sleep')
    database.close()
  })
})
