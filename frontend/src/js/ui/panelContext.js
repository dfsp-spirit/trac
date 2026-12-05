// @ts-check
/**
 * The one line above the panel's body.
 *
 * Normally it answers "how is the day going". While the catalogue is collecting
 * a parallel activity - or a replacement type for an existing entry - it answers
 * "what am I adding to / changing", which is the only place the source entry and
 * its carried-over range are visible before the form opens.
 */
import { dayLabel, daySummaries } from '../domain/diary.js';
import { changeContextText, parallelContextText } from './parallelText.js';

/**
 * @param {{
 *   diary: import('../domain/diary.js').ApiDiary,
 *   mode: 'catalogue' | 'form',
 *   parallel: { activity: import('../domain/diary.js').ApiActivity } | null,
 *   changing?: import('../domain/diary.js').ApiActivity | null,
 *   dayIndex: number,
 *   language: string,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 * }} input `changing` is the stored row the catalogue is picking a new type for.
 * @returns {string | null}
 */
export function panelContextText({ diary, mode, parallel, changing = null, dayIndex, language, t }) {
  if (parallel && mode === 'catalogue') {
    return parallelContextText({
      diary,
      activity: parallel.activity,
      language,
      t,
    });
  }
  if (changing && mode === 'catalogue') {
    return changeContextText({ diary, activity: changing, language, t });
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
 *   changing?: import('../domain/diary.js').ApiActivity | null,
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
