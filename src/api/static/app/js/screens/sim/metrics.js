// screens/sim/metrics.js — pure numbers derived on the client from the simulator view
// (GET /api/v1/derivatives/sim). The locked backend stats (market.deriv_sim.stats) are shown
// as they come; everything here only adds views of the same trades and ticks: equity and
// drawdown curves, expectancy, P&L per day, exit reasons, points and holding time per trade.
import { fmtNumber, fmtPrice } from '../../core/format.js';

// Owner decision 18/11/2026: "Thuận Signal / Ngược Signal" instead of Follow/Fade (stored keys unchanged).
export const BOOK_LABEL = { base: 'Thuận Signal', fade: 'Ngược Signal' };
export const BOOK_NAME = { base: 'Thuận Signal (vào lệnh theo Signal)', fade: 'Ngược Signal (vào lệnh ngược Signal)' };
export const REASON = { signal: 'Signal đảo chiều', stop: 'Stop-loss', target: 'Take-profit', eod: 'Đóng cuối ngày', roll: 'Chuyển kỳ', stopped: 'Dừng Simulator' };
/** Intraday rule (market.deriv_sim): no new entries from 14:00, every Position closed at 14:25. */
export const INTRADAY_TEXT = 'Chỉ trong ngày: không mở lệnh mới từ 14:00, đóng mọi Position lúc 14:25';
const MINUS = '−';

/** API datetimes: ISO with offset (Postgres) or naive UTC (SQLite) → epoch ms, or NaN. */
export function parseAt(v) {
  if (v === null || v === undefined || v === '') return NaN;
  if (typeof v === 'number') return v;
  const s = String(v);
  return Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(s) || !s.includes('T') ? s : `${s}Z`);
}

const dayFmt = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit' });
/** ICT calendar day "2026-11-17" for an epoch ms. */
export const ictDay = (ms) => dayFmt.format(new Date(ms));
/** "2026-11-17" → "17/11". */
export const dayLabel = (key) => `${key.slice(8, 10)}/${key.slice(5, 7)}`;

/** Signed VND: 2640000 → "+2.640.000", −1500 → "−1.500", 0 → "0". */
export function fmtSigned(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  const s = fmtPrice(v);
  return Math.round(Number(v)) > 0 ? `+${s}` : s;
}

/** Compact VND for axes and tight spots: 2640000 → "+2,64 tr", −1.2e9 → "−1,2 tỷ". */
export function fmtMoneyShort(v, { sign = true } = {}) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  const n = Number(v), a = Math.abs(n);
  const pre = n < 0 ? MINUS : sign && n > 0 ? '+' : '';
  const trim = (x, d) => { const s = fmtNumber(x, d); return s.includes(',') ? s.replace(/0+$/, '').replace(/,$/, '') : s; };
  if (a >= 1e9) return `${pre}${trim(a / 1e9, 2)} tỷ`;
  if (a >= 1e6) return `${pre}${trim(a / 1e6, a >= 1e8 ? 0 : a >= 1e7 ? 1 : 2)} tr`;
  return `${pre}${fmtPrice(a)}`;
}

/** Points with sign, one decimal: 15 → "+15,0". */
export function fmtPoints(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  const s = fmtNumber(Math.abs(v), 1);
  return v > 0.04 ? `+${s}` : v < -0.04 ? `${MINUS}${s}` : '0,0';
}

export const tone = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : 'ref');

/** Points captured by a trade (positive = in the trade's favour), at exit or at `mark`. */
export function tradePoints(t, mark = t.exit_price) {
  if (mark === null || mark === undefined || t.entry_price === null || t.entry_price === undefined) return null;
  const d = (mark - t.entry_price) * (t.side === 'SHORT' ? -1 : 1);
  return Math.round(d * 10) / 10;
}

/** Holding time in minutes between two datetimes (null when either is missing). */
export function minutesBetween(a, b) {
  const x = parseAt(a), y = parseAt(b);
  return Number.isFinite(x) && Number.isFinite(y) ? Math.max(0, Math.round((y - x) / 60000)) : null;
}

