/**
 * The panel's parallel flow on a fixture page (D33 rule 8).
 *
 * The pure predicate has its own unit tests and the action has a mount test;
 * this one pins the wiring: the mode, the carried-over times, and the back
 * stack (sibling form -> parallel catalogue -> source edit).
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {number} [max] @param {string} [mode] */
async function open(page, max = 2, mode = 'edit') {
  await page.goto(`parallelpanel.html?max=${max}&mode=${mode}`);
  await page.waitForFunction(() => window.__done === true);
}

const title = (page) => page.locator('[data-slot="title"]');

test('adds an activity at the source range and keeps a sensible back stack', async ({ page }) => {
  await open(page, 2);

  await expect(title(page)).toHaveText('Aktivität bearbeiten');
  const action = page.locator('[data-slot="add-parallel"]');
  await expect(action).toBeVisible();

  await action.click();
  await expect(title(page)).toHaveText('Was haben Sie gleichzeitig gemacht?');
  await expect(page.locator('[data-slot="context"]')).toContainText(
    'Gleichzeitig mit Schlafen · 08:00 – 09:00'
  );
  await expect(page.locator('[data-slot="back"]')).toBeVisible();

  await page.locator('.t-activity[data-activity-code="1102"]').click();
  await expect(page.locator('#form-start')).toHaveValue('08:00');
  await expect(page.locator('#form-end')).toHaveValue('09:00');

  // Back from the sibling form returns to the parallel catalogue, not to a
  // generic picker.
  await page.locator('[data-slot="back"]').click();
  await expect(title(page)).toHaveText('Was haben Sie gleichzeitig gemacht?');
  await expect(page.locator('[data-slot="context"]')).toContainText('Gleichzeitig mit Schlafen');

  // Back once more returns to the activity that started the flow.
  await page.locator('[data-slot="back"]').click();
  await expect(title(page)).toHaveText('Aktivität bearbeiten');
  await expect(page.locator('#form-start')).toHaveValue('08:00');

  await page.locator('[data-slot="add-parallel"]').click();
  await page.locator('.t-activity[data-activity-code="1102"]').click();
  await page.locator('[data-slot="actions"] .t-btn--primary').click();

  const created = await page.evaluate(() => window.__panel.created());
  expect(created).toHaveLength(1);
  const item = created[0].items[0];
  expect(item.activity_code).toBe(1102);
  expect(item.day_label_index).toBe(0);
  expect(item.start_minutes).toBe(480);
  expect(item.end_minutes).toBe(540);
  expect(item.timeline_key).toBe('primary');

  // After the save the panel is an ordinary catalogue again.
  await expect(title(page)).toHaveText('Aktivität wählen');
  await expect(page.locator('[data-slot="back"]')).toBeHidden();
});

test('an external time change updates the open edit form', async ({ page }) => {
  await open(page, 2);
  await expect(page.locator('#form-start')).toHaveValue('08:00');
  await expect(page.locator('#form-end')).toHaveValue('09:00');

  // The drag gesture writes a new server row; the panel refreshes from it.
  await page.evaluate(() => window.__panel.syncSource({ start_minutes: 450, end_minutes: 570 }));

  await expect(page.locator('#form-start')).toHaveValue('07:30');
  await expect(page.locator('#form-end')).toHaveValue('09:30');
  await expect(page.locator('#form-time-summary')).toContainText('07:30 – 09:30');
  await expect(page.locator('#form-time-summary')).toContainText('2 Std.');
});

test('Escape follows the same back stack as the back button', async ({ page }) => {
  await open(page, 2);

  await page.locator('[data-slot="add-parallel"]').click();
  await expect(title(page)).toHaveText('Was haben Sie gleichzeitig gemacht?');

  await page.evaluate(() => window.__panel.panel.escape());
  await expect(title(page)).toHaveText('Aktivität bearbeiten');
  await expect(page.locator('#form-start')).toHaveValue('08:00');
});

test('the search shortcut starts a fresh catalogue, not a stale parallel flow', async ({ page }) => {
  await open(page, 2);

  await page.locator('[data-slot="add-parallel"]').click();
  await expect(title(page)).toHaveText('Was haben Sie gleichzeitig gemacht?');
  await expect(page.locator('[data-slot="context"]')).toContainText('Gleichzeitig mit Schlafen');

  await page.evaluate(() => window.__panel.panel.focusSearch());

  await expect(title(page)).toHaveText('Aktivität wählen');
  await expect(page.locator('[data-slot="back"]')).toBeHidden();
  await expect(page.locator('[data-slot="context"]')).not.toContainText('Gleichzeitig');
});

test('does not offer the action when the study allows no overlap', async ({ page }) => {
  await open(page, 1);

  await expect(title(page)).toHaveText('Aktivität bearbeiten');
  await expect(page.locator('[data-slot="add-parallel"]')).toHaveCount(0);
});

test('a new entry saves first, then offers the same time to the next one', async ({ page }) => {
  await open(page, 2, 'create');

  await expect(title(page)).toHaveText('Aktivität hinzufügen');
  const action = page.locator('[data-slot="add-parallel"]');
  await expect(action).toBeVisible();
  await expect(action).toHaveText('Speichern und gleichzeitig…');

  await action.click();

  // The entry was written, and the panel continues in the parallel catalogue
  // with its times - no trip back to the timeline.
  const created = await page.evaluate(() => window.__panel.created());
  expect(created).toHaveLength(1);
  await expect(title(page)).toHaveText('Was haben Sie gleichzeitig gemacht?');
  await expect(page.locator('[data-slot="context"]')).toContainText(
    'Gleichzeitig mit Schlafen · 10:00 – 11:00'
  );

  await page.locator('.t-activity[data-activity-code="1102"]').click();
  await expect(page.locator('#form-start')).toHaveValue('10:00');
  await expect(page.locator('#form-end')).toHaveValue('11:00');
});

test('a new entry that already overlaps offers no sibling', async ({ page }) => {
  await open(page, 2, 'overlap');

  await expect(title(page)).toHaveText('Aktivität hinzufügen');
  await expect(page.locator('#form-start')).toHaveValue('08:20');
  // Both lanes are taken by the stored entry and the one being placed.
  await expect(page.locator('[data-slot="add-parallel"]')).toHaveCount(0);
});

test('the create-mode action appears and disappears with the chosen time', async ({ page }) => {
  await open(page, 2, 'create');
  await expect(page.locator('[data-slot="add-parallel"]')).toHaveCount(1);

  // The stored entry is 08:00-09:00. Placing the new one there leaves one lane
  // for both and none for a sibling, so the action goes away.
  await page.locator('#form-start').fill('08:00');
  await page.locator('#form-end').fill('09:00');
  await expect(page.locator('[data-slot="add-parallel"]')).toHaveCount(0);

  await page.locator('#form-start').fill('10:00');
  await page.locator('#form-end').fill('11:00');
  await expect(page.locator('[data-slot="add-parallel"]')).toHaveCount(1);
});
