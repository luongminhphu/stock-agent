// screens/today — "Hôm nay": one store, one call to GET /api/v2/screens/today?phase=…
// The phase defaults from the server (ICT time); a chosen phase is kept in the URL (?pha=).
import { get, post } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { toast } from '../../components/feedback.js';
import { aiErrorMessage } from '../../components/form-field.js';
import { PHASES, phaseNav, todayView } from './view.js';

const VALID = new Set(PHASES.map((p) => p.key));

function urlPhase() {
  const v = new URLSearchParams(location.hash.split('?')[1] ?? '').get('pha');
  return VALID.has(v) ? v : null;
}

export function mount(el) {
  render(el, html`<section class="today">
    <h1 class="page-title" tabindex="-1">Hôm nay</h1>
    <div data-nav></div><div data-body></div></section>`);
  const nav = el.querySelector('[data-nav]');
  const body = el.querySelector('[data-body]');
  let phase = urlPhase();
  const sent = {}; // brief id → outcome sent this session (feedback is append-only)

  // Built per load: the phase switcher changes `phase` and reloads.
  const url = () => `/api/v2/screens/today${phase ? `?phase=${phase}` : ''}`;
  const store = createStore((_, signal) => get(url(), { signal }), {
    cacheKey: url,
    isEmpty: () => false,
  });

  const unsubscribe = store.subscribe((state) => {
    render(nav, phaseNav(state.data?.data?.phase ?? phase));
    if (!renderState(body, state, { onRetry: () => store.load(), rows: 6 })) render(body, todayView(state.data, { sent }));
  });

  const onClick = async (e) => {
    const b = e.target.closest('[data-phase]');
    if (b) {
      phase = b.dataset.phase;
      history.replaceState(null, '', `#/hom-nay?pha=${phase}`);
      await store.load();
      nav.querySelector(`[data-phase="${phase}"]`)?.focus();
      return;
    }
    const fb = e.target.closest('[data-feedback]');
    if (fb) {
      const group = fb.closest('.feedback');
      group.querySelectorAll('button').forEach((x) => { x.disabled = true; });
      fb.textContent = 'Đang ghi…';
      try {
        await post(`/api/v1/briefing/${fb.dataset.brief}/feedback`, { outcome: fb.dataset.feedback });
        sent[fb.dataset.brief] = fb.dataset.feedback;
        toast('Đã ghi nhận phản hồi về brief.');
        render(body, todayView(store.state.data, { sent }));
        body.querySelector('.feedback')?.setAttribute('tabindex', '-1');
        body.querySelector('.feedback')?.focus();
      } catch (err) {
        toast(err?.message || 'Không ghi được phản hồi.', { error: true });
        render(body, todayView(store.state.data, { sent }));
        body.querySelector(`[data-feedback="${fb.dataset.feedback}"]`)?.focus();
      }
      return;
    }
    const g = e.target.closest('[data-generate]');
    if (g) {
      g.disabled = true;
      g.textContent = 'Đang tạo…';
      try {
        await post(`/api/v1/briefing/${g.dataset.generate}/generate`);
        toast('Đã tạo brief.');
        store.load();
      } catch (err) {
        toast(aiErrorMessage(err, 'AI viết brief'), { error: true });
        g.disabled = false;
        g.textContent = 'Tạo brief (AI)';
      }
    }
  };
  el.addEventListener('click', onClick);
  store.load();

  return () => {
    el.removeEventListener('click', onClick);
    unsubscribe();
    store.dispose();
  };
}
