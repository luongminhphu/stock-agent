// screens/board — "Danh mục": one store, one call to GET /api/v2/screens/board.
// The filter lives in the URL query (#/danh-muc?loc=held) so back/forward and deep links keep it.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { boardView, FILTERS } from './view.js';
import { openWatchDialog } from './watch-dialog.js';
import { openNoteDialog, openUnwatchDialog, runScan } from './watch-manage.js';

const VALID = new Set(FILTERS.map((f) => f.key));
// Same breakpoint as the phone layout in components.css (max-width: 760px).
const WIDE = matchMedia('(min-width: 761px)');

function currentFilter() {
  const q = new URLSearchParams(location.hash.split('?')[1] ?? '');
  const f = q.get('loc');
  return VALID.has(f) ? f : 'all';
}

export function mount(el) {
  render(el, html`<section class="board">
    <h1 class="page-title" tabindex="-1">Portfolio</h1>
    <div data-body></div></section>`);
  const body = el.querySelector('[data-body]');
  let filter = currentFilter();

  const url = '/api/v2/screens/board';
  const store = createStore((_, signal) => get(url, { signal }), {
    cacheKey: url,
    isEmpty: (res) => !res?.data?.rows?.length,
  });

  const draw = (state) => {
    const handled = renderState(body, state, {
      empty: 'Chưa có mã nào đang nắm hay trong Watchlist.',
      emptyAction: html`<button class="btn btn--primary" type="button" data-watch-add>Thêm mã vào Watchlist</button>`,
      onRetry: () => store.load(),
      rows: 6,
    });
    if (!handled) render(body, boardView(state.data, filter, { wide: WIDE.matches }));
  };
  const unsubscribe = store.subscribe(draw);

  const onClick = (e) => {
    if (e.target.closest('[data-watch-add]')) {
      const existing = (store.state.data?.data?.rows ?? []).map((r) => r.ticker);
      openWatchDialog({ existing, onSaved: () => store.load() });
      return;
    }
    const rows = store.state.data?.data?.rows ?? [];
    // Reload, then put focus back on the same control (the old one was re-rendered away).
    const reloadFocus = (sel) => async () => {
      await store.load();
      (body.querySelector(sel) ?? el.querySelector('.page-title'))?.focus();
    };
    const note = e.target.closest('[data-watch-note]');
    if (note) {
      const t = note.dataset.watchNote;
      openNoteDialog({ ticker: t, onSaved: reloadFocus(`[data-watch-note="${t}"]`) });
      return;
    }
    const rm = e.target.closest('[data-watch-remove]');
    if (rm) {
      const t = rm.dataset.watchRemove;
      openUnwatchDialog({ ticker: t, held: rows.some((r) => r.ticker === t && r.held), onSaved: reloadFocus('[data-watch-add]') });
      return;
    }
    const scan = e.target.closest('[data-watch-scan]');
    if (scan) { runScan(scan, { onDone: reloadFocus('[data-watch-scan]') }); return; }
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
