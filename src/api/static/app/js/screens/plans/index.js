// screens/plans — "Kế hoạch" with sections #/ke-hoach, #/ke-hoach/nhat-ky, #/ke-hoach/kiem-chung.
// One store, one call to GET /api/v2/screens/plans; the section only changes the view.
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { plansView, SECTIONS, subNav } from './view.js';
import { openPlanClose, openPlanCreate, openPlanEdit } from './plan-dialog.js';
import { openClosedPlans, openPlanDetail, runPlanCheck } from './plan-detail.js';
import { evaluateDecision, replayDecision } from './decision-actions.js';

export function section(key) {
  return {
    mount(el) {
      const label = SECTIONS.find((s) => s.key === key)?.label ?? 'Plan';
      render(el, html`<section class="plans">
        <h1 class="page-title" tabindex="-1">${key === 'ke-hoach' ? 'Plan' : `Plan · ${label}`}</h1>
        ${subNav(key)}<div data-body></div></section>`);
      const body = el.querySelector('[data-body]');
      const url = '/api/v2/screens/plans';
      const store = createStore((_, signal) => get(url, { signal }), { cacheKey: url, isEmpty: () => false });
      const unsubscribe = store.subscribe((state) => {
        if (!renderState(body, state, { onRetry: () => store.load(), rows: 6 })) render(body, plansView(state.data, key));
      });
      const onClick = (e) => {
        const reload = () => store.load();
        const find = (id) => store.state.data?.data?.plans?.find((p) => String(p.id) === id);
        const reloadFocus = (sel) => async () => {
          await store.load();
          (body.querySelector(sel) ?? el.querySelector('.page-title'))?.focus();
        };
        if (e.target.closest('[data-plan-new]')) { openPlanCreate({ onSaved: reload }); return; }
        const ev = e.target.closest('[data-evaluate]');
        if (ev) { evaluateDecision(ev, ev.dataset.evaluate, { onDone: reloadFocus('[data-evaluate], [data-replay]') }); return; }
        const rp = e.target.closest('[data-replay]');
        if (rp) { replayDecision(rp, rp.dataset.replay, { onDone: reloadFocus(`[data-replay="${rp.dataset.replay}"]`) }); return; }
        const chk = e.target.closest('[data-plan-check]');
        if (chk) { runPlanCheck(chk, { onDone: reloadFocus('[data-plan-check]') }); return; }
        const closed = e.target.closest('[data-plan-closed]');
        if (closed) { openClosedPlans(closed, { onChanged: reloadFocus('[data-plan-closed]') }); return; }
        const det = e.target.closest('[data-plan-detail]');
        if (det && find(det.dataset.planDetail)) {
          openPlanDetail({ plan: find(det.dataset.planDetail), onChanged: reloadFocus(`[data-plan-detail="${det.dataset.planDetail}"]`) });
          return;
        }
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
