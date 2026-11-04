import { _electron as electron, expect, test, type ElectronApplication, type Page } from '@playwright/test'
import { lstatSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs'
import { basename, dirname, join, resolve } from 'node:path'
import { tmpdir } from 'node:os'

type ContrastFailure = {
  selector: string
  text: string
  color: string
  background: string
  contrast: number
}

function removeIsolatedUserData(userData: string): void {
  const temporaryRoot = resolve(tmpdir())
  const target = resolve(userData)
  const details = lstatSync(target)
  if (
    dirname(target) !== temporaryRoot
    || !basename(target).startsWith('transcendence-os-e2e-')
    || !details.isDirectory()
    || details.isSymbolicLink()
  ) {
    throw new Error(`Refusing to remove unexpected E2E directory: ${target}`)
  }
  rmSync(target, { recursive: true, force: false })
}

async function findMainWindow(application: ElectronApplication): Promise<Page> {
  await expect.poll(
    () => application.windows().some((candidate) => candidate.url().includes('index.html') && !candidate.url().includes('#/hud')),
    { timeout: 15_000, message: 'The main TranscendenceOS window should load.' }
  ).toBe(true)
  const window = application.windows().find((candidate) => candidate.url().includes('index.html') && !candidate.url().includes('#/hud'))
  if (!window) throw new Error('The main TranscendenceOS window was not available after it loaded.')
  return window
}

async function findHudWindow(application: ElectronApplication): Promise<Page> {
  await expect.poll(
    () => application.windows().some((candidate) => candidate.url().includes('#/hud')),
    { timeout: 15_000, message: 'The native HUD window should load at #/hud.' }
  ).toBe(true)
  const hud = application.windows().find((candidate) => candidate.url().includes('#/hud'))
  if (!hud) throw new Error('HUD window was not available after it loaded.')
  return hud
}

async function collectLowContrastText(page: Page, rootSelector: string, threshold = 3): Promise<ContrastFailure[]> {
  return page.locator(rootSelector).evaluate((root, minimumContrast) => {
    type Rgba = [number, number, number, number]
    const parseColor = (value: string): Rgba | undefined => {
      const functionBody = value.match(/rgba?\(([^)]+)\)/)?.[1]
      const parts = functionBody?.match(/[\d.]+/g)?.map(Number)
      if (!parts || parts.length < 3) return undefined
      return [parts[0], parts[1], parts[2], parts[3] ?? 1]
    }
    const blend = (front: Rgba, back: Rgba): Rgba => {
      const alpha = front[3] + back[3] * (1 - front[3])
      if (alpha <= 0) return [255, 255, 255, 1]
      return [
        (front[0] * front[3] + back[0] * back[3] * (1 - front[3])) / alpha,
        (front[1] * front[3] + back[1] * back[3] * (1 - front[3])) / alpha,
        (front[2] * front[3] + back[2] * back[3] * (1 - front[3])) / alpha,
        alpha
      ]
    }
    const luminance = ([red, green, blue]: Rgba): number => {
      const channel = (value: number): number => {
        const normalized = value / 255
        return normalized <= .04045 ? normalized / 12.92 : ((normalized + .055) / 1.055) ** 2.4
      }
      return .2126 * channel(red) + .7152 * channel(green) + .0722 * channel(blue)
    }
    const contrast = (foreground: Rgba, background: Rgba): number => {
      const lighter = Math.max(luminance(foreground), luminance(background))
      const darker = Math.min(luminance(foreground), luminance(background))
      return (lighter + .05) / (darker + .05)
    }
    const effectiveBackground = (element: Element): Rgba => {
      const chain: Element[] = []
      let current: Element | null = element
      while (current) {
        chain.unshift(current)
        current = current.parentElement
      }
      let result: Rgba = [255, 248, 250, 1]
      for (const surface of chain) {
        const style = getComputedStyle(surface)
        const background = parseColor(style.backgroundColor)
        if (background && background[3] > 0) result = blend(background, result)
        if (style.backgroundImage !== 'none') {
          const gradientColor = parseColor(style.backgroundImage)
          if (gradientColor) result = blend(gradientColor, result)
        }
      }
      return result
    }
    const selector = (element: Element): string => {
      const id = element.id ? `#${element.id}` : ''
      const classes = [...element.classList].slice(0, 3).map((name) => `.${name}`).join('')
      return `${element.tagName.toLowerCase()}${id}${classes}`
    }
    const candidates = [...root.querySelectorAll<HTMLElement>('h1,h2,h3,h4,p,span,small,strong,b,label,button,a,th,td,time,em,code')]
    return candidates.flatMap((element): ContrastFailure[] => {
      const ownText = [...element.childNodes]
        .filter((node) => node.nodeType === Node.TEXT_NODE)
        .map((node) => node.textContent?.trim() ?? '')
        .filter(Boolean)
        .join(' ')
      if (!ownText || element.closest('[aria-hidden="true"]')) return []
      const bounds = element.getBoundingClientRect()
      const style = getComputedStyle(element)
      if (
        bounds.width < 1
        || bounds.height < 1
        || style.display === 'none'
        || style.visibility === 'hidden'
        || Number(style.opacity) < .45
        || Number.parseFloat(style.fontSize) < 2
      ) return []
      const foreground = parseColor(style.color)
      if (!foreground) return []
      const background = effectiveBackground(element)
      const ratio = contrast(foreground, background)
      const allowed = element.matches(':disabled') ? Math.min(minimumContrast, 2.5) : minimumContrast
      return ratio + .01 >= allowed ? [] : [{
        selector: selector(element),
        text: ownText.slice(0, 90),
        color: style.color,
        background: `rgb(${background.slice(0, 3).map((value) => Math.round(value)).join(', ')})`,
        contrast: Number(ratio.toFixed(2))
      }]
    }).slice(0, 30)
  }, threshold)
}

