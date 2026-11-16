// node --test — journal actions: evaluate / AI replay messages and buttons.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { evaluateError, evaluateMessage, replayView } from '../js/screens/plans/decision-actions.js';
import { journalList } from '../js/screens/plans/view.js';
import { journalView } from '../js/screens/ticker/view.js';

test('evaluate: verdict + percent move (API sends percent), Vietnamese 404', () => {
  assert.equal(evaluateMessage({ ticker: 'FPT', outcome_verdict: 'CORRECT', outcome_pnl_pct: 5.5 }), 'Đã chấm FPT: quyết định đúng (giá +5,5% từ lúc ghi).');
  assert.equal(evaluateMessage({ ticker: 'HPG', outcome_verdict: 'INCORRECT', outcome_pnl_pct: -3 }), 'Đã chấm HPG: quyết định sai (giá −3,0% từ lúc ghi).');
  assert.match(evaluateError({ status: 404, message: 'Cannot evaluate outcome' }), /Chưa chấm được/);
  assert.equal(evaluateError({ status: 500, message: 'Lỗi máy chủ' }), 'Lỗi máy chủ');
});

test('replay view: AI-labelled, escaped, verdict sourced from prices', () => {
  const out = String(replayView({ outcome_verdict: 'MIXED', outcome_pnl_pct: 1.2, key_lesson: 'Đừng <vội>', what_went_right: ['a'], what_went_wrong: [],
    pattern_detected: null, suggested_adjustment: null, confidence: 0.6 }));
  assert.match(out, /class="ai-note"/);
  assert.match(out, /Đừng &lt;vội&gt;/);
  assert.match(out, /đúng một phần, \+1,2%\) tính từ giá, không do AI chấm/);
});

test('journal buttons: evaluate when not yet scored, AI replay when scored without a lesson', () => {
  const rows = [
    { id: 1, ticker: 'FPT', type: 'BUY', at: '2026-10-01T03:00:00Z', price: 1, rationale: 'a', verdict: null, pnl: null, lesson: null },
    { id: 2, ticker: 'FPT', type: 'SELL', at: '2026-10-02T03:00:00Z', price: 1, rationale: 'b', verdict: 'CORRECT', pnl: 0.1, lesson: null },
    { id: 3, ticker: 'FPT', type: 'HOLD', at: '2026-10-03T03:00:00Z', price: 1, rationale: 'c', verdict: 'CORRECT', pnl: 0.1, lesson: 'x' },
  ];
  const out = String(journalList(rows));
  assert.match(out, /data-evaluate="1"[^>]*>Chấm kết quả/);
  assert.match(out, /data-replay="2"[^>]*>Rút bài học \(AI\)/);
  assert.doesNotMatch(out, /data-(evaluate|replay)="3"/);
  const t = String(journalView('FPT', { journal: rows }));
  assert.match(t, /data-evaluate="1"/);
  assert.doesNotMatch(t, /data-replay/);
});
