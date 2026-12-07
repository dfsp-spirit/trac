// @ts-check
/**
 * Painting the selection onto a timeline that knows nothing about it.
 *
 * `ui/timeline.js` renders from the diary, so the transient selection is laid
 * over the blocks after every rebuild: the pressed state of each block, its
 * ring, and the per-day control in the day heading. The control is a button, not
 * only a count, because "this whole day" is the most common multi-select there
 * is and the heading is where a participant looks for it.
 */

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {HTMLElement} host The timeline host (`daysHost`).
 * @param {{
 *   selected: Set<string>,
 *   active: boolean,
 *   t: Translator,
 *   onSelectDay: (uuids: string[]) => void,
 * }} view
 */
export function paintSelection(host, { selected, active, t, onSelectDay }) {
  for (const button of host.querySelectorAll('.t-event__btn')) {
    if (!(button instanceof HTMLElement)) continue;
    const uuid = button.dataset.uuid || '';
    const isSelected = selected.has(uuid);
    button.closest('.t-event')?.classList.toggle('t-event--selected', active && isSelected);
    if (active) button.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
    else button.removeAttribute('aria-pressed');
  }

  for (const section of host.querySelectorAll('.t-timeline-day')) {
    if (!(section instanceof HTMLElement)) continue;
    const head = section.querySelector('.t-timeline-day__head');
    if (!(head instanceof HTMLElement)) continue;
    const buttons = [...section.querySelectorAll('.t-event__btn')].filter(
      (button) => button instanceof HTMLElement
    );
    let control = head.querySelector('.t-timeline-day__selected');

    if (!active || !buttons.length) {
      control?.remove();
      continue;
    }

    const count = buttons.filter((button) => selected.has(button.dataset.uuid || '')).length;
    const total = buttons.length;
    if (!(control instanceof HTMLElement) || control.tagName !== 'BUTTON') {
      control?.remove();
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 't-timeline-day__selected';
      button.dataset.selectDay = section.dataset.dayIndex || '';
      // Read the day's blocks at click time, not when the button was made: a
      // rebuilt timeline replaces them, and a range of stale uuids would select
      // rows the participant no longer sees.
      button.addEventListener('click', () => {
        const day = button.closest('.t-timeline-day');
        const uuids = day
          ? [...day.querySelectorAll('.t-event__btn')].map(
              (node) => /** @type {HTMLElement} */ (node).dataset.uuid || ''
            )
          : [];
        onSelectDay(uuids);
      });
      const copyButton = head.querySelector('.t-timeline-day__copy');
      head.insertBefore(button, copyButton);
      control = button;
    }

    const progress = `${count}/${total}`;
    control.textContent = progress;
    control.setAttribute('aria-pressed', count === total && count > 0 ? 'true' : 'false');
    control.classList.toggle('is-complete', count === total && count > 0);
    const dayName = section.querySelector('.t-timeline-day__title')?.textContent || '';
    // WCAG 2.5.3 (label in name): the counter is the button's visible text, so
    // the accessible name has to repeat it. Without it a screen reader user
    // never learns how much of the day is picked, and voice control cannot say
    // "2/3" to reach the button.
    control.setAttribute(
      'aria-label',
      count === total && count > 0
        ? t('diary.selection.dayClear', { day: dayName, progress })
        : t('diary.selection.dayAll', { day: dayName, count: total, progress })
    );
  }
}
