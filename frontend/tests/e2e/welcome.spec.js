/**
 * The welcome page and the explicit Start action.
 *
 * A participant who has not started sees the introduction first. Clicking Start
 * records the start on the server; a reload must not show the page again. The
 * open pilot fixture is used with a fresh participant id, so the test does not
 * depend on (or mutate) any shared fixture participant.
 */
import { test, expect } from '@playwright/test';
import { BASE_URL } from './helpers.js';

const STUDY = 'pilot_mpiae_01_open';

/** @param {import('@playwright/test').Page} page */
function currentHash(page) {
  return page.evaluate(() => window.location.hash);
}

test.describe('welcome page', () => {
  test('a new participant starts explicitly and does not see welcome again', async ({
    page,
  }) => {
    const pid = `welcome_${Date.now()}_${Math.floor(Math.random() * 1000)}`;
    await page.goto(`${BASE_URL}?study=${STUDY}&pid=${pid}&lang=en`);

    await expect.poll(() => currentHash(page)).toBe('#/welcome');
    await expect(page.locator('.t-page__title')).toHaveText('Welcome');
    await expect(page.locator('.t-page__lead')).toHaveText(
      'Thank you for considering joining the study:',
    );
    await expect(page.locator('.t-welcome__study-title')).toBeVisible();
    await expect(page.locator('.t-welcome__study-description')).toContainText(
      'Pilot study TimeUse for adults at MPIAE, open',
    );
    await expect(page.locator('.t-welcome__next-title')).toHaveText('What’s next');
    await expect(page.locator('.t-welcome__step')).toHaveText([
      'Consent',
      'Study instructions',
      'Your diary',
    ]);
    // The welcome page uses the shared page frame, so the diary shell stays
    // hidden and the app-owned footer is available on desktop.
    await expect(page.locator('.t-shell')).toBeHidden();
    await expect(page.locator('.t-page__actions .t-btn--primary')).toHaveText('Start');

    await page.locator('.t-page__actions .t-btn--primary').click();
    // This pilot requires consent, so the next stage is the consent page.
    await expect.poll(() => currentHash(page)).toBe('#/consent');

    await page.reload();
    await expect.poll(() => currentHash(page)).toBe('#/consent');
  });
});
