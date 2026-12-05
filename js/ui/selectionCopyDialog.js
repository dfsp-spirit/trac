// @ts-check
/**
 * The selection-copy dialog: tick the days to copy or move the chosen activities
 * onto, read what will be added and replaced, then send.
 *
 * The selected rows are shown as a receipt above the target chips; the preview
 * names every row that would be replaced, which is what makes the destructive
 * part safe without a second confirmation (the toast offers the undo). A day
 * that carries nothing but the selection cannot receive it, so it is marked as
 * the source and left out of the study's day-group shortcuts.
 */
import { ownCounts } from '../domain/dayCopy.js';
import { planSelectionCopy } from '../domain/selectionCopy.js';
import { sourceDays } from '../domain/selectionSet.js';
import { el, icon } from './dom.js';
import { dayChips } from './formFields.js';
import { describeError } from './messages.js';
import { showAlert } from './notice.js';
import { renderTargetShortcuts } from './copyDayShortcuts.js';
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
 *   onCopy: (body: { client_uuids: string[], target_day_indexes: number[], move_sources?: boolean }) => Promise<any>,
 *   onCopied: (result: any, context: { plan: import('../domain/selectionCopy.js').CopySelectionTarget[], days: ApiDiary['days'], language: string, mode: 'copy' | 'move' }) => void,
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
  /** @type {'copy' | 'move'} */
  let mode = 'copy';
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

  /** Days that carry nothing but the selection: they cannot receive it. */
  function blockedDays() {
    const touched = new Set(sourceDays(sources));
    return [...touched].filter((day) =>
      sources.every((activity) => activity.day_label_index === day)
    );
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
      mode,
    });
    hint.textContent = text;
    hint.hidden = text === '';

    if (!submit) return;
    const accepted = plan.filter((target) => target.status === 'copied');
    const replaced = accepted.reduce((sum, target) => sum + target.replaces.length, 0);
    submit.disabled = busy || accepted.length === 0;
    if (mode === 'move') {
      submit.textContent = replaced
        ? t('diary.selection.moveSubmitReplace', { count: replaced })
        : t('diary.selection.moveSubmit');
    } else {
      submit.textContent = replaced
        ? t('diary.selection.copySubmitReplace', { count: replaced })
        : t('diary.selection.copySubmit');
    }
  }

  function render() {
    const current = getDiary();
    if (!current) return;
    const language = getLanguage();
    const dayStart = current.study.day_start_minutes || 0;

    title.textContent =
      mode === 'move'
        ? t('diary.selection.moveTitle')
        : t('diary.selection.copyTitle');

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
    fieldset.append(
      el(
        'legend',
        null,
        mode === 'move'
          ? t('diary.selection.moveTargets')
          : t('diary.selection.copyTargets')
      )
    );
    const blocked = blockedDays();
    const filled = [...ownCounts(current).keys()];
    const chips = dayChips(current.days, language, {
      filled,
      source: blocked,
      filledLabel: t('diary.copy.chipFilled'),
      sourceLabel: t('diary.copy.chipSource'),
    });
    chipInputs = chips.inputs;
    for (const input of chipInputs) input.addEventListener('change', updatePreview);
    const shortcuts = renderTargetShortcuts({
      groups: current.day_groups,
      excludeDays: blocked,
      inputs: chipInputs,
      t,
      language,
      defaultLanguage: current.study.default_language,
    });
    if (shortcuts) fieldset.append(shortcuts);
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
        ...(mode === 'move' ? { move_sources: true } : {}),
      });
      const copied = (result?.results || []).some(
        (/** @type {any} */ item) => item.status === 'copied'
      );
      if (!copied) {
        // The local planner and the server can disagree after a stale read; keep
        // the dialog and the selection instead of pretending something happened.
        busy = false;
        showNotice(
          mode === 'move' ? t('diary.selection.moveFailed') : t('diary.selection.copyFailed'),
          t('diary.selection.nothingCopied')
        );
        updatePreview();
        return;
      }
      const context = { plan, days: current.days, language: getLanguage(), mode };
      close();
      onCopied(result, context);
    } catch (error) {
      busy = false;
      const failure = /** @type {{ code?: string | null, detail?: Record<string, unknown> }} */ (error);
      const described = describeError(t, failure.code, failure.detail || {});
      showNotice(
        mode === 'move' ? t('diary.selection.moveFailed') : t('diary.selection.copyFailed'),
        described.text
      );
      updatePreview();
    }
  }

  closeButton.addEventListener('click', () => close());
  dialog.addEventListener('cancel', () => close());

  return {
    /** @param {{ activities: ApiActivity[], mode?: 'copy' | 'move' }} input */
    open({ activities, mode: nextMode = 'copy' }) {
      const current = getDiary();
      if (!current || current.study.submitted_at || !activities.length) return;
      sources = activities;
      mode = nextMode;
      busy = false;
      chipInputs = [];
      render();
      if (!dialog.open) dialog.showModal();
      // The first chip that can actually be a target: a blocked source day is
      // disabled and cannot take focus.
      (chipInputs.find((input) => !input.disabled) || chipInputs[0])?.focus();
    },
    close,
    destroy() {
      close();
      dialog.remove();
    },
  };
}
