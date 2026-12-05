// @ts-check
/**
 * The selection-copy dialog: tick the days to copy the chosen activities onto,
 * read what will be added and replaced, then copy.
 *
 * The selected rows are shown as a receipt above the target chips; the preview
 * names every row that would be replaced, which is what makes the destructive
 * part safe without a second confirmation (the toast offers the undo).
 */
import { ownCounts } from '../domain/dayCopy.js';
import { planSelectionCopy } from '../domain/selectionCopy.js';
import { el, icon } from './dom.js';
import { dayChips } from './formFields.js';
import { describeError } from './messages.js';
import { showAlert } from './notice.js';
import { rowLabel, selectionCopyPreview } from './selectionCopyText.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {(key: string, count: number) => string} CountTranslator */
/** @typedef {import('../domain/diary.js').ApiDiary} ApiDiary */
/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */

/**
 * @param {{
 *   root: HTMLElement,
 *   t: Translator,
 *   tCount: CountTranslator,
 *   getDiary: () => ApiDiary | null,
 *   getLanguage: () => string,
 *   onCopy: (body: { client_uuids: string[], target_day_indexes: number[] }) => Promise<any>,
 *   onCopied: (result: any, context: { plan: import('../domain/selectionCopy.js').CopySelectionTarget[], days: ApiDiary['days'], language: string }) => void,
 * }} deps
 */
