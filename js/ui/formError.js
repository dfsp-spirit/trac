// @ts-check
/**
 * The form's error notice: one box at the end of the form, hidden until a save
 * is refused.
 *
 * It is focusable and takes focus when it appears, so the message is announced
 * and the participant is not left guessing which field was wrong.
 */
import { el } from './dom.js';

export function createFormError() {
  const element = el('div', 't-notice t-notice--attention');
  element.tabIndex = -1;
  element.hidden = true;
  const body = el('div', 't-notice__body');
  const title = el('p', 't-notice__title');
  const text = el('p');
  body.append(title, text);
  element.append(body);

  return {
    element,
    /** @param {string} heading @param {string} message */
    show(heading, message) {
      title.textContent = heading;
      text.textContent = message;
      element.hidden = false;
      element.focus();
    },
  };
}
