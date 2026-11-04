import { _electron as electron, expect, test, type ElectronApplication, type Locator, type Page } from '@playwright/test'
import { basename, dirname, join, resolve } from 'node:path'
import { lstatSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'

type HudNativeState = {
  bounds: { x: number; y: number; width: number; height: number }
  workArea: { x: number; y: number; width: number; height: number }
  alwaysOnTop: boolean
  resizable: boolean
  visible: boolean
}

async function hudNativeState(application: ElectronApplication): Promise<HudNativeState | null> {
  return application.evaluate(({ BrowserWindow, screen }) => {
    const hud = BrowserWindow.getAllWindows().find((candidate) => candidate.webContents.getURL().includes('#/hud'))
    if (!hud) return null
    const bounds = hud.getBounds()
    return {
      bounds,
      workArea: screen.getDisplayMatching(bounds).workArea,
      alwaysOnTop: hud.isAlwaysOnTop(),
      resizable: hud.isResizable(),
      visible: hud.isVisible()
    }
  })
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

async function expectHudSizeNear(
  application: ElectronApplication,
  expected: { width: number; height: number },
  tolerance = 18
): Promise<HudNativeState> {
  await expect.poll(async () => (await hudNativeState(application))?.bounds.width, { timeout: 10_000 })
    .toBeGreaterThanOrEqual(expected.width - tolerance)
  await expect.poll(async () => (await hudNativeState(application))?.bounds.width, { timeout: 10_000 })
    .toBeLessThanOrEqual(expected.width + tolerance)
  await expect.poll(async () => (await hudNativeState(application))?.bounds.height, { timeout: 10_000 })
    .toBeGreaterThanOrEqual(expected.height - tolerance)
  await expect.poll(async () => (await hudNativeState(application))?.bounds.height, { timeout: 10_000 })
    .toBeLessThanOrEqual(expected.height + tolerance)
  const state = await hudNativeState(application)
  if (!state) throw new Error('The HUD native window disappeared while checking its size.')
  return state
}

type HudLayoutState = {
  viewportHeight: number
  rootHeight: number
  rootScrollHeight: number
  bottomGap: number
}

async function hudLayoutState(hud: Page): Promise<HudLayoutState> {
  return hud.locator('.focus-hud').evaluate((root) => {
    const rootBox = root.getBoundingClientRect()
    const childBottom = Array.from(root.children).reduce((bottom, child) =>
      Math.max(bottom, child.getBoundingClientRect().bottom), rootBox.top)
    return {
      viewportHeight: window.innerHeight,
      rootHeight: rootBox.height,
      rootScrollHeight: root.scrollHeight,
      bottomGap: window.innerHeight - childBottom
    }
  })
}

async function expectHudFitsRenderedContent(
  application: ElectronApplication,
  hud: Page,
  options: { width: number; maximumHeight?: number; widthTolerance?: number } 
): Promise<HudNativeState> {
  const widthTolerance = options.widthTolerance ?? 18
  await expect.poll(async () => (await hudNativeState(application))?.bounds.width, { timeout: 10_000 })
    .toBeGreaterThanOrEqual(options.width - widthTolerance)
  await expect.poll(async () => (await hudNativeState(application))?.bounds.width, { timeout: 10_000 })
    .toBeLessThanOrEqual(options.width + widthTolerance)
  await expect.poll(async () => {
    const native = await hudNativeState(application)
    const layout = await hudLayoutState(hud)
    return native ? Math.abs(native.bounds.height - layout.viewportHeight) : Number.POSITIVE_INFINITY
  }, { timeout: 10_000, message: 'The native HUD height should match its renderer viewport.' }).toBeLessThanOrEqual(2)
  await expect.poll(async () => {
    const layout = await hudLayoutState(hud)
    return Math.abs(layout.rootHeight - layout.viewportHeight)
  }, { timeout: 10_000, message: 'The HUD root should fill the fitted native viewport.' }).toBeLessThanOrEqual(2)
  await expect.poll(async () => {
    const layout = await hudLayoutState(hud)
    return layout.rootScrollHeight - layout.viewportHeight
  }, { timeout: 10_000, message: 'Content-driven sizing should not clip the HUD root.' }).toBeLessThanOrEqual(2)
  await expect.poll(async () => (await hudLayoutState(hud)).bottomGap, {
    timeout: 10_000,
    message: 'The fitted HUD should not leave an oversized blank area below its rendered sections.'
  }).toBeLessThanOrEqual(8)
  const state = await hudNativeState(application)
  if (!state) throw new Error('The HUD native window disappeared while checking content-driven sizing.')
  if (options.maximumHeight !== undefined) expect(state.bounds.height).toBeLessThan(options.maximumHeight)
  return state
}

async function expectOpaqueHudSurface(surface: Locator): Promise<void> {
  const visualStyle = await surface.evaluate((element) => {
    const style = getComputedStyle(element)
    const paint = style.backgroundImage === 'none' ? style.backgroundColor : style.backgroundImage
    const alphaValues = [...paint.matchAll(/rgba\([^)]*,\s*(0(?:\.\d+)?|1(?:\.0+)?)\)/g)]
      .map((match) => Number(match[1]))
    return {
      backdropFilter: style.backdropFilter,
      webkitBackdropFilter: style.getPropertyValue('-webkit-backdrop-filter'),
      maximumPaintAlpha: alphaValues.length ? Math.max(...alphaValues) : 1
    }
  })
  expect(visualStyle.backdropFilter).not.toContain('blur')
  expect(visualStyle.webkitBackdropFilter).not.toContain('blur')
  expect(visualStyle.maximumPaintAlpha).toBeGreaterThanOrEqual(0.94)
}

function removeIsolatedUserData(userData: string): void {
  const temporaryRoot = resolve(tmpdir())
  const target = resolve(userData)
  const details = lstatSync(target)
  if (dirname(target) !== temporaryRoot || !basename(target).startsWith('transcendence-os-hud-e2e-') || !details.isDirectory() || details.isSymbolicLink()) {
    throw new Error(`Refusing to remove unexpected E2E directory: ${target}`)
  }
  rmSync(target, { recursive: true, force: false })
}

type AgendaFixture = {
  dayStartTime: string
  dayEndTime: string
  cache: string
  config: string
}

async function primeAgendaProfile(userData: string, fixture: AgendaFixture): Promise<void> {
  const application = await electron.launch({
    args: ['.'],
    env: {
      ...process.env,
      NODE_ENV: 'test',
      TRANSCENDENCE_USER_DATA: userData
    }
  })

  try {
    const hud = await findHudWindow(application)
    await hud.evaluate(async (input) => {
      await window.transcendence.hud.setPreferences({
        mode: 'compact',
        dayStartTime: input.dayStartTime,
        dayEndTime: input.dayEndTime
      })
      await window.transcendence.settings.set('timezone', 'UTC')
      await window.transcendence.settings.set('google_calendar_config_v1', input.config)
      await window.transcendence.settings.set('google_calendar_cache_v1', input.cache)
    }, fixture)
  } finally {
    await application.close()
  }
}

function utcClockOffset(now: Date, hours: number): string {
  return new Date(now.getTime() + hours * 60 * 60_000).toISOString().slice(11, 16)
}

function addUtcDateDays(date: string, days: number): string {
  const shifted = new Date(`${date}T00:00:00.000Z`)
  shifted.setUTCDate(shifted.getUTCDate() + days)
  return shifted.toISOString().slice(0, 10)
}

test('compact HUD grows with enlarged text instead of clipping its second row', async () => {
  test.setTimeout(45_000)
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-hud-e2e-'))
  const application = await electron.launch({
    args: ['.'],
    env: { ...process.env, NODE_ENV: 'test', TRANSCENDENCE_USER_DATA: userData }
  })

  try {
    const hud = await findHudWindow(application)
    await hud.evaluate(() => window.transcendence.hud.setPreferences({ mode: 'compact', windowScale: 1, fontScale: 1.15 }))
    await expect(hud.locator('.focus-hud--compact')).toBeVisible({ timeout: 15_000 })
    await expect.poll(async () => (await hudNativeState(application))?.bounds.height, {
      timeout: 10_000,
      message: 'The compact native window should grow beyond its 54px base height at 115% text.'
    }).toBeGreaterThanOrEqual(60)
    const layout = await hud.locator('.focus-hud--compact').evaluate((root) => {
      const strip = root.querySelector<HTMLElement>('.hud-compact-strip')
      const stripBounds = strip?.getBoundingClientRect()
      const descendants = strip ? [...strip.querySelectorAll<HTMLElement>('span, strong, small, time')] : []
      return {
        viewportHeight: window.innerHeight,
        rootScrollHeight: root.scrollHeight,
        stripHeight: stripBounds?.height ?? 0,
        stripBottom: stripBounds?.bottom ?? Number.POSITIVE_INFINITY,
        outsideText: descendants.flatMap((element) => {
          const bounds = element.getBoundingClientRect()
          return !stripBounds || bounds.top >= stripBounds.top - 1 && bounds.bottom <= stripBounds.bottom + 1
            ? []
            : [`${element.tagName.toLowerCase()}.${element.className}:${element.textContent?.trim()} (${bounds.top.toFixed(1)}-${bounds.bottom.toFixed(1)} vs ${stripBounds.top.toFixed(1)}-${stripBounds.bottom.toFixed(1)})`]
        })
      }
    })
    expect(layout.stripHeight).toBeGreaterThanOrEqual(50)
    expect(layout.stripBottom).toBeLessThanOrEqual(layout.viewportHeight + 1)
    expect(layout.rootScrollHeight).toBeLessThanOrEqual(layout.viewportHeight + 1)
    expect(layout.outsideText).toEqual([])
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})

test('adaptive HUD switches among four modes, scales, tracks work, and edits local data', async () => {
  test.setTimeout(120_000)
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-hud-e2e-'))
  const application = await electron.launch({
    args: ['.'],
    env: {
      ...process.env,
      NODE_ENV: 'test',
      TRANSCENDENCE_USER_DATA: userData
    }
  })

  try {
    const hud = await findHudWindow(application)

    await expect(hud.locator('.focus-hud--compact')).toBeVisible({ timeout: 15_000 })
    await expect(hud.locator('.hud-compact-strip')).toBeVisible()
    await expect(hud.getByRole('button', { name: 'Show Input Goals' })).toBeVisible()
    await expect(hud.getByRole('button', { name: 'Show KPI summary' })).toBeVisible()
    await expect(hud.getByRole('button', { name: 'Expand HUD' })).toBeVisible()
    await expect(hud.getByRole('button', { name: "Track today's KPIs" })).toHaveCount(0)
    await expect(hud.locator('.hud-compact-goal')).toContainText('No active input goals')
    await expect(hud.locator('.hud-compact-goal')).not.toContainText('$3k-$5k/month AI OFM profit')
    await expect(hud.locator('.hud-progression-rail')).toBeVisible()
    const compactState = await expectHudSizeNear(application, { width: 680, height: 66 }, 14)
    expect(compactState).toMatchObject({
      alwaysOnTop: true,
      resizable: false,
      visible: true
    })

    await hud.getByRole('button', { name: 'Expand HUD' }).click()
    await expect(hud.locator('.focus-hud--expanded')).toBeVisible()
    const tabs = hud.getByRole('navigation', { name: 'HUD views' })
    await expect(tabs).toBeVisible()
    await expect(tabs.getByRole('button', { name: /Overview/ })).toBeVisible()
    await expect(tabs.getByRole('button', { name: /Tracker/ })).toBeVisible()
    await expect(tabs.getByRole('button', { name: /Tasks/ })).toHaveCount(0)
    await expect(tabs.getByRole('button', { name: /Settings/ })).toBeVisible()
    await expect(hud.getByRole('textbox', { name: 'Focus session title' })).toBeVisible()
    await expect(hud.locator('.hud-goals-card')).toContainText('Input Goals')
    await expect(hud.locator('.hud-goals-card')).toContainText('No active input goals')
    await expect(hud.locator('.hud-goals-card')).not.toContainText('$3k-$5k/month AI OFM profit')
    await expect(hud.getByRole('button', { name: "Track today's KPIs" })).toHaveCount(0)
    const expandedState = await expectHudFitsRenderedContent(application, hud, { width: 480 })
    expect(expandedState).toMatchObject({ alwaysOnTop: true, resizable: true, visible: true })
    const anchoredRightEdge = expandedState.bounds.x + expandedState.bounds.width

    const firstInputTitle = 'HUD visible input one'
    const primaryInputTitle = 'HUD primary input two'
    const trackedMetricId = 'hud_track_today_e2e'
    const trackedMetricTitle = 'HUD Track KPI'
    await hud.evaluate(async ({ firstInputTitle, primaryInputTitle, trackedMetricId, trackedMetricTitle }) => {
      const outcomes = await window.transcendence.workspace.listRecords('db_goals')
      const goalId = outcomes.find((goal) => goal.status === 'Active')?.id ?? outcomes[0]?.id
      if (!goalId) throw new Error('A seeded outcome goal is required for the HUD Input Goal test.')
      await window.transcendence.workspace.saveRecord('db_metrics', {
        id: trackedMetricId,
        title: trackedMetricTitle,
        status: 'Active',
        valueType: 'number',
        direction: 'higher_better',
        aggregation: 'sum',
        inputFrequency: 'daily',
        targetMax: 10,
        unit: 'reps',
        showInTodayOutput: true
      })
      await window.transcendence.workspace.saveRecord('db_input_goals', {
        id: 'hud_visible_input_one',
        title: firstInputTitle,
        status: 'Active',
        goalId,
        progressMode: 'average_completion',
        metricIds: [trackedMetricId],
        sourceTargets: { [`metric:${trackedMetricId}`]: 10 },
        weight: 2
      })
      await window.transcendence.workspace.saveRecord('db_input_goals', {
        id: 'hud_primary_input_two',
        title: primaryInputTitle,
        status: 'Active',
        goalId,
        progressMode: 'average_completion',
        metricIds: [],
        weight: 1
      })
      await window.transcendence.hud.setPreferences({ pinnedDailyMetricIds: [trackedMetricId] })
    }, { firstInputTitle, primaryInputTitle, trackedMetricId, trackedMetricTitle })
    await expect(hud.locator('.hud-goals-card')).toContainText(firstInputTitle)
    await expect(hud.locator('.hud-goals-card')).toContainText(primaryInputTitle)

    await hud.getByRole('button', { name: 'Collapse HUD' }).click()
    await expect(hud.locator('.focus-hud--compact')).toBeVisible()
    await expect(hud.locator('.hud-compact-goal')).toContainText(firstInputTitle)
    await expect(hud.getByRole('button', { name: "Track today's KPIs" })).toHaveCount(0)
    await expectHudSizeNear(application, { width: 680, height: 88 }, 14)

    await hud.getByRole('button', { name: 'Show Input Goals' }).click()
    await expect(hud.locator('.focus-hud--goals')).toBeVisible()
    await expect(hud.locator('.hud-compact-strip')).toBeVisible()
    const goalsSummary = hud.getByRole('region', { name: 'Input Goals summary' })
    await expect(goalsSummary).toBeVisible()
    await expectOpaqueHudSurface(goalsSummary)
    await expect(goalsSummary).toContainText(firstInputTitle)
    await expect(goalsSummary).toContainText(primaryInputTitle)
    await expect(goalsSummary.locator('.hud-glance-progress')).toHaveCount(2)
    await expect(hud.getByRole('button', { name: "Track today's KPIs" })).toHaveCount(0)
    const goalsState = await expectHudFitsRenderedContent(application, hud, { width: 680, maximumHeight: 290 })
    expect(goalsState).toMatchObject({ alwaysOnTop: true, resizable: true, visible: true })
    expect(Math.abs(goalsState.bounds.x + goalsState.bounds.width - anchoredRightEdge)).toBeLessThanOrEqual(2)

    await hud.getByRole('button', { name: 'Show KPI summary' }).click()
    await expect(hud.locator('.focus-hud--kpis')).toBeVisible()
    await expect(hud.locator('.hud-compact-strip')).toBeVisible()
    const kpiSummary = hud.getByRole('region', { name: 'KPI summary' })
    await expect(kpiSummary).toBeVisible()
    await expectOpaqueHudSurface(kpiSummary)
    await expect(kpiSummary.locator('.hud-kpis-glance-grid > section').nth(0).locator(':scope > header')).toContainText('Today')
    await expect(kpiSummary.locator('.hud-kpis-glance-grid > section').nth(1).locator(':scope > header')).toContainText('This week')
    await expect(kpiSummary.locator('.hud-kpi-period-heading').nth(1)).toContainText(/Day [1-7] of 7 · (Ends today|[1-6] days? left)/)
    const goalKpiGroup = kpiSummary.locator('.hud-kpi-goal-group').filter({ hasText: firstInputTitle })
    await expect(goalKpiGroup).toBeVisible()
    await expect(goalKpiGroup).toContainText(trackedMetricTitle)
    await expect(goalKpiGroup.locator('.hud-kpi-goal-progress')).toHaveAttribute('aria-label', '0% today goal progress')
    const trackButton = hud.getByRole('button', { name: "Track today's KPIs" })
    await expect(trackButton).toBeVisible()
    await expect(trackButton).toHaveText('Track')
    await trackButton.click()
    const finishTrackingButton = hud.getByRole('button', { name: "Finish tracking today's KPIs" })
    await expect(finishTrackingButton).toBeVisible()
    await expect(finishTrackingButton).toHaveAttribute('aria-pressed', 'true')
    const trackedKpi = kpiSummary.locator('.hud-glance-kpi').filter({ hasText: trackedMetricTitle })
    await expect(trackedKpi).toBeVisible()
    const trackedInput = trackedKpi.getByRole('spinbutton', { name: `Today's ${trackedMetricTitle} contribution` })
    await expect(trackedInput).toBeVisible()
    await trackedInput.fill('3')
    await trackedInput.press('Enter')
    await expect.poll(async () => hud.evaluate(async (metricId) => {
      const snapshot = await window.transcendence.hud.getSnapshot()
      return snapshot.availableKpis.find((kpi) => kpi.metricId === metricId)?.todayValue
    }, trackedMetricId), { timeout: 10_000, message: 'KPI-mode entry should refresh the live HUD value.' }).toBe(3)
    await expect(trackedKpi).toContainText('3 reps / 10 reps')
    await expect(goalKpiGroup.locator('.hud-kpi-goal-progress')).toHaveAttribute('aria-label', '30% today goal progress')
    await expect.poll(async () => hud.evaluate(async (metricId) => {
      const snapshot = await window.transcendence.hud.getSnapshot()
      const observations = await window.transcendence.entities.list('observations')
      const observation = observations.find((item) => item.metricId === metricId)
      if (!observation) return null
      const parts = new Intl.DateTimeFormat('en-US', {
        timeZone: snapshot.timezone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit'
      }).formatToParts(new Date())
      const part = (type: 'year' | 'month' | 'day'): string => parts.find((item) => item.type === type)?.value ?? ''
      const expectedDate = `${part('year')}-${part('month')}-${part('day')}`
      return { dateMatches: observation.date === expectedDate, value: observation.numericValue }
    }, trackedMetricId), { timeout: 10_000, message: "Track should persist through today's Metrics observation." }).toEqual({
      dateMatches: true,
      value: 3
    })
    await finishTrackingButton.click()
    await expect(trackButton).toBeVisible()
    await expect(trackedKpi.locator('.hud-glance-kpi-editor')).toHaveCount(0)
    const kpisState = await expectHudFitsRenderedContent(application, hud, { width: 680, maximumHeight: 380 })
    expect(kpisState).toMatchObject({ alwaysOnTop: true, resizable: true, visible: true })
    expect(Math.abs(kpisState.bounds.x + kpisState.bounds.width - anchoredRightEdge)).toBeLessThanOrEqual(14)

    await hud.getByRole('button', { name: 'Expand HUD' }).click()
    await expect(hud.locator('.focus-hud--expanded')).toBeVisible()
    await expectOpaqueHudSurface(hud.locator('.focus-hud--expanded'))
    await expect(hud.getByRole('button', { name: "Track today's KPIs" })).toHaveCount(0)
    await expectHudFitsRenderedContent(application, hud, { width: 480 })

    await tabs.getByRole('button', { name: /Settings/ }).click()
    await expect(hud.locator('.hud-settings')).toContainText('HUD contents')
    await expect(hud.locator('.hud-settings-display')).toContainText('Display')
    const settingsState = await expectHudFitsRenderedContent(application, hud, { width: 480 })
    expect(Math.abs(settingsState.bounds.x + settingsState.bounds.width - anchoredRightEdge)).toBeLessThanOrEqual(2)
    const initialFontScale = await hud.locator('.focus-hud').evaluate((element) =>
      (element as HTMLElement).style.getPropertyValue('--hud-font-scale'))
    expect(initialFontScale).toBe('1')
    const textSample = hud.locator('.hud-section-intro strong')
    const initialTextPixels = await textSample.evaluate((element) => Number.parseFloat(getComputedStyle(element).fontSize))

    const progressionSetting = hud.locator('.hud-settings-display .hud-setting-option').filter({ hasText: 'Level progress' })
    const progressionToggle = progressionSetting.locator('input[type="checkbox"]')
    await expect(progressionToggle).toBeChecked()
    await progressionSetting.click()
    await expect(progressionToggle).not.toBeChecked()
    await expect(hud.locator('.hud-progression-rail')).toHaveCount(0)
    await hud.getByRole('button', { name: 'Collapse HUD' }).click()
    await expect(hud.locator('.focus-hud--compact')).toBeVisible()
    const compactWithoutRail = await expectHudFitsRenderedContent(application, hud, { width: 680 })
    await hud.evaluate(() => window.transcendence.hud.setPreferences({ showProgressionRail: true }))
    await expect(hud.locator('.hud-progression-rail')).toBeVisible()
    const compactWithRail = await expectHudFitsRenderedContent(application, hud, { width: 680 })
    expect(compactWithRail.bounds.height - compactWithoutRail.bounds.height).toBeGreaterThanOrEqual(10)
    expect(compactWithRail.bounds.height - compactWithoutRail.bounds.height).toBeLessThanOrEqual(26)
    await hud.getByRole('button', { name: 'Expand HUD' }).click()
    await tabs.getByRole('button', { name: /Settings/ }).click()
    await expect(progressionToggle).toBeChecked()
    const settingsWithRailRestored = await expectHudFitsRenderedContent(application, hud, { width: 480 })
    expect(Math.abs(settingsWithRailRestored.bounds.height - settingsState.bounds.height)).toBeLessThanOrEqual(2)

    const increaseHudSize = hud.getByRole('button', { name: 'Increase HUD size' })
    const resetHudSize = hud.getByRole('button', { name: 'Reset HUD size to 100 percent' })
    for (const percentage of ['105%', '110%', '115%', '120%', '125%', '130%', '135%']) {
      await increaseHudSize.click()
      await expect(resetHudSize).toContainText(percentage)
    }
    await expect.poll(async () => hud.locator('.focus-hud').evaluate((element) =>
      Number.parseFloat(getComputedStyle(element).zoom))).toBeCloseTo(1.35, 2)
    const scaledSettingsState = await hudNativeState(application)
    if (!scaledSettingsState) throw new Error('The HUD disappeared while checking its 135% display scale.')
    expect(scaledSettingsState.bounds.width).toBeGreaterThan(settingsState.bounds.width + 100)
    expect(
      scaledSettingsState.bounds.height > settingsState.bounds.height + 5
      || scaledSettingsState.bounds.height >= scaledSettingsState.workArea.height - 2
    ).toBe(true)
    expect(Math.abs(scaledSettingsState.bounds.x + scaledSettingsState.bounds.width - anchoredRightEdge)).toBeLessThanOrEqual(14)
    await expect.poll(async () => (await hudLayoutState(hud)).bottomGap, {
      timeout: 10_000,
      message: 'A scaled HUD should remain tightly fitted without an empty lower shelf.'
    }).toBeLessThanOrEqual(8)
    await resetHudSize.click()
    await expect(resetHudSize).toContainText('100%')
    await expect.poll(async () => hud.locator('.focus-hud').evaluate((element) =>
      Number.parseFloat(getComputedStyle(element).zoom))).toBeCloseTo(1, 2)
    const resetSettingsState = await expectHudFitsRenderedContent(application, hud, { width: 480 })
    expect(Math.abs(resetSettingsState.bounds.height - settingsState.bounds.height)).toBeLessThanOrEqual(2)

    await hud.getByRole('button', { name: 'Increase HUD text size' }).click()
    await expect(hud.getByRole('button', { name: 'Reset HUD text size to 100 percent' })).toContainText('105%')
    await expect.poll(async () => hud.locator('.focus-hud').evaluate((element) =>
      (element as HTMLElement).style.getPropertyValue('--hud-font-scale'))).toBe('1.05')
    await expect.poll(async () => textSample.evaluate((element) => Number.parseFloat(getComputedStyle(element).fontSize)))
      .toBeGreaterThan(initialTextPixels)
    await hud.getByRole('button', { name: 'Reset HUD text size to 100 percent' }).click()
    await expect(hud.getByRole('button', { name: 'Reset HUD text size to 100 percent' })).toContainText('100%')
    await expect.poll(async () => hud.locator('.focus-hud').evaluate((element) =>
      (element as HTMLElement).style.getPropertyValue('--hud-font-scale'))).toBe('1')
    await expect.poll(async () => textSample.evaluate((element) => Number.parseFloat(getComputedStyle(element).fontSize)))
      .toBe(initialTextPixels)

    await expect(hud.locator('.hud-settings')).toContainText('Daily tracker')
    await expect(hud.locator('.hud-settings')).toContainText('Weekly tracker')
    await expect(hud.locator('.hud-settings')).toContainText('Input Goals')
    const dailySettings = hud.locator('.hud-settings-card').filter({ hasText: 'Daily tracker' })
    const weeklySettings = hud.locator('.hud-settings-card').filter({ hasText: 'Weekly tracker' })
    for (const trackerSettings of [dailySettings, weeklySettings]) {
      const clearTracker = trackerSettings.getByRole('button', { name: 'Clear' })
      if (await clearTracker.count()) {
        await clearTracker.click()
        await expect(clearTracker).toHaveCount(0)
      }
    }
    const firstMetricOption = dailySettings.locator('.hud-setting-option').first()
    const firstMetricToggle = firstMetricOption.locator('input[type="checkbox"]')
    await expect(firstMetricOption).toBeVisible()
    const selectedTrackerMetric = (await firstMetricOption.locator('.hud-setting-copy strong').textContent())?.trim() ?? ''
    await firstMetricOption.click()
    await expect(firstMetricToggle).toBeChecked()

    const firstInputSetting = hud.locator('.hud-settings-goal-list article').filter({ hasText: firstInputTitle })
    const primaryInputSetting = hud.locator('.hud-settings-goal-list article').filter({ hasText: primaryInputTitle })
    await primaryInputSetting.getByRole('button', { name: 'Make primary' }).click()
    await expect(primaryInputSetting.getByRole('button', { name: 'Primary' })).toBeVisible()
    await firstInputSetting.locator('.hud-setting-goal-select').click()
    await expect(firstInputSetting).toContainText('Hidden')
    await tabs.getByRole('button', { name: /Overview/ }).click()
    await expect(hud.locator('.hud-goals-card')).toContainText(primaryInputTitle)
    await expect(hud.locator('.hud-goals-card')).not.toContainText(firstInputTitle)
    const overviewTabState = await expectHudFitsRenderedContent(application, hud, { width: 480 })

    await tabs.getByRole('button', { name: /Tracker/ }).click()
    await expect(hud.locator('.hud-fitness-tracker')).toContainText('Fitness tracker')
    await expect(hud.locator('.hud-fitness-body')).toContainText('Body fat')
    await expect(hud.locator('.hud-fitness-body')).toContainText('V-taper ratio')
    await expect(hud.locator('.hud-fitness-log > article')).toHaveCount(8)
    const dailyTrackerGroup = hud.locator('.hud-tracker-group').first()
    const dailyTrackerMetrics = dailyTrackerGroup.locator('article .hud-tracker-copy > strong')
    await expect(dailyTrackerMetrics).toHaveCount(1)
    await expect(dailyTrackerMetrics.first()).toHaveText(selectedTrackerMetric)
    const numericEditor = dailyTrackerGroup.locator('.hud-number-stepper').first()
    const booleanEditor = dailyTrackerGroup.locator('.hud-boolean-toggle').first()
    if (await numericEditor.count()) {
      const input = numericEditor.locator('input')
      const before = Number(await input.inputValue())
      await numericEditor.getByRole('button', { name: /^Increase / }).click()
      await expect.poll(async () => Number(await input.inputValue())).not.toBe(before)
    } else if (await booleanEditor.count()) {
      const before = (await booleanEditor.textContent())?.trim()
      await booleanEditor.click()
      await expect.poll(async () => (await booleanEditor.textContent())?.trim()).not.toBe(before)
    } else {
      await expect(hud.locator('.hud-auto-badge, .hud-empty-copy').first()).toBeVisible()
    }
    const trackerTabState = await expectHudFitsRenderedContent(application, hud, { width: 480 })
    expect(new Set([overviewTabState, trackerTabState, settingsState]
      .map((state) => Math.round(state.bounds.height / 4))).size).toBeGreaterThan(1)

    const timer = hud.locator('.hud-focus-time strong')
    const focusToggle = hud.locator('.hud-focus-toggle')
    await expect(focusToggle).toContainText('Ready')
    await focusToggle.click()
    await expect(focusToggle).toContainText('Work · stopwatch')
    const startedAt = await timer.textContent()
    await expect.poll(async () => timer.textContent(), { timeout: 5_000, intervals: [400] }).not.toBe(startedAt)
    await focusToggle.click()
    await expect(focusToggle).toHaveClass(/is-paused/)
    const pausedAt = await timer.textContent()
    await hud.waitForTimeout(1_200)
    await expect(timer).toHaveText(pausedAt ?? '')

    await hud.getByRole('button', { name: 'Collapse HUD' }).click()
    await expect(hud.locator('.focus-hud--compact')).toBeVisible()
    await expect(hud.locator('.hud-compact-goal')).toContainText(primaryInputTitle)
    const collapsedState = await expectHudSizeNear(application, { width: 680, height: 66 }, 14)
    expect(collapsedState.bounds.height).toBeLessThan(expandedState.bounds.height)
    expect(collapsedState.resizable).toBe(false)
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})

test('compact calendar stays readable and opens a fitted whole-day agenda with persisted day bounds', async () => {
  test.setTimeout(120_000)
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-hud-e2e-'))
  const now = new Date()
  const dayStartTime = utcClockOffset(now, -5)
  const dayEndTime = utcClockOffset(now, 5)
  const operationalDate = dayStartTime < dayEndTime || now.toISOString().slice(11, 16) >= dayEndTime
    ? now.toISOString().slice(0, 10)
    : addUtcDateDays(now.toISOString().slice(0, 10), -1)
  const currentTitle = 'Current deep work'
  const cache = JSON.stringify({
    version: 1,
    calendars: [{ id: 'primary', name: 'Main calendar', primary: true, selected: true, color: '#8b7cf6' }],
    events: [
      {
        id: 'primary:all-day',
        remoteId: 'all-day',
        calendarId: 'primary',
        calendarName: 'Main calendar',
        calendarColor: '#8b7cf6',
        title: 'All-day intention',
        start: operationalDate,
        end: addUtcDateDays(operationalDate, 1),
        allDay: true
      },
      {
        id: 'primary:past',
        remoteId: 'past',
        calendarId: 'primary',
        calendarName: 'Main calendar',
        calendarColor: '#8b7cf6',
        title: 'Morning planning',
        start: new Date(now.getTime() - 2 * 60 * 60_000).toISOString(),
        end: new Date(now.getTime() - 90 * 60_000).toISOString(),
        allDay: false
      },
      {
        id: 'primary:current',
        remoteId: 'current',
        calendarId: 'primary',
        calendarName: 'Main calendar',
        calendarColor: '#8b7cf6',
        title: currentTitle,
        start: new Date(now.getTime() - 10 * 60_000).toISOString(),
        end: new Date(now.getTime() + 20 * 60_000).toISOString(),
        allDay: false
      },
      {
        id: 'primary:future',
        remoteId: 'future',
        calendarId: 'primary',
        calendarName: 'Main calendar',
        calendarColor: '#8b7cf6',
        title: 'Afternoon review',
        start: new Date(now.getTime() + 60 * 60_000).toISOString(),
        end: new Date(now.getTime() + 90 * 60_000).toISOString(),
        allDay: false
      }
    ],
    fetchedAt: now.toISOString(),
    calendarListFetchedAt: now.toISOString(),
    failedCalendarIds: []
  })
  const config = JSON.stringify({ version: 1, selectedCalendarIds: ['primary'] })

  await primeAgendaProfile(userData, { dayStartTime, dayEndTime, cache, config })
  const application = await electron.launch({
    args: ['.'],
    env: {
      ...process.env,
      NODE_ENV: 'test',
      TRANSCENDENCE_USER_DATA: userData
    }
  })

  try {
    const hud = await findHudWindow(application)
    await expect(hud.locator('.focus-hud--compact')).toBeVisible({ timeout: 15_000 })
    const agendaTrigger = hud.getByRole('button', { name: "Open today's agenda" })
    await expect(agendaTrigger).toBeVisible()
    await expect(agendaTrigger).toHaveAttribute('aria-expanded', 'false')
    await expect(agendaTrigger.locator('time')).toBeVisible()
    await expect(agendaTrigger.locator('strong')).toHaveText(currentTitle)
    await expect(agendaTrigger).toHaveAttribute('title', new RegExp(currentTitle))
    const compactCalendarLayout = await agendaTrigger.evaluate((element) => {
      const time = element.querySelector('time')?.getBoundingClientRect()
      const title = element.querySelector('strong')?.getBoundingClientRect()
      const bounds = element.getBoundingClientRect()
      return {
        timeWidth: time?.width ?? 0,
        titleWidth: title?.width ?? 0,
        timeInside: Boolean(time && time.left >= bounds.left && time.right <= bounds.right && time.top >= bounds.top && time.bottom <= bounds.bottom),
        titleInside: Boolean(title && title.left >= bounds.left && title.right <= bounds.right && title.top >= bounds.top && title.bottom <= bounds.bottom),
        separateRows: Boolean(time && title && title.top >= time.bottom - 2)
      }
    })
    expect(compactCalendarLayout).toMatchObject({ timeInside: true, titleInside: true, separateRows: true })
    expect(compactCalendarLayout.timeWidth).toBeGreaterThan(20)
    expect(compactCalendarLayout.titleWidth).toBeGreaterThan(20)
    const reminderDismiss = hud.getByRole('button', { name: 'Dismiss calendar reminder' })
    if (await reminderDismiss.count()) await reminderDismiss.click()
    await expectHudSizeNear(application, { width: 680, height: 90 }, 14)

    await agendaTrigger.click()
    await expect(hud.locator('.focus-hud--expanded')).toBeVisible()
    const agenda = hud.getByRole('dialog', { name: "Today's agenda" })
    await expect(agenda).toBeVisible()
    await expect(agenda.locator('.hud-agenda-header-meta')).toContainText('4 events')
    const eventRows = agenda.locator('.hud-agenda-event')
    await expect(eventRows).toHaveCount(4)
    await expect(eventRows.nth(0)).toContainText('All-day intention')
    await expect(eventRows.nth(0)).toContainText('All day')
    await expect(agenda.locator('.hud-agenda-event.is-past')).toContainText('Morning planning')
    await expect(agenda.locator('.hud-agenda-event.is-current')).toContainText(currentTitle)
    await expect(agenda.locator('.hud-agenda-event.is-upcoming')).toContainText('Afternoon review')
    const agendaState = await expectHudFitsRenderedContent(application, hud, { width: 480 })
    expect(agendaState.bounds.height).toBeGreaterThan(260)

    await hud.keyboard.press('Escape')
    await expect(hud.locator('.focus-hud--compact')).toBeVisible()
    await expect(hud.getByRole('dialog', { name: "Today's agenda" })).toHaveCount(0)
    await expectHudSizeNear(application, { width: 680, height: 90 }, 14)

    await hud.getByRole('button', { name: "Open today's agenda" }).click()
    await expect(agenda).toBeVisible()
    await hud.getByRole('button', { name: 'Close agenda' }).click()
    await expect(hud.locator('.focus-hud--compact')).toBeVisible()

    await hud.getByRole('button', { name: 'Expand HUD' }).click()
    const tabs = hud.getByRole('navigation', { name: 'HUD views' })
    await tabs.getByRole('button', { name: /Settings/ }).click()
    const startInput = hud.getByLabel('Start of day')
    const endInput = hud.getByLabel('End of day')
    await expect(startInput).toHaveValue(dayStartTime)
    await expect(endInput).toHaveValue(dayEndTime)
    const emptyStartTime = utcClockOffset(now, 6)
    const emptyEndTime = utcClockOffset(now, 7)
    await startInput.fill(emptyStartTime)
    await expect(endInput).toBeEnabled()
    await endInput.fill(emptyEndTime)
    await expect.poll(async () => hud.evaluate(async () => {
      const snapshot = await window.transcendence.hud.getSnapshot()
      return {
        start: snapshot.preferences.dayStartTime,
        end: snapshot.preferences.dayEndTime,
        agendaTitles: snapshot.calendar.agenda.map((event) => event.title)
      }
    }), { timeout: 10_000, message: 'Changing the day bounds should immediately re-filter the cached agenda.' }).toEqual({
      start: emptyStartTime,
      end: emptyEndTime,
      agendaTitles: ['All-day intention']
    })
    await hud.evaluate(async () => {
      const settings = await window.transcendence.settings.get()
      const cacheValue = JSON.parse(settings.google_calendar_cache_v1 ?? '{}') as { events?: Array<{ allDay?: boolean }> }
      cacheValue.events = cacheValue.events?.filter((event) => event.allDay !== true) ?? []
      await window.transcendence.settings.set('google_calendar_cache_v1', JSON.stringify(cacheValue))
      const snapshot = await window.transcendence.hud.getSnapshot()
      await window.transcendence.hud.setPreferences({ dayStartTime: snapshot.preferences.dayStartTime })
    })
    await expect.poll(async () => hud.evaluate(async () =>
      (await window.transcendence.hud.getSnapshot()).calendar.agenda.length
    ), { timeout: 10_000, message: 'The connected agenda should expose its empty state when no cached events overlap.' }).toBe(0)
    const persistedPreferences = await hud.evaluate(async () => {
      const settings = await window.transcendence.settings.get()
      return JSON.parse(settings.hud_preferences_v1 ?? '{}') as { dayStartTime?: string; dayEndTime?: string }
    })
    expect(persistedPreferences).toMatchObject({ dayStartTime: emptyStartTime, dayEndTime: emptyEndTime })
    await expectHudFitsRenderedContent(application, hud, { width: 480 })

    await hud.getByRole('button', { name: 'Collapse HUD' }).click()
    await hud.getByRole('button', { name: "Open today's agenda" }).click()
    const emptyAgenda = hud.getByRole('dialog', { name: "Today's agenda" })
    await expect(emptyAgenda).toContainText('No events in this day window.')
    await expectHudFitsRenderedContent(application, hud, { width: 480 })
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})
