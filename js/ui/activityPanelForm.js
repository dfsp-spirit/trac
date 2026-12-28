// @ts-check
/**
 * The form half of the activity panel: render the form, own its footer (save,
 * save-and-another, delete) and perform the write. Kept apart from the panel
 * frame so each file stays small and the write path sits in one place.
 */
import { toTimedActivity } from '../domain/diary.js';
import { formatClock } from '../domain/time.js';
import { timingFor } from '../domain/timing.js';
import { newUuid } from '../domain/uuid.js';
import { renderActivityForm } from './activityForm.js';
import { createEntrySlot } from './entrySlot.js';
import { describeError, describeSkipped } from './messages.js';
import { createFormFooter } from './activityFooter.js';
import { syncEditedActivity } from './editedActivitySync.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {{
 *   content: HTMLElement,
 *   foot: HTMLElement,
 *   t: Translator,
 *   language: string,
 *   getDiary: () => import('../domain/diary.js').ApiDiary,
 *   getCatalogue: () => any,
 *   onCreate: (body: { items: any[] }) => Promise<any>,
 *   onUpdate: (clientUuid: string, changes: Record<string, unknown>) => Promise<any>,
 *   onDelete: (activity: import('../domain/diary.js').ApiActivity) => Promise<void>,
 *   toast: {
 *     show: (message: string, action?: { label?: string, run?: () => void | Promise<void> }) => void,
 *     hide: () => void,
 *   },
 *   onDone: (intent?: 'close' | 'another' | 'deleted' | 'parallel', detail?: { activity: import('../domain/diary.js').ApiActivity }) => void,
 *   onAddParallel: (activity: import('../domain/diary.js').ApiActivity) => void,
 *   onChangeActivity: (activity: import('../domain/diary.js').ApiActivity) => void,
 *   onPreview: (pending: import('./pendingRange.js').PendingRange | null) => void,
 *   onRefused?: (refusal: { stage: 'activity_save' | 'multi_day', codes: string[] }) => void,
 *   getCurrentDay: () => number,
 *   getAnchorMinutes: (dayIndex: number) => number,
 * }} deps `onRefused` hears the rules that stopped this save, so the team can
 *   see which one participants trip over. `getCurrentDay`/`getAnchorMinutes`
 *   answer "what is the participant looking at" when the form opens without a
 *   slot the participant picked (`domain/suggestSlot.js`). `onChangeActivity`
 *   leaves the form for the catalogue with this row kept; `onPreview` receives
 *   the range the form is holding so the timeline can draw it (`null` when
 *   nothing should be drawn).
 */
