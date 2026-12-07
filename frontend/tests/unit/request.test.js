import { test } from 'node:test';
import assert from 'node:assert/strict';

import { ApiError, createRequest } from '../../src/js/data/request.js';

function withFetch(response, fn) {
  return async () => {
    const original = globalThis.fetch;
    globalThis.fetch = async () => response;
    try {
      await fn();
    } finally {
      globalThis.fetch = original;
    }
  };
}

test('a session 401 calls the expiry hook and still throws a coded error', async () => {
  await withFetch(
    new Response(
      JSON.stringify({
        detail: { code: 'session.expired', message: 'Session ended' },
      }),
      { status: 401, headers: { 'Content-Type': 'application/json' } }
    ),
    async () => {
      const seen = [];
      const request = createRequest('/api', 'p1', {
        onSessionExpired: (info) => seen.push(info.code),
        onError: () => assert.fail('a coded 4xx is not a generic API error'),
      });
      await assert.rejects(
        request('/api/studies/s/participants/p1/diary'),
        (error) => error instanceof ApiError && error.code === 'session.expired'
      );
      assert.deepEqual(seen, ['session.expired']);
    }
  )();
});

test('an unrelated 401 does not redirect the participant', async () => {
  await withFetch(
    new Response(JSON.stringify({ detail: { code: 'not_authorized' } }), {
      status: 401,
      headers: { 'Content-Type': 'application/json' },
    }),
    async () => {
      let expired = false;
      const request = createRequest('/api', 'p1', {
        onSessionExpired: () => (expired = true),
      });
      await assert.rejects(
        request('/api/studies/s/participants/p1/diary'),
        (error) => error instanceof ApiError && error.code === 'not_authorized'
      );
      assert.equal(expired, false);
    }
  )();
});

test('a refused write reports why the study is unavailable', async () => {
  await withFetch(
    new Response(
      JSON.stringify({
        detail: { code: 'study_unavailable', message: 'closed', reason: 'paused' },
      }),
      { status: 403, headers: { 'Content-Type': 'application/json' } }
    ),
    async () => {
      const seen = [];
      const request = createRequest('/api', 'p1', {
        onStudyUnavailable: (info) => seen.push(info),
        onError: () => assert.fail('a coded 403 is not a generic API error'),
      });
      await assert.rejects(
        request('/api/studies/s/participants/p1/activities', { method: 'POST' }),
        (error) => error instanceof ApiError && error.code === 'study_unavailable'
      );
      assert.deepEqual(seen, [{ code: 'study_unavailable', reason: 'paused' }]);
    }
  )();
});

test('a GET study-config 403 does not trigger the unavailable hook', async () => {
  await withFetch(
    new Response(JSON.stringify({ detail: { code: 'study_unavailable', reason: 'paused' } }), {
      status: 403,
      headers: { 'Content-Type': 'application/json' },
    }),
    async () => {
      const seen = [];
      const request = createRequest('/api', 'p1', {
        onStudyUnavailable: (info) => seen.push(info),
      });
      await assert.rejects(
        request('/api/studies/s/study-config'),
        (error) => error instanceof ApiError && error.code === 'study_unavailable'
      );
      assert.deepEqual(seen, [], 'reacting to the bootstrap request would loop');
    }
  )();
});

test('a failed request logs the status, the code and a route without the participant id', async (t) => {
  const logged = t.mock.method(console, 'error');
  await withFetch(
    new Response(
      JSON.stringify({
        detail: { code: 'study_access_denied', message: 'You are not authorized.' },
      }),
      { status: 403, headers: { 'Content-Type': 'application/json' } }
    ),
    async () => {
      const request = createRequest('/api', 'p1');
      await assert.rejects(
        request('/api/studies/s/study-config?participant_id=p1'),
        (error) => error instanceof ApiError && error.code === 'study_access_denied'
      );
    }
  )();

  assert.equal(logged.mock.callCount(), 1);
  const [prefix, info] = logged.mock.calls[0].arguments;
  assert.equal(prefix, '[api] request failed');
  assert.deepEqual(info, {
    method: 'GET',
    route: '/studies/s/study-config',
    status: 403,
    code: 'study_access_denied',
    detail: { code: 'study_access_denied', message: 'You are not authorized.' },
  });
  assert.doesNotMatch(info.route, /p1/);
});

test('a failed request logs the body when the response is not JSON', async (t) => {
  const logged = t.mock.method(console, 'error');
  await withFetch(
    new Response('<html><body>502 Bad Gateway</body></html>', {
      status: 502,
      headers: { 'Content-Type': 'text/html' },
    }),
    async () => {
      const request = createRequest('/api', 'p1');
      await assert.rejects(
        request('/api/studies/s/participants/p1/diary'),
        (error) => error instanceof ApiError && error.status === 502
      );
    }
  )();

  const [, info] = logged.mock.calls[0].arguments;
  assert.equal(info.status, 502);
  assert.equal(info.code, null);
  assert.match(info.body, /502 Bad Gateway/);
});

test('a request that never reached the server logs the route and the error', async (t) => {
  const logged = t.mock.method(console, 'error');
  const original = globalThis.fetch;
  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch');
  };
  try {
    const request = createRequest('/api', 'p1');
    await assert.rejects(
      request('/api/studies/s/participants/p1/study-config'),
      TypeError
    );
  } finally {
    globalThis.fetch = original;
  }

  assert.equal(logged.mock.callCount(), 1);
  const [prefix, info] = logged.mock.calls[0].arguments;
  assert.equal(prefix, '[api] could not reach the server');
  assert.equal(info.route, '/studies/s/participants/:pid/study-config');
  assert.equal(info.error.message, 'Failed to fetch');
});

test('session requests send cookies', async () => {
  await withFetch(
    new Response(JSON.stringify({ active: true }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }),
    async () => {
      const original = globalThis.fetch;
      let options;
      globalThis.fetch = async (_url, next) => {
        options = next;
        return new Response(JSON.stringify({ active: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      };
      try {
        const request = createRequest('/api', 'p1');
        await request('/api/studies/s/participants/p1/session', { method: 'POST' });
      } finally {
        globalThis.fetch = original;
      }
      assert.equal(options.credentials, 'include');
    }
  )();
});
