// plan-dialog.js — create / edit / close a holding plan from /app (writes keep v1 paths):
//   create: GET /api/v1/plans/suggest (levels from the ticker's own precedents) → POST /api/v1/plans
//   edit:   PATCH /api/v1/thesis/{id} (title, entry, stop, target — only changed fields)
//   close:  POST /api/v1/thesis/{id}/close after an explicit confirmation
import { get, post, request } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { fmtDate, fmtPrice } from '../../core/format.js';
import { toast } from '../../components/feedback.js';
import { field, parseNumber, pending, showFieldErrors, wireSummary } from '../../components/form-field.js';

const P = 'pln';
const NOW = { dung: ['chip--ok', 'đang đúng'], sai: ['chip--bad', 'đang sai'], chua_ro: ['chip--none', 'chưa rõ'] };
const TICKER_RE = /^[A-Z0-9]{1,10}$/;

function levelErrors(entry, stop, target) {
  const errors = {};
  for (const [k, v] of [['entry', entry], ['stop', stop], ['target', target]]) {
    if (Number.isNaN(v) || (v !== null && !(v > 0))) errors[k] = 'Phải là số dương, ví dụ 124600.';
  }
  if (!errors.stop && !errors.entry && stop && entry && stop >= entry) errors.stop = 'Mức chấp nhận sai phải thấp hơn giá vào.';
  if (!errors.target && !errors.entry && target && entry && target <= entry) errors.target = 'Mục tiêu phải cao hơn giá vào.';
  return errors;
}

/** Pure: create-form values → POST /api/v1/plans body, or field errors. */
export function buildPlan(v) {
  const ticker = String(v.ticker ?? '').trim().toUpperCase();
  const entry = parseNumber(v.entry), stop = parseNumber(v.stop), target = parseNumber(v.target);
  const errors = levelErrors(entry, stop, target);
  if (!TICKER_RE.test(ticker)) errors.ticker = 'Nhập mã cổ phiếu, ví dụ FPT.';
  if (v.review_by && !/^\d{4}-\d{2}-\d{2}$/.test(v.review_by)) errors.review_by = 'Chọn ngày hợp lệ.';
  const free = String(v.belief ?? '').trim();
  const eventText = String(v.event ?? '').trim();
  if (v.event_date && !eventText) errors.event = 'Ghi sự kiện cho ngày đã chọn.';
  if (Object.keys(errors).length) return { errors };
  const beliefs = [...(v.checks ?? []).map((k) => ({ text: '', check_key: k })), ...(free ? [{ text: free, check_key: null }] : [])];
  const body = { ticker, beliefs, events: eventText ? [{ text: eventText, expected_date: v.event_date || null }] : [] };
  const title = String(v.title ?? '').trim();
  if (title) body.title = title;
  if (entry) body.entry_price = entry;
  if (stop) body.stop_price = stop;
  if (target) body.target_price = target;
  if (v.review_by) body.review_by = v.review_by;
  return { body };
}

/** Pure: edit-form values vs the current plan → PATCH body with only changed fields. */
export function buildPlanPatch(v, plan) {
  const entry = parseNumber(v.entry), stop = parseNumber(v.stop), target = parseNumber(v.target);
  const errors = levelErrors(entry, stop, target);
  const title = String(v.title ?? '').trim();
  if (!title) errors.title = 'Kế hoạch cần có tên.';
  if (Object.keys(errors).length) return { errors };
  const body = {};
  if (title !== (plan.title ?? '')) body.title = title;
  if (entry && entry !== plan.entry_price) body.entry_price = entry;
  if (stop && stop !== plan.stop_price) body.stop_loss = stop;
  if (target && target !== plan.target_price) body.target_price = target;
  return { body };
}

function shell(title, inner) {
  const d = document.createElement('dialog');
  d.className = 'modal';
  d.setAttribute('closedby', 'closerequest');
  d.setAttribute('aria-labelledby', `${P}-title`);
  render(d, html`<header><h2 id="${P}-title">${title}</h2><button class="btn" type="button" data-close>Hủy</button></header>${inner}`);
  d.querySelector('[data-close]').addEventListener('click', () => d.close());
  d.addEventListener('close', () => d.remove());
  document.body.append(d);
  return d;
}

