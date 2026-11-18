// node --test — "Hôm nay" views.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { attentionView, briefView, extremeItem, extremesView, decisionsView, phaseNav, plansView, todayView } from '../js/screens/today/view.js';

const BRIEF = { id: 1, phase: 'morning', created_at: '2026-11-16T00:30:00Z', headline: 'Thị trường chờ <b>dữ liệu</b>', summary: 'VN-Index đi ngang.',
  format: 'legacy', summary_source: 'ai', extremes: [], key_movers: ['FPT'], watchlist_alerts: [], action_items: ['Xem lại HPG'] };
const ATT = [{ kind: 'overdue_review', ticker: 'HPG', message: 'Chưa xem lại 21 ngày', urgency: 'high', at: '2026-11-16T00:00:00Z' }];
const PLANS = [{ ticker: 'HPG', id: 2, light: 'do', summary: 'Thủng mức sai', checked_at: null },
  { ticker: 'VNM', id: 3, light: null, summary: null, checked_at: null },
  { ticker: 'FPT', id: 1, light: 'xanh', summary: 'Đúng hướng', checked_at: null }];
const DEC = [{ id: 9, ticker: 'FPT', type: 'SELL', at: '2026-11-16T06:00:00Z', price: 124600, quantity: 500, rationale: 'Chốt một phần', verdict: null, pnl: null }];

test('phase nav marks the current phase', () => {
  const out = String(phaseNav('session'));
  assert.match(out, /data-phase="session" aria-pressed="true">Trong phiên/);
  assert.match(out, /data-phase="morning" aria-pressed="false"/);
});

test('brief: AI label + link to numbers, escaped; empty state offers generation', () => {
  const out = String(briefView(BRIEF, 'morning'));
  assert.match(out, /Thị trường chờ &lt;b&gt;dữ liệu&lt;\/b&gt;/);
  assert.match(out, /AI diễn giải số liệu<\/p><p class="story">VN-Index đi ngang/);
  assert.match(out, /<a href="#\/danh-muc">xem số liệu/);
  // legacy brief: headline + summary only, no lists and no extremes section
  assert.doesNotMatch(out, /Việc nên làm|Mã đáng chú ý|Alert trong Watchlist|mức cực đoan/);
  const empty = String(briefView(null, 'eod'));
  assert.match(empty, /Chưa có brief cuối phiên/);
  assert.match(empty, /data-generate="eod"/);
});

test('attention + plans + decisions', () => {
  assert.match(String(attentionView(ATT)), /href="#\/ma\/HPG"[\s\S]*Trong ngày[\s\S]*Quá hạn xem lại/);
  const watch = String(plansView(PLANS));
  assert.match(watch, /HPG[\s\S]*Plan sai[\s\S]*VNM[\s\S]*Chưa kiểm tra/);
  assert.doesNotMatch(watch, /Đúng hướng/);
  assert.match(watch, /1 Plan khác đang đúng Plan/);
  assert.match(String(plansView(PLANS, { all: true })), /Đúng hướng/);
  assert.match(String(decisionsView(DEC)), /FPT[\s\S]*<b>Bán<\/b>[\s\S]*124\.600/);
  assert.match(String(decisionsView([])), /chưa ghi quyết định nào/);
});

test('phase layouts', () => {
  const meta = { partial: ['attention'] };
  const m = String(todayView({ data: { phase: 'morning', brief: BRIEF, attention: ATT, plans: PLANS, decisions: [] }, meta }));
  assert.match(m, /Chưa tải được việc cần làm/);
  assert.match(m, /h-brief[\s\S]*h-att[\s\S]*h-plans/);
  const s = String(todayView({ data: { phase: 'session', brief: null, attention: ATT, plans: PLANS, decisions: [] }, meta: {} }));
  assert.doesNotMatch(s, /h-brief/);
  const e = String(todayView({ data: { phase: 'eod', brief: null, attention: [], plans: PLANS, decisions: DEC }, meta: {} }));
  assert.match(e, /Plan status[\s\S]*Quyết định hôm nay/);
});

