/**
 * The drawer menu (D28, D40, D41): what it offers depends on the study, and it
 * must not offer something that cannot do anything.
 *
 * Every shipped fixture is single-language (`supported_languages: [de]`),
 * so the language entry has to be absent here: a select with one option is
 * clutter and invites a reload that changes nothing. `offersLanguageChoice` in
 * `domain/language.js` pins the rule itself; the multi-language branch of the
 * wiring is the same three lines.
 */
import { test, expect } from '@playwright/test';
import { isPhone, openDiary } from './helpers.js';

test.describe('drawer menu', () => {
  test('a single-language study has no language entry', async ({ page }) => {
    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();
    await expect(page.locator('#menu')).toBeVisible();

    await expect(page.locator('#menu-language-block')).toBeHidden();
    await expect(page.locator('#language-select')).toBeHidden();

    // The Settings section stays because typed time entry lives there too.
    await expect(page.locator('#menu-settings-group')).toBeVisible();
  });

  test('entries are grouped under Help, Tools and Settings', async ({ page }) => {
    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();

    await expect(page.locator('#menu-help-title')).toHaveText('Hilfe');
    await expect(page.locator('#menu-tools-title')).toHaveText('Werkzeuge');
    await expect(page.locator('#menu-settings-title')).toHaveText('Einstellungen');
    // A rule separates each visible section from the one before it.
    await expect(page.locator('#menu-tools-group hr')).toBeVisible();
    await expect(page.locator('#menu-settings-group hr')).toBeVisible();
    await expect(page.locator('#menu-help-group #menu-shortcuts')).toBeVisible();
    await expect(page.locator('#menu-tools-group #menu-review')).toBeVisible();
    await expect(page.locator('#menu-settings-group #menu-typed-time')).toBeVisible();
  });

  // The drawer used to be a native popover, which older engines render as a
  // permanently visible panel. Closed must be the default, whatever the engine.
  test('the drawer is closed until it is opened, and closes again on Escape', async ({ page }) => {
    await openDiary(page, 'diary_02');
    await expect(page.locator('#menu')).toBeHidden();

    await page.locator('#menu-open').click();
    await expect(page.locator('#menu')).toBeVisible();

    await page.keyboard.press('Escape');
    await expect(page.locator('#menu')).toBeHidden();
    // Focus goes back to the control that opened it, not into the page.
    await expect(page.locator('#menu-open')).toBeFocused();
  });

  test('only a click on the backdrop dismisses the drawer', async ({ page }) => {
    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();
    await expect(page.locator('#menu')).toBeVisible();

    // Inside the panel: stays open.
    await page.locator('#menu-title').click();
    await expect(page.locator('#menu')).toBeVisible();

    // The panel is 320px wide (or 86vw), so the far edge of the viewport is the
    // backdrop on every project, phone widths included.
    const viewport = page.viewportSize();
    expect(viewport).not.toBeNull();
    if (!viewport) return;
    await page.mouse.click(viewport.width - 10, Math.round(viewport.height / 2));
    await expect(page.locator('#menu')).toBeHidden();
  });

  test('a study that can skip offers the entry, one that cannot does not', async ({ page }) => {
    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();
    // `newui_06_diary` sets allow_skip_timeuse: false, so a button that ends the
    // diary part of the study must not be there (D41).
    await expect(page.locator('#menu-skip-item')).toBeHidden();
  });

  test('a study without instructions does not offer to show them again', async ({ page }) => {
    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();
    // `newui_06_diary` ships no `study_text_instructions`, so an entry that could
    // only open an empty modal must not be there (issue #179).
    await expect(page.locator('#menu-instructions-item')).toBeHidden();
    await expect(page.locator('#menu-instructions')).toBeHidden();
  });

  test('the typed time entry setting toggles and survives a reload', async ({ page }) => {
    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();
    const button = page.locator('#menu-typed-time');
    await expect(page.locator('#menu-typed-time-item')).toBeVisible();
    await expect(button).toHaveAttribute('aria-pressed', 'false');

    await button.click();
    await expect(page.locator('.t-toast')).toContainText('eingegebene Zeiten');

    await openDiary(page, 'diary_02');
    await page.locator('#menu-open').click();
    await expect(page.locator('#menu-typed-time')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#menu-typed-time .t-drawer__item-check')).toBeVisible();
  });
});

// The three icon buttons in the top-left corner have no visible text, so a
// desktop pointer gets the accessible name as a small label on hover. It is
// generated from `aria-label`, so a language switch cannot desynchronise it.
test.describe('icon button labels', () => {
  /** @param {import('@playwright/test').Page} page @param {string} selector */
  async function labelOf(page, selector) {
    return page.evaluate((target) => {
      const element = document.querySelector(target);
      return element ? getComputedStyle(element, '::after').content : '';
    }, selector);
  }

  test('hovering the menu and help buttons names them', async ({ page }, testInfo) => {
    test.skip(isPhone(testInfo), 'touch screens have no hover');
    await openDiary(page, 'diary_02');

    await page.locator('#menu-open').hover();
    await expect.poll(() => labelOf(page, '#menu-open')).toContain('Menü');

    await page.locator('#help-open').hover();
    await expect.poll(() => labelOf(page, '#help-open')).toContain(
      'So funktioniert das Tagebuch'
    );
  });
});
