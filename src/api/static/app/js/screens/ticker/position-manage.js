// position-manage.js — correct a held position from "Chi tiết mã" (write paths stay v1, plan §3.5):
//   adjust: POST /api/v1/portfolio/adjust            (stock dividend / split, cost-preserving)
//   edit:   PUT  /api/v1/portfolio/positions/{ticker} (qty / avg cost — sync with the broker)
//   lock:   PUT  /api/v1/portfolio/positions/{ticker} (locked_qty / reason / until)
//   history GET  /api/v1/portfolio/trades?ticker=     (read-only drawer)
// Plus the sizing preview the BUY dialog shows (GET /api/v1/portfolio/sizing-preview).
import { get, post, request } from '../../core/api.js';
import { html } from '../../core/escape.js';
import { fmtDate, fmtNumber, fmtPct, fmtPrice } from '../../core/format.js';
import { openDialog, toast } from '../../components/feedback.js';
import { field, formDialog, parseNumber, pending, showFieldErrors, wireSummary } from '../../components/form-field.js';

export const ADJUST_REASONS = { stock_dividend: 'Cổ tức bằng cổ phiếu', split: 'Chia tách cổ phiếu' };
export const LOCK_REASONS = {
  esop: 'ESOP', private_placement: 'Phát hành riêng lẻ', pending_settlement: 'Cổ phiếu chờ về (T+)',
  pledged: 'Cầm cố / ký quỹ', odd_lot: 'Lô lẻ', core_hold: 'Nắm giữ lõi (không chủ động bán)',
};
const TRADE_TYPES = { buy: 'Mua', sell: 'Bán', adjust: 'Điều chỉnh', edit: 'Sửa trực tiếp' };
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

/** Pure: ratio in percent (15 = +15 cp per 100 cp) → POST /portfolio/adjust body + preview. */
export function buildAdjust({ ratio, reason, note }, { ticker, qty = 0, avgCost = 0 } = {}) {
  const errors = {};
  const pct = parseNumber(ratio);
  if (pct === null) errors.ratio = 'Nhập tỉ lệ, ví dụ 15 (thưởng 15%) hoặc 100 (tách 1:2).';
  else if (!(pct > 0)) errors.ratio = 'Tỉ lệ phải lớn hơn 0.';
  else if (pct > 1000) errors.ratio = 'Tỉ lệ tối đa 1.000%. Kiểm tra lại.';
  if (!ADJUST_REASONS[reason]) errors.reason = 'Chọn loại sự kiện.';
  const n = String(note ?? '').trim();
  if (n.length > 500) errors.note = 'Ghi chú dài quá 500 ký tự.';
  if (Object.keys(errors).length) return { errors };
  const r = pct / 100;
  const body = { ticker, ratio: r, reason };
  if (n) body.note = n;
  return { body, preview: { qty: qty * (1 + r), bonus: qty * r, avgCost: avgCost > 0 ? avgCost / (1 + r) : null } };
}

/** Pure: direct edit → PUT body with only changed values; at least one change. */
export function buildPositionEdit({ qty, avg_cost: avg }, current = {}) {
  const errors = {};
  const q = parseNumber(qty), a = parseNumber(avg);
  if (q !== null && !(Number.isFinite(q) && q > 0)) errors.qty = 'Số lượng phải lớn hơn 0.';
  if (a !== null && !(Number.isFinite(a) && a > 0)) errors.avg_cost = 'Giá vốn phải là số dương, ví dụ 118295.';
  if (Object.keys(errors).length) return { errors };
  const body = {};
  if (q !== null && q !== current.qty) body.qty = q;
  if (a !== null && a !== current.avg_cost) body.avg_cost = a;
  return { body };
}

