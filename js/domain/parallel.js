// @ts-check
/**
 * Whether another activity can be recorded at the same time as an existing one.
 *
 * The button and the save path must agree, so this wraps the same
 * `overlapViolation` rule the form uses. The source activity is part of
 * `existing`: a sibling always shares its range with it, which is exactly what
 * the validator counts.
 */
import { toTimedActivity } from './diary.js';
import { timingFor } from './timing.js';
import { overlapViolation } from './validation.js';

/**
 * @typedef {{ allowed: true }
 *   | { allowed: false, reason: 'not_allowed' }
 *   | { allowed: false, reason: 'full', meta: Record<string, unknown> }} ParallelSiblingResult
 */

/**
 * A sibling uses the source activity's exact range, so the question is only
 * whether one more activity may cover those minutes.
 *
 * @param {import('./diary.js').ApiActivity} activity
 * @param {import('./diary.js').ApiDiary} diary
 * @returns {ParallelSiblingResult}
 */
export function checkParallelSibling(activity, diary) {
  // Match `validateActivity`'s default: a payload without the setting still
  // allows the historical two lanes.
  const maxOverlap = diary.timeline.max_overlap ?? 2;
  if (!(maxOverlap >= 2)) return { allowed: false, reason: 'not_allowed' };

  const dayStart = diary.study.day_start_minutes || 0;
  const timed = toTimedActivity(activity, dayStart);
  const result = overlapViolation({
    // A fresh id: using the source's uuid would exclude it from the count and
    // under-report by exactly one lane.
    candidate: { ...timed, id: 'new', activityCode: activity.activity_code },
    existing: diary.activities.map((item) => ({
      ...toTimedActivity(item, dayStart),
      activityCode: item.activity_code,
    })),
    maxOverlap,
    step: timingFor(diary).step,
  });

  return result.ok
    ? { allowed: true }
    : { allowed: false, reason: 'full', meta: result.meta || {} };
}
