// @ts-check
/**
 * The one notice box: a bordered block for something that needs attention.
 *
 * It used to be copied into every stage view (and written by hand in the stage
 * machine for the failure state), which is how one page ended up with a notice
 * that had a title and another with only a paragraph. One helper, one look.
 */
import { pulse } from './attention.js';
import { el } from './dom.js';

/**
 * @param {{
 *   title?: string | null,
 *   example?: string | null,
 *   text?: string | null,
 *   tone?: 'attention' | 'readonly',
 *   role?: 'alert' | 'status' | 'note' | null,
 *   extra?: Node[],
 *   dismiss?: { label: string, onClick: () => void } | null,
 * }} [view]
 * @returns {HTMLElement}
 */
export function notice(view = {}) {
  const {
    title = null,
    example = null,
    text = null,
    tone = 'attention',
    role = 'alert',
    extra = [],
    dismiss = null,
  } = view;
  const box = el('div', `t-notice t-notice--${tone}`);
  if (role) box.setAttribute('role', role);
  const body = el('div', 't-notice__body');
  if (title) body.append(el('p', 't-notice__title', title));
  // An example sits between the claim and the route it applies to: it makes the
  // case concrete before the instruction tells the participant what to do.
  if (example) body.append(el('p', 't-notice__example', example));
  if (text) body.append(el('p', null, text));
  for (const node of extra) body.append(node);
  box.append(body);
  if (dismiss) {
    const close = el('button', 't-icon-btn t-notice__dismiss');
    close.type = 'button';
    close.setAttribute('aria-label', dismiss.label);
    close.textContent = '\u00d7';
    close.addEventListener('click', dismiss.onClick);
    box.append(close);
  }
  return box;
}

/** The alert currently standing in a host, so a retry replaces it. */
/** @type {WeakMap<HTMLElement, HTMLElement>} */
const standing = new WeakMap();

/**
 * One alert box per host: a retry replaces the previous refusal instead of
 * prepending a second identical one, and repeats it with a flash because the
 * same sentence in the same place is otherwise no change at all - which is how
 * a second press starts to feel like a press the app never registered.
 *
 * The box is focusable but ring-free (`base.css`), so a caller can park focus on
 * it and have it announced.
 *
 * @param {HTMLElement} host
 * @param {Parameters<typeof notice>[0]} [view]
 * @param {{ prepend?: boolean }} [placement] `prepend` puts the box above what
 *   the host already shows (a dialog body), instead of below it.
 * @returns {HTMLElement}
 */
export function showAlert(host, view = {}, { prepend = false } = {}) {
  const previous = standing.get(host) || null;
  const replaced = Boolean(previous && previous.parentElement === host);
  if (replaced) previous?.remove();

  const box = notice(view);
  box.tabIndex = -1;
  if (prepend) host.prepend(box);
  else host.append(box);
  standing.set(host, box);
  if (replaced) pulse(box);
  return box;
}
