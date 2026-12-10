/**
 * `ui/feedbackDialog.js` on a fixture page (D33 rule 8).
 *
 * The dialog is optional per study, but when it exists the participant must be
 * able to send either a message or just a topic, and a retry must keep the typed
 * words. The fixture records the payload the real client would POST.
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page */
async function open(page) {
  await page.goto('feedbackdialog.html');
  await page.waitForFunction(() => window.__done === true);
  await page.locator('#opener').click();
}

const dialog = (page) => page.locator('#feedback-dialog');
const message = (page) => page.locator('#feedback-message');
const category = (page) => page.locator('#feedback-category');
const send = (page) => page.locator('#feedback-dialog .t-btn--primary');

test('opens with the privacy note and nothing to send', async ({ page }) => {
  await open(page);
  await expect(dialog(page)).toHaveAttribute('open', '');
  await expect(dialog(page).locator('h2')).toHaveText('Feedback zur App');
  await expect(dialog(page)).toContainText('ohne Ihre Teilnehmer-ID');
  await expect(message(page)).toBeFocused();
  await expect(send(page)).toBeDisabled();
  await expect(category(page).locator('option')).toHaveCount(6);
});

test('a typed message is trimmed and sent with the context', async ({ page }) => {
  await open(page);
  await message(page).fill('  Die Aktivitätsliste war auf dem Handy schwer zu finden.  ');
  await expect(send(page)).toBeEnabled();
  await send(page).click();

  await expect(dialog(page)).not.toHaveAttribute('open', '');
  const submitted = await page.evaluate(() => window.__submitted);
  expect(submitted).toMatchObject({
    source: 'menu',
    stage: 'diary',
    viewport_class: 'phone',
    language: 'de',
    app_version: '0.35.0',
    message: 'Die Aktivitätsliste war auf dem Handy schwer zu finden.',
  });
  expect(submitted.client_uuid).toMatch(/^[0-9a-f-]{36}$/);
});

test('a topic alone is enough', async ({ page }) => {
  await open(page);
  await category(page).selectOption('technical_problem');
  await expect(send(page)).toBeEnabled();
  await send(page).click();

  const submitted = await page.evaluate(() => window.__submitted);
  expect(submitted.category).toBe('technical_problem');
  expect(submitted.message).toBeUndefined();
});

test('a refused send keeps the words and shows the server message', async ({ page }) => {
  await open(page);
  await page.evaluate(() => {
    window.__fail = true;
  });
  await message(page).fill('Bitte prüfen.');
  await category(page).selectOption('other');
  await send(page).click();

  await expect(dialog(page)).toHaveAttribute('open', '');
  await expect(dialog(page)).toContainText('Diese Studie sammelt kein Feedback');
  await expect(message(page)).toHaveValue('Bitte prüfen.');
  await expect(category(page)).toHaveValue('other');
});

test('Escape closes without submitting', async ({ page }) => {
  await open(page);
  await page.keyboard.press('Escape');
  await expect(dialog(page)).not.toHaveAttribute('open', '');
  expect(await page.evaluate(() => window.__submitted)).toBeUndefined();
});
