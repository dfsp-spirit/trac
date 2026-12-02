// @ts-check
/**
 * The footer of the activity form: save, save-and-add-another, the add-parallel
 * control, and delete.
 *
 * The parallel control gets a host of its own because it is re-decided on every
 * committed time change while a new entry is being placed, while the other
 * buttons stay where they are.
 */
import { el } from './dom.js';
import { createParallelNodes } from './parallelAction.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   foot: HTMLElement,
 *   t: Translator,
 *   language: string,
 *   getDiary: () => import('../domain/diary.js').ApiDiary,
 *   getEditing: () => import('../domain/diary.js').ApiActivity | null,
 *   getSelection: () => { dayIndex: number, startMinutes: number, endMinutes: number } | null,
 *   onSubmit: (then: 'close' | 'another' | 'parallel') => void,
 *   onAddParallel: (activity: import('../domain/diary.js').ApiActivity) => void,
 *   onDelete: (activity: import('../domain/diary.js').ApiActivity) => Promise<void>,
 *   onDone: (intent?: 'close' | 'another' | 'deleted' | 'parallel', detail?: { activity: import('../domain/diary.js').ApiActivity }) => void,
 * }} deps
 */
export function createFormFooter({
  foot,
  t,
  language,
  getDiary,
  getEditing,
  getSelection,
  onSubmit,
  onAddParallel,
  onDelete,
  onDone,
}) {
  /** @type {HTMLElement | null} */
  let parallelHost = null;

  /** @param {import('../domain/diary.js').ApiActivity | null} activity */
  function render(activity) {
    foot.replaceChildren();

    const primary = el(
      'button',
      't-btn t-btn--primary t-btn--block',
      activity ? t('diary.panel.saveChanges') : t('diary.panel.addToTimeline')
    );
    primary.type = 'button';
    primary.addEventListener('click', () => onSubmit('close'));

    // Only the dialog host needs this: a phone cannot tap the next gap while the
    // panel covers the timeline. The docked column stays open and keeps the gaps
    // in view, so the button is hidden there (panel.css, D29).
    const secondary = el(
      'button',
      't-btn t-btn--secondary t-btn--block',
      t('diary.panel.addAnother')
    );
    secondary.type = 'button';
    secondary.dataset.slot = 'save-another';
    secondary.addEventListener('click', () => onSubmit('another'));
    if (activity) secondary.hidden = true;

    foot.append(primary, secondary, el('div', 't-parallel'));
    parallelHost = /** @type {HTMLElement} */ (foot.lastElementChild);

    if (activity) {
      const remove = el('button', 't-btn t-btn--ghost t-btn--block', t('diary.panel.delete'));
      remove.type = 'button';
      remove.addEventListener('click', async () => {
        await onDelete(activity);
        onDone('deleted');
      });
      foot.append(remove);
    }
  }

  /**
   * Editing: the stored range decides, so this is rendered once. Creating: the
   * range in the fields decides, so it is re-rendered on every committed change
   * and disappears while no sibling could fit.
   */
  function refreshParallel() {
    if (!parallelHost) return;
    const editing = getEditing();
    const nodes = createParallelNodes({
      mode: editing ? 'edit' : 'create',
      activity: editing,
      range: editing ? null : getSelection(),
      diary: getDiary(),
      t,
      language,
      onAdd: () => {
        if (editing) onAddParallel(editing);
        else onSubmit('parallel');
      },
    });
    parallelHost.replaceChildren(...nodes);
    parallelHost.hidden = nodes.length === 0;
  }

  return { render, refreshParallel };
}
