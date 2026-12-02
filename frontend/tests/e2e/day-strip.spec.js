/**
 * The compact day strip inside the add-activity form.
 *
 * The component has its own mount tests; this spec proves the wiring a
 * participant actually meets: the strip sits under the day dropdown, it paints
 * what the day already holds, it draws the range being configured in the lane it
 * would land in, and both follow the fields - a new time moves the bar, a new
 * day repaints the strip.
 *
 * `newui_06_diary/diary_01` lands straight in the diary. Activities are cleared
 * through the public API before and after, so repeated local runs start from the
 * same state.
 */
import { test, expect } from '@playwright/test';
import {
  addActivity,
  chooseActivity,
  clearActivities,
  openDiary,
  setTime,
} from './helpers.js';

const PID = 'diary_01';

/**
 * The strip this spec is about, addressed through its host: the day rail draws
 * one strip per weekday on the same page, so `.t-daystrip` alone matches the
 * whole week.
 */
const STRIP = '.t-daystrip-host > .t-daystrip';

/** @param {import('@playwright/test').Page} page */
function strip(page) {
  return page.locator(STRIP);
}

/**
 * `left`/`width` of one segment, as the percentages the component sets.
 *
 * @param {import('@playwright/test').Page} page
 * @param {string} selector
 */
async function bar(page, selector) {
  return strip(page)
    .locator(selector)
    .first()
    .evaluate((node) => ({
      left: parseFloat(node.style.left),
      width: parseFloat(node.style.width),
    }));
}

/** @param {import('@playwright/test').Page} page */
async function save(page) {
  await page.locator('[data-slot="actions"] .t-btn--primary').click();
  await expect(page.locator('#form-start')).toHaveCount(0);
}

test.describe('day strip in the add-activity form', () => {
  test.beforeEach(async ({ request }) => clearActivities(request, PID));
  test.afterEach(async ({ request }) => clearActivities(request, PID));

  test('paints the day and follows the range being configured', async ({ page }) => {
    await openDiary(page, PID);

    await chooseActivity(page, 1101);
    await expect(strip(page)).toBeVisible();
    await expect(strip(page)).toHaveAttribute('aria-hidden', 'true');

    // An empty day: one lane row, with the range being configured in it.
    await expect(strip(page).locator('.t-daystrip__row')).toHaveCount(1);
    await expect(strip(page).locator('.t-daystrip__seg--pending')).toHaveCount(1);
    await expect(
      strip(page).locator('.t-daystrip__seg:not(.t-daystrip__seg--pending)')
    ).toHaveCount(0);

    // 08:00-09:00 is a tenth of the way in and a twenty-fourth wide.
    await setTime(page, '#form-start', 480);
    await setTime(page, '#form-end', 540);
    const pending = await bar(page, '.t-daystrip__seg--pending');
    expect(pending.left).toBeCloseTo((480 / 1440) * 100, 2);
    expect(pending.width).toBeCloseTo((60 / 1440) * 100, 2);

    await save(page);

    // Reopen: the saved entry is now in the day, and a new range in a free part
    // of it shares that lane instead of adding a row.
    await chooseActivity(page, 1102);
    await setTime(page, '#form-start', 700);
    await setTime(page, '#form-end', 760);
    await expect(strip(page).locator('.t-daystrip__row')).toHaveCount(1);
    await expect(strip(page).locator('.t-daystrip__seg')).toHaveCount(2);
    const saved = await bar(page, '.t-daystrip__seg:not(.t-daystrip__seg--pending)');
    expect(saved.left).toBeCloseTo((480 / 1440) * 100, 2);
    expect(saved.width).toBeCloseTo((60 / 1440) * 100, 2);
  });

  test('adds a row when activities run in parallel, and follows the day dropdown', async ({
    page,
  }) => {
    await openDiary(page, PID);

    // Two entries that overlap: 08:00-09:00 and 08:30-09:30 (the fixture allows
    // two in parallel).
    await addActivity(page, 1101, { start: 480, end: 540 });
    await addActivity(page, 1102, { start: 510, end: 570 });

    await chooseActivity(page, 1104);
    // A range in the free evening: it shares lane 0 of the existing pair, so the
    // strip keeps the day's two lanes instead of growing a third.
    await setTime(page, '#form-start', 700);
    await setTime(page, '#form-end', 760);
    await expect(strip(page).locator('.t-daystrip__row')).toHaveCount(2);
    await expect(
      strip(page).locator('.t-daystrip__seg:not(.t-daystrip__seg--pending)')
    ).toHaveCount(2);

    // The surrounding entries belong to this day only: another day is empty
    // apart from the range being configured, in its single row.
    await page.locator('#form-day').selectOption('1');
    await expect(strip(page).locator('.t-daystrip__row')).toHaveCount(1);
    await expect(
      strip(page).locator('.t-daystrip__seg:not(.t-daystrip__seg--pending)')
    ).toHaveCount(0);
    await expect(strip(page).locator('.t-daystrip__seg--pending')).toHaveCount(1);
  });

  test('editing one of two parallel entries keeps the day at two lanes', async ({ page }) => {
    await openDiary(page, PID);

    await addActivity(page, 1101, { start: 480, end: 540 });
    await addActivity(page, 1102, { start: 510, end: 570 });

    // The edit form excludes the entry being edited and draws its range as the
    // pending bar; the partner stays. Before, that pending bar got a row of its
    // own and the day looked as if three activities ran in parallel.
    await page.locator('.t-event__btn').first().click();
    await expect(page.locator('#form-start')).toHaveValue('08:00');
    await expect(strip(page).locator('.t-daystrip__row')).toHaveCount(2);
    await expect(strip(page).locator('.t-daystrip__seg--pending')).toHaveCount(1);
  });
});
