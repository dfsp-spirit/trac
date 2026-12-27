// @ts-check
/**
 * The app's own help, opened from the menu and from the topbar on desktop.
 *
 * This is not the study's instructions (ui/instructionsDialog.js): nothing here
 * comes from the study, so the text is ours and lives in the locale files. It
 * explains the diary page only - adding and editing entries, reading the day
 * overview, and submitting - in four short steps, with one annotated picture of
 * the layout. Step 1 carries one extra sentence for parallel activities, phrased
 * with the study's permission as a condition because the dialog never asks the
 * payload. Studies differ in their rules, so the text says what studies
 * *usually* ask for and leaves the numbers to the app.
 *
 * The picture follows the layout: the desktop screenshot above 1200px, the phone
 * screenshot below it, and each ships per language because the interface in it
 * is translated too. The FAQ list and the search box live in ui/helpFaq.js; the
 * search covers the four steps and the FAQ in the current interface language.
 */
import { config } from '../config.js';
import { hasContact } from '../domain/contact.js';
import { helpSkipTextKey } from '../domain/help.js';
import { el, icon } from './dom.js';
import { createHelpFaq } from './helpFaq.js';

/** Layouts and languages the screenshots exist in. */
const LANGUAGES = new Set(['de', 'en', 'sv']);

/**
 * Where the screenshots live, from the one module that knows where the app sits.
 *
 * A deployment `config.js` written before this key existed leaves it undefined.
 * Dereferencing that here would throw while the module is evaluated, and because
 * `main.js` imports this file, one missing deployment key would blank the whole
 * app. The help text is still worth showing without its picture, so the figure is
 * dropped instead.
 */
const IMAGE_BASE =
  typeof config.assetsUrl === 'string' && config.assetsUrl
    ? `${config.assetsUrl.replace(/\/$/, '')}/help/`
    : null;

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

/**
 * @param {string} language
 * @param {'desktop' | 'mobile'} layout
 * @returns {string | null}
 */
function imageUrl(language, layout) {
  if (!IMAGE_BASE) return null;
  const lang = LANGUAGES.has(language) ? language : 'en';
  return `${IMAGE_BASE}diary-${layout}-${lang}.webp`;
}

const STEPS = [
  {
    title: 'diary.help.steps.addTitle',
    text: 'diary.help.steps.addText',
    textMobile: 'diary.help.steps.addTextMobile',
    // Whether a study records overlaps is a study rule, so the sentence states
    // the condition instead of the dialog asking the payload.
    extra: 'diary.help.steps.addParallel',
  },
  { title: 'diary.help.steps.editTitle', text: 'diary.help.steps.editText' },
  { title: 'diary.help.steps.daysTitle', text: 'diary.help.steps.daysText' },
  { title: 'diary.help.steps.submitTitle', text: 'diary.help.steps.submitText', sub: 'skip' },
];

/**
 * @param {{
 *   root: HTMLElement,
 *   t: Translator,
 *   getLanguage: () => string,
 *   getSession?: () => any,
 *   signals?: { track: (name: string, props?: Record<string, any>) => void, enabled?: boolean },
 * }} deps `getSession` makes the skip sentence follow the study's skip
 *   settings instead of advertising a route the participant does not have.
 *   `signals` receives the unlinked `help.searched` event when collection is on.
 */
