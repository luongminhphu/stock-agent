// screens/sim/view.js — pure views for "Simulator VN30F". Controls (data-sim-*) are wired in
// index.js → sim-dialog.js; charts are drawn by index.js into the [data-chart] slots, from the
// same model (simModel) the text summaries and table fallbacks here are built from.
// Results as natural frequency first ("W/N lệnh có lãi"), every rate with its sample size n.
import { html } from '../../core/escape.js';
import { confidenceLabel, fmtDate, fmtNumber, fmtPct, fmtPrice, fmtTime } from '../../core/format.js';
import { kpi, leanChip } from '../../components/evidence.js';
import { numTable } from '../../components/num-table.js';
import { chartFigure, lossMark, winMark } from '../../components/chart-figure.js';
import { term } from '../../components/term.js';
import { explainSlot } from '../../components/explain.js';
import { MODES } from './sim-dialog.js';
import {
  BOOK_LABEL, INTRADAY_TEXT, REASON, buildTimeline, lastSession, byReason, dailyPnl, dayLabel, drawdown, equityNow, fmtDuration, fmtMoneyShort,
  fmtPoints, fmtSigned, gauge, ictDay, parseAt, minutesBetween, tone, tradeMarkers, tradePoints, tradeStats,
} from './metrics.js';

const SIDE = { LONG: ['▲', 'Long'], SHORT: ['▼', 'Short'] };
const num = (v) => fmtNumber(v, Number.isInteger(v) ? 0 : 1);
const pt = (v) => (v === null || v === undefined ? '—' : fmtNumber(v, 1));
const pnl = (v, short = false) => (v === null || v === undefined ? '—'
  : html`<span class="pnl ${Math.round(v) ? tone(v) : ''}">${short ? fmtMoneyShort(v) : fmtSigned(v)}</span>`);
const side = (s) => SIDE[s] ?? ['', s ?? '—'];

/** "Cắt lỗ 15 điểm · Chốt lời 1,5×ATR" — ATR levels win over points when both are set. */
export function rulesText(c) {
  const lvl = (atr, pts) => (atr ? `${num(atr)}×ATR` : pts ? `${num(pts)} điểm` : 'tắt');
  return `Stop-loss ${lvl(c.stop_atr, c.stop_points)} · Take-profit ${lvl(c.target_atr, c.target_points)}`;
}

/** Everything the screen shows, derived once per payload (charts and text read the same numbers). */
export function simModel(s, priceBook = null, range = 'day') {
  const primary = s.primary === 'fade' ? 'fade' : 'base';
  const other = primary === 'base' ? 'fade' : 'base';
  const books = s.books ?? { [primary]: { open: s.open ?? null, trades: s.trades ?? [], stats: s.stats ?? {}, ticks: s.ticks ?? [] } };
  const full = buildTimeline(books);
  // Intraday Simulator: charts show the latest session by default (owner, 18/11/2026).
  const sess = lastSession(full);
  const sessions = new Set(full.times.map(ictDay)).size;
  const tl = range === 'all' ? full : sess;
  const lastOf = (xs) => { for (let i = (xs?.length ?? 0) - 1; i >= 0; i--) if (xs[i] != null) return xs[i]; return null; };
  const sessPnl = lastOf(sess.books[primary]?.equity);
  const main = tl.books[primary] ?? { equity: [], price: [], side: [] };
  const alt = tl.books[other] ?? null;
  // price is the same contract mark for both books; fill gaps of the primary from the other
  const price = main.price.map((p, i) => p ?? alt?.price[i] ?? null);
  const dd = drawdown(main.equity);
  const dayStarts = [];
  let prev = null;
  tl.times.forEach((t, i) => { const k = ictDay(t); if (k !== prev) { dayStarts.push({ i, day: k, label: dayLabel(k) }); prev = k; } });
  const bandsOf = (sides) => {
    const out = [];
    sides.forEach((sd, i) => {
      if (!sd) return;
      const last = out[out.length - 1];
      if (last && last[1] === i - 1) last[1] = i; else out.push([i, i]);
    });
    return out;
  };
  const bands = bandsOf(main.side);
  const open = s.open ?? books[primary]?.open ?? null;
  const trades = s.trades ?? books[primary]?.trades ?? [];
  // Price chart can show either book's entries/exits (owner: Book switch).
  const pxBook = priceBook && books[priceBook] ? priceBook : primary;
  const pxOpen = pxBook === primary ? open : books[pxBook]?.open ?? null;
  const pxTrades = pxBook === primary ? trades : books[pxBook]?.trades ?? [];
  const pxMarkers = tradeMarkers(tl.times, pxTrades, pxOpen);
  const finite = (xs) => xs.filter((v) => v !== null && Number.isFinite(v));
  return {
    primary, other, books, open, trades,
    range: range === 'all' ? 'all' : 'day', sessions,
    session: sess.day ? { day: sess.day, label: dayLabel(sess.day), pnl: sessPnl } : null,
    stats: s.stats ?? books[primary]?.stats ?? {},
    derived: tradeStats(trades),
    times: tl.times, dayStarts, bands, price,
    equity: main.equity, altEquity: alt?.equity ?? null, dd,
    // hero KPI: deepest drawdown over every session, whatever the chart window
    mtmDrawdown: (() => { const all = finite(drawdown(full.books[primary]?.equity ?? [])); return all.length ? Math.min(...all) : null; })(),
    markers: tradeMarkers(tl.times, trades, open),
    px: {
      book: pxBook, open: pxOpen, markers: pxMarkers,
      bands: pxBook === primary ? bands : bandsOf(tl.books[pxBook]?.side ?? []),
      switchable: Boolean(books[other]),
    },
    daily: dailyPnl(trades),
    reasons: byReason(trades),
    contract: open?.contract_code ?? trades[0]?.contract_code ?? null,
  };
}

