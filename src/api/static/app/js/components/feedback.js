// feedback.js — toasts and native <dialog> helpers.
//
// Toasts live in one named region (always the same place for assistive tech). The visible
// stack is not a live region; announcements go through two visually hidden live regions
// so each message is read once: info → role=status (polite), error → role=alert.
// Info toasts expire after `ms`; error toasts stay until closed (MASTER §4).
import { html, render } from '../core/escape.js';

let stack = null;
let polite = null;
let assertive = null;

function ensureRegions() {
  if (stack) return;
  stack = document.createElement('section');
  stack.className = 'toasts';
  stack.setAttribute('aria-label', 'Thông báo');
  polite = document.createElement('div');
  polite.className = 'sr-only';
  polite.setAttribute('role', 'status');
  assertive = document.createElement('div');
  assertive.className = 'sr-only';
  assertive.setAttribute('role', 'alert');
  document.body.append(stack, polite, assertive);
}

function speak(region, message) {
  region.textContent = '';
  // Next frame, so repeating the same message is still announced.
  requestAnimationFrame(() => { region.textContent = message; });
}

/** Polite screen-reader message with no visible toast (e.g. "5 kết quả"). One region per page. */
export function announce(message) {
  ensureRegions();
  speak(polite, message);
}

function dismiss(t, returnTo) {
  const hadFocus = t.contains(document.activeElement);
  t.remove();
  if (!hadFocus) return;
  const next = stack.querySelector('.toast-close');
  if (next) next.focus();
  else if (returnTo?.isConnected) returnTo.focus();
}

export function toast(message, { error = false, ms = 4000 } = {}) {
  // Background toasts behind a modal are missed: hold them until the dialog closes.
  const modal = document.querySelector('dialog:modal');
  if (modal) {
    modal.addEventListener('close', () => toast(message, { error, ms }), { once: true });
    return;
  }
  ensureRegions();
  const returnTo = document.activeElement;
  const t = document.createElement('div');
  t.className = `toast${error ? ' toast--error' : ''}`;
  const text = document.createElement('span');
  text.textContent = message;
  t.append(text);
  if (error) {
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'toast-close';
    close.textContent = 'Đóng';
    close.addEventListener('click', () => dismiss(t, returnTo));
    t.append(close);
  } else {
    setTimeout(() => dismiss(t, returnTo), ms);
  }
  stack.append(t);
  speak(error ? assertive : polite, message);
}

/** Modal (or side drawer) on top of the page. Native dialog handles focus, Esc, inert. */
export function openDialog({ title, body, drawer = false, closedby = 'any' }) {
  const d = document.createElement('dialog');
  d.className = `modal${drawer ? ' drawer' : ''}`;
  d.setAttribute('closedby', closedby);
  d.setAttribute('aria-labelledby', 'dlg-title');
  render(d, html`<header><h2 id="dlg-title">${title}</h2>
    <button class="btn" type="button" data-close>Đóng</button></header>
    <div class="in">${body}</div>`);
  d.querySelector('[data-close]').addEventListener('click', () => d.close());
  d.addEventListener('close', () => d.remove());
  document.body.append(d);
  d.showModal();
  return d;
}
