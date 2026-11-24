// node --test — "Danh mục" pure views.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { rangeDomain } from '../js/components/evidence.js';
import { applyFilter, boardView, heroView, needsReview } from '../js/screens/board/view.js';

const ev = (o = {}) => ({ episodes: 11, wins: 7, win_prob: 0.625, base_win: 0.4374, edge: 0.19, median: 0.0926,
  p10: -0.0943, p90: 0.4741, typical_drawdown: -0.09, confidence: 'trung_binh', suggestion: 'NGHIENG_MUA', ...o });
const ROWS = [
  { ticker: 'FPT', held: true, watched: true, qty: 1000, price: 124600, weight: 0.4643, pnl: 0.0533, evidence: ev(),
    drawdown_flag: null, plan: { id: 1, light: 'xanh' }, evidence_error: false, state: {} },
  { ticker: 'HPG', held: true, watched: false, qty: 2000, price: 25150, weight: 0.19, pnl: -0.0877,
    evidence: ev({ episodes: 8, wins: 4, suggestion: 'NGHIENG_TRANH' }), drawdown_flag: 'sau_hon_tien_le',
    plan: { id: 2, light: null }, evidence_error: false, state: {} },
  { ticker: 'MWG', held: true, watched: false, qty: 800, price: 65400, weight: 0.2, pnl: 0.0695,
    evidence: ev({ episodes: 3, wins: 0, p10: null, p90: null, median: null, suggestion: 'KHONG_DU_TIEN_LE' }),
    drawdown_flag: null, plan: null, evidence_error: false, state: {} },
  { ticker: 'VNM', held: false, watched: true, qty: null, price: 61800, weight: null, pnl: null,
    evidence: ev({ episodes: 26, wins: 18 }), drawdown_flag: null, plan: { id: 3, light: 'vang' }, evidence_error: true, state: {} },
];
const SUMMARY = { holdings: 3, watchlist_only: 1, portfolio_value: 268372000, weighted_win_prob: 0.5436,
  holdings_wins: 11, holdings_episodes: 22, plan_lights: { xanh: 1, vang: 0, do: 0, none: 2 },
  abnormal_drawdowns: ['HPG'], insufficient: ['MWG'] };
const RES = { data: { summary: SUMMARY, rows: ROWS }, meta: { as_of: '2026-11-14', generated_at: '2026-11-14T07:05:00Z', partial: [] } };

test('filters: held / watched / needs review', () => {
  assert.deepEqual(applyFilter(ROWS, 'held').map((r) => r.ticker), ['FPT', 'HPG', 'MWG']);
  assert.deepEqual(applyFilter(ROWS, 'watched').map((r) => r.ticker), ['VNM']);
  assert.deepEqual(applyFilter(ROWS, 'review').map((r) => r.ticker), ['HPG', 'VNM']);
  assert.equal(needsReview(ROWS[0]), false);
});

test('hero: a probability always comes with its natural frequency', () => {
  const out = String(heroView(SUMMARY));
  assert.match(out, /54%[\s\S]*11\/22 đợt ở các mã đang nắm/);
  assert.match(out, /1 · 0 · 0[\s\S]*2 chưa có/);
  assert.match(out, /HPG lỗ sâu hơn mức sụt thường gặp/);
  const none = String(heroView({ ...SUMMARY, weighted_win_prob: null }));
  assert.match(none, /Chưa đủ Base rate/);
});

test('board view: evidence, ranges, chips, footnote', () => {
  const out = String(boardView(RES, 'all'));
  assert.match(out, /href="#\/ma\/FPT"/);
  assert.match(out, /aria-label="7 trên 11 đợt có lãi"/);
  assert.match(out, /3 đợt — chưa đủ để kết luận/); // MWG neutral, never drawn as losses
  assert.match(out, /Cần ít nhất 5 đợt độc lập/);
  assert.match(out, /−9% … \+47% · trung vị \+9,3% · nền mã 44%/);
  assert.match(out, /chip--lean-buy/);
  assert.match(out, /Chưa kiểm tra/); // HPG has a plan that has not been checked yet
  assert.match(out, /Lỗ sâu hơn mức sụt thường gặp/);
  assert.match(out, /Chưa tính được Base rate/); // VNM evidence_error
  assert.match(out, /không phải dự báo/);
  assert.match(out, /aria-pressed="true">Tất cả · 4/);
  assert.match(out, /Cần xem lại · 2/);
});

