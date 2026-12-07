// @ts-check
/**
 * First question on load: where does this participant belong? (D37)
 *
 * One request, one answer, one route. The composition root used to hold this
 * inline, which is why it kept growing; the sequence itself is three lines of
 * logic and a message for each way it can fail.
 *
 * One exception to "one request": a provider returning the participant from an
 * external task brings the confirmation in the URL, and the stage computed
 * before that confirmation is stale by definition. Redeeming it costs a second
 * GET, and only on that return.
 */
import { confirmReturningTask } from './externalTaskReturn.js';

class CookieRequiredError extends Error {}

/**
 * @param {{
 *   api: {
 *     getStudyConfig: (language: string) => Promise<any>,
 *     startSession: () => Promise<any>,
 *     verifySession: () => Promise<boolean>,
 *     confirmExternalTask: (input: {
 *       taskKey: string, assignedToken: string, hmac?: string | null
 *     }) => Promise<any>,
 *   } | null,
 *   store: { set: (patch: object) => void, get: () => any },
 *   stageMachine: {
 *     show: (session: any) => void,
 *     fail: (message: string, options?: { title?: string, retry?: boolean }) => void,
 *     entry: (studies: Array<{ name_short: string, name?: string | null, description?: string | null }>, options?: { requestedStudy?: string | null }) => void,
 *   },
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   listStudies?: (language: string) => Promise<Array<{ name_short: string, name?: string | null, description?: string | null }>>,
 *   requestedStudy?: string | null,
 *   onLoaded?: (session: any) => void | Promise<void>,
 * }} deps
 */
export async function loadFirstStage({ api, store, stageMachine, t, listStudies, requestedStudy = null, onLoaded }) {
  /**
   * The entry page, or the page explaining why it cannot be shown.
   *
   * `requestedStudy` only feeds the "not found" notice; it never creates an
   * identity.
   *
   * @param {string | null} name
   * @returns {Promise<'entry' | 'failed' | 'empty'>}
   */
  async function showEntry(name) {
    if (!listStudies) return 'empty';
    try {
      const studies = await listStudies(store.get().language);
      // A requested name deserves the notice even when nothing is listed.
      if (!studies.length && !name) return 'empty';
      stageMachine.entry(studies, { requestedStudy: name });
      return 'entry';
    } catch (error) {
      console.warn('[entry] could not load the study list:', error);
      stageMachine.fail(t('diary.stage.failedText'));
      return 'failed';
    }
  }

  if (!api) {
    // No invitation link: the visitor is on the entry page. It lists the studies
    // that can be joined without one; when there are none, the plain "no
    // invitation" message is still the honest answer, and a reload cannot help.
    const shown = await showEntry(requestedStudy);
    if (shown !== 'empty') return;
    stageMachine.fail(t('diary.stage.noInvitationText'), {
      title: t('diary.stage.noInvitationTitle'),
      retry: false,
    });
    return;
  }
  try {
    let session = await api.getStudyConfig(store.get().language);

    // The timeout is opt-in and off by default. When it is on, establish the
    // server session before the provider return is redeemed: that request is
    // protected too, and a long external task may have outlived the old cookie.
    if (Number(session.inactivity_timeout_minutes) > 0) {
      const started = await api.startSession();
      if (started?.active && !(await api.verifySession())) {
        throw new CookieRequiredError('session cookie was not stored');
      }
    }

    store.set({ status: 'ready' });

    // The stage above was computed before the provider's confirmation existed,
    // so redeeming it must be followed by the same question again.
    if (await confirmReturningTask({ api, session })) {
      session = await api.getStudyConfig(store.get().language);
    }

    // The payload names the study's own language and its `supported_languages`;
    // both have to reach the shell before the first view renders (D40).
    try {
      await onLoaded?.(session);
    } catch (error) {
      console.warn('[i18n] could not follow the study language:', error);
    }
    stageMachine.show(session);
  } catch (error) {
    if (error instanceof CookieRequiredError) {
      store.set({ status: 'error', error });
      stageMachine.fail(t('diary.stage.cookiesRequiredText'), {
        title: t('diary.stage.cookiesRequiredTitle'),
        retry: true,
      });
      return;
    }
    // A study name the server does not know is not a broken connection: the
    // visitor can still pick a joinable study, and the notice names the miss.
    const status = /** @type {{ status?: unknown } | null} */ (error)?.status;
    if (requestedStudy && status === 404) {
      const shown = await showEntry(requestedStudy);
      if (shown === 'failed') return;
      if (shown === 'entry') {
        store.set({ status: 'idle', error: null });
        return;
      }
    }
    // A closed study admits only the ids on its invitation list, so a link that
    // names nobody in it is a stale or partial invitation - not a broken
    // connection. Reloading cannot change the answer (the same id gets the same
    // 403), so this page offers no *Try again*; it names the real problem
    // instead. A shared link for a study that has since been closed ends up
    // here too, because the app had to invent an id for it (see
    // ui/identity.js): nobody can be authorized by an id nobody handed out.
    const code = /** @type {{ code?: unknown } | null} */ (error)?.code;
    if (code === 'study_access_denied') {
      store.set({ status: 'error', error });
      stageMachine.fail(t('diary.stage.invalidInvitationText'), {
        title: t('diary.stage.invalidInvitationTitle'),
        retry: false,
      });
      return;
    }
    // A throttled or unavailable server is not the participant's connection:
    // 429 is nginx refusing an extra request, and 502/503/504 mean the backend
    // (or the proxy in front of it) is not answering. Say so, and keep the
    // retry - waiting a moment can actually succeed.
    if (status === 429) {
      store.set({ status: 'error', error });
      stageMachine.fail(t('diary.stage.busyText'), {
        title: t('diary.stage.busyTitle'),
        retry: true,
      });
      return;
    }
    if (status === 502 || status === 503 || status === 504) {
      store.set({ status: 'error', error });
      stageMachine.fail(t('diary.stage.serverUnavailableText'), {
        title: t('diary.stage.serverUnavailableTitle'),
        retry: true,
      });
      return;
    }
    store.set({ status: 'error', error });
    // This page says "check your connection" for every failure it cannot name,
    // so print the real answer: the HTTP status, the backend's code and detail,
    // and the error itself. `request.js` already logs each failed API call; this
    // ties that log to the page the participant actually saw.
    console.error('[boot] could not load the study config:', {
      status,
      code,
      message: /** @type {{ message?: unknown } | null} */ (error)?.message,
      detail: /** @type {{ detail?: unknown } | null} */ (error)?.detail,
      error,
    });
    stageMachine.fail(t('diary.stage.failedText'));
  }
}
