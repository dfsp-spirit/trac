// @ts-check
/**
 * The continuous day timeline (D3, D5, D6).
 *
 * Renders every day of the study one after another; positions come from
 * CSS custom properties, so there is no layout script (the design-system rule).
 * The data decisions - which segment belongs to which day, lanes, gaps - are all
 * in domain/geometry.js; this file only turns them into elements.
 */
import { dayLabel, layoutForDay } from '../domain/diary.js';
import { ownCounts } from '../domain/dayCopy.js';
import { formatClock } from '../domain/time.js';
import { renderEvent, renderGap } from './timelineItems.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string | null} [className]
 * @param {string | null} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/**
 * @param {string} dayName
 * @returns {string}
 */
function dayAnchor(dayName) {
  return `day-${dayName}`;
}

/**
 * @param {import('../domain/diary.js').ApiDiary} diary
 * @param {import('../domain/diary.js').ApiDiary['days'][number]} day
 * @param {Set<number>} copyable Days that own at least one entry.
 * @param {Translator} t
 * @param {string} language
 * @param {((code: number | string, key: string) => string | null) | undefined} frequencyLabel
 * @param {Set<string>} parallelIds Activities that can take a sibling.
 * @param {boolean} showParallelHint Whether to explain the chip on hover.
 * @param {boolean} showNudgeHint Whether to explain the arrow keys on hover.
 * @param {boolean} showResizeGrips Whether blocks carry draggable edge handles.
 * @returns {HTMLElement}
 */
function renderDay(diary, day, copyable, t, language, frequencyLabel, parallelIds, showParallelHint, showNudgeHint, showResizeGrips) {
  const dayStart = diary.study.day_start_minutes || 0;
  const layout = layoutForDay(diary, day.index);
  const byUuid = new Map(diary.activities.map((activity) => [activity.client_uuid, activity]));

  const section = el('section', 't-timeline-day');
  section.id = dayAnchor(day.name);
  section.dataset.dayIndex = String(day.index);

  const label = dayLabel(day, language);
  const head = el('div', 't-timeline-day__head');
  const heading = el('h2', 't-timeline-day__title');
  heading.id = `h-${day.name}`;
  heading.textContent = label;
  head.append(heading);
  // Copying is offered per day, next to the day's name: that is the moment the
  // thought occurs ("this day looks like Tuesday"). A day with nothing of its own
  // cannot be a source, so its button stays visible but inert - a button that
  // appears out of nowhere is worse than one that explains itself.
  if (!diary.study.submitted_at) {
    const copy = el('button', 't-btn t-btn--ghost t-btn--sm t-timeline-day__copy', t('diary.copy.thisDay'));
    copy.type = 'button';
    copy.dataset.copyDay = String(day.index);
    if (!copyable.has(day.index)) {
      // Inert, but never silent: the reason is the button's description, and a
      // tap explains it (a `title` reaches neither phones nor keyboard focus).
      copy.setAttribute('aria-disabled', 'true');
      const reason = el('span', 't-vh', t('diary.copy.nothingToCopy'));
      reason.id = `copy-reason-${day.name}`;
      copy.setAttribute('aria-describedby', reason.id);
      head.append(reason);
    }
    head.append(copy);
  }
  section.setAttribute('aria-labelledby', heading.id);

  const grid = el('div', 't-timeline-grid');
  const hours = el('ol', 't-timeline-hours');
  hours.setAttribute('aria-hidden', 'true');
  for (let hour = 0; hour < 24; hour += 1) {
    const item = el('li');
    // The axis names the wall clock: the first row is the day's first minute,
    // which is only 00:00 for a study whose day starts at midnight. A fixed
    // 00:00..23:00 list labelled a 04:00 study's entries with times four hours
    // away from the row they sat next to.
    const time = el('time', null, formatClock(hour * 60, dayStart));
    item.append(time);
    hours.append(item);
  }

  const track = el('ol', 't-timeline-track');
  track.setAttribute('aria-label', t('diary.timeline.dayActivities', { day: label }));

  /** @type {Array<[number, HTMLElement]>} */
  const items = [];
  for (const segment of layout.segments) {
    const activity = byUuid.get(segment.record.id);
    if (!activity) continue;
    items.push([
      segment.start,
      renderEvent(
        activity,
        segment,
        dayStart,
        t,
        frequencyLabel,
        parallelIds.has(activity.client_uuid),
        showParallelHint,
        showNudgeHint,
        showResizeGrips
      ),
    ]);
  }
  if (!diary.study.submitted_at) {
    for (const gap of layout.gaps) {
      items.push([gap.start, renderGap(gap.start, gap.end, day.index, dayStart, t)]);
    }
  }
  items.sort((a, b) => a[0] - b[0]);
  for (const [, node] of items) track.append(node);

  grid.append(hours, track);
  section.append(head, grid);
  return section;
}

/**
 * Render every day into `host` and return the sections for the scroll spy.
 *
 * @param {HTMLElement} host
 * @param {{
 *   diary: import('../domain/diary.js').ApiDiary,
 *   language: string,
 *   t: Translator,
 *   frequencyLabel?: (code: number | string, key: string) => string | null,
 *   parallelIds?: Set<string>,
 *   showParallelHint?: boolean,
 *   showNudgeHint?: boolean,
 *   showResizeGrips?: boolean,
 * }} view `frequencyLabel` turns a stored key into the words of the study
 *   language; without it an entry shows its times only. `parallelIds` are the
 *   activities that could take a sibling (`domain/parallel.js`); the chips are
 *   rendered for them and hidden below 1200px, so a phone never sees them.
 *   `showParallelHint` adds the hover explanation until the diary has used the
 *   action once; `showNudgeHint` adds the arrow-key line to the same box.
 *   `showResizeGrips` adds the optional drag handles; the gesture itself is
 *   `ui/dragResize.js`.
 * @returns {HTMLElement[]}
 */
export function renderTimeline(host, { diary, language, t, frequencyLabel, parallelIds = new Set(), showParallelHint = false, showNudgeHint = false, showResizeGrips = false }) {
  const fragment = document.createDocumentFragment();
  const copyable = new Set(ownCounts(diary).keys());
  for (const day of diary.days) {
    fragment.append(
      renderDay(diary, day, copyable, t, language, frequencyLabel, parallelIds, showParallelHint, showNudgeHint, showResizeGrips)
    );
  }
  host.replaceChildren(fragment);
  return Array.from(host.querySelectorAll('.t-timeline-day'));
}

/**
 * The day-relative minute at the top of the viewport, snapped to the step. This
 * is what the "add activity" action prefills with, so the dialog opens where the
 * participant is looking.
 *
 * @param {HTMLElement | undefined} section
 * @param {HTMLElement} appRoot
 * @param {number} step
 * @returns {number}
 */
export function minutesAtViewportTop(section, appRoot, step) {
  const track = section?.querySelector('.t-timeline-track');
  if (!track) return 8 * 60;
  const hourPx = parseFloat(getComputedStyle(appRoot).getPropertyValue('--hour-row')) || 64;
  const offset = Math.max(0, -track.getBoundingClientRect().top);
  const minutes = (offset / hourPx) * 60;
  return Math.min(1440 - step, Math.floor(minutes / step) * step);
}

/**
 * Scroll a day's heading into view, under the sticky top bar.
 *
 * @param {HTMLElement[]} sections
 * @param {string} dayName
 * @returns {boolean}
 */
export function scrollToDay(sections, dayName) {
  const target = sections.find((section) => section.id === dayAnchor(dayName));
  if (!target) return false;
  target.scrollIntoView({ behavior: 'smooth', block: 'start' });
  return true;
}
