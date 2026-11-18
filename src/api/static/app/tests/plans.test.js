// node --test — "Kế hoạch" (+ Nhật ký, Kiểm chứng) and "Giả lập" views.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { plain } from './_plain.js';

import { decisionStatsCard, fmtSignedVnd, journalList, plansList, plansView, subNav, verifyView } from '../js/screens/plans/view.js';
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

const DSTAT = { available: true, summary: 'Trong 12 lệnh đã đóng, 5 lệnh có lãi. Lệnh lỗ được giữ lâu hơn lệnh lãi.', detail: [],
  warnings: ['3 lệnh bán không khớp được lệnh mua <cũ>.'], n: 12, wins: 5, frequency: '5/12 lệnh có lãi', win_rate: 5 / 12,
  expectancy: -125000, expectancy_return: -0.012, avg_win: 900000, avg_loss: -800000, avg_hold_winners_days: 8.5, avg_hold_losers_days: 31,
  losers_held_longer: true, period: { start: '2026-01-05', end: '2026-11-14' },
  benchmarks: [
    { name: 'VN-Index', available: true, reason: null, n_trades: 12, n_excluded: 0, invested: 1e9, trades_pnl: -1.5e6, benchmark_pnl: 2e7, trades_return: -0.015, benchmark_return: 0.02 },
    { name: 'E1VFVN30', available: false, reason: 'Thiếu giá <ETF> trước 03/2026.', n_trades: 0, n_excluded: 12, invested: null, trades_pnl: null, benchmark_pnl: null, trades_return: null, benchmark_return: null },
  ], unmatched_sell_qty: 300 };

test('decision stats card: summary first, frequency, signed expectancy, hold days, benchmarks, warnings, period', () => {
  const out = plain(decisionStatsCard(DSTAT));
  assert.match(out, /Nhật ký quyết định qua các con số[\s\S]*từ 05\/01\/2026 đến 14\/11\/2026/);
  assert.ok(out.indexOf('Trong 12 lệnh đã đóng') < out.indexOf('5/12 lệnh có lãi'));
  assert.match(out, /Win rate<\/dt><dd>5\/12 lệnh có lãi<small>42% · 12 lệnh đã đóng/);
  assert.match(out, /class="chg down">−125\.000 ₫[\s\S]*−1,2% mỗi lệnh/);
  assert.match(out, /lệnh lãi 8,5 ngày · lệnh lỗ 31 ngày/);
  assert.match(out, /Lệnh lỗ được giữ lâu hơn lệnh lãi: trung bình 31 ngày so với 8,5 ngày\./);
  assert.match(out, /VN-Index[\s\S]*class="chg down">−1,5%[\s\S]*class="chg up">\+2,0%/);
  assert.match(out, /E1VFVN30[\s\S]*Thiếu giá &lt;ETF&gt; trước 03\/2026\./);
  assert.match(out, /Mới có 12 lệnh đã đóng — dưới 30 lệnh/);
  assert.match(out, /không khớp được lệnh mua &lt;cũ&gt;/);
  assert.equal(fmtSignedVnd(1250000), '+1.250.000');
  assert.doesNotMatch(String(decisionStatsCard({ ...DSTAT, summary: 'S.', n: 40, losers_held_longer: false })), /dưới 30 lệnh|được giữ lâu hơn/);
});

test('decision stats card: null hides it, unavailable shows the sentence only; partial notice', () => {
  assert.equal(String(decisionStatsCard(null)), '');
  const un = String(decisionStatsCard({ ...DSTAT, available: false, summary: 'Chưa có lệnh nào đã đóng.', period: null }));
  assert.match(un, /Chưa có lệnh nào đã đóng\./);
  assert.doesNotMatch(un, /Win rate|Expectancy|VN-Index/);
  const tally = { evaluated: 0, correct: 0, incorrect: 0, mixed: 0, pending: 0 };
  const res = { data: { plans: [], journal: [], tally, accuracy: null, decision_stats: DSTAT }, meta: { partial: [] } };
  assert.match(String(plansView(res, 'kiem-chung')), /h-tally[\s\S]*h-dstat/);
  const none = { data: { ...res.data, decision_stats: null }, meta: { partial: ['decision_stats'] } };
  const out = String(plansView(none, 'kiem-chung'));
  assert.doesNotMatch(out, /h-dstat/);
  assert.match(out, /Chưa tính được nhật ký quyết định qua các con số/);
});
