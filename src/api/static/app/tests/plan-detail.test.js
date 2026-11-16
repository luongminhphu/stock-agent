// node --test — plan details: belief / event builders, AI views, closed list, check message.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { buildBelief, buildEvent, checkMessage, closedListView, detailView, explainView, reviewView } from '../js/screens/plans/plan-detail.js';

test('belief: create body, patch only changes, required text', () => {
  assert.deepEqual(buildBelief({ description: ' Lãi quý tăng ', status: 'pending', note: '' }).body, { description: 'Lãi quý tăng', status: 'pending' });
  const cur = { id: 1, description: 'Lãi quý tăng', status: 'pending', note: null };
  assert.deepEqual(buildBelief({ description: 'Lãi quý tăng', status: 'valid', note: '' }, cur).body, { status: 'valid' });
  assert.deepEqual(buildBelief({ description: 'Lãi quý tăng', status: 'pending', note: 'BCTC' }, cur).body, { note: 'BCTC' });
  assert.match(buildBelief({ description: ' ', status: 'pending' }).errors.description, /Ghi nội dung/);
  assert.ok(buildBelief({ description: 'x', status: 'maybe' }).errors.status);
});

test('event: date → midnight datetime, unchanged date not resent', () => {
  assert.deepEqual(buildEvent({ description: 'ĐHCĐ', status: 'pending', expected_date: '2026-12-05', note: '' }).body,
    { description: 'ĐHCĐ', status: 'pending', expected_date: '2026-12-05T00:00:00' });
  const cur = { id: 2, description: 'ĐHCĐ', status: 'pending', expected_date: '2026-12-05T00:00:00', note: null };
  assert.deepEqual(buildEvent({ description: 'ĐHCĐ', status: 'triggered', expected_date: '2026-12-05', note: '' }, cur).body, { status: 'triggered' });
  assert.deepEqual(buildEvent({ description: 'ĐHCĐ', status: 'pending', expected_date: '2026-12-09', note: '' }, cur).body, { expected_date: '2026-12-09T00:00:00' });
  assert.ok(buildEvent({ description: 'x', status: 'pending', expected_date: '05/12/2026' }).errors.expected_date);
});

test('detail view: escaped beliefs with status chips, labelled AI buttons, danger delete', () => {
  const out = String(detailView({ entry_price: 118000, stop_loss: 108000, target_price: null, created_at: '2026-10-01T00:00:00Z',
    assumptions: [{ id: 21, description: 'Biên <38%>', status: 'invalid', note: null }],
    catalysts: [{ id: 31, description: 'ĐHCĐ', status: 'pending', expected_date: '2026-12-05T00:00:00', note: 'x' }] }));
  assert.match(out, /chip--bad">Đã sai<\/span><span>Biên &lt;38%&gt;/);
  assert.match(out, /data-del-belief="21" aria-label="Xoá điều tôi tin: Biên &lt;38%&gt;"/);
  assert.match(out, /dự kiến 05\/12\/2026/);
  assert.match(out, /Giải thích kế hoạch \(AI\)/);
  assert.match(out, /AI xem lại kế hoạch/);
  assert.match(out, /btn btn--danger" type="button" data-status="delete"/);
  assert.match(out, /Chưa có lần AI xem lại/);
});

test('AI views are labelled; review confidence is not a precedent probability; recommendations actionable', () => {
  const ex = String(explainView({ tom_tat: 'Ổn', vi_sao: ['a'], dieu_can_xem: [], luu_y: '' }));
  assert.match(ex, /class="ai-note"/);
  assert.match(ex, /không phải lời khuyên/);
  const rv = String(reviewView({ verdict: 'BULLISH', confidence: 0.72, reasoning: '<i>ok</i>', risk_signals: ['r'], next_watch_items: [], reviewed_at: '2026-11-12T08:00:00Z', reviewed_price: 123000 },
    [{ id: 61, target_type: 'assumption', target_description: 'Biên', recommended_status: 'invalid', reason: 'giảm' }]));
  assert.match(rv, /Nghiêng tích cực/);
  assert.match(rv, /&lt;i&gt;ok/);
  assert.match(rv, /72% — không phải xác suất từ tiền lệ/);
  assert.match(rv, /data-rec="61" data-action="accept">Áp dụng/);
});

test('closed plans list and check message', () => {
  const out = String(closedListView([{ id: 8, ticker: 'MWG', status: 'invalidated', title: 'KH', closed_at: '2026-09-01T00:00:00Z' }]));
  assert.match(out, /Đã sai/);
  assert.match(out, /data-reopen="8" aria-label="Mở lại kế hoạch MWG"/);
  assert.match(String(closedListView([])), /Chưa có kế hoạch nào đã đóng/);
  assert.equal(checkMessage({ changed: [] }), 'Đã kiểm tra — không kế hoạch nào đổi đèn.');
  assert.equal(checkMessage({ changed: [{ ticker: 'FPT', from: 'xanh', to: 'vang' }] }), 'Đèn đổi: FPT → cần xem lại.');
});
