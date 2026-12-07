#!/usr/bin/env node
/**
 * Regenerates the app-help screenshots in `src/assets/help/`.
 *
 * The help dialog (ui/helpDialog.js) shows one picture per layout and language.
 * A screenshot goes stale the moment the interface moves, so it is generated
 * rather than hand-made: this script seeds a small, plausible diary through the
 * public API, opens the page in every language at both widths, draws the
 * numbered markers the help steps refer to, and writes WebP files.
 *
 * Run it against the development stack with the frontend served at /report/:
 *
 *   ./run_dev_nginx_both.bash          # in another terminal
 *   cd frontend && npm run help:screenshots
 *
 * Overrides, all optional:
 *   HELP_BASE_URL   default http://127.0.0.1:3000/report/
 *   HELP_STUDY      default "default"  (must be an open study with en/de/sv)
 *   HELP_PID        default "help-screenshots"
 *   HELP_LANGUAGES  default "en,de,sv"
 *
 * The participant and its entries are disposable; point HELP_PID at a fresh id.
 * ImageMagick (`convert`) or `cwebp` must be installed to write WebP.
 */
import { chromium, devices } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync, rmSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomUUID } from 'node:crypto';

const BASE = process.env.HELP_BASE_URL || 'http://127.0.0.1:3000/report/';
const STUDY = process.env.HELP_STUDY || 'default';
const PID = process.env.HELP_PID || 'help-screenshots';
const LANGUAGES = (process.env.HELP_LANGUAGES || 'en,de,sv')
  .split(',')
  .map((value) => value.trim())
  .filter(Boolean);

const ORIGIN = new URL(BASE).origin;
const API = `${ORIGIN}/tud_backend/api/studies/${encodeURIComponent(STUDY)}/participants/${encodeURIComponent(PID)}`;
const CONFIG = `${ORIGIN}/tud_backend/api/studies/${encodeURIComponent(STUDY)}/activities-config`;
const OUT_DIR = fileURLToPath(new URL('../src/assets/help/', import.meta.url));
const TOOLS = fileURLToPath(new URL('.', import.meta.url));

/**
 * A plausible day plus a lightly filled second one, so the day overview shows
 * complete days and empty ones at once. Times are wall-clock minutes, which is
 * what the API stores; the page turns them into positions relative to the
 * study's day start. The gap between work and errands is deliberate: it shows
 * what an empty stretch looks like, which is where step 1 says an entry can
 * start.
 */
const PLAN = [
  { code: 1101, day: 0, start: 4 * 60, end: 7 * 60 }, // sleep
  { code: 1104, day: 0, start: 7 * 60, end: 8 * 60 }, // getting up
  { code: 1120, day: 0, start: 9 * 60, end: 16 * 60 }, // work
  { code: 1162, day: 0, start: 16 * 60 + 30, end: 19 * 60 }, // errands
  { code: 1146, day: 0, start: 19 * 60, end: 20 * 60 }, // cooking
  { code: 1140, day: 0, start: 20 * 60, end: 23 * 60 }, // socialising
  { code: 1200, day: 0, start: 23 * 60, end: 24 * 60 }, // streaming
  { code: 1101, day: 1, start: 4 * 60, end: 7 * 60 },
  { code: 1120, day: 1, start: 9 * 60, end: 14 * 60 },
  { code: 1146, day: 1, start: 19 * 60, end: 20 * 60 },
];

/** @param {string} url @param {RequestInit} [init] */
async function api(url, init = {}) {
  const response = await fetch(url, {
    ...init,
    headers: { 'content-type': 'application/json', ...(init.headers || {}) },
  });
  if (!response.ok) {
    throw new Error(`${init.method || 'GET'} ${url} failed: ${response.status} ${await response.text()}`);
  }
  return response.status === 204 ? null : response.json();
}

/** @param {string} url */
async function loadCatalogue(url) {
  const config = await api(url);
  /** @type {Map<number, { name: string, category: string | null, color: string | null, timeline: string }>} */
  const byCode = new Map();
  for (const [timelineKey, timeline] of Object.entries(config.timeline || {})) {
    if (!timeline || !Array.isArray(timeline.categories)) continue;
    for (const category of timeline.categories) {
      for (const activity of category.activities || []) {
        byCode.set(activity.code, {
          name: activity.name,
          category: category.name ?? null,
          color: activity.color ?? null,
          timeline: timelineKey,
        });
      }
    }
  }
  return byCode;
}

/**
 * Replace the participant's diary with the plan in one language.
 *
 * The row keeps the name the participant saw when it was created, so the demo
 * entries are re-seeded per language - otherwise a German screenshot would show
 * English activity names next to German chrome.
 *
 * @param {string} language
 */
async function seedDiary(language) {
  const diary = await api(`${API}/diary`);
  for (const activity of diary.activities || []) {
    await api(`${API}/activities/${encodeURIComponent(activity.client_uuid)}`, { method: 'DELETE' });
  }

  const catalogue = await loadCatalogue(`${CONFIG}?lang=${encodeURIComponent(language)}`);
  /** @type {Array<Record<string, unknown>>} */
  const items = [];
  for (const entry of PLAN) {
    const activity = catalogue.get(entry.code);
    if (!activity) continue;
    items.push({
      day_label_indexes: [entry.day],
      start_minutes: entry.start,
      end_minutes: entry.end,
      activity_code: entry.code,
      activity_name: activity.name,
      category: activity.category,
      color: activity.color,
      parent_activity_code: null,
      frequency_key: null,
      timeline_key: activity.timeline,
      client_uuid: randomUUID(),
      catalogue_version: null,
    });
  }
  if (!items.length) throw new Error(`none of the planned activities exist in ${STUDY}`);
  await api(`${API}/activities`, { method: 'POST', body: JSON.stringify({ items }) });
  console.log(`seeded ${items.length} entries for ${STUDY}/${PID} (${language})`);
}

