import { test, expect } from '@playwright/test';

const ADMIN_BASE_URL =
  process.env.PLAYWRIGHT_ADMIN_BASE_URL || 'http://127.0.0.1:3000/tud_backend';
const ADMIN_USER =
  process.env.PLAYWRIGHT_ADMIN_USER || 'timeusediary_api_admin';
const ADMIN_PASS =
  process.env.PLAYWRIGHT_ADMIN_PASS || 'timeusediary_api_admin_password';

function buildSplitStudiesConfig() {
  return {
    studies: [
      {
        name: 'Split activities suggestion study',
        name_short: 'split_suggestions_e2e',
        description: 'Activity file suggestion e2e study',
        day_labels: [
          {
            name: 'day1',
            display_order: 0,
            display_names: { en: 'Day 1', de: 'Tag 1' },
          },
        ],
        study_participant_ids: [],
        allow_unlisted_participants: true,
        default_language: 'en',
        supported_languages: ['en', 'de'],
        activities_json_files: {
          en: 'activities_default.json',
          de: 'activities_default.de.json',
        },
        require_consent: false,
        allow_skip_timeuse: true,
        is_paused: false,
        require_diary_before_external_tasks: false,
        data_collection_start: '2025-01-01T00:00:00Z',
        data_collection_end: '2030-01-01T00:00:00Z',
      },
    ],
  };
}

test('study setup lists the activity files referenced by the config', async ({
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

  await page.goto(`${ADMIN_BASE_URL}/admin/file-validation`, {
    waitUntil: 'domcontentloaded',
  });
  await expect(page.locator('h1')).toContainText('Study Setup');

  await page
    .locator('input[name="studies_config_file"]')
    .setInputFiles({
      name: 'studies_config_activity_files.json',
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify(buildSplitStudiesConfig()), 'utf8'),
    });

  const activitiesField = page.locator('#activitiesFilesField');
  const suggestions = page.locator('#activitiesFileSuggestions');
  await expect(activitiesField).toBeVisible();
  await expect(suggestions).toBeVisible();
  await expect(suggestions).toContainText('Referenced by this config');
  await expect(suggestions).toContainText('en: activities_default.json');
  await expect(suggestions).toContainText('de: activities_default.de.json');
  await expect(suggestions).toContainText('Select files with these names');
});
