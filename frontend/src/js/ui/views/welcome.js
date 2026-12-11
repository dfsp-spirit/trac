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
 * @param {HTMLElement} host
 * @param {{
 *   session: any,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   onStart: () => Promise<void>,
 * }} view
 */
export function renderWelcome(host, { session, t, onStart }) {
  const failureSlot = el('div');
  const start = button('primary', t('diary.stage.welcomeStart'), () => void begin());
  const description =
    typeof session.description === 'string' ? session.description.trim() : '';
  const study = el('section', 't-welcome__study');
  study.append(el('h2', 't-welcome__study-title', session.study_name));
  if (description) {
    study.append(el('p', 't-welcome__study-description', description));
  }

  renderPage(host, {
    pageClass: 't-page--welcome',
    title: t('diary.stage.welcomeTitle'),
    lead: t('diary.stage.welcomeLead'),
    body: [
      study,
      el('p', 't-welcome__next', t('diary.stage.welcomeNext')),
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
