// @ts-check
/**
 * What the rest of the app asks the panel to do, plus the two catalogue steps
 * that work on a *source* entry: "at the same time…" and "change this entry's
 * type".
 *
 * Both steps leave the form, keep the source row, and come back to it, so they
 * belong together - and out of the panel frame, which stays the composition of
 * head, body and footer.
 */

/** @typedef {import('../domain/diary.js').ApiActivity} ApiActivity */
/** @typedef {import('./activitySearch.js').CatalogueEntry} CatalogueEntry */
/** @typedef {import('./activitySearch.js').CatalogueChild} CatalogueChild */
/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   t: Translator,
 *   toast: { show: (message: string) => void },
 *   visit: { end: (outcome: 'saved' | 'cancelled' | 'deleted' | 'parallel') => void },
 *   catalogue: {
 *     entries: () => CatalogueEntry[],
 *     clear: () => void,
 *     focus: (select?: boolean) => void,
 *     query: string,
 *   },
 *   parallel: {
 *     origin: { entry: CatalogueEntry, activity: ApiActivity } | null,
 *     enter: (activity: ApiActivity) => boolean,
 *     clear: () => void,
 *     take: () => { entry: CatalogueEntry, activity: ApiActivity } | null,
 *   },
 *   backButton: HTMLElement,
 *   getMode: () => 'catalogue' | 'form',
 *   getFormController: () => {
 *     setSlot: (next: { dayIndex: number, startMinutes: number, endMinutes: number }) => void,
 *     setAnchor: (next: { dayIndex: number, anchorMinutes: number }) => void,
 *     refresh: () => void,
 *   },
 *   showForm: (
 *     entry: CatalogueEntry,
 *     activity?: ApiActivity | null,
 *     child?: CatalogueChild | null
 *   ) => void,
 *   showCatalogue: (options?: { preserveScroll?: boolean }) => void,
 *   updateContext: () => void,
 * }} deps `getFormController` is late-bound because the form controller is built
 *   after this module (it needs `enterChange`), and `getMode` because the panel
 *   owns which step is showing. Everything else is handed over once.
 */
export function createPanelCommands({
  t,
  toast,
  visit,
  catalogue,
  parallel,
  backButton,
  getMode,
  getFormController,
  showForm,
  showCatalogue,
  updateContext,
}) {
  /**
   * The stored entry whose *type* is being changed, while the catalogue is open
   * for that purpose. The row keeps its id, day and times; only the catalogue
   * row that names it changes.
   *
   * @type {ApiActivity | null}
   */
  let changing = null;

  /**
   * The catalogue row a stored activity came from. A sub-activity resolves
   * through its parent code, which is what the form saves.
   *
   * @param {ApiActivity} activity
   * @returns {CatalogueEntry | null}
   */
  function entryFor(activity) {
    return (
      catalogue
        .entries()
        .find(
          (item) =>
            item.code === (activity.parent_activity_code || activity.activity_code)
        ) ?? null
    );
  }

  /** The form is the answer to whatever catalogue step came before it. */
  function clearChange() {
    changing = null;
  }

  /**
   * "At the same time…": pick the activity from the normal catalogue, with the
   * source's day and range carried into the form.
   *
   * @param {ApiActivity} activity
   */
  function enterParallel(activity) {
    if (!parallel.enter(activity)) return;
    changing = null;
    visit.end('parallel');
    showCatalogue();
    catalogue.focus();
  }

  /**
   * "Change": the same entry, a different catalogue row. The day and the times
   * stay, so fixing a wrong type does not cost a delete and a retype - which is
   * what a copied day needs when one block of it was not what it looked like.
   *
   * @param {ApiActivity} activity
   */
  function enterChange(activity) {
    if (!entryFor(activity)) {
      // The catalogue no longer names this row (a study changed its activities),
      // so there is no receipt to change. Saying so beats an empty step.
      toast.show(t('diary.error.generic.title'));
      return;
    }
    parallel.clear();
    // This visit ends here: nothing was saved, and the form that returns after
    // the choice is a new one.
    visit.end('cancelled');
    changing = activity;
    showCatalogue();
    catalogue.focus();
  }

  /** Back from a catalogue step that had a source: the parallel entry, or the
   *  row whose type is being changed. */
  function returnToSourceEdit() {
    const origin = parallel.take();
    if (origin) {
      showForm(origin.entry, origin.activity);
      return;
    }
    const target = changing;
    if (!target) return;
    const entry = entryFor(target);
    if (entry) {
      showForm(entry, target);
      return;
    }
    // The row disappeared from the catalogue while the list was open.
    changing = null;
    toast.show(t('diary.error.generic.title'));
    showCatalogue({ preserveScroll: true });
  }

  return {
    /** Read by the panel for its title, its back button and its context line. */
    get changing() {
      return changing;
    },

    clearChange,
    enterParallel,
    enterChange,
    returnToSourceEdit,

    /** A gap the participant clicked: that exact range, on that day. */
    /** @param {{ dayIndex: number, startMinutes: number, endMinutes: number }} next */
    open(next) {
      parallel.clear();
      changing = null;
      getFormController().setSlot(next);
      showCatalogue();
      catalogue.focus(false);
    },

    /** "Add an entry here": only the minute they are looking at (see entrySlot). */
    /** @param {{ dayIndex: number, anchorMinutes: number }} next */
    openHere(next) {
      parallel.clear();
      changing = null;
      getFormController().setAnchor(next);
      showCatalogue();
      catalogue.focus(false);
    },

    /** The timeline chip: same flow as the footer action, without the edit form. @param {ApiActivity} activity */
    openParallel(activity) {
      enterParallel(activity);
    },

    /** @param {ApiActivity} activity */
    openEdit(activity) {
      parallel.clear();
      changing = null;
      const entry = entryFor(activity);
      if (!entry) {
        toast.show(t('diary.error.generic.title'));
        return;
      }
      showForm(entry, activity);
    },

    refresh() {
      if (getMode() === 'catalogue') {
        showCatalogue({ preserveScroll: true });
        return;
      }
      getFormController().refresh();
      updateContext();
    },

    /** `/`: a fresh catalogue; never a stale parallel or change flow after a reopen. */
    focusSearch() {
      const hadSource = parallel.origin !== null || changing !== null;
      parallel.clear();
      changing = null;
      if (hadSource || getMode() !== 'catalogue') showCatalogue();
      catalogue.focus();
    },

    /** `Esc`: form → catalogue, query → cleared, parallel/change → source edit. */
    escape() {
      if (getMode() === 'form') {
        visit.end('cancelled');
        showCatalogue({ preserveScroll: true });
        backButton.focus();
        return true;
      }
      if (catalogue.query) {
        catalogue.clear();
        return true;
      }
      if (parallel.origin || changing) {
        returnToSourceEdit();
        return true;
      }
      return false;
    },
  };
}
