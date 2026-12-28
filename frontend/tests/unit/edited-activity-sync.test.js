import { test } from 'node:test';
import assert from 'node:assert/strict';

import { syncEditedActivity } from '../../src/js/ui/editedActivitySync.js';

const editing = {
  client_uuid: 'a',
  day_label_index: 0,
  start_minutes: 480,
  end_minutes: 600,
};

/** @param {Array<Record<string, unknown>>} activities @param {number} [dayStart] */
function makeDiary(activities, dayStart = 0) {
  return { study: { day_start_minutes: dayStart }, activities };
}

test('a stored time change updates the open form in day-relative minutes', () => {
  const calls = [];
  const form = { setRange: (...args) => calls.push(args) };
  const fresh = { ...editing, start_minutes: 450, end_minutes: 570 };

  const result = syncEditedActivity(editing, form, makeDiary([fresh]));

  assert.deepEqual(calls, [[0, 450, 570]]);
  assert.equal(result, fresh);
});

test('a shifted day window is converted from the stored clock minutes', () => {
  const calls = [];
  const form = { setRange: (...args) => calls.push(args) };
  const fresh = { ...editing, start_minutes: 450, end_minutes: 570 };

  syncEditedActivity(editing, form, makeDiary([fresh], 240));

  assert.deepEqual(calls, [[0, 210, 330]]);
});

test('an unchanged row or another activity never overwrites the form', () => {
  const calls = [];
  const form = { setRange: (...args) => calls.push(args) };

  syncEditedActivity(editing, form, makeDiary([{ ...editing }]));
  syncEditedActivity(editing, form, makeDiary([{ ...editing, client_uuid: 'b', start_minutes: 0, end_minutes: 60 }]));
  syncEditedActivity(editing, form, makeDiary([]));

  assert.deepEqual(calls, []);
});
