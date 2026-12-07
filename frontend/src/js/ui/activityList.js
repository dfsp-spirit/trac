// @ts-check
/**
 * The catalogue list in the activity panel (D29, D30).
 *
 * A flat list grouped by category headings - no accordions, so every main
 * activity is one scroll away - and only the list is replaced when the query
 * changes. The search input itself lives in the panel head and is never
 * re-rendered, which is what keeps focus in it while typing.
 */
import { searchHits } from './activitySearch.js';

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string | null} [className]
 * @param {string | null} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/**
 * Whether choosing a row cannot be saved without the participant's own words.
 *
 * A row is a custom input itself, or a parent whose every sub-activity asks for
 * text: the choice is then only about the prefix. A parent with only some
 * custom children asks after the choice, which the chevron already announces.
 *
 * @param {import('./activitySearch.js').CatalogueEntry} entry
 * @param {import('./activitySearch.js').CatalogueChild | null} child
 * @returns {boolean}
 */
function needsCustomText(entry, child) {
  if (child) return child.customInput;
  return (
    entry.isCustomInput ||
    (entry.children.length > 0 && entry.children.every((item) => item.customInput))
  );
}

/**
 * @param {HTMLElement} host
 * @param {{
 *   entries: import('./activitySearch.js').CatalogueEntry[],
 *   recents?: import('./recentActivities.js').RecentEntry[],
 *   query: string,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   onChoose: (
 *     hit: import('./activitySearch.js').SearchHit,
 *     groupKind: 'recent' | 'catalogue'
 *   ) => void,
 * }} view
 */
