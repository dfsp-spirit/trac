/**
 * Re-reading the instructions from the drawer (issue #179).
 *
 * The entry must open the study's own text as a read-only modal and leave the
 * diary exactly where it was: same hash, same mounted week, no completion call.
 * `newui_05_instructions` is the only fixture with instructions text and a
 * participant that is not spent elsewhere (`instructions_02_lej9uob4`), which is
 * why the first visit may have to finish the instructions page - and why this
 * spec stays idempotent across re-runs.
 */
import { test, expect } from '@playwright/test';
import { BASE_URL } from './helpers.js';

const STUDY = 'newui_05_instructions';
const PID = 'instructions_02_lej9uob4';

/** @param {import('@playwright/test').Page} page */
function currentHash(page) {
  return page.evaluate(() => window.location.hash);
}

/** @param {import('@playwright/test').Page} page */
async function openDiaryFromInstructions(page) {
  await page.goto(`${BASE_URL}?study=${STUDY}&pid=${PID}&lang=de`);
  // The route appears after the study-config request, so wait for the stage
  // machine to settle before reading it.
  await expect
    .poll(async () =>
      ['#/welcome', '#/diary', '#/instructions'].includes(await currentHash(page))
    )
    .toBe(true);
  if ((await currentHash(page)) === '#/welcome') {
    await page.locator('.t-page__actions .t-btn--primary').click();
  }
  await expect
    .poll(async () => ['#/diary', '#/instructions'].includes(await currentHash(page)))
    .toBe(true);
  if ((await currentHash(page)) === '#/instructions') {
    await page.locator('.t-page__actions .t-btn--primary').click();
  }
  await expect.poll(() => currentHash(page)).toBe('#/diary');
  await expect(page.locator('#days .t-timeline-day')).toHaveCount(7);
}

test.describe('instructions from the drawer', () => {
  test('the diary stage offers the entry, and it opens the study text in place', async ({ page }) => {
    await openDiaryFromInstructions(page);

    await page.locator('#menu-open').click();
    await expect(page.locator('#menu-instructions-item')).toBeVisible();
    await page.locator('#menu-instructions').click();

    const dialog = page.locator('#instructions-dialog');
    await expect(dialog).toHaveAttribute('open', '');
    // The drawer is closed, not stacked under the modal.
    await expect(page.locator('#menu')).not.toHaveAttribute('open', '');

    await expect(dialog.locator('.t-modal__head h2')).toHaveText('Fixture: Anleitung');
    // The same Markdown as the instructions page: `#` arrives as `h3` because
    // the dialog title is the `h2`.
    await expect(dialog.locator('.t-prose h3')).toHaveText('Fixture: Anleitung');
    await expect(dialog.locator('.t-prose h4')).toHaveText('Hinweis');
    await expect(dialog.locator('.t-prose')).toContainText('Aktivität wählen');

    // No decision: the instructions are already completed and stay completed.
    await expect(dialog.locator('.t-btn')).toHaveCount(0);

    // The diary never left: same route, same mounted week behind the modal.
    expect(await currentHash(page)).toBe('#/diary');
    await expect(page.locator('#days .t-timeline-day')).toHaveCount(7);

    await page.keyboard.press('Escape');
    await expect(dialog).not.toHaveAttribute('open', '');
    expect(await currentHash(page)).toBe('#/diary');
    await expect(page.locator('#days .t-timeline-day')).toHaveCount(7);
  });
});
