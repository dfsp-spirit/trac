/**
 * The page between two proxy children (D33 rule 8).
 *
 * The page is the only place that explains the transition and offers the copy;
 * these tests cover the four states the server can produce (copy available,
 * nothing to copy, copying disabled, copy failed) and the configured text.
 */
import { test, expect } from '@playwright/test';

test.describe('proxy handoff view', () => {
  test('names the next child and offers the previous entries', async ({ page }) => {
    await page.goto('proxyhandoff.html');

    await expect(page.locator('.t-page__eyebrow')).toHaveText('Fixture study');
    await expect(page.locator('.t-page__title')).toHaveText('Next: Bo');
    await expect(page.locator('.t-page__lead')).toHaveText('1 of 2 children completed');
    await expect(page.locator('.t-prose')).toContainText('the diary for Ada is complete');
    await expect(page.locator('.t-page__actions .t-btn--primary')).toHaveText(
      'Use Ada\'s entries as a starting point'
    );
    await expect(page.locator('.t-page__actions .t-btn--secondary')).toHaveText(
      'Start with an empty diary'
    );
  });

  test('copying calls the server and then leaves the page', async ({ page }) => {
    await page.goto('proxyhandoff.html');

    await page.locator('.t-page__actions .t-btn--primary').click();

    await expect.poll(() => page.evaluate(() => window.__copied())).toBe(true);
    await expect.poll(() => page.evaluate(() => window.__started)).toBe(1);
    // The parent chose the copy, so the next diary opens as seeded.
    await expect.poll(() => page.evaluate(() => window.__startOptions)).toEqual({ seeded: true });
    await expect.poll(() => page.evaluate(() => window.__active())).toBe(false);
  });

  test('starting empty leaves the page without copying', async ({ page }) => {
    await page.goto('proxyhandoff.html');

    await page.locator('.t-page__actions .t-btn--secondary').click();

    await expect.poll(() => page.evaluate(() => window.__started)).toBe(1);
    await expect.poll(() => page.evaluate(() => window.__copied())).toBe(false);
    await expect.poll(() => page.evaluate(() => window.__startOptions)).toEqual({});
  });

  test('there is only a start button when the previous diary is empty', async ({ page }) => {
    await page.goto('proxyhandoff.html?mode=none');

    await expect(page.locator('.t-page__actions .t-btn--primary')).toHaveText(
      'Start the diary for Bo'
    );
    await expect(page.locator('.t-page__actions .t-btn--secondary')).toHaveCount(0);
    await expect(page.locator('.t-hint')).toContainText(
      'There are no entries to copy from the diary for Ada.'
    );
  });

  test('copying can be turned off for a study', async ({ page }) => {
    await page.goto('proxyhandoff.html?mode=disabled');

    await expect(page.locator('.t-page__actions .t-btn--primary')).toHaveText(
      'Start the diary for Bo'
    );
    await expect(page.locator('.t-page__actions .t-btn--secondary')).toHaveCount(0);
    await expect(page.locator('.t-hint')).toContainText(
      'Copying the previous diary is not available for this study.'
    );
  });

  test('a failed copy keeps the choice on the page', async ({ page }) => {
    await page.goto('proxyhandoff.html?mode=fail');

    const copy = page.locator('.t-page__actions .t-btn--primary');
    await copy.click();

    await expect(page.locator('.t-notice')).toBeVisible();
    await expect(page.locator('.t-notice')).toContainText('Could not copy the entries');
    await expect(copy).toBeEnabled();
    await expect(copy).toHaveText('Use Ada\'s entries as a starting point');
    await expect.poll(() => page.evaluate(() => window.__started)).toBe(0);
  });

  test('uses the study text with the child names substituted', async ({ page }) => {
    await page.goto('proxyhandoff.html?mode=configured');

    await expect(page.locator('.t-prose')).toHaveText('Custom text for Ada and Bo.');
  });
});
