// node --test — plan create / edit validation and the suggestion view.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { buildPlan, buildPlanPatch, suggestionView } from '../js/screens/plans/plan-dialog.js';

test('buildPlan: body with levels, chosen beliefs, free belief, event', () => {
  const { body } = buildPlan({ ticker: ' fpt ', entry: '124.600', stop: '108.000', target: '138.000', review_by: '2027-05-01',
    checks: ['trend_up', 'cheap'], belief: ' Lợi nhuận quý tăng ', event: 'ĐHCĐ', event_date: '2026-11-18', title: '' });
  assert.deepEqual(body, { ticker: 'FPT', entry_price: 124600, stop_price: 108000, target_price: 138000, review_by: '2027-05-01',
    beliefs: [{ text: '', check_key: 'trend_up' }, { text: '', check_key: 'cheap' }, { text: 'Lợi nhuận quý tăng', check_key: null }],
    events: [{ text: 'ĐHCĐ', expected_date: '2026-11-18' }] });
  assert.deepEqual(buildPlan({ ticker: 'VNM', checks: [] }).body, { ticker: 'VNM', beliefs: [], events: [] });
});

test('buildPlan: stop below entry, target above entry, valid ticker, event text', () => {
  const e = buildPlan({ ticker: 'FPT CORP', entry: '100', stop: '120', target: '90', event_date: '2026-11-18', checks: [] }).errors;
  assert.deepEqual(Object.keys(e).sort(), ['event', 'stop', 'target', 'ticker']);
  assert.match(e.stop, /thấp hơn Entry/);
  assert.ok(buildPlan({ ticker: 'FPT', entry: '-5', checks: [] }).errors.entry);
});

test('buildPlanPatch: only changed fields, stop → stop_loss, name required', () => {
  const plan = { id: 3, title: 'FPT', entry_price: 118000, stop_price: 108000, target_price: 138000 };
  assert.deepEqual(buildPlanPatch({ title: 'FPT', entry: '118000', stop: '110.000', target: '138000' }, plan).body, { stop_loss: 110000 });
  assert.deepEqual(buildPlanPatch({ title: 'FPT', entry: '118000', stop: '108000', target: '138000' }, plan).body, {});
  assert.ok(buildPlanPatch({ title: ' ', entry: '', stop: '', target: '' }, plan).errors.title);
  assert.ok(buildPlanPatch({ title: 'x', entry: '118000', stop: '120000', target: '' }, plan).errors.stop);
});

test('suggestion view: prefilled levels, notes, belief status chips', () => {
  const out = String(suggestionView({ ticker: 'FPT', entry_price: 124600, stop_price: 107300, stop_note: 'sâu hơn mức sụt <thường gặp> 20%',
    target_price: 136100, target_note: 'trung vị tiền lệ', review_by: '2027-05-16', episodes: 14,
    templates: [{ key: 'trend_up', label: 'Xu hướng còn đi lên', explain: 'Giá trên MA50', now: 'sai' }, { key: 'x', label: 'Khác', explain: '', now: 'tu_kiem' }] }));
  assert.match(out, /Gợi ý từ 14 đợt Base rate của FPT/);
  assert.match(out, /name="entry"[^>]*value="124600"/);
  assert.match(out, /sâu hơn mức sụt &lt;thường gặp&gt; 20%/);
  assert.match(out, /Xu hướng còn đi lên[\s\S]*chip--bad">đang sai/);
  assert.match(out, /chip--none">chưa rõ/);
  assert.match(out, /value="2027-05-16"/);
});
