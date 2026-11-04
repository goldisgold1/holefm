import { EventEmitter } from 'node:events'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { PassThrough } from 'node:stream'
import { describe, expect, it, vi } from 'vitest'
import {
  WindowsActivityWatcher,
  normalizeActivityBrowserUrl,
  normalizeActivitySiteHost,
  parseActivityWatcherSample,
  type ActivityWatcherChildProcess,
  type ActivityWatcherClock,
  type ActivityWatcherSpawn
} from '../src/main/activity-watcher.js'

class FakeChild extends EventEmitter implements ActivityWatcherChildProcess {
  readonly stdout = new PassThrough()
  readonly stderr = new PassThrough()
  readonly kill = vi.fn(() => true)
}

class FakeClock implements ActivityWatcherClock {
  private nextId = 1
  readonly timers = new Map<number, { callback: () => void; delayMs: number }>()

  setTimeout(callback: () => void, delayMs: number): number {
    const id = this.nextId
    this.nextId += 1
    this.timers.set(id, { callback, delayMs })
    return id
  }

  clearTimeout(handle: unknown): void {
    this.timers.delete(Number(handle))
  }

  runNext(): void {
    const entry = [...this.timers.entries()].sort((left, right) => left[0] - right[0])[0]
    if (!entry) throw new Error('No pending timer')
    this.timers.delete(entry[0])
    entry[1].callback()
  }
}

function createSpawn(children: FakeChild[]): ActivityWatcherSpawn {
  return vi.fn(() => {
    const child = new FakeChild()
    children.push(child)
    return child
  })
}

describe('WindowsActivityWatcher', () => {
  it('is opt-in and launches one hidden persistent PowerShell helper with an argument array', () => {
    const children: FakeChild[] = []
    const spawnProcess = createSpawn(children)
    const watcher = new WindowsActivityWatcher({
      platform: 'win32',
      scriptPath: 'C:\\Program Files\\Transcendence OS\\activity-watcher.ps1',
      scriptExists: () => true,
      powershellExecutable: 'powershell.exe',
      intervalMs: 1_500,
      spawnProcess
    })

    expect(spawnProcess).not.toHaveBeenCalled()
    expect(watcher.isStarted).toBe(false)

    watcher.start()
    watcher.start()

    expect(watcher.isStarted).toBe(true)
    expect(spawnProcess).toHaveBeenCalledTimes(1)
    expect(spawnProcess).toHaveBeenCalledWith(
      'powershell.exe',
      [
        '-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
        '-File', 'C:\\Program Files\\Transcendence OS\\activity-watcher.ps1',
        '-IntervalMilliseconds', '1500'
      ],
      { windowsHide: true, shell: false, stdio: ['ignore', 'pipe', 'pipe'] }
    )

    watcher.stop()
    expect(children[0]?.kill).toHaveBeenCalledTimes(1)
    expect(watcher.isStarted).toBe(false)
  })

  it('streams valid partial lines, normalizes browser hosts, and tolerates malformed output', () => {
    const children: FakeChild[] = []
    const diagnostics: string[] = []
    const samples: unknown[] = []
    const watcher = new WindowsActivityWatcher({
      platform: 'win32',
      scriptPath: 'helper.ps1',
      scriptExists: () => true,
      spawnProcess: createSpawn(children)
    })
    watcher.onSample((sample) => samples.push(sample))
    watcher.onDiagnostic((diagnostic) => diagnostics.push(diagnostic.type))
    watcher.start()

    children[0]?.stdout.write('not json\n{"capturedAt":"2026-08-21T07:00:00+07:00","app":"C:\\\\Apps\\\\chrome.exe","processId":4321,')
    children[0]?.stdout.write('"siteHost":"WWW.Example.COM","url":"HTTPS://WWW.Example.COM:443/private?q=secret#work","windowTitle":"  Example\\npage  "}\r\n')
    children[0]?.stdout.write('{"capturedAt":"nope","app":"code.exe"}\n')

    expect(samples).toEqual([{
      capturedAt: '2026-08-21T00:00:00.000Z',
      app: 'chrome.exe',
      processId: 4321,
      siteHost: 'www.example.com',
      url: 'https://www.example.com/private?q=secret#work',
      windowTitle: 'Example page'
    }])
    expect(diagnostics).toEqual(['malformed-sample', 'malformed-sample'])

    watcher.stop()
  })

  it('backs off after unexpected exits, resets after a valid sample, and never restarts after stop', () => {
    const children: FakeChild[] = []
    const clock = new FakeClock()
    const watcher = new WindowsActivityWatcher({
      platform: 'win32',
      scriptPath: 'helper.ps1',
      scriptExists: () => true,
      spawnProcess: createSpawn(children),
      restartDelayMs: 100,
      maxRestartDelayMs: 1_000,
      clock
    })

    watcher.start()
    children[0]?.emit('exit', 1, null)
    expect([...clock.timers.values()].map((timer) => timer.delayMs)).toEqual([100])
    clock.runNext()

    children[1]?.emit('exit', 1, null)
    expect([...clock.timers.values()].map((timer) => timer.delayMs)).toEqual([200])
    clock.runNext()

    children[2]?.stdout.write('{"capturedAt":"2026-08-21T00:00:00Z","app":"code.exe"}\n')
    children[2]?.emit('exit', 1, null)
    expect([...clock.timers.values()].map((timer) => timer.delayMs)).toEqual([100])

    watcher.stop()
    expect(clock.timers.size).toBe(0)
    expect(children).toHaveLength(3)
  })

  it('rejects unsupported platforms and missing helpers without entering a started state', () => {
    const unsupported = new WindowsActivityWatcher({ platform: 'linux', scriptExists: () => true })
    expect(() => unsupported.start()).toThrow(/only on Windows/)
    expect(unsupported.isStarted).toBe(false)

    const missing = new WindowsActivityWatcher({ platform: 'win32', scriptPath: 'missing.ps1', scriptExists: () => false })
    expect(() => missing.start()).toThrow(/helper not found/)
    expect(missing.isStarted).toBe(false)
  })
})

