import { _electron as electron, expect, test, type ElectronApplication, type Page } from '@playwright/test'
import { lstatSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'

type HudNativeState = {
  bounds: { x: number; y: number; width: number; height: number }
  visible: boolean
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

async function hudNativeState(application: ElectronApplication): Promise<HudNativeState | null> {
  return application.evaluate(({ BrowserWindow }) => {
    const hud = BrowserWindow.getAllWindows().find((candidate) => candidate.webContents.getURL().includes('#/hud'))
    if (!hud) return null
    return { bounds: hud.getBounds(), visible: hud.isVisible() }
  })
}

function removeIsolatedUserData(userData: string): void {
  const temporaryRoot = resolve(tmpdir())
  const target = resolve(userData)
  const details = lstatSync(target)
  if (dirname(target) !== temporaryRoot || !basename(target).startsWith('transcendence-os-resistance-hud-e2e-') || !details.isDirectory() || details.isSymbolicLink()) {
    throw new Error(`Refusing to remove unexpected E2E directory: ${target}`)
  }
  rmSync(target, { recursive: true, force: false })
}

test('runs the metric-linked resistance commitment flow without clipping the compact HUD', async () => {
  test.setTimeout(90_000)
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-os-resistance-hud-e2e-'))
  const application = await electron.launch({
    args: ['.'],
    env: { ...process.env, NODE_ENV: 'test', TRANSCENDENCE_USER_DATA: userData }
  })

  try {
    const hud = await findHudWindow(application)
    await hud.evaluate(async () => {
      await window.transcendence.workspace.saveRecord('db_drive_vacuum', {
        id: 'drive_vacuum_e2e',
        title: 'Why I fight',
        status: 'Active',
        whyChain: 'Freedom\nFamily\nImpact',
        painIfUnchanged: 'Another year spent below my standard.',
        identityAtStake: 'I keep my word to myself.',
        nextProof: 'Begin the next focused block.'
      })
      await window.transcendence.workspace.saveRecord('db_goals', {
        id: 'goal_resistance_e2e',
        title: 'Build the execution system',
        status: 'Active',
        target: 1,
        completionCriteria: 'Ship the system'
      })
      await window.transcendence.workspace.saveRecord('db_input_goals', {
        id: 'input_resistance_e2e',
        title: 'Resistance execution reps',
        status: 'Active',
        goalId: 'goal_resistance_e2e',
        progressMode: 'average_completion'
      })
      await window.transcendence.workspace.saveRecord('db_metrics', {
        id: 'metric_resistance_e2e',
        title: 'Execution reps',
        status: 'Active',
        unit: 'reps',
        valueType: 'number',
        direction: 'higher_better',
        aggregation: 'sum',
        inputGoalIds: ['input_resistance_e2e']
      })
      const pins: string[] = []
      for (let index = 1; index <= 5; index += 1) {
        const id = `identity_e2e_${index}`
        pins.push(id)
        await window.transcendence.workspace.saveRecord('db_identity_votes', {
          id,
          title: `Pinned identity ${index}`,
          statement: index === 1 ? 'I execute the priority even when resistance becomes loud, uncomfortable, and full of convincing excuses.' : `Evidence-backed identity ${index}`,
          category: 'custom',
          status: 'Active',
          active: true,
          adoptionThreshold: 100
        })
      }
      await window.transcendence.hud.setPreferences({ mode: 'compact', windowScale: 1, fontScale: 1, pinnedIdentityVoteIds: pins })
    })

    await expect(hud.locator('.focus-hud--compact')).toBeVisible({ timeout: 15_000 })
    await expect(hud.getByRole('button', { name: /click-through/i })).toHaveCount(0)
    await hud.getByRole('button', { name: 'Show identity adoption' }).click()
    const identityPanel = hud.getByRole('region', { name: 'Identity adoption progress' })
    await expect(identityPanel).toBeVisible()
    await expect(identityPanel.getByText('Pinned identity 5', { exact: true })).toBeVisible()
    await expect(identityPanel.locator('.hud-identity-copy span').first()).toHaveCSS('white-space', 'normal')
    expect(await identityPanel.locator('.hud-identity-list').evaluate((element) => ({ clientHeight: element.clientHeight, scrollHeight: element.scrollHeight, overflowY: getComputedStyle(element).overflowY }))).toMatchObject({ overflowY: 'visible' })
    expect(await identityPanel.locator('.hud-identity-list > details').count()).toBe(5)
    await identityPanel.getByRole('button', { name: 'Close identity adoption' }).click()
    await hud.getByRole('button', { name: 'View my Why' }).click()
    const whyPanel = hud.getByRole('region', { name: 'My Why / Drive Vacuum' })
    await expect(whyPanel).toBeVisible()
    await expect(whyPanel.getByText('Freedom', { exact: true })).toBeVisible()
    await expect(whyPanel.getByText('Family', { exact: true })).toBeVisible()
    await expect(whyPanel.getByText('Impact', { exact: true })).toBeVisible()
    await whyPanel.getByRole('button', { name: 'Close My Why' }).click()
    await expect.poll(() => hud.evaluate(async () => (await window.transcendence.workspace.listRecords('db_resistance')).length)).toBe(0)
    await hud.getByRole('button', { name: 'Log resistance' }).click()

    const panel = hud.getByRole('dialog', { name: 'Resistance logger' })
    await expect(panel).toBeVisible()
    await expect(panel.getByText('Freedom', { exact: true })).toBeVisible()
    await expect(panel.getByText('Family', { exact: true })).toBeVisible()
    await expect(panel.getByText('Impact', { exact: true })).toBeVisible()
    const surface = await panel.evaluate((element) => {
      const style = getComputedStyle(element)
      const alpha = style.backgroundColor.match(/^rgba?\([^,]+,[^,]+,[^,]+(?:,\s*([\d.]+))?\)$/)?.[1]
      return {
        backgroundAlpha: alpha === undefined ? 1 : Number(alpha),
        backdropFilter: style.backdropFilter,
        webkitBackdropFilter: style.getPropertyValue('-webkit-backdrop-filter'),
        boxShadow: style.boxShadow,
        filter: style.filter
      }
    })
    expect(surface.backgroundAlpha).toBeGreaterThanOrEqual(0.94)
    expect(surface.backdropFilter).not.toContain('blur')
    expect(surface.webkitBackdropFilter).not.toContain('blur')
    expect(surface.boxShadow).toBe('none')
    expect(surface.filter).toBe('none')
    await expect.poll(async () => (await hudNativeState(application))?.bounds.height, {
      timeout: 10_000,
      message: 'The Resistance HUD should fit within the compact safety cap.'
    }).toBeLessThanOrEqual(520)
    await expect.poll(() => hud.locator('.focus-hud').evaluate((root) => root.scrollHeight - window.innerHeight), {
      timeout: 10_000,
      message: 'The fitted Resistance HUD should not clip or scroll.'
    }).toBeLessThanOrEqual(2)

    await hud.getByRole('textbox', { name: 'Exact resistance thought' }).fill('I should watch one more video before starting.')
    await hud.getByRole('combobox', { name: 'Resistance type' }).selectOption('instant_gratification')
    await hud.getByRole('textbox', { name: 'What needs to be done' }).fill('Finish the execution rep that moves the goal.')
    await hud.getByRole('combobox', { name: 'Resistance Input Goal' }).selectOption('input_resistance_e2e')
    await panel.getByText('Execution reps', { exact: true }).click()
    await hud.getByRole('textbox', { name: 'Two-minute action' }).fill('Open the work and complete its first visible step.')
    await hud.getByRole('button', { name: 'Start 2-min rep' }).click()

    await expect.poll(() => hud.evaluate(async () => (await window.transcendence.hud.getSnapshot()).focus.active?.status), {
      timeout: 10_000
    }).toBe('running')
    const commitmentPanel = hud.getByRole('dialog', { name: 'Resistance felt — keep going' })
    await expect(commitmentPanel).toBeVisible()
    await expect(commitmentPanel.getByText('Open the work and complete its first visible step.', { exact: true })).toBeVisible()
    await expect(commitmentPanel.locator('time')).toHaveText(/(?:17[7-9]|180)s/)
    const started = await hud.evaluate(async () => {
      const snapshot = await window.transcendence.hud.getSnapshot()
      const records = await window.transcendence.workspace.listRecords('db_resistance')
      return { focusId: snapshot.focus.active?.id, records }
    })
    expect(started.focusId).toBeTruthy()
    expect(started.records).toHaveLength(1)
    expect(started.records[0]).toMatchObject({
      status: 'Failed',
      resistanceType: 'instant_gratification',
      exactThought: 'I should watch one more video before starting.',
      whatNeedsDone: 'Finish the execution rep that moves the goal.',
      inputGoalId: 'input_resistance_e2e',
      metricIds: ['metric_resistance_e2e'],
      twoMinuteAction: 'Open the work and complete its first visible step.',
      failed: true,
      defeated: false,
      focusSessionId: started.focusId
    })

    await commitmentPanel.getByRole('button', { name: 'Mark done' }).click()
    await expect(commitmentPanel).toBeHidden()
    const result = await hud.evaluate(async () => {
      const snapshot = await window.transcendence.hud.getSnapshot()
      const records = await window.transcendence.workspace.listRecords('db_resistance')
      return { focusId: snapshot.focus.active?.id, records }
    })
    expect(result.records[0]).toMatchObject({ status: 'Resolved', failed: false, defeated: true, resolved: true, focusSessionId: result.focusId })

    await hud.getByRole('button', { name: 'Resistance felt' }).click()
    const continuePanel = hud.getByRole('dialog', { name: 'Resistance felt — keep going' })
    await expect(continuePanel).toBeVisible()
    await expect(continuePanel.getByText('Do the rep now', { exact: true })).toBeVisible()
    await expect(continuePanel.getByText('Freedom', { exact: true })).toBeVisible()
    await expect(continuePanel.getByText('Family', { exact: true })).toBeVisible()
    await expect(continuePanel.getByText('Impact', { exact: true })).toBeVisible()
    await expect(continuePanel.locator('time')).toHaveText(/(?:2[8-9]|30)s/)
    const observed = await hud.evaluate(async () => {
      const snapshot = await window.transcendence.hud.getSnapshot()
      const records = await window.transcendence.workspace.listRecords('db_resistance')
      const productivity = snapshot.identities.find((identity) => identity.id === 'identity_productivity_executor')
      return { snapshot, records, productivity, midSession: records.find((record) => record.source === 'hud_mid_session') }
    })
    expect(observed.records).toHaveLength(2)
    expect(observed.midSession).toMatchObject({ status: 'Failed', failed: true, defeated: false, resolved: false, focusSessionId: result.focusId })
    expect(observed.snapshot.resistance.analytics).toMatchObject({ loggedToday: 2, overcameToday: 1, failedToday: 1 })
    expect(observed.productivity).toMatchObject({ reps: 1, todayReps: 1 })

    await continuePanel.getByRole('button', { name: 'Mark done' }).click()
    await expect(continuePanel).toBeHidden()
    const continued = await hud.evaluate(async () => {
      const snapshot = await window.transcendence.hud.getSnapshot()
      const records = await window.transcendence.workspace.listRecords('db_resistance')
      const identityLogs = await window.transcendence.entities.list('identityVoteLogs')
      return {
        snapshot,
        records,
        midSession: records.find((record) => record.source === 'hud_mid_session'),
        identityLogs: identityLogs.filter((log) => log.definitionId === 'identity_productivity_executor')
      }
    })
    expect(continued.snapshot.focus.active).toMatchObject({ id: result.focusId, status: 'running' })
    expect(continued.snapshot.resistance.analytics).toMatchObject({ loggedToday: 2, overcameToday: 2, failedToday: 0 })
    expect(continued.midSession).toMatchObject({ status: 'Resolved', failed: false, defeated: true, resolved: true, focusSessionId: result.focusId })
    expect(continued.identityLogs).toHaveLength(2)

    await hud.getByRole('button', { name: 'Resistance felt' }).click()
    const giveUpPanel = hud.getByRole('dialog', { name: 'Resistance felt — keep going' })
    await expect(giveUpPanel).toBeVisible()
    await giveUpPanel.getByRole('button', { name: 'GIVE UP' }).click()
    await expect(giveUpPanel).toBeHidden()
    const gaveUp = await hud.evaluate(async () => {
      const snapshot = await window.transcendence.hud.getSnapshot()
      const records = await window.transcendence.workspace.listRecords('db_resistance')
      return { snapshot, failed: records.find((record) => record.status === 'Failed') }
    })
    expect(gaveUp.failed).toMatchObject({ status: 'Failed', failed: true, defeated: false })
    expect(gaveUp.snapshot.resistance.analytics).toMatchObject({ loggedToday: 3, overcameToday: 2, failedToday: 1, overcomeRate: 66.7 })

    await hud.evaluate(async (id) => window.transcendence.workspace.archiveRecord('db_resistance', id), String(gaveUp.failed?.id))
    await expect.poll(() => hud.evaluate(async () => (await window.transcendence.hud.getSnapshot()).resistance.analytics.loggedToday)).toBe(2)
    await expect(hud.getByRole('button', { name: /Log resistance · 2 today/i })).toBeVisible()

    await hud.evaluate(() => window.transcendence.hud.setPreferences({ mode: 'expanded' }))
    await expect(hud.locator('.focus-hud--expanded')).toBeVisible()
    const resistanceCard = hud.locator('.hud-resistance-card')
    await expect(resistanceCard.getByText('Resistance training', { exact: true })).toBeVisible()
    await expect(resistanceCard).toContainText('This week')
    await expect(resistanceCard).toContainText('Overcame')
    await expect(resistanceCard).toContainText('Avg work after')

    await hud.getByRole('button', { name: 'Show identity adoption' }).click()
    const expandedIdentityPanel = hud.getByRole('region', { name: 'Identity adoption progress' })
    await expect(expandedIdentityPanel).toBeVisible()
    await expect(expandedIdentityPanel.getByText('Pinned identity 5', { exact: true })).toBeVisible()
    await expect(expandedIdentityPanel.locator('.hud-identity-list > details')).toHaveCount(5)
  } finally {
    await application.close()
    removeIsolatedUserData(userData)
  }
})
