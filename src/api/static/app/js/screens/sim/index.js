// screens/sim — "Giả lập VN30F" (#/phai-sinh/gia-lap): reads the existing simulator view
// (GET /api/v1/derivatives/sim). Writes (start/stop/config/reset) stay on the legacy dashboard.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { simView } from './view.js';

export function mount(el) {
  render(el, html`<section class="sim">
    <h1 class="page-title" tabindex="-1">Giả lập VN30F</h1>
    <nav class="subnav" aria-label="Mục trong Phái sinh"><a href="#/phai-sinh">Sổ và phòng hộ</a><a href="#/phai-sinh/gia-lap" aria-current="page">Giả lập</a></nav>
    <div data-body></div></section>`);
  const body = el.querySelector('[data-body]');
  const store = createStore((_, signal) => get('/api/v1/derivatives/sim', { signal }), { isEmpty: () => false });
  const unsubscribe = store.subscribe((state) => {
    if (!renderState(body, state, { onRetry: () => store.load(), rows: 6 })) render(body, simView(state.data));
  });
  store.load();
  return () => { unsubscribe(); store.dispose(); };
}
