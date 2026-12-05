// @ts-check
/**
 * The selection tray's content: the selected activities as chips and the two
 * bulk actions.
 *
 * Split from `ui/selection.js` so the mode's bookkeeping stays readable and the
 * chip markup has one owner. Nothing here writes application state: the caller
 * passes the current selection and hears back which chip was activated.
 */
import { dayLabel } from '../domain/diary.js';
import { formatClock } from '../domain/time.js';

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
 *     copy: HTMLButtonElement, remove: HTMLButtonElement,
 *   },
 *   activities: ApiActivity[],
 *   days: Array<{ index: number, name: string, displayName?: string | null, displayNames?: Record<string, string>, display_name?: string | null, display_names?: Record<string, string> }>,
 *   dayStart: number,
 *   language: string,
 *   t: Translator,
 *   tCount: CountTranslator,
 *   busy: boolean,
 *   error: string,
 *   onReveal: (uuid: string) => void,
 *   onRemove: (uuid: string) => void,
 * }} input
 */
export function renderSelectionTray({
  elements,
  activities,
  days,
  dayStart,
  language,
  t,
  tCount,
  busy,
  error,
  onReveal,
  onRemove,
}) {
  const count = activities.length;
  elements.count.textContent = count ? tCount('diary.selection.count', count) : '';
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
  for (const button of [elements.copy, elements.remove]) {
    if (inactive) button.setAttribute('aria-disabled', 'true');
    else button.removeAttribute('aria-disabled');
  }
  if (elements.clear instanceof HTMLButtonElement) {
    if (busy) elements.clear.setAttribute('aria-disabled', 'true');
    else elements.clear.removeAttribute('aria-disabled');
  }
  if (count === 0) {
    elements.copy.setAttribute('aria-describedby', why);
    elements.remove.setAttribute('aria-describedby', why);
  } else {
    elements.copy.removeAttribute('aria-describedby');
    elements.remove.removeAttribute('aria-describedby');
  }
  elements.remove.hidden = count === 0;
  elements.remove.textContent = count
    ? busy
      ? t('diary.selection.deleting')
      : t('diary.selection.deleteCount', { count })
    : '';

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
