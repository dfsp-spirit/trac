// @ts-check
/**
 * Selection mode plus its copy dialog, wired as one part.
 *
 * The composition root gets one handle and one destroy call instead of the
 * mode's many element lookups and callbacks, which is what keeps `main.js` a
 * list of parts rather than a list of parts plus their wiring.
 */
import { createSelection } from './selection.js';
import { createSelectionCopy } from './selectionCopy.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {(key: string, count: number) => string} CountTranslator */

/**
 * @param {{
 *   handles: ReturnType<typeof import('./shell.js').readShell>,
 *   store: { get: () => any },
 *   actions: {
 *     removeManyWithUndo: (clientUuids: string[]) => Promise<() => Promise<void>>,
 *     copySelected: (body: { client_uuids: string[], target_day_indexes: number[] }) => Promise<any>,
 *     undoCopy: (result: any) => Promise<void>,
 *   } | null,
 *   t: Translator,
 *   tCount: CountTranslator,
 *   toastRegion: HTMLElement,
 *   isWide: () => boolean,
 * }} deps
 */
export function createSelectionMode({ handles, store, actions, t, tCount, toastRegion, isWide }) {
  const getDiary = () => store.get().diary || null;
  const getLanguage = () => store.get().language;

  /** @type {ReturnType<typeof createSelection> | null} */
  let selection = null;
  const copy = createSelectionCopy({
    root: handles.root,
    actions,
    t,
    tCount,
    toastRegion,
    getDiary,
    getLanguage,
    onCopied: () => selection?.complete(),
  });

  selection = createSelection({
    root: handles.root,
    timelineHost: handles.daysHost,
    elements: {
      entry: handles.selectActivities,
      tray: handles.selectionTray,
      count: handles.selectionCount,
      clear: handles.selectionClear,
      hint: handles.selectionHint,
      empty: handles.selectionEmpty,
      chips: handles.selectionChips,
      error: handles.selectionError,
      copy: /** @type {HTMLButtonElement | null} */ (handles.selectionCopy),
      delete: /** @type {HTMLButtonElement | null} */ (handles.selectionDelete),
      done: handles.selectionDone,
    },
    toastRegion,
    t,
    tCount,
    getDiary,
    getLanguage,
    isWide,
    copyRequest: (activities) => copy.open(activities),
    removeSelected: async (activities) => {
      if (!actions) throw new Error('no participant');
      return actions.removeManyWithUndo(activities.map((activity) => activity.client_uuid));
    },
  });

  return {
    selection,
    destroy() {
      copy.destroy();
      selection?.destroy();
    },
  };
}
