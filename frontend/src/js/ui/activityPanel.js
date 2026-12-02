// @ts-check
/**
 * The activity panel (D29, D30): one fixed-height panel whose content swaps
 * between the catalogue and the form. The same markup is mounted into the
 * desktop column or the mobile dialog; this component only ever touches the host
 * it was given.
 *
 * It holds UI state (which mode, the query, the prefill) and nothing else. The
 * diary itself lives in the store; edits are reported through the callbacks.
 */
import { createFormController } from './activityPanelForm.js';
import { createCatalogueStep } from './activityCatalogue.js';
import { createFormVisit } from './formVisit.js';
import { must } from './dom.js';
import { renderPanelContext } from './panelContext.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   host: HTMLElement,
 *   t: Translator,
 *   language: string,
 *   getDiary: () => import('../domain/diary.js').ApiDiary,
 *   getCatalogue: () => any,
 *   getTimelineKeys: () => string[],
 *   onCreate: (body: { items: any[], group_id?: string }) => Promise<any>,
 *   onUpdate: (clientUuid: string, changes: Record<string, unknown>) => Promise<any>,
 *   onDelete: (activity: import('../domain/diary.js').ApiActivity) => Promise<void>,
 *   onFinished?: (intent?: 'close' | 'another' | 'deleted') => void,
 *   getCurrentDay: () => number,
 *   getAnchorMinutes: (dayIndex: number) => number,
 *   toast: {
 *     show: (message: string, action?: { label?: string, run?: () => void | Promise<void> }) => void,
 *     hide: () => void,
 *   },
 *   signals?: {
 *     track: (name: string, props?: Record<string, any>) => void,
 *     trackSearch: (query: string, hits: number) => void,
 *   },
 * }} deps
 */
