// @ts-check
/**
 * Selection mode on the timeline (desktop only).
 *
 * The mode, the set of selected `client_uuid`s and the tray are one component;
 * the blocks' own `aria-pressed` state and the per-day control are re-applied
 * after every timeline rebuild, because `ui/timeline.js` renders from the diary
 * and knows nothing about a transient selection.
 *
 * Everything that writes (delete, copy, move, change) arrives as a callback from
 * the composition root, so this file never imports `state/`.
 */
import { selectionActivities } from '../domain/selectionCopy.js';
import {
  pruneSelection,
  selectRange,
  selectSameActivity,
  toggleDay,
  toggleSelection,
} from '../domain/selectionSet.js';
import { createToast } from './toast.js';
import { createSelectionWriter } from './selectionWriter.js';
import { paintSelection } from './selectionPaint.js';
import { clickedActivityUuid, revealActivity, timelineOrder } from './selectionPointer.js';
import { renderSelectionTray } from './selectionTray.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {(key: string, count: number) => string} CountTranslator */
/** @typedef {import('../domain/diary.js').ApiDiary} ApiDiary */
/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */

/**
 * @param {{
 *   root: HTMLElement,
 *   timelineHost: HTMLElement,
 *   elements: {
 *     entry: HTMLElement | null,
 *     tray: HTMLElement | null,
 *     count: HTMLElement | null,
 *     clear: HTMLElement | null,
 *     hint: HTMLElement | null,
 *     empty: HTMLElement | null,
 *     chips: HTMLElement | null,
 *     error: HTMLElement | null,
 *     copy: HTMLButtonElement | null,
 *     move: HTMLButtonElement | null,
 *     change: HTMLButtonElement | null,
 *     delete: HTMLButtonElement | null,
 *     done: HTMLElement | null,
 *   },
 *   toastRegion: HTMLElement,
 *   t: Translator,
 *   tCount: CountTranslator,
 *   getDiary: () => ApiDiary | null,
 *   getLanguage: () => string,
 *   isWide: () => boolean,
 *   copyRequest: (activities: ApiActivity[], mode: 'copy' | 'move') => void,
 *   changeRequest: (activities: ApiActivity[]) => Promise<{ result: any, undo: () => Promise<any> } | null>,
 *   removeSelected: (activities: ApiActivity[]) => Promise<() => Promise<void>>,
 * }} deps
 */
