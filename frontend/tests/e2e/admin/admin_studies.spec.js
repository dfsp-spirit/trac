import { test, expect } from '@playwright/test';

/**
 * The Studies page is the dashboard's new browse/manage destination. The
 * fixtures are seeded, so this only checks the controls and the link into a
 * study; the scoping itself is covered by the backend integration tests.
 */
const ADMIN_BASE_URL =
  process.env.PLAYWRIGHT_ADMIN_BASE_URL || 'http://127.0.0.1:3000/tud_backend';
const ADMIN_USER =
  process.env.PLAYWRIGHT_ADMIN_USER || 'timeusediary_api_admin';
const ADMIN_PASS =
  process.env.PLAYWRIGHT_ADMIN_PASS || 'timeusediary_api_admin_password';

test.beforeEach(async ({ page }) => {
  test.skip(
    !ADMIN_USER || !ADMIN_PASS,
    'Set PLAYWRIGHT_ADMIN_USER and PLAYWRIGHT_ADMIN_PASS to run admin e2e tests.'
  );
  const auth = Buffer.from(`${ADMIN_USER}:${ADMIN_PASS}`).toString('base64');
  await page.context().setExtraHTTPHeaders({
    Authorization: `Basic ${auth}`,
  });
});

test('overview stat card opens the Studies page', async ({ page }) => {
  await page.goto(`${ADMIN_BASE_URL}/admin`, { waitUntil: 'domcontentloaded' });
  await expect(page.locator('h1')).toContainText('Admin Overview');

  await page.getByRole('link', { name: 'Studies', exact: true }).first().click();
  await expect(page).toHaveURL(/\/admin\/studies/);
  await expect(page.locator('h1')).toContainText('Studies');
});

test('Studies page searches and filters without reloading', async ({ page }) => {
  await page.goto(`${ADMIN_BASE_URL}/admin/studies`, {
    waitUntil: 'domcontentloaded',
  });
  await expect(page.locator('h1')).toContainText('Studies');
  await expect(page.locator('.admin-nav a.active')).toHaveText('Studies');

  const rows = page.locator('[data-study-row]');
  test.skip((await rows.count()) === 0, 'No studies seeded for the admin e2e run.');
  await expect(rows.first()).toBeVisible();

  // Report mode is a small column of its own: Proxy or Self.
  await expect(page.locator('th', { hasText: 'Mode' })).toBeVisible();
  const modes = await rows.evaluateAll((items) =>
    items.map((item) => item.dataset.studyMode)
  );
  expect(modes.every((mode) => mode === 'self' || mode === 'proxy')).toBe(true);
  const firstMode = await rows.first().locator('td').nth(2).innerText();
  expect(['Self-report', 'Proxy']).toContain(firstMode.trim());

  const search = page.locator('[data-study-search-input]');
  await search.fill('default');
  await expect(page.locator('[data-study-short="default"]')).toBeVisible();

  await search.fill('no-such-study-xyz');
  await expect(page.locator('#studiesNoResults')).toBeVisible();
  await expect(rows.first()).toBeHidden();

  await search.fill('');
  await expect(rows.first()).toBeVisible();

  const status = page.locator('[data-study-status-filter]');
  await status.selectOption('ended');
  // Whatever the fixture mix is, the count must agree with the number of rows
  // the filter left visible.
  const visible = await rows.evaluateAll((items) =>
    items.filter((item) => !item.hidden).length
  );
  const count = await page.locator('#studiesFilterCount').innerText();
  expect(count).toContain(String(visible));

  await status.selectOption('all');
  await expect(rows.first()).toBeVisible();
});

test('server message editor is a disclosure', async ({ page }) => {
  await page.goto(`${ADMIN_BASE_URL}/admin`, { waitUntil: 'domcontentloaded' });

  const details = page.locator('[data-message-form="server"]');
  if (!(await details.count())) return;

  const before = await details.evaluate((el) => el.open);
  await details.locator('summary').click();
  await expect(details).toHaveJSProperty('open', !before);
});
