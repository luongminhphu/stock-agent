// node --test — "Phái sinh" views.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { basisView, bookView, contractsView, derivativesView, hedgeView, vn30View } from '../js/screens/derivatives/view.js';

const CONTRACTS = [{ series: 'F1M', code: 'VN30F2611', expiry: '2026-11-19', days_to_expiry: 3, price: 1349.8, basis: -2.3 },
  { series: 'F2M', code: 'VN30F2612', expiry: '2026-12-17', days_to_expiry: 31, price: null, basis: null }];
const BOOK = [{ id: 1, contract_code: 'VN30F2611', side: 'SHORT', qty: 2, entry_price: 1360, mark_price: 1349.8, unrealized_pnl: 2040000,
  initial_margin: 50000000, pnl_on_margin: 0.0408, days_to_expiry: 3, roll_warning: true, purpose: 'hedge' }];
const HEDGE = { portfolio_value: 268372000, portfolio_beta: 1.12, beta_exposure: 300576640, hedge_ratio: 1, contract_code: 'VN30F2611',
  futures_price: 1349.8, price_is_index_proxy: false, contracts_to_short: 2, hedged_value: 269960000, margin_required: 47243000,
  basis_points: -2.3, basis_cost: -460000, holdings: [], missing_beta: ['MWG'] };

test('contracts: series names, near-expiry emphasis, missing price', () => {
  const out = String(contractsView(CONTRACTS));
  assert.match(out, /Tháng gần[\s\S]*VN30F2611[\s\S]*<b>còn 3 ngày<\/b>[\s\S]*1\.349,8[\s\S]*−2,3/);
  assert.match(out, /Tháng sau[\s\S]*còn 31 ngày[\s\S]*—/);
});

test('book: side as shape + text, P&L on margin, roll warning', () => {
  const out = String(bookView(BOOK));
  assert.match(out, /▼<\/span> Short · 2 HĐ/);
  assert.match(out, /class="chg up">2\.040\.000[\s\S]*\+4,1% trên Margin/);
  assert.match(out, /Còn 3 ngày — cân nhắc chuyển kỳ/);
  assert.match(String(bookView([])), /Chưa có Position Derivatives/);
});

test('hedge, basis, VN30 precedents', () => {
  const h = String(hedgeView(HEDGE));
  assert.match(h, /cần <b>Short 2 HĐ VN30F2611<\/b>/);
  assert.match(h, /beta = 1/);
  assert.match(String(hedgeView(null)), /Chưa có Position cổ phiếu/);
  assert.match(String(basisView({ current: -2.3, samples: 480, median: 1.2, p10: -6.5, p90: 5.1, percentile_of_current: 0.28 })),
    /−2,3[\s\S]*cao hơn <b>28%<\/b>[\s\S]*−6,5 … \+5,1/);
  const v = String(vn30View({ horizons: [{ horizon: 20, episodes: 19, wins: 12, win_prob: 0.61, base_win: 0.55 }, { horizon: 60, episodes: 4, wins: 3 }] }));
  assert.match(v, /Sau 20 phiên[\s\S]*<b>12\/19<\/b> đợt tăng · Probability 61% \(nền 55%\)/);
  assert.match(v, /Sau 60 phiên[\s\S]*4 đợt — chưa đủ để kết luận/);
});

test('screen: partial notices', () => {
  const out = String(derivativesView({ data: { vn30: 1352.1, contracts: CONTRACTS, basis: null, vn30_evidence: null, book: [], book_unrealized_pnl: 0, book_margin: 0, hedge: null },
    meta: { partial: ['basis', 'hedge'] } }));
  assert.match(out, /Chưa tính được Basis lịch sử[\s\S]*Chưa tính được Hedge/);
  assert.match(out, /1\.352,10/);
});

test('screen: stories at the top when present, nothing when empty', () => {
  const data = { vn30: 1352.1, contracts: CONTRACTS, basis: null, vn30_evidence: null, book: [], book_unrealized_pnl: 0, book_margin: 0, hedge: null };
  const st = [{ kind: 'basis', headline: 'Basis đang thấp hơn thường lệ', personal: false, numbers: { basis: -2.3 }, evidence: null }];
  const out = String(derivativesView({ data: { ...data, stories: st }, meta: {} }));
  assert.match(out, /^\s*<ul class="story-list">[\s\S]*Basis đang thấp hơn thường lệ[\s\S]*class="hero"/);
  assert.doesNotMatch(String(derivativesView({ data: { ...data, stories: [] }, meta: {} })), /story-list/);
});
