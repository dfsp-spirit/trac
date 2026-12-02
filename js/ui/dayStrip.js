// @ts-check
/**
 * The compact day strip: one row of pixels per lane of a day, light grey where
 * nothing is recorded and the study's own activity colour where something is.
 *
 * Written for the add-activity form - "where would this land, and what is
 * already there?" - but deliberately not tied to it. It takes records and a day
 * index and knows nothing about forms, so the day rail and the review page can
 * mount the same picture later by handing it their own activities.
 *
 * Resolution is the whole point. The form offers 288 px to a whole day on the
 * narrowest phone, so one 10-minute step is 2 px: segments are positioned as
 * percentages of the day rather than as 144 cells, which keeps a boundary exact
 * at any width and costs one node per activity instead of 144.
 *
 * Row count is dynamic: a day with two activities running in parallel gets two
 * rows, a day without gets one. The lanes are packed by the same rule the
 * timeline uses, so the strip and the diary never disagree about overlaps.
 *
 * The range being configured is packed with the stored activities, not drawn in
 * a row of its own: an edited entry whose partner stays on screen must appear in
 * the lane it occupies in the day, or the picture claims a third parallel
 * activity that does not exist.
 */
import { isColour } from '../domain/color.js';
import { assignLanes, segmentsForDay } from '../domain/geometry.js';
import { MINUTES_PER_DAY } from '../domain/time.js';
import { el } from './dom.js';

/** The synthetic record that carries the pending range into the lane packing. */
const PENDING_ID = '__pending-range__';

/**
 * @typedef {import('../domain/geometry.js').TimedRecord & { color?: string | null }} StripRecord
 */

/**
 * @param {{
 *   records: StripRecord[],
 *   dayIndex: number,
 *   pending?: { start: number, end: number } | null,
 *   maxRows?: number,
 * }} input `pending` is the range the participant is configuring right now. It
 *   takes the lane where it would land, so an edit shows the entry where the day
 *   actually has it. It keeps its own look - the breathing black bar - rather
 *   than an activity colour, which would claim a colour the study never defined.
 * @returns {HTMLElement}
 */
export function buildDayStrip({ records, dayIndex, pending = null, maxRows = Infinity }) {
  const pendingRange = clampToDayRange(pending);
  const all = [...(records || [])];
  if (pendingRange) {
    all.push({
      id: PENDING_ID,
      dayIndex,
      startMinutes: pendingRange.start,
      endMinutes: pendingRange.end,
    });
  }
  const segments = assignLanes(segmentsForDay(all, dayIndex));
  const lanes = segments.reduce((most, segment) => Math.max(most, segment.laneCount), 1);
  const rowCount = Math.max(1, Math.min(lanes, maxRows));

  const root = el('div', 't-daystrip');
  // A glance, not a source: every fact here is also on the page in words (the
  // surrounding entries, the duration line), and colour alone may not be the
  // only carrier of information (WCAG 1.4.1). So it stays out of the
  // accessibility tree and out of the tab order.
  root.setAttribute('aria-hidden', 'true');

  /** @type {HTMLElement[]} */
  const rows = [];
  for (let lane = 0; lane < rowCount; lane += 1) {
    const row = el('div', 't-daystrip__row');
    rows.push(row);
    root.append(row);
  }

  for (const segment of segments) {
    const row = rows[Math.min(segment.lane, rowCount - 1)];
    if (segment.record.id === PENDING_ID) {
      row.append(segmentNode(segment.start, segment.end, null, 't-daystrip__seg--pending'));
      continue;
    }
    // Geometry carries the record through untouched; only the colour is ours.
    const record = /** @type {StripRecord} */ (segment.record);
    row.append(segmentNode(segment.start, segment.end, record.color));
  }

  return root;
}

/**
 * The pending range clipped to this day. An entry that runs past midnight
 * belongs to the next day's strip, exactly as the timeline splits it.
 *
 * @param {{ start: number, end: number } | null | undefined} pending
 * @returns {{ start: number, end: number } | null} null when nothing of the
 *   range is visible on this day
 */
function clampToDayRange(pending) {
  if (!pending) return null;
  const start = clampMinute(pending.start);
  const end = clampMinute(pending.end);
  if (start === null || end === null || end <= start) return null;
  return { start, end };
}

/**
 * @param {number | undefined} minutes
 * @returns {number | null} null when the value is not a usable minute
 */
function clampMinute(minutes) {
  if (typeof minutes !== 'number' || !Number.isFinite(minutes)) return null;
  return Math.max(0, Math.min(MINUTES_PER_DAY, minutes));
}

/**
 * One coloured bar, positioned as a share of the day.
 *
 * @param {number} start
 * @param {number} end
 * @param {string | null | undefined} colour
 * @param {string} [modifier]
 * @returns {HTMLElement}
 */
function segmentNode(start, end, colour, modifier = '') {
  const node = el('span', `t-daystrip__seg${modifier ? ` ${modifier}` : ''}`);
  node.style.left = `${(start / MINUTES_PER_DAY) * 100}%`;
  node.style.width = `${((end - start) / MINUTES_PER_DAY) * 100}%`;
  // A study colour the browser cannot parse would leave the row looking like
  // "nothing recorded", so it falls back to the neutral bar instead.
  if (isColour(colour)) node.style.background = String(colour);
  return node;
}
