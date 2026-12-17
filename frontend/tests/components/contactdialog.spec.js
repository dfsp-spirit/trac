/**
 * `ui/contactDialog.js` on a fixture page (D33 rule 8).
 *
 * The page renders whichever contacts the study config and the deployment
 * settings provide: two sections plus the CC hint when both exist, one section
 * when only one does, and a single shared section when both roles use the same
 * address. The addresses double as the link text, and a helpdesk URL opens in a
 * new tab.
 */
import { test, expect } from '@playwright/test';

/**
 * @param {import('@playwright/test').Page} page
 * @param {string} [query]
 */
async function open(page, query = '') {
  await page.goto(`contactdialog.html${query}`);
  await page.waitForFunction(() => window.__done === true);
  await page.locator('#opener').click();
}

/** @param {import('@playwright/test').Page} page @param {string} [language] */
async function messages(page, language = 'de') {
  return page.evaluate(async (lang) => {
    const response = await fetch(`/src/locales/${lang}.json`);
    return response.json();
  }, language);
}

/** @param {import('@playwright/test').Page} page */
const dialog = (page) => page.locator('#contact-dialog');

test('both contacts: two role sections, mailto links, the note and the CC hint', async ({
  page,
}) => {
  await open(
    page,
    '?study=study%40example.org&note=Mention%20your%20participant%20code.&support=support%40example.org'
  );
  const contact = (await messages(page)).diary.contact;

  await expect(dialog(page)).toHaveAttribute('open', '');
  await expect(dialog(page).locator('h2')).toHaveText(contact.title);
  const sections = dialog(page).locator('.t-contact__section');
  await expect(sections).toHaveCount(2);
  await expect(sections.locator('h3')).toHaveText([contact.studyTitle, contact.supportTitle]);
  await expect(sections.nth(0).locator('.t-contact__address a')).toHaveText('study@example.org');
  await expect(sections.nth(0).locator('.t-contact__address a')).toHaveAttribute(
    'href',
    'mailto:study@example.org'
  );
  await expect(sections.nth(0).locator('.t-contact__note')).toHaveText(
    'Mention your participant code.'
  );
  await expect(sections.nth(1).locator('.t-contact__address a')).toHaveText(
    'support@example.org'
  );
  await expect(sections.nth(1).locator('.t-contact__address a')).toHaveAttribute(
    'href',
    'mailto:support@example.org'
  );
  await expect(dialog(page).locator('.t-contact__cc')).toBeVisible();
  await expect(dialog(page).locator('.t-contact__cc')).toHaveText(contact.ccHint);
});

test('only the study contact: one section and no CC hint', async ({ page }) => {
  await open(page, '?study=study%40example.org');
  const contact = (await messages(page)).diary.contact;

  const sections = dialog(page).locator('.t-contact__section');
  await expect(sections).toHaveCount(1);
  await expect(sections.locator('h3')).toHaveText(contact.studyTitle);
  await expect(dialog(page).locator('.t-contact__cc')).toBeHidden();
  await expect(dialog(page).locator('.t-contact__note')).toHaveCount(0);
});

test('technical support: a helpdesk URL opens in a new tab and says so', async ({
  page,
}) => {
  await open(page, '?support=https%3A%2F%2Fhelpdesk.example.org%2Ftrac');

  const link = dialog(page).locator('.t-contact__address a');
  await expect(link).toHaveAttribute('href', 'https://helpdesk.example.org/trac');
  await expect(link).toHaveAttribute('target', '_blank');
  await expect(link).toContainText('(öffnet in einem neuen Tab)');
  await expect(dialog(page).locator('.t-contact__cc')).toBeHidden();
});

test('the same address for both roles is one shared section', async ({ page }) => {
  await open(page, '?study=team%40example.org&support=team%40example.org');
  const contact = (await messages(page)).diary.contact;

  const sections = dialog(page).locator('.t-contact__section');
  await expect(sections).toHaveCount(1);
  await expect(sections.locator('h3')).toHaveText(contact.sharedTitle);
  await expect(sections.locator('.t-contact__address a')).toHaveText('team@example.org');
  await expect(dialog(page).locator('.t-contact__cc')).toBeHidden();
});

test('the close button dismisses the dialog', async ({ page }) => {
  await open(page, '?study=study%40example.org');
  await dialog(page).locator('.t-modal__foot button').click();
  await expect(dialog(page)).not.toHaveAttribute('open', '');
});
