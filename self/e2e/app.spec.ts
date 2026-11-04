import { _electron as electron, expect, test, type Page } from '@playwright/test'
import { lstatSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'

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

async function navigateHash(window: Page, hash: string, expected = hash): Promise<void> {
  await window.evaluate((nextHash) => { window.location.hash = nextHash }, hash)
  await expect.poll(
    () => window.evaluate(() => window.location.hash),
    { timeout: 10_000, message: `${hash} should resolve to ${expected}.` }
  ).toBe(expected)
}

test('boots the streamlined core app and protects canonical routes', async () => {
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-e2e-'))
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
    await expect.poll(
      () => application.windows().some((candidate) => candidate.url().includes('index.html') && !candidate.url().includes('#/hud')),
      { timeout: 20_000, message: 'The main TranscendenceOS window should load.' }
    ).toBe(true)

    const window = application.windows().find((candidate) => candidate.url().includes('index.html') && !candidate.url().includes('#/hud'))
    if (!window) throw new Error('The main TranscendenceOS window was not available after it loaded.')

    await expect(window).toHaveTitle('TranscendenceOS')
    await expect(window.locator('.dash h1')).toBeVisible({ timeout: 20_000 })

    const sidebar = window.locator('.h-sidebar')
    for (const label of [
      'Time tracking',
      'Performance',
      'Why / Drive vacuum',
      'Dashboard',
      'Goals',
      'Input goals',
      'KPIs / Metrics',
      'Calendar',
      'Leveling',
      'Fitness',
      'Floors',
      'Identity',
      'Resistance',
      'Settings'
    ]) {
      await expect(sidebar.getByText(label, { exact: true }), `${label} should remain in the core sidebar.`).toBeVisible()
    }

    for (const retiredLabel of [
      'Projects',
      'Tasks',
      'Habits',
      'Daily Workflow',
      'Missions',
      'Dashboard builder',
      'Database builder',
      'Automatic two-way task sync'
    ]) {
      await expect(
        window.getByText(new RegExp(`^${retiredLabel}$`, 'i')),
        `${retiredLabel} should no longer appear.`
      ).toHaveCount(0)
    }

    await expect(window.locator('.dash-level').getByText('Progression', { exact: true })).toBeVisible()
    await expect(window.getByRole('progressbar', { name: 'Level progress' })).toBeVisible()
    await expect(window.getByRole('heading', { name: 'Today’s output' })).toBeVisible()
    await expect(window.getByRole('progressbar', { name: 'Weekly output' })).toBeVisible()
    await expect(window.getByRole('heading', { name: 'Input goals' })).toBeVisible()

    await navigateHash(window, '#/leveling')
    await expect(window.getByRole('heading', { name: 'Leveling', exact: true })).toBeVisible({ timeout: 15_000 })
    const levelingTabs = window.getByRole('navigation', { name: 'Leveling sections' })
    for (const tab of ['Level', 'Earn', 'Rewards']) {
      await expect(levelingTabs.getByRole('button', { name: tab, exact: true })).toBeVisible()
    }
    await levelingTabs.getByRole('button', { name: 'Earn', exact: true }).click()
    await expect(window.getByRole('heading', { name: 'Choose what counts.' })).toBeVisible()
    await levelingTabs.getByRole('button', { name: 'Rewards', exact: true }).click()
    await expect(window.getByRole('heading', { name: 'Spend proof on something you actually value.' })).toBeVisible()

    await navigateHash(window, '#/rewards')
    await expect(window.getByRole('heading', { name: 'Rewards', exact: true })).toBeVisible()

    for (const legacyHash of ['#/levels', '#/config']) {
      await navigateHash(window, legacyHash, '#/leveling')
      await expect(window.getByRole('heading', { name: 'Leveling', exact: true })).toBeVisible()
    }

    await navigateHash(window, '#/database/db_input_goals')
    await expect(window.locator('.dbx-head').getByRole('heading', { name: 'Input Goals', exact: true })).toBeVisible({ timeout: 15_000 })

    await navigateHash(window, '#/database/db_tasks', '#/')
    await expect(window.locator('.dash h1')).toBeVisible()

    for (const retiredHash of [
      '#/projects',
      '#/habits',
      '#/daily-workflow',
      '#/missions',
      '#/notion',
      '#/dashboard-builder',
      '#/database-builder'
    ]) {
      await navigateHash(window, retiredHash, '#/')
      await expect(window.locator('.dash h1')).toBeVisible()
    }
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})
