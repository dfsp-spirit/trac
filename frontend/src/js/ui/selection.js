// @ts-check
/**
 * Selection mode on the timeline (desktop only).
 *
 * The mode, the set of selected `client_uuid`s and the tray are one component;
 * the blocks' own `aria-pressed` state and the per-day counts are re-applied
 * after every timeline rebuild, because `ui/timeline.js` renders from the diary
 * and knows nothing about a transient selection.
 *
 * Everything that writes (delete, copy) arrives as a callback from the
 * composition root, so this file never imports `state/`.
 */
import { selectionActivities } from '../domain/selectionCopy.js';
import { createToast } from './toast.js';
import { renderSelectionTray } from './selectionTray.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {(key: string, count: number) => string} CountTranslator */
/** @typedef {import('../domain/diary.js').ApiDiary} ApiDiary */
/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */

/**
 * @param {HTMLElement} host
 * @param {Set<string>} selected
 * @param {boolean} active
 * @param {Translator} t
 * @param {CountTranslator} tCount
 */
function paintTimeline(host, selected, active, t, tCount) {
  for (const button of host.querySelectorAll('.t-event__btn')) {
    if (!(button instanceof HTMLElement)) continue;
    const uuid = button.dataset.uuid || '';
    const isSelected = selected.has(uuid);
    button.closest('.t-event')?.classList.toggle('t-event--selected', active && isSelected);
    if (active) button.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
    else button.removeAttribute('aria-pressed');
  }

  for (const section of host.querySelectorAll('.t-timeline-day')) {
    const head = section.querySelector('.t-timeline-day__head');
    if (!(head instanceof HTMLElement)) continue;
    const count = [...section.querySelectorAll('.t-event__btn')].filter(
      (button) => button instanceof HTMLElement && selected.has(button.dataset.uuid || '')
    ).length;
    let badge = head.querySelector('.t-timeline-day__selected');
    if (!active || count === 0) {
      badge?.remove();
      continue;
    }
    if (!(badge instanceof HTMLElement)) {
      badge = document.createElement('span');
      badge.className = 't-timeline-day__selected';
      const copyButton = head.querySelector('.t-timeline-day__copy');
      head.insertBefore(badge, copyButton);
    }
    badge.textContent = tCount('diary.selection.count', count);
  }
}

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
 *     delete: HTMLButtonElement | null,
 *     done: HTMLElement | null,
 *   },
 *   toastRegion: HTMLElement,
 *   t: Translator,
 *   tCount: CountTranslator,
 *   getDiary: () => ApiDiary | null,
 *   getLanguage: () => string,
 *   isWide: () => boolean,
 *   copyRequest: (activities: ApiActivity[]) => void,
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
  removeSelected,
}) {
  /** @type {Set<string>} */
  const selected = new Set();
  let active = false;
  let busy = false;
  let error = '';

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
    const activities = chosen();
    renderSelectionTray({
      elements: {
        count: /** @type {HTMLElement} */ (elements.count),
        clear: /** @type {HTMLElement} */ (elements.clear),
        hint: /** @type {HTMLElement} */ (elements.hint),
        empty: /** @type {HTMLElement} */ (elements.empty),
        chips: /** @type {HTMLElement} */ (elements.chips),
        error: /** @type {HTMLElement} */ (elements.error),
        copy: /** @type {HTMLButtonElement} */ (elements.copy),
        remove: /** @type {HTMLButtonElement} */ (elements.delete),
      },
      activities,
      days: diary.days,
      dayStart: diary.study.day_start_minutes || 0,
      language: getLanguage(),
      t,
      tCount,
      busy,
      error,
      onReveal: reveal,
      onRemove: (uuid) => {
        selected.delete(uuid);
        paint();
        const next = elements.chips?.querySelector('.t-selection__remove');
        (next instanceof HTMLElement ? next : elements.tray)?.focus();
      },
    });
  }

  function paint() {
    root.dataset.selecting = active ? 'true' : 'false';
    if (elements.tray) elements.tray.hidden = !active;
    paintTimeline(timelineHost, selected, active, t, tCount);
    if (active) renderTray();
  }

  /** @param {string} uuid */
  function reveal(uuid) {
    const button = timelineHost.querySelector(
      `.t-event__btn[data-uuid="${CSS.escape(uuid)}"]`
    );
    const item = button?.closest('.t-event');
    if (!(item instanceof HTMLElement)) return;
    item.scrollIntoView({ behavior: 'smooth', block: 'center' });
    item.classList.add('t-event--flash');
    setTimeout(() => item.classList.remove('t-event--flash'), 1200);
  }

  function enter() {
    const diary = getDiary();
    if (active || !isWide() || !diary || diary.study.submitted_at) return;
    if (!diary.activities.length) return;
    active = true;
    busy = false;
    error = '';
    selected.clear();
    paint();
    elements.tray?.focus();
  }

  /** @returns {boolean} Whether the mode was on. */
  function exit() {
    if (!active) return false;
    active = false;
    busy = false;
    error = '';
    selected.clear();
    paint();
    elements.entry?.focus();
    return true;
  }

  /** @param {string} uuid */
  function toggle(uuid) {
    if (!active || busy) return;
    if (selected.has(uuid)) selected.delete(uuid);
    else selected.add(uuid);
    error = '';
    paint();
  }

  function clear() {
    if (busy) return;
    selected.clear();
    error = '';
    paint();
  }

  /** Re-apply the state after the timeline was rebuilt from the diary. */
  function sync() {
    const diary = getDiary();
    if (elements.entry) {
      elements.entry.hidden =
        !diary || Boolean(diary.study.submitted_at) || diary.activities.length === 0;
    }
    if (active && diary) {
      const known = new Set(diary.activities.map((activity) => activity.client_uuid));
      for (const uuid of [...selected]) if (!known.has(uuid)) selected.delete(uuid);
      if (diary.study.submitted_at) {
        exit();
        return;
      }
    }
    paint();
  }

  /** @param {Event} event @returns {boolean} Whether selection consumed the click. */
  function handleTimelineClick(event) {
    if (!active) return false;
    const target = event.target;
    const button =
      target instanceof Element ? target.closest('.t-event__btn') : null;
    const uuid = button instanceof HTMLElement ? button.dataset.uuid : null;
    if (uuid) toggle(uuid);
    return true;
  }

  async function remove() {
    if (!active || busy) return;
    const activities = chosen();
    if (!activities.length) return;
    busy = true;
    error = '';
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
      busy = false;
      error = t('diary.selection.deleteFailed');
      renderTray();
    }
  }

  function copy() {
    if (!active || busy) return;
    const activities = chosen();
    if (activities.length) copyRequest(activities);
  }

  /** The copy dialog succeeded: leave the mode with the result in view. */
  function complete() {
    exit();
  }

  const onCopy = () => copy();
  const onDelete = () => void remove();

  elements.entry?.addEventListener('click', enter);
  elements.copy?.addEventListener('click', onCopy);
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
      elements.delete?.removeEventListener('click', onDelete);
      elements.clear?.removeEventListener('click', clear);
      elements.done?.removeEventListener('click', exit);
    },
  };
}
