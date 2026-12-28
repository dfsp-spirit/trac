// @ts-check
/**
 * Owns the activity panel's lifetime (D29): which host it lives in, when it is
 * created, and what replaces it once the diary is submitted.
 *
 * The composition root used to hold this, and it grew: half of that file was
 * "build the panel, re-host it on a breakpoint, swap it for a read-only note".
 * That is a component's job, so it lives here and main.js only calls it.
 */
import { timelineKeysFor } from '../domain/timelines.js';
import { createActivityPanel } from './activityPanel.js';
import { createDragResize } from './dragResize.js';
import { createFirstActivityHint } from './firstActivityHint.js';
import { createNudgeController } from './nudgeController.js';
import { createToast } from './toast.js';

/** The panel still mounts without a participant (the stage machine shows the
 *  failure page); its actions then explain themselves instead of throwing. */
const NO_PARTICIPANT = {
  create: () => Promise.reject(new Error('no participant')),
  update: () => Promise.reject(new Error('no participant')),
  removeWithUndo: () => Promise.reject(new Error('no participant')),
};
/**
 * @param {{
 *   hostPanel: () => HTMLElement | null,
 *   sectionHost: HTMLElement | null,
 *   dialogHost: HTMLDialogElement | null,
 *   timelineHost?: HTMLElement | null,
 *   isWide: () => boolean,
 *   isLocked: () => boolean,
 *   getDiary: () => import('../domain/diary.js').ApiDiary,
 *   getCatalogue: () => any,
 *   multiTimelinePolicy?: string,
 *   getLanguage: () => string,
 *   getCurrentDay: () => number,
 *   getAnchorMinutes: (dayIndex: number) => number,
 *   actions?: {
 *     create: (body: { items: any[], group_id?: string }) => Promise<any>,
 *     update: (clientUuid: string, changes: Record<string, unknown>) => Promise<any>,
 *     removeWithUndo: (activity: import('../domain/diary.js').ApiActivity) => Promise<() => Promise<void>>,
 *   },
 *   toastRegion: HTMLElement,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   signals?: {
 *     track: (name: string, props?: Record<string, any>) => void,
 *     trackSearch: (query: string, hits: number) => void,
 *   },
 * }} deps
 */
