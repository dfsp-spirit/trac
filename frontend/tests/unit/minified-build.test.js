/**
 * The optional minified build (`tools/build-minified.mjs`, issue #183).
 *
 * These pin the three promises the build makes to everyone who does *not* use
 * it: `src/` keeps working untouched, `dist/` is the same app in fewer files,
 * and `js/config.js` survives as an editable copy. The fourth - that a page the
 * build cannot handle stops it - is what keeps a broken `dist/` from shipping.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { tmpdir } from 'node:os';
import { buildDist, FRONTEND_DIR } from '../../tools/build-minified.mjs';

/**
 * Build a throwaway frontend tree and hand it to the callback.
 *
 * @param {Record<string, string>} files Paths relative to the frontend root.
 * @param {(root: string) => Promise<void>} run
 */
async function withTree(files, run) {
  const root = mkdtempSync(join(tmpdir(), 'trac-dist-src-'));
  try {
    for (const [relativePath, content] of Object.entries(files)) {
      const full = join(root, relativePath);
      mkdirSync(dirname(full), { recursive: true });
      writeFileSync(full, content);
    }
    await run(root);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

/**
 * The smallest tree the build accepts: both pages, one stylesheet each, and the
 * empty directories it copies.
 *
 * @param {Record<string, string>} [overrides]
 * @returns {Record<string, string>}
 */
function fixture(overrides = {}) {
  return {
    'src/index.html': [
      '<!doctype html>',
      '<html lang="en"><head>',
      '  <link rel="stylesheet" href="styles/a.css">',
      '  <link rel="stylesheet" href="styles/b.css">',
      '</head><body>',
      '<script src="js/boot-guard.js"></script>',
      '<script type="module" src="js/main.js"></script>',
      '</body></html>',
      '',
    ].join('\n'),
    'src/timeout.html': [
      '<!doctype html>',
      '<html lang="en"><head>',
      '  <link rel="stylesheet" href="styles/a.css">',
      '</head><body>',
      '<script type="module" src="js/timeout-main.js"></script>',
      '</body></html>',
      '',
    ].join('\n'),
    'src/js/main.js': "import { config } from './config.js';\nimport { check } from './domain/config.js';\nexport const base = config.apiBaseUrl + check();\n",
    // An app module may be called config.js too; only the deployment file is
    // external, this one must be bundled (regression: it was externalised and
    // the bundle imported exports the deployment config does not have).
    'src/js/domain/config.js': "export function check() { return 'BUNDLED_MODULE_SENTINEL'; }\n",
    'src/js/timeout-main.js': "import { config } from '../js/config.js';\nexport const timeout = config.apiBaseUrl;\n",
    'src/js/config.js': "export const config = { apiBaseUrl: '/api' };\n",
    'src/js/boot-guard.js': '(function bootGuard() {}());\n',
    'src/config-manifest.json': '{"required": []}\n',
    'src/styles/a.css': '.t-a {\n  color: var(--ink);\n}\n',
    'src/styles/b.css': '.t-b {\n  color: var(--ink);\n}\n',
    'src/locales/en.json': '{}\n',
    'src/assets/.keep': '',
    'src/favicon/.keep': '',
    ...overrides,
  };
}

test('the real tree builds into a dist/ that serves the same app', async () => {
  const outDir = mkdtempSync(join(tmpdir(), 'trac-dist-out-'));
  try {
    const files = await buildDist({ outDir });

    for (const expected of [
      'index.html',
      'timeout.html',
      'js/app.min.js',
      'js/timeout.min.js',
      'js/config.js',
      'styles/app.min.css',
      'styles/timeout.min.css',
      'locales/de.json',
      'locales/en.json',
      'locales/sv.json',
      'assets/help/diary-desktop-en.webp',
      'favicon/favicon.ico',
    ]) {
      assert.ok(files.includes(expected), `${expected} is missing from dist/`);
    }

    // The one file that must stay readable and editable on the server.
    assert.equal(
      readFileSync(join(outDir, 'js', 'config.js'), 'utf8'),
      readFileSync(join(FRONTEND_DIR, 'src', 'js', 'config.js'), 'utf8'),
      'js/config.js must be a verbatim copy'
    );

    const bundle = readFileSync(join(outDir, 'js', 'app.min.js'), 'utf8');
    // Every import left in the bundle is the config copy next to it: that is
    // what keeps both `./config.js` (the entry points) and `../config.js`
    // (data/ and ui/) working once the modules are joined. esbuild keeps one
    // declaration per importing module, which costs a few bytes and fetches the
    // file once - the URLs are identical.
    const specifiers = [...bundle.matchAll(/\bfrom\s*["']([^"']+)["']/g)].map((match) => match[1]);
    assert.ok(specifiers.length > 0, 'the bundle must still import the config file');
    assert.deepEqual([...new Set(specifiers)], ['./config.js']);
    // Nothing may measure its own path any more (see the `no-module-url` rule).
    assert.doesNotMatch(bundle, /import\.meta\.url/);

    const index = readFileSync(join(outDir, 'index.html'), 'utf8');
    assert.equal(index.match(/<link rel="stylesheet"/g)?.length, 1);
    assert.match(index, /<link rel="stylesheet" href="styles\/app\.min\.css">/);
    assert.match(index, /<script type="module" src="js\/app\.min\.js"><\/script>/);
    // The watchdog stays a separate classic script: it has to run when the
    // bundle does not.
    assert.match(index, /<script src="js\/boot-guard\.js"><\/script>/);
    assert.doesNotMatch(index, /js\/main\.js/);
    assert.match(index, /<!-- trac-dist build [0-9a-f]{10} -->/);
  } finally {
    rmSync(outDir, { recursive: true, force: true });
  }
});

test('the stylesheet order of the page is the order of the bundle', async () => {
  const outDir = mkdtempSync(join(tmpdir(), 'trac-dist-order-'));
  try {
    await withTree(
      fixture({
        'src/styles/a.css': '.t-first {\n  color: var(--ink);\n}\n',
        'src/styles/b.css': '.t-second {\n  color: var(--ink);\n}\n',
      }),
      async (root) => {
        await buildDist({ root, outDir });
      }
    );
    const css = readFileSync(join(outDir, 'styles', 'app.min.css'), 'utf8');
    assert.ok(css.indexOf('.t-first') < css.indexOf('.t-second'), 'stylesheets must keep their order');
  } finally {
    rmSync(outDir, { recursive: true, force: true });
  }
});

test('both import spellings of config.js land on the copy next to the bundle', async () => {
  const outDir = mkdtempSync(join(tmpdir(), 'trac-dist-config-'));
  try {
    await withTree(fixture(), async (root) => {
      await buildDist({ root, outDir });
    });
    const bundle = readFileSync(join(outDir, 'js', 'app.min.js'), 'utf8');
    assert.ok(bundle.includes('"./config.js"') || bundle.includes("'./config.js'"));
    assert.equal(
      readFileSync(join(outDir, 'js', 'config.js'), 'utf8'),
      "export const config = { apiBaseUrl: '/api' };\n"
    );
  } finally {
    rmSync(outDir, { recursive: true, force: true });
  }
});

test('an app module called config.js is bundled, not externalised', async () => {
  const outDir = mkdtempSync(join(tmpdir(), 'trac-dist-domain-config-'));
  try {
    await withTree(fixture(), async (root) => {
      await buildDist({ root, outDir });
    });
    const bundle = readFileSync(join(outDir, 'js', 'app.min.js'), 'utf8');
    assert.ok(
      bundle.includes('BUNDLED_MODULE_SENTINEL'),
      'domain/config.js must be part of the bundle'
    );
    const specifiers = [...bundle.matchAll(/\bfrom\s*["']([^"']+)["']/g)].map((match) => match[1]);
    assert.deepEqual([...new Set(specifiers)], ['./config.js']);
  } finally {
    rmSync(outDir, { recursive: true, force: true });
  }
});

test('a page that references a missing stylesheet stops the build', async () => {
  const outDir = mkdtempSync(join(tmpdir(), 'trac-dist-missing-'));
  try {
    await withTree(fixture(), async (root) => {
      rmSync(join(root, 'src', 'styles', 'b.css'));
      await assert.rejects(() => buildDist({ root, outDir }), /styles\/b\.css/);
    });
  } finally {
    rmSync(outDir, { recursive: true, force: true });
  }
});

test('a page that runs an entry this build does not know stops the build', async () => {
  const outDir = mkdtempSync(join(tmpdir(), 'trac-dist-entry-'));
  try {
    await withTree(
      fixture({
        'src/index.html': [
          '<!doctype html>',
          '<html lang="en"><head>',
          '  <link rel="stylesheet" href="styles/a.css">',
          '</head><body>',
          '<script type="module" src="js/other.js"></script>',
          '</body></html>',
          '',
        ].join('\n'),
        'src/js/other.js': 'export const x = 1;\n',
      }),
      async (root) => {
        await assert.rejects(() => buildDist({ root, outDir }), /runs js\/other\.js/);
      }
    );
  } finally {
    rmSync(outDir, { recursive: true, force: true });
  }
});
