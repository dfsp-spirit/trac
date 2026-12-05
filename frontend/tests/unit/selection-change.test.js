import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  choiceNeedsText,
  updateFor,
  updatesFromRows,
} from '../../src/js/domain/selectionChange.js';

/** @param {Partial<{ code: number, name: string, isCustomInput: boolean, children: any[] }>} [overrides] */
function entry(overrides = {}) {
  return {
    code: 100,
    name: 'Frühstück',
    category: 'General',
    color: null,
    isCustomInput: false,
    children: [],
    frequencyOptions: [],
    ...overrides,
  };
}

const PLAIN = entry();
const WITH_CHILDREN = entry({
  children: [{ code: 1001, name: 'Joggen', customInput: false }],
});
const CUSTOM = entry({ code: 200, name: 'Sonstiges', isCustomInput: true });

test('a plain row becomes the chosen code, name, category and colour', () => {
  const built = updateFor('uuid-1', { entry: PLAIN, child: null });
  assert.equal(built.ok, true);
  assert.deepEqual(built.ok && built.update, {
    client_uuid: 'uuid-1',
    activity_code: 100,
    activity_name: 'Frühstück',
    category: 'General',
    color: null,
    parent_activity_code: null,
    frequency_key: null,
  });
});

test('a sub-activity carries its own code and keeps the entry as parent', () => {
  const built = updateFor('uuid-1', { entry: WITH_CHILDREN, child: WITH_CHILDREN.children[0] });
  assert.equal(built.ok && built.update.activity_code, 1001);
  assert.equal(built.ok && built.update.activity_name, 'Joggen');
  assert.equal(built.ok && built.update.parent_activity_code, 100);
});

test('an entry with sub-activities is not saved as itself', () => {
  assert.deepEqual(updateFor('uuid-1', { entry: WITH_CHILDREN, child: null }), {
    ok: false,
    code: 'form.chooseOption',
  });
});

test('a custom row needs the participant words and prefixes them', () => {
  assert.equal(choiceNeedsText(CUSTOM, null), true);
  assert.deepEqual(updateFor('uuid-1', { entry: CUSTOM, child: null }), {
    ok: false,
    code: 'form.needsText',
  });

  const built = updateFor('uuid-1', { entry: CUSTOM, child: null }, { text: ' Arztbesuch ' });
  assert.equal(built.ok && built.update.activity_name, 'Sonstiges: Arztbesuch');
  assert.equal(built.ok && built.update.parent_activity_code, 200);
});

test('a parent is only a custom input when every child asks for text', () => {
  const all = entry({ children: [{ code: 1, name: 'A', customInput: true }] });
  const some = entry({
    children: [
      { code: 1, name: 'A', customInput: true },
      { code: 2, name: 'B', customInput: false },
    ],
  });
  assert.equal(choiceNeedsText(all, null), true);
  assert.equal(choiceNeedsText(some, null), false);
  assert.equal(choiceNeedsText(some, some.children[0]), true);
});

test('the frequency answer travels with the change, or is cleared', () => {
  const withKey = updateFor('uuid-1', { entry: PLAIN, child: null }, { frequencyKey: 'weekly' });
  assert.equal(withKey.ok && withKey.update.frequency_key, 'weekly');
  const cleared = updateFor('uuid-1', { entry: PLAIN, child: null }, { frequencyKey: '' });
  assert.equal(cleared.ok && cleared.update.frequency_key, null);
});

test('the undo body is each row s own previous identity', () => {
  const updates = updatesFromRows([
    {
      client_uuid: 'uuid-1',
      activity_code: 101,
      activity_name: 'Arbeit',
      activity_path: 'activity:Arbeit',
      category: 'General',
      color: null,
      parent_activity_code: null,
      frequency_key: 'weekly',
      catalogue_version: '1.0',
    },
  ]);
  assert.deepEqual(updates, [
    {
      client_uuid: 'uuid-1',
      activity_code: 101,
      activity_name: 'Arbeit',
      activity_path: 'activity:Arbeit',
      category: 'General',
      color: null,
      parent_activity_code: null,
      frequency_key: 'weekly',
      catalogue_version: '1.0',
    },
  ]);
});
