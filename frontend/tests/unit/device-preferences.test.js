import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createDevicePreferences } from '../../src/js/ui/devicePreferences.js';

// Browser preferences that survive a reload. They are booleans only, never
// participant data; broken storage must fall back to the default, not throw.

/**
 * @param {Record<string, string>} [initial]
 */
function fakeStorage(initial = {}) {
  const entries = new Map(Object.entries(initial));
  return {
    entries,
    getItem: (key) => (entries.has(key) ? /** @type {string} */ (entries.get(key)) : null),
    setItem: (key, value) => {
      entries.set(key, value);
    },
  };
}

test('the typed time preference defaults off and survives a new instance', () => {
  const storage = fakeStorage();
  const preferences = createDevicePreferences(storage);

  assert.equal(preferences.getTypedTimeEntry(), false);
  preferences.setTypedTimeEntry(true);
  assert.equal(preferences.getTypedTimeEntry(), true);

  // A reload creates a new instance over the same storage.
  assert.equal(createDevicePreferences(storage).getTypedTimeEntry(), true);

  preferences.setTypedTimeEntry(false);
  assert.equal(createDevicePreferences(storage).getTypedTimeEntry(), false);
});

test('broken or missing storage falls back to the default', () => {
  const broken = {
    getItem: () => '{not json',
    setItem: () => {
      throw new Error('quota');
    },
  };
  const preferences = createDevicePreferences(broken);

  assert.equal(preferences.getTypedTimeEntry(), false);
  assert.doesNotThrow(() => preferences.setTypedTimeEntry(true));
  assert.equal(createDevicePreferences(null).getTypedTimeEntry(), false);
});

test('the optional drag-resize preference defaults off and survives a new instance', () => {
  const storage = fakeStorage();
  const preferences = createDevicePreferences(storage);

  assert.equal(preferences.getDragResize(), false);
  preferences.setDragResize(true);
  assert.equal(preferences.getDragResize(), true);
  assert.equal(createDevicePreferences(storage).getDragResize(), true);

  preferences.setDragResize(false);
  assert.equal(createDevicePreferences(storage).getDragResize(), false);
});
