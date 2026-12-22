// @ts-check
/**
 * Small builders shared by the activity form: a labelled field, the time field
 * and the multi-day chips. Kept apart so the form stays about behaviour.
 */
import { dayLabel } from '../domain/diary.js';
import { STEP_MINUTES } from '../domain/time.js';

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string | null} [className]
 * @param {string | null} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/**
 * A label and its control, stacked like every other field in the panel.
 *
 * @param {string} text
 * @param {string} id
 * @param {HTMLElement} control
 * @returns {HTMLElement}
 */
export function field(text, id, control) {
  const wrapper = el('div', 't-field');
  const label = el('label', null, text);
  label.htmlFor = id;
  control.id = id;
  wrapper.append(label, control);
  return wrapper;
}

/**
 * The same field on one line: label and control side by side.
 *
 * For an optional answer that is one short choice and belongs to the control
 * above it. Stacked, it costs a full field - label line, control, and the form's
 * section gap - which is what made the "how often" row the thing that pushed the
 * activity dialog past the fold on a small phone.
 *
 * @param {string} text
 * @param {string} id
 * @param {HTMLElement} control
 * @returns {HTMLElement}
 */
export function inlineField(text, id, control) {
  const wrapper = el('div', 't-field t-field--inline');
  const label = el('label', null, text);
  label.htmlFor = id;
  control.id = id;
  wrapper.append(label, control);
  return wrapper;
}

/**
 * A 24-hour time field. The browser supplies the picker: a segmented, typeable
 * field on desktop and the OS dial/wheel on phones, so the form no longer owns a
 * 144-entry list. `step` is the study's grid (`domain/timing.js`); the form
 * snaps a value that lands between steps before it is used, and the attribute
 * makes Chromium/Firefox offer exactly those values.
 *
 * `typed` is the rare fallback from the menu (`ui/devicePreferences.js`): a
 * plain text field for HH:MM, with a numeric keypad on phones so no OS picker
 * overlay is needed. The form still normalises and snaps its value on commit.
 *
 * @param {number} [step]
 * @param {{ typed?: boolean }} [options]
 * @returns {HTMLInputElement}
 */
export function timeInput(step = STEP_MINUTES, { typed = false } = {}) {
  const input = el('input', 't-input t-time');
  if (typed) {
    input.type = 'text';
    input.setAttribute('inputmode', 'numeric');
    input.autocomplete = 'off';
    input.placeholder = '08:30';
    input.maxLength = 5;
  } else {
    input.type = 'time';
    input.step = String(step * 60);
  }
  return input;
}

/**
 * Day chips for "also on other days". The selected day is checked and marked, so
 * the copy set always contains the day the form shows.
 *
 * The marker is the first two letters of the day's name *in the interface
 * language* ("Mo", "Di", "Mi" in German, "Må", "Ti" in Swedish) - the internal
 * name is English, so slicing it gave "mo", "tu", "we" to everyone.
 *
 * `options` exists for the copy dialogs, which reuse the same grid with two
 * differences: the chips that already hold entries get a dot, and a source day
 * is inert (it is where the entries come from, not a target). A selection that
 * spans days passes several, and each is marked the same way. Both states are
 * part of the accessible name, because a dot alone says nothing to a screen
 * reader.
 *
 * @param {Array<{ index: number, name: string, display_name?: string | null, display_names?: Record<string, string> }>} days
 * @param {string} language
 * @param {{ filled?: number[], source?: number | number[] | null, filledLabel?: string, sourceLabel?: string }} [options]
 * @returns {{ element: HTMLElement, inputs: HTMLInputElement[] }}
 */
export function dayChips(days, language = '', options = {}) {
  const { filled = [], source = null, filledLabel = '', sourceLabel = '' } = options;
  // One source in the day-copy dialog, several in a selection that spans days:
  // every day that cannot receive anything is marked the same way.
  const sources = source == null ? [] : Array.isArray(source) ? source : [source];
  const element = el('div', 't-days__grid');
  /** @type {HTMLInputElement[]} */
  const inputs = [];

  for (const day of days) {
    const chip = el('label', 't-day-chip');
    const input = el('input');
    input.type = 'checkbox';
    input.name = 'days';
    input.value = String(day.index);
    const label = dayLabel(day, language);
    const isSource = sources.includes(day.index);
    const isFilled = filled.includes(day.index);

    if (isSource) {
      chip.classList.add('t-day-chip--source');
      input.disabled = true;
    }
    input.setAttribute(
      'aria-label',
      isSource && sourceLabel
        ? `${label}, ${sourceLabel}`
        : isFilled && filledLabel
          ? `${label}, ${filledLabel}`
          : label
    );

    const weekday = el('span', 't-day-chip__wd', label.slice(0, 2));
    weekday.setAttribute('aria-hidden', 'true');
    // The chip's selected look is a class, not `:has(input:checked)`, because the
    // input is invisible and this is the only signal that the day is picked
    // (components.css; `:has` only reached Firefox in 121).
    input.addEventListener('change', () =>
      chip.classList.toggle('t-day-chip--checked', input.checked)
    );
    chip.append(input, weekday);

    if (isFilled && !isSource) {
      chip.classList.add('t-day-chip--filled');
      const mark = el('span', 't-day-chip__mark');
      mark.setAttribute('aria-hidden', 'true');
      chip.append(mark);
    }

    element.append(chip);
    inputs.push(input);
  }

  return { element, inputs };
}

