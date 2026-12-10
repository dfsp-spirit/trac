// @ts-check
/**
 * The optional participant feedback dialog (issue #186).
 *
 * One text area and one optional topic. The text is stored without a participant
 * id, which the dialog says plainly; the server never closes the diary because
 * of a submission, so this is never a decision like skipping.
 *
 * The client generates one UUID per attempt, so a retry after a lost response
 * finds the stored row instead of duplicating the message.
 */
import {
  FEEDBACK_CATEGORY_CODES,
  MIN_FEEDBACK_MESSAGE_CHARS,
  categoryHintKey,
  feedbackPayload,
  isFeedbackMessageLongEnough,
} from '../domain/feedback.js';
import { newUuid } from '../domain/uuid.js';
import { button, el, icon } from './dom.js';
import { describeError } from './messages.js';
import { showAlert } from './notice.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   root: HTMLElement,
 *   t: Translator,
 *   getContext: () => {
 *     stage?: string,
 *     viewportClass?: string,
 *     language?: string,
 *     appVersion?: string,
 *   },
 *   onSubmit: (body: Record<string, string>) => Promise<void>,
 * }} deps
 */
export function createFeedbackDialog({ root, t, getContext, onSubmit }) {
  const dialog = el('dialog', 't-modal t-modal--centred');
  dialog.id = 'feedback-dialog';

  const head = el('div', 't-modal__head');
  const title = el('h2');
  title.id = 'feedback-title';
  const closeButton = el('button', 't-icon-btn');
  closeButton.type = 'button';
  closeButton.append(icon(['M6 6l12 12M18 6L6 18']));
  head.append(title, closeButton);

  const body = el('div', 't-modal__body');
  const intro = el('p');
  const privacy = el('p', 't-hint');

  const categoryField = el('div', 't-field');
  const categoryLabel = el('label', 't-label');
  categoryLabel.htmlFor = 'feedback-category';
  const category = el('select', 't-select t-select--text');
  category.id = 'feedback-category';
  categoryField.append(categoryLabel, category);

  const messageField = el('div', 't-field');
  const messageLabel = el('label', 't-label');
  messageLabel.htmlFor = 'feedback-message';
  // What details would help for the chosen topic: the reason is more useful to
  // us than a rating, and a concrete question is easier to answer than "write
  // something".
  const messagePrompt = el('p', 't-hint t-feedback__prompt');
  messagePrompt.id = 'feedback-prompt';
  const message = el('textarea', 't-input');
  message.id = 'feedback-message';
  message.rows = 6;
  message.maxLength = 2000;
  message.setAttribute('aria-describedby', messagePrompt.id);
  const messageHint = el('p', 't-hint');
  // The too-short complaint. Inline and hidden again as soon as the message is
  // long enough, so it can never linger over text that satisfies it.
  const messageError = el('p', 't-hint t-feedback__error');
  messageError.setAttribute('role', 'alert');
  messageError.hidden = true;
  messageField.append(messageLabel, messagePrompt, message, messageHint, messageError);

  body.append(intro, privacy, categoryField, messageField);

  const foot = el('div', 't-modal__foot');
  // Styled by `syncState` instead of `button()`: until the message is long
  // enough the control must not read as the call to action, but it stays
  // pressable so pressing it can explain what is missing.
  const send = el('button', 't-btn t-btn--block');
  send.id = 'feedback-send';
  send.type = 'button';
  send.addEventListener('click', () => void submit());
  const cancel = button('secondary', '', () => close());
  foot.append(send, cancel);

  dialog.append(head, body, foot);
  dialog.setAttribute('aria-labelledby', title.id);
  root.append(dialog);

  let busy = false;
  /** Whether the participant has tried to send a too-short message. */
  let complained = false;
  /** @type {'menu' | 'topbar' | 'prompt'} */
  let source = 'menu';
  let clientUuid = newUuid();

  /** @param {boolean} show */
  function showComplaint(show) {
    messageError.hidden = !show;
    messageField.classList.toggle('t-field--invalid', show);
    if (show) message.setAttribute('aria-invalid', 'true');
    else message.removeAttribute('aria-invalid');
  }

  function syncState() {
    const enough = isFeedbackMessageLongEnough(message.value);
    // A message that satisfies the rule withdraws the complaint, so the button
    // is the only thing that has to change while typing.
    if (enough) complained = false;
    showComplaint(complained);
    send.classList.toggle('t-btn--primary', enough);
    send.classList.toggle('t-btn--secondary', !enough);
    send.disabled = busy;
  }

  function syncHint() {
    messagePrompt.textContent = t(categoryHintKey(category.value));
  }

  function render() {
    const selectedCategory = category.value;
    closeButton.setAttribute('aria-label', t('diary.shell.close'));
    title.textContent = t('diary.feedback.title');
    intro.textContent = t('diary.feedback.intro');
    privacy.textContent = t('diary.feedback.privacy');
    categoryLabel.textContent = t('diary.feedback.categoryLabel');
    messageLabel.textContent = t('diary.feedback.messageLabel');
    messageHint.textContent = t('diary.feedback.messageHint');
    messageError.textContent = t('diary.feedback.needMore', {
      min: MIN_FEEDBACK_MESSAGE_CHARS,
    });
    send.textContent = busy ? t('diary.feedback.sending') : t('diary.feedback.send');
    cancel.textContent = t('diary.feedback.cancel');

    category.replaceChildren();
    const none = el('option', null, t('diary.feedback.categoryNone'));
    none.value = '';
    category.append(none);
    for (const entry of FEEDBACK_CATEGORY_CODES) {
      const option = el('option', null, t(entry.key));
      option.value = entry.id;
      category.append(option);
    }
    category.value = selectedCategory;
    syncHint();
    syncState();
  }

  async function submit() {
    if (busy) return;
    if (!isFeedbackMessageLongEnough(message.value)) {
      complained = true;
      syncState();
      message.focus();
      return;
    }
    const context = getContext();
    const bodyPayload = feedbackPayload({
      clientUuid,
      message: message.value,
      category: category.value,
      source,
      stage: context.stage,
      viewportClass: context.viewportClass,
      language: context.language,
      appVersion: context.appVersion,
    });
    busy = true;
    render();
    try {
      await onSubmit(bodyPayload);
      close();
    } catch (error) {
      busy = false;
      render();
      const failure = /** @type {{ code?: string | null, detail?: Record<string, unknown> }} */ (error);
      const described = describeError(t, failure.code, failure.detail || {});
      showAlert(
        body,
        { title: described.title || t('diary.feedback.failed'), text: described.text },
        { prepend: true }
      ).focus();
    }
  }

  function close() {
    if (dialog.open) dialog.close();
    busy = false;
  }

  closeButton.addEventListener('click', () => close());
  dialog.addEventListener('cancel', () => close());
  category.addEventListener('change', () => {
    syncHint();
    syncState();
  });
  message.addEventListener('input', syncState);

  return {
    /** @param {'menu' | 'topbar' | 'prompt'} [nextSource] */
    open(nextSource = 'menu') {
      source = nextSource;
      clientUuid = newUuid();
      message.value = '';
      category.value = '';
      complained = false;
      body.querySelector('.t-notice')?.remove();
      busy = false;
      render();
      if (!dialog.open) dialog.showModal();
      message.focus();
    },
    close,
    destroy() {
      dialog.remove();
    },
  };
}
