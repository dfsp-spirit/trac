// @ts-check
/**
 * The inline questionnaire view (part of the `tasks` stage).
 *
 * Sections are visual groups only: one form, one submission, no flow control.
 * The server validates the same rules again; this copy exists to give the
 * participant immediate feedback.
 */
import {
  inlineAnswerErrorText,
  validateInlineAnswers,
} from '../../domain/inlineQuestionnaire.js';
import { button, el } from '../dom.js';
import { notice } from '../notice.js';
import { renderPage } from '../page.js';

/**
 * @param {any} question
 * @param {(key: string, params?: Record<string, string | number>) => string} t
 * @returns {HTMLElement}
 */
function questionLabel(question, t) {
  const label = el('span', null, question.text || question.question_key);
  if (question.required) {
    label.append(el('span', 't-inline-required', ` (${t('diary.stage.inlineRequired')})`));
  }
  return label;
}

/**
 * @param {any} question
 * @param {(key: string, params?: Record<string, string | number>) => string} t
 * @returns {HTMLElement}
 */
function buildChoiceGroup(question, t) {
  const group = el('fieldset', 't-inline-question');
  group.dataset.questionKey = question.question_key;
  if (question.required) group.setAttribute('aria-required', 'true');
  const legend = el('legend', 't-inline-question__label');
  legend.append(questionLabel(question, t));
  group.append(legend);

  const options = el('div', 't-inline-options');
  const values =
    question.type === 'scale_5'
      ? ['1', '2', '3', '4', '5'].map((value) => ({
          key: value,
          label: question.labels?.[value] ? `${value} – ${question.labels[value]}` : value,
        }))
      : (question.options || []).map((/** @type {any} */ option) => ({
          key: option.key,
          label: option.label,
        }));

  for (const option of values) {
    const label = el('label', 't-inline-option');
    const input = el('input', 't-inline-option__input');
    input.type = 'radio';
    input.name = question.question_key;
    input.value = option.key;
    label.append(input, el('span', null, option.label));
    options.append(label);
  }
  group.append(options);
  return group;
}

/**
 * @param {any} question
 * @param {(key: string, params?: Record<string, string | number>) => string} t
 * @returns {HTMLElement}
 */
function buildInputQuestion(question, t) {
  const wrapper = el('div', 't-field t-inline-question');
  wrapper.dataset.questionKey = question.question_key;
  const inputId = `inline-q-${question.question_key}`;
  const label = el('label');
  label.htmlFor = inputId;
  label.append(questionLabel(question, t));
  wrapper.append(label);

  if (question.type === 'number') {
    const input = el('input', 't-input');
    input.id = inputId;
    input.type = 'number';
    input.step = '1';
    input.inputMode = 'numeric';
    input.name = question.question_key;
    if (Number.isInteger(question.min)) input.min = String(question.min);
    if (Number.isInteger(question.max)) input.max = String(question.max);
    if (question.required) input.setAttribute('aria-required', 'true');
    wrapper.append(input);
  } else {
    const textarea = el('textarea', 't-input t-inline-textarea');
    textarea.id = inputId;
    textarea.name = question.question_key;
    textarea.rows = 3;
    if (Number.isInteger(question.max_length)) {
      textarea.maxLength = question.max_length;
    }
    if (question.required) textarea.setAttribute('aria-required', 'true');
    wrapper.append(textarea);
  }
  return wrapper;
}

/**
 * @param {HTMLElement} host
 * @param {{
 *   session: any,
 *   task: any,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   onBack: () => void,
 *   onSubmit: (answers: Record<string, string | number>) => Promise<void>,
 * }} view
 */
export function renderInlineQuestionnaire(host, { session, task, t, onBack, onSubmit }) {
  const failureSlot = el('div');
  const form = el('form', 't-inline-form');
  form.noValidate = true;
  /** @type {Map<string, { node: HTMLElement, control: HTMLElement | null }>} */
  const questionNodes = new Map();
  /** @type {Map<string, any>} */
  const questionByKey = new Map();

  for (const section of Array.isArray(task.sections) ? task.sections : []) {
    const sectionNode = el('fieldset', 't-inline-section');
    if (section.title) {
      sectionNode.append(el('legend', 't-inline-section__title', section.title));
    }
    for (const question of Array.isArray(section.questions) ? section.questions : []) {
      const isChoice =
        question.type === 'scale_5' || question.type === 'single_choice';
      const node = isChoice
        ? buildChoiceGroup(question, t)
        : buildInputQuestion(question, t);
      const control = /** @type {HTMLElement | null} */ (
        node.querySelector('input, textarea')
      );
      questionNodes.set(question.question_key, { node, control });
      questionByKey.set(question.question_key, question);
      sectionNode.append(node);
    }
    form.append(sectionNode);
  }

  const back = button('secondary', t('diary.stage.inlineBack'), () => onBack());
  const submit = button('primary', t('diary.stage.inlineSubmit'), () => void submitForm());
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    void submitForm();
  });

  renderPage(host, {
    eyebrow: session.study_name,
    title: task.name,
    lead: task.description || null,
    body: [failureSlot, form],
    actions: [back, submit],
  });

  async function submitForm() {
    failureSlot.replaceChildren();
    for (const { node } of questionNodes.values()) {
      node.classList.remove('t-inline-question--invalid');
    }

    const formData = new FormData(form);
    /** @type {Record<string, string>} */
    const rawValues = {};
    for (const key of questionByKey.keys()) {
      const value = formData.get(key);
      rawValues[key] = typeof value === 'string' ? value : '';
    }

    const result = validateInlineAnswers(task.sections || [], rawValues);
    if (!result.valid) {
      const firstError = result.errors[0];
      for (const error of result.errors) {
        questionNodes.get(error.questionKey)?.node.classList.add('t-inline-question--invalid');
      }
      const question = questionByKey.get(firstError.questionKey);
      failureSlot.append(
        notice({
          title: t('diary.stage.inlineValidationTitle'),
          text: `${question?.text || firstError.questionKey}: ${inlineAnswerErrorText(firstError, t)}`,
        })
      );
      questionNodes.get(firstError.questionKey)?.control?.focus();
      return;
    }

    submit.disabled = true;
    back.disabled = true;
    submit.textContent = t('diary.stage.inlineSubmitting');
    try {
      await onSubmit(result.answers);
    } catch {
      submit.disabled = false;
      back.disabled = false;
      submit.textContent = t('diary.stage.inlineSubmit');
      failureSlot.append(
        notice({
          title: t('diary.stage.failedTitle'),
          text: t('diary.stage.inlineSubmitFailed'),
        })
      );
    }
  }
}
