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

/**
 * Confirmation for a destructive (or state-changing) action. Focus starts on "Hủy"; the action
 * button is `.btn--danger` unless `danger: false`. `onConfirm` may throw: its message is shown
 * inside the dialog and the dialog stays open.
 */
export function confirmDialog({ prefix, title, body = '', confirmLabel, pendingLabel = 'Đang xử lý…', danger = true, onConfirm }) {
  const d = formDialog(prefix, title, html`<div class="in form">
    ${body}
    <p class="field-error" role="alert" hidden data-err></p>
    <div class="form-actions"><button class="btn ${danger ? 'btn--danger' : 'btn--primary'}" type="button" data-confirm>${confirmLabel}</button></div></div>`);
  const btn = d.querySelector('[data-confirm]');
  btn.addEventListener('click', async () => {
    const restore = pending(btn, pendingLabel);
    try {
      await onConfirm();
      d.close();
    } catch (err) {
      const p = d.querySelector('[data-err]');
      p.hidden = false;
      p.textContent = err?.message || 'Không thực hiện được, thử lại sau.';
    } finally { restore(); }
  });
  d.showModal();
  d.querySelector('[data-close]').focus(); // safe default: Hủy, not the action
  return d;
}

/** Vietnamese message for a failed AI call; AI being down (502/503/504) gets its own wording. */
export function aiErrorMessage(err, what = 'AI') {
  const s = err?.status;
  if (s === 502 || s === 503 || s === 504) return `${what} tạm thời không trả lời (mã ${s}). Số liệu vẫn dùng được; thử lại sau ít phút.`;
  if (s === 429) return `${what} đang bận hoặc đã hết lượt hôm nay. Thử lại sau.`;
  return err?.message || `${what} chưa trả lời được, thử lại sau.`;
}
