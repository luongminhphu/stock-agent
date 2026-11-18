// rules-dialog.js — "Luật định lượng" for one Plan (thesis): the owner's quantified
// invalidation rules ("khi nào tôi sai?"), built only from presets with numeric inputs.
//   save:  PUT    /api/v2/theses/{id}/invalidation-rules {rules: [{label, condition}]}
//          422 {code: "INVALID_RULE", message} → message shown inline
//   clear: DELETE /api/v2/theses/{id}/invalidation-rules (after a confirmation)
// No free-text condition input: every condition is stats.conditions JSON built here.
import { request } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { toast } from '../../components/feedback.js';
import { confirmDialog, field, formDialog, parseNumber, pending, showFieldErrors, wireSummary } from '../../components/form-field.js';

const P = 'rul';
export const MAX_RULES = 10; // mirrors thesis.invalidation_rules.MAX_RULES
const MAX_LABEL = 200;
const fmtN = (n) => String(n).replace('.', ',');

/**
 * Presets → stats.conditions JSON. `inputs` = numeric fields shown for the preset,
 * `build(v)` gets the parsed numbers and returns {condition, label} or {errors}.
 */
export const PRESETS = {
  ma50: {
    title: 'Giá Close dưới MA50',
    inputs: [],
    build: () => ({ condition: { type: 'price_vs_ma', window: 50, side: 'below' }, label: 'Giá Close dưới MA50' }),
  },
  ma200: {
    title: 'Giá Close dưới MA200',
    inputs: [],
    build: () => ({ condition: { type: 'price_vs_ma', window: 200, side: 'below' }, label: 'Giá Close dưới MA200' }),
  },
  drawdown: {
    title: 'Giá giảm từ đỉnh 250 phiên',
    inputs: [{ id: 'pct', label: 'Giảm từ đỉnh ít nhất (%)', hint: 'Ví dụ 20 nghĩa là thấp hơn đỉnh 250 phiên từ 20% trở lên.', value: '20' }],
    build: ({ pct }) => {
      if (!(pct > 0 && pct <= 100)) return { errors: { pct: 'Nhập số % từ 0 đến 100, ví dụ 20.' } };
      return {
        condition: { type: 'drawdown_from_high', window: 250, op: 'lte', threshold: -pct / 100 },
        label: `Giá thấp hơn đỉnh 250 phiên từ ${fmtN(pct)}% trở lên`,
      };
    },
  },
  return: {
    title: 'Lợi nhuận N phiên giảm quá X%',
    inputs: [
      { id: 'sessions', label: 'Số phiên (N)', hint: 'Từ 1 đến 500 phiên.', value: '20' },
      { id: 'pct', label: 'Giảm ít nhất (%)', hint: 'Ví dụ 15 nghĩa là lợi nhuận ≤ −15%.', value: '15' },
    ],
    build: ({ sessions, pct }) => {
      const errors = {};
      if (!(Number.isInteger(sessions) && sessions >= 1 && sessions <= 500)) errors.sessions = 'Số phiên là số nguyên từ 1 đến 500.';
      if (!(pct > 0 && pct <= 100)) errors.pct = 'Nhập số % từ 0 đến 100, ví dụ 15.';
      if (Object.keys(errors).length) return { errors };
      return {
        condition: { type: 'return_over', lookback: sessions, op: 'lte', threshold: -pct / 100 },
        label: `Lợi nhuận ${sessions} phiên gần nhất từ −${fmtN(pct)}% trở xuống`,
      };
    },
  },
  rsi: {
    title: 'RSI(14) nằm trong một khoảng',
    inputs: [
      { id: 'low', label: 'RSI từ', hint: '0 đến 100.', value: '0' },
      { id: 'high', label: 'RSI đến', hint: '0 đến 100.', value: '30' },
    ],
    build: ({ low, high }) => {
      const errors = {};
      const ok = (v) => v !== null && !Number.isNaN(v) && v >= 0 && v <= 100;
      if (!ok(low)) errors.low = 'Nhập số từ 0 đến 100.';
      if (!ok(high)) errors.high = 'Nhập số từ 0 đến 100.';
      if (!errors.low && !errors.high && low > high) errors.high = 'Mức trên phải lớn hơn hoặc bằng mức dưới.';
      if (Object.keys(errors).length) return { errors };
      return { condition: { type: 'rsi_band', window: 14, low, high }, label: `RSI(14) trong khoảng ${fmtN(low)}–${fmtN(high)}` };
    },
  },
  pe: {
    title: 'P/E cao so với lịch sử của chính mã',
    inputs: [{ id: 'pct', label: 'P/E cao hơn bao nhiêu % số quý', hint: 'Trong 40 quý gần nhất; ví dụ 80.', value: '80' }],
    build: ({ pct }) => {
      if (!(pct >= 0 && pct <= 100)) return { errors: { pct: 'Nhập số % từ 0 đến 100, ví dụ 80.' } };
      return {
        condition: { type: 'valuation_percentile', field: 'pe', lookback: 40, op: 'gte', threshold: pct / 100 },
        label: `P/E cao hơn ${fmtN(pct)}% số quý trong 40 quý gần nhất`,
      };
    },
  },
};

