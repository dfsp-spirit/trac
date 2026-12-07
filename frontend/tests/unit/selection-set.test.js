import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  activityKey,
  instanceCounts,
  pruneSelection,
  selectRange,
  selectSameActivity,
  sourceDays,
  toggleDay,
  toggleSelection,
  totalMinutes,
} from '../../src/js/domain/selectionSet.js';

/** @param {string} uuid @param {number} code @param {string} name @param {number} day @param {number} start @param {number} end */
function row(uuid, code, name, day, start, end) {
  return {
    client_uuid: uuid,
    day_label_index: day,
    activity_code: code,
    activity_name: name,
    start_minutes: start,
    end_minutes: end,
  };
}

const DIARY_ROWS = [
  row('a', 100, 'Frühstück', 0, 480, 540),
  row('b', 100, 'Frühstück', 2, 480, 540),
  row('c', 101, 'Arbeit', 0, 540, 720),
  row('d', 100, 'Frühstück: Müsli', 1, 480, 540),
];

test('the same activity is the code plus the stored name', () => {
  assert.equal(activityKey(DIARY_ROWS[0]), activityKey(DIARY_ROWS[1]));
  assert.notEqual(
    activityKey(DIARY_ROWS[0]),
    activityKey(DIARY_ROWS[3]),
    'a custom row shares the catalogue code but is its own activity'
  );
});

test('toggling adds and removes, and pruning forgets rows that are gone', () => {
  const selected = new Set();
  toggleSelection(selected, 'a');
  assert.deepEqual([...selected], ['a']);
  toggleSelection(selected, 'a');
  assert.deepEqual([...selected], []);

  const kept = new Set(['a', 'gone']);
  pruneSelection(kept, { activities: DIARY_ROWS });
  assert.deepEqual([...kept], ['a']);

  const emptied = new Set(['a']);
  pruneSelection(emptied, null);
  assert.equal(emptied.size, 0);
});

test('a range is inclusive in both directions and never takes anything away', () => {
  const ordered = ['a', 'b', 'c', 'd'];
  const down = new Set(['a']);
  selectRange(down, ordered, 'a', 'c');
  assert.deepEqual([...down], ['a', 'b', 'c']);

  const up = new Set(['zzz']);
  selectRange(up, ordered, 'd', 'b');
  assert.deepEqual([...up].sort(), ['b', 'c', 'd', 'zzz']);

  const unknown = new Set();
  selectRange(unknown, ordered, 'gone', 'b');
  assert.deepEqual([...unknown], ['b']);
});

test('a day is taken whole and given back whole', () => {
  const selected = new Set(['a']);
  const monday = DIARY_ROWS.filter((activity) => activity.day_label_index === 0);

  assert.equal(toggleDay(selected, monday), 'selected');
  assert.deepEqual([...selected].sort(), ['a', 'c']);

  assert.equal(toggleDay(selected, monday), 'cleared');
  assert.equal(selected.size, 0);
});

test('the same-activity shortcut adds every instance and reports how many', () => {
  const selected = new Set(['a']);
  assert.equal(selectSameActivity(selected, DIARY_ROWS, 'a'), 1);
  assert.deepEqual([...selected].sort(), ['a', 'b'], 'the custom row keeps its own name');

  assert.equal(selectSameActivity(selected, DIARY_ROWS, 'a'), 0, 'nothing left to add');
  assert.equal(selectSameActivity(selected, DIARY_ROWS, 'missing'), 0);

  const counts = instanceCounts(DIARY_ROWS);
  assert.equal(counts.get(activityKey(DIARY_ROWS[0])), 2);
  assert.equal(counts.get(activityKey(DIARY_ROWS[3])), 1);
});

test('a selection knows its duration and the days it touches', () => {
  assert.equal(totalMinutes([]), 0);
  assert.equal(totalMinutes([DIARY_ROWS[0], DIARY_ROWS[2]]), 60 + 180);
  assert.deepEqual(sourceDays([DIARY_ROWS[1], DIARY_ROWS[0]]), [0, 2]);
});
