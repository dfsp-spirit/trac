// @ts-check
/**
 * The foot of the review's first step (D32): the submit button, the sentence
 * under it, and the acknowledgement that a diary filled from a sibling's copy
 * has to carry before it can be sent.
 *
 * The modal owns the week it shows; this owns what the foot does with it, so
 * the dialog does not grow a second state machine around one checkbox.
 */
import { el } from './dom.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   t: Translator,
 *   onConfirm: () => void,
 *   onBlocked: () => void,
 * }} deps `onConfirm` runs when the week may go to the confirmation step;
 *   `onBlocked` when days are still open (pressing the button then explains
 *   what is missing instead of doing nothing).
 */
export function createReviewFoot({ t, onConfirm, onBlocked }) {
  const submit = el('button', 't-btn t-btn--block t-btn--secondary');
  submit.type = 'button';

  const hint = el('p', 't-hint');

  const ack = el('label', 't-review__ack');
  const box = el('input');
  box.type = 'checkbox';
  const ackText = el('span');
  ack.append(box, ackText);

  let ready = false;
  let gated = false;

  /** Whether the acknowledgement is the one thing holding the submit back. */
  const locked = () => gated && !box.checked;

  function paint() {
    // Painted, not set at construction: the foot is built while the translator
    // is still empty, so a label set there would stay a raw key forever.
    submit.textContent = t('diary.review.submit');
    submit.disabled = locked();
    submit.classList.toggle('t-btn--primary', ready && !locked());
    submit.classList.toggle('t-btn--secondary', !(ready && !locked()));
    hint.textContent = locked()
      ? t('diary.review.adaptHint')
      : ready
        ? t('diary.review.hint')
        : t('diary.review.hintOpen');
  }

  box.addEventListener('change', paint);
  submit.addEventListener('click', () => {
    if (ready) onConfirm();
    else onBlocked();
  });

  return {
    /**
     * @param {{ ready: boolean, seeded: boolean, subjectName: string }} state
     *   `ready` is the week's own completeness; `seeded` and `subjectName` say
     *   whether the diary was copied from a sibling and can name that child.
     * @returns {HTMLElement[]} the nodes for the foot, in order.
     */
    render({ ready: isReady, seeded, subjectName }) {
      ready = isReady;
      gated = seeded && ready && Boolean(subjectName);
      ackText.textContent = gated
        ? t('diary.review.adaptAck', { name: subjectName })
        : '';
      paint();
      return gated ? [ack, submit, hint] : [submit, hint];
    },

    /** A newly opened review starts unacknowledged. */
    reset() {
      box.checked = false;
    },

    /** Where focus belongs: the gate when there is one, else the action. */
    focusTarget: () => (gated ? box : submit),
  };
}
