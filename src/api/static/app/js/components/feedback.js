// feedback.js — toast (aria-live) and native <dialog> helpers.
import { html, render } from '../core/escape.js';

let region = null;
function toastRegion() {
  if (!region) {
    region = document.createElement('div');
    region.className = 'toasts';
    region.setAttribute('role', 'status');
    region.setAttribute('aria-live', 'polite');
    document.body.append(region);
  }
  return region;
}

export function toast(message, { error = false, ms = 4000 } = {}) {
  const t = document.createElement('div');
  t.className = `toast${error ? ' toast--error' : ''}`;
  if (error) t.setAttribute('role', 'alert');
  t.textContent = message;
  toastRegion().append(t);
  setTimeout(() => t.remove(), ms);
}

/** Modal (or side drawer) on top of the page. Native dialog handles focus, Esc, inert. */
export function openDialog({ title, body, drawer = false, closedby = 'any' }) {
  const d = document.createElement('dialog');
  d.className = `modal${drawer ? ' drawer' : ''}`;
  d.setAttribute('closedby', closedby);
  d.setAttribute('aria-labelledby', 'dlg-title');
  render(d, html`<header><h2 id="dlg-title">${title}</h2>
    <button class="btn" type="button" data-close aria-label="Đóng">Đóng</button></header>
    <div class="in">${body}</div>`);
  d.querySelector('[data-close]').addEventListener('click', () => d.close());
  d.addEventListener('close', () => d.remove());
  document.body.append(d);
  d.showModal();
  return d;
}
