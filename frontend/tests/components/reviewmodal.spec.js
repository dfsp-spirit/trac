/**
 * `ui/reviewModal.js` on a fixture page (D33 rule 8).
 *
 * Two things here were invisible from the list fixture: the head's layout (the
 * close button belongs in the corner, not after the title) and the sentence
 * that states what the study actually asks for - which the diary never says.
 */
import { test, expect } from '@playwright/test';

// A phone width, where the head's layout is the one participants get.
test.use({ viewport: { width: 400, height: 800 } });

/**
 * @param {import('@playwright/test').Page} page
 * @param {{min?: number, dayStart?: number, subject?: string, seeded?: boolean, boot?: boolean, incomplete?: boolean, skip?: boolean}} [options]
 */
async function open(
  page,
  { min = 600, dayStart = 0, subject = '', seeded = false, boot = false, incomplete = false, skip = false } = {}
) {
  const query = new URLSearchParams({ min: String(min), daystart: String(dayStart) });
  if (subject) query.set('subject', subject);
  if (seeded) query.set('seeded', '1');
  if (boot) query.set('boot', '1');
  if (incomplete) query.set('incomplete', '1');
  if (skip) query.set('skip', '1');
  await page.goto(`reviewmodal.html?${query}`);
  await page.waitForFunction(() => window.__done === true);
}

test('the close button sits in the top-right corner of the head', async ({ page }) => {
  await open(page);

  const gap = await page.evaluate(() => {
    const head = document.querySelector('#review-dialog .t-modal__head');
    const close = head?.querySelector('button:last-child');
    if (!head || !close) return null;
    return head.getBoundingClientRect().right - close.getBoundingClientRect().right;
  });

  // The head carries `--space-1` of end padding; what must not happen is the
  // button following the title into the middle (that gap was ~96px).
  expect(gap).not.toBeNull();
  expect(gap).toBeLessThanOrEqual(8);
});

test('the requirement is stated once, above the days', async ({ page }) => {
  await open(page, { min: 600 });

  await expect(page.locator('.t-review__requirement p').first()).toHaveText(
    'Für jeden Tag sind mindestens 10 Std. (600 Min.) Aktivitäten nötig.'
  );
});

test('a study without a daily minimum says so, including that a day needs an entry', async ({ page }) => {
  await open(page, { min: 0 });

  await expect(page.locator('.t-review__requirement p').first()).toHaveText(
    'Diese Studie hat kein Tagesminimum — es genügt, wenn jeder Tag mindestens einen Eintrag hat.'
  );
});

test('the lead explains how to read the bars, whose axis names the ends of the day', async ({
  page,
}) => {
  await open(page);

  await expect(page.locator('.t-review__requirement .t-hint')).toHaveText(
    'Jeder Tag ist ein Balken, gelesen von links nach rechts: Die Angaben darüber zeigen Beginn, Mitte und Ende des Tages.'
  );
  // The labels are the visual counterpart of the sentence: one axis above the
  // first day, hidden from assistive tech like the strips it describes.
  await expect(page.locator('.t-review__axis')).toHaveAttribute('aria-hidden', 'true');
  await expect(page.locator('.t-review__axis span')).toHaveText(['00:00', '12:00', '00:00']);
});

test('the axis follows a day window that does not start at midnight', async ({ page }) => {
  await open(page, { dayStart: 240 });

  await expect(page.locator('.t-review__axis span')).toHaveText(['04:00', '16:00', '04:00']);
});

test('the requirement belongs to the week, not to the confirmation', async ({ page }) => {
  await open(page);
  await expect(page.locator('.t-review__requirement')).toBeVisible();

  await page.locator('.t-modal__foot .t-btn--primary').click();

  await expect(page.locator('.t-modal__head h2')).toHaveText('Tagebuch absenden?');
  await expect(page.locator('.t-review__requirement')).toBeHidden();
});

test('the submit label is translated when the dialog was built before the locale loaded', async ({ page }) => {
  await open(page, { boot: true });

  await expect(page.locator('.t-modal__foot .t-btn')).toHaveText('Tagebuch absenden');
});

test('a proxy study names the child in the title', async ({ page }) => {
  await open(page, { subject: 'Ada' });

  await expect(page.locator('#review-title')).toHaveText('Tagebuch für Ada prüfen');
});

test('a self-report study keeps the generic title', async ({ page }) => {
  await open(page);

  await expect(page.locator('#review-title')).toHaveText('Tagebuch prüfen');
});

test('a copied diary needs the acknowledgement before it can be sent', async ({ page }) => {
  await open(page, { subject: 'Ada', seeded: true });

  const ack = page.locator('.t-review__ack input');
  const submit = page.locator('.t-modal__foot .t-btn');
  await expect(ack).not.toBeChecked();
  await expect(page.locator('.t-review__ack')).toContainText(
    'Ich habe die Einträge für Ada durchgesehen und angepasst'
  );
  await expect(submit).toBeDisabled();
  await expect(submit).not.toHaveClass(/t-btn--primary/);
  await expect(page.locator('.t-modal__foot .t-hint')).toHaveText(
    'Absenden ist erst möglich, wenn du das bestätigst.'
  );

  await ack.check();
  await expect(submit).toBeEnabled();
  await expect(submit).toHaveClass(/t-btn--primary/);
  await expect(page.locator('.t-modal__foot .t-hint')).toHaveText(
    'Vor dem Absenden bestätigst du im nächsten Schritt.'
  );

  await submit.click();
  await expect(page.locator('#review-title')).toHaveText('Tagebuch absenden?');
});

test('an adapted diary asks for no acknowledgement', async ({ page }) => {
  await open(page, { subject: 'Ada' });

  await expect(page.locator('.t-review__ack')).toHaveCount(0);
});

test('a seeded diary without a child name cannot ask for the acknowledgement', async ({ page }) => {
  await open(page, { seeded: true });

  await expect(page.locator('.t-review__ack')).toHaveCount(0);
});

test('an incomplete submit offers the skip route only when the study allows it', async ({
  page,
}) => {
  await open(page, { incomplete: true, skip: true });
  await page.locator('.t-modal__foot .t-btn').click();

  const notice = page.locator('#review-dialog .t-notice');
  await expect(notice.locator('.t-notice__title')).toHaveText(
    'Einige Tage sind noch nicht vollständig'
  );
  await expect(notice).toContainText('Bei diesen Tagen fehlen noch Minuten: Montag, Dienstag.');
  await expect(notice).toContainText('Wenn du nicht weitermachen möchtest');

  const skip = notice.locator('.t-review__skip');
  await expect(skip).toHaveText('Tagebuch überspringen…');
  await expect(skip).toHaveClass(/t-btn--ghost/);
  await skip.click();
  expect(await page.evaluate(() => window.__skipClicks)).toBe(1);

  await open(page, { incomplete: true, skip: false });
  await page.locator('.t-modal__foot .t-btn').click();
  await expect(page.locator('#review-dialog .t-notice')).toBeVisible();
  await expect(page.locator('#review-dialog .t-review__skip')).toHaveCount(0);
});
