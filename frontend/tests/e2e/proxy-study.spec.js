/**
 * The whole proxy flow in one sitting (D18, D36): a parent fills in a one-day
 * diary for the first child, submits it, takes the previous child's entries as
 * the starting point for the second child, adapts one of them and submits that
 * diary too.
 *
 * The fixture study (`newui_18_proxy`) is seeded from
 * `backend/studies_config_new.json`; its participants can only come from a
 * roster, so this spec uploads one through the admin endpoint before it drives
 * the parent's link - that is how a real proxy study gets its families.
 *
 * Repeatable on the same database: the roster upload is idempotent, and both
 * children's diaries are reset through the admin endpoint before and after the
 * test, so a previous run's submissions do not leak into this one.
 */
import { test, expect } from '@playwright/test';
import {
  BASE_URL,
  ORIGIN,
  addActivity,
  adminAuth,
  setTime,
} from './helpers.js';

const STUDY = 'newui_18_proxy';
const PARENT = 'proxy_parent';
const CHILDREN = [
  { pid: 'proxy_child_a', name: 'Ada' },
  { pid: 'proxy_child_b', name: 'Bo' },
];
const REVIEW = '#review-dialog';

function adminHeaders() {
  const { username, password } = adminAuth();
  return {
    Authorization: `Basic ${Buffer.from(`${username}:${password}`).toString('base64')}`,
  };
}

/**
 * Upload the parent and both children. The long roster format is the same one
 * the institute sends; an empty deadline cell is allowed.
 */
async function uploadRoster(request) {
  const rows = [
    'parent_id,subject_id,subject_name,latest_possible_submission_at',
    ...CHILDREN.map((child) => `${PARENT},${child.pid},${child.name},`),
  ];
  const response = await request.post(
    `${ORIGIN}/tud_backend/api/admin/studies/${STUDY}/import-participants`,
    {
      headers: adminHeaders(),
      multipart: {
        file: {
          name: 'roster.csv',
          mimeType: 'text/csv',
          buffer: Buffer.from(`${rows.join('\n')}\n`, 'utf8'),
        },
      },
    }
  );
  expect(
    response.ok(),
    `roster upload failed: ${response.status()} ${await response.text()}`
  ).toBeTruthy();
}

/**
 * Clear one participant's diary and submission state, so the flow starts from a
 * parent who has never opened a questionnaire.
 */
async function resetParticipant(request, pid) {
  const response = await request.delete(
    `${ORIGIN}/tud_backend/api/admin/studies/${STUDY}/participants/${encodeURIComponent(pid)}/data`,
    { headers: adminHeaders() }
  );
  expect(
    response.ok(),
    `reset of ${pid} failed: ${response.status()} ${await response.text()}`
  ).toBeTruthy();
}

async function resetFamily(request) {
  await resetParticipant(request, PARENT);
  for (const child of CHILDREN) await resetParticipant(request, child.pid);
}

test.describe('proxy study', () => {
  test.beforeEach(async ({ request }) => {
    await uploadRoster(request);
    await resetFamily(request);
  });

  test.afterEach(async ({ request }) => {
    await resetFamily(request);
  });

  test('a parent fills in both children, copying and adapting the first diary', async ({
    page,
  }) => {
    await page.goto(`${BASE_URL}?study=${STUDY}&pid=${PARENT}`);

    // The parent knows which children come in which order before starting.
    await expect(page.locator('.t-page__title')).toHaveText('Welcome');
    await expect(page.locator('.t-welcome__children-list .t-welcome__child')).toHaveText([
      'Ada',
      'Bo',
    ]);
    await page.locator('.t-page__actions .t-btn--primary').click();
    await expect(page.locator('#days .t-timeline-day')).toHaveCount(1);

    // One day, two entries. The fixture asks for ten minutes, so this is a
    // complete day and the top bar turns into the submit action.
    await addActivity(page, 1101, { start: 480, end: 540 });
    await addActivity(page, 1102, { start: 600, end: 660 });
    await expect(page.locator('.t-event__title')).toHaveText(['Sleeping', 'Resting']);
    await expect(page.locator('#submit-btn')).toHaveClass(/t-btn--primary/);

    await page.locator('#submit-btn').click();
    await expect(page.locator(`${REVIEW}[open]`)).toBeVisible();
    await expect(page.locator(`${REVIEW} .t-review__day`)).toHaveCount(1);
    await expect(page.locator(`${REVIEW} .t-review__day--open`)).toHaveCount(0);
    await page.locator(`${REVIEW} .t-modal__foot .t-btn`).click();
    await expect(page.locator(`${REVIEW} .t-modal__foot .t-btn--primary`)).toHaveText(
      'Yes, submit'
    );
    await page.locator(`${REVIEW} .t-modal__foot .t-btn--primary`).click();

    // Submitting one child lands on the between-children page, naming the next
    // child and offering the previous child's entries as a starting point.
    await expect(page.locator('.t-page__title')).toHaveText('Next: Bo');
    await expect(page.locator('.t-page__actions .t-btn--secondary')).toHaveText(
      'Start with an empty diary'
    );
    await expect(page.locator('.t-page__actions .t-btn--primary')).toHaveText(
      "Use Ada's entries as a starting point"
    );
    await page.locator('.t-page__actions .t-btn--primary').click();

    // The entries were copied: same two entries, and the diary says they are a
    // copy instead of inviting an immediate submit.
    await expect(page.locator('#days .t-timeline-day')).toHaveCount(1);
    await expect(page.locator('.t-event__title')).toHaveText(['Sleeping', 'Resting']);
    await expect(page.locator('.t-event__time').first()).toHaveText(/08:00\s*–\s*09:00/);
    await expect(page.locator('#timeline-notices .t-notice__title')).toHaveText(
      'These entries are a copy'
    );

    // The copy is not submittable until the parent confirms they adapted it.
    await page.locator('#submit-btn').click();
    await expect(page.locator(`${REVIEW} .t-review__ack input`)).toBeVisible();
    await expect(page.locator(`${REVIEW} .t-modal__foot .t-btn`)).toBeDisabled();
    await page
      .locator(`${REVIEW} .t-modal__head button[data-i18n-aria-label="diary.shell.close"]`)
      .click();
    await expect(page.locator(`${REVIEW}[open]`)).toHaveCount(0);

    // Adapt one copied entry: the first one ends half an hour later.
    await page.locator('.t-event__btn').first().click();
    await setTime(page, '#form-end', 570);
    await page.locator('[data-slot="actions"] .t-btn--primary').click();
    await expect(page.locator('.t-event__time').first()).toHaveText(/08:00\s*–\s*09:30/);
    await expect(page.locator('#timeline-notices .t-notice__title')).toHaveText(
      'All days are complete'
    );

    // An adapted diary submits like any other: no acknowledgement, two steps.
    await page.locator('#submit-btn').click();
    await expect(page.locator(`${REVIEW} .t-review__ack`)).toHaveCount(0);
    await expect(page.locator(`${REVIEW} .t-modal__foot .t-btn`)).toHaveClass(
      /t-btn--primary/
    );
    await page.locator(`${REVIEW} .t-modal__foot .t-btn`).click();
    await page.locator(`${REVIEW} .t-modal__foot .t-btn--primary`).click();

    // Both children are done: the family ends on the thank-you page.
    await expect(page.locator('.t-page__title')).toHaveText('Thank you');
  });
});
