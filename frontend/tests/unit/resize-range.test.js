import { test } from 'node:test';
import assert from 'node:assert/strict';

import { resizeEdgeRange } from '../../src/js/domain/resizeRange.js';

// The optional drag gesture is only a pointer for choosing a minute; the range
// rules are the same ones the form uses.

test('dragging the start snaps to the step and keeps the end', () => {
  assert.deepEqual(
    resizeEdgeRange({
      startMinutes: 480,
      endMinutes: 600,
      edge: 'start',
      proposedMinutes: 467,
      step: 10,
      minDurationMinutes: 10,
    }),
    { startMinutes: 470, endMinutes: 600 }
  );
});

test('the start cannot pass the beginning of the day or the minimum duration', () => {
  const base = {
    startMinutes: 480,
    endMinutes: 600,
    edge: 'start',
    step: 10,
    minDurationMinutes: 10,
  };
  assert.deepEqual(resizeEdgeRange({ ...base, proposedMinutes: -30 }), {
    startMinutes: 0,
    endMinutes: 600,
  });
  assert.deepEqual(resizeEdgeRange({ ...base, proposedMinutes: 700 }), {
    startMinutes: 590,
    endMinutes: 600,
  });
});

test('dragging the end snaps and stops at the study minimum and one-day maximum', () => {
  const base = {
    startMinutes: 480,
    endMinutes: 600,
    edge: 'end',
    step: 10,
    minDurationMinutes: 10,
  };
  assert.deepEqual(resizeEdgeRange({ ...base, proposedMinutes: 617 }), {
    startMinutes: 480,
    endMinutes: 620,
  });
  assert.deepEqual(resizeEdgeRange({ ...base, proposedMinutes: 460 }), {
    startMinutes: 480,
    endMinutes: 490,
  });
  assert.deepEqual(resizeEdgeRange({ ...base, proposedMinutes: 3000 }), {
    startMinutes: 480,
    endMinutes: 1920,
  });
});

test('a midnight-crossing end may extend on the next day', () => {
  assert.deepEqual(
    resizeEdgeRange({
      startMinutes: 1320,
      endMinutes: 1500,
      edge: 'end',
      proposedMinutes: 1560,
      step: 10,
      minDurationMinutes: 10,
    }),
    { startMinutes: 1320, endMinutes: 1560 }
  );
});