export function createSelectionCopyDialog({ root, t, tCount, getDiary, getLanguage, onCopy, onCopied }) {
  const dialog = el('dialog', 't-modal t-modal--centred');
  dialog.id = 'selection-copy-dialog';

  const head = el('div', 't-modal__head');
  const title = el('h2');
  title.id = 'selection-copy-title';
  const closeButton = el('button', 't-icon-btn');
  closeButton.type = 'button';
  closeButton.setAttribute('aria-label', t('diary.shell.close'));
  closeButton.append(icon(['M6 6l12 12M18 6L6 18']));
  head.append(title, closeButton);

  const body = el('div', 't-modal__body');
  const foot = el('div', 't-modal__foot');
  dialog.append(head, body, foot);
  dialog.setAttribute('aria-labelledby', title.id);
  root.append(dialog);

  /** @type {ApiActivity[]} */
  let sources = [];
  let busy = false;
  /** @type {HTMLInputElement[]} */
  let chipInputs = [];
  /** @type {HTMLButtonElement | null} */
  let submit = null;
  /** @type {HTMLElement | null} */
  let hint = null;

  function close() {
    if (dialog.open) dialog.close();
    busy = false;
    sources = [];
  }

  /** @returns {number[]} */
  function checkedTargets() {
    return chipInputs.filter((input) => input.checked).map((input) => Number(input.value));
  }

  /**
   * @param {ApiDiary} current
   * @returns {import('../domain/selectionCopy.js').CopySelectionTarget[]}
   */
  function currentPlan(current) {
    if (!sources.length) return [];
    return planSelectionCopy({
      diary: current,
      selectedUuids: sources.map((activity) => activity.client_uuid),
      targetIndexes: checkedTargets(),
      maxOverlap: current.timeline?.max_overlap ?? 2,
    });
  }

  /** @param {string} heading @param {string} text */
  function showNotice(heading, text) {
    // A retry replaces the previous refusal instead of stacking a second copy.
    showAlert(body, { title: heading, text }, { prepend: true }).focus();
  }

  function updatePreview() {
    const current = getDiary();
    if (!current || !hint) return;
    const plan = currentPlan(current);
    const days = current.days;
    const language = getLanguage();
    const text = selectionCopyPreview(t, tCount, {
      plan,
      days,
      language,
      dayStart: current.study.day_start_minutes || 0,
      hasTargets: checkedTargets().length > 0,
    });
    hint.textContent = text;
    hint.hidden = text === '';

    if (!submit) return;
    const accepted = plan.filter((target) => target.status === 'copied');
    const replaced = accepted.reduce((sum, target) => sum + target.replaces.length, 0);
    submit.disabled = busy || accepted.length === 0;
    submit.textContent =
      replaced > 0
        ? t('diary.selection.copySubmitReplace', { count: replaced })
        : t('diary.selection.copySubmit');
  }

  function render() {
    const current = getDiary();
    if (!current) return;
    const language = getLanguage();
    const dayStart = current.study.day_start_minutes || 0;

    title.textContent = t('diary.selection.copyTitle');

    const source = el('div', 't-chosen t-selection-copy__source');
    const text = el('div', 't-chosen__text');
    text.append(
      el('p', 't-selection-copy__count', tCount('diary.selection.copySource', sources.length))
    );
    const names = sources.map((activity) =>
      rowLabel(activity, current.days, language, dayStart)
    );
    const shown =
      names.length > 4
        ? `${names.slice(0, 4).join(', ')}, ${t('diary.selection.andMore', { count: names.length - 4 })}`
        : names.join(', ');
    text.append(el('p', 't-hint', shown));
    source.append(text);

    const fieldset = el('fieldset', 't-days');
    fieldset.append(el('legend', null, t('diary.selection.copyTargets')));
    const filled = [...ownCounts(current).keys()];
    const chips = dayChips(current.days, language, {
      filled,
      filledLabel: t('diary.copy.chipFilled'),
    });
    chipInputs = chips.inputs;
    for (const input of chipInputs) input.addEventListener('change', updatePreview);
    fieldset.append(chips.element);

    const preview = el('p', 't-hint');
    preview.setAttribute('aria-live', 'polite');
    preview.dataset.slot = 'selection-copy-hint';
    hint = preview;
    fieldset.append(preview);

    body.replaceChildren(source, fieldset);

    const primary = el('button', 't-btn t-btn--primary t-btn--block', t('diary.selection.copySubmit'));
    primary.type = 'button';
    primary.dataset.slot = 'selection-copy-submit';
    primary.addEventListener('click', () => void send());
    submit = primary;

    const cancel = el('button', 't-btn t-btn--secondary t-btn--block', t('diary.selection.copyCancel'));
    cancel.type = 'button';
    cancel.addEventListener('click', () => close());
    foot.replaceChildren(primary, cancel);

    updatePreview();
  }

  async function send() {
    const current = getDiary();
    if (!current || busy || !sources.length) return;
    const plan = currentPlan(current);
    const accepted = plan
      .filter((target) => target.status === 'copied')
      .map((target) => target.dayIndex);
    if (!accepted.length) return;

    busy = true;
    updatePreview();
    try {
      const result = await onCopy({
        client_uuids: sources.map((activity) => activity.client_uuid),
        target_day_indexes: accepted,
      });
      const copied = (result?.results || []).some(
        (/** @type {any} */ item) => item.status === 'copied'
      );
      if (!copied) {
        // The local planner and the server can disagree after a stale read; keep
        // the dialog and the selection instead of pretending something happened.
        busy = false;
        showNotice(t('diary.selection.copyFailed'), t('diary.selection.nothingCopied'));
        updatePreview();
        return;
      }
      const context = { plan, days: current.days, language: getLanguage() };
      close();
      onCopied(result, context);
    } catch (error) {
      busy = false;
      const failure = /** @type {{ code?: string | null, detail?: Record<string, unknown> }} */ (error);
      const described = describeError(t, failure.code, failure.detail || {});
      showNotice(t('diary.selection.copyFailed'), described.text);
      updatePreview();
    }
  }

  closeButton.addEventListener('click', () => close());
  dialog.addEventListener('cancel', () => close());

  return {
    /** @param {{ activities: ApiActivity[] }} input */
    open({ activities }) {
      const current = getDiary();
      if (!current || current.study.submitted_at || !activities.length) return;
      sources = activities;
      busy = false;
      chipInputs = [];
      render();
      if (!dialog.open) dialog.showModal();
      chipInputs[0]?.focus();
    },
    close,
    destroy() {
      close();
      dialog.remove();
    },
  };
}
