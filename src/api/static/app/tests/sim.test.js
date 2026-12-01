// node --test — Simulator: derived metrics (equity, drawdown, expectancy, P&L per day, gauge) and views.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { plain } from './_plain.js';

import { niceTicks } from '../js/charts/core.js';
import { areaPath, linePath } from '../js/charts/timeline.js';
import {
  BOOK_LABEL, REASON, buildTimeline, byReason, dailyPnl, drawdown, equityNow, fmtDuration, fmtMoneyShort, fmtPoints, fmtSigned, gauge,
  indexAt, minutesBetween, parseAt, tradeMarkers, tradePoints, tradeStats,
} from '../js/screens/sim/metrics.js';
import { compareCard, signalLine, equityByDay, reasonsCard, simModel, simView } from '../js/screens/sim/view.js';

const T = (iso) => `2026-11-${iso}`;
const TRADES = [ // newest first, like the API
  { id: 4, side: 'SHORT', qty: 1, entry_price: 1850, exit_price: 1855, entry_at: T('17T03:00:00Z'), exit_at: T('17T03:40:00Z'), exit_reason: 'stop', realized_pnl: -510000 },
  { id: 3, side: 'LONG', qty: 1, entry_price: 1830, exit_price: 1860, entry_at: T('16T02:00:00Z'), exit_at: T('16T06:15:00Z'), exit_reason: 'target', realized_pnl: 2990000 },
  { id: 2, side: 'LONG', qty: 1, entry_price: 1840, exit_price: 1840, entry_at: T('16T01:50:00Z'), exit_at: T('16T01:55:00Z'), exit_reason: 'signal', realized_pnl: -10000 },
  { id: 1, side: 'SHORT', qty: 1, entry_price: 1845, exit_price: 1835, entry_at: T('14T02:00:00'), exit_at: T('14T03:00:00'), exit_reason: 'signal', realized_pnl: 990000 },
];

test('parseAt treats naive datetimes as UTC and keeps offsets', () => {
  assert.equal(parseAt('2026-11-14T02:00:00'), Date.UTC(2026, 10, 14, 2));
  assert.equal(parseAt('2026-11-14T09:00:00+07:00'), Date.UTC(2026, 10, 14, 2));
  assert.ok(Number.isNaN(parseAt(null)));
});

test('signed and compact money, points, durations', () => {
  assert.equal(fmtSigned(2640000), '+2.640.000');
  assert.equal(fmtSigned(-1500), '−1.500');
  assert.equal(fmtSigned(0), '0');
  assert.equal(fmtMoneyShort(2640000), '+2,64 tr');
  assert.equal(fmtMoneyShort(-12500000), '−12,5 tr');
  assert.equal(fmtMoneyShort(100000000), '+100 tr');
  assert.equal(fmtMoneyShort(1.2e9), '+1,2 tỷ');
  assert.equal(fmtMoneyShort(3e6, { sign: false }), '3 tr');
  assert.equal(fmtPoints(15), '+15,0');
  assert.equal(fmtPoints(-4.25), '−4,3');
  assert.equal(fmtDuration(45), '45 phút');
  assert.equal(fmtDuration(135), '2 giờ 15 phút');
  assert.equal(fmtDuration(1500), '1 ngày 1 giờ');
  assert.equal(minutesBetween(TRADES[1].entry_at, TRADES[1].exit_at), 255);
});

test('trade points follow the side', () => {
  assert.equal(tradePoints(TRADES[0]), -5);
  assert.equal(tradePoints(TRADES[1]), 30);
  assert.equal(tradePoints({ side: 'SHORT', entry_price: 1838.5 }, 1812.1), 26.4);
});

test('tradeStats: break-even is not a win; expectancy = mean P&L; PF needs a loss', () => {
  const s = tradeStats(TRADES);
  assert.equal(s.n, 4);
  assert.equal(s.wins, 2);
  assert.equal(s.losses, 2);
  assert.equal(s.winRate, 0.5);
  assert.equal(s.total, 3460000);
  assert.equal(s.expectancy, 865000);
  assert.equal(s.profitFactor, 3980000 / 520000);
  assert.equal(s.avgPoints, (-5 + 30 + 0 + 10) / 4);
  assert.equal(tradeStats([]).expectancy, null);
  assert.equal(tradeStats([TRADES[1]]).profitFactor, null);
});

