/**
 * The phone activity dialog on a fixture page (D33 rule 8).
 *
 * On a phone the panel is a full-screen <dialog>. Its head and footer have to
 * stay pinned inside the visible viewport and only the body may scroll: when the
 * dialog itself scrolled (or grew taller than the visible viewport), the save
 * button ended up at the very bottom edge, under the browser's bottom toolbar.
 */
import { test, expect } from '@playwright/test';

test.use({ viewport: { width: 393, height: 844 } });

test('the footer stays in the viewport and only the body scrolls', async ({ page }) => {
  await page.goto('activitydialog.html');
  await page.waitForFunction(() => window.__done === true);

  const dialog = page.locator('#dialog-host');
  const head = dialog.locator('.t-activity-panel__head');
  const body = dialog.locator('.t-activity-panel__body');
  const footer = dialog.locator('.t-activity-panel__foot');

  await expect(head).toBeVisible();
  await expect(footer).toBeVisible();

  const box = await footer.boundingBox();
  expect(box).not.toBeNull();
  if (!box) return;
  expect(box.y).toBeGreaterThan(0);
  expect(box.y + box.height).toBeLessThanOrEqual(844);

  const bodySize = await body.evaluate((el) => ({
    clientHeight: el.clientHeight,
    scrollHeight: el.scrollHeight,
  }));
  expect(bodySize.scrollHeight).toBeGreaterThan(bodySize.clientHeight);

  await body.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });
  const afterScroll = await footer.boundingBox();
  expect(afterScroll?.y).toBe(box.y);
});
