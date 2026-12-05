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
import { createPanelCommands } from './panelCommands.js';
import { renderPanelContext } from './panelContext.js';
import { createParallelFlow } from './parallelFlow.js';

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
 *   onPreview?: (pending: import('./pendingRange.js').PendingRange | null) => void,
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
    onPreview = () => {},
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
    onChoose: (hit, groupKind) => {
      // A type change reopens the form for the row being changed, so its day and
      // times survive the choice; an ordinary pick starts a new entry.
      const target = commands.changing;
      showForm(hit.entry, target, hit.child, groupKind, hit.prefillText ?? null);
    },
  });
  const parallel = createParallelFlow({ catalogue, toast, t });
  // Built before the form controller, which needs `enterChange`; the controller
  // itself is reached through a lazy getter for the same reason.
  const commands = createPanelCommands({
    t,
    toast,
    visit,
    catalogue,
    parallel,
    backButton,
    getMode: () => mode,
    getFormController: () => formController,
    showForm,
    showCatalogue,
    updateContext,
  });

  function updateContext() {
    const diary = getDiary();
    if (!diary) return;
    renderPanelContext(contextLine, {
      diary,
      mode,
      parallel: parallel.origin,
      changing: commands.changing,
      dayIndex: mode === 'form' ? formController.dayIndex : 0,
      language,
      t,
    });
  }

  function showCatalogue({ preserveScroll = false } = {}) {
    mode = 'catalogue';
    // Nothing is being configured on the timeline any more.
    onPreview(null);
    title.textContent = parallel.origin
      ? t('diary.panel.chooseParallel')
      : commands.changing
        ? t('diary.panel.changeActivity')
        : t('diary.panel.chooseActivity');
    searchRow.hidden = false;
    backButton.hidden = !(parallel.origin || commands.changing);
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
    // The form is the answer to whatever catalogue step came before it.
    commands.clearChange();
    catalogue.rememberScroll();
    const isParallel = Boolean(parallel.origin) && !activity;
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
    if (isParallel && parallel.origin) {
      const { activity: source } = parallel.origin;
      formController.setSlot({
        dayIndex: source.day_label_index,
        startMinutes: source.start_minutes,
        endMinutes: source.end_minutes,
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
    onAddParallel: commands.enterParallel,
    onChangeActivity: commands.enterChange,
    onPreview,
    onDone: (intent, detail) => {
      visit.end(intent === 'deleted' ? 'deleted' : 'saved');
      // The sibling was saved; the next entry is an ordinary one unless the
      // participant explicitly asked for another.
      parallel.clear();
      // "Save and add at the same time" continues in this panel: the stored
      // entry is the source, so no round trip through the timeline is needed.
      if (intent === 'parallel' && detail?.activity) {
        commands.enterParallel(detail.activity);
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
      if (mode === 'catalogue' && (parallel.origin || commands.changing)) {
        commands.returnToSourceEdit();
        return;
      }
      visit.end('cancelled');
      showCatalogue({ preserveScroll: true });
    });
  }

  return {
    open: commands.open,
    openHere: commands.openHere,
    openParallel: commands.openParallel,
    openEdit: commands.openEdit,
    refresh: commands.refresh,
    focusSearch: commands.focusSearch,
    escape: commands.escape,
    showCatalogue,
  };
}
