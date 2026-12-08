import { test, expect } from '@playwright/test';

const ADMIN_BASE_URL =
  process.env.PLAYWRIGHT_ADMIN_BASE_URL || 'http://127.0.0.1:3000/tud_backend';
const ADMIN_USER =
  process.env.PLAYWRIGHT_ADMIN_USER || 'timeusediary_api_admin';
const ADMIN_PASS =
  process.env.PLAYWRIGHT_ADMIN_PASS || 'timeusediary_api_admin_password';

test('admin study statistics page draws its charts or explains the empty state', async ({
  page,
}) => {
  test.skip(
    !ADMIN_USER || !ADMIN_PASS,
    'Set PLAYWRIGHT_ADMIN_USER and PLAYWRIGHT_ADMIN_PASS to run admin e2e test.'
  );

  const auth = Buffer.from(`${ADMIN_USER}:${ADMIN_PASS}`).toString('base64');
  await page.context().setExtraHTTPHeaders({
    Authorization: `Basic ${auth}`,
  });

  await page.goto(`${ADMIN_BASE_URL}/admin/study/default/statistics`, {
    waitUntil: 'domcontentloaded',
  });

  await expect(page.locator('h1')).toContainText('Statistics');

  // The distribution renderer is shared by populated and empty studies, so a
  // synthetic day exercises the box/whisker/mean path without test data.
  await page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.id = 'syntheticDistributionChart';
    canvas.width = 750;
    canvas.height = 400;
    document.body.append(canvas);
    window.drawDistributionChart('syntheticDistributionChart', [
      {
        label: 'Day 1',
        participants: 3,
        min: 1,
        p10: 1,
        p25: 2,
        median: 3,
        p75: 4,
        p90: 5,
        max: 6,
        mean: 3.3,
        values: [1, 3, 6],
      },
    ]);
  });
  await expect(page.locator('#syntheticDistributionChart')).toHaveAttribute(
    'data-drawn',
    'true'
  );

  const dataScript = page.locator('#statistics-data');
  const emptyState = page.getByText(
    'No participant or activity data for this study yet.'
  );
  await expect(dataScript.or(emptyState)).toBeVisible();

  if ((await dataScript.count()) === 0) {
    return;
  }

  const report = JSON.parse((await dataScript.textContent()) || '{}');
  await expect(page.locator('#statisticsTimeline')).toHaveAttribute(
    'data-drawn',
    'true'
  );
  await expect(page.locator('text=Completed time-use diary')).toBeVisible();

  if (report.has_activity_data) {
    await expect(page.locator('#activityDistributionChart')).toHaveAttribute(
      'data-drawn',
      'true'
    );
  }
});
