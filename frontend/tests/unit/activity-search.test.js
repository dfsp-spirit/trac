import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  filterEntries,
  flattenCatalogue,
  fold,
  frequencyLabelLookup,
  groupByCategory,
  searchHits,
} from '../../src/js/ui/activitySearch.js';
import { recentEntries } from '../../src/js/ui/recentActivities.js';

const config = {
  general: { version: '1' },
  timeline: {
    primary: {
      min_coverage: 1440,
      max_overlap: 3,
      categories: [
        {
          name: 'General',
          activities: [
            { code: 100, name: 'Sleeping', label: 'sleeping' },
            { code: 101, name: 'Äußern von Gefühlen', examples: 'Gefühle zeigen' },
            {
              code: 102,
              name: 'Travelling',
              childItems: [
                { code: 1021, name: 'Travelling: cycle' },
                // A sub-activity may be a custom input in its own right; the
                // flag and its own prompt have to survive flattening, or the
                // form skips its text field or asks the wrong question.
                {
                  code: 1022,
                  name: 'Travelling: indoor sport',
                  is_custom_input: true,
                  custom_input_question: '  Which sport?  ',
                },
              ],
              frequency_options: [{ key: 'often', label: 'Often' }],
            },
          ],
        },
        {
          name: 'Work',
          activities: [
            {
              code: 200,
              name: 'Paid work',
              is_custom_input: true,
              custom_input_question: 'What is your job?',
            },
          ],
        },
      ],
    },
  },
};

test('the catalogue is flattened with children, options and timeline limits', () => {
  const { entries, categories, minCoverage, maxOverlap } = flattenCatalogue(config);
  assert.deepEqual(categories, ['General', 'Work']);
  assert.equal(entries.length, 4);
  assert.equal(minCoverage, 1440);
  assert.equal(maxOverlap, 3);

  const travelling = entries.find((entry) => entry.code === 102);
  assert.deepEqual(travelling.children, [
    {
      code: 1021,
      name: 'Travelling: cycle',
      searchTerms: [],
      customInput: false,
      customInputQuestion: null,
    },
    {
      code: 1022,
      name: 'Travelling: indoor sport',
      searchTerms: [],
      customInput: true,
      customInputQuestion: 'Which sport?',
    },
  ]);
  assert.deepEqual(travelling.frequencyOptions, [{ key: 'often', label: 'Often' }]);
  assert.equal(entries.find((entry) => entry.code === 200).isCustomInput, true);
  assert.equal(
    entries.find((entry) => entry.code === 200).customInputQuestion,
    'What is your job?'
  );
  assert.equal(
    entries.find((entry) => entry.code === 100).customInputQuestion,
    null
  );
});

test('fold strips diacritics and normalises ß', () => {
  assert.equal(fold('Äußern'), 'aussern');
  assert.equal(fold('Måndag'), 'mandag');
  assert.equal(fold('  SLEEPING '), 'sleeping');
});

test('search matches names, examples and categories, ignoring case and accents', () => {
  const { entries } = flattenCatalogue(config);
  assert.deepEqual(filterEntries(entries, 'sleep').map((entry) => entry.code), [100]);
  assert.deepEqual(filterEntries(entries, 'gefuhle').map((entry) => entry.code), [101]);
  assert.deepEqual(filterEntries(entries, 'work').map((entry) => entry.code), [200]);
  assert.deepEqual(filterEntries(entries, 'ausser').map((entry) => entry.code), [101]);
});

test('a search term makes a phrase findable that the name cannot spell', () => {
  // Search is a substring match on folded text, so punctuation in the name
  // breaks the phrase a participant types: "walking outdoors" is not inside
  // "Walking: outdoors alone". A search term is the phrase without the colon.
  const catalogue = {
    timeline: {
      primary: {
        categories: [
          {
            name: 'General',
            activities: [
              {
                code: 300,
                name: 'Walking: outdoors alone',
                search_terms: ['walking outdoors alone'],
              },
              { code: 301, name: 'Socialising', search_terms: ['friends, phone call'] },
              { code: 302, name: 'Unrelated' },
            ],
          },
        ],
      },
    },
  };
  const { entries } = flattenCatalogue(catalogue);

  assert.deepEqual(filterEntries(entries, 'walking outdoors').map((e) => e.code), [300]);
  assert.deepEqual(filterEntries(entries, 'phone call').map((e) => e.code), [301]);

  // A term never becomes the row title: the entry keeps its name, and the
  // authored phrase survives so the hit can explain the match on the row.
  const walking = entries.find((entry) => entry.code === 300);
  assert.equal(walking.name, 'Walking: outdoors alone');
  assert.deepEqual(walking.searchTerms, ['walking outdoors alone']);
  assert.equal('label' in walking, false);
  assert.equal('haystack' in walking, false);

  const [hit] = searchHits(entries, 'walking outdoors');
  assert.equal(hit.source, 'term');
  assert.equal(hit.matchedTerm, 'walking outdoors alone');
});

