import { test } from 'node:test';
import assert from 'node:assert/strict';

import { parseRoute } from '../../src/js/domain/router.js';
import { parseCallbackParams } from '../../src/js/domain/externalTasks.js';
import { confirmReturningTask } from '../../src/js/ui/externalTaskReturn.js';

const CALLBACK_SEARCH =
  '?study=pilot_mpiae&pid=p1&callback_task_key=lebensgewohnheiten&callback_token=tok-123';

function sessionWith({ isConfirmed = false } = {}) {
  return {
    external_tasks: [
      { task_key: 'lebensgewohnheiten', is_confirmed: isConfirmed },
    ],
  };
}

test('a callback URL without the #/tasks fragment is still a callback', () => {
  assert.equal(parseRoute(''), null, 'no route is requested without the fragment');
  assert.deepEqual(parseCallbackParams(CALLBACK_SEARCH), {
    taskKey: 'lebensgewohnheiten',
    assignedToken: 'tok-123',
    hmac: null,
  });
});

test('returning from the provider confirms the task and strips the spent parameters', async () => {
  const confirmed = [];
  const rewritten = [];

  const changed = await confirmReturningTask({
    api: {
      confirmExternalTask: async (input) => {
        confirmed.push(input);
        return { is_confirmed: true };
      },
    },
    session: sessionWith(),
    search: CALLBACK_SEARCH,
    replaceUrl: (next) => rewritten.push(next),
  });

  assert.equal(changed, true);
  assert.deepEqual(confirmed, [
    { taskKey: 'lebensgewohnheiten', assignedToken: 'tok-123', hmac: null },
  ]);
  assert.deepEqual(rewritten, ['?study=pilot_mpiae&pid=p1']);
});

test('an already confirmed task drops the spent parameters without posting again', async () => {
  let posted = false;
  const rewritten = [];

  const changed = await confirmReturningTask({
    api: {
      confirmExternalTask: async () => {
        posted = true;
        return {};
      },
    },
    session: sessionWith({ isConfirmed: true }),
    search: CALLBACK_SEARCH,
    replaceUrl: (next) => rewritten.push(next),
  });

  assert.equal(changed, false);
  assert.equal(posted, false);
  assert.deepEqual(rewritten, ['?study=pilot_mpiae&pid=p1']);
});

test('a failed confirmation keeps the parameters so the next refresh can retry', async () => {
  let attempts = 0;
  const rewritten = [];

  const changed = await confirmReturningTask({
    api: {
      confirmExternalTask: async () => {
        attempts += 1;
        throw new Error('HTTP 503');
      },
    },
    session: sessionWith(),
    search: CALLBACK_SEARCH,
    replaceUrl: (next) => rewritten.push(next),
  });

  assert.equal(changed, false);
  assert.equal(attempts, 1);
  assert.deepEqual(rewritten, []);
});

test('an incomplete callback URL is ignored instead of guessing', async () => {
  let posted = false;

  const changed = await confirmReturningTask({
    api: {
      confirmExternalTask: async () => {
        posted = true;
        return {};
      },
    },
    session: sessionWith(),
    search: '?study=pilot_mpiae&pid=p1&callback_task_key=lebensgewohnheiten',
    replaceUrl: () => {
      throw new Error('should not rewrite an unrelated URL');
    },
  });

  assert.equal(changed, false);
  assert.equal(posted, false);
});
