// @ts-check
/**
 * Optional desktop gesture: drag an activity block's upper or lower border to
 * change its start or end time. It is a shortcut, not a replacement: clicking a
 * block still opens the form and arrow keys still nudge the focused block, so
 * the drag can be refused or undone without trapping anyone. Handles are
 * rendered by `ui/timelineItems.js` and shown by CSS only on a desktop with a
 * fine pointer; `ui/dragResizeSave.js` validates and saves the result.
 */
import { toTimedActivity } from '../domain/diary.js';
import { resizeEdgeRange } from '../domain/resizeRange.js';
import { timingFor } from '../domain/timing.js';
import { MINUTES_PER_DAY } from '../domain/time.js';
import { paintResize, pointerMinute, restoreResize } from './dragResizePreview.js';
import { saveResizedRange } from './dragResizeSave.js';

/** @typedef {import('../domain/diary.js').ApiDiary} ApiDiary */
/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */
/** @typedef {import('../domain/geometry.js').TimedRecord} TimedRecord */

/**
 * @typedef {{
 *   pointerId: number,
 *   handle: HTMLElement,
 *   item: HTMLElement,
 *   track: HTMLElement,
 *   activity: ApiActivity,
 *   current: TimedRecord,
 *   dayIndex: number,
 *   isTail: boolean,
 *   edge: 'start' | 'end',
 *   dayStart: number,
 *   step: number,
 *   minDuration: number,
 *   grabOffset: number,
 *   original: { startMinutes: number, endMinutes: number },
 *   next: { startMinutes: number, endMinutes: number } | null,
 *   lastClientY: number,
 *   timeNode: HTMLElement | null,
 *   timeNodes: Node[] | null,
 *   startVar: string,
 *   durVar: string,
 *   raf: number,
 * }} DragState
 */

/**
 * @param {{
 *   timelineHost: HTMLElement,
 *   isWide: () => boolean,
 *   isLocked: () => boolean,
 *   getDiary: () => ApiDiary | null,
 *   onUpdate: (clientUuid: string, changes: Record<string, number>) => Promise<any>,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   toast: { show: (message: string) => void },
 *   signals?: { track: (name: string, props?: Record<string, any>) => void },
 * }} deps
 */
