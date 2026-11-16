// position-dialog.js — open / close a VN30F position in the real book.
// Write paths stay v1 (plan §3.5): POST /api/v1/derivatives/positions and
// POST /api/v1/derivatives/positions/{id}/close. P&L is computed by the backend only.
import { post } from '../../core/api.js';
import { html } from '../../core/escape.js';
import { fmtNumber, fmtPrice } from '../../core/format.js';
import { toast } from '../../components/feedback.js';
import { field, formDialog, parseNumber, pending, showFieldErrors, wireSummary } from '../../components/form-field.js';
import { SERIES } from './view.js';

const SIDE_LABEL = { LONG: 'Mua (Long)', SHORT: 'Bán (Short)' };
const signed = (v) => `${v > 0 ? '+' : ''}${fmtPrice(v)}`;

/** Pure: validate and build POST /positions. `codes` = contract codes currently listed. */
export function buildOpen({ contract, side, qty, price, purpose, note }, codes = []) {
  const errors = {};
  if (!contract || (codes.length && !codes.includes(contract))) errors.contract = 'Chọn hợp đồng.';
  if (!SIDE_LABEL[side]) errors.side = 'Chọn Mua hoặc Bán.';
  const q = parseNumber(qty);
  if (q === null) errors.qty = 'Nhập số hợp đồng.';
  else if (!(Number.isInteger(q) && q >= 1 && q <= 10000)) errors.qty = 'Số hợp đồng là số nguyên từ 1 đến 10.000.';
  const p = parseNumber(price);
  if (p === null) errors.price = 'Nhập giá vào (điểm).';
  else if (!(p > 0)) errors.price = 'Giá vào phải là số dương, ví dụ 1348,5.';
  const n = (note ?? '').trim();
  if (n.length > 1000) errors.note = 'Ghi chú dài quá 1.000 ký tự.';
  if (Object.keys(errors).length) return { errors };
  const body = { contract_code: contract, side, qty: q, entry_price: p, purpose: purpose === 'hedge' ? 'hedge' : 'trade' };
  if (n) body.note = n;
  return { body };
}

/** Pure: validate the exit price for POST /positions/{id}/close. */
export function buildClose({ price }) {
  const p = parseNumber(price);
  if (p === null) return { errors: { price: 'Nhập giá đóng (điểm).' } };
  if (!(p > 0)) return { errors: { price: 'Giá đóng phải là số dương.' } };
  return { body: { exit_price: p } };
}

/**
 * contracts: [{series, code, price}]; hedge: hedge plan or null (offers a one-click prefill:
 * Bán N HĐ <code>, mục đích phòng hộ — the user still confirms).
 */
