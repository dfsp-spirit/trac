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

/** @param {import('@playwright/test').Page} page @param {{min?: number, max?: number}} [options] */
async function open(page, { min = 600, max = 2 } = {}) {
  await page.goto(`reviewmodal.html?min=${min}&max=${max}`);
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
    'Für jeden Tag sind mindestens 10 Std. Aktivitäten nötig.'
  );
});

test('a study without a daily minimum says so, including that a day needs an entry', async ({ page }) => {
  await open(page, { min: 0 });

  await expect(page.locator('.t-review__requirement p').first()).toHaveText(
    'Diese Studie hat kein Tagesminimum — es genügt, wenn jeder Tag mindestens einen Eintrag hat.'
  );
});

test('recording two things at once is mentioned only when the study allows it', async ({ page }) => {
  await open(page, { max: 2 });
  await expect(page.locator('.t-review__requirement .t-hint')).toHaveText(
    'Wenn Sie zwei Dinge gleichzeitig gemacht haben, können Sie beide eintragen (z. B. Musik hören in der Tram).'
  );

  await open(page, { max: 1 });
  await expect(page.locator('.t-review__requirement .t-hint')).toHaveCount(0);
});

test('the requirement belongs to the week, not to the confirmation', async ({ page }) => {
  await open(page);
  await expect(page.locator('.t-review__requirement')).toBeVisible();

  await page.locator('.t-modal__foot .t-btn--primary').click();

  await expect(page.locator('.t-modal__head h2')).toHaveText('Tagebuch absenden?');
  await expect(page.locator('.t-review__requirement')).toBeHidden();
});
