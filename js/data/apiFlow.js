// @ts-check
/**
 * The small endpoints that move a participant through the study flow.
 *
 * Kept beside the diary API rather than inside `api.js` so the composition root
 * there stays under its size cap; the request helper and study-scoped root are
 * handed in, so both modules share the same error handling.
 */

/**
 * @param {(url: string, options?: RequestInit) => Promise<any>} request
 * @param {string} diaryRoot e.g. "/api/studies/x/participants/y"
 */
export function flowApi(request, diaryRoot) {
  return {
    /**
     * The explicit Start click on the welcome page. Idempotent: a retry or a
     * reopened invitation link returns the current stage without resetting it.
     *
     * @returns {Promise<{ stage: string, study_started_at: string }>}
     */
    startStudy: () => request(`${diaryRoot}/study/start`, { method: 'POST' }),

    /**
     * First render of a stage; the server keeps only the first timestamp.
     * Fire-and-forget from the UI, so a lost timing hint never blocks a page.
     *
     * @param {'welcome' | 'consent' | 'instructions' | 'diary'} stage
     * @returns {Promise<{ recorded: boolean }>}
     */
    enterStage: (stage) =>
      request(`${diaryRoot}/stage/entered`, {
        method: 'POST',
        body: JSON.stringify({ stage }),
        keepalive: true,
      }),

    /**
     * Self-report completion of a callback task whose provider callback never
     * arrived. The server checks that the task allows this, was launched, and
     * its delay has elapsed.
     *
     * @param {string} taskKey
     * @returns {Promise<{ task_key: string, is_confirmed: boolean, confirmation_source: string }>}
     */
    selfConfirmExternalTask: (taskKey) =>
      request(
        `${diaryRoot}/external-tasks/${encodeURIComponent(taskKey)}/self-confirm`,
        {
          method: 'POST',
          body: JSON.stringify({ confirmed: true }),
        }
      ),

    /**
     * Submit the answers to one inline questionnaire task. The server validates
     * every answer and marks the task confirmed; a second submission is refused.
     *
     * @param {string} taskKey
     * @param {Record<string, string | number>} answers
     * @returns {Promise<{ task_key: string, is_confirmed: boolean }>}
     */
    submitInlineTask: (taskKey, answers) =>
      request(
        `${diaryRoot}/inline-tasks/${encodeURIComponent(taskKey)}/submit`,
        {
          method: 'POST',
          body: JSON.stringify({ answers }),
        }
      ),
  };
}
