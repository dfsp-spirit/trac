/**
 * `ui/selection.js` on a fixture page: the desktop selection mode, its tray and
 * the copy dialog. The backend rules are covered by unit and integration tests;
 * these assertions pin the interaction a participant sees.
 */
import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const ENTRY = '#select-activities';
const TRAY = '#selection-tray';

/** @param {import('@playwright/test').Page} page @param {string} uuid */
function block(page, uuid) {
  return page.locator(`.t-event__btn[data-uuid="${uuid}"]`);
}

test.beforeEach(async ({ page }) => {
  await page.goto('selection.html');
  await expect(page.locator(ENTRY)).toBeVisible();
  await expect(page.locator(TRAY)).toBeHidden();
});

test('entering the mode shows the tray and the block indicators', async ({ page }) => {
  await page.locator(ENTRY).click();

  await expect(page.locator(TRAY)).toBeVisible();
  await expect(page.locator(ENTRY)).toBeHidden();
  await expect(page.locator('#selection-empty')).toBeVisible();
  const copy = page.locator('#selection-copy');
  await expect(copy).toHaveAttribute('aria-disabled', 'true');
  // The primary style must not look active before there is anything to copy.
  expect(await copy.evaluate((node) => getComputedStyle(node).backgroundColor)).toBe(
    'rgba(0, 0, 0, 0)'
  );
  await expect(page.locator('#selection-delete')).toBeHidden();
  await expect(page.locator('.t-event__btn').first().locator('.t-select-mark')).toBeVisible();
});

test('clicking blocks toggles the selection and paints the chips, ring and day count', async ({
  page,
}) => {
  await page.locator(ENTRY).click();
  const first = block(page, 'mon-a');
  const second = block(page, 'mon-b');

  await first.click();
  await expect(first).toHaveAttribute('aria-pressed', 'true');
  await expect(first.locator('..')).toHaveClass(/t-event--selected/);
  await expect(page.locator('#selection-count')).toHaveText('1 ausgewählt');
  await expect(page.locator('#selection-chips .t-selection__chip')).toHaveCount(1);
  await expect(page.locator('#selection-chips')).toContainText('Frühstück');
  await expect(page.locator('#selection-delete')).toHaveText('1 löschen');
  const copy = page.locator('#selection-copy');
  await expect(copy).not.toHaveAttribute('aria-disabled');
  expect(await copy.evaluate((node) => getComputedStyle(node).backgroundColor)).toBe(
    'rgb(17, 17, 17)'
  );
  await expect(page.locator('.t-timeline-day').first().locator('.t-timeline-day__selected')).toHaveText(
    '1 ausgewählt'
  );

  await second.click();
  await expect(page.locator('#selection-count')).toHaveText('2 ausgewählt');
  await expect(page.locator('#selection-chips .t-selection__chip')).toHaveCount(2);
  await expect(page.locator('.t-timeline-day').first().locator('.t-timeline-day__selected')).toHaveText(
    '2 ausgewählt'
  );

  // Clicking a selected block again removes it.
  await second.click();
  await expect(second).toHaveAttribute('aria-pressed', 'false');
  await expect(page.locator('#selection-count')).toHaveText('1 ausgewählt');
});

test('clear and done leave no selection behind', async ({ page }) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-a').click();

  await page.locator('#selection-clear').click();
  await expect(page.locator('#selection-count')).toHaveText('');
  await expect(page.locator('#selection-empty')).toBeVisible();
  await expect(page.locator('#selection-delete')).toBeHidden();

  await page.locator('#selection-done').click();
  await expect(page.locator(TRAY)).toBeHidden();
  await expect(block(page, 'mon-a')).not.toHaveAttribute('aria-pressed');
  await expect(page.locator('.t-event--selected')).toHaveCount(0);
});

test('delete sends every selected uuid and offers the undo toast', async ({ page }) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-a').click();
  await block(page, 'mon-b').click();

  await page.locator('#selection-delete').click();

  await expect(page.locator(TRAY)).toBeHidden();
  await expect(page.locator('#toast-region')).toContainText('2 Aktivitäten gelöscht');
  await expect(page.locator('#toast-region')).toContainText('Rückgängig');
  const deleted = await page.evaluate(() => window.__selectionFixture.getDeleted());
  expect(deleted.sort()).toEqual(['mon-a', 'mon-b']);
});

test('copy asks for target days, previews the replacement, and sends the selection', async ({
  page,
}) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-b').click();

  await page.locator('#selection-copy').click();
  const dialog = page.locator('#selection-copy-dialog');
  await expect(dialog).toBeVisible();

  await dialog.locator('.t-day-chip input[value="1"]').check();
  await expect(dialog.locator('[data-slot="selection-copy-hint"]')).toContainText(
    'Dienstag: 1 Aktivität'
  );
  await expect(dialog.locator('[data-slot="selection-copy-hint"]')).toContainText(
    'Wird ersetzt: Sport'
  );
  await expect(dialog.locator('[data-slot="selection-copy-submit"]')).toHaveText(
    'Kopieren und 1 ersetzen'
  );

  // Watch the rail row before the copy lands: the pulse only lasts 650 ms.
  await page.evaluate(() => {
    window.__railPulse = false;
    const row = document.querySelector('.t-rail__row[data-day-index="1"]');
    new MutationObserver(() => {
      if (row.classList.contains('is-pulsing')) window.__railPulse = true;
    }).observe(row, { attributes: true, attributeFilter: ['class'] });
  });

  await dialog.locator('[data-slot="selection-copy-submit"]').click();

  await expect(dialog).toBeHidden();
  await expect(page.locator(TRAY)).toBeHidden();
  await expect(page.locator('#toast-region')).toContainText('Nach Dienstag kopiert');
  await expect.poll(() => page.evaluate(() => window.__railPulse)).toBe(true);
  const body = await page.evaluate(() => window.__selectionFixture.getCopyBody());
  expect(body).toEqual({ client_uuids: ['mon-b'], target_day_indexes: [1] });
});


test('the mode and its copy dialog have no automated accessibility findings', async ({ page }) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-a').click();
  await block(page, 'mon-b').click();
  const mode = await new AxeBuilder({ page }).analyze();
  expect(mode.violations).toEqual([]);

  await page.locator('#selection-copy').click();
  await page.locator('#selection-copy-dialog .t-day-chip input[value="1"]').check();
  const dialog = await new AxeBuilder({ page }).analyze();
  expect(dialog.violations).toEqual([]);
});
