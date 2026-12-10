// @ts-check
/**
 * Last-resort startup watchdog.
 *
 * Deliberately a classic script with no imports: the failures it exists for
 * happen while the module graph is being evaluated, and anything that lives in
 * that graph - `config.js` included - cannot report them. It runs before
 * `js/main.js`, watches until the app says `trac:ready` (dispatched on
 * `document` after the first screen is rendered), and otherwise reveals the
 * panel in `styles/bootError.css`.
 *
 * A module that throws while it is evaluated surfaces as an `error` event even
 * though no application code ran, which is what turns a blank shell into an
 * explanation and a contact address. The text is hard-coded English plus a
 * German line on purpose: the locale files may be exactly what failed.
 */
(function bootGuard() {
  'use strict';

  var READY_EVENT = 'trac:ready';
  var FAILED_EVENT = 'trac:boot-failed';
  var GIVE_UP_MS = 30000;

  /** @type {HTMLElement | null} */
  var panel = null;
  var watching = true;
  /** @type {ReturnType<typeof setTimeout> | null} */
  var giveUpTimer = null;

  /** @param {string} tag @param {string} className @param {string} [text] @returns {HTMLElement} */
  function node(tag, className, text) {
    var element = document.createElement(tag);
    if (className) element.className = className;
    if (text) element.textContent = text;
    return element;
  }

  /**
   * A contact is an email address or a URL; anything else stays plain text so a
   * typo cannot turn into a broken link.
   *
   * @param {string} contact
   * @returns {HTMLElement}
   */
  function contactLine(contact) {
    var line = node('p', 't-boot-error__text t-boot-error__contact');
    var value = contact.trim();
    if (!value) return line;
    line.append(node('span', '', 'Contact / Kontakt: '));
    if (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value)) {
      var mail = node('a', '');
      mail.setAttribute('href', 'mailto:' + value);
      mail.textContent = value;
      line.append(mail);
    } else if (/^https?:\/\//i.test(value)) {
      var link = node('a', '');
      link.setAttribute('href', value);
      link.textContent = value;
      line.append(link);
    } else {
      line.append(node('span', '', value));
    }
    return line;
  }

  /**
   * @param {{ message?: string | null, detail?: string | null, contact?: string | null }} input
   */
  function show(input) {
    if (panel) return;
    if (!document.body) {
      // The error can arrive before the parser reached the end of <body>; the
      // app's own markup is already there by then.
      document.addEventListener('DOMContentLoaded', function retry() {
        document.removeEventListener('DOMContentLoaded', retry);
        show(input);
      });
      return;
    }
    if (giveUpTimer !== null) clearTimeout(giveUpTimer);

    panel = node('div', 't-boot-error');
    panel.setAttribute('role', 'alert');

    var title = node('h1', 't-boot-error__title', 'This app could not start');
    var lead = node(
      'p',
      't-boot-error__text',
      'The app may not be configured correctly on this server. Please contact your study team or the server administrators.'
    );
    var german = node(
      'p',
      't-boot-error__text',
      'Diese App konnte nicht gestartet werden. Sie ist auf diesem Server möglicherweise nicht korrekt eingerichtet. Bitte informieren Sie Ihr Studienteam oder die Serveradministration.'
    );

    panel.append(title, lead, german);
    if (input.contact) panel.append(contactLine(input.contact));

    var technical = [input.message, input.detail].filter(Boolean).join('\n');
    if (technical) {
      var details = node('details', 't-boot-error__details');
      details.append(node('summary', '', 'Technical details'));
      details.append(node('pre', '', technical));
      panel.append(details);
    }

    var actions = node('p', 't-boot-error__actions');
    var reload = node('button', 't-boot-error__reload', 'Reload / Neu laden');
    reload.setAttribute('type', 'button');
    reload.addEventListener('click', function reloadPage() {
      window.location.reload();
    });
    actions.append(reload);
    panel.append(actions);

    document.body.append(panel);
  }

  function stopWatching() {
    watching = false;
    if (giveUpTimer !== null) clearTimeout(giveUpTimer);
    window.removeEventListener('error', onError, true);
    window.removeEventListener('unhandledrejection', onUnhandledRejection);
    document.removeEventListener(FAILED_EVENT, onFailed);
    // `trac:ready` stays registered: a start slower than the panel is still a
    // start, and a working app takes the red box back.
  }

  function onReady() {
    stopWatching();
    document.removeEventListener(READY_EVENT, onReady);
    if (panel) panel.remove();
    panel = null;
  }

  /** @param {Event} event */
  function onFailed(event) {
    var detail = /** @type {CustomEvent} */ (event).detail || {};
    show({
      message: detail.message || null,
      detail: detail.detail || null,
      contact: detail.contact || null,
    });
    stopWatching();
  }

  /** @param {Event} event */
  function onError(event) {
    if (!watching) return;
    var target = event.target;
    // A resource error (a 404 or a blocked script) carries no message; the
    // target names what never arrived, which is the useful part.
    if (target instanceof HTMLElement && target !== document.body) {
      var url = target instanceof HTMLScriptElement ? target.src : target instanceof HTMLLinkElement ? target.href : '';
      if (url) {
        show({ message: 'Could not load ' + url });
        return;
      }
    }
    var errorEvent = /** @type {ErrorEvent} */ (event);
    if (!errorEvent.message) return;
    var where = errorEvent.filename ? ' (' + errorEvent.filename + ':' + (errorEvent.lineno || 0) + ')' : '';
    show({ message: 'The app stopped while starting: ' + errorEvent.message + where });
  }

  /** @param {PromiseRejectionEvent} event */
  function onUnhandledRejection(event) {
    if (!watching) return;
    var reason = /** @type {any} */ (event).reason;
    show({ message: 'The app stopped while starting: ' + (reason && reason.message ? reason.message : String(reason)) });
  }

  window.addEventListener('error', onError, true);
  window.addEventListener('unhandledrejection', onUnhandledRejection);
  document.addEventListener(READY_EVENT, onReady);
  document.addEventListener(FAILED_EVENT, onFailed);
  giveUpTimer = setTimeout(function giveUp() {
    if (!watching) return;
    show({
      message: 'The app did not finish starting within ' + GIVE_UP_MS / 1000 + ' seconds.',
    });
    stopWatching();
  }, GIVE_UP_MS);
})();
