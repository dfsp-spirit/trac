// @ts-check
/**
 * The composition root's outside edge: find the app element, run `mount()`, and
 * hand a startup failure to the boot guard (`js/boot-guard.js`), which owns the
 * panel. A `CustomEvent` rather than a global keeps the architecture rule that
 * app code does not assign to `window`.
 */
import { config } from '../config.js';

/** How much of a failure message is shown; a stack is not a participant's text. */
const MAX_REPORTED_PROBLEM = 1200;

/**
 * @param {unknown} error
 * @param {string | null} [contact]
 */
export function reportBootFailure(error, contact = typeof config.supportContact === 'string' ? config.supportContact : null) {
  console.error('[boot] the app could not start:', error);
  const message = error instanceof Error ? error.message : String(error);
  document.dispatchEvent(
    new CustomEvent('trac:boot-failed', {
      detail: { message: message.slice(0, MAX_REPORTED_PROBLEM), contact },
    })
  );
}

/**
 * @param {(inputs: { root: HTMLElement, params: URLSearchParams }) => unknown} mount
 */
export function boot(mount) {
  const root = document.querySelector('.t-app');
  if (!(root instanceof HTMLElement)) return;
  try {
    mount({ root, params: new URLSearchParams(window.location.search) });
  } catch (error) {
    reportBootFailure(error);
    throw error;
  }
}
