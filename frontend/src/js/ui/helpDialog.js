// @ts-check
/**
 * The app's own help, opened from the menu and from the topbar on desktop.
 *
 * This is not the study's instructions (ui/instructionsDialog.js): nothing here
 * comes from the study, so the text is ours and lives in the locale files. It
 * explains the diary page only - adding and editing entries, reading the day
 * overview, and submitting - in four short steps, with one annotated picture of
 * the layout. Studies differ in their rules, so the text says what studies
 * *usually* ask for and leaves the numbers to the app.
 *
 * The picture follows the layout: the desktop screenshot above 1200px, the phone
 * screenshot below it, and each ships per language because the interface in it
 * is translated too.
 */
import { el, icon } from './dom.js';

/** Layouts and languages the screenshots exist in. */
const LANGUAGES = new Set(['de', 'en', 'sv']);

const IMAGE_BASE = new URL('../../assets/help/', import.meta.url).href;

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {string} language
 * @param {'desktop' | 'mobile'} layout
 * @returns {string}
 */
function imageUrl(language, layout) {
  const lang = LANGUAGES.has(language) ? language : 'en';
  return `${IMAGE_BASE}diary-${layout}-${lang}.webp`;
}

const STEPS = [
  ['diary.help.steps.addTitle', 'diary.help.steps.addText'],
  ['diary.help.steps.editTitle', 'diary.help.steps.editText'],
  ['diary.help.steps.daysTitle', 'diary.help.steps.daysText'],
  ['diary.help.steps.submitTitle', 'diary.help.steps.submitText'],
];

/**
 * @param {{
 *   root: HTMLElement,
 *   t: Translator,
 *   getLanguage: () => string,
 * }} deps
 */
export function createHelpDialog({ root, t, getLanguage }) {
  const dialog = el('dialog', 't-modal t-modal--centred t-help');
  dialog.id = 'help-dialog';

  const head = el('div', 't-modal__head');
  const title = el('h2');
  title.id = 'help-title';
  const closeButton = el('button', 't-icon-btn');
  closeButton.type = 'button';
  closeButton.append(icon(['M6 6l12 12M18 6L6 18']));
  head.append(title, closeButton);

  const body = el('div', 't-modal__body');
  // The body scrolls on a phone: a scroll container a keyboard cannot reach is
  // not scrollable for everyone (WCAG 2.1.1).
  body.tabIndex = 0;

  const lead = el('p', 't-help__lead');
  const layout = el('p', 't-help__layout');
  const layoutDesktop = el('span', 't-help__only-desktop');
  const layoutMobile = el('span', 't-help__only-mobile');
  layout.append(layoutMobile, layoutDesktop);

  const figure = el('figure', 't-help__figure');
  const picture = el('picture');
  const desktopSource = el('source');
  desktopSource.media = '(min-width: 1200px)';
  const shot = el('img');
  shot.loading = 'lazy';
  shot.decoding = 'async';
  picture.append(desktopSource, shot);
  figure.append(picture);

  const steps = el('ol', 't-help__steps');
  /** @type {Array<{ heading: HTMLElement, text: HTMLElement }>} */
  const stepNodes = [];
  for (let index = 0; index < STEPS.length; index += 1) {
    const item = el('li');
    const box = el('div');
    const heading = el('h3');
    const text = el('p');
    box.append(heading, text);
    item.append(box);
    steps.append(item);
    stepNodes.push({ heading, text });
  }

  const note = el('p', 't-help__note');

  const foot = el('div', 't-modal__foot');
  const done = el('button', 't-btn t-btn--primary t-btn--block');
  done.type = 'button';
  foot.append(done);

  body.append(lead, layout, steps, figure, note);
  dialog.append(head, body, foot);
  dialog.setAttribute('aria-labelledby', title.id);
  root.append(dialog);

  function close() {
    if (dialog.open) dialog.close();
  }

  closeButton.addEventListener('click', close);
  done.addEventListener('click', close);
  dialog.addEventListener('cancel', close);

  function render() {
    const language = getLanguage();
    title.textContent = t('diary.help.title');
    closeButton.setAttribute('aria-label', t('diary.shell.close'));
    lead.textContent = t('diary.help.lead');
    layoutDesktop.textContent = t('diary.help.layoutDesktop');
    layoutMobile.textContent = t('diary.help.layoutMobile');
    desktopSource.srcset = imageUrl(language, 'desktop');
    shot.src = imageUrl(language, 'mobile');
    shot.alt = t('diary.help.imageAlt');
    for (const [index, { heading, text }] of stepNodes.entries()) {
      heading.textContent = t(STEPS[index][0]);
      text.textContent = t(STEPS[index][1]);
    }
    note.textContent = t('diary.help.note');
    done.textContent = t('diary.help.close');
  }

  return {
    open() {
      render();
      body.scrollTop = 0;
      if (!dialog.open) dialog.showModal();
    },
    close,
    isOpen: () => dialog.open,
    destroy() {
      dialog.remove();
    },
  };
}
