// @ts-check
/**
 * Diary actions: the only code that writes application state.
 *
 * Every write is optimistic in the sense that the local diary is updated from
 * the server's response, never predicted: the backend returns the rows it
 * created or changed, and those replace the local copy. That keeps one source of
 * truth (the server) while avoiding a full reload after each edit.
 */

import { toCreateItem } from '../domain/diary.js';
import { withCreated, withUpdated, withoutUuids } from '../domain/diaryMerges.js';
import { createCopyActions } from './copyDay.js';
import { createBulkDelete } from './bulkDelete.js';
import { createBulkUpdate } from './bulkUpdate.js';
import { normalizePolicy, selectTimelineKeys } from '../domain/timelines.js';
import { newUuid } from '../domain/uuid.js';

/**
 * @typedef {import('../domain/diary.js').ApiDiary} ApiDiary
 * @typedef {import('../domain/diary.js').ApiActivity} ApiActivity
 * @typedef {ReturnType<typeof import('../data/api.js').createApi>} Api
 * @typedef {ReturnType<typeof import('./store.js').createStore<any>>} Store
 */

/**
 * @param {{
 *   store: Store,
 *   api: Api,
 *   getLanguage: () => string,
 *   multiTimelinePolicy?: string,
 *   onRefused?: (refusal: { stage: 'activity_save' | 'study_submit' | 'multi_day', codes: string[] }) => void,
 * }} deps `onRefused` hears the refusals a participant can act on (a rule said
 *   no), which is the signal that answers "where do people get stuck". Plain
 *   breakage goes to the API client's `onError` hook instead.
 */
