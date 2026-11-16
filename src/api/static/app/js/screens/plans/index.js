// screens/plans — "Kế hoạch" with sections #/ke-hoach, #/ke-hoach/nhat-ky, #/ke-hoach/kiem-chung.
// One store, one call to GET /api/v2/screens/plans; the section only changes the view.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { plansView, SECTIONS, subNav } from './view.js';

export function section(key) {
  return {
    mount(el) {
      const label = SECTIONS.find((s) => s.key === key)?.label ?? 'Kế hoạch';
      render(el, html`<section class="plans">
        <h1 class="page-title" tabindex="-1">${key === 'ke-hoach' ? 'Kế hoạch' : `Kế hoạch · ${label}`}</h1>
        ${subNav(key)}<div data-body></div></section>`);
      const body = el.querySelector('[data-body]');
      const store = createStore((_, signal) => get('/api/v2/screens/plans', { signal }), { isEmpty: () => false });
      const unsubscribe = store.subscribe((state) => {
        if (!renderState(body, state, { onRetry: () => store.load(), rows: 6 })) render(body, plansView(state.data, key));
      });
      store.load();
      return () => { unsubscribe(); store.dispose(); };
    },
  };
}
