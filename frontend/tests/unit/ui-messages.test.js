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

// "This time is full / Up to {{max}} activities…": the limit arrives under a
// different name from each side of the wire (client `maxOverlap`, server
// `max_overlap`), so an unfolded one printed the placeholder to the participant.

/** @param {Record<string, unknown>} meta */
function textParamsFor(meta) {
  /** @type {Record<string, any>} */
  let params = {};
  describeError((key, values = {}) => {
    params = values;
    return key;
  }, 'overlap.limit_reached', meta);
  return params;
}

test('the overlap limit is filled in from either wire shape', () => {
  assert.equal(textParamsFor({ maxOverlap: 2 }).max, 2);
  assert.equal(textParamsFor({ max_overlap: 3 }).max, 3);
});

test('the rest of the overlap detail survives for the explanations that read it', () => {
  const params = textParamsFor({ maxOverlap: 2, minutesSinceDayStart: 480, dayIndex: 0 });
  assert.equal(params.minutesSinceDayStart, 480);
  assert.equal(params.dayIndex, 0);
});