/** Pure: lock form → PUT body. 0 unlocks everything (reason/date dropped). */
export function buildLock({ locked_qty: lq, locked_reason: reason, locked_until: until }, qty = 0) {
  const errors = {};
  const n = parseNumber(lq);
  if (n === null) errors.locked_qty = 'Nhập số cổ phiếu bị khoá (0 = mở khoá toàn bộ).';
  else if (!(Number.isFinite(n) && n >= 0)) errors.locked_qty = 'Số cổ phiếu khoá phải từ 0 trở lên.';
  else if (qty > 0 && n > qty) errors.locked_qty = `Không thể khoá quá ${fmtPrice(qty)} cp đang nắm.`;
  if (n > 0 && !LOCK_REASONS[reason]) errors.locked_reason = 'Chọn lý do khoá.';
  if (n > 0 && until && !DATE_RE.test(until)) errors.locked_until = 'Chọn ngày hợp lệ.';
  if (Object.keys(errors).length) return { errors };
  const body = { locked_qty: n };
  if (n > 0) {
    body.locked_reason = reason;
    if (until) body.locked_until = until;
  }
  return { body };
}

const enc = (t) => encodeURIComponent(String(t).toUpperCase());

function wire(d, P) {
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  wireSummary(d, summary);
  return { form, summary, submit: form.querySelector('[type="submit"]'), errors: (e) => showFieldErrors(form, summary, P, e) };
}

export function openAdjustDialog({ ticker, position, onSaved = () => {} }) {
  const P = 'adj';
  const qty = position?.qty ?? 0, avgCost = position?.avg_cost ?? 0;
  const d = formDialog(P, `Cổ tức cổ phiếu / tách · ${ticker}`, html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    <p class="muted">Đang nắm <span class="num">${fmtPrice(qty)}</span> cp · giá vốn <span class="num">${fmtPrice(avgCost)}</span>. Dùng sau ngày chốt quyền;
      tổng vốn không đổi.</p>
    <fieldset class="field" data-field="reason"><legend>Loại sự kiện</legend>
      <div class="segmented">${Object.entries(ADJUST_REASONS).map(([k, v], i) => html`<label><input type="radio" name="reason" value="${k}"${i === 0 ? html` checked` : ''}> ${v}</label>`)}</div>
      <p class="field-error" id="${P}-reason-err" hidden></p></fieldset>
    ${field(P, 'ratio', 'Tỉ lệ (%)', html`<input id="${P}-ratio" name="ratio" inputmode="decimal" autocomplete="off" required aria-describedby="${P}-ratio-hint ${P}-ratio-err">`,
      '15 = nhận thêm 15 cp cho mỗi 100 cp · 100 = tách 1:2.')}
    <p class="total" aria-live="polite" data-preview></p>
    ${field(P, 'note', 'Ghi chú (tuỳ chọn)', html`<input id="${P}-note" name="note" maxlength="500" autocomplete="off" aria-describedby="${P}-note-err">`)}
    <div class="form-actions"><button class="btn btn--primary" type="submit">Ghi điều chỉnh</button></div></form>`);
  const { form, submit, errors } = wire(d, P);
  const values = () => Object.fromEntries(new FormData(form));
  form.addEventListener('input', () => {
    const { preview } = buildAdjust(values(), { ticker, qty, avgCost });
    form.querySelector('[data-preview]').textContent = preview
      ? `Sau điều chỉnh: ${fmtPrice(preview.qty)} cp (+${fmtPrice(preview.bonus)}) · giá vốn ≈ ${fmtPrice(preview.avgCost)}` : '';
  });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const { body, errors: errs } = buildAdjust(values(), { ticker, qty, avgCost });
    if (errs) { errors(errs); return; }
    errors({});
    const restore = pending(submit, 'Đang ghi…');
    try {
      const r = await post('/api/v1/portfolio/adjust', body);
      d.close();
      toast(`Đã điều chỉnh ${ticker}: ${fmtPrice(r.old_qty)} → ${fmtPrice(r.new_qty)} cp, giá vốn ${fmtPrice(r.old_avg_cost)} → ${fmtPrice(r.new_avg_cost)}.`);
      onSaved();
    } catch (err) {
      errors({ ratio: err?.message || 'Không ghi được điều chỉnh, thử lại sau.' });
    } finally { restore(); }
  });
  d.showModal();
  form.elements.ratio.focus();
  return d;
}

export function openPositionEditDialog({ ticker, position, onSaved = () => {} }) {
  const P = 'pos';
  const r = (x) => (x ? String(Math.round(x)) : '');
  const d = formDialog(P, `Sửa vị thế · ${ticker}`, html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    <p class="muted">Sửa thẳng để khớp với tài khoản chứng khoán. Không tạo lệnh mua/bán; lãi/lỗ đã chốt không đổi.</p>
    <div class="field-row">
      ${field(P, 'qty', 'Số lượng (cp)', html`<input id="${P}-qty" name="qty" inputmode="numeric" autocomplete="off" value="${r(position?.qty)}" aria-describedby="${P}-qty-err">`)}
      ${field(P, 'avg_cost', 'Giá vốn trung bình (đ)', html`<input id="${P}-avg_cost" name="avg_cost" inputmode="decimal" autocomplete="off" value="${r(position?.avg_cost)}" aria-describedby="${P}-avg_cost-err">`)}
    </div>
    <div class="form-actions"><button class="btn btn--primary" type="submit">Lưu vị thế</button></div></form>`);
  const { form, submit, errors } = wire(d, P);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const current = { qty: Math.round(position?.qty ?? 0), avg_cost: Math.round(position?.avg_cost ?? 0) };
    const { body, errors: errs } = buildPositionEdit(Object.fromEntries(new FormData(form)), current);
    if (errs) { errors(errs); return; }
    if (!Object.keys(body).length) { d.close(); return; }
    errors({});
    const restore = pending(submit, 'Đang lưu…');
    try {
      const res = await request(`/api/v1/portfolio/positions/${enc(ticker)}`, { method: 'PUT', body });
      d.close();
      toast(`Đã sửa ${ticker}: ${fmtPrice(res.qty)} cp, giá vốn ${fmtPrice(res.avg_cost)}.`);
      onSaved();
    } catch (err) {
      errors({ qty: err?.message || 'Không lưu được, thử lại sau.' });
    } finally { restore(); }
  });
  d.showModal();
  form.elements.qty.focus();
  return d;
}

