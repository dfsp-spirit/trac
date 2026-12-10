import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  ConfigError,
  OPTIONAL_KEYS,
  REQUIRED_KEYS,
  assertConfig,
  validateConfig,
} from '../../src/js/domain/config.js';

const FRONTEND_DIR = fileURLToPath(new URL('../../', import.meta.url));
const BACKEND_VERSION_FILE = fileURLToPath(
  new URL('../../../backend/src/trac_timeuse/__init__.py', import.meta.url)
);

/** A config every key of which is valid. */
function goodConfig(overrides = {}) {
  return {
    apiBaseUrl: '/tud_backend/api',
    localesUrl: 'https://example.org/report/locales/',
    assetsUrl: 'https://example.org/report/assets/',
    supportedLanguages: ['de', 'en'],
    defaultLanguage: 'de',
    multiTimelinePolicy: 'ignore',
    studyName: null,
    participantId: null,
    supportContact: null,
    ...overrides,
  };
}

/** @param {ReturnType<typeof validateConfig>} result */
const keys = (result) => result.map((item) => item.key);

test('a complete config has no problems', () => {
  assert.deepEqual(validateConfig(goodConfig()), { fatal: [], warnings: [] });
});

test('the keys the app cannot start without are reported by name', () => {
  const { fatal } = validateConfig({});
  assert.deepEqual(keys(fatal), ['apiBaseUrl', 'localesUrl', 'supportedLanguages']);
});

test('a default language outside the supported list is fatal', () => {
  const { fatal } = validateConfig(goodConfig({ defaultLanguage: 'fr' }));
  assert.deepEqual(keys(fatal), ['defaultLanguage']);
  assert.match(fatal[0].message, /not one of supportedLanguages/);
});

test('a supportedLanguages that is not a non-empty array is fatal', () => {
  for (const value of [undefined, 'de', [], ['de', '']]) {
    const { fatal } = validateConfig(goodConfig({ supportedLanguages: value }));
    assert.deepEqual(keys(fatal), ['supportedLanguages'], `for ${JSON.stringify(value)}`);
  }
});

test('a missing assetsUrl degrades to help without screenshots', () => {
  const { fatal, warnings } = validateConfig(goodConfig({ assetsUrl: undefined }));
  assert.deepEqual(fatal, []);
  assert.deepEqual(keys(warnings), ['assetsUrl']);
});

test('a trailing slash and an unknown policy are warnings, not failures', () => {
  const { fatal, warnings } = validateConfig(
    goodConfig({ apiBaseUrl: '/api/', multiTimelinePolicy: 'wat' })
  );
  assert.deepEqual(fatal, []);
  assert.deepEqual(keys(warnings), ['apiBaseUrl', 'multiTimelinePolicy']);
});

test('assertConfig throws one error naming every missing key', () => {
  assert.throws(
    () => assertConfig(goodConfig({ apiBaseUrl: undefined, localesUrl: undefined })),
    (error) => {
      assert.ok(error instanceof ConfigError);
      assert.deepEqual(keys(error.problems), ['apiBaseUrl', 'localesUrl']);
      assert.match(error.message, /apiBaseUrl \(missing or empty\)/);
      assert.match(error.message, /localesUrl \(missing or empty\)/);
      return true;
    }
  );
});

test('the frontend schema and the backend-readable manifest agree', () => {
  const manifest = JSON.parse(readFileSync(`${FRONTEND_DIR}src/config-manifest.json`, 'utf8'));
  assert.deepEqual(manifest.required, [...REQUIRED_KEYS]);
  assert.deepEqual(manifest.optional, [...OPTIONAL_KEYS]);
  assert.equal(typeof manifest.config_version, 'number');
});

test('the version marker matches the backend version', { skip: !existsSync(BACKEND_VERSION_FILE) }, () => {
  const backend = readFileSync(BACKEND_VERSION_FILE, 'utf8');
  const version = /__version__\s*=\s*"([^"]+)"/.exec(backend)?.[1];
  assert.ok(version, 'backend __version__ not found');
  const html = readFileSync(`${FRONTEND_DIR}src/index.html`, 'utf8');
  const marker = /<meta name="trac-version" content="([^"]+)">/.exec(html)?.[1];
  assert.equal(marker, version, 'index.html must name the version the backend reports');
});