const levelFields = (v = {}) => html`<div class="field-row three">
  ${field(P, 'entry', 'Giá vào', html`<input id="${P}-entry" name="entry" inputmode="decimal" autocomplete="off" value="${v.entry ?? ''}" aria-describedby="${P}-entry-err">`)}
  ${field(P, 'stop', 'Mức chấp nhận sai', html`<input id="${P}-stop" name="stop" inputmode="decimal" autocomplete="off" value="${v.stop ?? ''}" aria-describedby="${P}-stop-hint ${P}-stop-err">`, v.stopNote ?? '')}
  ${field(P, 'target', 'Mục tiêu', html`<input id="${P}-target" name="target" inputmode="decimal" autocomplete="off" value="${v.target ?? ''}" aria-describedby="${P}-target-hint ${P}-target-err">`, v.targetNote ?? '')}
</div>`;

export function suggestionView(s) {
  return html`<p class="footnote">Gợi ý từ ${s.episodes} đợt tiền lệ của ${s.ticker} — sửa thoải mái.</p>
    ${levelFields({ entry: Math.round(s.entry_price), stop: s.stop_price ? Math.round(s.stop_price) : '', target: s.target_price ? Math.round(s.target_price) : '',
      stopNote: s.stop_note ?? '', targetNote: s.target_note ?? '' })}
    ${field(P, 'review_by', 'Xem lại trước ngày', html`<input id="${P}-review_by" name="review_by" type="date" value="${s.review_by ?? ''}" aria-describedby="${P}-review_by-err">`)}
    <fieldset class="field beliefs-pick"><legend>Điều tôi tin (hệ thống tự kiểm mỗi ngày)</legend>
      ${s.templates.map((t) => html`<label><input type="checkbox" name="checks" value="${t.key}">
        <span><b>${t.label}</b> <span class="chip ${(NOW[t.now] ?? NOW.chua_ro)[0]}">${(NOW[t.now] ?? NOW.chua_ro)[1]}</span><small>${t.explain}</small></span></label>`)}
    </fieldset>
    ${field(P, 'belief', 'Điều tôi tin khác (tự kiểm)', html`<input id="${P}-belief" name="belief" maxlength="500" autocomplete="off" aria-describedby="${P}-belief-err">`)}
    <div class="field-row">
      ${field(P, 'event', 'Sự kiện đang chờ', html`<input id="${P}-event" name="event" maxlength="500" autocomplete="off" aria-describedby="${P}-event-err">`)}
      ${field(P, 'event_date', 'Ngày dự kiến', html`<input id="${P}-event_date" name="event_date" type="date" aria-describedby="${P}-event_date-err">`)}
    </div>
    ${field(P, 'title', 'Tên kế hoạch (tuỳ chọn)', html`<input id="${P}-title" name="title" maxlength="255" autocomplete="off" placeholder="Kế hoạch nắm giữ ${s.ticker}" aria-describedby="${P}-title-err">`)}`;
}

/** Create a plan. `ticker` prefilled from the ticker screen; empty from the plans screen. */
export function openPlanCreate({ ticker = '', onSaved = () => {} } = {}) {
  const d = shell('Lập kế hoạch nắm giữ', html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    <div class="field-row">${field(P, 'ticker', 'Mã', html`<input id="${P}-ticker" name="ticker" value="${ticker}" autocapitalize="characters" autocomplete="off"
      spellcheck="false" required aria-describedby="${P}-ticker-err">`)}
      <div class="field suggest-btn"><button class="btn" type="button" data-suggest>Lấy gợi ý</button></div></div>
    <div class="form-section" data-rest><p class="muted">Bấm “Lấy gợi ý” để điền sẵn các mức từ tiền lệ của chính mã.</p></div>
    <div class="form-actions"><button class="btn btn--primary" type="submit" disabled>Lưu kế hoạch</button></div></form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');
  wireSummary(d, summary);

  async function loadSuggest(btn) {
    const t = form.ticker.value.trim().toUpperCase();
    if (!TICKER_RE.test(t)) { showFieldErrors(form, summary, P, { ticker: 'Nhập mã cổ phiếu, ví dụ FPT.' }); return; }
    showFieldErrors(form, summary, P, {});
    const restore = pending(btn, 'Đang lấy…');
    try {
      const s = await get(`/api/v1/plans/suggest?ticker=${encodeURIComponent(t)}`);
      render(form.querySelector('[data-rest]'), suggestionView(s));
      submit.disabled = false;
      form.querySelector(`#${P}-entry`)?.focus();
    } catch (err) {
      showFieldErrors(form, summary, P, { ticker: err?.message || 'Không lấy được gợi ý.' });
    } finally { restore(); }
  }
  form.querySelector('[data-suggest]').addEventListener('click', (e) => loadSuggest(e.currentTarget));

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    const v = Object.fromEntries(fd);
    v.checks = fd.getAll('checks');
    const { body, errors } = buildPlan(v);
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    showFieldErrors(form, summary, P, {});
    const restore = pending(submit, 'Đang lưu…');
    try {
      const res = await post('/api/v1/plans', body);
      d.close();
      toast(`Đã lập kế hoạch ${res.ticker}${res.review_by ? `, xem lại trước ${fmtDate(res.review_by)}` : ''}.`);
      onSaved(res);
    } catch (err) {
      showFieldErrors(form, summary, P, { [err?.status === 422 ? 'stop' : 'ticker']: err?.message || 'Không lưu được kế hoạch.' });
    } finally { restore(); }
  });
  d.showModal();
  if (ticker) form.querySelector('[data-suggest]').click();
  return d;
}