/** 45 → "45 phút", 135 → "2 giờ 15 phút", 1500 → "1 ngày 1 giờ". */
export function fmtDuration(min) {
  if (min === null || min === undefined) return '—';
  if (min < 60) return `${min} phút`;
  const d = Math.floor(min / 1440), h = Math.floor((min % 1440) / 60), m = min % 60;
  if (d) return h ? `${d} ngày ${h} giờ` : `${d} ngày`;
  return m ? `${h} giờ ${m} phút` : `${h} giờ`;
}

/**
 * Derived results of closed trades (newest first or any order). Mirrors the backend rule that a
 * break-even trade is not a win. Expectancy = average realized P&L per closed trade.
 */
export function tradeStats(trades = []) {
  const closed = trades.filter((t) => t.realized_pnl !== null && t.realized_pnl !== undefined);
  const pnls = closed.map((t) => Number(t.realized_pnl));
  const wins = pnls.filter((p) => p > 0), losses = pnls.filter((p) => p < 0);
  const sum = (xs) => xs.reduce((s, v) => s + v, 0);
  const pts = closed.map((t) => tradePoints(t)).filter((v) => v !== null);
  const mins = closed.map((t) => minutesBetween(t.entry_at, t.exit_at)).filter((v) => v !== null);
  const n = closed.length;
  return {
    n,
    wins: wins.length,
    losses: losses.length,
    winRate: n ? wins.length / n : null,
    total: sum(pnls),
    expectancy: n ? sum(pnls) / n : null,
    avgPoints: pts.length ? sum(pts) / pts.length : null,
    avgWin: wins.length ? sum(wins) / wins.length : null,
    avgLoss: losses.length ? sum(losses) / losses.length : null,
    profitFactor: losses.length ? sum(wins) / -sum(losses) : null,
    avgMinutes: mins.length ? sum(mins) / mins.length : null,
  };
}

/** Running peak-to-trough drawdown (≤ 0) of a series; nulls stay null and do not reset the peak. */
export function drawdown(values) {
  let peak = -Infinity;
  return values.map((v) => {
    if (v === null || v === undefined || !Number.isFinite(v)) return null;
    peak = Math.max(peak, v);
    return v - peak;
  });
}

/**
 * Union time axis of both books' ticks (scans are every 5 minutes in trading hours only, so
 * an index axis skips nights and the lunch break). Each book gets values aligned to it.
 * @returns {{times:number[], books: Record<string,{equity:(number|null)[], price:(number|null)[], side:(string|null)[]}>}}
 */
export function buildTimeline(books = {}) {
  const set = new Set();
  for (const b of Object.values(books)) for (const k of b?.ticks ?? []) { const t = parseAt(k.at); if (Number.isFinite(t)) set.add(t); }
  const times = [...set].sort((a, b) => a - b);
  const pos = new Map(times.map((t, i) => [t, i]));
  const out = {};
  for (const [name, b] of Object.entries(books)) {
    const equity = new Array(times.length).fill(null);
    const price = new Array(times.length).fill(null);
    const side = new Array(times.length).fill(null);
    for (const k of b?.ticks ?? []) {
      const i = pos.get(parseAt(k.at));
      if (i === undefined) continue;
      equity[i] = k.equity ?? null;
      price[i] = k.price ?? null;
      side[i] = k.side ?? null;
    }
    out[name] = { equity, price, side };
  }
  return { times, books: out };
}

/**
 * Restrict a timeline to the latest ICT session. Equity is rebased to 0 at the session start
 * (the last value before it), so the curve reads as "P&L trong phiên".
 * @returns {{times:number[], books:object, day:string|null, base:Record<string,number>}}
 */
export function lastSession(tl) {
  const n = tl.times.length;
  if (!n) return { ...tl, day: null, base: {} };
  const day = ictDay(tl.times[n - 1]);
  let start = n - 1;
  while (start > 0 && ictDay(tl.times[start - 1]) === day) start -= 1;
  const books = {}, base = {};
  for (const [name, b] of Object.entries(tl.books)) {
    let b0 = 0;
    for (let i = start - 1; i >= 0; i--) if (b.equity[i] != null) { b0 = b.equity[i]; break; }
    base[name] = b0;
    books[name] = {
      equity: b.equity.slice(start).map((v) => (v == null ? null : v - b0)),
      price: b.price.slice(start),
      side: b.side.slice(start),
    };
  }
  return { times: tl.times.slice(start), books, day, base };
}

