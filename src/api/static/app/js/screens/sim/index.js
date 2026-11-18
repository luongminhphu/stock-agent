// screens/sim — "Simulator VN30F" (#/phai-sinh/gia-lap): reads the existing simulator view
// (GET /api/v1/derivatives/sim). Start/stop, config and reset via sim-dialog.js (v1 write paths).
// Charts (equity + drawdown, price with entries/exits, P&L per day) are drawn from simModel,
// the same model the text summaries and "Xem dạng bảng" tables come from.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { fmtDate, fmtTime } from '../../core/format.js';
import { renderState } from '../../components/state-view.js';
import { barsChart, timelineChart } from '../../charts/timeline.js';
import { priceLevels, simModel, simView } from './view.js';
import { BOOK_LABEL, dayLabel, fmtMoneyShort, fmtPoints, fmtSigned, tradePoints } from './metrics.js';
import { openSimConfig, openSimReset, toggleSim } from './sim-dialog.js';

const pt1 = (v) => (v == null ? '—' : new Intl.NumberFormat('vi-VN', { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(v));
const pts0 = (v) => new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 }).format(v);
const at = (t) => `${fmtTime(t)} ${fmtDate(t).slice(0, 5)}`;

function drawCharts(body, m) {
  const off = [];
  const P = BOOK_LABEL[m.primary], O = BOOK_LABEL[m.other];
  const eq = body.querySelector('[data-chart="equity"]');
  if (eq && m.times.length) {
    off.push(timelineChart(eq, {
      times: m.times, dayStarts: m.dayStarts,
      label: `${m.range === 'day' ? `P&L trong phiên ${m.session?.label ?? ''}` : 'NAV theo thời gian'} của ${P}${m.altEquity ? ` và ${O}` : ''}, kèm Drawdown`,
      panels: [
        { height: 220, zero: true, minSpan: 1e6, fmt: (v) => fmtMoneyShort(v),
          series: [
            ...(m.altEquity ? [{ values: m.altEquity, color: '--graphic', width: 1.5, dash: '5 4', label: O }] : []),
            { values: m.equity, color: '--chart-ink', width: 2, fill: 'split', label: P },
          ] },
        { height: 72, zero: true, minSpan: 1e6, ticks: 2, fmt: (v) => fmtMoneyShort(v), series: [{ values: m.dd, color: '--down', width: 1.5, fill: 'down' }] },
      ],
      tip: (i) => [
        at(m.times[i]),
        `${P}: ${fmtSigned(m.equity[i])}`,
        ...(m.altEquity ? [`${O}: ${fmtSigned(m.altEquity[i])}`] : []),
        `Drawdown: ${fmtSigned(m.dd[i])}`,
      ].join('\n'),
    }));
  }
  const px = body.querySelector('[data-chart="sim-price"]');
  if (px && m.times.length) {
    const byIndex = new Map();
    for (const k of m.px.markers) byIndex.set(k.i, [...(byIndex.get(k.i) ?? []), k]);
    const side = (s) => (s === 'SHORT' ? 'Short' : 'Long');
    off.push(timelineChart(px, {
      times: m.times, dayStarts: m.dayStarts,
      label: `Giá ${m.contract ?? 'VN30F'} theo mốc 5 phút, có điểm vào và ra lệnh của ${BOOK_LABEL[m.px.book]}`,
      panels: [{ height: 260, minSpan: 4, fmt: pts0, ticks: 5, bands: m.px.bands, levels: priceLevels(m.px.open), markers: m.px.markers,
        series: [{ values: m.price, color: '--chart-ink', width: 2 }] }],
      tip: (i) => [
        `${at(m.times[i])} · ${pt1(m.price[i])}`,
        ...(byIndex.get(i) ?? []).map((k) => (k.kind === 'long' || k.kind === 'short'
          ? `Entry ${side(k.trade.side)} @ ${pt1(k.trade.entry_price)}`
          : `Exit @ ${pt1(k.trade.exit_price)} · ${fmtPoints(tradePoints(k.trade))} điểm · ${fmtSigned(k.trade.realized_pnl)}`)),
      ].join('\n'),
    }));
  }
  const dy = body.querySelector('[data-chart="daily"]');
  if (dy && m.daily.length) {
    off.push(barsChart(dy, {
      items: m.daily.map((d) => ({ label: dayLabel(d.day), value: d.pnl })),
      fmt: (v) => fmtMoneyShort(v),
      label: `P&L theo ngày của ${P}`,
      tip: (i) => { const d = m.daily[i]; return `${dayLabel(d.day)} · ${fmtSigned(d.pnl)}\n${d.wins}/${d.n} lệnh có lãi`; },
    }));
  }
  return () => off.forEach((f) => f());
}

export function mount(el) {
  render(el, html`<section class="sim">
    <h1 class="page-title" tabindex="-1">Simulator VN30F</h1>
    <nav class="subnav" aria-label="Mục trong Derivatives"><a href="#/phai-sinh">Book và Hedge</a><a href="#/phai-sinh/gia-lap" aria-current="page">Simulator</a></nav>
    <div data-body></div></section>`);
  const body = el.querySelector('[data-body]');
  const store = createStore((_, signal) => get('/api/v1/derivatives/sim', { signal }), { isEmpty: () => false });
  let disposeCharts = () => {};
  let priceBook = null; // Book switch of the price chart; null = primary book
  let range = 'day'; // charts: latest session ('day') or every session ('all')
  const draw = (state) => {
    disposeCharts();
    disposeCharts = () => {};
    if (renderState(body, state, { onRetry: () => store.load(), rows: 6 })) return;
    const m = simModel(state.data, priceBook, range);
    render(body, simView(state.data, Date.now(), m));
    disposeCharts = drawCharts(body, m);
  };
  const unsubscribe = store.subscribe(draw);
  const onClick = (e) => {
    const pb = e.target.closest('[data-price-book]');
    if (pb) {
      priceBook = pb.dataset.priceBook;
      draw(store.state);
      body.querySelector(`[data-price-book="${priceBook}"]`)?.focus();
      return;
    }
    const rg = e.target.closest('[data-sim-range]');
    if (rg) {
      range = rg.dataset.simRange === 'all' ? 'all' : 'day';
      draw(store.state);
      body.querySelector(`[data-sim-range="${range}"]`)?.focus();
      return;
    }
    const config = store.state.data?.config;
    if (!config) return;
    const reload = () => store.load();
    const tg = e.target.closest('[data-sim-toggle]');
    if (tg) toggleSim({ active: config.active, button: tg, onSaved: reload });
    else if (e.target.closest('[data-sim-config]')) openSimConfig({ config, onSaved: reload });
    else if (e.target.closest('[data-sim-reset]')) openSimReset({ onSaved: reload });
  };
  body.addEventListener('click', onClick);
  store.load();
  return () => { body.removeEventListener('click', onClick); unsubscribe(); disposeCharts(); store.dispose(); };
}
