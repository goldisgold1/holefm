import { afterEach, describe, expect, it } from 'vitest'
import { AppDatabase } from '../src/main/database.js'
import { CompanyService } from '../src/main/company-service.js'

const opened: Array<{ database: AppDatabase; company: CompanyService }> = []
afterEach(() => { for (const { database, company } of opened.splice(0)) { company.stop(); database.close() } })

function profile() {
  const database = new AppDatabase(':memory:')
  database.seed('nonexistent-test-doctrine')
  let secret: string | undefined
  const company = new CompanyService(database, 'test', {
    get: () => secret, set: (value) => { secret = value }, clear: () => { secret = undefined }
  }, () => {}, () => {})
  opened.push({ database, company })
  return { database, company }
}

describe('Company Wi-Fi transport', () => {
  it('lets an existing member invite a third PC without the original inviter online', async () => {
    const first = profile()
    const second = profile()
    const third = profile()
    const firstCode = await first.company.createPairingCode()
    await second.company.joinPairing(firstCode.code)
    const pairedUntil = Date.now() + 10_000
    while (!second.company.status().paired && Date.now() < pairedUntil) await new Promise((resolve) => setTimeout(resolve, 100))
    expect(second.company.status().paired).toBe(true)
    first.company.stop()
    const thirdCode = await second.company.createPairingCode()
    await third.company.joinPairing(thirdCode.code)
    const thirdUntil = Date.now() + 10_000
    while (!third.company.status().paired && Date.now() < thirdUntil) await new Promise((resolve) => setTimeout(resolve, 100))
    expect(third.company.status().paired).toBe(true)
    second.company.stop()
    first.database.saveWorkspaceRecord('db_metrics', { id: 'three_person_metric', title: 'Team output', status: 'Active', companyScope: 'company', valueType: 'number' })
    await Promise.all([first.company.openLive(), third.company.openLive()])
    const syncUntil = Date.now() + 12_000
    while (!third.database.getWorkspaceRecord('db_metrics', 'three_person_metric') && Date.now() < syncUntil) await new Promise((resolve) => setTimeout(resolve, 200))
    expect(third.database.getWorkspaceRecord('db_metrics', 'three_person_metric')?.title).toBe('Team output')
  }, 30_000)
  it('pairs two isolated profiles and sends only Company records, then closes on leaving', async () => {
    const first = profile()
    const second = profile()
    first.database.saveWorkspaceRecord('db_metrics', { id: 'team_sales', title: 'Team sales', status: 'Active', valueType: 'number', aggregation: 'sum' })
    first.database.saveWorkspaceRecord('db_metrics', { id: 'personal_sleep', title: 'My sleep', status: 'Active', valueType: 'number', aggregation: 'sum' })
    first.company.share('db_metrics', 'team_sales')
    expect(first.company.resourceState()).toMatchObject({ udp: false, server: false, sockets: 0, timers: 0 })
    const code = await first.company.createPairingCode()
    await second.company.joinPairing(code.code)
    const until = Date.now() + 10_000
    while (!second.database.getWorkspaceRecord('db_metrics', 'team_sales') && Date.now() < until) {
      await new Promise((resolve) => setTimeout(resolve, 200))
    }
    expect(second.database.getWorkspaceRecord('db_metrics', 'team_sales')?.companyScope).toBe('company')
    expect(second.database.getWorkspaceRecord('db_metrics', 'personal_sleep')).toBeUndefined()
    await Promise.all([first.company.openLive(), second.company.openLive()])
    first.database.saveWorkspaceRecord('db_metrics', { id: 'team_sales', title: 'Team sales updated', companyScope: 'company' })
    const liveUntil = Date.now() + 12_000
    while (second.database.getWorkspaceRecord('db_metrics', 'team_sales')?.title !== 'Team sales updated' && Date.now() < liveUntil) {
      await new Promise((resolve) => setTimeout(resolve, 200))
    }
    expect(second.database.getWorkspaceRecord('db_metrics', 'team_sales')?.title).toBe('Team sales updated')
    first.company.stop()
    second.company.stop()
    expect(first.company.resourceState()).toMatchObject({ udp: false, server: false, sockets: 0, timers: 0 })
    expect(second.company.resourceState()).toMatchObject({ udp: false, server: false, sockets: 0, timers: 0 })
  }, 20_000)
})
