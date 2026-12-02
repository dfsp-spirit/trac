// @ts-check
/**
 * The one line above the panel's body.
 *
 * Normally it answers "how is the day going". While the catalogue is collecting
 * a parallel activity it answers "what am I adding to", which is the only place
 * the carried-over time range is visible before the form opens.
 */
import { dayLabel, daySummaries } from '../domain/diary.js';
import { parallelContextText } from './parallelText.js';

/**
 * @param {{
 *   diary: import('../domain/diary.js').ApiDiary,
 *   mode: 'catalogue' | 'form',
 *   parallel: { activity: import('../domain/diary.js').ApiActivity } | null,
 *   dayIndex: number,
 *   language: string,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 * }} input
 * @returns {string | null}
 */
export function panelContextText({ diary, mode, parallel, dayIndex, language, t }) {
  if (parallel && mode === 'catalogue') {
    return parallelContextText({
      diary,
      activity: parallel.activity,
      language,
      t,
    });
  }

  const summaries = daySummaries(diary);
  const summary = summaries[dayIndex] || summaries[0];
  if (!summary) return null;
  const required = diary.timeline.min_coverage || 0;
  const state = summary.meets
    ? t('diary.panel.met')
    : summary.hasData
      ? t('diary.panel.toGo', { minutes: Math.max(0, required - summary.coverage) })
      : t('diary.panel.emptyDay');
  return `${dayLabel(summary, language)}: ${state}`;
}

/**
 * Write the context line, or leave it as it is when there is nothing to say.
 *
 * @param {HTMLElement} node
 * @param {{
 *   diary: import('../domain/diary.js').ApiDiary,
 *   mode: 'catalogue' | 'form',
 *   parallel: { activity: import('../domain/diary.js').ApiActivity } | null,
 *   dayIndex: number,
 *   language: string,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 * }} input
 */
export function renderPanelContext(node, input) {
  const text = panelContextText(input);
  if (!text) return;
  node.textContent = text;
  node.hidden = false;
}
