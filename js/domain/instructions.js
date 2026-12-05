// @ts-check
/**
 * Re-reading the instructions (issue #179).
 *
 * The diary's session already carries the study's instructions text, so showing
 * them again needs no page and no request: the modal can render the same
 * `study_text_instructions` the instructions stage showed. The rule lives here
 * so the drawer entry and the dialog cannot disagree about when it exists.
 */

/**
 * Whether to offer "show the instructions again".
 *
 * Only inside the diary stage: the point is to help someone who is filling out
 * the diary, not to bypass consent or instructions.
 *
 * @param {any} session The study-config payload.
 * @returns {boolean}
 */
export function canShowInstructions(session) {
  if (!session || session.stage !== 'diary') return false;
  const text = session.study_text_instructions;
  return typeof text === 'string' && text.trim() !== '';
}
