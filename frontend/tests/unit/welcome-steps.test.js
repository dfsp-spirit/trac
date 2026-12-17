import { test } from 'node:test';
import assert from 'node:assert/strict';

import { welcomeSteps } from '../../src/js/ui/views/welcome.js';

const t = (key) => key.replace('diary.stage.', '');

test('a diary-only study gets no one-item checklist', () => {
  assert.deepEqual(welcomeSteps({}, t), ['welcomeStepDiary']);
});

test('the steps follow the order the stage resolver uses', () => {
  const session = {
    require_consent: true,
    study_text_instructions: 'Read this first.',
    external_tasks: [{ is_confirmed: false }],
  };

  assert.deepEqual(welcomeSteps(session, t), [
    'welcomeStepConsent',
    'welcomeStepInstructions',
    'welcomeStepDiary',
    'welcomeStepTasks',
  ]);
});

test('steps already behind the participant are not listed as upcoming', () => {
  const session = {
    require_consent: true,
    consent_given: true,
    instructions_completed: true,
    study_text_instructions: 'Read this first.',
    external_tasks: [{ is_confirmed: true }],
  };

  assert.deepEqual(welcomeSteps(session, t), ['welcomeStepDiary']);
});

test('an intro or title alone still schedules the instructions step', () => {
  assert.deepEqual(
    welcomeSteps({ study_text_intro: 'Please fill in last week.' }, t),
    ['welcomeStepInstructions', 'welcomeStepDiary']
  );
  assert.deepEqual(
    welcomeSteps({ study_text_instructions_title: 'Welcome!' }, t),
    ['welcomeStepInstructions', 'welcomeStepDiary']
  );
});
