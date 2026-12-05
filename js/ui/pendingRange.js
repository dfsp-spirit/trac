// @ts-check
/**
 * The range an open activity form is holding, as one value.
 *
 * Two things outside the form want it: the timeline preview draws it, and the
 * add-parallel action asks whether another entry would still fit beside it. Both
 * need the same four numbers plus the name of the row that would be saved, so the
 * shape (and the rule "a sub-activity names itself") lives here instead of in the
 * form, which only has to say what it currently shows.
 */

/**
 * @typedef {{
 *   dayIndex: number,
 *   startMinutes: number,
 *   endMinutes: number,
 *   name: string,
 *   dayStartMinutes: number,
 * }} PendingRange
 */

/**
 * @param {{
 *   selection: { dayIndex: number, start: number, end: number },
 *   entry: { name: string, children: Array<{ code: number, name: string }> },
 *   childSelect: HTMLSelectElement | null,
 *   dayStartMinutes: number,
 * }} input `childSelect` is the sub-activity picker, or null when the entry has
 *   no options; its value decides which name the entry would be saved under.
 * @returns {PendingRange}
 */
export function pendingRangeOf({ selection, entry, childSelect, dayStartMinutes }) {
  const child =
    childSelect && childSelect.value
      ? entry.children.find((item) => item.code === Number(childSelect.value))
      : null;
  return {
    dayIndex: selection.dayIndex,
    startMinutes: selection.start,
    endMinutes: selection.end,
    name: child ? child.name : entry.name,
    dayStartMinutes,
  };
}
