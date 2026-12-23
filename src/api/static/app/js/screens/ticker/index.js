// screens/ticker — "Chi tiết mã" (#/ma/:ticker): one store, one call to
// GET /api/v2/screens/ticker/{ticker}; charts mount after each render.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { episodesChart } from '../../charts/episodes.js';
import { priceChart } from '../../charts/price.js';
import { openDecisionDialog } from './decision-dialog.js';
import { openRulesDialog } from './rules-dialog.js';
import { openTradeDialog } from './trade-dialog.js';
import { openAdjustDialog, openHistory, openLockDialog, openPositionEditDialog } from './position-manage.js';
import { openPlanClose, openPlanCreate, openPlanEdit } from '../plans/plan-dialog.js';
import { openPlanDetail } from '../plans/plan-detail.js';
import { evaluateDecision } from '../plans/decision-actions.js';
import { openWatchDialog } from '../board/watch-dialog.js';
import { pushRecent } from '../check/view.js';
import { LOADING_TEXT, mainHorizon, planLevels, tickerView } from './view.js';

export function mount(el, { ticker }) {
  const t = String(ticker).toUpperCase();
  render(el, html`<section class="ticker">
    <a class="back" href="#/danh-muc">← Portfolio</a>
    <h1 class="page-title tk-title" tabindex="-1">${t}</h1>
    <div data-body></div></section>`);
  document.title = `${t} · stock-agent`;
  const body = el.querySelector('[data-body]');
  let disposers = [];

  const url = `/api/v2/screens/ticker/${encodeURIComponent(t)}`;
  const store = createStore((_, signal) => get(url, { signal }), {
    cacheKey: url,
    isEmpty: () => false,
  });

  const draw = (state) => {
    disposers.forEach((fn) => fn());
    disposers = [];
    const handled = renderState(body, state, {
      onRetry: () => store.load(),
      rows: 8,
      loading: state.data ? '' : LOADING_TEXT, // a re-fetch is not the slow first load
    });
    if (handled) {
      if (state.status === 'error' && state.error?.code === 'TICKER_NOT_FOUND') {
        render(body, html`<div class="state"><strong>Không tìm thấy mã ${t}.</strong>
          <a class="btn" href="#/kiem-tra">Kiểm tra mã khác</a></div>`);
      }
      return;
    }
    // Any successful visit (header search, recent link, board) counts as "đã xem".
    pushRecent(t);
    const res = state.data;
    render(body, tickerView(t, res));
    const d = res.data;
    const px = body.querySelector('[data-chart="price"]');
    if (px && d.candles.length) {
      disposers.push(priceChart(px, {
        bars: d.candles.map((c) => ({ date: c.date, close: c.close })),
        levels: planLevels(d.plan),
        label: `Giá ${t} ${d.candles.length} phiên`,
      }));
    }
    const ep = body.querySelector('[data-chart="episodes"]');
    if (ep && d.evidence?.episodes?.length) {
      disposers.push(episodesChart(ep, {
        returns: d.evidence.episodes.map((e) => e.ret),
        median: mainHorizon(d.evidence)?.median ?? null,
        label: `Kết quả từng đợt Base rate của ${t}`,
      }));
    }
  };
  const unsubscribe = store.subscribe(draw);

  const onClick = (e) => {
    const d = store.state.data?.data;
    const trade = e.target.closest('[data-trade]');
    if (trade) {
      openTradeDialog({ ticker: t, side: trade.dataset.trade, price: d?.quote?.price ?? null, held: d?.position?.qty ?? 0,
        planId: d?.plan?.id ?? null, onSaved: () => store.load() });
      return;
    }
    const reload = () => store.load();
    const ev = e.target.closest('[data-evaluate]');
    if (ev) {
      evaluateDecision(ev, ev.dataset.evaluate, { onDone: async () => {
        await store.load();
        body.querySelector('[data-decide]')?.focus();
      } });
      return;
    }
    const pos = e.target.closest('[data-pos]');
    if (pos && d?.position) {
      const kind = pos.dataset.pos;
      if (kind === 'history') { openHistory(pos, t); return; }
      const open = { adjust: openAdjustDialog, edit: openPositionEditDialog, lock: openLockDialog }[kind];
      open?.({ ticker: t, position: d.position, onSaved: async () => {
        await store.load();
        (body.querySelector(`[data-pos="${kind}"]`) ?? el.querySelector('.page-title'))?.focus();
      } });
      return;
    }
    if (e.target.closest('[data-watch]')) {
      openWatchDialog({ ticker: t, onSaved: async () => {
        await store.load();
        el.querySelector('.page-title')?.focus();
      } });
      return;
    }
    if (e.target.closest('[data-plan-new]')) { openPlanCreate({ ticker: t, onSaved: reload }); return; }
    if (e.target.closest('[data-plan-detail]') && d?.plan) {
      openPlanDetail({ plan: { id: d.plan.id, ticker: t }, onChanged: async () => {
        await store.load();
        (body.querySelector('[data-plan-detail]') ?? body.querySelector('[data-plan-new]') ?? el.querySelector('.page-title'))?.focus();
      } });
      return;
    }
    if (e.target.closest('[data-plan-rules]') && d?.plan) {
      openRulesDialog({ ticker: t, plan: d.plan, onSaved: async () => {
        await store.load();
        (body.querySelector('[data-plan-rules]') ?? el.querySelector('.page-title'))?.focus();
      } });
      return;
    }
    if (e.target.closest('[data-plan-edit]') && d?.plan) { openPlanEdit({ plan: { ...d.plan, ticker: t }, onSaved: reload }); return; }
    if (e.target.closest('[data-plan-close]') && d?.plan) { openPlanClose({ plan: { ...d.plan, ticker: t }, onSaved: reload }); return; }
    if (!e.target.closest('[data-decide]')) return;
    openDecisionDialog({ ticker: t, planId: d?.plan?.id ?? null, price: d?.quote?.price ?? null, onSaved: () => store.load() });
  };
  body.addEventListener('click', onClick);
  store.load();

  return () => {
    body.removeEventListener('click', onClick);
    disposers.forEach((fn) => fn());
    unsubscribe();
    store.dispose();
    document.title = 'stock-agent';
  };
}