export function openPositionDialog({ contracts, hedge = null, onSaved = () => {} }) {
  const P = 'dvo';
  const codes = contracts.map((c) => c.code);
  const first = contracts[0];
  const priceOf = (code) => contracts.find((c) => c.code === code)?.price;
  const d = formDialog(P, 'Mở vị thế phái sinh', html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    ${hedge?.contracts_to_short > 0 ? html`<p class="hint">Kế hoạch phòng hộ hiện tại: Bán ${hedge.contracts_to_short} HĐ ${hedge.contract_code}.
      <button class="btn" type="button" data-hedge>Điền theo kế hoạch phòng hộ</button></p>` : ''}
    ${field(P, 'contract', 'Hợp đồng', html`<select id="${P}-contract" name="contract" aria-describedby="${P}-contract-err">${contracts.map((c) =>
      html`<option value="${c.code}">${c.code} · ${SERIES[c.series] ?? c.series}${c.price != null ? ` · ${fmtNumber(c.price, 1)}` : ''}</option>`)}</select>`)}
    <fieldset class="field" data-field="side"><legend>Chiều</legend>
      <div class="segmented">
        <label><input type="radio" name="side" value="LONG" checked> <span aria-hidden="true">▲</span> Mua (Long)</label>
        <label><input type="radio" name="side" value="SHORT"> <span aria-hidden="true">▼</span> Bán (Short)</label>
      </div><p class="field-error" id="${P}-side-err" hidden></p></fieldset>
    <div class="field-row">
      ${field(P, 'qty', 'Số hợp đồng', html`<input id="${P}-qty" name="qty" inputmode="numeric" autocomplete="off" value="1" aria-describedby="${P}-qty-err">`)}
      ${field(P, 'price', 'Giá vào (điểm)', html`<input id="${P}-price" name="price" inputmode="decimal" autocomplete="off"
        value="${first?.price != null ? String(first.price).replace('.', ',') : ''}" aria-describedby="${P}-price-hint ${P}-price-err">`, 'Mặc định là giá hợp đồng mới nhất — sửa theo giá khớp thật.')}
    </div>
    <fieldset class="field" data-field="purpose"><legend>Mục đích</legend>
      <div class="segmented">
        <label><input type="radio" name="purpose" value="trade" checked> Giao dịch</label>
        <label><input type="radio" name="purpose" value="hedge"> Phòng hộ</label>
      </div></fieldset>
    ${field(P, 'note', 'Ghi chú (tuỳ chọn)', html`<textarea id="${P}-note" name="note" rows="2" maxlength="1000" aria-describedby="${P}-note-err"></textarea>`)}
    <div class="form-actions"><button class="btn btn--primary" type="submit">Ghi vị thế</button></div>
  </form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');
  wireSummary(d, summary);
  const sel = form.elements.contract;
  sel.addEventListener('change', () => {
    const p = priceOf(sel.value);
    if (p != null) form.elements.price.value = String(p).replace('.', ',');
  });
  d.querySelector('[data-hedge]')?.addEventListener('click', () => {
    if (codes.includes(hedge.contract_code)) { sel.value = hedge.contract_code; sel.dispatchEvent(new Event('change')); }
    form.querySelector('input[name="side"][value="SHORT"]').checked = true;
    form.querySelector('input[name="purpose"][value="hedge"]').checked = true;
    form.elements.qty.value = String(hedge.contracts_to_short);
    form.elements.qty.focus();
  });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(form));
    const { body, errors } = buildOpen(v, codes);
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    showFieldErrors(form, summary, P, {});
    const restore = pending(submit, 'Đang ghi…');
    try {
      await post('/api/v1/derivatives/positions', body);
      d.close();
      toast(`Đã ghi ${SIDE_LABEL[body.side].toLowerCase()} ${body.qty} HĐ ${body.contract_code} @ ${fmtNumber(body.entry_price, 1)}.`);
      onSaved();
    } catch (err) {
      showFieldErrors(form, summary, P, { price: err?.message || 'Không ghi được vị thế, thử lại sau.' });
    } finally { restore(); }
  });
  d.showModal();
  return d;
}

/** row: a book row (id, contract_code, side, qty, entry_price, mark_price, unrealized_pnl). */
export function openCloseDialog({ row, onSaved = () => {} }) {
  const P = 'dvc';
  const d = formDialog(P, `Đóng vị thế ${row.contract_code}?`, html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    <p>${SIDE_LABEL[row.side] ?? row.side} · ${row.qty} HĐ · giá vào ${fmtNumber(row.entry_price, 1)}${
      row.unrealized_pnl != null ? html` · lãi/lỗ tạm tính <span class="chg ${row.unrealized_pnl > 0 ? 'up' : row.unrealized_pnl < 0 ? 'down' : 'ref'}">${signed(row.unrealized_pnl)} đ</span>` : ''}</p>
    ${field(P, 'price', 'Giá đóng (điểm)', html`<input id="${P}-price" name="price" inputmode="decimal" autocomplete="off"
      value="${row.mark_price != null ? String(row.mark_price).replace('.', ',') : ''}" aria-describedby="${P}-price-hint ${P}-price-err">`, 'Mặc định là giá hợp đồng mới nhất — sửa theo giá khớp thật.')}
    <div class="form-actions"><button class="btn btn--danger" type="submit">Đóng vị thế</button></div>
  </form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');
  wireSummary(d, summary);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const { body, errors } = buildClose({ price: form.elements.price.value });
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    showFieldErrors(form, summary, P, {});
    const restore = pending(submit, 'Đang đóng…');
    try {
      const res = await post(`/api/v1/derivatives/positions/${row.id}/close`, body);
      d.close();
      toast(`Đã đóng ${row.contract_code} @ ${fmtNumber(body.exit_price, 1)}${res?.realized_pnl != null ? ` · lãi/lỗ ${signed(res.realized_pnl)} đ` : ''}.`);
      onSaved();
    } catch (err) {
      showFieldErrors(form, summary, P, { price: err?.message || 'Không đóng được vị thế, thử lại sau.' });
    } finally { restore(); }
  });
  d.showModal();
  d.querySelector('[data-close]').focus(); // safe default for a destructive action
  return d;
}
