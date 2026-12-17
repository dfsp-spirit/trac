import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  inlineAnswerErrorText,
  isInlineTask,
  validateInlineAnswers,
} from '../../src/js/domain/inlineQuestionnaire.js';
import { taskState, TASK_OPEN } from '../../src/js/domain/externalTasks.js';

const SECTIONS = [
  {
    title: 'About you',
    questions: [
      {
        question_key: 'age',
        type: 'number',
        text: 'Age',
        required: true,
        min: 18,
        max: 120,
      },
      {
        question_key: 'education',
        type: 'single_choice',
        text: 'Education',
        required: true,
        options: [
          { key: 'school', label: 'School' },
          { key: 'university', label: 'University' },
        ],
      },
    ],
  },
  {
    title: 'Feedback',
    questions: [
      {
        question_key: 'clarity',
        type: 'scale_5',
        text: 'Clear',
        required: true,
      },
      {
        question_key: 'improve',
        type: 'text',
        text: 'Improve',
        required: false,
        max_length: 10,
      },
    ],
  },
];

test('valid answers are converted to typed values and optional blanks dropped', () => {
  const result = validateInlineAnswers(SECTIONS, {
    age: '34',
    education: 'university',
    clarity: '4',
    improve: '  More room ',
  });
  assert.equal(result.valid, true);
  assert.deepEqual(result.answers, {
    age: 34,
    education: 'university',
    clarity: 4,
    improve: 'More room',
  });

  const minimal = validateInlineAnswers(SECTIONS, {
    age: '21',
    education: 'school',
    clarity: '1',
    improve: '   ',
  });
  assert.equal(minimal.valid, true);
  assert.deepEqual(minimal.answers, { age: 21, education: 'school', clarity: 1 });
});

test('required, type, range, choice and length rules produce errors', () => {
  const missing = validateInlineAnswers(SECTIONS, {});
  assert.equal(missing.valid, false);
  assert.deepEqual(
    missing.errors.map((error) => [error.questionKey, error.code]),
    [
      ['age', 'required'],
      ['education', 'required'],
      ['clarity', 'required'],
    ]
  );

  const wrongTypes = validateInlineAnswers(SECTIONS, {
    age: '34.5',
    education: 'phd',
    clarity: '6',
    improve: 'x'.repeat(11),
  });
  assert.deepEqual(
    wrongTypes.errors.map((error) => [error.questionKey, error.code]),
    [
      ['age', 'number_invalid'],
      ['education', 'choice_invalid'],
      ['clarity', 'scale_invalid'],
      ['improve', 'text_too_long'],
    ]
  );

  const tooYoung = validateInlineAnswers(SECTIONS, {
    age: '12',
    education: 'school',
    clarity: '3',
  });
  assert.equal(tooYoung.errors[0].code, 'number_min');
  assert.equal(tooYoung.errors[0].min, 18);

  const tooOld = validateInlineAnswers(SECTIONS, {
    age: '121',
    education: 'school',
    clarity: '3',
  });
  assert.equal(tooOld.errors[0].code, 'number_max');
  assert.equal(tooOld.errors[0].max, 120);
});

test('error text helper maps codes to locale keys and params', () => {
  const t = (key, params = {}) => `${key}:${JSON.stringify(params)}`;
  assert.equal(
    inlineAnswerErrorText({ code: 'number_min', questionKey: 'age', min: 18 }, t),
    'diary.stage.inlineErrorMin:{"min":18}'
  );
  assert.equal(
    inlineAnswerErrorText({ code: 'text_too_long', questionKey: 'x', max: 10 }, t),
    'diary.stage.inlineErrorTooLong:{"max":10}'
  );
});

test('inline tasks are identified and stay open despite an empty launch URL', () => {
  const task = {
    task_key: 'short_feedback',
    task_type: 'inline_questionnaire',
    is_confirmed: false,
    continuation_url: '',
    locked_reason: null,
  };
  assert.equal(isInlineTask(task), true);
  assert.equal(isInlineTask({ task_type: 'external_link' }), false);
  assert.deepEqual(taskState(task), { state: TASK_OPEN, reason: null });
  assert.deepEqual(taskState({ ...task, locked_reason: 'diary' }), {
    state: 'locked',
    reason: 'diary',
  });
  assert.deepEqual(taskState({ ...task, is_confirmed: true }), {
    state: 'done',
    reason: null,
  });
});
