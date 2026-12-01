// @ts-check
/**
 * The "At the same time…" control on an activity's edit form.
 *
 * It is only rendered when the study allows an overlap. When the source range
 * already has no free lane (it is itself part of an overlap), the control stays
 * visible but disabled with the conflicting time named, so the participant
 * learns the rule instead of discovering it after filling in a form.
 */
import { checkParallelSibling } from '../domain/parallel.js';
import { button, el } from './dom.js';
import { parallelBlockedText } from './parallelText.js';

/**
 * @param {{
 *   activity: import('../domain/diary.js').ApiActivity | null,
 *   diary: import('../domain/diary.js').ApiDiary | null,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   language: string,
 *   onAdd: (activity: import('../domain/diary.js').ApiActivity) => void,
 * }} input
 * @returns {HTMLElement[]} Empty when the study records no overlap.
 */
export function createParallelNodes({ activity, diary, t, language, onAdd }) {
  if (!activity || !diary) return [];
  const availability = checkParallelSibling(activity, diary);
  if (!availability.allowed && availability.reason === 'not_allowed') return [];

  const control = button('secondary', t('diary.panel.sameTime'), () => {
    if (availability.allowed) onAdd(activity);
  });
  control.dataset.slot = 'add-parallel';
  /** @type {HTMLElement[]} */
  const nodes = [control];

  if (!availability.allowed) {
    control.setAttribute('aria-disabled', 'true');
    const reasonId = 'add-parallel-reason';
    control.setAttribute('aria-describedby', reasonId);
    const reason = el(
      'p',
      't-hint',
      parallelBlockedText({
        diary,
        activity,
        meta: availability.meta,
        language,
        t,
      })
    );
    reason.id = reasonId;
    // The design system's aria-disabled control stays focusable and clickable:
    // pressing it moves focus to the sentence that says why.
    reason.tabIndex = -1;
    reason.setAttribute('role', 'note');
    control.addEventListener('click', () => reason.focus());
    nodes.push(reason);
  }

  return nodes;
}
