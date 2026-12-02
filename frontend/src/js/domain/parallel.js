// @ts-check
/**
 * Whether another activity can be recorded at the same time as a range.
 *
 * Two questions, one rule:
 *
 *  - an activity that is already stored (`checkParallelSibling`),
 *  - a range about to be saved (`checkParallelForPending`), where the source
 *    itself becomes one of the activities sharing the time.
 *
 * Both wrap the same `overlapViolation` the form uses, so the action and the
 * save path cannot disagree. A sibling always shares the range with its source,
 * which is exactly what the validator counts.
 */
import { layoutForDay, toTimedActivity } from './diary.js';
import { timingFor } from './timing.js';
import { overlapViolation } from './validation.js';

/**
 * @typedef {{ allowed: true }
 *   | { allowed: false, reason: 'not_allowed' }
 *   | { allowed: false, reason: 'full', meta: Record<string, unknown> }} ParallelSiblingResult
 * @typedef {{ dayIndex: number, startMinutes: number, endMinutes: number }} DayRange
 * @typedef {import('./diary.js').ApiActivity} ApiActivity
 * @typedef {{ id: string, dayIndex: number, startMinutes: number, endMinutes: number, activityCode: string | number }} CodedRange
 */

/**
 * @param {{
 *   range: DayRange,
 *   existing: CodedRange[],
 *   diary: import('./diary.js').ApiDiary,
 *   maxOverlap: number,
 * }} input Day-relative minutes, the axis `overlapViolation` speaks.
 * @returns {ParallelSiblingResult}
 */
function decide({ range, existing, diary, maxOverlap }) {
  const result = overlapViolation({
    // A fresh id: using the source's uuid would exclude it from the count and
    // under-report by exactly one lane.
    candidate: { ...range, id: 'new', activityCode: 0 },
    existing,
    maxOverlap,
    step: timingFor(diary).step,
  });

  return result.ok
    ? { allowed: true }
    : { allowed: false, reason: 'full', meta: result.meta || {} };
}

/**
 * @param {import('./diary.js').ApiDiary} diary
 * @returns {{ maxOverlap: number, dayStart: number, rows: CodedRange[] }}
 */
function storedRows(diary) {
  const dayStart = diary.study.day_start_minutes || 0;
  return {
    // Match `validateActivity`'s default: a payload without the setting still
    // allows the historical two lanes.
    maxOverlap: diary.timeline.max_overlap ?? 2,
    dayStart,
    rows: diary.activities.map((item) => ({
      ...toTimedActivity(item, dayStart),
      activityCode: item.activity_code,
    })),
  };
}

/**
 * A sibling uses the source activity's exact stored range, so the question is
 * only whether one more activity may cover those minutes.
 *
 * @param {ApiActivity} activity
 * @param {import('./diary.js').ApiDiary} diary
 * @returns {ParallelSiblingResult}
 */
export function checkParallelSibling(activity, diary) {
  const { maxOverlap, dayStart, rows } = storedRows(diary);
  if (!(maxOverlap >= 2)) return { allowed: false, reason: 'not_allowed' };
  return decide({
    range: toTimedActivity(activity, dayStart),
    existing: rows,
    diary,
    maxOverlap,
  });
}

/**
 * The same question for a range that has not been saved yet: once it is stored,
 * would one more activity fit beside it?
 *
 * The pending range counts as an activity of its own, so a range that already
 * touches another entry leaves no lane at an overlap limit of two - which is
 * why the create-mode action is not offered there.
 *
 * @param {DayRange} range Day-relative, as the form's own selection.
 * @param {import('./diary.js').ApiDiary} diary
 * @returns {ParallelSiblingResult}
 */
export function checkParallelForPending(range, diary) {
  const { maxOverlap, rows } = storedRows(diary);
  if (!(maxOverlap >= 2)) return { allowed: false, reason: 'not_allowed' };
  return decide({
    range,
    existing: [...rows, { ...range, id: 'pending-source', activityCode: 0 }],
    diary,
    maxOverlap,
  });
}

/**
 * Which stored activities could take a sibling on the day they sit on.
 *
 * The same rule as `checkParallelSibling`, computed once for the whole diary so
 * the timeline can offer the action on the blocks that can take it without
 * asking per block. A study that records no overlap gets an empty set, which is
 * what keeps the affordance out of a diary that does not allow it.
 *
 * @param {import('./diary.js').ApiDiary} diary
 * @returns {Set<string>} `client_uuid`s of the activities that have a free lane.
 */
export function parallelAllowedIds(diary) {
  /** @type {Set<string>} */
  const allowed = new Set();
  const { maxOverlap, dayStart, rows } = storedRows(diary);
  if (!(maxOverlap >= 2)) return allowed;

  for (const item of diary.activities) {
    const result = decide({
      range: toTimedActivity(item, dayStart),
      existing: rows,
      diary,
      maxOverlap,
    });
    if (result.allowed) allowed.add(item.client_uuid);
  }
  return allowed;
}

/**
 * Whether the diary already contains two entries sharing a lane.
 *
 * The teaching hint around the parallel action is only useful until the
 * participant has used the feature; after that the timeline itself shows the
 * result. Derived from the same layout the timeline draws, so "used" means the
 * same thing in both places.
 *
 * @param {import('./diary.js').ApiDiary} diary
 * @returns {boolean}
 */
export function hasParallelEntries(diary) {
  return diary.days.some((day) =>
    layoutForDay(diary, day.index).segments.some((segment) => segment.laneCount > 1)
  );
}