test('drawdown is the distance below the running peak; nulls pass through', () => {
  assert.deepEqual(drawdown([0, 5, 3, null, 7, 2]), [0, 0, -2, null, 0, -5]);
  assert.deepEqual(drawdown([-3, -5, -1]), [0, -2, 0]);
});

test('timeline: union of both books, aligned values, markers inside the window', () => {
  const books = {
    base: { ticks: [{ at: T('16T02:00:00Z'), price: 1830, side: 'LONG', equity: 0 }, { at: T('16T02:05:00Z'), price: 1832, side: 'LONG', equity: 190000 }] },
    fade: { ticks: [{ at: T('16T02:05:00Z'), price: 1832, side: 'SHORT', equity: -210000 }, { at: T('16T02:10:00Z'), price: 1833, side: null, equity: -300000 }] },
  };
  const tl = buildTimeline(books);
  assert.equal(tl.times.length, 3);
  assert.deepEqual(tl.books.base.equity, [0, 190000, null]);
  assert.deepEqual(tl.books.fade.equity, [null, -210000, -300000]);
  assert.equal(indexAt(tl.times, parseAt(T('16T02:07:00Z'))), 1);
  assert.equal(indexAt(tl.times, parseAt(T('15T02:00:00Z'))), -1);
  const mk = tradeMarkers(tl.times, [TRADES[1], TRADES[2]]);
  assert.deepEqual(mk.map((k) => k.kind), ['long', 'loss']); // #3 entry inside (exit after); #2 exit inside (entry before)
});

test('P&L per ICT day of exit and exit reasons', () => {
  const d = dailyPnl(TRADES);
  assert.deepEqual(d.map((x) => [x.day, x.pnl, x.n, x.wins]), [['2026-11-14', 990000, 1, 1], ['2026-11-16', 2980000, 2, 1], ['2026-11-17', -510000, 1, 0]]);
  // 23:30 UTC on the 16th is the 17th in ICT
  assert.equal(dailyPnl([{ exit_at: T('16T23:30:00Z'), realized_pnl: 1 }])[0].day, '2026-11-17');
  const r = byReason(TRADES);
  assert.deepEqual(r.map((x) => [x.reason, x.n, x.wins]), [['signal', 2, 1], ['stop', 1, 0], ['target', 1, 1], ['eod', 0, 0], ['roll', 0, 0]]);
});

test('gauge: Stop-loss = 0, Target = 1 for both sides; clamps beyond', () => {
  const g = gauge({ side: 'SHORT', entry_price: 1838.5, stop_price: 1853.5, target_price: 1808.5, mark_price: 1812.1 });
  assert.ok(Math.abs(g.entry - 1 / 3) < 1e-9);
  assert.ok(g.mark > 0.9 && g.mark < 0.93);
  assert.ok(Math.abs(g.toTarget - 3.6) < 1e-9);
  assert.equal(gauge({ side: 'LONG', entry_price: 10, stop_price: 5, target_price: 20, mark_price: 25 }).beyond, 'target');
  assert.equal(gauge({ side: 'LONG', entry_price: 10, stop_price: null, target_price: 20 }), null);
  assert.equal(equityNow({ stats: { total_pnl: 1000 }, open: { unrealized_pnl: -300 } }), 700);
});

test('niceTicks and SVG paths', () => {
  assert.deepEqual(niceTicks(0, 10, 4), [0, 2.5, 5, 7.5, 10]);
  assert.deepEqual(niceTicks(-1.3e6, 2.7e6, 4), [-2e6, -1e6, 0, 1e6, 2e6, 3e6]);
  const id = (v) => v;
  assert.equal(linePath([1, null, 2, 3], id, id), 'M0.0,1.0M2.0,2.0L3.0,3.0');
  assert.equal(areaPath([1, null], id, id, 9), 'M0.0,9.0L0.0,1.0L0.0,9.0Z');
});

const OPEN = { id: 9, strategy: 'base', contract_code: 'VN30F2612', side: 'SHORT', qty: 6, entry_price: 1838.5, stop_price: 1853.5, target_price: 1808.5,
  entry_at: T('17T02:00:00Z'), mark_price: 1834.1, unrealized_pnl: 2640000, initial_margin: 199000000, pnl_on_margin_pct: 1.33 };
const TICKS = [{ at: T('17T02:00:00Z'), price: 1838.5, side: 'SHORT', equity: 0 }, { at: T('17T02:05:00Z'), price: 1834.1, side: 'SHORT', equity: 2640000 }];

