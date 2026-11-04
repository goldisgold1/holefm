import { _electron as electron, expect, test, type ElectronApplication, type Page } from '@playwright/test'
import { lstatSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'

function removeProfile(path: string): void {
  const target = resolve(path)
  const details = lstatSync(target)
  if (dirname(target) !== resolve(tmpdir()) || !basename(target).startsWith('transcendence-accounting-e2e-') || !details.isDirectory() || details.isSymbolicLink()) {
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

test('records weekly platform income and leaves Wi-Fi sync stopped outside Accounting', async () => {
  const userData = mkdtempSync(join(tmpdir(), 'transcendence-accounting-e2e-'))
  const application = await electron.launch({ args: ['.'], env: { ...process.env, NODE_ENV: 'test', TRANSCENDENCE_USER_DATA: userData } })
  try {
    const page = await mainWindow(application)
    await page.evaluate(() => { window.location.hash = '#/accounting' })
    await expect(page.getByRole('heading', { name: 'Accounting', exact: true })).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText('Dropfans Balance', { exact: true })).toBeVisible()
    await expect(page.getByText('Crypto USDT', { exact: true })).toBeVisible()
    await page.getByRole('button', { name: 'Income', exact: true }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Description').fill('Dropfans weekly gross')
    await dialog.getByLabel('Account').selectOption('account_dropfans_usd')
    await dialog.getByLabel('income category').selectOption({ label: 'Revenue' })
    await dialog.getByLabel('Amount', { exact: true }).fill('5000')
    await dialog.getByRole('button', { name: 'Post transaction' }).click()
    await expect(page.getByText('Dropfans weekly gross', { exact: true })).toBeVisible()
    await expect(page.getByText('$5,000.00', { exact: true }).first()).toBeVisible()

    await page.getByRole('button', { name: 'Setup' }).click()
    const setup = page.getByRole('dialog')
    const categoryForm = setup.locator('form').filter({ hasText: 'Add category' })
    await categoryForm.getByLabel('Name').fill('Marketing tests')
    await categoryForm.getByLabel('Type').selectOption('expense')
    await categoryForm.getByRole('button', { name: 'Add category' }).click()
    await expect(setup.getByText('Marketing tests · expense', { exact: true })).toBeVisible()
    await page.keyboard.press('Escape')

    await page.getByRole('button', { name: 'Expense', exact: true }).click()
    const expenseDialog = page.getByRole('dialog')
    await expenseDialog.getByLabel('Description').fill('Ad experiment')
    await expenseDialog.getByLabel('Account').selectOption('account_dropfans_usd')
    await expect(expenseDialog.getByLabel('expense category').locator('option', { hasText: 'Marketing tests' })).toHaveCount(1)
    await expenseDialog.getByLabel('expense category').selectOption({ label: 'Marketing tests' })
    await expenseDialog.getByLabel('Amount', { exact: true }).fill('25')
    await expenseDialog.getByRole('button', { name: 'Post transaction' }).click()
    const expenseRow = page.locator('tr').filter({ hasText: 'Ad experiment' }).first()
    await expenseRow.getByRole('button', { name: 'Reverse' }).click()
    await expect(page.locator('tr').filter({ hasText: 'Ad experiment' }).getByRole('button', { name: /Delete/ }).first()).toBeVisible()
    page.once('dialog', (dialog) => void dialog.accept())
    await page.locator('tr').filter({ hasText: 'Ad experiment' }).getByRole('button', { name: /Delete/ }).first().click()
    await expect(page.getByText('Ad experiment', { exact: true })).toHaveCount(0)

    await page.getByLabel('Display currency').selectOption('VND')
    await expect(page.getByText(/₫/).first()).toBeVisible()
    await expect(page.getByRole('heading', { name: 'USD ↔ VND converter' })).toBeVisible()
    await page.getByRole('button', { name: 'KPI settings' }).click()
    const kpiDialog = page.getByRole('dialog')
    await expect(kpiDialog.getByRole('heading', { name: 'Accounting KPI settings' })).toBeVisible()
    await kpiDialog.getByLabel('Accounting total').selectOption('gross_income')
    const metricSelect = kpiDialog.getByLabel('Update this metric')
    const metricValue = await metricSelect.locator('option').nth(1).getAttribute('value')
    if (!metricValue) throw new Error('Expected at least one metric for Accounting KPI mapping.')
    await metricSelect.selectOption(metricValue)
    await kpiDialog.getByRole('button', { name: 'Add mapping' }).click()
    await expect(kpiDialog.getByText('gross income', { exact: true })).toBeVisible()
    await page.keyboard.press('Escape')
    await page.screenshot({ path: 'output/accounting-page.png', fullPage: true })
    await page.evaluate(() => { window.location.hash = '#/' })
    await expect.poll(() => page.evaluate(() => window.transcendence.accounting.dashboard().then((value) => value.sync.active)), { timeout: 5_000 }).toBe(false)
  } finally {
    await application.close()
    removeProfile(userData)
  }
})
