import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  planSelectionCopy,
  replacedBySelection,
  selectionActivities,
} from '../../src/js/domain/selectionCopy.js';
import { Codes } from '../../src/js/domain/validation.js';

const NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

/** @param {number} [count] */
function makeDays(count = 7) {
  return Array.from({ length: count }, (_, index) => ({
    index,
    name: `day_${index}`,
    displayName: NAMES[index],
    displayNames: { en: NAMES[index] },
    has_data: false,
    coverage_minutes: 0,
    meets_requirement: false,
  }));
}

/** @param {{ day: number, start: number, end: number, code?: number, uuid?: string }} input */
function activity({ day, start, end, code = 100, uuid }) {
  return {
    client_uuid: uuid || `u-${day}-${start}-${code}`,
    day_label_index: day,
    activity_code: code,
    activity_name: `Activity ${code}`,
    category: 'General',
    color: null,
    parent_activity_code: null,
    frequency_key: null,
    start_minutes: start,
    end_minutes: end,
  };
}

/** @param {any[]} activities @param {{ maxOverlap?: number, dayCount?: number }} [options] */
function diaryWith(activities, { maxOverlap = 2, dayCount = 7 } = {}) {
  return {
    schema_version: 1,
    study: { day_start_minutes: 0, submitted_at: null, time_step_minutes: 10 },
    timeline: { key: 'primary', display_name: 'Primary', min_coverage: 0, max_overlap: maxOverlap },
    days: makeDays(dayCount),
    activities,
  };
}

test('selected activities are returned in timeline order', () => {
  const diary = diaryWith([
    activity({ day: 2, start: 600, end: 660, uuid: 'c' }),
    activity({ day: 0, start: 800, end: 860, uuid: 'b' }),
    activity({ day: 0, start: 480, end: 540, uuid: 'a' }),
  ]);

  assert.deepEqual(
    selectionActivities(diary, ['c', 'b', 'a']).map((row) => row.client_uuid),
    ['a', 'b', 'c']
  );
});

test('a free parallel lane is filled without replacing anything', () => {
  const diary = diaryWith(
    [
      activity({ day: 0, start: 480, end: 600, uuid: 'source' }),
      activity({ day: 1, start: 480, end: 600, code: 101, uuid: 'existing' }),
    ],
    { maxOverlap: 2 }
  );

  const plan = planSelectionCopy({
    diary,
    selectedUuids: ['source'],
    targetIndexes: [1],
  });

  assert.equal(plan[0].status, 'copied');
  assert.equal(plan[0].adds, 1);
  assert.deepEqual(plan[0].replaces, []);
  assert.deepEqual(plan[0].skips, []);
});

test('a fully covered row is replaced and reported', () => {
  const diary = diaryWith(
    [
      activity({ day: 0, start: 480, end: 600, uuid: 'source' }),
      activity({ day: 1, start: 500, end: 560, code: 101, uuid: 'covered' }),
    ],
    { maxOverlap: 1 }
  );

  const plan = planSelectionCopy({
    diary,
    selectedUuids: ['source'],
    targetIndexes: [1],
  });

  assert.equal(plan[0].status, 'copied');
  assert.equal(plan[0].adds, 1);
  assert.deepEqual(plan[0].replaces.map((row) => row.client_uuid), ['covered']);
  assert.deepEqual(replacedBySelection(plan).map((row) => row.client_uuid), ['covered']);
});

test('a partial overlap is skipped, never trimmed', () => {
  const diary = diaryWith(
    [
      activity({ day: 0, start: 480, end: 600, uuid: 'source' }),
      activity({ day: 1, start: 540, end: 660, code: 101, uuid: 'partial' }),
    ],
    { maxOverlap: 1 }
  );

  const plan = planSelectionCopy({
    diary,
    selectedUuids: ['source'],
    targetIndexes: [1],
  });

  assert.equal(plan[0].status, 'skipped');
  assert.equal(plan[0].code, Codes.OVERLAP_LIMIT);
  assert.deepEqual(plan[0].replaces, []);
  assert.equal(plan[0].skips[0].client_uuid, 'source');
});

test('a source that already sits on the target is skipped', () => {
  const diary = diaryWith([
    activity({ day: 0, start: 480, end: 600, uuid: 'source' }),
    activity({ day: 1, start: 480, end: 600, code: 101, uuid: 'existing' }),
  ]);

  const plan = planSelectionCopy({
    diary,
    selectedUuids: ['source'],
    targetIndexes: [0],
  });

  assert.equal(plan[0].status, 'skipped');
  assert.equal(plan[0].skips[0].code, 'day.copy_same_day');
});

test('an activity already on the target at the same times is not duplicated', () => {
  const diary = diaryWith([
    activity({ day: 0, start: 480, end: 600, code: 100, uuid: 'source' }),
  ]);
  diary.activities.push(activity({ day: 1, start: 480, end: 600, code: 100, uuid: 'same' }));

  const plan = planSelectionCopy({
    diary,
    selectedUuids: ['source'],
    targetIndexes: [1],
  });

  assert.equal(plan[0].status, 'skipped');
  assert.equal(plan[0].skips[0].code, Codes.DUPLICATE);
});

test('a night entry cannot be copied onto the last day', () => {
  const diary = diaryWith([
    activity({ day: 0, start: 1380, end: 1500, uuid: 'night' }),
  ]);

  const plan = planSelectionCopy({
    diary,
    selectedUuids: ['night'],
    targetIndexes: [1, 6],
  });

  assert.equal(plan[0].status, 'copied');
  assert.equal(plan[1].status, 'skipped');
  assert.equal(plan[1].code, Codes.LAST_DAY_MIDNIGHT);
});

test('each target is validated against the rows the earlier targets added', () => {
  // With one lane, copying the same activity onto two neighbours is still fine:
  // each target has to host one row, not both.
  const diary = diaryWith([activity({ day: 0, start: 480, end: 600, uuid: 'source' })], {
    maxOverlap: 1,
  });

  const plan = planSelectionCopy({
    diary,
    selectedUuids: ['source'],
    targetIndexes: [1, 2],
  });

  assert.deepEqual(plan.map((target) => target.status), ['copied', 'copied']);
  assert.deepEqual(plan.map((target) => target.adds), [1, 1]);
});
