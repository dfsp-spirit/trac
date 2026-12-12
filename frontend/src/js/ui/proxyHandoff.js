// @ts-check
/**
 * The page between two children's questionnaires in a proxy study.
 *
 * It is a full page, not a dialog or a notice: the parent is moving to a new
 * child, and the previous child's diary is already submitted and locked. The
 * page says what just happened, names the next child, and offers the previous
 * entries as a starting point when the server says one exists.
 *
 * The copy itself is the server's `template-copy` endpoint; its source is the
 * last finished sibling, the same source the page names. The page never decides
 * that a copy is allowed - `proxy.copy_source` is the server's answer.
 */
import { proxyHandoffForSession } from '../domain/proxyHandoff.js';
import { button, el } from './dom.js';
import { notice } from './notice.js';
import { prose, renderPage } from './page.js';

/**
 * Replace the study-defined placeholders with the two child names.
 *
 * The same placeholders appear in the built-in default and in a study's
 * `study_text_proxy_handoff`. The names are display text only; the ids never
 * reach the page.
 *
 * @param {string} text
 * @param {{ previous: string, next: string }} names
 * @returns {string}
 */
export function fillProxyHandoffText(text, names) {
  return String(text)
    .replaceAll('{previous_child}', names.previous)
    .replaceAll('{next_child}', names.next);
}

/**
 * @param {{
 *   host: HTMLElement,
 *   t: (key: string, params?: Record<string, string | number>) => string,
 *   api: { copyPreviousQuestionnaire?: () => Promise<any> } | null,
 * }} deps
 */
export function createProxyHandoff({ host, t, api }) {
  /** @type {string | null} */
  let handledSubject = null;
  /** @type {any} */
  let current = null;
  let visible = false;

  function clear() {
    visible = false;
    current = null;
  }

  /**
   * @param {any} session
   * @param {(options?: { seeded?: boolean }) => void} onStart
   * @returns {boolean} true when the page was rendered
   */
  function show(session, onStart) {
    const handoff = proxyHandoffForSession(session, handledSubject);
    if (!handoff.show) return false;
    current = { ...handoff, session, onStart };
    visible = true;
    render();
    return true;
  }

  function names() {
    return {
      previous:
        current.previousChild?.display_name ||
        current.copySource?.display_name ||
        t('diary.proxyHandoff.previousChild'),
      next: current.active?.display_name || t('diary.proxyHandoff.nextChild'),
    };
  }

  function render() {
    const { previous, next } = names();
    const canCopy = Boolean(current.copyEnabled && current.copySource);
    const configured =
      typeof current.session.study_text_proxy_handoff === 'string'
        ? current.session.study_text_proxy_handoff.trim()
        : '';
    const defaultKey = canCopy
      ? 'diary.proxyHandoff.defaultText'
      : 'diary.proxyHandoff.defaultTextNoCopy';
    const text = configured
      ? fillProxyHandoffText(configured, { previous, next })
      : t(defaultKey, { previous_child: previous, next_child: next });

    const failureSlot = el('div');
    const body = [prose(text)];
    if (!current.copyEnabled) {
      body.push(el('p', 't-hint', t('diary.proxyHandoff.copyDisabled')));
    } else if (!current.copySource) {
      body.push(
        el(
          'p',
          't-hint',
          t('diary.proxyHandoff.noEntries', { previous_child: previous })
        )
      );
    }
    body.push(failureSlot);

    /** @type {HTMLButtonElement | null} */
    let copyButton = null;
    if (canCopy) {
      copyButton = button(
        'primary',
        t('diary.proxyHandoff.copy', { name: previous }),
        () => void copyEntries(copyButton, previous, failureSlot)
      );
    }
    const actions =
      canCopy && copyButton
        ? [copyButton, button('secondary', t('diary.proxyHandoff.blank'), () => finish())]
        : [button('primary', t('diary.proxyHandoff.start', { name: next }), finish)];

    renderPage(host, {
      eyebrow: current.session.study_name,
      title: current.active?.display_name
        ? t('diary.proxyHandoff.title', { name: next })
        : t('diary.proxyHandoff.titleFallback'),
      lead: t('diary.proxyHandoff.progress', {
        finished: current.finishedCount,
        total: current.total,
      }),
      body,
      actions,
    });
  }

  /**
   * @param {HTMLButtonElement | null} copy
   * @param {string} previous
   * @param {HTMLElement} failureSlot
   */
  async function copyEntries(copy, previous, failureSlot) {
    if (copy) {
      copy.disabled = true;
      copy.textContent = t('diary.proxyHandoff.copying');
    }
    failureSlot.replaceChildren();
    try {
      if (!api?.copyPreviousQuestionnaire) throw new Error('no participant');
      await api.copyPreviousQuestionnaire();
      // The next diary opens complete and untouched: it was seeded, not filled
      // in, and the diary says so instead of inviting a submit.
      finish({ seeded: true });
    } catch {
      if (copy) {
        copy.disabled = false;
        copy.textContent = t('diary.proxyHandoff.copy', { name: previous });
      }
      failureSlot.replaceChildren(
        notice({
          title: t('diary.proxyHandoff.copyFailedTitle'),
          text: t('diary.proxyHandoff.copyFailedText'),
        })
      );
    }
  }

  /** @param {{ seeded?: boolean }} [options] `seeded` when the entries were copied. */
  function finish(options = {}) {
    const onStart = current?.onStart;
    handledSubject = current?.subjectId || handledSubject;
    clear();
    onStart?.(options);
  }

  return {
    /** Whether the page currently owns the stage host. */
    active: () => visible,
    show,
    clear,
    /** Test seam: the child whose page was resolved in this tab. */
    handledSubject: () => handledSubject,
  };
}
