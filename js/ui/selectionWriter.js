// @ts-check
/**
 * The bulk actions that write: delete the selection, copy or move it, change
 * what it is.
 *
 * Split from `ui/selection.js` so the mode keeps the selection set, the pointer
 * handling and the tray, and this file keeps the request/undo/toast bookkeeping.
 * Nothing here reads the store: the rows arrive from `chosen()` and every write
 * is a callback from the composition root.
 */
/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {(key: string, count: number) => string} CountTranslator */
/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */

/**
 * @param {{
 *   status: { busy: boolean, error: string },
 *   t: Translator,
 *   tCount: CountTranslator,
 *   toast: ReturnType<typeof import('./toast.js').createToast>,
 *   chosen: () => ApiActivity[],
 *   renderTray: () => void,
 *   exit: () => boolean,
 *   removeSelected: (activities: ApiActivity[]) => Promise<() => Promise<void>>,
 *   copyRequest: (activities: ApiActivity[], mode: 'copy' | 'move') => void,
 *   changeRequest: (activities: ApiActivity[]) => Promise<{ result: any, undo: () => Promise<any> } | null>,
 * }} deps
 */
export function createSelectionWriter({
  status,
  t,
  tCount,
  toast,
  chosen,
  renderTray,
  exit,
  removeSelected,
  copyRequest,
  changeRequest,
}) {
  async function remove() {
    if (status.busy) return;
    const activities = chosen();
    if (!activities.length) return;
    status.busy = true;
    status.error = '';
    renderTray();
    try {
      const undo = await removeSelected(activities);
      const count = activities.length;
      exit();
      toast.show(tCount('diary.selection.deleted', count), {
        label: t('diary.toast.undo'),
        run: undo,
      });
    } catch {
      status.busy = false;
      status.error = t('diary.selection.deleteFailed');
      renderTray();
    }
  }

  /** @param {'copy' | 'move'} mode */
  function copy(mode) {
    if (status.busy) return;
    const activities = chosen();
    if (activities.length) copyRequest(activities, mode);
  }

  /** @returns {Promise<void>} */
  async function change() {
    if (status.busy) return;
    const activities = chosen();
    if (!activities.length) return;
    status.busy = true;
    status.error = '';
    renderTray();
    try {
      const outcome = await changeRequest(activities);
      if (!outcome) return;
      const changed = outcome.result?.updated?.length || 0;
      const skipped = outcome.result?.skipped?.length || 0;
      // The mode stays on: changing the type of what you picked is often the
      // first half of the job ("now copy the rest of these").
      toast.show(
        skipped
          ? t('diary.selection.changedSome', { count: changed, skipped })
          : tCount('diary.selection.changed', changed),
        changed ? { label: t('diary.toast.undo'), run: outcome.undo } : undefined
      );
    } catch {
      status.error = t('diary.selection.changeFailed');
    } finally {
      status.busy = false;
      renderTray();
    }
  }

  return { remove, copy, change };
}
