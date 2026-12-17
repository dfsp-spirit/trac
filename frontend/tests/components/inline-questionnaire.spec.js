import { test, expect } from '@playwright/test';

test.describe('inline questionnaire view', () => {
  test('sections and all question types render', async ({ page }) => {
    await page.goto('inline-questionnaire.html');

    await expect(page.locator('.t-page__title')).toHaveText('Kurze Rückfragen');
    await expect(page.locator('.t-inline-section')).toHaveCount(2);
    await expect(page.locator('.t-inline-section__title')).toHaveText([
      'Zu Ihrer Person',
      'Rückmeldung',
    ]);
    await expect(page.locator('input[type="number"]')).toHaveAttribute('min', '18');
    await expect(page.locator('input[type="number"]')).toHaveAttribute('max', '120');
    await expect(page.locator('input[type="radio"]')).toHaveCount(7);
    await expect(page.getByLabel('Stimme gar nicht zu', { exact: false })).toHaveCount(1);
    await expect(page.locator('textarea')).toHaveAttribute('maxlength', '10');
  });

  test('required answers are validated before submitting', async ({ page }) => {
    await page.goto('inline-questionnaire.html');

    await page.getByRole('button', { name: 'Antworten absenden' }).click();

    await expect(page.locator('.t-notice')).toContainText(
      'Bitte prüfen Sie Ihre Antworten'
    );
    await expect(page.locator('.t-inline-question--invalid')).toHaveCount(3);
    expect(await page.evaluate(() => window.__submitted)).toBeNull();
  });

  test('answers are normalised and submitted', async ({ page }) => {
    await page.goto('inline-questionnaire.html');

    await page.locator('input[name="age"]').fill('34');
    await page.getByLabel('Hochschule', { exact: true }).check();
    await page.getByLabel('5 – Stimme voll zu', { exact: true }).check();
    await page.locator('textarea[name="improve"]').fill('Mehr Platz');
    await page.getByRole('button', { name: 'Antworten absenden' }).click();

    await expect
      .poll(() => page.evaluate(() => window.__submitted))
      .toEqual({
        age: 34,
        education: 'university',
        clarity: 5,
        improve: 'Mehr Platz',
      });
  });

  test('a failed submission keeps the form and reports it', async ({ page }) => {
    await page.goto('inline-questionnaire.html?fail=1');

    await page.locator('input[name="age"]').fill('34');
    await page.getByLabel('Schule', { exact: true }).check();
    await page.getByLabel('5 – Stimme voll zu', { exact: true }).check();
    const submit = page.getByRole('button', { name: 'Antworten absenden' });
    await submit.click();

    await expect(page.locator('.t-notice')).toContainText(
      'Ihre Antworten konnten nicht gespeichert werden'
    );
    await expect(submit).toBeEnabled();
    await expect(page.locator('input[name="age"]')).toHaveValue('34');
  });

  test('back returns to the task list', async ({ page }) => {
    await page.goto('inline-questionnaire.html');

    await page.getByRole('button', { name: 'Zurück' }).click();
    expect(await page.evaluate(() => window.__backs)).toBe(1);
  });
});
