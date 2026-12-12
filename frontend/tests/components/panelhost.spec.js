/**
 * `ui/panelHost.js` on a fixture page (D33 rule 8): the host has to hand out a
 * panel even after something else has filled the slot.
 *
 * A submitted diary replaces the desktop column's markup with a note
 * (`ui/panelController.js`). In a proxy study the next child's questionnaire is
 * editable again, and the host must then clone the template back instead of
 * treating the note as a mounted panel - otherwise the editor never returns.
 */
import { test, expect } from '@playwright/test';

test('a note in the slot does not stop the panel from mounting again', async ({ page }) => {
  await page.goto('panelhost.html');

  const state = await page.evaluate(() => {
    const hostPanel = window.__hostPanel;
    const section = document.getElementById('panel-host');
    if (!(section instanceof HTMLElement)) throw new Error('no section');

    hostPanel();
    const firstMount = section.querySelectorAll('[data-slot="content"]').length;

    // What panelController does for a submitted diary.
    const note = document.createElement('p');
    note.className = 't-hint';
    note.textContent = 'Submitted. The diary can be read, not changed.';
    section.replaceChildren(note);

    // The next child's diary is editable: rebuild the panel in the same slot.
    hostPanel();
    return {
      firstMount,
      title: section.querySelectorAll('[data-slot="title"]').length,
      content: section.querySelectorAll('[data-slot="content"]').length,
      note: section.querySelectorAll('.t-hint').length,
    };
  });

  expect(state.firstMount).toBe(1);
  expect(state.title).toBe(1);
  expect(state.content).toBe(1);
  expect(state.note).toBe(0);
});