export function renderActivityList(host, { entries, recents = [], query, t, onChoose }) {
  const hits = searchHits(entries, query);
  const fragment = document.createDocumentFragment();

  /**
   * One row: swatch, name, a hint, and on the end edge the markers for what the
   * form will do next - a chevron for sub-activities, a pencil for rows that
   * ask for the participant's own words, a ring for a frequency choice.
   *
   * A matched sub-activity is its own row: the child name is the title and the
   * parent becomes the hint, so the participant sees what matched and lands in
   * the form with that sub-activity already chosen.
   *
   * @param {import('./activitySearch.js').SearchHit} hit
   * @param {'recent' | 'catalogue'} groupKind Which list the row came from.
   * @returns {HTMLLIElement}
   */
  function row(hit, groupKind) {
    const { entry, child } = hit;
    const item = el('li');
    const button = el('button', 't-activity');
    button.type = 'button';
    button.dataset.activityCode = String(child ? child.code : entry.code);
    if (child) button.dataset.parentActivityCode = String(entry.code);

    const swatch = el('span', 't-pat');
    swatch.setAttribute('aria-hidden', 'true');
    if (entry.color) swatch.style.background = entry.color;
    else swatch.classList.add('t-pat--general');
    button.append(swatch);

    const body = el('span', 't-activity__body');
    // A custom shortcut is titled with the typed text, so the parent entry goes
    // where a matched sub-activity's parent goes: the hint.
    body.append(el('span', 't-activity__title', hit.label ?? (child ? child.name : entry.name)));
    const context = child || hit.label ? entry.name : entry.examples;
    // A term is never part of the title, so a row that matched only an authored
    // phrase would otherwise appear for no reason. The matcher reports that as
    // `source: 'term'`; the reason takes the hint line and the usual hint (a
    // parent, or the examples) follows it, which keeps the row at two lines.
    const reason =
      hit.source === 'term' && hit.matchedTerm
        ? t('diary.panel.matchedTerm', { term: hit.matchedTerm })
        : null;
    const hint = [reason, context].filter(Boolean).join(' · ');
    if (hint) {
      body.append(
        el('span', `t-activity__hint${reason ? ' t-activity__hint--match' : ''}`, hint)
      );
    }
    button.append(body);

    if (!child && entry.children.length) {
      const end = el('span', 't-activity__end');
      end.setAttribute('aria-hidden', 'true');
      end.textContent = '›';
      button.append(end);
    }

    // The same kind of promise as the chevron, one step further on: the form
    // this row opens will ask for the participant's own words.
    if (needsCustomText(entry, child)) {
      const end = el('span', 't-activity__end');
      end.setAttribute('aria-hidden', 'true');
      end.append(el('span', 't-activity__custom', '✎'));
      button.append(end);
    }

    // A row whose activity offers a frequency: the choice itself is made in the
    // form, but the marker says there is one, so a participant who chose
    // "monthly" last week is not surprised by the extra row. A sub-activity
    // inherits its parent's options, so it carries the marker too.
    if (entry.frequencyOptions.length) {
      const end = el('span', 't-activity__end');
      end.setAttribute('aria-hidden', 'true');
      end.append(el('span', 't-activity__freq', '⟳'));
      button.append(end);
    }

    button.addEventListener('click', () => onChoose(hit, groupKind));
    item.append(button);
    return item;
  }

  /**
   * @param {string} heading
   * @param {import('./activitySearch.js').SearchHit[]} rows
   * @param {'recent' | 'catalogue'} groupKind Marked in the DOM so a shortcut row
   *   above the catalogue is never confused with the catalogue itself.
   * @param {number | null} [count] Rows in the whole category, shown while
   *   browsing. While searching it would be the number of matches, not the
   *   size of the category, so it is left out.
   */
  function group(heading, rows, groupKind, count = null) {
    const section = el('section', 't-activity-group');
    section.dataset.group = groupKind;

    const title = el('h3');
    title.append(el('span', 't-activity-group__name', heading));
    if (count != null) {
      const badge = el('span', 't-activity-group__count', String(count));
      // The list already has that many items; the number is a glance, not a fact
      // for a screen reader to read out after every category name.
      badge.setAttribute('aria-hidden', 'true');
      title.append(badge);
    }
    section.append(title);

    const list = el('ul', 't-activity-list');
    for (const hit of rows) list.append(row(hit, groupKind));
    section.append(list);
    fragment.append(section);
  }

  if (!hits.length) {
    const empty = el('p', 't-hint');
    empty.textContent = t('diary.panel.noMatches', { query });
    host.replaceChildren(empty);
    return 0;
  }

  // The shortcut row sits above the catalogue, but only while the participant is
  // not searching: with a query, the matches are the whole answer.
  if (recents.length) {
    group(
      t('diary.panel.recent'),
      recents.map((recent) => ({
        entry: recent.entry,
        child: recent.child,
        // A recent row is not a search result: it is offered because it was used.
        source: /** @type {import('./activitySearch.js').MatchSource} */ ('name'),
        rank: 0,
        position: 0,
        label: recent.label ?? undefined,
        prefillText: recent.prefillText,
      })),
      'recent'
    );
  }
  // Browsing: every catalogue row is a hit, so a category's hit count is its
  // size. Searching: hits are matches, so no count is shown.
  const browsing = !String(query || '').trim();
  for (const [category, rows] of groupHits(hits)) {
    group(category, rows, 'catalogue', browsing ? rows.length : null);
  }

  host.replaceChildren(fragment);
  return hits.length;
}

/**
 * Hits grouped by their catalogue category, in catalogue order, empty groups
 * dropped. Sub-activity hits group under the category of their parent.
 *
 * @param {import('./activitySearch.js').SearchHit[]} hits
 * @returns {Array<[string, import('./activitySearch.js').SearchHit[]]>}
 */
function groupHits(hits) {
  /** @type {Map<string, import('./activitySearch.js').SearchHit[]>} */
  const groups = new Map();
  for (const hit of hits) {
    const list = groups.get(hit.entry.category) || [];
    list.push(hit);
    groups.set(hit.entry.category, list);
  }
  return [...groups.entries()];
}