const EXT = [
  { line: 'VN-Index lợi nhuận 20 phiên −8,5%: chỉ 12/2.450 phiên…', ticker: 'VNINDEX', metric: 'VN-Index lợi nhuận 20 phiên', value: '−8,5%',
    side: 'low', band: '≤P5', frequency: 'chỉ 12/2.450 phiên từ 01/2016 đến 11/2026 ở mức này hoặc thấp hơn', n: 2450, period: 'từ 01/2016 đến 11/2026' },
  { line: 'x', ticker: 'FPT', metric: 'Khối lượng so với 20 phiên', value: '2,10 lần', side: 'high', band: '≥P95',
    frequency: '3/25 phiên ở mức này hoặc cao hơn', n: 25, period: 'từ 10/2026 đến 11/2026' },
  { line: 'Dòng <i>chưa đọc</i> được', ticker: null, metric: null, value: null, side: null, band: null, frequency: null, n: null, period: null },
];
const NEW_BRIEF = { id: 5, phase: 'morning', created_at: '2026-11-18T00:30:00Z', headline: 'Hai chỉ số ở mức cực đoan', summary: 'VN-Index thấp so với lịch sử.',
  format: 'extremes', summary_source: 'rules', extremes: EXT, sentiment: 'bullish', key_movers: ['HPG'], watchlist_alerts: [], action_items: ['Mua FPT'] };

test('extremes brief: source label, structured rows, frequency + n, n<30 warning, raw line fallback', () => {
  const out = String(briefView(NEW_BRIEF, 'morning'));
  assert.match(out, /Tóm tắt tự động<\/p><p class="story">VN-Index thấp/);
  assert.doesNotMatch(out, /AI diễn giải/);
  assert.match(out, /Chỉ số ở mức cực đoan so với lịch sử/);
  assert.match(out, /VN-Index lợi nhuận 20 phiên<\/span> <b class="num">−8,5%<\/b>[\s\S]*Thấp bất thường \(≤P5\)[\s\S]*chỉ 12\/2\.450 phiên/);
  assert.doesNotMatch(out, /href="#\/ma\/VNINDEX"/);
  assert.match(out, /href="#\/ma\/FPT"[\s\S]*Cao bất thường \(≥P95\)[\s\S]*Chỉ có 25 phiên lịch sử — dưới 30, chưa đủ để kết luận/);
  assert.equal((out.match(/chưa đủ để kết luận/g) ?? []).length, 1);
  assert.match(out, /Dòng &lt;i&gt;chưa đọc&lt;\/i&gt; được/);
  // the extremes brief carries no lists and no market lean
  assert.doesNotMatch(out, /Mua FPT|Mã đáng chú ý/);
  const ai = String(briefView({ ...NEW_BRIEF, summary_source: 'ai' }, 'morning'));
  assert.match(ai, /AI diễn giải số liệu/);
});

test('extremes: empty list says so; item falls back to line when fields are missing', () => {
  assert.match(String(extremesView([])), /Không có chỉ số nào ở mức cực đoan so với lịch sử\./);
  assert.match(String(briefView({ ...NEW_BRIEF, extremes: [] }, 'eod')), /Không có chỉ số nào ở mức cực đoan/);
  assert.equal(String(extremeItem({ line: 'L', metric: 'M', value: null, side: 'low' })), '<li class="extreme"><p>L</p></li>');
});

test('brief never renders sentiment or a market lean', () => {
  for (const s of ['bullish', 'bearish', 'risk_on', 'risk_off', 'neutral']) {
    for (const b of [{ ...NEW_BRIEF, sentiment: s }, { ...BRIEF, sentiment: s }]) {
      const out = String(todayView({ data: { phase: 'morning', brief: b, attention: [], plans: [], decisions: [] }, meta: {} }));
      assert.doesNotMatch(out, /bullish|bearish|risk[-_ ]?on|risk[-_ ]?off|sentiment|Tích cực|Tiêu cực/i);
    }
  }
});
