import { test } from 'node:test';
import assert from 'node:assert/strict';
import { canShowAppHelp, helpSkipTextKey } from '../../src/js/domain/help.js';

const DIARY = { stage: 'diary', allow_skip_timeuse: true };

test('the app help is tied to the diary stage', () => {
  assert.equal(canShowAppHelp(DIARY), true);
  assert.equal(canShowAppHelp({ ...DIARY, stage: 'done' }), false);
  assert.equal(canShowAppHelp(null), false);
});

test('the help skip sentence follows the study settings', () => {
  assert.equal(
    helpSkipTextKey({ ...DIARY, show_skip_option_in_review_screen: true }),
    'diary.help.steps.submitSkipReview'
  );
  assert.equal(
    helpSkipTextKey({ ...DIARY, show_skip_option_in_review_screen: false }),
    'diary.help.steps.submitSkipMenu'
  );
  assert.equal(helpSkipTextKey({ ...DIARY, allow_skip_timeuse: false }), null);
  assert.equal(helpSkipTextKey({ ...DIARY, stage: 'done' }), null);
});
