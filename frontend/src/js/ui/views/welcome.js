// @ts-check
/**
 * The welcome stage: the first page after an invitation link.
 *
 * It exists so that "started" becomes an explicit, server-recorded moment
 * instead of being inferred from the first consent, instruction or activity.
 * Once Start has been clicked, the server routes the participant straight to
 * the next stage forever after; this view is never shown again.
 *
 * The layout is a title page rather than a form: a centred introduction, the
 * study's title and description between two rules, what happens next, and one
 * action. The app's own help and the study instructions are not repeated here.
 */
import { el, button } from '../dom.js';
import { renderPage } from '../page.js';
import { notice } from '../notice.js';

/**
 * The real steps this participant will meet, in order, using the same
 * study-config fields the stage resolver uses. The diary is always present;
 * everything else is included only when this study actually has it.
 *
 * @param {any} session
 * @param {(key: string) => string} t
 * @returns {string[]}
 */
export function welcomeSteps(session, t) {
  const steps = [];
  if (session.require_consent === true && session.consent_given !== true) {
    steps.push(t('diary.stage.welcomeStepConsent'));
  }
  const instructions =
    typeof session.study_text_instructions === 'string'
      ? session.study_text_instructions.trim()
      : '';
  if (instructions && session.instructions_completed !== true) {
    steps.push(t('diary.stage.welcomeStepInstructions'));
  }
  steps.push(t('diary.stage.welcomeStepDiary'));
  const tasks = Array.isArray(session.external_tasks) ? session.external_tasks : [];
  if (tasks.some((/** @type {any} */ task) => task && task.is_confirmed !== true)) {
    steps.push(t('diary.stage.welcomeStepTasks'));
  }
  return steps;
}

/**
 * The children the parent will fill in, in roster order (proxy studies only).
 *
 * Names only: the server sends no ids in this list, and a child without a stored
 * name falls back to a numbered label - the same choice the handoff page makes
 * for "the next child".
 *
 * @param {any} session
 * @param {(key: string, params?: Record<string, string | number>) => string} t
 * @returns {Array<{ index: number, name: string }>}
 */
export function welcomeChildren(session, t) {
  const children = session?.proxy?.children;
  if (!Array.isArray(children)) return [];
  return children.map((/** @type {any} */ child, /** @type {number} */ position) => {
    const index = Number(child?.index) || position + 1;
    const stored =
      typeof child?.display_name === 'string' ? child.display_name.trim() : '';
    return {
      index,
      name: stored || t('diary.stage.welcomeChildFallback', { index }),
    };
  });
}

/**
 * @param {Array<{ index: number, name: string }>} children
 * @param {{
 *   t: (key: string) => string,
 *   tCount: (key: string, count: number) => string,
 * }} deps
 * @returns {HTMLElement}
 */
function childrenSection(children, { t, tCount }) {
  const section = el('section', 't-welcome__children');
  section.append(
    el(
      'h2',
      't-welcome__children-title',
      tCount('diary.stage.welcomeChildrenTitle', children.length)
    )
  );
  const list = el('ol', 't-welcome__children-list');
  for (const child of children) list.append(el('li', 't-welcome__child', child.name));
  section.append(list);
  return section;
}

/**
 * @param {string[]} steps
 * @param {(key: string) => string} t
 * @returns {HTMLElement}
 */
function nextSteps(steps, t) {
  const section = el('section', 't-welcome__next');
  section.append(el('h2', 't-welcome__next-title', t('diary.stage.welcomeNextTitle')));
  const list = el('ol', 't-welcome__steps');
  for (const step of steps) list.append(el('li', 't-welcome__step', step));
  section.append(list);
  return section;
}

/**
 * @param {HTMLElement} host
 * @param {{
 *   session: any,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   tCount: (key: string, count: number) => string,
 *   onStart: () => Promise<void>,
 * }} view
 */
export function renderWelcome(host, { session, t, tCount, onStart }) {
  const failureSlot = el('div');
  const start = button('primary', t('diary.stage.welcomeStart'), () => void begin());
  const description =
    typeof session.description === 'string' ? session.description.trim() : '';
  const study = el('section', 't-welcome__study');
  study.append(el('h2', 't-welcome__study-title', session.study_name));
  if (description) {
    study.append(el('p', 't-welcome__study-description', description));
  }
  const steps = welcomeSteps(session, t);
  const next =
    steps.length > 1
      ? nextSteps(steps, t)
      : el('p', 't-welcome__next-single', t('diary.stage.welcomeNextDiary'));
  const children = welcomeChildren(session, t);

  renderPage(host, {
    pageClass: 't-page--welcome',
    title: t('diary.stage.welcomeTitle'),
    lead: t('diary.stage.welcomeLead'),
    body: [
      study,
      // A parent filling in several diaries should know which children and in
      // which order before starting; a self-report visitor has nothing here.
      ...(children.length > 0 ? [childrenSection(children, { t, tCount })] : []),
      next,
      failureSlot,
    ],
    actions: [start],
  });

  async function begin() {
    start.disabled = true;
    failureSlot.replaceChildren();
    try {
      await onStart();
    } catch {
      failureSlot.append(
        notice({
          title: t('diary.stage.failedTitle'),
          text: t('diary.stage.failedText'),
        })
      );
      start.disabled = false;
    }
  }
}