export function createDiaryActions({
  store,
  api,
  getLanguage,
  multiTimelinePolicy = 'ignore',
  onRefused,
}) {
  /**
   * @param {unknown} error
   * @returns {string[]}
   */
  function refusalCodes(error) {
    const code = /** @type {{ code?: unknown }} */ (error)?.code;
    return typeof code === 'string' && code ? [code] : [];
  }

  /**
   * @param {{ resetDay?: boolean, seeded?: boolean }} [options] `resetDay`
   *   starts at day 0, which is what a freshly opened questionnaire (another
   *   child) means. `seeded` marks a diary that was just filled from a
   *   sibling's copy; leaving it out keeps the previous answer, which is what a
   *   plain reload (a language switch) must do.
   */
  async function load({ resetDay = false, seeded } = {}) {
    store.set({ status: 'loading', error: null });
    try {
      const policy = normalizePolicy(multiTimelinePolicy);
      const [diary, catalogue] = await Promise.all([
        // `merge` is the one policy that shows another timeline's rows; every
        // other mode reads the single timeline the backend resolved (D1).
        api.getDiary({ singleTimeline: policy !== 'merge' }),
        api.getCatalogue(getLanguage()),
      ]);
      const { error } = selectTimelineKeys(catalogue, {
        policy,
        timelineKey: diary?.timeline?.key ?? null,
      });
      if (error) {
        // A study the app must not show. Reported through the ordinary error
        // state, so the composition root can put up the page for it.
        store.set({
          status: 'error',
          error: Object.assign(new Error('The study defines more than one timeline.'), {
            code: error,
          }),
        });
        return;
      }
      store.set((state) => ({
        ...state,
        ...(seeded === undefined ? {} : { seededFromCopy: seeded === true }),
        status: 'ready',
        diary,
        catalogue,
        revision: (state.revision || 0) + 1,
        currentDay:
          !resetDay &&
          state.currentDay != null &&
          state.currentDay < diary.days.length
            ? state.currentDay
            : 0,
        error: null,
      }));
    } catch (error) {
      store.set({ status: 'error', error });
    }
  }

  /**
   * @param {{ items: any[], group_id?: string }} body
   * @returns {Promise<any>}
   */
  async function create(body) {
    store.set({ saveState: 'saving', seededFromCopy: false });
    try {
      const result = await api.createActivities(body);
      store.set((state) => ({
        ...state,
        saveState: 'saved',
        diary: withCreated(result, state.diary),
        revision: (state.revision || 0) + 1,
      }));
      return result;
    } catch (error) {
      store.set({ saveState: 'error' });
      onRefused?.({ stage: 'activity_save', codes: refusalCodes(error) });
      throw error;
    }
  }

  /**
   * @param {string} clientUuid
   * @param {Record<string, unknown>} changes
   * @returns {Promise<ApiActivity>}
   */
  async function update(clientUuid, changes) {
    store.set({ saveState: 'saving', seededFromCopy: false });
    try {
      const updated = await api.updateActivity(clientUuid, changes);
      store.set((state) => ({
        ...state,
        saveState: 'saved',
        diary: withUpdated(clientUuid, updated, state.diary),
        revision: (state.revision || 0) + 1,
      }));
      return updated;
    } catch (error) {
      store.set({ saveState: 'error' });
      onRefused?.({ stage: 'activity_save', codes: refusalCodes(error) });
      throw error;
    }
  }

  /**
   * @param {string} clientUuid
   * @returns {Promise<void>}
   */
  async function remove(clientUuid) {
    store.set({ saveState: 'saving', seededFromCopy: false });
    try {
      await api.deleteActivity(clientUuid);
      store.set((state) => ({
        ...state,
        saveState: 'saved',
        diary: withoutUuids(new Set([clientUuid]), state.diary),
        revision: (state.revision || 0) + 1,
      }));
    } catch (error) {
      store.set({ saveState: 'error' });
      throw error;
    }
  }

  /**
   * @param {string} groupId
   * @param {string[]} uuids Rows of that group, from the local diary.
   * @returns {Promise<void>}
   */
  async function removeGroup(groupId, uuids) {
    store.set({ saveState: 'saving', seededFromCopy: false });
    try {
      await api.deleteGroup(groupId);
      store.set((state) => ({
        ...state,
        saveState: 'saved',
        diary: withoutUuids(new Set(uuids), state.diary),
        revision: (state.revision || 0) + 1,
      }));
    } catch (error) {
      store.set({ saveState: 'error' });
      throw error;
    }
  }

  /**
   * Delete one row and hand back the undo. The undo is a plain function so the
   * caller decides when (and whether) it runs; nothing here knows about toasts.
   *
   * @param {ApiActivity} activity
   * @returns {Promise<() => Promise<void>>}
   */
  async function removeWithUndo(activity) {
    await remove(activity.client_uuid);
    return async () => {
      await create({ items: [toCreateItem(activity, newUuid())] });
    };
  }

  /**
   * Lock the diary (D20). The server is the authority on whether every day is
   * complete; when it refuses, its `days.incomplete` code lets the UI point at
   * the days instead of showing a generic failure.
   *
   * @returns {Promise<{ study_submitted_at: string, already_submitted: boolean, stage: string }>}
   */
  async function submit() {
    store.set({ saveState: 'saving', seededFromCopy: false });
    try {
      const result = await api.submitDiary();
      store.set((state) => ({
        ...state,
        saveState: 'idle',
        diary: state.diary
          ? {
              ...state.diary,
              study: { ...state.diary.study, submitted_at: result.study_submitted_at },
            }
          : state.diary,
        revision: (state.revision || 0) + 1,
      }));
      return result;
    } catch (error) {
      store.set({ saveState: 'idle' });
      onRefused?.({ stage: 'study_submit', codes: refusalCodes(error) });
      throw error;
    }
  }

  /**
   * Skip the diary (D41): the server closes it exactly like a submission, so the
   * local diary is marked submitted and every lock applies at once.
   *
   * @param {{ reason_code?: string, reason_note?: string }} [body]
   * @returns {Promise<{ study_submitted_at: string, skipped_at: string, stage: string }>}
   */
  async function skip(body = {}) {
    store.set({ saveState: 'saving', seededFromCopy: false });
    try {
      const result = await api.skipDiary(body);
      store.set((state) => ({
        ...state,
        saveState: 'idle',
        diary: state.diary
          ? {
              ...state.diary,
              study: { ...state.diary.study, submitted_at: result.study_submitted_at },
            }
          : state.diary,
        revision: (state.revision || 0) + 1,
      }));
      return result;
    } catch (error) {
      store.set({ saveState: 'idle' });
      throw error;
    }
  }

  const copy = createCopyActions({ store, api, onRefused, create, remove, removeGroup });
  const bulkDelete = createBulkDelete({ store, api, create });
  const bulkUpdate = createBulkUpdate({ store, api });

  return {
    load,
    create,
    update,
    remove,
    removeWithUndo,
    removeManyWithUndo: bulkDelete.removeManyWithUndo,
    setActivityMany: bulkUpdate.setActivityMany,
    removeGroup,
    copyDay: copy.copyDay,
    copySelected: copy.copySelected,
    undoCopy: copy.undoCopy,
    submit,
    skip,
  };
}