export function openLockDialog({ ticker, position, onSaved = () => {} }) {
  const P = 'lck';
  const qty = position?.qty ?? 0;
  const d = formDialog(P, `Khoá bán · ${ticker}`, html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    <p class="muted" data-current>Đang nắm <span class="num">${fmtPrice(qty)}</span> cp. Đang tải phần đã khoá…</p>
    ${field(P, 'locked_qty', 'Số cổ phiếu không bán được', html`<input id="${P}-locked_qty" name="locked_qty" inputmode="numeric" autocomplete="off" value="0"
      aria-describedby="${P}-locked_qty-hint ${P}-locked_qty-err">`, '0 = mở khoá toàn bộ.')}
    <div class="field-row">
      ${field(P, 'locked_reason', 'Lý do', html`<select id="${P}-locked_reason" name="locked_reason" aria-describedby="${P}-locked_reason-err">
        ${Object.entries(LOCK_REASONS).map(([k, v]) => html`<option value="${k}">${v}</option>`)}</select>`)}
      ${field(P, 'locked_until', 'Dự kiến mở khoá', html`<input id="${P}-locked_until" name="locked_until" type="date" aria-describedby="${P}-locked_until-err">`)}
    </div>
    <div class="form-actions"><button class="btn btn--primary" type="submit">Lưu khoá bán</button></div></form>`);
  const { form, submit, errors } = wire(d, P);
  (async () => {
    const cur = form.querySelector('[data-current]');
    try {
      const res = await get('/api/v1/readmodel/dashboard/portfolio/trades');
      const p = (res.positions ?? []).find((x) => x.ticker === ticker);
      if (p?.locked_qty > 0) {
        form.elements.locked_qty.value = String(Math.round(p.locked_qty));
        if (LOCK_REASONS[p.locked_reason]) form.elements.locked_reason.value = p.locked_reason;
        if (p.locked_until) form.elements.locked_until.value = String(p.locked_until).slice(0, 10);
        cur.textContent = `Đang nắm ${fmtPrice(qty)} cp · đang khoá ${fmtPrice(p.locked_qty)} cp, bán được ${fmtPrice(p.sellable_qty)} cp.`;
      } else {
        cur.textContent = `Đang nắm ${fmtPrice(qty)} cp · chưa khoá phần nào.`;
      }
    } catch {
      cur.textContent = `Đang nắm ${fmtPrice(qty)} cp. Chưa tải được phần đã khoá; lưu sẽ ghi đè.`;
    }
  })();
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const { body, errors: errs } = buildLock(Object.fromEntries(new FormData(form)), qty);
    if (errs) { errors(errs); return; }
    errors({});
    const restore = pending(submit, 'Đang lưu…');
    try {
      const res = await request(`/api/v1/portfolio/positions/${enc(ticker)}`, { method: 'PUT', body });
      d.close();
      toast(res.locked_qty > 0
        ? `${ticker}: khoá ${fmtPrice(res.locked_qty)} cp, còn bán được ${fmtPrice(res.qty - res.locked_qty)} cp.`
        : `${ticker}: đã mở khoá toàn bộ.`);
      onSaved();
    } catch (err) {
      errors({ locked_qty: err?.message || 'Không lưu được, thử lại sau.' });
    } finally { restore(); }
  });
  d.showModal();
  form.elements.locked_qty.focus();
  return d;
}

/** Pure: trade history rows → list. */
export function historyView(items) {
  if (!items?.length) return html`<p class="muted">Chưa có giao dịch nào được ghi.</p>`;
  return html`<ol class="journal">${items.map((t) => html`<li><div><b>${TRADE_TYPES[t.trade_type] ?? t.trade_type}</b>
      <span class="muted">${fmtDate(t.traded_at)}</span>
      ${t.trade_type === 'adjust' ? html`<span class="num">+${fmtPrice(t.qty)} cp</span>` : html`<span class="num">${fmtPrice(t.qty)} cp × ${fmtPrice(t.price)}</span>`}
      ${t.realized_pnl != null ? html`<span class="chg ${t.realized_pnl > 0 ? 'up' : t.realized_pnl < 0 ? 'down' : 'ref'} num">${t.realized_pnl > 0 ? '+' : ''}${fmtPrice(t.realized_pnl)} đ</span>` : ''}</div>
    ${t.note ? html`<p>${t.note}</p>` : ''}</li>`)}</ol>`;
}

export async function openHistory(button, ticker) {
  const restore = pending(button, 'Đang tải…');
  try {
    const res = await get(`/api/v1/portfolio/trades?ticker=${enc(ticker)}&limit=50`);
    openDialog({ title: `Lịch sử giao dịch · ${ticker}`, body: historyView(res.items), drawer: true });
  } catch (err) {
    toast(err?.message || 'Không tải được lịch sử giao dịch.', { error: true });
  } finally { restore(); }
}

/** Pure: sizing preview (advisory) for the BUY dialog. `portfolio_pct_after` is already in %. */
export function sizingView(s) {
  if (!s) return '';
  if (s.cap_reason === 'averaging_down_blocked') {
    return html`<div class="advice"><p><b>Không nên mua thêm lúc này.</b></p>${(s.warnings ?? []).map((w) => html`<p>${w}</p>`)}</div>`;
  }
  const CAP = { risk: 'mức rủi ro mỗi lệnh', concentration: 'giới hạn tỉ trọng một mã', cash: 'tiền mặt khả dụng', invalid: 'dữ liệu chưa hợp lệ' };
  return html`<div class="advice"><p>Khối lượng tối đa gợi ý: <b class="num">${fmtPrice(s.max_qty)} cp</b> (≈ ${fmtPrice(s.max_value_vnd)} đ,
      ${fmtNumber(s.portfolio_pct_after, 1)}% tài sản sau lệnh).</p>
    <p class="muted">Mức sai ${fmtPrice(s.stop_price)} (${s.stop_source === 'thesis' ? 'theo kế hoạch' : 'mặc định'}) · rủi ro tối đa ${fmtPrice(s.risk_budget_vnd)} đ
      (${fmtPct(s.risk_per_trade_pct, { sign: false })} tài sản) · giới hạn bởi ${CAP[s.cap_reason] ?? s.cap_reason}.</p>
    ${s.cash_known ? '' : html`<p class="muted">Tiền mặt là ước tính — con số có thể thấp hơn thực tế.</p>`}
    ${[...(s.warnings ?? []), s.pyramiding_note, s.sector_note].filter(Boolean).map((w) => html`<p>${w}</p>`)}
    <p class="footnote">Tính theo quy tắc rủi ro đã đặt — tham khảo, không chặn lệnh.</p></div>`;
}
