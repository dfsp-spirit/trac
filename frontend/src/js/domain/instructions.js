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
 * @param {unknown} value
 * @returns {boolean}
 */
function hasText(value) {
  return typeof value === 'string' && value.trim() !== '';
}

/**
 * The study's instructions page texts, or null where a text is absent/blank.
 *
 * Mirrors the server's rule (any of the three makes the page exist) so the
 * welcome checklist and the diary's re-read entry agree with the stage resolver.
 *
 * @param {any} session The study-config payload.
 * @returns {{ title: string | null, intro: string | null, instructions: string | null }}
 */
export function instructionsTexts(session) {
  return {
    title: hasText(session?.study_text_instructions_title)
      ? session.study_text_instructions_title
      : null,
    intro: hasText(session?.study_text_intro) ? session.study_text_intro : null,
    instructions: hasText(session?.study_text_instructions)
      ? session.study_text_instructions
      : null,
  };
}

/**
 * Whether the study has an instructions page at all: at least one of its three
 * texts is configured.
 *
 * @param {any} session The study-config payload.
 * @returns {boolean}
 */
export function hasInstructionsPage(session) {
  const { title, intro, instructions } = instructionsTexts(session);
  return Boolean(title || intro || instructions);
}

/**
 * Whether there is body text to render on the instructions page or dialog.
 *
 * @param {any} session The study-config payload.
 * @returns {boolean}
 */
export function hasInstructionsBody(session) {
  const { intro, instructions } = instructionsTexts(session);
  return Boolean(intro || instructions);
}

/**
 * Whether to offer "show the instructions again".
 *
 * Only inside the diary stage: the point is to help someone who is filling out
 * the diary, not to bypass consent or instructions. A study with only a title
 * has nothing to re-read, so the dialog needs intro or instructions text.
 *
 * @param {any} session The study-config payload.
 * @returns {boolean}
 */
export function canShowInstructions(session) {
  if (!session || session.stage !== 'diary') return false;
  return hasInstructionsBody(session);
}
