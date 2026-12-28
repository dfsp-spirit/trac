// @ts-check
/**
 * The app's frequently asked questions: the stable topic order and the locale
 * keys behind each entry. Kept in the domain so the help dialog, the search
 * index and the locale parity test agree on one list.
 */

/** Ordered topic ids; the FAQ is shown in this order. */
export const HELP_FAQ_TOPICS = Object.freeze([
  'timeEntry',
  'cannotSave',
  'nextDay',
  'parallel',
  'selection',
  'dragResize',
  'copyDay',
  'continueLater',
  'checkSubmit',
  'skip',
  'contact',
]);

/**
 * @typedef {{ id: string, question: string, answer: string, keywords: string }} FaqEntry
 */

/**
 * The localized FAQ entries in display order.
 *
 * @param {(key: string) => string} t
 * @returns {FaqEntry[]}
 */
export function faqEntries(t) {
  return HELP_FAQ_TOPICS.map((id) => ({
    id,
    question: t(`diary.help.faq.items.${id}.question`),
    answer: t(`diary.help.faq.items.${id}.answer`),
    keywords: t(`diary.help.faq.items.${id}.keywords`),
  }));
}
