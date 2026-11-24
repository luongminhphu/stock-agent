// watch-dialog.js — add a ticker to the watchlist (POST /api/v1/watchlist; write path stays v1).
// The ticker is checked against the listed symbols (GET /api/v2/symbols) before saving so a
// typo does not create an empty row; if that lookup itself fails, saving still goes ahead.
import { get, post } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { toast } from '../../components/feedback.js';
import { field, formDialog, pending, showFieldErrors, wireSummary } from '../../components/form-field.js';

/** Pure: normalise + validate. */
export function buildWatch({ ticker, note }) {
  const t = String(ticker ?? '').trim().toUpperCase();
  const n = String(note ?? '').trim();
  const errors = {};
  if (!t) errors.ticker = 'Nhập Ticker, ví dụ FPT.';
  else if (!/^[A-Z0-9]{3,10}$/.test(t)) errors.ticker = 'Ticker chỉ gồm chữ và số, 3–10 ký tự.';
  if (n.length > 500) errors.note = 'Ghi chú dài quá 500 ký tự.';
  if (Object.keys(errors).length) return { errors };
  return { body: n ? { ticker: t, note: n } : { ticker: t } };
}

export function openWatchDialog({ existing = [], ticker = '', onSaved = () => {} } = {}) {
  const P = 'wl';
  const have = new Set(existing.map((t) => t.toUpperCase()));
  const d = formDialog(P, 'Thêm mã vào Watchlist', html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    ${field(P, 'ticker', 'Ticker', html`<input id="${P}-ticker" name="ticker" list="${P}-opts" autocomplete="off" autocapitalize="characters"
      spellcheck="false" maxlength="10" aria-describedby="${P}-ticker-hint ${P}-ticker-err"><datalist id="${P}-opts"></datalist>`, 'Gõ vài chữ đầu để xem gợi ý.')}
    ${field(P, 'note', 'Ghi chú (tuỳ chọn)', html`<textarea id="${P}-note" name="note" rows="2" maxlength="500" aria-describedby="${P}-note-hint ${P}-note-err"></textarea>`,
      'Vì sao đưa mã này vào Watchlist — để sau nhìn lại.')}
    <div class="form-actions"><button class="btn btn--primary" type="submit">Thêm vào Watchlist</button></div>
  </form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');
  const input = form.elements.ticker;
  const opts = d.querySelector('datalist');
  wireSummary(d, summary);

  let timer = 0;
  let ctrl = null;
  input.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const q = input.value.trim();
      ctrl?.abort();
      if (!q) { render(opts, html``); return; }
      ctrl = new AbortController();
      try {
        const res = await get(`/api/v2/symbols?q=${encodeURIComponent(q)}&limit=8`, { signal: ctrl.signal });
        render(opts, html`${res.data.items.map((h) => html`<option value="${h.ticker}">${h.name}</option>`)}`);
      } catch { /* suggestions are optional */ }
    }, 200);
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const { body, errors } = buildWatch(Object.fromEntries(new FormData(form)));
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    if (have.has(body.ticker)) { showFieldErrors(form, summary, P, { ticker: `${body.ticker} đã có trong Portfolio.` }); return; }
    showFieldErrors(form, summary, P, {});
    const restore = pending(submit, 'Đang thêm…');
    try {
      let listed = true;
      try {
        const res = await get(`/api/v2/symbols?q=${encodeURIComponent(body.ticker)}&limit=8`);
        listed = res.data.items.some((h) => h.ticker === body.ticker);
      } catch { /* lookup down: let the save decide */ }
      if (!listed) { showFieldErrors(form, summary, P, { ticker: `Không thấy mã ${body.ticker} trong danh sách niêm yết.` }); return; }
      await post('/api/v1/watchlist', body);
      d.close();
      toast(`Đã thêm ${body.ticker} vào Watchlist.`);
      onSaved(body.ticker);
    } catch (err) {
      showFieldErrors(form, summary, P, { ticker: err?.status === 409 ? `${body.ticker} đã có trong Watchlist.` : err?.message || 'Không thêm được, thử lại sau.' });
    } finally { restore(); }
  });
  input.value = ticker;
  d.showModal();
  input.focus();
  return d;
}
