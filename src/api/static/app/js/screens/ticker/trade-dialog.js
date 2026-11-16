// trade-dialog.js — Mua / Bán one ticker into the real portfolio (POST /api/v1/portfolio/buy|sell;
// write paths stay v1 per plan §3.5). Optional "Hỏi AI trước" (POST /api/v1/pretrade/check):
// only on click, labelled as AI, and its advice_id travels with the order for later review.
import { get, post } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { fmtPrice } from '../../core/format.js';
import { toast } from '../../components/feedback.js';
import { aiErrorMessage, field, parseNumber, pending, showFieldErrors, wireSummary } from '../../components/form-field.js';
import { sizingView } from './position-manage.js';

const SIDES = { BUY: 'Mua', SELL: 'Bán' };

/** Pure: validate and build the request. `held` = shares currently held (for SELL). */
export function buildTrade({ ticker, side, qty, price, rationale, planId = null, adviceId = null, held = 0 }) {
  const errors = {};
  if (!SIDES[side]) errors.side = 'Chọn Mua hoặc Bán.';
  const q = parseNumber(qty);
  if (q === null) errors.qty = 'Nhập khối lượng.';
  else if (!(Number.isInteger(q) && q > 0)) errors.qty = 'Khối lượng phải là số nguyên dương.';
  else if (side === 'SELL' && q > held) errors.qty = `Chỉ đang nắm ${fmtPrice(held)} cp.`;
  const p = parseNumber(price);
  if (p === null) errors.price = 'Nhập giá khớp.';
  else if (!(p > 0)) errors.price = 'Giá phải là số dương, ví dụ 124600.';
  const why = (rationale ?? '').trim();
  if (why.length > 2000) errors.rationale = 'Lý do dài quá 2.000 ký tự.';
  if (Object.keys(errors).length) return { errors };
  const body = { ticker, qty: q, price: p };
  if (why) body.rationale = why;
  if (planId) body.thesis_id = planId;
  if (adviceId) body.advice_id = adviceId;
  return { body, path: side === 'BUY' ? '/api/v1/portfolio/buy' : '/api/v1/portfolio/sell' };
}

export function adviceView(a) {
  const go = a.proceed_recommendation;
  return html`<div class="advice" role="status">
    <p class="ai-note">${go ? 'Không thấy điểm chặn lớn.' : 'Nên cân nhắc lại trước khi đặt.'}</p>
    ${a.risk_summary ? html`<p>${a.risk_summary}</p>` : ''}
    ${a.blocking_issues?.length ? html`<ul class="notes">${a.blocking_issues.map((b) => html`<li>${b}</li>`)}</ul>` : ''}
  </div>`;
}

