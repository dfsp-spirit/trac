// @ts-check
/**
 * The `tasks` stage (D37): what the study still wants after the diary.
 *
 * Each task links straight to the study's outbound URL through the launch
 * endpoint, which logs the launch and redirects. Confirmation happens on the
 * provider's side and comes back to the API, so this page never decides that a
 * task is done - it lists what the server reports and offers a refresh.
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
 * @param {HTMLElement} host
 * @param {{
 *   session: any,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   onRefresh: () => Promise<void>,
 * }} view
 */
export function renderTasks(host, { session, t, onRefresh }) {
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
