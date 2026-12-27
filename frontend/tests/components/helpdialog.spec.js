/**
 * `ui/helpDialog.js` on a fixture page (D33 rule 8).
 *
 * The app's own help is static: four steps from the locale, one annotated
 * screenshot per layout and language, and a close control. What matters here is
 * that it renders our text (not a study's), that the picture follows the
 * viewport, and that it closes like every other modal.
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {string} [query] */
async function open(page, query = '') {
  await page.goto(`helpdialog.html${query}`);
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

test('shows the app help text in four steps', async ({ page }) => {
  await open(page);
  const help = (await messages(page)).diary.help;

  const dialog = page.locator('#help-dialog');
  await expect(dialog).toHaveAttribute('open', '');
  await expect(dialog.locator('.t-modal__head h2')).toHaveText(help.title);
  await expect(dialog.locator('.t-help__lead')).toHaveText(help.lead);

  const steps = dialog.locator('.t-help__steps > li');
  await expect(steps).toHaveCount(4);
  await expect(steps.locator('h3')).toHaveText([
    help.steps.addTitle,
    help.steps.editTitle,
    help.steps.daysTitle,
    help.steps.submitTitle,
  ]);
  // Step 1 names the form differently per layout; everything else is shared.
  await expect(steps.first().locator('.t-help__only-desktop')).toHaveText(help.steps.addText);
  await expect(steps.first().locator('.t-help__only-mobile')).toHaveText(help.steps.addTextMobile);
  // The parallel tip is a second line of step 1, not a fifth step: the picture
  // shows four markers, and the tip states the study's permission as a condition.
  await expect(steps.first().locator('.t-help__parallel')).toHaveText(help.steps.addParallel);
  await expect(dialog.locator('.t-help__parallel')).toHaveCount(1);
  await expect(steps.nth(1).locator('.t-help__parallel')).toHaveCount(0);
  await expect(dialog.locator('.t-help__note')).toHaveText(help.note);
  await expect(dialog.locator('.t-help__browser')).toHaveText(help.browser);
});

test('the contact sentence appears only when a contact address is configured', async ({ page }) => {
  await open(page, '?contact=1');
  const help = (await messages(page)).diary.help;
  await expect(page.locator('.t-help__contact')).toBeVisible();
  await expect(page.locator('.t-help__contact')).toHaveText(help.contact);

  await open(page);
  await expect(page.locator('.t-help__contact')).toBeHidden();
});

test('the FAQ lists every topic and expands an answer', async ({ page }) => {
  await open(page);
  const help = (await messages(page)).diary.help;
  const dialog = page.locator('#help-dialog');

  await expect(dialog.locator('.t-help__faq-title')).toHaveText(help.faq.title);
  const items = dialog.locator('.t-help__faq-item');
  await expect(items).toHaveCount(Object.keys(help.faq.items).length);
  const timeEntry = dialog.locator('.t-help__faq-item[data-topic="timeEntry"]');
  await expect(timeEntry.locator('summary')).toHaveText(help.faq.items.timeEntry.question);
  await expect(timeEntry.locator('p')).toBeHidden();
  await timeEntry.locator('summary').click();
  await expect(timeEntry.locator('p')).toHaveText(help.faq.items.timeEntry.answer);
});

test('searching the help shows matching answers and hides the default content', async ({ page }) => {
  await open(page);
  const help = (await messages(page)).diary.help;
  const search = page.locator('#help-search');

  await search.fill('picker');
  const first = page.locator('.t-help__results .t-help__result').first();
  await expect(first).toHaveAttribute('data-topic', 'timeEntry');
  await expect(first).toContainText(help.faq.items.timeEntry.question);
  await expect(first).toContainText(help.faq.items.timeEntry.answer);
  await expect(page.locator('.t-help__default')).toBeHidden();
  await expect(page.locator('.t-help__results')).toBeVisible();

  await search.fill('');
  await expect(page.locator('.t-help__default')).toBeVisible();
  await expect(page.locator('.t-help__results')).toBeHidden();
  await expect(page.locator('.t-help__steps > li')).toHaveCount(4);
});

test('a search with no match says so and names the query', async ({ page }) => {
  await open(page);
  const search = page.locator('#help-search');
  await search.fill('qqqqzzzz');
  await expect(page.locator('.t-help__no-results')).toBeVisible();
  await expect(page.locator('.t-help__no-results')).toContainText('qqqqzzzz');
  await expect(page.locator('.t-help__result')).toHaveCount(0);
});

test('Escape clears a search first and closes only on the second press', async ({ page }) => {
  await open(page);
  await page.locator('#help-search').fill('picker');
  await expect(page.locator('.t-help__results')).toBeVisible();

  await page.keyboard.press('Escape');
  await expect(page.locator('#help-dialog')).toHaveAttribute('open', '');
  await expect(page.locator('.t-help__default')).toBeVisible();
  await expect(page.locator('#help-search')).toHaveValue('');

  await page.keyboard.press('Escape');
  await expect(page.locator('#help-dialog')).not.toHaveAttribute('open', '');
});

test('a settled search reports help.searched with the match flag', async ({ page }) => {
  await open(page, '?track=1');
  const search = page.locator('#help-search');

  await search.fill('picker');
  await expect
    .poll(() => page.evaluate(() => window.__events))
    .toEqual([{ name: 'help.searched', props: { query: 'picker', matched: true } }]);

  await search.fill('qqqqzzzz');
  await expect
    .poll(() => page.evaluate(() => window.__events.length))
    .toBe(2);
  expect(
    await page.evaluate(() => window.__events[1])
  ).toEqual({ name: 'help.searched', props: { query: 'qqqqzzzz', matched: false } });
});

test('search stays silent when signal collection is off', async ({ page }) => {
  await open(page);
  await page.locator('#help-search').fill('picker');
  await expect(page.locator('.t-help__result').first()).toBeVisible();
  await page.waitForTimeout(900);
  expect(await page.evaluate(() => window.__events)).toEqual([]);
});

test('the skip sentence follows the study settings', async ({ page }) => {
  await open(page);
  const help = (await messages(page)).diary.help;
  await expect(page.locator('.t-help__skip')).toBeHidden();

  await open(page, '?skip=menu');
  await expect(page.locator('.t-help__skip')).toHaveText(help.steps.submitSkipMenu);
  await expect(page.locator('.t-help__skip')).toBeVisible();

  await open(page, '?skip=review');
  await expect(page.locator('.t-help__skip')).toHaveText(help.steps.submitSkipReview);
  await expect(page.locator('.t-help__skip')).toContainText('Prüfung');
});

test('the parallel tip is translated, not hard-coded', async ({ page }) => {
  await open(page, '?lang=sv');
  const help = (await messages(page, 'sv')).diary.help;
  await expect(page.locator('.t-help__parallel')).toHaveText(help.steps.addParallel);
  await expect(page.locator('.t-help__parallel')).toContainText('Samtidigt');
});

test('the picture follows the layout: desktop above 1200px, phone below it', async ({ page }) => {
  await open(page);
  const image = page.locator('#help-dialog img');
  await expect(image).toHaveAttribute('alt', /.+/);
  // `currentSrc` is empty until the browser has picked a source for the
  // `<picture>`, so a one-shot read races it on a loaded CI runner.
  await expect
    .poll(() => image.evaluate((node) => node.currentSrc))
    .toContain('diary-desktop-de.webp');
  // The path has to resolve, not just look right: the screenshot files live
  // under assets/help/, and a wrong base leaves an empty figure on every device.
  await expect
    .poll(() => image.evaluate((node) => node.complete && node.naturalWidth > 0))
    .toBe(true);

  await page.setViewportSize({ width: 390, height: 800 });
  // `<picture>` re-evaluates its media query on resize; give the browser the
  // frame it needs before reading the chosen source.
  await expect
    .poll(() => image.evaluate((node) => node.currentSrc))
    .toContain('diary-mobile-de.webp');
  // A phone also gets the phone wording and loses the columns sentence.
  await expect(page.locator('.t-help__layout')).toBeHidden();
  await expect(page.locator('.t-help__steps > li').first().locator('.t-help__only-mobile')).toBeVisible();
  await expect(page.locator('.t-help__steps > li').first().locator('.t-help__only-desktop')).toBeHidden();
});

test('the picture is translated with the interface', async ({ page }) => {
  await open(page, '?lang=en');
  await expect
    .poll(() => page.locator('#help-dialog img').evaluate((node) => node.currentSrc))
    .toContain('diary-desktop-en.webp');
});

test('Escape closes it and returns focus to the opener', async ({ page }) => {
  await open(page);
  await expect(page.locator('#help-dialog')).toHaveAttribute('open', '');

  await page.keyboard.press('Escape');
  await expect(page.locator('#help-dialog')).not.toHaveAttribute('open', '');
  await expect(page.locator('#opener')).toBeFocused();
});

test('the footer button closes it too', async ({ page }) => {
  await open(page);
  await page.locator('#help-dialog .t-modal__foot .t-btn').click();
  await expect(page.locator('#help-dialog')).not.toHaveAttribute('open', '');
});

test('a deployment config without assetsUrl drops the picture, not the page', async ({ page }) => {
  // A production config.js written before the key existed must not throw while
  // this module is evaluated: that blanked the whole app, help or not.
  await page.route('**/src/js/config.js', (route) =>
    route.fulfill({
      contentType: 'application/javascript',
      body: `export const config = {
        apiBaseUrl: '/api',
        localesUrl: new URL('../locales/', import.meta.url).href,
        supportedLanguages: ['de', 'en', 'sv'],
        defaultLanguage: 'de',
        multiTimelinePolicy: 'ignore',
        studyName: null,
        participantId: null,
      };`,
    })
  );

  await open(page);
  const dialog = page.locator('#help-dialog');
  await expect(dialog).toHaveAttribute('open', '');
  await expect(dialog.locator('.t-help__steps > li')).toHaveCount(4);
  await expect(dialog.locator('.t-help__figure')).toBeHidden();

  const shot = dialog.locator('.t-help__figure img');
  await expect(shot).toHaveAttribute('alt', /.+/);
  // No empty `src`: that would make the browser request the page itself.
  expect(await shot.getAttribute('src')).toBeNull();
});
