/**
 * `ui/activityForm.js` on a fixture page (D33 rule 8): the free-text field.
 *
 * A custom input is a property of the catalogue *row*, and a sub-activity is a
 * row. The pilot study ships sub-activities that ask for the participant's words
 * ("Sport in Innenräumen (z.B. Schwimmen, Kurse)"), so picking one has to offer
 * the text field - it used to be rendered only when the *parent* was a custom
 * input, which silently turned those sub-activities into plain ones.
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {string} [query] */
async function open(page, query = '') {
  await page.goto(`activityform.html${query}`);
  await page.waitForFunction(() => window.__done === true);
}

const textField = (page) => page.locator('#form-text');
const childSelect = (page) => page.locator('#form-child');

/** @param {import('@playwright/test').Page} page */
async function read(page) {
  return page.evaluate(() => window.__read());
}

test.describe('a custom sub-activity', () => {
  test('offers its text field only while it is the chosen row', async ({ page }) => {
    await open(page);

    // Nothing chosen yet: there is nothing to type into.
    await expect(textField(page)).toBeHidden();

    // The plain sub-activity stays plain.
    await childSelect(page).selectOption('1171');
    await expect(textField(page)).toBeHidden();

    // The custom sub-activity asks for the participant's words.
    await childSelect(page).selectOption('1173');
    await expect(textField(page)).toBeVisible();
    // The row names its own prompt; without one the form asks the generic
    // question from the locale files.
    await expect(page.locator('label[for="form-text"]')).toHaveText(
      'Welche Sportart genau?'
    );

    // The prompt follows the row: a custom row without one falls back, and a
    // plain row hides the field entirely.
    await childSelect(page).selectOption('1174');
    await expect(textField(page)).toBeVisible();
    await expect(page.locator('label[for="form-text"]')).toHaveText(
      'Was haben Sie gemacht?'
    );

    // Switching back hides it again - the choice can change while the form is open.
    await childSelect(page).selectOption('1171');
    await expect(textField(page)).toBeHidden();
  });

  test('saves the typed text under the sub-activity, not the parent', async ({ page }) => {
    await open(page);
    await childSelect(page).selectOption('1173');
    await textField(page).fill('Yoga');

    const result = await read(page);
    expect(result.ok).toBe(true);
    expect(result.values).toMatchObject({
      activity_code: 1173,
      activity_name: 'Sport in Innenräumen (z.B. Schwimmen, Kurse): Yoga',
      parent_activity_code: 1166,
    });
  });

  test('refuses to save it without text', async ({ page }) => {
    await open(page);
    await childSelect(page).selectOption('1173');

    const result = await read(page);
    expect(result).toEqual({ ok: false, code: 'form.needsText' });
  });

  test('a plain sub-activity is saved without any text', async ({ page }) => {
    await open(page);
    await childSelect(page).selectOption('1171');

    const result = await read(page);
    expect(result.ok).toBe(true);
    expect(result.values).toMatchObject({
      activity_code: 1171,
      activity_name: 'Joggen: Draußen alleine',
      parent_activity_code: 1166,
    });
  });

  test('opened from the search results, it arrives with the field ready', async ({
    page,
  }) => {
    // The search hit (and the "used recently" shortcut) preselects the
    // sub-activity, so the form must open on its custom row.
    await open(page, '?child=1173');

    await expect(textField(page)).toBeVisible();
    await expect(childSelect(page)).toHaveValue('1173');
  });

  test('editing a stored row prefills the words without its prefix', async ({ page }) => {
    await open(
      page,
      `?child=1173&edit=1&activity_name=${encodeURIComponent(
        'Sport in Innenräumen (z.B. Schwimmen, Kurse): Yoga'
      )}`
    );

    await expect(textField(page)).toBeVisible();
    await expect(textField(page)).toHaveValue('Yoga');

    const result = await read(page);
    expect(result.ok).toBe(true);
    expect(result.values.activity_name).toBe(
      'Sport in Innenräumen (z.B. Schwimmen, Kurse): Yoga'
    );
  });
});

