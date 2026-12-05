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

/**
 * @param {any} session The study-config payload.
 * @returns {boolean}
 */
export function canShowAppHelp(session) {
  return Boolean(session) && session.stage === 'diary';
}