test('sim view with 0 closed trades: signed open P&L, empty-state sentences, charts slots', () => {
  const s = { config: { active: true, series: 'F2M', qty: 6, mode: 'follow', stop_points: 15, target_points: 30 }, primary: 'base',
    open: OPEN, trades: [], stats: { trades: 0, wins: 0, total_pnl: 0, max_drawdown: 0, profit_factor: null }, ticks: TICKS,
    books: { base: { open: OPEN, trades: [], stats: { trades: 0, total_pnl: 0, max_drawdown: 0 }, ticks: TICKS }, fade: { open: null, trades: [], stats: { trades: 0, total_pnl: 0, max_drawdown: 0 }, ticks: [] } } };
  const out = plain(simView(s, parseAt(T('17T04:15:00Z'))));
  assert.match(out, /NAV<\/div><div class="big num"><span class="pnl up">\+2\.640\.000/);
  assert.match(out, /Unrealized P&amp;L[\s\S]*\+1,3% trên Margin · \+4,4 điểm/);
  assert.match(out, /Thống kê có sau lệnh đóng đầu tiên/);
  assert.match(out, /data-chart="equity"/);
  assert.match(out, /data-chart="sim-price"/);
  assert.match(out, /P&L theo ngày hiện sau lệnh đóng đầu tiên/);
  assert.match(out, /▼<\/span> Short 6 HĐ<\/b> VN30F2612/);
  assert.match(out, /Cách Stop-loss <b class="num">19,4<\/b> điểm · cách Target <b class="num">25,6<\/b> điểm/);
  assert.match(out, /Thời gian giữ<\/dt><dd>2 giờ 15 phút/);
  assert.doesNotMatch(out, /↑/); // signed values, not arrow-only
});

test('sim view with trades: KPIs with n, comparison, reasons, trades table with points and duration', () => {
  const stats = { trades: 4, wins: 2, losses: 2, win_rate: 0.5, total_pnl: 3460000, max_drawdown: -520000, profit_factor: 7.65, avg_win: 1990000, avg_loss: -260000 };
  const s = { config: { active: false, mode: 'auto' }, primary: 'fade', open: null, trades: TRADES, stats, ticks: [],
    books: { base: { open: null, trades: [], stats: { trades: 0, total_pnl: 0, max_drawdown: 0 }, ticks: [] }, fade: { open: null, trades: TRADES, stats, ticks: [] } } };
  const m = simModel(s);
  assert.equal(m.primary, 'fade');
  const out = String(simView(s, 0, m));
  assert.match(out, /2\/4[\s\S]*Win rate 50% · n = 4 · độ tin cậy không đủ/);
  assert.match(out, /Expectancy[\s\S]*\+865\.000/);
  assert.match(out, /Chưa có tick nào/);
  assert.match(out, /−5,0[\s\S]*−510\.000[\s\S]*40 phút[\s\S]*Stop-loss/);
  const cmp = String(compareCard(m));
  assert.match(cmp, /Book chính: Ngược Signal[\s\S]*>Ngược Signal \(chính\)<\/th>/);
  assert.doesNotMatch(cmp, /data-label="[^"]*</);
  const why = String(reasonsCard(m));
  assert.match(why, /Take-profit[\s\S]*1\/1 có lãi[\s\S]*\+2,99 tr/);
  assert.match(why, /Chuyển kỳ[\s\S]*0 lệnh/);
});

test('equity table fallback: one row per session, newest first', () => {
  const m = simModel({ primary: 'base', books: { base: { ticks: [
    { at: T('16T02:00:00Z'), price: 1, equity: 100 }, { at: T('16T03:00:00Z'), price: 1, equity: 50 }, { at: T('17T02:00:00Z'), price: 1, equity: 300 }] } } });
  assert.deepEqual(equityByDay(m).map((r) => [r.day, r.eq, r.dd]), [['17/11', 250, 0]]); // default: latest session, from 0 at its start
  const all = simModel({ primary: 'base', books: m.books }, null, 'all');
  assert.deepEqual(equityByDay(all).map((r) => [r.day, r.eq, r.dd]), [['17/11', 300, 0], ['16/11', 50, -50]]);
});

