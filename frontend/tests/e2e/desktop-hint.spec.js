/**
 * The desktop starter hint in the activity panel.
 *
 * Phones have the floating add button; at 1200px and above the panel needs one
 * quiet line telling a first-time participant where to begin. It must not cover
 * the timeline, must disappear after the first saved activity, and a dismissal
 * survives the next page load.
 */
import { test, expect } from '@playwright/test';
import { clearActivities, isPhone, openDiary } from './helpers.js';

const PID = 'diary_02';

test.describe('desktop starter hint', () => {
  test.beforeEach(async ({ request }) => clearActivities(request, PID));
  test.afterEach(async ({ request }) => clearActivities(request, PID));

  test('shows on an empty desktop diary and stays dismissed after reload', async ({
    page,
  }, testInfo) => {
    await openDiary(page, PID);
    const hint = page.locator('[data-slot="first-hint"]');

    if (isPhone(testInfo)) {
      // The phone has the FAB instead; the same template is mounted in the
      // dialog, so the hint must stay hidden there.
      await expect(hint).toBeHidden();
      return;
    }

    await expect(hint).toBeVisible();
    await expect(hint.locator('p')).not.toBeEmpty();

    await hint.locator('[data-slot="first-hint-dismiss"]').click();
    await expect(hint).toBeHidden();

    await page.reload();
    await expect
      .poll(() => page.evaluate(() => window.location.hash))
      .toBe('#/diary');
    await expect(page.locator('#days .t-timeline-day')).toHaveCount(7);
    await expect(page.locator('[data-slot="first-hint"]')).toBeHidden();
  });

  test('disappears after the first saved activity', async ({ page }, testInfo) => {
    test.skip(isPhone(testInfo), 'phones never show the hint');

    await openDiary(page, PID);
    await expect(page.locator('[data-slot="first-hint"]')).toBeVisible();

    await page
      .locator(
        '.t-activity-group[data-group="catalogue"] .t-activity[data-activity-code="1101"]'
      )
      .click();
    await page.locator('[data-slot="actions"] .t-btn--primary').click();

    await expect(page.locator('[data-slot="first-hint"]')).toBeHidden();
  });
});
