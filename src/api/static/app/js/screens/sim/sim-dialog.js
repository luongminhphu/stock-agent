// sim-dialog.js — controls for the VN30F paper-trading simulator (no real orders).
// PUT /api/v1/derivatives/sim sends only changed fields; an empty numeric field sends null,
// which the backend reads as "turn this rule off". POST /api/v1/derivatives/sim/reset wipes
// the simulated trades and P&L curve and stops the simulator (config kept).
import { post, request } from '../../core/api.js';
import { html } from '../../core/escape.js';
import { toast } from '../../components/feedback.js';
import { field, formDialog, parseNumber, pending, showFieldErrors, wireSummary } from '../../components/form-field.js';

export const MODES = { follow: 'Theo Signal (Follow)', fade: 'Đánh ngược Signal (Fade)', auto: 'Tự chọn Book tốt hơn (Auto)' };
const SERIES = { F1M: 'F1M · tháng gần', F2M: 'F2M · tháng sau', F1Q: 'F1Q · quý gần', F2Q: 'F2Q · quý xa' };

// [name, label, max, hint when empty]
const NUMS = [
  ['stop_points', 'Stop-loss (điểm)', 500, 'Để trống = tắt'],
  ['target_points', 'Take-profit (điểm)', 500, 'Để trống = tắt'],
  ['stop_atr', 'Stop-loss theo ATR (×)', 10, 'Để trống = dùng điểm'],
  ['target_atr', 'Take-profit theo ATR (×)', 10, 'Để trống = dùng điểm'],
  ['crowd_atr', 'Lọc đám đông (× ATR)', 10, 'Để trống = tắt'],
  ['alert_margin_pct', 'Alert P&L trên Margin (%)', 500, 'Để trống = tắt'],
];

/** Pure: validate the form values and return only fields that differ from `cfg`. */
export function buildSimConfig(v, cfg = {}) {
  const errors = {};
  const body = {};
  if (v.series && v.series !== cfg.series) {
    if (!SERIES[v.series]) errors.series = 'Chọn Expiry.'; else body.series = v.series;
  }
  if (v.mode && v.mode !== cfg.mode) {
    if (!MODES[v.mode]) errors.mode = 'Chọn Book chính.'; else body.mode = v.mode;
  }
  const q = parseNumber(v.qty);
  if (q === null || !(Number.isInteger(q) && q >= 1 && q <= 1000)) errors.qty = 'Số HĐ là số nguyên từ 1 đến 1.000.';
  else if (q !== cfg.qty) body.qty = q;
  for (const [k, label, max] of NUMS) {
    const n = parseNumber(v[k]);
    if (n !== null && !(n >= 0 && n <= max)) { errors[k] = `${label}: từ 0 đến ${max}, hoặc để trống.`; continue; }
    const next = n || null; // 0 and empty both mean "off"
    if (next !== (cfg[k] || null)) body[k] = next;
  }
  const avoid = v.avoid_round === true || v.avoid_round === 'on';
  if (avoid !== (cfg.avoid_round !== false)) body.avoid_round = avoid;
  return Object.keys(errors).length ? { errors } : { body };
}

const asInput = (x) => (x == null ? '' : String(x).replace('.', ','));

export function openSimConfig({ config: c, onSaved = () => {} }) {
  const P = 'sim';
  const d = formDialog(P, 'Tham số Simulator', html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    <div class="field-row three">
      ${field(P, 'series', 'Expiry', html`<select id="${P}-series" name="series" aria-describedby="${P}-series-err">${Object.entries(SERIES).map(([k, l]) =>
        html`<option value="${k}" ${k === c.series ? 'selected' : ''}>${l}</option>`)}</select>`)}
      ${field(P, 'qty', 'Số HĐ', html`<input id="${P}-qty" name="qty" inputmode="numeric" autocomplete="off" value="${c.qty ?? 1}" aria-describedby="${P}-qty-err">`)}
      ${field(P, 'mode', 'Book chính (gửi Alert)', html`<select id="${P}-mode" name="mode" aria-describedby="${P}-mode-err">${Object.entries(MODES).map(([k, l]) =>
        html`<option value="${k}" ${k === c.mode ? 'selected' : ''}>${l}</option>`)}</select>`)}
    </div>
    <div class="field-row three">${NUMS.map(([k, label, , hint]) => field(P, k, label, html`<input id="${P}-${k}" name="${k}" inputmode="decimal" autocomplete="off"
      value="${asInput(c[k])}" aria-describedby="${P}-${k}-hint ${P}-${k}-err">`, hint))}</div>
    <label class="check"><input type="checkbox" name="avoid_round" ${c.avoid_round !== false ? 'checked' : ''}> Né số tròn khi đặt Stop-loss / Take-profit</label>
    <p class="footnote">Có ATR thì mức theo ATR được dùng thay cho mức theo điểm.</p>
    <div class="form-actions"><button class="btn btn--primary" type="submit">Lưu tham số</button></div>
  </form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');
  wireSummary(d, summary);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const { body, errors } = buildSimConfig(Object.fromEntries(new FormData(form)), c);
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    showFieldErrors(form, summary, P, {});
    if (!Object.keys(body).length) { d.close(); toast('Không có thay đổi nào.'); return; }
    const restore = pending(submit, 'Đang lưu…');
    try {
      await request('/api/v1/derivatives/sim', { method: 'PUT', body });
      d.close();
      toast('Đã lưu tham số Simulator.');
      onSaved();
    } catch (err) {
      showFieldErrors(form, summary, P, { qty: err?.message || 'Không lưu được, thử lại sau.' });
    } finally { restore(); }
  });
  d.showModal();
  return d;
}

/** Start / stop. Stopping closes the simulated open position (exit reason "stopped"). */
export async function toggleSim({ active, button, onSaved = () => {} }) {
  const restore = pending(button, active ? 'Đang tắt…' : 'Đang bật…');
  try {
    await request('/api/v1/derivatives/sim', { method: 'PUT', body: { active: !active } });
    toast(active ? 'Đã tắt Simulator.' : 'Đã bật Simulator — bot quét 5 phút một lần trong giờ giao dịch.');
    onSaved();
  } catch (err) {
    toast(err?.message || 'Không đổi được trạng thái Simulator.', { error: true });
  } finally { restore(); }
}

export function openSimReset({ onSaved = () => {} }) {
  const d = formDialog('simr', 'Xoá kết quả Simulator?', html`<div class="in form">
    <p>Xoá toàn bộ lệnh Simulator và đường P&L của cả hai Book, đồng thời tắt Simulator. Tham số được giữ nguyên. Không hoàn tác được.</p>
    <p class="field-error" role="alert" hidden data-err></p>
    <div class="form-actions"><button class="btn btn--danger" type="button" data-confirm>Xoá kết quả</button></div></div>`);
  const btn = d.querySelector('[data-confirm]');
  btn.addEventListener('click', async () => {
    const restore = pending(btn, 'Đang xoá…');
    try {
      await post('/api/v1/derivatives/sim/reset');
      d.close();
      toast('Đã xoá kết quả Simulator.');
      onSaved();
    } catch (err) {
      const p = d.querySelector('[data-err]');
      p.hidden = false;
      p.textContent = err?.message || 'Không xoá được.';
    } finally { restore(); }
  });
  d.showModal();
  d.querySelector('[data-close]').focus();
  return d;
}
