import { expect, test } from '@playwright/test'

test('opens workspace modules and adapts navigation on mobile', async ({ page }) => {
  const password = process.env.DATAFORGE_DEMO_TEST_PASSWORD
  test.skip(!password, 'Set DATAFORGE_DEMO_TEST_PASSWORD to check the seeded workspace.')
  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto('/login')
  await page.getByLabel('Email address').fill('demo@example.com')
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in to workspace' }).click()
  await expect(page.getByRole('heading', { name: 'Recent pipeline runs' })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'Synthetic sales revenue', exact: true })).toBeVisible()
  if (process.env.DATAFORGE_CAPTURE_OVERVIEW) {
    await page.screenshot({ path: process.env.DATAFORGE_CAPTURE_OVERVIEW, fullPage: true })
  }

  const modules = [
    ['Datasets', 'Datasets'], ['Data sources', 'Data sources'], ['Pipelines', 'ETL pipelines'],
    ['Pipeline runs', 'Pipeline runs'], ['Data validation', 'Data validation'], ['Data cleaning', 'Data cleaning studio'],
    ['Transformations', 'Transformation builder'], ['Data quality', 'Data quality intelligence'],
    ['Job monitor', 'Job monitor'], ['Execution history', 'Execution history'], ['Reports', 'Reports center'],
    ['API keys', 'API keys'], ['Team management', 'Team management'], ['Settings', 'Settings'],
    ['Documentation', 'Documentation & API reference'],
  ]
  const navigation = page.getByRole('navigation', { name: 'Main navigation' })
  for (const [link, heading] of modules) {
    await navigation.getByRole('link', { name: link, exact: true }).click()
    await expect(page.getByRole('heading', { name: heading, exact: true, level: 1 })).toBeVisible()
  }

  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await navigation.getByRole('link', { name: 'Datasets', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Datasets', exact: true, level: 1 })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
