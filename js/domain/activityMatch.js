// @ts-check
/**
 * Catalogue matching: what makes an activity row a hit for a query.
 *
 * Pure text logic, so it lives in the domain: the catalogue is flattened by the
 * ui layer and handed in as `CatalogueEntry[]`, and nothing here touches the DOM.
 * Sources are kept apart on purpose - a row that matched on its visible name has
 * to outrank one that matched only an authored alias, which a single
 * concatenated haystack cannot express.
 */

/**
 * A sub-activity row. `customInput` mirrors the config's `is_custom_input`, which
 * a sub-activity may set exactly like its parent may (the study's "Sport in
 * Innenräumen (z.B. Schwimmen, Kurse)" asks for the participant's words): the
 * form needs it to know whether to offer the text field. `customInputQuestion`
 * is that row's own prompt, or null for the client's localized default.
 *
 * @typedef {'name' | 'term' | 'examples' | 'category'} MatchSource
 * What made a row match. `name` is the only source a participant can see, so it
 * ranks above the rest: a row whose visible title matches must never be pushed
 * below one that matched only an alias.
 */

/**
 * @typedef {Object} CatalogueChild
 * @property {number} code
 * @property {string} name
 * @property {string[]} searchTerms Folded extra phrases from the config.
 * @property {boolean} customInput
 * @property {string | null} customInputQuestion
 */

/**
 * @typedef {Object} CatalogueEntry
 * @property {number} code
 * @property {string} name
 * @property {string} category
 * @property {string} timelineKey Which timeline defined this activity.
 * @property {string | null} color
 * @property {string | null} examples
 * @property {boolean} isCustomInput
 * @property {string | null} customInputQuestion The form label for this row's
 *   free text; null means the client's localized default.
 * @property {CatalogueChild[]} children
 * @property {Array<{ key: string, label: string }>} frequencyOptions
 * @property {string[]} searchTerms Folded extra phrases from the config's
 *   `search_terms`; never rendered, only matched.
 * @property {string} foldedName
 * @property {string} foldedExamples
 * @property {string} foldedCategory
 */

/**
 * @typedef {Object} SearchHit
 * @property {CatalogueEntry} entry The catalogue row this hit belongs to.
 * @property {CatalogueChild | null} child The matched sub-activity, if the hit is one.
 * @property {MatchSource} source Which field matched; the sort key before rank.
 * @property {number} rank 0 for a word-start match, 1 for an inner match.
 * @property {number} position Where the match starts in the folded text.
 * @property {string} [label] Title override: a custom shortcut shows the typed text.
 * @property {string | null} [prefillText] Text to prefill in a custom-input form.
 */

/**
 * Lowercase, strip diacritics and normalise "ß" so "Aussern" finds "Äußern".
 *
 * @param {string} value
 * @returns {string}
 */
export function fold(value) {
  return String(value)
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/ß/g, 'ss')
    .toLowerCase()
    .trim();
}

/**
 * Fold an authored list of search terms, dropping empties.
 *
 * @param {unknown} value
 * @returns {string[]}
 */
export function foldedTerms(value) {
  if (!Array.isArray(value)) return [];
  return value.map((term) => fold(term)).filter(Boolean);
}

/**
 * Locate the needle in one folded string.
 *
 * A word start is the beginning of the string or after any non-word character,
 * so "telefon" starts a word inside "Soziale Kontakte (Telefon, Zoom)" as well as
 * after a space. Testing for whitespace alone made a name with punctuation score
 * worse than an alias written without it, which put alias-only rows above rows
 * whose visible title matched.
 *
 * @param {string} haystack
 * @param {string} needle
 * @returns {{ rank: number, position: number } | null}
 */
function locate(haystack, needle) {
  const position = haystack.indexOf(needle);
  if (position === -1) return null;
  const startsWord = position === 0 || !/\w/.test(haystack[position - 1] || '');
  return { rank: startsWord ? 0 : 1, position };
}

/** Sort order of the match sources: the visible title first. */
const SOURCE_ORDER = { name: 0, term: 1, examples: 2, category: 3 };

/**
 * The first term in a list that matches the needle, with where it matched.
 *
 * @param {string[]} terms Folded terms.
 * @param {string} needle Folded query.
 * @returns {{ rank: number, position: number } | null}
 */
