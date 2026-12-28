// @ts-check
/**
 * Review and submit (D32).
 *
 * A centred modal with two deliberate steps: the week, then "this is final".
 * The modal does not replace the middle column - reviewing is a focused task,
 * and swapping the timeline out would add a third state to it for no gain.
 *
 * The component owns no application state. It is handed a diary, renders it,
 * and calls back: `onEdit` when a day should be opened on the timeline, and
 * `onSubmit` for the one irreversible action. Whether the diary may be
 * submitted is decided in domain/review.js, and confirmed by the server.
 */
import { formatClock } from '../domain/time.js';
import { review } from '../domain/review.js';
import { describeError } from './messages.js';
import { showAlert } from './notice.js';
import { createReviewFoot } from './reviewFoot.js';
import { renderReviewList } from './reviewList.js';
import { durationText } from './formFields.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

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
 * @param {string} path SVG path data for a 24x24 stroke icon.
 * @returns {SVGSVGElement}
 */
function icon(path) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 't-icon');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const shape = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  shape.setAttribute('d', path);
  svg.append(shape);
  return svg;
}

/**
 * @param {{
 *   root: HTMLElement,
 *   t: Translator,
 *   onEdit: (dayIndex: number) => void,
 *   onSubmit: () => Promise<unknown>,
 *   canSkip?: () => boolean,
 *   onSkip?: () => void,
 * }} deps `canSkip`/`onSkip` wire the optional skip route in the
 *   incomplete-submit notice to the study settings and skip dialog.
 */