function heroView(m) {
  const st = m.stats, d = m.derived, o = m.open;
  const n = st.trades ?? d.n;
  const eq = (st.total_pnl ?? 0) + (o?.unrealized_pnl ?? 0);
  const oPts = o ? tradePoints(o, o.mark_price) : null;
  const pf = st.profit_factor;
  return html`<div class="hero sim-hero">
    ${kpi({ label: 'NAV', term: 'nav', value: pnl(eq), sub: m.session?.pnl != null
      ? html`Phiên ${m.session.label}: ${fmtMoneyShort(m.session.pnl)} · Unrealized ${fmtMoneyShort(o?.unrealized_pnl ?? 0)}`
      : html`Realized ${fmtMoneyShort(st.total_pnl ?? 0)} · Unrealized ${fmtMoneyShort(o?.unrealized_pnl ?? 0)}` })}
    ${kpi({ label: 'Unrealized P&L', term: 'unrealized_pnl', value: o ? pnl(o.unrealized_pnl) : '0',
      sub: o ? `${o.pnl_on_margin_pct != null ? `${fmtPct(o.pnl_on_margin_pct / 100)} trên Margin · ` : ''}${fmtPoints(oPts)} điểm` : 'Không có Position mở' })}
    ${kpi({ label: 'Lệnh đã đóng', value: n ? `${st.wins ?? d.wins}/${n}` : '0',
      sub: n ? `có lãi · Win rate ${fmtPct(st.win_rate ?? d.winRate, { sign: false, digits: 0 })} · n = ${n} · độ tin cậy ${confidenceLabel(n)}`
        : 'Thống kê có sau lệnh đóng đầu tiên' })}
    ${kpi({ label: 'Profit factor', term: 'profit_factor', value: pf != null ? fmtNumber(pf, 2) : '—',
      sub: n ? (pf != null ? `TB lãi ${fmtMoneyShort(st.avg_win)} · TB lỗ ${fmtMoneyShort(st.avg_loss)}` : `chưa có lệnh lỗ · n = ${n}`) : 'cần lệnh đã đóng' })}
    ${kpi({ label: 'Expectancy', term: 'expectancy', value: d.n ? pnl(d.expectancy) : '—',
      sub: d.n ? `TB mỗi lệnh · ${fmtPoints(d.avgPoints)} điểm · n = ${d.n}` : 'TB P&L mỗi lệnh đã đóng' })}
    ${kpi({ label: 'Max drawdown', term: 'max_drawdown', value: pnl(st.max_drawdown ?? 0),
      sub: `theo lệnh đã đóng${m.mtmDrawdown != null ? ` · tính cả lệnh mở: ${fmtMoneyShort(m.mtmDrawdown)}` : ''}` })}
  </div>`;
}

