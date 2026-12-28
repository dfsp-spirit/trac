// @ts-check
/**
 * The shell contract: every element main.js needs, looked up in one place.
 *
 * Keeping the lookups here means the wiring reads as wiring - a list of handles
 * and what is connected to them - and a renamed id fails in one obvious file.
 * Anything optional is nullable; the required slots throw, because a missing
 * one is a broken page, not a degraded one.
 */

/**
 * @param {HTMLElement} root
 */
export function readShell(root) {
  /** @param {string} selector @returns {HTMLElement} */
  const must = (selector) => {
    const node = root.querySelector(selector);
    if (!(node instanceof HTMLElement)) throw new Error(`Missing element ${selector}`);
    return node;
  };

  /** @param {string} selector @returns {HTMLElement | null} */
  const maybe = (selector) => {
    const node = root.querySelector(selector);
    return node instanceof HTMLElement ? node : null;
  };

  return {
    root,
    topbar: must('#topbar'),
    forWhom: maybe('#for-whom'),
    daysHost: must('#days'),
    stageHost: must('#stage-host'),
    shell: must('.t-shell'),
    dayNav: must('.t-daynav'),
    noticesHost: must('#timeline-notices'),
    railList: must('#rail-list'),
    railDragResize: /** @type {HTMLInputElement | null} */ (maybe('#drag-resize')),
    copyDays: maybe('#copy-days'),
    copyDaysHint: maybe('#copy-days-hint'),
    selectActivities: maybe('#select-activities'),
    selectionTray: maybe('#selection-tray'),
    selectionCount: maybe('#selection-count'),
    selectionHint: maybe('#selection-hint'),
    selectionEmpty: maybe('#selection-empty'),
    selectionChips: maybe('#selection-chips'),
    selectionError: maybe('#selection-error'),
    selectionCopy: maybe('#selection-copy'),
    selectionMove: maybe('#selection-move'),
    selectionChange: maybe('#selection-change'),
    selectionDelete: maybe('#selection-delete'),
    selectionClear: maybe('#selection-clear'),
    selectionDone: maybe('#selection-done'),
    progressNote: must('#progress-note'),
    fab: must('#fab'),
    submitBtn: must('#submit-btn'),
    toastRegion: must('#toast-region'),
    sectionHost: maybe('#panel-host'),
    dialogHost: /** @type {HTMLDialogElement | null} */ (maybe('#dialog-host')),
    template: /** @type {HTMLTemplateElement | null} */ (maybe('#activity-panel-tpl')),
    languageSelect: /** @type {HTMLSelectElement | null} */ (maybe('#language-select')),
    menuLanguageBlock: maybe('#menu-language-block'),
    sessionNote: maybe('#session-note'),
    menu: /** @type {HTMLDialogElement | null} */ (maybe('#menu')),
    menuOpen: maybe('#menu-open'),
    menuClose: maybe('#menu-close'),
    helpOpen: maybe('#help-open'),
    feedbackOpen: maybe('#feedback-open'),
    menuFeedback: maybe('#menu-feedback'),
    menuFeedbackItem: maybe('#menu-feedback-item'),
    menuContact: maybe('#menu-contact'),
    menuContactItem: maybe('#menu-contact-item'),
    menuShortcuts: maybe('#menu-shortcuts'),
    menuInstructions: maybe('#menu-instructions'),
    menuInstructionsItem: maybe('#menu-instructions-item'),
    menuHelp: maybe('#menu-help'),
    menuHelpItem: maybe('#menu-help-item'),
    menuPagesBlock: maybe('#menu-pages-block'),
    menuPages: maybe('#menu-pages'),
    menuLegalBlock: maybe('#menu-legal-group'),
    menuLegal: maybe('#menu-legal'),
    menuSkip: maybe('#menu-skip'),
    menuSkipItem: maybe('#menu-skip-item'),
    menuCopy: maybe('#menu-copy'),
    menuCopyItem: maybe('#menu-copy-item'),
    menuTypedTime: maybe('#menu-typed-time'),
    menuTypedTimeItem: maybe('#menu-typed-time-item'),
    menuReview: maybe('#menu-review'),
    menuReviewItem: maybe('#menu-review-item'),
    footer: maybe('#footer'),
    footerLinks: maybe('#footer-links'),
    nav: {
      prev: /** @type {HTMLAnchorElement | null} */ (maybe('#day-prev')),
      next: /** @type {HTMLAnchorElement | null} */ (maybe('#day-next')),
      label: maybe('#day-label'),
      meta: maybe('#day-meta'),
    },
  };
}
