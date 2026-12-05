// @ts-check
/**
 * The range a participant is configuring, drawn on the timeline itself.
 *
 * On a wide screen the form and the timeline sit side by side, and "where would
 * this land?" is answered better in place than in the form's mini strip. The
 * preview is a separate node on purpose: the timeline is only rebuilt when the
 * diary changes (`ui/diaryView.js`), so folding this range into that render
 * would rebuild the whole week on every committed change in the form.
 *
 * It is dashed and grey, never the activity colour, and hidden from assistive
 * tech: a glance, not a source - the form's own fields carry the same facts.
 */
import { MINUTES_PER_DAY, formatClock } from '../domain/time.js';
import { el } from './dom.js';

/**
 * @typedef {import('./pendingRange.js').PendingRange} PendingRange
 */

/**
 * @param {{ timelineHost: HTMLElement }} deps
 */
export function createTimelinePreview({ timelineHost }) {
  /** @type {PendingRange | null} */
  let pending = null;

  function remove() {
    for (const node of timelineHost.querySelectorAll('.t-event--pending')) node.remove();
  }

  /**
   * The range as one timeline block. A range that runs past midnight is drawn up
   * to it: the head of the entry is what is being placed, and the form says the
   * rest continues on the next day.
   *
   * @returns {HTMLElement | null} null when nothing of the range is on the day.
   */
  function build() {
    if (!pending) return null;
    const start = Math.min(Math.max(pending.startMinutes, 0), MINUTES_PER_DAY);
    const end = Math.min(pending.endMinutes, MINUTES_PER_DAY);
    const duration = end - start;
    if (duration <= 0) return null;

    const item = el('li', 't-event t-event--pending');
    item.style.cssText = `--start-min:${start};--dur-min:${duration}`;
    if (duration <= 45) item.classList.add('t-event--short');
    item.setAttribute('aria-hidden', 'true');

    // A div, not a button: there is nothing to click, and a control in the
    // timeline that opens nothing would be a trap for the keyboard.
    const card = el('div', 't-event__btn');
    const top = el('span', 't-event__top');
    top.append(el('span', 't-event__title', pending.name));
    const time = el('span', 't-event__time');
    time.textContent =
      `${formatClock(start, pending.dayStartMinutes)} – ` +
      `${formatClock(end, pending.dayStartMinutes)}`;
    card.append(top, time);
    item.append(card);
    return item;
  }

  /**
   * Redraw from `pending`. Rebuilding is cheaper than reconciling here, and it
   * cannot drift from the range the form is showing.
   */
  function sync() {
    remove();
    if (!pending) return;
    const track = timelineHost.querySelector(
      `.t-timeline-day[data-day-index="${pending.dayIndex}"] .t-timeline-track`
    );
    const node = build();
    if (track && node) track.append(node);
  }

  return {
    /** @param {PendingRange} next */
    show(next) {
      pending = next;
      sync();
    },

    /** The timeline was rebuilt under us: draw the same range again. */
    resync: sync,

    clear() {
      pending = null;
      remove();
    },
  };
}