const lineMark = (cls) => html`<svg class="legend-mark legend-line ${cls}" viewBox="0 0 20 12" aria-hidden="true"><path d="M1 6H19"></path></svg>`;
const entryMark = (dir) => html`<svg class="legend-mark" viewBox="0 0 12 12" aria-hidden="true"><path class="entry" d="${dir === 'up' ? 'M6 1L11.5 11H0.5Z' : 'M6 11L11.5 1H0.5Z'}"></path></svg>`;
const bandMark = html`<svg class="legend-mark" viewBox="0 0 12 12" aria-hidden="true"><rect class="band" x="0" y="0" width="12" height="12" rx="2"></rect></svg>`;

const noTicks = html`<p class="muted sim-empty">Chưa có tick nào. Khi Simulator chạy, bot quét 5 phút một lần trong giờ giao dịch và biểu đồ hiện ở đây.</p>`;

/** End-of-day rows (newest first) for the equity table fallback. */
export function equityByDay(m) {
  const rows = [];
  m.dayStarts.forEach((d, k) => {
    const end = (m.dayStarts[k + 1]?.i ?? m.times.length) - 1;
    const lastOf = (xs) => { for (let i = end; i >= d.i; i--) if (xs?.[i] != null) return xs[i]; return null; };
    const dds = m.dd.slice(d.i, end + 1).filter((v) => v != null);
    rows.push({ day: d.label, eq: lastOf(m.equity), alt: lastOf(m.altEquity), dd: dds.length ? Math.min(...dds) : null });
  });
  return rows.reverse();
}

/** "Phiên 18/11 | Toàn bộ" — both time charts follow it; hidden while there is one session. */
function rangeSwitch(m) {
  if (m.sessions < 2) return html`<span class="meta">Phiên ${m.session?.label ?? ''} · mốc 5 phút</span>`;
  const opt = (v, label) => html`<button type="button" class="btn" data-sim-range="${v}" aria-pressed="${String(m.range === v)}">${label}</button>`;
  return html`<div class="filters px-book" role="group" aria-label="Khung thời gian của biểu đồ">${opt('day', `Phiên ${m.session.label}`)}${opt('all', `Toàn bộ (${m.sessions} phiên)`)}</div>`;
}

function equityCard(m) {
  const P = BOOK_LABEL[m.primary], O = BOOK_LABEL[m.other];
  const day = m.range === 'day';
  const title = day ? 'NAV trong phiên' : 'NAV theo thời gian';
  if (!m.times.length) return html`<div class="card"><header><h2 id="h-eq">${title}</h2></header><div class="in">${noTicks}</div></div>`;
  const last = (xs) => { for (let i = (xs?.length ?? 0) - 1; i >= 0; i--) if (xs[i] != null) return xs[i]; return null; };
  const first = m.equity.find((v) => v != null);
  return html`<div class="card"><header><h2 id="h-eq">${title}</h2>${rangeSwitch(m)}</header><div class="in">
    <p class="chart-legend">${lineMark('ln-main')}${P} (Book chính)${m.altEquity ? html` ${lineMark('ln-alt')}${O} (so sánh)` : ''} ${lineMark('ln-dd')}Drawdown của ${P}</p>
    ${chartFigure({
      id: 'equity',
      summary: (day ? `P&L trong phiên ${m.session.label} của ${P} (tính từ 0 lúc đầu phiên): ${fmtSigned(first)} → ${fmtSigned(last(m.equity))}`
        : `NAV ${P}: ${fmtSigned(first)} → ${fmtSigned(last(m.equity))} qua ${m.dayStarts.length} phiên`)
        + `${m.mtmDrawdown != null ? `, Drawdown sâu nhất ${fmtSigned(m.mtmDrawdown)}` : ''}`
        + `${m.altEquity && last(m.altEquity) != null ? `. ${O}: ${fmtSigned(last(m.altEquity))}` : ''}. NAV = Realized + Unrealized P&L, đã trừ phí.`,
      table: {
        caption: day ? `NAV cuối phiên ${m.session.label} (tính từ đầu phiên), ${P} và ${O}` : `NAV cuối mỗi phiên, ${P} và ${O}`,
        columns: [{ key: 'day', label: 'Phiên' }, { key: 'eq', label: P, align: 'r', cell: (r) => fmtSigned(r.eq) },
          ...(m.altEquity ? [{ key: 'alt', label: O, align: 'r', cell: (r) => fmtSigned(r.alt) }] : []),
          { key: 'dd', label: `Drawdown sâu nhất (${P})`, align: 'r', cell: (r) => fmtSigned(r.dd) }],
        rows: equityByDay(m),
      },
    })}${explainSlot('sim_nav', {
      sessions: m.dayStarts.length, first: first, last: last(m.equity), max_drawdown: m.mtmDrawdown,
      compare_last: m.altEquity ? last(m.altEquity) : null, trades: m.derived.n, wins: m.derived.wins,
    })}</div></div>`;
}

