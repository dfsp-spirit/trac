/**
 * `ui/timeline.js` on a fixture page (D33 rule 8): the frequency an entry carries.
 *
 * The stored row keeps only the key ("monthly"); the words live in the study's
 * catalogue, per language. The timeline is the only place a participant can check
 * what they chose after saving, so this pins that the label appears next to the
 * time, that an unknown key or a missing catalogue leaves it out instead of
 * printing a raw key, and that a one-line row (45 minutes or less) does not try
 * to fit it.
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {string} [query] */
async function open(page, query = '') {
  await page.goto(`timeline.html${query}`);
  await page.waitForFunction(() => window.__done === true);
}

/** The event box of one activity, by the uuid the fixture gave it. */
const event = (page, uuid) => page.locator(`.t-event__btn[data-uuid="${uuid}"]`);

/** The whole block (the box plus whatever hint or chip rides on it). */
const block = (page, uuid) =>
  page.locator('.t-event').filter({ has: event(page, uuid) });

test.describe('a stored frequency', () => {
  test('is shown with its catalogue label, next to the time', async ({ page }) => {
    await open(page);

    await expect(event(page, 'a')).toContainText('Monthly');
    await expect(event(page, 'a').locator('.t-event__time')).toContainText('Monthly');
    // The separator marks it as an addition to the range, not a second time,
    // and is hidden from assistive tech so the range does not end in a dot.
    await expect(event(page, 'a').locator('.t-event__freq')).toHaveText('Monthly');
  });

  test('is left out when the catalogue no longer offers the key', async ({ page }) => {
    await open(page);

    await expect(event(page, 'b')).not.toContainText('gone');
    await expect(event(page, 'b').locator('.t-event__freq')).toHaveCount(0);
  });

  test('is left out when no catalogue is available', async ({ page }) => {
    await open(page, '?catalogue=0');

    await expect(event(page, 'a')).not.toContainText('Monthly');
  });

  test('stays off a one-line row that only has room for its time', async ({ page }) => {
    await open(page);

    // The 30-minute entry is a one-line row; its time and title share the width.
    await expect(event(page, 'c')).toContainText('Activity c');
    await expect(event(page, 'c').locator('.t-event__freq')).toBeHidden();
  });
});

/**
 * The desktop "+ parallel" chip on a block.
 *
 * The action is not a new flow - it opens the same parallel catalogue as the
 * edit footer - so what is pinned here is where it may appear (only for blocks
 * that can take a sibling, only at desktop width, only for blocks tall enough to
 * hold a 22 px control) and that it stays out of the block's own tap target.
 */
test.describe('the parallel chip', () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  /** @param {import('@playwright/test').Page} page */
  const chip = (page) => page.locator('.t-parallel-chip');

  test('is offered on blocks that can take a sibling', async ({ page }) => {
    await open(page);

    // `a` (60 min) and `b` (60 min) sit alone on the day, so both could take a
    // sibling. `c` is 30 minutes: a one-line row, where the chip would cover the
    // time, so it is left to that entry's edit footer.
    await expect(chip(page)).toHaveCount(2);
    await expect(chip(page).first()).toHaveText('diary.timeline.parallelChip');
    await expect(chip(page).first()).toHaveAttribute(
      'aria-label',
      'diary.timeline.parallelChipLabel:Activity a'
    );
  });

  test('stays invisible until the block is hovered or focused', async ({ page }) => {
    await open(page);

    const first = chip(page).first();
    await expect(first).toHaveCSS('opacity', '0');

    await event(page, 'a').hover();
    await expect(first).toHaveCSS('opacity', '1');

    // The same for the keyboard: focusing the block reveals the chip, so it is
    // reachable with the next Tab without appearing for a mouse user.
    await page.locator('body').click({ position: { x: 5, y: 5 } });
    await expect(first).toHaveCSS('opacity', '0');
    await event(page, 'a').focus();
    await expect(first).toHaveCSS('opacity', '1');
  });

  test('is not rendered when the study records no overlap', async ({ page }) => {
    await open(page, '?overlap=1&hint=1');

    await expect(chip(page)).toHaveCount(0);
    await expect(page.locator('.t-event-hint')).toHaveCount(0);
  });

  test('is not rendered on a phone, where the block itself is the target', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 780 });
    await open(page);

    // The node still exists so the desktop layout needs no re-render, but it is
    // out of the layout, out of the tab order and out of the accessibility tree.
    await expect(chip(page).first()).toBeHidden();
  });

  test('explains itself while the feature has not been used', async ({ page }) => {
    await open(page, '?hint=1');

    const first = chip(page).first();
    const hint = page.locator('.t-event-hint').first();
    await expect(page.locator('.t-event-hint')).toHaveCount(2);
    await expect(hint).toHaveText('diary.timeline.parallelChipHint');
    await expect(hint).toHaveAttribute('aria-hidden', 'true');
    await expect(hint).toHaveCSS('opacity', '0');

    await event(page, 'a').hover();
    await expect(first).toHaveCSS('opacity', '1');
    await expect(hint).toHaveCSS('opacity', '1');
  });

  test('has no explanation once the timeline itself shows the result', async ({ page }) => {
    await open(page);

    await expect(page.locator('.t-event-hint')).toHaveCount(0);
  });
});

/**
 * The block's arrow-key hint (D31).
 *
 * The keyboard path exists - arrows move a focused block, Shift+arrows change
 * its end - but nothing on the page says so; the shortcut list is behind `?`.
 * The hint rides in the same box as the parallel explanation, because both
explain an action that lives on the block.
 */
test.describe('the arrow-key hint', () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test('is offered where the block has room for the words', async ({ page }) => {
    await open(page, '?keys=1');

    // `a` and `b` are an hour long; `c` is 30 minutes, so it keeps its time
    // instead of carrying a hint.
    await expect(page.locator('.t-event-hint')).toHaveCount(2);
    await expect(page.locator('.t-event-hint').first()).toContainText(
      'diary.timeline.nudgeHint'
    );
    await expect(block(page, 'c').locator('.t-event-hint')).toHaveCount(0);

    // The keys belong to the focused block only: a click opens the form and puts
    // the cursor in it, so a hovered block answers nothing - and a dark box that
    // appears on hover would read like another control to click.
    const hint = page.locator('.t-event-hint').first();
    await event(page, 'a').hover();
    await expect(hint).toBeHidden();

    await event(page, 'a').focus();
    await expect(hint).toBeVisible();
    await expect(hint).toHaveCSS('opacity', '1');
  });

  test('shares one box with the parallel explanation', async ({ page }) => {
    await open(page, '?hint=1&keys=1');

    const hint = page.locator('.t-event-hint').first();
    await expect(hint).toHaveText(/parallelChipHint[\s\S]*nudgeHint/);
    await expect(hint).toHaveAttribute('aria-hidden', 'true');

    // On hover the box speaks for the chip it explains; the keys line is added by
    // focus, because that is when the keys actually do something.
    await event(page, 'a').hover();
    await expect(hint).toBeVisible();
    await expect(hint.locator('.t-event-hint__keys')).toBeHidden();

    await event(page, 'a').focus();
    await expect(hint.locator('.t-event-hint__keys')).toBeVisible();
  });

  test('stays out of the phone layout', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 780 });
    await open(page, '?keys=1');

    await expect(page.locator('.t-event-hint').first()).toBeHidden();
  });
});
