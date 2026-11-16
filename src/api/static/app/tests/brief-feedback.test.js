// node --test — brief feedback buttons on "Hôm nay".
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { briefView, feedbackView } from '../js/screens/today/view.js';

const BRIEF = { id: 77, phase: 'morning', created_at: '2026-11-14T01:30:00Z', headline: 'H', summary: 'S', sentiment: 'neutral',
  key_movers: [], watchlist_alerts: [], action_items: [] };

test('feedback: three outcomes for a stored brief, none without an id', () => {
  const out = String(briefView(BRIEF, 'morning'));
  for (const k of ['acted', 'watching', 'skipped']) assert.match(out, new RegExp(`data-feedback="${k}" data-brief="77"`));
  assert.match(out, /role="group" aria-labelledby="fb-77"/);
  assert.equal(String(feedbackView(null)), '');
});

test('feedback: after sending, a confirmation replaces the buttons', () => {
  const out = String(briefView(BRIEF, 'morning', { sent: 'watching' }));
  assert.match(out, /Đã ghi nhận: Đang theo dõi/);
  assert.doesNotMatch(out, /data-feedback=/);
});
