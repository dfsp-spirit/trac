// @ts-check
/**
 * The selection-copy dialog's sentences.
 *
 * Pure and separate from the DOM, so the wording is testable against the shipped
 * locales. The rules behind it live in `domain/selectionCopy.js`.
 */
import { dayLabel } from '../domain/diary.js';
import { formatClock } from '../domain/time.js';
import { describeError } from './messages.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {(key: string, count: number) => string} CountTranslator */
/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */
/** @typedef {import('../domain/selectionCopy.js').CopySelectionTarget} CopySelectionTarget */

/**
 * "Lunch (Mo 12:00)": the row name plus where it sits, so two activities with
 * the same name on different days can be told apart in the preview.
 *
 * @param {ApiActivity} activity
 * @param {Array<{ index: number, name: string, displayName?: string | null, displayNames?: Record<string, string>, display_name?: string | null, display_names?: Record<string, string> }>} days
 * @param {string} language
 * @param {number} dayStart
 * @returns {string}
 */
export function rowLabel(activity, days, language, dayStart) {
  const day = days.find((entry) => entry.index === activity.day_label_index);
  const when = formatClock(activity.start_minutes, dayStart);
  return day
    ? `${activity.activity_name} (${dayLabel(day, language)} ${when})`
    : `${activity.activity_name} (${when})`;
}

/**
 * Keep the preview readable when a large selection is copied: three names, then
 * a count. The full list is on the timeline and in the tray.
 *
 * @param {string[]} names
 * @param {Translator} t
 * @returns {string}
 */
function someNames(names, t) {
  if (names.length <= 3) return names.join(', ');
  return `${names.slice(0, 3).join(', ')}, ${t('diary.selection.andMore', { count: names.length - 3 })}`;
}

/**
 * The line under the target chips: what each accepted day gains and loses, and
 * which selected rows cannot be placed.
 *
 * @param {Translator} t
 * @param {CountTranslator} tCount
 * @param {{
 *   plan: CopySelectionTarget[],
 *   days: Array<{ index: number, name: string, displayName?: string | null, displayNames?: Record<string, string>, display_name?: string | null, display_names?: Record<string, string> }>,
 *   language: string,
 *   dayStart: number,
 *   hasTargets: boolean,
 *   mode?: 'copy' | 'move',
 * }} input
 * @returns {string}
 */
export function selectionCopyPreview(
  t,
  tCount,
  { plan, days, language, dayStart, hasTargets, mode = 'copy' }
) {
  if (!hasTargets) return t('diary.selection.copyPickTargets');

  const lines = [];
  const copied = plan.filter((target) => target.status === 'copied');
  if (copied.length) {
    lines.push(
      copied
        .map((target) => {
          const day = days.find((entry) => entry.index === target.dayIndex);
          let line = t('diary.selection.copyTarget', {
            day: day ? dayLabel(day, language) : String(target.dayIndex),
            count: tCount('diary.selection.activities', target.adds),
          });
          if (target.replaces.length) {
            line += ` ${t('diary.selection.copyTargetReplaces', { count: target.replaces.length })}`;
          }
          if (target.skips.length) {
            line += ` ${t('diary.selection.copyTargetSkips', { count: target.skips.length })}`;
          }
          return line;
        })
        .join(' · ')
    );
  }

  // A move also removes the originals; saying so before the write is the only
  // warning the participant gets, because the undo sits in the toast.
  const accepted = plan.filter((target) => target.status === 'copied');
  if (mode === 'move' && accepted.length) {
    const moved = accepted.reduce((sum, target) => sum + target.adds, 0);
    lines.push(t('diary.selection.moveNote', { count: moved }));
  }

  const replaced = plan.flatMap((target) => (target.status === 'copied' ? target.replaces : []));
  if (replaced.length) {
    lines.push(
      t('diary.selection.copyReplaces', {
        names: someNames(
          replaced.map((activity) => rowLabel(activity, days, language, dayStart)),
          t
        ),
      })
    );
  }

  const skipped = plan.flatMap((target) => target.skips);
  if (skipped.length) {
    lines.push(
      t('diary.selection.copySkips', {
        names: someNames(
          skipped.map((row) =>
            t('diary.selection.copySkipItem', {
              name: row.activity_name,
              reason: describeError(t, row.code, row.meta || {}).title,
            })
          ),
          t
        ),
      })
    );
  }
  return lines.join(' ');
}
