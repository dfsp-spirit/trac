/**
 * `ui/dragResize.js` on a fixture page (D33 rule 8).
 *
 * The optional desktop edge drag: handles exist only when rendered for the
 * participant's opt-in setting, the pointer changes the range and saves it
 * through the same update path as the form, a cancelled drag restores the block,
 * and the click that follows a drag does not open the editor.
 */
import { test, expect } from '@playwright/test';

test.use({ viewport: { width: 1280, height: 900 } });

/** @param {import('@playwright/test').Page} page */
async function open(page) {
  await page.goto('dragresize.html');
  await page.waitForFunction(() => window.__done === true);
}

/** @param {import('@playwright/test').Page} page @param {string} uuid @param {'start' | 'end'} edge */
const handle = (page, uuid, edge) =>
  page.locator(`.t-event__handle[data-resize-uuid="${uuid}"][data-resize-edge="${edge}"]`);

test('handles are offered for both edges, but not for a continued midnight edge', async ({
  page,
}) => {
  await open(page);
  await expect(handle(page, 'a', 'start')).toBeVisible();
  await expect(handle(page, 'a', 'end')).toBeVisible();
  await expect(handle(page, 'a', 'start')).toHaveAttribute('aria-hidden', 'true');

  // Monday owns the start; the Tuesday tail owns the end.
  await expect(page.locator('.t-event__handle[data-resize-uuid="night"]')).toHaveCount(2);
  await expect(handle(page, 'night', 'start')).toHaveCount(1);
  await expect(handle(page, 'night', 'end')).toHaveCount(1);
});

test('dragging the lower edge changes the end time and saves the delta', async ({ page }) => {
  await open(page);
  const target = handle(page, 'a', 'end');
  const box = await target.boundingBox();
  expect(box).not.toBeNull();
  if (!box) return;

  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  // One hour upward: 64 px at --hour-row, snapping to the 10-minute grid.
  await page.mouse.move(box.x + box.width / 2, box.y - 64, { steps: 8 });
  await page.mouse.up();

  await expect.poll(() => page.evaluate(() => window.__updates.length)).toBe(1);
  const update = await page.evaluate(() => window.__updates[0]);
  expect(update).toEqual({
    uuid: 'a',
    changes: { start_minutes: 480, end_minutes: 540 },
  });
  // The click synthesised after the drag must not reach the timeline handler.
  expect(await page.evaluate(() => window.__clicks)).toBe(0);
});

test('dragging the upper edge changes the start time', async ({ page }) => {
  await open(page);
  const target = handle(page, 'a', 'start');
  const box = await target.boundingBox();
  expect(box).not.toBeNull();
  if (!box) return;

  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2, box.y - 32, { steps: 4 });
  await page.mouse.up();

  await expect.poll(() => page.evaluate(() => window.__updates.length)).toBe(1);
  const update = await page.evaluate(() => window.__updates[0]);
  expect(update).toEqual({
    uuid: 'a',
    changes: { start_minutes: 450, end_minutes: 600 },
  });
});

test('Escape cancels the drag and puts the block back', async ({ page }) => {
  await open(page);
  const target = handle(page, 'a', 'end');
  const box = await target.boundingBox();
  expect(box).not.toBeNull();
  if (!box) return;

  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2, box.y - 32, { steps: 4 });
  await page.keyboard.press('Escape');
  await page.mouse.up();

  await expect(page.locator('.t-event__time').first()).toHaveText('08:00 – 10:00');
  expect(await page.evaluate(() => window.__updates.length)).toBe(0);
});

test('a plain click on the block still works', async ({ page }) => {
  await open(page);
  await page.locator('.t-event__btn[data-uuid="a"]').click();
  expect(await page.evaluate(() => window.__clicks)).toBe(1);
});

test('handles are hidden below the desktop breakpoint', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 780 });
  await open(page);
  await expect(handle(page, 'a', 'start')).toBeHidden();
});
