// search-box.js — ticker search as an ARIA 1.2 combobox (list autocomplete).
// Focus stays in the input; the highlighted option is exposed via aria-activedescendant.
// ↑/↓ move, Enter opens the highlighted ticker (or the typed one), Esc closes then clears.
// The result count is announced once typing settles (debounced), never per keystroke.
import { get } from '../core/api.js';
import { html, render } from '../core/escape.js';
import { announce } from './feedback.js';

const DEBOUNCE_MS = 150;
export const TICKER_RE = /^[A-Z0-9]{1,10}$/;

/** Pure: next highlighted index for a key, wrapping; -1 means "nothing highlighted". */
export function moveActive(index, key, count) {
  if (!count) return -1;
  if (key === 'ArrowDown') return index < 0 || index >= count - 1 ? 0 : index + 1;
  if (key === 'ArrowUp') return index <= 0 ? count - 1 : index - 1;
  if (key === 'Home') return 0;
  if (key === 'End') return count - 1;
  return index;
}

/**
 * @param {{input: HTMLInputElement, list: HTMLElement, onPick: (ticker: string) => void, idPrefix?: string}} opts
 * idPrefix keeps option ids unique when two boxes are on the page (aria-activedescendant).
 */
export function mountSearchBox({ input, list, onPick, idPrefix = 'search-opt' }) {
  let items = [];
  let active = -1;
  let timer = 0;
  let announceTimer = 0;
  let controller = null;

  const open = (yes) => {
    list.hidden = !yes;
    input.setAttribute('aria-expanded', String(yes));
    if (!yes) setActive(-1);
  };

  function setActive(i) {
    active = i;
    list.querySelectorAll('[role="option"]').forEach((o, k) => o.setAttribute('aria-selected', String(k === i)));
    if (i < 0) input.removeAttribute('aria-activedescendant');
    else {
      const opt = list.querySelector(`#${idPrefix}-${i}`);
      input.setAttribute('aria-activedescendant', opt.id);
      opt.scrollIntoView({ block: 'nearest' });
    }
  }

  function show(query, hits) {
    items = hits;
    if (!hits.length) {
      render(list, html`<li class="search-empty" role="presentation">Không thấy mã nào khớp “${query}”.</li>`);
    } else {
      render(list, html`${hits.map((h, i) => html`<li id="${idPrefix}-${i}" role="option" aria-selected="false" data-ticker="${h.ticker}">
        <b class="num">${h.ticker}</b><span class="search-name">${h.name}</span>${h.known ? html`<small class="search-known">của bạn</small>` : ''}<small>${h.exchange}</small></li>`)}`);
    }
    open(true);
    clearTimeout(announceTimer);
    announceTimer = setTimeout(() => announce(hits.length ? `${hits.length} mã gợi ý` : 'Không có mã gợi ý'), 500);
  }

  async function lookup() {
    const q = input.value.trim();
    controller?.abort();
    if (!q) { items = []; open(false); return; }
    controller = new AbortController();
    try {
      const res = await get(`/api/v2/symbols?q=${encodeURIComponent(q)}&limit=8`, { signal: controller.signal });
      if (input.value.trim() === q) show(q, res.data.items);
    } catch (e) {
      if (e?.name !== 'AbortError') { items = []; open(false); }
    }
  }

  function pick(ticker) {
    input.setCustomValidity('');
    input.value = '';
    items = [];
    open(false);
    onPick(ticker);
  }

  input.addEventListener('input', () => {
    input.setCustomValidity('');
    clearTimeout(timer);
    timer = setTimeout(lookup, DEBOUNCE_MS);
  });

  input.addEventListener('keydown', (e) => {
    if (e.isComposing) return;
    if (['ArrowDown', 'ArrowUp'].includes(e.key) || (!list.hidden && ['Home', 'End'].includes(e.key) && items.length)) {
      if (list.hidden && items.length) open(true);
      e.preventDefault();
      setActive(moveActive(active, e.key, items.length));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (active >= 0) { pick(items[active].ticker); return; }
      const typed = input.value.trim().toUpperCase();
      if (TICKER_RE.test(typed)) { pick(typed); return; }
      input.setCustomValidity('Nhập Ticker, ví dụ FPT.');
      input.reportValidity();
    } else if (e.key === 'Escape') {
      if (!list.hidden) { e.preventDefault(); open(false); } else if (input.value) { e.preventDefault(); input.value = ''; }
    }
  });

  input.addEventListener('blur', () => open(false));
  // pointerdown + preventDefault keeps focus in the input (no blur before the pick).
  list.addEventListener('pointerdown', (e) => {
    const opt = e.target.closest('[role="option"]');
    if (!opt) return;
    e.preventDefault();
    pick(opt.dataset.ticker);
  });
}
