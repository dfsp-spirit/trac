import { test } from 'node:test';
import assert from 'node:assert/strict';

import { describeError, keyFor } from '../../src/js/ui/messages.js';

// The 403 for a refused write carries `detail.reason`; the participant must see
// paused, not started and ended as different news, and a passed family deadline
// must not fall through to the generic "something went wrong".

/** @param {string} key */
const identity = (key) => key;

test('study_unavailable uses the reason the server sent', () => {
  assert.equal(
    keyFor('study_unavailable', { reason: 'paused' }),
    'diary.error.unavailablePaused'
  );
  assert.equal(
    keyFor('study_unavailable', { reason: 'not_started' }),
    'diary.error.unavailableNotStarted'
  );
  assert.equal(
    keyFor('study_unavailable', { reason: 'ended' }),
    'diary.error.unavailableEnded'
  );
});

test('study_unavailable without a usable reason keeps the generic message', () => {
  for (const meta of [undefined, {}, { reason: '' }, { reason: 'unknown' }]) {
    assert.equal(keyFor('study_unavailable', meta), 'diary.error.unavailable');
  }
});

test('a passed family deadline has its own message', () => {
  assert.equal(keyFor('deadline_passed'), 'diary.error.deadline');
});

test('describeError resolves the reason-specific title and text', () => {
  assert.deepEqual(describeError(identity, 'study_unavailable', { reason: 'ended' }), {
    title: 'diary.error.unavailableEnded.title',
    text: 'diary.error.unavailableEnded.text',
  });
});
