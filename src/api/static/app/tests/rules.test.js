// node --test — invalidation status rows on the ticker plan card and the "Luật định lượng" editor.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { ApiError } from '../js/core/api.js';
import { invalidationView, planView } from '../js/screens/ticker/view.js';
import { buildRule, describeCondition, PRESETS, presetInputsView, rulesBody, rulesListView, saveRules } from '../js/screens/ticker/rules-dialog.js';

const PLAN = { id: 3, title: 'FPT', light: 'xanh', summary: null, reasons: [], entry_price: 118000, stop_price: 108000, target_price: 138000,
  review_by: null, checked_at: null,
  invalidation_rules: [{ label: 'Giá Close dưới MA200', condition: { type: 'price_vs_ma', window: 200, side: 'below' } }],
  invalidation: [
    { label: 'Giá Close dưới MA200', source: 'rule', quantified: true, status: 'triggered', summary: '“Giá Close dưới MA200”: đã chạm <hôm nay>.', detail: ['Close 101.000 · MA200 104.500'] },
    { label: 'Giảm 20% từ đỉnh', source: 'rule', quantified: true, status: 'not_triggered', summary: 'Cách đỉnh −8%.', detail: [] },
    { label: 'Lợi nhuận quý tăng', source: 'assumption', quantified: false, status: 'unquantified', summary: 'chưa định lượng', detail: [] },
    { label: 'P/E cao', source: 'rule', quantified: true, status: 'unknown', summary: 'Thiếu số liệu P/E.', detail: [] },
  ] };

