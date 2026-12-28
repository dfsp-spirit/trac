// @ts-check
/**
 * Validate and save one dragged activity edge.
 *
 * The rules are the form's rules and the keyboard nudge's rules: the pointer
 * gesture never writes a range the other two paths would refuse. Separated from
 * the pointer plumbing in `ui/dragResize.js` so the gesture module stays about
 * movement and preview.
 */
import { toTimedActivity } from '../domain/diary.js';
import { validateActivity } from '../domain/validation.js';
import { describeError } from './messages.js';

/**
 * @typedef {import('../domain/diary.js').ApiDiary} ApiDiary
 * @typedef {import('../domain/diary.js').ApiActivity} ApiActivity
 * @typedef {import('../domain/geometry.js').TimedRecord} TimedRecord
 */

/**
 * @param {{
 *   diary: ApiDiary,
 *   activity: ApiActivity,
 *   current: TimedRecord,
 *   next: { startMinutes: number, endMinutes: number },
 *   dayStart: number,
 *   step: number,
 *   minDuration: number,
 *   onUpdate: (clientUuid: string, changes: Record<string, number>) => Promise<any>,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   toast: { show: (message: string) => void },
 *   signals?: { track: (name: string, props?: Record<string, any>) => void },
 * }} input
 * @returns {Promise<boolean>} Whether the new range was saved.
 */
export async function saveResizedRange({
  diary,
  activity,
  current,
  next,
  dayStart,
  step,
  minDuration,
  onUpdate,
  t,
  toast,
  signals,
}) {
  const candidate = { ...current, ...next, activityCode: activity.activity_code };
  const result = validateActivity({
    candidate,
    existing: diary.activities.map((item) => ({
      ...toTimedActivity(item, dayStart),
      activityCode: item.activity_code,
    })),
    dayCount: diary.days.length,
    maxOverlap: diary.timeline.max_overlap,
    ignoreId: activity.client_uuid,
    step,
    minDurationMinutes: minDuration,
  });
  if (!result.ok) {
    signals?.track('diary.blocked', { stage: 'nudge', codes: [result.code] });
    const message = describeError(t, result.code, result.meta || {});
    toast.show(`${message.title} — ${message.text}`);
    return false;
  }

  try {
    await onUpdate(activity.client_uuid, {
      start_minutes: activity.start_minutes + (next.startMinutes - current.startMinutes),
      end_minutes: activity.end_minutes + (next.endMinutes - current.endMinutes),
    });
    return true;
  } catch (error) {
    const failure = /** @type {{ code?: string, detail?: Record<string, unknown> }} */ (error);
    toast.show(describeError(t, failure.code, failure.detail || {}).title);
    return false;
  }
}
