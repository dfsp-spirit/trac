// @ts-check
/**
 * The app's own inactivity disclosure, for the two stages that open a timed
 * session (consent and instructions).
 *
 * It is deliberately not part of the study's Markdown: the app describes its
 * own session behaviour, so the note stays in the page frame and never inside
 * `prose()`. One helper keeps the guard and the wording identical on both
 * pages; the string is the existing drawer note, so de, en and sv already have
 * it.
 */
import { el, icon } from './dom.js';

const CLOCK = ['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', 'M12 7v5l3 2'];

/**
 * @param {any} session The study-config payload.
 * @param {(key: string, count: number) => string} tCount
 * @returns {HTMLElement | null} Null when the study does not use a timeout.
 */
export function inactivityNote(session, tCount) {
  const minutes = Number(session?.inactivity_timeout_minutes) || 0;
  if (!(minutes > 0)) return null;
  const note = el('div', 't-page__app-note');
  note.setAttribute('role', 'note');
  note.append(icon(CLOCK), el('p', null, tCount('diary.session.idleNote', minutes)));
  return note;
}
