/**
 * `ui/views/welcome.js` on a fixture page (D33 rule 8).
 *
 * A parent filling in several diaries should see which children and in which
 * order before starting, not discover it child by child. A self-report visitor
 * gets the same page without that block.
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {string} [mode] */
async function open(page, mode = 'proxy') {
  await page.goto(`welcome.html?mode=${mode}`);
  await page.waitForFunction(() => window.__done === true);
}

test('a proxy study names the children in the order they will be filled in', async ({ page }) => {
  await open(page, 'proxy');

  await expect(page.locator('.t-welcome__children-title')).toHaveText(
    'You will fill in a diary for these 2 children, in this order:'
  );
  await expect(page.locator('.t-welcome__children-list li')).toHaveText(['Ada', 'Bo']);
});

test('a self-report study has no children block', async ({ page }) => {
  await open(page, 'self');

  await expect(page.locator('.t-welcome__children')).toHaveCount(0);
});
