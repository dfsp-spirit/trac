// @ts-check
/**
 * The welcome stage: the first page after an invitation link.
 *
 * It exists so that "started" becomes an explicit, server-recorded moment
 * instead of being inferred from the first consent, instruction or activity.
 * Once Start has been clicked, the server routes the participant straight to
 * the next stage forever after; this view is never shown again.
 *
 * The page is deliberately thin: study name, the study's description and one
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

  renderPage(host, {
    title: t('diary.stage.welcomeTitle', { study: session.study_name }),
    lead: description || null,
    body: [failureSlot],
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
