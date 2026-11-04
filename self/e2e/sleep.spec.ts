import { _electron as electron, expect, test, type ElectronApplication, type Page } from '@playwright/test'
import { lstatSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'

function removeProfile(path: string): void {
  const target = resolve(path)
  const details = lstatSync(target)
  if (dirname(target) !== resolve(tmpdir()) || !basename(target).startsWith('transcendence-sleep-e2e-') || !details.isDirectory() || details.isSymbolicLink()) {
    throw new Error(`Refusing to remove unexpected E2E profile: ${target}`)
  }
  rmSync(target, { recursive: true, force: false })
}

async function mainWindow(application: ElectronApplication): Promise<Page> {
  await application.firstWindow()
  await expect.poll(() => application.windows().some((candidate) => candidate.url().includes('index.html') && !candidate.url().includes('#/hud')), { timeout: 20_000 }).toBe(true)
  const page = application.windows().find((candidate) => candidate.url().includes('index.html') && !candidate.url().includes('#/hud'))
  if (!page) throw new Error('Main window did not load.')
  return page
}

async function hudWindow(application: ElectronApplication): Promise<Page> {
  await expect.poll(() => application.windows().some((candidate) => candidate.url().includes('#/hud')), { timeout: 15_000 }).toBe(true)
  const page = application.windows().find((candidate) => candidate.url().includes('#/hud'))
  if (!page) throw new Error('HUD window did not load.')
  return page
}

test('logs sleep inside the expanded HUD Fitness tracker and shows it on the Sleep page', async () => {
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-sleep-e2e-'))
  const application = await electron.launch({ args: ['.'], env: { ...process.env, NODE_ENV: 'test', TRANSCENDENCE_USER_DATA: userData } })
  try {
    const page = await mainWindow(application)
    const hud = await hudWindow(application)
    await hud.getByRole('button', { name: 'Expand HUD' }).click()
    await hud.getByRole('navigation', { name: 'HUD views' }).getByRole('button', { name: /Tracker/ }).click()
    const sleep = hud.locator('.hud-fitness-sleep')
    await expect(sleep).toContainText('Sleep')
    await sleep.getByRole('button', { name: 'Log sleep in HUD' }).click()
    await sleep.getByLabel('HUD sleep score').fill('88')
    await sleep.getByLabel('HUD REM sleep hours').fill('1.5')
    await sleep.getByLabel('HUD deep sleep hours').fill('1.25')
    await sleep.getByLabel('HUD awake hours').fill('0.5')
    await hud.screenshot({ path: 'output/sleep-hud-editor.png', fullPage: true })
    await sleep.getByRole('button', { name: 'Save sleep' }).click()
    await expect(sleep).toContainText('7h 30m')
    await expect(sleep).toContainText('88')
    await hud.screenshot({ path: 'output/sleep-hud.png', fullPage: true })

    await page.evaluate(() => { window.location.hash = '#/sleep' })
    await expect(page.getByRole('heading', { name: 'Sleep', exact: true })).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText('7h 30m', { exact: true }).first()).toBeVisible()
    await expect(page.getByText('Score 88', { exact: true })).toBeVisible()
    await page.screenshot({ path: 'output/sleep-page.png', fullPage: true })
  } finally {
    await application.close()
    removeProfile(userData)
  }
})
