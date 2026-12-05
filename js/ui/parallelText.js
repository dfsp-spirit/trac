// @ts-check
/**
 * The sentences of the catalogue flows that carry a source entry: the
 * add-parallel flow ("at the same time as …") and the type change ("change …").
 *
 * They share one shape - which entry, on which day, over which range - so the
 * day-and-range half is built once. Kept apart from the DOM so the panel and the
 * action render the same words.
 */
import { dayLabel } from '../domain/diary.js';
import { MINUTES_PER_DAY, formatClock } from '../domain/time.js';

/**
 * @typedef {(key: string, params?: Record<string, string | number>) => string} Translator
 */

/**
 * "Monday: <sentence> 08:00 – 08:30", with the source entry's own day and range.
 *
 * @param {{
 *   diary: import('../domain/diary.js').ApiDiary,
 *   activity: import('../domain/diary.js').ApiActivity,
 *   language: string,
 *   t: Translator,
 *   key: string,
 * }} input `key` is the sentence, with `{{name}}` and `{{range}}`.
 * @returns {string}
 */
export function sourceContextText({ diary, activity, language, t, key }) {
  const dayStart = diary.study.day_start_minutes || 0;
  const day = diary.days.find((item) => item.index === activity.day_label_index);
  const range =
    `${formatClock(activity.start_minutes, dayStart)} – ` +
    `${formatClock(activity.end_minutes, dayStart)}` +
    (activity.end_minutes >= MINUTES_PER_DAY ? ` ${t('diary.form.nextDay')}` : '');
  const prefix = day ? `${dayLabel(day, language)}: ` : '';
  return `${prefix}${t(key, { name: activity.activity_name, range })}`;
}

/**
 * "Monday: at the same time as Jogging · 08:00–08:30".
 *
 * @param {{
 *   diary: import('../domain/diary.js').ApiDiary,
 *   activity: import('../domain/diary.js').ApiActivity,
 *   language: string,
 *   t: Translator,
 * }} input
 * @returns {string}
 */
export function parallelContextText({ diary, activity, language, t }) {
  return sourceContextText({
    diary,
    activity,
    language,
    t,
    key: 'diary.panel.parallelContext',
  });
}

/**
 * "Monday: change Jogging · 08:00–08:30" - which entry the catalogue is picking
 * a replacement type for, and the times that entry keeps.
 *
 * @param {{
 *   diary: import('../domain/diary.js').ApiDiary,
 *   activity: import('../domain/diary.js').ApiActivity,
 *   language: string,
 *   t: Translator,
 * }} input
 * @returns {string}
 */
export function changeContextText({ diary, activity, language, t }) {
  return sourceContextText({
    diary,
    activity,
    language,
    t,
    key: 'diary.panel.changeContext',
  });
}

/**
 * "This time already has 2 activities (08:00)." The day is named only when the
 * conflict falls on another day, as with a cross-midnight entry's tail.
 *
 * @param {{
 *   diary: import('../domain/diary.js').ApiDiary,
 *   activity: import('../domain/diary.js').ApiActivity,
 *   meta: Record<string, unknown>,
 *   language: string,
 *   t: Translator,
 * }} input
 * @returns {string}
 */
export function parallelBlockedText({ diary, activity, meta, language, t }) {
  const dayStart = diary.study.day_start_minutes || 0;
  const minute = Number(meta.minutesSinceDayStart);
  const conflictDay = Number(meta.dayIndex);
  const time = Number.isFinite(minute) ? formatClock(minute, dayStart) : '';
  const day = diary.days.find((item) => item.index === conflictDay);
  const when =
    !Number.isFinite(minute) || conflictDay === activity.day_label_index || !day
      ? time
      : `${dayLabel(day, language)} ${time}`;
  const max = Number(meta.maxOverlap) || diary.timeline.max_overlap;
  return t('diary.panel.parallelBlocked', { max, when });
}
