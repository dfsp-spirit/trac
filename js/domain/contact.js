// @ts-check
/**
 * The app-rendered contact page (issue #193).
 *
 * Two contacts with two owners: the study team (per study, from the study
 * config) and the deployment's technical support (from the server settings).
 * Both are optional. A study with neither gets no menu entry, and a page with
 * only one contact drops the "write to both" hint instead of pointing at a
 * section that is not there.
 */

/**
 * @typedef {{ kind: 'email' | 'url', address: string, href: string }} Contact
 * @typedef {'study' | 'support' | 'shared'} ContactRole
 * @typedef {{
 *   sections: Array<{ role: ContactRole, contact: Contact, note: string | null }>,
 *   showCcHint: boolean,
 * }} ContactPage
 */

const URL_RE = /^https?:\/\//i;
// Mirrors the backend validation loosely: the server rejects a bad value, this
// only keeps a malformed payload from becoming a `mailto:` the browser cannot
// open.
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/**
 * @param {unknown} value
 * @returns {string}
 */
function trimmed(value) {
  return typeof value === 'string' ? value.trim() : '';
}

/**
 * @param {unknown} value
 * @returns {Contact | null}
 */
function emailContact(value) {
  const address = trimmed(value);
  if (!address || !EMAIL_RE.test(address)) return null;
  return { kind: 'email', address, href: `mailto:${address}` };
}

/**
 * The deployment's technical support contact may be an email address or an
 * http(s) URL (a central helpdesk often uses a ticket page).
 *
 * @param {unknown} value
 * @returns {Contact | null}
 */
function supportContact(value) {
  const address = trimmed(value);
  if (!address) return null;
  if (URL_RE.test(address)) return { kind: 'url', address, href: address };
  return emailContact(address);
}

/**
 * @param {any} session The study-config payload.
 * @returns {ContactPage}
 */
export function contactPage(session) {
  const study = emailContact(session?.study_contact_email);
  const support = supportContact(session?.support_contact);
  if (!study && !support) return { sections: [], showCcHint: false };

  const note = trimmed(session?.study_contact_note) || null;

  // The same address for both roles happens whenever the researcher also runs
  // the app. Two headings pointing at one inbox reads like a mistake.
  if (
    study &&
    support &&
    study.address.toLowerCase() === support.address.toLowerCase()
  ) {
    return {
      sections: [{ role: 'shared', contact: study, note }],
      showCcHint: false,
    };
  }

  /** @type {ContactPage['sections']} */
  const sections = [];
  if (study) sections.push({ role: 'study', contact: study, note });
  if (support) sections.push({ role: 'support', contact: support, note: null });
  return { sections, showCcHint: sections.length === 2 };
}

/**
 * Whether the menu entry is worth showing: an entry that opens an empty dialog
 * is worse than no entry (D28).
 *
 * @param {any} session
 * @returns {boolean}
 */
export function hasContact(session) {
  return contactPage(session).sections.length > 0;
}