test('invalidation rows: word for every status, --down only on triggered, escaped, editor button with count', () => {
  const out = String(invalidationView(PLAN));
  assert.match(out, /inval-status inval-status--hit">Đã chạm điều kiện<\/span>[\s\S]*Giá Close dưới MA200[\s\S]*đã chạm &lt;hôm nay&gt;[\s\S]*Close 101\.000/);
  assert.match(out, /inval-status--ok">Chưa chạm<\/span>/);
  assert.match(out, /inval-status--none">Chưa định lượng<\/span>[\s\S]*từ giả định của Plan/);
  assert.match(out, /inval-status--none">Chưa đủ số liệu<\/span>/);
  assert.equal((out.match(/inval-status--hit/g) ?? []).length, 1);
  assert.match(out, /data-plan-rules>Luật định lượng \(1\)<\/button>/);
  assert.match(String(planView('FPT', { plan: PLAN, evidence: null })), /Khi nào Plan sai\?/);
});

test('invalidation: stored rules without a check today, and no rules at all', () => {
  const pending = String(invalidationView({ ...PLAN, invalidation: null }));
  assert.match(pending, /Chưa kiểm hôm nay<\/span><div><b>Giá Close dưới MA200/);
  const none = String(invalidationView({ ...PLAN, invalidation_rules: [], invalidation: null }));
  assert.match(none, /Chưa có luật định lượng/);
  assert.match(none, /data-plan-rules>Luật định lượng<\/button>/);
});

test('buildRule: each preset produces the exact stats.conditions JSON', () => {
  assert.deepEqual(buildRule('ma50', {}).rule, { label: 'Giá Close dưới MA50', condition: { type: 'price_vs_ma', window: 50, side: 'below' } });
  assert.deepEqual(buildRule('ma200', { label: '  Mất MA200 ' }).rule, { label: 'Mất MA200', condition: { type: 'price_vs_ma', window: 200, side: 'below' } });
  assert.deepEqual(buildRule('drawdown', { pct: '20' }).rule,
    { label: 'Giá thấp hơn đỉnh 250 phiên từ 20% trở lên', condition: { type: 'drawdown_from_high', window: 250, op: 'lte', threshold: -0.2 } });
  assert.deepEqual(buildRule('return', { sessions: '20', pct: '15' }).rule,
    { label: 'Lợi nhuận 20 phiên gần nhất từ −15% trở xuống', condition: { type: 'return_over', lookback: 20, op: 'lte', threshold: -0.15 } });
  assert.deepEqual(buildRule('rsi', { low: '0', high: '30' }).rule,
    { label: 'RSI(14) trong khoảng 0–30', condition: { type: 'rsi_band', window: 14, low: 0, high: 30 } });
  assert.deepEqual(buildRule('pe', { pct: '80' }).rule,
    { label: 'P/E cao hơn 80% số quý trong 40 quý gần nhất', condition: { type: 'valuation_percentile', field: 'pe', lookback: 40, op: 'gte', threshold: 0.8 } });
  assert.equal(buildRule('drawdown', { pct: '12,5' }).rule.condition.threshold, -0.125);
});

test('buildRule: numeric validation per preset, unknown preset, long label', () => {
  assert.ok(buildRule('drawdown', { pct: '' }).errors.pct);
  assert.ok(buildRule('drawdown', { pct: '150' }).errors.pct);
  assert.ok(buildRule('drawdown', { pct: '-5' }).errors.pct);
  assert.deepEqual(Object.keys(buildRule('return', { sessions: '2,5', pct: 'abc' }).errors).sort(), ['pct', 'sessions']);
  assert.match(buildRule('rsi', { low: '70', high: '30' }).errors.high, /lớn hơn hoặc bằng/);
  assert.ok(buildRule('rsi', { low: '0', high: '101' }).errors.high);
  assert.ok(buildRule('pe', { pct: '120' }).errors.pct);
  assert.ok(buildRule('free_text', {}).errors.preset);
  assert.ok(buildRule('ma50', { label: 'x'.repeat(201) }).errors.label);
});

test('rules body, descriptions and editor views (escaped, one delete per rule, numeric inputs only)', () => {
  const rules = [buildRule('ma50', { label: '<b>MA50</b>' }).rule, buildRule('drawdown', { pct: '20' }).rule];
  assert.deepEqual(rulesBody(rules), { rules: [
    { label: '<b>MA50</b>', condition: { type: 'price_vs_ma', window: 50, side: 'below' } },
    { label: 'Giá thấp hơn đỉnh 250 phiên từ 20% trở lên', condition: { type: 'drawdown_from_high', window: 250, op: 'lte', threshold: -0.2 } },
  ] });
  const list = String(rulesListView(rules));
  assert.match(list, /&lt;b&gt;MA50&lt;\/b&gt;[\s\S]*Close dưới MA50/);
  assert.doesNotMatch(list, /<b>MA50<\/b>/);
  assert.match(list, /data-rule-del="0"[\s\S]*data-rule-del="1"/);
  assert.match(String(rulesListView([])), /Chưa có luật nào/);
  assert.equal(describeCondition({ type: 'drawdown_from_high', window: 250, op: 'lte', threshold: -0.2 }), 'Cách đỉnh 250 phiên ≤ −20%');
  assert.equal(describeCondition({ type: 'and', conditions: [] }), 'Điều kiện kết hợp');
  assert.equal(describeCondition(null), 'Điều kiện không đọc được.');
  for (const k of Object.keys(PRESETS)) assert.doesNotMatch(String(presetInputsView(k)), /textarea|type="text"/);
  assert.match(String(presetInputsView('return')), /name="sessions"[\s\S]*name="pct"/);
});

test('saveRules: PUT body, 422 INVALID_RULE message inline, other errors', async () => {
  const calls = [];
  const ok = await saveRules(3, [buildRule('ma50').rule], { requestImpl: async (path, opts) => {
    calls.push([path, opts]);
    return { data: { thesis_id: 3, ticker: 'FPT', rules: [{ label: 'Giá Close dưới MA50', condition: { type: 'price_vs_ma', window: 50, side: 'below' } }] } };
  } });
  assert.deepEqual(calls, [['/api/v2/theses/3/invalidation-rules', { method: 'PUT', body: { rules: [{ label: 'Giá Close dưới MA50',
    condition: { type: 'price_vs_ma', window: 50, side: 'below' } }] } }]]);
  assert.equal(ok.rules.length, 1);
  const bad = await saveRules(3, [], { requestImpl: async () => { throw new ApiError(422, 'Luật thứ 2: tên luật có từ ngữ dự báo.', { code: 'INVALID_RULE' }); } });
  assert.deepEqual(bad, { error: 'Luật thứ 2: tên luật có từ ngữ dự báo.', invalid: true });
  const down = await saveRules(3, [], { requestImpl: async () => { throw new ApiError(409, 'Thesis đã đóng.'); } });
  assert.equal(down.error, 'Thesis đã đóng.');
});
