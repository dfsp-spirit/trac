/**
 * The app's own help, as opposed to the study's instructions.
 *
 * It explains the diary page, so it exists whenever the diary does: in the
 * drawer for everyone, and as a button in the topbar on desktop where there is
 * room for it. Opening it is read-only - the diary stays mounted and the stage
 * is untouched.
 */
import { test, expect } from '@playwright/test';
import { HELP_FAQ_TOPICS } from '../../src/js/domain/helpFaq.js';
import { isPhone, openDiary } from './helpers.js';

test.describe('app help', () => {
  test('the drawer offers the help and opens it without leaving the diary', async ({ page }) => {
    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();

    const entry = page.locator('#menu-help');
    await expect(entry).toBeVisible();
    // The study's own text is a different entry with a different name.
    await expect(page.locator('#menu-instructions')).toBeHidden();

    await entry.click();
    const dialog = page.locator('#help-dialog');
    await expect(dialog).toHaveAttribute('open', '');
    await expect(dialog.locator('.t-help__steps > li')).toHaveCount(4);
    await expect(page).toHaveURL(/#\/diary$/);
    // Reading the help is not a decision: the diary is still there behind it.
    await expect(page.locator('#days .t-timeline-day')).toHaveCount(7);
  });

  test('the skip sentence appears only for a study that allows skipping', async ({ page }) => {
    await openDiary(page, 'skip_02_fm6h8y1m', 'newui_11_skip');
    await page.locator('#menu-open').click();
    await page.locator('#menu-help').click();
    await expect(page.locator('#help-dialog .t-help__skip')).toBeVisible();
    await expect(page.locator('#help-dialog .t-help__skip')).toContainText('überspringen');

    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();
    await page.locator('#menu-help').click();
    await expect(page.locator('#help-dialog .t-help__skip')).toBeHidden();
  });

  test('the topbar button is a desktop shortcut, and phones use the drawer', async (
    { page },
    testInfo
  ) => {
    await openDiary(page, 'diary_02');
    const button = page.locator('#help-open');
    if (isPhone(testInfo)) {
      await expect(button).toBeHidden();
      return;
    }
    await expect(button).toBeVisible();
    await button.click();
    await expect(page.locator('#help-dialog')).toHaveAttribute('open', '');
  });

  test('Escape closes the help and returns focus to the control that opened it', async ({
    page,
  }, testInfo) => {
    test.skip(isPhone(testInfo), 'the topbar shortcut does not exist on phones');
    await openDiary(page, 'diary_02');
    await page.locator('#help-open').click();

    const dialog = page.locator('#help-dialog');
    await expect(dialog).toHaveAttribute('open', '');
    await page.keyboard.press('Escape');
    await expect(dialog).not.toHaveAttribute('open', '');
    await expect(page.locator('#help-open')).toBeFocused();
  });

  test('the help offers a searchable FAQ', async ({ page }) => {
    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();
    await page.locator('#menu-help').click();

    const dialog = page.locator('#help-dialog');
    await expect(dialog.locator('.t-help__faq-item')).toHaveCount(HELP_FAQ_TOPICS.length);
    const search = dialog.locator('#help-search');
    await expect(search).toBeVisible();
    // "08:30" appears in the time-entry answers in every locale.
    await search.fill('08:30');
    await expect(dialog.locator('.t-help__result').first()).toBeVisible();
    await search.fill('');
    await expect(dialog.locator('.t-help__steps > li')).toHaveCount(4);
  });
});
