// node --test — "Chi tiết mã" views and the decision form validation.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { plain } from './_plain.js';

import { LOADING_TEXT, answerView, journalView, planLevels, planView, stateView, tickerView } from '../js/screens/ticker/view.js';
import { buildDecision } from '../js/screens/ticker/decision-dialog.js';
import { renderState } from '../js/components/state-view.js';


const H60 = { horizon: 60, episodes: 11, wins: 7, win_prob: 0.625, prob_low: 0.45, prob_high: 0.74, base_win: 0.4374,
  median: 0.0926, p10: -0.0943, p90: 0.4741, typical_drawdown: -0.0903 };
const EV = { as_of: '2026-11-14', suggestion: 'TRUNG_TINH', confidence: 'trung_binh', notes: [], path: null,
  horizons: [{ ...H60, horizon: 20, episodes: 12, wins: 7 }, H60],
  state: [{ key: 'trend', label: 'Giá dưới MA50 và MA200', matched: true }, { key: 'valuation', label: 'P/E cao', matched: false }],
  episodes: [{ entry_date: '2024-03-01', ret: 0.12 }, { entry_date: '2023-01-05', ret: -0.06 }] };
const DATA = { ticker: 'FPT', name: 'Công ty Cổ phần FPT', exchange: 'HOSE',
  quote: { price: 124600, change: 1100, change_ratio: 0.0089, ref: 123500, ceiling: 132100, floor: 114900, at: '2026-11-14T07:05:00Z' },
  evidence: EV, candles: [{ date: '2026-11-13', close: 124000 }, { date: '2026-11-14', close: 124600 }],
  plan: { id: 3, title: 'FPT', light: 'vang', summary: 'Giá gần mức sai.', reasons: ['Cách mức sai 2,5%'], entry_price: 118000,
    stop_price: 108000, target_price: 138000, review_by: '2027-05-01', checked_at: '2026-11-14T09:00:00Z' },
  position: { qty: 1000, avg_cost: 118295, market_value: 124600000, pnl: 0.0533 },
  journal: [{ id: 1, type: 'BUY', at: '2026-10-01T03:00:00Z', price: 118000, quantity: 1000, rationale: '<b>vào</b> theo kế hoạch', verdict: 'CORRECT', pnl: 0.055 }] };

test('answer: natural frequency sentence first, probability with its base and range', () => {
  const out = plain(answerView('FPT', EV));
  assert.match(out, /Trong <b>11<\/b> lần FPT ở trạng thái tương tự, <b>7<\/b> lần có lãi sau 60 phiên \(~3 tháng\)/);
  assert.match(out, /aria-label="7 trên 11 đợt có lãi"/);
  assert.match(out, /63%[\s\S]*khoảng 45%–74%/);
  assert.match(out, /Mức nền của FPT[\s\S]*44%/);
  assert.match(out, /Sau 20 phiên<\/dt><dd>7\/12 đợt có lãi/);
  assert.match(out, /không phải dự báo/);
});

test('answer: too few episodes says so and shows no probability', () => {
  const out = String(answerView('MWG', { ...EV, horizons: [{ ...H60, episodes: 3, wins: 1 }] }));
  assert.match(out, /mới có <b>3<\/b> lần[\s\S]*chưa đủ để kết luận/);
  assert.doesNotMatch(out, /Probability lãi/);
  assert.match(String(answerView('X', null)), /Chưa tính được Base rate/);
});

test('state, plan, journal; API text is escaped', () => {
  assert.match(String(stateView(EV)), /Xu hướng[\s\S]*Giá dưới MA50[\s\S]*Định giá[\s\S]*không dùng để so khớp/);
  const plan = plain(planView('FPT', DATA));
  assert.match(plan, /Cần xem lại/);
  assert.match(plan, /Stop-loss<\/dt><dd>108\.000/);
  assert.match(String(planView('FPT', { ...DATA, plan: null })), /Chưa có Plan cho FPT/);
  const log = String(journalView('FPT', DATA));
  assert.match(log, /<b>Mua<\/b>[\s\S]*Đúng \+5,5%/);
  assert.match(log, /&lt;b&gt;vào&lt;\/b&gt;/);
  assert.deepEqual(planLevels(DATA.plan).map((l) => l.label), ['Stop-loss', 'Target', 'Entry']);
});