export function createPanelController({
  hostPanel,
  sectionHost,
  dialogHost,
  timelineHost = null,
  isWide,
  isLocked,
  getDiary,
  getCatalogue,
  multiTimelinePolicy = 'ignore',
  getLanguage,
  getCurrentDay,
  getAnchorMinutes,
  actions = NO_PARTICIPANT,
  toastRegion,
  t,
  signals,
}) {
  /** @type {ReturnType<typeof createActivityPanel> | null} */
  let panel = null;
  /** @type {ReturnType<typeof createFirstActivityHint> | null} */
  let firstHint = null;
  let lockedRendered = false;
  /**
   * The range an open form is holding, drawn on the timeline beside it. Attached
   * by the diary screen, which owns both halves of that picture.
   *
   * @type {{ show: (pending: any) => void, clear: () => void, resync: () => void } | null}
   */
  let preview = null;
  // The toast belongs to the panel it reports on, so the panel owner builds it.
  const toast = createToast(toastRegion, {
    undo: () => t('diary.toast.undo'),
    dismiss: () => t('diary.toast.dismiss'),
  });

  /** @param {import('../domain/diary.js').ApiActivity} activity */
  async function deleteWithUndo(activity) {
    const undo = await actions.removeWithUndo(activity);
    toast.show(t('diary.toast.deleted', { name: activity.activity_name }), {
      label: t('diary.toast.undo'),
      run: undo,
    });
    // On a phone the panel is a modal dialog in the top layer: it covers the
    // diary *and* the Undo toast, so the delete has to return to the timeline
    // for the participant to be able to take it back.
    if (!isWide() && dialogHost?.open) dialogHost.close();
  }

  /**
   * The form is done: back to the diary on a phone, unless the participant asked
   * for another entry. Same top-layer reason as `deleteWithUndo`.
   *
   * @param {'close' | 'another' | 'deleted'} [intent]
   */
  function finishForm(intent = 'close') {
    if (intent !== 'another' && !isWide() && dialogHost?.open) dialogHost.close();
  }

  function create() {
    firstHint?.destroy();
    firstHint = null;
    if (isLocked()) {
      // A submitted diary keeps its timeline, not its editor.
      panel = null;
      preview?.clear();
      if (dialogHost?.open) dialogHost.close();
      if (sectionHost) {
        const note = document.createElement('p');
        note.className = 't-hint';
        note.setAttribute('data-i18n', 'diary.notice.locked');
        note.textContent = t('diary.notice.locked');
        sectionHost.replaceChildren(note);
      }
      return;
    }

    const host = hostPanel();
    if (!host) {
      panel = null;
      return;
    }

    panel = createActivityPanel({
      host,
      t,
      language: getLanguage(),
      getDiary,
      getCatalogue,
      // Policy and resolved key live here; the panel only asks which to show (D1).
      getTimelineKeys: () => timelineKeysFor(getCatalogue(), getDiary(), multiTimelinePolicy),
      onCreate: (body) => actions.create(body),
      onUpdate: (clientUuid, changes) => actions.update(clientUuid, changes),
      onDelete: deleteWithUndo,
      toast,
      onFinished: finishForm,
      onPreview: (pending) => {
        // Below 1200px the form covers the timeline in a modal dialog, so there
        // is no side-by-side to preview into.
        if (!pending || !isWide()) preview?.clear();
        else preview?.show(pending);
      },
      getCurrentDay,
      getAnchorMinutes,
      signals,
    });
    panel.showCatalogue();
    firstHint = createFirstActivityHint({
      host,
      isWide,
      getDiary,
    });
  }

  /**
   * @param {number} dayIndex
   * @param {number} startRelative
   * @param {number} endRelative
   */
  function openAt(dayIndex, startRelative, endRelative) {
    if (!panel || isLocked()) return;
    if (!isWide() && dialogHost && !dialogHost.open) dialogHost.showModal();
    panel.open({ dayIndex, startMinutes: startRelative, endMinutes: endRelative });
  }

  /**
   * "Add an entry here": the anchor is a hint, not a range, so the free-time
   * rule can shorten it to the next entry instead of overlapping it.
   *
   * @param {number} dayIndex
   * @param {number} anchorMinutes
   */
  function openHere(dayIndex, anchorMinutes) {
    if (!panel || isLocked()) return;
    if (!isWide() && dialogHost && !dialogHost.open) dialogHost.showModal();
    panel.openHere({ dayIndex, anchorMinutes });
  }

  /**
   * The timeline's "+ parallel" chip: the same flow as the edit footer, reached
   * from the block itself. Desktop only - the chip is not rendered at phone
   * widths, where the block's own tap opens the entry.
   *
   * @param {import('../domain/diary.js').ApiActivity} activity
   */
  function openParallel(activity) {
    if (!panel || isLocked()) return;
    if (!isWide() && dialogHost && !dialogHost.open) dialogHost.showModal();
    panel.openParallel(activity);
  }

  /** @param {Event} event A click on the timeline: a gap or an activity. */
  function openFromEvent(event) {
    if (isLocked() || !panel) return;
    const target = event.target;
    if (!(target instanceof Element)) return;

    const chip = target.closest('[data-parallel-for]');
    if (chip instanceof HTMLElement) {
      const uuid = chip.dataset.parallelFor;
      const activity = getDiary()?.activities.find((item) => item.client_uuid === uuid);
      if (activity) openParallel(activity);
      return;
    }

    const gap = target.closest('.t-gap__btn');
    if (gap instanceof HTMLElement) {
      openAt(Number(gap.dataset.day), Number(gap.dataset.start), Number(gap.dataset.end));
      return;
    }

    const button = target.closest('.t-event__btn');
    const uuid = button instanceof HTMLElement ? button.dataset.uuid : null;
    if (!uuid) return;
    const activity = getDiary()?.activities.find((item) => item.client_uuid === uuid);
    if (!activity) return;
    if (!isWide() && dialogHost && !dialogHost.open) dialogHost.showModal();
    panel.openEdit(activity);
  }

  const { nudge } = createNudgeController({
    getDiary,
    isLocked,
    onUpdate: (clientUuid, changes) => actions.update(clientUuid, changes),
    t,
    toast,
    signals,
  });
  const dragResize = timelineHost
    ? createDragResize({
        timelineHost, isWide, isLocked, getDiary, t, toast, signals,
        onUpdate: (clientUuid, changes) => actions.update(clientUuid, changes),
      })
    : null;

  return {
    /** Rebuild after a breakpoint change or a submitted/live transition. */
    create,

    destroy() {
      dragResize?.destroy();
    },

    /** @param {{ show: (pending: any) => void, clear: () => void, resync: () => void }} next */
    attachPreview(next) {
      preview = next;
    },

    /** @param {boolean} locked */
    sync(locked) {
      if (locked === lockedRendered) return;
      lockedRendered = locked;
      create();
    },

    refresh: () => {
      // The timeline rebuilds from scratch on every diary change, taking the
      // preview node with it; drawing the held range again is what keeps a
      // half-filled form visible while something else updates.
      preview?.resync();
      panel?.refresh();
      firstHint?.sync();
    },

    /** Close the mobile dialog after a stage change; the desktop host is hidden
     *  with the shell, but a top-layer dialog would stay over the new page. */
    closeDialogs() {
      if (dialogHost?.open) dialogHost.close();
    },

    openAt,
    openHere,
    openParallel,
    openFromEvent,
    nudge,

    /** `/`: the catalogue with the search field focused, in whichever host. */
    focusSearch() {
      if (!panel) return;
      if (!isWide() && dialogHost && !dialogHost.open) dialogHost.showModal();
      panel.focusSearch();
    },

    /** @returns {boolean} Whether the panel consumed the key. */
    escape() {
      return panel ? panel.escape() : false;
    },
  };
}