test('a search term on a sub-activity makes the sub-activity findable', () => {
  // The child is the row the participant reports, so it has to be reachable on
  // its own: typing the word a person would actually use must offer the child
  // row directly, not the parent.
  const catalogue = {
    timeline: {
      primary: {
        categories: [
          {
            name: 'General',
            activities: [
              {
                code: 400,
                name: 'Travelling',
                childItems: [
                  { code: 4001, name: 'Travelling: cycle', search_terms: ['bicycle'] },
                  { code: 4002, name: 'Travelling: car' },
                ],
              },
            ],
          },
        ],
      },
    },
  };
  const { entries } = flattenCatalogue(catalogue);
  const hits = searchHits(entries, 'bicycle');

  assert.equal(hits.length, 1);
  assert.equal(hits[0].child.code, 4001);
  assert.equal(hits[0].source, 'term');
  // The row that explains itself is the child, so the child's own phrase is
  // what it shows.
  assert.equal(hits[0].matchedTerm, 'bicycle');
  // The parent row is not offered as well: the child is the answer.
  assert.deepEqual(filterEntries(entries, 'cycle').map((e) => e.code), [400]);
});

test('a visible name match outranks an alias of another activity', () => {
  // The reported problem: with one concatenated haystack, "essen" put an
  // activity that only matched an alias above one whose name contains the
  // word. The match source now sorts first.
  const catalogue = {
    timeline: {
      primary: {
        categories: [
          {
            name: 'General',
            activities: [
              {
                code: 500,
                name: 'Activities of daily living',
                search_terms: ['eating'],
              },
              { code: 501, name: 'Eating out' },
            ],
          },
        ],
      },
    },
  };
  const { entries } = flattenCatalogue(catalogue);
  const hits = searchHits(entries, 'eating');

  assert.deepEqual(
    hits.map((hit) => hit.entry.code),
    [501, 500]
  );
  assert.deepEqual(
    hits.map((hit) => hit.source),
    ['name', 'term']
  );
  // Only the alias-only row needs to say why it is there.
  assert.equal(hits[0].matchedTerm, undefined);
  assert.equal(hits[1].matchedTerm, 'eating');
});

test('a term hit keeps the authored spelling for the row hint', () => {
  // The query is folded for matching; the explanation must show the phrase as
  // the study wrote it, not the normalized form.
  const catalogue = {
    timeline: {
      primary: {
        categories: [
          {
            name: 'Work',
            activities: [{ code: 210, name: 'Paid work', search_terms: ['Büro'] }],
          },
        ],
      },
    },
  };
  const { entries } = flattenCatalogue(catalogue);

  const [hit] = searchHits(entries, 'buro');
  assert.equal(hit.source, 'term');
  assert.equal(hit.matchedTerm, 'Büro');
});

test('an example or a category match ranks below every term match', () => {
  const catalogue = {
    timeline: {
      primary: {
        categories: [
          {
            name: 'Housework',
            activities: [
              { code: 600, name: 'Cleaning', examples: 'vacuuming, tidying' },
              { code: 601, name: 'Cooking', search_terms: ['kitchen'] },
            ],
          },
        ],
      },
    },
  };
  const { entries } = flattenCatalogue(catalogue);
  const hits = searchHits(entries, 'housework');

  assert.deepEqual(
    hits.map((hit) => [hit.entry.code, hit.source]),
    [[600, 'category'], [601, 'category']]
  );
  const exampleHits = searchHits(entries, 'vacuuming');
  assert.deepEqual(
    exampleHits.map((hit) => [hit.entry.code, hit.source]),
    [[600, 'examples']]
  );
});

