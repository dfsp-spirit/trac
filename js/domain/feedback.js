// @ts-check
/**
 * Participant feedback on the app itself (issue #186).
 *
 * Offered only when the study opts in (`allow_diary_feedback`) and only on the
 * diary page. The rules live here so the menu, the top-bar button and the dialog
 * cannot disagree about when the entry exists.
 */

/** @type {{ id: string, key: string }[]} */
export const FEEDBACK_CATEGORY_CODES = [
  { id: 'technical_problem', key: 'diary.feedback.categoryTechnicalProblem' },
  { id: 'did_not_understand', key: 'diary.feedback.categoryDidNotUnderstand' },
  { id: 'missing_activity', key: 'diary.feedback.categoryMissingActivity' },
  { id: 'too_difficult', key: 'diary.feedback.categoryTooDifficult' },
  { id: 'other', key: 'diary.feedback.categoryOther' },
];

/** The shortest message that can say anything useful; mirrors the server. */
export const MIN_FEEDBACK_MESSAGE_CHARS = 10;

/** One encouraging question per topic, shown above the text box. */
/** @type {Record<string, string>} */
const CATEGORY_HINTS = {
  technical_problem: 'diary.feedback.hintTechnicalProblem',
  did_not_understand: 'diary.feedback.hintDidNotUnderstand',
  missing_activity: 'diary.feedback.hintMissingActivity',
  too_difficult: 'diary.feedback.hintTooDifficult',
  other: 'diary.feedback.hintOther',
};

/**
 * The sentence that tells the participant what details would help for the topic
 * they picked. A topic without its own sentence gets the general one.
 *
 * @param {string} category
 * @returns {string}
 */
export function categoryHintKey(category) {
  return CATEGORY_HINTS[category] || 'diary.feedback.hintDefault';
}

/**
 * Whether the typed message is long enough to send.
 *
 * @param {string} text
 * @returns {boolean}
 */
export function isFeedbackMessageLongEnough(text) {
  return String(text).trim().length >= MIN_FEEDBACK_MESSAGE_CHARS;
}

/**
 * Whether the feedback entry is offered for this session.
 *
 * The diary is the only stage today: a participant who has not reached it has
 * no page to send feedback about, and one who finished it sees the thanks page
 * instead.
 *
 * @param {any} session The study-config payload.
 * @returns {boolean}
 */
export function canGiveFeedback(session) {
  return Boolean(session) && session.allow_diary_feedback === true && session.stage === 'diary';
}

/**
 * Build the request body. Empty values are dropped rather than sent as `""`,
 * and the server re-validates every context field.
 *
 * @param {{
 *   clientUuid: string,
 *   message?: string,
 *   category?: string,
 *   source: 'menu' | 'topbar' | 'prompt',
 *   stage?: string,
 *   viewportClass?: string,
 *   language?: string,
 *   appVersion?: string,
 * }} input
 * @returns {Record<string, string>}
 */
export function feedbackPayload({
  clientUuid,
  message = '',
  category = '',
  source,
  stage = '',
  viewportClass = '',
  language = '',
  appVersion = '',
}) {
  /** @type {Record<string, string>} */
  const body = { client_uuid: clientUuid, source };
  const text = String(message).trim();
  if (text) body.message = text;
  if (category) body.category = category;
  if (stage) body.stage = stage;
  if (viewportClass) body.viewport_class = viewportClass;
  if (language) body.language = language;
  if (appVersion) body.app_version = appVersion;
  return body;
}

/** How long a participant may sit on an empty diary before we offer help. */
export const FEEDBACK_PROMPT_AFTER_MS = 3 * 60_000;

/**
 * Whether the unobtrusive "stuck?" prompt may be shown.
 *
 * The prompt is deliberately conservative: only on an empty diary, only after
 * visible time (not wall-clock time, so an abandoned tab does not trigger it),
 * only after some interaction, and never over an open dialog or after the
 * participant already opened the feedback form.
 *
 * @param {{
 *   visibleMs: number,
 *   entries: number,
 *   interacted: boolean,
 *   prompted: boolean,
 *   sent: boolean,
 *   dismissed: boolean,
 *   dialogOpen: boolean,
 * }} state
 * @returns {boolean}
 */
export function shouldPromptForFeedback({
  visibleMs,
  entries,
  interacted,
  prompted,
  sent,
  dismissed,
  dialogOpen,
}) {
  if (prompted || sent || dismissed || !interacted || dialogOpen) return false;
  if (entries > 0) return false;
  return visibleMs >= FEEDBACK_PROMPT_AFTER_MS;
}