/**
 * Mark the chip of the day the form is showing.
 *
 * @param {HTMLInputElement[]} inputs
 * @param {number} selectedDay
 */
export function syncChips(inputs, selectedDay) {
  for (const input of inputs) {
    const isCurrent = Number(input.value) === selectedDay;
    input.checked = isCurrent;
    const chip = input.closest('.t-day-chip');
    chip?.classList.toggle('t-day-chip--current', isCurrent);
    chip?.classList.toggle('t-day-chip--checked', isCurrent);
  }
}

/**
 * "1 Std. 30 Min." for a duration in minutes, skipping the empty halves.
 *
 * @param {(key: string, params?: Record<string, string | number>) => string} t
 * @param {number} minutes
 * @returns {string}
 */
export function durationText(t, minutes) {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  const parts = [];
  if (hours) parts.push(t('diary.form.hours', { count: hours }));
  if (rest) parts.push(t('diary.form.minutes', { count: rest }));
  return parts.join(' ');
}

/**
 * The optional "how often" answer for an activity that offers one.
 *
 * Returns null when the row offers nothing, so the form adds neither a control
 * nor the gap around it - most activities have no frequency. When it does render,
 * its label shares the line with the select: stacked, it costs a full field, and
 * that was what pushed the dialog past the fold on a small phone.
 *
 * The empty option names what leaving it alone means ("every week"), because
 * "not specified" reads like missing data and invites a guess.
 *
 * @param {Array<{ key: string, label: string }>} options
 * @param {(key: string, params?: Record<string, string | number>) => string} t
 * @param {string | null} [selectedKey] The stored answer, on edit.
 * @returns {{ element: HTMLElement, select: HTMLSelectElement } | null}
 */
export function frequencyField(options, t, selectedKey = null) {
  if (!options.length) return null;
  const select = el('select', 't-select t-select--text');
  select.append(new Option(t('diary.form.frequencyUnset'), ''));
  for (const option of options) select.append(new Option(option.label, option.key));
  if (selectedKey) select.value = selectedKey;
  return { element: inlineField(t('diary.form.frequency'), 'form-frequency', select), select };
}

/**
 * The receipt at the top of the form: the activity's colour and its name, so a
 * sub-activity or a custom label never leaves "what am I editing?" open.
 *
 * A stored entry also gets a way out of a wrong choice: the type is a decision
 * the participant made earlier, and "this is the wrong activity" must not cost a
 * delete and a retype. `onChange` hands over to the catalogue, which keeps this
 * entry's day and times (`ui/panelCommands.js`). A new entry passes nothing -
 * there the catalogue was one step ago.
 *
 * @param {{ name: string, color?: string | null }} entry
 * @param {{
 *   t?: ((key: string, params?: Record<string, string | number>) => string) | null,
 *   onChange?: (() => void) | null,
 * }} [options] `t` names the action; the visible word is one verb, and what it
 *   changes is only clear from the name beside it, so the accessible name says
 *   both.
 * @returns {HTMLElement}
 */
export function chosenEntry(entry, { t = null, onChange = null } = {}) {
  const node = el('div', 't-chosen');
  const swatch = el('span', 't-pat');
  swatch.setAttribute('aria-hidden', 'true');
  if (entry.color) swatch.style.background = entry.color;
  node.append(swatch, el('span', 't-chosen__text', entry.name));
  if (onChange && t) {
    const button = el('button', 't-btn t-btn--ghost t-btn--sm t-chosen__change', t('diary.form.changeType'));
    button.type = 'button';
    button.setAttribute('aria-label', t('diary.form.changeTypeLabel', { name: entry.name }));
    button.addEventListener('click', onChange);
    node.append(button);
  }
  return node;
}
