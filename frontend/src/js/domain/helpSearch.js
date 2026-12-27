// @ts-check
/**
 * Search over the app help, and the debounced reporter for `help.searched`.
 *
 * The corpus is the four illustrated steps plus the FAQ entries, in the
 * interface language. It is small and static, so matching is plain client-side
 * text logic: fold accents and "ß" the way the catalogue search does, rank the
 * title above keywords above the body, and return whole topics - the answers
 * are short enough to show in full.
 */
import { fold } from './activityMatch.js';
import {
  MIN_REPORTED_QUERY,
  SEARCH_DEBOUNCE_MS,
  foldQuery,
} from './uxEvents.js';

/**
 * @typedef {{
 *   id: string,
 *   source: 'faq' | 'step',
 *   title: string,
 *   text: string,
 *   textMobile?: string | null,
 *   keywords?: string,
 * }} HelpTopic
 */

/**
 * @typedef {{ topic: HelpTopic, score: number }} HelpHit
 */

/**
 * @param {string} value
 * @returns {string}
 */
function normalise(value) {
  return fold(value).replace(/\s+/g, ' ');
}

/**
 * Query tokens without punctuation; single letters are dropped unless they are
 * all the query has, so "a" does not rank every entry as a match.
 *
 * @param {string} folded
 * @returns {string[]}
 */
function tokensOf(folded) {
  const all = folded
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .split(' ')
    .filter(Boolean);
  const meaningful = all.filter((token) => token.length >= 2);
  return meaningful.length ? meaningful : all;
}

/**
 * Rank the help topics that match a query.
 *
 * @param {HelpTopic[]} topics
 * @param {string} query
 * @returns {HelpHit[]}
 */
export function searchHelp(topics, query) {
  const folded = foldQuery(query);
  if (!folded) return [];
  const needles = tokensOf(folded);
  if (!needles.length) return [];

  /** @type {Array<{ topic: HelpTopic, score: number, index: number }>} */
  const scored = [];
  topics.forEach((topic, index) => {
    const title = normalise(topic.title);
    const keywords = normalise(topic.keywords || '');
    const body = normalise([topic.text, topic.textMobile || ''].join(' '));
    const haystack = `${title} ${keywords} ${body}`;

    let matched = 0;
    let titleHits = 0;
    let keywordHits = 0;
    let bodyHits = 0;
    for (const needle of needles) {
      const inTitle = title.includes(needle);
      const inKeywords = keywords.includes(needle);
      const inBody = body.includes(needle);
      if (inTitle || inKeywords || inBody) matched += 1;
      if (inTitle) titleHits += 1;
      if (inKeywords) keywordHits += 1;
      if (inBody) bodyHits += 1;
    }
    if (matched === 0) return;

    const score =
      (title.includes(folded) ? 100 : 0) +
      (haystack.includes(folded) ? 20 : 0) +
      (matched === needles.length ? 50 : 0) +
      matched * 15 +
      titleHits * 10 +
      keywordHits * 6 +
      bodyHits * 2;
    scored.push({ topic, score, index });
  });

  scored.sort((a, b) => b.score - a.score || a.index - b.index);
  return scored.map((entry) => ({ topic: entry.topic, score: entry.score }));
}

/**
 * One settled help query per attempt, with whether anything matched.
 *
 * Unlike the activity dead-end reporter (`data/searchReporter.js`), this
 * reports matches too: the total reveals demand, the unmatched share reveals
 * gaps in the help.
 *
 * @param {{
 *   report: (query: string, matched: boolean) => void,
 *   isCollecting?: () => boolean,
 *   scheduleTimeout?: (fn: () => void, ms: number) => any,
 *   cancelTimeout?: (handle: any) => void,
 *   debounceMs?: number,
 * }} deps
 */
export function createHelpSearchReporter({
  report,
  isCollecting = () => true,
  scheduleTimeout = (fn, ms) => setTimeout(fn, ms),
  cancelTimeout = (handle) => clearTimeout(handle),
  debounceMs = SEARCH_DEBOUNCE_MS,
}) {
  /** @type {any} */
  let timer = null;
  /** @type {{ query: string, matched: boolean } | null} */
  let pending = null;
  /** @type {string | null} */
  let lastKey = null;

  function cancel() {
    if (timer !== null) cancelTimeout(timer);
    timer = null;
    pending = null;
  }

  function commit() {
    if (timer !== null) cancelTimeout(timer);
    timer = null;
    const item = pending;
    pending = null;
    if (!item || !isCollecting()) return;
    const key = `${item.query}\u0000${item.matched ? '1' : '0'}`;
    if (key === lastKey) return;
    lastKey = key;
    report(item.query, item.matched);
  }

  return {
    /**
     * @param {string} query
     * @param {boolean} matched
     */
    observe(query, matched) {
      if (!isCollecting()) return;
      const folded = foldQuery(query);
      if (folded.length < MIN_REPORTED_QUERY) {
        cancel();
        return;
      }
      pending = { query: folded, matched: Boolean(matched) };
      if (timer !== null) cancelTimeout(timer);
      timer = scheduleTimeout(commit, debounceMs);
    },
    commit,
    cancel,
    reset() {
      cancel();
      lastKey = null;
    },
  };
}
