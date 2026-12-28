import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { faqEntries, HELP_FAQ_TOPICS } from '../../src/js/domain/helpFaq.js';
import {
  createHelpSearchReporter,
  searchHelp,
} from '../../src/js/domain/helpSearch.js';
import { SEARCH_DEBOUNCE_MS } from '../../src/js/domain/uxEvents.js';
import { createTranslator } from '../../src/js/data/i18n.js';

const locales = Object.fromEntries(
  ['en', 'de', 'sv'].map((language) => [
    language,
    JSON.parse(
      readFileSync(new URL(`../../src/locales/${language}.json`, import.meta.url), 'utf8')
    ),
  ])
);

/** @param {string} language */
function translator(language) {
  return createTranslator(/** @type {any} */ (locales[language])).t;
}

/** A controllable clock for the debounce, mirroring ux-signals.test.js. */
function fakeTimers() {
  let now = 0;
  let nextId = 0;
  /** @type {Map<number, { fn: () => void, at: number }>} */
  const timers = new Map();
  return {
    scheduleTimeout(fn, ms) {
      const id = ++nextId;
      timers.set(id, { fn, at: now + ms });
      return id;
    },
    cancelTimeout(id) {
      timers.delete(id);
    },
    advance(ms) {
      now += ms;
      for (const [id, timer] of [...timers]) {
        if (timer.at <= now) {
          timers.delete(id);
          timer.fn();
        }
      }
    },
  };
}

// ---------------------------------------------------------------------------
// Content
// ---------------------------------------------------------------------------

test('every FAQ topic is translated in all three locales', () => {
  for (const language of ['en', 'de', 'sv']) {
    const faq = locales[language].diary.help.faq;
    assert.equal(typeof faq.title, 'string', `${language}: faq.title`);
    assert.deepEqual(
      Object.keys(faq.items).sort(),
      [...HELP_FAQ_TOPICS].sort(),
      `${language}: FAQ item ids`
    );
    for (const id of HELP_FAQ_TOPICS) {
      for (const key of ['question', 'answer', 'keywords']) {
        const value = faq.items[id][key];
        assert.equal(typeof value, 'string', `${language}: ${id}.${key}`);
        assert.ok(value.trim().length > 0, `${language}: ${id}.${key} is empty`);
      }
    }
  }
});

test('the FAQ answers do not advertise study numbers', () => {
  // Study-agnostic like the four steps: no hard-coded minimum or time grid.
  for (const id of HELP_FAQ_TOPICS) {
    const answer = locales.en.diary.help.faq.items[id].answer;
    assert.doesNotMatch(answer, /\b\d+ minutes\b/, `${id} names a fixed minimum`);
    assert.doesNotMatch(answer, /\b\d+-minute steps\b/, `${id} names a fixed grid`);
  }
});

// ---------------------------------------------------------------------------
// Search
// ---------------------------------------------------------------------------

/** @param {string} query */
function searchEnglishFaq(query) {
  const topics = faqEntries(translator('en')).map((entry) => ({
    id: entry.id,
    source: /** @type {'faq'} */ ('faq'),
    title: entry.question,
    text: entry.answer,
    keywords: entry.keywords,
  }));
  return searchHelp(topics, query);
}

test('a keyword finds the FAQ entry even when the visible words do not match', () => {
  const hits = searchEnglishFaq('picker');
  assert.equal(hits[0].topic.id, 'timeEntry');
  assert.equal(searchEnglishFaq('shift').at(0)?.topic.id, 'selection');
  assert.equal(searchEnglishFaq('drag').at(0)?.topic.id, 'dragResize');
});

test('accents and case are folded, and empty queries return nothing', () => {
  const topics = [
    {
      id: 'german',
      source: /** @type {'faq'} */ ('faq'),
      title: 'Frühstück erfassen',
      text: 'Etwas mit Ärger',
      keywords: '',
    },
  ];
  assert.equal(searchHelp(topics, 'FRUHSTUCK')[0].topic.id, 'german');
  assert.deepEqual(searchHelp(topics, '   '), []);
  assert.deepEqual(searchHelp(topics, 'nothingmatches'), []);
});

test('a title match ranks above a body-only match, and all terms beat one', () => {
  const topics = [
    {
      id: 'step',
      source: /** @type {'step'} */ ('step'),
      title: 'Add an activity',
      text: 'Pick an activity and set the start and end time.',
      keywords: '',
    },
    {
      id: 'faq',
      source: /** @type {'faq'} */ ('faq'),
      title: 'Problems with time entry',
      text: 'Switch to typing times in the menu.',
      keywords: 'picker wheel clock',
    },
  ];
  const hits = searchHelp(topics, 'time');
  assert.equal(hits[0].topic.id, 'faq');
  assert.equal(hits[1].topic.id, 'step');

  const multi = searchHelp(topics, 'time entry');
  assert.equal(multi[0].topic.id, 'faq');
  assert.ok(multi.every((hit) => hit.topic.id !== 'nonexistent'));
});

