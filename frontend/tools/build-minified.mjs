#!/usr/bin/env node
/**
 * Optional minified build of the participant frontend (issue #183).
 *
 * `frontend/src/` is the source of record: the app is plain ES modules, it
 * needs no build step, and the deployment docs copy the source tree. This
 * script exists for the hosts that cannot serve ~115 module requests - an edge
 * rate limit that cannot be changed, a proxy that mangles ES modules, an
 * expensive mobile network - and produces the same app in a handful of files:
 *
 *   npm run build:min            # write frontend/dist/
 *   npm run build:min:check      # fail when dist/ no longer matches src/
 *
 * What goes into dist/ (same layout as src/, so every relative URL keeps its
 * meaning):
 *
 *   index.html, timeout.html   the pages, copied; only the stylesheet <link>s
 *                              and the entry <script> are rewritten
 *   js/app.min.js              bundle of js/main.js
 *   js/timeout.min.js          bundle of js/timeout-main.js
 *   js/config.js               verbatim, unminified - the per-deployment file
 *   styles/*.min.css           one stylesheet per page, in the page's own order
 *   locales/, assets/, favicon/   copied unchanged
 *
 * Two rules keep the result honest, and both are enforced here rather than by
 * convention:
 *
 *  * `config.js` stays out of the bundle. It is the file an operator edits on
 *    the server, so bundling (or minifying) it would silently undo that. It is
 *    also the only module allowed to derive URLs from its own path, which is
 *    why `locales/` and `assets/` still resolve correctly next to the bundle
 *    (the `no-module-url` rule in tools/check-architecture.mjs keeps it so).
 *  * The HTML is copied, not minified, and every reference in it must be one
 *    this script knows about. A page that grows a stylesheet or a second script
 *    fails the build instead of shipping a broken page.
 */
import { build, transform } from 'esbuild';
import { createHash } from 'node:crypto';
import {
  cpSync,
  existsSync,
  mkdtempSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

/** The frontend directory (the parent of this script's folder). */
export const FRONTEND_DIR = fileURLToPath(new URL('..', import.meta.url));

/**
 * The pages the app ships, and what each one needs.
 *
 * `entry` is the script the source HTML references; `name` is the bundle it is
 * replaced with (its stylesheet is named after it as well, see `targetsOf`).
 *
 * @typedef {Object} Page
 * @property {string} html
 * @property {string} entry
 * @property {string} name Bundle name without the extension, e.g. `app.min`.
 * @property {string} [guard] Classic startup watchdog, copied unchanged.
 */

/** @type {Page[]} */
export const PAGES = [
  { html: 'index.html', entry: 'js/main.js', name: 'app.min', guard: 'js/boot-guard.js' },
  { html: 'timeout.html', entry: 'js/timeout-main.js', name: 'timeout.min' },
];

/**
 * Where a page's built files go, relative to dist/.
 *
 * @param {Page} page
 * @returns {{ bundle: string, stylesheet: string }}
 */
export function targetsOf(page) {
  return { bundle: `js/${page.name}.js`, stylesheet: `styles/${page.name.replace(/\.min$/, '')}.min.css` };
}

/** Copied into dist/ unchanged: fetched at runtime, not imported. */
export const COPY_DIRS = ['locales', 'assets', 'favicon'];

/**
 * The browser floor the README documents: `<dialog>` (Safari 15.4), and
 * `:has()` (Chrome 105, Firefox 121). Minifying must not raise it.
 */
const TARGET = ['safari15.4', 'chrome105', 'firefox121'];

/** `<link rel="stylesheet" href="…">`, with the indentation in front of it. */
const STYLESHEET_LINK = /([ \t]*)<link rel="stylesheet" href="([^"]+)">/g;

/** `<script type="module" src="…"></script>`. */
const MODULE_SCRIPT = /<script type="module" src="([^"]+)"><\/script>/;

/** Any `<script src="…">`, module or classic. */
const SCRIPT_SRC = /<script\b[^>]*\bsrc="([^"]+)"/g;

/**
 * Every module resolves its import of `config.js` to the one copy that sits
 * next to the bundle. Without this the two spellings in the tree - `./config.js`
 * from the entry points, `../config.js` from data/ and ui/ - would be emitted
 * as written and half of them would point outside `js/`.
 *
 * @type {import('esbuild').Plugin}
 */
const externalConfig = (root) => ({
  name: 'external-config',
  setup(pluginBuild) {
    const deploymentConfig = join(root, 'src', 'js', 'config.js');
    pluginBuild.onResolve({ filter: /(^|\/)config\.js$/ }, (args) => {
      // Only the deployment config is edited on the server and stays a separate
      // file. Matching the bare file name would also externalise an app module
      // that happens to be called config.js (domain/config.js), and the bundle
      // would then import exports the deployment file does not have.
      if (!args.importer) return null;
      if (resolve(dirname(args.importer), args.path) !== deploymentConfig) return null;
      return { path: './config.js', external: true };
    });
  },
});

