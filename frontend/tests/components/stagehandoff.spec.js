/**
 * The stage machine's between-children handoff (proxy studies).
 *
 * Submitting one child leaves the server stage at `diary` again for the next
 * child. The stage machine must not keep the previous child's diary mounted:
 * it shows the handoff page, and only the parent's choice mounts the next
 * diary. These tests pin that ordering, which is the difference between "Bo's
 * empty diary" and "Ada's submitted diary with Bo's name in the topbar".
 */
import { test, expect } from '@playwright/test';

test.describe('stage machine proxy handoff', () => {
  test('does not mount the next diary before the parent chooses', async ({ page }) => {
    await page.goto('stagehandoff.html');

    await expect.poll(() => page.evaluate(() => window.__enters)).toEqual([false]);

    await page.evaluate(() => window.__next());

    await expect(page.locator('.t-page__title')).toHaveText('Next: Bo');
    // The next child's diary has not been loaded yet: the handoff is the only
    // thing on screen until the parent picks copy or blank.
    await expect.poll(() => page.evaluate(() => window.__enters)).toEqual([false]);
    await expect.poll(() => page.evaluate(() => window.__hostHidden())).toBe(false);
  });

  test('copying mounts the next diary with a reset', async ({ page }) => {
    await page.goto('stagehandoff.html');
    // The module may still be evaluating when `goto` resolves (the other tests
    // poll for `__enters` first, which hides the same race).
    await expect.poll(() => page.evaluate(() => typeof window.__next)).toBe('function');
    await page.evaluate(() => window.__next());

    await page.locator('.t-page__actions .t-btn--primary').click();

    await expect.poll(() => page.evaluate(() => window.__copied())).toBe(true);
    await expect.poll(() => page.evaluate(() => window.__enters)).toEqual([false, true]);
    // The next diary is seeded: the diary page must not invite a submit.
    await expect.poll(() => page.evaluate(() => window.__seeds)).toEqual([false, true]);
    await expect.poll(() => page.evaluate(() => window.__hostHidden())).toBe(true);
  });

  test('starting empty mounts the next diary without copying', async ({ page }) => {
    await page.goto('stagehandoff.html');
    await expect.poll(() => page.evaluate(() => typeof window.__next)).toBe('function');
    await page.evaluate(() => window.__next());

    await page.locator('.t-page__actions .t-btn--secondary').click();

    await expect.poll(() => page.evaluate(() => window.__copied())).toBe(false);
    await expect.poll(() => page.evaluate(() => window.__enters)).toEqual([false, true]);
    await expect.poll(() => page.evaluate(() => window.__seeds)).toEqual([false, false]);
  });
});
