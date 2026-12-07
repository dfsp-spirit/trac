import { test } from 'node:test';
import assert from 'node:assert/strict';

import { ApiError } from '../../src/js/data/request.js';
import { loadFirstStage } from '../../src/js/ui/boot.js';

function harness(error) {
  const failed = [];
  const api = {
    getStudyConfig: async () => {
      throw error;
    },
    startSession: async () => ({ active: false }),
    verifySession: async () => true,
    confirmExternalTask: async () => ({}),
  };
  return {
    api,
    failed,
    deps: {
      api,
      store: { set() {}, get: () => ({ language: 'en' }) },
      stageMachine: {
        show() {},
        fail(message, options) {
          failed.push({ message, options });
        },
        entry() {},
      },
      t: (key) => key,
    },
  };
}

test('the generic failure page logs the status, code and detail behind it', async (t) => {
  const logged = t.mock.method(console, 'error');
  const { deps, failed } = harness(
    new ApiError('Boom', {
      status: 500,
      code: 'internal_error',
      detail: { code: 'internal_error', message: 'Boom' },
    })
  );

  await loadFirstStage(deps);

  assert.equal(failed.length, 1);
  assert.equal(failed[0].message, 'diary.stage.failedText');
  assert.equal(logged.mock.callCount(), 1);
  const [prefix, info] = logged.mock.calls[0].arguments;
  assert.equal(prefix, '[boot] could not load the study config:');
  assert.equal(info.status, 500);
  assert.equal(info.code, 'internal_error');
  assert.deepEqual(info.detail, { code: 'internal_error', message: 'Boom' });
});

test('an expected invitation refusal is not logged as a broken connection', async (t) => {
  const logged = t.mock.method(console, 'error');
  const { deps, failed } = harness(
    new ApiError('Not authorized', { status: 403, code: 'study_access_denied' })
  );

  await loadFirstStage(deps);

  assert.equal(failed[0].message, 'diary.stage.invalidInvitationText');
  assert.equal(logged.mock.callCount(), 0);
});

test('a throttled server names the rate limit, not the connection', async () => {
  const { deps, failed } = harness(new ApiError('HTTP 429', { status: 429 }));

  await loadFirstStage(deps);

  assert.equal(failed[0].message, 'diary.stage.busyText');
  assert.deepEqual(failed[0].options, {
    title: 'diary.stage.busyTitle',
    retry: true,
  });
});

test('an unavailable server names the outage, not the connection', async () => {
  for (const status of [502, 503, 504]) {
    const { deps, failed } = harness(new ApiError(`HTTP ${status}`, { status }));

    await loadFirstStage(deps);

    assert.equal(failed[0].message, 'diary.stage.serverUnavailableText', `status ${status}`);
    assert.deepEqual(
      failed[0].options,
      { title: 'diary.stage.serverUnavailableTitle', retry: true },
      `status ${status}`
    );
  }
});