test('punctuation in a name still counts as a word start', () => {
  // "Soziale Kontakte (Telefon, Zoom)" matched "telefon" only as an inner match
  // while a term written with spaces ranked as a word start, which is how alias
  // rows climbed above name rows.
  const catalogue = {
    timeline: {
      primary: {
        categories: [
          {
            name: 'General',
            activities: [
              { code: 700, name: 'Social contact (telephone, video call)' },
              { code: 701, name: 'Other', search_terms: ['telephone calls'] },
            ],
          },
        ],
      },
    },
  };
  const { entries } = flattenCatalogue(catalogue);
  const hits = searchHits(entries, 'telephone');

  assert.deepEqual(
    hits.map((hit) => [hit.entry.code, hit.rank]),
    [[700, 0], [701, 0]]
  );
});

test('word-start matches rank before inner matches', () => {
  const catalogue = {
    timeline: {
      primary: {
        categories: [
          {
            name: 'A',
            activities: [
              { code: 1, name: 'Haircut' },
              { code: 2, name: 'Wash hair' },
            ],
          },
        ],
      },
    },
  };
  const { entries } = flattenCatalogue(catalogue);
  assert.deepEqual(filterEntries(entries, 'hair').map((entry) => entry.code), [1, 2]);
});

test('an empty query keeps catalogue order and grouping drops empty groups', () => {
  const { entries } = flattenCatalogue(config);
  assert.equal(filterEntries(entries, ''), entries);
  const groups = groupByCategory(filterEntries(entries, 'sleep'));
  assert.deepEqual(groups.map(([name]) => name), ['General']);
});

test('a query that matches nothing returns an empty list', () => {
  const { entries } = flattenCatalogue(config);
  assert.deepEqual(filterEntries(entries, 'zzz'), []);
});

// ── "Used recently" (D28) ──────────────────────────────────────────────────
// A shortcut row above the catalogue, derived from the participant's own diary:
// no endpoint, no device storage, and it must never offer a dead entry.

const { entries: RECENT_ENTRIES } = flattenCatalogue(config);

/** @param {number} code @param {string} stamp */
const used = (code, stamp) => ({
  activity_code: code,
  parent_activity_code: null,
  created_at: stamp,
  updated_at: stamp,
});

/** @param {number} code */
const entry = (code) => ({
  code,
  name: `Activity ${code}`,
  category: 'General',
  color: null,
  examples: null,
  isCustomInput: false,
  children: [],
  frequencyOptions: [],
  haystack: `activity ${code}`,
});

/** A custom-input row exactly as the form writes it: "<entry>: <typed text>". */
function custom(code, name, timestamp) {
  return { activity_code: code, parent_activity_code: code, activity_name: name, created_at: timestamp };
}

test('nothing used yet means no shortcut row', () => {
  assert.deepEqual(recentEntries(RECENT_ENTRIES, []), []);
  assert.deepEqual(recentEntries(RECENT_ENTRIES, null), []);
});

test('the most recently touched activity comes first', () => {
  const codes = recentEntries(RECENT_ENTRIES, [
    used(100, '2026-10-01T10:00:00+00:00'),
    used(101, '2026-10-02T10:00:00+00:00'),
  ]).map((item) => item.entry.code);

  assert.deepEqual(codes, [101, 100]);
});

test('an activity used on several days counts once, at its latest use', () => {
  const codes = recentEntries(RECENT_ENTRIES, [
    used(100, '2026-10-01T10:00:00+00:00'),
    used(101, '2026-10-02T10:00:00+00:00'),
    used(100, '2026-10-03T10:00:00+00:00'),
  ]).map((item) => item.entry.code);

  assert.deepEqual(codes, [100, 101]);
});

test('a sub-activity stays the row the participant picked', () => {
  // The shortcut and the form it opens must both be "Travelling: cycle", not the
  // parent row that merely contains it.
  const [recent] = recentEntries(RECENT_ENTRIES, [
    { ...used(1021, '2026-10-02T10:00:00+00:00'), parent_activity_code: 102 },
  ]);

  assert.equal(recent.entry.code, 102);
  assert.deepEqual(recent.child, {
    code: 1021,
    name: 'Travelling: cycle',
    searchTerms: [],
    customInput: false,
    customInputQuestion: null,
  });
  assert.equal(recent.label, null);
});

