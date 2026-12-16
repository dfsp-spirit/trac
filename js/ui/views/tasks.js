// @ts-check
/**
 * The `tasks` stage (D37): what the study still wants after the diary.
 *
 * Each task links straight to the study's outbound URL through the launch
 * endpoint, which logs the launch and redirects. Confirmation normally comes
 * from the provider's callback; a callback task may also opt into an explicit
 * participant self-confirmation after a server-enforced delay. Either way this
 * page never decides that a task is done - it asks the server and re-reads what
 * the server reports, and also offers a refresh.
 *
 * Nor does it decide what may be opened. The server sends `locked_reason` per
 * task: every task of level n must be confirmed before level n + 1 opens, and a
 * study that requires the diary keeps all of them closed until it is submitted
 * (a payment task is the reason that setting exists). A locked task is rendered
 * as a lock with the reason, never as a link that goes nowhere.
 *
 * The page has nothing to submit, and no primary call to action: the work
 * happens on the provider's site. "Refresh" only re-reads the server, and the
 * title counts the tasks still owed so the page does not claim there is exactly
 * one step when there are more.
 */
import {
  canSelfConfirm,
  selfConfirmationAvailableAt,
  taskState,
  remainingTaskCount,
  TASK_DONE,
  TASK_LOCKED,
  TASK_PENDING,
} from '../../domain/externalTasks.js';
import { el, button, icon } from '../dom.js';
import { renderPage } from '../page.js';

const CHECK = ['M5 13l4 4L19 7'];
const LOCK = [
  'M7 11V8a5 5 0 0 1 10 0v3',
  'M6 11h12a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1z',
];
const PENDING = ['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', 'M12 7v5l3 2'];

/** @type {Record<'task_level' | 'diary', string>} */
const LOCKED_KEY = {
  task_level: 'diary.stage.taskLockedLevel',
  diary: 'diary.stage.taskLockedDiary',
};

/**
 * @param {any} task
 * @param {(key: string, params?: Record<string, string | number>) => string} t
 * @param {(taskKey: string) => Promise<void>} onSelfConfirm
 * @returns {HTMLElement | null}
 */
function buildSelfConfirmation(task, t, onSelfConfirm) {
  const availableAt = selfConfirmationAvailableAt(task);
  if (!availableAt) return null;
  const availableAtMs = Date.parse(availableAt);
  if (!Number.isFinite(availableAtMs)) return null;

  const panel = el('div', 't-task__self-confirm');
  const label = el('label', 't-task__self-confirm-check');
  const checkbox = /** @type {HTMLInputElement} */ (el('input', 't-task__self-confirm-input'));
  checkbox.type = 'checkbox';
  label.append(checkbox, el('span', null, t('diary.stage.taskSelfConfirmCheckbox')));

  const hint = el('p', 't-task__self-confirm-hint');
  const action = /** @type {HTMLButtonElement} */ (
    el('button', 't-btn t-btn--secondary t-btn--sm', t('diary.stage.taskSelfConfirmAction'))
  );
  action.type = 'button';
  const status = el('span', 't-task__self-confirm-status');
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  panel.append(label, hint, action, status);

  function updateAvailability() {
    const available = canSelfConfirm(task);
    action.disabled = !available;
    checkbox.disabled = !available;
    if (available) {
      hint.textContent = t('diary.stage.taskSelfConfirmHint');
    } else {
      const remainingMs = Math.max(0, availableAtMs - Date.now());
      const minutes = Math.max(1, Math.ceil(remainingMs / 60_000));
      hint.textContent = t('diary.stage.taskSelfConfirmAvailableIn', { minutes });
    }
    return available;
  }
  function scheduleUpdate() {
    if (updateAvailability()) return;
    const delay = Math.max(0, availableAtMs - Date.now());
    if (delay <= 0) return;
    setTimeout(() => {
      if (!panel.isConnected) return;
      if (!updateAvailability()) scheduleUpdate();
    }, Math.min(delay, 60_000));
  }

  action.addEventListener('click', async () => {
    if (!checkbox.checked) {
      status.textContent = t('diary.stage.taskSelfConfirmNeedCheckbox');
      checkbox.focus();
      return;
    }
    action.disabled = true;
    checkbox.disabled = true;
    status.textContent = t('diary.stage.taskSelfConfirmSaving');
    try {
      await onSelfConfirm(task.task_key);
    } catch {
      status.textContent = t('diary.stage.taskSelfConfirmFailed');
      updateAvailability();
    }
  });

  scheduleUpdate();
  return panel;
}

