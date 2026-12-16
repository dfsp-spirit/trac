// @ts-check
/**
 * The contact entry point (issue #193): the menu item, the dialog it opens,
 * and whether the entry is offered at all. Split out of shellChrome.js the
 * same way feedbackEntry.js is, both for the size cap and because the
 * visibility rule belongs next to what it shows.
 */
import { hasContact } from '../domain/contact.js';
import { createContactDialog } from './contactDialog.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   root: HTMLElement,
 *   shell: { menuContact: HTMLElement | null, menuContactItem: HTMLElement | null },
 *   t: Translator,
 *   closeMenu: () => void,
 * }} deps
 */
export function createContactEntry({ root, shell, t, closeMenu }) {
  /** @type {any} */
  let session = null;

  const dialog = createContactDialog({
    root,
    t,
    getSession: () => session,
  });

  const onMenuClick = () => {
    closeMenu();
    dialog.open();
  };
  shell.menuContact?.addEventListener('click', onMenuClick);

  return {
    /** @param {any} studySession */
    apply(studySession) {
      session = studySession;
      const available = hasContact(studySession);
      if (shell.menuContactItem) shell.menuContactItem.hidden = !available;
      if (!available) dialog.close();
    },
    destroy() {
      shell.menuContact?.removeEventListener('click', onMenuClick);
      dialog.destroy();
    },
  };
}
