// @ts-check
/**
 * The app's own help: how the diary page works, as opposed to the study's
 * instructions (domain/instructions.js).
 *
 * Offered from the moment the diary exists - including the read-only view after
 * submission, because someone re-reading a submitted diary may still wonder how
 * the page works. Before that there is no diary page to explain, and the help
 * text would describe controls the participant cannot see yet.
 */
import { canSkipDiary, showSkipInReview } from './skip.js';

/**
 * @param {any} session The study-config payload.
 * @returns {boolean}
 */
export function canShowAppHelp(session) {
  return Boolean(session) && session.stage === 'diary';
}

/**
 * The locale key of the help's skip sentence, or null when the study cannot
 * skip. The wording follows the two settings so the help never advertises an
 * option the participant does not have.
 *
 * @param {any} session The study-config payload.
 * @returns {string | null}
 */
export function helpSkipTextKey(session) {
  if (!canSkipDiary(session)) return null;
  return showSkipInReview(session)
    ? 'diary.help.steps.submitSkipReview'
    : 'diary.help.steps.submitSkipMenu';
}
