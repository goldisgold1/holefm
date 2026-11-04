import { _electron as electron, expect, test, type ElectronApplication, type Page } from '@playwright/test'
import { lstatSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'

function removeIsolatedUserData(userData: string): void {
  const temporaryRoot = resolve(tmpdir())
  const target = resolve(userData)
  const details = lstatSync(target)
  if (dirname(target) !== temporaryRoot || !basename(target).startsWith('transcendence-os-time-e2e-') || !details.isDirectory() || details.isSymbolicLink()) {
    throw new Error(`Refusing to remove unexpected E2E directory: ${target}`)
  }
  rmSync(target, { recursive: true, force: false })
}

async function launchIsolated(userData: string): Promise<ElectronApplication> {
  return electron.launch({
    args: ['.'],
    env: {
      ...process.env,
      NODE_ENV: 'test',
      TRANSCENDENCE_USER_DATA: userData
    }
  })
}

async function mainWindow(application: ElectronApplication): Promise<Page> {
  await application.firstWindow()
  await expect.poll(
    () => application.windows().some((candidate) => candidate.url().includes('index.html') && !candidate.url().includes('#/hud')),
    { timeout: 15_000, message: 'The main TranscendenceOS window should load.' }
  ).toBe(true)
  const page = application.windows().find((candidate) => candidate.url().includes('index.html') && !candidate.url().includes('#/hud'))
  if (!page) throw new Error('The main window disappeared after loading.')
  return page
}

async function hudWindow(application: ElectronApplication): Promise<Page> {
  await expect.poll(
    () => application.windows().some((candidate) => candidate.url().includes('#/hud')),
    { timeout: 15_000, message: 'The native Focus HUD should load.' }
  ).toBe(true)
  const page = application.windows().find((candidate) => candidate.url().includes('#/hud'))
  if (!page) throw new Error('The HUD window disappeared after loading.')
  return page
}

test('drags and resizes planned blocks, then opens and deletes an entry with captured activity', async () => {
  test.setTimeout(75_000)
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-time-e2e-'))
  const application = await launchIsolated(userData)
  try {
    const page = await mainWindow(application)
    const fixture = await page.evaluate(async () => {
      const now = new Date()
      const localDate = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
      const at = (hour: number, minute = 0): string => new Date(now.getFullYear(), now.getMonth(), now.getDate(), hour, minute).toISOString()
      await window.transcendence.timeTracking.savePlan({
        id: 'e2e_drag_plan',
        title: 'Drag this session',
        labelId: 'time_label_deep_work',
        scheduledStart: at(9),
        scheduledEnd: at(10),
        status: 'Planned'
      })
      await window.transcendence.timeTracking.saveManualEntry({
        id: 'e2e_activity_entry',
        title: 'Entry with captured activity',
        labelId: 'time_label_deep_work',
        startedAt: at(11),
        endedAt: at(12),
        mode: 'focus'
      })
      await window.transcendence.entities.upsert('activitySegments', {
        id: 'e2e_activity_segment_code',
        sessionId: 'e2e_activity_entry',
        startedAt: at(11),
        endedAt: at(11, 35),
        lastSeenAt: at(11, 35),
        app: 'Code.exe',
        windowTitle: 'Project board — TimeTrackingPage.tsx',
        labelId: 'time_label_deep_work',
        focusClass: 'focus'
      })
      await window.transcendence.entities.upsert('activitySegments', {
        id: 'e2e_activity_segment_docs',
        sessionId: 'e2e_activity_entry',
        startedAt: at(11, 35),
        endedAt: at(12),
        lastSeenAt: at(12),
        app: 'chrome.exe',
        siteHost: 'docs.example.com',
        windowTitle: 'Calendar integration docs',
        labelId: 'time_label_deep_work',
        focusClass: 'focus'
      })
      window.location.hash = '#/time'
      return { localDate, initialStart: at(9), initialEnd: at(10) }
    })

    await expect(page.getByTestId('time-tracking-page')).toBeVisible({ timeout: 15_000 })
    const plansLane = page.getByTestId('plans-timeline-lane')
    const plansLaneBox = await plansLane.boundingBox()
    if (!plansLaneBox) throw new Error('The plans lane had no selectable bounds.')
    await page.mouse.move(plansLaneBox.x + plansLaneBox.width / 2, plansLaneBox.y + plansLaneBox.height * 0.30)
    await page.mouse.down()
    await page.mouse.move(plansLaneBox.x + plansLaneBox.width / 2, plansLaneBox.y + plansLaneBox.height * 0.38, { steps: 7 })
    await expect(page.getByTestId('plan-time-selection')).toBeVisible()
    await page.mouse.up()
    const newPlanForm = page.getByTestId('plan-session-form')
    await expect(newPlanForm).toBeVisible()
    const selectedStart = await newPlanForm.locator('input[type="datetime-local"]').nth(0).inputValue()
    const selectedEnd = await newPlanForm.locator('input[type="datetime-local"]').nth(1).inputValue()
    expect(Date.parse(selectedEnd) - Date.parse(selectedStart)).toBeGreaterThanOrEqual(30 * 60_000)
    await newPlanForm.locator('input').first().fill('Dragged calendar block')
    await newPlanForm.getByRole('button', { name: 'Save session' }).click()
    await expect.poll(() => page.evaluate(async () => (await window.transcendence.timeTracking.dashboard()).plans.some((item) => item.title === 'Dragged calendar block'))).toBe(true)

    const entriesLane = page.getByTestId('entries-timeline-lane')
    const entriesLaneBox = await entriesLane.boundingBox()
    if (!entriesLaneBox) throw new Error('The time entries lane had no selectable bounds.')
    await page.mouse.move(entriesLaneBox.x + entriesLaneBox.width / 2, entriesLaneBox.y + entriesLaneBox.height * 0.40)
    await page.mouse.down()
    await page.mouse.move(entriesLaneBox.x + entriesLaneBox.width / 2, entriesLaneBox.y + entriesLaneBox.height * 0.47, { steps: 7 })
    await expect(page.getByTestId('entry-time-selection')).toBeVisible()
    await page.mouse.up()
    const newEntryForm = page.getByTestId('manual-entry-form')
    await expect(newEntryForm).toBeVisible()
    const entryStart = await newEntryForm.locator('input[type="datetime-local"]').nth(0).inputValue()
    const entryEnd = await newEntryForm.locator('input[type="datetime-local"]').nth(1).inputValue()
    expect(Date.parse(entryEnd) - Date.parse(entryStart)).toBeGreaterThanOrEqual(30 * 60_000)
    await newEntryForm.locator('input').first().fill('Backfilled calendar entry')
    await newEntryForm.getByRole('button', { name: 'Save entry' }).click()
    const backfilledEntry = page.getByTestId('time-entry-block').filter({ hasText: 'Backfilled calendar entry' })
    await expect(backfilledEntry).toBeVisible()
    await expect(backfilledEntry.getByRole('button', { name: 'Resize session' })).toBeVisible()

    const plan = page.getByTestId('planned-session-block').filter({ hasText: 'Drag this session' })
    await expect(plan).toBeVisible()
    const planBox = await plan.boundingBox()
    if (!planBox) throw new Error('The planned block had no draggable bounds.')
    await page.mouse.move(planBox.x + 12, planBox.y + 12)
    await page.mouse.down()
    await page.mouse.move(planBox.x + 12, planBox.y + 64, { steps: 6 })
    await page.mouse.up()
    await expect.poll(() => page.evaluate(async (id) => {
      const current = (await window.transcendence.timeTracking.dashboard()).plans.find((item) => item.id === id)
      return current ? Date.parse(current.scheduledStart) : 0
    }, 'e2e_drag_plan')).toBe(Date.parse(fixture.initialStart) + 60 * 60_000)

    const resizeHandle = page.getByTestId('planned-session-block').filter({ hasText: 'Drag this session' }).getByRole('button', { name: 'Resize session' })
    const resizeBox = await resizeHandle.boundingBox()
    if (!resizeBox) throw new Error('The planned block resize handle was unavailable.')
    await page.mouse.move(resizeBox.x + resizeBox.width / 2, resizeBox.y + resizeBox.height / 2)
    await page.mouse.down()
    await page.mouse.move(resizeBox.x + resizeBox.width / 2, resizeBox.y + resizeBox.height / 2 + 26, { steps: 5 })
    await page.mouse.up()
    await expect.poll(() => page.evaluate(async (id) => {
      const current = (await window.transcendence.timeTracking.dashboard()).plans.find((item) => item.id === id)
      return current ? Date.parse(current.scheduledEnd) - Date.parse(current.scheduledStart) : 0
    }, 'e2e_drag_plan')).toBe(90 * 60_000)

    const timeEntryBlock = page.getByTestId('time-entry-block').filter({ hasText: 'Entry with captured activity' })
    const entryBox = await timeEntryBlock.boundingBox()
    if (!entryBox) throw new Error('The time entry had no draggable bounds.')
    await page.mouse.move(entryBox.x + 12, entryBox.y + 12)
    await page.mouse.down()
    await page.mouse.move(entryBox.x + 12, entryBox.y + 64, { steps: 6 })
    await page.mouse.up()
    await expect.poll(() => page.evaluate(async () => {
      const entry = (await window.transcendence.timeTracking.dashboard()).entries.find((item) => item.id === 'e2e_activity_entry')
      return entry?.startedAt ? Date.parse(entry.startedAt) : 0
    })).toBe(Date.parse(fixture.initialEnd) + 2 * 60 * 60_000)

    const entryResize = page.getByTestId('time-entry-block').filter({ hasText: 'Entry with captured activity' }).getByRole('button', { name: 'Resize session' })
    const entryResizeBox = await entryResize.boundingBox()
    if (!entryResizeBox) throw new Error('The time entry resize handle was unavailable.')
    await page.mouse.move(entryResizeBox.x + entryResizeBox.width / 2, entryResizeBox.y + entryResizeBox.height / 2)
    await page.mouse.down()
    await page.mouse.move(entryResizeBox.x + entryResizeBox.width / 2, entryResizeBox.y + entryResizeBox.height / 2 + 26, { steps: 5 })
    await page.mouse.up()
    await expect.poll(() => page.evaluate(async () => {
      const entry = (await window.transcendence.timeTracking.dashboard()).entries.find((item) => item.id === 'e2e_activity_entry')
      return entry?.startedAt && entry.endedAt ? Date.parse(entry.endedAt) - Date.parse(entry.startedAt) : 0
    })).toBe(90 * 60_000)

    await page.getByRole('button', { name: 'Time entries' }).click()
    const entryRow = page.getByTestId('time-entry-row').filter({ hasText: 'Entry with captured activity' })
    await expect(entryRow).toBeVisible()
    await entryRow.click()
    const detail = page.getByTestId('time-entry-detail')
    await expect(detail).toBeVisible()
    await expect(detail).toContainText('Project board — TimeTrackingPage.tsx')
    await detail.getByLabel('Time entry label').selectOption({ label: 'Break' })
    await detail.getByRole('button', { name: 'Save label & time' }).click()
    await expect.poll(() => page.evaluate(async () => (await window.transcendence.timeTracking.dashboard()).entries.find((entry) => entry.id === 'e2e_activity_entry')?.labelId)).toBe('time_label_break')
    await detail.getByRole('button', { name: 'Apps & sites' }).click()
    await expect(detail).toContainText('docs.example.com')

    page.once('dialog', (dialog) => void dialog.accept())
    await detail.getByRole('button', { name: 'Delete Entry with captured activity' }).click()
    await expect(entryRow).toHaveCount(0)
    await expect.poll(() => page.evaluate(async () => (await window.transcendence.timeTracking.dashboard()).entries.some((entry) => entry.id === 'e2e_activity_entry'))).toBe(false)
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})

test('configures automatic detection, non-focus/blocker categories, and all three categorization-rule sources', async () => {
  test.setTimeout(120_000)
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-time-e2e-'))
  const application = await launchIsolated(userData)
  try {
    const page = await mainWindow(application)
    await page.evaluate(async () => {
      const endedAt = new Date()
      const startedAt = new Date(endedAt.getTime() - 60_000)
      await window.transcendence.entities.upsert('activityReviewItems', {
        id: 'e2e_recent_unclassified',
        firstSeenAt: startedAt.toISOString(),
        lastSeenAt: endedAt.toISOString(),
        app: 'Observed.exe',
        windowTitle: 'Client Project — observed',
        focusClass: 'uncategorized'
      })
      window.location.hash = '#/time'
    })

    await expect(page.getByTestId('time-tracking-page')).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: 'Activity', exact: true }).click()
    const activityPage = page.getByTestId('activity-page')
    await expect(activityPage).toBeVisible()
    await expect(activityPage.getByTestId('activity-event-row').filter({ hasText: 'Client Project — observed' })).toBeVisible()
    await expect(activityPage).toContainText('Observed.exe')

    await page.getByRole('button', { name: 'Labels & rules' }).click()
    await expect(page.getByTestId('automatic-focus-settings')).toBeVisible()

    const automatic = page.getByTestId('automatic-focus-detection')
    await expect(automatic).toBeChecked()
    await expect(page.getByLabel('Automatic focus start delay minutes')).toHaveValue('3')
    await expect(page.getByLabel('Non-focus auto-stop grace minutes')).toHaveValue('5')
    await expect(page.getByTestId('tracking-state')).toContainText('Waiting')
    await expect(page.getByLabel('Non-focus category Entertainment')).toBeChecked()
    await expect(page.getByLabel('Non-focus category Deep Work')).not.toBeChecked()

    const blockerMode = page.getByLabel('Distraction blocker mode')
    await automatic.uncheck()
    await blockerMode.selectOption('notification')
    await expect.poll(() => page.evaluate(async () => {
      const settings = await window.transcendence.timeTracking.getSettings()
      return { automatic: settings.automaticTrackingEnabled, blocker: settings.distractionBlockerMode }
    })).toEqual({ automatic: false, blocker: 'notification' })
    await expect(page.getByTestId('tracking-state')).toContainText('Paused')
    await automatic.check()
    await blockerMode.selectOption('off')
    await expect.poll(() => page.evaluate(async () => {
      const settings = await window.transcendence.timeTracking.getSettings()
      return { automatic: settings.automaticTrackingEnabled, blocker: settings.distractionBlockerMode }
    })).toEqual({ automatic: true, blocker: 'off' })

    const pause = page.getByTestId('tracking-pause-toggle')
    await pause.click()
    await expect.poll(() => page.evaluate(async () => (await window.transcendence.timeTracking.getSettings()).trackingPaused)).toBe(true)
    await expect(pause).toContainText('Resume recording')
    await pause.click()
    await expect.poll(() => page.evaluate(async () => (await window.transcendence.timeTracking.getSettings()).trackingPaused)).toBe(false)
    await expect(pause).toContainText('Pause recording')

    await expect(page.getByTestId('distraction-blocker-settings')).toBeVisible()
    await expect(blockerMode).toHaveValue('off')
    await expect(page.getByLabel('Distraction blocker threshold seconds')).toHaveValue('30')
    await blockerMode.selectOption('popup')
    await expect.poll(() => page.evaluate(async () => (await window.transcendence.timeTracking.getSettings()).distractionBlockerMode)).toBe('popup')
    await page.getByLabel('Distraction category Entertainment').check()
    await expect.poll(() => page.evaluate(async () => {
      const settings = await window.transcendence.timeTracking.getSettings()
      return {
        blocked: settings.distractionLabelIds.includes('time_label_entertainment'),
        nonFocus: settings.nonFocusLabelIds.includes('time_label_entertainment')
      }
    })).toEqual({ blocked: true, nonFocus: true })

    await page.getByRole('button', { name: 'New rule' }).click()
    const ruleForm = page.getByTestId('activity-rule-form')
    await expect(ruleForm).toBeVisible()
    await expect(ruleForm.getByTestId('rule-source-recent')).toBeEnabled()
    await expect(ruleForm.getByTestId('rule-source-website')).toBeVisible()
    await expect(ruleForm.getByTestId('rule-source-app')).toBeVisible()
    await ruleForm.getByLabel('Rule name').fill('Observed project title')
    await ruleForm.getByLabel('Optional title keyword').fill('Client Project')
    await ruleForm.getByLabel('Assign label / category').selectOption({ label: 'Deep Work' })
    await ruleForm.getByRole('button', { name: 'Use this next time' }).click()
    await expect(page.getByTestId('activity-rule-row').filter({ hasText: 'Observed project title' })).toBeVisible()

    await page.getByRole('button', { name: 'New rule' }).click()
    await page.getByTestId('activity-rule-form').getByTestId('rule-source-website').check()
    await page.getByTestId('activity-rule-form').getByLabel('Rule name').fill('Docs website')
    await page.getByTestId('activity-rule-form').getByLabel('Website domain or URL').fill('docs.example.com')
    await page.getByTestId('activity-rule-form').locator('select:has(option[value="regex"])').selectOption('contains')
    await page.getByTestId('activity-rule-form').getByLabel('Assign label / category').selectOption({ label: 'Deep Work' })
    await page.getByTestId('activity-rule-form').getByRole('button', { name: 'Use this next time' }).click()
    await expect(page.getByTestId('activity-rule-row').filter({ hasText: 'Docs website' })).toBeVisible()

    await page.getByRole('button', { name: 'New rule' }).click()
    await page.getByTestId('activity-rule-form').getByTestId('rule-source-app').check()
    await page.getByTestId('activity-rule-form').getByLabel('Rule name').fill('Code application')
    await page.getByTestId('activity-rule-form').getByLabel('Application name').fill('Code.exe')
    await page.getByTestId('activity-rule-form').locator('select:has(option[value="regex"])').selectOption('exact')
    await page.getByTestId('activity-rule-form').getByLabel('Assign label / category').selectOption({ label: 'Deep Work' })
    await page.getByTestId('activity-rule-form').getByRole('button', { name: 'Use this next time' }).click()
    await expect(page.getByTestId('activity-rule-row').filter({ hasText: 'Code application' })).toBeVisible()

    await expect.poll(() => page.evaluate(async () => (await window.transcendence.timeTracking.dashboard()).rules
      .filter((rule) => ['Observed project title', 'Docs website', 'Code application'].includes(rule.title))
      .map((rule) => ({ title: rule.title, target: rule.target, pattern: rule.pattern, titlePattern: rule.titlePattern ?? null }))
      .sort((left, right) => left.title.localeCompare(right.title))
    )).toEqual([
      { title: 'Code application', target: 'app', pattern: 'Code.exe', titlePattern: null },
      { title: 'Docs website', target: 'site', pattern: 'docs.example.com', titlePattern: null },
      { title: 'Observed project title', target: 'app', pattern: 'Observed.exe', titlePattern: 'Client Project' }
    ])
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})

test('keeps compact HUD to Work Hours, gates Focus Score on evidence, and enforces GOD MODE controls', async () => {
  test.setTimeout(120_000)
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-time-e2e-'))
  const application = await launchIsolated(userData)
  try {
    const hud = await hudWindow(application)
    await hud.evaluate(async () => {
      await window.transcendence.hud.setPreferences({ mode: 'compact' })
      await window.transcendence.timeTracking.setSettings({ watcherEnabled: false })
      const endedAt = new Date()
      const startedAt = new Date(endedAt.getTime() - 15 * 60_000)
      await window.transcendence.timeTracking.saveManualEntry({
        id: 'e2e_work_hours',
        title: 'Verified work',
        labelId: 'time_label_deep_work',
        startedAt: startedAt.toISOString(),
        endedAt: endedAt.toISOString(),
        mode: 'focus'
      })
    })

    await expect(hud.locator('.focus-hud--compact')).toBeVisible({ timeout: 15_000 })
    const compactWork = hud.getByTestId('hud-work-hours')
    await expect(compactWork).toContainText('Work today')
    await expect(compactWork.locator('strong')).toHaveText('15m')
    await expect(hud.getByTestId('hud-focus-score')).toHaveCount(0)

    await hud.getByRole('button', { name: 'Expand HUD' }).click()
    await expect(hud.locator('.focus-hud--expanded')).toBeVisible()
    await expect(hud.getByTestId('hud-work-hours').locator('strong')).toHaveText('15m')
    const focusScore = hud.getByTestId('hud-focus-score')
    await expect(focusScore).toContainText('Focus score')
    await expect(focusScore.locator('strong')).toHaveText('—')
    await expect(focusScore).toContainText('Not enough evidence')

    await hud.evaluate(() => window.transcendence.timeTracking.setSettings({ watcherEnabled: true }))
    await hud.getByLabel('Focus label').selectOption('time_label_deep_work')
    await hud.getByTestId('hud-god-mode-toggle').check()
    const confirmation = hud.waitForEvent('dialog')
    const start = hud.getByTestId('hud-manual-focus-toggle').click()
    const dialog = await confirmation
    expect(dialog.message()).toContain('Start GOD MODE?')
    expect(dialog.message()).toContain('only Stop or Complete ends it')
    await dialog.accept()
    await start

    await expect(hud.getByTestId('hud-god-mode-badge')).toHaveText(/GOD MODE/)
    await expect(hud.getByTestId('hud-manual-focus-toggle')).toBeDisabled()
    await expect(hud.getByTestId('hud-manual-focus-toggle')).toHaveAttribute('title', 'GOD MODE cannot be paused')
    await expect(hud.getByRole('button', { name: /Stop/ })).toBeEnabled()
    await expect(hud.getByRole('button', { name: /Complete/ })).toBeEnabled()
    const genericMutationResult = await hud.evaluate(async () => {
      try {
        await window.transcendence.entities.upsert('focusSessions', { id: 'e2e_god_mode_bypass', status: 'stopped' })
        return 'mutation allowed'
      } catch (error) {
        return error instanceof Error ? error.message : String(error)
      }
    })
    expect(genericMutationResult).toContain('GOD MODE cannot mutate focus enforcement state')

    await expect.poll(
      () => application.windows().some((candidate) => candidate.url().startsWith('data:text/html')),
      { timeout: 25_000, message: 'GOD MODE should fail closed when its foreground watcher has no heartbeat.' }
    ).toBe(true)
    const blockerWindows = application.windows().filter((candidate) => candidate.url().startsWith('data:text/html'))
    const blocker = blockerWindows[0]
    if (!blocker) throw new Error('The GOD MODE fail-closed blocker disappeared.')
    await expect(blocker.getByRole('heading', { name: 'Activity tracking is unavailable.' })).toBeVisible()
    // The custom godmode:// navigation is handled by Electron rather than the page.
    // Do not wait for a browser navigation event that never completes in Playwright.
    await blocker.getByRole('button', { name: 'Retry tracking' }).click({ noWaitAfter: true })
    await blocker.waitForTimeout(500)
    expect(blocker.isClosed()).toBe(false)

    await hud.getByRole('button', { name: /Stop/ }).click()
    await expect(hud.getByTestId('hud-god-mode-badge')).toHaveCount(0)
    await expect.poll(() => blockerWindows.every((candidate) => candidate.isClosed())).toBe(true)
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})
