import { test } from 'node:test';
import assert from 'node:assert/strict';
import { checkParallelSibling } from '../../src/js/domain/parallel.js';

/** @param {Record<string, any>} [overrides] */
function activity(overrides = {}) {
  return {
    client_uuid: 'a',
    day_label_index: 0,
    start_minutes: 480,
    end_minutes: 540,
    activity_code: 1101,
    activity_name: 'Schlafen',
    ...overrides,
  };
}

/** @param {Array<Record<string, any>>} activities @param {number} [maxOverlap] */
function diary(activities, maxOverlap = 2) {
  return {
    study: { day_start_minutes: 0 },
    timeline: { min_coverage: 0, max_overlap: maxOverlap },
    days: [{ index: 0, name: 'monday', display_name: 'Montag' }],
    activities,
  };
}

test('a source with a free lane accepts a sibling', () => {
  const source = activity();
  assert.deepEqual(checkParallelSibling(source, diary([source])), { allowed: true });
});

test('a study that allows no overlap offers no sibling', () => {
  const source = activity();
  assert.deepEqual(checkParallelSibling(source, diary([source], 1)), {
    allowed: false,
    reason: 'not_allowed',
  });
});

test('a source already at the limit has no free lane', () => {
  const source = activity();
  const partner = activity({ client_uuid: 'b', activity_code: 1102 });
  const result = checkParallelSibling(source, diary([source, partner]));
  assert.equal(result.allowed, false);
  assert.equal(result.reason, 'full');
  if (result.allowed) return;
  assert.equal(result.meta.maxOverlap, 2);
  assert.equal(result.meta.count, 3);
});

test('the source itself counts, so a partial overlap blocks the full range', () => {
  const source = activity({ start_minutes: 480, end_minutes: 540 });
  const late = activity({
    client_uuid: 'b',
    activity_code: 1102,
    start_minutes: 525,
    end_minutes: 585,
  });
  const result = checkParallelSibling(source, diary([source, late]));
  assert.equal(result.allowed, false);
  if (result.allowed) return;
  assert.equal(result.meta.minutesSinceDayStart, 520);
  assert.equal(result.meta.count, 3);
});

test('a third lane is available when the study allows three', () => {
  const source = activity();
  const partner = activity({ client_uuid: 'b', activity_code: 1102 });
  assert.deepEqual(checkParallelSibling(source, diary([source, partner], 3)), {
    allowed: true,
  });
});

test('a cross-midnight tail counts on the next day', () => {
  const source = activity({ start_minutes: 1380, end_minutes: 1500 });
  const tail = activity({
    client_uuid: 'b',
    activity_code: 1102,
    day_label_index: 1,
    start_minutes: 0,
    end_minutes: 60,
  });
  const result = checkParallelSibling(source, diary([source, tail]));
  assert.equal(result.allowed, false);
  if (result.allowed) return;
  assert.equal(result.meta.dayIndex, 1);
  assert.equal(result.meta.minutesSinceDayStart, 0);
});
