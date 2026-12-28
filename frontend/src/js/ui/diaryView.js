// @ts-check
/**
 * The diary view: the timeline, the day rail, the phone day selector, the
 * read-only notice and the progress line, rendered together.
 *
 * It exists so that the composition root stays wiring. Everything here is
 * "given this state, show it"; the state itself lives in state/diary.js and is
 * never written from this module - day-in-view is reported back through
 * `onDayInView`, and the caller decides what to do with it.
 */
import { progress } from '../domain/diary.js';
import { hasParallelEntries, parallelAllowedIds } from '../domain/parallel.js';
import { timingFor } from '../domain/timing.js';
import { icon } from './dom.js';
import { renderDiaryNotice } from './diaryNotice.js';
import { renderDayNav, watchDayInView } from './dayNav.js';
import { renderDayRail } from './dayRail.js';
import { frequencyLabelLookup } from './activitySearch.js';
import { minutesAtViewportTop, renderTimeline } from './timeline.js';
import { createTimelinePreview } from './timelinePreview.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   root: HTMLElement,
 *   timelineHost: HTMLElement,
 *   railList: HTMLElement,
 *   nav: { prev: HTMLAnchorElement | null, next: HTMLAnchorElement | null, label: HTMLElement | null, meta: HTMLElement | null },
 *   noticesHost: HTMLElement,
 *   progressNote: HTMLElement,
 *   topbar: HTMLElement,
 *   t: Translator,
 *   review: {
 *     button: HTMLElement | null,
 *     open: () => void,
 *   },
 *   onDayInView: (index: number) => void,
 *   onTimelineRendered: () => void,
 * }} deps `review.button` is the top bar's way into the review; it turns black
 *   and says "send" once every day meets its requirement.
 */
