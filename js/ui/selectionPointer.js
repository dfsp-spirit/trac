// @ts-check
/**
 * Reading the timeline for the selection mode.
 *
 * The mode needs three things from the rendered week: which block a click landed
 * on, the blocks in visual order (for shift-ranges), and a way to bring one block
 * into view from its chip. All three are DOM questions, so they live here rather
 * than in the mode's state machine.
 */

/**
 * @param {Event} event
 * @returns {string | null} The clicked block's uuid, or null for anything else.
 */
export function clickedActivityUuid(event) {
  const target = event.target;
  const button = target instanceof Element ? target.closest('.t-event__btn') : null;
  return button instanceof HTMLElement ? button.dataset.uuid || null : null;
}

/**
 * @param {HTMLElement} host
 * @returns {string[]} Block uuids in document order: day, then time.
 */
export function timelineOrder(host) {
  return [...host.querySelectorAll('.t-event__btn')].map(
    (node) => /** @type {HTMLElement} */ (node).dataset.uuid || ''
  );
}

/**
 * Scroll a block into view and flash its outline, so a chip can answer "where is
 * this one?".
 *
 * @param {HTMLElement} host
 * @param {string} uuid
 */
export function revealActivity(host, uuid) {
  const button = host.querySelector(`.t-event__btn[data-uuid="${CSS.escape(uuid)}"]`);
  const item = button?.closest('.t-event');
  if (!(item instanceof HTMLElement)) return;
  item.scrollIntoView({ behavior: 'smooth', block: 'center' });
  item.classList.add('t-event--flash');
  setTimeout(() => item.classList.remove('t-event--flash'), 1200);
}