test('board view: filter with no match and partial panels', () => {
  const out = String(boardView({ ...RES, meta: { ...RES.meta, partial: ['plans'] } }, 'review'));
  assert.match(out, /Chưa tải được Plan status/);
  assert.doesNotMatch(out, /id="g-held"[\s\S]*FPT/);
  const none = String(boardView({ ...RES, data: { ...RES.data, rows: [ROWS[0]] } }, 'watched'));
  assert.match(none, /Không có mã nào khớp bộ lọc này/);
});

test('rangeDomain: shared scale, rounded outward, at least ±20%', () => {
  assert.deepEqual(rangeDomain([{ p10: -0.0943, p90: 0.4741 }, { p10: -0.19, p90: 0.15 }]), { lo: -0.2, hi: 0.5 });
  assert.deepEqual(rangeDomain([{ p10: null, p90: null }]), { lo: -0.2, hi: 0.2 });
});

const STORY = { kind: 'deep_drop', headline: 'Đã từng rơi sâu rồi hồi', personal: false, numbers: { drawdown: -0.1 },
  evidence: { n: 14, wins: 9, last_date: '2023-03-17', worst_dip: -0.12, small_sample: false } };

test('board cards: first story headline + evidence line, signed P&L, row without stories still renders', () => {
  const rows = [{ ...ROWS[0], stories: [STORY, { ...STORY, headline: 'Chuyện thứ hai' }] }, { ...ROWS[1], stories: [] }, ROWS[3]];
  const out = String(boardView({ ...RES, data: { ...RES.data, rows } }, 'all'));
  assert.match(out, /class="board-cards"/);
  assert.match(out, /Đã từng rơi sâu rồi hồi[\s\S]*14 lần · gần nhất 3\/2023 · có lần giảm thêm tới 12%/);
  assert.doesNotMatch(out, /Chuyện thứ hai/);
  assert.doesNotMatch(out, /Kể kỹ hơn/); // compact card
  const card = (t) => out.match(new RegExp(`<li class="board-card"[\\s\\S]*?href="#/ma/${t}"[\\s\\S]*?</li>`))?.[0] ?? '';
  assert.match(card('HPG'), /25\.150[\s\S]*class="chg down">−8,77%/); // no stories: ticker, price, P&L
  assert.match(card('FPT'), /class="chg up">\+5,33%/);
  assert.match(card('VNM'), /61\.800/);
  assert.match(out, /<details class="board-table"><summary>Xem bảng số<\/summary>/);
});

test('board summary: hero folded into a closed <details> on phones, open on wide screens', () => {
  const phone = String(boardView(RES, 'all'));
  assert.match(phone, /<details class="board-summary"><summary>Tóm tắt danh mục<\/summary>[\s\S]*class="hero"[\s\S]*<\/details>/);
  assert.ok(phone.indexOf('board-summary') < phone.indexOf('board-cards'));
  assert.match(String(boardView(RES, 'all', { wide: true })), /<details class="board-summary" open>/);
});

test('board cards: rows needing review show why (plan chip / deep drawdown chip)', () => {
  const out = String(boardView(RES, 'all'));
  const card = (t) => out.match(new RegExp(`<li class="board-card"[\\s\\S]*?href="#/ma/${t}"[\\s\\S]*?</li>`))?.[0] ?? '';
  assert.match(card('HPG'), /Lỗ sâu hơn mức sụt thường gặp/);
  assert.match(card('VNM'), /chip--warn">Cần xem lại/);
  assert.doesNotMatch(card('FPT'), /class="chip/);
});