test('two sub-activities of one parent are two shortcuts', () => {
  const { entries } = flattenCatalogue(sport);
  const recents = recentEntries(entries, [
    { ...used(1171, '2026-10-01T10:00:00+00:00'), parent_activity_code: 1166 },
    { ...used(1172, '2026-10-02T10:00:00+00:00'), parent_activity_code: 1166 },
  ]);

  assert.deepEqual(
    recents.map((item) => [item.entry.code, item.child && item.child.code]),
    [
      [1166, 1172],
      [1166, 1171],
    ]
  );
});

test('a parent and one of its sub-activities are two shortcuts', () => {
  const codes = recentEntries(RECENT_ENTRIES, [
    used(102, '2026-10-01T10:00:00+00:00'),
    { ...used(1021, '2026-10-02T10:00:00+00:00'), parent_activity_code: 102 },
  ]).map((item) => item.child && item.child.code);

  assert.deepEqual(codes, [1021, null]);
});

test('a sub-activity dropped from the config falls back to its parent', () => {
  // The parent still exists, so the shortcut keeps working - one level up,
  // instead of offering a row that opens nothing.
  const [recent] = recentEntries(RECENT_ENTRIES, [
    { ...used(9999, '2026-10-02T10:00:00+00:00'), parent_activity_code: 102 },
  ]);

  assert.equal(recent.entry.code, 102);
  assert.equal(recent.child, null);
});

test('the list is capped', () => {
  const entries = [1, 2, 3, 4, 5].map(entry);
  const activities = entries.map((item, index) =>
    used(item.code, `2026-10-0${index + 1}T10:00:00+00:00`)
  );

  assert.deepEqual(
    recentEntries(entries, activities).map((item) => item.entry.code),
    [5, 4, 3, 2, 1]
  );
  assert.deepEqual(
    recentEntries(entries, activities, { limit: 2 }).map((item) => item.entry.code),
    [5, 4]
  );
  // A study can hide the row entirely by setting the number to 0.
  assert.deepEqual(recentEntries(entries, activities, { limit: 0 }), []);
});

test('codes no longer in the catalogue are skipped', () => {
  const codes = recentEntries(RECENT_ENTRIES, [
    used(4242, '2026-10-03T10:00:00+00:00'),
    used(100, '2026-10-01T10:00:00+00:00'),
  ]).map((item) => item.entry.code);

  assert.deepEqual(codes, [100]);
});

test('a custom input is a shortcut per typed text, not per code', () => {
  // The fixture's code 200 is "Paid work" with is_custom_input: true. The
  // participant's own words are the activity, so two texts are two shortcuts.
  const recents = recentEntries(RECENT_ENTRIES, [
    custom(200, 'Paid work: Programming', '2026-10-01T10:00:00+00:00'),
    custom(200, 'Paid work: Email', '2026-10-03T10:00:00+00:00'),
    used(100, '2026-10-02T10:00:00+00:00'),
  ]);

  assert.deepEqual(
    recents.map((item) => [item.entry.code, item.label, item.prefillText]),
    [
      [200, 'Email', 'Email'],
      [100, null, null],
      [200, 'Programming', 'Programming'],
    ]
  );
});

test('a custom sub-activity is a shortcut per typed text, like a custom entry', () => {
  // The sub-activity asks for the participant's words, so its stored name is
  // prefixed with its *own* name. The shortcut must remember the text (or the
  // form opens with an empty field) and be titled by it.
  const recents = recentEntries(SPORT_ENTRIES, [
    {
      activity_code: 1173,
      parent_activity_code: 1166,
      activity_name: 'Sport in Innenräumen (z.B. Schwimmen, Kurse): Yoga',
      created_at: '2026-10-01T10:00:00+00:00',
      updated_at: '2026-10-01T10:00:00+00:00',
    },
    {
      activity_code: 1173,
      parent_activity_code: 1166,
      activity_name: 'Sport in Innenräumen (z.B. Schwimmen, Kurse): Klettern',
      created_at: '2026-10-02T10:00:00+00:00',
      updated_at: '2026-10-02T10:00:00+00:00',
    },
  ]);

  assert.deepEqual(
    recents.map((item) => [item.entry.code, item.child && item.child.code, item.label, item.prefillText]),
    [
      [1166, 1173, 'Klettern', 'Klettern'],
      [1166, 1173, 'Yoga', 'Yoga'],
    ]
  );
});

