/**
 * `ui/selection.js` on a fixture page: the desktop selection mode, its tray and
 * the two dialogs. The backend rules are covered by unit and integration tests;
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
  // Every bulk action is inert until something is selected.
  await expect(page.locator('#selection-move')).toHaveAttribute('aria-disabled', 'true');
  await expect(page.locator('#selection-change')).toHaveAttribute('aria-disabled', 'true');
  // An inert bulk action must not look enabled.
  expect(await copy.evaluate((node) => getComputedStyle(node).backgroundColor)).toBe(
    'rgba(0, 0, 0, 0)'
  );
  await expect(page.locator('#selection-delete')).toBeHidden();
  await expect(page.locator('.t-event__btn').first().locator('.t-select-mark')).toBeVisible();
  // The day headings offer "the whole day" without anything selected yet.
  await expect(page.locator('.t-timeline-day').first().locator('.t-timeline-day__selected')).toHaveText(
    '0/3'
  );
  // ... and the visible counter is part of the name (WCAG 2.5.3): otherwise a
  // screen reader user never hears it and voice control cannot reach the button.
  await expect(
    page.locator('.t-timeline-day').first().locator('.t-timeline-day__selected')
  ).toHaveAttribute('aria-label', '0/3 ausgewählt, alle 3 Aktivitäten am Montag auswählen');
});

test('clicking blocks toggles the selection and paints chips, ring, count and duration', async ({
  page,
}) => {
  await page.locator(ENTRY).click();
  const first = block(page, 'mon-a');
  const second = block(page, 'mon-b');

  await first.click();
  await expect(first).toHaveAttribute('aria-pressed', 'true');
  await expect(first.locator('..')).toHaveClass(/t-event--selected/);
  await expect(page.locator('#selection-count')).toHaveText('1 ausgewählt · 1 Std.');
  await expect(page.locator('#selection-chips .t-selection__chip')).toHaveCount(1);
  await expect(page.locator('#selection-chips')).toContainText('Frühstück');
  await expect(page.locator('#selection-delete')).toHaveText('1 löschen');
  const copy = page.locator('#selection-copy');
  await expect(copy).not.toHaveAttribute('aria-disabled');
  // The bulk actions are peers: none of them is the app's black call to action.
  const copyBg = await copy.evaluate((node) => getComputedStyle(node).backgroundColor);
  expect(copyBg).not.toBe('rgb(17, 17, 17)');
  expect(copyBg).toBe(
    await page
      .locator('#selection-move')
      .evaluate((node) => getComputedStyle(node).backgroundColor)
  );
  await expect(page.locator('.t-timeline-day').first().locator('.t-timeline-day__selected')).toHaveText(
    '1/3'
  );

  await second.click();
  await expect(page.locator('#selection-count')).toHaveText('2 ausgewählt · 4 Std.');
  await expect(page.locator('#selection-chips .t-selection__chip')).toHaveCount(2);
  await expect(page.locator('.t-timeline-day').first().locator('.t-timeline-day__selected')).toHaveText(
    '2/3'
  );

  // Clicking a selected block again removes it.
  await second.click();
  await expect(second).toHaveAttribute('aria-pressed', 'false');
  await expect(page.locator('#selection-count')).toHaveText('1 ausgewählt · 1 Std.');
});

test('shift-click adds the whole range between two blocks', async ({ page }) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-a').click();
  await block(page, 'mon-c').click({ modifiers: ['Shift'] });

  await expect(page.locator('#selection-chips .t-selection__chip')).toHaveCount(3);
  await expect(page.locator('#selection-count')).toHaveText('3 ausgewählt · 5 Std.');
  await expect(page.locator('.t-timeline-day').first().locator('.t-timeline-day__selected')).toHaveText(
    '3/3'
  );
});

test('the day heading takes the whole day and gives it back', async ({ page }) => {
  await page.locator(ENTRY).click();
  const control = page.locator('.t-timeline-day').first().locator('.t-timeline-day__selected');

  // Hovering the count explains what clicking it does: the hint is the
  // button's own accessible name, so it stays in step with the state.
  await control.hover();
  await expect
    .poll(() => control.evaluate((node) => getComputedStyle(node, '::after').content))
    .toContain('alle 3 Aktivitäten am Montag auswählen');

  await control.click();
  await expect(control).toHaveText('3/3');
  await expect(control).toHaveAttribute('aria-pressed', 'true');
  await expect(control).toHaveAttribute(
    'aria-label',
    '3/3 ausgewählt, Auswahl am Montag aufheben'
  );
  await expect(page.locator('#selection-chips .t-selection__chip')).toHaveCount(3);

  await control.click();
  await expect(control).toHaveText('0/3');
  await expect(page.locator('#selection-empty')).toBeVisible();
});

test('a repeated activity offers to take its other instances', async ({ page }) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-a').click();

  const more = page.locator('#selection-chips .t-selection__more');
  await expect(more).toHaveText('+1');
  await more.click();

  await expect(page.locator('#selection-chips .t-selection__chip')).toHaveCount(2);
  await expect(block(page, 'mon-c')).toHaveAttribute('aria-pressed', 'true');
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

  // The day the selection lives on cannot receive it, so it is inert.
  await expect(dialog.locator('.t-day-chip input[value="0"]')).toBeDisabled();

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

test("the study's day groups tick every usable target and skip the source day", async ({
  page,
}) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-b').click();
  await page.locator('#selection-copy').click();

  const dialog = page.locator('#selection-copy-dialog');
  await dialog.locator('[data-group="workdays"]').click();

  await expect(dialog.locator('.t-day-chip input[value="0"]')).not.toBeChecked();
  for (const day of [1, 2, 3, 4]) {
    await expect(dialog.locator(`.t-day-chip input[value="${day}"]`)).toBeChecked();
  }
  await expect(dialog.locator('.t-day-chip input[value="5"]')).not.toBeChecked();
});

test('move copies and removes the sources in one request', async ({ page }) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-b').click();
  await page.locator('#selection-move').click();

  const dialog = page.locator('#selection-copy-dialog');
  await expect(dialog.locator('#selection-copy-title')).toHaveText('Aktivitäten verschieben');
  await dialog.locator('.t-day-chip input[value="1"]').check();
  await expect(dialog.locator('[data-slot="selection-copy-hint"]')).toContainText(
    'Die 1 Einträge am Ursprungstag werden entfernt'
  );
  await expect(dialog.locator('[data-slot="selection-copy-submit"]')).toHaveText(
    'Verschieben und 1 ersetzen'
  );

  await dialog.locator('[data-slot="selection-copy-submit"]').click();

  await expect(page.locator('#toast-region')).toContainText('Nach Dienstag verschoben');
  const body = await page.evaluate(() => window.__selectionFixture.getCopyBody());
  expect(body).toEqual({
    client_uuids: ['mon-b'],
    target_day_indexes: [1],
    move_sources: true,
  });
});

test('change picks one catalogue row and writes it onto every selected entry', async ({ page }) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-a').click();
  await block(page, 'mon-b').click();
  await page.locator('#selection-change').click();

  const dialog = page.locator('#selection-change-dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('[data-slot="selection-change-submit"]')).toBeDisabled();

  await dialog.locator('#selection-change-search').fill('Arbeit');
  await dialog.locator('.t-activity').first().click();
  const submit = dialog.locator('[data-slot="selection-change-submit"]');
  await expect(submit).toHaveText('2 Aktivitäten ändern');
  await submit.click();

  await expect(dialog).toBeHidden();
  await expect(page.locator('#toast-region')).toContainText('2 Aktivitäten geändert');
  // The mode stays on: changing the type is often the first half of the job.
  await expect(page.locator(TRAY)).toBeVisible();
  const changed = await page.evaluate(() => window.__selectionFixture.getChanged());
  expect(changed.map((update) => update.client_uuid).sort()).toEqual(['mon-a', 'mon-b']);
  for (const update of changed) {
    expect(update.activity_code).toBe(101);
    expect(update.activity_name).toBe('Arbeit');
  }
});

test('the mode and its dialogs have no automated accessibility findings', async ({ page }) => {
  await page.locator(ENTRY).click();
  await block(page, 'mon-a').click();
  await block(page, 'mon-b').click();
  const mode = await new AxeBuilder({ page }).analyze();
  expect(mode.violations).toEqual([]);

  await page.locator('#selection-copy').click();
  await page.locator('#selection-copy-dialog .t-day-chip input[value="1"]').check();
  const copy = await new AxeBuilder({ page }).analyze();
  expect(copy.violations).toEqual([]);
  await page.locator('#selection-copy-dialog .t-btn--secondary').last().click();

  await page.locator('#selection-change').click();
  await page.locator('#selection-change-dialog #selection-change-search').fill('Arbeit');
  const change = await new AxeBuilder({ page }).analyze();
  expect(change.violations).toEqual([]);
});
