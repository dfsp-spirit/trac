// @ts-check
/**
 * The bulk activity-change dialog: pick one catalogue row, then write it onto
 * every selected entry. The list is the panel's own (`renderActivityList`), so
 * search, sub-activities and the custom-input marker behave as they do when one
 * entry is edited; only day and times are missing, because a bulk change never
 * moves anything.
 */
import { choiceNeedsText, updateFor } from '../domain/selectionChange.js';
import { el, icon } from './dom.js';
import { renderActivityList } from './activityList.js';
import { field, frequencyField } from './formFields.js';
import { describeError } from './messages.js';
import { showAlert } from './notice.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {(key: string, count: number) => string} CountTranslator */
/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */
/** @typedef {import('./activitySearch.js').SearchHit} SearchHit */

/**
 * @param {{
 *   root: HTMLElement, t: Translator, tCount: CountTranslator,
 *   getEntries: () => import('./activitySearch.js').CatalogueEntry[],
 *   onSend: (updates: Array<Record<string, unknown>>) => Promise<{ result: any, undo: () => Promise<any> }>,
 * }} deps
 * @returns {{
 *   open: (activities: ApiActivity[]) => Promise<{ result: any, undo: () => Promise<any> } | null>,
 *   close: () => void, destroy: () => void,
 * }}
 */
