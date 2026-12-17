/**
 * `views/tasks.js` on a fixture page (D33 rule 8, D37).
 *
 * The e2e spec proves the flow; this one proves the view's own contract: an open
 * task is a link, a confirmed task is not, a locked one shows the reason the
 * server gave and never a link, a launched-but-unconfirmed task says so, and
 * "refresh" is disabled while it is in flight so a nervous participant cannot
 * fire it twice.
 */
import { test, expect } from '@playwright/test';

test.describe('tasks view', () => {
  test('an open task is a link to the launch endpoint', async ({ page }) => {
    await page.goto('tasks.html');

    await expect(page.locator('.t-task')).toHaveCount(1);
    await expect(page.locator('.t-task__name')).toHaveText('Fixture: Umfrage ausfüllen');
    await expect(page.locator('.t-task__hint')).toHaveText('Externe Aufgabe für den Test.');
    await expect(page.locator('.t-task a.t-btn')).toHaveAttribute(
      'href',
      '/tud_backend/api/studies/demo/external-tasks/launch?token=fixture-token'
    );
    await expect(page.locator('.t-task__done')).toHaveCount(0);
  });

  test('a confirmed task is a checkmark, not a link', async ({ page }) => {
    await page.goto('tasks.html?confirmed=1');

    await expect(page.locator('.t-task__done')).toHaveCount(1);
    await expect(page.locator('.t-task a.t-btn')).toHaveCount(0);
    await expect(page.locator('.t-task__done svg')).toHaveCount(1);
  });

  test('a level-locked task says why and offers no link', async ({ page }) => {
    // Level n + 1 opens only once every task of level n is confirmed; the server
    // decides that and sends `locked_reason`.
    await page.goto('tasks.html?lock=level');

    await expect(page.locator('.t-task')).toHaveCount(1);
    await expect(page.locator('.t-task a.t-btn')).toHaveCount(0);
    await expect(page.locator('.t-task__locked svg')).toHaveCount(1);
    await expect(page.locator('.t-task__locked')).toHaveText(
      'Verfügbar, sobald die vorherigen Aufgaben erledigt sind.'
    );
    await expect(page.locator('.t-task__done')).toHaveCount(0);
  });

  test('a diary-locked task says the diary has to be submitted first', async ({ page }) => {
    // The reason a payment task waits: nothing may be opened before the diary is
    // handed in, even though the participant is already on this page.
    await page.goto('tasks.html?lock=diary');

    await expect(page.locator('.t-task a.t-btn')).toHaveCount(0);
    await expect(page.locator('.t-task__locked')).toHaveText(
      'Verfügbar, sobald Ihr Tagebuch abgeschickt ist.'
    );
  });

  test('the hint line disappears with the description', async ({ page }) => {
    await page.goto('tasks.html?description=0');

    await expect(page.locator('.t-task')).toHaveCount(1);
    await expect(page.locator('.t-task__hint')).toHaveCount(0);
  });

  test('a launched task says the confirmation is pending', async ({ page }) => {
    await page.goto('tasks.html?launched=1');

    await expect(page.locator('.t-task__pending')).toHaveText('Bestätigung ausstehend');
    await expect(page.locator('.t-task a.t-btn')).toHaveText('Erneut öffnen');
    await expect(page.locator('.t-task__done')).toHaveCount(0);
  });

  test('refreshing disables the button while it runs', async ({ page }) => {
    await page.goto('tasks.html');

    const again = page.getByRole('button', { name: 'Aktualisieren' });
    await again.click();
    await expect(again).toBeDisabled();
    await expect(again).toBeEnabled();

    expect(await page.evaluate(() => window.__refreshes)).toBe(1);
  });

  test('a failed refresh still re-enables the button', async ({ page }) => {
    await page.goto('tasks.html?fail=1');

    const again = page.getByRole('button', { name: 'Aktualisieren' });
    await again.click();
    await expect(page.locator('.t-page__actions')).toBeVisible();
    // The view re-throws after the finally block; the button must not stay dead.
    await expect(again).toBeEnabled();
  });

  test('the title counts the tasks still owed', async ({ page }) => {
    await page.goto('tasks.html?second=1');

    await expect(page.locator('.t-task')).toHaveCount(2);
    await expect(page.locator('.t-page__title')).toHaveText('Noch 2 Schritte');
  });

  test('is a page frame with a lead, an explanation and one action', async ({ page }) => {
    await page.goto('tasks.html');

    await expect(page.locator('.t-page__title')).toHaveText('Noch 1 Schritt');
    await expect(page.locator('.t-page__lead')).toHaveText(
      'Das Forschungsteam braucht dies, um Ihre Teilnahme abzuschließen.'
    );
    await expect(page.locator('.t-hint')).toHaveText(
      'Einige Aufgaben öffnen sich auf externen Seiten; andere sind kurze Fragen, die Sie direkt hier beantworten. Nach einer externen Aufgabe kehren Sie automatisch hierher zurück.'
    );
    await expect(page.locator('h1')).toHaveCount(1);
    await expect(page.locator('.t-page__actions button')).toHaveCount(1);
    // Nothing on this page submits the study, so nothing is the primary action.
    await expect(page.locator('.t-btn--primary')).toHaveCount(0);
    await expect(page.locator('.t-page__actions button')).toHaveClass(/t-btn--secondary/);
  });
});

test.describe('tasks view self-confirmation', () => {
  test('is hidden unless the task allows it', async ({ page }) => {
    await page.goto('tasks.html?launched=1');

    await expect(page.locator('.t-task__self-confirm')).toHaveCount(0);
  });

  test('a ready fallback requires the checkbox before it posts', async ({ page }) => {
    await page.goto('tasks.html?selfconfirm=ready');

    const panel = page.locator('.t-task__self-confirm');
    await expect(panel).toBeVisible();
    const checkbox = panel.locator('.t-task__self-confirm-input');
    const action = panel.getByRole('button', { name: 'Abschluss bestätigen' });
    await expect(checkbox).toBeEnabled();
    await expect(action).toBeEnabled();

    await action.click();
    await expect(panel.locator('.t-task__self-confirm-status')).toHaveText(
      'Bitte zuerst das Kästchen anklicken.'
    );
    expect(await page.evaluate(() => window.__selfConfirms)).toEqual([]);

    await checkbox.check();
    await action.click();
    await expect
      .poll(() => page.evaluate(() => window.__selfConfirms))
      .toEqual(['fixture_survey']);
  });

  test('the fallback stays disabled during the configured delay', async ({ page }) => {
    await page.goto('tasks.html?selfconfirm=waiting');

    const panel = page.locator('.t-task__self-confirm');
    await expect(panel.locator('.t-task__self-confirm-input')).toBeDisabled();
    await expect(panel.getByRole('button', { name: 'Abschluss bestätigen' })).toBeDisabled();
    await expect(panel.locator('.t-task__self-confirm-hint')).toHaveText(
      /in etwa \d+ Min\./
    );
  });

  test('an inline questionnaire opens inside the app instead of a launch link', async ({ page }) => {
    await page.goto('tasks.html?inline=1');

    await expect(page.locator('.t-task')).toHaveCount(2);
    const inlineItem = page.locator('.t-task', { hasText: 'Fixture: Kurze Rückfragen' });
    await expect(inlineItem.locator('a.t-btn')).toHaveCount(0);
    await inlineItem.getByRole('button', { name: 'Beantworten' }).click();
    expect(await page.evaluate(() => window.__inlineOpens)).toEqual(['fixture_inline']);
  });
});
