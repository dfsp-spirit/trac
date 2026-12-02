// @ts-check
/**
 * The "at the same time" control in an activity form's footer.
 *
 * Two modes, because the same idea is offered at two moments:
 *
 *  - `edit`   - the ranges are already stored; the control is always shown when
 *    the study allows an overlap, and says which time is full otherwise.
 *  - `create` - nothing is stored yet; the control saves the entry first, so it
 *    is only offered when a sibling would actually fit beside it.
 *
 * A control that cannot do what it says is worse than none: the create mode
 * therefore hides itself instead of being disabled, while the edit mode can be
 * honest about the exact minute that is full.
 */
import { checkParallelForPending, checkParallelSibling } from '../domain/parallel.js';
import { button, el } from './dom.js';
import { parallelBlockedText } from './parallelText.js';

/**
 * @param {{
 *   mode?: 'edit' | 'create',
 *   activity?: import('../domain/diary.js').ApiActivity | null,
 *   range?: { dayIndex: number, startMinutes: number, endMinutes: number } | null,
 *   diary: import('../domain/diary.js').ApiDiary | null,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   language: string,
 *   onAdd: () => void,
 * }} input
 * @returns {HTMLElement[]} Empty when the study records no overlap, or when a
 *   not-yet-saved range leaves no free lane.
 */
export function createParallelNodes({
  mode = 'edit',
  activity = null,
  range = null,
  diary,
  t,
  language,
  onAdd,
}) {
  if (!diary) return [];
  if (mode === 'edit' && !activity) return [];
  if (mode === 'create' && !range) return [];

  const availability = mode === 'edit'
    ? checkParallelSibling(/** @type {import('../domain/diary.js').ApiActivity} */ (activity), diary)
    : checkParallelForPending(/** @type {{ dayIndex: number, startMinutes: number, endMinutes: number }} */ (range), diary);

  if (!availability.allowed) {
    // No overlap in this study at all: the concept does not apply.
    if (availability.reason === 'not_allowed') return [];
    // Not saved yet, so there is nothing to explain: the action simply does not
    // exist for this range.
    if (mode === 'create') return [];
  }

  const control = button(
    'secondary',
    t(mode === 'create' ? 'diary.panel.sameTimeSave' : 'diary.panel.sameTime'),
    () => {
      if (availability.allowed) onAdd();
    }
  );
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
        activity: /** @type {import('../domain/diary.js').ApiActivity} */ (activity),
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
