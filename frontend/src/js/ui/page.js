// @ts-check
/**
 * The stage page (D40): optional banner, eyebrow, one `h1`, optional lead,
 * body, an app-owned note, actions.
 *
 * Every non-diary page is this page. Before it, each view carried its own
 * heading, padding and alignment, so the study name was the `h1` on two pages,
 * the study's instructions title on a third, a generic sentence on a fourth and
 * nothing at all on the thank-you page - and three of them indented the heading
 * 16 px relative to their own body text.
 *
 * The page owns the heading, so study-supplied Markdown is rendered with
 * `headingOffset: 1`: a `#` in a consent text becomes an `h2`. That keeps one
 * `h1` per page without asking study authors to renumber their texts.
 */
import { el, icon } from './dom.js';
import { renderMarkdown } from '../domain/markdown.js';

/**
 * Study text as body content.
 *
 * @param {string | null | undefined} markdown
 * @param {{ headingOffset?: number }} [options] Levels between the owning heading
 *   and the text's own first heading. A page owns an `h1` (offset 1); a dialog
 *   whose title is an `h2` needs 2.
 * @returns {HTMLElement}
 */
export function prose(markdown, { headingOffset = 1 } = {}) {
  const node = el('div', 't-prose');
  node.innerHTML = renderMarkdown(markdown, { headingOffset });
  return node;
}

/**
 * @param {{
 *   banner?: HTMLElement | null,
 *   eyebrow?: string | null,
 *   title: string,
 *   lead?: string | null,
 *   body?: Array<Node | null | undefined>,
 *   appNote?: HTMLElement | null,
 *   actions?: HTMLElement[],
 *   mark?: string[],
 *   pageClass?: string | null,
 * }} view
 * @returns {HTMLElement}
 */
export function buildPage(view) {
  const {
    banner = null,
    eyebrow = null,
    title,
    lead = null,
    body = [],
    appNote = null,
    actions = [],
    mark = null,
    pageClass = null,
  } = view;
  const classes = ['t-page'];
  if (mark) classes.push('t-page--confirm');
  if (pageClass) classes.push(pageClass);
  const page = el('div', classes.join(' '));

  if (mark) {
    const badge = el('div', 't-page__mark');
    badge.append(icon(mark));
    page.append(badge);
  }
  if (banner) page.append(banner);
  if (eyebrow) page.append(el('p', 't-page__eyebrow', eyebrow));
  page.append(el('h1', 't-page__title', title));
  if (lead) page.append(el('p', 't-page__lead', lead));
  for (const node of body) if (node) page.append(node);
  if (appNote) page.append(appNote);

  if (actions.length) {
    const footer = el('div', 't-page__actions');
    footer.append(...actions);
    page.append(footer);
  }
  return page;
}

/**
 * @param {HTMLElement} host
 * @param {Parameters<typeof buildPage>[0]} view
 */
export function renderPage(host, view) {
  host.replaceChildren(buildPage(view));
}
