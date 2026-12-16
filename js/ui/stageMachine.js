// @ts-check
/**
 * The stage machine (D37): one place that turns "the server says the participant
 * is in stage X" into "this view is on screen and the URL says so".
 *
 * It owns the shell's visibility - the diary chrome (day navigation, progress,
 * submit, the add button, the three columns) belongs to the diary stage only - so
 * a consent page is not framed by controls that cannot do anything.
 *
 * It does not own the diary: when the stage is `diary` it calls back and lets the
 * diary mount itself once, because the diary has its own data, render loop and
 * save state.
 */
import { reviewSubjectName } from '../domain/displayName.js';
import { ROUTE_DIARY, ROUTE_TASKS, routeForStage } from '../domain/router.js';
import { button } from './dom.js';
import { renderPage } from './page.js';
import { renderStagePage } from './stageRenderer.js';
import { renderStudyList } from './views/studyList.js';
import { createProxyHandoff } from './proxyHandoff.js';
import { confirmReturningTask } from './externalTaskReturn.js';

/**
 * @param {{
 *   router: ReturnType<typeof import('./router.js').createRouter>,
 *   host: HTMLElement,
 *   diaryChrome: HTMLElement[],
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   tCount: (key: string, count: number) => string,
 *   api: {
 *     getStudyConfig: (language: string) => Promise<any>,
 *     giveConsent: (given: boolean) => Promise<{ stage: string }>,
 *     completeInstructions: () => Promise<{ stage: string }>,
 *     startStudy: () => Promise<{ stage: string }>,
 *     copyPreviousQuestionnaire: () => Promise<any>,
 *     confirmExternalTask: (input: {
 *       taskKey: string, assignedToken: string, hmac?: string | null
 *     }) => Promise<any>,
 *   } | null,
 *   getLanguage: () => string,
 *   onEnterDiary: (options: { reset: boolean, seeded: boolean }) => void,
 *   onSession?: (session: any) => void,
 * }} deps
 */
