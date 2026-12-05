// @ts-check
/**
 * One visible answer per attempt, for a message that is already on screen.
 *
 * A refused save shows a notice. Pressing the same button again with the same
 * mistake changes nothing in the viewport, so the second press reads as "the
 * app did not register that" - the participant has no way to tell a repeat
 * refusal from a dead button. Restarting a short flash on every attempt gives
 * each press an answer without moving anything: the animation paints colour
 * only, so no text shifts and nobody loses the line they were reading.
 *
 * The class is `is-pulsing`; each component supplies its own keyframes
 * (`components.css`), because a notice flashes its background while the dark
 * toast flashes a ring. `prefers-reduced-motion` cancels those animations
 * (`styles/base.css`); the class then holds the same highlight still for the
 * same moment, so a repeat is still visible without motion. That is also why the
 * class is taken off by a timer rather than by `animationend`: with the
 * animation switched off, that event never comes.
 */

/** Slightly longer than the 600 ms flash in `components.css`. */
const HOLD_MS = 650;

/** @type {WeakMap<HTMLElement, number>} */
const attempts = new WeakMap();

/**
 * @param {HTMLElement} element
 * @returns {void}
 */
export function pulse(element) {
  // A counter, not a boolean: a third press can arrive while the second flash
  // still runs, and the older timer must not cancel the newer one.
  const attempt = (attempts.get(element) || 0) + 1;
  attempts.set(element, attempt);

  element.classList.remove('is-pulsing');
  // Reading layout between the two class writes restarts the animation. Without
  // it the removal and the re-add land in the same frame and cancel out, which
  // is exactly the case this exists for: the identical second refusal.
  void element.offsetWidth;
  element.classList.add('is-pulsing');

  window.setTimeout(() => {
    if (attempts.get(element) === attempt) element.classList.remove('is-pulsing');
  }, HOLD_MS);
}
