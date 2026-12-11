/**
 * Coming back to a closed study with the same invitation link.
 *
 * A closed (invitation-only) study admits exactly the participant ids on its
 * list: `GET study-config` answers 403 `study_access_denied` for anything else.
 * The app used to report that as "That did not work - please check your
 * connection", with a *Try again* button that reloads the same URL and can
 * therefore never succeed. That is what a participant saw after waiting on the
 * consent page, closing the browser and opening the invitation link again.
 *
 * Two behaviours are pinned here:
 *  1. an invitation link that names a participant keeps working after the
 *     browser is closed (fresh context: no cookies, no storage), and
 *  2. a link that names nobody is explained as an invalid invitation - not as a
 *     broken connection - including a study link without any `pid`, for which
 *     the app has to invent an id and can never be authorized.
 *
 * `newui_07_consent` is closed (`allow_unlisted_participants: false`) and its
 * participant sits at the consent stage, so these visits write no data and can
 * run repeatedly.
 */
import { test, expect } from '@playwright/test';
import { BASE_URL, passWelcome } from './helpers.js';

const STUDY = 'newui_07_consent';
const PID = 'consent_02_o3uajgzf';

/**
 * The consent page, in English whatever the machine's browser language is.
 *
 * @param {import('@playwright/test').Page} page
 * @param {string} url
 */
async function openConsent(page, url) {
  await page.goto(url);
  await passWelcome(page);
  await expect.poll(() => page.evaluate(() => window.location.hash)).toBe('#/consent');
  await expect(page.locator('.t-page__title')).toHaveText('Before you start');
  await expect(page.locator('.t-page__actions button')).toHaveText([
    'I agree',
    'I do not agree',
  ]);
}

test.describe('a closed study invitation link', () => {
  test('still opens the consent page after the browser was closed', async ({
    browser,
  }) => {
    // The first visit is the reported one: open the link, wait on the consent
    // page, close the browser.
    const firstContext = await browser.newContext();
    const firstPage = await firstContext.newPage();
    await openConsent(
      firstPage,
      `${BASE_URL}index.html?study=${STUDY}&pid=${PID}&lang=en`
    );
    await firstContext.close();

    // Opening the same link again must not depend on anything the closed
    // browser left behind, so this is a brand-new context: no cookies, no
    // localStorage, no sessionStorage.
    const reopenedContext = await browser.newContext();
    const reopenedPage = await reopenedContext.newPage();
    await openConsent(
      reopenedPage,
      `${BASE_URL}index.html?study=${STUDY}&pid=${PID}&lang=en`
    );
    await expect(reopenedPage.locator('.t-shell')).toBeHidden();
    await reopenedContext.close();
  });

  test('names the invitation as the problem, not the connection', async ({ page }) => {
    await page.goto(`${BASE_URL}index.html?study=${STUDY}&pid=no_such_participant&lang=en`);

    await expect(page.locator('.t-page__title')).toHaveText(
      'This invitation link is not valid'
    );
    await expect(page.locator('.t-page__lead')).toHaveText(
      'It does not belong to a participant in this study. Please open the most recent invitation link you received, or contact the research team.'
    );
    // The same id gets the same 403 on every reload, so a retry button would
    // only repeat the failure.
    await expect(page.locator('.t-page__actions button')).toHaveCount(0);
    // None of the connection-failure copy may appear.
    await expect(page.locator('.t-stage')).not.toContainText('check your connection');
    await expect(page.locator('.t-shell')).toBeHidden();
  });

  test('a study link without a participant id is refused the same way', async ({
    page,
  }) => {
    // A shared link for a study that has since been closed: the app invents a
    // participant id (`ui/identity.js`), which is exactly the thing a closed
    // study cannot admit. The participant must be told to use their invitation.
    await page.goto(`${BASE_URL}index.html?study=${STUDY}&lang=en`);

    await expect(page.locator('.t-page__title')).toHaveText(
      'This invitation link is not valid'
    );
    await expect(page.locator('.t-page__actions button')).toHaveCount(0);
    await expect(page.locator('.t-shell')).toBeHidden();
  });
});
