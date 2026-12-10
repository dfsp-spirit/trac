/**
 * Optional participant feedback (issue #186), from the diary to the admin CSV,
 * plus the unobtrusive prompt on an empty diary.
 *
 * `newui_06_diary` does not opt in, so the spec turns the runtime setting on for
 * each test and restores it afterwards. The dialog itself is covered by the
 * component test; what this adds is the shell wiring (menu entry, desktop
 * top-bar button), the round trip to the admin export, and the toast prompt.
 */
import { test, expect } from '@playwright/test';
import { ORIGIN, adminAuth, clearActivities, openDiary } from './helpers.js';

const STUDY = 'newui_06_diary';
const PID = 'diary_02';
const SETTINGS_URL = `${ORIGIN}/tud_backend/api/admin/studies/${STUDY}/runtime-settings`;

function authHeaders() {
  const auth = adminAuth();
  return {
    Authorization: `Basic ${Buffer.from(`${auth.username}:${auth.password}`).toString('base64')}`,
  };
}

async function setFeedbackEnabled(request, enabled) {
  const response = await request.patch(SETTINGS_URL, {
    headers: authHeaders(),
    data: { allow_diary_feedback: enabled },
  });
  expect(response.ok(), `${enabled ? 'enabling' : 'disabling'} feedback`).toBeTruthy();
}

test.describe('participant feedback', () => {
  test.beforeEach(async ({ request }) => {
    await setFeedbackEnabled(request, true);
    await clearActivities(request, PID, STUDY);
  });

  test.afterEach(async ({ request }) => {
    await setFeedbackEnabled(request, false);
    await clearActivities(request, PID, STUDY);
  });

  test('the entry opens a dialog and the message reaches the admin export', async ({
    page,
    request,
  }, testInfo) => {
    await openDiary(page, PID, STUDY);

    // The top-bar shortcut is desktop-only; the menu entry is every surface.
    // Check it before the drawer opens, because the modal covers the bar.
    if (testInfo.project.name.startsWith('mobile-')) {
      await expect(page.locator('#feedback-open')).toBeHidden();
    } else {
      await expect(page.locator('#feedback-open')).toBeVisible();
      // Its accessible name doubles as the hover label.
      await page.locator('#feedback-open').hover();
      await expect
        .poll(() =>
          page.evaluate(() =>
            getComputedStyle(document.querySelector('#feedback-open'), '::after').content
          )
        )
        .toContain('Feedback zur App geben');
    }

    await page.locator('#menu-open').click();
    await expect(page.locator('#menu-feedback-item')).toBeVisible();
    await page.locator('#menu-feedback').click();
    await expect(page.locator('#feedback-dialog[open]')).toBeVisible();
    await expect(page.locator('#feedback-dialog')).toContainText(
      'ohne Ihre Teilnehmer-ID'
    );

    const message = `Fixture feedback ${testInfo.project.name} ${Date.now()}`;
    await page.locator('#feedback-message').fill(message);
    await page.locator('#feedback-category').selectOption('technical_problem');
    await page.locator('#feedback-dialog .t-btn--primary').click();

    await expect(page.locator('#feedback-dialog')).not.toHaveAttribute('open', '');
    await expect(page.locator('#toast-region')).toContainText(
      'Danke, Ihr Feedback wurde gesendet.'
    );

    await expect
      .poll(
        async () => {
          const response = await request.get(
            `${ORIGIN}/tud_backend/admin/study/${STUDY}/feedback/export.csv`,
            { headers: authHeaders() }
          );
          return response.ok() ? response.text() : '';
        },
        { timeout: 15_000 }
      )
      .toContain(message);
  });

  test('an empty diary offers help after three visible minutes', async ({ page }) => {
    await page.clock.install();
    await openDiary(page, PID, STUDY);

    // One interaction is required, so an abandoned tab never prompts. A
    // synthetic pointerdown avoids opening a gap form during the setup.
    await page.evaluate(() =>
      window.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    );

    await page.clock.fastForward(181_000);

    const toast = page.locator('#toast-region');
    await expect(toast).toContainText('Kommen Sie nicht weiter?');
    await toast.locator('.t-toast__action').click();
    await expect(page.locator('#feedback-dialog[open]')).toBeVisible();
  });
});
