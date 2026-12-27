// @ts-check
/**
 * The parts of the shell that only mean anything once the study is known: which
 * languages the menu may offer (D40) and which pages it links to (imprint, data
 * protection, and the study's own `footer_links`).
 *
 * Both answers arrive in the same study-config payload, and both have to be
 * redone whenever the participant switches language. Keeping them in one
 * component is also what keeps the composition root under its size cap.
 */
import { config } from '../config.js';
import { documentTitle, forWhomLabel } from '../domain/displayName.js';
import { canShowInstructions } from '../domain/instructions.js';
import { offersLanguageChoice, studyLanguageOptions } from '../domain/language.js';
import { canSkipDiary, showSkipInReview } from '../domain/skip.js';
import { createContactEntry } from './contactEntry.js';
import { createDrawer } from './drawer.js';
import { createFeedbackEntry } from './feedbackEntry.js';
import { createHelpEntry } from './helpEntry.js';
import { restrictLanguageOptions } from './i18n-dom.js';
import { createInstructionsDialog } from './instructionsDialog.js';
import { createLegalLinks } from './legalLinks.js';
import { createSessionLifecycle, isTimedStage } from './sessionLifecycle.js';
import { createSkipDialog } from './skipDialog.js';
import { createTypedTimeEntry } from './typedTimeEntry.js';

/**
 * @param {{
 *   shell: {
 *     root: HTMLElement,
 *     menuContact: HTMLElement | null,
 *     menuContactItem: HTMLElement | null,
 *     menu: HTMLDialogElement | null,
 *     menuOpen: HTMLElement | null,
 *     menuClose: HTMLElement | null,
 *     helpOpen: HTMLElement | null,
 *     menuSkip: HTMLElement | null,
 *     menuSkipItem: HTMLElement | null,
 *     menuCopy: HTMLElement | null,
 *     menuCopyItem: HTMLElement | null,
 *     menuReview: HTMLElement | null,
 *     menuReviewItem: HTMLElement | null,
 *     menuInstructions: HTMLElement | null,
 *     menuInstructionsItem: HTMLElement | null,
 *     menuHelp: HTMLElement | null,
 *     menuHelpItem: HTMLElement | null,
 *     menuTypedTime: HTMLElement | null, menuTypedTimeItem: HTMLElement | null,
 *     menuPagesBlock: HTMLElement | null, menuPages: HTMLElement | null,
 *     menuLegalBlock: HTMLElement | null, menuLegal: HTMLElement | null,
 *     footer: HTMLElement | null,
 *     footerLinks: HTMLElement | null,
 *     languageSelect: HTMLSelectElement | null,
 *     menuLanguageBlock: HTMLElement | null,
 *     forWhom: HTMLElement | null,
 *     sessionNote: HTMLElement | null,
 *   },
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   tCount: (key: string, count: number) => string,
 *   api: any,
 *   getLanguage: () => string,
 *   getDiary: () => any,
 *   onLanguageChange: (language: string) => void,
 *   onSkip: (body: { reason_code?: string, reason_note?: string }) => Promise<void> | void,
 *   onCopy: () => void,
 *   onReview: () => void,
 *   toastRegion: HTMLElement,
 *   signals?: { track: (name: string, props?: Record<string, any>) => void, enabled?: boolean },
 * }} deps
 */
