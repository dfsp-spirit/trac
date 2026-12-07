// @ts-check
/**
 * The selection tray's content: the selected activities as chips and the bulk
 * actions.
 *
 * Split from `ui/selection.js` so the mode's bookkeeping stays readable and the
 * chip markup has one owner. Nothing here writes application state: the caller
 * passes the current selection and hears back which chip was activated.
 */
import { dayLabel } from '../domain/diary.js';
import { activityKey, instanceCounts, totalMinutes } from '../domain/selectionSet.js';
import { formatClock } from '../domain/time.js';
import { durationText } from './formFields.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {(key: string, count: number) => string} CountTranslator */
/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */

/** @template {keyof HTMLElementTagNameMap} K @param {K} tag @param {string} [className] @param {string} [text] @returns {HTMLElementTagNameMap[K]} */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/**
 * @param {{
 *   elements: {
 *     count: HTMLElement, clear: HTMLElement, hint: HTMLElement,
 *     empty: HTMLElement, chips: HTMLElement, error: HTMLElement,
 *     copy: HTMLButtonElement, move: HTMLButtonElement,
 *     change: HTMLButtonElement, remove: HTMLButtonElement,
 *   },
 *   activities: ApiActivity[],
 *   all: ApiActivity[],
 *   days: Array<{ index: number, name: string, displayName?: string | null, displayNames?: Record<string, string>, display_name?: string | null, display_names?: Record<string, string> }>,
 *   dayStart: number,
 *   language: string,
 *   t: Translator,
 *   tCount: CountTranslator,
 *   busy: boolean,
 *   error: string,
 *   onReveal: (uuid: string) => void,
 *   onRemove: (uuid: string) => void,
 *   onSelectMore: (uuid: string) => void,
 * }} input
 */
export function renderSelectionTray({
  elements,
  activities,
  all,
  days,
  dayStart,
  language,
  t,
  tCount,
  busy,
  error,
  onReveal,
  onRemove,
  onSelectMore,
}) {
  const count = activities.length;
  // Count and duration answer different questions ("how much did I pick?" and
  // "how much time is that?"), and the rail has room for both on one line.
  elements.count.textContent = count
    ? `${tCount('diary.selection.count', count)} · ${durationText(t, totalMinutes(activities))}`
    : '';
  elements.clear.hidden = count === 0;
  if (elements.clear instanceof HTMLButtonElement) elements.clear.disabled = busy;
  elements.hint.hidden = count > 0;
  elements.empty.hidden = count > 0;
  elements.error.hidden = !error;
  elements.error.textContent = error;

  // The app's inert convention: keep the control focusable, say why through
  // `aria-describedby`, and let `aria-disabled` carry the look (a native
  // `disabled` button would leave the primary style solid black and drop out of
  // the tab order).
  const why = elements.empty.id;
  const inactive = busy || count === 0;
  const actions = [elements.copy, elements.move, elements.change, elements.remove];
  for (const button of actions) {
    if (inactive) button.setAttribute('aria-disabled', 'true');
    else button.removeAttribute('aria-disabled');
  }
  if (elements.clear instanceof HTMLButtonElement) {
    if (busy) elements.clear.setAttribute('aria-disabled', 'true');
    else elements.clear.removeAttribute('aria-disabled');
  }
  for (const button of actions.slice(0, 3)) {
    if (count === 0) button.setAttribute('aria-describedby', why);
    else button.removeAttribute('aria-describedby');
  }
  elements.remove.hidden = count === 0;
  elements.remove.textContent = count
    ? busy
      ? t('diary.selection.deleting')
      : t('diary.selection.deleteCount', { count })
    : '';

  const instances = instanceCounts(all);
  const byIndex = new Map(days.map((day) => [day.index, day]));
  const fragment = document.createDocumentFragment();
  for (const activity of activities) {
    const item = el('li', 't-selection__chip');
    const reveal = el('button', 't-selection__reveal');
    reveal.type = 'button';
    reveal.addEventListener('click', () => onReveal(activity.client_uuid));

    if (activity.color) {
      const swatch = el('span', 't-selection__swatch');
      swatch.style.background = String(activity.color);
      swatch.setAttribute('aria-hidden', 'true');
      reveal.append(swatch);
    }
    const text = el('span', 't-selection__chip-text');
    text.append(el('span', 't-selection__chip-name', activity.activity_name));
    const day = byIndex.get(activity.day_label_index);
    const when = `${formatClock(activity.start_minutes, dayStart)} – ${formatClock(activity.end_minutes, dayStart)}`;
    text.append(
      el(
        'span',
        't-selection__chip-meta',
        day ? `${dayLabel(day, language)} · ${when}` : when
      )
    );
    reveal.append(text);
    item.append(reveal);

    // The same activity elsewhere in the week is the reason a bulk change is
    // worth having, so the shortcut sits next to the one row that was picked
    // and says how many rows it would add.
    const others = (instances.get(activityKey(activity)) || 1) - 1;
    if (others > 0) {
      const more = el('button', 't-selection__more', `+${others}`);
      more.type = 'button';
      more.setAttribute(
        'aria-label',
        t('diary.selection.selectMore', {
          count: others,
          name: activity.activity_name,
        })
      );
      more.addEventListener('click', () => onSelectMore(activity.client_uuid));
      item.append(more);
    }

    const remove = el('button', 't-selection__remove', '×');
    remove.type = 'button';
    remove.setAttribute(
      'aria-label',
      t('diary.selection.removeChip', { name: activity.activity_name })
    );
    remove.addEventListener('click', () => onRemove(activity.client_uuid));
    item.append(remove);
    fragment.append(item);
  }
  elements.chips.replaceChildren(fragment);
}
