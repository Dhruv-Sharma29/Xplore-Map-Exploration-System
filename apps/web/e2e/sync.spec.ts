import { expect, test } from '@playwright/test'

// Needs the real API (docker compose) and a build with VITE_API_URL pointing at it.
// Run:  E2E_API_URL=http://localhost:8000 npx playwright test e2e/sync.spec.ts
const API = process.env.E2E_API_URL
test.skip(!API, 'E2E_API_URL not set')

test('signed-in walk syncs explored cells to the API and drains the queue', async ({ page, context }) => {
  const email = `e2e-${Date.now()}@example.com`
  await context.grantPermissions(['geolocation'])
  await context.setGeolocation({ latitude: 30.3243, longitude: 78.0419, accuracy: 8 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Walk live' }).click()
  await page.getByPlaceholder('Email').fill(email)
  await page.getByPlaceholder('Password').fill('correct-horse-9')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Signed in.')).toBeVisible()

  await page.getByRole('button', { name: 'Start walk' }).click()
  for (let i = 1; i <= 10; i++) {
    await page.waitForTimeout(400)
    await context.setGeolocation({ latitude: 30.3243 + i * 0.0003, longitude: 78.0419, accuracy: 8 })
  }
  const uploaded = page.waitForResponse((r) => r.url().endsWith('/batches') && r.request().method() === 'POST')
  await page.getByRole('button', { name: 'Stop walk' }).click()
  expect((await uploaded).status()).toBe(200)
  await expect(page.getByText(/0 batches queued/)).toBeVisible()

  const token = await page.evaluate(() => localStorage.getItem('xplore-token'))
  const cells = await (await fetch(`${API}/me/cells`, { headers: { Authorization: `Bearer ${token}` } })).json()
  expect(cells.length).toBeGreaterThan(0)

  // clean up: delete the test account through the UI
  page.once('dialog', (d) => d.accept())
  await page.getByRole('button', { name: 'Delete account' }).click()
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible()
})
