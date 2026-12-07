/**
 * The desktop "+ parallel" chip on a timeline block.
 *
 * The component suite pins where the chip appears; this spec proves the wiring a
 * participant meets: hovering an entry offers it, clicking it lands in the same
 * parallel catalogue the edit footer opens, and back returns to that entry's
 * edit form. Phone widths never show it, so those projects are skipped.
 */
import { test, expect } from '@playwright/test';
import {
  addSchlafen,
  clearActivities,
  isPhone,
  openDiary,
} from './helpers.js';

const PID = 'diary_01';

test.describe('parallel chip', () => {
  test.beforeEach(async ({ request }) => clearActivities(request, PID));
  test.afterEach(async ({ request }) => clearActivities(request, PID));

  test('opens the parallel catalogue for the hovered entry', async ({ page }, testInfo) => {
    test.skip(isPhone(testInfo), 'the chip is a desktop affordance');

    await openDiary(page, PID);
    await addSchlafen(page, { start: 480, end: 540 });

    const block = page.locator('.t-event').first();
    const chip = block.locator('.t-parallel-chip');
    await expect(chip).toHaveCount(1);

    await block.locator('.t-event__btn').hover();
    await expect(chip).toBeVisible();
    // The first-use explanation rides with the chip. The inline hint waits for
    // a third entry, so a single block has none.
    await expect(block.locator('.t-event-hint')).toBeVisible();
    await expect(block.locator('.t-event-hint')).toContainText(
      'Füge etwas hinzu, das du gleichzeitig gemacht hast.'
    );
    await expect(page.locator('.t-notice--parallel-hint')).toHaveCount(0);
    await chip.click();

    await expect(page.locator('[data-slot="title"]')).toHaveText(
      'Was haben Sie gleichzeitig gemacht?'
    );
    await expect(page.locator('[data-slot="context"]')).toContainText(
      'Gleichzeitig mit Schlafen · 08:00 – 09:00'
    );

    // Back from the parallel catalogue lands on the entry's edit form, the same
    // place the footer action returns to.
    await page.locator('[data-slot="back"]').click();
    await expect(page.locator('#form-start')).toHaveValue('08:00');
    await expect(page.locator('[data-slot="title"]')).toHaveText('Aktivität bearbeiten');
  });

  test('never offers the inline hint when the study forbids overlaps', async ({ page }) => {
    await page.route('**/participants/diary_01/diary*', async (route) => {
      const response = await route.fetch();
      const diary = await response.json();
      diary.timeline.max_overlap = 1;
      await route.fulfill({ response, json: diary });
    });

    await openDiary(page, PID);
    await addSchlafen(page, { start: 480, end: 540 });
    await addSchlafen(page, { start: 600, end: 660 });
    await addSchlafen(page, { start: 720, end: 780 });

    await expect(page.locator('.t-notice--parallel-hint')).toHaveCount(0);
    await expect(page.locator('.t-parallel-chip')).toHaveCount(0);
    // The block's hover box still teaches the arrow keys, but nothing in it may
    // offer the parallel action: no chip, so no box hanging off one.
    await expect(page.locator('.t-event-hint--under-chip')).toHaveCount(0);
  });

  test('shows the inline hint on desktop after the third entry', async ({ page }, testInfo) => {
    test.skip(isPhone(testInfo), 'the phone flow is covered separately');

    await openDiary(page, PID);
    await addSchlafen(page, { start: 480, end: 540 });
    await addSchlafen(page, { start: 600, end: 660 });

    // Two entries are still the learning phase: no hint yet.
    await expect(page.locator('.t-notice--parallel-hint')).toHaveCount(0);

    await addSchlafen(page, { start: 720, end: 780 });

    const hint = page.locator('.t-notice--parallel-hint');
    await expect(hint).toBeVisible();
    await expect(hint).toContainText('Manche Dinge passieren gleichzeitig');
    // The concrete case between the claim and the route; italic, so it reads as
    // an aside and not as a second instruction.
    await expect(hint.locator('.t-notice__example')).toHaveText(
      'Beim Kochen Musik gehört? In der Straßenbahn am Handy gewesen?'
    );
    // The hint teaches the permanent route instead of offering a shortcut that
    // picks a source the participant did not choose.
    await expect(hint).toContainText('wähle dann „Gleichzeitig…“');
    await expect(hint.locator('button[data-slot="parallel-hint-action"]')).toHaveCount(0);
  });

  test('offers the general parallel hint after the third entry on a phone', async ({ page }, testInfo) => {
    test.skip(!isPhone(testInfo), 'the inline hint is a phone affordance');

    await openDiary(page, PID);
    await addSchlafen(page, { start: 480, end: 540 });

    // One entry is often sleep, where the prompt would have an obvious "no".
    await expect(page.locator('.t-notice--parallel-hint')).toHaveCount(0);

    await addSchlafen(page, { start: 600, end: 660 });
    await expect(page.locator('.t-notice--parallel-hint')).toHaveCount(0);

    await addSchlafen(page, { start: 720, end: 780 });

    const hint = page.locator('.t-notice--parallel-hint');
    await expect(hint).toBeVisible();
    await expect(hint).toContainText('Manche Dinge passieren gleichzeitig');
    await expect(hint).toContainText('wähle dann „Gleichzeitig…“');

    // The route the hint names: open the entry the participant chose, then use
    // the edit footer. The middle entry proves the source is the tapped one.
    await page.locator('.t-event__btn').filter({ hasText: '10:00 – 11:00' }).click();
    await expect(page.locator('[data-slot="title"]')).toHaveText('Aktivität bearbeiten');
    await page.locator('[data-slot="add-parallel"]').click();
    await expect(page.locator('[data-slot="title"]')).toHaveText(
      'Was haben Sie gleichzeitig gemacht?'
    );
    await expect(page.locator('[data-slot="context"]')).toContainText(
      'Gleichzeitig mit Schlafen · 10:00 – 11:00'
    );
  });

  test('lets a phone dismiss the parallel hint', async ({ page }, testInfo) => {
    test.skip(!isPhone(testInfo), 'the inline hint is a phone affordance');

    await openDiary(page, PID);
    await addSchlafen(page, { start: 480, end: 540 });
    await addSchlafen(page, { start: 600, end: 660 });
    await addSchlafen(page, { start: 720, end: 780 });

    const hint = page.locator('.t-notice--parallel-hint');
    await expect(hint).toBeVisible();
    await hint.locator('.t-notice__dismiss').click();
    await expect(hint).toHaveCount(0);
  });
});
