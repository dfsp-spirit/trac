import { test } from 'node:test';
import assert from 'node:assert/strict';

import { shouldShowFirstHint } from '../../src/js/ui/firstActivityHint.js';

// The desktop starter hint is a layout nudge, never a study decision: it only
// exists where the FAB is hidden, while the diary is empty, and until the
// participant dismisses it.

test('the hint is shown only on a wide, empty, undismissed diary', () => {
  assert.equal(
    shouldShowFirstHint({
      isWide: true,
      hasDiary: true,
      hasEntries: false,
      dismissed: false,
    }),
    true
  );
});

test('a phone, an empty panel, an existing entry or a dismissal hides it', () => {
  const visible = {
    isWide: true,
    hasDiary: true,
    hasEntries: false,
    dismissed: false,
  };

  assert.equal(shouldShowFirstHint({ ...visible, isWide: false }), false);
  assert.equal(shouldShowFirstHint({ ...visible, hasDiary: false }), false);
  assert.equal(shouldShowFirstHint({ ...visible, hasEntries: true }), false);
  assert.equal(shouldShowFirstHint({ ...visible, dismissed: true }), false);
});
