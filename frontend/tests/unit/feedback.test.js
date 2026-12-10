import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  FEEDBACK_CATEGORY_CODES,
  FEEDBACK_PROMPT_AFTER_MS,
  canGiveFeedback,
  feedbackPayload,
  shouldPromptForFeedback,
} from '../../src/js/domain/feedback.js';

// The feedback entry is opt-in per study and only exists on the diary page
// (issue #186). The dialog builds the same payload the server validates.

const SESSION = {
  stage: 'diary',
  allow_diary_feedback: true,
};

test('the entry exists only when the study opts in', () => {
  assert.equal(canGiveFeedback(SESSION), true);
  assert.equal(canGiveFeedback({ ...SESSION, allow_diary_feedback: false }), false);
  assert.equal(canGiveFeedback({ ...SESSION, allow_diary_feedback: undefined }), false);
  assert.equal(canGiveFeedback(null), false);
});

test('the entry exists only on the diary stage', () => {
  for (const stage of ['consent', 'instructions', 'tasks', 'done', 'unavailable']) {
    assert.equal(canGiveFeedback({ ...SESSION, stage }), false, stage);
  }
});

test('the categories are the closed set the server accepts', () => {
  assert.deepEqual(
    FEEDBACK_CATEGORY_CODES.map((entry) => entry.id),
    [
      'technical_problem',
      'did_not_understand',
      'missing_activity',
      'too_difficult',
      'other',
    ]
  );
  for (const entry of FEEDBACK_CATEGORY_CODES) {
    assert.match(entry.key, /^diary\.feedback\./);
  }
});

test('the payload trims the message and drops empty fields', () => {
  assert.deepEqual(
    feedbackPayload({
      clientUuid: 'uuid-1',
      message: '  The form was hard to find.  ',
      category: 'did_not_understand',
      source: 'menu',
      stage: 'diary',
      viewportClass: 'phone',
      language: 'en',
      appVersion: '0.35.0',
    }),
    {
      client_uuid: 'uuid-1',
      source: 'menu',
      message: 'The form was hard to find.',
      category: 'did_not_understand',
      stage: 'diary',
      viewport_class: 'phone',
      language: 'en',
      app_version: '0.35.0',
    }
  );
});

test('a category-only submission carries no empty message', () => {
  assert.deepEqual(
    feedbackPayload({
      clientUuid: 'uuid-2',
      message: '   ',
      category: 'technical_problem',
      source: 'topbar',
    }),
    {
      client_uuid: 'uuid-2',
      source: 'topbar',
      category: 'technical_problem',
    }
  );
});

const QUIET = {
  visibleMs: FEEDBACK_PROMPT_AFTER_MS,
  entries: 0,
  interacted: true,
  prompted: false,
  sent: false,
  dismissed: false,
  dialogOpen: false,
};

test('the prompt waits for three visible minutes of an empty diary', () => {
  assert.equal(shouldPromptForFeedback({ ...QUIET, visibleMs: FEEDBACK_PROMPT_AFTER_MS - 1 }), false);
  assert.equal(shouldPromptForFeedback(QUIET), true);
});

test('the prompt never fires while the participant is already working', () => {
  assert.equal(shouldPromptForFeedback({ ...QUIET, entries: 1 }), false);
  assert.equal(shouldPromptForFeedback({ ...QUIET, interacted: false }), false);
  assert.equal(shouldPromptForFeedback({ ...QUIET, dialogOpen: true }), false);
});

test('the prompt fires at most once and not after feedback was sent', () => {
  assert.equal(shouldPromptForFeedback({ ...QUIET, prompted: true }), false);
  assert.equal(shouldPromptForFeedback({ ...QUIET, sent: true }), false);
  assert.equal(shouldPromptForFeedback({ ...QUIET, dismissed: true }), false);
});