test('the German FAQ is searchable in German', () => {
  const entries = faqEntries(translator('de'));
  const topics = entries.map((entry) => ({
    id: entry.id,
    source: /** @type {'faq'} */ ('faq'),
    title: entry.question,
    text: entry.answer,
    keywords: entry.keywords,
  }));
  assert.equal(searchHelp(topics, 'Zeit-Picker')[0].topic.id, 'timeEntry');
  assert.equal(searchHelp(topics, 'kopieren')[0].topic.id, 'copyDay');
});

test('step topics index both the desktop and mobile wording', () => {
  const topics = [
    {
      id: 'help-step-0',
      source: /** @type {'step'} */ ('step'),
      title: 'Add an activity',
      text: 'Pick an activity in the right-hand column.',
      textMobile: 'Tap “Add activity” and pick one.',
      keywords: '',
    },
  ];
  assert.equal(searchHelp(topics, 'tap')[0].topic.id, 'help-step-0');
  assert.equal(searchHelp(topics, 'column')[0].topic.id, 'help-step-0');
});

// ---------------------------------------------------------------------------
// help.searched reporting
// ---------------------------------------------------------------------------

test('one settled query is reported with its match flag', () => {
  const events = [];
  const timers = fakeTimers();
  const reporter = createHelpSearchReporter({
    report: (query, matched) => events.push([query, matched]),
    scheduleTimeout: timers.scheduleTimeout,
    cancelTimeout: timers.cancelTimeout,
  });

  reporter.observe('ti', false);
  reporter.observe('tim', false);
  reporter.observe('Time', true);
  timers.advance(SEARCH_DEBOUNCE_MS);
  assert.deepEqual(events, [['time', true]]);

  reporter.observe('qqqqzzzz', false);
  timers.advance(SEARCH_DEBOUNCE_MS);
  assert.deepEqual(events, [
    ['time', true],
    ['qqqqzzzz', false],
  ]);
});

test('the same settled query is not reported twice per open, reset allows it again', () => {
  const events = [];
  const timers = fakeTimers();
  const reporter = createHelpSearchReporter({
    report: (query, matched) => events.push([query, matched]),
    scheduleTimeout: timers.scheduleTimeout,
    cancelTimeout: timers.cancelTimeout,
  });

  reporter.observe('time', true);
  timers.advance(SEARCH_DEBOUNCE_MS);
  reporter.observe('time', true);
  timers.advance(SEARCH_DEBOUNCE_MS);
  assert.equal(events.length, 1);

  reporter.reset();
  reporter.observe('time', true);
  timers.advance(SEARCH_DEBOUNCE_MS);
  assert.equal(events.length, 2);
});

test('closing commits a query that is still settling', () => {
  const events = [];
  const timers = fakeTimers();
  const reporter = createHelpSearchReporter({
    report: (query, matched) => events.push([query, matched]),
    scheduleTimeout: timers.scheduleTimeout,
    cancelTimeout: timers.cancelTimeout,
  });

  reporter.observe('kaffee', false);
  reporter.commit();
  assert.deepEqual(events, [['kaffee', false]]);
});

test('short queries, cleared queries and non-collecting sessions are not reported', () => {
  const events = [];
  const timers = fakeTimers();
  let collecting = true;
  const reporter = createHelpSearchReporter({
    report: (query, matched) => events.push([query, matched]),
    isCollecting: () => collecting,
    scheduleTimeout: timers.scheduleTimeout,
    cancelTimeout: timers.cancelTimeout,
  });

  reporter.observe('ab', false);
  timers.advance(SEARCH_DEBOUNCE_MS);
  assert.deepEqual(events, []);

  reporter.observe('time', true);
  reporter.observe('ti', true);
  timers.advance(SEARCH_DEBOUNCE_MS);
  assert.deepEqual(events, [], 'a shorter replacement cancels the pending query');

  collecting = false;
  reporter.observe('time', true);
  timers.advance(SEARCH_DEBOUNCE_MS);
  assert.deepEqual(events, []);

  collecting = true;
  reporter.observe('time', true);
  collecting = false;
  reporter.commit();
  assert.deepEqual(events, [], 'consent lost before settle suppresses the report');
});
