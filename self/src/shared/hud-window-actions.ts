type HudWindowHost = {
  transcendence: {
    runtime: { kind: string }
    focus: { showMap(): unknown; hideMap(): unknown; hideHud(): unknown }
  }
  holefmShell?: unknown
  open(url: string, name: string, features: string): unknown
  close(): void
  opener?: unknown
  location: { hash: string }
}

function host(): HudWindowHost { return window as unknown as HudWindowHost }

// Self uses HTTP inside hole.fm, but its windows belong to the desktop bridge.
// That shell deliberately rejects browser popups.
function hasDesktopWindows(browser: HudWindowHost): boolean {
  return browser.transcendence.runtime.kind !== 'web' || Boolean(browser.holefmShell)
}

export function openHudWarMap(): void {
  const browser = host()
  if (hasDesktopWindows(browser)) {
    void browser.transcendence.focus.showMap()
    return
  }
  const popup = browser.open('#/hud-map', 'transcendence-map', 'popup,width=1100,height=760')
  if (!popup) browser.location.hash = '#/hud-map'
}

export function hideHudSurface(): void {
  const browser = host()
  if (hasDesktopWindows(browser)) void browser.transcendence.focus.hideHud()
  else browser.close()
}

export function closeHudWarMap(): void {
  const browser = host()
  if (hasDesktopWindows(browser)) void browser.transcendence.focus.hideMap()
  else if (browser.opener) browser.close()
  else browser.location.hash = '#/hud'
}