/** Edit a plan's name and levels. `plan` = {id, ticker, title, entry_price, stop_price, target_price}. */
export function openPlanEdit({ plan, onSaved = () => {} }) {
  const r = (x) => (x ? String(Math.round(x)) : '');
  const d = shell(`Sửa kế hoạch · ${plan.ticker}`, html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    ${field(P, 'title', 'Tên kế hoạch', html`<input id="${P}-title" name="title" maxlength="255" value="${plan.title ?? ''}" required aria-describedby="${P}-title-err">`)}
    ${levelFields({ entry: r(plan.entry_price), stop: r(plan.stop_price), target: r(plan.target_price) })}
    <p class="footnote">Đèn kế hoạch được tính lại ở lần kiểm tra sau đóng cửa.</p>
    <div class="form-actions"><button class="btn btn--primary" type="submit">Lưu thay đổi</button></div></form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');
  wireSummary(d, summary);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const { body, errors } = buildPlanPatch(Object.fromEntries(new FormData(form)), plan);
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    if (!Object.keys(body).length) { d.close(); return; }
    const restore = pending(submit, 'Đang lưu…');
    try {
      await request(`/api/v1/thesis/${plan.id}`, { method: 'PATCH', body });
      d.close();
      toast(`Đã cập nhật kế hoạch ${plan.ticker}.`);
      onSaved();
    } catch (err) {
      showFieldErrors(form, summary, P, { title: err?.message || 'Không lưu được thay đổi.' });
    } finally { restore(); }
  });
  d.showModal();
  return d;
}

/** Close a plan after an explicit confirmation (destructive: daily checks stop). */
export function openPlanClose({ plan, onSaved = () => {} }) {
  const d = shell(`Đóng kế hoạch · ${plan.ticker}?`, html`<div class="in form">
    <p>Kế hoạch sẽ ngừng được kiểm tra hằng ngày. Nhật ký quyết định và bài học vẫn được giữ.</p>
    ${plan.stop_price || plan.target_price ? html`<p class="muted">Mức sai ${fmtPrice(plan.stop_price)} · mục tiêu ${fmtPrice(plan.target_price)}</p>` : ''}
    <p class="field-error" role="alert" hidden data-err></p>
    <div class="form-actions"><button class="btn btn--danger" type="button" data-confirm>Đóng kế hoạch</button></div></div>`);
  const btn = d.querySelector('[data-confirm]');
  btn.addEventListener('click', async () => {
    const restore = pending(btn, 'Đang đóng…');
    try {
      await post(`/api/v1/thesis/${plan.id}/close`);
      d.close();
      toast(`Đã đóng kế hoạch ${plan.ticker}.`);
      onSaved();
    } catch (err) {
      const p = d.querySelector('[data-err]');
      p.hidden = false;
      p.textContent = err?.message || 'Không đóng được kế hoạch.';
    } finally { restore(); }
  });
  d.showModal();
  d.querySelector('[data-close]').focus(); // safe default: Hủy, not the destructive action
  return d;
}
