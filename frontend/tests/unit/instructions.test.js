import { test } from 'node:test';
import assert from 'node:assert/strict';
import { canShowInstructions } from '../../src/js/domain/instructions.js';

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
