// @ts-check
/**
 * Debounce for "search found nothing": one settled term per search attempt.
 *
 * Split out of `signals.js` so the transport stays small and this state machine
 * can be tested on its own. It never sends anything; `report` is the only path
 * out, and only while `isCollecting()` says the participant has consented.
 */
import { MIN_REPORTED_QUERY, foldQuery } from '../domain/uxEvents.js';

/**
 * A typed search settles after this long. Reporting only the settled term makes
 * one search attempt one event, instead of one per prefix ("azu", "azub", ...).
 */
export const SEARCH_DEBOUNCE_MS = 800;

/**
 * @param {{
 *   report: (term: string) => void,
 *   isCollecting: () => boolean,
 *   scheduleTimeout?: (fn: () => void, ms: number) => any,
 *   cancelTimeout?: (handle: any) => void,
 *   debounceMs?: number,
 * }} deps
 */
export function createSearchReporter({
  report,
  isCollecting,
  scheduleTimeout = (fn, ms) => setTimeout(fn, ms),
  cancelTimeout = (handle) => clearTimeout(handle),
  debounceMs = SEARCH_DEBOUNCE_MS,
}) {
  /** @type {any} */
  let timer = null;
  /** @type {string | null} */
  let pending = null;
  /** @type {string | null} */
  let lastReported = null;

  function cancel() {
    if (timer !== null) cancelTimeout(timer);
    timer = null;
    pending = null;
  }

  /** Report the term that was still settling, e.g. right before the tab closes. */
  function commit() {
    if (timer !== null) cancelTimeout(timer);
    timer = null;
    const folded = pending;
    pending = null;
    if (!isCollecting() || !folded || folded === lastReported) return;
    lastReported = folded;
    report(folded);
  }

  return {
    /** @param {string} query @param {number} hits */
    observe(query, hits) {
      if (!isCollecting()) return;
      if (hits > 0) {
        lastReported = null;
        cancel();
        return;
      }
      const folded = foldQuery(query);
      if (folded.length < MIN_REPORTED_QUERY || folded === lastReported) return;
      if (folded === pending) return;
      pending = folded;
      if (timer !== null) cancelTimeout(timer);
      timer = scheduleTimeout(commit, debounceMs);
    },
    commit,
    cancel,
    reset() {
      cancel();
      lastReported = null;
    },
  };
}
