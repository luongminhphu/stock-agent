// market-strip.js — index quotes under the header, with the time the numbers refer to.
// Calm by design (MASTER §1.3): no flashing, no countdown, no live-region chatter.
// Refreshes once a minute only while the tab is visible and the market is in session.
import { get } from '../core/api.js';
import { html, render } from '../core/escape.js';
import { fmtNumber, fmtPct, fmtTime } from '../core/format.js';

const REFRESH_MS = 60_000;

/** ICT trading window (Mon–Fri 09:00–15:00). Holidays just cost a few cheap calls. */
export function inSession(now = new Date()) {
  const ict = new Date(now.getTime() + 7 * 3600_000);
  const day = ict.getUTCDay();
  const mins = ict.getUTCHours() * 60 + ict.getUTCMinutes();
  return day >= 1 && day <= 5 && mins >= 9 * 60 && mins <= 15 * 60;
}

const tone = (change) => (change > 0 ? 'up' : change < 0 ? 'down' : 'ref');

export function stripView({ items = [], as_of_time: asOf = null } = {}) {
  if (!items.length) return html`<span class="muted">Chưa có số liệu thị trường.</span>`;
  return html`${items.map((i) => html`<span class="strip-item"><b>${i.label}</b>
      <span>${fmtNumber(i.price, i.symbol === 'VN30F1M' ? 1 : 2)}</span>
      <span class="chg ${tone(i.change)}">${fmtPct(i.change_ratio, { digits: 2 })}</span></span>`)}
    ${asOf ? html`<span class="asof">Số liệu lúc <time datetime="${asOf}">${fmtTime(asOf)}</time></span>` : ''}`;
}

/** Mount into the #strip element. Returns a disposer. */
export function mountMarketStrip(el) {
  let timer = 0;
  let controller = null;

  async function load() {
    controller?.abort();
    controller = new AbortController();
    try {
      const res = await get('/api/v2/shell/market-strip', { signal: controller.signal });
      render(el, stripView(res.data));
    } catch (e) {
      if (e?.name === 'AbortError') return;
      // Keep the last good numbers; the time stamp tells the user how old they are.
      if (!el.childElementCount) render(el, html`<span class="muted">Chưa tải được số liệu thị trường.</span>`);
    }
  }

  function schedule() {
    clearTimeout(timer);
    if (document.hidden) return;
    timer = setTimeout(async () => {
      if (inSession()) await load();
      schedule();
    }, REFRESH_MS);
  }

  const onVisibility = () => {
    if (document.hidden) { clearTimeout(timer); return; }
    if (inSession()) load();
    schedule();
  };

  load();
  schedule();
  document.addEventListener('visibilitychange', onVisibility);
  return () => {
    clearTimeout(timer);
    controller?.abort();
    document.removeEventListener('visibilitychange', onVisibility);
  };
}
