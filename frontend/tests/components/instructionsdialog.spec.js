/**
 * `ui/instructionsDialog.js` on a fixture page (D33 rule 8).
 *
 * The dialog shows the study's instructions again without leaving the diary, so
 * what matters here is that it renders the same text as the instructions page
 * (with the heading offset the dialog's own `h2` requires), that it offers no
 * completion control, and that a study without instructions opens nothing.
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {string} [query] */
async function open(page, query = '') {
  await page.goto(`instructionsdialog.html${query}`);
  await page.waitForFunction(() => window.__done === true);
  await page.locator('#opener').click();
}

test('shows the study title and its Markdown, with no completion control', async ({ page }) => {
  await open(page);

  const dialog = page.locator('#instructions-dialog');
  await expect(dialog).toHaveAttribute('open', '');
  await expect(dialog.locator('.t-modal__head h2')).toHaveText('Fixture: Anleitung');
  await expect(dialog.locator('.t-prose').nth(0)).toContainText('Fixture: Einleitung');
  await expect(dialog.locator('.t-prose ol li')).toHaveCount(2);
  // Offset 2: the dialog title is the h2, so a study `#` becomes an h3 and the
  // deeper `####` cannot jump a level.
  await expect(dialog.locator('.t-prose h3')).toHaveText('Fixture: Anleitung');
  await expect(dialog.locator('.t-prose h4')).toHaveText('Hinweis');
  // Reading again is not a decision: there is no button to complete anything.
  await expect(dialog.locator('.t-btn')).toHaveCount(0);
});

test('falls back to the translated title when the study ships none', async ({ page }) => {
  await open(page, '?title=0');
  await expect(page.locator('#instructions-dialog .t-modal__head h2')).toHaveText('Anleitung');
});

test('a study without instructions text opens nothing', async ({ page }) => {
  await open(page, '?empty=1');
  await expect(page.locator('#instructions-dialog')).not.toHaveAttribute('open', '');
  expect(await page.evaluate(() => window.__opened)).toBe(false);
});

test('Escape closes it and returns focus to the opener', async ({ page }) => {
  await open(page);
  await expect(page.locator('#instructions-dialog')).toHaveAttribute('open', '');

  await page.keyboard.press('Escape');
  await expect(page.locator('#instructions-dialog')).not.toHaveAttribute('open', '');
  await expect(page.locator('#opener')).toBeFocused();
});
