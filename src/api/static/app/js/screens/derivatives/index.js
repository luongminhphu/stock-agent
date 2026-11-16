// screens/derivatives — "Phái sinh": one store, one call to GET /api/v2/screens/derivatives.
// Opening/closing futures positions stays on the legacy dashboard for now (write paths unchanged).
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { derivativesView } from './view.js';

export function mount(el) {
  render(el, html`<section class="derivatives">
    <h1 class="page-title" tabindex="-1">Phái sinh</h1>
    <nav class="subnav" aria-label="Mục trong Phái sinh"><a href="#/phai-sinh" aria-current="page">Sổ và phòng hộ</a><a href="#/phai-sinh/gia-lap">Giả lập</a></nav>
    <div data-body></div>
    <p class="footnote">Mở hoặc đóng vị thế phái sinh: dùng <a href="/dashboard">dashboard hiện tại</a> trong lúc chờ chuyển xong.</p></section>`);
  const body = el.querySelector('[data-body]');
  const store = createStore((_, signal) => get('/api/v2/screens/derivatives', { signal }), { isEmpty: () => false });
  const unsubscribe = store.subscribe((state) => {
    if (!renderState(body, state, { onRetry: () => store.load(), rows: 6 })) render(body, derivativesView(state.data));
  });
  store.load();
  return () => { unsubscribe(); store.dispose(); };
}
