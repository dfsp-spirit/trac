// @ts-check
/**
 * The timeline side of the optional edge-drag gesture: pointer-to-minute
 * mapping and the live preview painted on the dragged block.
 *
 * Kept apart from the gesture so the gesture file stays about pointer events,
 * and so this arithmetic can be read in one place.
 */
import { MINUTES_PER_DAY, formatClock } from '../domain/time.js';

/**
 * @typedef {{
 *   item: HTMLElement,
 *   isTail: boolean,
 *   dayStart: number,
 *   timeNode: HTMLElement | null,
 *   timeNodes: Node[] | null,
 *   startVar: string,
 *   durVar: string,
 * }} PreviewTarget
 */

/**
 * @param {HTMLElement} track
 * @param {number} clientY
 * @returns {number} Minutes since the day's start, clamped to the track.
 */
export function pointerMinute(track, clientY) {
  const rect = track.getBoundingClientRect();
  if (!(rect.height > 0)) return 0;
  const ratio = Math.min(1, Math.max(0, (clientY - rect.top) / rect.height));
  return ratio * MINUTES_PER_DAY;
}

/**
 * @param {PreviewTarget} target
 * @param {{ startMinutes: number, endMinutes: number }} next
 */
export function paintResize(target, next) {
  const start = target.isTail ? 0 : next.startMinutes;
  const end = target.isTail
    ? Math.min(MINUTES_PER_DAY, next.endMinutes - MINUTES_PER_DAY)
    : Math.min(MINUTES_PER_DAY, next.endMinutes);
  const duration = Math.max(0, end - start);
  target.item.style.setProperty('--start-min', String(start));
  target.item.style.setProperty('--dur-min', String(duration));

  if (!target.timeNode) return;
  const prefix = target.isTail ? '↑ ' : '';
  const suffix = next.endMinutes > MINUTES_PER_DAY ? ' ↓' : '';
  target.timeNode.textContent =
    `${prefix}${formatClock(start, target.dayStart)} – ` +
    `${formatClock(end, target.dayStart)}${suffix}`;
}

/** @param {PreviewTarget} target */
export function restoreResize(target) {
  if (!target.item.isConnected) return;
  target.item.style.setProperty('--start-min', target.startVar);
  target.item.style.setProperty('--dur-min', target.durVar);
  if (target.timeNode && target.timeNodes) {
    target.timeNode.replaceChildren(...target.timeNodes);
  }
}
