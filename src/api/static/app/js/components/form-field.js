// form-field.js — shared form building blocks for /app dialogs.
// Visible label, optional hint above the control, error text below it (aria-describedby),
// and an error summary that takes focus after a failed submit (modern-web-guidance:
// accessibility; ui-ux-pro-max: error-placement, error-summary, focus-management).
import { html, render } from '../core/escape.js';

/** One labelled field. `control` must carry id="<prefix>-<id>" and the matching aria-describedby. */
export function field(prefix, id, label, control, hint = '') {
  return html`<div class="field" data-field="${id}">
    <label for="${prefix}-${id}">${label}</label>${hint ? html`<p class="hint" id="${prefix}-${id}-hint">${hint}</p>` : ''}
    ${control}<p class="field-error" id="${prefix}-${id}-err" hidden></p></div>`;
}

/** Vietnamese number input → Number | null. Accepts "124.600", "124600", "1,5" (decimal comma). */
export function parseNumber(v) {
  if (v === '' || v == null) return null;
  const s = String(v).trim().replace(/\s/g, '');
  if (!s) return null;
  // "124.600" (grouping dots) vs "1,5" (decimal comma)
  const n = Number(s.replace(/\.(?=\d{3}(\D|$))/g, '').replace(',', '.'));
  return Number.isFinite(n) ? n : NaN;
}

/** Show per-field errors + a focused summary; `errors` = {fieldId: message}. Returns true when clean. */
export function showFieldErrors(form, summary, prefix, errors) {
  form.querySelectorAll('[data-field]').forEach((f) => {
    const msg = errors[f.dataset.field];
    const p = f.querySelector('.field-error');
    const input = f.querySelector('input, select, textarea');
    if (p) { p.hidden = !msg; p.textContent = msg ?? ''; }
    if (!input) return;
    if (msg) input.setAttribute('aria-invalid', 'true'); else input.removeAttribute('aria-invalid');
  });
  const ids = Object.keys(errors);
  if (!ids.length) { summary.hidden = true; return true; }
  render(summary, html`<p><b>Chưa lưu được.</b> Kiểm tra lại:</p><ul>${ids.map((id) => html`<li><a href="#${prefix}-${id}">${errors[id]}</a></li>`)}</ul>`);
  summary.hidden = false;
  summary.focus();
  return false;
}

/** Clicking an error-summary link focuses the field (hash links would scroll the page). */
export function wireSummary(root, summary) {
  summary.addEventListener('click', (e) => {
    const a = e.target.closest('a[href^="#"]');
    if (!a) return;
    e.preventDefault();
    root.querySelector(a.getAttribute('href'))?.focus();
  });
}

/** Submit button pending state. Returns a function that restores it. */
export function pending(button, text) {
  const old = button.textContent;
  button.disabled = true;
  button.textContent = text;
  return () => { button.disabled = false; button.textContent = old; };
}

/** Empty modal <dialog> with a title and a "Hủy" button; caller fills, wires and shows it. */
export function formDialog(prefix, title, inner) {
  const d = document.createElement('dialog');
  d.className = 'modal';
  d.setAttribute('closedby', 'closerequest');
  d.setAttribute('aria-labelledby', `${prefix}-title`);
  render(d, html`<header><h2 id="${prefix}-title">${title}</h2><button class="btn" type="button" data-close>Hủy</button></header>${inner}`);
  d.querySelector('[data-close]').addEventListener('click', () => d.close());
  d.addEventListener('close', () => d.remove());
  document.body.append(d);
  return d;
}
