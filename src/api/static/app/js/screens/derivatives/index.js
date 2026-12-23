// screens/derivatives — "Phái sinh": one store, one call to GET /api/v2/screens/derivatives.
// Open/close positions via position-dialog.js (v1 write paths), then reload the screen.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { derivativesView } from './view.js';
import { openCloseDialog, openPositionDialog } from './position-dialog.js';

export function mount(el) {
  render(el, html`<section class="derivatives">
    <h1 class="page-title" tabindex="-1">Derivatives</h1>
    <nav class="subnav" aria-label="Mục trong Derivatives"><a href="#/phai-sinh" aria-current="page">Book và Hedge</a><a href="#/phai-sinh/gia-lap">Simulator</a></nav>
    <div data-body></div></section>`);
  const body = el.querySelector('[data-body]');
  const url = '/api/v2/screens/derivatives';
  const store = createStore((_, signal) => get(url, { signal }), { cacheKey: url, isEmpty: () => false });
  const unsubscribe = store.subscribe((state) => {
    if (!renderState(body, state, { onRetry: () => store.load(), rows: 6 })) render(body, derivativesView(state.data));
  });
  const onClick = (e) => {
    const d = store.state.data?.data;
    if (!d) return;
    const reload = () => store.load();
    if (e.target.closest('[data-pos-open]')) { openPositionDialog({ contracts: d.contracts, hedge: d.hedge, onSaved: reload }); return; }
    const cl = e.target.closest('[data-pos-close]');
    const row = cl && d.book.find((r) => String(r.id) === cl.dataset.posClose);
    if (row) openCloseDialog({ row, onSaved: reload });
  };
  body.addEventListener('click', onClick);
  store.load();
  return () => { body.removeEventListener('click', onClick); unsubscribe(); store.dispose(); };
}
