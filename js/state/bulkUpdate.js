// @ts-check
/**
 * Changing several rows to another activity: the write and its undo, split from
 * the CRUD actions so `state/diary.js` stays within its size cap.
 *
 * The undo is the same request with the rows' previous identities, because
 * `previous` already has the per-row shape the endpoint accepts. One transaction
 * each way, one undo each way.
 */
import { updatesFromRows } from '../domain/selectionChange.js';
import { withUpdatedMany } from '../domain/diaryMerges.js';

/** @typedef {ReturnType<typeof import('../data/api.js').createApi>} Api */
/** @typedef {ReturnType<typeof import('./store.js').createStore<any>>} Store */

/**
 * @param {{
 *   store: Store,
 *   api: Api,
 * }} deps
 */
export function createBulkUpdate({ store, api }) {
  /**
   * @param {Array<Record<string, unknown>>} updates One entry per row.
   * @returns {Promise<{ result: any, undo: () => Promise<any> }>}
   */
  async function setActivityMany(updates) {
    store.set({ saveState: 'saving', seededFromCopy: false });
    /** @type {any} */
    let result;
    try {
      result = await api.bulkUpdateActivities({ updates });
      store.set((state) => ({
        ...state,
        saveState: 'saved',
        diary: state.diary
          ? withUpdatedMany(result?.updated || [], state.diary)
          : state.diary,
        revision: (state.revision || 0) + 1,
      }));
    } catch (error) {
      store.set({ saveState: 'error' });
      throw error;
    }
    return {
      result,
      /** @returns {Promise<any>} */
      undo: async () => {
        const previous = result?.previous || [];
        if (!previous.length) return null;
        return setActivityMany(updatesFromRows(previous));
      },
    };
  }

  return { setActivityMany };
}
