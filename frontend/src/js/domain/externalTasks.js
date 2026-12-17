// @ts-check
/**
 * External tasks, as pure functions (D37, D41).
 *
 * Two things in the URL contract are the client's job and nothing else:
 * reading the callback parameters a provider returns with, and deciding what
 * one task in the payload looks like to a participant. Both are here so the
 * views and the boot sequence stay free of string parsing, and both are tested
 * without a browser.
 *
 * Which task is *allowed* is not decided here. `locked_reason` comes from the
 * server (`api.py::_get_participant_external_tasks`), which owns the rule that
 * every task of level n must be confirmed before level n + 1 opens, and that a
 * study requiring a diary keeps every task closed until it is submitted. The
 * client renders that answer; a second copy of the rule here would be a second
 * place to get it wrong.
 */

/** A finished task: the provider confirmed it, or the study never needed it. */
export const TASK_DONE = 'done';
/** A task the participant can open right now. */
export const TASK_OPEN = 'open';
/** A task the participant opened; the provider has not confirmed it yet. */
export const TASK_PENDING = 'pending';
/** A task the server says is closed, with the reason it gave. */
export const TASK_LOCKED = 'locked';

/** Callback parameters, per `dev_tools/plans/external-tasks-v2.md` §5. */
const TASK_KEY_PARAMS = ['callback_task_key', 'task_key'];
const TOKEN_PARAMS = ['callback_token', 'token'];

/**
 * @typedef {{ taskKey: string, assignedToken: string, hmac: string | null }} CallbackParams
 * @typedef {{ state: 'done' | 'open' | 'pending' | 'locked', reason: 'task_level' | 'diary' | null }} TaskState
 */

/**
 * The confirmation a provider hands back when it returns the participant.
 *
 * Returns null unless both the task key and the token are present: a URL with
 * only one of them is not a callback, and guessing would confirm the wrong task.
 * The prefixed names win when both spellings appear, as documented.
 *
 * @param {string} search e.g. "?pid=bernd&callback_task_key=payment&callback_token=abc"
 * @returns {CallbackParams | null}
 */
export function parseCallbackParams(search) {
  const params = new URLSearchParams(search || '');
  const pick = (/** @type {string[]} */ keys) => {
    for (const key of keys) {
      const value = (params.get(key) || '').trim();
      if (value) return value;
    }
    return '';
  };

  const taskKey = pick(TASK_KEY_PARAMS);
  const assignedToken = pick(TOKEN_PARAMS);
  if (!taskKey || !assignedToken) return null;

  return { taskKey, assignedToken, hmac: pick(['hmac']) || null };
}

/**
 * Remove the callback parameters once they have been redeemed.
 *
 * The token is a credential for one task; leaving it in the address bar - and
 * in the history entry the participant may share - serves no purpose after the
 * server has accepted it. Everything else in the query string is kept.
 *
 * @param {string} search e.g. "?study=adult&pid=bernd&callback_task_key=payment"
 * @returns {string} e.g. "?study=adult&pid=bernd", or "" when nothing is left
 */
export function withoutCallbackParams(search) {
  const params = new URLSearchParams(search || '');
  for (const key of [...TASK_KEY_PARAMS, ...TOKEN_PARAMS, 'hmac']) {
    params.delete(key);
  }
  const rest = params.toString();
  return rest ? `?${rest}` : '';
}

/**
 * When the participant may self-report completion, if the task allows it.
 *
 * The server sends `self_confirmation_available_at`; the fallback computes it
 * from `launched_at` + delay for older payloads. Returns an ISO string or null.
 *
 * @param {{ allow_self_confirmation?: boolean, is_confirmed?: boolean, launched_at?: string | null, self_confirmation_delay_minutes?: number, self_confirmation_available_at?: string | null }} task
 * @returns {string | null}
 */
export function selfConfirmationAvailableAt(task) {
  if (!task?.allow_self_confirmation || task?.is_confirmed || !task?.launched_at) {
    return null;
  }
  const explicit = Date.parse(task.self_confirmation_available_at || '');
  if (Number.isFinite(explicit)) return new Date(explicit).toISOString();
  const launched = Date.parse(task.launched_at);
  if (!Number.isFinite(launched)) return null;
  const rawDelay = Number(task.self_confirmation_delay_minutes);
  const minutes = Number.isFinite(rawDelay) && rawDelay >= 0 ? rawDelay : 0;
  return new Date(launched + minutes * 60_000).toISOString();
}

/**
 * Whether the delay has elapsed now. The server enforces the same rule.
 *
 * @param {{ allow_self_confirmation?: boolean, is_confirmed?: boolean, launched_at?: string | null, self_confirmation_delay_minutes?: number, self_confirmation_available_at?: string | null }} task
 * @param {number} [nowMs]
 * @returns {boolean}
 */
export function canSelfConfirm(task, nowMs = Date.now()) {
  const availableAt = selfConfirmationAvailableAt(task);
  return Boolean(availableAt && nowMs >= Date.parse(availableAt));
}

/**
 * What the participant should see for one task.
 *
 * `locked_reason` is authoritative when present. The `continuation_url` check is
 * the fallback for a payload without it (an older server, or a task whose link
 * the server withheld for the same reason): a task with no link cannot be
 * opened, so rendering no link is the only honest option.
 *
 * `launched_at` only means the participant left for the provider. A callback
 * task that was launched but not confirmed is "pending": worth showing as such,
 * but still open, because reopening is the only way to resume if they did not
 * finish. A task that completes without a callback never becomes pending.
 *
 * @param {{ is_confirmed?: boolean, task_type?: string, locked_reason?: string | null, continuation_url?: string, launched_at?: string | null, confirmation_type?: string }} task
 * @returns {TaskState}
 */
export function taskState(task) {
  if (task?.is_confirmed) return { state: TASK_DONE, reason: null };
  if (task?.locked_reason === 'diary') return { state: TASK_LOCKED, reason: 'diary' };
  if (task?.locked_reason === 'task_level') {
    return { state: TASK_LOCKED, reason: 'task_level' };
  }
  if (task?.task_type === 'inline_questionnaire') {
    return { state: TASK_OPEN, reason: null };
  }
  if (!task?.continuation_url) return { state: TASK_LOCKED, reason: 'task_level' };
  if (task.launched_at && task.confirmation_type === 'callback') {
    return { state: TASK_PENDING, reason: null };
  }
  return { state: TASK_OPEN, reason: null };
}

/**
 * How many tasks are still owed, for the page title.
 *
 * Confirmed tasks are done; everything else still counts, whether it is open
 * now or waits behind a level or the diary. The list below shows the same tasks,
 * so the number and the list cannot drift apart.
 *
 * @param {Array<{ is_confirmed?: boolean }> | null | undefined} tasks
 * @returns {number}
 */
export function remainingTaskCount(tasks) {
  if (!Array.isArray(tasks)) return 0;
  return tasks.filter((task) => !task?.is_confirmed).length;
}