export function createReviewModal({
  root,
  t,
  onEdit,
  onSubmit,
  canSkip = () => false,
  onSkip = () => {},
}) {
  // Below 1200px the modal is the screen; above it, this is the centred card.
  const dialog = el('dialog', 't-modal t-modal--centred');
  dialog.id = 'review-dialog';

  const head = el('div', 't-modal__head');
  const backButton = el('button', 't-icon-btn');
  backButton.type = 'button';
  backButton.hidden = true;
  // Translated by the document-wide pass, so a language switch reaches it too.
  backButton.setAttribute('data-i18n-aria-label', 'diary.review.back');
  backButton.append(icon('M15 6l-6 6 6 6'));

  const titles = el('div', 't-modal__titles');
  const title = el('h2');
  title.id = 'review-title';
  const stepNote = el('span', 't-modal__step');
  titles.append(title, stepNote);

  const closeButton = el('button', 't-icon-btn');
  closeButton.type = 'button';
  closeButton.setAttribute('data-i18n-aria-label', 'diary.shell.close');
  closeButton.append(icon('M6 6l12 12M18 6L6 18'));
  head.append(backButton, titles, closeButton);

  const body = el('div', 't-modal__body');
  const noticeHost = el('div');
  // What the study asks for, said once, before the per-day numbers that assume
  // it. The diary never states the target; only how far from it a day is.
  const lead = el('div', 't-review__requirement');
  const content = el('div');
  body.append(noticeHost, lead, content);

  const foot = el('div', 't-modal__foot');
  dialog.append(head, body, foot);
  dialog.setAttribute('aria-labelledby', title.id);
  root.append(dialog);

  const reviewFoot = createReviewFoot({
    t,
    onConfirm: () => renderConfirm(),
    onBlocked: () => {
      if (!model) return;
      showIncompleteNotice(t('diary.review.rejected', { days: model.incompleteLabels.join(', ') }));
    },
  });

  /** @type {import('../domain/review.js').Review | null} */
  let model = null;
  /** @type {import('../domain/diary.js').ApiDiary | null} */
  let diary = null;
  let busy = false;
  /** The child's name in the title; '' outside a proxy study. */
  let subjectName = '';
  /** Whether this diary was just filled from a sibling's copy. */
  let seeded = false;

  /**
   * @param {string} heading
   * @param {string} [text]
   * @param {Node[]} [extra]
   */
  function showNotice(heading, text, extra = []) {
    // A retry replaces the box; a repeat of the same sentence is flashed, since
    // it would otherwise look like the press was never received.
    showAlert(noticeHost, { title: heading, text, extra }).focus();
  }

  /** @param {string} text */
  function showIncompleteNotice(text) {
    const extra = [];
    if (canSkip()) {
      extra.push(el('p', null, t('diary.review.skipHint')));
      const skip = el('button', 't-btn t-btn--ghost t-btn--sm t-review__skip');
      skip.type = 'button';
      skip.textContent = t('diary.review.skipAction');
      skip.addEventListener('click', () => onSkip());
      extra.push(skip);
    }
    showNotice(t('diary.review.rejectedTitle'), text, extra);
  }

  function clearNotice() {
    noticeHost.replaceChildren();
  }

  /**
   * "Each day needs at least 8 h (480 min) of activities." - the minute figure
   * beside the hours, because the per-day state and the rail say how many
   * minutes are still to add. Plus how to read the bars below, which run left to
   * right rather than downwards as in the diary.
   *
   * A study with `min_coverage` 0 still requires *something* on every day: a day
   * without a single entry is not complete (`meetsRequirement`), so the sentence
   * says that instead of implying that nothing is needed.
   */
  function renderLead() {
    if (!diary) return;
    lead.hidden = false;
    const required = diary.timeline.min_coverage || 0;
    const nodes = [
      el(
        'p',
        null,
        required > 0
          ? t('diary.review.requirement', {
              duration: durationText(t, required),
              minutes: required,
            })
          : t('diary.review.noRequirement')
      ),
      el('p', 't-hint', t('diary.review.axisHint')),
    ];
    lead.replaceChildren(...nodes);
  }

  function renderReview() {
    if (!model || !diary) return;
    backButton.hidden = true;
    title.textContent = subjectName
      ? t('diary.review.titleFor', { name: subjectName })
      : t('diary.review.title');
    stepNote.textContent = t('diary.review.step', { current: 1, total: 2 });
    renderLead();

    const dayStart = diary.study.day_start_minutes || 0;
    renderReviewList(content, {
      review: model,
      clock: (minutes) => formatClock(minutes, dayStart),
      onEdit: (dayIndex) => {
        close();
        onEdit(dayIndex);
      },
      t,
    });

    // The foot explains itself: white while days are open, black once the week
    // can be sent - and held back by the acknowledgement when the diary was
    // copied from a sibling.
    foot.replaceChildren(...reviewFoot.render({ ready: model.canSubmit, seeded, subjectName }));
    clearNotice();
  }

  function renderConfirm() {
    if (!model) return;
    backButton.hidden = false;
    title.textContent = t('diary.review.confirmTitle');
    stepNote.textContent = t('diary.review.step', { current: 2, total: 2 });
    // The requirement belongs to the week, not to the final confirmation.
    lead.hidden = true;

    const prose = el('div', 't-prose');
    prose.append(el('p', null, t('diary.review.confirmText', { total: model.totalDays })));
    prose.append(el('p', null, t('diary.review.confirmLocked')));
    content.replaceChildren(prose);

    const yes = el('button', 't-btn t-btn--primary t-btn--block');
    yes.type = 'button';
    yes.textContent = t('diary.review.confirmYes');
    yes.addEventListener('click', () => void send(yes));

    const no = el('button', 't-btn t-btn--secondary t-btn--block');
    no.type = 'button';
    no.textContent = t('diary.review.confirmNo');
    no.addEventListener('click', () => renderReview());

    foot.replaceChildren(yes, no);
    clearNotice();
    no.focus();
  }

  /** @param {HTMLButtonElement} button */
  async function send(button) {
    if (busy) return;
    busy = true;
    button.disabled = true;
    button.textContent = t('diary.review.sending');
    try {
      await onSubmit();
      close();
    } catch (error) {
      busy = false;
      const code = /** @type {{ code?: string | null }} */ (error).code;
      if (code === 'days.incomplete') {
        renderReview();
        showIncompleteNotice(t('diary.review.rejectedServer'));
      } else {
        renderConfirm();
        const described = describeError(t, code);
        showNotice(described.title, described.text);
      }
    }
  }

  function close() {
    if (dialog.open) dialog.close();
    busy = false;
  }

  backButton.addEventListener('click', () => renderReview());
  closeButton.addEventListener('click', () => close());
  dialog.addEventListener('cancel', () => close());

  return {
    /**
     * @param {import('../domain/diary.js').ApiDiary} current
     * @param {string} language
     * @param {{ subjectName?: string, seeded?: boolean }} [options] `subjectName`
     *   names the child in the title (proxy studies); `seeded` asks for the
     *   acknowledgement before a copied diary can be sent.
     */
    open(current, language, { subjectName: name = '', seeded: fromCopy = false } = {}) {
      subjectName = String(name || '').trim();
      seeded = fromCopy === true;
      reviewFoot.reset();
      diary = current;
      model = review(current, language);
      renderReview();
      if (!dialog.open) dialog.showModal();
      // Focus the first thing that is actually actionable: the acknowledgement
      // when one is required, otherwise the action button.
      reviewFoot.focusTarget().focus();
    },
    close,
    destroy() {
      dialog.remove();
    },
  };
}