/**
 * Draw the numbered markers the help steps refer to. Positions come from the
 * live layout, so a changed UI moves the marker instead of leaving it floating
 * in the wrong place. The badge is 30px and sits on the target's corner.
 *
 * @param {import('@playwright/test').Page} page
 * @param {Array<{ n: number, selector: string, corner: 'top-left' | 'top-right' }>} specs
 */
async function mark(page, specs) {
  await page.evaluate((list) => {
    const style = document.createElement('style');
    style.textContent = `
      .help-shot-badge {
        position: fixed; z-index: 2147483647;
        display: grid; place-items: center;
        width: 30px; height: 30px; border-radius: 999px;
        background: #111; color: #fff; border: 2px solid #fff;
        font: 700 16px/1 system-ui, sans-serif;
        box-shadow: 0 1px 4px rgba(0,0,0,.45);
        pointer-events: none;
      }`;
    document.head.append(style);

    for (const { n, selector, corner } of list) {
      const target = document.querySelector(selector);
      if (!target) throw new Error(`help screenshot: missing ${selector}`);
      const rect = target.getBoundingClientRect();
      if (!rect.width || !rect.height) throw new Error(`help screenshot: ${selector} is not laid out`);
      const x = corner === 'top-right' ? rect.right : rect.left;
      const y = rect.top;
      const badge = document.createElement('div');
      badge.className = 'help-shot-badge';
      badge.textContent = String(n);
      badge.style.left = `${Math.min(Math.max(x - 15, 4), window.innerWidth - 34)}px`;
      badge.style.top = `${Math.min(Math.max(y - 15, 4), window.innerHeight - 34)}px`;
      document.body.append(badge);
    }
  }, specs);
}

/** @param {string} png @param {string} webp */
function toWebp(png, webp) {
  if (existsSync('/usr/bin/cwebp') || existsSync('/usr/local/bin/cwebp')) {
    execFileSync('cwebp', ['-quiet', '-q', '82', png, '-o', webp]);
    return;
  }
  execFileSync('convert', [png, '-quality', '82', '-define', 'webp:method=6', webp]);
}

const DESKTOP_MARKS = [
  { n: 1, selector: '#panel-host [data-slot="title"]', corner: 'top-right' },
  { n: 2, selector: '#days .t-event', corner: 'top-left' },
  { n: 3, selector: '#rail-list', corner: 'top-right' },
  { n: 4, selector: '#submit-btn', corner: 'top-right' },
];

const MOBILE_MARKS = [
  { n: 1, selector: '#fab', corner: 'top-right' },
  { n: 2, selector: '#days .t-event', corner: 'top-left' },
  { n: 3, selector: '#day-label', corner: 'top-left' },
  { n: 4, selector: '#submit-btn', corner: 'top-right' },
];

/**
 * @param {import('@playwright/test').Page} page
 * @param {string} language
 */
async function openDiary(page, language) {
  const url = `${BASE}?study=${encodeURIComponent(STUDY)}&pid=${encodeURIComponent(PID)}&lang=${language}`;
  await page.goto(url, { waitUntil: 'networkidle' });
  if (await page.getByRole('button', { name: /I agree|Ich stimme zu|Jag samtycker/i }).count()) {
    await page.getByRole('button', { name: /I agree|Ich stimme zu|Jag samtycker/i }).first().click();
  }
  await page.waitForFunction(
    () => document.querySelectorAll('#days .t-timeline-day').length > 0,
    null,
    { timeout: 20_000 }
  );
  await page.evaluate(() => document.fonts.ready);
  // The hint is a teaching device for the first entries; in a screenshot of a
  // filled day it would only add a banner above the steps' subject.
  const dismiss = page.locator('.t-notice--parallel-hint .t-notice__dismiss');
  if (await dismiss.count()) await dismiss.first().click();
  await page.waitForTimeout(400);
}

async function main() {
  mkdirSync(OUT_DIR, { recursive: true });

  const browser = await chromium.launch();
  const errors = [];
  try {
    for (const language of LANGUAGES) {
      await seedDiary(language);
      for (const layout of ['desktop', 'mobile']) {
        const context =
          layout === 'mobile'
            ? await browser.newContext({ ...devices['Pixel 5'], deviceScaleFactor: 2, locale: language })
            : await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: language });
        const page = await context.newPage();
        page.on('pageerror', (error) => errors.push(`${language}/${layout}: ${error.message}`));
        await openDiary(page, language);
        await mark(page, layout === 'mobile' ? MOBILE_MARKS : DESKTOP_MARKS);
        const png = join(TOOLS, `.help-${layout}-${language}.png`);
        const webp = join(OUT_DIR, `diary-${layout}-${language}.webp`);
        await page.screenshot({ path: png, fullPage: false });
        toWebp(png, webp);
        rmSync(png, { force: true });
        console.log(`wrote ${join('src/assets/help', `diary-${layout}-${language}.webp`)}`);
        await context.close();
      }
    }
  } finally {
    await browser.close();
  }
  if (errors.length) throw new Error(errors.join('\n'));
}

main().catch((error) => {
  console.error(error.message || error);
  process.exit(1);
});
