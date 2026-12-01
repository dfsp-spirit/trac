// @ts-check
/**
 * The catalogue half of the activity panel: the query, the scroll position and
 * the list itself. The panel owns which step is shown; this owns the step's
 * state so switching between the catalogue and a form stays a one-liner.
 */
import { flattenCatalogue } from './activitySearch.js';
import { renderCatalogueStep } from './catalogueStep.js';

/**
 * @param {{
 *   content: HTMLElement,
 *   searchInput: HTMLInputElement,
 *   searchClear: HTMLButtonElement,
 *   getCatalogue: () => any,
 *   getDiary: () => import('../domain/diary.js').ApiDiary,
 *   getTimelineKeys: () => string[],
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   signals?: { trackSearch: (query: string, hits: number) => void },
 *   isActive: () => boolean,
 *   onChoose: (
 *     hit: import('./activitySearch.js').SearchHit,
 *     groupKind: 'recent' | 'catalogue'
 *   ) => void,
 * }} deps `isActive` guards the search listener: a hidden field cannot be
 *   typed into, but a programmatic change must not replace a visible form.
 */
export function createCatalogueStep(deps) {
  const {
    content,
    searchInput,
    searchClear,
    getCatalogue,
    getDiary,
    getTimelineKeys,
    t,
    signals,
    isActive,
    onChoose,
  } = deps;

  let query = '';
  let scrollOffset = 0;

  function entries() {
    return flattenCatalogue(getCatalogue(), getTimelineKeys()).entries;
  }

  function render() {
    const diary = getDiary();
    if (!diary) return;
    renderCatalogueStep(content, {
      entries: entries(),
      diary,
      query,
      t,
      signals,
      onChoose,
    });
  }

  function clearQuery() {
    query = '';
    searchInput.value = '';
    searchClear.hidden = true;
  }

  searchInput.addEventListener('input', () => {
    if (!isActive()) return;
    query = searchInput.value;
    searchClear.hidden = !query;
    scrollOffset = 0;
    render();
  });

  searchClear.hidden = true;
  searchClear.addEventListener('click', () => {
    clearQuery();
    searchInput.focus();
    render();
  });

  return {
    render,
    entries,
    clearQuery,
    clear() {
      clearQuery();
      searchInput.focus();
      render();
    },
    /** @param {boolean} preserve */
    restoreScroll(preserve) {
      if (preserve) content.scrollTop = scrollOffset;
    },
    rememberScroll() {
      scrollOffset = content.scrollTop;
    },
    /** @param {boolean} [select] */
    focus(select = true) {
      searchInput.focus();
      if (select) searchInput.select();
    },
    get query() {
      return query;
    },
  };
}
