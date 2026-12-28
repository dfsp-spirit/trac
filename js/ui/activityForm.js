// @ts-check
/**
 * Step 2 of the activity panel: the chosen activity, its options and the time.
 * Validation runs on submit, never while typing, using the same domain rules
 * the rest of the app uses.
 */
import { timingFor } from '../domain/timing.js';
import { Codes, validateActivity } from '../domain/validation.js';
import { dayLabel } from '../domain/diary.js';
import { el } from './dom.js';
import { buildDayStrip } from './dayStrip.js';
import { chosenEntry, field, frequencyField } from './formFields.js';
import { createChildField } from './childField.js';
import { createAlsoOnField } from './alsoOnField.js';
import { createCustomField } from './customField.js';
import { pendingRangeOf } from './pendingRange.js';
import { createTimeNeighbours } from './timeNeighbours.js';
import { createTimeRange } from './timeRange.js';
import { createFormError } from './formError.js';
/**
 * @param {HTMLElement} host
 * @param {{
 *   entry: import('./activitySearch.js').CatalogueEntry,
 *   days: Array<{ index: number, name: string, display_names?: Record<string, string>, display_name: string }>,
 *   language: string,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   prefill: { dayIndex: number, startMinutes: number, endMinutes: number, childCode?: number | null, text?: string | null },
 *   existing: Array<{ id: string, dayIndex: number, startMinutes: number, endMinutes: number, activityCode: string | number, name?: string, color?: string | null }>,
 *   dayStartMinutes: number,
 *   maxOverlap: number,
 *   mode: 'create' | 'edit',
 *   activity?: import('../domain/diary.js').ApiActivity | null,
 *   timing?: { step: number, minDuration: number, defaultDuration: number },
 *   onChangeActivity?: (() => void) | null,
 *   onSelectionChange?: (pending: import('./pendingRange.js').PendingRange) => void,
 * }} view `timing` is the study's time grid (`domain/timing.js`). Without it
 *   the historical 10-minute grid / 10-minute minimum applies. `onSelectionChange`
 *   runs after every committed day/time change with the range as it now stands,
 *   so a caller can re-decide what the range still allows (the add-parallel
 *   action) and draw it on the timeline (the preview). `onChangeActivity` adds
 *   the "change" action to the receipt; only an edit offers it, because a new
 *   entry has just come from the catalogue.
 */