export function createFormController(deps) {
  const {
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
    onDone,
    onAddParallel,
    onChangeActivity,
    onPreview,
    onRefused,
    getCurrentDay,
    getAnchorMinutes,
  } = deps;

  /** @type {ReturnType<typeof renderActivityForm> | null} */
  let form = null;
  /** @type {import('../domain/diary.js').ApiActivity | null} */
  let editing = null;
  /** The timeline this write belongs to; sent with every create (D1). */
  /** @type {string | null} */
  let timelineKey = null;
  // The study's time grid follows the diary, so the entry slot and the form
  // read it at the moment the form opens.
  const getTiming = () => timingFor(getDiary());
  const entrySlot = createEntrySlot({ getCurrentDay, getAnchorMinutes, getTiming });
  const footer = createFormFooter({
    foot,
    t,
    language,
    getDiary,
    getEditing: () => editing,
    getSelection: () => (form ? form.selection() : null),
    onSubmit: (then) => void submit(then),
    onAddParallel,
    onDelete,
    onDone,
  });

  /** @param {'close' | 'another' | 'parallel'} then */
  async function submit(then) {
    if (!form) return;
    const result = form.read();
    if (!result.ok) {
      onRefused?.({ stage: 'activity_save', codes: [result.code] });
      const message = describeError(t, result.code, result.meta);
      form.showError(message.title, message.text, result.code);
      return;
    }
    const values = /** @type {Record<string, any>} */ (result.values);
    const dayStart = getDiary().study.day_start_minutes || 0;
    const range = `${formatClock(values.start_minutes, dayStart)} – ${formatClock(values.end_minutes, dayStart)}`;

    try {
      if (editing) {
        await onUpdate(editing.client_uuid, {
          day_label_index: values.day_label_index,
          start_minutes: values.start_minutes,
          end_minutes: values.end_minutes,
          activity_code: values.activity_code,
          activity_name: values.activity_name,
          category: values.category,
          color: values.color,
          parent_activity_code: values.parent_activity_code,
          frequency_key: values.frequency_key,
        });
        toast.show(t('diary.toast.changed', { name: values.activity_name, range }));
        onDone();
        return;
      }

      const response = await onCreate({
        items: [
          {
            ...values,
            // Explicit, so the row lands on the timeline the catalogue entry
            // belongs to; the server refuses a code from another timeline.
            timeline_key: timelineKey,
            client_uuid: newUuid(),
            catalogue_version: getCatalogue()?.general?.version || null,
          },
        ],
      });

      const results = response?.results || [];
      const added = results.filter((/** @type {any} */ item) => item.status === 'added').length;
      const skipped = results.filter((/** @type {any} */ item) => item.status === 'skipped');

      let message = t('diary.toast.added', { name: values.activity_name, range });
      if (added > 1) message += ` ${t('diary.toast.addedDays', { count: added })}`;
      if (skipped.length) {
        onRefused?.({ stage: 'multi_day', codes: [String(skipped[0].code)] });
        message += ` ${describeSkipped(t, skipped, getDiary().days, language)}`;
      }

      const created = response?.activities || [];
      toast.show(
        message,
        created.length
          ? {
              label: t('diary.toast.undo'),
              run: async () => {
                for (const row of created) await onDelete(row);
              },
            }
          : undefined
      );

      // "Save and add another" keeps the participant where the entry ended: the
      // form covers the timeline on a phone, so that end is the only place they
      // can be looking. The free-time rule still decides how far the next one
      // may run.
      if (then === 'another') {
        entrySlot.continueAfter({
          dayIndex: values.day_label_index,
          startMinutes: values.start_minutes,
          endMinutes: values.end_minutes,
        });
      }
      // "Save and add at the same time": the source is stored, so the panel can
      // continue with its real row - the sibling is offered at the range just
      // saved, not at a range the participant has to retype on a phone.
      if (then === 'parallel') {
        const source =
          created.find(
            (/** @type {any} */ row) => row.day_label_index === values.day_label_index
          ) || created[0];
        if (source) {
          onDone('parallel', { activity: source });
          return;
        }
      }
      onDone(then);
    } catch (error) {
      const failure = /** @type {{ code?: string, detail?: Record<string, unknown> }} */ (error);
      onRefused?.({ stage: 'activity_save', codes: failure.code ? [failure.code] : [] });
      const message = describeError(t, failure.code, failure.detail || {});
      form.showError(message.title, message.text, failure.code);
    }
  }

  return {
    /**
     * @param {import('./activitySearch.js').CatalogueEntry} entry
     * @param {import('../domain/diary.js').ApiActivity | null} [activity]
     * @param {{ code: number, name: string } | null} [child] Sub-activity to preselect.
     * @param {string | null} [text] Already-typed text, from a custom shortcut.
     */
    show(entry, activity = null, child = null, text = null) {
      // The toast is the receipt for the entry just saved. Once the next entry
      // starts it has done its job - and on desktop it would otherwise still be
      // on screen while the next save is configured.
      toast.hide();
      editing = activity;
      timelineKey = activity?.timeline_key || entry.timelineKey || null;
      foot.hidden = false;
      const diary = getDiary();
      const dayStart = diary.study.day_start_minutes || 0;
      const existing = diary.activities.map((item) => ({
        ...toTimedActivity(item, dayStart),
        activityCode: item.activity_code,
        // For the strip, which paints the day the participant is placing into.
        color: item.color ?? null,
        // For the boundary hint only: validation ignores it.
        name: item.activity_name,
      }));
      const slot = activity
        ? {
            dayIndex: activity.day_label_index,
            startMinutes: activity.start_minutes,
            endMinutes: activity.end_minutes,
          }
        : entrySlot.resolve(existing);

      form = renderActivityForm(content, {
        entry,
        days: diary.days,
        language,
        t,
        prefill: { ...slot, childCode: child ? child.code : null, text },
        existing,
        dayStartMinutes: dayStart,
        maxOverlap: diary.timeline.max_overlap,
        mode: activity ? 'edit' : 'create',
        activity,
        timing: timingFor(diary),
        // Only a stored row can change its type; a new one is one click from the
        // catalogue it just came from.
        onChangeActivity: activity ? () => onChangeActivity(activity) : null,
        // A create-mode range decides whether a sibling fits, and it changes
        // with every committed time.
        onSelectionChange: (pending) => {
          footer.refreshParallel();
          // An edit already has its own block on screen; a grey copy of the same
          // range would read as a duplicate (the day strip had exactly that bug).
          onPreview(activity ? null : pending);
        },
      });
      // Enter saves (D31). Two reasons it is spelled out rather than left to the
      // browser: there is no submit button to be the default action, so implicit
      // submission would reload the diary, and a <select> - which is what most of
      // this form is - does not fire implicit submission at all.
      form.form.addEventListener('submit', (event) => event.preventDefault());
      form.form.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' || event.isComposing) return;
        if (event.target instanceof HTMLTextAreaElement) return;
        event.preventDefault();
        void submit('close');
      });
      footer.render(activity);
      footer.refreshParallel();
    },

    /**
     * A range the participant picked: the gap they clicked.
     *
     * @param {{ dayIndex: number, startMinutes: number, endMinutes: number }} next
     */
    setSlot(next) {
      entrySlot.claim(next);
    },

    /**
     * A minute the participant is looking at; the free-time rule may move it.
     *
     * @param {{ dayIndex: number, anchorMinutes: number }} next
     */
    setAnchor(next) {
      entrySlot.anchor(next);
    },

    /** Re-read the edited row after an external change (edge drag, nudge). */
    refresh() {
      if (editing && form) editing = syncEditedActivity(editing, form, getDiary());
    },
    /** The day the form is currently editing, for the panel's context line. */
    get dayIndex() {
      const select = /** @type {HTMLSelectElement | null} */ (content.querySelector('#form-day'));
      return select ? Number(select.value) : entrySlot.dayIndex;
    },
    get active() {
      return form !== null;
    },
  };
}
