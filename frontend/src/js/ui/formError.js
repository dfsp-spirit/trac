// @ts-check
/**
 * The form's error notice: one box at the end of the form, hidden until a save
 * is refused.
 *
 * A refusal has to be noticeable the *second* time as well. The participant
 * often presses the same button again without having read the box - on a phone
 * it sits below a tall "When?" fieldset, and the cause can be a field two
 * screens above - and re-setting the same strings is no change at all: no
 * repaint, no movement, no announcement. So every attempt
 *
 *  1. puts focus on the field that has to change (or the box, when the refusal
 *     is not about a field: the server said the study is paused, say),
 *  2. marks that field (`aria-invalid`, `t-field--invalid`), and
 *  3. restarts a short flash on the box (`ui/attention.js`).
 *
 * The complaint is withdrawn as soon as the field it names is edited: it was
 * true for the value that was submitted, and a stale one also makes the next
 * refusal invisible, because there is nothing left on screen to change.
 *
 * Which control a code points at is the form's business (`Fields`, resolved by
 * `fieldFor()`); this module owns only what happens to it.
 */
import { pulse } from './attention.js';
import { el } from './dom.js';

/**
 * @typedef {{
 *   text?: HTMLElement | null,
 *   choice?: HTMLElement | null,
 *   day?: HTMLElement | null,
 *   start?: HTMLElement | null,
 *   end?: HTMLElement | null,
 * }} Fields
 */

/** Ids must be unique per form; the panel remounts, so they are counted. */
let sequence = 0;

/**
 * The control(s) a refusal is about. A range complaint names both time fields:
 * the pair is wrong together, the participant may fix either end, and the
 * notice has to stay up while it is being fixed.
 *
 * @param {string | null | undefined} code
 * @param {Fields} fields
 * @returns {HTMLElement | Array<HTMLElement | null> | null}
 */
function fieldFor(code, fields) {
  switch (code) {
    case 'form.needsText':
      return fields.text || null;
    case 'form.chooseOption':
      return fields.choice || null;
    case 'day.out_of_range':
      return fields.day || null;
    case 'time.start_out_of_range':
      return fields.start || null;
    case 'time.invalid_format':
    case 'time.end_not_after_start':
    case 'time.too_long':
    case 'time.too_short':
    case 'time.not_on_step':
    case 'overlap.limit_reached':
    case 'activity.duplicate':
    case 'day.ends_at_midnight':
      return [fields.start || null, fields.end || null];
    default:
      // A server refusal ("study paused", "already submitted") belongs to no
      // field, so the notice itself takes focus and is read out.
      return null;
  }
}

/**
 * @param {Fields} [fields] The controls a refusal may point at.
 */
export function createFormError(fields = {}) {
  const id = `form-error-${++sequence}`;
  const element = el('div', 't-notice t-notice--attention');
  element.tabIndex = -1;
  element.hidden = true;
  // A live region, not decoration: a refusal that changes nothing visible must
  // still be announced. (It takes focus only when no field is named, and
  // `base.css` keeps focused non-controls ring-free.)
  element.setAttribute('role', 'alert');
  const body = el('div', 't-notice__body');
  const title = el('p', 't-notice__title');
  const text = el('p', null);
  text.id = id;
  body.append(title, text);
  element.append(body);

  /** @type {HTMLElement[]} */
  let marked = [];
  /**
   * What each marked field described before the complaint: the end time field
   * already points at the duration line, and a refusal must not take that away.
   * @type {Map<HTMLElement, string | null>}
   */
  const description = new Map();

  function unmark() {
    for (const control of marked) {
      control.removeAttribute('aria-invalid');
      const previous = description.get(control) ?? null;
      if (previous) control.setAttribute('aria-describedby', previous);
      else control.removeAttribute('aria-describedby');
      description.delete(control);
      control.closest('.t-field')?.classList.remove('t-field--invalid');
    }
    marked = [];
  }

  /**
   * @param {HTMLElement | Array<HTMLElement | null> | null} controls One field,
   *   or the pair a range complaint is about.
   */
  function mark(controls) {
    unmark();
    const list = Array.isArray(controls) ? controls : controls ? [controls] : [];
    marked = list.filter((control) => control !== null && control !== undefined);
    for (const control of marked) {
      control.setAttribute('aria-invalid', 'true');
      // The reason travels with the field, so a screen reader reads it there
      // instead of leaving it to be hunted for at the bottom of the form.
      const previous = control.getAttribute('aria-describedby');
      description.set(control, previous);
      control.setAttribute('aria-describedby', previous ? `${id} ${previous}` : id);
      control.closest('.t-field')?.classList.add('t-field--invalid');
    }
  }

  function hide() {
    element.hidden = true;
    element.classList.remove('is-pulsing');
    title.textContent = '';
    text.textContent = '';
    unmark();
  }

  return {
    element,
    /**
     * @param {string} heading
     * @param {string} message
     * @param {string | null} [code] The refusal's machine code.
     */
    show(heading, message, code = null) {
      // Cleared first: an alert announces a *change*, and the second press with
      // the same mistake assigns the same strings it already shows.
      title.textContent = '';
      text.textContent = '';
      element.hidden = false;
      title.textContent = heading;
      text.textContent = message;
      mark(fieldFor(code, fields));
      pulse(element);
      // The field, not the box: on a phone this scrolls the cause into view and
      // opens the keyboard, instead of leaving the participant at the foot of a
      // form whose top is the thing that has to change.
      const first = marked[0] || null;
      if (first) first.focus();
      else element.focus();
    },
    hide,
    /**
     * Retract the complaint when the field it named is edited. Not live
     * validation - nothing new is said here, an old sentence is taken back.
     *
     * @param {HTMLElement} container
     * @param {Array<HTMLElement | null>} [alsoClear] Controls whose change makes
     *   the complaint stale without being the field it names (the sub-activity
     *   select: a different row is a different question).
     */
    watch(container, alsoClear = []) {
      /** @param {Event} event */
      const withdraw = (event) => {
        const target = event.target;
        if (marked.length === 0 || !(target instanceof Node)) return;
        const otherRow = alsoClear.some(
          (control) => control !== null && (target === control || control.contains(target))
        );
        const hit =
          otherRow ||
          marked.some((control) => {
            const field = control.closest('.t-field');
            return target === control || Boolean(field && field.contains(target));
          });
        if (hit) hide();
      };
      container.addEventListener('input', withdraw);
      container.addEventListener('change', withdraw);
    },
  };
}