export function renderActivityForm(host, view) {
  const { entry, days, language, t, prefill, existing, dayStartMinutes, maxOverlap, mode } = view;
  const timing = view.timing || timingFor(null);
  // A stored row is never invalidated by a later setting change: its own times
  // may still be saved even if today's grid or minimum would refuse them.
  let initialStart = view.activity ? view.activity.start_minutes : prefill.startMinutes;
  let initialEnd = view.activity ? view.activity.end_minutes : prefill.endMinutes;
  const lastIndex = days.length - 1;
  const current = view.activity || null;

  const form = el('form', 't-form');
  form.noValidate = true;

  form.append(chosenEntry(entry, { t, onChange: view.onChangeActivity }));

  const child = createChildField({
    entry,
    t,
    stored: current,
    preselectedCode: prefill.childCode || null,
  });
  const childSelect = child.select;
  if (child.element) form.append(child.element);

  // Free text belongs to a row, which can be the entry or the chosen
  // sub-activity: the field follows that choice (visibility, prefix, and the
  // stored name), so it cannot be decided here once.
  const custom = createCustomField({
    entry,
    childSelect,
    t,
    storedActivity: current,
    prefillText: prefill.text,
  });
  if (custom.element) form.append(custom.element);
  custom.sync();
  if (childSelect) childSelect.addEventListener('change', custom.sync);

  const frequency = frequencyField(entry.frequencyOptions, t, current?.frequency_key ?? null);

  const timeFieldset = el('fieldset', 't-time-range');
  timeFieldset.append(el('legend', null, t('diary.form.when')));

  const daySelect = el('select', 't-select t-select--text');
  for (const day of days) {
    daySelect.append(new Option(dayLabel(day, language), String(day.index)));
  }
  if (current) daySelect.value = String(current.day_label_index);
  else daySelect.value = String(prefill.dayIndex);
  const dayField = field(t('diary.form.day'), 'form-day', daySelect);

  // Chips and hints refresh after every committed time change; the callback is
  // late-bound because they are built below the control.
  let refreshDerived = () => {};

  const timeRange = createTimeRange({
    t,
    dayStartMinutes,
    lastIndex,
    dayIndex: Number(daySelect.value),
    startMinutes: current ? current.start_minutes : prefill.startMinutes,
    endMinutes: current ? current.end_minutes : prefill.endMinutes,
    onCommit: () => refreshDerived(),
    step: timing.step,
    minDurationMinutes: timing.minDuration,
    defaultDurationMinutes: timing.defaultDuration,
    preserveInitialRange: mode === 'edit',
  });

  // Where the selected range lands on its day, against what is already there.
  // The strip is rebuilt rather than mutated on every committed change - it is
  // a handful of nodes, and a rebuild cannot drift from the day it shows.
  // The entry being edited is left out: the pending row already shows where it
  // is going, and drawing it twice would make the day look busier than the
  // validation that decides the save actually sees it.
  const stripRecords = existing.filter((record) => record.id !== current?.client_uuid);
  const strip = el('div', 't-daystrip-host');
  dayField.append(strip);

  function refreshStrip() {
    strip.replaceChildren(
      buildDayStrip({
        records: stripRecords,
        dayIndex: Number(daySelect.value),
        pending: timeRange.selection(),
      })
    );
  }

  // `days`/`language` label a neighbour that sits on another day.
  const neighbours = createTimeNeighbours({
    t, dayStartMinutes, existing, days, language,
    getSelection: () => timeRange.selection(),
    getCurrentId: () => (current ? current.client_uuid : null),
    // Snapping keeps the length the participant already chose.
    onSnap: (start) => {
      const selection = timeRange.selection();
      timeRange.setStart(start, selection.end - selection.start);
    },
  });

  // The context block goes last: everything above it belongs to the entry being
  // edited, so the block can close the section instead of splitting it in two.
  // "How often" sits under the day it qualifies: both answer "which day".
  timeFieldset.append(dayField);
  if (frequency) timeFieldset.append(frequency.element);
  timeFieldset.append(
    timeRange.row,
    timeRange.summary,
    timeRange.endHint,
    neighbours.element
  );
  form.append(timeFieldset);

  const alsoOn = createAlsoOnField({
    days,
    language,
    t,
    mode,
    existing,
    dayStartMinutes,
    maxOverlap,
    step: timing.step,
    // The plan repeats the row this form would save, so it needs the chosen
    // sub-activity, not the entry above it.
    getChosenCode: () =>
      childSelect && childSelect.value ? Number(childSelect.value) : entry.code,
    getSelection: () => timeRange.selection(),
  });
  form.append(alsoOn.element);

  // Which field a refusal names lives in `ui/formError.js`; the form only says
  // where those controls are.
  const error = createFormError({
    text: custom.control(), choice: childSelect, day: daySelect,
    start: timeRange.controls.start, end: timeRange.controls.end,
  });
  form.append(error.element);

  host.replaceChildren(form);

  refreshDerived = () => {
    alsoOn.markCurrentDay(Number(daySelect.value));
    neighbours.refresh();
    alsoOn.refresh();
    refreshStrip();
    view.onSelectionChange?.(
      pendingRangeOf({ selection: timeRange.selection(), entry, childSelect, dayStartMinutes })
    );
  };
  refreshDerived();

  daySelect.addEventListener('change', () => timeRange.setDay(Number(daySelect.value)));

  /** @param {string} title @param {string} message @param {string | null} [code] */
  function showError(title, message, code = null) {
    error.show(title, message, code);
  }

  // Taken back when the field is edited, or when another row is chosen.
  error.watch(form, [childSelect]);

  /**
   * @returns {{ ok: true, values: Record<string, unknown> } | { ok: false, code: string, meta?: Record<string, unknown> }}
   */
  function read() {
    let activityCode = entry.code;
    let activityName = entry.name;
    let parentCode = null;

    if (childSelect) {
      const value = Number(childSelect.value);
      if (!childSelect.value) return { ok: false, code: 'form.chooseOption' };
      activityCode = value;
      const child = entry.children.find((item) => item.code === value);
      activityName = child ? child.name : entry.name;
      parentCode = entry.code;
    }

    // The free-text value belongs to the row being saved: the entry itself for a
    // custom activity, the chosen sub-activity for a custom sub-activity. Both
    // keep their own code; the entry stays the parent in either case.
    const typed = custom.result();
    if (typed) {
      if ('error' in typed) return { ok: false, code: typed.error };
      activityName = typed.name;
      parentCode = entry.code;
    }

    const dayIndex = Number(daySelect.value);
    const range = timeRange.read();
    if (range === null) return { ok: false, code: Codes.INVALID_TIME };
    const { start, end } = range;

    const result = validateActivity({
      candidate: {
        id: current ? current.client_uuid : 'new',
        dayIndex,
        startMinutes: start,
        endMinutes: end,
        activityCode,
      },
      existing,
      dayCount: days.length,
      maxOverlap,
      ignoreId: current ? current.client_uuid : null,
      step: timing.step,
      minDurationMinutes: timing.minDuration,
      timesUnchanged:
        mode === 'edit' &&
        current !== null &&
        dayIndex === current.day_label_index &&
        start === initialStart &&
        end === initialEnd,
    });
    if (!result.ok) return result;

    const targets = mode === 'edit'
      ? [dayIndex]
      : [...new Set([dayIndex, ...alsoOn.checkedDays()])];

    return {
      ok: true,
      values: {
        activity_code: activityCode,
        activity_name: activityName,
        category: entry.category,
        color: entry.color,
        parent_activity_code: parentCode,
        frequency_key: frequency?.select.value || null,
        day_label_index: dayIndex,
        start_minutes: start,
        end_minutes: end,
        day_label_indexes: targets.sort((a, b) => a - b),
      },
    };
  }

  return {
    read,
    showError,
    form,
    /** @returns {{ dayIndex: number, startMinutes: number, endMinutes: number }} */
    selection: () => {
      const chosen = timeRange.selection();
      return { dayIndex: chosen.dayIndex, startMinutes: chosen.start, endMinutes: chosen.end };
    },
    /** @param {number} dayIndex @param {number} startMinutes @param {number} endMinutes */
    setRange(dayIndex, startMinutes, endMinutes) {
      daySelect.value = String(dayIndex);
      initialStart = startMinutes;
      initialEnd = endMinutes;
      timeRange.setRange(dayIndex, startMinutes, endMinutes);
    },
  };
}
