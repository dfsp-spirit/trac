// @ts-check
/**
 * The FAQ list and the help search box of the app help.
 *
 * Kept apart from ui/helpDialog.js so the dialog stays about the four steps and
 * the picture. Search is client-side: the topics are the FAQ entries and the
 * four steps, in the current interface language; no request is needed.
 */
import { faqEntries } from '../domain/helpFaq.js';
import {
  createHelpSearchReporter,
  searchHelp,
} from '../domain/helpSearch.js';
import { el } from './dom.js';

/** @typedef {(key: string, params?: Record<string, string | number>) => string} Translator */
/** @typedef {import('../domain/helpSearch.js').HelpTopic} HelpTopic */
/** @typedef {import('../domain/helpSearch.js').HelpHit} HelpHit */

/**
 * @param {{
 *   t: Translator,
 *   getStepTopics: () => HelpTopic[],
 *   onSearchChange: (searching: boolean) => void,
 *   signals?: { track: (name: string, props?: Record<string, any>) => void, enabled?: boolean },
 * }} deps
 */
export function createHelpFaq({ t, getStepTopics, onSearchChange, signals }) {
  const reporter = createHelpSearchReporter({
    report: (query, matched) => signals?.track('help.searched', { query, matched }),
    isCollecting: () => signals?.enabled === true,
  });

  const searchField = el('div', 't-field t-help__search-field');
  const searchLabel = el('label', 't-label', t('diary.help.search.label'));
  searchLabel.htmlFor = 'help-search';
  const searchInput = el('input', 't-input t-help__search');
  searchInput.id = 'help-search';
  searchInput.type = 'search';
  searchInput.autocomplete = 'off';
  searchInput.setAttribute('enterkeyhint', 'search');
  searchInput.placeholder = t('diary.help.search.placeholder');
  searchField.append(searchLabel, searchInput);

  const faqSection = el('section', 't-help__faq');
  faqSection.setAttribute('aria-labelledby', 'help-faq-title');
  const faqTitle = el('h3', 't-help__faq-title');
  faqTitle.id = 'help-faq-title';
  const faqList = el('div', 't-help__faq-list');
  faqSection.append(faqTitle, faqList);

  const resultsSection = el('section', 't-help__results');
  resultsSection.hidden = true;
  resultsSection.setAttribute('aria-labelledby', 'help-results-title');
  const resultsTitle = el('h3', 't-help__results-title');
  resultsTitle.id = 'help-results-title';
  const resultsList = el('ul', 't-help__results-list');
  const noResults = el('p', 't-help__no-results');
  resultsSection.append(resultsTitle, resultsList, noResults);

  /** @type {HelpTopic[]} */
  let faqTopics = [];
  let searching = false;

  function buildFaq() {
    faqTitle.textContent = t('diary.help.faq.title');
    const entries = faqEntries(t);
    faqTopics = entries.map((entry) => ({
      id: entry.id,
      source: /** @type {'faq'} */ ('faq'),
      title: entry.question,
      text: entry.answer,
      keywords: entry.keywords,
    }));
    faqList.replaceChildren(
      ...entries.map((entry) => {
        const item = el('details', 't-help__faq-item');
        item.dataset.topic = entry.id;
        const summary = el('summary', null, entry.question);
        const answer = el('p', null, entry.answer);
        item.append(summary, answer);
        return item;
      })
    );
  }

  /**
   * @param {HelpTopic} topic
   * @returns {HTMLElement}
   */
  function resultNode(topic) {
    const item = el('li', 't-help__result');
    item.dataset.topic = topic.id;
    item.append(el('h3', null, topic.title));
    if (topic.textMobile) {
      const paragraph = el('p');
      paragraph.append(
        el('span', 't-help__only-desktop', topic.text),
        el('span', 't-help__only-mobile', topic.textMobile)
      );
      item.append(paragraph);
    } else {
      item.append(el('p', null, topic.text));
    }
    return item;
  }

  /**
   * @param {HelpHit[]} hits
   */
  function renderResults(hits) {
    resultsList.replaceChildren(...hits.map((hit) => resultNode(hit.topic)));
  }

  function apply() {
    const raw = searchInput.value;
    const nextSearching = raw.trim() !== '';
    if (nextSearching !== searching) {
      searching = nextSearching;
      resultsSection.hidden = !searching;
      onSearchChange(searching);
    }
    if (!searching) {
      resultsList.replaceChildren();
      noResults.hidden = true;
      noResults.textContent = '';
      reporter.cancel();
      return;
    }

    const hits = searchHelp([...faqTopics, ...getStepTopics()], raw);
    renderResults(hits);
    noResults.hidden = hits.length > 0;
    noResults.textContent = hits.length
      ? ''
      : t('diary.help.search.noResults', { query: raw.trim() });
    reporter.observe(raw, hits.length > 0);
  }

  const onInput = () => apply();
  searchInput.addEventListener('input', onInput);

  return {
    searchField,
    faqSection,
    resultsSection,
    /** Reset language-dependent text and the query; called when the dialog opens. */
    reset() {
      searchLabel.textContent = t('diary.help.search.label');
      searchInput.placeholder = t('diary.help.search.placeholder');
      resultsTitle.textContent = t('diary.help.search.results');
      buildFaq();
      searchInput.value = '';
      reporter.reset();
      apply();
    },
    active: () => searching,
    /** Clear the query and show the default content again (Escape while searching). */
    clear() {
      searchInput.value = '';
      apply();
      searchInput.focus();
    },
    /** Report a query that is still settling (dialog closed). */
    commit() {
      reporter.commit();
    },
    destroy() {
      searchInput.removeEventListener('input', onInput);
      reporter.commit();
      reporter.cancel();
    },
  };
}
