// @ts-check
/**
 * The range a dragged activity edge would produce.
 *
 * Pure, in the same day-relative minutes as every other range in the domain:
 * the pointer drag only supplies a proposed minute, and the same rules as the
 * form decide what it snaps to and where it stops. Overlap, the last day and
 * duplicates still go through `validateActivity`; this only keeps the dragged
 * edge on the study grid and inside one activity's own limits.
 */
import { MAX_DURATION_MINUTES, MINUTES_PER_DAY, STEP_MINUTES, clampMinutes, snapMinutes } from './time.js';

/** @typedef {{ startMinutes: number, endMinutes: number }} Range */

/**
 * @param {{
 *   startMinutes: number,
 *   endMinutes: number,
 *   edge: 'start' | 'end',
 *   proposedMinutes: number,
 *   step?: number,
 *   minDurationMinutes?: number,
 * }} input
 * @returns {Range}
 */
export function resizeEdgeRange({
  startMinutes,
  endMinutes,
  edge,
  proposedMinutes,
  step = STEP_MINUTES,
  minDurationMinutes = step,
}) {
  const snapped = snapMinutes(proposedMinutes, { step });

  if (edge === 'start') {
    // Keep the activity at least the study minimum long, inside the day, and
    // no longer than one day (validation refuses a longer activity).
    const minStart = Math.max(0, endMinutes - MAX_DURATION_MINUTES);
    const maxStart = Math.min(endMinutes - minDurationMinutes, MINUTES_PER_DAY - step);
    return { startMinutes: clampMinutes(snapped, minStart, maxStart), endMinutes };
  }

  const minEnd = startMinutes + minDurationMinutes;
  const maxEnd = startMinutes + MAX_DURATION_MINUTES;
  return { startMinutes, endMinutes: clampMinutes(snapped, minEnd, maxEnd) };
}
