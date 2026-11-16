// watch-manage.js — manage the watchlist from "Danh mục" (write paths stay v1, plan §3.5):
//   note:    GET /api/v1/watchlist (current note) → PATCH /api/v1/watchlist/{ticker}/note
//   remove:  DELETE /api/v1/watchlist/{ticker} after an explicit confirmation
//   scan:    POST /api/v1/watchlist/scan (quote-based, no AI) → result in a dialog
import { get, post, request } from '../../core/api.js';
import { html } from '../../core/escape.js';
import { fmtPct } from '../../core/format.js';
import { openDialog, toast } from '../../components/feedback.js';
import { confirmDialog, field, formDialog, pending, showFieldErrors, wireSummary } from '../../components/form-field.js';

export const NOTE_MAX = 500;

/** Pure: note text → PATCH body (empty string clears the note). */
export function buildNote(note) {
  const n = String(note ?? '').trim();
  if (n.length > NOTE_MAX) return { errors: { note: `Ghi chú dài quá ${NOTE_MAX} ký tự.` } };
  return { body: { note: n } };
}

const enc = (t) => encodeURIComponent(String(t).toUpperCase());

export function openNoteDialog({ ticker, onSaved = () => {} }) {
  const P = 'wln';
  const d = formDialog(P, `Ghi chú theo dõi · ${ticker}`, html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    ${field(P, 'note', 'Ghi chú', html`<textarea id="${P}-note" name="note" rows="4" maxlength="${NOTE_MAX}" disabled
      aria-describedby="${P}-note-hint ${P}-note-err"></textarea>`, 'Vì sao theo dõi mã này. Để trống rồi lưu để xoá ghi chú.')}
    <div class="form-actions"><button class="btn btn--primary" type="submit" disabled>Lưu ghi chú</button></div>
  </form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');
  const ta = form.elements.note;
  wireSummary(d, summary);
  let original = '';

  (async () => {
    ta.placeholder = 'Đang tải ghi chú…';
    try {
      const res = await get('/api/v1/watchlist');
      original = res.items.find((i) => i.ticker === ticker)?.note ?? '';
      ta.value = original;
    } catch { /* note unknown: still editable, saving overwrites */ }
    ta.placeholder = '';
    ta.disabled = false;
    submit.disabled = false;
    ta.focus();
  })();

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const { body, errors } = buildNote(ta.value);
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    if (body.note === original.trim()) { d.close(); return; }
    showFieldErrors(form, summary, P, {});
    const restore = pending(submit, 'Đang lưu…');
    try {
      await request(`/api/v1/watchlist/${enc(ticker)}/note`, { method: 'PATCH', body });
      d.close();
      toast(body.note ? `Đã lưu ghi chú cho ${ticker}.` : `Đã xoá ghi chú của ${ticker}.`);
      onSaved();
    } catch (err) {
      showFieldErrors(form, summary, P, { note: err?.status === 404 ? `${ticker} không còn trong danh sách theo dõi.` : err?.message || 'Không lưu được, thử lại sau.' });
    } finally { restore(); }
  });
  d.showModal();
  return d;
}

export function openUnwatchDialog({ ticker, held = false, onSaved = () => {} }) {
  return confirmDialog({
    prefix: 'wlr',
    title: `Bỏ theo dõi ${ticker}?`,
    body: html`<p>${ticker} sẽ rời danh sách theo dõi, kèm ghi chú và cảnh báo của mã này.</p>
      ${held ? html`<p class="muted">Vị thế đang nắm không bị ảnh hưởng; mã vẫn hiện ở nhóm “Đang nắm”.</p>` : ''}`,
    confirmLabel: 'Bỏ theo dõi',
    pendingLabel: 'Đang bỏ…',
    onConfirm: async () => {
      await request(`/api/v1/watchlist/${enc(ticker)}`, { method: 'DELETE' });
      toast(`Đã bỏ theo dõi ${ticker}.`);
      onSaved();
    },
  });
}

/** Pure: POST /watchlist/scan response → dialog body. `change_pct` is in percent. */
export function scanResultView(res) {
  const items = res?.signals?.items ?? [];
  const tone = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : 'ref');
  return html`<p class="answer-sm">Đã quét <b>${res?.scanned_tickers ?? 0}</b> mã · <b>${res?.triggered ?? 0}</b> mã có cảnh báo kích hoạt.</p>
    ${items.length ? html`<ul class="todo">${items.map((i) => html`<li><div><a class="tk" href="#/ma/${i.ticker}">${i.ticker}</a>
        <span class="chg ${tone(i.change_pct)} num">${fmtPct((i.change_pct ?? 0) / 100, { digits: 2 })}</span>
        ${i.has_alerts ? html`<span class="chip chip--warn">${i.alert_count ?? 1} cảnh báo</span>` : ''}</div>
        ${i.description ? html`<p>${i.description}</p>` : ''}</li>`)}</ul>`
      : html`<p class="muted">Không có tín hiệu đáng chú ý.</p>`}
    <p class="footnote">Quét theo giá và cảnh báo đã đặt — không gọi AI, không phải khuyến nghị.</p>`;
}

export async function runScan(button, { onDone = () => {} } = {}) {
  const restore = pending(button, 'Đang quét…');
  try {
    const res = await post('/api/v1/watchlist/scan');
    // Reload after the result is read and closed, so the dialog's focus return is not lost.
    openDialog({ title: 'Kết quả quét theo dõi', body: scanResultView(res) }).addEventListener('close', () => onDone(res), { once: true });
  } catch (err) {
    toast(err?.message || 'Không quét được danh sách theo dõi.', { error: true });
  } finally { restore(); }
}
