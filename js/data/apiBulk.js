// @ts-check
/**
 * The bulk writes of the diary API: several rows in one request.
 *
 * Split from `api.js` so that file keeps one line per endpoint, and so the two
 * bodies that write many rows - "delete these" and "make these all that" - sit
 * next to each other.
 */

/**
 * @param {(path: string, init?: Record<string, unknown>) => Promise<any>} request
 * @param {string} diaryRoot
 * @returns {{
 *   bulkDeleteActivities: (body: { client_uuids: string[] }) => Promise<{ deleted: any[], count: number }>,
 *   bulkUpdateActivities: (body: { updates: Array<Record<string, unknown>> }) => Promise<{ updated: any[], skipped: any[], previous: any[] }>,
 * }}
 */
export function bulkActivities(request, diaryRoot) {
  /** @param {string} path @param {Record<string, unknown>} body */
  const post = (path, body) =>
    request(`${diaryRoot}${path}`, { method: 'POST', body: JSON.stringify(body) });

  return {
    /** Removes the rows in one transaction; they come back for the undo. */
    bulkDeleteActivities: (body) => post('/activities/bulk-delete', body),
    /**
     * Changes what several activities are. One entry per row, because the same
     * shape restores each row's own former identity (the undo).
     */
    bulkUpdateActivities: (body) => post('/activities/bulk-update', body),
  };
}