export function openTradeDialog({ ticker, side = 'BUY', price = null, held = 0, planId = null, onSaved = () => {} }) {
  const P = 'trd';
  let adviceId = null;
  const d = document.createElement('dialog');
  d.className = 'modal';
  d.setAttribute('closedby', 'closerequest');
  d.setAttribute('aria-labelledby', `${P}-title`);
  render(d, html`<header><h2 id="${P}-title">Đặt lệnh · ${ticker}</h2>
      <button class="btn" type="button" data-close>Hủy</button></header>
    <form class="in form" novalidate>
      <div class="error-summary" role="alert" tabindex="-1" hidden></div>
      <fieldset class="field" data-field="side"><legend>Lệnh</legend>
        <div class="segmented">
          <label><input type="radio" name="side" value="BUY" ${side === 'BUY' ? 'checked' : ''}> Mua</label>
          <label><input type="radio" name="side" value="SELL" ${side === 'SELL' ? 'checked' : ''} ${held > 0 ? '' : 'disabled'}> Bán</label>
        </div>${held > 0 ? html`<p class="hint">Đang nắm ${fmtPrice(held)} cp.</p>` : html`<p class="hint">Chưa nắm mã này nên chưa bán được.</p>`}
        <p class="field-error" id="${P}-side-err" hidden></p></fieldset>
      <div class="field-row">
        ${field(P, 'qty', 'Khối lượng (cp)', html`<input id="${P}-qty" name="qty" inputmode="numeric" autocomplete="off" required aria-describedby="${P}-qty-err">`)}
        ${field(P, 'price', 'Giá khớp (đ)', html`<input id="${P}-price" name="price" inputmode="decimal" autocomplete="off" required
          value="${price ? String(Math.round(price)) : ''}" aria-describedby="${P}-price-err">`)}
      </div>
      <p class="total" aria-live="polite" data-total></p>
      ${field(P, 'rationale', 'Lý do (nên ghi)', html`<textarea id="${P}-rationale" name="rationale" rows="3" maxlength="2000"
        aria-describedby="${P}-rationale-hint ${P}-rationale-err"></textarea>`, 'Ghi vào nhật ký quyết định để sau đối chiếu với kết quả.')}
      <div data-sizing aria-live="polite"></div>
      <div data-advice></div>
      <div class="form-actions">
        <button class="btn" type="button" data-ask>Hỏi AI trước</button>
        <button class="btn btn--primary" type="submit">Ghi lệnh</button>
      </div>
    </form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');
  const total = form.querySelector('[data-total]');
  wireSummary(d, summary);

  const values = () => Object.fromEntries(new FormData(form));
  const updateTotal = () => {
    const v = values();
    const q = parseNumber(v.qty), p = parseNumber(v.price);
    total.textContent = q > 0 && p > 0 ? `${SIDES[v.side] ?? ''} ${fmtPrice(q)} cp × ${fmtPrice(p)} = ${fmtPrice(q * p)} đ (chưa gồm phí)` : '';
    submit.textContent = `Ghi lệnh ${(SIDES[v.side] ?? '').toLowerCase()}`.trim();
  };
  form.addEventListener('input', updateTotal);
  // Sizing preview (advisory, no AI) for BUY: on open and when side/price change.
  let sizingTimer = 0;
  let sizingCtrl = null;
  const loadSizing = () => {
    clearTimeout(sizingTimer);
    sizingTimer = setTimeout(async () => {
      const box = form.querySelector('[data-sizing]');
      const v = values();
      sizingCtrl?.abort();
      if (v.side !== 'BUY') { render(box, html``); return; }
      const p = parseNumber(v.price);
      sizingCtrl = new AbortController();
      try {
        const s = await get(`/api/v1/portfolio/sizing-preview?ticker=${encodeURIComponent(ticker)}${p > 0 ? `&entry_price=${p}` : ''}`, { signal: sizingCtrl.signal });
        render(box, sizingView(s));
      } catch (err) {
        if (err?.name !== 'AbortError') render(box, html``); // advisory only: hide when unavailable
      }
    }, 300);
  };
  form.addEventListener('change', () => { adviceId = null; render(form.querySelector('[data-advice]'), html``); updateTotal(); loadSizing(); });
  form.elements.price.addEventListener('input', loadSizing);
  updateTotal();
  loadSizing();

  form.querySelector('[data-ask]').addEventListener('click', async (e) => {
    const v = values();
    const restore = pending(e.currentTarget, 'AI đang xem…');
    const box = form.querySelector('[data-advice]');
    try {
      const q = parseNumber(v.qty);
      const a = await post('/api/v1/pretrade/check', {
        ticker, intended_action: v.side === 'SELL' ? 'SELL' : 'BUY', ...(q > 0 && Number.isInteger(q) ? { quantity: q } : {}),
      });
      adviceId = a.advice_id ?? null;
      render(box, adviceView(a));
    } catch (err) {
      render(box, html`<p class="field-error">${aiErrorMessage(err)}</p>`);
    } finally {
      restore();
    }
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const v = values();
    const { body, path, errors } = buildTrade({ ticker, side: v.side, qty: v.qty, price: v.price, rationale: v.rationale, planId, adviceId, held });
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    showFieldErrors(form, summary, P, {});
    const restore = pending(submit, 'Đang ghi…');
    try {
      const res = await post(path, body);
      d.close();
      toast(`Đã ghi lệnh ${SIDES[v.side].toLowerCase()} ${fmtPrice(res.qty)} ${ticker} giá ${fmtPrice(res.price)}.`);
      onSaved(res);
    } catch (err) {
      showFieldErrors(form, summary, P, { [err?.status === 422 ? 'qty' : 'price']: err?.message || 'Không ghi được lệnh, thử lại sau.' });
    } finally {
      restore();
    }
  });

  d.querySelector('[data-close]').addEventListener('click', () => d.close());
  d.addEventListener('close', () => { clearTimeout(sizingTimer); sizingCtrl?.abort(); d.remove(); });
  document.body.append(d);
  d.showModal();
  return d;
}