export function priceLevels(o) {
  if (!o) return [];
  return [
    { value: o.entry_price, label: `Entry ${pt(o.entry_price)}`, tone: 'text-muted' },
    o.stop_price != null && { value: o.stop_price, label: `Stop-loss ${pt(o.stop_price)}`, tone: 'down' },
    o.target_price != null && { value: o.target_price, label: `Target ${pt(o.target_price)}`, tone: 'up' },
  ].filter(Boolean);
}

function priceCard(m) {
  const title = `Giá ${m.contract ?? 'VN30F'} và điểm vào/ra${m.range === 'day' && m.session ? ` · phiên ${m.session.label}` : ''}`;
  if (!m.times.length) return html`<div class="card"><header><h2 id="h-px">${title}</h2></header><div class="in">${noTicks}</div></div>`;
  const ps = m.price.filter((v) => v != null);
  const px = m.px;
  const exits = px.markers.filter((k) => k.kind === 'win' || k.kind === 'loss');
  const inWindow = exits.length;
  const bookLabel = (b) => `${BOOK_LABEL[b]}${b === m.primary ? ' · chính' : ''}`;
  const switcher = px.switchable
    ? html`<div class="filters px-book" role="group" aria-label="Xem lệnh của Book">${[m.primary, m.other].map((b) => html`<button type="button" class="btn" data-price-book="${b}" aria-pressed="${String(b === px.book)}">${bookLabel(b)}</button>`)}</div>`
    : html`<span class="meta">Book chính: ${BOOK_LABEL[m.primary]}</span>`;
  return html`<div class="card"><header><h2 id="h-px">${title}</h2>${switcher}</header><div class="in">
    <p class="chart-legend">${entryMark('up')}Entry Long ${entryMark('down')}Entry Short ${winMark}Đóng có lãi ${lossMark}Đóng lỗ / hoà ${bandMark}Đang giữ Position</p>
    ${chartFigure({
      id: 'sim-price',
      summary: `Giá ${m.contract ?? ''} ${pt(ps[0])} → ${pt(ps[ps.length - 1])} (thấp ${pt(Math.min(...ps))}, cao ${pt(Math.max(...ps))}) · ${inWindow} lệnh đóng trong khung này`
        + `${px.open ? ` · Position mở: ${side(px.open.side)[1]} @ ${pt(px.open.entry_price)}, Stop-loss ${pt(px.open.stop_price)}, Target ${pt(px.open.target_price)}` : ''} · lệnh của ${BOOK_LABEL[px.book]}.`,
      table: {
        caption: `Lệnh đóng trong khung biểu đồ · ${BOOK_LABEL[px.book]}`,
        columns: [
          { key: 'a', label: 'Đóng lúc', cell: (k) => `${fmtDate(k.trade.exit_at)} ${fmtTime(k.trade.exit_at)}` },
          { key: 's', label: 'Chiều', cell: (k) => side(k.trade.side)[1] },
          { key: 'e', label: 'Entry', align: 'r', cell: (k) => pt(k.trade.entry_price) },
          { key: 'x', label: 'Exit', align: 'r', cell: (k) => pt(k.trade.exit_price) },
          { key: 'p', label: 'P&L', align: 'r', cell: (k) => fmtSigned(k.trade.realized_pnl) },
        ],
        rows: exits.slice().reverse(),
      },
    })}${explainSlot('sim_price', { first: ps[0], last: ps[ps.length - 1], low: Math.min(...ps), high: Math.max(...ps), closed_trades: inWindow })}</div></div>`;
}

