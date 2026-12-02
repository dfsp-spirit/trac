import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  checkParallelForPending,
  checkParallelSibling,
  hasParallelEntries,
  parallelAllowedIds,
} from '../../src/js/domain/parallel.js';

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

// ---------------------------------------------------------------------------
// A range that has not been saved yet (the create-mode action)
// ---------------------------------------------------------------------------

test('an unsaved range that fits alone can take a sibling', () => {
  const range = { dayIndex: 0, startMinutes: 600, endMinutes: 660 };
  assert.deepEqual(checkParallelForPending(range, diary([])), { allowed: true });
});

test('a neighbour that only touches the unsaved range does not take its lane', () => {
  const touching = activity({
    client_uuid: 'b',
    activity_code: 1102,
    start_minutes: 540,
    end_minutes: 600,
  });
  const range = { dayIndex: 0, startMinutes: 480, endMinutes: 540 };
  assert.deepEqual(checkParallelForPending(range, diary([touching])), { allowed: true });
});

test('an unsaved range that overlaps an entry leaves no second lane', () => {
  const existing = activity({ client_uuid: 'b', activity_code: 1102, start_minutes: 480, end_minutes: 540 });
  const range = { dayIndex: 0, startMinutes: 500, endMinutes: 560 };
  const result = checkParallelForPending(range, diary([existing]));
  assert.equal(result.allowed, false);
  if (result.allowed) return;
  assert.equal(result.meta.count, 3);
});

test('an unsaved range on a day with no entries never nudges the neighbour day', () => {
  const elsewhere = activity({ day_label_index: 1, start_minutes: 600, end_minutes: 660 });
  const range = { dayIndex: 0, startMinutes: 600, endMinutes: 660 };
  assert.deepEqual(checkParallelForPending(range, diary([elsewhere])), { allowed: true });
});

test('a study that allows no overlap never offers an unsaved sibling', () => {
  const range = { dayIndex: 0, startMinutes: 600, endMinutes: 660 };
  assert.deepEqual(checkParallelForPending(range, diary([], 1)), {
    allowed: false,
    reason: 'not_allowed',
  });
});

// ---------------------------------------------------------------------------
// The set the timeline uses to decide which blocks offer the action
// ---------------------------------------------------------------------------

test('every entry with a free lane is offered, and only those', () => {
  const alone = activity({ client_uuid: 'a', start_minutes: 480, end_minutes: 540 });
  const pairA = activity({ client_uuid: 'b', start_minutes: 600, end_minutes: 660 });
  const pairB = activity({ client_uuid: 'c', start_minutes: 630, end_minutes: 690 });
  const allowed = parallelAllowedIds(diary([alone, pairA, pairB]));
  assert.deepEqual([...allowed], ['a']);
});

test('a study that records no overlap offers nothing', () => {
  const allowed = parallelAllowedIds(diary([activity()], 1));
  assert.equal(allowed.size, 0);
});

test('a third lane is offered again when the study allows three', () => {
  const a = activity({ client_uuid: 'a', start_minutes: 480, end_minutes: 540 });
  const b = activity({ client_uuid: 'b', start_minutes: 480, end_minutes: 540 });
  const allowed = parallelAllowedIds(diary([a, b], 3));
  assert.deepEqual([...allowed], ['a', 'b']);
});

// ---------------------------------------------------------------------------
// Whether the feature has been used (drives the first-use explanations)
// ---------------------------------------------------------------------------

test('a diary with no overlap has not used parallel entries', () => {
  const a = activity({ client_uuid: 'a', start_minutes: 480, end_minutes: 540 });
  const b = activity({ client_uuid: 'b', start_minutes: 600, end_minutes: 660 });
  assert.equal(hasParallelEntries(diary([a, b])), false);
});

test('touching entries are not overlapping entries', () => {
  const a = activity({ client_uuid: 'a', start_minutes: 480, end_minutes: 540 });
  const b = activity({ client_uuid: 'b', start_minutes: 540, end_minutes: 600 });
  assert.equal(hasParallelEntries(diary([a, b])), false);
});

test('a diary with an overlapping pair has used parallel entries', () => {
  const a = activity({ client_uuid: 'a', start_minutes: 480, end_minutes: 540 });
  const b = activity({ client_uuid: 'b', start_minutes: 510, end_minutes: 570 });
  assert.equal(hasParallelEntries(diary([a, b])), true);
});

test('a cross-midnight tail counts as an overlap on the next day', () => {
  const source = activity({ client_uuid: 'a', start_minutes: 1380, end_minutes: 1500 });
  const tail = activity({
    client_uuid: 'b',
    day_label_index: 1,
    start_minutes: 0,
    end_minutes: 60,
  });
  assert.equal(
    hasParallelEntries({
      ...diary([source, tail]),
      days: [
        { index: 0, name: 'monday', display_name: 'Montag' },
        { index: 1, name: 'tuesday', display_name: 'Dienstag' },
      ],
    }),
    true
  );
});
