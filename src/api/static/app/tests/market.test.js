// node --test — "Thị trường" views.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { catalystsView, heatClass, heatmapView, indicesView, marketView, rrgTable } from '../js/screens/market/view.js';

const GROUPS = [
  { sector: 'Banking', avg_change: -0.0045, cells: [{ ticker: 'VCB', price: 89100, change_ratio: -0.0045, ceiling: false, floor: false }] },
  { sector: 'Materials', avg_change: 0.0695, cells: [{ ticker: 'HPG', price: 26900, change_ratio: 0.0695, ceiling: true, floor: false }] },
];

test('heatClass: diverging by direction and magnitude', () => {
  assert.equal(heatClass(0.004), 'heat-0');
  assert.equal(heatClass(0.01), 'heat-up-1');
  assert.equal(heatClass(-0.03), 'heat-down-2');
  assert.equal(heatClass(0.0695), 'heat-up-3');
});

test('heatmap: sector labels, signed %, ceiling word, table alternative', () => {
  const out = String(heatmapView(GROUPS));
  assert.match(out, /Ngân hàng[\s\S]*−0,45%/);
  assert.match(out, /href="#\/ma\/HPG"[\s\S]*class="chg ceil">\+6,95% Ceiling/);
  assert.match(out, /Xem dạng bảng[\s\S]*Vật liệu/);
  assert.match(String(heatmapView([])), /Chưa có mã nào/);
});

test('indices + mood, catalysts, rrg table', () => {
  const idx = String(indicesView([{ symbol: 'VNINDEX', label: 'VN-Index', price: 1284.56, change: 6.1, change_ratio: 0.0048, at: '2026-11-14T07:05:00Z' }],
    { bias: 'BULLISH', green_ratio: 0.625, scanned_at: null }));
  assert.match(idx, /VN-Index[\s\S]*1\.284,56[\s\S]*\+0,48%/);
  assert.match(idx, /<b>Positive<\/b> · 63% mã trong Watchlist tăng giá/);
  const cat = String(catalystsView([{ id: 1, ticker: 'FPT', description: 'ĐHCĐ <bất thường>', expected_date: '2026-11-18', days_until: 2 }]));
  assert.match(cat, /18\/11\/2026 · còn 2 ngày/);
  assert.match(cat, /ĐHCĐ &lt;bất thường&gt;/);
  const rrg = String(rrgTable({ benchmark: 'VNINDEX', tickers: [{ ticker: 'FPT', quadrant: 'leading', rs_ratio: 102.34, rs_momentum: 100.9, error: null },
    { ticker: 'X', quadrant: 'lagging', rs_ratio: 0, rs_momentum: 0, error: 'thiếu dữ liệu' }] }));
  assert.match(rrg, /FPT[\s\S]*Leading[\s\S]*102,3/);
  assert.doesNotMatch(rrg, />X</);
});

test('market view: partial notice and lazy RRG card', () => {
  const out = String(marketView({ data: { indices: [], mood: null, heatmap: GROUPS, catalysts: [] }, meta: { partial: ['indices'] } }));
  assert.match(out, /Chưa lấy được Index/);
  assert.match(out, /data-load-rrg/);
});

const STORIES = [{ kind: 'wild', headline: 'Thị trường đang dao động mạnh', personal: false, numbers: {}, evidence: { n: 9, last_date: '2022-11-01', worst_dip: -0.08, small_sample: false } }];

test('market view: stories at the top when present, nothing when empty', () => {
  const base = { indices: [], mood: null, heatmap: [], catalysts: [] };
  const out = String(marketView({ data: { ...base, stories: STORIES }, meta: {} }));
  assert.match(out, /^\s*<ul class="story-list">[\s\S]*Thị trường đang dao động mạnh[\s\S]*9 lần · gần nhất 11\/2022/);
  assert.doesNotMatch(String(marketView({ data: { ...base, stories: [] }, meta: {} })), /story-list/);
});
