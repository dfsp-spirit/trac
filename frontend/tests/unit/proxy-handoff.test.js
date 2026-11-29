import { test } from 'node:test';
import assert from 'node:assert/strict';

import { proxyHandoffForSession } from '../../src/js/domain/proxyHandoff.js';

function session({
  active = 'c2',
  finished = 1,
  hasEntries = false,
  copySource = { participant_id: 'c1', display_name: 'Ada', index: 1 },
  allowTemplateCopy = true,
} = {}) {
  return {
    allow_template_copy: allowTemplateCopy,
    proxy: {
      active: active
        ? {
            participant_id: active,
            index: 2,
            total: 2,
            has_entries: hasEntries,
          }
        : null,
      finished_count: finished,
      total: 2,
      previous_child: { participant_id: 'c1', display_name: 'Ada', index: 1 },
      copy_source: copySource,
    },
  };
}

test('shows the handoff for an empty next child after a finished sibling', () => {
  const result = proxyHandoffForSession(session());

  assert.equal(result.show, true);
  assert.equal(result.subjectId, 'c2');
  assert.equal(result.copyEnabled, true);
  assert.equal(result.previousChild.display_name, 'Ada');
  assert.equal(result.copySource.display_name, 'Ada');
  assert.equal(result.finishedCount, 1);
  assert.equal(result.total, 2);
});

test('does not show it for the first child', () => {
  assert.equal(proxyHandoffForSession(session({ finished: 0 })).show, false);
});

test('does not show it over entries the parent already made', () => {
  assert.equal(proxyHandoffForSession(session({ hasEntries: true })).show, false);
});

test('does not show it twice for the same child in this tab', () => {
  assert.equal(proxyHandoffForSession(session(), 'c2').show, false);
});

test('still shows the transition when copying is disabled', () => {
  const result = proxyHandoffForSession(
    session({ allowTemplateCopy: false, copySource: null })
  );

  assert.equal(result.show, true);
  assert.equal(result.copyEnabled, false);
  assert.equal(result.copySource, null);
});

test('still shows the transition when there is nothing to copy', () => {
  const result = proxyHandoffForSession(session({ copySource: null }));

  assert.equal(result.show, true);
  assert.equal(result.copySource, null);
});

test('stays silent in a self-report study', () => {
  assert.equal(proxyHandoffForSession({ participant_display_name: 'Tim' }).show, false);
});
