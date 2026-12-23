// screens/market — "Thị trường": one store + one call to GET /api/v2/screens/market;
// RRG loads lazily (heavy weekly computation) from the existing read route on request.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { rrgChart } from '../../charts/rrg.js';
import { marketView, rrgTable } from './view.js';

export function mount(el) {
  render(el, html`<section class="market">
    <h1 class="page-title" tabindex="-1">Market</h1><div data-body></div></section>`);
  const body = el.querySelector('[data-body]');
  let disposeRrg = null;
  let rrgController = null;

  const url = '/api/v2/screens/market';
  const store = createStore((_, signal) => get(url, { signal }), { cacheKey: url, isEmpty: () => false });
  const unsubscribe = store.subscribe((state) => {
    if (!renderState(body, state, { onRetry: () => store.load(), rows: 6 })) render(body, marketView(state.data));
  });

  async function loadRrg(slot, button) {
    button.disabled = true;
    button.textContent = 'Đang tính…';
    rrgController?.abort();
    rrgController = new AbortController();
    try {
      const res = await get('/api/v1/rrg/thesis?lookback_weeks=26', { signal: rrgController.signal });
      const points = (res.tickers ?? []).filter((t) => !t.error);
      render(slot, html`<figure><div data-chart="rrg"></div>
        <figcaption>${points.length} mã · so với ${res.benchmark} · ${res.lookback_weeks} tuần. Phải-trên: Leading; phải-dưới: Weakening; trái-dưới: Lagging; trái-trên: Improving.</figcaption>
        <details class="chart-table"><summary>Xem dạng bảng</summary>${rrgTable(res)}</details></figure>`);
      const host = slot.querySelector('[data-chart="rrg"]');
      if (points.length) disposeRrg = rrgChart(host, { points });
      else host.remove();
      // The button that had focus is gone: keep keyboard users in place.
      const fig = slot.querySelector('figure');
      fig.tabIndex = -1;
      fig.focus({ preventScroll: true });
    } catch (e) {
      if (e?.name === 'AbortError') return;
      button.disabled = false;
      button.textContent = 'Thử lại';
      let err = slot.querySelector('.rrg-error');
      if (!err) {
        err = document.createElement('p');
        err.className = 'rrg-error';
        err.setAttribute('role', 'alert');
        slot.append(err);
      }
      err.textContent = e?.message ?? 'Không tải được RRG.';
    }
  }

  const onClick = (e) => {
    const b = e.target.closest('[data-load-rrg]');
    if (b) loadRrg(b.closest('[data-rrg]'), b);
  };
  body.addEventListener('click', onClick);
  store.load();

  return () => {
    body.removeEventListener('click', onClick);
    rrgController?.abort();
    disposeRrg?.();
    unsubscribe();
    store.dispose();
  };
}