/**
 * @param {HTMLElement} host
 * @param {{
 *   session: any,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   onRefresh: () => Promise<void>,
 *   onSelfConfirm?: (taskKey: string) => Promise<void>,
 *   onOpenInlineTask?: (taskKey: string) => void,
 * }} view
 */
export function renderTasks(host, { session, t, onRefresh, onSelfConfirm, onOpenInlineTask }) {
  const tasks = Array.isArray(session.external_tasks) ? session.external_tasks : [];
  const remaining = remainingTaskCount(tasks);

  const list = el('ul', 't-task-list');
  for (const task of tasks) {
    const item = el('li', 't-task');
    const body = el('div', 't-task__body');
    body.append(el('span', 't-task__name', task.name));
    if (task.description) body.append(el('span', 't-task__hint', task.description));

    const state = taskState(task);
    if (state.state === TASK_PENDING) {
      const pending = el('span', 't-task__pending');
      pending.append(icon(PENDING));
      pending.append(el('span', null, t('diary.stage.taskPending')));
      body.append(pending);
    }
    if (state.state !== TASK_DONE && state.state !== TASK_LOCKED && typeof onSelfConfirm === 'function') {
      const control = buildSelfConfirmation(task, t, onSelfConfirm);
      if (control) body.append(control);
    }
    item.append(body);

    if (state.state === TASK_DONE) {
      const done = el('span', 't-task__done');
      done.append(icon(CHECK));
      done.append(el('span', 't-vh', t('diary.stage.taskDone')));
      item.append(done);
    } else if (state.state === TASK_LOCKED) {
      // The reason is visible text, not a visually-hidden label: a padlock on
      // its own does not tell anyone what to do about it.
      const locked = el('span', 't-task__locked');
      locked.append(icon(LOCK));
      locked.append(el('span', null, t(LOCKED_KEY[state.reason || 'task_level'])));
      item.append(locked);
    } else if (task.task_type === 'inline_questionnaire') {
      const answer = el(
        'button',
        't-btn t-btn--secondary t-btn--sm',
        t('diary.stage.taskAnswer')
      );
      answer.type = 'button';
      answer.addEventListener('click', () => {
        if (typeof onOpenInlineTask === 'function') onOpenInlineTask(task.task_key);
      });
      item.append(answer);
    } else {
      // A pending task keeps its link: if the participant did not finish, this
      // is the only way back. The label says "again" so it does not read as the
      // next step of a task they already completed.
      const label =
        state.state === TASK_PENDING
          ? t('diary.stage.taskReopen')
          : t('diary.stage.taskOpen');
      const open = el('a', 't-btn t-btn--secondary t-btn--sm', label);
      open.href = task.continuation_url;
      open.rel = 'noopener';
      item.append(open);
    }
    list.append(item);
  }

  // Secondary, not primary: finishing happens on the provider's site, so
  // nothing on this page should look like the button that submits the study.
  const again = button('secondary', t('diary.stage.tasksRefresh'), () => void refresh());

  const title =
    remaining === 1
      ? t('diary.stage.tasksTitleOne')
      : t('diary.stage.tasksTitleMany', { count: remaining });

  const section = el('div', 't-task-section');
  section.append(el('p', 't-hint', t('diary.stage.tasksExpectation')), list);

  renderPage(host, {
    eyebrow: session.study_name,
    title,
    lead: t('diary.stage.tasksLead'),
    body: [section],
    actions: [again],
  });

  async function refresh() {
    again.disabled = true;
    try {
      await onRefresh();
    } finally {
      again.disabled = false;
    }
  }
}
