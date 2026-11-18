// node --test — "Kế hoạch" (+ Nhật ký, Kiểm chứng) and "Giả lập" views.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { journalList, plansList, plansView, subNav, verifyView } from '../js/screens/plans/view.js';
import { simView } from '../js/screens/sim/view.js';

const PLANS = [{ id: 2, ticker: 'HPG', title: 'HPG', light: 'do', summary: 'Thủng mức sai', reasons: ['Giá dưới 24.500'], entry_price: 27000,
  stop_price: 24500, target_price: 32000, review_by: '2027-03-01', checked_at: null },
  { id: 3, ticker: 'VNM', title: 'VNM', light: null, summary: null, reasons: [], entry_price: null, stop_price: null, target_price: null, review_by: null, checked_at: null }];
const JOURNAL = [{ id: 1, ticker: 'FPT', type: 'BUY', at: '2026-10-01T03:00:00Z', price: 118000, quantity: 1000, rationale: 'Vào <theo> kế hoạch',
  verdict: 'CORRECT', pnl: 0.055, lesson: 'Chờ nến xác nhận' }, { id: 2, ticker: 'HPG', type: 'SELL', at: '2026-10-05T03:00:00Z', price: 25000,
  quantity: null, rationale: 'Cắt lỗ', verdict: null, pnl: null, lesson: null }];

test('sub navigation marks the current section', () => {
  const out = String(subNav('kiem-chung'));
  assert.match(out, /href="#\/ke-hoach\/kiem-chung" aria-current="page">Accuracy/);
  assert.doesNotMatch(out, /href="#\/ke-hoach" aria-current/);
});

test('plans list: light, reasons, levels; empty state', () => {
  const out = String(plansList(PLANS));
  assert.match(out, /HPG[\s\S]*Plan sai[\s\S]*xem lại trước 01\/03\/2027[\s\S]*Giá dưới 24\.500[\s\S]*Stop-loss<\/dt><dd>24\.500/);
  assert.match(out, /VNM[\s\S]*Chưa kiểm tra/);
  assert.match(String(plansList([])), /Chưa có Plan nào đang mở/);
});

test('journal: verdict chips, pending, AI lesson, escaping', () => {
  const out = String(journalList(JOURNAL));
  assert.match(out, /<b>Mua<\/b>[\s\S]*Đúng \+5,5%/);
  assert.match(out, /Vào &lt;theo&gt; kế hoạch/);
  assert.match(out, /class="ai-note lesson">Bài học: Chờ nến xác nhận/);
  assert.match(out, /Chưa có kết quả/);
});

test('verify: natural frequency, small-sample note, accuracy ledger', () => {
  const out = String(verifyView({ evaluated: 3, correct: 2, incorrect: 1, mixed: 0, pending: 4 },
    { verdict: 'insufficient', headline: 'Chưa đủ dữ liệu kết quả (2/5 lệnh)', detail: 'Cần tối thiểu 5 lệnh', days: 90, pretrade_evaluated: 2, pretrade_followed: 1, pretrade_ignored: 1 }));
  assert.match(out, /Trong <b>3<\/b> quyết định đã có kết quả: <b>2<\/b> đúng, <b>1<\/b> sai\./);
  assert.match(out, /chưa đủ để kết luận/);
  assert.match(out, /4 quyết định đang chờ/);
  assert.match(out, /Chưa đủ dữ liệu kết quả[\s\S]*làm theo 1 · bỏ qua 1/);
  assert.match(String(verifyView({ evaluated: 0, correct: 0, incorrect: 0, mixed: 0, pending: 0 }, null)), /Chưa có quyết định nào[\s\S]*Chưa tải được sổ đối chiếu/);
});

test('plans view routes sections; partial notice', () => {
  const res = { data: { plans: PLANS, journal: JOURNAL, tally: { evaluated: 1, correct: 1, incorrect: 0, mixed: 0, pending: 1 }, accuracy: null }, meta: { partial: ['accuracy'] } };
  assert.match(String(plansView(res, 'ke-hoach')), /Chưa tải được sổ đối chiếu[\s\S]*plan-list/);
  assert.match(String(plansView(res, 'nhat-ky')), /class="journal"/);
  assert.match(String(plansView(res, 'kiem-chung')), /h-tally/);
});

test('sim: status, natural frequency of trades, trades table', () => {
  const out = String(simView({ config: { active: true, series: 'F1M', qty: 1, mode: 'follow', stop_points: 15, target_points: 30, last_run_at: null },
    stats: { trades: 12, wins: 7, losses: 5, total_pnl: 4200000, max_drawdown: -1800000, profit_factor: 1.6 }, open: null,
    trades: [{ id: 1, contract_code: 'VN30F2611', side: 'SHORT', qty: 1, entry_price: 1360, exit_price: 1345, entry_at: '2026-11-14T02:30:00Z', exit_reason: 'target', realized_pnl: 1460000 }] }));
  assert.match(out, /Đang chạy[\s\S]*F1M · 1 HĐ · Stop-loss 15 điểm · Take-profit 30 điểm · Book chính: Thuận Signal · Chỉ trong ngày/);
  assert.match(out, /data-sim-toggle>Tắt Simulator/);
  assert.match(out, /Take-profit<\/td>/);
  assert.doesNotMatch(out, /dashboard/);
  assert.match(out, /7\/12[\s\S]*có lãi · Win rate/);
  assert.match(out, /Không có Position Simulator nào đang mở/);
  assert.match(out, /▼<\/span> Short · 1 HĐ[\s\S]*1\.360,0 → 1\.345,0[\s\S]*1\.460\.000/);
});
