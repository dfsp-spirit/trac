/**
 * `ui/activityList.js` on a fixture page (D33 rule 8): the category sections.
 *
 * The catalogue's categories used to read as muted captions between rows that
 * each carried a strong colour swatch - participants could not see where a
 * group started. The header is now a section bar: ink text, a bar on the start
 * edge and a rule under the line, with the category's row count on the right.
 * The tests pin that hierarchy and the space budget (the header is still the
 * line box the caption had).
 */
import { test, expect } from '@playwright/test';

/** @param {import('@playwright/test').Page} page @param {string} [query] */
async function open(page, query = '') {
  await page.goto(`activitylist.html${query}`);
  await page.waitForFunction(() => window.__done === true);
}

const headings = (page) => page.locator('.t-activity-group > h3');
const body = (page) => page.locator('[data-slot="content"]');

test('a category heading reads as a section, not as a caption', async ({ page }) => {
  await open(page);

  const first = headings(page).first();
  await expect(first.locator('.t-activity-group__name')).toHaveText(
    '1. General activities & daily life'
  );

  const style = await first.evaluate((node) => {
    const computed = getComputedStyle(node);
    return {
      color: computed.color,
      weight: Number(computed.fontWeight),
      size: computed.fontSize,
      borderBottom: computed.borderBottomWidth,
      borderColor: computed.borderBottomColor,
      shadow: computed.boxShadow,
      position: computed.position,
    };
  });

  // Ink, not the muted caption colour; the size is unchanged on purpose.
  expect(style.color).toBe('rgb(17, 17, 17)');
  expect(style.weight).toBeGreaterThanOrEqual(700);
  expect(style.size).toBe('14px');
  // The rule under the line and the bar on the start edge.
  expect(style.borderBottom).toBe('1px');
  expect(style.borderColor).toBe('rgb(115, 115, 115)');
  expect(style.shadow).toContain('inset');
  // Sticky, so the current category stays visible while scrolling.
  expect(style.position).toBe('sticky');
});

test('the heading keeps the caption\'s line box at panel width', async ({ page }) => {
  await open(page);

  // 2 lines x 20px + 2 x 8px padding + the rule: the same budget the muted
  // caption used, even for the pilot's longest category name.
  const heights = await headings(page).evaluateAll((nodes) =>
    nodes.map((node) => node.getBoundingClientRect().height)
  );
  for (const height of heights) {
    expect(height).toBeLessThanOrEqual(61);
  }
  // Nothing sticks out sideways (flex + a long name must wrap, not overflow).
  const overflow = await body(page).evaluate(
    (node) => node.scrollWidth - node.clientWidth
  );
  expect(overflow).toBeLessThanOrEqual(1);
});

test('the row count shows while browsing and never replaces the size with matches', async ({
  page,
}) => {
  await open(page);
  await expect(headings(page).nth(0).locator('.t-activity-group__count')).toHaveText('3');
  await expect(headings(page).nth(1).locator('.t-activity-group__count')).toHaveText('2');
  // Decorative: the list itself carries the count for assistive tech.
  await expect(headings(page).nth(0).locator('.t-activity-group__count')).toHaveAttribute(
    'aria-hidden',
    'true'
  );

  await open(page, '?q=hobb');
  await expect(headings(page)).toHaveCount(1);
  await expect(headings(page).first().locator('.t-activity-group__count')).toHaveCount(0);
});

test('the current category stays pinned while its rows scroll', async ({ page }) => {
  await open(page);

  const scroller = body(page);
  await scroller.evaluate((node) => {
    node.scrollTop = 220;
  });

  const bodyTop = await scroller.evaluate((node) => node.getBoundingClientRect().top);
  const headingTop = await headings(page).first().evaluate(
    (node) => node.getBoundingClientRect().top
  );
  expect(Math.abs(headingTop - bodyTop)).toBeLessThanOrEqual(1);
});

/**
 * An activity that offers a frequency carries a marker. The choice is made in the
 * form; the row only has to say that there is one, so a participant who set
 * "monthly" last week recognises the row rather than being surprised by it. The
 * marker is decoration: the form is where the question is answered.
 */
test('marks the rows that offer a frequency, and only those', async ({ page }) => {
  await open(page);

  const marked = page.locator('[data-activity-code="1131"] .t-activity__freq');
  await expect(marked).toHaveCount(1);
  await expect(
    page.locator('[data-activity-code="1131"] .t-activity__end')
  ).toHaveAttribute('aria-hidden', 'true');

  await expect(
    page.locator('[data-activity-code="1101"] .t-activity__freq')
  ).toHaveCount(0);
});

