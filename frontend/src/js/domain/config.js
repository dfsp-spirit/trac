// @ts-check
/**
 * The deployment config contract.
 *
 * `js/config.js` is replaced wholesale on every install, so a key a newer
 * release needs can be missing on a server configured for an older one. Some of
 * those keys are read while the app is still wiring itself up; a missing one
 * used to take the whole page down with a stack trace only a browser console
 * could show. This module names the keys and separates "the app cannot run"
 * from "one feature degrades", so the failure panel can say what is wrong.
 *
 * `src/config-manifest.json` is the same contract for the backend, which cannot
 * import this file. A unit test keeps the two lists identical.
 */
import { MULTI_TIMELINE_POLICIES } from './timelines.js';

/** Keys without which nothing can be shown. */
export const REQUIRED_KEYS = /** @type {const} */ ([
  'apiBaseUrl',
  'localesUrl',
  'supportedLanguages',
  'defaultLanguage',
]);

/** Keys whose absence costs one feature, never the app. */
export const OPTIONAL_KEYS = /** @type {const} */ ([
  'assetsUrl',
  'supportContact',
  'multiTimelinePolicy',
  'studyName',
  'participantId',
]);

/** @typedef {{ key: string, message: string }} ConfigProblem */

/**
 * A deployment config the app refuses to start with.
 *
 * The message is written for the failure panel: it names the keys, not the
 * code path, because the person reading it may never open a console.
 */
export class ConfigError extends Error {
  /** @param {ConfigProblem[]} problems */
  constructor(problems) {
    super(`The app configuration is incomplete: ${problems.map((item) => `${item.key} (${item.message})`).join(', ')}`);
    this.name = 'ConfigError';
    /** @type {ConfigProblem[]} */
    this.problems = problems;
  }
}

/** @param {unknown} value @returns {value is string} */
function isFilledString(value) {
  return typeof value === 'string' && value.trim() !== '';
}

/**
 * Check a deployment config.
 *
 * Unknown extras are ignored on purpose: a config may be newer than this app
 * during a staged deploy.
 *
 * @param {any} config
 * @returns {{ fatal: ConfigProblem[], warnings: ConfigProblem[] }}
 */
export function validateConfig(config) {
  /** @type {ConfigProblem[]} */
  const fatal = [];
  /** @type {ConfigProblem[]} */
  const warnings = [];
  /** @param {string} key @param {string} message */
  const fail = (key, message) => fatal.push({ key, message });
  /** @param {string} key @param {string} message */
  const warn = (key, message) => warnings.push({ key, message });

  if (!isFilledString(config?.apiBaseUrl)) {
    fail('apiBaseUrl', 'missing or empty');
  } else if (config.apiBaseUrl.endsWith('/')) {
    warn('apiBaseUrl', 'ends with a slash; request paths would contain "//"');
  }

  if (!isFilledString(config?.localesUrl)) fail('localesUrl', 'missing or empty');

  const languages = config?.supportedLanguages;
  if (!Array.isArray(languages) || languages.length === 0 || !languages.every(isFilledString)) {
    fail('supportedLanguages', 'must be a non-empty array of language codes');
  } else if (!isFilledString(config?.defaultLanguage)) {
    fail('defaultLanguage', 'missing or empty');
  } else if (!languages.includes(config.defaultLanguage)) {
    fail('defaultLanguage', `"${config.defaultLanguage}" is not one of supportedLanguages`);
  }

  if (!isFilledString(config?.assetsUrl)) {
    warn('assetsUrl', 'not set; the help dialog will be shown without screenshots');
  }

  if (config?.multiTimelinePolicy != null && !MULTI_TIMELINE_POLICIES.includes(config.multiTimelinePolicy)) {
    warn('multiTimelinePolicy', `unknown value "${config.multiTimelinePolicy}"; "ignore" is used instead`);
  }

  for (const key of ['studyName', 'participantId', 'supportContact']) {
    const value = config?.[key];
    if (value != null && typeof value !== 'string') warn(key, 'must be a string or null');
  }

  return { fatal, warnings };
}

/**
 * Validate and act: log the degradations, then refuse to start on a fatal gap.
 *
 * @param {any} config
 * @returns {void}
 */
export function assertConfig(config) {
  const { fatal, warnings } = validateConfig(config);
  for (const warning of warnings) console.warn(`[config] ${warning.key}: ${warning.message}`);
  if (fatal.length > 0) throw new ConfigError(fatal);
}