export function createStageMachine({
  router,
  host,
  diaryChrome,
  t, tCount,
  api,
  getLanguage,
  onEnterDiary,
  onSession,
}) {
  /** @type {any} */
  let session = null;
  /** @type {string | null} */
  let shownRoute = null;
  let diaryMounted = false;
  let locked = false;
  let lastRefreshAt = 0;
  /** The child whose questionnaire the mounted screen belongs to, '' outside proxy. */
  /** @type {string | null} */
  let activeSubject = null;
  /** Set when the subject changed, so the diary screen is rebuilt from scratch. */
  let pendingDiaryReset = false;
  /** Set when the diary about to mount was seeded from a sibling's copy. */
  let pendingDiarySeeded = false;
  const proxyHandoff = createProxyHandoff({ host, t, api });
  /** @param {any} payload The study-config payload. @returns {string} */
  const subjectOf = (payload) => payload?.proxy?.active?.participant_id || '';

  /** Focus the new page's heading so a screen reader lands on its title. */
  function focusPage() {
    const title = host.querySelector('.t-page__title');
    if (title instanceof HTMLElement) {
      title.tabIndex = -1;
      title.focus();
    }
  }

  function requireApi() {
    if (!api) throw new Error('no participant');
    return api;
  }

  /** The diary's own visibility rule: its chrome is hidden by the stage, by a
   *  submitted diary, and while the between-children page owns the screen. */
  function applyChrome() {
    const diary = shownRoute === ROUTE_DIARY && !proxyHandoff.active();
    for (const node of diaryChrome) {
      if (diary && !locked) node.removeAttribute('hidden');
      else node.hidden = true;
    }
  }

  /**
   * Leave the between-children page and mount the next child's diary.
   *
   * @param {{ seeded?: boolean }} [options] `seeded` when the parent chose to
   *   copy the previous child's entries.
   */
  function startDiary(options = {}) {
    diaryMounted = false;
    pendingDiaryReset = true;
    pendingDiarySeeded = options.seeded === true;
    render(ROUTE_DIARY);
  }

  /** @param {string} stage */
  function applyStage(stage) {
    if (session) session.stage = stage;
    const route = router.settle(stage);
    render(route);
  }

  /**
   * Ask the server for the participant's state again and render it.
   *
   * Used after a mutation: the stage alone is not enough to render the next page
   * (`done_reason` decides whether the thank-you text is "completed" or "you
   * declined"), and re-asking keeps one source of truth instead of patching the
   * cached payload from several responses.
   */
  async function refresh() {
    lastRefreshAt = Date.now();
    if (session && api) await confirmReturningTask({ api, session });
    session = await requireApi().getStudyConfig(getLanguage());
    const nextSubject = subjectOf(session);
    // Submitting one child leaves the stage at `diary` again - for the next one.
    // Without this the mounted screen keeps showing the previous child's entries.
    if (activeSubject !== null && nextSubject !== activeSubject) {
      pendingDiaryReset = true;
      diaryMounted = false;
    }
    activeSubject = nextSubject;
    onSession?.(session);
    applyStage(session.stage);
  }

  /** @param {string} route */
  function render(route) {
    shownRoute = route;
    const diary = route === ROUTE_DIARY;
    if (diary && proxyHandoff.show(session, startDiary)) {
      applyChrome();
      host.hidden = false;
      focusPage();
      return;
    }
    applyChrome();
    host.hidden = diary;
    if (diary) {
      if (!diaryMounted) {
        diaryMounted = true;
        onEnterDiary({ reset: pendingDiaryReset, seeded: pendingDiarySeeded });
        pendingDiaryReset = false;
        pendingDiarySeeded = false;
      }
      return;
    }
    if (!session) return;
    renderStagePage({
      route,
      host,
      session,
      t,
      tCount,
      returnUrl: router.returnUrl(),
      api: requireApi(),
      refresh,
    });
    focusPage();
  }

  let incompatibleShown = false;

  // Coming back from an external task means coming back to this tab: the
  // provider confirmed on its side and what this page shows is stale. Only the
  // tasks stage re-asks, and at most once a second - `focus` also fires for
  // reasons that have nothing to do with a provider (a dialog closing, the
  // window regaining focus) and must not become a request storm. Before the
  // first render `shownRoute` is null, so the browser's own start-up focus
  // cannot race the initial load.
  function refreshOnReturn() {
    if (shownRoute !== ROUTE_TASKS) return;
    if (Date.now() - lastRefreshAt < 1000) return;
    void refresh();
  }
  const onVisibility = () => {
    if (!document.hidden) refreshOnReturn();
  };
  document.addEventListener('visibilitychange', onVisibility);
  window.addEventListener('focus', refreshOnReturn);

  /**
   * Show a plain message instead of any stage: no participant in the URL, a
   * stage that could not be loaded, a page that cannot exist.
   *
   * @param {string} message
   * @param {{ title?: string, retry?: boolean }} [options] `retry: false` for
   *   the cases where reloading cannot help (a missing invitation link).
   */
  function failPage(message, { title = t('diary.stage.failedTitle'), retry = true } = {}) {
    proxyHandoff.clear();
    for (const node of diaryChrome) node.hidden = true;
    shownRoute = null;
    host.hidden = false;
    renderPage(host, {
      title,
      lead: message,
      actions: retry
        ? [button('secondary', t('diary.stage.retry'), () => window.location.reload())]
        : [],
    });
    focusPage();
  }

  return {
    /** @param {any} loaded The study-config payload, which carries `stage`. */
    show(loaded) {
      session = loaded;
      activeSubject = subjectOf(loaded);
      onSession?.(session);
      const requested = router.requested();
      // A deep link is honoured only when it names the stage the server reports,
      // so a hand-typed URL can never reveal a page that is not the participant's.
      const route = requested && requested === routeForStage(loaded.stage) ? requested : null;
      if (route) {
        router.go(route);
        render(route);
        return;
      }
      applyStage(loaded.stage);
    },

    /** @param {any} updated */
    update(updated) {
      session = updated;
      onSession?.(session);
      applyStage(updated.stage);
    },

    /** @param {string} stage Move to another stage without asking the server. */
    applyStage,

    fail: failPage,

    /**
     * The entry page: the URL names no study, so there is no participant and no
     * stage - only the studies a visitor may join without an invitation.
     * `requestedStudy` only names a miss; it is never used to join.
     * @param {Array<{ name_short: string, name?: string | null, description?: string | null }>} studies
     * @param {{ requestedStudy?: string | null }} [options]
     */
    entry(studies, { requestedStudy = null } = {}) {
      proxyHandoff.clear();
      for (const node of diaryChrome) node.hidden = true;
      shownRoute = null;
      host.hidden = false;
      renderStudyList(host, { studies, language: getLanguage(), requestedStudy, t });
      focusPage();
    },

    /**
     * A study this app must not show (`multiTimelinePolicy: 'error'`, D1).
     *
     * Shown once: the store keeps the error, so every later render would ask
     * again and re-render the same page.
     */
    incompatible() {
      if (incompatibleShown) return;
      incompatibleShown = true;
      failPage(t('diary.stage.incompatibleText'), {
        title: t('diary.stage.incompatibleTitle'),
        retry: false,
      });
    },

    /** @param {boolean} isLocked Whether the diary has been submitted. */
    setLocked(isLocked) {
      locked = isLocked;
      applyChrome();
    },

    /** Ask the server again; used when the URL changes from outside the app. */
    refresh,

    currentRoute: () => shownRoute,

    /** The child whose diary is open, or '' outside a proxy study. */
    subjectName: () => reviewSubjectName(session),

    destroy() {
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('focus', refreshOnReturn);
    },
  };
}