test('a plain sub-activity of the same parent is not given custom text', () => {
  // The prefix rule is per row: "Joggen: Draußen alleine" is a plain row even
  // though it shares its parent with a custom one.
  const recents = recentEntries(SPORT_ENTRIES, [
    {
      activity_code: 1171,
      parent_activity_code: 1166,
      activity_name: 'Joggen: Draußen alleine',
      created_at: '2026-10-01T10:00:00+00:00',
      updated_at: '2026-10-01T10:00:00+00:00',
    },
  ]);

  assert.equal(recents[0].label, null);
  assert.equal(recents[0].prefillText, null);
});

test('the same custom text used on several days counts once', () => {
  const recents = recentEntries(RECENT_ENTRIES, [
    custom(200, 'Paid work: Programming', '2026-10-01T10:00:00+00:00'),
    custom(200, 'Paid work: Programming', '2026-10-04T10:00:00+00:00'),
  ]);

  assert.equal(recents.length, 1);
  assert.equal(recents[0].label, 'Programming');
});

test('a custom shortcut without readable text falls back to the entry name', () => {
  // An older row, or one written by a client that did not compose the name.
  const recents = recentEntries(RECENT_ENTRIES, [
    { activity_code: 200, activity_name: '', created_at: '2026-10-01T10:00:00+00:00' },
  ]);

  assert.deepEqual(recents, [
    {
      entry: RECENT_ENTRIES.find((item) => item.code === 200),
      child: null,
      label: null,
      prefillText: null,
    },
  ]);
});

test('order follows the instant, not the string', () => {
  // 09:00+02:00 is 07:00Z, so it is *older* than 08:00Z even though its string
  // sorts later.
  const codes = recentEntries(RECENT_ENTRIES, [
    used(100, '2026-10-01T09:00:00+02:00'),
    used(101, '2026-10-01T08:00:00+00:00'),
  ]).map((item) => item.entry.code);

  assert.deepEqual(codes, [101, 100]);
});

test('the creation time is the fallback when nothing was edited', () => {
  const codes = recentEntries(RECENT_ENTRIES, [
    { activity_code: 100, created_at: '2026-10-01T10:00:00+00:00' },
    { activity_code: 101, created_at: '2026-10-02T10:00:00+00:00' },
  ]).map((item) => item.entry.code);

  assert.deepEqual(codes, [101, 100]);
});

// ── Sub-activities are searchable (D30) ────────────────────────────────────
// A child is not a row of the catalogue, but it is the row the participant ends
// up reporting, so it has to be findable by its own name.

const sport = {
  general: { version: '1' },
  timeline: {
    primary: {
      categories: [
        {
          name: 'Sport',
          activities: [
            {
              code: 1166,
              name: 'Sport & Bewegung (Außer Haus)',
              childItems: [
                { code: 1171, name: 'Joggen: Draußen alleine' },
                { code: 1172, name: 'Joggen: Draußen mit anderen' },
                { code: 1168, name: 'Gehen: Draußen alleine' },
                {
                  code: 1173,
                  name: 'Sport in Innenräumen (z.B. Schwimmen, Kurse)',
                  is_custom_input: true,
                },
              ],
            },
            { code: 1167, name: 'Sport & Bewegung (Zuhause)' },
          ],
        },
      ],
    },
  },
};

const { entries: SPORT_ENTRIES } = flattenCatalogue(sport);

/** @param {import('../../src/js/ui/activitySearch.js').SearchHit[]} hits */
const labels = (hits) => hits.map((hit) => (hit.child ? hit.child.name : hit.entry.name));

test('a sub-activity is found by its own name', () => {
  const hits = searchHits(SPORT_ENTRIES, 'joggen');

  assert.deepEqual(labels(hits), ['Joggen: Draußen alleine', 'Joggen: Draußen mit anderen']);
  assert.deepEqual(
    hits.map((hit) => [hit.entry.code, hit.child && hit.child.code]),
    [
      [1166, 1171],
      [1166, 1172],
    ]
  );
});

test('a matching sub-activity replaces its parent row', () => {
  const hits = searchHits(SPORT_ENTRIES, 'joggen');

  // The parent name does not even contain the query; showing it on its own
  // would leave the participant guessing which sub-activity matched.
  assert.equal(hits.filter((hit) => hit.child === null).length, 0);
});

test('a parent whose own name matches is still one row with options', () => {
  const hits = searchHits(SPORT_ENTRIES, 'zuhause');

  assert.deepEqual(labels(hits), ['Sport & Bewegung (Zuhause)']);
  assert.equal(hits[0].child, null);
});