/** Pure: preset key + raw form values ({pct, sessions, low, high, label}) → {rule} or {errors}. */
export function buildRule(key, values = {}) {
  const preset = PRESETS[key];
  if (!preset) return { errors: { preset: 'Chọn một loại luật.' } };
  const nums = {};
  const errors = {};
  for (const inp of preset.inputs) {
    const v = parseNumber(values[inp.id]);
    if (v === null || Number.isNaN(v)) errors[inp.id] = 'Nhập một con số.';
    nums[inp.id] = v;
  }
  // Range checks run on what did parse, so every bad field is reported in one pass.
  const built = preset.build(nums);
  if (built.errors || Object.keys(errors).length) return { errors: { ...built.errors, ...errors } };
  const label = String(values.label ?? '').trim() || built.label;
  if (label.length > MAX_LABEL) return { errors: { label: `Tên luật tối đa ${MAX_LABEL} ký tự.` } };
  return { rule: { label, condition: built.condition } };
}

/** Pure: the PUT body for a list of rules (each sent exactly as stored or built). */
export const rulesBody = (rules) => ({ rules: rules.map((r) => ({ label: r.label, condition: r.condition })) });

/** Short Vietnamese description of a stored condition (display only). */
export function describeCondition(c) {
  if (!c) return 'Điều kiện không đọc được.';
  const pct = (v) => `${v < 0 ? '−' : ''}${fmtN(Math.round(Math.abs(v) * 1000) / 10)}%`;
  const cmp = (op) => (op === 'gte' ? '≥' : '≤');
  switch (c.type) {
    case 'price_vs_ma': return `Close ${c.side === 'below' ? 'dưới' : 'trên'} MA${c.window}`;
    case 'drawdown_from_high': return `Cách đỉnh ${c.window ?? 250} phiên ${cmp(c.op)} ${pct(c.threshold)}`;
    case 'return_over': return `Lợi nhuận ${c.lookback} phiên ${cmp(c.op)} ${pct(c.threshold)}`;
    case 'rsi_band': return `RSI(${c.window ?? 14}) từ ${fmtN(c.low)} đến ${fmtN(c.high)}`;
    case 'valuation_percentile': return `${c.field === 'pb' ? 'P/B' : 'P/E'} ở phân vị ${cmp(c.op)} ${pct(c.threshold)} (${c.lookback ?? 20} quý)`;
    case 'volume_ratio': return `Khối lượng ${cmp(c.op)} ${fmtN(c.threshold)} lần trung bình ${c.window ?? 20} phiên`;
    case 'market_regime': return `VN-Index ${c.regime === 'below_ma' ? 'dưới' : 'trên'} MA${c.window ?? 200}`;
    case 'and': case 'or': case 'not': return 'Điều kiện kết hợp';
    default: return 'Điều kiện khác';
  }
}

/** Pure view: the current (unsaved) list with one delete button per rule. */
export function rulesListView(rules) {
  if (!rules.length) return html`<p class="muted">Chưa có luật nào. Lưu danh sách trống sẽ xoá hết luật.</p>`;
  return html`<ol class="rule-list">${rules.map((r, i) => html`<li><div><b>${r.label}</b><small class="muted">${describeCondition(r.condition)}</small></div>
    <button class="btn btn--quiet" type="button" data-rule-del="${i}" aria-label="Xoá luật ${r.label}">Xoá</button></li>`)}</ol>`;
}

/** Pure view: numeric inputs for the chosen preset. */
export function presetInputsView(key) {
  const preset = PRESETS[key];
  if (!preset?.inputs.length) return html`<p class="hint">Luật này không cần thông số.</p>`;
  return html`<div class="field-row">${preset.inputs.map((inp) => field(P, inp.id, inp.label,
    html`<input id="${P}-${inp.id}" name="${inp.id}" inputmode="decimal" autocomplete="off" value="${inp.value}" aria-describedby="${P}-${inp.id}-hint ${P}-${inp.id}-err">`,
    inp.hint))}</div>`;
}

/**
 * Save the whole list. Returns {rules} on success or {error} (Vietnamese) on failure; a 422
 * INVALID_RULE carries the domain's own message. `requestImpl` is for tests.
 */
export async function saveRules(thesisId, rules, { requestImpl = request } = {}) {
  try {
    const res = await requestImpl(`/api/v2/theses/${thesisId}/invalidation-rules`, { method: 'PUT', body: rulesBody(rules) });
    return { rules: res?.data?.rules ?? rules };
  } catch (err) {
    if (err?.status === 422) return { error: err.message || 'Luật chưa hợp lệ.', invalid: true };
    return { error: err?.message || 'Không lưu được luật định lượng.' };
  }
}

