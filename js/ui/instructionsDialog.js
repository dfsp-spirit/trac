// @ts-check
/**
 * The instructions, again, without leaving the diary (issue #179).
 *
 * A read-only modal, not the instructions page: the page carries the completion
 * decision and a call to the server, while this one only shows the study's own
 * text. That is also why it is not an iframe - a second copy of the app would
 * boot with its own stage and its own API client to display one static text.
 *
 * The body renders the same Markdown as `views/instructions.js`, offset by two:
 * the dialog's own title is the `h2`, so a study's `#` becomes an `h3` and the
 * heading order stays valid.
 */
import { canShowInstructions, instructionsTexts } from '../domain/instructions.js';
import { el, icon } from './dom.js';
import { prose } from './page.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   root: HTMLElement,
 *   t: Translator,
 *   getSession: () => any,
 * }} deps
 */
export function createInstructionsDialog({ root, t, getSession }) {
  const dialog = el('dialog', 't-modal t-modal--centred');
  dialog.id = 'instructions-dialog';

  const head = el('div', 't-modal__head');
  const title = el('h2');
  title.id = 'instructions-title';
  const closeButton = el('button', 't-icon-btn');
  closeButton.type = 'button';
  closeButton.setAttribute('data-i18n-aria-label', 'diary.shell.close');
  closeButton.append(icon(['M6 6l12 12M18 6L6 18']));
  head.append(title, closeButton);

  const body = el('div', 't-modal__body');
  // Study texts can be taller than the dialog, so the body scrolls - and a
  // scroll container a keyboard cannot reach is not scrollable for everyone
  // (WCAG 2.1.1).
  body.tabIndex = 0;

  dialog.append(head, body);
  dialog.setAttribute('aria-labelledby', title.id);
  root.append(dialog);

  function close() {
    if (dialog.open) dialog.close();
  }

  closeButton.addEventListener('click', close);
  dialog.addEventListener('cancel', close);

  return {
    /** @returns {boolean} Whether the dialog opened. */
    open() {
      const session = getSession();
      if (!canShowInstructions(session)) return false;
      const texts = instructionsTexts(session);
      title.textContent = texts.title || t('diary.stage.instructionsTitle');
      const blocks = [];
      if (texts.intro) blocks.push(prose(texts.intro, { headingOffset: 2 }));
      if (texts.instructions) {
        blocks.push(prose(texts.instructions, { headingOffset: 2 }));
      }
      body.replaceChildren(...blocks);
      body.scrollTop = 0;
      if (!dialog.open) dialog.showModal();
      return true;
    },
    close,
    isOpen: () => dialog.open,
    destroy() {
      dialog.remove();
    },
  };
}
