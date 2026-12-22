// @ts-check
/**
 * The menu toggle for the rare typed time entry fallback.
 *
 * The setting lives on the device (`ui/devicePreferences.js`) and is read by
 * the activity form when it opens; normal participants never see it unless
 * they open the menu. Toggling closes the menu and confirms with a toast, so
 * the change is visible without adding a control to the form itself.
 */
import { getTypedTimeEntry, setTypedTimeEntry } from './devicePreferences.js';
import { createToast } from './toast.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   shell: {
 *     menuTypedTime: HTMLElement | null,
 *     menuTypedTimeItem: HTMLElement | null,
 *   },
 *   t: Translator,
 *   toastRegion: HTMLElement,
 *   closeMenu: () => void,
 * }} deps
 */
export function createTypedTimeEntry({ shell, t, toastRegion, closeMenu }) {
  const toast = createToast(toastRegion, {
    undo: () => t('diary.toast.undo'),
    dismiss: () => t('diary.toast.dismiss'),
  });

  const button = shell.menuTypedTime;
  const item = shell.menuTypedTimeItem;

  function paint() {
    const active = getTypedTimeEntry();
    button?.setAttribute('aria-pressed', active ? 'true' : 'false');
    const check = button?.querySelector('.t-drawer__item-check');
    if (check instanceof HTMLElement) check.hidden = !active;
  }

  const onClick = () => {
    const next = !getTypedTimeEntry();
    setTypedTimeEntry(next);
    paint();
    closeMenu();
    toast.show(next ? t('diary.toast.typedTimeOn') : t('diary.toast.typedTimeOff'));
  };
  button?.addEventListener('click', onClick);

  return {
    /** @param {any} studySession */
    apply(studySession) {
      if (item) item.hidden = studySession?.stage !== 'diary';
      paint();
    },
    destroy() {
      button?.removeEventListener('click', onClick);
    },
  };
}