export function createSelectionChangeDialog({ root, t, tCount, getEntries, onSend }) {
  const dialog = el('dialog', 't-modal t-modal--centred');
  dialog.id = 'selection-change-dialog';

  const head = el('div', 't-modal__head');
  const title = el('h2', null, t('diary.selection.changeTitle'));
  title.id = 'selection-change-title';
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
  /** @type {SearchHit | null} */
  let choice = null;
  /** @type {HTMLInputElement | null} */
  let search = null;
  /** @type {HTMLElement | null} */
  let list = null;
  /** @type {HTMLElement | null} */
  let chosen = null;
  /** @type {HTMLButtonElement | null} */
  let submit = null;
  let frequencySelect = /** @type {HTMLSelectElement | null} */ (null);
  let childSelect = /** @type {HTMLSelectElement | null} */ (null);
  let textInput = /** @type {HTMLInputElement | null} */ (null);
  let settle = /** @type {((value: any) => void) | null} */ (null);

  /** @param {any} value */
  function finish(value) {
    const resolve = settle;
    settle = null;
    if (dialog.open) dialog.close();
    busy = false;
    sources = [];
    choice = null;
    resolve?.(value);
  }

  function close() {
    finish(null);
  }

  /** The per-row bodies of the current choice, or the reason it is not ready. */
  function plannedUpdates() {
    if (!choice) return null;
    const input = {
      text: textInput?.value ?? '',
      frequencyKey: frequencySelect?.value || null,
    };
    const child = childSelect
      ? choice.entry.children.find((item) => String(item.code) === childSelect?.value) || null
      : choice.child;
    /** @type {Array<Record<string, unknown>>} */
    const updates = [];
    for (const activity of sources) {
      const built = updateFor(activity.client_uuid, { entry: choice.entry, child }, input);
      if (!built.ok) return built;
      updates.push(
        /** @type {{ ok: true, update: Record<string, unknown> }} */ (built).update
      );
    }
    return { ok: true, updates };
  }

  function refreshSubmit() {
    if (!submit) return;
    const planned = plannedUpdates();
    const ready = !busy && planned?.ok === true;
    submit.disabled = !ready;
    submit.textContent = busy
      ? t('diary.selection.changing')
      : tCount('diary.selection.changeSubmit', sources.length);
  }

  /** The options the chosen row brings: a sub-activity, a frequency, own words. */
  function renderChosen() {
    if (!chosen) return;
    chosen.replaceChildren();
    frequencySelect = null;
    childSelect = null;
    textInput = null;
    if (!choice) {
      chosen.hidden = true;
      refreshSubmit();
      return;
    }

    const { entry } = choice;
    chosen.hidden = false;
    const name = el('p', 't-chosen__text', choice.child ? choice.child.name : entry.name);
    chosen.append(name);
    if (choice.child) chosen.append(el('p', 't-hint', entry.name));

    if (entry.children.length) {
      const select = el('select', 't-select t-select--text');
      select.append(new Option(t('diary.form.chooseOption'), ''));
      for (const child of entry.children) {
        select.append(new Option(child.name, String(child.code)));
      }
      select.value = choice.child ? String(choice.child.code) : '';
      const wrapper = field(t('diary.form.option'), 'selection-change-child', select);
      chosen.append(wrapper);
      childSelect = select;
      select.addEventListener('change', () => {
        const current = /** @type {SearchHit} */ (choice);
        choice = { ...current, child: selectedChild() };
        // The free-text field belongs to the chosen row, so the box is rebuilt;
        // the select keeps its value because it is derived from `choice.child`.
        renderChosen();
        childSelect?.focus();
      });
    }

    const frequency = frequencyField(entry.frequencyOptions, t);
    if (frequency) {
      chosen.append(frequency.element);
      frequencySelect = frequency.select;
      frequencySelect.addEventListener('change', refreshSubmit);
    }

    if (choiceNeedsText(entry, choice.child)) {
      const input = el('input', 't-input');
      input.type = 'text';
      input.maxLength = 200;
      input.autocomplete = 'off';
      chosen.append(field(t('diary.form.what'), 'selection-change-text', input));
      textInput = input;
      input.addEventListener('input', refreshSubmit);
      input.focus();
    }

    refreshSubmit();
  }

  function selectedChild() {
    if (!choice || !childSelect?.value) return null;
    const value = childSelect?.value ?? '';
    return choice.entry.children.find((item) => String(item.code) === value) || null;
  }

  function renderList() {
    if (!list || !search) return;
    renderActivityList(list, {
      entries: getEntries(),
      query: search.value,
      t,
      onChoose: (hit) => {
        choice = hit;
        renderChosen();
        chosen?.scrollIntoView({ block: 'nearest' });
      },
    });
  }

  function render() {
    title.textContent = t('diary.selection.changeTitle');

    const hint = el(
      'p',
      't-hint',
      tCount('diary.selection.changeHint', sources.length)
    );

    const input = el('input', 't-input');
    input.type = 'search';
    input.id = 'selection-change-search';
    input.autocomplete = 'off';
    input.placeholder = t('diary.selection.changeSearch');
    input.setAttribute('aria-label', t('diary.selection.changeSearch'));
    input.addEventListener('input', renderList);

    const results = el('div', 't-selection-change__list');
    results.id = 'selection-change-list';

    const picked = el('div', 't-selection-change__picked');
    picked.hidden = true;

    body.replaceChildren(hint, input, results, picked);
    search = input;
    list = results;
    chosen = picked;
    // A previous choice belongs to a previous selection.
    choice = null;
    renderList();
    renderChosen();

    const primary = el('button', 't-btn t-btn--primary t-btn--block');
    primary.type = 'button';
    primary.dataset.slot = 'selection-change-submit';
    primary.textContent = tCount('diary.selection.changeSubmit', sources.length);
    primary.disabled = true;
    primary.addEventListener('click', () => void send());
    submit = primary;

    const cancel = el('button', 't-btn t-btn--secondary t-btn--block', t('diary.selection.copyCancel'));
    cancel.type = 'button';
    cancel.addEventListener('click', () => close());
    foot.replaceChildren(primary, cancel);
  }

  /**
   * Stay open with the reason, so a refused change costs neither the pick nor the query.
   * @param {string} text
   */
  function showFailure(text) {
    busy = false;
    showAlert(body, { title: t('diary.selection.changeFailed'), text }, { prepend: true }).focus();
    refreshSubmit();
  }

  async function send() {
    const planned = plannedUpdates();
    if (!planned || !planned.ok || busy) return;
    busy = true;
    refreshSubmit();
    try {
      const outcome = await onSend(planned.updates);
      const changed = outcome?.result?.updated?.length || 0;
      if (!changed) {
        // The local catalogue and the server's can disagree after a stale read.
        const skipped = outcome?.result?.skipped?.[0];
        showFailure(
          skipped
            ? describeError(t, skipped.code, {}).text
            : t('diary.selection.changeNothing')
        );
        return;
      }
      finish(outcome);
    } catch (error) {
      const failure = /** @type {{ code?: string | null, detail?: Record<string, unknown> }} */ (error);
      showFailure(describeError(t, failure.code, failure.detail || {}).text);
    }
  }

  closeButton.addEventListener('click', () => close());
  dialog.addEventListener('cancel', () => close());

  return {
    open(activities) {
      if (!activities.length) return Promise.resolve(null);
      if (dialog.open) finish(null);
      sources = activities;
      busy = false;
      render();
      dialog.showModal();
      search?.focus();
      return new Promise((resolve) => {
        settle = /** @type {(value: any) => void} */ (resolve);
      });
    },
    close,
    destroy() {
      finish(null);
      dialog.remove();
    },
  };
}