function gaugeView(o) {
  const g = gauge(o);
  if (!g) return html`<p class="muted">Stop-loss hoặc Target đang tắt — không vẽ được thang.</p>`;
  const mark = o.mark_price ?? o.entry_price;
  const beyond = g.beyond === 'stop' ? ' (đã vượt Stop-loss)' : g.beyond === 'target' ? ' (đã vượt Target)' : '';
  return html`<div class="gauge" role="img" style="--entry:${g.entry.toFixed(4)};--mark:${g.mark.toFixed(4)}"
      aria-label="${`Mark ${pt(mark)}${beyond}: cách Stop-loss ${pt(g.toStop)} điểm, cách Target ${pt(g.toTarget)} điểm. Entry ${pt(o.entry_price)}.`}">
    <div class="gauge-row"><span class="gauge-mark-label num">Mark ${pt(mark)}</span></div>
    <div class="gauge-track"><span class="gauge-entry"></span><span class="gauge-mark"></span></div>
    <div class="gauge-row"><span class="gauge-entry-label num">Entry ${pt(o.entry_price)}</span></div>
    <div class="gauge-ends"><span><small>Stop-loss</small><b class="num">${pt(o.stop_price)}</b></span><span><small>Target</small><b class="num">${pt(o.target_price)}</b></span></div>
  </div>
  <p class="gauge-dist">Cách Stop-loss <b class="num">${pt(g.toStop)}</b> điểm · cách Target <b class="num">${pt(g.toTarget)}</b> điểm${beyond}</p>`;
}

function openCard(m, now) {
  const o = m.open;
  if (!o) {
    return html`<div class="card"><header><h2 id="h-open">Position đang mở</h2></header><div class="in">
      <p class="muted">Không có Position Simulator nào đang mở. Khi có Signal, Simulator vào lệnh và Position hiện ở đây cùng Entry, Stop-loss, Target.</p></div></div>`;
  }
  const [g, l] = side(o.side);
  const pts = tradePoints(o, o.mark_price);
  const held = minutesBetween(o.entry_at, now);
  return html`<div class="card sim-open"><header><h2 id="h-open">Position đang mở</h2><span class="meta">${BOOK_LABEL[m.primary]}</span></header><div class="in">
    <p class="sim-open-head"><b><span aria-hidden="true">${g}</span> ${l} ${o.qty} HĐ</b> ${o.contract_code}</p>
    <p class="sim-open-pnl"><span class="big num">${pnl(o.unrealized_pnl)}</span>
      <span class="muted">Unrealized P&L${o.pnl_on_margin_pct != null ? ` · ${fmtPct(o.pnl_on_margin_pct / 100)} trên Margin` : ''}</span></p>
    ${gaugeView(o)}
    <dl class="sim-facts">
      <div><dt>Entry</dt><dd class="num">${pt(o.entry_price)}</dd></div>
      <div><dt>Mark</dt><dd class="num">${pt(o.mark_price)}</dd></div>
      <div><dt>Điểm</dt><dd class="num">${fmtPoints(pts)}</dd></div>
      <div><dt>Margin</dt><dd class="num">${fmtPrice(o.initial_margin)}</dd></div>
      <div><dt>Thời gian giữ</dt><dd>${fmtDuration(held)}</dd></div>
      <div><dt>Vào lúc</dt><dd>${fmtTime(o.entry_at)} ${fmtDate(o.entry_at)}</dd></div>
    </dl></div></div>`;
}

/** Thuận Signal vs Ngược Signal, metric rows × book columns (all closed trades). */
export function compareCard(m) {
  const keys = ['base', 'fade'].filter((k) => m.books[k]);
  const S = (k) => m.books[k]?.stats ?? {};
  const D = Object.fromEntries(keys.map((k) => [k, tradeStats(m.books[k]?.trades ?? [])]));
  const rows = [
    { label: 'NAV hiện tại', cell: (k) => pnl(equityNow(m.books[k]), true) },
    { label: 'Realized P&L', cell: (k) => pnl(S(k).total_pnl ?? 0, true) },
    { label: 'Lệnh có lãi', cell: (k) => (S(k).trades ? `${S(k).wins}/${S(k).trades}` : '0') },
    { label: term('win_rate', 'Win rate'), cell: (k) => (S(k).trades ? html`${fmtPct(S(k).win_rate, { sign: false, digits: 0 })}<small>n = ${S(k).trades}</small>` : '—') },
    { label: term('profit_factor', 'Profit factor'), cell: (k) => (S(k).profit_factor != null ? fmtNumber(S(k).profit_factor, 2) : '—') },
    { label: term('expectancy', 'Expectancy'), cell: (k) => (D[k].n ? pnl(D[k].expectancy, true) : '—') },
    { label: term('max_drawdown', 'Max drawdown'), cell: (k) => pnl(S(k).max_drawdown ?? 0, true) },
    { label: 'Position mở', cell: (k) => { const o = m.books[k]?.open; return o ? `${side(o.side)[1]} ${o.qty} HĐ` : '—'; } },
  ];
  return html`<div class="card"><header><h2 id="h-cmp">So sánh ${term('book', 'Book')}</h2><span class="meta">Book chính: ${BOOK_LABEL[m.primary]}</span></header><div class="in">
    <div class="sim-cmp">${numTable({ id: 'sim-cmp', caption: 'So sánh Book Thuận Signal và Ngược Signal', stack: false, rows,
      columns: [{ key: 'label', label: 'Chỉ số', rowHeader: true },
        ...keys.map((k) => ({ key: k, label: k === m.primary ? `${BOOK_LABEL[k]} (chính)` : BOOK_LABEL[k], align: 'r', cell: (r) => r.cell(k) }))] })}</div>
    <p class="footnote">Thuận Signal vào lệnh theo Signal, Ngược Signal vào lệnh ngược Signal, cùng giá và cùng tham số. Số liệu cộng dồn mọi phiên.</p></div></div>`;
}

