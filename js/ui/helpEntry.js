// @ts-check
/**
 * The app-help entry point: the menu item, the desktop topbar button, and the
 * dialog they share. Split out of shellChrome.js (same pattern as
 * feedbackEntry.js) so the shell stays under its size cap.
 */
import { canShowAppHelp } from '../domain/help.js';
import { createHelpDialog } from './helpDialog.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   root: HTMLElement,
 *   shell: {
 *     menuHelp: HTMLElement | null,
 *     menuHelpItem: HTMLElement | null,
 *     helpOpen: HTMLElement | null,
 *   },
 *   t: Translator,
 *   getLanguage: () => string,
 *   closeMenu: () => void,
 *   signals?: { track: (name: string, props?: Record<string, any>) => void, enabled?: boolean },
 * }} deps
 */
export function createHelpEntry({ root, shell, t, getLanguage, closeMenu, signals }) {
  /** @type {any} */
  let session = null;
  const dialog = createHelpDialog({
    root,
    t,
    getLanguage,
    getSession: () => session,
    signals,
  });

  /** @param {string} source */
  const trackHelp = (source) => signals?.track('help.opened', { source });
  const onMenuClick = () => {
    closeMenu();
    dialog.open();
    trackHelp('menu');
  };
  const onTopbarClick = () => {
    dialog.open();
    trackHelp('topbar');
  };
  shell.menuHelp?.addEventListener('click', onMenuClick);
  shell.helpOpen?.addEventListener('click', onTopbarClick);

  return {
    /** @param {any} studySession */
    apply(studySession) {
      session = studySession;
      const available = canShowAppHelp(studySession);
      if (shell.menuHelpItem) shell.menuHelpItem.hidden = !available;
      shell.helpOpen?.classList.toggle('is-available', available);
      if (!available) dialog.close();
    },
    destroy() {
      shell.menuHelp?.removeEventListener('click', onMenuClick);
      shell.helpOpen?.removeEventListener('click', onTopbarClick);
      dialog.destroy();
    },
  };
}