test('searching a parent name that also appears in children lists only the children', () => {
  // "draussen" occurs in all three child names, not in the parent names.
  assert.deepEqual(labels(searchHits(SPORT_ENTRIES, 'draussen')), [
    'Gehen: Draußen alleine',
    'Joggen: Draußen alleine',
    'Joggen: Draußen mit anderen',
  ]);
});

test('child matches are ranked like any other match', () => {
  const drinks = {
    general: { version: '1' },
    timeline: {
      primary: {
        categories: [
          {
            name: 'Getränke',
            activities: [
              { code: 1, name: 'Kaffee kochen' },
              { code: 2, name: 'Getränk', childItems: [{ code: 21, name: 'Eiskaffee' }] },
            ],
          },
        ],
      },
    },
  };
  const { entries } = flattenCatalogue(drinks);

  // "Kaffee" starts the parent name but sits inside "Eiskaffee": the word-start
  // hit comes first even though it is a parent and the other one a child.
  assert.deepEqual(labels(searchHits(entries, 'kaffee')), ['Kaffee kochen', 'Eiskaffee']);
});

test('an entry with several matching children is filtered once', () => {
  const codes = filterEntries(SPORT_ENTRIES, 'joggen').map((entry) => entry.code);

  assert.deepEqual(codes, [1166]);
});

test('an empty query has no hits with children', () => {
  const hits = searchHits(SPORT_ENTRIES, '');

  assert.equal(hits.length, SPORT_ENTRIES.length);
  assert.ok(hits.every((hit) => hit.child === null));
});

const twoTimelines = {
  general: { version: '1' },
  timeline: {
    primary: {
      min_coverage: 600,
      max_overlap: 3,
      categories: [
        {
          name: 'Main',
          activities: [
            { code: 100, name: 'Sleeping' },
            { code: 101, name: 'Gaming' },
          ],
        },
      ],
    },
    secondary: {
      min_coverage: 0,
      max_overlap: 2,
      categories: [
        {
          name: 'In parallel',
          // Same real-world activity as primary's 101, but its own code: codes are
          // unique across timelines, the parser refuses anything else.
          activities: [{ code: 2101, name: 'Gaming' }],
        },
      ],
    },
  },
};

test('merging takes the study limits from the first timeline, never the last', () => {
  const { minCoverage, maxOverlap } = flattenCatalogue(twoTimelines);

  assert.equal(minCoverage, 600, 'the secondary timeline used to reset this to its 0');
  assert.equal(maxOverlap, 3);
});

test('merging adds the activities of both timelines and says where each came from', () => {
  const { entries, categories } = flattenCatalogue(twoTimelines);

  assert.deepEqual(
    entries.map((entry) => [entry.code, entry.timelineKey]),
    [
      [100, 'primary'],
      [101, 'primary'],
      [2101, 'secondary'],
    ]
  );
  assert.deepEqual(categories, ['Main', 'In parallel']);
});

test('a single selected timeline drops the other one entirely', () => {
  const { entries, categories, minCoverage, maxOverlap } = flattenCatalogue(twoTimelines, [
    'primary',
  ]);

  assert.deepEqual(
    entries.map((entry) => entry.code),
    [100, 101]
  );
  assert.deepEqual(categories, ['Main']);
  assert.equal(minCoverage, 600);
  assert.equal(maxOverlap, 3);
});

test('a frequency key resolves to the label the catalogue gives it', () => {
  const label = frequencyLabelLookup(config);

  assert.equal(label(102, 'often'), 'Often');
  // The form offers the entry's options for whichever of its rows is chosen,
  // so a sub-activity resolves through its parent too.
  assert.equal(label(1021, 'often'), 'Often');
  // An activity without options, an unknown key, and an unknown code all say
  // nothing rather than printing the raw key.
  assert.equal(label(100, 'often'), null);
  assert.equal(label(102, 'weekly'), null);
  assert.equal(label(999, 'often'), null);
});

test('a catalogue without timelines flattens to nothing instead of throwing', () => {
  assert.deepEqual(flattenCatalogue({ timeline: {} }, []), {
    entries: [],
    categories: [],
    minCoverage: null,
    maxOverlap: null,
  });
  assert.deepEqual(flattenCatalogue(null, ['primary']).entries, []);
});