function dailyCard(m) {
  const head = html`<header><h2 id="h-day">P&L theo ngày</h2><span class="meta">Book chính · theo ngày đóng lệnh</span></header>`;
  if (!m.daily.length) return html`<div class="card">${head}<div class="in"><p class="muted sim-empty">Chưa có lệnh đóng. P&L theo ngày hiện sau lệnh đóng đầu tiên.</p></div></div>`;
  const up = m.daily.filter((d) => d.pnl > 0).length;
  const best = m.daily.reduce((a, b) => (b.pnl > a.pnl ? b : a));
  const worst = m.daily.reduce((a, b) => (b.pnl < a.pnl ? b : a));
  return html`<div class="card">${head}<div class="in">
    <p class="chart-legend">${winMark}Ngày có lãi ${lossMark}Ngày lỗ</p>
    ${chartFigure({
      id: 'daily',
      summary: `${up}/${m.daily.length} ngày có lãi · ngày tốt nhất ${dayLabel(best.day)} ${fmtSigned(best.pnl)} · ngày kém nhất ${dayLabel(worst.day)} ${fmtSigned(worst.pnl)}.`,
      table: {
        caption: 'P&L theo ngày đóng lệnh',
        columns: [{ key: 'day', label: 'Ngày', cell: (d) => dayLabel(d.day) },
          { key: 'n', label: 'Lệnh', align: 'r', cell: (d) => `${d.wins}/${d.n} có lãi` },
          { key: 'pnl', label: 'P&L', align: 'r', cell: (d) => fmtSigned(d.pnl) }],
        rows: m.daily.slice().reverse(),
      },
    })}</div></div>`;
}

export function reasonsCard(m) {
  const head = html`<header><h2 id="h-why">Lý do đóng lệnh</h2><span class="meta">Book chính</span></header>`;
  const total = m.reasons.reduce((s, r) => s + r.n, 0);
  if (!total) return html`<div class="card">${head}<div class="in"><p class="muted sim-empty">Chưa có lệnh đóng. Phân bổ Signal / Stop-loss / Take-profit / Đóng cuối ngày hiện sau lệnh đóng đầu tiên.</p></div></div>`;
  const max = Math.max(...m.reasons.map((r) => r.n));
  return html`<div class="card">${head}<div class="in"><ul class="reasons">${m.reasons.map((r) => html`<li>
      <span class="reason-name">${REASON[r.reason] ?? r.reason}</span>
      <span class="reason-bar" aria-hidden="true"><i style="--f:${(r.n / max).toFixed(3)}"></i></span>
      <span class="num">${r.n ? `${r.wins}/${r.n} có lãi` : '0 lệnh'}</span>
      <span class="num r">${r.n ? pnl(r.pnl, true) : '—'}</span></li>`)}</ul>
    <p class="footnote">${total} lệnh đã đóng trong 500 lệnh gần nhất của Book chính.</p></div></div>`;
}

