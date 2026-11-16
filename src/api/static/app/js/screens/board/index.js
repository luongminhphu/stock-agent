// screens/board — "Danh mục": one store, one call to GET /api/v2/screens/board.
// The filter lives in the URL query (#/danh-muc?loc=held) so back/forward and deep links keep it.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { boardView, FILTERS } from './view.js';

const VALID = new Set(FILTERS.map((f) => f.key));

function currentFilter() {
  const q = new URLSearchParams(location.hash.split('?')[1] ?? '');
  const f = q.get('loc');
  return VALID.has(f) ? f : 'all';
}

export function mount(el) {
  render(el, html`<section class="board">
    <h1 class="page-title" tabindex="-1">Danh mục</h1>
    <div data-body></div></section>`);
  const body = el.querySelector('[data-body]');
  let filter = currentFilter();

  const store = createStore((_, signal) => get('/api/v2/screens/board', { signal }), {
    isEmpty: (res) => !res?.data?.rows?.length,
  });

  const draw = (state) => {
    const handled = renderState(body, state, {
      empty: 'Chưa có mã nào đang nắm hay đang theo dõi.',
      emptyAction: html`<a class="btn" href="/dashboard">Thêm mã ở dashboard hiện tại</a>`,
      onRetry: () => store.load(),
      rows: 6,
    });
    if (!handled) render(body, boardView(state.data, filter));
  };
  const unsubscribe = store.subscribe(draw);

  const onClick = (e) => {
    const b = e.target.closest('[data-filter]');
    if (!b) return;
    filter = b.dataset.filter;
    // Keep the filter in the URL without a new history entry per click.
    history.replaceState(null, '', filter === 'all' ? '#/danh-muc' : `#/danh-muc?loc=${filter}`);
    draw(store.state);
    body.querySelector(`[data-filter="${filter}"]`)?.focus();
  };
  body.addEventListener('click', onClick);
  store.load();

  return () => {
    body.removeEventListener('click', onClick);
    unsubscribe();
    store.dispose();
  };
}
