// node --test — "Hôm nay" views.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { attentionView, briefView, decisionsView, phaseNav, plansView, todayView } from '../js/screens/today/view.js';

const BRIEF = { id: 1, phase: 'morning', created_at: '2026-11-16T00:30:00Z', headline: 'Thị trường chờ <b>dữ liệu</b>', summary: 'VN-Index đi ngang.',
  sentiment: 'neutral', key_movers: ['FPT'], watchlist_alerts: [], action_items: ['Xem lại HPG'] };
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
  assert.match(out, /class="ai-note"><a href="#\/danh-muc">xem số liệu/);
  assert.match(out, /Việc nên làm[\s\S]*Xem lại HPG/);
  assert.doesNotMatch(out, /Cảnh báo trong danh sách theo dõi/);
  const empty = String(briefView(null, 'eod'));
  assert.match(empty, /Chưa có brief cuối phiên/);
  assert.match(empty, /data-generate="eod"/);
});

test('attention + plans + decisions', () => {
  assert.match(String(attentionView(ATT)), /href="#\/ma\/HPG"[\s\S]*Trong ngày[\s\S]*Quá hạn xem lại/);
  const watch = String(plansView(PLANS));
  assert.match(watch, /HPG[\s\S]*Kế hoạch sai[\s\S]*VNM[\s\S]*Chưa kiểm tra/);
  assert.doesNotMatch(watch, /Đúng hướng/);
  assert.match(watch, /1 kế hoạch khác đang đúng kế hoạch/);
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
  assert.match(e, /Đèn kế hoạch[\s\S]*Quyết định hôm nay/);
});
