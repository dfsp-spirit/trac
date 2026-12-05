// @ts-check
/**
 * Copying chosen activities onto other days at the same time of day.
 *
 * The client mirror of `POST /selected-copies`: a free parallel lane is filled;
 * a full lane replaces only a target row the copy *completely* covers, because
 * trimming a partly overlapping row would leave uncovered minutes; anything
 * else is reported and skipped.
 */
import { toTimedActivity } from './diary.js';
import { MINUTES_PER_DAY, STEP_MINUTES } from './time.js';
import { Codes, overlapViolation } from './validation.js';

/** Copies refused for a reason that only applies to a selection. */
export const SelectionCopyCodes = Object.freeze({
  NONE: 'selection_copy.none_selected',
  SAME_DAY: 'day.copy_same_day',
});

/**
 * @typedef {import('./diary.js').ApiActivity} ApiActivity
 * @typedef {import('./validation.js').CodedRecord} CodedRecord
 *
 * @typedef {Object} CopySkip
 * @property {string} client_uuid
 * @property {string} activity_name
 * @property {string} code
 * @property {Record<string, unknown>} [meta]
 *
 * @typedef {Object} CopySelectionTarget
 * @property {number} dayIndex
 * @property {'copied' | 'skipped'} status
 * @property {string} [code]
 * @property {number} adds
 * @property {ApiActivity[]} replaces Rows the copy removes from the target day.
 * @property {CopySkip[]} skips Selected activities that could not be placed.
 */

/** @param {import('./diary.js').ApiDiary} diary @param {Iterable<string>} uuids @returns {ApiActivity[]} */
export function selectionActivities(diary, uuids) {
  const wanted = new Set(uuids);
  return diary.activities
    .filter((activity) => wanted.has(activity.client_uuid))
    .sort(
      (a, b) =>
        a.day_label_index - b.day_label_index ||
        a.start_minutes - b.start_minutes ||
        String(a.client_uuid).localeCompare(String(b.client_uuid))
    );
}

/**
 * @param {ApiActivity} activity
 * @param {number} dayStart
 * @returns {CodedRecord}
 */
function recordOf(activity, dayStart) {
  const timed = toTimedActivity(activity, dayStart);
  return {
    id: activity.client_uuid,
    dayIndex: activity.day_label_index,
    startMinutes: timed.startMinutes,
    endMinutes: timed.endMinutes,
    activityCode: activity.activity_code,
  };
}

/** @param {ApiActivity} activity @param {number} dayStart @returns {boolean} */
function crossesDayWindow(activity, dayStart) {
  return toTimedActivity(activity, dayStart).endMinutes > MINUTES_PER_DAY;
}

/** @param {CodedRecord} record @returns {[number, number]} */
function absolute(record) {
  return [
    record.dayIndex * MINUTES_PER_DAY + record.startMinutes,
    record.dayIndex * MINUTES_PER_DAY + record.endMinutes,
  ];
}

/**
 * The target row to replace at the reported conflict, if one may be removed.
 *
 * Only a row of the target day, fully inside the copied range and covering the
 * conflict minute qualifies; the shortest one loses the least coverage.
 *
 * @param {CodedRecord[]} rows
 * @param {CodedRecord} candidate
 * @param {Record<string, unknown> | undefined} meta `overlapViolation`'s detail.
 * @param {number} targetDay
 * @param {number} step
 * @param {Set<string>} plannedIds Copies already planned for this target.
 * @returns {CodedRecord | null}
 */
function coveredVictim(rows, candidate, meta, targetDay, step, plannedIds) {
  const day = Number(meta?.dayIndex);
  const minutes = Number(meta?.minutesSinceDayStart);
  if (!Number.isFinite(day) || !Number.isFinite(minutes)) return null;
  const probe = day * MINUTES_PER_DAY + minutes + step / 2;
  const [from, to] = absolute(candidate);

  /** @type {{ row: CodedRecord, key: [number, number, string] } | null} */
  let best = null;
  for (const row of rows) {
    if (row.dayIndex !== targetDay || plannedIds.has(row.id)) continue;
    const [start, end] = absolute(row);
    if (start < from || end > to) continue;
    if (!(start <= probe && probe < end)) continue;
    const key = /** @type {[number, number, string]} */ ([end - start, start, String(row.id)]);
    if (!best || key[0] < best.key[0] || (key[0] === best.key[0] && key[1] < best.key[1])) {
      best = { row, key };
    }
  }
  return best ? best.row : null;
}

/**
 * @param {ApiActivity} source
 * @param {string} code
 * @param {Record<string, unknown>} [meta]
 * @returns {CopySkip}
 */
