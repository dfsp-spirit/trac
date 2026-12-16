// @ts-check
/**
 * The "also on other days?" fieldset of the activity form (D19): the day chips
 * and the hint that says what saving on each of them would do.
 *
 * Its own file because the form is long enough: this block knows about days,
 * chips and the multi-day plan, and all the form needs back is which days are
 * checked.
 */
import { el } from './dom.js';
import { dayChips, syncChips } from './formFields.js';
import { createMultiDayHint } from './multiDayHint.js';

/**
 * @typedef {(key: string, params?: Record<string, string | number>) => string} Translator
 */

/**
 * @param {{
 *   days: Array<{ index: number, name: string, display_names?: Record<string, string>, display_name: string }>,
 *   language: string,
 *   t: Translator,
 *   mode: 'create' | 'edit',
 *   existing: Array<{ id: string, dayIndex: number, startMinutes: number, endMinutes: number, activityCode: string | number }>,
 *   dayStartMinutes: number,
 *   maxOverlap: number,
 *   step: number,
 *   getChosenCode: () => string | number,
 *   getSelection: () => { dayIndex: number, start: number, end: number },
 * }} deps `getChosenCode` is the row the form would save (a sub-activity or the
 *   entry itself), because the plan needs to know *what* would be repeated.
 * @returns {{
 *   element: HTMLElement,
 *   markCurrentDay: (dayIndex: number) => void,
 *   refresh: () => void,
 *   checkedDays: () => number[],
 * }}
 */
export function createAlsoOnField({
  days,
  language,
  t,
  mode,
  existing,
  dayStartMinutes,
  maxOverlap,
  step,
  getChosenCode,
  getSelection,
}) {
  const element = el('fieldset', 't-days');
  element.append(el('legend', null, t('diary.form.alsoOn')));
  const chips = dayChips(days, language);
  element.append(chips.element);
  // An edit changes one row. Repeating it on other days is a create decision,
  // and it already has a place: the timeline's "copy this day". A one-day study
  // has no other days to offer.
  if (mode === 'edit' || days.length <= 1) element.hidden = true;

  /** @returns {number[]} */
  function checkedDays() {
    return chips.inputs
      .filter((input) => input.checked)
      .map((input) => Number(input.value));
  }

  const multiDay = createMultiDayHint({
    t,
    days,
    language,
    existing,
    dayStartMinutes,
    maxOverlap,
    step,
    getSelection: () => ({
      ...getSelection(),
      activityCode: getChosenCode(),
      checkedDays: checkedDays(),
    }),
  });
  element.append(multiDay.element);
  for (const input of chips.inputs) input.addEventListener('change', multiDay.refresh);

  return {
    element,
    markCurrentDay: (dayIndex) => syncChips(chips.inputs, dayIndex),
    refresh: multiDay.refresh,
    checkedDays,
  };
}