async function expectThemeReadable(page: Page, rootSelector: string, name: string, threshold = 3): Promise<void> {
  const failures = await collectLowContrastText(page, rootSelector, threshold)
  expect(failures, `${name} contains low-contrast visible text:\n${JSON.stringify(failures, null, 2)}`).toEqual([])
}

test('Light Neko appearance keeps every retained workspace page readable', async () => {
  test.setTimeout(120_000)
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-e2e-'))
  const screenshotDirectory = resolve('output', 'playwright')
  mkdirSync(screenshotDirectory, { recursive: true })
  const application = await electron.launch({
    args: ['.'],
    env: {
      ...process.env,
      NODE_ENV: 'test',
      TRANSCENDENCE_USER_DATA: userData
    }
  })

  try {
    await application.firstWindow()
    const window = await findMainWindow(application)
    await window.evaluate(() => {
      localStorage.setItem('transcendence-scheme', 'light')
      localStorage.setItem('transcendence-wallpaper', 'neko')
    })
    await window.reload()
    await expect(window.locator('html')).toHaveAttribute('data-scheme', 'light', { timeout: 15_000 })
    await expect(window.locator('html')).toHaveAttribute('data-wallpaper', 'neko')

    const routes = [
      { name: 'dashboard', hash: '#/', ready: '.dash h1' },
      { name: 'goals', hash: '#/database/db_goals', ready: '.dbx-head h1' },
      { name: 'input-goals', hash: '#/database/db_input_goals', ready: '.dbx-head h1' },
      { name: 'metrics', hash: '#/metrics', ready: '.page-header h1' },
      { name: 'floors', hash: '#/floors', ready: '.page-header h1' },
      { name: 'identity', hash: '#/identity', ready: '.page-header h1' },
      { name: 'resistance', hash: '#/resistance', ready: '.page-header h1' },
      { name: 'drive-vacuum', hash: '#/drive', ready: '.page-header h1' },
      { name: 'fitness', hash: '#/fitness', ready: '.page-header h1' },
      { name: 'performance', hash: '#/performance', ready: '.performance-hero h1' },
      { name: 'leveling-level', hash: '#/leveling', ready: '.leveling-tabs' },
      { name: 'settings', hash: '#/settings', ready: '#appearance h2' },
      { name: 'time-tracking', hash: '#/time', ready: '.tt-page-header h1' },
      { name: 'calendar', hash: '#/calendar', ready: '.native-calendar' }
    ] as const

    for (const route of routes) {
      await window.evaluate((hash) => { window.location.hash = hash }, route.hash)
      await expect(window.locator(route.ready).filter({ visible: true }).first(), `${route.name} should render`).toBeVisible({ timeout: 15_000 })
      await expect(window.locator('html')).toHaveAttribute('data-scheme', 'light')
      await expectThemeReadable(window, '.content', route.name)
      await window.screenshot({ path: join(screenshotDirectory, `neko-${route.name}.png`) })
    }

    await window.evaluate(() => { window.location.hash = '#/leveling' })
    const levelingTabs = window.getByRole('navigation', { name: 'Leveling sections' })
    for (const tab of ['Earn', 'Rewards'] as const) {
      await levelingTabs.getByRole('button', { name: tab, exact: true }).click()
      await expectThemeReadable(window, '.content', `leveling-${tab.toLowerCase()}`)
      await window.screenshot({ path: join(screenshotDirectory, `neko-leveling-${tab.toLowerCase()}.png`) })
    }
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})

test('Light Neko appearance keeps all four HUD modes and progression rail readable', async () => {
  test.setTimeout(90_000)
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-e2e-'))
  const screenshotDirectory = resolve('output', 'playwright')
  mkdirSync(screenshotDirectory, { recursive: true })
  const application = await electron.launch({
    args: ['.'],
    env: {
      ...process.env,
      NODE_ENV: 'test',
      TRANSCENDENCE_USER_DATA: userData
    }
  })

  try {
    await application.firstWindow()
    const hud = await findHudWindow(application)
    await hud.evaluate(() => {
      localStorage.setItem('transcendence-scheme', 'light')
      localStorage.setItem('transcendence-wallpaper', 'neko')
    })
    await hud.reload()
    await expect(hud.locator('.focus-hud')).toHaveAttribute('data-ui-theme', 'light', { timeout: 15_000 })

    for (const mode of ['compact', 'goals', 'kpis', 'expanded'] as const) {
      await hud.evaluate((nextMode) => window.transcendence.hud.setPreferences({
        mode: nextMode,
        showProgressionRail: true,
        windowScale: 1,
        fontScale: 1
      }), mode)
      await expect(hud.locator(`.focus-hud--${mode === 'compact' || mode === 'expanded' ? mode : `glance.focus-hud--${mode}`}`)).toBeVisible({ timeout: 15_000 })
      await expect(hud.locator('.hud-progression-rail')).toBeVisible()
      await expectThemeReadable(hud, '.focus-hud', `HUD ${mode}`, 2.8)
      await hud.screenshot({ path: join(screenshotDirectory, `neko-hud-${mode}.png`) })
    }

    await hud.evaluate(() => window.transcendence.hud.setPreferences({ mode: 'expanded', showProgressionRail: true }))
    const tabs = hud.getByRole('navigation', { name: 'HUD views' })
    for (const tab of ['Overview', 'Tracker', 'Settings'] as const) {
      await tabs.getByRole('button', { name: new RegExp(`^${tab}`) }).click()
      await expectThemeReadable(hud, '.focus-hud', `HUD expanded ${tab.toLowerCase()}`, 2.8)
      await hud.screenshot({ path: join(screenshotDirectory, `neko-hud-expanded-${tab.toLowerCase()}.png`) })
    }
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})
