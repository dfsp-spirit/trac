import { test } from 'node:test';
import assert from 'node:assert/strict';

import { welcomeChildren } from '../../src/js/ui/views/welcome.js';

const t = (key, params) => {
  const short = key.replace('diary.stage.', '');
  return params ? `${short}:${params.index}` : short;
};

test('a proxy study lists its children in roster order', () => {
  const session = {
    proxy: {
      children: [
        { display_name: 'Ada', index: 1 },
        { display_name: ' Bo ', index: 2 },
      ],
    },
  };

  assert.deepEqual(welcomeChildren(session, t), [
    { index: 1, name: 'Ada' },
    { index: 2, name: 'Bo' },
  ]);
});

test('a child without a stored name gets a numbered label', () => {
  const session = { proxy: { children: [{ display_name: null, index: 2 }] } };

  assert.deepEqual(welcomeChildren(session, t), [
    { index: 2, name: 'welcomeChildFallback:2' },
  ]);
});

test('a self-report study has nothing to list', () => {
  assert.deepEqual(welcomeChildren({ participant_display_name: 'Tim' }, t), []);
  assert.deepEqual(welcomeChildren({ proxy: {} }, t), []);
});
