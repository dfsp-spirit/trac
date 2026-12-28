// @ts-check
/**
 * The diary screen, wired: render the store into the timeline, move between
 * days, and connect the three things a participant taps on the screen itself
 * (the add button, a timeline gap, the submit button).
 *
 * Extracted from the composition root so that file stays a list of parts rather
 * than a list of parts plus their behaviour.
 */
import { copyableDays } from '../domain/dayCopy.js';
import { setDragResize } from './devicePreferences.js';
import { scrollToDay } from './timeline.js';

/**
 * @param {{
 *   store: { get: () => import('../state/store.js').DiaryState, set: (patch: any) => void },
 *   view: ReturnType<typeof import('./diaryView.js').createDiaryView>,
 *   panels: { sync: (locked: boolean) => void, openAt: (day: number, start: number, end: number) => void,
 *     openHere: (day: number, anchorMinutes: number) => void,
 *     openFromEvent: (event: Event) => void, escape: () => boolean, refresh: () => void,
 *     attachPreview: (preview: { show: (pending: any) => void, clear: () => void, resync: () => void }) => void },
 *   stageMachine: { incompatible: () => void, setLocked: (locked: boolean) => void },
 *   review: { entries: HTMLElement[], open: () => void },
 *   daysHost: HTMLElement,
 *   fab: HTMLElement,
 *   dialogHost: HTMLDialogElement | null,
 *   isLocked: () => boolean,
 *   copy: { open: (options?: { sourceDay?: number | null }) => void },
 *   copyDays: { button: HTMLElement | null, hint: HTMLElement | null },
 *   dragResizeToggle?: HTMLInputElement | null,
 *   selection: {
 *     sync: () => void,
 *     exit: () => boolean,
 *     handleTimelineClick: (event: MouseEvent) => boolean,
 *   },
 * }} deps `review.entries` is every control that opens the review (the top bar's
 *   button and, on desktop, its progress line). `copy` is the day-copy dialog;
 *   the entry points that live in this screen ("this day" in a heading, the
 *   button under the rail) only report which day they belong to, and the dialog
 *   explains when there is nothing to copy.
 */
export function createDiaryScreen({
  store,
  view,
  panels,
  stageMachine,
  review,
  daysHost,
  fab,
  dialogHost,
  isLocked,
  copy,
  copyDays,
  dragResizeToggle = null,
  selection,
}) {
  /** @param {number} dayIndex */
  function goToDay(dayIndex) {
    const day = store.get().diary?.days[dayIndex];
    store.set({ currentDay: dayIndex });
    if (day) scrollToDay(view.sections(), day.name);
  }

  /** @param {1 | -1} delta */
  function stepDay(delta) {
    const last = (store.get().diary?.days.length ?? 1) - 1;
    goToDay(Math.min(Math.max(store.get().currentDay + delta, 0), last));
  }

  /** @param {import('../state/store.js').DiaryState} state */
  function render(state) {
    const failure = /** @type {{ code?: string } | null} */ (state.error);
    if (failure?.code === 'multi_timeline') return stageMachine.incompatible();
    if (!state.diary) return;
    const locked = isLocked();
    stageMachine.setLocked(locked);
    const dragResize = state.dragResize === true;
    view.render({
      diary: state.diary,
      language: state.language,
      revision: state.revision,
      currentDay: state.currentDay,
      locked,
      catalogue: state.catalogue,
      shortcuts: state.shortcuts,
      dragResize,
      seeded: state.seededFromCopy === true,
    });
    if (dragResizeToggle) {
      dragResizeToggle.checked = dragResize;
      dragResizeToggle.disabled = locked;
    }
    panels.sync(locked);
    // The timeline keeps its DOM while the diary does not change, but a change
    // rebuilds it from scratch; the selection's rings, pressed state and day
    // counts have to be laid over the new blocks.
    selection.sync();
    const button = copyDays?.button ?? null;
    if (button) {
      const canCopy = !locked && copyableDays(state.diary).length > 0;
      if (canCopy) {
        button.removeAttribute('aria-disabled');
        button.removeAttribute('aria-describedby');
      } else {
        button.setAttribute('aria-disabled', 'true');
        if (copyDays.hint) button.setAttribute('aria-describedby', copyDays.hint.id);
      }
      if (copyDays.hint) copyDays.hint.hidden = canCopy;
    }
  }

  function addActivity() {
    if (isLocked()) return;
    // An anchor, not a range: "here" is where the participant is looking, and
    // the free-time rule turns it into a range that actually fits the day.
    const dayIndex = store.get().currentDay;
    panels.openHere(dayIndex, view.minutesAtTop(dayIndex));
  }

  function onEscape() {
    if (selection.exit()) return;
    if (panels.escape()) return;
    if (dialogHost?.open) dialogHost.close();
  }

  /** @param {MouseEvent} event */
  function onTimelineClick(event) {
    // While selecting, the whole timeline is the selection surface: no block
    // opens the editor, no gap opens the add form, no heading opens a copy.
    if (selection.handleTimelineClick(event)) return;
    const trigger =
      event.target instanceof Element ? event.target.closest('[data-copy-day]') : null;
    if (trigger) {
      // Even the inert button opens the dialog's guard, which explains why
      // instead of swallowing the tap.
      copy.open({ sourceDay: Number(trigger.getAttribute('data-copy-day')) });
      return;
    }
    panels.openFromEvent(event);
  }

  function onCopyDays() {
    copy.open();
  }

  function onDragResizeChange() {
    const enabled = Boolean(dragResizeToggle?.checked);
    setDragResize(enabled);
    store.set({ dragResize: enabled });
  }

  fab.addEventListener('click', addActivity);
  dragResizeToggle?.addEventListener('change', onDragResizeChange);
  for (const entry of review.entries) entry.addEventListener('click', review.open);
  daysHost.addEventListener('click', onTimelineClick);
  copyDays?.button?.addEventListener('click', onCopyDays);
  // The form draws the range it is holding into the timeline next to it; both
  // halves are here, so the two components never need to know about each other.
  panels.attachPreview(view.preview);

  return {
    render,
    goToDay,
    stepDay,
    addActivity,
    onEscape,
    destroy() {
      fab.removeEventListener('click', addActivity);
      dragResizeToggle?.removeEventListener('change', onDragResizeChange);
      for (const entry of review.entries) entry.removeEventListener('click', review.open);
      daysHost.removeEventListener('click', onTimelineClick);
      copyDays?.button?.removeEventListener('click', onCopyDays);
    },
  };
}
