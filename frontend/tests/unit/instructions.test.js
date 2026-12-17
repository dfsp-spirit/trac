import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  canShowInstructions,
  hasInstructionsPage,
  instructionsTexts,
} from '../../src/js/domain/instructions.js';

// Re-reading the instructions (issue #179) is a diary-stage convenience. It must
// not exist before the diary stage (that would bypass the instructions page) and
// must not offer an empty dialog for a study that ships no instructions text.

const SESSION = {
  stage: 'diary',
  study_text_instructions: '# Anleitung\n\n1. Aktivität wählen.',
};

test('offered on the diary stage when the study has instructions text', () => {
  assert.equal(canShowInstructions(SESSION), true);
});

test('never offered outside the diary stage', () => {
  for (const stage of ['consent', 'instructions', 'tasks', 'done', 'unavailable']) {
    assert.equal(canShowInstructions({ ...SESSION, stage }), false, stage);
  }
  assert.equal(canShowInstructions(null), false);
});

test('no entry without instructions text', () => {
  assert.equal(canShowInstructions({ ...SESSION, study_text_instructions: null }), false);
  assert.equal(canShowInstructions({ ...SESSION, study_text_instructions: undefined }), false);
  assert.equal(canShowInstructions({ ...SESSION, study_text_instructions: '' }), false);
  assert.equal(canShowInstructions({ ...SESSION, study_text_instructions: '   \n ' }), false);
});

test('the intro alone is enough to re-read', () => {
  assert.equal(
    canShowInstructions({
      ...SESSION,
      study_text_instructions: null,
      study_text_intro: 'Please fill in last week.',
    }),
    true
  );
});

test('a title alone does not open an empty dialog', () => {
  assert.equal(
    canShowInstructions({
      ...SESSION,
      study_text_instructions: null,
      study_text_intro: null,
      study_text_instructions_title: 'Welcome!',
    }),
    false
  );
});

test('any of the three texts makes the instructions page exist', () => {
  const empty = {
    study_text_instructions_title: null,
    study_text_intro: null,
    study_text_instructions: null,
  };
  assert.equal(hasInstructionsPage(empty), false);
  assert.equal(
    hasInstructionsPage({ ...empty, study_text_instructions_title: 'Welcome!' }),
    true
  );
  assert.equal(
    hasInstructionsPage({ ...empty, study_text_intro: 'Please fill in last week.' }),
    true
  );
  assert.equal(
    hasInstructionsPage({ ...empty, study_text_instructions: '# How to fill in' }),
    true
  );
  assert.equal(
    hasInstructionsPage({ ...empty, study_text_instructions: '   ' }),
    false
  );
});

test('blank texts are normalized to null', () => {
  assert.deepEqual(
    instructionsTexts({
      study_text_instructions_title: ' ',
      study_text_intro: 'Intro',
      study_text_instructions: '',
    }),
    { title: null, intro: 'Intro', instructions: null }
  );
});
