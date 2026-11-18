// node --test — Base rate card view of the trade dialog (/pretrade answer, no verdict).
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { plain } from './_plain.js';

import {
  baseRateCardView, cardErrorMessage, emptyCardView, errorCardView, fmtMoney, loadingCardView, pickCard, pretradeView, smallSampleHorizons,
} from '../js/screens/ticker/base-rate-card.js';

const horizon = (h, label, n, hits, extra = {}) => ({
  horizon: h, label, n_episodes: n, hits, hit_rate: n ? hits / n : null, p10: -0.08, p50: 0.021, p90: 0.11,
  baseline_n: 1200, baseline_hit_rate: 0.52, baseline_p50: 0.004, small_sample: n < 30,
  period_start: '2016-01-04', period_end: '2026-11-14', ...extra,
});

const CARD = {
  ticker: 'FPT', intended_action: 'BUY', quantity: 1000, price: 124600, as_of: '2026-11-17',
  state_label: 'giá trên MA50 và trên MA200',
  summary: 'Từ 01/2016 đến 11/2026, với FPT, khi giá trên MA50 và trên MA200: 29/47 lần giá cao hơn sau 1 tháng (mức giữa +2,1%). Tính mọi ngày cùng giai đoạn thì 624/1.200 ngày giá cao hơn (52%).',
  stats: {
    baserate: {
      kind: 'baserate', available: true, summary: 'Tóm tắt Base rate <b>', detail: ['Sau 1 tháng (20 phiên): 29/47 lần giá cao hơn'],
      warnings: ['Mốc có dưới 30 lần là mẫu nhỏ, kết quả kém tin cậy.', 'Có survivorship bias.'],
      data: { condition: 'giá trên MA50 và trên MA200', horizons: [horizon(20, '1 tháng', 47, 29), horizon(60, '3 tháng', 12, 7)] },
    },
    drawdown: { kind: 'drawdown', available: true, summary: 'FPT đang thấp hơn đỉnh 6,0%.', detail: [], warnings: [],
      data: { current_drawdown: -0.06, current_percentile: 0.4, recovery_sessions_p10: 3, recovery_sessions_p50: 12, recovery_sessions_p90: 60, n_recovered: 40, n_unrecovered: 1, period_start: '2016-01-04', period_end: '2026-11-14' } },
    liquidity: { kind: 'liquidity', available: true, summary: 'ADTV 20 phiên 250 tỷ đ.', detail: ['ADTV 20 phiên: 250 tỷ đ'], warnings: [],
      data: { adtv20: 250e9, adtv60: 230e9, exit_sessions: 3, exit_position_value: 124.6e6, exit_participation: 0.2, ceiling_sessions: 2, floor_sessions: 1 } },
    vol_regime: { kind: 'vol_regime', available: false, reason: 'Lịch sử chưa đủ dài.', detail: [], warnings: [], data: {} },
  },
  risk_checks: [
    { code: 'slow_exit', level: 'warn', message: 'Cần hơn 5 phiên để thoát.' },
    { code: 'no_position', level: 'block', message: 'Chưa nắm mã này nên không bán được.' },
    { code: 'x', level: 'info', message: 'Ghi chú <script>' },
  ],
  invalidation: [{ label: 'Xu hướng lên', source: 'assumption', quantified: true, status: 'triggered', summary: 'Giá đã xuống dưới MA200.' }],
  sizing_note: '',
  explanation: { source: 'ai', summary: 'Số liệu cho thấy <i>tần suất</i> lịch sử.', points: ['Drawdown nhỏ.'] },
};

const LEGACY = {
  ticker: 'FPT', intended_action: 'BUY', alignment: 'NEUTRAL', verdict: 'BULLISH', confidence: 0.83,
  proceed_recommendation: true, blocking_issues: [], risk_summary: 'GO GO', summary: 'Nên mua thêm.',
  confidence_explanation: 'Độ tin cậy cao', advice_id: 7, base_rate_card: CARD,
};

test('pickCard: legacy .base_rate_card and top-level card; null otherwise', () => {
  assert.equal(pickCard(LEGACY), CARD);
  const top = { ...CARD, advice_id: 9 };
  assert.equal(pickCard(top), top);
  assert.equal(pickCard({ verdict: 'BULLISH', summary: 'x' }), null);
  assert.equal(pickCard(null), null);
  assert.equal(pickCard({ base_rate_card: null, stats: null }), null);
});

test('summary comes first, before risk checks, stats and explanation', () => {
  const out = String(baseRateCardView(CARD));
  const at = (s) => out.indexOf(s);
  assert.ok(at('class="brc-summary"') > 0);
  assert.ok(at('class="brc-summary"') < at('Kiểm tra lệnh'));
  assert.ok(at('Kiểm tra lệnh') < at('id="brc-baserate"'));
  assert.ok(at('id="brc-baserate"') < at('id="brc-expl"'));
  assert.ok(at('id="brc-expl"') < at('Thống kê lịch sử, không phải dự báo hay khuyến nghị'));
});

