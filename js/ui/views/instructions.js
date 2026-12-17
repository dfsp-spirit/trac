// @ts-check
/**
 * The instructions stage (D37): the study's own text, then one confirmation.
 *
 * No screenshots, no carousel, no "next/next/next" - this page is the study's
 * text and one confirmation. The app's own walk-through is separate and lives in
 * the menu (ui/helpDialog.js), not here.
 */
import { el, button } from '../dom.js';
import { renderPage, prose } from '../page.js';
import { inactivityNote } from '../inactivityNote.js';
import { notice } from '../notice.js';
import { instructionsTexts } from '../../domain/instructions.js';

/**
 * @param {HTMLElement} host
 * @param {{
 *   session: any,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   tCount: (key: string, count: number) => string,
 *   onComplete: () => Promise<void>,
 * }} view
 */
export function renderInstructions(host, { session, t, tCount, onComplete }) {
  const failureSlot = el('div');
  const done = button('primary', t('diary.stage.instructionsDone'), () => void complete());
  const texts = instructionsTexts(session);
  const body = [];
  if (texts.intro) body.push(prose(texts.intro));
  if (texts.instructions) body.push(prose(texts.instructions));
  body.push(failureSlot);

  renderPage(host, {
    eyebrow: session.study_name,
    title: texts.title || t('diary.stage.instructionsTitle'),
    body,
    appNote: inactivityNote(session, tCount),
    actions: [done],
  });

  async function complete() {
    done.disabled = true;
    failureSlot.replaceChildren();
    try {
      await onComplete();
    } catch {
      failureSlot.append(
        notice({
          title: t('diary.stage.failedTitle'),
          text: t('diary.stage.failedText'),
        })
      );
      done.disabled = false;
    }
  }
}
