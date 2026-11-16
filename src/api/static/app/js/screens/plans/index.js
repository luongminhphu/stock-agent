// screens/plans — "Kế hoạch" with sections #/ke-hoach, #/ke-hoach/nhat-ky, #/ke-hoach/kiem-chung.
// One store, one call to GET /api/v2/screens/plans; the section only changes the view.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { plansView, SECTIONS, subNav } from './view.js';
import { openPlanClose, openPlanCreate, openPlanEdit } from './plan-dialog.js';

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
      const onClick = (e) => {
        const reload = () => store.load();
        const find = (id) => store.state.data?.data?.plans?.find((p) => String(p.id) === id);
        if (e.target.closest('[data-plan-new]')) { openPlanCreate({ onSaved: reload }); return; }
        const ed = e.target.closest('[data-plan-edit]');
        if (ed && find(ed.dataset.planEdit)) { openPlanEdit({ plan: find(ed.dataset.planEdit), onSaved: reload }); return; }
        const cl = e.target.closest('[data-plan-close]');
        if (cl && find(cl.dataset.planClose)) openPlanClose({ plan: find(cl.dataset.planClose), onSaved: reload });
      };
      body.addEventListener('click', onClick);
      store.load();
      return () => { body.removeEventListener('click', onClick); unsubscribe(); store.dispose(); };
    },
  };
}
