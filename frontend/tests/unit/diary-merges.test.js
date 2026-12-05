import { test } from 'node:test';
import assert from 'node:assert/strict';

import { withSelectionCopied } from '../../src/js/domain/diaryMerges.js';

/** @param {string} uuid @param {number} day */
function row(uuid, day) {
  return {
    client_uuid: uuid,
    day_label_index: day,
    activity_code: 100,
    activity_name: uuid,
    start_minutes: 480,
    end_minutes: 540,
  };
}

test('a selected copy removes only the rows it replaced and adds the copies', () => {
  const diary = {
    activities: [row('source', 0), row('kept', 1), row('replaced', 1)],
  };

  const merged = withSelectionCopied(
    { activities: [row('copy-1', 1)], replaced: [row('replaced', 1)] },
    diary
  );

  assert.deepEqual(
    merged.activities.map((activity) => activity.client_uuid),
    ['source', 'kept', 'copy-1']
  );
  // The day's other rows survive: unlike a whole-day copy, it is not a rebuild.
  assert.ok(merged.activities.some((activity) => activity.client_uuid === 'kept'));
});

test('a replayed copy response does not duplicate rows the diary already knows', () => {
  const diary = { activities: [row('copy-1', 1)] };

  const merged = withSelectionCopied(
    { activities: [row('copy-1', 1)], replaced: [] },
    diary
  );

  assert.equal(merged.activities.length, 1);
});
