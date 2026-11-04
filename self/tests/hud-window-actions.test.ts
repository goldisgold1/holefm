import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { closeHudWarMap, hideHudSurface, openHudWarMap } from '../src/shared/hud-window-actions.js'

const showMap = vi.fn(), hideMap = vi.fn(), hideHud = vi.fn()
const open = vi.fn(), close = vi.fn()
let browser: { transcendence: { runtime: { kind: string }; focus: { showMap: typeof showMap; hideMap: typeof hideMap; hideHud: typeof hideHud } }; holefmShell?: unknown; open: typeof open; close: typeof close; opener: unknown; location: { hash: string } }

beforeEach(() => {
  vi.clearAllMocks()
  open.mockReturnValue({})
  browser = { transcendence: { runtime: { kind: 'web' }, focus: { showMap, hideMap, hideHud } }, open, close, opener: null, location: { hash: '#/hud' } }
  vi.stubGlobal('window', browser)
})
afterEach(() => vi.unstubAllGlobals())

describe('HUD window actions', () => {
  it('opens and closes the native War Map through hole.fm even though Self reports a web runtime', () => {
    browser.holefmShell = {}
    openHudWarMap()
    closeHudWarMap()
    hideHudSurface()
    expect(showMap).toHaveBeenCalledOnce()
    expect(hideMap).toHaveBeenCalledOnce()
    expect(hideHud).toHaveBeenCalledOnce()
    expect(open).not.toHaveBeenCalled()
    expect(close).not.toHaveBeenCalled()
  })

  it('keeps the standalone Electron window actions', () => {
    browser.transcendence.runtime.kind = 'desktop'
    openHudWarMap()
    closeHudWarMap()
    hideHudSurface()
    expect(showMap).toHaveBeenCalledOnce()
    expect(hideMap).toHaveBeenCalledOnce()
    expect(hideHud).toHaveBeenCalledOnce()
    expect(open).not.toHaveBeenCalled()
  })

  it('opens a popup in a regular browser', () => {
    openHudWarMap()
    expect(open).toHaveBeenCalledWith('#/hud-map', 'transcendence-map', 'popup,width=1100,height=760')
    expect(showMap).not.toHaveBeenCalled()
    expect(browser.location.hash).toBe('#/hud')
  })

  it('still reaches War Map when the browser blocks popups', () => {
    open.mockReturnValue(null)
    openHudWarMap()
    expect(browser.location.hash).toBe('#/hud-map')
    closeHudWarMap()
    expect(browser.location.hash).toBe('#/hud')
  })

  it('closes browser popups without invoking native window actions', () => {
    browser.opener = {}
    closeHudWarMap()
    hideHudSurface()
    expect(close).toHaveBeenCalledTimes(2)
    expect(hideMap).not.toHaveBeenCalled()
    expect(hideHud).not.toHaveBeenCalled()
  })
})