export function createHelpDialog({
  root,
  t,
  getLanguage,
  getSession = () => null,
  signals,
}) {
  if (IMAGE_BASE === null) {
    console.warn(
      '[help] config.assetsUrl is missing from the deployment config.js; the help dialog is shown without screenshots.'
    );
  }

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
  // The layout sentence is for the wide screen; a phone gets the button's name
  // in step 1 instead, which is shorter and more useful than a description of
  // columns it does not have.
  const layout = el('p', 't-help__layout');
  const layoutDesktop = el('span', 't-help__only-desktop');
  layout.append(layoutDesktop);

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
  /** @type {Array<{ heading: HTMLElement, text: HTMLElement, textMobile: HTMLElement | null, extra: HTMLElement | null, skip: HTMLElement | null }>} */
  const stepNodes = [];
  for (let index = 0; index < STEPS.length; index += 1) {
    const step = STEPS[index];
    const item = el('li');
    const box = el('div');
    const heading = el('h3');
    const text = el('p');
    /** @type {HTMLElement} */
    let main = text;
    /** @type {HTMLElement | null} */
    let textMobile = null;
    if (step.textMobile) {
      main = el('span', 't-help__only-desktop');
      textMobile = el('span', 't-help__only-mobile');
      text.append(main, textMobile);
    }
    // A second, shorter line under the step (the parallel tip): kept out of the
    // step's main paragraph so the desktop/mobile wording stays one sentence.
    const extra = step.extra ? el('p', 't-help__parallel') : null;
    // The skip sentence is study-dependent: filled in render(), hidden when the
    // study does not allow skipping.
    const skip = step.sub === 'skip' ? el('p', 't-help__skip') : null;
    box.append(heading, text);
    if (extra) box.append(extra);
    if (skip) box.append(skip);
    item.append(box);
    steps.append(item);
    stepNodes.push({ heading, text: main, textMobile, extra, skip });
  }

  const note = el('p', 't-help__note');
  const browser = el('p', 't-help__browser');
  const contact = el('p', 't-help__contact');

  /** @type {import('../domain/helpSearch.js').HelpTopic[]} */
  let stepTopics = [];
  const defaultContent = el('div', 't-help__default');
  const faq = createHelpFaq({
    t,
    getStepTopics: () => stepTopics,
    onSearchChange: (searching) => {
      defaultContent.hidden = searching;
    },
    signals,
  });

  const foot = el('div', 't-modal__foot');
  const done = el('button', 't-btn t-btn--primary t-btn--block');
  done.type = 'button';
  foot.append(done);

  defaultContent.append(lead, layout, steps, figure, note, browser, faq.faqSection, contact);
  body.append(faq.searchField, defaultContent, faq.resultsSection);
  dialog.append(head, body, foot);
  dialog.setAttribute('aria-labelledby', title.id);
  root.append(dialog);

  function close() {
    if (dialog.open) dialog.close();
  }

  closeButton.addEventListener('click', close);
  done.addEventListener('click', close);
  dialog.addEventListener('cancel', (event) => {
    // Escape clears a search first; with no query it closes the dialog.
    if (faq.active()) {
      event.preventDefault();
      faq.clear();
    } else {
      close();
    }
  });
  dialog.addEventListener('close', () => faq.commit());

  function render() {
    const language = getLanguage();
    title.textContent = t('diary.help.title');
    closeButton.setAttribute('aria-label', t('diary.shell.close'));
    lead.textContent = t('diary.help.lead');
    layoutDesktop.textContent = t('diary.help.layoutDesktop');
    const desktopUrl = imageUrl(language, 'desktop');
    const mobileUrl = imageUrl(language, 'mobile');
    if (desktopUrl) desktopSource.srcset = desktopUrl;
    else desktopSource.removeAttribute('srcset');
    if (mobileUrl) shot.src = mobileUrl;
    else shot.removeAttribute('src');
    shot.alt = t('diary.help.imageAlt');
    figure.hidden = mobileUrl === null;
    const session = getSession();
    const skipKey = helpSkipTextKey(session);
    const showContact = hasContact(session);
    for (const [index, { heading, text, textMobile, extra, skip }] of stepNodes.entries()) {
      const step = STEPS[index];
      heading.textContent = t(step.title);
      text.textContent = t(step.text);
      if (textMobile && step.textMobile) textMobile.textContent = t(step.textMobile);
      if (extra && step.extra) extra.textContent = t(step.extra);
      if (skip) {
        skip.hidden = skipKey === null;
        if (skipKey) skip.textContent = t(skipKey);
      }
    }
    note.textContent = t('diary.help.note');
    browser.textContent = t('diary.help.browser');
    contact.hidden = !showContact;
    contact.textContent = showContact ? t('diary.help.contact') : '';
    done.textContent = t('diary.help.close');
    stepTopics = STEPS.map((step, index) => ({
      id: `help-step-${index}`,
      source: /** @type {'step'} */ ('step'),
      title: t(step.title),
      text: t(step.text),
      textMobile: step.textMobile ? t(step.textMobile) : null,
      keywords: [
        step.extra ? t(step.extra) : '',
        step.sub === 'skip' && skipKey ? t(skipKey) : '',
      ]
        .filter(Boolean)
        .join(' '),
    }));
  }

  return {
    open() {
      render();
      faq.reset();
      body.scrollTop = 0;
      if (!dialog.open) dialog.showModal();
    },
    close,
    isOpen: () => dialog.open,
    destroy() {
      faq.destroy();
      dialog.remove();
    },
  };
}