/**
 * A row that cannot be saved without the participant's own words carries a
 * pencil, in the same end slot as the chevron. A mixed parent (some children
 * plain, some custom) only asks after the choice, so it stays unmarked.
 */
test('marks the rows that ask for the participant\'s own words, and only those', async ({
  page,
}) => {
  await open(page);

  // A custom entry, and a parent whose every sub-activity is custom.
  await expect(page.locator('[data-activity-code="1145"] .t-activity__custom')).toHaveCount(1);
  await expect(page.locator('[data-activity-code="1142"] .t-activity__custom')).toHaveCount(1);
  await expect(
    page.locator('[data-activity-code="1142"] .t-activity__end').last()
  ).toHaveAttribute('aria-hidden', 'true');

  // A plain row, and a parent with only some custom children.
  await expect(page.locator('[data-activity-code="1101"] .t-activity__custom')).toHaveCount(0);
  await expect(page.locator('[data-activity-code="1140"] .t-activity__custom')).toHaveCount(0);
});

test('the marker sits on the end edge, right of the row text', async ({ page }) => {
  await open(page);

  const row = page.locator('[data-activity-code="1145"]');
  const pencil = row.locator('.t-activity__custom');
  const title = row.locator('.t-activity__title');
  const [rowBox, pencilBox, titleBox] = await Promise.all([
    row.evaluate((node) => node.getBoundingClientRect().toJSON()),
    pencil.evaluate((node) => node.getBoundingClientRect().toJSON()),
    title.evaluate((node) => node.getBoundingClientRect().toJSON()),
  ]);
  expect(pencilBox.x).toBeGreaterThan(titleBox.x);
  // 16px row padding: the marker is aligned to the trailing edge, not floating.
  expect(rowBox.right - pencilBox.right).toBeLessThanOrEqual(20);
});

test('a custom sub-activity carries the pencil on its own search row', async ({ page }) => {
  await open(page, '?q=please');

  const child = page.locator('[data-activity-code="1146"]');
  await expect(child).toHaveAttribute('data-parent-activity-code', '1140');
  await expect(child.locator('.t-activity__title')).toHaveText(
    'Watching TV: other (please specify)'
  );
  await expect(child.locator('.t-activity__custom')).toHaveCount(1);
});

/**
 * A search term is not part of the title, so a row that matched only an
 * authored phrase would otherwise look like an unexplained result. It says
 * which phrase matched on the hint line the row already has - no extra line,
 * and only when the term is the sole reason the row appears.
 */
test('a row that matched only a search term says which phrase matched', async ({ page }) => {
  await open(page, '?q=errands');

  const row = page.locator('[data-activity-code="1104"]');
  await expect(row.locator('.t-activity__title')).toHaveText('Activities of daily living');
  await expect(row.locator('.t-activity__hint')).toHaveText('Matched “errands”');
  await expect(row.locator('.t-activity__hint')).toHaveClass(/t-activity__hint--match/);
});

test('the matched term shares the hint line with examples or the parent', async ({ page }) => {
  // A term match still shows the row's usual hint, in the same line: the reason
  // explains the row, the hint says what the activity is.
  await open(page, '?q=nap');
  await expect(page.locator('[data-activity-code="1102"] .t-activity__hint')).toHaveText(
    'Matched “nap” · Lunch break'
  );

  // A child that matched by its own term keeps its parent as context.
  await open(page, '?q=netflix');
  const child = page.locator('[data-activity-code="1141"]');
  await expect(child.locator('.t-activity__title')).toHaveText('Watching TV: streaming');
  await expect(child.locator('.t-activity__hint')).toHaveText(
    'Matched “netflix” · Watching TV'
  );
});

test('the explaining hint stays on one line, inside the two-line row height', async ({
  page,
}) => {
  await open(page, '?q=errands');

  const row = page.locator('[data-activity-code="1104"]');
  const hint = row.locator('.t-activity__hint');
  const style = await hint.evaluate((node) => {
    const computed = getComputedStyle(node);
    return {
      whiteSpace: computed.whiteSpace,
      overflow: computed.overflow,
      textOverflow: computed.textOverflow,
    };
  });
  expect(style).toEqual({ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' });

  const height = await row.evaluate((node) => node.getBoundingClientRect().height);
  expect(height).toBeLessThanOrEqual(70);
});

test('a visible name match carries no explanation', async ({ page }) => {
  await open(page, '?q=sleep');

  const row = page.locator('[data-activity-code="1101"]');
  await expect(row.locator('.t-activity__title')).toHaveText('Sleeping');
  // Nothing to explain, so the row keeps its normal (empty here) hint line.
  await expect(row.locator('.t-activity__hint')).toHaveCount(0);
  await expect(page.locator('.t-activity__hint--match')).toHaveCount(0);
});
