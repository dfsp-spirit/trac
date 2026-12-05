// @ts-check
/**
 * Turning one catalogue choice into the per-row body of a bulk activity change.
 *
 * Pure: the change dialog owns the DOM and the state layer owns the request, so
 * what belongs here is the decision "which rows can take this choice, and what
 * exactly does one row become". The same shape is the undo - restoring a
 * selection writes each row's own previous identity back - which is why the
 * update is built from a `SearchHit` rather than from one shared target.
 */
import { composeCustomName } from './activityName.js';

/** @typedef {import('./diary.js').ApiActivity} ApiActivity */
/** @typedef {import('./activityMatch.js').CatalogueEntry} CatalogueEntry */
/** @typedef {import('./activityMatch.js').CatalogueChild} CatalogueChild */

/**
 * Whether the chosen row cannot be saved without the participant's own words.
 *
 * Mirrors the catalogue list's marker: a custom entry, a custom sub-activity, or
 * a parent whose every sub-activity asks for text.
 *
 * @param {CatalogueEntry} entry
 * @param {CatalogueChild | null} child
 * @returns {boolean}
 */
export function choiceNeedsText(entry, child) {
  if (child) return Boolean(child.customInput);
  return (
    entry.isCustomInput ||
    (entry.children.length > 0 && entry.children.every((item) => item.customInput))
  );
}

/**
 * The activity identity one row of the bulk change is written to.
 *
 * `activity_path` is deliberately not sent: the server derives the stored path
 * from the name, exactly as it does for a single type change, so the client
 * cannot disagree with the catalogue.
 *
 * @param {string} uuid
 * @param {{ entry: CatalogueEntry, child: CatalogueChild | null }} hit
 * @param {{ text?: string, frequencyKey?: string | null }} [input]
 * @returns {{ ok: true, update: Record<string, unknown> } | { ok: false, code: string }}
 */
export function updateFor(uuid, { entry, child }, { text = '', frequencyKey = null } = {}) {
  // A parent with sub-activities is only a container: saving it would lose the
  // distinction the catalogue went to the trouble of making.
  if (!child && entry.children.length > 0) return { ok: false, code: 'form.chooseOption' };

  let activityName = child ? child.name : entry.name;
  let parentActivityCode = child ? entry.code : null;

  if (choiceNeedsText(entry, child)) {
    const words = String(text || '').trim();
    if (!words) return { ok: false, code: 'form.needsText' };
    activityName = composeCustomName(activityName, words);
    parentActivityCode = entry.code;
  }

  return {
    ok: true,
    update: {
      client_uuid: uuid,
      activity_code: child ? child.code : entry.code,
      activity_name: activityName,
      category: entry.category,
      color: entry.color,
      parent_activity_code: parentActivityCode,
      frequency_key: frequencyKey || null,
    },
  };
}

/**
 * The undo body: every changed row's own previous identity.
 *
 * @param {ApiActivity[]} rows Rows as the bulk update returned them in `previous`.
 * @returns {Array<Record<string, unknown>>}
 */
export function updatesFromRows(rows) {
  return rows.map((row) => ({
    client_uuid: row.client_uuid,
    activity_code: row.activity_code,
    activity_name: row.activity_name,
    activity_path: row.activity_path ?? null,
    category: row.category ?? null,
    color: row.color ?? null,
    parent_activity_code: row.parent_activity_code ?? null,
    frequency_key: row.frequency_key ?? null,
    catalogue_version: row.catalogue_version ?? null,
  }));
}