export function createSelection({
  root,
  timelineHost,
  elements,
  toastRegion,
  t,
  tCount,
  getDiary,
  getLanguage,
  isWide,
  copyRequest,
  changeRequest,
  removeSelected,
}) {
  /** @type {Set<string>} */
  const selected = new Set();
  let active = false;
  const status = { busy: false, error: '' };
  /** @type {string | null} The last plain click, the other end of a shift range. */
  let anchor = null;

  const toast = createToast(toastRegion, {
    undo: () => t('diary.toast.undo'),
    dismiss: () => t('diary.toast.dismiss'),
  });

  /** @returns {ApiActivity[]} */
  function chosen() {
    const diary = getDiary();
    return diary ? selectionActivities(diary, selected) : [];
  }

  function renderTray() {
    const diary = getDiary();
    if (!elements.tray || !diary) return;
    renderSelectionTray({
      elements: {
        count: /** @type {HTMLElement} */ (elements.count),
        clear: /** @type {HTMLElement} */ (elements.clear),
        hint: /** @type {HTMLElement} */ (elements.hint),
        empty: /** @type {HTMLElement} */ (elements.empty),
        chips: /** @type {HTMLElement} */ (elements.chips),
        error: /** @type {HTMLElement} */ (elements.error),
        copy: /** @type {HTMLButtonElement} */ (elements.copy),
        move: /** @type {HTMLButtonElement} */ (elements.move),
        change: /** @type {HTMLButtonElement} */ (elements.change),
        remove: /** @type {HTMLButtonElement} */ (elements.delete),
      },
      activities: chosen(),
      all: diary.activities,
      days: diary.days,
      dayStart: diary.study.day_start_minutes || 0,
      language: getLanguage(),
      t,
      tCount,
      busy: status.busy,
      error: status.error,
      onReveal: (uuid) => revealActivity(timelineHost, uuid),
      onRemove: (uuid) => {
        selected.delete(uuid);
        paint();
        const next = elements.chips?.querySelector('.t-selection__remove');
        (next instanceof HTMLElement ? next : elements.tray)?.focus();
      },
      onSelectMore: selectMore,
    });
  }

  function paint() {
    root.dataset.selecting = active ? 'true' : 'false';
    if (elements.tray) elements.tray.hidden = !active;
    paintSelection(timelineHost, { selected, active, t, onSelectDay: selectDay });
    if (active) renderTray();
  }

  function enter() {
    const diary = getDiary();
    if (active || !isWide() || !diary || diary.study.submitted_at) return;
    if (!diary.activities.length) return;
    active = true;
    status.busy = false;
    status.error = '';
    selected.clear();
    anchor = null;
    paint();
    elements.tray?.focus();
  }

  /** @returns {boolean} Whether the mode was on. */
  function exit() {
    if (!active) return false;
    active = false;
    status.busy = false;
    status.error = '';
    selected.clear();
    anchor = null;
    paint();
    elements.entry?.focus();
    return true;
  }

  /** @param {string} uuid */
  function toggle(uuid) {
    if (!active || status.busy) return;
    toggleSelection(selected, uuid);
    anchor = uuid;
    status.error = '';
    paint();
  }

  /** @param {string[]} uuids The day's blocks, so the set matches what is shown. */
  function selectDay(uuids) {
    const diary = getDiary();
    if (!active || status.busy || !diary) return;
    const wanted = new Set(uuids);
    toggleDay(
      selected,
      diary.activities.filter((activity) => wanted.has(activity.client_uuid))
    );
    anchor = null;
    status.error = '';
    paint();
  }

  /** @param {string} uuid */
  function selectMore(uuid) {
    const diary = getDiary();
    if (!active || status.busy || !diary) return;
    selectSameActivity(selected, diary.activities, uuid);
    status.error = '';
    paint();
  }

  function clear() {
    if (status.busy) return;
    selected.clear();
    anchor = null;
    status.error = '';
    paint();
  }

  /** Re-apply the state after the timeline was rebuilt from the diary. */
  function sync() {
    const diary = getDiary();
    if (elements.entry) {
      elements.entry.hidden =
        !diary || Boolean(diary.study.submitted_at) || diary.activities.length === 0;
    }
    if (active) pruneSelection(selected, diary);
    if (active && diary?.study.submitted_at) {
      exit();
      return;
    }
    paint();
  }

  /** @param {MouseEvent} event @returns {boolean} Whether selection consumed the click. */
  function handleTimelineClick(event) {
    if (!active) return false;
    const uuid = clickedActivityUuid(event);
    if (!uuid) return true;
    if (event.shiftKey && anchor && !status.busy) {
      selectRange(selected, timelineOrder(timelineHost), anchor, uuid);
      status.error = '';
      paint();
      return true;
    }
    toggle(uuid);
    return true;
  }

  /** The copy dialog succeeded: leave the mode with the result in view. */
  function complete() {
    exit();
  }

  const writer = createSelectionWriter({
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
  });
  const onCopy = () => writer.copy('copy');
  const onMove = () => writer.copy('move');
  const onChange = () => void writer.change();
  const onDelete = () => void writer.remove();

  elements.entry?.addEventListener('click', enter);
  elements.copy?.addEventListener('click', onCopy);
  elements.move?.addEventListener('click', onMove);
  elements.change?.addEventListener('click', onChange);
  elements.delete?.addEventListener('click', onDelete);
  elements.clear?.addEventListener('click', clear);
  elements.done?.addEventListener('click', exit);

  return {
    enter,
    exit,
    clear,
    sync,
    handleTimelineClick,
    complete,
    /** @returns {boolean} */
    isActive: () => active,
    destroy() {
      elements.entry?.removeEventListener('click', enter);
      elements.copy?.removeEventListener('click', onCopy);
      elements.move?.removeEventListener('click', onMove);
      elements.change?.removeEventListener('click', onChange);
      elements.delete?.removeEventListener('click', onDelete);
      elements.clear?.removeEventListener('click', clear);
      elements.done?.removeEventListener('click', exit);
    },
  };
}