export function createDiaryView({
  root,
  timelineHost,
  railList,
  nav,
  noticesHost,
  progressNote,
  topbar,
  t,
  review,
  onDayInView,
  onTimelineRendered,
}) {
  /** @type {HTMLElement[]} */
  let sections = [];
  /** @type {import('../domain/diary.js').ApiDiary | null} */
  let lastDiary = null;
  /** @type {boolean | null} */
  let ctaReady = null;
  /** @type {null | (() => void)} */
  let stopSpy = null;
  let parallelHintDismissed = false;
  // The range an open form is holding, drawn into the timeline it belongs to.
  const preview = createTimelinePreview({ timelineHost });

  /**
   * The timeline is expensive to build and does not depend on which day is in
   * view, so it is only rebuilt when the diary or the language changed. The
   * rail, the selector and the progress line follow every state change.
   *
   * @param {{
   *   diary: import('../domain/diary.js').ApiDiary,
   *   language: string,
   *   revision: number,
   *   currentDay: number,
   *   locked: boolean,
   *   catalogue: any,
   *   shortcuts?: boolean,
   *   dragResize?: boolean,
   *   seeded?: boolean,
   * }} view `catalogue` is where the words for a stored frequency key live.
   *   `shortcuts` is the participant's switch (D31): the block's arrow-key hint
   *   advertises nothing while it is off. `dragResize` is the optional desktop
   *   edge-drag switch (`ui/dragResize.js`); handles are only rendered while it
   *   is on and the diary is editable. `seeded` is a diary filled from a
   *   sibling's copy and not changed yet: complete, but the parent has to adapt
   *   it before "ready to send" is the right thing to say.
   */
  function render({
    diary,
    language,
    revision,
    currentDay,
    locked,
    catalogue,
    shortcuts = true,
    dragResize = false,
    seeded = false,
  }) {
    lastDiary = diary;
    // A submitted diary is read-only: no action is offered on its blocks.
    /** @type {Set<string>} */
    const parallelIds = locked ? new Set() : parallelAllowedIds(diary);
    const parallelUsed = hasParallelEntries(diary);
    // The inline hint waits for a third entry: after two, the participant has
    // just learned to add activities - and the second one is often sleep, where
    // "did you do something at the same time?" has an obvious no. It only makes
    // sense while some entry still has a free lane beside it.
    const showParallelNotice =
      !locked && !parallelUsed && parallelIds.size > 0 && diary.activities.length >= 3;
    // The block explains its arrow keys on hover; a submitted diary has no
    // editable block and a switched-off keyboard has nothing to advertise.
    const showNudgeHint = !locked && shortcuts !== false;
    const showResizeGrips = !locked && dragResize === true;
    const upToDate =
      timelineHost.childElementCount > 0 &&
      timelineHost.dataset.language === language &&
      timelineHost.dataset.revision === String(revision) &&
      timelineHost.dataset.nudgeHint === String(showNudgeHint) &&
      timelineHost.dataset.resizeGrips === String(showResizeGrips);

    if (!upToDate) {
      sections = renderTimeline(timelineHost, {
        diary,
        language,
        t,
        frequencyLabel: frequencyLabelLookup(catalogue),
        parallelIds,
        showParallelHint: !locked && !parallelUsed,
        showNudgeHint,
        showResizeGrips,
      });
      timelineHost.dataset.language = language;
      timelineHost.dataset.revision = String(revision);
      timelineHost.dataset.nudgeHint = String(showNudgeHint);
      timelineHost.dataset.resizeGrips = String(showResizeGrips);
      stopSpy?.();
      stopSpy = watchDayInView(sections, topbar, onDayInView);
      onTimelineRendered();
    }

    const done = progress(diary);
    const ready = !locked && done.total > 0 && done.done === done.total;
    // A copied week is complete by construction. Until the parent changes
    // something, the page asks them to adapt it instead of offering the submit.
    const invite = ready && !seeded;
    const parallelHint =
      showParallelNotice && !parallelHintDismissed
        ? {
            onDismiss: () => {
              parallelHintDismissed = true;
              noticesHost.replaceChildren();
            },
          }
        : null;
    renderDiaryNotice(noticesHost, {
      submitted: locked,
      ready: invite,
      seeded,
      t,
      onReview: review.open,
      parallelHint,
    });
    renderDayRail(railList, { diary, language, t, currentDay });
    renderDayNav(nav, { diary, language, currentDay, t });
    progressNote.hidden = false;
    progressNote.textContent = t('diary.progress.summary', done);
    renderCta(invite);
  }

  /**
   * The top bar button says "check" until the week can be sent, and then becomes
   * the black action with the word people look for. Only the words and the style
   * change: it always opens the review, so the last step stays confirmed.
   *
   * @param {boolean} ready
   */
  function renderCta(ready) {
    const button = review.button;
    if (!button) return;

    // The label is set here rather than by the document-wide translation pass,
    // because it depends on the state - so it is also refreshed on a language
    // switch, which is the one time the state has not changed.
    const label = button.querySelector('span');
    const text = t(ready ? 'diary.review.ctaReady' : 'diary.shell.submit');
    if (label && label.textContent !== text) label.textContent = text;

    if (ctaReady === ready) return;
    ctaReady = ready;

    button.classList.toggle('t-btn--primary', ready);
    button.classList.toggle('t-btn--secondary', !ready);
    button.dataset.ready = ready ? 'true' : 'false';
    const svg = button.querySelector('svg');
    if (svg) {
      svg.replaceWith(
        icon(
          ready
            ? ['M12 4v11', 'M7 9l5-5 5 5', 'M5 19h14']
            : ['M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z', 'M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z']
        )
      );
    }
  }

  return {
    render,

    /** The pending-range layer (`ui/timelinePreview.js`), for the panel. */
    preview,

    /** @returns {HTMLElement[]} */
    sections: () => sections,

    /**
     * A sensible default start for "add activity" when nothing was tapped: the
     * minute currently under the top bar.
     *
     * @param {number} dayIndex
     * @returns {number}
     */
    minutesAtTop: (dayIndex) =>
      minutesAtViewportTop(sections[dayIndex], root, timingFor(lastDiary).step),

    destroy() {
      stopSpy?.();
      stopSpy = null;
    },
  };
}
