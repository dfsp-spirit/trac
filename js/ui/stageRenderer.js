// @ts-check
/**
 * Rendering for every non-diary stage page (D37, D40).
 *
 * The stage machine decides *which* stage is active and owns the diary mount;
 * the pages themselves are a different responsibility and are kept here so the
 * machine stays small. Each callback re-asks the server and lets the machine
 * route again, exactly as before.
 */
import { renderConsent } from './views/consent.js';
import { renderInlineQuestionnaire } from './views/inlineQuestionnaire.js';
import { renderInstructions } from './views/instructions.js';
import { renderTasks } from './views/tasks.js';
import { renderThanks } from './views/thanks.js';
import { renderUnavailable } from './views/unavailable.js';
import { renderWelcome } from './views/welcome.js';

/**
 * @param {{
 *   route: string,
 *   host: HTMLElement,
 *   session: any,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   tCount: (key: string, count: number) => string,
 *   returnUrl: string | null,
 *   api: any,
 *   refresh: () => Promise<void>,
 * }} view
 */
export function renderStagePage({ route, host, session, t, tCount, returnUrl, api, refresh }) {
  if (route === 'welcome') {
    renderWelcome(host, {
      session,
      t,
      tCount,
      onStart: async () => {
        await api.startStudy();
        await refresh();
      },
    });
  } else if (route === 'consent') {
    renderConsent(host, {
      session,
      t,
      tCount,
      onDecide: async (given) => {
        await api.giveConsent(given);
        await refresh();
      },
    });
  } else if (route === 'instructions') {
    renderInstructions(host, {
      session,
      t,
      tCount,
      onComplete: async () => {
        await api.completeInstructions();
        await refresh();
      },
    });
  } else if (route === 'tasks') {
    const showTasks = () => {
      renderTasks(host, {
        session,
        t,
        onRefresh: refresh,
        onSelfConfirm: async (taskKey) => {
          await api.selfConfirmExternalTask(taskKey);
          await refresh();
        },
        onOpenInlineTask: (taskKey) => {
          const task = (Array.isArray(session.external_tasks) ? session.external_tasks : [])
            .find((/** @type {any} */ item) => item.task_key === taskKey);
          if (!task) {
            showTasks();
            return;
          }
          renderInlineQuestionnaire(host, {
            session,
            task,
            t,
            onBack: showTasks,
            onSubmit: async (answers) => {
              await api.submitInlineTask(taskKey, answers);
              await refresh();
            },
          });
        },
      });
    };
    showTasks();
  } else if (route === 'thanks') {
    renderThanks(host, { session, t, returnUrl });
  } else {
    renderUnavailable(host, { session, t });
  }
}
