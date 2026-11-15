// Temporary screen until each screen migrates (Giai đoạn 3). Links to the legacy dashboard.
import { html, render } from '../core/escape.js';

export function screen(title) {
  return {
    mount(el, params) {
      render(el, html`<section class="placeholder">
        <h1 class="page-title" tabindex="-1">${title}${params.ticker ? html` · ${params.ticker}` : ''}</h1>
        <p class="muted">Màn hình này đang được chuyển sang giao diện mới. Trong lúc chờ, dùng
          <a href="/dashboard">dashboard hiện tại</a>.</p>
      </section>`);
    },
  };
}
