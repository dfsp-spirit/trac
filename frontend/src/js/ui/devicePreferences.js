// @ts-check
/**
 * Small participant UI preferences that live on this device.
 *
 * This is a preference of the browser, not a fact about a participant: there is
 * no pid, study name or diary content here. It exists because a few rare
 * fallbacks (currently the typed time entry) and the optional drag-to-resize
 * gesture should survive a reload without becoming server state or bloating
 * the app store.
 *
 * Broken or unavailable storage simply falls back to the defaults; the diary
 * must never break because a preference could not be saved.
 */

const STORAGE_KEY = 'trac.preferences.v1';

/**
 * @typedef {{
 *   getItem: (key: string) => string | null,
 *   setItem: (key: string, value: string) => void,
 * }} KeyValueStorage
 */

/** @returns {KeyValueStorage | null} */
function browserStorage() {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/**
 * @param {KeyValueStorage | null | undefined} storage
 * @returns {Record<string, unknown>}
 */
function readPreferences(storage) {
  try {
    const raw = storage ? storage.getItem(STORAGE_KEY) : null;
    const parsed = raw ? JSON.parse(raw) : {};
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    return parsed;
  } catch {
    return {};
  }
}

/**
 * @param {KeyValueStorage | null | undefined} storage
 * @param {Record<string, unknown>} preferences
 */
function writePreferences(storage, preferences) {
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify(preferences));
  } catch {
    // Private mode or a full quota: the default behaviour simply returns.
  }
}

/**
 * @param {KeyValueStorage | null} [storage] Injecting one keeps the rules
 *   testable without a DOM; the default is this browser's localStorage.
 */
export function createDevicePreferences(storage = browserStorage()) {
  return {
    /** @returns {boolean} */
    getTypedTimeEntry() {
      return readPreferences(storage).typedTimeEntry === true;
    },

    /** @param {boolean} enabled */
    setTypedTimeEntry(enabled) {
      const preferences = readPreferences(storage);
      preferences.typedTimeEntry = enabled === true;
      writePreferences(storage, preferences);
    },

    /** @returns {boolean} */
    getDragResize() {
      return readPreferences(storage).dragResize === true;
    },

    /** @param {boolean} enabled */
    setDragResize(enabled) {
      const preferences = readPreferences(storage);
      preferences.dragResize = enabled === true;
      writePreferences(storage, preferences);
    },
  };
}

const shared = createDevicePreferences();

/** @returns {boolean} */
export const getTypedTimeEntry = () => shared.getTypedTimeEntry();

/** @param {boolean} enabled */
export const setTypedTimeEntry = (enabled) => shared.setTypedTimeEntry(enabled);

/** @returns {boolean} */
export const getDragResize = () => shared.getDragResize();

/** @param {boolean} enabled */
export const setDragResize = (enabled) => shared.setDragResize(enabled);
