// node --test — position adjust / edit / lock builders, history and sizing views.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { buildAdjust, buildLock, buildPositionEdit, historyView, sizingView } from '../js/screens/ticker/position-manage.js';

test('adjust: percent → ratio, cost-preserving preview, validation', () => {
  const r = buildAdjust({ ratio: '15', reason: 'stock_dividend', note: ' ĐHCĐ 2026 ' }, { ticker: 'FPT', qty: 1000, avgCost: 115000 });
  assert.deepEqual(r.body, { ticker: 'FPT', ratio: 0.15, reason: 'stock_dividend', note: 'ĐHCĐ 2026' });
  assert.equal(Math.round(r.preview.qty), 1150);
  assert.equal(Math.round(r.preview.avgCost), 100000);
  assert.deepEqual(buildAdjust({ ratio: '100', reason: 'split', note: '' }, { ticker: 'HPG' }).body, { ticker: 'HPG', ratio: 1, reason: 'split' });
  assert.match(buildAdjust({ ratio: '', reason: 'split' }).errors.ratio, /Nhập tỉ lệ/);
  assert.match(buildAdjust({ ratio: '0', reason: 'split' }).errors.ratio, /lớn hơn 0/);
  assert.match(buildAdjust({ ratio: '1500', reason: 'split' }).errors.ratio, /tối đa/);
  assert.ok(buildAdjust({ ratio: '10', reason: 'bonus' }).errors.reason);
});

test('edit: only changed fields, positive numbers', () => {
  const cur = { qty: 1000, avg_cost: 118295 };
  assert.deepEqual(buildPositionEdit({ qty: '1.200', avg_cost: '118295' }, cur).body, { qty: 1200 });
  assert.deepEqual(buildPositionEdit({ qty: '1000', avg_cost: '118295' }, cur).body, {});
  assert.deepEqual(buildPositionEdit({ qty: '', avg_cost: '117000' }, cur).body, { avg_cost: 117000 });
  assert.ok(buildPositionEdit({ qty: '-1', avg_cost: 'abc' }, cur).errors.qty);
  assert.ok(buildPositionEdit({ qty: '-1', avg_cost: 'abc' }, cur).errors.avg_cost);
});

test('lock: 0 unlocks, reason required when locking, cannot exceed holding', () => {
  assert.deepEqual(buildLock({ locked_qty: '0', locked_reason: 'esop', locked_until: '2027-01-01' }, 1000).body, { locked_qty: 0 });
  assert.deepEqual(buildLock({ locked_qty: '200', locked_reason: 'esop', locked_until: '2027-01-15' }, 1000).body,
    { locked_qty: 200, locked_reason: 'esop', locked_until: '2027-01-15' });
  assert.deepEqual(buildLock({ locked_qty: '200', locked_reason: 'odd_lot', locked_until: '' }, 1000).body, { locked_qty: 200, locked_reason: 'odd_lot' });
  assert.match(buildLock({ locked_qty: '2000', locked_reason: 'esop' }, 1000).errors.locked_qty, /1\.000 cp/);
  assert.ok(buildLock({ locked_qty: '', locked_reason: 'esop' }, 1000).errors.locked_qty);
  assert.ok(buildLock({ locked_qty: '10', locked_reason: 'x' }, 1000).errors.locked_reason);
});

test('history: labels, signed realized P&L, escaped note', () => {
  const out = String(historyView([
    { trade_type: 'sell', qty: 500, price: 28000, realized_pnl: -250000, note: '<b>cắt lỗ</b>', traded_at: '2026-10-01T03:00:00' },
    { trade_type: 'adjust', qty: 150, price: 0, realized_pnl: null, note: null, traded_at: '2026-10-20T03:00:00' },
  ]));
  assert.match(out, /<b>Bán<\/b>/);
  assert.match(out, /chg down num">−250\.000 đ/);
  assert.match(out, /\+150 cp/);
  assert.match(out, /&lt;b&gt;cắt lỗ/);
  assert.match(String(historyView([])), /Chưa có giao dịch/);
});

test('sizing: max qty with the rule it comes from; averaging-down block', () => {
  const out = String(sizingView({ max_qty: 100, max_value_vnd: 12460000, portfolio_pct_after: 4.2, stop_price: 108000, stop_source: 'thesis',
    risk_budget_vnd: 3000000, risk_per_trade_pct: 0.01, cap_reason: 'risk', cash_known: false, warnings: ['Tỉ trọng cao'], pyramiding_note: '', sector_note: '' }));
  assert.match(out, /100 cp/);
  assert.match(out, /4,2% tài sản sau lệnh/);
  assert.match(out, /1,0% tài sản/);
  assert.match(out, /theo kế hoạch/);
  assert.match(out, /ước tính/);
  assert.match(out, /Tỉ trọng cao/);
  assert.match(String(sizingView({ cap_reason: 'averaging_down_blocked', warnings: ['Đang lỗ'] })), /Không nên mua thêm[\s\S]*Đang lỗ/);
});
