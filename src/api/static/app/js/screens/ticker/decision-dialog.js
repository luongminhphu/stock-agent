// decision-dialog.js — "Ghi quyết định" for one ticker: native <dialog> + form.
// Writes go to the existing v1 route (POST /api/v1/decisions; plan §3.5 keeps write paths).
// Visible labels, errors next to the field (aria-describedby), an error summary that takes
// focus after a failed submit, a pending state on the submit button, Esc/Hủy to cancel.
import { post } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { toast } from '../../components/feedback.js';
import { DECISION_LABELS } from './view.js';

/** Pure: form values → request body, or field errors (Vietnamese). */
export function buildDecision({ ticker, planId, type, rationale, price, quantity }) {
  const errors = {};
  if (!DECISION_LABELS[type]) errors.type = 'Chọn loại quyết định.';
  const why = (rationale ?? '').trim();
  if (!why) errors.rationale = 'Ghi lý do — vài chữ là đủ, để sau này đối chiếu.';
  else if (why.length > 2000) errors.rationale = 'Lý do dài quá 2.000 ký tự.';
  const num = (v) => (v === '' || v == null ? null : Number(String(v).replace(/\./g, '').replace(',', '.')));
  const px = num(price);
  if (px !== null && !(px > 0)) errors.price = 'Giá phải là số dương, ví dụ 124600.';
  const qty = num(quantity);
  if (qty !== null && !(Number.isInteger(qty) && qty > 0)) errors.quantity = 'Khối lượng phải là số nguyên dương.';
  if (Object.keys(errors).length) return { errors };
  const body = { ticker, decision_type: type, rationale: why };
  if (planId) body.thesis_id = planId;
  if (px !== null) body.execution_price = px;
  if (qty !== null) body.quantity = qty;
  return { body };
}

const field = (id, label, control, hint = '') => html`<div class="field" data-field="${id}">
  <label for="dec-${id}">${label}</label>${hint ? html`<p class="hint" id="dec-${id}-hint">${hint}</p>` : ''}
  ${control}<p class="field-error" id="dec-${id}-err" hidden></p></div>`;

export function openDecisionDialog({ ticker, planId = null, price = null, onSaved = () => {} }) {
  const d = document.createElement('dialog');
  d.className = 'modal';
  d.setAttribute('closedby', 'closerequest'); // Esc closes; a stray click outside does not
  d.setAttribute('aria-labelledby', 'dec-title');
  render(d, html`<header><h2 id="dec-title">Ghi quyết định · ${ticker}</h2>
      <button class="btn" type="button" data-close>Hủy</button></header>
    <form class="in form" novalidate>
      <div class="error-summary" role="alert" tabindex="-1" hidden></div>
      ${field('type', 'Quyết định', html`<select id="dec-type" name="type" required>
        ${Object.entries(DECISION_LABELS).map(([k, v]) => html`<option value="${k}">${v}</option>`)}</select>`)}
      ${field('rationale', 'Lý do', html`<textarea id="dec-rationale" name="rationale" rows="4" maxlength="2000" required
        aria-describedby="dec-rationale-hint dec-rationale-err"></textarea>`, 'Điều bạn thấy lúc này, để sau đối chiếu với kết quả.')}
      <div class="field-row">
        ${field('price', 'Giá thực hiện', html`<input id="dec-price" name="price" inputmode="decimal" autocomplete="off"
          placeholder="${price ? String(Math.round(price)) : ''}" aria-describedby="dec-price-hint dec-price-err">`, 'Bỏ trống → dùng giá hiện tại.')}
        ${field('quantity', 'Khối lượng (cp)', html`<input id="dec-quantity" name="quantity" inputmode="numeric" autocomplete="off"
          aria-describedby="dec-quantity-err">`)}
      </div>
      <div class="form-actions"><button class="btn btn--primary" type="submit">Lưu quyết định</button></div>
    </form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');

  function showErrors(errors) {
    form.querySelectorAll('[data-field]').forEach((f) => {
      const id = f.dataset.field;
      const msg = errors[id];
      const p = f.querySelector('.field-error');
      const input = f.querySelector('input, select, textarea');
      p.hidden = !msg;
      p.textContent = msg ?? '';
      if (msg) input.setAttribute('aria-invalid', 'true'); else input.removeAttribute('aria-invalid');
    });
    const ids = Object.keys(errors);
    if (!ids.length) { summary.hidden = true; return; }
    render(summary, html`<p><b>Chưa lưu được.</b> Kiểm tra lại:</p><ul>${ids.map((id) => html`<li><a href="#dec-${id}">${errors[id]}</a></li>`)}</ul>`);
    summary.hidden = false;
    summary.focus();
  }

  summary.addEventListener('click', (e) => {
    const a = e.target.closest('a[href^="#dec-"]');
    if (!a) return;
    e.preventDefault();
    d.querySelector(a.getAttribute('href'))?.focus();
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(form));
    const { body, errors } = buildDecision({ ticker, planId, ...v });
    if (errors) { showErrors(errors); return; }
    showErrors({});
    submit.disabled = true;
    submit.textContent = 'Đang lưu…';
    try {
      await post('/api/v1/decisions', body);
      d.close();
      toast(`Đã ghi quyết định ${DECISION_LABELS[body.decision_type].toLowerCase()} ${ticker}.`);
      onSaved();
    } catch (err) {
      showErrors({ rationale: err?.message || 'Không lưu được, thử lại sau.' });
    } finally {
      submit.disabled = false;
      submit.textContent = 'Lưu quyết định';
    }
  });

  d.querySelector('[data-close]').addEventListener('click', () => d.close());
  d.addEventListener('close', () => d.remove());
  document.body.append(d);
  d.showModal();
  return d;
}
