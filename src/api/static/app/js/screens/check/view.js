// screens/check/view.js — "Kiểm tra mã" (#/kiem-tra): pure view + the recent-ticker list.
// Recent tickers live in localStorage only (a per-device convenience); any storage failure → [].
import { html } from '../../core/escape.js';
import { TICKER_RE } from '../../components/search-box.js';

export const RECENT_KEY = 'kiem-tra.recent';
export const RECENT_MAX = 8;

export function readRecent(storage) {
  try {
    const list = JSON.parse((storage ?? globalThis.localStorage).getItem(RECENT_KEY) ?? '[]');
    return Array.isArray(list) ? list.filter((t) => typeof t === 'string' && TICKER_RE.test(t)).slice(0, RECENT_MAX) : [];
  } catch { return []; }
}

export function pushRecent(ticker, storage) {
  try {
    const s = storage ?? globalThis.localStorage;
    const list = [ticker, ...readRecent(s).filter((t) => t !== ticker)].slice(0, RECENT_MAX);
    s.setItem(RECENT_KEY, JSON.stringify(list));
    return list;
  } catch { return []; }
}

export function checkView(recent) {
  return html`<section class="check-screen">
    <h1 class="page-title" tabindex="-1">Kiểm tra mã</h1>
    <p class="muted">Vừa nghe nhắc tới một mã? Gõ Ticker để xem chính mã đó đã từng ra sao trong những lần tương tự.</p>
    <div class="search check-search" role="search">
      <label for="check-q" class="sr-only">Ticker cần kiểm tra</label>
      <input id="check-q" type="search" placeholder="Gõ Ticker, ví dụ FPT" autocomplete="off" autocapitalize="characters" spellcheck="false" enterkeyhint="go"
        role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="check-list">
      <ul id="check-list" class="search-list" role="listbox" aria-label="Ticker gợi ý" hidden></ul>
    </div>
    ${recent.length ? html`<h2 class="check-recent-title">Mã đã xem gần đây</h2>
      <ul class="check-recent">${recent.map((t) => html`<li><a class="btn num" href="#/ma/${t}">${t}</a></li>`)}</ul>` : ''}
  </section>`;
}