test.describe('the "also on other days" fieldset', () => {
  test('is offered on a multi-day study', async ({ page }) => {
    await open(page);

    await expect(page.locator('.t-days')).toBeVisible();
  });

  test('is hidden on a one-day study and saves only that day', async ({ page }) => {
    await open(page, '?single_day=1');

    await expect(page.locator('.t-days')).toBeHidden();
    await childSelect(page).selectOption('1171');
    const result = await read(page);
    expect(result.ok).toBe(true);
    expect(result.values.day_label_indexes).toEqual([0]);
  });
});

test.describe('a custom activity without sub-activities', () => {
  test('keeps its text field, as before', async ({ page }) => {
    await open(page, '?custom_parent=1');

    await expect(textField(page)).toBeVisible();
    await expect(page.locator('label[for="form-text"]')).toHaveText(
      'Was ist Ihr Beruf?'
    );
    await textField(page).fill('Programmieren');

    const result = await read(page);
    expect(result.ok).toBe(true);
    expect(result.values).toMatchObject({
      activity_code: 1199,
      activity_name: 'Bezahlte Arbeit: Programmieren',
      parent_activity_code: 1199,
    });
  });
});

/**
 * How often an activity happens is an optional answer that only a few catalogue
 * rows offer. It used to be a stacked field at the end of the form, which pushed
 * the dialog past the fold on a 375x667 phone; it now shares a line with the day
 * it qualifies. These pin the layout and the round trip, not the wording.
 */
test.describe('a frequency the activity offers', () => {
  const frequency = (page) => page.locator('#form-frequency');

  test('is absent for an activity that offers no options', async ({ page }) => {
    await open(page, '?child=1171');

    await expect(frequency(page)).toHaveCount(0);
    const result = await read(page);
    expect(result.values.frequency_key).toBeNull();
  });

  test('shares one line with its label, right under the day', async ({ page }) => {
    await open(page, '?freq=1&child=1171');

    await expect(frequency(page)).toBeVisible();
    await expect(page.locator('label[for="form-frequency"]')).toHaveText('Wie oft?');

    // One row: label and select sit on the same line, and the select keeps the
    // full tap height. A stacked field would put the label above the control.
    const label = await page.locator('label[for="form-frequency"]').boundingBox();
    const select = await frequency(page).boundingBox();
    expect(select.height).toBeGreaterThanOrEqual(48);
    expect(label.x + label.width).toBeLessThan(select.x);
    expect(Math.abs(label.y + label.height / 2 - (select.y + select.height / 2))).toBeLessThan(6);

    // It belongs to "when": above the start time, and below the day control.
    const day = await page.locator('#form-day').boundingBox();
    const start = await page.locator('#form-start').boundingBox();
    expect(select.y).toBeGreaterThan(day.y);
    expect(select.y).toBeLessThan(start.y);
  });

  test('states what the empty answer means and saves the chosen key', async ({ page }) => {
    await open(page, '?freq=1&child=1171');

    // Leaving it alone means "every week", so the option says so.
    expect(await frequency(page).locator('option').first().textContent()).toBe(
      'Jede Woche (Standard)'
    );
    expect((await read(page)).values.frequency_key).toBeNull();

    await frequency(page).selectOption('monthly');
    const result = await read(page);
    expect(result.ok).toBe(true);
    expect(result.values.frequency_key).toBe('monthly');
  });

  test('editing a stored row shows the key that was saved', async ({ page }) => {
    await open(page, '?freq=1&child=1171&edit=1&frequency_key=monthly');

    await expect(frequency(page)).toHaveValue('monthly');
    const result = await read(page);
    expect(result.values.frequency_key).toBe('monthly');
  });

  test('a sub-activity offers the options of its row', async ({ page }) => {
    await open(page, '?freq=1&child=1171');

    await expect(frequency(page)).toBeVisible();
    await frequency(page).selectOption('bi-weekly');

    const result = await read(page);
    expect(result.values).toMatchObject({
      activity_code: 1171,
      frequency_key: 'bi-weekly',
    });
  });
});

/**
 * A refused save has to be noticeable - especially the second time, when a
 * participant presses the same button again without having read the box (on a
 * phone it sits below the whole "When?" fieldset, while the empty text field is
 * at the top). Nothing used to change on a repeat: same text, same place,
 * `focus()` on an already focused element.
 */