/** Index of the last time ≤ t (or the first one if t is earlier); −1 when outside the window. */
export function indexAt(times, t) {
  if (!times.length || !Number.isFinite(t) || t < times[0] - 5 * 60000 || t > times[times.length - 1] + 5 * 60000) return -1;
  let lo = 0, hi = times.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (times[mid] <= t) lo = mid; else hi = mid - 1;
  }
  return lo;
}

/** Entry/exit markers of trades that fall inside the tick window. */
export function tradeMarkers(times, trades = [], open = null) {
  const out = [];
  for (const t of [...trades, ...(open ? [open] : [])]) {
    const ei = indexAt(times, parseAt(t.entry_at));
    if (ei >= 0) out.push({ i: ei, value: t.entry_price, kind: t.side === 'SHORT' ? 'short' : 'long', trade: t });
    if (t.exit_at && t.exit_price !== null && t.exit_price !== undefined) {
      const xi = indexAt(times, parseAt(t.exit_at));
      if (xi >= 0) out.push({ i: xi, value: t.exit_price, kind: (t.realized_pnl ?? 0) > 0 ? 'win' : 'loss', trade: t });
    }
  }
  return out;
}

/** Realized P&L per ICT day of exit, oldest first, last `limit` days. */
export function dailyPnl(trades = [], limit = 20) {
  const days = new Map();
  for (const t of trades) {
    const ms = parseAt(t.exit_at);
    if (!Number.isFinite(ms) || t.realized_pnl === null || t.realized_pnl === undefined) continue;
    const k = ictDay(ms);
    const d = days.get(k) ?? { day: k, pnl: 0, n: 0, wins: 0 };
    d.pnl += Number(t.realized_pnl);
    d.n += 1;
    if (t.realized_pnl > 0) d.wins += 1;
    days.set(k, d);
  }
  return [...days.values()].sort((a, b) => (a.day < b.day ? -1 : 1)).slice(-limit);
}

/** Closed trades grouped by exit reason, in a fixed order; reasons with no trade are kept (n = 0). */
export function byReason(trades = []) {
  const keys = ['signal', 'stop', 'target', 'eod', 'roll'];
  const rows = new Map(keys.map((k) => [k, { reason: k, n: 0, wins: 0, pnl: 0 }]));
  for (const t of trades) {
    if (t.realized_pnl === null || t.realized_pnl === undefined) continue;
    const k = t.exit_reason ?? 'stopped';
    if (!rows.has(k)) rows.set(k, { reason: k, n: 0, wins: 0, pnl: 0 });
    const r = rows.get(k);
    r.n += 1;
    r.pnl += Number(t.realized_pnl);
    if (t.realized_pnl > 0) r.wins += 1;
  }
  return [...rows.values()];
}

/**
 * Where the mark sits between Stop-loss (0) and Target (1), side-independent: moving right is
 * always in the trade's favour. Returns null when either level is off.
 */
export function gauge(open) {
  if (!open || open.stop_price == null || open.target_price == null || open.stop_price === open.target_price) return null;
  const span = open.target_price - open.stop_price;
  const at = (p) => (p - open.stop_price) / span;
  const mark = open.mark_price ?? open.entry_price;
  const raw = at(mark);
  return {
    entry: at(open.entry_price),
    mark: Math.min(1, Math.max(0, raw)),
    beyond: raw < 0 ? 'stop' : raw > 1 ? 'target' : null,
    toStop: Math.abs(mark - open.stop_price),
    toTarget: Math.abs(open.target_price - mark),
  };
}

/** Equity now of a book: realized total + unrealized of its open position. */
export function equityNow(book) {
  return (book?.stats?.total_pnl ?? 0) + (book?.open?.unrealized_pnl ?? 0);
}
