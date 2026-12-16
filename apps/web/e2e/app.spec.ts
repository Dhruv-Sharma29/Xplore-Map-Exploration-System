import { expect, test } from '@playwright/test'

test('replaying a bundled sample lifts the fog and visits zones, with no API', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text())) // e.g. MapLibre worker failures
  await page.goto('/')
  await expect(page.getByTestId('map')).toBeVisible()
  await expect(page.getByTestId('cells')).toHaveText('0')

  await page.getByTestId('sample').selectOption({ label: 'Walk: Railway Station → Paltan Bazaar (synthetic)' })
  await page.getByLabel('Playback speed').selectOption('300')
  await expect(page.getByRole('button', { name: 'Replay', exact: true })).toBeVisible({ timeout: 30_000 }) // finished

  expect(Number(await page.getByTestId('cells').textContent())).toBeGreaterThan(5)
  await expect(page.getByTestId('visited')).not.toHaveText('0')
  await expect(page.getByText(/kept\./)).toBeVisible()
  await expect(page.locator('.zones').getByText('Paltan Bazaar corridor')).toBeVisible()
  await expect(page.locator('.quests > li')).toHaveCount(13)
  expect(errors).toEqual([])
})

test('a bad GPX file shows an error instead of crashing', async ({ page }) => {
  await page.goto('/')
  await page.locator('input[type=file]').setInputFiles({ name: 'bad.gpx', mimeType: 'application/gpx+xml', buffer: Buffer.from('<gpx><trk>') })
  await expect(page.getByRole('alert')).toBeVisible()
})

test('live walk with mocked GPS reveals cells and queues them offline', async ({ page, context }) => {
  await context.grantPermissions(['geolocation'])
  await context.setGeolocation({ latitude: 30.3243, longitude: 78.0419, accuracy: 8 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Walk live' }).click()
  await page.getByRole('button', { name: 'On foot' }).click()
  await page.getByRole('button', { name: 'Start walk' }).click()
  for (let i = 1; i <= 12; i++) {
    await page.waitForTimeout(400)
    await context.setGeolocation({ latitude: 30.3243 + i * 0.0003, longitude: 78.0419, accuracy: 8 })
  }
  await expect(page.getByText(/GPS ±8 m/)).toBeVisible()
  await page.getByRole('button', { name: 'Stop walk' }).click()
  // no API is running, so the walk stays in the IndexedDB queue
  await expect(page.getByText(/1 batch queued/)).toBeVisible()
  expect(Number(await page.getByTestId('cells').textContent())).toBeGreaterThan(0)
})
