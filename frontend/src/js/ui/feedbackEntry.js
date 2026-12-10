// @ts-check
/**
 * The participant feedback entry point (issue #186): the menu item, the desktop
 * top-bar button, their shared dialog, and the unobtrusive "stuck?" prompt.
 *
 * Visibility is decided by `canGiveFeedback` from the session payload; the shell
 * only calls `apply()` again. The prompt is deliberately a toast, not a modal: it
 * offers help without interrupting someone who may be reading or thinking. It
 * waits for visible time and a first interaction, so an abandoned tab does not
 * trigger it, and it never stacks over an open dialog or the activity form.
 */
import { APP_VERSION } from '../domain/appInfo.js';
import { canGiveFeedback, shouldPromptForFeedback } from '../domain/feedback.js';
import { viewportClass } from '../domain/uxEvents.js';
import { createFeedbackDialog } from './feedbackDialog.js';
import { createToast } from './toast.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

const TICK_MS = 1000;

/**
 * @param {{
 *   root: HTMLElement,
 *   shell: any,
 *   t: Translator,
 *   getLanguage: () => string,
 *   getDiary: () => any,
 *   submit: (body: Record<string, string>) => Promise<any>,
 *   toastRegion: HTMLElement,
 *   closeMenu: () => void,
 * }} deps
 */
export function createFeedbackEntry({
  root,
  shell,
  t,
  getLanguage,
  getDiary,
  submit,
  toastRegion,
  closeMenu,
}) {
  const toast = createToast(toastRegion, {
    undo: () => t('diary.toast.undo'),
    dismiss: () => t('diary.toast.dismiss'),
  });

  /** @type {any} */
  let session = null;
  /** @type {number | null} */
  let timer = null;
  let visibleMs = 0;
  let lastTick = 0;
  let interacted = false;
  let prompted = false;
  let sent = false;

  const dialog = createFeedbackDialog({
    root,
    t,
    getContext: () => ({
      stage: session?.stage === 'review' ? 'review' : 'diary',
      viewportClass: viewportClass(window.innerWidth),
      language: getLanguage(),
      appVersion: APP_VERSION,
    }),
    onSubmit: async (body) => {
      await submit(body);
      sent = true;
      stopPrompt();
      toast.show(t('diary.feedback.thanks'));
    },
  });

  function formFocused() {
    const active = document.activeElement;
    return (
      active instanceof Element &&
      Boolean(active.closest('#panel-host, #dialog-host'))
    );
  }

  function anyDialogOpen() {
    return Boolean(document.querySelector('dialog[open]')) || formFocused();
  }

  function maybePrompt() {
    if (!session || prompted || sent) return;
    const diary = getDiary();
    const entries = diary?.activities?.length ?? 0;
    const allowed = shouldPromptForFeedback({
      visibleMs,
      entries,
      interacted,
      prompted,
      sent,
      dismissed: false,
      dialogOpen: anyDialogOpen(),
    });
    if (!allowed) return;
    prompted = true;
    toast.show(t('diary.feedback.prompt'), {
      label: t('diary.feedback.promptAction'),
      run: () => open('prompt'),
    });
    stopPrompt();
  }

  function tick() {
    const now = Date.now();
    if (document.visibilityState === 'visible') visibleMs += now - lastTick;
    lastTick = now;
    maybePrompt();
  }

  function startPrompt() {
    if (timer !== null || prompted || sent) return;
    if (!canGiveFeedback(session) || !interacted) return;
    lastTick = Date.now();
    timer = window.setInterval(tick, TICK_MS);
  }

  function stopPrompt() {
    if (timer === null) return;
    window.clearInterval(timer);
    timer = null;
  }

  function onInteraction() {
    if (interacted) return;
    interacted = true;
    lastTick = Date.now();
    startPrompt();
  }

  function onVisibilityChange() {
    if (document.visibilityState === 'visible') {
      // Rebase, so time spent in another tab or with the phone locked is not
      // counted as time on the diary.
      lastTick = Date.now();
    } else {
      tick();
    }
  }

  const interactionEvents = ['pointerdown', 'keydown', 'touchstart'];
  for (const type of interactionEvents) {
    window.addEventListener(type, onInteraction, { passive: true });
  }
  document.addEventListener('visibilitychange', onVisibilityChange);

  /** @param {'menu' | 'topbar' | 'prompt'} source */
  function open(source) {
    prompted = true;
    stopPrompt();
    closeMenu();
    dialog.open(source);
  }

  const onMenuClick = () => open('menu');
  const onTopbarClick = () => open('topbar');
  shell.menuFeedback?.addEventListener('click', onMenuClick);
  shell.feedbackOpen?.addEventListener('click', onTopbarClick);

  return {
    /** @param {any} studySession */
    apply(studySession) {
      session = studySession;
      const available = canGiveFeedback(studySession);
      if (shell.menuFeedbackItem) shell.menuFeedbackItem.hidden = !available;
      shell.feedbackOpen?.classList.toggle('is-available', available);
      if (available) {
        startPrompt();
        return;
      }
      // Left the diary (or the study closed it): a later diary, e.g. a proxy
      // child's, starts its own quiet period.
      stopPrompt();
      dialog.close();
      visibleMs = 0;
      prompted = false;
    },

    close() {
      dialog.close();
    },

    destroy() {
      stopPrompt();
      shell.menuFeedback?.removeEventListener('click', onMenuClick);
      shell.feedbackOpen?.removeEventListener('click', onTopbarClick);
      for (const type of interactionEvents) {
        window.removeEventListener(type, onInteraction);
      }
      document.removeEventListener('visibilitychange', onVisibilityChange);
      dialog.destroy();
    },
  };
}
