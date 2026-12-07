// @ts-check
/**
 * "Which one?" - the sub-activity select of the activity form.
 *
 * A field of its own, like the free-text and the "also on other days" controls,
 * because two other parts hang off it: the free-text field follows the chosen
 * row (`createCustomField()`), and a `form.chooseOption` refusal focuses this
 * control. The id `form-child` is the one the component tests drive.
 */
import { el } from './dom.js';
import { field } from './formFields.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   entry: import('./activitySearch.js').CatalogueEntry,
 *   t: Translator,
 *   stored?: import('../domain/diary.js').ApiActivity | null,
 *   preselectedCode?: number | null,
 * }} view `stored` is the row being edited, which opens on its own
 *   sub-activity; `preselectedCode` comes from a search hit or a "used recently"
 *   chip, so the form opens ready to save.
 * @returns {{ element: HTMLElement | null, select: HTMLSelectElement | null }}
 *   Both are null when the entry has no sub-activities.
 */
export function createChildField({ entry, t, stored = null, preselectedCode = null }) {
  if (!entry.children.length) return { element: null, select: null };

  const select = el('select', 't-select t-select--text');
  select.append(new Option(t('diary.form.chooseOption'), ''));
  for (const child of entry.children) {
    select.append(new Option(child.name, String(child.code)));
  }
  if (stored && stored.parent_activity_code === entry.code) {
    select.value = String(stored.activity_code);
  } else if (preselectedCode) {
    select.value = String(preselectedCode);
  }
  return { element: field(t('diary.form.option'), 'form-child', select), select };
}