describe('activity watcher sample privacy boundary', () => {
  it('returns only a hostname and never accepts site data for a non-browser app', () => {
    expect(normalizeActivitySiteHost('https://User:secret@example.com/private')).toBe('example.com')
    expect(normalizeActivitySiteHost('HTTPS://Sub.Example.com:8443/private?q=secret')).toBe('sub.example.com')
    expect(normalizeActivitySiteHost('chrome://settings')).toBeUndefined()
    expect(normalizeActivityBrowserUrl('Sub.Example.com:8443/private?q=secret#focus')).toEqual({
      siteHost: 'sub.example.com',
      url: 'https://sub.example.com:8443/private?q=secret#focus'
    })

    expect(parseActivityWatcherSample(JSON.stringify({
      capturedAt: '2026-08-21T00:00:00Z',
      app: 'code.exe',
      siteHost: 'private.example.com/path',
      url: 'https://private.example.com/path?q=secret'
    }))).toEqual({
      capturedAt: '2026-08-21T00:00:00.000Z',
      app: 'code.exe'
    })
  })

  it('accepts only a valid Win32 process ID', () => {
    expect(parseActivityWatcherSample(JSON.stringify({
      capturedAt: '2026-08-21T00:00:00Z',
      app: 'code.exe',
      processId: 1234
    }))).toMatchObject({ processId: 1234 })
    expect(parseActivityWatcherSample(JSON.stringify({
      capturedAt: '2026-08-21T00:00:00Z',
      app: 'code.exe',
      processId: -1
    }))).not.toHaveProperty('processId')
  })

  it('uses foreground-window and UI Automation APIs but contains no keyboard or screen capture API', () => {
    const script = readFileSync(resolve('resources', 'activity-watcher.ps1'), 'utf8')
    expect(script).toContain('GetForegroundWindow')
    expect(script).toContain('System.Windows.Automation')
    expect(script).not.toMatch(/GetAsyncKeyState|SetWindowsHookEx|ReadKey|keylogger|BitBlt|CopyFromScreen/i)
  })
})
