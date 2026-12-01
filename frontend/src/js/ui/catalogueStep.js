// @ts-check
/**
 * The catalogue step of the activity panel: "Used recently" (when browsing),
 * then the categories with the search field above them.
 *
 * Split out of the panel so the panel keeps the flow and the state, and the
 * list keeps its own rendering concerns.
 */
import { recentEntriesForDiary } from './recentActivities.js';
import { renderActivityList } from './activityList.js';
import { searchHits } from './activitySearch.js';

/**
 * @param {HTMLElement} host
 * @param {{
 *   entries: import('./activitySearch.js').CatalogueEntry[],
 *   diary: import('../domain/diary.js').ApiDiary,
 *   query: string,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   signals?: { trackSearch: (query: string, hits: number) => void },
 *   onChoose: (
 *     hit: import('./activitySearch.js').SearchHit,
 *     groupKind: 'recent' | 'catalogue'
 *   ) => void,
 * }} view
 */
export function renderCatalogueStep(host, { entries, diary, query, t, signals, onChoose }) {
  renderActivityList(host, {
    entries,
    // With a query the matches are the whole answer; the shortcut row is for
    // browsing. A study that sets the limit to 0 has no shortcut row at all.
    recents: query ? [] : recentEntriesForDiary(entries, diary),
    query,
    t,
    onChoose,
  });
  // A search that found nothing is the most actionable signal this app can
  // produce: it names vocabulary the catalogue is missing.
  if (query) signals?.trackSearch(query, searchHits(entries, query).length);
}
