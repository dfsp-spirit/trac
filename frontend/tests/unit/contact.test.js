import { test } from 'node:test';
import assert from 'node:assert/strict';
import { contactPage, hasContact } from '../../src/js/domain/contact.js';

// The app-rendered contact page (issue #193). The rules worth pinning: both
// contacts when configured, one section without a CC hint when only one
// exists, a single section when both roles share one address, and no page at
// all without any address (no dead menu entry).

test('neither address configured means no contact page and no menu entry', () => {
  assert.deepEqual(contactPage({}), { sections: [], showCcHint: false });
  assert.equal(hasContact({}), false);
  assert.equal(hasContact({ study_contact_email: '  ', support_contact: null }), false);
});

test('both addresses render two sections and the CC hint', () => {
  const page = contactPage({
    study_contact_email: 'study@example.org',
    study_contact_note: 'Mention your participant code.',
    support_contact: 'support@example.org',
  });
  assert.equal(page.showCcHint, true);
  assert.deepEqual(
    page.sections.map((section) => [
      section.role,
      section.contact.kind,
      section.contact.href,
      section.note,
    ]),
    [
      ['study', 'email', 'mailto:study@example.org', 'Mention your participant code.'],
      ['support', 'email', 'mailto:support@example.org', null],
    ]
  );
});

test('only the study contact: one section, no CC hint', () => {
  const page = contactPage({ study_contact_email: 'study@example.org' });
  assert.equal(page.showCcHint, false);
  assert.deepEqual(
    page.sections.map((section) => section.role),
    ['study']
  );
  assert.equal(hasContact({ study_contact_email: 'study@example.org' }), true);
});

test('only technical support: one section, no CC hint', () => {
  const page = contactPage({ support_contact: 'support@example.org' });
  assert.equal(page.showCcHint, false);
  assert.deepEqual(
    page.sections.map((section) => section.role),
    ['support']
  );
});

test('technical support may be a helpdesk URL', () => {
  const page = contactPage({ support_contact: 'https://helpdesk.example.org/trac' });
  assert.deepEqual(page.sections[0].contact, {
    kind: 'url',
    address: 'https://helpdesk.example.org/trac',
    href: 'https://helpdesk.example.org/trac',
  });
});

test('the same address for both roles collapses to one shared section', () => {
  const page = contactPage({
    study_contact_email: 'Study@Example.org',
    study_contact_note: 'Office hours 9-17.',
    support_contact: 'study@example.org',
  });
  assert.equal(page.showCcHint, false);
  assert.equal(page.sections.length, 1);
  assert.equal(page.sections[0].role, 'shared');
  assert.equal(page.sections[0].contact.href, 'mailto:Study@Example.org');
  assert.equal(page.sections[0].note, 'Office hours 9-17.');
});

test('a malformed address is not rendered as a mailto link', () => {
  const page = contactPage({
    study_contact_email: 'not-an-address',
    support_contact: 'also not an address',
  });
  assert.deepEqual(page, { sections: [], showCcHint: false });
  assert.equal(hasContact({ study_contact_email: 'not-an-address' }), false);
});
