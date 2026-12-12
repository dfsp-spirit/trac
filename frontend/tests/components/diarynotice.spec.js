/**
 * `ui/diaryNotice.js` on a fixture page (D33 rule 8): the one line above the
 * timeline.
 *
 * A complete week offers the submit action - except right after a sibling's
 * diary was copied into it. That week is complete by construction, and inviting
 * a submit then answers the question the copy page just asked ("please adapt
 * it") with a one-tap "done".
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {string} [mode] */
async function open(page, mode = 'ready') {
  await page.goto(`diarynotice.html?mode=${mode}`);
  await page.waitForFunction(() => window.__done === true);
}

test('a complete week offers the submit action', async ({ page }) => {
  await open(page, 'ready');

  await expect(page.locator('.t-notice__title')).toHaveText('All days are complete');
  const action = page.locator('.t-notice .t-btn');
  await expect(action).toHaveText('Submit diary');
  await action.click();
  await expect.poll(() => page.evaluate(() => window.__reviewed)).toBe(1);
});

test('a freshly copied week asks for adaptation instead of offering a submit', async ({ page }) => {
  await open(page, 'seeded');

  await expect(page.locator('.t-notice__title')).toHaveText('These entries are a copy');
  await expect(page.locator('.t-notice')).toContainText(
    'Please go through every day and adapt them before you submit.'
  );
  // No action at all: the next thing the parent should do is edit, not send.
  await expect(page.locator('.t-notice .t-btn')).toHaveCount(0);
  await expect(page.locator('.t-notice [role="button"]')).toHaveCount(0);
});
