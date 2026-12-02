// @ts-check
/**
 * The "add at the same time" detour of the activity panel: which stored activity
 * the catalogue is collecting for, and the catalogue entry that leads back to
 * its edit form.
 *
 * Split out of the panel so the panel keeps the steps and this keeps the one
 * piece of state that outlives a step.
 */
/**
 * @param {{
 *   catalogue: {
 *     entries: () => import('./activitySearch.js').CatalogueEntry[],
 *     clearQuery: () => void,
 *   },
 *   toast: { show: (message: string) => void },
 *   t: (key: string, params?: Record<string, string | number>) => string,
 * }} deps
 */
export function createParallelFlow({ catalogue, toast, t }) {
  /** @type {{ entry: import('./activitySearch.js').CatalogueEntry,
   *   activity: import('../domain/diary.js').ApiActivity } | null} */
  let origin = null;

  /**
   * @param {import('../domain/diary.js').ApiActivity} activity
   * @returns {import('./activitySearch.js').CatalogueEntry | null}
   */
  function entryFor(activity) {
    // A sub-activity opens its parent's form, exactly as the edit path does.
    const code = activity.parent_activity_code || activity.activity_code;
    return catalogue.entries().find((item) => item.code === code) || null;
  }

  return {
    /**
     * Start collecting for `activity`. Reports false when the catalogue no
     * longer offers it, in which case the panel stays where it is.
     *
     * @param {import('../domain/diary.js').ApiActivity} activity
     * @returns {boolean}
     */
    enter(activity) {
      const entry = entryFor(activity);
      if (!entry) {
        toast.show(t('diary.error.generic.title'));
        return false;
      }
      origin = { entry, activity };
      // The parallel catalogue always starts unfiltered.
      catalogue.clearQuery();
      return true;
    },

    /** The source of the current detour, or null in an ordinary catalogue. */
    get origin() {
      return origin;
    },

    /**
     * The source of the detour, consumed: the caller returns to its edit form.
     *
     * @returns {{ entry: import('./activitySearch.js').CatalogueEntry,
     *   activity: import('../domain/diary.js').ApiActivity } | null}
     */
    take() {
      const held = origin;
      origin = null;
      return held;
    },

    clear() {
      origin = null;
    },
  };
}