/** Open the editor for `plan` = {id, invalidation_rules}. */
export function openRulesDialog({ ticker, plan, onSaved = () => {} }) {
  let rules = (plan.invalidation_rules ?? []).map((r) => ({ label: r.label, condition: r.condition }));
  const first = Object.keys(PRESETS)[0];
  const d = formDialog(P, `Luật định lượng · ${ticker}`, html`<div class="in form">
    <p class="hint">Mỗi luật là một điều kiện bằng số liệu; hệ thống kiểm sau mỗi phiên và báo “Đã chạm điều kiện” khi đúng. Đây là điều kiện bạn tự đặt, không phải tín hiệu mua bán.</p>
    <div data-list></div>
    <form class="form rule-add" novalidate aria-labelledby="${P}-add-h">
      <h3 id="${P}-add-h">Thêm luật</h3>
      <div class="error-summary" role="alert" tabindex="-1" hidden></div>
      ${field(P, 'preset', 'Loại luật', html`<select id="${P}-preset" name="preset" aria-describedby="${P}-preset-err">
        ${Object.entries(PRESETS).map(([k, v]) => html`<option value="${k}">${v.title}</option>`)}</select>`)}
      <div data-inputs>${presetInputsView(first)}</div>
      ${field(P, 'label', 'Tên luật (tuỳ chọn)', html`<input id="${P}-label" name="label" maxlength="${MAX_LABEL}" autocomplete="off"
        aria-describedby="${P}-label-hint ${P}-label-err">`, 'Bỏ trống → dùng tên mô tả sẵn.')}
      <div class="form-actions"><button class="btn" type="submit">Thêm vào danh sách</button></div>
    </form>
    <p class="field-error" role="alert" hidden data-save-err></p>
    <div class="form-actions"><button class="btn btn--primary" type="button" data-save>Lưu luật</button>
      ${plan.invalidation_rules?.length ? html`<button class="btn btn--danger" type="button" data-clear>Xoá tất cả luật</button>` : ''}</div>
  </div>`);
  const list = d.querySelector('[data-list]');
  const form = d.querySelector('form');
  const summary = form.querySelector('.error-summary');
  const saveErr = d.querySelector('[data-save-err]');
  const saveBtn = d.querySelector('[data-save]');
  wireSummary(d, summary);

  const draw = () => render(list, rulesListView(rules));
  const showSaveError = (msg) => { saveErr.hidden = !msg; saveErr.textContent = msg ?? ''; };
  draw();

  form.preset.addEventListener('change', () => {
    render(d.querySelector('[data-inputs]'), presetInputsView(form.preset.value));
    showFieldErrors(form, summary, P, {});
  });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(form));
    if (rules.length >= MAX_RULES) { showFieldErrors(form, summary, P, { preset: `Tối đa ${MAX_RULES} luật cho một Plan.` }); return; }
    const { rule, errors } = buildRule(v.preset, v);
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    showFieldErrors(form, summary, P, {});
    rules = [...rules, rule];
    form.label.value = '';
    draw();
    showSaveError(null);
    list.querySelector('.rule-list li:last-child button')?.focus();
  });
  list.addEventListener('click', (e) => {
    const b = e.target.closest('[data-rule-del]');
    if (!b) return;
    const i = Number(b.dataset.ruleDel);
    rules = rules.filter((_, j) => j !== i);
    draw();
    (list.querySelector(`[data-rule-del="${Math.min(i, rules.length - 1)}"]`) ?? form.preset).focus();
  });
  saveBtn.addEventListener('click', async () => {
    showSaveError(null);
    const restore = pending(saveBtn, 'Đang lưu…');
    const res = await saveRules(plan.id, rules);
    restore();
    if (res.error) { showSaveError(res.error); return; }
    d.close();
    toast(rules.length ? `Đã lưu ${rules.length} luật định lượng cho ${ticker}.` : `Đã xoá luật định lượng của ${ticker}.`);
    onSaved();
  });
  d.querySelector('[data-clear]')?.addEventListener('click', () => {
    confirmDialog({
      prefix: `${P}c`,
      title: `Xoá mọi luật định lượng · ${ticker}?`,
      body: html`<p>Plan sẽ quay về tự kiểm theo các giả định đã chọn khi lập Plan.</p>`,
      confirmLabel: 'Xoá tất cả',
      pendingLabel: 'Đang xoá…',
      onConfirm: async () => {
        await request(`/api/v2/theses/${plan.id}/invalidation-rules`, { method: 'DELETE' });
        d.close();
        toast(`Đã xoá luật định lượng của ${ticker}.`);
        onSaved();
      },
    });
  });
  d.showModal();
  form.preset.focus();
  return d;
}
