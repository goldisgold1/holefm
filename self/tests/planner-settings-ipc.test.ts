import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { AppDatabase } from '../src/main/database.js'
import type { BrowserManager } from '../src/main/browser-manager.js'
import { PLANNING_YEAR_START_DATE_SETTING } from '../src/shared/planning-period.js'
import { EXECUTION_WEEK_ANCHOR_SETTING } from '../src/shared/dates.js'

const mock = vi.hoisted(() => ({
  handlers: new Map<string, (...args: any[]) => unknown>(),
  sendPage: vi.fn(), sendMap: vi.fn(), sendClosed: vi.fn()
}))
vi.mock('electron', () => ({
  app: {}, dialog: {}, safeStorage: {},
  ipcMain: { handle: (name: string, handler: (...args: any[]) => unknown) => mock.handlers.set(name, handler) },
  BrowserWindow: { getAllWindows: () => [
    { isDestroyed: () => false, webContents: { send: mock.sendPage } },
    { isDestroyed: () => false, webContents: { send: mock.sendMap } },
    { isDestroyed: () => true, webContents: { send: mock.sendClosed } }
  ] }
}))
vi.mock('../src/main/integrations.js', () => ({ estimateMeal: vi.fn(), extractPdfText: vi.fn(), runCoach: vi.fn() }))
vi.mock('../src/main/notion.js', () => ({ NotionIntegration: class {} }))
import { registerIpc } from '../src/main/ipc.js'
import { createElectronPlatform } from '../src/main/electron-platform.js'

describe('shared War Map settings refresh', () => {
  const database = { getSetting: vi.fn(() => '2026-09-28'), setSetting: vi.fn(), setExecutionWeekAnchor: vi.fn() }
  beforeEach(() => {
    vi.clearAllMocks()
    mock.handlers.clear()
    registerIpc(createElectronPlatform(), database as unknown as AppDatabase, {} as BrowserManager)
  })

  it.each([
    [PLANNING_YEAR_START_DATE_SETTING, '09-28'],
    ['planning_year_start_month_v1', '9'],
    ['calendar_task_import_from_v1', '2026-09-28']
  ])('refreshes page and HUD Map for %s, not closed windows', (key, value) => {
    mock.handlers.get('settings:set')!({}, key, value)
    expect(database.setSetting).toHaveBeenCalledWith(key, value)
    expect(mock.sendPage).toHaveBeenCalledExactlyOnceWith('planning:changed')
    expect(mock.sendMap).toHaveBeenCalledExactlyOnceWith('planning:changed')
    expect(mock.sendClosed).not.toHaveBeenCalled()
  })

  it('refreshes both weekly views when the execution-week anchor changes', () => {
    mock.handlers.get('settings:set')!({}, EXECUTION_WEEK_ANCHOR_SETTING, '2026-09-28')
    expect(database.setExecutionWeekAnchor).toHaveBeenCalledWith('2026-09-28')
    expect(mock.sendPage).toHaveBeenCalledExactlyOnceWith('planning:changed')
    expect(mock.sendMap).toHaveBeenCalledExactlyOnceWith('planning:changed')
  })

  it('does not refresh planners for unrelated settings', () => {
    mock.handlers.get('settings:set')!({}, 'unrelated_setting', 'value')
    expect(database.setSetting).toHaveBeenCalledWith('unrelated_setting', 'value')
    expect(mock.sendPage).not.toHaveBeenCalled()
    expect(mock.sendMap).not.toHaveBeenCalled()
  })

  it('rejects invalid import dates without saving or refreshing either window', () => {
    expect(() => mock.handlers.get('settings:set')!({}, 'calendar_task_import_from_v1', 'bad date')).toThrow('Choose a valid Calendar import start date.')
    expect(database.setSetting).not.toHaveBeenCalled()
    expect(mock.sendPage).not.toHaveBeenCalled()
    expect(mock.sendMap).not.toHaveBeenCalled()
  })
})
