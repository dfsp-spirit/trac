// @ts-check
/**
 * Keep an open edit form in step with the stored activity when something else
 * changes its times - the optional edge drag or a keyboard nudge.
 *
 * Only a change to the row itself is applied: another activity updating must
 * never overwrite what the participant has already typed into this form.
 */
import { toTimedActivity } from '../domain/diary.js';

/**
 * @typedef {import('../domain/diary.js').ApiDiary} ApiDiary
 * @typedef {import('../domain/diary.js').ApiActivity} ApiActivity
 */

/**
 * @param {ApiActivity} editing The row the open form started with.
 * @param {{ setRange: (dayIndex: number, startMinutes: number, endMinutes: number) => void }} form
 * @param {ApiDiary | null} diary
 * @returns {ApiActivity} The fresh row when found, else `editing`.
 */
export function syncEditedActivity(editing, form, diary) {
  if (!diary) return editing;
  const fresh = diary.activities.find((item) => item.client_uuid === editing.client_uuid);
  if (!fresh) return editing;
  const unchanged =
    fresh.start_minutes === editing.start_minutes &&
    fresh.end_minutes === editing.end_minutes &&
    fresh.day_label_index === editing.day_label_index;
  if (unchanged) return fresh;

  const timed = toTimedActivity(fresh, diary.study.day_start_minutes || 0);
  form.setRange(timed.dayIndex, timed.startMinutes, timed.endMinutes);
  return fresh;
}