/**
 * @param {string} message
 * @returns {never}
 */
function fail(message) {
  throw new Error(message);
}

/**
 * Read a page and check that it references only what this build understands.
 *
 * @param {string} root Frontend directory (the one holding `src/`).
 * @param {Page} page
 * @returns {{ html: string, stylesheets: string[], scriptSrc: string }}
 */
export function readPage(root, page) {
  const file = join(root, 'src', page.html);
  const html = readFileSync(file, 'utf8');

  const stylesheets = [...html.matchAll(STYLESHEET_LINK)].map((match) => match[2]);
  if (stylesheets.length === 0) fail(`${page.html}: no <link rel="stylesheet"> found`);

  const scriptMatch = MODULE_SCRIPT.exec(html);
  if (!scriptMatch) fail(`${page.html}: no <script type="module" src="…"> found`);
  const scriptSrc = scriptMatch[1];
  if (scriptSrc !== page.entry) {
    fail(`${page.html} runs ${scriptSrc}, this build expects ${page.entry} (update PAGES in tools/build-minified.mjs)`);
  }

  const scripts = [...html.matchAll(SCRIPT_SRC)].map((match) => match[1]);
  const expected = page.guard ? [page.guard, scriptSrc] : [scriptSrc];
  if (scripts.length !== expected.length || scripts.some((src, index) => src !== expected[index])) {
    fail(`${page.html}: expected scripts ${expected.join(', ')}, found ${scripts.join(', ') || 'none'}`);
  }

  for (const href of [...stylesheets, ...expected]) {
    if (!existsSync(join(root, 'src', href))) fail(`${page.html} references ${href}, which does not exist`);
  }

  return { html, stylesheets, scriptSrc };
}

/**
 * Replace the stylesheet run and the entry script, and prove nothing else was
 * left behind.
 *
 * @param {string} html
 * @param {Page} page
 * @returns {string}
 */
export function rewriteHtml(html, page) {
  const { bundle, stylesheet } = targetsOf(page);
  const matches = [...html.matchAll(STYLESHEET_LINK)];
  if (matches.length === 0) fail(`${page.html}: no <link rel="stylesheet"> found`);
  const first = matches[0];
  const last = matches[matches.length - 1];
  const start = /** @type {number} */ (first.index);
  const end = /** @type {number} */ (last.index) + last[0].length;

  const rewritten =
    html.slice(0, start) +
    `${first[1]}<link rel="stylesheet" href="${stylesheet}">` +
    html.slice(end);

  const replaced = rewritten.replace(MODULE_SCRIPT, `<script type="module" src="${bundle}"></script>`);

  // Fail closed: the built page may contain exactly the two references this
  // build writes, and nothing else.
  const stylesheetsLeft = [...replaced.matchAll(STYLESHEET_LINK)];
  if (stylesheetsLeft.length !== 1 || stylesheetsLeft[0][2] !== stylesheet) {
    fail(`${page.html}: stylesheet rewrite left ${stylesheetsLeft.length} link(s)`);
  }
  const scriptsLeft = [...replaced.matchAll(SCRIPT_SRC)].map((match) => match[1]);
  const expected = page.guard ? [page.guard, bundle] : [bundle];
  if (scriptsLeft.length !== expected.length || scriptsLeft.some((src, index) => src !== expected[index])) {
    fail(`${page.html}: expected scripts ${expected.join(', ')}, found ${scriptsLeft.join(', ') || 'none'}`);
  }

  return replaced;
}

/**
 * Concatenate the page's stylesheets in the order the page declares them and
 * let esbuild minify the result (no `@import`s exist, so order is all that
 * matters).
 *
 * @param {string} root
 * @param {string[]} stylesheets
 * @returns {Promise<string>}
 */
async function buildStylesheet(root, stylesheets) {
  const css = stylesheets.map((href) => readFileSync(join(root, 'src', href), 'utf8')).join('\n');
  const result = await transform(css, { loader: 'css', minify: true, target: TARGET, charset: 'utf8' });
  return result.code.trim();
}

/**
 * @param {string} dir
 * @param {string} [prefix]
 * @returns {string[]} Posix-style paths of every file under `dir`.
 */
function listFiles(dir, prefix = '') {
  return readdirSync(dir).flatMap((entry) => {
    const full = join(dir, entry);
    const relativePath = prefix ? `${prefix}/${entry}` : entry;
    return statSync(full).isDirectory() ? listFiles(full, relativePath) : [relativePath];
  });
}

/**
 * Build the minified app into `outDir`.
 *
 * @param {Object} [options]
 * @param {string} [options.root] Frontend directory; defaults to this repo's.
 * @param {string} [options.outDir] Where to write; defaults to `<root>/dist`.
 * @param {string} [options.configFile] Deployment config to copy as `js/config.js`;
 *   defaults to the tracked `<root>/src/js/config.js`.
 * @returns {Promise<string[]>} The files written, relative to `outDir`.
 */
