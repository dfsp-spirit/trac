// @ts-check
/**
 * Deleting several rows at once: the write and its undo, split from the CRUD
 * actions so `state/diary.js` stays within its size cap.
 */
import { toCreateItem } from '../domain/diary.js';
import { withoutUuids } from '../domain/diaryMerges.js';
import { newUuid } from '../domain/uuid.js';

/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */
/** @typedef {ReturnType<typeof import('../data/api.js').createApi>} Api */
/** @typedef {ReturnType<typeof import('./store.js').createStore<any>>} Store */

/**
 * @param {{
 *   store: Store,
 *   api: Api,
 *   create: (body: { items: any[] }) => Promise<any>,
 * }} deps
 */
export function createBulkDelete({ store, api, create }) {
  /**
   * Delete several rows in one request and hand back the undo. The server is
   * asked for all of them at once so a partial delete cannot leave the local
   * diary disagreeing with it; the undo recreates them under fresh identities,
   * the same way the single delete does.
   *
   * @param {string[]} clientUuids
   * @returns {Promise<() => Promise<void>>}
   */
  async function removeManyWithUndo(clientUuids) {
    store.set({ saveState: 'saving', seededFromCopy: false });
    let result;
    try {
      result = await api.bulkDeleteActivities({ client_uuids: clientUuids });
      store.set((state) => ({
        ...state,
        saveState: 'saved',
        diary: withoutUuids(new Set(clientUuids), state.diary),
        revision: (state.revision || 0) + 1,
      }));
    } catch (error) {
      store.set({ saveState: 'error' });
      throw error;
    }
    /** @type {ApiActivity[]} */
    const removed = result?.deleted || [];
    return async () => {
      if (removed.length) {
        await create({ items: removed.map((activity) => toCreateItem(activity, newUuid())) });
      }
    };
  }

  return { removeManyWithUndo };
}
