// @ts-check
/**
 * Participant ids for open studies.
 *
 * A closed study hands out an invitation link that already carries a `pid`. An
 * open study is shared as a plain `?study=...` link, so the id is created in the
 * browser on first load. That id is the participant's only credential - whoever
 * has it can open the diary - so it is long and random over the full character
 * set the backend accepts (`python: participant_ids.py`), not short and
 * numeric, which a guess could hit.
 */

/** Exactly the characters the backend's participant-id rule allows. */
const ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-';

/** 25 characters x 6 bits = 150 bits of entropy. */
const LENGTH = 25;

/**
 * Values at or above this are discarded instead of folded into the alphabet.
 * 64 symbols divide 256 exactly, so nothing is discarded today; the guard keeps
 * the mapping unbiased if the alphabet ever changes.
 */
const LIMIT = 256 - (256 % ALPHABET.length);

/**
 * @returns {string} A fresh random participant id.
 */
export function generateParticipantId() {
  const id = [];
  while (id.length < LENGTH) {
    const bytes = new Uint8Array(LENGTH);
    crypto.getRandomValues(bytes);
    for (const value of bytes) {
      if (value >= LIMIT) continue;
      id.push(ALPHABET[value % ALPHABET.length]);
      if (id.length === LENGTH) break;
    }
  }
  return id.join('');
}
