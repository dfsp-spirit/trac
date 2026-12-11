// @ts-check
/**
 * Report the first render of a participant-facing stage.
 *
 * The server keeps only the first timestamp per stage, so this is safe to call
 * on every config refresh. It is fire-and-forget on purpose: timing is useful,
 * but a page must never wait for telemetry. Only real stages are reported;
 * `unavailable` and `done` are not part of the timing model.
 */

const REPORTED_STAGES = new Set(['welcome', 'consent', 'instructions', 'diary']);

/**
 * @param {{ enterStage: (stage: 'welcome' | 'consent' | 'instructions' | 'diary') => Promise<any> } | null} api
 * @param {any} session
 */
export function reportStageEntry(api, session) {
  const stage = session?.stage;
  if (!api || !REPORTED_STAGES.has(stage)) return;
  void api.enterStage(stage).catch(() => {});
}