export async function buildDist(options = {}) {
  const root = options.root ?? FRONTEND_DIR;
  const outDir = options.outDir ?? join(root, 'dist');
  const configFile = options.configFile ?? join(root, 'src', 'js', 'config.js');

  if (!existsSync(configFile)) fail(`config file not found: ${configFile}`);

  rmSync(outDir, { recursive: true, force: true });
  mkdirSync(join(outDir, 'js'), { recursive: true });
  mkdirSync(join(outDir, 'styles'), { recursive: true });

  // Read and validate the pages first, so a page this build cannot handle
  // (a missing stylesheet, an unexpected entry) stops it before anything is
  // written.
  const pages = PAGES.map((page) => ({ page, ...readPage(root, page) }));

  /** @type {Record<string, string>} */
  const entryPoints = {};
  for (const page of PAGES) entryPoints[page.name] = join(root, 'src', page.entry);

  await build({
    entryPoints,
    outdir: join(outDir, 'js'),
    entryNames: '[name]',
    bundle: true,
    format: 'esm',
    target: TARGET,
    minify: true,
    charset: 'utf8',
    legalComments: 'none',
    logLevel: 'silent',
    plugins: [externalConfig(root)],
  });

  // The one file that is never bundled and never minified: it is edited on the
  // server after deployment.
  cpSync(configFile, join(outDir, 'js', 'config.js'));

  // The startup watchdog must keep working when the bundle does not, so it stays
  // a separate classic script instead of becoming part of the bundle.
  for (const page of PAGES) {
    if (page.guard && !existsSync(join(outDir, page.guard))) {
      cpSync(join(root, 'src', page.guard), join(outDir, page.guard));
    }
  }

  let stampSource = '';
  for (const { page, stylesheets } of pages) {
    const { bundle, stylesheet } = targetsOf(page);
    writeFileSync(join(outDir, stylesheet), await buildStylesheet(root, stylesheets));
    stampSource += readFileSync(join(outDir, stylesheet), 'utf8');
    stampSource += readFileSync(join(outDir, bundle), 'utf8');
    if (page.guard) stampSource += readFileSync(join(outDir, page.guard), 'utf8');
  }
  const stamp = createHash('sha256').update(stampSource).digest('hex').slice(0, 10);

  for (const { page, html } of pages) {
    const rewritten = rewriteHtml(html, page);
    writeFileSync(
      join(outDir, page.html),
      rewritten.replace('<!doctype html>', `<!doctype html>\n<!-- trac-dist build ${stamp} -->`)
    );
  }

  for (const dir of COPY_DIRS) {
    cpSync(join(root, 'src', dir), join(outDir, dir), { recursive: true });
  }
  cpSync(join(root, 'src', 'config-manifest.json'), join(outDir, 'config-manifest.json'));

  return listFiles(outDir);
}

/**
 * @param {string[]} argv
 */
async function main(argv) {
  const outIndex = argv.indexOf('--out');
  const configIndex = argv.indexOf('--config');
  const outDir = outIndex >= 0 ? argv[outIndex + 1] : undefined;
  const configFile = configIndex >= 0 ? argv[configIndex + 1] : undefined;
  const check = argv.includes('--check');

  if (check) {
    const reference = outDir ?? join(FRONTEND_DIR, 'dist');
    if (!existsSync(reference)) {
      console.error(`build:min:check: ${relative(FRONTEND_DIR, reference) || reference} does not exist - run npm run build:min`);
      process.exit(1);
    }
    const scratch = mkdtempSync(join(tmpdir(), 'trac-dist-'));
    try {
      const files = await buildDist({ outDir: scratch, configFile });
      const differences = [];
      for (const file of files) {
        const shipped = join(reference, file.split('/').join(sep));
        if (!existsSync(shipped)) {
          differences.push(`missing: ${file}`);
        } else if (!readFileSync(join(scratch, file.split('/').join(sep))).equals(readFileSync(shipped))) {
          differences.push(`stale: ${file}`);
        }
      }
      for (const file of listFiles(reference)) {
        if (!files.includes(file)) differences.push(`extra: ${file}`);
      }
      if (differences.length > 0) {
        for (const difference of differences) console.error(`  ${difference}`);
        console.error('\nbuild:min:check: dist/ is out of date - run npm run build:min');
        process.exit(1);
      }
      console.log(`build:min:check: ok (${files.length} files, up to date)`);
    } finally {
      rmSync(scratch, { recursive: true, force: true });
    }
    return;
  }

  const files = await buildDist({ outDir, configFile });
  const target = outDir ?? join(FRONTEND_DIR, 'dist');
  console.log(`build:min: wrote ${files.length} files to ${relative(dirname(FRONTEND_DIR), target) || target}`);
  console.log(`  js/config.js is a plain copy - edit that file on the server, never the bundle.`);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  main(process.argv.slice(2)).catch((error) => {
    console.error(`build:min: ${error instanceof Error ? error.message : error}`);
    process.exit(1);
  });
}
