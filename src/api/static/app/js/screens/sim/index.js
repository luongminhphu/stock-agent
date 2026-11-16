// screens/sim — "Giả lập VN30F" (#/phai-sinh/gia-lap): reads the existing simulator view
// (GET /api/v1/derivatives/sim). Start/stop, config and reset via sim-dialog.js (v1 write paths).
import { get } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { renderState } from '../../components/state-view.js';
import { simView } from './view.js';
import { openSimConfig, openSimReset, toggleSim } from './sim-dialog.js';

export function mount(el) {
  render(el, html`<section class="sim">
    <h1 class="page-title" tabindex="-1">Simulator VN30F</h1>
    <nav class="subnav" aria-label="Mục trong Derivatives"><a href="#/phai-sinh">Book và Hedge</a><a href="#/phai-sinh/gia-lap" aria-current="page">Simulator</a></nav>
    <div data-body></div></section>`);
  const body = el.querySelector('[data-body]');
  const store = createStore((_, signal) => get('/api/v1/derivatives/sim', { signal }), { isEmpty: () => false });
  const unsubscribe = store.subscribe((state) => {
    if (!renderState(body, state, { onRetry: () => store.load(), rows: 6 })) render(body, simView(state.data));
  });
  const onClick = (e) => {
    const config = store.state.data?.config;
    if (!config) return;
    const reload = () => store.load();
    const tg = e.target.closest('[data-sim-toggle]');
    if (tg) toggleSim({ active: config.active, button: tg, onSaved: reload });
    else if (e.target.closest('[data-sim-config]')) openSimConfig({ config, onSaved: reload });
    else if (e.target.closest('[data-sim-reset]')) openSimReset({ onSaved: reload });
  };
  body.addEventListener('click', onClick);
  store.load();
  return () => { body.removeEventListener('click', onClick); unsubscribe(); store.dispose(); };
}
