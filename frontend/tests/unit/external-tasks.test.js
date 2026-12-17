/**
 * `domain/externalTasks.js`: the two URL-contract jobs the client owns.
 *
 * Which task may be opened is *not* decided here - the server sends
 * `locked_reason`. These tests pin that `taskState` renders that answer and
 * never invents a link the server withheld.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  canSelfConfirm,
  selfConfirmationAvailableAt,
  TASK_DONE,
  TASK_LOCKED,
  TASK_OPEN,
  TASK_PENDING,
  parseCallbackParams,
  remainingTaskCount,
  taskState,
  withoutCallbackParams,
} from '../../src/js/domain/externalTasks.js';

test('a callback URL is the task key plus the assigned token', () => {
  assert.deepEqual(
    parseCallbackParams('?study=adult&pid=bernd&callback_task_key=payment&callback_token=abc'),
    { taskKey: 'payment', assignedToken: 'abc', hmac: null }
  );
});

test('the documented short names work and the prefixed names win', () => {
  assert.deepEqual(parseCallbackParams('?task_key=payment&token=abc'), {
    taskKey: 'payment',
    assignedToken: 'abc',
    hmac: null,
  });
  assert.deepEqual(
    parseCallbackParams('?task_key=wrong&token=wrong&callback_task_key=payment&callback_token=abc'),
    { taskKey: 'payment', assignedToken: 'abc', hmac: null }
  );
});

test('half a callback is not a callback', () => {
  assert.equal(parseCallbackParams('?callback_task_key=payment'), null);
  assert.equal(parseCallbackParams('?callback_token=abc'), null);
  assert.equal(parseCallbackParams('?callback_token=%20'), null, 'whitespace is not a token');
  assert.equal(parseCallbackParams(''), null);
});

test('the HMAC is forwarded when the provider signed the return', () => {
  assert.deepEqual(
    parseCallbackParams('?callback_task_key=payment&callback_token=abc&hmac=deadbeef'),
    { taskKey: 'payment', assignedToken: 'abc', hmac: 'deadbeef' }
  );
});

test('redeeming a callback leaves the rest of the query string alone', () => {
  assert.equal(
    withoutCallbackParams(
      '?study=adult&pid=bernd&callback_task_key=payment&callback_token=abc&hmac=dead'
    ),
    '?study=adult&pid=bernd'
  );
  assert.equal(
    withoutCallbackParams('?study=adult&pid=bernd&task_key=payment&token=abc'),
    '?study=adult&pid=bernd',
    'the short names go too, or a reload would re-post'
  );
  assert.equal(withoutCallbackParams('?callback_task_key=payment&callback_token=abc'), '');
});

test('a confirmed task is done, whatever the lock fields say', () => {
  assert.deepEqual(taskState({ is_confirmed: true, continuation_url: '' }), {
    state: TASK_DONE,
    reason: null,
  });
});

test('a task the server locked carries the reason it gave', () => {
  assert.deepEqual(
    taskState({ locked_reason: 'task_level', continuation_url: '' }),
    { state: TASK_LOCKED, reason: 'task_level' }
  );
  assert.deepEqual(
    taskState({ locked_reason: 'diary', continuation_url: '' }),
    { state: TASK_LOCKED, reason: 'diary' }
  );
});

test('an unlocked task with a link is open', () => {
  assert.deepEqual(
    taskState({ locked_reason: null, continuation_url: '/api/launch?assigned_token=t' }),
    { state: TASK_OPEN, reason: null }
  );
});

test('a task without a link is never rendered as a link', () => {
  assert.deepEqual(taskState({ continuation_url: '' }), {
    state: TASK_LOCKED,
    reason: 'task_level',
  });
  assert.deepEqual(taskState({}), { state: TASK_LOCKED, reason: 'task_level' });
});

test('a launched callback task waits for confirmation', () => {
  assert.deepEqual(
    taskState({
      confirmation_type: 'callback',
      launched_at: '2026-12-07T10:00:00Z',
      continuation_url: '/api/launch?assigned_token=t',
    }),
    { state: TASK_PENDING, reason: null }
  );
});

test('a launched task that needs no callback is not pending', () => {
  assert.deepEqual(
    taskState({
      confirmation_type: 'none',
      launched_at: '2026-12-07T10:00:00Z',
      continuation_url: '/api/launch?assigned_token=t',
    }),
    { state: TASK_OPEN, reason: null }
  );
});

test('a confirmed task wins over a recorded launch', () => {
  assert.deepEqual(
    taskState({
      is_confirmed: true,
      confirmation_type: 'callback',
      launched_at: '2026-12-07T10:00:00Z',
      continuation_url: '',
    }),
    { state: TASK_DONE, reason: null }
  );
});

test('the title counts the tasks still owed', () => {
  assert.equal(remainingTaskCount(null), 0);
  assert.equal(remainingTaskCount([]), 0);
  assert.equal(
    remainingTaskCount([
      { is_confirmed: false },
      { is_confirmed: true },
      { is_confirmed: false },
    ]),
    2
  );
});

test('self-confirmation availability follows the server delay', () => {
  const launchedAt = '2026-12-07T10:00:00Z';
  const task = {
    allow_self_confirmation: true,
    confirmation_type: 'callback',
    launched_at: launchedAt,
    self_confirmation_delay_minutes: 5,
    self_confirmation_available_at: '2026-12-07T10:05:00Z',
  };
  assert.equal(
    Date.parse(selfConfirmationAvailableAt(task) || ''),
    Date.parse('2026-12-07T10:05:00Z')
  );
  assert.equal(canSelfConfirm(task, Date.parse('2026-12-07T10:04:59Z')), false);
  assert.equal(canSelfConfirm(task, Date.parse('2026-12-07T10:05:00Z')), true);
});

test('self-confirmation without a launch or permission is unavailable', () => {
  assert.equal(
    selfConfirmationAvailableAt({ allow_self_confirmation: true, launched_at: null }),
    null
  );
  assert.equal(
    selfConfirmationAvailableAt({ allow_self_confirmation: false, launched_at: '2026-12-07T10:00:00Z' }),
    null
  );
  const task = {
    allow_self_confirmation: true,
    launched_at: '2026-12-07T10:00:00Z',
    self_confirmation_delay_minutes: 5,
  };
  assert.equal(canSelfConfirm(task, Date.parse('2026-12-07T10:04:59Z')), false);
  assert.equal(canSelfConfirm(task, Date.parse('2026-12-07T10:05:00Z')), true);
});
