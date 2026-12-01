/**
 * `ui/parallelAction.js` on a fixture page (D33 rule 8).
 *
 * The action is the one visible way into the parallel flow, so the three states
 * that matter are pinned here: available, unavailable with a reason, and absent
 * when the study records no overlap at all.
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {string} scenario */
async function open(page, scenario) {
  await page.goto(`parallelaction.html?case=${scenario}`);
  await page.waitForFunction(() => window.__done === true);
}

test('offers the sibling action when the source has a free lane', async ({ page }) => {
  await open(page, 'free');

  const action = page.locator('[data-slot="add-parallel"]');
  await expect(action).toBeVisible();
  await expect(action).toHaveText('Gleichzeitig…');
  await expect(action).not.toHaveAttribute('aria-disabled', 'true');
  await expect(page.locator('.t-hint')).toHaveCount(0);

  await action.click();
  expect(await page.evaluate(() => window.__parallel.added())).toBe(true);
});

test('keeps the action visible but explains a full time', async ({ page }) => {
  await open(page, 'full');

  const action = page.locator('[data-slot="add-parallel"]');
  await expect(action).toBeVisible();
  await expect(action).toHaveAttribute('aria-disabled', 'true');

  const reason = page.locator('#add-parallel-reason');
  await expect(reason).toBeVisible();
  await expect(reason).toHaveText(/2 Aktivitäten/);
  await expect(reason).toHaveText(/08:00/);
  await expect(action).toHaveAttribute('aria-describedby', 'add-parallel-reason');

  // An aria-disabled control stays focusable (so the reason is reachable) but
  // must not start the flow. Dispatch directly: Playwright's actionability
  // check treats aria-disabled as not actionable, which is the point.
  await action.dispatchEvent('click');
  expect(await page.evaluate(() => window.__parallel.added())).toBe(false);
  expect(await page.evaluate(() => document.activeElement?.id)).toBe('add-parallel-reason');
});

test('renders nothing when the study allows no overlap', async ({ page }) => {
  await open(page, 'none');

  await expect(page.locator('[data-slot="add-parallel"]')).toHaveCount(0);
  await expect(page.locator('.t-hint')).toHaveCount(0);
});