export function createShellChrome({
  shell,
  t,
  tCount,
  api,
  getLanguage,
  getDiary,
  onLanguageChange,
  onSkip,
  onCopy,
  onReview,
  toastRegion,
  signals,
}) {
  // The drawer is a modal dialog, not a popover (ui/drawer.js): the popover
  // attribute is unknown below iOS 17 / Firefox 125, and where it is unknown the
  // drawer cannot be hidden at all.
  const drawer = shell.menu
    ? createDrawer({
        element: shell.menu,
        openButton: shell.menuOpen,
        closeButton: shell.menuClose,
      })
    : null;
  const closeMenu = () => drawer?.close();

  const legal = createLegalLinks({
    footer: shell.footer,
    footerList: shell.footerLinks,
    studyBlock: shell.menuPagesBlock, studyList: shell.menuPages,
    legalBlock: shell.menuLegalBlock, legalList: shell.menuLegal,
    closeMenu,
    t,
    getLanguage,
  });
  legal.connect();

  // Skipping ends the diary part of the study: the entry appears only when the
  // study asks for it, and the dialog explains what it does to the participant's
  // data and to any remaining tasks (D41).
  const skipDialog = createSkipDialog({
    root: shell.root,
    t,
    onSkip: async (body) => {
      await onSkip(body);
    },
    getSession: () => session,
  });
  const onSkipClick = () => {
    closeMenu();
    skipDialog.open();
  };
  shell.menuSkip?.addEventListener('click', onSkipClick);

  // Reading the instructions again is a read-only modal: the drawer closes, the
  // diary stays mounted and its stage is untouched (issue #179).
  const instructionsDialog = createInstructionsDialog({
    root: shell.root,
    t,
    getSession: () => session,
  });
  const onInstructionsClick = () => {
    closeMenu();
    if (instructionsDialog.open()) signals?.track('instructions.opened', { source: 'menu' });
  };
  shell.menuInstructions?.addEventListener('click', onInstructionsClick);

  // The app's own help (static modal, topbar button on desktop) and the
  // contact page (issue #193: study team and technical support).
  const help = createHelpEntry({
    root: shell.root,
    shell,
    t,
    getLanguage,
    closeMenu,
    signals,
  });
  const contact = createContactEntry({ root: shell.root, shell, t, closeMenu });
  const typedTimeEntry = createTypedTimeEntry({ shell, t, toastRegion, closeMenu });

  // Optional participant feedback (issue #186): opt-in per study, and the only
  // entry that stays available while the diary is empty.
  const feedback = api
    ? createFeedbackEntry({
        root: shell.root,
        shell,
        t,
        getLanguage,
        getDiary,
        submit: (body) => api.submitFeedback(body),
        toastRegion,
        closeMenu,
      })
    : null;

  // Copying a day is a diary action: the entry is only there while the diary is
  // the current stage (apply() sets that).
  const onCopyClick = () => {
    closeMenu();
    onCopy();
  };
  shell.menuCopy?.addEventListener('click', onCopyClick);

  const onReviewClick = () => {
    closeMenu();
    onReview();
  };
  shell.menuReview?.addEventListener('click', onReviewClick);

  const select = shell.languageSelect;
  // The select lives in this menu, and picking a language is what makes the
  // labels below it (and the footer) change - so it is wired here, not in the
  // composition root.
  const onSelectChange = () => {
    const next = select?.value;
    if (next) onLanguageChange(next);
  };
  select?.addEventListener('change', onSelectChange);

  /** @type {any} */
  let session = null;

  const sessionLifecycle = createSessionLifecycle({
    api,
    getLanguage,
    getSession: () => session,
  });

  /**
   * Whose diary this is, in the topbar and in the document title. Runs with
   * every session (the name is per participant, not per stage) and again after
   * a language switch, because the label around it is translated.
   */
  function renderForWhom() {
    const label = forWhomLabel(session, t);
    if (shell.forWhom) {
      shell.forWhom.textContent = label;
      shell.forWhom.hidden = !label;
    }
    document.title = documentTitle(session, t);
  }

  /**
   * A static privacy note, never a ticking clock: it names the configured
   * duration and leaves the diary space alone. Hidden when the timeout is off
   * or the study is already at a terminal stage.
   */
  function renderSessionNote() {
    if (!shell.sessionNote) return;
    const minutes = Number(session?.inactivity_timeout_minutes) || 0;
    const show = minutes > 0 && isTimedStage(session?.stage);
    shell.sessionNote.hidden = !show;
    shell.sessionNote.textContent = show
      ? tCount('diary.session.idleNote', minutes)
      : '';
  }

  return {
    /**
     * The study config is in: offer its languages and render its pages.
     * @param {any} studySession
     */
    apply(studySession) {
      session = studySession;
      renderForWhom();
      renderSessionNote();
      feedback?.apply(studySession); typedTimeEntry.apply(studySession);
      sessionLifecycle.sync(studySession);
      const languages = studyLanguageOptions(
        studySession?.supported_languages ?? [],
        config.supportedLanguages
      );
      restrictLanguageOptions(select, languages);
      // A single language is not a choice: hide the entry instead of showing a
      // select with one option.
      if (shell.menuLanguageBlock) shell.menuLanguageBlock.hidden = !offersLanguageChoice(languages);
      legal.render(session);
      contact.apply(session);
      if (shell.menuSkipItem) shell.menuSkipItem.hidden = !canSkipDiary(session);
      const inDiary = session?.stage === 'diary';
      if (shell.menuInstructionsItem) {
        shell.menuInstructionsItem.hidden = !canShowInstructions(session);
      }
      help.apply(session);
      if (shell.menuCopyItem) shell.menuCopyItem.hidden = !inDiary;
      if (shell.menuReviewItem) shell.menuReviewItem.hidden = !inDiary;
      drawer?.syncSections();
    },

    /**
     * The language in use changed: the select follows it and so do the page
     * labels.
     * @param {string} language
     */
    syncLanguage(language) {
      if (select) select.value = language;
      renderForWhom();
      renderSessionNote();
      legal.render(session);
    },

    closeMenu,

    /** The review screen's skip route: open the dialog, when the study allows it. */
    openSkipDialog: () => skipDialog.open(),
    canShowSkipInReview: () => showSkipInReview(session),

    /** The API hook calls this when the server rejects an expired session. */
    expireSession() {
      sessionLifecycle.expire();
    },

    destroy() {
      select?.removeEventListener('change', onSelectChange);
      shell.menuSkip?.removeEventListener('click', onSkipClick);
      shell.menuCopy?.removeEventListener('click', onCopyClick);
      shell.menuReview?.removeEventListener('click', onReviewClick);
      shell.menuInstructions?.removeEventListener('click', onInstructionsClick);
      sessionLifecycle.destroy();
      drawer?.destroy();
      skipDialog.destroy();
      instructionsDialog.destroy();
      help.destroy();
      contact.destroy(); typedTimeEntry.destroy();
      feedback?.destroy();
      legal.destroy();
    },
  };
}
