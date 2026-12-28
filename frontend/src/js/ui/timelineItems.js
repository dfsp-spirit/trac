// @ts-check
/**
 * The two things the timeline draws into a day: one activity block and one gap.
 *
 * Split from `ui/timeline.js` so the day rendering keeps its own file, and so the
 * block's optional "parallel" chip sits next to the block it belongs to.
 */
import { isColour, readableInk } from '../domain/color.js';
import { formatClock } from '../domain/time.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/** Blocks at or below this many minutes share one line with their time. */
const SHORT_EVENT_MINUTES = 45;

/** Blocks at least this long have room for a hint inside them. */
const HINT_MINUTES = 60;

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string | null} [className]
 * @param {string | null} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/**
 * @param {import('../domain/diary.js').ApiActivity} activity
 * @param {import('../domain/geometry.js').DaySegment} segment
 * @param {number} dayStart
 * @param {Translator} t
 * @param {((code: number | string, key: string) => string | null) | null} [frequencyLabel]
 * @param {boolean} [canAddParallel] Whether another activity would fit beside
 *   this one (desktop only; the chip is hidden below 1200px in CSS).
 * @param {boolean} [showParallelHint] Whether to explain the chip on hover; off
 *   once the diary already contains a parallel entry.
 * @param {boolean} [showNudgeHint] Whether the block explains its arrow keys on
 *   hover (desktop only, and only where there is room for the words).
 * @param {boolean} [showResizeGrips] Whether the block carries its two draggable
 *   edge handles (desktop, fine pointer, and only when the participant opted
 *   in). A continued edge has no handle: its real start/end lies on the other
 *   day, so dragging the clipped border would change the wrong thing.
 * @returns {HTMLElement}
 */
