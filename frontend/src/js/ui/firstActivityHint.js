// @ts-check
/**
 * A small desktop-only starter hint beside the activity catalogue.
 *
 * Phones get the floating "Add activity" button; at 1200px and above that
 * button is hidden and the activity panel is the place to start. The hint shows
 * only while the diary is empty, disappears after the first saved activity, and
 * can be dismissed. Dismissal is the same opaque-key browser preference as the
 * message banners, so it reuses `ui/dismissedMessages.js` - the one module that
 * touches device storage - and never reaches the server.
 */
import { createDismissedMessages } from './dismissedMessages.js';

export const FIRST_HINT_DISMISS_KEY = 'first-activity-hint';

/**
 * Whether the hint belongs on screen. Separated so the rule is testable
 * without a DOM.
 *
 * @param {{
 *   isWide: boolean,
 *   hasDiary: boolean,
 *   hasEntries: boolean,
 *   dismissed: boolean,
 * }} state
 * @returns {boolean}
 */
export function shouldShowFirstHint({ isWide, hasDiary, hasEntries, dismissed }) {
  return Boolean(isWide && hasDiary && !hasEntries && !dismissed);
}

/**
 * @param {{
 *   host: HTMLElement,
 *   isWide: () => boolean,
 *   getDiary: () => any,
 * }} deps
 */
export function createFirstActivityHint({ host, isWide, getDiary }) {
  const hint = /** @type {HTMLElement | null} */ (
    host.querySelector('[data-slot="first-hint"]')
  );
  const dismiss = /** @type {HTMLElement | null} */ (
    host.querySelector('[data-slot="first-hint-dismiss"]')
  );
  if (!hint || !dismiss) {
    return { sync() {}, destroy() {} };
  }

  const dismissals = createDismissedMessages();
  let dismissed = dismissals.has(FIRST_HINT_DISMISS_KEY);

  function sync() {
    const diary = getDiary();
    const activities = Array.isArray(diary?.activities) ? diary.activities : [];
    // Once the participant has an entry, the hint has served its purpose and
    // must not return if they later clear the diary again.
    if (activities.length > 0 && !dismissed) {
      dismissed = true;
      dismissals.remember(FIRST_HINT_DISMISS_KEY);
    }
    if (hint) {
      hint.hidden = !shouldShowFirstHint({
        isWide: isWide(),
        hasDiary: Boolean(diary),
        hasEntries: activities.length > 0,
        dismissed,
      });
    }
  }

  function onDismiss() {
    dismissed = true;
    dismissals.remember(FIRST_HINT_DISMISS_KEY);
    sync();
  }

  dismiss.addEventListener('click', onDismiss);
  sync();

  return {
    sync,
    destroy() {
      dismiss.removeEventListener('click', onDismiss);
    },
  };
}
