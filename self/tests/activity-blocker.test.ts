import { describe, expect, it, vi } from 'vitest'
import {
  WindowsActivityBlocker,
  type ActivityBlockerRun
} from '../src/main/activity-blocker.js'

describe('WindowsActivityBlocker', () => {
  it('closes a detected browser site as a tab using a validated PID and executable', async () => {
    const runMock = vi.fn<ActivityBlockerRun>(() => ({ status: 0 }))
    const runProcess = runMock as ActivityBlockerRun
    const blocker = new WindowsActivityBlocker({
      platform: 'win32',
      scriptPath: 'C:\\Program Files\\TranscendenceOS\\close-blocked-activity.ps1',
      scriptExists: () => true,
      runProcess,
      ownProcessId: 99
    })

    await expect(blocker.close({
      app: 'chrome.exe',
      processId: 4321,
      siteHost: 'youtube.com',
      url: 'https://youtube.com/watch?v=test'
    })).resolves.toBe('browser-tab')
    expect(runMock).toHaveBeenCalledWith(
      'powershell.exe',
      expect.arrayContaining([
        '-File', 'C:\\Program Files\\TranscendenceOS\\close-blocked-activity.ps1',
        '-TargetProcessId', '4321',
        '-ExpectedApp', 'chrome.exe',
        '-CloseBrowserTab'
      ]),
      { windowsHide: true, shell: false, stdio: 'ignore', timeout: 2_000 }
    )
  })

  it('requests a graceful window close for a blocked desktop app', async () => {
    const runMock = vi.fn<ActivityBlockerRun>(() => ({ status: 0 }))
    const runProcess = runMock as ActivityBlockerRun
    const blocker = new WindowsActivityBlocker({
      platform: 'win32',
      scriptPath: 'blocker.ps1',
      scriptExists: () => true,
      runProcess,
      ownProcessId: 99
    })

    await expect(blocker.close({ app: 'Discord.exe', processId: 8765 })).resolves.toBe('app-window')
    expect(runMock.mock.calls[0]?.[1]).not.toContain('-CloseBrowserTab')
  })

  it('closes only the current browser tab when a title rule classified the page without a URL', async () => {
    const runProcess = vi.fn<ActivityBlockerRun>(() => ({ status: 0 }))
    const blocker = new WindowsActivityBlocker({
      platform: 'win32',
      scriptPath: 'blocker.ps1',
      scriptExists: () => true,
      runProcess,
      ownProcessId: 99
    })

    await expect(blocker.close({ app: 'chrome.exe', processId: 4321 })).resolves.toBe('browser-tab')
    expect(vi.mocked(runProcess).mock.calls[0]?.[1]).toContain('-CloseBrowserTab')
  })

  it('refuses stale or unsafe targets before running a close helper', async () => {
    const runMock = vi.fn<ActivityBlockerRun>(() => ({ status: 0 }))
    const runProcess = runMock as ActivityBlockerRun
    const blocker = new WindowsActivityBlocker({
      platform: 'win32',
      scriptPath: 'blocker.ps1',
      scriptExists: () => true,
      runProcess,
      ownProcessId: 99
    })

    await expect(blocker.close({ app: 'chrome.exe' })).resolves.toBeUndefined()
    await expect(blocker.close({ app: 'C:\\Windows\\System32\\cmd.exe', processId: 100 })).resolves.toBeUndefined()
    await expect(blocker.close({ app: 'TranscendenceOS.exe', processId: 100 })).resolves.toBeUndefined()
    await expect(blocker.close({ app: 'aw-qt.exe', processId: 101 })).resolves.toBeUndefined()
    await expect(blocker.close({ app: 'aw-watcher-window.exe', processId: 102 })).resolves.toBeUndefined()
    await expect(blocker.close({ app: 'electron.exe', processId: 99 })).resolves.toBeUndefined()
    expect(runMock).not.toHaveBeenCalled()
  })

  it('does not report a close when the helper rejects a stale foreground target', async () => {
    const runProcess = vi.fn<ActivityBlockerRun>(() => ({ status: 3 }))
    const blocker = new WindowsActivityBlocker({
      platform: 'win32',
      scriptPath: 'blocker.ps1',
      scriptExists: () => true,
      runProcess,
      ownProcessId: 99
    })

    await expect(blocker.close({ app: 'chrome.exe', processId: 4321, siteHost: 'youtube.com' })).resolves.toBeUndefined()
  })
})
