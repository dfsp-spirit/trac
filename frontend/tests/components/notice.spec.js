/**
 * `ui/notice.js` `showAlert()` on a fixture page (D33 rule 8).
 *
 * A refused action is usually retried immediately - the participant presses the
 * same button again without having read the message. Two things used to go wrong
 * there: the dialogs prepended a second, third, fourth identical box, and once
 * that was fixed a repeat with the same sentence changed nothing on screen at
 * all, which reads as a press the app never registered.
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page */
async function open(page) {
  await page.goto('notice.html');
  await page.waitForFunction(() => window.__done === true);
}

const boxes = (page) => page.locator('#host .t-notice');

test('a retry replaces the box instead of stacking a second one', async ({ page }) => {
  await open(page);

  await page.evaluate(() => window.__refuse('Bitte geben Sie einen Text ein.'));
  await page.evaluate(() => window.__refuse('Bitte geben Sie einen Text ein.'));
  await page.evaluate(() => window.__refuse('Bitte geben Sie einen Text ein.'));

  await expect(boxes(page)).toHaveCount(1);
  await expect(boxes(page)).toContainText('Bitte geben Sie einen Text ein.');
});

test('it is an alert, focusable and above the dialog content', async ({ page }) => {
  await open(page);

  await page.evaluate(() => window.__refuse('Bitte geben Sie einen Text ein.'));

  const box = boxes(page);
  await expect(box).toHaveAttribute('role', 'alert');
  await expect(box).toHaveAttribute('tabindex', '-1');
  // Prepended: the refusal has to be the first thing in a dialog body, above
  // the fields the participant just filled in.
  expect(await box.evaluate((node) => node.parentElement?.firstElementChild === node)).toBe(
    true
  );
});

test('the first refusal does not flash, a repeat does', async ({ page }) => {
  await open(page);

  // Synchronously, so the assertion cannot run after the 600 ms flash ended.
  const first = await page.evaluate(() => {
    const box = window.__refuse('Bitte geben Sie einen Text ein.');
    return box.classList.contains('is-pulsing');
  });
  expect(first).toBe(false);

  const repeat = await page.evaluate(() => {
    const box = window.__refuse('Bitte geben Sie einen Text ein.');
    return box.classList.contains('is-pulsing');
  });
  expect(repeat).toBe(true);
});

test('the flash ends, so the next attempt has something to add', async ({ page }) => {
  await open(page);
  await page.evaluate(() => window.__refuse('A'));
  await page.evaluate(() => window.__refuse('A'));

  // No endless blinking: one pulse per attempt, then the class leaves.
  await expect(boxes(page)).not.toHaveClass(/is-pulsing/, { timeout: 5_000 });
});

test('a rebuilt body starts over: one box, and no flash', async ({ page }) => {
  await open(page);
  await page.evaluate(() => window.__refuse('A'));
  await page.evaluate(() => window.__rebuild());
  await expect(boxes(page)).toHaveCount(0);

  // A fresh box on a rebuilt body is not a repeat - nothing was on screen to
  // repeat, so it must not flash.
  const pulsing = await page.evaluate(() => {
    const box = window.__refuse('A');
    return box.classList.contains('is-pulsing');
  });
  expect(pulsing).toBe(false);
  await expect(boxes(page)).toHaveCount(1);
});