test('both response shapes render the same card; verdict/confidence/proceed never shown', () => {
  const a = String(pretradeView(LEGACY));
  const b = String(pretradeView({ ...CARD, verdict: 'BEARISH', confidence: 0.9, proceed_recommendation: false, advice_id: 3 }));
  assert.equal(a, b);
  for (const out of [a, b]) {
    for (const banned of ['Nên', 'BULLISH', 'BEARISH', 'GO', 'NEUTRAL', '0,83', '83%', 'Độ tin cậy cao', 'proceed']) {
      assert.ok(!out.includes(banned), `must not contain ${banned}`);
    }
  }
});

test('baserate numbers: x/n lần, P10/P50/P90 signed and toned, baseline, period', () => {
  const out = String(baseRateCardView(CARD));
  assert.match(out, /29\/47 lần/);
  assert.match(out, /<span class="num down">−8,0%<\/span>/);
  assert.match(out, /<span class="num up">\+2,1%<\/span>/);
  assert.match(out, /<span class="num up">\+11,0%<\/span>/);
  assert.match(out, /52% của 1\.200 ngày/);
  assert.match(out, /04\/01\/2016 – 14\/11\/2026/);
  assert.match(out, /<details class="brc-details"><summary>Xem số liệu<\/summary>/);
});

test('n < 30: visible small-sample warning, engine generic line not repeated', () => {
  const out = String(baseRateCardView(CARD));
  assert.match(out, /Mẫu nhỏ: 3 tháng có 12 lần \(dưới 30 lần\), kết quả kém tin cậy\./);
  assert.ok(!out.includes('Mốc có dưới 30 lần'));
  assert.match(out, /Có survivorship bias\./);
  // The warning sits before the collapsible details, i.e. it is not hidden.
  const sec = out.slice(out.indexOf('id="brc-baserate"'));
  assert.ok(sec.indexOf('Mẫu nhỏ') < sec.indexOf('<details'));
  assert.deepEqual(smallSampleHorizons(CARD.stats.baserate.data.horizons).map((h) => h.horizon), [60]);
  const big = { ...CARD, stats: { ...CARD.stats, baserate: { ...CARD.stats.baserate, warnings: [], data: { horizons: [horizon(20, '1 tháng', 47, 29)] } } } };
  assert.ok(!String(baseRateCardView(big)).includes('Mẫu nhỏ'));
});

test('risk checks as calm chips with factual labels; liquidity sessions to exit; unavailable reason', () => {
  const out = String(baseRateCardView(CARD));
  assert.match(out, /<span class="chip chip--warn">Lưu ý<\/span> <span>Cần hơn 5 phiên để thoát\.<\/span>/);
  assert.match(out, /<span class="chip chip--bad">Điểm chặn<\/span>/);
  assert.match(out, /<span class="chip chip--none">Thông tin<\/span>/);
  assert.match(out, /Khoảng <b class="num">3<\/b> phiên để thoát hết/);
  assert.match(out, /250,0 tỷ đ/);
  assert.match(out, /<span class="ceil">2 trần<\/span> · <span class="floor">1 sàn<\/span>/);
  assert.match(out, /Lịch sử chưa đủ dài\./);
  assert.match(out, /Đã chạm<\/span> <span>Giá đã xuống dưới MA200\./);
});

test('explanation source label: AI vs automatic summary', () => {
  assert.match(String(baseRateCardView(CARD)), /AI diễn giải số liệu/);
  const fb = String(baseRateCardView({ ...CARD, explanation: { source: 'fallback', summary: 'Tóm tắt.', points: [] } }));
  assert.match(fb, /Tóm tắt tự động/);
  assert.ok(!fb.includes('AI diễn giải'));
});

test('escaping: every API string is escaped', () => {
  const out = plain(baseRateCardView({ ...CARD, ticker: '<img src=x onerror=1>' }));
  assert.ok(!out.includes('<img'));
  assert.ok(!out.includes('<script'));
  assert.ok(!out.includes('<i>'));
  assert.match(out, /Thẻ Base rate · &lt;img src=x onerror=1&gt;/);
  assert.match(out, /Tóm tắt Base rate &lt;b&gt;/);
  assert.match(out, /Ghi chú &lt;script&gt;/);
  assert.match(out, /&lt;i&gt;tần suất&lt;\/i&gt;/);
  assert.match(String(errorCardView('<x>')), /&lt;x&gt;/);
});

test('loading, empty and error states', () => {
  assert.match(String(loadingCardView()), /role="status">Đang tính Base rate…/);
  assert.match(String(pretradeView({ verdict: 'BULLISH' })), /Chưa có số liệu Base rate/);
  assert.equal(String(pretradeView(null)), String(emptyCardView()));
  assert.match(String(errorCardView('lỗi')), /role="alert"/);
  assert.match(cardErrorMessage({ status: 503 }), /mã 503/);
  assert.equal(cardErrorMessage({ status: 400, message: 'Mã không hợp lệ' }), 'Mã không hợp lệ');
  assert.equal(fmtMoney(124.6e6), '124,6 triệu đ');
});
