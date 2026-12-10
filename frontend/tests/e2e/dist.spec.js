/**
 * The run really serves the built app (issue #183).
 *
 * The two `variant: dist` legs of `frontend_e2e.yml` run the whole suite against
 * `frontend/dist/`. No other spec can tell the two trees apart - they behave the
 * same by design - so a leg that says "dist" while nginx serves `frontend/src`
 * would pass all of them and verify the wrong artifact. This is the only spec
 * that looks at the delivery shape instead of behaviour, and it is skipped
 * unless the dist legs set `PLAYWRIGHT_DIST=1`.
 *
 * The assertions come from `tools/build-minified.mjs`: one stylesheet per page,
 * one module bundle, the startup watchdog as a separate classic script on
 * `index.html`, the `trac-dist build <hash>` stamp, and a `config.js` that is
 * still the editable source file rather than part of the bundle.
 */
import { test, expect } from '@playwright/test';

const FRONTEND_URL =
  process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:3000/report/';

const DIST = process.env.PLAYWRIGHT_DIST === '1';

test.describe('the minified build', () => {
  test.skip(!DIST, 'only the dist legs of the e2e matrix serve the built app');

  for (const document of ['index.html', 'timeout.html']) {
    test(`${document} is the built page, not the source tree`, async ({ page }) => {
      await page.goto(new URL(document, FRONTEND_URL).toString());

      // One stylesheet and one script: the source tree ships eighteen and one.
      const stylesheets = page.locator('link[rel="stylesheet"]');
      await expect(stylesheets).toHaveCount(1);
      await expect(stylesheets).toHaveAttribute('href', /^styles\/[\w.-]+\.min\.css$/);

      // `index.html` also keeps the startup watchdog as a classic script: it has
      // to run when the bundle does not.
      const scripts = page.locator('script[src]');
      await expect(scripts).toHaveCount(document === 'index.html' ? 2 : 1);
      if (document === 'index.html') {
        await expect(scripts.first()).toHaveAttribute('src', 'js/boot-guard.js');
      }
      await expect(scripts.last()).toHaveAttribute('src', /^js\/[\w.-]+\.min\.js$/);

      // The stamp the build puts between the doctype and <html>, so it is a
      // child of the document rather than of the element.
      const stamp = await page.evaluate(() => {
        for (const node of document.childNodes) {
          if (node.nodeType === 8 && /trac-dist build [0-9a-f]{10}/.test(node.nodeValue ?? '')) {
            return (node.nodeValue ?? '').trim();
          }
        }
        return null;
      });
      expect(stamp).not.toBeNull();
    });
  }

  test('the config file stays an unminified, editable module', async ({ page }) => {
    // The build's whole point is that an operator can still edit this file on
    // the server, so it must not be folded into the bundle.
    const response = await page.request.get(new URL('js/config.js', FRONTEND_URL).toString());
    expect(response.ok()).toBeTruthy();
    const source = await response.text();
    expect(source).toMatch(/^export const config = \{/m);
    // A minified file would be one long line; the readable source is not.
    expect(source.split('\n').length).toBeGreaterThan(5);
  });
});
