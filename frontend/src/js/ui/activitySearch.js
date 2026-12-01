// @ts-check
/**
 * Activity catalogue flattening and search (D30).
 *
 * The catalogue arrives exactly as the study defines it - timeline, categories,
 * activities with optional children, custom text and frequency options - so it is
 * flattened once here and handed to the matcher. The matching itself is pure text
 * logic and lives in the domain (domain/activityMatch.js); this module keeps the
 * shape of a flattened catalogue and the two lookups the form and the list need.
 * Searching is on the *localized* strings the study shipped.
 */
import { generalTimelineSettings } from '../domain/timelines.js';
import { authoredTerms, fold } from '../domain/activityMatch.js';

/** @typedef {import('../domain/activityMatch.js').CatalogueChild} CatalogueChild */
/** @typedef {import('../domain/activityMatch.js').CatalogueEntry} CatalogueEntry */
/** @typedef {import('../domain/activityMatch.js').MatchSource} MatchSource */
/** @typedef {import('../domain/activityMatch.js').SearchHit} SearchHit */

// Re-exported so every existing importer keeps working; the matching itself
// lives in the domain (see domain/activityMatch.js).
export { filterEntries, fold, searchHits } from '../domain/activityMatch.js';

/**
 * A row's own prompt for the free-text field, or null when it has none.
 *
 * @param {unknown} value
 * @returns {string | null}
 */
function customInputQuestion(value) {
  const text = typeof value === 'string' ? value.trim() : '';
  return text || null;
}

/**
 * Flatten a study activities config into searchable entries.
 *
 * @param {any} catalogue Response of /activities-config
 * @param {string[] | null} [timelineKeys] Timelines to include, in config order;
 *   `null` means every timeline (see `domain/timelines.js` for the policy that
 *   decides this).
 * @returns {{ entries: CatalogueEntry[], categories: string[], minCoverage: number | null, maxOverlap: number | null }}
 */
export function flattenCatalogue(catalogue, timelineKeys = null) {
  /** @type {CatalogueEntry[]} */
  const entries = [];
  /** @type {string[]} */
  const categories = [];

  const timelines = (catalogue && catalogue.timeline) || {};
  const keys = timelineKeys ?? Object.keys(timelines);
  // Study-wide settings come from the first timeline, never the last one: a
  // second timeline used to overwrite `min_coverage` with its own 0.
  const { minCoverage, maxOverlap } = generalTimelineSettings(catalogue, keys);

  for (const key of keys) {
    const config = /** @type {any} */ (timelines[key]);
    if (!config) continue;

    for (const category of config.categories || []) {
      if (!categories.includes(category.name)) categories.push(category.name);
      for (const activity of category.activities || []) {
        const children = (activity.childItems || []).map(
          (/** @type {any} */ child) => ({
            code: Number(child.code),
            name: String(child.name),
            searchTerms: authoredTerms(child.search_terms),
            // A sub-activity can be a custom input in its own right; dropping
            // this flag here is what made the form skip its text field.
            customInput: Boolean(child.is_custom_input),
            customInputQuestion: customInputQuestion(child.custom_input_question),
          })
        );
        const frequencyOptions = (activity.frequency_options || []).map(
          (/** @type {any} */ option) => ({ key: String(option.key), label: String(option.label) })
        );
        entries.push({
          code: Number(activity.code),
          name: String(activity.name),
          category: category.name,
          timelineKey: key,
          color: activity.color || category.color || null,
          examples: activity.examples || null,
          isCustomInput: Boolean(activity.is_custom_input),
          customInputQuestion: customInputQuestion(activity.custom_input_question),
          children,
          frequencyOptions,
          searchTerms: authoredTerms(activity.search_terms),
          foldedName: fold(activity.name),
          foldedExamples: fold(activity.examples || ''),
          foldedCategory: fold(category.name),
        });
      }
    }
  }

  return { entries, categories, minCoverage, maxOverlap };
}

/**
 * Look up the label of a frequency key that a saved activity carries.
 *
 * The diary stores the key ("monthly"); the words live in the study's catalogue,
 * per language. The form offers an entry's options for whichever row of it is
 * chosen, so a sub-activity resolves through its parent - the same rule the form
 * applies when it renders the select.
 *
 * @param {any} catalogue Response of /activities-config
 * @returns {(code: number | string, key: string) => string | null}
 */
export function frequencyLabelLookup(catalogue) {
  /** @type {Map<number, Array<{ key: string, label: string }>>} */
  const byCode = new Map();
  for (const entry of flattenCatalogue(catalogue).entries) {
    if (!entry.frequencyOptions.length) continue;
    byCode.set(entry.code, entry.frequencyOptions);
    for (const child of entry.children) byCode.set(child.code, entry.frequencyOptions);
  }
  return (code, key) => {
    const options = byCode.get(Number(code));
    if (!options) return null;
    const match = options.find((option) => option.key === key);
    return match ? match.label : null;
  };
}

/**
 * Entries grouped by category, in catalogue order, with empty groups dropped.
 *
 * @param {CatalogueEntry[]} entries
 * @returns {Array<[string, CatalogueEntry[]]>}
 */
export function groupByCategory(entries) {
  /** @type {Map<string, CatalogueEntry[]>} */
  const groups = new Map();
  for (const entry of entries) {
    const list = groups.get(entry.category) || [];
    list.push(entry);
    groups.set(entry.category, list);
  }
  return [...groups.entries()];
}