export function createDragResize({ timelineHost, isWide, isLocked, getDiary, onUpdate, t, toast, signals }) {
  /** @type {DragState | null} */
  let drag = null;
  let saving = false;
  let suppressClick = false;

  /** @param {DragState} state @param {number} clientY */
  function update(state, clientY) {
    if (!state.item.isConnected) return;
    const pointer = pointerMinute(state.track, clientY);
    const targetSegment = pointer - state.grabOffset;
    const proposed =
      state.edge === 'start'
        ? targetSegment
        : state.isTail
          ? MINUTES_PER_DAY + targetSegment
          : targetSegment;
    const next = resizeEdgeRange({
      startMinutes: state.original.startMinutes,
      endMinutes: state.original.endMinutes,
      edge: state.edge,
      proposedMinutes: proposed,
      step: state.step,
      minDurationMinutes: state.minDuration,
    });
    if (
      state.next &&
      state.next.startMinutes === next.startMinutes &&
      state.next.endMinutes === next.endMinutes
    ) {
      return;
    }
    state.next = next;
    paintResize(state, next);
  }

  /**
   * @param {DragState} state
   */
  function finish(state) {
    state.item.classList.remove('t-event--resizing');
    if (state.raf) cancelAnimationFrame(state.raf);
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    window.removeEventListener('pointercancel', onCancel);
    window.removeEventListener('keydown', onKeyDown, true);
    try {
      if (state.handle.hasPointerCapture(state.pointerId)) {
        state.handle.releasePointerCapture(state.pointerId);
      }
    } catch {
      // The capture can already be gone when the browser cancelled the pointer.
    }
    drag = null;
    // The click that follows a drag belongs to the gesture, not to the block.
    window.setTimeout(() => {
      suppressClick = false;
    }, 0);
  }

  /**
   * @param {DragState} state
   * @param {{ startMinutes: number, endMinutes: number }} next
   */
  async function commit(state, next) {
    const diary = getDiary();
    if (!diary) {
      restoreResize(state);
      return;
    }
    saving = true;
    try {
      const saved = await saveResizedRange({
        diary, activity: state.activity, current: state.current, next,
        dayStart: state.dayStart, step: state.step, minDuration: state.minDuration,
        onUpdate, t, toast, signals,
      });
      if (!saved) restoreResize(state);
    } finally {
      saving = false;
    }
  }

  /** @param {DragState} state */
  function cancel(state) {
    finish(state);
    restoreResize(state);
  }

  function autoScroll() {
    if (!drag) return;
    const margin = 48;
    const height = window.innerHeight;
    const y = drag.lastClientY;
    const delta =
      y < margin
        ? -Math.ceil((margin - y) / 4)
        : y > height - margin
          ? Math.ceil((y - (height - margin)) / 4)
          : 0;
    if (delta) {
      window.scrollBy(0, Math.max(-16, Math.min(16, delta)));
      update(drag, drag.lastClientY);
    }
    drag.raf = requestAnimationFrame(autoScroll);
  }

  /** @param {PointerEvent} event */
  function onMove(event) {
    if (!drag || event.pointerId !== drag.pointerId) return;
    event.preventDefault();
    drag.lastClientY = event.clientY;
    update(drag, event.clientY);
  }

  /** @param {PointerEvent} event */
  function onUp(event) {
    if (!drag || event.pointerId !== drag.pointerId) return;
    const state = drag;
    finish(state);
    const next = state.next;
    if (
      !next ||
      (next.startMinutes === state.original.startMinutes &&
        next.endMinutes === state.original.endMinutes)
    ) {
      restoreResize(state);
      return;
    }
    void commit(state, next);
  }

  /** @param {PointerEvent} event */
  function onCancel(event) {
    if (!drag || event.pointerId !== drag.pointerId) return;
    cancel(drag);
  }

  /** @param {KeyboardEvent} event */
  function onKeyDown(event) {
    if (!drag || event.key !== 'Escape') return;
    event.preventDefault();
    event.stopPropagation();
    cancel(drag);
  }

  /** @param {PointerEvent} event */
  function onPointerDown(event) {
    if (saving || isLocked() || !isWide()) return;
    if (event.button !== 0 || event.pointerType === 'touch') return;
    const target = event.target instanceof Element ? event.target.closest('.t-event__handle') : null;
    if (!(target instanceof HTMLElement)) return;
    const item = target.closest('.t-event');
    const track = target.closest('.t-timeline-track');
    const section = target.closest('.t-timeline-day');
    if (!(item instanceof HTMLElement) || !(track instanceof HTMLElement) || !(section instanceof HTMLElement)) {
      return;
    }
    const diary = getDiary();
    const uuid = target.dataset.resizeUuid || '';
    const activity = diary?.activities.find((entry) => entry.client_uuid === uuid);
    const dayIndex = Number(section.dataset.dayIndex);
    if (!diary || !activity || !Number.isInteger(dayIndex)) return;

    const dayStart = diary.study.day_start_minutes || 0;
    const current = toTimedActivity(activity, dayStart);
    const isTail = dayIndex !== current.dayIndex;
    const edge = target.dataset.resizeEdge === 'start' ? 'start' : 'end';
    const segmentBase =
      edge === 'start'
        ? isTail
          ? 0
          : current.startMinutes
        : isTail
          ? current.endMinutes - MINUTES_PER_DAY
          : current.endMinutes;
    const timing = timingFor(diary);
    const pointer = pointerMinute(track, event.clientY);
    const timeNode = item.querySelector('.t-event__time');

    drag = {
      pointerId: event.pointerId,
      handle: target,
      item,
      track,
      activity,
      current,
      dayIndex,
      isTail,
      edge,
      dayStart,
      step: timing.step,
      minDuration: timing.minDuration,
      grabOffset: pointer - segmentBase,
      original: { startMinutes: current.startMinutes, endMinutes: current.endMinutes },
      next: null,
      lastClientY: event.clientY,
      timeNode: timeNode instanceof HTMLElement ? timeNode : null,
      timeNodes: timeNode instanceof HTMLElement ? [...timeNode.childNodes] : null,
      startVar: item.style.getPropertyValue('--start-min'),
      durVar: item.style.getPropertyValue('--dur-min'),
      raf: 0,
    };
    item.classList.add('t-event--resizing');
    suppressClick = true;
    event.preventDefault();
    event.stopPropagation();
    try {
      target.setPointerCapture(event.pointerId);
    } catch {
      // Synthetic pointer events and older browsers may not support capture.
    }
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onCancel);
    window.addEventListener('keydown', onKeyDown, true);
    drag.raf = requestAnimationFrame(autoScroll);
  }

  /** @param {MouseEvent} event */
  function onClickCapture(event) {
    if (!suppressClick) return;
    suppressClick = false;
    event.preventDefault();
    event.stopPropagation();
  }

  timelineHost.addEventListener('pointerdown', onPointerDown);
  timelineHost.addEventListener('click', onClickCapture, true);

  return {
    destroy() {
      if (drag) cancel(drag);
      timelineHost.removeEventListener('pointerdown', onPointerDown);
      timelineHost.removeEventListener('click', onClickCapture, true);
    },
  };
}
