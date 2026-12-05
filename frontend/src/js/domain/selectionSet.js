// @ts-check
/**
 * What a selection *is*, independent of the DOM.
 *
 * The selection mode owns a `Set` of `client_uuid`s and needs a handful of set
 * operations: toggle, extend to a range, take a whole day, take every instance
 * of one activity. They are pure so the rules can be tested without a timeline,
 * and so `ui/selection.js` stays a component rather than a pile of loops.
 */

/** @typedef {import('./diary.js').ApiActivity} ApiActivity */
/** @typedef {import('./diary.js').ApiDiary} ApiDiary */

/**
 * The identity two rows share when they are the same activity.
 *
 * The code alone is not enough: a custom-input row keeps its catalogue code but
 * carries the participant's own words, and those rows are different activities.
 *
 * @param {ApiActivity} activity
 * @returns {string}
 */
export function activityKey(activity) {
  return `${activity.activity_code}|${activity.activity_name}`;
}

/**
 * Drop uuids whose rows are gone (a delete, an undo, a reload).
 *
 * @param {Set<string>} selected
 * @param {ApiDiary | null} diary
 */
export function pruneSelection(selected, diary) {
  if (!diary) {
    selected.clear();
    return;
  }
  const known = new Set(diary.activities.map((activity) => activity.client_uuid));
  for (const uuid of [...selected]) if (!known.has(uuid)) selected.delete(uuid);
}

/**
 * @param {Set<string>} selected
 * @param {string} uuid
 */
export function toggleSelection(selected, uuid) {
  if (selected.has(uuid)) selected.delete(uuid);
  else selected.add(uuid);
}

/**
 * Add every uuid between two positions of the timeline, inclusive.
 *
 * A range is additive: shift-clicking never takes something away, so building a
 * selection block by block cannot undo the blocks already chosen. An endpoint
 * that is not in the ordered list is the caller's problem - it falls back to the
 * endpoints it can see.
 *
 * @param {Set<string>} selected
 * @param {string[]} ordered Timeline order (day, then time).
 * @param {string} from
 * @param {string} to
 */
export function selectRange(selected, ordered, from, to) {
  const start = ordered.indexOf(from);
  const end = ordered.indexOf(to);
  if (start < 0 || end < 0) {
    selected.add(to);
    return;
  }
  const [first, last] = start <= end ? [start, end] : [end, start];
  for (let index = first; index <= last; index += 1) selected.add(ordered[index]);
}

/**
 * Take the whole day, or let it go when it is already whole.
 *
 * @param {Set<string>} selected
 * @param {ApiActivity[]} dayActivities
 * @returns {'selected' | 'cleared'} What the control did, for the caller's announcement.
 */
export function toggleDay(selected, dayActivities) {
  const all = dayActivities.length > 0 && dayActivities.every((a) => selected.has(a.client_uuid));
  for (const activity of dayActivities) {
    if (all) selected.delete(activity.client_uuid);
    else selected.add(activity.client_uuid);
  }
  return all ? 'cleared' : 'selected';
}

/**
 * Add every row that is the same activity as the given one.
 *
 * @param {Set<string>} selected
 * @param {ApiActivity[]} activities
 * @param {string} uuid
 * @returns {number} How many rows were added (0 when there was nothing to add).
 */
export function selectSameActivity(selected, activities, uuid) {
  const source = activities.find((activity) => activity.client_uuid === uuid);
  if (!source) return 0;
  const key = activityKey(source);
  let added = 0;
  for (const activity of activities) {
    if (activityKey(activity) !== key) continue;
    if (selected.has(activity.client_uuid)) continue;
    selected.add(activity.client_uuid);
    added += 1;
  }
  return added;
}

/**
 * How many *other* rows share each activity's identity.
 *
 * The tray turns a non-zero value into a "+N" button, so the count decides
 * whether the shortcut is offered at all.
 *
 * @param {ApiActivity[]} activities
 * @returns {Map<string, number>} Keyed by `activityKey`, counting every instance.
 */
export function instanceCounts(activities) {
  /** @type {Map<string, number>} */
  const counts = new Map();
  for (const activity of activities) {
    const key = activityKey(activity);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  return counts;
}

/**
 * The full duration of a selection, in minutes.
 *
 * @param {ApiActivity[]} activities
 * @returns {number}
 */
export function totalMinutes(activities) {
  return activities.reduce(
    (sum, activity) => sum + Math.max(0, activity.end_minutes - activity.start_minutes),
    0
  );
}

/**
 * The days a selection touches, for the copy dialog's target rules: a day that
 * carries nothing but selected rows cannot receive them.
 *
 * @param {ApiActivity[]} activities
 * @returns {number[]}
 */
export function sourceDays(activities) {
  return [...new Set(activities.map((activity) => activity.day_label_index))].sort(
    (a, b) => a - b
  );
}
