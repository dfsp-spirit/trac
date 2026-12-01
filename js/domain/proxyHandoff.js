// @ts-check
/**
 * Should the between-children page be shown? (Proxy studies, decision 18)
 *
 * The server decides whether a next child exists, whether its questionnaire is
 * empty and which finished sibling may be copied. The client adds only the
 * one-time interstitial: a child the parent has not started and has not already
 * chosen for in this tab.
 *
 * The page is shown even when copying is disabled or there is nothing to copy;
 * it is the explanation of the transition, not only a copy offer.
 */

/**
 * @param {any} session The study-config payload.
 * @param {string | null} [handledSubject] The child already handled in this tab.
 * @returns {{
 *   show: boolean,
 *   subjectId: string | null,
 *   active: any,
 *   previousChild: any,
 *   copySource: any,
 *   copyEnabled: boolean,
 *   finishedCount: number,
 *   total: number,
 * }}
 */
export function proxyHandoffForSession(session, handledSubject = null) {
  const empty = {
    show: false,
    subjectId: null,
    active: null,
    previousChild: null,
    copySource: null,
    copyEnabled: false,
    finishedCount: 0,
    total: 0,
  };
  const proxy = session?.proxy || null;
  const active = proxy?.active || null;
  if (!active || !active.participant_id) return empty;
  if ((proxy.finished_count || 0) < 1) return empty;
  if (active.has_entries !== false) return empty;

  const subjectId = String(active.participant_id);
  if (handledSubject === subjectId) return empty;

  return {
    show: true,
    subjectId,
    active,
    previousChild: proxy.previous_child || null,
    copySource: proxy.copy_source || null,
    copyEnabled: session?.allow_template_copy !== false,
    finishedCount: proxy.finished_count || 0,
    total: proxy.total || 0,
  };
}