function skip(source, code, meta) {
  return {
    client_uuid: source.client_uuid,
    activity_name: source.activity_name,
    code,
    ...(meta ? { meta } : {}),
  };
}

/**
 * Plan "copy these activities onto those days".
 *
 * Targets are validated one after another against the diary as the earlier
 * targets leave it, so a night row copied onto Friday counts for Saturday too.
 *
 * @param {{
 *   diary: import('./diary.js').ApiDiary,
 *   selectedUuids: Iterable<string>,
 *   targetIndexes: number[],
 *   maxOverlap?: number,
 * }} input
 * @returns {CopySelectionTarget[]}
 */
export function planSelectionCopy({
  diary,
  selectedUuids,
  targetIndexes,
  maxOverlap = diary.timeline.max_overlap ?? 2,
}) {
  const dayStart = diary.study.day_start_minutes || 0;
  const step = diary.study.time_step_minutes || STEP_MINUTES;
  const dayCount = diary.days.length;
  const lastIndex = dayCount - 1;
  const sources = selectionActivities(diary, selectedUuids);
  const byUuid = new Map(diary.activities.map((activity) => [activity.client_uuid, activity]));

  /** @type {CodedRecord[]} */
  let rows = diary.activities.map((activity) => recordOf(activity, dayStart));
  /** @type {CopySelectionTarget[]} */
  const plan = [];

  const targets = [...new Set(targetIndexes)]
    .filter((index) => Number.isInteger(index))
    .sort((a, b) => a - b);

  for (const dayIndex of targets) {
    if (dayIndex < 0 || dayIndex >= dayCount) {
      plan.push({
        dayIndex,
        status: 'skipped',
        code: Codes.DAY_OUT_OF_RANGE,
        adds: 0,
        replaces: [],
        skips: [],
      });
      continue;
    }

    /** @type {CodedRecord[]} */
    let current = rows;
    /** @type {ApiActivity[]} */
    const replaces = [];
    /** @type {CopySkip[]} */
    const skips = [];
    /** @type {Set<string>} */
    const plannedIds = new Set();
    let adds = 0;

    for (const source of sources) {
      if (source.day_label_index === dayIndex) {
        skips.push(skip(source, SelectionCopyCodes.SAME_DAY));
        continue;
      }
      if (dayIndex === lastIndex && crossesDayWindow(source, dayStart)) {
        skips.push(skip(source, Codes.LAST_DAY_MIDNIGHT));
        continue;
      }

      const candidate = {
        ...recordOf(source, dayStart),
        id: `copy:${dayIndex}:${source.client_uuid}`,
        dayIndex,
      };
      const duplicate = current.some(
        (row) =>
          row.dayIndex === dayIndex &&
          row.activityCode === candidate.activityCode &&
          row.startMinutes === candidate.startMinutes &&
          row.endMinutes === candidate.endMinutes
      );
      if (duplicate) {
        skips.push(skip(source, Codes.DUPLICATE));
        continue;
      }

      /** @type {CodedRecord[]} */
      let attempt = current.slice();
      /** @type {ApiActivity[]} */
      const removed = [];
      let violation = overlapViolation({ candidate, existing: attempt, maxOverlap, step });
      while (!violation.ok) {
        const victim = coveredVictim(
          attempt,
          candidate,
          violation.meta,
          dayIndex,
          step,
          plannedIds
        );
        if (!victim) break;
        attempt = attempt.filter((row) => row.id !== victim.id);
        const activity = byUuid.get(victim.id);
        if (activity) removed.push(activity);
        violation = overlapViolation({ candidate, existing: attempt, maxOverlap, step });
      }

      if (!violation.ok) {
        skips.push(skip(source, violation.code, violation.meta));
        continue;
      }

      current = [...attempt, candidate];
      adds += 1;
      plannedIds.add(candidate.id);
      replaces.push(...removed);
    }

    rows = current;
    plan.push(
      adds > 0
        ? { dayIndex, status: 'copied', adds, replaces, skips }
        : {
            dayIndex,
            status: 'skipped',
            code: skips[0]?.code || Codes.OVERLAP_LIMIT,
            adds: 0,
            replaces: [],
            skips,
          }
    );
  }

  return plan;
}

/**
 * Every row the plan would replace, in target order. Undo and the preview both
 * need the same list.
 *
 * @param {CopySelectionTarget[]} plan
 * @returns {ApiActivity[]}
 */
export function replacedBySelection(plan) {
  return plan.flatMap((target) => (target.status === 'copied' ? target.replaces : []));
}

/**
 * The targets that will gain at least one activity.
 *
 * @param {CopySelectionTarget[]} plan
 * @returns {CopySelectionTarget[]}
 */
export function acceptedTargets(plan) {
  return plan.filter((target) => target.status === 'copied');
}