test.describe('a refused save', () => {
  const notice = (page) => page.locator('.t-form .t-notice');

  test('marks the field it names and puts the cursor there', async ({ page }) => {
    await open(page);
    await childSelect(page).selectOption('1173');

    await page.evaluate(() => window.__showError('form.needsText'));

    await expect(notice(page)).toBeVisible();
    await expect(notice(page)).toHaveAttribute('role', 'alert');
    await expect(textField(page)).toBeFocused();
    await expect(textField(page)).toHaveAttribute('aria-invalid', 'true');
    // The reason travels with the field, not only in the box at the end.
    await expect(textField(page)).toHaveAttribute(
      'aria-describedby',
      await notice(page).locator('p').nth(1).getAttribute('id')
    );
    await expect(page.locator('label[for="form-text"]').locator('..')).toHaveClass(
      /t-field--invalid/
    );
  });

  test('the same refusal twice flashes again instead of standing still', async ({ page }) => {
    await open(page);
    await childSelect(page).selectOption('1173');

    const first = await page.evaluate(() => {
      window.__showError('form.needsText');
      return document.querySelector('.t-form .t-notice').classList.contains('is-pulsing');
    });
    expect(first).toBe(true);

    // One pulse per attempt, never an endless blink: the class leaves with the
    // animation, which is what lets the next press add it again.
    await expect(notice(page)).not.toHaveClass(/is-pulsing/, { timeout: 5_000 });

    const repeat = await page.evaluate(() => {
      window.__showError('form.needsText');
      return document.querySelector('.t-form .t-notice').classList.contains('is-pulsing');
    });
    expect(repeat).toBe(true);
  });

  test('typing in the field withdraws the complaint', async ({ page }) => {
    await open(page);
    await childSelect(page).selectOption('1173');
    await page.evaluate(() => window.__showError('form.needsText'));
    await expect(notice(page)).toBeVisible();

    await textField(page).fill('Yoga');

    // A stale "Say what you did" over a filled field is wrong, and it also
    // leaves the next refusal nothing to change on screen.
    await expect(notice(page)).toBeHidden();
    await expect(textField(page)).not.toHaveAttribute('aria-invalid', 'true');
  });

  test('a times complaint marks both fields, since either end may be the fix', async ({ page }) => {
    await open(page);

    await page.evaluate(() => window.__showError('time.end_not_after_start'));

    await expect(page.locator('#form-start')).toHaveAttribute('aria-invalid', 'true');
    await expect(page.locator('#form-end')).toHaveAttribute('aria-invalid', 'true');
    // The first field takes the cursor, so a phone opens on the value to read.
    await expect(page.locator('#form-start')).toBeFocused();
  });

  test('a refusal about no field takes focus itself and is read out', async ({ page }) => {
    await open(page);

    // "The study is paused right now" has no field to point at.
    await page.evaluate(() => window.__showError('study_unavailable'));

    await expect(notice(page)).toBeFocused();
    await expect(page.locator('.t-field--invalid')).toHaveCount(0);
  });
});

test.describe('alternative typed time entry', () => {
  test('replaces the native picker with a plain HH:MM text field', async ({ page }) => {
    await open(page, '?typed=1&child=1171');

    const start = page.locator('#form-start');
    const end = page.locator('#form-end');
    await expect(start).toHaveAttribute('inputmode', 'numeric');
    await expect(start).toHaveValue('08:00');
    await expect(page.locator('.t-time-range__hint')).toBeVisible();
    await expect(page.locator('.t-time-range__hint')).toContainText('08:30');

    await start.fill('0830');
    await start.blur();
    await expect(start).toHaveValue('08:30');
    await end.fill('1100');
    await end.blur();
    await expect(end).toHaveValue('11:00');

    const result = await read(page);
    expect(result.ok).toBe(true);
    expect(result.values).toMatchObject({ start_minutes: 510, end_minutes: 660 });
  });

  test('an invalid typed time is refused with its own message', async ({ page }) => {
    await open(page, '?typed=1&child=1171');

    const start = page.locator('#form-start');
    await start.fill('abc');
    const result = await read(page);

    expect(result).toEqual({ ok: false, code: 'time.invalid_format' });
    await start.blur();
    await expect(start).toHaveValue('abc');
  });

  test('the native picker stays the default', async ({ page }) => {
    await open(page, '?child=1171');

    await expect(page.locator('#form-start')).toHaveJSProperty('type', 'time');
    await expect(page.locator('.t-time-range__hint')).toBeHidden();
  });
});