export function createActivityPanel(deps) {
  const {
    host,
    t,
    language,
    getDiary,
    getCatalogue,
    getTimelineKeys,
    onCreate,
    onUpdate,
    onDelete,
    toast,
    onFinished,
    getCurrentDay,
    getAnchorMinutes,
    signals,
  } = deps;

  const title = must(host, '[data-slot="title"]', 'h2');
  const contextLine = must(host, '[data-slot="context"]', 'p');
  const searchRow = must(host, '[data-slot="search"]', 'div');
  const searchInput = must(host, 'input[type="search"]', 'input');
  const searchClear = must(host, '[data-slot="search-clear"]', 'button');
  const backButton = must(host, '[data-slot="back"]', 'button');
  const content = must(host, '[data-slot="content"]', 'div');
  const foot = must(host, '[data-slot="actions"]', 'div');
  /** @type {'catalogue' | 'form'} */ let mode = 'catalogue';
  /** The source activity and the entry that returns to its edit form. @type {{ entry: import('./activitySearch.js').CatalogueEntry, activity: import('../domain/diary.js').ApiActivity } | null} */
  let parallel = null;
  const visit = createFormVisit({ track: (name, props) => signals?.track(name, props) });
  const catalogue = createCatalogueStep({
    content,
    searchInput,
    searchClear,
    getCatalogue,
    getDiary,
    getTimelineKeys,
    t,
    signals,
    isActive: () => mode === 'catalogue',
    onChoose: (hit, groupKind) =>
      showForm(hit.entry, null, hit.child, groupKind, hit.prefillText ?? null),
  });
  function updateContext() {
    const diary = getDiary();
    if (!diary) return;
    renderPanelContext(contextLine, {
      diary,
      mode,
      parallel,
      dayIndex: mode === 'form' ? formController.dayIndex : 0,
      language,
      t,
    });
  }

  function showCatalogue({ preserveScroll = false } = {}) {
    mode = 'catalogue';
    title.textContent = parallel
      ? t('diary.panel.chooseParallel')
      : t('diary.panel.chooseActivity');
    searchRow.hidden = false;
    backButton.hidden = !parallel;
    foot.hidden = true;
    foot.replaceChildren();
    catalogue.render();
    catalogue.restoreScroll(preserveScroll);
    updateContext();
  }

  /**
   * @param {import('./activitySearch.js').CatalogueEntry} entry
   * @param {import('../domain/diary.js').ApiActivity | null} [activity]
   * @param {import('./activitySearch.js').CatalogueChild | null} [child] Sub-activity to preselect.
   * @param {'recent' | 'catalogue'} [groupKind] Which list the entry was clicked in.
   * @param {string | null} [prefillText] Typed text of a custom shortcut, if any.
   */
  function showForm(
    entry,
    activity = null,
    child = null,
    groupKind = 'catalogue',
    prefillText = null
  ) {
    mode = 'form';
    catalogue.rememberScroll();
    const isParallel = Boolean(parallel) && !activity;
    visit.begin({
      entry,
      child,
      editing: Boolean(activity),
      groupKind,
      query: catalogue.query,
      parallel: isParallel,
    });
    if (title) title.textContent = activity ? t('diary.panel.editActivity') : t('diary.panel.addActivity');
    searchRow.hidden = true;
    if (backButton) backButton.hidden = false;
    // The pending slot is a one-shot claim, consumed by `formController.show`;
    // the participant picks the activity, the times come from the source.
    if (isParallel && parallel) {
      formController.setSlot({
        dayIndex: parallel.activity.day_label_index,
        startMinutes: parallel.activity.start_minutes,
        endMinutes: parallel.activity.end_minutes,
      });
    }
    formController.show(entry, activity, child, prefillText);
    updateContext();
    // The list item that was just clicked is gone, so focus would fall back to
    // the body; move it to the first field so the form is where the next key
    // press lands.
    const first = content.querySelector('input, select, textarea');
    if (first instanceof HTMLElement) first.focus();
  }

  /**
   * "At the same time…" on an existing activity: pick the activity from the
   * normal catalogue, with the source's day and range carried into the form.
   *
   * @param {import('../domain/diary.js').ApiActivity} activity
   */
  function enterParallel(activity) {
    const parentCode = activity.parent_activity_code || activity.activity_code;
    const entry = catalogue.entries().find((item) => item.code === parentCode);
    if (!entry) {
      toast.show(t('diary.error.generic.title'));
      return;
    }
    parallel = { entry, activity };
    visit.end('parallel');
    catalogue.clearQuery();
    showCatalogue();
    catalogue.focus();
  }

  /** Back from the parallel catalogue, not from the panel. */
  function returnToSourceEdit() {
    const origin = parallel;
    if (!origin) return;
    parallel = null;
    catalogue.clearQuery();
    showForm(origin.entry, origin.activity);
  }

  const formController = createFormController({
    content,
    foot,
    t,
    language,
    getDiary,
    getCatalogue,
    onCreate,
    onUpdate,
    onDelete,
    toast,
    onRefused: (refusal) => signals?.track('diary.blocked', refusal),
    onAddParallel: enterParallel,
    onDone: (intent, detail) => {
      visit.end(intent === 'deleted' ? 'deleted' : 'saved');
      // The sibling was saved; the next entry is an ordinary one unless the
      // participant explicitly asked for another.
      parallel = null;
      // "Save and add at the same time" continues in this panel: the stored
      // entry is the source, so no round trip through the timeline is needed.
      if (intent === 'parallel' && detail?.activity) {
        enterParallel(detail.activity);
        return;
      }
      showCatalogue();
      onFinished?.(
        intent === 'deleted' || intent === 'parallel' ? 'close' : intent
      );
    },
    getCurrentDay,
    getAnchorMinutes,
  });

  if (backButton) {
    backButton.addEventListener('click', () => {
      if (mode === 'catalogue' && parallel) {
        returnToSourceEdit();
        return;
      }
      visit.end('cancelled');
      showCatalogue({ preserveScroll: true });
    });
  }

  return {
    // A gap the participant clicked: that exact range, on that day.
    /** @param {{ dayIndex: number, startMinutes: number, endMinutes: number }} next */
    open(next) {
      parallel = null;
      formController.setSlot(next);
      showCatalogue();
      catalogue.focus(false);
    },

    // "Add an entry here": only the minute they are looking at (see entrySlot).
    /** @param {{ dayIndex: number, anchorMinutes: number }} next */
    openHere(next) {
      parallel = null;
      formController.setAnchor(next);
      showCatalogue();
      catalogue.focus(false);
    },

    /** @param {import('../domain/diary.js').ApiActivity} activity */
    openEdit(activity) {
      parallel = null;
      const all = catalogue.entries();
      const parentCode = activity.parent_activity_code || activity.activity_code;
      const entry = all.find((item) => item.code === parentCode);
      if (!entry) {
        toast.show(t('diary.error.generic.title'));
        return;
      }
      showForm(entry, activity);
    },

    refresh() {
      if (mode === 'catalogue') showCatalogue({ preserveScroll: true });
      else updateContext();
    },

    /** `/`: a fresh catalogue; never a stale parallel flow after a reopen. */
    focusSearch() {
      const wasParallel = parallel !== null;
      parallel = null;
      if (wasParallel || mode !== 'catalogue') showCatalogue();
      catalogue.focus();
    },

    /** `Esc`: form → catalogue, query → cleared, parallel → source edit. */
    escape() {
      if (mode === 'form') {
        visit.end('cancelled');
        showCatalogue({ preserveScroll: true });
        backButton.focus();
        return true;
      }
      if (catalogue.query) {
        catalogue.clear();
        return true;
      }
      if (parallel) {
        returnToSourceEdit();
        return true;
      }
      return false;
    },

    showCatalogue,
  };
}