function locateInList(terms, needle) {
  for (const term of terms) {
    const found = locate(term, needle);
    if (found) return found;
  }
  return null;
}

/**
 * The rows one entry contributes for this needle, or an empty list.
 *
 * The sources are tried as groups and in a fixed order - name, then the authored
 * search terms, then the examples hint, then the category - so that one entry
 * contributes exactly one reason. A row whose visible title matches can never be
 * outranked by an alias match of a different entry, which is the rule that the
 * old single concatenated haystack could not express.
 *
 * @param {CatalogueEntry} entry
 * @param {string} needle Folded query.
 * @returns {SearchHit[]}
 */
function hitsFor(entry, needle) {
  // Names first, children as one group: a matching sub-activity replaces the
  // parent row, because the parent name alone does not say which one matched
  // ("Joggen" must reach "Joggen: Draußen alleine" in one step).
  const childHits = entry.children
    .map((child) => ({ child, found: locate(fold(child.name), needle) }))
    .filter((row) => row.found);
  if (childHits.length) {
    return childHits.map(({ child, found }) => ({
      entry,
      child,
      source: /** @type {MatchSource} */ ('name'),
      .../** @type {{ rank: number, position: number }} */ (found),
    }));
  }

  const ownName = locate(entry.foldedName, needle);
  if (ownName) return [{ entry, child: null, source: 'name', ...ownName }];

  // Then the authored aliases: the entry's own before its children's.
  const ownTerm = locateInList(entry.searchTerms, needle);
  if (ownTerm) return [{ entry, child: null, source: 'term', ...ownTerm }];
  for (const child of entry.children) {
    const found = locateInList(child.searchTerms, needle);
    if (found) return [{ entry, child, source: 'term', ...found }];
  }

  const exampleHit = locate(entry.foldedExamples, needle);
  if (exampleHit) return [{ entry, child: null, source: 'examples', ...exampleHit }];

  const categoryHit = locate(entry.foldedCategory, needle);
  if (categoryHit) return [{ entry, child: null, source: 'category', ...categoryHit }];

  return [];
}

/**
 * Match entries and their sub-activities against a query.
 *
 * A matching sub-activity *replaces* its parent row: the parent name alone does
 * not say which sub-activity matched, and the child is the row the participant
 * ends up reporting ("Joggen" must find "Joggen: Draußen alleine" directly, not
 * "Sport & Bewegung (Außer Haus)" and then a second choice).
 *
 * Hits are ordered by what matched (see {@link MatchSource}) and only then by
 * word-start position, so a visible title always sorts above an alias, an
 * example or a category of another row.
 *
 * @param {CatalogueEntry[]} entries
 * @param {string} query
 * @returns {SearchHit[]}
 */
export function searchHits(entries, query) {
  const needle = fold(query);
  if (!needle) {
    return entries.map((entry) => ({
      entry,
      child: null,
      source: /** @type {MatchSource} */ ('name'),
      rank: 0,
      position: 0,
    }));
  }

  const hits = entries.flatMap((entry) => hitsFor(entry, needle));
  /** @param {SearchHit} hit */
  const title = (hit) => (hit.child ? hit.child.name : hit.entry.name);
  hits.sort(
    (a, b) =>
      SOURCE_ORDER[a.source] - SOURCE_ORDER[b.source] ||
      a.rank - b.rank ||
      a.position - b.position ||
      title(a).localeCompare(title(b))
  );
  return hits;
}

/**
 * Filter entries by a query. Word-start matches come before inner matches, then
 * alphabetical order, which keeps the list stable while typing.
 *
 * Entries are listed once even when several of their sub-activities match; use
 * {@link searchHits} where the matching sub-activity matters.
 *
 * @param {CatalogueEntry[]} entries
 * @param {string} query
 * @returns {CatalogueEntry[]}
 */
export function filterEntries(entries, query) {
  // The catalogue itself when nothing is typed - the renderer relies on the
  // list being untouched while browsing.
  if (!fold(query)) return entries;

  /** @type {CatalogueEntry[]} */
  const matched = [];
  const seen = new Set();
  for (const hit of searchHits(entries, query)) {
    if (seen.has(hit.entry.code)) continue;
    seen.add(hit.entry.code);
    matched.push(hit.entry);
  }
  return matched;
}
