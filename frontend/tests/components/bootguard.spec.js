/**
 * `js/boot-guard.js` on a fixture page (D33 rule 8).
 *
 * The watchdog is the last line of defence: it has to report a module that threw
 * while the app was evaluated, a `trac:boot-failed` with a contact address, and
 * it must stay out of the way once the app says it is ready.
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {string} [mode] */
async function open(page, mode = 'ready') {
  await page.goto(`bootguard.html?mode=${mode}`);
}

test('a module that throws while starting reveals the failure panel', async ({ page }) => {
  await open(page, 'throw');
  const panel = page.locator('.t-boot-error');
  await expect(panel).toBeVisible();
  await expect(panel).toHaveAttribute('role', 'alert');
  await expect(panel.locator('.t-boot-error__title')).toHaveText(/could not start/i);
  await expect(panel.locator('pre')).toContainText('Fixture: the app exploded');
  // The German sentence is there too: the locale files may be what failed.
  await expect(panel).toContainText('Diese App konnte nicht gestartet werden');
});

test('a boot failure from the app names the contact address', async ({ page }) => {
  await open(page, 'fail');
  const panel = page.locator('.t-boot-error');
  await expect(panel).toBeVisible();
  await expect(panel.locator('.t-boot-error__contact a')).toHaveAttribute(
    'href',
    'mailto:support@example.org'
  );
  await expect(panel.locator('pre')).toContainText('apiBaseUrl');
});

test('a ready app shows no panel', async ({ page }) => {
  await open(page);
  await expect(page.locator('.t-boot-error')).toHaveCount(0);
});

test('a late ready removes a panel shown while starting', async ({ page }) => {
  await open(page, 'fail-then-ready');
  await expect(page.locator('.t-boot-error')).toBeVisible();
  await expect(page.locator('.t-boot-error')).toHaveCount(0);
});
