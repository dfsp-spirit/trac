// @ts-check
/**
 * Copying a selection, as one seam: the dialog plus what happens after the
 * server answered (the message, the undo, leaving selection mode).
 *
 * Same split as `ui/copyDay.js`: the dialog owns the markup and the rule
 * feedback, this file owns the consequences.
 */
import { dayLabelList } from '../domain/diary.js';
import { pulse } from './attention.js';
import { createSelectionCopyDialog } from './selectionCopyDialog.js';
import { createToast } from './toast.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {(key: string, count: number) => string} CountTranslator */

/**
 * @param {{
 *   root: HTMLElement,
 *   actions: {
 *     copySelected: (body: { client_uuids: string[], target_day_indexes: number[], move_sources?: boolean }) => Promise<any>,
 *     undoCopy: (result: any) => Promise<void>,
 *   } | null,
 *   t: Translator,
 *   tCount: CountTranslator,
 *   toastRegion: HTMLElement,
 *   getDiary: () => import('../domain/diary.js').ApiDiary | null,
 *   getLanguage: () => string,
 *   onCopied: () => void,
 * }} deps
 */
export function createSelectionCopy({
  root,
  actions,
  t,
  tCount,
  toastRegion,
  getDiary,
  getLanguage,
  onCopied,
}) {
  const toast = createToast(toastRegion, {
    undo: () => t('diary.toast.undo'),
    dismiss: () => t('diary.toast.dismiss'),
  });

  const dialog = createSelectionCopyDialog({
    root,
    t,
    tCount,
    getDiary,
    getLanguage,
    onCopy: async (body) => {
      if (!actions) throw new Error('no participant');
      return actions.copySelected(body);
    },
    onCopied: (result, { days, language, mode }) => {
      const copiedDays = (result?.results || [])
        .filter((/** @type {any} */ item) => item.status === 'copied')
        .map((/** @type {any} */ item) => Number(item.day_label_index));
      const skipped = (result?.results || []).reduce(
        (/** @type {number} */ sum, /** @type {any} */ item) =>
          sum + (Array.isArray(item.skips) ? item.skips.length : 0),
        0
      );

      const moved = mode === 'move';
      let message = t(moved ? 'diary.selection.moved' : 'diary.selection.copied', {
        days: dayLabelList(copiedDays, days, language),
      });
      if (skipped) {
        message += ` · ${tCount(
          moved ? 'diary.selection.moveSkippedToast' : 'diary.selection.copySkippedToast',
          skipped
        )}`;
      }

      // A single target is also a "look there" answer: the rail row flashes, so
      // the target is findable without moving the timeline or adding a second
      // action to the toast.
      if (copiedDays.length === 1) {
        const row = root.querySelector(
          `.t-rail__list [data-day-index="${copiedDays[0]}"]`
        );
        if (row instanceof HTMLElement) pulse(row);
      }

      onCopied();
      toast.show(message, {
        label: t('diary.toast.undo'),
        run: () => (actions ? actions.undoCopy(result) : Promise.resolve()),
      });
    },
  });

  return {
    /**
     * @param {import('../domain/diary.js').ApiActivity[]} activities
     * @param {'copy' | 'move'} mode
     */
    open: (activities, mode) => dialog.open({ activities, mode }),
    destroy: () => dialog.destroy(),
  };
}
