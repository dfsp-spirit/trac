// @ts-check
/**
 * The contact page (issue #193), opened from the menu.
 *
 * Not a link out and not a study text: the addresses come from the study
 * config (`study_contact_email`, `study_contact_note`) and the deployment
 * settings (`support_contact`), and the role descriptions are ours and live in
 * the locale files. A `mailto:` link is the point of the page - study Markdown
 * cannot produce one - so the address doubles as the visible text.
 */
import { contactPage } from '../domain/contact.js';
import { el, icon } from './dom.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */

const ROLE_KEYS = {
  study: { title: 'diary.contact.studyTitle', text: 'diary.contact.studyText' },
  support: { title: 'diary.contact.supportTitle', text: 'diary.contact.supportText' },
  shared: { title: 'diary.contact.sharedTitle', text: 'diary.contact.sharedText' },
};

/**
 * @param {{
 *   root: HTMLElement,
 *   t: Translator,
 *   getSession: () => any,
 * }} deps
 */
export function createContactDialog({ root, t, getSession }) {
  const dialog = el('dialog', 't-modal t-modal--centred t-contact');
  dialog.id = 'contact-dialog';

  const head = el('div', 't-modal__head');
  const title = el('h2');
  title.id = 'contact-title';
  const closeButton = el('button', 't-icon-btn');
  closeButton.type = 'button';
  closeButton.append(icon(['M6 6l12 12M18 6L6 18']));
  head.append(title, closeButton);

  const body = el('div', 't-modal__body');
  // The body scrolls on a phone: a scroll container a keyboard cannot reach is
  // not scrollable for everyone (WCAG 2.1.1).
  body.tabIndex = 0;
  const lead = el('p', 't-contact__lead');
  const sectionsHost = el('div', 't-contact__sections');
  const ccHint = el('p', 't-contact__cc');

  const foot = el('div', 't-modal__foot');
  const done = el('button', 't-btn t-btn--primary t-btn--block');
  done.type = 'button';
  foot.append(done);

  body.append(lead, sectionsHost, ccHint);
  dialog.append(head, body, foot);
  dialog.setAttribute('aria-labelledby', title.id);
  root.append(dialog);

  function close() {
    if (dialog.open) dialog.close();
  }

  closeButton.addEventListener('click', close);
  done.addEventListener('click', close);
  dialog.addEventListener('cancel', close);

  /**
   * @param {{ role: 'study' | 'support' | 'shared', contact: import('../domain/contact.js').Contact, note: string | null }} section
   * @returns {HTMLElement}
   */
  function renderSection(section) {
    const keys = ROLE_KEYS[section.role];
    const box = el('section', 't-contact__section');

    const heading = el('h3', null, t(keys.title));
    const description = el('p', 't-contact__description', t(keys.text));

    const line = el('p', 't-contact__address');
    const anchor = el('a');
    anchor.href = section.contact.href;
    anchor.textContent = section.contact.address;
    if (section.contact.kind === 'url') {
      // A helpdesk page is not the diary: open it beside the tab and say so.
      anchor.target = '_blank';
      anchor.rel = 'noopener';
      const hint = el('span', 't-vh', ` (${t('footer.opensInNewTab')})`);
      anchor.append(hint);
    }
    line.append(anchor);

    box.append(heading, description, line);

    if (section.note) {
      // Study-authored plain text, line breaks preserved (see the locale and
      // `study_texts.py`): textContent, never HTML.
      box.append(el('p', 't-contact__note', section.note));
    }
    return box;
  }

  function render() {
    const page = contactPage(getSession());
    title.textContent = t('diary.contact.title');
    closeButton.setAttribute('aria-label', t('diary.shell.close'));
    lead.textContent = t('diary.contact.lead');
    sectionsHost.replaceChildren(...page.sections.map(renderSection));
    ccHint.textContent = t('diary.contact.ccHint');
    ccHint.hidden = !page.showCcHint;
    done.textContent = t('diary.contact.close');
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
