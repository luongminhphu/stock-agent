// node --test — watchlist note / scan (pure parts) and the row actions on "Danh mục".
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildNote, NOTE_MAX, scanResultView } from '../js/screens/board/watch-manage.js';
import { boardCard, boardTable } from '../js/screens/board/view.js';

test('note: trimmed, empty clears, too long is a field error', () => {
  assert.deepEqual(buildNote('  chờ KQKD quý 4 ').body, { note: 'chờ KQKD quý 4' });
  assert.deepEqual(buildNote('').body, { note: '' });
  assert.deepEqual(buildNote(undefined).body, { note: '' });
  assert.match(buildNote('x'.repeat(NOTE_MAX + 1)).errors.note, /500/);
});

test('scan result: counts, signed change with arrow class, escaped description', () => {
  const out = String(scanResultView({ scanned_tickers: 4, triggered: 1, signals: { items: [
    { ticker: 'FPT', change_pct: 3.25, has_alerts: true, alert_count: 2, description: 'Vượt <đỉnh> 20 phiên' },
    { ticker: 'HPG', change_pct: -1.5, has_alerts: false, description: '' },
  ] } }));
  assert.match(out, /Đã quét <b>4<\/b> mã · <b>1<\/b> mã/);
  assert.match(out, /chg up num">\+3,25%/);
  assert.match(out, /chg down num">−1,50%/);
  assert.match(out, /2 Alert/);
  assert.match(out, /Vượt &lt;đỉnh&gt; 20 phiên/);
  assert.match(out, /không gọi AI/);
  assert.match(String(scanResultView({ scanned_tickers: 0, triggered: 0, signals: { items: [] } })), /Không có Signal/);
});

test('board rows: note / unwatch buttons only on watched rows, labelled with the ticker', () => {
  const ev = { episodes: 3, wins: 1, suggestion: 'KHONG_DU_TIEN_LE', p10: null };
  const rows = [
    { ticker: 'FPT', held: true, watched: false, evidence: ev, plan: null },
    { ticker: 'VNM', held: false, watched: true, evidence: ev, plan: null },
  ];
  assert.match(String(boardTable('t', 'cap', rows, { min: -0.2, max: 0.2 })), /Bằng chứng \(60 phiên\)/);
  const out = rows.map((r) => String(boardCard(r))).join(''); // actions live on the card, not in the table
  assert.match(out, /data-watch-note="VNM" aria-label="Ghi chú Watchlist VNM"/);
  assert.match(out, /data-watch-remove="VNM" aria-label="Bỏ VNM khỏi Watchlist"/);
  assert.doesNotMatch(out, /data-watch-remove="FPT"/);
});
