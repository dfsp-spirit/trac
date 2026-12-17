// @ts-check
/**
 * Pure helpers for inline questionnaire tasks.
 *
 * Mirrors the server-side rules in `inline_tasks.py` so the participant gets
 * immediate feedback, while the server remains the authority on what is valid
 * and what is stored.
 */

/** @param {any} task @returns {boolean} */
export function isInlineTask(task) {
  return task?.task_type === 'inline_questionnaire';
}

/**
 * @typedef {{ code: string, questionKey: string, min?: number, max?: number }} InlineAnswerError
 * @typedef {{ valid: boolean, answers: Record<string, string | number>, errors: InlineAnswerError[] }} InlineValidationResult
 */

/**
 * Validate the raw form values against a task's sections.
 *
 * @param {Array<{ questions?: Array<any> }>} sections
 * @param {Record<string, string | number | null | undefined>} rawValues
 * @returns {InlineValidationResult}
 */
export function validateInlineAnswers(sections, rawValues) {
  /** @type {Record<string, string | number>} */
  const answers = {};
  /** @type {InlineAnswerError[]} */
  const errors = [];
  const values = rawValues || {};

  for (const section of Array.isArray(sections) ? sections : []) {
    for (const question of Array.isArray(section?.questions) ? section.questions : []) {
      const key = question?.question_key;
      if (typeof key !== 'string' || !key) continue;
      const raw = values[key];
      const isEmpty =
        raw === undefined ||
        raw === null ||
        (typeof raw === 'string' && raw.trim() === '');

      if (isEmpty) {
        if (question.required) {
          errors.push({ code: 'required', questionKey: key });
        }
        continue;
      }

      if (question.type === 'scale_5') {
        const number = Number(raw);
        if (!Number.isInteger(number) || number < 1 || number > 5) {
          errors.push({ code: 'scale_invalid', questionKey: key });
          continue;
        }
        answers[key] = number;
      } else if (question.type === 'single_choice') {
        const optionKeys = (question.options || []).map((/** @type {any} */ option) => option.key);
        if (typeof raw !== 'string' || !optionKeys.includes(raw)) {
          errors.push({ code: 'choice_invalid', questionKey: key });
          continue;
        }
        answers[key] = raw;
      } else if (question.type === 'number') {
        const text = String(raw).trim();
        if (!/^-?\d+$/.test(text)) {
          errors.push({ code: 'number_invalid', questionKey: key });
          continue;
        }
        const number = Number(text);
        if (!Number.isSafeInteger(number)) {
          errors.push({ code: 'number_invalid', questionKey: key });
          continue;
        }
        if (Number.isInteger(question.min) && number < question.min) {
          errors.push({ code: 'number_min', questionKey: key, min: question.min });
          continue;
        }
        if (Number.isInteger(question.max) && number > question.max) {
          errors.push({ code: 'number_max', questionKey: key, max: question.max });
          continue;
        }
        answers[key] = number;
      } else if (question.type === 'text') {
        if (typeof raw !== 'string') {
          errors.push({ code: 'text_invalid', questionKey: key });
          continue;
        }
        const text = raw.trim();
        const max = Number.isInteger(question.max_length) ? question.max_length : 2000;
        if (text.length > max) {
          errors.push({ code: 'text_too_long', questionKey: key, max });
          continue;
        }
        answers[key] = text;
      }
    }
  }

  return { valid: errors.length === 0, answers, errors };
}

/**
 * Translate one validation error into a participant-facing sentence.
 *
 * @param {InlineAnswerError} error
 * @param {(key: string, params?: Record<string, string | number>) => string} t
 * @returns {string}
 */
export function inlineAnswerErrorText(error, t) {
  if (error.code === 'required') return t('diary.stage.inlineErrorRequired');
  if (error.code === 'scale_invalid') return t('diary.stage.inlineErrorScale');
  if (error.code === 'choice_invalid') return t('diary.stage.inlineErrorChoice');
  if (error.code === 'number_invalid') return t('diary.stage.inlineErrorNumber');
  if (error.code === 'number_min') {
    return t('diary.stage.inlineErrorMin', { min: error.min ?? 0 });
  }
  if (error.code === 'number_max') {
    return t('diary.stage.inlineErrorMax', { max: error.max ?? 0 });
  }
  if (error.code === 'text_too_long') {
    return t('diary.stage.inlineErrorTooLong', { max: error.max ?? 2000 });
  }
  return t('diary.stage.inlineErrorRequired');
}