test('intraday: charts default to the latest session, equity rebased to 0 at its start', () => {
  const ticks = [
    { at: T('16T02:00:00Z'), price: 1850, equity: 0 }, { at: T('16T07:25:00Z'), price: 1855, equity: 400 },
    { at: T('17T02:00:00Z'), price: 1860, equity: 400 }, { at: T('17T03:00:00Z'), price: 1858, equity: 150 }, { at: T('17T04:00:00Z'), price: 1862, equity: 650 }];
  const s = { primary: 'base', open: null, trades: [], stats: { total_pnl: 650 }, books: { base: { open: null, trades: [], stats: { total_pnl: 650 }, ticks } } };
  const m = simModel(s);
  assert.equal(m.range, 'day');
  assert.equal(m.sessions, 2);
  assert.deepEqual(m.equity, [0, -250, 250]);
  assert.deepEqual(m.dd, [0, -250, 0]);
  assert.deepEqual(m.price, [1860, 1858, 1862]);
  assert.deepEqual(m.session, { day: '2026-11-17', label: '17/11', pnl: 250 });
  assert.equal(m.mtmDrawdown, -250);
  const out = String(simView(s, 0, m));
  assert.match(out, /NAV trong phiên/);
  assert.match(out, /Phiên 17\/11: \+250/);
  assert.match(out, /data-sim-range="day" aria-pressed="true">Phiên 17\/11/);
  assert.match(out, /data-sim-range="all" aria-pressed="false">Toàn bộ \(2 phiên\)/);
  const all = simModel(s, null, 'all');
  assert.deepEqual(all.equity, [0, 400, 400, 150, 650]);
  assert.match(String(simView(s, 0, all)), /NAV theo thời gian/);
  // one session only: no switch
  const one = simModel({ ...s, books: { base: { ...s.books.base, ticks: ticks.slice(2) } } });
  assert.doesNotMatch(String(simView(s, 0, one)), /data-sim-range/);
});

test('Book names and eod reason (owner 18/11/2026)', () => {
  assert.deepEqual(BOOK_LABEL, { base: 'Thuận Signal', fade: 'Ngược Signal' });
  assert.equal(REASON.eod, 'Đóng cuối ngày');
});

test('price chart switches between the two Books\' trades (owner: Book switch)', () => {
  const ticks = [{ at: T('16T02:00:00Z'), price: 1850, equity: 0 }, { at: T('17T02:00:00Z'), price: 1860, equity: 0 }];
  const s = { primary: 'base', open: null, trades: [], stats: {},
    books: { base: { open: null, trades: [], stats: {}, ticks }, fade: { open: null, trades: TRADES, stats: {}, ticks } } };
  const def = simModel(s);
  assert.equal(def.px.book, 'base');
  assert.equal(def.px.switchable, true);
  const fade = simModel(s, 'fade');
  assert.equal(fade.px.book, 'fade');
  assert.ok(fade.px.markers.length >= def.px.markers.length);
  assert.equal(simModel(s, 'nope').px.book, 'base');
  const out = String(simView(s, 0, fade));
  assert.match(out, /data-price-book="base" aria-pressed="false">Thuận Signal · chính/);
  assert.match(out, /data-price-book="fade" aria-pressed="true">Ngược Signal/);
  assert.match(out, /Lệnh đóng trong khung biểu đồ · Ngược Signal/);
});

test('signal line: today\'s signal, what the primary book does, and stale or missing runs', () => {
  const now = parseAt(T('17T04:15:00Z'));
  const neutral = plain(signalLine({ last_signal: 'TRUNG_TINH', last_run_at: T('17T04:10:00Z') }, 'base', now));
  assert.match(neutral, /Tín hiệu hôm nay[\s\S]*Neutral[\s\S]*đứng ngoài, chờ tín hiệu/);
  assert.match(plain(signalLine({ last_signal: 'NGHIENG_TRANH', last_run_at: T('17T04:10:00Z') }, 'base', now)), /Lean avoid[\s\S]*Short/);
  assert.match(plain(signalLine({ last_signal: 'NGHIENG_TRANH', last_run_at: T('17T04:10:00Z') }, 'fade', now)), /Lean avoid[\s\S]*Long/);
  assert.match(plain(signalLine({ last_signal: 'NGHIENG_MUA', last_run_at: T('16T04:10:00Z') }, 'base', now)), /Tín hiệu lần quét cuối[\s\S]*Long/);
  assert.equal(String(signalLine({ last_signal: null, last_run_at: null }, 'base', now)), '');
});
