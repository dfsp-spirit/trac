/**
 * The range the add-activity form is holding, previewed on the timeline.
 *
 * On a wide screen the form and the timeline sit side by side, so "where would
 * this land?" is answered in place instead of only in the form's mini strip.
 * What this pins: the preview follows the fields and the day, it looks unsaved
 * (dashed, grey) and is not a click target, it exists only while something is
 * being created (an edit already has its own block), and it goes away when the
 * form is left or the entry is saved.
 *
 * Below 1200px the panel is a modal over the timeline, so the preview is not
 * drawn at all - hence the phone skip.
 */
import { test, expect } from '@playwright/test';
import {
  addSchlafen,
  chooseActivity,
  clearActivities,
  isPhone,
  openDiary,
  setTime,
} from './helpers.js';

const PID = 'diary_02';

/** @param {import('@playwright/test').Page} page */
const preview = (page) => page.locator('.t-event--pending');

/** @param {import('@playwright/test').Page} page @param {number} dayIndex */
const previewOnDay = (page, dayIndex) =>
  page.locator(`.t-timeline-day[data-day-index="${dayIndex}"] .t-event--pending`);

test.describe('pending range on the timeline', () => {
  test.beforeEach(async ({ request }) => clearActivities(request, PID));
  test.afterEach(async ({ request }) => clearActivities(request, PID));

  test('follows the fields and the day, and looks unsaved', async ({ page }, testInfo) => {
    test.skip(isPhone(testInfo), 'the form covers the timeline below 1200px');
    await openDiary(page, PID);

    await chooseActivity(page, 1101);
    await expect(preview(page)).toHaveCount(1);
    // A glance, not a source, and nothing to click: the block is a div.
    await expect(preview(page)).toHaveAttribute('aria-hidden', 'true');
    await expect(preview(page).locator('.t-event__btn')).toHaveCSS(
      'border-top-style',
      'dashed'
    );
    // Nothing is stored yet, so no real block exists.
    await expect(page.locator('.t-event__btn[data-uuid]')).toHaveCount(0);

    await setTime(page, '#form-start', 480);
    await setTime(page, '#form-end', 540);
    await expect(preview(page)).toContainText('Schlafen');
    await expect(preview(page).locator('.t-event__time')).toHaveText(/08:00\s*–\s*09:00/);

    // Retiming redraws it in place.
    await setTime(page, '#form-end', 600);
    await expect(preview(page).locator('.t-event__time')).toHaveText(/08:00\s*–\s*10:00/);

    // Another day moves it there, and only there.
    await page.locator('#form-day').selectOption('1');
    await expect(previewOnDay(page, 0)).toHaveCount(0);
    await expect(previewOnDay(page, 1)).toHaveCount(1);

    // Saving turns the preview into the stored block.
    await page.locator('[data-slot="actions"] .t-btn--primary').click();
    await expect(preview(page)).toHaveCount(0);
    await expect(
      page.locator('.t-timeline-day[data-day-index="1"] .t-event__btn[data-uuid]')
    ).toHaveCount(1);
  });

  test('is taken back when the form is left', async ({ page }, testInfo) => {
    test.skip(isPhone(testInfo), 'the form covers the timeline below 1200px');
    await openDiary(page, PID);

    await chooseActivity(page, 1101);
    await expect(preview(page)).toHaveCount(1);

    await page.locator('[data-slot="back"]').click();
    await expect(preview(page)).toHaveCount(0);
    await expect(page.locator('.t-event__btn[data-uuid]')).toHaveCount(0);
  });

  test('is not drawn for an entry that already has a block', async ({ page }, testInfo) => {
    test.skip(isPhone(testInfo), 'the form covers the timeline below 1200px');
    await openDiary(page, PID);
    await addSchlafen(page, { start: 480, end: 540 });

    await page.locator('.t-event__btn').first().click();
    await expect(page.locator('#form-start')).toHaveValue('08:00');
    // The stored block is the preview; a grey copy would read as a duplicate.
    await expect(preview(page)).toHaveCount(0);
  });
});
