import { create } from 'zustand'

export type AppScheme = 'system' | 'light' | 'dark'
export type AppWallpaper = 'buzz' | 'blossom' | 'lagoon' | 'sunset' | 'aurora' | 'graphite' | 'neko'
export type GodModeTheme = 'flame' | 'cat'
export type AppDensity = 'compact' | 'comfortable' | 'spacious'
export type AppMotion = 'full' | 'reduced'

export const WALLPAPERS: Array<{ id: AppWallpaper; name: string; light: [string, string]; dark: [string, string] }> = [
  { id: 'buzz', name: 'Buzz', light: ['#e6e6b6', '#c4d0da'], dark: ['#4a4616', '#0a1423'] },
  { id: 'blossom', name: 'Blossom', light: ['#f8d7e6', '#dcd1f3'], dark: ['#4f1a3d', '#120b24'] },
  { id: 'lagoon', name: 'Lagoon', light: ['#cfeee6', '#c4d3ec'], dark: ['#0f4245', '#0a1428'] },
  { id: 'sunset', name: 'Sunset', light: ['#fbdcc3', '#f1c6d2'], dark: ['#50271a', '#1c0c1f'] },
  { id: 'aurora', name: 'Aurora', light: ['#d7f0d9', '#d0d7f5'], dark: ['#173e2b', '#11143a'] },
  { id: 'graphite', name: 'Graphite', light: ['#ebebe8', '#cfd2d7'], dark: ['#2c2c2f', '#0d0d10'] },
  { id: 'neko', name: 'Neko', light: ['#ffe4ee', '#ead9f2'], dark: ['#4a2338', '#160d1f'] }
]

const SCHEME_KEY = 'transcendence-scheme'
const WALLPAPER_KEY = 'transcendence-wallpaper'
const LEGACY_THEME_KEY = 'transcendence-theme'

function read(key: string): string | null {
  try { return localStorage.getItem(key) } catch { return null }
}

function write(key: string, value: string): void {
  try { localStorage.setItem(key, value) } catch { /* Private mode: the choice lasts for this tab. */ }
}

/** Earlier versions had six named themes; carry each person's choice into scheme + background. */
function initialAppearance(): { scheme: AppScheme; wallpaper: AppWallpaper } {
  const scheme = read(SCHEME_KEY)
  const wallpaper = read(WALLPAPER_KEY)
  if (scheme || wallpaper) {
    return {
      scheme: scheme === 'light' || scheme === 'dark' || scheme === 'system' ? scheme : 'system',
      wallpaper: WALLPAPERS.some((item) => item.id === wallpaper) ? wallpaper as AppWallpaper : 'buzz'
    }
  }
  const legacy = read(LEGACY_THEME_KEY)
  if (legacy === 'cat') return { scheme: 'light', wallpaper: 'neko' }
  if (legacy === 'obsidian') return { scheme: 'dark', wallpaper: 'graphite' }
  if (legacy) return { scheme: 'dark', wallpaper: 'buzz' }
  return { scheme: 'system', wallpaper: 'buzz' }
}

const darkQuery = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : undefined

export function resolveScheme(scheme: AppScheme): 'light' | 'dark' {
  if (scheme === 'system') return darkQuery?.matches ? 'dark' : 'light'
  return scheme
}

type UiState = {
  sidebarCollapsed: boolean
  drawerOpen: boolean
  attackMode: boolean
  commandOpen: boolean
  scheme: AppScheme
  wallpaper: AppWallpaper
  godModeTheme: GodModeTheme
  density: AppDensity
  motion: AppMotion
  toggleSidebar: () => void
  setDrawerOpen: (value: boolean) => void
  setAttackMode: (value: boolean) => void
  setCommandOpen: (value: boolean) => void
  setScheme: (value: AppScheme) => void
  setWallpaper: (value: AppWallpaper) => void
  setGodModeTheme: (value: GodModeTheme) => void
  setDensity: (value: AppDensity) => void
  setMotion: (value: AppMotion) => void
}

const appearance = initialAppearance()

export const useUiStore = create<UiState>((set) => ({
  sidebarCollapsed: read('transcendence-sidebar-collapsed') === '1',
  drawerOpen: false,
  attackMode: false,
  commandOpen: false,
  scheme: appearance.scheme,
  wallpaper: appearance.wallpaper,
  godModeTheme: (read('transcendence-god-mode-theme') as GodModeTheme | null) ?? 'flame',
  density: (read('transcendence-density') as AppDensity | null) ?? 'comfortable',
  motion: (read('transcendence-motion') as AppMotion | null) ?? 'full',
  toggleSidebar: () => set((state) => {
    write('transcendence-sidebar-collapsed', state.sidebarCollapsed ? '0' : '1')
    return { sidebarCollapsed: !state.sidebarCollapsed }
  }),
  setDrawerOpen: (drawerOpen) => set({ drawerOpen }),
  setAttackMode: (attackMode) => set({ attackMode }),
  setCommandOpen: (commandOpen) => set({ commandOpen }),
  setScheme: (scheme) => {
    write(SCHEME_KEY, scheme)
    set({ scheme })
  },
  setWallpaper: (wallpaper) => {
    write(WALLPAPER_KEY, wallpaper)
    set({ wallpaper })
  },
  setGodModeTheme: (godModeTheme) => {
    write('transcendence-god-mode-theme', godModeTheme)
    set({ godModeTheme })
  },
  setDensity: (density) => {
    write('transcendence-density', density)
    set({ density })
  },
  setMotion: (motion) => {
    write('transcendence-motion', motion)
    set({ motion })
  }
}))

/** Mirrors the appearance choices onto <html> and keeps every window (main, HUD, map) in step. */
export function installAppearance(): void {
  const apply = (): void => {
    const { scheme, wallpaper, density, motion } = useUiStore.getState()
    const root = document.documentElement
    root.dataset.scheme = resolveScheme(scheme)
    root.dataset.wallpaper = wallpaper
    root.dataset.density = density
    root.dataset.motion = motion
    const colors = WALLPAPERS.find((item) => item.id === wallpaper) ?? WALLPAPERS[0]!
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', colors[resolveScheme(scheme)][0])
    // Desktop window buttons sit on the gradient: match their glyphs to the theme.
    void window.transcendenceShell?.setTitleBar(resolveScheme(scheme) === 'dark' ? '#e1e4e8' : '#24292e').catch(() => undefined)
  }
  apply()
  useUiStore.subscribe(apply)
  darkQuery?.addEventListener('change', apply)
  window.addEventListener('storage', (event) => {
    if (event.key === SCHEME_KEY && (event.newValue === 'light' || event.newValue === 'dark' || event.newValue === 'system')) useUiStore.setState({ scheme: event.newValue })
    if (event.key === WALLPAPER_KEY && WALLPAPERS.some((item) => item.id === event.newValue)) useUiStore.setState({ wallpaper: event.newValue as AppWallpaper })
  })
}