function tradesCard(trades) {
  const rows = trades.slice(0, 20);
  return html`<div class="card"><header><h2 id="h-trades">20 lệnh gần nhất</h2></header><div class="in">
    ${rows.length ? numTable({ id: 'sim-trades', caption: 'Lệnh Simulator gần nhất', rows,
      columns: [
        { key: 'd', label: 'Vào lệnh', rowHeader: true, cell: (t) => html`${fmtDate(t.entry_at)}<small>${fmtTime(t.entry_at)}</small>` },
        { key: 's', label: 'Chiều', cell: (t) => { const [g, l] = side(t.side); return html`<span aria-hidden="true">${g}</span> ${l} · ${t.qty} HĐ`; } },
        { key: 'p', label: 'Entry → Exit', align: 'r', cell: (t) => `${fmtNumber(t.entry_price, 1)} → ${t.exit_price != null ? fmtNumber(t.exit_price, 1) : '—'}` },
        { key: 'pt', label: 'Điểm', align: 'r', cell: (t) => fmtPoints(tradePoints(t)) },
        { key: 'l', label: 'P&L', align: 'r', cell: (t) => (t.realized_pnl == null ? '—' : pnl(t.realized_pnl)) },
        { key: 'h', label: 'Thời gian giữ', align: 'r', cell: (t) => fmtDuration(minutesBetween(t.entry_at, t.exit_at)) },
        { key: 'r', label: 'Lý do đóng', cell: (t) => REASON[t.exit_reason] ?? t.exit_reason ?? '—' },
      ] }) : html`<p class="muted">Chưa có lệnh nào đóng.</p>`}
  </div></div>`;
}

// What the primary book does with the last signal; the fade book takes the opposite side.
const SIGNAL_ACTION = { NGHIENG_MUA: ['Long', 'Short'], NGHIENG_TRANH: ['Short', 'Long'] };

/** "Tín hiệu hôm nay: Neutral · đứng ngoài, chờ tín hiệu" — '' before the first run. */
export function signalLine(c, primary, now = Date.now()) {
  if (!c.last_run_at) return '';
  const today = ictDay(parseAt(c.last_run_at)) === ictDay(now);
  const act = SIGNAL_ACTION[c.last_signal];
  const what = act ? `Book chính vào ${act[primary === 'fade' ? 1 : 0]} khi có giá` : 'đứng ngoài, chờ tín hiệu';
  return html`<p class="sim-signal">${today ? 'Tín hiệu hôm nay' : 'Tín hiệu lần quét cuối'}: ${leanChip(c.last_signal)} · ${what}</p>`;
}

export function simView(s, now = Date.now(), model = simModel(s)) {
  const c = s.config ?? {};
  const m = model;
  return html`<p class="sim-status">${c.active ? html`<span class="chip chip--ok">Đang chạy</span>` : html`<span class="chip chip--none">Đang tắt</span>`}
      ${c.series ?? 'F1M'} · ${c.qty ?? 1} HĐ · ${rulesText(c)} · Book chính: ${MODES[c.mode] ?? MODES.follow} · ${INTRADAY_TEXT}
      ${c.last_run_at ? html`<span class="muted">· chạy lần cuối ${fmtTime(c.last_run_at)} ${fmtDate(c.last_run_at)}</span>` : ''}</p>
    ${signalLine(c, s.primary, now)}
    <div class="sim-controls">
      <button class="btn ${c.active ? '' : 'btn--primary'}" type="button" data-sim-toggle>${c.active ? 'Tắt Simulator' : 'Bật Simulator'}</button>
      <button class="btn" type="button" data-sim-config>Chỉnh tham số</button>
      <button class="btn" type="button" data-sim-reset>Xoá kết quả</button>
    </div>
    ${heroView(m)}
    <div class="sim-grid">
      <div class="sim-main">${equityCard(m)}</div>
      <div class="sim-side">${openCard(m, now)}</div>
      <div class="sim-wide">${priceCard(m)}</div>
      <div class="sim-third sim-cmp-cell">${compareCard(m)}</div>
      <div class="sim-third">${reasonsCard(m)}</div>
      <div class="sim-third">${dailyCard(m)}</div>
      <div class="sim-wide">${tradesCard(m.trades)}</div>
    </div>
    <p class="footnote">Simulator chạy trên giá thật, không đặt lệnh thật, không giữ Position qua đêm. Đây là kết quả đã qua của Simulator, không phải dự báo.
      Max drawdown ở thẻ trên tính theo lệnh đã đóng; Drawdown trên biểu đồ tính cả Unrealized P&L theo từng tick.</p>`;
}

