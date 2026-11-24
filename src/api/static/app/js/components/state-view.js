// state-view.js — the one loading / empty / error vocabulary for every screen.
import { html, render } from '../core/escape.js';

export function renderState(el, state, { empty = 'Chưa có dữ liệu.', emptyAction = null, onRetry = null, rows = 4, loading = '' } = {}) {
  if (state.status === 'loading' || state.status === 'idle') {
    render(el, html`<div class="skeleton" role="status">${loading ? html`<p class="muted">${loading}</p>` : html`<span class="sr-only">Đang tải…</span>`}${Array.from({ length: rows }, () => html`<i aria-hidden="true"></i>`)}</div>`);
    return true;
  }
  if (state.status === 'empty') {
    render(el, html`<div class="state"><strong>${empty}</strong>${emptyAction ?? ''}</div>`);
    return true;
  }
  if (state.status === 'error') {
    const e = state.error ?? {};
    render(el, html`<div class="state state--error" role="alert"><strong>Không tải được dữ liệu.</strong>
      <span>${e.message ?? 'Lỗi không xác định.'}</span>
      ${onRetry ? html`<button class="btn" type="button" data-retry>Thử lại</button>` : ''}</div>`);
    if (onRetry) el.querySelector('[data-retry]')?.addEventListener('click', onRetry, { once: true });
    return true;
  }
  return false; // ready → caller renders data
}