export function renderEvent(activity, segment, dayStart, t, frequencyLabel = null, canAddParallel = false, showParallelHint = false, showNudgeHint = false, showResizeGrips = false) {
  const start = segment.start;
  const end = segment.end;
  const duration = end - start;
  const continuesAfter = segment.continuesAfter;
  const continuesBefore = segment.continuesBefore;

  const item = el('li', 't-event');
  const oneLine = duration <= SHORT_EVENT_MINUTES;
  if (oneLine) item.classList.add('t-event--short');
  if (continuesAfter) item.classList.add('t-event--cont-after');
  if (continuesBefore) item.classList.add('t-event--cont-before');
  let vars = `--start-min:${start};--dur-min:${duration}`;
  if (segment.laneCount > 1) {
    vars += `;--lane:${segment.lane};--lanes:${segment.laneCount}`;
    if (duration <= 45) item.classList.add('t-event--narrow');
  }
  item.style.cssText = vars;

  const button = el('button', 't-event__btn');
  button.type = 'button';
  button.dataset.uuid = activity.client_uuid;

  const top = el('span', 't-event__top');
  // The selection mode's indicator, in the title row so it never fights the
  // parallel chip in the corner or the time on a one-line block. Hidden unless
  // the app is in selection mode (selection.css).
  const selectMark = el('span', 't-select-mark');
  selectMark.setAttribute('aria-hidden', 'true');
  top.append(selectMark);
  if (isColour(activity.color)) {
    item.style.setProperty('--event-fill', String(activity.color));
    item.style.setProperty('--event-ink', readableInk(activity.color));
    const swatch = el('span', 't-pat t-pat--sm');
    swatch.style.background = String(activity.color);
    swatch.style.borderColor = String(activity.color);
    swatch.setAttribute('aria-hidden', 'true');
    top.append(swatch);
  }
  top.append(el('span', 't-event__title', activity.activity_name));

  const range = `${formatClock(start, dayStart)} – ${formatClock(end, dayStart)}`;
  const time = el('span', 't-event__time');
  if (continuesBefore) {
    const arrow = el('span', null, '↑ ');
    arrow.setAttribute('aria-hidden', 'true');
    time.append(arrow);
  }
  time.append(range);
  if (continuesAfter) {
    time.append(' ');
    const nextDay = el('span', null, '↓');
    nextDay.setAttribute('aria-hidden', 'true');
    time.append(nextDay, el('span', 't-vh', t('diary.timeline.continuesNextDay')));
  }
  // The frequency the participant chose has to be readable after the save: it is
  // the only way to check that a hobby really repeats every second week. The
  // words come from the catalogue (per language), so an unknown key or a
  // catalogue that has not loaded yet simply leaves them out.
  const frequencyText =
    activity.frequency_key && frequencyLabel
      ? frequencyLabel(activity.activity_code, activity.frequency_key)
      : null;
  if (frequencyText) {
    // The dot is punctuation between two facts, not something to read out.
    const separator = el('span', null, ' · ');
    separator.setAttribute('aria-hidden', 'true');
    time.append(separator, el('span', 't-event__freq', frequencyText));
  }

  button.append(top, time);
  // No `aria-label`: the name comes from the content - the activity, its time
  // range, and the "continues next day" sentence that is already in the
  // visually hidden span above. A hand-written label would have to reproduce
  // every one of those in the visible order, and the moment it does not (a comma
  // where the layout has a line break) it breaks WCAG 2.5.3 instead of helping.
  item.append(button);
  // Sibling of the entry button, not a child of it: a button inside a button is
  // not a document, and the two actions must stay separately focusable.
  if (showResizeGrips) {
    if (!continuesBefore) item.append(resizeHandle(activity.client_uuid, 'start'));
    if (!continuesAfter) item.append(resizeHandle(activity.client_uuid, 'end'));
  }
  //
  // Only on two-line blocks. A one-line row puts its time where the chip would
  // sit, so hovering it would hide the time behind the chip; those entries are
  // one tap from the same action in their edit footer.
  const chipShown = canAddParallel && !oneLine;
  if (chipShown) {
    const chip = el('button', 't-parallel-chip', t('diary.timeline.parallelChip'));
    chip.type = 'button';
    chip.dataset.parallelFor = activity.client_uuid;
    chip.setAttribute(
      'aria-label',
      t('diary.timeline.parallelChipLabel', { name: activity.activity_name })
    );
    item.append(chip);
  }
  // One dark box per block, one line per thing worth teaching: the two actions
  // live on the same block, so two tooltips would fight for the same corner.
  // The keyboard path - arrows move, Shift+arrows change the end - is otherwise
  // only named in the shortcut list, and a short entry has no room for it.
  // It is tied to focus (see the stylesheet): a hovered block answers no keys,
  // and an empty box on hover would read like another thing to click.
  const explainsChip = chipShown && showParallelHint;
  const explainsKeys = showNudgeHint && duration >= HINT_MINUTES;
  if (explainsChip || explainsKeys) {
    const hint = el('span', 't-event-hint');
    if (chipShown) hint.classList.add('t-event-hint--under-chip');
    if (!explainsChip) hint.classList.add('t-event-hint--keys-only');
    hint.setAttribute('aria-hidden', 'true');
    if (explainsChip) {
      hint.append(el('span', 't-event-hint__line', t('diary.timeline.parallelChipHint')));
    }
    if (explainsKeys) {
      hint.append(el('span', 't-event-hint__line t-event-hint__keys', t('diary.timeline.nudgeHint')));
    }
    item.append(hint);
  }
  return item;
}

/**
 * A drag handle riding on one border of an activity block.
 *
 * Decoration and a pointer affordance only: it is not focusable and is hidden
 * from assistive tech, because the same change is reachable from the form and
 * from the keyboard's arrow keys. `ui/dragResize.js` owns the gesture.
 *
 * @param {string} uuid
 * @param {'start' | 'end'} edge
 * @returns {HTMLElement}
 */
function resizeHandle(uuid, edge) {
  const handle = el('span', `t-event__handle t-event__handle--${edge}`);
  handle.setAttribute('aria-hidden', 'true');
  handle.dataset.resizeUuid = uuid;
  handle.dataset.resizeEdge = edge;
  return handle;
}

/**
 * @param {number} start
 * @param {number} end
 * @param {number} dayIndex
 * @param {number} dayStart
 * @param {Translator} t
 * @returns {HTMLElement}
 */
export function renderGap(start, end, dayIndex, dayStart, t) {
  const item = el('li', 't-gap');
  item.style.cssText = `--start-min:${start};--dur-min:${end - start}`;

  const button = el('button', 't-gap__btn');
  button.type = 'button';
  button.dataset.day = String(dayIndex);
  button.dataset.start = String(start);
  button.dataset.end = String(end);
  button.append(
    t('diary.timeline.gap', {
      start: formatClock(start, dayStart),
      end: formatClock(end, dayStart),
    })
  );
  item.append(button);
  return item;
}