test('ticker view: price tone + partial notices', () => {
  const out = String(tickerView('FPT', { data: DATA, meta: { partial: ['journal'] } }));
  assert.match(out, /124\.600[\s\S]*class="chg up num">\+0,89%/);
  assert.match(out, /Đang nắm <b class="num">1\.000<\/b> cp/);
  assert.match(out, /Chưa tải được nhật ký/);
  assert.match(out, /Kết quả từng đợt \(60 phiên\)[\s\S]*Sau 60 phiên/);
  const ceil = String(tickerView('MWG', { data: { ...DATA, quote: { ...DATA.quote, price: 132100, change_ratio: 0.0696 } }, meta: {} }));
  assert.match(ceil, /class="chg ceil num">\+6,96% Ceiling/);
});

test('decision form: validation and request body', () => {
  assert.deepEqual(Object.keys(buildDecision({ ticker: 'FPT', type: 'X', rationale: ' ' }).errors).sort(), ['rationale', 'type']);
  assert.ok(buildDecision({ ticker: 'FPT', type: 'BUY', rationale: 'a', price: '-1' }).errors.price);
  assert.ok(buildDecision({ ticker: 'FPT', type: 'BUY', rationale: 'a', quantity: '1,5' }).errors.quantity);
  assert.deepEqual(buildDecision({ ticker: 'FPT', planId: 3, type: 'SELL', rationale: ' chốt lời ', price: '124.600', quantity: '500' }).body,
    { ticker: 'FPT', decision_type: 'SELL', rationale: 'chốt lời', thesis_id: 3, execution_price: 124600, quantity: 500 });
  assert.deepEqual(buildDecision({ ticker: 'FPT', type: 'HOLD', rationale: 'giữ', price: '', quantity: '' }).body,
    { ticker: 'FPT', decision_type: 'HOLD', rationale: 'giữ' });
});

const STORY = { kind: 'deep_drop', headline: 'Đã từng rơi sâu', personal: false, numbers: {},
  evidence: { n: 14, wins: 9, last_date: '2023-03-17', worst_dip: -0.12, small_sample: false } };

test('ticker view: stories sit right under the header, before the charts', () => {
  const out = String(tickerView('FPT', { data: { ...DATA, stories: [STORY], watched: false, position: null }, meta: {} }));
  const order = ['tk-top', 'story-list', 'data-watch', 'data-chart="price"'].map((k) => out.indexOf(k));
  assert.ok(order.every((i, k) => i >= 0 && (k === 0 || i > order[k - 1])), String(order));
  assert.match(out, /Đã từng rơi sâu/);
  assert.doesNotMatch(String(tickerView('FPT', { data: { ...DATA, stories: [] }, meta: {} })), /story-list/);
});

test('ticker view: "Theo dõi mã này" only when neither watched nor held', () => {
  const btn = /data-watch[^>]*>Theo dõi mã này/;
  assert.match(String(tickerView('HPG', { data: { ...DATA, position: null, watched: false }, meta: {} })), btn);
  assert.doesNotMatch(String(tickerView('HPG', { data: { ...DATA, position: null, watched: true }, meta: {} })), btn);
  assert.doesNotMatch(String(tickerView('FPT', { data: { ...DATA, watched: false }, meta: {} })), btn);
  // watched panel failed: unknown, so no button (it could add a duplicate)
  assert.doesNotMatch(String(tickerView('HPG', { data: { ...DATA, position: null, watched: false }, meta: { partial: ['watched'] } })), btn);
});

test('ticker loading copy: visible, no countdown', () => {
  assert.equal(LOADING_TEXT, 'Đang tải lịch sử giá lần đầu, có thể mất chừng 10–20 giây.');
  const el = { innerHTML: '' };
  renderState(el, { status: 'loading' }, { loading: LOADING_TEXT });
  assert.match(el.innerHTML, /role="status"[\s\S]*Đang tải lịch sử giá lần đầu/);
  renderState(el, { status: 'loading' }, {});
  assert.match(el.innerHTML, /sr-only">Đang tải…/);
});
